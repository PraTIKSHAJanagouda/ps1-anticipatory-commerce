"""Voice command & end-to-end voice ordering state machine (shared search pipeline)."""
import re
from typing import Any, Dict, List, Optional

from backend.pipeline import SharedSearchPipeline
from backend.user_store import UserStore

ORDINAL_NAMES = [
    "First", "Second", "Third", "Fourth", "Fifth",
    "Sixth", "Seventh", "Eighth", "Ninth", "Tenth",
]

ORDINAL_MAP: Dict[str, int] = {
    "first": 0, "1st": 0, "1": 0, "number one": 0, "pehla": 0, "pahla": 0,
    "second": 1, "2nd": 1, "2": 1, "two": 1, "number two": 1, "dusra": 1, "doosra": 1,
    "third": 2, "3rd": 2, "3": 2, "three": 2, "number three": 2, "tisra": 2, "teesra": 2,
    "fourth": 3, "4th": 3, "4": 3, "four": 3, "number four": 3, "chautha": 3,
    "fifth": 4, "5th": 4, "5": 4, "five": 4, "number five": 4, "paanchva": 4, "panchva": 4,
    "sixth": 5, "6th": 5, "6": 5, "six": 5, "number six": 5, "chhatha": 5, "chhata": 5,
    "seventh": 6, "7th": 6, "7": 6, "seven": 6, "number seven": 6, "saatva": 6, "satva": 6,
    "eighth": 7, "8th": 7, "8": 7, "eight": 7, "number eight": 7, "aathva": 7, "athva": 7,
    "ninth": 8, "9th": 8, "9": 8, "nine": 8, "number nine": 8, "nauva": 8, "nava": 8,
    "tenth": 9, "10th": 9, "10": 9, "ten": 9, "number ten": 9, "dasva": 9, "daswa": 9,
}

ORDINAL_TOKEN_RE = re.compile(
    r"\b(number\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
    r"|first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|sixth|6th"
    r"|seventh|7th|eighth|8th|ninth|9th|tenth|10th"
    r"|two|three|four|five|six|seven|eight|nine|ten"
    r"|pehla|pahla|dusra|doosra|tisra|teesra|chautha|paanchva|panchva"
    r"|chhatha|chhata|saatva|satva|aathva|athva|nauva|nava|dasva|daswa"
    r"|last|aakhri|10|[1-9])\b"
)

HELP_MESSAGE = (
    "Available commands: Say search followed by what you want, like search black running shoes. "
    "Say select first, second, or third to inspect an item. "
    "Say add first to cart, or add the second one to cart. "
    "Say read my cart, remove first from cart, place order, read my notifications, order history, "
    "next for more results, repeat, or stop."
)


def _ord_label(zero_idx: int) -> str:
    if 0 <= zero_idx < len(ORDINAL_NAMES):
        return ORDINAL_NAMES[zero_idx]
    return f"Item {zero_idx + 1}"


def _parse_ordinals(low: str, list_len: int) -> List[int]:
    """Extract ordered 0-based indices (including 'last') from a command transcript."""
    indices: List[int] = []
    for m in ORDINAL_TOKEN_RE.finditer(low):
        tok = re.sub(r"\s+", " ", m.group(1)).strip()
        if tok in ("last", "aakhri"):
            if list_len > 0:
                idx = list_len - 1
                if idx not in indices:
                    indices.append(idx)
            continue
        if tok.startswith("number "):
            rest = tok.split(" ", 1)[1]
            idx = ORDINAL_MAP.get(rest)
            if idx is None and rest.isdigit():
                idx = int(rest) - 1
        else:
            idx = ORDINAL_MAP.get(tok)
            if idx is None and tok.isdigit():
                idx = int(tok) - 1
        if idx is not None and idx not in indices:
            indices.append(idx)
    return indices


class VoiceAssistant:
    """Processes voice transcripts identically to typed search plus voice navigation/cart/order actions."""

    def __init__(self, pipeline: SharedSearchPipeline, store: UserStore):
        self.pipeline = pipeline
        self.store = store

    def _speak_results_slice(self, items: List[Dict[str, Any]], offset: int = 0, prefix: str = "") -> str:
        parts: List[str] = []
        if prefix:
            parts.append(prefix)
        total = len(items)
        if total == 0:
            parts.append("No matching products found. Please try another query.")
            return " ".join(parts)

        chunk = items[offset : offset + 3]
        if not chunk:
            return "No more results. Say select first, or say search for another product."

        if offset == 0:
            parts.append(f"I found {total} product{'s' if total != 1 else ''}.")
        for i, p in enumerate(chunk):
            pos = offset + i
            parts.append(f"{_ord_label(pos)}, Option {pos + 1}: {p['speech_text']}.")

        if offset + len(chunk) < total:
            parts.append("Say 'next' for more, or 'select first' to choose one.")
        else:
            parts.append("Say 'select first' to choose one, or 'add first to cart'.")
        return " ".join(parts)

    def _speak_results(self, res: Dict[str, Any]) -> str:
        prefix_parts: List[str] = []
        if res.get("was_corrected"):
            prefix_parts.append(f"Showing results for {res['corrected_query']}.")
        items = res["products"] if res["exact_match"] else res["similar_products"]
        if not res["exact_match"] and items:
            relaxed = ", ".join(res.get("relaxed_filters") or [])
            prefix_parts.append(
                "No exact match found. Showing similar products"
                + (f" with relaxed {relaxed}." if relaxed else ".")
            )
        return self._speak_results_slice(items, offset=0, prefix=" ".join(prefix_parts))

    def _looks_like_search_query(self, raw: str, low: str) -> bool:
        if re.match(r"^(?:search(?:\s+for)?|find(?:\s+me)?|show(?:\s+me)?|looking\s+for|i\s+want|i\s+need|get\s+me|mujhe|ek|bhaiya)\b", low):
            return True
        sp = self.pipeline.corrector.correct(raw)
        parsed = self.pipeline.extract_filters(sp.corrected)
        if any(parsed["filters"].get(k) is not None for k in ("category", "brand", "colour", "max_price")):
            return True
        tokens = set(re.findall(r"[a-z0-9]+", sp.corrected.lower()))
        if tokens & self.pipeline.lex.descriptor_tokens:
            return True
        return False

    def handle_command(
        self,
        transcript: str,
        user: Optional[Dict[str, Any]],
        state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        raw = (transcript or "").strip()
        low = re.sub(r"\s+", " ", raw.lower()).strip(" .,!?")
        st: Dict[str, Any] = dict(state or {})
        st.setdefault("view", "search")
        st.setdefault("results", [])
        st.setdefault("selected_index", None)
        st.setdefault("selected_product_id", None)
        st.setdefault("selected_size", None)
        st.setdefault("awaiting_size", False)
        st.setdefault("pending_checkout", False)
        st.setdefault("speak_offset", 0)
        st.setdefault("last_spoken", "")

        def reply(action: str, speak_text: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            if action not in ("stop", "repeat") and speak_text:
                st["last_spoken"] = speak_text
            out: Dict[str, Any] = {
                "action": action,
                "transcript": raw,
                "speak_text": speak_text,
                "view": st["view"],
                "state": st,
            }
            if extra:
                out.update(extra)
            return out

        if not raw:
            return reply("noop", "I did not hear anything. Say help to hear available commands.")

        # Priority 1: Stop / Repeat / Help / Next
        if low in ("stop", "stop speaking", "be quiet", "quiet", "mute", "pause", "ruko", "chup"):
            return reply("stop", "")
        if low in ("repeat", "say again", "say that again", "repeat please", "dobara"):
            return reply("repeat", st.get("last_spoken") or "Nothing to repeat yet.")
        if low in ("help", "help me", "commands", "what can i say", "madad"):
            return reply("help", HELP_MESSAGE)
        if low in ("next", "continue", "more", "more results", "next results", "aage"):
            items = st.get("results") or []
            if not items:
                return reply("next", st.get("last_spoken") or "No results loaded yet. Say search followed by a product.")
            next_off = int(st.get("speak_offset", 0)) + 3
            if next_off < len(items):
                st["speak_offset"] = next_off
                return reply("next", self._speak_results_slice(items, offset=next_off))
            return reply("next", "No more results. Say select first, or say search for something else.")

        # Priority 2: Pending checkout yes/no confirmation
        if st.get("pending_checkout"):
            if re.fullmatch(r"(?:yes|yeah|yep|confirm|sure|ok|okay|go ahead|place it|place order|haan|ha|ji|kar do)", low):
                if not user:
                    st["pending_checkout"] = False
                    return reply("auth_required", "Please log in first to place an order.")
                try:
                    order = self.store.checkout(user["id"])
                    cart = self.store.get_cart(user["id"])
                    notifs = self.store.list_notifications(user["id"])
                    st["pending_checkout"] = False
                    st["view"] = "orders"
                    msg = (
                        f"Order placed. Your order number is {order['order_id']} "
                        f"for {order['total_price']} rupees."
                    )
                    return reply(
                        "order_placed",
                        msg,
                        {"order": order, "cart": cart, "notifications": notifs},
                    )
                except ValueError as exc:
                    st["pending_checkout"] = False
                    return reply("error", str(exc))
            if re.fullmatch(r"(?:no|nope|cancel|stop|wait|don't|do not|nahi|mat)", low):
                st["pending_checkout"] = False
                return reply("checkout_cancelled", "Order cancelled. Your items remain in your cart.")

        # Priority 3: Ordinal selection ("select the second one", "choose option 1", "open last")
        if re.search(r"\b(?:select|choose|pick|open|option|number)\b", low) and "add" not in low and "remove" not in low:
            if not st["results"]:
                return reply("error", "No search results yet. Say search followed by a product name.")
            indices = _parse_ordinals(low, len(st["results"]))
            if indices:
                idx = indices[0]
                if 0 <= idx < len(st["results"]):
                    card = st["results"][idx]
                    st["selected_index"] = idx
                    st["selected_product_id"] = card["product_id"]
                    st["selected_size"] = card.get("selected_size", "")
                    st["view"] = "search"
                    sizes = card.get("sizes") or []
                    if len(sizes) > 1:
                        st["awaiting_size"] = True
                        size_hint = f"Which size? Available sizes are {', '.join(sizes)}."
                    elif len(sizes) == 1:
                        st["awaiting_size"] = False
                        size_hint = f"Size {sizes[0]}. Say add this to cart."
                    else:
                        st["awaiting_size"] = False
                        size_hint = "Say add this to cart."
                    return reply(
                        "select_product",
                        f"Selected {_ord_label(idx).lower()} item: {card['speech_text']}. {size_hint}",
                        {"selected_product": card},
                    )
                return reply("error", f"Selection out of range. There are {len(st['results'])} results.")

        # Priority 4: Size answer when awaiting size or refining selected product size
        if st.get("selected_index") is not None and st["results"] and "add" not in low and "remove" not in low and "cart" not in low and "order" not in low:
            parsed = self.pipeline.extract_filters(low)
            chosen_size = parsed["filters"].get("size")
            if not chosen_size and st.get("awaiting_size"):
                # Allow bare number/size reply like "9" or "M"
                bare = low.replace("size", "").strip().upper()
                card = st["results"][st["selected_index"]]
                if bare in [s.upper() for s in (card.get("sizes") or [])]:
                    chosen_size = bare
            if chosen_size and not parsed["filters"].get("category") and not parsed["filters"].get("colour"):
                card = st["results"][st["selected_index"]]
                match_var = next(
                    (v for v in card.get("variants", []) if v["size"].upper() == chosen_size.upper()),
                    None,
                )
                if match_var:
                    st["selected_product_id"] = match_var["product_id"]
                    st["selected_size"] = match_var["size"]
                    st["awaiting_size"] = False
                    return reply(
                        "select_size",
                        f"Selected size {match_var['size']} for {card['title']}. Say add this to cart.",
                        {"selected_product": card, "selected_product_id": match_var["product_id"]},
                    )
                avail = ", ".join(card.get("sizes") or []) or "one size"
                return reply(
                    "error",
                    f"Size {chosen_size} is not available for {card['title']}. Available sizes are {avail}.",
                )

        # Priority 5: Remove from cart by ordinal ("remove second from cart", "remove 1st from cart")
        if re.search(r"\b(?:remove|delete)\b", low) and "cart" in low:
            if not user:
                return reply("auth_required", "Please log in to manage your cart.")
            cart = self.store.get_cart(user["id"])
            items = cart["items"]
            if not items:
                return reply("error", "Your cart is already empty.", {"cart": cart})
            indices = _parse_ordinals(low, len(items))
            idx = indices[0] if indices else 0
            if not (0 <= idx < len(items)):
                return reply("error", f"Cannot remove item {idx + 1}; your cart has {len(items)} item(s).")
            target = items[idx]
            new_cart = self.store.remove_cart_item(user["id"], target["cart_item_id"])
            return reply(
                "removed_from_cart",
                f"Removed {target['title']} from your cart. Your cart has {new_cart['total_quantity']} item(s), total {new_cart['total_price']} rupees.",
                {"cart": new_cart},
            )

        # Priority 6: Add to cart ("add the second one to cart", "add first and third", "add this to cart")
        if re.search(r"\b(?:add|buy)\b", low) and ("cart" in low or "this" in low or "it" in low or _parse_ordinals(low, len(st["results"]))):
            if not user:
                return reply("auth_required", "Please log in first to add items to your cart.")
            indices = _parse_ordinals(low, len(st["results"])) if st["results"] else []
            targets: List[Dict[str, Any]] = []

            if indices:
                for idx in indices:
                    if not (0 <= idx < len(st["results"])):
                        return reply("error", f"Option {idx + 1} is out of range. There are {len(st['results'])} results.")
                    card = st["results"][idx]
                    st["selected_index"] = idx
                    st["selected_product_id"] = card["product_id"]
                    st["selected_size"] = card.get("selected_size", "")
                    targets.append({"pid": card["product_id"], "card": card, "size": card.get("selected_size", "")})
            else:
                pid = st.get("selected_product_id")
                card = None
                if not pid and len(st["results"]) == 1:
                    card = st["results"][0]
                    st["selected_index"] = 0
                    pid = card["product_id"]
                    st["selected_product_id"] = pid
                    st["selected_size"] = card.get("selected_size", "")
                elif st.get("selected_index") is not None and st["selected_index"] < len(st["results"]):
                    card = st["results"][st["selected_index"]]
                if not pid:
                    return reply("error", "No product selected yet. Say select first, or add the first one to cart.")
                targets.append({"pid": pid, "card": card, "size": st.get("selected_size", "")})

            added_descs: List[str] = []
            cart = None
            last_card = None
            for t in targets:
                try:
                    cart = self.store.add_to_cart(user["id"], t["pid"], quantity=1)
                except ValueError as exc:
                    return reply("error", str(exc))
                c = t["card"]
                last_card = c
                title = c["title"] if c else t["pid"]
                sz_part = f", size {t['size']}" if t["size"] else ""
                price_part = f", {c['price']} rupees" if c else ""
                added_descs.append(f"{title}{sz_part}{price_part}")

            st["awaiting_size"] = False
            return reply(
                "added_to_cart",
                f"Added {' and '.join(added_descs)}. Your cart has {cart['total_quantity']} item{'s' if cart['total_quantity'] != 1 else ''}, total {cart['total_price']} rupees.",
                {"cart": cart, "selected_product": last_card},
            )

        # Priority 7: Read / Go to Cart
        if any(p in low for p in ("go to cart", "open cart", "show cart", "view cart", "my cart", "read my cart", "read cart")) or low == "cart":
            if not user:
                return reply("auth_required", "Please log in to view your cart.")
            cart = self.store.get_cart(user["id"])
            st["view"] = "cart"
            if not cart["items"]:
                return reply("navigate_cart", "Your cart is currently empty.", {"cart": cart})
            items_txt = " ".join(
                f"{_ord_label(i)}: {it['quantity']} {it['title']}"
                + (f", size {it['size']}" if it["size"] else "")
                + f", {it['price']} rupees."
                for i, it in enumerate(cart["items"])
            )
            return reply(
                "navigate_cart",
                f"Your cart has {cart['total_quantity']} item(s). {items_txt} Total is {cart['total_price']} rupees. Say place order to checkout.",
                {"cart": cart},
            )

        # Priority 8: Place order / Checkout (reads cart items in order + asks yes/no)
        if any(p in low for p in ("place order", "place the order", "place my order", "checkout", "check out", "order now", "confirm order", "order kar do")):
            if not user:
                return reply("auth_required", "Please log in first to place an order.")
            cart = self.store.get_cart(user["id"])
            if not cart["items"]:
                return reply("error", "Your cart is empty. Search for an item and say add first to cart.")
            st["pending_checkout"] = True
            st["view"] = "cart"
            items_txt = " ".join(
                f"{_ord_label(i)}: {it['quantity']} {it['title']}"
                + (f", size {it['size']}" if it["size"] else "")
                + f", {it['price']} rupees."
                for i, it in enumerate(cart["items"])
            )
            return reply(
                "confirm_checkout",
                f"Your cart has {cart['total_quantity']} item(s). {items_txt} Total is {cart['total_price']} rupees. Say yes to confirm your order, or no to cancel.",
                {"cart": cart},
            )

        # Priority 9: Other navigation
        if any(p in low for p in ("notification", "notifications", "alerts", "messages")):
            if not user:
                return reply("auth_required", "Please log in to read your notifications.")
            notifs = self.store.list_notifications(user["id"])
            st["view"] = "notifications"
            lst = notifs["notifications"]
            if not lst:
                return reply("navigate_notifications", "You have no notifications.", {"notifications": notifs})
            spoken = " ".join(f"Notification {i}: {n['title']}. {n['message']}" for i, n in enumerate(lst[:5], 1))
            return reply(
                "navigate_notifications",
                f"You have {notifs['unread_count']} unread notification(s). {spoken}",
                {"notifications": notifs},
            )

        if any(p in low for p in ("order history", "my orders", "show orders", "view orders", "go to orders")) or low == "orders":
            if not user:
                return reply("auth_required", "Please log in to view your orders.")
            orders = self.store.list_orders(user["id"])
            st["view"] = "orders"
            if not orders:
                return reply("navigate_orders", "You have not placed any orders yet.", {"orders": orders})
            spoken = " ".join(
                f"Order {o['order_id']}, {o['total_price']} rupees, status {o['status']}."
                for o in orders[:3]
            )
            return reply("navigate_orders", f"You have {len(orders)} order(s). {spoken}", {"orders": orders})

        if any(p in low for p in ("go to search", "back to search", "open search", "new search")):
            st["view"] = "search"
            return reply("navigate_search", "Search page ready. What product are you looking for?")

        # Priority 10: Search or Unrecognised input
        if not self._looks_like_search_query(raw, low):
            return reply("unrecognised", "Sorry, I did not understand. Say help to hear what you can say.")

        clean_q = re.sub(r"^(?:search for|search|find me|find|show me|show)\s+", "", raw, flags=re.IGNORECASE).strip()
        uid = user["id"] if user else None
        search_res = self.pipeline.search(query=clean_q or raw, source="voice", user_id=uid)
        items = search_res["products"] if search_res["exact_match"] else search_res["similar_products"]
        st["view"] = "search"
        st["results"] = items
        st["speak_offset"] = 0
        st["awaiting_size"] = False
        st["pending_checkout"] = False
        if len(items) == 1:
            st["selected_index"] = 0
            st["selected_product_id"] = items[0]["product_id"]
            st["selected_size"] = items[0].get("selected_size", "")
        else:
            st["selected_index"] = None
            st["selected_product_id"] = None
            st["selected_size"] = None

        spoken = self._speak_results(search_res)
        return reply("search_results", spoken, {"search": search_res})
