"""ONE shared search pipeline for both typed queries and voice transcripts."""
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.autocomplete import AutocompleteEngine
from backend.db import CatalogueDB, DEFAULT_CSV_PATH, DEFAULT_DB_PATH
from backend.photo_search import recognise_photo
from backend.spelling import SpellingCorrector
from lexicon import CatalogueLexicon
from parser import FILTER_KEYS, IncrementalParser

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_IMAGES_MAP = ROOT_DIR / "images_map.json"
DEFAULT_USES_PATH = ROOT_DIR / "uses.json"


def product_key(title: str, colour: str) -> str:
    return f"{title.strip()}||{colour.strip().lower()}"


def normalise_query(text: str) -> str:
    """Normalise whitespace, unicode punctuation, and attached currency symbols."""
    s = (text or "").strip()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"\s+", " ", s)
    return s


class SharedSearchPipeline:
    """Shared pipeline: normalise -> spelling correction -> filter extraction -> search -> ranking -> grouping."""

    def __init__(
        self,
        csv_path: Path = DEFAULT_CSV_PATH,
        db_path: Path = DEFAULT_DB_PATH,
        images_map_path: Path = DEFAULT_IMAGES_MAP,
        uses_path: Path = DEFAULT_USES_PATH,
        store: Optional[Any] = None,
    ):
        self.lex = CatalogueLexicon(csv_path)
        self.db = CatalogueDB(db_path=db_path, csv_path=csv_path)
        self.corrector = SpellingCorrector(self.lex)
        self.autocomplete = AutocompleteEngine(self.lex, self.db)
        self.store = store
        self.images_map: Dict[str, Dict[str, Any]] = (
            json.loads(images_map_path.read_text(encoding="utf-8"))
            if images_map_path.exists()
            else {}
        )
        self.uses_map: Dict[str, str] = (
            json.loads(uses_path.read_text(encoding="utf-8"))
            if uses_path.exists()
            else {}
        )

    def _enrich_product(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Attach image_url, image_alt, use, and speech_text from prebuilt JSON maps."""
        key = product_key(item["title"], item["colour"])
        img_info = self.images_map.get(key, {})
        use_text = self.uses_map.get(key) or f"Used for: everyday {item['category']}"

        sizes = [s for s in (item.get("sizes") or []) if s]
        sizes_phrase = f"available sizes {', '.join(sizes)}" if sizes else "one size"
        speech_text = (
            f"{item['title']}, {use_text}, {item['price']} rupees, "
            f"{item['colour']}, {sizes_phrase}"
        )

        item["use"] = use_text
        item["image_url"] = img_info.get("url", "")
        item["image_alt"] = img_info.get(
            "alt", f"{item['title']}, {item['colour']} {item['category']}"
        )
        item["speech_text"] = speech_text
        return item

    def _attach_stock_and_alerts(
        self,
        items: List[Dict[str, Any]],
        user_id: Optional[int],
        auto_subscribe: bool = False,
    ) -> List[str]:
        """Attach per-variant stock status and auto-subscribe user for out-of-stock items."""
        if not self.store or not items:
            for item in items:
                item.setdefault("in_stock", True)
                item.setdefault("all_out_of_stock", False)
                item.setdefault("any_out_of_stock", False)
                item.setdefault("oos_product_ids", [])
                item.setdefault("subscribed", False)
            return []

        all_pids: List[str] = []
        for item in items:
            all_pids.append(item["product_id"])
            for v in item.get("variants") or []:
                all_pids.append(v["product_id"])

        stock_map = self.store.get_stock_map(all_pids)
        oos_pids: List[str] = []

        for item in items:
            variants = item.get("variants") or [{"product_id": item["product_id"], "size": item.get("selected_size", "")}]
            item_oos_pids: List[str] = []
            any_in = False
            for v in variants:
                st = stock_map.get(v["product_id"], {"in_stock": True, "quantity": 10})
                v["in_stock"] = st["in_stock"]
                v["quantity"] = st["quantity"]
                if st["in_stock"]:
                    any_in = True
                else:
                    item_oos_pids.append(v["product_id"])
                    oos_pids.append(v["product_id"])

            rep_st = stock_map.get(item["product_id"], {"in_stock": True, "quantity": 10})
            item["in_stock"] = rep_st["in_stock"]
            item["quantity"] = rep_st["quantity"]
            item["any_in_stock"] = any_in
            item["any_out_of_stock"] = len(item_oos_pids) > 0
            item["all_out_of_stock"] = not any_in
            item["oos_product_ids"] = item_oos_pids
            if not item["in_stock"]:
                item["speech_text"] = f"{item['speech_text']}, currently out of stock"

        newly_subscribed: List[str] = []
        if user_id is not None and auto_subscribe and oos_pids:
            newly_subscribed = self.store.auto_subscribe_if_oos(user_id, oos_pids)

        sub_map = self.store.get_user_subscriptions(user_id) if user_id is not None else {}
        for item in items:
            for v in item.get("variants") or []:
                v["subscribed"] = bool(sub_map.get(v["product_id"], False))
            item["subscribed"] = any(bool(sub_map.get(pid, False)) for pid in item["oos_product_ids"])

        return newly_subscribed

    def extract_filters(self, text: str) -> Dict[str, Any]:
        """Reuse Stage 1 IncrementalParser over the full query/transcript."""
        parser = IncrementalParser(self.lex)
        state = None
        for word in text.split():
            state = parser.step(word)
        if state is None:
            return {
                "filters": {k: None for k in FILTER_KEYS},
                "filter_confidences": {k: 0.0 for k in FILTER_KEYS},
                "confidence": 0.0,
                "query_tokens": [],
            }
        return {
            "filters": dict(state.filters),
            "filter_confidences": dict(state.filter_confidences),
            "confidence": state.overall_confidence,
            "query_tokens": list(state.query_tokens),
        }

    @staticmethod
    def _filter_rows_by_keywords(rows: List[Dict[str, Any]], query_tokens: List[str]) -> List[Dict[str, Any]]:
        if not query_tokens:
            return rows
        qset = {t.lower() for t in query_tokens if t}
        matched = []
        for r in rows:
            hay = set(re.findall(r"[a-z0-9]+", f"{r['title']} {r['brand']} {r['category']} {r['colour']} {r['description']}".lower()))
            if qset & hay:
                matched.append(r)
        return matched

    def _find_similar(
        self,
        filters: Dict[str, Any],
        query_tokens: List[str],
        limit: int,
    ) -> tuple:
        """Relax the least important filter(s) first to produce closest alternatives."""
        active_order = [f for f in ("max_price", "brand", "size", "colour", "category") if filters.get(f) is not None]
        target_budget = filters.get("max_price")

        # 1. Try relaxing one filter at a time (least important first)
        for drop in active_order:
            relaxed = dict(filters)
            relaxed[drop] = None
            rows = self.db.query_rows(relaxed)
            if all(relaxed.get(k) is None for k in FILTER_KEYS):
                rows = self._filter_rows_by_keywords(rows, query_tokens)
            if rows:
                cards = self.db.group_and_rank(
                    rows,
                    query_tokens=query_tokens,
                    target_budget=target_budget,
                    is_similar=True,
                    relaxed_filters=[drop],
                    limit=limit,
                )
                return cards, [drop]

        # 2. Try relaxing pairs of least important filters
        pairs = [
            ("max_price", "brand"),
            ("max_price", "size"),
            ("brand", "size"),
            ("max_price", "colour"),
            ("brand", "colour"),
            ("size", "colour"),
        ]
        for f1, f2 in pairs:
            if filters.get(f1) is None and filters.get(f2) is None:
                continue
            relaxed = dict(filters)
            dropped = []
            for f in (f1, f2):
                if relaxed.get(f) is not None:
                    relaxed[f] = None
                    dropped.append(f)
            rows = self.db.query_rows(relaxed)
            if all(relaxed.get(k) is None for k in FILTER_KEYS):
                rows = self._filter_rows_by_keywords(rows, query_tokens)
            if rows:
                cards = self.db.group_and_rank(
                    rows,
                    query_tokens=query_tokens,
                    target_budget=target_budget,
                    is_similar=True,
                    relaxed_filters=dropped,
                    limit=limit,
                )
                return cards, dropped

        # 3. Last resort: keep category only or keyword match
        if filters.get("category") is not None:
            cat_only = {k: (filters["category"] if k == "category" else None) for k in FILTER_KEYS}
            rows = self.db.query_rows(cat_only)
            if rows:
                dropped = [k for k in FILTER_KEYS if k != "category" and filters.get(k) is not None]
                cards = self.db.group_and_rank(
                    rows,
                    query_tokens=query_tokens,
                    target_budget=target_budget,
                    is_similar=True,
                    relaxed_filters=dropped,
                    limit=limit,
                )
                return cards, dropped

        return [], []

    def search(
        self,
        query: str,
        source: str = "typed",
        use_spelling: bool = True,
        limit: int = 24,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run the unified pipeline for typed queries, voice transcripts, and photo queries."""
        norm = normalise_query(query)
        if use_spelling:
            sp = self.corrector.correct(norm)
            corrected = sp.corrected
            was_corrected = sp.was_corrected
            corrections = sp.corrections
        else:
            corrected = norm
            was_corrected = False
            corrections = []

        parsed = self.extract_filters(corrected)
        filters = parsed["filters"]
        query_tokens = parsed["query_tokens"]

        has_any_filter = any(filters.get(k) is not None for k in FILTER_KEYS)
        rows = self.db.query_rows(filters)
        if not has_any_filter and query_tokens:
            rows = self._filter_rows_by_keywords(rows, query_tokens)
        elif not has_any_filter and not norm:
            # Empty query: show top catalogue cards
            pass

        if rows:
            products = [
                self._enrich_product(c)
                for c in self.db.group_and_rank(
                    rows,
                    query_tokens=query_tokens,
                    is_similar=False,
                    relaxed_filters=[],
                    limit=limit,
                )
            ]
            newly_sub = self._attach_stock_and_alerts(products, user_id=user_id, auto_subscribe=bool(norm))
            return {
                "source": source,
                "original_query": norm,
                "corrected_query": corrected,
                "was_corrected": was_corrected,
                "corrections": corrections,
                "filters": filters,
                "filter_confidences": parsed["filter_confidences"],
                "confidence": parsed["confidence"],
                "exact_match": True,
                "message": f"Found {len(products)} matching product(s).",
                "count": len(products),
                "products": products,
                "similar_products": [],
                "relaxed_filters": [],
                "newly_subscribed": newly_sub,
            }

        similar, relaxed = self._find_similar(filters, query_tokens, limit=min(limit, 12))
        similar = [self._enrich_product(c) for c in similar]
        newly_sub = self._attach_stock_and_alerts(similar, user_id=user_id, auto_subscribe=False)
        return {
            "source": source,
            "original_query": norm,
            "corrected_query": corrected,
            "was_corrected": was_corrected,
            "corrections": corrections,
            "filters": filters,
            "filter_confidences": parsed["filter_confidences"],
            "confidence": parsed["confidence"],
            "exact_match": False,
            "message": (
                f"No exact match found. Showing similar products (relaxed: {', '.join(relaxed)})."
                if similar
                else "No matching products found."
            ),
            "count": 0,
            "products": [],
            "similar_products": similar,
            "relaxed_filters": relaxed,
            "newly_subscribed": newly_sub,
        }

    def photo_search(
        self,
        raw_bytes: bytes,
        filename: str = "",
        content_type: str = "",
        user_id: Optional[int] = None,
        limit: int = 24,
    ) -> Dict[str, Any]:
        """Recognise category + colour from an uploaded photo and run the shared search pipeline."""
        rec = recognise_photo(raw_bytes, filename=filename, content_type=content_type)
        if not rec.recognised or not rec.category:
            err = rec.error or "Could not recognise this image. Please try a clearer product photo."
            return {
                "recognised": False,
                "detected_category": None,
                "detected_colour": None,
                "confidence": 0.0,
                "method": rec.method,
                "colour_fallback": False,
                "speak_text": err,
                "message": err,
                "exact_match": False,
                "count": 0,
                "products": [],
                "similar_products": [],
                "filters": {k: None for k in FILTER_KEYS},
                "relaxed_filters": [],
                "newly_subscribed": [],
            }

        cat = rec.category
        col = rec.colour
        colour_fallback = False
        query_str = f"{col} {cat}" if col else cat
        res = self.search(query_str, source="photo", use_spelling=False, limit=limit, user_id=user_id)

        if not res["exact_match"] and col:
            # Fall back to category-only if no exact colour matches exist
            cat_res = self.search(cat, source="photo", use_spelling=False, limit=limit, user_id=user_id)
            if cat_res["exact_match"]:
                res = cat_res
                colour_fallback = True

        shown = res["products"] if res["exact_match"] else res["similar_products"]
        col_label = f"{col} " if col else ""
        if res["exact_match"]:
            intro = (
                f"I see a {col_label}{cat}. No {col} matches found, showing {len(shown)} {cat} product(s)."
                if colour_fallback
                else f"I see a {col_label}{cat}. Showing {len(shown)} matching product(s)."
            )
        else:
            intro = f"I see a {col_label}{cat}. Showing {len(shown)} similar product(s)."

        top_speech = " ".join(f"Option {i}: {p['speech_text']}." for i, p in enumerate(shown[:3], 1))
        speak_text = f"{intro} {top_speech}".strip()

        res.update(
            {
                "recognised": True,
                "detected_category": cat,
                "detected_colour": col,
                "recognition_confidence": rec.confidence,
                "method": rec.method,
                "colour_fallback": colour_fallback,
                "message": intro,
                "speak_text": speak_text,
            }
        )
        return res

    def suggest(self, q: str, limit: int = 8) -> Dict[str, Any]:
        suggestions = self.autocomplete.suggest(q, limit=limit)
        return {"query": q, "suggestions": suggestions}

    def get_product(self, product_id: str, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        item = self.db.get_product(product_id)
        if not item:
            return None
        self._enrich_product(item)
        newly_sub = self._attach_stock_and_alerts([item], user_id=user_id, auto_subscribe=True)
        item["newly_subscribed"] = newly_sub
        return item
