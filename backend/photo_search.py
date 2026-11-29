"""Stage 5 Photo Search: image validation, Vision API / Pillow colour+shape classification, and shared pipeline search."""
import base64
import io
import json
import math
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageStat, UnidentifiedImageError

CATALOGUE_CATEGORIES = [
    "running shoes", "sneakers", "sandals", "t-shirts", "shirts", "hoodies",
    "jackets", "jeans", "track pants", "kurtas", "dresses", "backpacks",
    "caps", "headphones", "watches", "wallets",
]

CATALOGUE_COLOUR_RGB: Dict[str, Tuple[int, int, int]] = {
    "black": (28, 30, 36),
    "navy": (28, 48, 88),
    "grey": (128, 134, 144),
    "blue": (46, 110, 214),
    "white": (242, 244, 248),
    "olive": (92, 107, 60),
    "red": (200, 48, 48),
    "maroon": (110, 31, 45),
    "green": (43, 128, 76),
    "beige": (216, 200, 173),
    "brown": (117, 76, 46),
    "yellow": (226, 178, 44),
    "pink": (220, 107, 150),
    "tan": (184, 131, 74),
    "gold": (207, 162, 54),
    "silver": (186, 194, 204),
}


@dataclass
class PhotoRecognition:
    recognised: bool
    category: Optional[str] = None
    colour: Optional[str] = None
    confidence: float = 0.0
    method: str = "pillow-vision"
    error: Optional[str] = None


def _nearest_colour(rgb: Tuple[float, float, float]) -> str:
    r, g, b = rgb
    # Handle near-achromatic pixels cleanly by lightness
    spread = max(r, g, b) - min(r, g, b)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if spread < 18:
        if lum < 55:
            return "black"
        if lum > 225:
            return "white"
        if lum > 175:
            return "silver"
        return "grey"

    best_col = "black"
    best_dist = float("inf")
    for col, (cr, cg, cb) in CATALOGUE_COLOUR_RGB.items():
        # Perceptually weighted Euclidean distance
        dr, dg, db = r - cr, g - cg, b - cb
        rmean = 0.5 * (r + cr)
        dist = math.sqrt((2 + rmean / 256.0) * dr * dr + 4 * dg * dg + (2 + (255 - rmean) / 256.0) * db * db)
        if dist < best_dist:
            best_dist = dist
            best_col = col
    return best_col


def _try_vision_api(raw_bytes: bytes, mime_type: str) -> Optional[PhotoRecognition]:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key or gemini_key.startswith("your_"):
        return None
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    prompt = (
        "Classify this shopping product image. Return ONLY valid JSON with keys: "
        '{"recognised": true/false, "category": "<one of: ' + ", ".join(CATALOGUE_CATEGORIES) + '>", '
        '"colour": "<one of: ' + ", ".join(CATALOGUE_COLOUR_RGB.keys()) + '>", "confidence": 0.0-1.0}. '
        "Set recognised=false if the image is not clothing, footwear, or an accessory."
    )
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": mime_type, "data": b64}},
            ]
        }]
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        if not parsed.get("recognised", True):
            return PhotoRecognition(recognised=False, method="gemini-vision", error="Could not recognise a product in this photo.")
        cat = str(parsed.get("category", "")).lower().strip()
        col = str(parsed.get("colour", "")).lower().strip()
        if cat in CATALOGUE_CATEGORIES:
            return PhotoRecognition(
                recognised=True,
                category=cat,
                colour=col if col in CATALOGUE_COLOUR_RGB else None,
                confidence=float(parsed.get("confidence", 0.88)),
                method="gemini-vision",
            )
    except Exception:
        return None
    return None


def _analyse_svg(text: str) -> PhotoRecognition:
    if "<svg" not in text.lower():
        return PhotoRecognition(recognised=False, error="Invalid SVG image.")
    low = text.lower()
    found_cat = next((c for c in sorted(CATALOGUE_CATEGORIES, key=len, reverse=True) if c in low), None)
    found_col = None
    # Check aria-label or metadata text first
    m_aria = re.search(r'aria-label="([^"]+)"', low)
    if m_aria:
        lbl = m_aria.group(1)
        found_cat = found_cat or next((c for c in sorted(CATALOGUE_CATEGORIES, key=len, reverse=True) if c in lbl), None)
        found_col = next((c for c in CATALOGUE_COLOUR_RGB if re.search(rf"\b{re.escape(c)}\b", lbl)), None)
    if not found_col:
        for hex_str in re.findall(r'fill="#([0-9a-f]{6})"', low):
            r, g, b = int(hex_str[0:2], 16), int(hex_str[2:4], 16), int(hex_str[4:6], 16)
            if max(r, g, b) < 235:  # skip light studio background
                found_col = _nearest_colour((r, g, b))
                break
    if not found_cat:
        return PhotoRecognition(recognised=False, error="Could not recognise a catalogue category in this SVG image.")
    return PhotoRecognition(
        recognised=True,
        category=found_cat,
        colour=found_col or "black",
        confidence=0.90,
        method="svg-inspector",
    )


def recognise_photo(raw_bytes: bytes, filename: str = "", content_type: str = "") -> PhotoRecognition:
    """Recognise catalogue category and dominant colour from uploaded image bytes."""
    if not raw_bytes or len(raw_bytes) < 32:
        return PhotoRecognition(recognised=False, error="Empty or invalid image file. Please upload a valid photo.")

    head = raw_bytes[:512].lstrip()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in raw_bytes[:2048].lower()):
        return _analyse_svg(raw_bytes.decode("utf-8", errors="ignore"))

    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im.load()
            w, h = im.size
            if w < 16 or h < 16:
                return PhotoRecognition(recognised=False, error="Image resolution is too small. Please upload a larger photo.")
            rgb_im = im.convert("RGB")
            fmt = (im.format or "PNG").lower()
    except (UnidentifiedImageError, OSError, ValueError):
        return PhotoRecognition(
            recognised=False,
            error="Could not decode this file as an image. Please upload a valid PNG, JPEG, or WEBP photo.",
        )

    mime = content_type if content_type.startswith("image/") else f"image/{fmt}"
    api_res = _try_vision_api(raw_bytes, mime)
    if api_res is not None:
        return api_res

    # Offline Pillow foreground colour + silhouette geometry classifier
    size = 96
    small = rgb_im.resize((size, size))
    pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())

    # Background estimate from outer 3px border
    border: List[Tuple[int, int, int]] = []
    for y in range(size):
        for x in range(size):
            if x < 3 or x >= size - 3 or y < 3 or y >= size - 3:
                border.append(pixels[y * size + x])
    border_sorted = sorted(border)
    bg = border_sorted[len(border_sorted) // 2]

    stat = ImageStat.Stat(small)
    overall_std = sum(stat.stddev) / 3.0

    fg_coords: List[Tuple[int, int]] = []
    fg_pixels: List[Tuple[int, int, int]] = []
    for y in range(size):
        for x in range(size):
            p = pixels[y * size + x]
            dist = math.sqrt((p[0] - bg[0]) ** 2 + (p[1] - bg[1]) ** 2 + (p[2] - bg[2]) ** 2)
            if dist > 26:
                fg_coords.append((x, y))
                fg_pixels.append(p)

    fg_ratio = len(fg_pixels) / float(size * size)
    if fg_ratio < 0.015 or overall_std < 3.0:
        return PhotoRecognition(
            recognised=False,
            error="I could not recognise a product in this photo (image appears blank or uniform). Please try a clearer photo.",
        )

    # Dominant foreground colour (median RGB of foreground)
    rs = sorted(p[0] for p in fg_pixels)
    gs = sorted(p[1] for p in fg_pixels)
    bs = sorted(p[2] for p in fg_pixels)
    mid = len(fg_pixels) // 2
    colour = _nearest_colour((rs[mid], gs[mid], bs[mid]))

    # Geometric silhouette features
    xs = [c[0] for c in fg_coords]
    ys = [c[1] for c in fg_coords]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    bw = max(1, max_x - min_x + 1)
    bh = max(1, max_y - min_y + 1)
    aspect = bw / float(bh)
    fill_ratio = len(fg_coords) / float(bw * bh)

    fg_set = set(fg_coords)
    mid_y = (min_y + max_y) // 2
    mid_x = (min_x + max_x) // 2

    top_half = sum(1 for x, y in fg_coords if y <= mid_y)
    bot_half = max(1, sum(1 for x, y in fg_coords if y > mid_y))
    top_bot_ratio = top_half / float(bot_half)

    # Bottom-center leg gap (useful for jeans / track pants)
    bot_band_y0 = min_y + int(bh * 0.6)
    bot_center_x0 = min_x + int(bw * 0.38)
    bot_center_x1 = min_x + int(bw * 0.62)
    bot_center_total = max(1, (max_y - bot_band_y0 + 1) * (bot_center_x1 - bot_center_x0 + 1))
    bot_center_fg = sum(
        1 for x in range(bot_center_x0, bot_center_x1 + 1) for y in range(bot_band_y0, max_y + 1) if (x, y) in fg_set
    )
    bot_center_fill = bot_center_fg / float(bot_center_total)

    # Center core fill (hollow for headphones, solid for backpacks/watches)
    cx0, cx1 = min_x + int(bw * 0.32), min_x + int(bw * 0.68)
    cy0, cy1 = min_y + int(bh * 0.32), min_y + int(bh * 0.68)
    center_total = max(1, (cx1 - cx0 + 1) * (cy1 - cy0 + 1))
    center_fill = sum(1 for x in range(cx0, cx1 + 1) for y in range(cy0, cy1 + 1) if (x, y) in fg_set) / float(center_total)

    # Horizontal symmetry
    sym_hits = sum(1 for x, y in fg_coords if (max_x - (x - min_x), y) in fg_set)
    sym_x = sym_hits / float(len(fg_coords))

    # Classify category from visual geometry
    if aspect >= 1.25:
        if sym_x >= 0.85 and fill_ratio >= 0.78:
            category = "wallets"
        elif fill_ratio < 0.48:
            category = "sandals"
        elif top_bot_ratio < 0.72:
            category = "running shoes"
        else:
            category = "sneakers"
    elif aspect <= 0.78:
        if bot_center_fill < 0.25 and top_bot_ratio > 0.9:
            category = "jeans"
        elif top_bot_ratio < 0.72:
            category = "dresses"
        elif sym_x > 0.78 and fill_ratio < 0.65:
            category = "watches"
        else:
            category = "kurtas"
    else:
        if center_fill < 0.30 and top_bot_ratio < 1.1:
            category = "headphones"
        elif fill_ratio >= 0.74 and sym_x >= 0.78:
            category = "backpacks"
        elif top_bot_ratio < 0.68 and aspect > 1.05:
            category = "caps"
        elif top_bot_ratio > 1.25:
            category = "t-shirts"
        elif fill_ratio >= 0.58:
            category = "hoodies"
        else:
            category = "jackets"

    return PhotoRecognition(
        recognised=True,
        category=category,
        colour=colour,
        confidence=0.76,
        method="pillow-vision",
    )
