"""Run 15 representative queries through the shared search pipeline and print a summary table."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.pipeline import SharedSearchPipeline

SAMPLES = [
    ("typed", "black Pacevo running shoes size 9 under 4000"),
    ("typed", "olive Urbanyx size 6 UK slides not more than seven hundred"),
    ("typed", "Strydo Drift green running shoes"),
    ("typed", "blak Pacvo snekers size 9"),
    ("typed", "hodie Urbanyx grey M under 1.5k"),
    ("typed", "headfones Sonquil blue under 7500"),
    ("typed", "maroon Tanaro kurta XS max 1500"),
    ("typed", "brown Northweft jacket extra large budget 4000"),
    ("voice", "Loomsy black, no wait, white sneakers size 8"),
    ("voice", "Strydo navy running sneakers size 9, sorry, I meant size ten"),
    ("voice", "I need floaters in olive, budget one thousand, size 9 UK. and from Strydo please"),
    ("voice", "mujhe gulabi Mehrin dress XS saadhe teen hazaar tak chahiye"),
    ("voice", "ek Carrafel navy blue backpack below 1500 chahiye"),
    ("voice", "bhaiya, dikhao olive Urbanyx jacket size S dhai hazaar tak"),
    ("typed", "Strydo navy running shoes size 9 under 100"),
]


def main() -> None:
    pipe = SharedSearchPipeline()
    for idx, (src, q) in enumerate(SAMPLES, 1):
        res = pipe.search(q, source=src)
        items = res["products"] if res["exact_match"] else res["similar_products"]
        top = items[0] if items else None
        top_str = (
            f"{top['product_id']} ({top['title']}, Rs.{top['price']}, sizes={top['sizes'] or ['one-size']})"
            + (" [SIMILAR]" if not res["exact_match"] else "")
            if top
            else "None"
        )
        print(
            f"{idx:2d} | {src:5s} | {q} || corr={res['corrected_query'] if res['was_corrected'] else '-'} "
            f"|| filters={ {k: v for k, v in res['filters'].items() if v is not None} } "
            f"|| exact={res['exact_match']} count={len(items)} || top={top_str}"
        )


if __name__ == "__main__":
    main()
