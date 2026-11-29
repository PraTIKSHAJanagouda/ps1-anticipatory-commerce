# Anticipatory Commerce Agent — Architecture (Stage 1)

## 1. System Overview & Modules
The agent is built in pure Python (standard library only, ~0.11 ms/word) with modular components:
- **`lexicon.py` (`CatalogueLexicon`)**: Reads `catalogue.csv` at start-up to extract canonical vocabularies (`category`, `colour`, `brand`, `size`), category size schemas (`category_has_size`, `category_sizes`), and product title/description keywords, combined with generalisable English + Hindi-Roman synonym, size, colour, and number lexicons. At run time, products are looked up strictly through counted searches.
- **`parser.py` (`IncrementalParser`)**: Performs streaming word-by-word extraction of `category`, `colour`, `size`, `brand`, `max_price`, per-filter confidences, overall confidence, correction state, and clean search query tokens.
- **`rezolve_client.py` (`RezolveClient`)**: Integrates Rezolve Labs **Managed Knowledge Retrieval** and **Semantic Product Search** (`POST /api/v1/product-discovery/search`) with `.env` configuration and automatic fallback to local `tools.search()`.
- **`config.py` (`AgentConfig`)**: Exposes tunable thresholds (`MAX_SEARCHES_PER_REQUEST=3`, `COMMIT_THRESHOLD=0.78`, `STABILIZE_WORDS=1`, `PUNCT_WAIT_WORDS=2`, `REZOLVE_MODE=auto`).
- **`my_agent.py` (`Agent`)**: Coordinates incremental parsing, commit/wait decisions, search caching/budgeting, and final verification in `finish()`.

## 2. Confidence Logic
Every `observe(word)` call returns `{"filters": {...}, "filter_confidences": {...}, "confidence": float}`:
- **Per-filter confidences**: Canonical matches (`0.96–0.98`), unambiguous English/Hindi synonyms (`0.92–0.96`), explicit size/budget context (`0.96`), standalone letter/numeric sizes (`0.80–0.88`), weak hints (`0.45–0.72`). Incompatible category–size pairs are zeroed or penalized.
- **Overall confidence**: Averages active filter confidences with completeness caps: capped `<= 0.55` if `category` is missing, `<= 0.65` if a sized category lacks `size`, `<= 0.70` without a distinguishing `brand`/`colour`/`max_price`, and `<= 0.45` during an active correction window or incomplete multi-word phrase (e.g., `"under"`, `"four"`, `"saadhe"`, `"only"`, `"extra"`, `"I"`).

## 3. Commit-or-Wait Policy
Wrong commits incur a `-1.0` penalty and forfeit earliness, so committing is strictly gated:
1. `overall_confidence >= COMMIT_THRESHOLD` (`0.78`) and `category` confidence `>= 0.75`.
2. `size` is present (with conf `>= 0.70`) whenever `category_has_size[category]` is true.
3. At least one distinguishing filter (`brand`, `colour`, or `max_price`) is present to avoid wasteful broad searches.
4. **Stabilization window**: Not inside an active correction or incomplete phrase, and at least `STABILIZE_WORDS` (`1`) word has elapsed since the last filter update/comma and `PUNCT_WAIT_WORDS` (`2`) words since sentence-ending punctuation (`.`, `!`, `?`).
5. **Uniqueness**: The counted search (`k=5`) must return `len(hits) == 1` and `hasMore == False`.

## 4. Correction & Late-Constraint Handling
- **Corrections**: `IncrementalParser` detects single-word (`oops`, `sorry`, `actually`, `wait`, `nahi`, `matlab`, `rather`, `instead`) and multi-word (`no wait`, `no no`, `i mean`, `i meant`, `make that`, `make it`, `change that to`, `never mind`, `scratch that`) cues. Whenever a cue appears without a following replacement value, `in_correction` stays `True` (blocking commits and dropping any prior internal `committed_id`). Because mentions are resolved by latest position per field, the corrected attribute overwrites only its own field while preserving valid earlier constraints.
- **Late constraints**: `Agent` keeps parsing through the end of the request. If a late constraint invalidates a prior commit (changes `category`/`colour`/`size`/`brand` or sets `max_price < committed_price`), the commit is dropped and re-evaluated. `finish()` checks the final filter set against the request cache and runs a final verification search (with priority filter-relaxation fallback if 0 hits) before returning the final `product_id`.

## 5. Rezolve Labs Capability & Search-Budget Control
- **Rezolve Labs**: Uses **Managed Knowledge Retrieval** (setup via `python rezolve_client.py --setup` to upload `catalogue.csv`) and **Semantic Product Search** (`POST /api/v1/product-discovery/search`, mapping `max_price` to `price_lte` and checking `hasMore` to confirm uniqueness). Keys live in `.env` (template in `.env.example`, never hard-coded). Every Rezolve call is counted via `tools.record_search(1)`. When credentials are absent or the API is unreachable, `RezolveClient` falls back transparently to `tools.search()`.
- **Search-budget control**: Searches are cached by canonical `(category, colour, size, brand, max_price)` tuple, early searches never exceed `MAX_SEARCHES_PER_REQUEST - 1` (reserving budget for `finish()`), and `finish()` reuses a unique cached result with 0 extra searches.

## 6. Evaluation Results (`evaluate.py`)
Evaluated on `dev.jsonl` (300 requests) and verified with a 150/150 held-out split (`dev_train` / `dev_test`):

| Metric | Baseline (`dev.jsonl`) | Our Agent (`dev.jsonl`) | Held-out `dev_test` (150) |
|---|---|---|---|
| Accuracy | 0.527 | **1.000** | **1.000** (baseline 0.547) |
| Wrong Commits | 0 | **0** | **0** |
| Earliness | 0.0% | **8.1%** (1.12 words) | **8.8%** (1.21 words) |
| Searches / Request | 1.53 (wasted 0.53) | **1.25** (wasted 0.25) | **1.29** (wasted 0.29) |
| Latency / Word | 0.00 ms | **0.11 ms** (p95 0.39 ms) | **0.11 ms** (p95 0.39 ms) |
| **SCORE** | **20.0** | **44.4** | **44.7** (baseline 20.9) |

By tag on `dev.jsonl`: `plain` **45.1** (acc 1.000, earliness 9.2%), `code_mixed` **45.1** (acc 1.000, earliness 9.4%), `correction` **43.5** (acc 1.000, earliness 6.5%), `late_constraint` **42.3** (acc 1.000, earliness 5.8%). Filter accuracy at last word: `category 1.00`, `colour 1.00`, `size 1.00`, `brand 1.00`, `max_price 1.00`.



## 7. Rezolve Labs Capabilities Used

Our project, Anticipatory Commerce, uses the following Rezolve Labs capabilities:

1. **Managed Knowledge Retrieval:** Helps manage the product catalogue for product discovery.

2. **Semantic Product Search:** Helps identify relevant products based on the meaning of customer shopping requests.

3. **Product Discovery API:** Helps retrieve matching products from the product catalogue.

These capabilities support our shopping assistant in understanding customer requirements and finding suitable products.