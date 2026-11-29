"""Anticipatory Commerce streaming shopping agent."""
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config import AgentConfig
from lexicon import CatalogueLexicon
from parser import FILTER_KEYS, IncrementalParser, ParseState
from rezolve_client import RezolveClient

CATALOGUE_PATH = Path(__file__).resolve().with_name("catalogue.csv")


class Agent:
    """Streaming shopping agent with incremental filter prediction, conservative early commit,
    correction/late-constraint handling, search-budget control, and Rezolve Labs integration.
    """

    def __init__(self, tools: Any, config: Optional[AgentConfig] = None):
        self.tools = tools
        self.config = config or AgentConfig()
        self.lex = CatalogueLexicon(CATALOGUE_PATH)
        self.parser = IncrementalParser(self.lex)
        self.rezolve = RezolveClient(timeout=self.config.REZOLVE_TIMEOUT)

        # Request-scoped state (initialized in start)
        self.request_id: Optional[str] = None
        self.step_idx: int = 0
        self.last_state: Optional[ParseState] = None
        self.last_comma_step: int = -10
        self.last_period_step: int = -10
        self.committed_id: Optional[str] = None
        self.committed_price: Optional[int] = None
        self.committed_filters: Optional[Dict[str, Any]] = None
        self.search_cache: Dict[Tuple[Any, ...], Tuple[list, bool]] = {}
        self.searches_used: int = 0

    def start(self, request_id: str) -> None:
        self.request_id = request_id
        self.parser.reset()
        self.step_idx = 0
        self.last_state = None
        self.last_comma_step = -10
        self.last_period_step = -10
        self.committed_id = None
        self.committed_price = None
        self.committed_filters = None
        self.search_cache = {}
        self.searches_used = 0

    @staticmethod
    def _filter_key(filters: Dict[str, Any]) -> Tuple[Any, ...]:
        return tuple(filters.get(k) for k in FILTER_KEYS)

    @staticmethod
    def _clean_filters(filters: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in filters.items() if v is not None}

    def _run_search(
        self,
        query: str,
        filters: Dict[str, Any],
        k: int = 5,
        is_early: bool = False,
    ) -> Tuple[list, bool]:
        fkey = self._filter_key(filters)
        if fkey in self.search_cache and is_early:
            return self.search_cache[fkey]

        use_rezolve = self.config.REZOLVE_MODE != "off" and (
            self.config.REZOLVE_MODE == "auto"
            or (self.config.REZOLVE_MODE == "semantic_early" and is_early)
        )
        hits, has_more, _ = self.rezolve.search_with_fallback(
            self.tools,
            query=query,
            filters=self._clean_filters(filters),
            k=k,
            use_rezolve=use_rezolve,
        )
        self.searches_used += 1
        self.search_cache[fkey] = (hits, has_more)
        return hits, has_more

    def _commit_invalidated(self, state: ParseState) -> bool:
        """Check if a new word/correction/constraint invalidates an existing early commit."""
        if self.committed_id is None:
            return False
        if state.in_correction:
            return True
        prev = self.committed_filters or {}
        curr = state.filters
        for k in ("category", "colour", "size", "brand"):
            if curr[k] is not None and curr[k] != prev.get(k):
                return True
        if curr["max_price"] is not None:
            if self.committed_price is not None and self.committed_price > curr["max_price"]:
                return True
            if prev.get("max_price") is not None and curr["max_price"] < prev["max_price"]:
                return True
        return False

    def _is_stabilized(self, state: ParseState) -> bool:
        """Wait briefly after filter changes and punctuation to avoid premature commit before corrections."""
        if state.in_correction or state.pending_phrase:
            return False
        if (self.step_idx - 1 - state.last_filter_change_step) < self.config.STABILIZE_WORDS:
            return False
        if (self.step_idx - self.last_comma_step) < self.config.STABILIZE_WORDS:
            return False
        if (self.step_idx - self.last_period_step) < self.config.PUNCT_WAIT_WORDS:
            return False
        return True

    def _ready_for_early_search(self, state: ParseState) -> bool:
        if self.committed_id is not None:
            return False
        if self.searches_used >= max(1, self.config.MAX_SEARCHES_PER_REQUEST - 1):
            return False
        if state.overall_confidence < self.config.COMMIT_THRESHOLD:
            return False
        if not self._is_stabilized(state):
            return False

        cat = state.filters["category"]
        if cat is None or state.filter_confidences["category"] < self.config.MIN_CATEGORY_CONF:
            return False
        if self.lex.category_has_size.get(cat, True):
            if state.filters["size"] is None or state.filter_confidences["size"] < 0.70:
                return False

        # Require at least one distinguishing attribute beyond category + size to avoid wasted broad searches
        extra = sum(1 for k in ("brand", "colour", "max_price") if state.filters[k] is not None)
        if extra == 0:
            return False

        fkey = self._filter_key(state.filters)
        if fkey in self.search_cache:
            return False
        return True

    def observe(self, word: str) -> Dict[str, Any]:
        self.step_idx += 1
        state = self.parser.step(word)
        self.last_state = state

        if state.ended_sentence:
            self.last_period_step = self.step_idx
        elif state.ended_clause:
            self.last_comma_step = self.step_idx

        # Drop earlier commit if a correction cue or contradicting constraint arrived
        if self._commit_invalidated(state):
            self.committed_id = None
            self.committed_price = None
            self.committed_filters = None

        commit_now: Optional[str] = None
        if self._ready_for_early_search(state):
            query = " ".join(state.query_tokens)
            hits, has_more = self._run_search(query=query, filters=state.filters, k=5, is_early=True)
            if len(hits) == 1 and not has_more:
                commit_now = hits[0]["product_id"]
                self.committed_id = commit_now
                self.committed_price = hits[0]["price"]
                self.committed_filters = dict(state.filters)

        out: Dict[str, Any] = {
            "filters": dict(state.filters),
            "filter_confidences": dict(state.filter_confidences),
            "confidence": state.overall_confidence,
        }
        if commit_now:
            out["commit"] = commit_now
        return out

    def finish(self) -> Optional[str]:
        if self.last_state is None:
            return self.committed_id

        filters = dict(self.last_state.filters)
        query = " ".join(self.last_state.query_tokens)
        fkey = self._filter_key(filters)

        # If we already searched these exact final filters and got a unique match, reuse it (0 wasted searches)
        if fkey in self.search_cache:
            hits, has_more = self.search_cache[fkey]
            if len(hits) == 1 and not has_more:
                return hits[0]["product_id"]

        # Otherwise run a final verification search with full query + full filters
        hits, _ = self._run_search(query=query, filters=filters, k=5, is_early=False)
        if hits:
            return hits[0]["product_id"]

        # Relaxation fallback if exact filters produced 0 hits (never drop below baseline)
        relax_order = ("max_price", "brand", "size", "colour", "category")
        relaxed = dict(filters)
        for drop in relax_order:
            if relaxed.get(drop) is None:
                continue
            if self.searches_used >= self.config.MAX_SEARCHES_PER_REQUEST + 2:
                break
            relaxed[drop] = None
            hits, _ = self._run_search(query=query, filters=relaxed, k=5, is_early=False)
            if hits:
                return hits[0]["product_id"]

        return self.committed_id
