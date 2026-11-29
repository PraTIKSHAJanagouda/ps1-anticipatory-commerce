"""Tests for Accessibility voice fixes: single welcome, <=3 spoken results, barge-in cancel, ordinals, cart/order."""
import json
import secrets
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import (
    AuthRegisterBody,
    VoiceCommandBody,
    api_orders,
    api_voice_command,
    auth_register,
)


class TestA11yVoiceFixes(unittest.TestCase):
    def test_search_speaks_at_most_three_and_next_pages(self):
        suf = secrets.token_hex(4)
        sess = auth_register(AuthRegisterBody(username=f"a11y_pg_{suf}", password="pw1", interface_type="accessibility"))
        auth_hdr = f"Bearer {sess['token']}"

        r = api_voice_command(VoiceCommandBody(transcript="running shoes", state={}), authorization=auth_hdr, x_auth_token=None)
        st = r["state"]
        self.assertGreater(len(st["results"]), 3)
        self.assertIn("First", r["speak_text"])
        self.assertIn("Second", r["speak_text"])
        self.assertIn("Third", r["speak_text"])
        self.assertNotIn("Fourth", r["speak_text"])
        self.assertIn("Say 'next' for more", r["speak_text"])

        r_next = api_voice_command(VoiceCommandBody(transcript="next", state=st), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_next["action"], "next")
        self.assertIn("Fourth", r_next["speak_text"])

    def test_ordinal_select_asks_size_and_add_second_to_cart_then_order(self):
        suf = secrets.token_hex(4)
        sess = auth_register(AuthRegisterBody(username=f"a11y_ord_{suf}", password="pw1", interface_type="accessibility"))
        auth_hdr = f"Bearer {sess['token']}"
        state = {}

        # 1. Search returns multiple products
        r1 = api_voice_command(VoiceCommandBody(transcript="Strydo navy running shoes", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r1["state"]
        expected_second = state["results"][1]

        # 2. Select second one -> asks "Which size? Available sizes are ..." when >1 size
        r_sel = api_voice_command(VoiceCommandBody(transcript="select the second one", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r_sel["state"]
        self.assertEqual(r_sel["action"], "select_product")
        self.assertIn("Which size? Available sizes are", r_sel["speak_text"])
        self.assertTrue(state["awaiting_size"])

        # Answer with size "10"
        r_sz = api_voice_command(VoiceCommandBody(transcript="10", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r_sz["state"]
        self.assertEqual(r_sz["action"], "select_size")
        self.assertEqual(state["selected_size"], "10")
        self.assertFalse(state["awaiting_size"])

        # 3. Direct ordinal add: "add the second one to cart"
        r_add = api_voice_command(VoiceCommandBody(transcript="add the second one to cart", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r_add["state"]
        self.assertEqual(r_add["action"], "added_to_cart")
        self.assertEqual(len(r_add["cart"]["items"]), 1)
        self.assertEqual(r_add["cart"]["items"][0]["title"], expected_second["title"])
        self.assertIn("Your cart has 1 item", r_add["speak_text"])

        # 4. Place order -> reads cart items in order & asks yes/no -> yes -> confirms order number
        r_po = api_voice_command(VoiceCommandBody(transcript="place order", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r_po["state"]
        self.assertEqual(r_po["action"], "confirm_checkout")
        self.assertIn("First:", r_po["speak_text"])
        self.assertIn("Say yes to confirm your order, or no to cancel.", r_po["speak_text"])

        r_yes = api_voice_command(VoiceCommandBody(transcript="yes", state=state), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_yes["action"], "order_placed")
        oid = r_yes["order"]["order_id"]
        self.assertIn(f"Order placed. Your order number is {oid}", r_yes["speak_text"])

        orders = api_orders(authorization=auth_hdr, x_auth_token=None)["orders"]
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["order_id"], oid)

    def test_multi_ordinal_add_remove_help_stop_and_unrecognised(self):
        suf = secrets.token_hex(4)
        sess = auth_register(AuthRegisterBody(username=f"a11y_cmd_{suf}", password="pw1", interface_type="accessibility"))
        auth_hdr = f"Bearer {sess['token']}"

        # Help & unrecognised
        r_help = api_voice_command(VoiceCommandBody(transcript="help", state={}), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_help["action"], "help")
        self.assertIn("Available commands:", r_help["speak_text"])

        r_unk = api_voice_command(VoiceCommandBody(transcript="xyzzy blargle turn on toaster", state={}), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_unk["action"], "unrecognised")
        self.assertEqual(r_unk["speak_text"], "Sorry, I did not understand. Say help to hear what you can say.")

        r_ruko = api_voice_command(VoiceCommandBody(transcript="ruko", state={}), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_ruko["action"], "stop")
        self.assertEqual(r_ruko["speak_text"], "")

        # Multi-ordinal add & ordinal remove
        r_s = api_voice_command(VoiceCommandBody(transcript="running shoes", state={}), authorization=auth_hdr, x_auth_token=None)
        state = r_s["state"]
        r_multi = api_voice_command(VoiceCommandBody(transcript="add first and third", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r_multi["state"]
        self.assertEqual(r_multi["cart"]["total_quantity"], 2)

        r_rm = api_voice_command(VoiceCommandBody(transcript="remove the 1st from cart", state=state), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_rm["action"], "removed_from_cart")
        self.assertEqual(r_rm["cart"]["total_quantity"], 1)

    def test_frontend_app_js_welcome_search_cap_and_barge_in_via_node(self):
        app_js_path = str(ROOT / "frontend" / "app.js").replace("\\", "\\\\")
        js_script = f"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

const code = fs.readFileSync('{app_js_path}', 'utf8');

function makeEl(id) {{
  const listeners = {{}};
  return {{
    id,
    value: '',
    textContent: '',
    innerHTML: '',
    checked: false,
    disabled: false,
    dataset: {{}},
    style: {{}},
    classList: {{
      _set: new Set(),
      add(c) {{ this._set.add(c); }},
      remove(c) {{ this._set.delete(c); }},
      toggle(c, f) {{ if (f === undefined) {{ this._set.has(c) ? this._set.delete(c) : this._set.add(c); }} else if (f) this._set.add(c); else this._set.delete(c); }},
      contains(c) {{ return this._set.has(c); }},
    }},
    setAttribute() {{}},
    focus() {{}},
    click() {{ (listeners.click || []).forEach(fn => fn({{ preventDefault() {{}} }})); }},
    appendChild() {{}},
    append() {{}},
    querySelector() {{ return makeEl('q'); }},
    querySelectorAll() {{ return []; }},
    addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    _listeners: listeners,
  }};
}}

const elements = {{}};
function getEl(id) {{
  if (!elements[id]) elements[id] = makeEl(id);
  return elements[id];
}}

const spokenUtterances = [];
let cancelCount = 0;
let activeRec = null;

class FakeSpeechSynthesisUtterance {{
  constructor(text) {{ this.text = text; this.lang = 'en-IN'; this.rate = 1; }}
}}

class FakeSpeechRecognition {{
  constructor() {{
    this.lang = 'en-IN';
    this.continuous = false;
    this.interimResults = false;
    activeRec = this;
  }}
  start() {{ this.started = true; }}
  stop() {{ this.stopped = true; }}
}}

const fakeItems = Array.from({{length: 10}}, (_, i) => ({{
  product_id: `P000${{i+1}}`,
  title: `Prod ${{i+1}}`,
  brand: 'Pacevo',
  category: 'running shoes',
  colour: 'black',
  price: 2000 + i * 100,
  description: 'desc',
  selected_size: '9',
  sizes: ['9'],
  variants: [{{ product_id: `P000${{i+1}}`, size: '9', in_stock: true, subscribed: false }}],
  in_stock: true,
  use: 'Used for: running',
  image_url: '/images/x.svg',
  image_alt: 'alt',
  speech_text: `Prod ${{i+1}}, Used for: running, ${{2000 + i * 100}} rupees, black, available sizes 9`,
}}));

const windowObj = {{
  SpeechSynthesisUtterance: FakeSpeechSynthesisUtterance,
  SpeechRecognition: FakeSpeechRecognition,
  speechSynthesis: {{
    speak(u) {{ spokenUtterances.push(u.text); }},
    cancel() {{ cancelCount += 1; }},
  }},
  location: {{ pathname: '/accessibility' }},
  history: {{ replaceState() {{}} }},
  prompt: () => '',
}};

const context = {{
  window: windowObj,
  document: {{
    body: {{ className: '' }},
    getElementById: getEl,
    createElement: (tag) => makeEl(tag),
    createTextNode: (t) => ({{ textContent: t }}),
    querySelectorAll: () => [],
    addEventListener: () => {{}},
  }},
  localStorage: {{
    _s: {{ ac_token: 'tok_acc' }},
    getItem(k) {{ return this._s[k] || null; }},
    setItem(k, v) {{ this._s[k] = v; }},
    removeItem(k) {{ delete this._s[k]; }},
  }},
  SpeechSynthesisUtterance: FakeSpeechSynthesisUtterance,
  FormData: class {{ append() {{}} }},
  setTimeout,
  clearTimeout,
  setInterval: () => 1,
  clearInterval: () => {{}},
  fetch: async (url, opts) => {{
    if (url === '/api/auth/me') {{
      return {{ ok: true, json: async () => ({{ user: {{ id: 2, username: 'access_demo', interface_type: 'accessibility' }} }}) }};
    }}
    if (url === '/api/cart') {{
      return {{ ok: true, json: async () => ({{ items: [], total_quantity: 0, total_price: 0 }}) }};
    }}
    if (url === '/api/notifications') {{
      return {{ ok: true, json: async () => ({{ unread_count: 1, notifications: [{{ id: 1, kind: 'welcome', title: 'Welcome', message: 'Hi', is_read: false, created_at: 'now' }}] }}) }};
    }}
    if (url === '/api/search') {{
      const body = JSON.parse((opts && opts.body) || '{{}}');
      const q = (body.query || '').trim();
      const prods = q ? fakeItems : fakeItems;
      return {{
        ok: true,
        json: async () => ({{
          source: body.source || 'typed',
          original_query: q,
          corrected_query: q,
          was_corrected: false,
          filters: {{}},
          exact_match: true,
          message: `Found ${{prods.length}} matching product(s).`,
          count: prods.length,
          products: prods,
          similar_products: [],
          relaxed_filters: [],
        }}),
      }};
    }}
    return {{ ok: true, json: async () => ({{}}) }};
  }},
}};
context.self = context;
windowObj.document = context.document;

(async () => {{
  vm.runInNewContext(code, context);
  await new Promise(r => setTimeout(r, 40));

  // 1. Page load: ONLY ONE welcome utterance, NO product list read out!
  assert.strictEqual(spokenUtterances.length, 1, 'Expected exactly 1 welcome utterance, got: ' + JSON.stringify(spokenUtterances));
  assert.strictEqual(
    spokenUtterances[0],
    'Welcome to accessibility mode. Say search followed by a product name, or say help.'
  );
  assert.ok(activeRec && activeRec.continuous === true && activeRec.interimResults === true, 'Expected continuous SpeechRecognition');

  // 2. Simulate a user search via search form -> speaks at most 3 results
  spokenUtterances.length = 0;
  getEl('search-input').value = 'black running shoes';
  const submitFn = getEl('search-form')._listeners.submit[0];
  submitFn({{ preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  assert.strictEqual(spokenUtterances.length, 1);
  assert.ok(spokenUtterances[0].includes('First, Option 1:'), 'Missing First');
  assert.ok(spokenUtterances[0].includes('Third, Option 3:'), 'Missing Third');
  assert.ok(!spokenUtterances[0].includes('Option 4:'), 'Should NOT read 4th result automatically');

  // 3. Simulated user speech start while speaking -> immediately calls cancel() and clears queue
  const beforeCancel = cancelCount;
  assert.strictEqual(windowObj.__a11yVoice.getSpeechState().isSpeaking, true);
  activeRec.onspeechstart();
  assert.ok(cancelCount > beforeCancel, 'Expected speechSynthesis.cancel() on onspeechstart');
  assert.strictEqual(windowObj.__a11yVoice.getSpeechState().queueLength, 0);
  assert.strictEqual(windowObj.__a11yVoice.getSpeechState().isSpeaking, false);

  console.log('JS_A11Y_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(["node", "-e", js_script], capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, f"Node test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertIn("JS_A11Y_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
