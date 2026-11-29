"""Build images_map.json and curated local product images (with optional Unsplash/Pexels/Pixabay API support).

Usage:
    python scripts/build_images.py              # uses API keys from .env if present, else generates curated local images/
    python scripts/build_images.py --local-only # force curated local SVG images in images/
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rezolve_client import load_dotenv

CATALOGUE_PATH = ROOT / "catalogue.csv"
IMAGES_DIR = ROOT / "images"
IMAGES_MAP_PATH = ROOT / "images_map.json"

COLOUR_PALETTE: Dict[str, Tuple[str, str, str]] = {
    # (primary_fill, dark_shade, accent_highlight)
    "black": ("#23262d", "#111318", "#565d6d"),
    "navy": ("#1e3358", "#101e38", "#4d6fa6"),
    "grey": ("#7b828e", "#525863", "#b4bac4"),
    "blue": ("#2c6cd6", "#1a4999", "#78a9f5"),
    "white": ("#f3f5f8", "#cfd5df", "#ffffff"),
    "olive": ("#5c6b3c", "#3c4724", "#8d9e66"),
    "red": ("#c93232", "#8b1d1d", "#ed6b6b"),
    "maroon": ("#6e1f2d", "#451019", "#a34656"),
    "green": ("#2b7a4b", "#194f2f", "#5eb580"),
    "beige": ("#d8c8ad", "#ae9c7e", "#efe5d3"),
    "brown": ("#754c2e", "#4c2f19", "#a67754"),
    "yellow": ("#e2b22c", "#ad8315", "#f6d56b"),
    "pink": ("#dc6b96", "#a8446b", "#f3a3c1"),
    "tan": ("#b8834a", "#855b2c", "#d9ac79"),
    "gold": ("#cfa236", "#96711a", "#f0cf73"),
    "silver": ("#b5bcc6", "#838b97", "#e2e6ec"),
}


def product_key(title: str, colour: str) -> str:
    return f"{title.strip()}||{colour.strip().lower()}"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _category_svg_shape(category: str, title: str, primary: str, dark: str, accent: str) -> str:
    """Return detailed category-accurate vector artwork tinted in the product's exact colour."""
    t_low = title.lower()
    stripe = "#f8fafc" if primary != "#f3f5f8" else "#334155"

    if category == "running shoes":
        return f"""
        <ellipse cx="160" cy="184" rx="102" ry="12" fill="#0f172a" opacity="0.12"/>
        <path d="M56 154 C62 128, 86 118, 108 112 L134 86 L154 96 C170 118, 206 128, 256 138 C268 141, 272 154, 266 164 L56 164 Z" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <path d="M52 162 L268 162 C270 172, 260 178, 244 178 L66 178 C54 178, 50 170, 52 162 Z" fill="#ffffff" stroke="{dark}" stroke-width="2.5"/>
        <path d="M58 176 L256 176 L250 182 L64 182 Z" fill="{dark}"/>
        <path d="M126 116 L178 142 M136 108 L186 132" stroke="{accent}" stroke-width="4.5" stroke-linecap="round"/>
        <path d="M142 94 L156 104 M150 100 L164 110 M158 106 L172 116" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        """

    if category == "sneakers":
        return f"""
        <ellipse cx="160" cy="184" rx="100" ry="11" fill="#0f172a" opacity="0.12"/>
        <path d="M62 154 L68 114 L106 110 L132 88 L164 102 C188 120, 224 128, 256 136 C264 140, 266 154, 262 160 L62 160 Z" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <rect x="58" y="158" width="206" height="16" rx="6" fill="#f8fafc" stroke="{dark}" stroke-width="2.5"/>
        <line x1="62" y1="166" x2="260" y2="166" stroke="{accent}" stroke-width="2"/>
        <path d="M138 96 L154 104 M146 103 L162 111 M154 110 L170 118" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        """

    if category == "sandals":
        return f"""
        <ellipse cx="160" cy="180" rx="102" ry="11" fill="#0f172a" opacity="0.12"/>
        <path d="M58 156 C58 148, 74 146, 160 148 C246 150, 264 152, 264 162 C264 172, 246 176, 160 176 C74 176, 58 168, 58 156 Z" fill="{dark}"/>
        <path d="M62 152 C74 144, 248 144, 260 156 C250 162, 72 162, 62 152 Z" fill="{accent}"/>
        <path d="M96 150 C98 118, 134 114, 152 148" fill="none" stroke="{primary}" stroke-width="18" stroke-linecap="round"/>
        <path d="M158 148 C172 118, 212 120, 224 152" fill="none" stroke="{primary}" stroke-width="18" stroke-linecap="round"/>
        <path d="M96 150 C98 118, 134 114, 152 148" fill="none" stroke="{dark}" stroke-width="2"/>
        """

    if category == "t-shirts":
        vneck = "v-neck" in t_low
        neck = '<path d="M136 62 L160 88 L184 62" fill="#f8fafc" stroke="' + dark + '" stroke-width="2.5"/>' if vneck else '<path d="M136 62 Q160 82 184 62" fill="#f8fafc" stroke="' + dark + '" stroke-width="2.5"/>'
        pocket = f'<rect x="174" y="102" width="24" height="26" rx="3" fill="{accent}" stroke="{dark}" stroke-width="1.8"/>' if "pocket" in t_low else ""
        graphic = f'<circle cx="160" cy="126" r="22" fill="{accent}" opacity="0.55"/><path d="M148 126 L160 112 L172 126 Z" fill="{stripe}" opacity="0.8"/>' if "graphic" in t_low else ""
        return f"""
        <path d="M110 64 L136 62 L184 62 L210 64 L252 94 L232 124 L208 110 L208 198 L112 198 L112 110 L88 124 L68 94 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        {neck}{pocket}{graphic}
        """

    if category == "shirts":
        return f"""
        <path d="M114 62 L138 56 L182 56 L206 62 L248 94 L232 184 L210 184 L208 112 L208 198 L112 198 L112 112 L110 184 L88 184 L72 94 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <path d="M138 56 L152 78 L160 66 L168 78 L182 56" fill="{accent}" stroke="{dark}" stroke-width="2"/>
        <line x1="160" y1="68" x2="160" y2="196" stroke="{dark}" stroke-width="2"/>
        <rect x="172" y="104" width="22" height="24" rx="2" fill="{accent}" stroke="{dark}" stroke-width="1.5"/>
        <circle cx="160" cy="92" r="2.5" fill="{stripe}"/><circle cx="160" cy="120" r="2.5" fill="{stripe}"/><circle cx="160" cy="148" r="2.5" fill="{stripe}"/>
        """

    if category == "hoodies":
        return f"""
        <path d="M124 62 C128 38, 192 38, 196 62 L214 68 L252 102 L236 184 L212 184 L210 116 L210 198 L110 198 L110 116 L108 184 L84 184 L68 102 L106 68 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <path d="M130 62 Q160 88 190 62 Q160 44 130 62 Z" fill="{dark}"/>
        <line x1="150" y1="74" x2="148" y2="104" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="170" y1="74" x2="172" y2="104" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        <path d="M126 154 L194 154 L200 184 L120 184 Z" fill="{accent}" stroke="{dark}" stroke-width="2"/>
        """

    if category == "jackets":
        quilted = (
            f'<line x1="112" y1="118" x2="208" y2="118" stroke="{dark}" stroke-width="1.8" opacity="0.6"/>'
            f'<line x1="112" y1="146" x2="208" y2="146" stroke="{dark}" stroke-width="1.8" opacity="0.6"/>'
            f'<line x1="112" y1="174" x2="208" y2="174" stroke="{dark}" stroke-width="1.8" opacity="0.6"/>'
            if ("puffer" in t_low or "quilted" in t_low)
            else ""
        )
        return f"""
        <path d="M114 60 L138 50 L182 50 L206 60 L250 94 L236 184 L212 184 L208 112 L208 198 L112 198 L112 112 L108 184 L84 184 L70 94 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <rect x="136" y="48" width="48" height="18" rx="4" fill="{dark}"/>
        <line x1="160" y1="66" x2="160" y2="198" stroke="{stripe}" stroke-width="3"/>
        <line x1="126" y1="140" x2="142" y2="164" stroke="{dark}" stroke-width="3" stroke-linecap="round"/>
        <line x1="194" y1="140" x2="178" y2="164" stroke="{dark}" stroke-width="3" stroke-linecap="round"/>
        {quilted}
        """

    if category == "jeans":
        return f"""
        <path d="M108 50 L212 50 L220 198 L174 198 L160 116 L146 198 L100 198 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <rect x="108" y="50" width="104" height="14" fill="{dark}"/>
        <path d="M112 72 Q128 84 134 66 M208 72 Q192 84 186 66" fill="none" stroke="{accent}" stroke-width="2.5"/>
        <line x1="160" y1="64" x2="160" y2="104" stroke="{accent}" stroke-width="2"/>
        <circle cx="160" cy="57" r="3" fill="#d4af37"/>
        """

    if category == "track pants":
        return f"""
        <path d="M110 50 L210 50 L216 196 L176 196 L160 116 L144 196 L104 196 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <rect x="110" y="50" width="100" height="14" rx="4" fill="{dark}"/>
        <line x1="154" y1="62" x2="150" y2="82" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="166" y1="62" x2="170" y2="82" stroke="{stripe}" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="112" y1="68" x2="106" y2="192" stroke="{accent}" stroke-width="4"/>
        <line x1="208" y1="68" x2="214" y2="192" stroke="{accent}" stroke-width="4"/>
        """

    if category == "kurtas":
        return f"""
        <path d="M116 58 L142 52 L178 52 L204 58 L244 92 L230 182 L206 182 L204 114 L212 204 L108 204 L116 114 L114 182 L90 182 L76 92 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <rect x="142" y="48" width="36" height="10" rx="3" fill="{dark}"/>
        <rect x="155" y="58" width="10" height="46" rx="2" fill="{accent}" stroke="{dark}" stroke-width="1.5"/>
        <line x1="160" y1="160" x2="160" y2="204" stroke="{dark}" stroke-width="1.5" stroke-dasharray="3 3"/>
        """

    if category == "dresses":
        return f"""
        <path d="M126 52 L140 52 L146 72 Q160 80 174 72 L180 52 L194 52 L202 96 L188 112 L224 202 L96 202 L132 112 L118 96 Z" fill="{primary}" stroke="{dark}" stroke-width="3" stroke-linejoin="round"/>
        <path d="M132 112 Q160 120 188 112" fill="none" stroke="{accent}" stroke-width="4"/>
        <path d="M142 128 L130 198 M160 128 L160 198 M178 128 L190 198" stroke="{dark}" stroke-width="1.5" opacity="0.45"/>
        """

    if category == "backpacks":
        return f"""
        <path d="M136 52 C136 36, 184 36, 184 52" fill="none" stroke="{dark}" stroke-width="6" stroke-linecap="round"/>
        <rect x="96" y="56" width="128" height="146" rx="28" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <rect x="112" y="116" width="96" height="68" rx="14" fill="{accent}" stroke="{dark}" stroke-width="2.5"/>
        <line x1="114" y1="104" x2="206" y2="104" stroke="{dark}" stroke-width="3" stroke-linecap="round"/>
        <rect x="154" y="100" width="12" height="8" rx="2" fill="{stripe}"/>
        """

    if category == "caps":
        return f"""
        <ellipse cx="160" cy="172" rx="90" ry="10" fill="#0f172a" opacity="0.1"/>
        <path d="M84 142 C84 82, 224 82, 224 142 Z" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <path d="M154 88 C142 108, 140 126, 140 142 M154 88 C170 108, 174 126, 174 142" fill="none" stroke="{dark}" stroke-width="2"/>
        <circle cx="154" cy="86" r="4.5" fill="{accent}" stroke="{dark}" stroke-width="1.5"/>
        <path d="M142 142 L254 146 C264 152, 254 166, 226 164 L84 150 Z" fill="{dark}" stroke="{dark}" stroke-width="2"/>
        """

    if category == "headphones":
        return f"""
        <path d="M90 142 C90 66, 230 66, 230 142" fill="none" stroke="{dark}" stroke-width="14" stroke-linecap="round"/>
        <path d="M96 138 C96 74, 224 74, 224 138" fill="none" stroke="{primary}" stroke-width="8" stroke-linecap="round"/>
        <rect x="74" y="124" width="32" height="58" rx="14" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <rect x="214" y="124" width="32" height="58" rx="14" fill="{primary}" stroke="{dark}" stroke-width="3"/>
        <rect x="98" y="130" width="12" height="46" rx="6" fill="{accent}"/>
        <rect x="210" y="130" width="12" height="46" rx="6" fill="{accent}"/>
        """

    if category == "watches":
        return f"""
        <rect x="138" y="34" width="44" height="54" rx="6" fill="{dark}"/>
        <rect x="138" y="152" width="44" height="54" rx="6" fill="{dark}"/>
        <circle cx="160" cy="120" r="46" fill="{primary}" stroke="{dark}" stroke-width="4"/>
        <circle cx="160" cy="120" r="36" fill="#f8fafc" stroke="{accent}" stroke-width="2.5"/>
        <line x1="160" y1="120" x2="160" y2="96" stroke="#1e293b" stroke-width="3.5" stroke-linecap="round"/>
        <line x1="160" y1="120" x2="180" y2="128" stroke="#1e293b" stroke-width="2.5" stroke-linecap="round"/>
        <circle cx="160" cy="120" r="3.5" fill="{primary}"/>
        """

    # wallets (default)
    return f"""
    <ellipse cx="160" cy="182" rx="92" ry="10" fill="#0f172a" opacity="0.1"/>
    <rect x="74" y="76" width="172" height="102" rx="14" fill="{primary}" stroke="{dark}" stroke-width="3"/>
    <rect x="82" y="84" width="156" height="86" rx="10" fill="none" stroke="{accent}" stroke-width="2" stroke-dasharray="5 4"/>
    <path d="M160 76 L160 178" stroke="{dark}" stroke-width="2.5"/>
    <rect x="186" y="114" width="62" height="26" rx="6" fill="{dark}"/>
    <circle cx="198" cy="127" r="4" fill="{accent}"/>
    """


def _render_local_svg(row: Dict[str, Any], out_path: Path) -> None:
    title = row["title"].strip()
    brand = row["brand"].strip()
    category = row["category"].strip()
    colour = row["colour"].strip().lower()
    primary, dark, accent = COLOUR_PALETTE.get(colour, ("#475569", "#1e293b", "#94a3b8"))

    digest = hashlib.md5(f"{title}|{colour}".encode("utf-8")).hexdigest()
    bg1 = f"#{digest[:2]}f4ff" if colour != "white" else "#e8eef7"
    # Soft neutral studio gradient slightly tinted per product hash
    r_off = 236 + (int(digest[0:2], 16) % 16)
    g_off = 238 + (int(digest[2:4], 16) % 14)
    b_off = 244 + (int(digest[4:6], 16) % 12)
    bg_hex = f"#{r_off:02x}{g_off:02x}{b_off:02x}"

    shape = _category_svg_shape(category, title, primary, dark, accent)
    short_title = title.split(",")[0].strip()
    safe_brand = brand.replace("&", "&amp;")
    safe_short = short_title.replace("&", "&amp;")
    safe_col = colour.title()

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240" width="320" height="240" role="img" aria-label="{safe_short}, {safe_col} {category}">
  <defs>
    <linearGradient id="bg-{digest[:6]}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{bg_hex}"/>
      <stop offset="100%" stop-color="#e5eaf3"/>
    </linearGradient>
  </defs>
  <rect width="320" height="240" rx="14" fill="url(#bg-{digest[:6]})"/>
  <circle cx="278" cy="36" r="14" fill="{primary}" stroke="{dark}" stroke-width="2"/>
  <text x="18" y="28" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#475569">{safe_brand.upper()}</text>
  <text x="18" y="43" font-family="Segoe UI, Arial, sans-serif" font-size="10" fill="#64748b">{safe_col} · {category}</text>
  {shape}
  <text x="160" y="224" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="600" fill="#334155">{safe_short[:36]}</text>
</svg>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")


def _fetch_unsplash(query: str, key: str, per_page: int = 30) -> List[str]:
    url = (
        "https://api.unsplash.com/search/photos?"
        + urllib.parse.urlencode({"query": query, "per_page": per_page, "orientation": "landscape"})
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Client-ID {key}"})
    with urllib.request.urlopen(req, timeout=8.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [item["urls"]["regular"] for item in data.get("results", []) if item.get("urls", {}).get("regular")]


def _fetch_pexels(query: str, key: str, per_page: int = 40) -> List[str]:
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode({"query": query, "per_page": per_page})
    req = urllib.request.Request(url, headers={"Authorization": key})
    with urllib.request.urlopen(req, timeout=8.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [p["src"]["medium"] for p in data.get("photos", []) if p.get("src", {}).get("medium")]


def _fetch_pixabay(query: str, key: str, per_page: int = 40) -> List[str]:
    url = (
        "https://pixabay.com/api/?"
        + urllib.parse.urlencode({"key": key, "q": query, "image_type": "photo", "per_page": per_page})
    )
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=8.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [h["webformatURL"] for h in data.get("hits", []) if h.get("webformatURL")]


def build_images(local_only: bool = False) -> Dict[str, Any]:
    load_dotenv(ROOT / ".env")

    with open(CATALOGUE_PATH, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    # Distinct products by (title, colour)
    distinct: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        k = product_key(r["title"], r["colour"])
        if k not in distinct:
            distinct[k] = r

    unsplash_key = "" if local_only else os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    pexels_key = "" if local_only else os.environ.get("PEXELS_API_KEY", "").strip()
    pixabay_key = "" if local_only else os.environ.get("PIXABAY_API_KEY", "").strip()
    for placeholder in ("your_", "YOUR_"):
        if unsplash_key.startswith(placeholder):
            unsplash_key = ""
        if pexels_key.startswith(placeholder):
            pexels_key = ""
        if pixabay_key.startswith(placeholder):
            pixabay_key = ""

    api_pool: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    used_urls: Set[str] = set()
    source_used = "local-curated-svg"
    license_used = "Project-generated curated SVG product illustrations (CC0 / MIT)"

    if unsplash_key or pexels_key or pixabay_key:
        pairs = {(r["colour"].strip().lower(), r["category"].strip().lower()) for r in distinct.values()}
        for col, cat in sorted(pairs):
            q = f"{col} {cat}"
            urls: List[str] = []
            try:
                if unsplash_key:
                    urls = _fetch_unsplash(q, unsplash_key)
                    source_used = "Unsplash API"
                    license_used = "Unsplash License (free commercial/non-commercial use)"
                elif pexels_key:
                    urls = _fetch_pexels(q, pexels_key)
                    source_used = "Pexels API"
                    license_used = "Pexels License (free use)"
                elif pixabay_key:
                    urls = _fetch_pixabay(q, pixabay_key)
                    source_used = "Pixabay API"
                    license_used = "Pixabay Content License (free use)"
            except Exception:
                urls = []
            api_pool[(col, cat)] = urls

    images_map: Dict[str, Dict[str, str]] = {}
    for idx, (k, r) in enumerate(sorted(distinct.items(), key=lambda kv: kv[1]["product_id"]), 1):
        col = r["colour"].strip().lower()
        cat = r["category"].strip().lower()
        title = r["title"].strip()
        alt = f"{title}, {col} {cat}"

        chosen_url: Optional[str] = None
        chosen_source = source_used
        chosen_license = license_used

        for candidate in api_pool.get((col, cat), []):
            if candidate not in used_urls:
                chosen_url = candidate
                used_urls.add(candidate)
                break

        if not chosen_url:
            cat_dir = _slug(cat)
            fname = f"{r['product_id']}_{_slug(title)}.svg"
            rel_path = f"/images/{cat_dir}/{fname}"
            out_file = IMAGES_DIR / cat_dir / fname
            _render_local_svg(r, out_file)
            chosen_url = rel_path
            used_urls.add(chosen_url)
            chosen_source = "local-curated-svg"
            chosen_license = "Project-generated curated SVG product illustrations (CC0 / MIT)"

        images_map[k] = {
            "url": chosen_url,
            "alt": alt,
            "category": cat,
            "colour": col,
            "title": title,
            "source": chosen_source,
            "license": chosen_license,
        }

    IMAGES_MAP_PATH.write_text(json.dumps(images_map, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "total_products": len(images_map),
        "unique_urls": len({v["url"] for v in images_map.values()}),
        "source": source_used,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build images_map.json and curated local images/")
    ap.add_argument("--local-only", action="store_true", help="Skip external APIs and build local curated SVG assets")
    args = ap.parse_args()
    summary = build_images(local_only=args.local_only)
    print("Built images_map.json:", json.dumps(summary, indent=2))
