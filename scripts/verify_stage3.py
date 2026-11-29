"""Verify Stage 3 assets: zero broken images, zero missing uses/speech_text, duplicate count, and 10 sample cards."""
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import pipeline


def verify() -> None:
    meta = pipeline.db.list_grouped_metadata()
    res_all = pipeline.search("", limit=500)
    cards = res_all["products"]

    missing_images = 0
    broken_images = 0
    missing_uses = 0
    missing_speech = 0
    missing_alt = 0
    urls = []

    for c in cards:
        url = c.get("image_url", "")
        if not url:
            missing_images += 1
        else:
            urls.append(url)
            if url.startswith("/images/"):
                local_path = ROOT / url.lstrip("/")
                if not local_path.exists() or local_path.stat().st_size == 0:
                    broken_images += 1
            elif url.startswith("http"):
                try:
                    req = urllib.request.Request(url, method="HEAD")
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        if resp.status >= 400:
                            broken_images += 1
                except Exception:
                    broken_images += 1

        if not c.get("use", "").startswith("Used for:"):
            missing_uses += 1
        if not c.get("speech_text"):
            missing_speech += 1
        if not c.get("image_alt"):
            missing_alt += 1

    url_counts = Counter(urls)
    duplicates = sum(cnt - 1 for cnt in url_counts.values() if cnt > 1)

    print(f"Distinct products checked : {len(meta)} (cards returned: {len(cards)})")
    print(f"Missing image URLs        : {missing_images}")
    print(f"Broken image URLs/files   : {broken_images}")
    print(f"Duplicate image URLs      : {duplicates}")
    print(f"Missing 'use' lines       : {missing_uses}")
    print(f"Missing 'speech_text'     : {missing_speech}")
    print(f"Missing 'image_alt'       : {missing_alt}")

    assert len(cards) == len(meta) == 416
    assert missing_images == 0
    assert broken_images == 0
    assert duplicates == 0
    assert missing_uses == 0
    assert missing_speech == 0
    assert missing_alt == 0

    print("\n--- 10 Sample Product Cards ---")
    sample_queries = [
        "black Pacevo running shoes size 9 under 4000",
        "olive Urbanyx size 6 UK slides",
        "Strydo Drift green running shoes",
        "Urbanyx grey hoodie M",
        "Sonquil blue headphones",
        "Tanaro maroon kurta XS",
        "Northweft brown jacket XL",
        "Carrafel navy backpack",
        "Horavo gold watch",
        "Ledgerly black wallet",
    ]
    for i, q in enumerate(sample_queries, 1):
        out = pipeline.search(q, limit=1)
        card = out["products"][0]
        print(
            f"{i:2d}. [{card['product_id']}] {card['title']} | {card['category']} | {card['colour']} | Rs.{card['price']}\n"
            f"    use        : {card['use']}\n"
            f"    image_url  : {card['image_url']}\n"
            f"    image_alt  : {card['image_alt']}\n"
            f"    speech_text: {card['speech_text']}"
        )


if __name__ == "__main__":
    verify()
