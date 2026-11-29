"""Stage 5 tests: photo search (3 categories/colours + bad/unrecognised) and restock notifications."""
import io
import secrets
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from starlette.datastructures import UploadFile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import (
    AdminStockToggleBody,
    AuthRegisterBody,
    RestockBody,
    SearchBody,
    VoiceCommandBody,
    api_admin_stock,
    api_admin_stock_toggle,
    api_notifications,
    api_restock_list,
    api_restock_unsubscribe,
    api_voice_command,
    app,
    auth_register,
    get_product,
    photo_search_endpoint,
    pipeline,
    search_post,
)


def _make_shoe_png(rgb=(28, 30, 36)) -> bytes:
    """Draw a horizontal wedge running-shoe silhouette on light studio background."""
    im = Image.new("RGB", (240, 180), (245, 247, 250))
    d = ImageDraw.Draw(im)
    # Tapered wedge shoe: higher heel at left, flat toe at right -> aspect >= 1.5, top_bot_ratio < 0.72
    d.polygon([(30, 128), (36, 76), (78, 76), (112, 102), (212, 114), (216, 134), (30, 134)], fill=rgb)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_backpack_png(rgb=(28, 48, 88)) -> bytes:
    """Draw a square-ish high-fill backpack silhouette."""
    im = Image.new("RGB", (200, 200), (245, 247, 250))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([(48, 42), (152, 162)], radius=18, fill=rgb)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_jeans_png(rgb=(46, 110, 214)) -> bytes:
    """Draw a tall two-legged trousers/jeans silhouette."""
    im = Image.new("RGB", (200, 240), (245, 247, 250))
    d = ImageDraw.Draw(im)
    d.rectangle([(58, 22), (142, 92)], fill=rgb)
    d.rectangle([(58, 92), (88, 218)], fill=rgb)
    d.rectangle([(112, 92), (142, 218)], fill=rgb)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


class TestStage5PhotoAndRestock(unittest.TestCase):
    def test_photo_search_three_categories_and_colours(self):
        # 1. Black running shoes PNG
        res1 = pipeline.photo_search(_make_shoe_png((25, 27, 32)), filename="shoe.png", content_type="image/png")
        self.assertTrue(res1["recognised"])
        self.assertEqual(res1["detected_colour"], "black")
        self.assertEqual(res1["detected_category"], "running shoes")
        self.assertGreaterEqual(len(res1["products"]), 1)
        self.assertIn("I see a black running shoes", res1["speak_text"])
        for p in res1["products"]:
            self.assertEqual(p["category"], "running shoes")
            self.assertEqual(p["colour"], "black")

        # 2. Navy backpack PNG
        res2 = pipeline.photo_search(_make_backpack_png((26, 46, 86)), filename="pack.png", content_type="image/png")
        self.assertTrue(res2["recognised"])
        self.assertEqual(res2["detected_colour"], "navy")
        self.assertEqual(res2["detected_category"], "backpacks")
        self.assertGreaterEqual(len(res2["products"]), 1)
        self.assertIn("I see a navy backpacks", res2["speak_text"])

        # 3. Blue jeans PNG
        res3 = pipeline.photo_search(_make_jeans_png((45, 110, 214)), filename="jeans.png", content_type="image/png")
        self.assertTrue(res3["recognised"])
        self.assertEqual(res3["detected_colour"], "blue")
        self.assertEqual(res3["detected_category"], "jeans")
        self.assertGreaterEqual(len(res3["products"]), 1)

        # 4. Also test UploadFile via /api/photo-search endpoint with a red SVG from images/
        red_svg = next((ROOT / "images" / "t_shirts").glob("*.svg"))
        # Find one with red in filename or content
        for p in (ROOT / "images").rglob("*.svg"):
            txt = p.read_text(encoding="utf-8")
            if "Red ·" in txt:
                red_svg = p
                break
        up = UploadFile(file=io.BytesIO(red_svg.read_bytes()), filename=red_svg.name)
        ep_res = photo_search_endpoint(file=up, limit=10, authorization=None, x_auth_token=None)
        self.assertTrue(ep_res["recognised"])
        self.assertEqual(ep_res["detected_colour"], "red")
        self.assertGreaterEqual(len(ep_res["products"]), 1)

    def test_photo_search_colour_fallback_and_bad_images(self):
        # Gold running shoes -> no gold running shoes in catalogue, falls back to running shoes
        res_gold = pipeline.photo_search(_make_shoe_png((207, 162, 54)), filename="gold.png", content_type="image/png")
        self.assertTrue(res_gold["recognised"])
        self.assertEqual(res_gold["detected_category"], "running shoes")
        self.assertTrue(res_gold["colour_fallback"])
        self.assertGreaterEqual(len(res_gold["products"]), 1)

        # Bad/corrupt bytes
        bad = pipeline.photo_search(b"not-a-valid-image-at-all-1234567890", filename="bad.png")
        self.assertFalse(bad["recognised"])
        self.assertIn("Could not decode", bad["speak_text"])

        # Blank uniform image
        blank_buf = io.BytesIO()
        Image.new("RGB", (100, 100), (255, 255, 255)).save(blank_buf, format="PNG")
        blank = pipeline.photo_search(blank_buf.getvalue(), filename="blank.png")
        self.assertFalse(blank["recognised"])
        self.assertIn("could not recognise", blank["speak_text"].lower())

    def test_subscribe_then_restock_notifications_normal_and_accessibility(self):
        suf = secrets.token_hex(4)
        u_norm = auth_register(AuthRegisterBody(username=f"rs_norm_{suf}", password="pw1", interface_type="normal"))
        u_acc = auth_register(AuthRegisterBody(username=f"rs_acc_{suf}", password="pw1", interface_type="accessibility"))
        u_optout = auth_register(AuthRegisterBody(username=f"rs_opt_{suf}", password="pw1", interface_type="normal"))
        u_other = auth_register(AuthRegisterBody(username=f"rs_oth_{suf}", password="pw1", interface_type="normal"))

        h_norm = f"Bearer {u_norm['token']}"
        h_acc = f"Bearer {u_acc['token']}"
        h_opt = f"Bearer {u_optout['token']}"
        h_oth = f"Bearer {u_other['token']}"

        # Mark P0010 (Kudova Tempo 5 Running Shoes, Blue, size 6) out of stock
        target_pid = "P0010"
        api_admin_stock_toggle(AdminStockToggleBody(product_id=target_pid, in_stock=False, quantity=0))

        try:
            # 1. Normal user searches -> sees Out of stock + auto-subscribed
            s_res = search_post(
                SearchBody(query="Kudova blue running shoes size 6", source="typed"),
                authorization=h_norm,
                x_auth_token=None,
            )
            self.assertIn(target_pid, s_res["newly_subscribed"])
            tempo_card = next(p for p in s_res["products"] if p["product_id"] == target_pid)
            self.assertFalse(tempo_card["in_stock"])
            self.assertTrue(tempo_card["subscribed"])

            # 2. Accessibility user opens /api/product/P0010 -> auto-subscribed
            p_res = get_product(target_pid, authorization=h_acc, x_auth_token=None)
            self.assertFalse(p_res["in_stock"])
            self.assertIn(target_pid, p_res["newly_subscribed"])

            # 3. Opt-out user searches (auto-subscribed) then opts out
            search_post(
                SearchBody(query="Kudova blue running shoes size 6", source="typed"),
                authorization=h_opt,
                x_auth_token=None,
            )
            self.assertIn(target_pid, api_restock_list(authorization=h_opt, x_auth_token=None)["subscriptions"])
            api_restock_unsubscribe(RestockBody(product_id=target_pid), authorization=h_opt, x_auth_token=None)
            self.assertNotIn(target_pid, api_restock_list(authorization=h_opt, x_auth_token=None)["subscriptions"])

            # 4. Restock P0010 via Admin toggle -> notifies ONLY u_norm and u_acc
            tog = api_admin_stock_toggle(AdminStockToggleBody(product_id=target_pid, in_stock=True, quantity=5))
            self.assertTrue(tog["in_stock"])
            self.assertEqual(set(tog["notified_user_ids"]), {u_norm["user"]["id"], u_acc["user"]["id"]})

            norm_notifs = api_notifications(authorization=h_norm, x_auth_token=None)["notifications"]
            self.assertTrue(any(n["kind"] == "restock" and target_pid in n["message"] for n in norm_notifs))

            acc_notifs = api_notifications(authorization=h_acc, x_auth_token=None)["notifications"]
            self.assertTrue(any(n["kind"] == "restock" and target_pid in n["message"] for n in acc_notifs))

            # Accessibility user hears spoken restock notification via voice command
            voice_notif = api_voice_command(
                VoiceCommandBody(transcript="read my notifications", state={}),
                authorization=h_acc,
                x_auth_token=None,
            )
            self.assertIn("Back in Stock", voice_notif["speak_text"])
            self.assertIn(target_pid, voice_notif["speak_text"])

            # Opt-out and unrelated users received NO restock notifications
            opt_notifs = api_notifications(authorization=h_opt, x_auth_token=None)["notifications"]
            oth_notifs = api_notifications(authorization=h_oth, x_auth_token=None)["notifications"]
            self.assertFalse(any(n["kind"] == "restock" for n in opt_notifs))
            self.assertFalse(any(n["kind"] == "restock" for n in oth_notifs))
        finally:
            # Restore P0010 back to stock so seeded demo state stays clean
            api_admin_stock_toggle(AdminStockToggleBody(product_id=target_pid, in_stock=True, quantity=10))

    def test_stage5_routes_and_ui_elements(self):
        route_paths = {r.path for r in app.routes}
        for p in ("/api/photo-search", "/api/restock/subscribe", "/api/restock/unsubscribe", "/api/admin/stock", "/api/admin/stock/toggle"):
            self.assertIn(p, route_paths)
        admin_items = api_admin_stock(limit=20, only_oos=True)["items"]
        self.assertGreaterEqual(len(admin_items), 1)
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Search by Photo", html)
        self.assertIn("btn-a11y-photo", html)
        self.assertIn("Stock Admin", html)


if __name__ == "__main__":
    unittest.main()
