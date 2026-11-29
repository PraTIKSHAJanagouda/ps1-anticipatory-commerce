"""Stage 4 tests: two-interface login/routing, voice parity with typed search, and voice-only ordering."""
import secrets
import sys
import unittest
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import (
    AuthLoginBody,
    AuthRegisterBody,
    SearchBody,
    VoiceCommandBody,
    api_notifications,
    api_orders,
    api_voice_command,
    app,
    auth_login,
    auth_logout,
    auth_me,
    auth_register,
    search_post,
)


class TestStage4AuthAndVoice(unittest.TestCase):
    def test_login_and_registration_route_to_correct_interface(self):
        suffix = secrets.token_hex(4)
        u_norm = f"norm_{suffix}"
        u_acc = f"acc_{suffix}"

        reg_norm = auth_register(AuthRegisterBody(username=u_norm, password="pw1", interface_type="normal"))
        self.assertEqual(reg_norm["user"]["interface_type"], "normal")
        self.assertEqual(reg_norm["redirect_to"], "/normal")

        reg_acc = auth_register(AuthRegisterBody(username=u_acc, password="pw2", interface_type="accessibility"))
        self.assertEqual(reg_acc["user"]["interface_type"], "accessibility")
        self.assertEqual(reg_acc["redirect_to"], "/accessibility")

        # Re-login routes to stored interface type
        log_norm = auth_login(AuthLoginBody(username=u_norm, password="pw1"))
        self.assertEqual(log_norm["redirect_to"], "/normal")
        log_acc = auth_login(AuthLoginBody(username=u_acc, password="pw2"))
        self.assertEqual(log_acc["redirect_to"], "/accessibility")

        # Demo accounts route properly
        demo_acc = auth_login(AuthLoginBody(username="access_demo", password="demo123"))
        self.assertEqual(demo_acc["user"]["interface_type"], "accessibility")
        self.assertEqual(demo_acc["redirect_to"], "/accessibility")

        me = auth_me(authorization=f"Bearer {log_acc['token']}", x_auth_token=None)
        self.assertEqual(me["user"]["username"], u_acc)

        auth_logout(authorization=f"Bearer {log_acc['token']}", x_auth_token=None)
        with self.assertRaises(HTTPException) as ctx:
            auth_me(authorization=f"Bearer {log_acc['token']}", x_auth_token=None)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_voice_and_typed_queries_return_identical_products_for_both_interfaces(self):
        suffix = secrets.token_hex(4)
        acc_sess = auth_register(AuthRegisterBody(username=f"v_acc_{suffix}", password="pw1", interface_type="accessibility"))
        acc_auth = f"Bearer {acc_sess['token']}"

        queries = [
            "black Pacevo running shoes size 9 under 4000",
            "blak Pacvo snekers size 9",
            "mujhe gulabi Mehrin dress XS saadhe teen hazaar tak chahiye",
        ]
        for q in queries:
            typed_res = search_post(SearchBody(query=q, source="typed"))
            voice_res = search_post(SearchBody(query=q, source="voice"))
            cmd_res = api_voice_command(VoiceCommandBody(transcript=q, state={}), authorization=acc_auth, x_auth_token=None)

            typed_ids = [p["product_id"] for p in typed_res["products"]]
            voice_ids = [p["product_id"] for p in voice_res["products"]]
            cmd_ids = [p["product_id"] for p in cmd_res["search"]["products"]]

            self.assertEqual(typed_ids, voice_ids)
            self.assertEqual(typed_ids, cmd_ids)
            self.assertEqual(typed_res["filters"], cmd_res["search"]["filters"])

    def test_end_to_end_voice_only_order_flow(self):
        suffix = secrets.token_hex(4)
        sess = auth_register(AuthRegisterBody(username=f"order_acc_{suffix}", password="pw1", interface_type="accessibility"))
        auth_hdr = f"Bearer {sess['token']}"
        state = {}

        # 1. Search by voice (returns multiple Strydo navy running shoes)
        r1 = api_voice_command(VoiceCommandBody(transcript="Strydo navy running shoes", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r1["state"]
        self.assertEqual(r1["action"], "search_results")
        self.assertGreaterEqual(len(state["results"]), 2)
        self.assertIn("Option 1:", r1["speak_text"])

        # 2. Select the second one
        r2 = api_voice_command(VoiceCommandBody(transcript="select the second one", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r2["state"]
        self.assertEqual(r2["action"], "select_product")
        self.assertEqual(state["selected_index"], 1)
        expected_card = state["results"][1]
        self.assertIn(expected_card["title"], r2["speak_text"])

        # 3. Choose size 10
        r3 = api_voice_command(VoiceCommandBody(transcript="size 10", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r3["state"]
        self.assertEqual(r3["action"], "select_size")
        self.assertEqual(state["selected_size"], "10")

        # 4. Add to cart
        r4 = api_voice_command(VoiceCommandBody(transcript="add to cart", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r4["state"]
        self.assertEqual(r4["action"], "added_to_cart")
        self.assertEqual(r4["cart"]["total_quantity"], 1)

        # 5. Navigate to cart & request checkout
        r5 = api_voice_command(VoiceCommandBody(transcript="go to cart", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r5["state"]
        self.assertEqual(r5["action"], "navigate_cart")
        self.assertEqual(r5["view"], "cart")

        r6 = api_voice_command(VoiceCommandBody(transcript="place order", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r6["state"]
        self.assertEqual(r6["action"], "confirm_checkout")
        self.assertTrue(state["pending_checkout"])
        self.assertIn("Say yes to confirm", r6["speak_text"])

        # 6. Confirm with "yes" -> order placed + notification created
        r7 = api_voice_command(VoiceCommandBody(transcript="yes", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r7["state"]
        self.assertEqual(r7["action"], "order_placed")
        self.assertFalse(state["pending_checkout"])
        order_id = r7["order"]["order_id"]
        self.assertTrue(order_id.startswith("ORD-"))
        self.assertIn(order_id, r7["speak_text"])

        # 7. Repeat last spoken message & read notifications
        r_rep = api_voice_command(VoiceCommandBody(transcript="repeat", state=state), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_rep["action"], "repeat")
        self.assertIn(order_id, r_rep["speak_text"])

        r8 = api_voice_command(VoiceCommandBody(transcript="read my notifications", state=state), authorization=auth_hdr, x_auth_token=None)
        state = r8["state"]
        self.assertEqual(r8["action"], "navigate_notifications")
        self.assertIn(order_id, r8["speak_text"])

        # 8. Check order history & stop speaking
        r9 = api_voice_command(VoiceCommandBody(transcript="order history", state=state), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r9["action"], "navigate_orders")
        self.assertIn(order_id, r9["speak_text"])

        orders = api_orders(authorization=auth_hdr, x_auth_token=None)["orders"]
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["order_id"], order_id)

        notifs = api_notifications(authorization=auth_hdr, x_auth_token=None)
        self.assertGreaterEqual(notifs["unread_count"], 1)

        r_stop = api_voice_command(VoiceCommandBody(transcript="stop speaking", state=state), authorization=auth_hdr, x_auth_token=None)
        self.assertEqual(r_stop["action"], "stop")
        self.assertEqual(r_stop["speak_text"], "")

    def test_frontend_accessibility_and_routes(self):
        route_paths = {r.path for r in app.routes}
        for p in ("/", "/login", "/normal", "/accessibility", "/api/auth/login", "/api/voice/command"):
            self.assertIn(p, route_paths)

        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("ENTER ACCESSIBILITY MODE", html)
        self.assertIn("btn-repeat", html)
        self.assertIn("btn-stop-speak", html)
        self.assertIn('value="en-IN"', html)
        self.assertIn('value="hi-IN"', html)


if __name__ == "__main__":
    unittest.main()
