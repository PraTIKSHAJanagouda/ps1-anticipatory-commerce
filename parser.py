"""Incremental word-by-word filter, correction, and query parser."""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from lexicon import CatalogueLexicon

FILTER_KEYS = ("category", "colour", "size", "brand", "max_price")

CORRECTION_SINGLE = {
    "oops", "sorry", "actually", "wait", "nahi", "nahin", "matlab", "rather",
    "nevermind", "instead",
}
CORRECTION_PHRASES = (
    "no wait", "no no", "i mean", "i meant", "make that", "make it",
    "change that", "change that to", "change it to", "or rather",
    "wait i meant", "sorry i meant", "no change that", "no change that to",
    "never mind", "scratch that", "forget that", "switch to",
    "nahi nahi", "mera matlab",
)

PRICE_PREFIX_PHRASES = (
    "not more than", "no more than", "less than", "up to", "at most",
    "under", "below", "within", "max", "maximum", "upto", "budget",
    "around", "rs", "inr",
)
PRICE_SUFFIX_PHRASES = (
    "ke andar", "ke neeche", "ke niche", "se kam", "se zyada nahi",
    "ka budget", "tak",
)

SIZE_PREFIX_WORDS = {"size", "uk", "waist", "number", "num", "no"}
SIZE_SUFFIX_WORDS = {"size", "uk", "waist", "number"}

INCOMPLETE_PREFIX_WORDS = {
    "under", "below", "within", "max", "maximum", "upto", "up", "less",
    "not", "no", "budget", "around", "rs", "inr", "size", "uk", "waist",
    "only", "from", "by",
    "extra", "double", "x", "xx", "twenty", "thirty", "forty", "fifty",
    "sixty", "seventy", "eighty", "ninety", "saadhe", "sadhe", "sava", "paune",
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen", "ek", "do", "teen", "chaar", "char",
    "paanch", "panch", "chhe", "che", "saat", "aath", "nau", "das", "pandrah",
    "satrah", "satarah", "dedh", "dhai", "running", "casual", "hooded",
    "track", "bag", "wrist", "card", "t", "i", "make", "change", "or",
}


@dataclass
class TokenInfo:
    index: int
    raw: str
    clean: str
    has_rupee: bool
    ended_clause: bool
    ended_sentence: bool


@dataclass
class Mention:
    field: str
    value: Any
    confidence: float
    start: int
    end: int
    has_explicit_marker: bool = False


@dataclass
class ParseState:
    filters: Dict[str, Any] = field(default_factory=lambda: {k: None for k in FILTER_KEYS})
    filter_confidences: Dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in FILTER_KEYS})
    overall_confidence: float = 0.0
    in_correction: bool = False
    pending_phrase: bool = False
    ended_clause: bool = False
    ended_sentence: bool = False
    last_filter_change_step: int = -1
    last_correction_step: int = -1
    query_tokens: List[str] = field(default_factory=list)


def _clean_token(raw: str) -> Tuple[str, bool, bool, bool]:
    has_rupee = "₹" in raw
    ended_sentence = raw.rstrip().endswith((".", "!", "?"))
    ended_clause = raw.rstrip().endswith((",", ".", "!", "?", ";"))
    t = raw.lower().strip()
    t = t.replace("₹", "")
    t = t.strip(".,;:!?()[]\"'")
    return t, has_rupee, ended_clause, ended_sentence


class IncrementalParser:
    """Parses streaming words into structured filters, confidences, and search keywords."""

    def __init__(self, lexicon: CatalogueLexicon):
        self.lex = lexicon
        self.tokens: List[TokenInfo] = []
        self.prev_filters: Dict[str, Any] = {k: None for k in FILTER_KEYS}
        self.last_filter_change_step: int = -1

    def reset(self) -> None:
        self.tokens = []
        self.prev_filters = {k: None for k in FILTER_KEYS}
        self.last_filter_change_step = -1

    def step(self, word: str) -> ParseState:
        clean, has_rupee, ended_clause, ended_sentence = _clean_token(word)
        idx = len(self.tokens)
        self.tokens.append(
            TokenInfo(
                index=idx,
                raw=word,
                clean=clean,
                has_rupee=has_rupee,
                ended_clause=ended_clause,
                ended_sentence=ended_sentence,
            )
        )
        state = self._parse_all()
        if any(state.filters[k] != self.prev_filters[k] for k in FILTER_KEYS):
            self.last_filter_change_step = idx
            self.prev_filters = dict(state.filters)
        state.last_filter_change_step = self.last_filter_change_step
        return state

    def _phrase_at(self, i: int, length: int) -> Optional[str]:
        if i + length > len(self.tokens):
            return None
        parts = [self.tokens[j].clean for j in range(i, i + length)]
        if any(not p for p in parts):
            return None
        return " ".join(parts)

    def _detect_corrections(self) -> Tuple[Set[int], int]:
        """Return set of token indices that are correction cues and the latest cue end index."""
        n = len(self.tokens)
        cue_indices: Set[int] = set()
        last_cue_end = -1
        i = 0
        while i < n:
            matched_len = 0
            for length in (4, 3, 2):
                ph = self._phrase_at(i, length)
                if ph in CORRECTION_PHRASES:
                    matched_len = length
                    break
            if matched_len:
                for k in range(i, i + matched_len):
                    cue_indices.add(k)
                last_cue_end = i + matched_len - 1
                i += matched_len
                continue

            tok = self.tokens[i].clean
            if tok in CORRECTION_SINGLE:
                cue_indices.add(i)
                last_cue_end = i
            elif tok == "no":
                # "no more than" is a price cue, not a correction
                nxt = self.tokens[i + 1].clean if i + 1 < n else ""
                if nxt != "more":
                    if self.tokens[i].ended_clause or (i > 0 and self.tokens[i - 1].ended_clause) or nxt in ("wait", "no", "change", "make", "actually", "i", "sorry"):
                        cue_indices.add(i)
                        last_cue_end = i
            i += 1
        return cue_indices, last_cue_end

    def _try_parse_number_span(self, start: int) -> Optional[Tuple[int, int, bool]]:
        """Try parsing a numeric/word number starting at `start`.

        Returns (value_int, end_idx_exclusive, has_multiplier_or_format) or None.
        """
        n = len(self.tokens)
        if start >= n:
            return None
        t0 = self.tokens[start].clean
        if not t0:
            return None

        # 1. Digit + optional 'k' or attached currency (e.g. "0.8k", "2k", "1,500", "rs1500", "rs.1500")
        m_cur = re.fullmatch(r"(?:rs\.?|inr)(\d[\d,]*(?:\.\d+)?)(k)?", t0)
        if m_cur:
            num_val = float(m_cur.group(1).replace(",", ""))
            if m_cur.group(2):
                num_val *= 1000
            return int(round(num_val)), start + 1, True

        m_k = re.fullmatch(r"(\d+(?:\.\d+)?)k", t0)
        if m_k:
            return int(round(float(m_k.group(1)) * 1000)), start + 1, True

        m_d = re.fullmatch(r"\d[\d,]*", t0)
        if m_d:
            val = int(t0.replace(",", ""))
            # Check trailing multiplier like "2 thousand" or "15 hundred" (never across punctuation)
            if (
                not self.tokens[start].ended_clause
                and start + 1 < n
                and self.tokens[start + 1].clean in self.lex.num_multipliers
            ):
                mult = self.lex.num_multipliers[self.tokens[start + 1].clean]
                return val * mult, start + 2, True
            return val, start + 1, ("," in t0 or self.tokens[start].has_rupee)

        # 2. Hindi fractional prefix: "dedh hazaar", "dhai sau", "saadhe teen hazaar"
        if t0 in self.lex.hindi_fractions:
            mode, frac = self.lex.hindi_fractions[t0]
            j = start + 1
            if mode == "abs":
                if j < n and self.tokens[j].clean in self.lex.num_multipliers:
                    mult = self.lex.num_multipliers[self.tokens[j].clean]
                    return int(round(frac * mult)), j + 1, True
            else:
                if j < n and self.tokens[j].clean in self.lex.num_units:
                    base_num = self.lex.num_units[self.tokens[j].clean]
                    val_num = base_num + frac if mode == "add" else base_num - frac
                    j += 1
                    if j < n and self.tokens[j].clean in self.lex.num_multipliers:
                        mult = self.lex.num_multipliers[self.tokens[j].clean]
                        return int(round(val_num * mult)), j + 1, True

        # 3. English / Hindi word numbers: "forty five hundred", "one thousand five hundred", "pandrah sau"
        total = 0.0
        current = 0.0
        j = start
        used_mult = False
        saw_word = False

        while j < n:
            if j > start and self.tokens[j - 1].ended_clause:
                break
            w = self.tokens[j].clean
            if w in self.lex.num_units:
                current += self.lex.num_units[w]
                saw_word = True
                j += 1
            elif w in self.lex.num_tens:
                current += self.lex.num_tens[w]
                saw_word = True
                j += 1
            elif w == "and" and saw_word and j + 3 < n:
                # "two and a half thousand"
                if (
                    self.tokens[j + 1].clean == "a"
                    and self.tokens[j + 2].clean == "half"
                    and self.tokens[j + 3].clean in self.lex.num_multipliers
                ):
                    mult = self.lex.num_multipliers[self.tokens[j + 3].clean]
                    total += (current + 0.5) * mult
                    current = 0.0
                    used_mult = True
                    j += 4
                else:
                    break
            elif w in self.lex.num_multipliers and (saw_word or current > 0):
                mult = self.lex.num_multipliers[w]
                if current == 0:
                    current = 1
                total += current * mult
                current = 0.0
                used_mult = True
                j += 1
            else:
                break

        if not saw_word:
            return None
        final_val = int(round(total + current))
        return final_val, j, used_mult

    def _has_price_context(self, start: int, end: int) -> bool:
        if any(self.tokens[k].has_rupee for k in range(start, end)):
            return True
        if re.match(r"^(?:rs\.?|inr)\d", self.tokens[start].clean):
            return True
        # Check prefix up to 3 words before start
        for length in (3, 2, 1):
            if start - length >= 0:
                ph = self._phrase_at(start - length, length)
                if ph in PRICE_PREFIX_PHRASES:
                    return True
        # Check suffix up to 3 words after end
        for length in (3, 2, 1):
            if end + length <= len(self.tokens):
                ph = self._phrase_at(end, length)
                if ph in PRICE_SUFFIX_PHRASES:
                    return True
        return False

    def _has_size_context(self, start: int, end: int, cue_indices: Set[int]) -> bool:
        if start > 0 and self.tokens[start - 1].clean in SIZE_PREFIX_WORDS:
            return True
        if end < len(self.tokens) and self.tokens[end].clean in SIZE_SUFFIX_WORDS:
            return True
        # Immediately after a correction cue (e.g. "size eight actually six")
        if start > 0 and (start - 1) in cue_indices:
            return True
        return False

    def _parse_all(self) -> ParseState:
        n = len(self.tokens)
        cue_indices, last_cue_end = self._detect_corrections()
        consumed = set(cue_indices)
        mentions: List[Mention] = []

        # Pass 1: Brands (exact fictional names, longest first)
        i = 0
        while i < n:
            if i in consumed:
                i += 1
                continue
            matched = False
            for length in range(self.lex.max_brand_len, 0, -1):
                ph = self._phrase_at(i, length)
                if ph and ph in self.lex.brand_synonyms:
                    mentions.append(Mention("brand", self.lex.brand_synonyms[ph], 0.98, i, i + length, True))
                    consumed.update(range(i, i + length))
                    i += length
                    matched = True
                    break
            if not matched:
                i += 1

        # Pass 2: Categories (longest match first so "t shirt", "shirt dress", "hooded sweatshirt", "running cap" win)
        i = 0
        weak_cats: List[Mention] = []
        while i < n:
            if i in consumed:
                i += 1
                continue
            matched = False
            for length in range(self.lex.max_cat_len, 0, -1):
                if any((i + k) in consumed for k in range(length)):
                    continue
                ph = self._phrase_at(i, length)
                if ph and ph in self.lex.category_synonyms:
                    canon, conf = self.lex.category_synonyms[ph]
                    mentions.append(Mention("category", canon, conf, i, i + length, True))
                    consumed.update(range(i, i + length))
                    i += length
                    matched = True
                    break
            if not matched:
                tok = self.tokens[i].clean
                if tok in self.lex.weak_category_hints:
                    weak_cats.append(Mention("category", self.lex.weak_category_hints[tok], 0.45, i, i + 1, False))
                i += 1

        # Pass 3: Colours (longest match first: "navy blue", "olive green" before "blue"/"green")
        i = 0
        while i < n:
            if i in consumed:
                i += 1
                continue
            matched = False
            for length in range(self.lex.max_col_len, 0, -1):
                if any((i + k) in consumed for k in range(length)):
                    continue
                ph = self._phrase_at(i, length)
                if ph and ph in self.lex.colour_synonyms:
                    mentions.append(Mention("colour", self.lex.colour_synonyms[ph], 0.96, i, i + length, True))
                    consumed.update(range(i, i + length))
                    i += length
                    matched = True
                    break
            if not matched:
                i += 1

        # Pass 4: Prices (before sizes so "6 hundred" or "2 thousand" becomes max_price, not size 6/2!)
        i = 0
        while i < n:
            if i in consumed:
                i += 1
                continue
            # Do not parse a number preceded by an explicit size marker as a price
            if i > 0 and self.tokens[i - 1].clean in SIZE_PREFIX_WORDS:
                i += 1
                continue
            res = self._try_parse_number_span(i)
            if res is not None:
                val, end_idx, has_mult = res
                has_ctx = self._has_price_context(i, end_idx)
                # Price heuristic: explicit budget/currency context accepts any >= 10 value;
                # standalone numbers require >= 200 with multiplier or >= 250 without.
                is_price = (
                    (has_ctx and val >= 10)
                    or (val >= 200 and has_mult)
                    or (val >= 250 and not self._has_size_context(i, end_idx, cue_indices))
                )
                if is_price:
                    conf = 0.96 if has_ctx else 0.86
                    mentions.append(Mention("max_price", val, conf, i, end_idx, has_ctx))
                    consumed.update(range(i, end_idx))
                    i = end_idx
                    continue
            i += 1

        # Pass 5: Sizes (letter phrases, then explicit/contextual numeric sizes)
        # Estimate latest category so far to validate numeric sizes
        latest_cat = mentions[-1].value if False else None
        cat_mentions = [m for m in mentions if m.field == "category"]
        if cat_mentions:
            latest_cat = sorted(cat_mentions, key=lambda m: m.start)[-1].value

        i = 0
        had_size_mention = False
        while i < n:
            if i in consumed:
                i += 1
                continue
            matched = False
            # Letter sizes (longest match first: "double extra large", "extra large", "xs", "2xl", "s", "m", "l")
            for length in range(self.lex.max_size_len, 0, -1):
                if any((i + k) in consumed for k in range(length)):
                    continue
                ph = self._phrase_at(i, length)
                if ph and ph in self.lex.letter_size_phrases:
                    val = self.lex.letter_size_phrases[ph]
                    # Guard against "small pack" / "large pack" (not size)
                    nxt = self.tokens[i + length].clean if i + length < n else ""
                    if ph in ("small", "large", "medium") and nxt in ("pack", "size?"):
                        continue
                    explicit = (
                        len(ph) > 1
                        or (i > 0 and self.tokens[i - 1].clean in SIZE_PREFIX_WORDS)
                        or (i + length < n and self.tokens[i + length].clean in SIZE_SUFFIX_WORDS)
                    )
                    conf = 0.96 if explicit else 0.86
                    mentions.append(Mention("size", val, conf, i, i + length, explicit))
                    consumed.update(range(i, i + length))
                    had_size_mention = True
                    i += length
                    matched = True
                    break
            if matched:
                continue

            # Numeric sizes ("6".."11", "28".."36", "eight", "thirty two", "das")
            for length in (2, 1):
                if any((i + k) in consumed for k in range(length)):
                    continue
                ph = self._phrase_at(i, length)
                if ph and ph in self.lex.numeric_size_words:
                    val = self.lex.numeric_size_words[ph]
                    has_ctx = self._has_size_context(i, i + length, cue_indices)
                    # Do not mistake the start of a price phrase ("not more than seven hundred") for a size
                    in_price_ctx = any(
                        self._phrase_at(i - pl, pl) in PRICE_PREFIX_PHRASES
                        for pl in (3, 2, 1)
                        if i - pl >= 0
                    )
                    if in_price_ctx and not has_ctx:
                        continue
                    cat_ok = (
                        latest_cat is not None
                        and val in self.lex.category_sizes.get(latest_cat, set())
                    )
                    # Also allow bare numeric size after an earlier size + correction cue
                    after_corr_size = had_size_mention and last_cue_end >= 0 and i > last_cue_end
                    if has_ctx or cat_ok or after_corr_size:
                        conf = 0.96 if has_ctx else (0.88 if after_corr_size else 0.80)
                        mentions.append(Mention("size", val, conf, i, i + length, has_ctx))
                        consumed.update(range(i, i + length))
                        had_size_mention = True
                        i += length
                        matched = True
                        break
            if not matched:
                i += 1

        # Include weak category mention only if no strong category was found
        if not cat_mentions and weak_cats:
            mentions.extend(weak_cats)

        # Resolve latest mention per field (latest wins, naturally handling corrections & updates)
        mentions.sort(key=lambda m: (m.start, m.end))
        latest_by_field: Dict[str, Mention] = {}
        for m in mentions:
            latest_by_field[m.field] = m

        filters: Dict[str, Any] = {k: None for k in FILTER_KEYS}
        confs: Dict[str, float] = {k: 0.0 for k in FILTER_KEYS}
        for k, m in latest_by_field.items():
            filters[k] = m.value
            confs[k] = m.confidence

        # Validate size compatibility with category (e.g., backpacks/watches have no size)
        cat = filters["category"]
        if cat is not None and not self.lex.category_has_size.get(cat, True):
            filters["size"] = None
            confs["size"] = 0.0
        elif cat is not None and filters["size"] is not None:
            valid_sizes = self.lex.category_sizes.get(cat, set())
            if valid_sizes and filters["size"].upper() not in valid_sizes:
                # Incompatible size (e.g. M vs jeans 32); downgrade confidence
                confs["size"] *= 0.4

        # Check active correction window: cue occurred recently without a subsequent mention
        latest_mention_end = max((m.end - 1 for m in mentions), default=-1)
        in_correction = False
        if last_cue_end >= 0 and last_cue_end > latest_mention_end and (n - 1 - last_cue_end) <= 4:
            in_correction = True

        # Check pending incomplete phrase at the end of stream
        last_tok = self.tokens[-1].clean if n > 0 else ""
        last_two = self._phrase_at(n - 2, 2) if n >= 2 else ""
        pending_phrase = (
            last_tok in INCOMPLETE_PREFIX_WORDS
            or last_two in ("up to", "less than", "more than", "not more", "make that", "change that", "i mean", "i meant")
            or (n > 0 and self.tokens[-1].has_rupee and not last_tok)
        )

        # Compute overall confidence
        active_confs = [confs[k] for k in FILTER_KEYS if filters[k] is not None]
        overall = sum(active_confs) / len(active_confs) if active_confs else 0.0

        if cat is None or confs["category"] < 0.70:
            overall = min(overall, 0.55)
        elif self.lex.category_has_size.get(cat, True) and filters["size"] is None:
            overall = min(overall, 0.65)
        else:
            # Count strong distinguishing filters beyond category (+ size if sized)
            extra = sum(1 for k in ("brand", "colour", "max_price") if filters[k] is not None)
            if extra == 0:
                overall = min(overall, 0.70)
            elif extra >= 2:
                overall = min(0.99, overall + 0.02)

        if in_correction or pending_phrase:
            overall = min(overall, 0.45)

        # Build clean search query from catalogue descriptor tokens & non-cue content tokens
        query_tokens: List[str] = []
        for t in self.tokens:
            if t.index in cue_indices:
                continue
            if t.clean in self.lex.descriptor_tokens or (
                len(t.clean) >= 3 and t.clean not in {"for", "the", "and", "with", "from", "you", "have", "please", "want", "need", "show", "find", "looking", "mujhe", "chahiye", "milega", "dikhao", "kya", "aapke", "paas", "mere", "liye", "hai"}
            ):
                if t.clean not in query_tokens:
                    query_tokens.append(t.clean)

        return ParseState(
            filters=filters,
            filter_confidences=confs,
            overall_confidence=round(overall, 4),
            in_correction=in_correction,
            pending_phrase=pending_phrase,
            ended_clause=self.tokens[-1].ended_clause if n > 0 else False,
            ended_sentence=self.tokens[-1].ended_sentence if n > 0 else False,
            last_correction_step=last_cue_end,
            query_tokens=query_tokens,
        )
