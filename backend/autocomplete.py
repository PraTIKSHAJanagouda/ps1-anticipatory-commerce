"""Prefix + subsequence + fuzzy typeahead / autocomplete engine."""
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Set, Tuple

from backend.db import CatalogueDB
from lexicon import CatalogueLexicon


@dataclass
class SuggestCandidate:
    text: str
    kind: str  # "category" | "brand" | "colour" | "product"
    priority: int  # lower is higher priority for tie-breaking


def _subsequence_gap(query: str, target: str) -> Optional[int]:
    """If `query` is an ordered subsequence of `target` sharing first char, return total gap penalty."""
    q = query.lower()
    t = target.lower()
    if not q or not t or q[0] != t[0] or len(q) > len(t):
        return None
    ti = 0
    gaps = 0
    for ch in q:
        pos = t.find(ch, ti)
        if pos == -1:
            return None
        gaps += pos - ti
        ti = pos + 1
    return gaps


class AutocompleteEngine:
    """Completes partial queries to catalogue categories, brands, colours, and product titles."""

    def __init__(self, lex: CatalogueLexicon, db: CatalogueDB):
        self.lex = lex
        self.db = db
        self.candidates: List[SuggestCandidate] = []
        self.vocab_candidates: List[SuggestCandidate] = []
        self.title_candidates: List[SuggestCandidate] = []
        self.grouped_meta = db.list_grouped_metadata()
        self._build_candidates()

    def _build_candidates(self) -> None:
        seen: Set[str] = set()

        def add(text: str, kind: str, prio: int, bucket: List[SuggestCandidate]) -> None:
            key = text.lower()
            if key in seen:
                return
            seen.add(key)
            cand = SuggestCandidate(text=text, kind=kind, priority=prio)
            self.candidates.append(cand)
            bucket.append(cand)

        # Canonical categories, brands, colours first
        for cat in sorted(self.lex.categories):
            add(cat, "category", 1, self.vocab_candidates)
        for brand in sorted(self.lex.brands):
            add(brand, "brand", 1, self.vocab_candidates)
        for col in sorted(self.lex.colours):
            add(col, "colour", 1, self.vocab_candidates)

        # Product titles (cleaned of trailing ", Colour" when helpful, plus full title)
        for meta in self.grouped_meta:
            short_title = meta["title"].split(",")[0].strip()
            add(short_title, "product", 3, self.title_candidates)
            add(meta["title"], "product", 4, self.title_candidates)

    def _score_fragment(self, frag: str, cand: SuggestCandidate) -> Optional[Tuple[int, float, int, int, str]]:
        """Return ranking tuple (smaller is better) or None if not a match."""
        q = frag.lower()
        t = cand.text.lower()
        if not q:
            return None

        # Tier 0: Exact full-phrase prefix ("sne" -> "sneakers", "run" -> "running shoes", "Pace" -> "Pacevo")
        if t.startswith(q):
            return (0, float(cand.priority), len(t), 0, cand.text)

        # Tier 1: Word-level prefix inside phrase ("Drift" -> "Strydo Drift Running Shoes")
        words = t.split()
        for idx, w in enumerate(words):
            if w.startswith(q):
                return (1, float(cand.priority) + 0.2 * idx, len(t), idx, cand.text)

        # Tier 2: Ordered abbreviation / subsequence ("blk" -> "black", "jkt" -> "jackets")
        gap = _subsequence_gap(q, t)
        if gap is not None and len(q) >= 2:
            return (2, float(cand.priority) + 0.1 * gap, len(t), gap, cand.text)

        # Tier 3: Fuzzy match on phrase or words ("snek" -> "sneakers", "Pacvo" -> "Pacevo")
        best_ratio = SequenceMatcher(None, q, t[: max(len(q) + 2, len(q))]).ratio()
        for w in words:
            r = SequenceMatcher(None, q, w).ratio()
            if r > best_ratio:
                best_ratio = r
        if best_ratio >= 0.62:
            return (3, -best_ratio + 0.05 * cand.priority, len(t), 0, cand.text)

        return None

    def suggest(self, q: str, limit: int = 8) -> List[Dict[str, str]]:
        raw = q or ""
        stripped = raw.strip()
        if not stripped:
            return [
                {"text": c.text, "completion": c.text, "kind": c.kind}
                for c in self.vocab_candidates[:limit]
            ]

        trailing_space = raw.endswith(" ")
        parts = stripped.split()

        results: List[Tuple[Tuple[int, float, int, int, str], Dict[str, str]]] = []
        seen_text: Set[str] = set()

        # Case A: Full query prefix/fuzzy match against multi-word product titles & phrases
        for cand in self.candidates:
            sc = self._score_fragment(stripped, cand)
            if sc is not None:
                key = cand.text.lower()
                if key not in seen_text:
                    seen_text.add(key)
                    results.append((sc, {"text": cand.text, "completion": cand.text, "kind": cand.kind}))

        # Case B: Multi-word query ("black run" -> "black running shoes", "Pacevo sne" -> "Pacevo sneakers")
        if len(parts) >= 2 and not trailing_space:
            prefix = " ".join(parts[:-1])
            last_frag = parts[-1]
            prefix_low = prefix.lower()

            # Prefer categories/brands/colours/titles that fit the prefix
            for cand in self.vocab_candidates:
                if cand.text.lower() in prefix_low.split():
                    continue
                sc = self._score_fragment(last_frag, cand)
                if sc is not None:
                    full_text = f"{prefix} {cand.text}"
                    key = full_text.lower()
                    if key not in seen_text:
                        seen_text.add(key)
                        # Slight boost so "black running shoes" ranks cleanly at top
                        boosted = (sc[0], sc[1] - 0.1, sc[2], sc[3], full_text)
                        results.append((boosted, {"text": full_text, "completion": cand.text, "kind": cand.kind}))

        # Case C: Trailing space ("black " -> suggest popular categories/brands)
        if trailing_space:
            prefix_low = set(p.lower() for p in parts)
            for cand in self.vocab_candidates:
                if cand.kind == "category" and cand.text.lower() not in prefix_low:
                    full_text = f"{stripped} {cand.text}"
                    key = full_text.lower()
                    if key not in seen_text:
                        seen_text.add(key)
                        results.append(((1, 1.0, len(full_text), 0, full_text), {"text": full_text, "completion": cand.text, "kind": cand.kind}))

        results.sort(key=lambda item: item[0])
        return [item[1] for item in results[:limit]]
