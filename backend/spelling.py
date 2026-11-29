"""Catalogue-aware spelling correction (no over-correction of valid words or brands)."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, List, Set, Tuple

from lexicon import CatalogueLexicon

STOP_AND_CUE_WORDS = {
    "i", "me", "my", "we", "you", "your", "he", "she", "it", "they", "this", "that",
    "want", "need", "show", "find", "get", "look", "looking", "search", "buy", "give",
    "have", "has", "do", "does", "can", "could", "would", "will", "please", "thanks",
    "thank", "hi", "hey", "hello", "hmm", "uh", "like", "just", "only", "also", "too",
    "for", "in", "on", "at", "by", "from", "with", "without", "of", "to", "and", "or",
    "the", "a", "an", "any", "some", "one", "more", "thing", "make", "sure", "it's",
    "i'm", "i'd", "don't", "under", "below", "within", "above", "over", "max",
    "maximum", "minimum", "less", "than", "not", "no", "up", "upto", "at", "most",
    "budget", "around", "about", "approx", "price", "rs", "inr", "rupees", "rupaye",
    "size", "uk", "waist", "number", "num", "pair", "casual", "formal", "office",
    "gym", "wedding", "gift", "brother", "sister", "nothing", "flashy", "week",
    "oops", "sorry", "actually", "wait", "mean", "meant", "change", "rather",
    "instead", "never", "mind", "nevermind", "scratch", "forget", "switch",
    # Hindi-Roman common words
    "mujhe", "mere", "liye", "kya", "aapke", "paas", "hai", "hain", "chahiye",
    "dikhao", "dikha", "milega", "milegi", "na", "ka", "ki", "ke", "ko", "se",
    "mein", "me", "tak", "andar", "neeche", "niche", "kam", "zyada", "nahi",
    "nahin", "matlab", "mera", "bhaiya", "ek", "aur", "haan", "baat", "wala", "wali",
    "yaar", "arey", "half",
}


def _damerau_levenshtein(a: str, b: str) -> int:
    la, lb = len(a), len(b)
    if a == b:
        return 0
    if abs(la - lb) > 3:
        return 99
    dp = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        dp[i][0] = i
    for j in range(lb + 1):
        dp[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                dp[i][j] = min(dp[i][j], dp[i - 2][j - 2] + cost)
    return dp[la][lb]


def _phonetic_norm(word: str) -> str:
    w = word.lower()
    w = w.replace("ph", "f").replace("ck", "k").replace("qu", "kw")
    w = re.sub(r"(.)\1+", r"\1", w)  # collapse double letters
    return w


@dataclass
class SpellingResult:
    original: str
    corrected: str
    was_corrected: bool
    corrections: List[Dict[str, str]]


class SpellingCorrector:
    """Corrects misspelled shopping terms against catalogue & synonym vocabularies."""

    def __init__(self, lex: CatalogueLexicon):
        self.lex = lex
        self.valid_words: Set[str] = set(STOP_AND_CUE_WORDS)
        self.target_display: Dict[str, str] = {}
        self._build_vocab()

    def _add_phrase_tokens(self, phrase: str, add_to_targets: bool = False, canon_case: str = "") -> None:
        for tok in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", phrase.lower()):
            self.valid_words.add(tok)
            if "-" in tok:
                for sub in tok.split("-"):
                    self.valid_words.add(sub)
            if add_to_targets and len(tok) >= 4:
                self.target_display.setdefault(tok, canon_case or tok)

    def _build_vocab(self) -> None:
        for b in self.lex.brands:
            for part in b.split():
                low = part.lower()
                self.valid_words.add(low)
                self.target_display[low] = part  # preserve brand Title Case

        for c in self.lex.categories:
            self._add_phrase_tokens(c, add_to_targets=True)
        for syn in self.lex.category_synonyms:
            self._add_phrase_tokens(syn, add_to_targets=True)
        for weak in self.lex.weak_category_hints:
            self._add_phrase_tokens(weak, add_to_targets=True)

        for col in self.lex.colours:
            self._add_phrase_tokens(col, add_to_targets=True)
        for syn in self.lex.colour_synonyms:
            self._add_phrase_tokens(syn, add_to_targets=True)

        for sz in self.lex.letter_size_phrases:
            self._add_phrase_tokens(sz, add_to_targets=True)
        for sz in self.lex.numeric_size_words:
            self._add_phrase_tokens(sz, add_to_targets=False)

        for d in (
            self.lex.num_units,
            self.lex.num_tens,
            self.lex.num_multipliers,
            self.lex.hindi_fractions,
        ):
            for k in d:
                self.valid_words.add(k.lower())

        for tok in self.lex.descriptor_tokens:
            self.valid_words.add(tok)
            if len(tok) >= 5 and tok.isalpha():
                self.target_display.setdefault(tok, tok)

        # Precompute phonetic forms for fast matching
        self.targets: List[Tuple[str, str, str]] = [
            (w, _phonetic_norm(w), disp) for w, disp in sorted(self.target_display.items())
        ]

    def _correct_token(self, clean: str) -> str:
        low = clean.lower()
        if len(low) < 3:
            return clean
        if low in self.valid_words:
            return clean
        if re.search(r"\d", low):
            return clean

        p_low = _phonetic_norm(low)
        max_dist = 1 if len(low) <= 5 else 2

        best_score = -1.0
        best_target = clean
        second_score = -1.0

        for target, p_target, disp in self.targets:
            if abs(len(target) - len(low)) > 2:
                continue
            d = _damerau_levenshtein(low, target)
            pd = _damerau_levenshtein(p_low, p_target)
            eff_d = min(d, pd + (0 if pd == 0 else 0.5))
            if eff_d > max_dist:
                continue

            ratio = SequenceMatcher(None, low, target).ratio()
            p_ratio = SequenceMatcher(None, p_low, p_target).ratio()
            best_r = max(ratio, p_ratio)
            if best_r < 0.72:
                continue

            first_char_bonus = 0.08 if low[0] == target[0] else 0.0
            # Slightly prefer core shopping terms/brands over obscure description words
            score = best_r - 0.15 * eff_d + first_char_bonus
            if score > best_score:
                second_score = best_score
                best_score = score
                best_target = disp
            elif score > second_score:
                second_score = score

        if best_score < 0:
            return clean
        # Guard against near-ties on short 3-4 char words unless distance is very clear
        if len(low) <= 4 and (best_score - second_score) < 0.03 and _damerau_levenshtein(low, best_target.lower()) > 1:
            return clean
        return best_target

    def correct(self, text: str) -> SpellingResult:
        raw_words = text.split()
        out_words: List[str] = []
        corrections: List[Dict[str, str]] = []

        for raw in raw_words:
            m = re.match(r"^([^A-Za-z0-9₹]*)(.*?)([^A-Za-z0-9]*)$", raw)
            if not m:
                out_words.append(raw)
                continue
            prefix, core, suffix = m.groups()
            if not core:
                out_words.append(raw)
                continue
            fixed = self._correct_token(core)
            if fixed.lower() != core.lower():
                corrections.append({"original": core, "corrected": fixed})
                out_words.append(f"{prefix}{fixed}{suffix}")
            else:
                out_words.append(raw)

        corrected_str = " ".join(out_words)
        return SpellingResult(
            original=text,
            corrected=corrected_str,
            was_corrected=len(corrections) > 0,
            corrections=corrections,
        )
