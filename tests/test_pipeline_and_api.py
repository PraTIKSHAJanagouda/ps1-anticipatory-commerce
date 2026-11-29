"""Stage 2 unit & API tests for the shared search pipeline, spelling, autocomplete, and grouping."""
import sys
import unittest
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import (
    SearchBody,
    app,
    get_product,
    health,
    index,
    pipeline,
    search_get,
    search_post,
    suggest,
)


class TestStage2PipelineAndAPI(unittest.TestCase):
    def test_exact_filter_compliance_and_catalogue_values(self):
        data = search_post(
            SearchBody(query="black Pacevo running shoes size 9 under 4000", source="typed")
        )
        self.assertTrue(data["exact_match"])
        self.assertGreaterEqual(len(data["products"]), 1)
        for p in data["products"]:
            self.assertEqual(p["category"], "running shoes")
            self.assertEqual(p["colour"], "black")
            self.assertEqual(p["brand"], "Pacevo")
            self.assertLessEqual(p["price"], 4000)
            self.assertIn("9", p["sizes"])
        pids = {v["product_id"] for p in data["products"] for v in p["variants"]}
        self.assertIn("P0063", pids)

    def test_typed_and_voice_share_identical_pipeline(self):
        queries = [
            "olive Urbanyx size 6 UK slides not more than seven hundred",
            "maroon size M, oops, XS Tanaro kurta max 1500",
            "mujhe gulabi Mehrin dress XS saadhe teen hazaar tak chahiye",
        ]
        for q in queries:
            r_typed = search_post(SearchBody(query=q, source="typed"))
            r_voice = search_post(SearchBody(query=q, source="voice"))
            self.assertEqual(r_typed["filters"], r_voice["filters"])
            self.assertEqual(r_typed["corrected_query"], r_voice["corrected_query"])
            self.assertEqual(
                [p["product_id"] for p in r_typed["products"]],
                [p["product_id"] for p in r_voice["products"]],
            )

    def test_size_rows_grouped_into_one_card(self):
        res = pipeline.search("Strydo Drift green running shoes")
        self.assertTrue(res["exact_match"])
        drift_cards = [p for p in res["products"] if "Drift" in p["title"]]
        self.assertEqual(len(drift_cards), 1)
        card = drift_cards[0]
        self.assertEqual(card["brand"], "Strydo")
        self.assertEqual(card["colour"], "green")
        self.assertEqual(card["price"], 5599)
        self.assertEqual(card["sizes"], ["7", "8", "9", "10"])
        self.assertEqual([v["product_id"] for v in card["variants"]], ["P0001", "P0002", "P0003", "P0004"])

    def test_spelling_correction_cases_and_no_overcorrection(self):
        cases = [
            ("snekers", "sneakers", "sneakers"),
            ("hodie", "hoodie", "hoodies"),
            ("headfones", "headphones", "headphones"),
            ("blak", "black", None),
            ("Pacvo sneakers", "Pacevo sneakers", "sneakers"),
            ("blak Pacvo snekers size 9", "black Pacevo sneakers size 9", "sneakers"),
        ]
        for raw, expected_corr, expected_cat in cases:
            res = pipeline.search(raw)
            self.assertTrue(res["was_corrected"], f"Expected correction for {raw!r}")
            self.assertEqual(res["corrected_query"].lower(), expected_corr.lower())
            if expected_cat:
                self.assertEqual(res["filters"]["category"], expected_cat)

        valid_queries = [
            "Pacevo black running shoes",
            "Urbanyx olive slides",
            "Loomsy navy jeans",
            "Kesar Loom silk kurta",
            "Strydo joggers",
            "Audora wireless headphones",
        ]
        for q in valid_queries:
            res = pipeline.search(q)
            self.assertFalse(res["was_corrected"], f"Over-corrected valid query {q!r}: {res['corrections']}")

        raw_res = pipeline.search("snekers", use_spelling=False)
        self.assertFalse(raw_res["was_corrected"])
        self.assertEqual(raw_res["corrected_query"], "snekers")

    def test_autocomplete_suggestions(self):
        cases = [
            ("sne", "sneakers"),
            ("run", "running shoes"),
            ("blk", "black"),
            ("Pace", "Pacevo"),
            ("kur", "kurtas"),
            ("head", "headphones"),
            ("black run", "black running shoes"),
        ]
        for q, expected_top in cases:
            res = suggest(q=q, limit=8)
            suggs = [s["text"] for s in res["suggestions"]]
            self.assertTrue(suggs, f"No suggestions for {q!r}")
            self.assertEqual(
                suggs[0].lower(),
                expected_top.lower(),
                f"For {q!r}, expected top suggestion {expected_top!r}, got {suggs[:3]}",
            )

    def test_hindi_english_code_mixed_queries(self):
        cases = [
            ("mujhe gulabi Mehrin dress XS saadhe teen hazaar tak chahiye", "dresses", "pink", "Mehrin", 3500, "XS"),
            ("ek Carrafel navy blue backpack below 1500 chahiye", "backpacks", "navy", "Carrafel", 1500, None),
            ("bhaiya, dikhao olive Urbanyx jacket size S dhai hazaar tak", "jackets", "olive", "Urbanyx", 2500, "S"),
            ("mujhe laal t shirt large Loomsy ka dikhao na", "t-shirts", "red", "Loomsy", None, "L"),
            ("mere liye blue jogging shoes budget Rs. 4000, das number", "running shoes", "blue", None, 4000, "10"),
        ]
        for q, cat, col, brand, max_p, sz in cases:
            res = pipeline.search(q, source="voice")
            self.assertTrue(res["exact_match"], f"Expected exact match for {q!r}")
            self.assertEqual(res["filters"]["category"], cat)
            self.assertEqual(res["filters"]["colour"], col)
            self.assertEqual(res["filters"]["brand"], brand)
            self.assertEqual(res["filters"]["max_price"], max_p)
            self.assertEqual(res["filters"]["size"], sz)
            for p in res["products"]:
                self.assertEqual(p["category"], cat)
                self.assertEqual(p["colour"], col)
                if brand:
                    self.assertEqual(p["brand"], brand)
                if max_p is not None:
                    self.assertLessEqual(p["price"], max_p)
                if sz is not None:
                    self.assertIn(sz, p["sizes"])

    def test_correction_and_late_constraint_transcripts(self):
        r1 = pipeline.search("Loomsy black, no wait, white sneakers size 8", source="voice")
        self.assertEqual(r1["filters"]["colour"], "white")
        if r1["exact_match"]:
            for p in r1["products"]:
                self.assertEqual(p["colour"], "white")

        r2 = pipeline.search("Strydo navy running sneakers size 9, sorry, I meant size ten", source="voice")
        self.assertEqual(r2["filters"]["size"], "10")
        self.assertTrue(r2["exact_match"])
        for p in r2["products"]:
            self.assertIn("10", p["sizes"])

    def test_no_exact_match_relaxes_least_important_filter_to_similar(self):
        res = pipeline.search("Strydo navy running shoes size 9 under 100")
        self.assertFalse(res["exact_match"])
        self.assertEqual(res["products"], [])
        self.assertGreaterEqual(len(res["similar_products"]), 1)
        self.assertEqual(res["relaxed_filters"], ["max_price"])
        for p in res["similar_products"]:
            self.assertTrue(p["is_similar"])
            self.assertEqual(p["category"], "running shoes")
            self.assertEqual(p["brand"], "Strydo")
            self.assertEqual(p["colour"], "navy")

    def test_product_detail_and_api_routes(self):
        self.assertEqual(health(), {"status": "ok"})
        route_paths = {r.path for r in app.routes}
        for required in ("/api/search", "/api/suggest", "/api/product/{product_id}", "/"):
            self.assertIn(required, route_paths)

        item = get_product("P0001")
        self.assertEqual(item["product_id"], "P0001")
        self.assertEqual(item["brand"], "Strydo")
        self.assertEqual(item["price"], 5599)
        self.assertIn("9", item["sizes"])
        self.assertTrue(item["use"].startswith("Used for:"))
        self.assertTrue(item["image_url"].startswith("/images/"))
        self.assertIn("Strydo Drift Running Shoes", item["image_alt"])
        self.assertIn("5599 rupees", item["speech_text"])

        with self.assertRaises(HTTPException) as ctx:
            get_product("P9999")
        self.assertEqual(ctx.exception.status_code, 404)

        r_get = search_get(q="Pacevo black sneakers", source="typed", use_spelling=True, limit=24)
        self.assertTrue(r_get["exact_match"])
        first = r_get["products"][0]
        self.assertTrue(first["use"].startswith("Used for:"))
        self.assertTrue(first["image_url"].startswith("/images/"))
        self.assertIn(first["colour"], first["image_alt"].lower())
        self.assertIn("rupees", first["speech_text"])

        resp_html = index()
        self.assertTrue(Path(resp_html.path).exists())

    def test_stage3_images_and_uses_coverage(self):
        all_cards = pipeline.search("", limit=500)["products"]
        self.assertEqual(len(all_cards), 416)
        urls = [c["image_url"] for c in all_cards]
        self.assertEqual(len(set(urls)), 416)
        for c in all_cards:
            self.assertTrue(c["use"].startswith("Used for:"))
            self.assertTrue((ROOT / c["image_url"].lstrip("/")).exists())
            self.assertTrue(c["speech_text"])
            self.assertIn(c["category"], c["image_alt"].lower())


if __name__ == "__main__":
    unittest.main()
