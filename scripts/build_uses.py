"""Generate uses.json ("Used for: ..." per product) once from catalogue descriptions + templates/LLM.

Never called at search time. Output is stored in uses.json and loaded by the backend at start-up.
"""
import argparse
import csv
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rezolve_client import load_dotenv

CATALOGUE_PATH = ROOT / "catalogue.csv"
USES_PATH = ROOT / "uses.json"

CATEGORY_BASE_USES: Dict[str, str] = {
    "running shoes": "running, cardio training, and daily workouts",
    "sneakers": "everyday casual wear, college, and city walks",
    "sandals": "relaxed daily wear, beach outings, and quick errands",
    "t-shirts": "everyday casual outfits and warm-weather layering",
    "shirts": "smart-casual office days and evening outings",
    "hoodies": "cool-weather layering, travel, and relaxed lounging",
    "jackets": "outdoor layering, windy commutes, and cool evenings",
    "jeans": "everyday denim wear and casual weekend outings",
    "track pants": "gym sessions, jogging, and relaxed athleisure wear",
    "kurtas": "festive occasions, family gatherings, and breathable daily wear",
    "dresses": "parties, dinner outings, and effortless daytime styling",
    "backpacks": "daily commutes, college carry, and short trips",
    "caps": "sun protection, outdoor runs, and casual street style",
    "headphones": "music listening, calls, and focused work or travel",
    "watches": "daily timekeeping, office wear, and formal styling",
    "wallets": "organizing cards, cash, and everyday pocket carry",
}


def product_key(title: str, colour: str) -> str:
    return f"{title.strip()}||{colour.strip().lower()}"


def _extract_feature_use(category: str, title: str, description: str) -> str:
    """Synthesize a crisp, natural 'Used for: ...' phrase from title + catalogue description."""
    t = title.lower()
    d = description.lower()

    # Extract trailing clause after "for ..." in description when informative
    m_for = re.search(r"\bfor\s+([^.]+)", d)
    desc_for = m_for.group(1).strip() if m_for else ""

    if category == "running shoes":
        if "trail" in d or "wet roads" in d or "park" in d:
            return "Used for: outdoor runs, park trails, and wet-road grip"
        if "tempo" in d or "light" in d or "breathable" in d:
            return "Used for: tempo runs, speed sessions, and gym workouts"
        if "cushion" in d or "long" in d:
            return "Used for: long-distance road running and daily training"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "sneakers":
        if "retro" in t or "court" in t:
            return "Used for: retro street styling, college, and weekend outings"
        if "platform" in t:
            return "Used for: statement casual outfits and city walks"
        if "canvas" in t or "suede" in t:
            return "Used for: everyday walking, campus days, and casual hangouts"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "sandals":
        if "slide" in t or "flip" in t:
            return "Used for: post-workout recovery, poolside, and casual home wear"
        if "trek" in t or "strap" in t:
            return "Used for: daily walks, warm-weather travel, and outdoor errands"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "headphones":
        if "gaming" in t:
            return "Used for: immersive gaming, voice chat, and long sessions"
        if "noise-cancelling" in t:
            return "Used for: focused work, flights, and noise-free music listening"
        if "kids" in t:
            return "Used for: safe kids' learning, movies, and travel listening"
        if "studio" in t:
            return "Used for: studio-grade music listening and extended playback"
        if "wireless" in t:
            return "Used for: wireless commutes, calls, and everyday music"
        return f"Used for: {CATEGORY_BASE_USES[category]}"

    if category == "backpacks":
        if "anti-theft" in t:
            return "Used for: secure city commutes, transit, and tech carry"
        if "laptop" in t:
            return "Used for: office commutes, laptop protection, and rainy-day travel"
        if "travel" in t:
            return "Used for: weekend getaways, flights, and heavy packing"
        if "school" in t:
            return "Used for: school, college textbooks, and daily organization"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "watches":
        if "chronograph" in t:
            return "Used for: precision timing, business wear, and dress occasions"
        if "digital sport" in t:
            return "Used for: workout tracking, outdoor sports, and rugged daily wear"
        if "field" in t:
            return "Used for: outdoor adventures and everyday casual timekeeping"
        if "minimal" in t or "dress" in t:
            return "Used for: formal events, office styling, and clean daily wear"
        return f"Used for: {CATEGORY_BASE_USES[category]}"

    if category == "wallets":
        if "rfid" in d:
            return "Used for: secure card storage, RFID protection, and daily carry"
        if "card holder" in t:
            return "Used for: slim front-pocket card and cash carry"
        if "trifold" in t:
            return "Used for: organizing multiple cards, IDs, and bills"
        return f"Used for: {CATEGORY_BASE_USES[category]}"

    if category == "jackets":
        if "rain" in t or "windcheater" in t:
            return "Used for: rainy commutes, windy weather, and outdoor layering"
        if "puffer" in t or "quilted" in t:
            return "Used for: cold-weather warmth, winter travel, and evening walks"
        if "bomber" in t or "denim" in t:
            return "Used for: smart-casual layering and weekend outings"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "kurtas":
        if "silk" in t or "chikankari" in t or "pathani" in t:
            return "Used for: weddings, festive celebrations, and traditional events"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if category == "caps":
        if "running" in t:
            return "Used for: sunny outdoor runs, training, and sweat control"
        if "trucker" in t:
            return "Used for: breathable summer outings and casual street wear"
        return f"Used for: {desc_for or CATEGORY_BASE_USES[category]}"

    if desc_for and len(desc_for) >= 6:
        return f"Used for: {desc_for}"
    return f"Used for: {CATEGORY_BASE_USES.get(category, 'everyday wear and versatility')}"


def _maybe_llm_use(title: str, category: str, description: str, gemini_key: str) -> Optional[str]:
    if not gemini_key:
        return None
    prompt = (
        f"Write one concise phrase (max 8 words) starting with 'Used for: ' explaining what this product is used for.\n"
        f"Product: {title} ({category})\nDescription: {description}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip().splitlines()[0].strip()
        if not text.lower().startswith("used for:"):
            text = f"Used for: {text}"
        return text.rstrip(".")
    except Exception:
        return None


def build_uses(use_llm: bool = False) -> Dict[str, Any]:
    load_dotenv(ROOT / ".env")
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip() if use_llm else ""
    if gemini_key.startswith("your_"):
        gemini_key = ""

    with open(CATALOGUE_PATH, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    distinct: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        k = product_key(r["title"], r["colour"])
        if k not in distinct:
            distinct[k] = r

    # Cache by (title_without_colour, category, description) so same model across colours stays consistent
    model_cache: Dict[str, str] = {}
    uses_map: Dict[str, str] = {}

    for k, r in sorted(distinct.items(), key=lambda kv: kv[1]["product_id"]):
        title = r["title"].strip()
        cat = r["category"].strip().lower()
        desc = r["description"].strip()
        base_title = title.split(",")[0].strip()
        cache_key = f"{base_title}||{cat}"

        if cache_key not in model_cache:
            use_line = _maybe_llm_use(title, cat, desc, gemini_key) if gemini_key else None
            if not use_line:
                use_line = _extract_feature_use(cat, title, desc)
            model_cache[cache_key] = use_line

        uses_map[k] = model_cache[cache_key]

    USES_PATH.write_text(json.dumps(uses_map, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"total_products": len(uses_map), "unique_use_lines": len(set(uses_map.values()))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Generate uses.json for all distinct products")
    ap.add_argument("--llm", action="store_true", help="Optionally use GEMINI_API_KEY from .env")
    args = ap.parse_args()
    summary = build_uses(use_llm=args.llm)
    print("Built uses.json:", json.dumps(summary, indent=2))
