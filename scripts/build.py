#!/usr/bin/env python3
"""
build.py — Excel → static site generation script

Reads data/animal-sounds-data.xlsx and writes the static site to dist/.
Dependencies: openpyxl, Pillow (pip3 install --user --break-system-packages openpyxl Pillow)

Usage:
    python3 scripts/build.py
"""

import hashlib
import html as html_mod
import json
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlparse

try:
    import openpyxl
except ImportError:
    print("Error: openpyxl is required. Install with: pip3 install --user --break-system-packages openpyxl")
    sys.exit(1)

# ── Paths ─────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = PROJECT_ROOT / "data" / "animal-sounds-data.xlsx"
DIST_DIR = PROJECT_ROOT / "dist"
TEMPLATE_FILE = PROJECT_ROOT / "templates" / "index.html"
ICON_SPRITE_FILE = PROJECT_ROOT / "templates" / "icons.svg"
ASSETS_DIR = PROJECT_ROOT / "assets"
NO_AUDIO_FILE = PROJECT_ROOT / "data" / "no-audio.json"
WIKIPEDIA_FILE = PROJECT_ROOT / "data" / "wikipedia.json"
SITE_URL = "https://koe-zukan.semnil.com"

# Master-data rules checked by validate_data() before anything is written.
ID_PATTERN = re.compile(r"[A-Z][0-9]+")
IMAGE_REF_PREFIX = "https://commons.wikimedia.org/"


def _json_for_script(value):
    """Serialize a Python string for embedding inside an HTML <script> block.

    json.dumps() escapes " and \\ but leaves < > & alone; in a <script>
    context that lets a `</script>` in the payload terminate the block early
    (XSS). Escape the HTML-sensitive chars as \\uXXXX so the result is still
    valid JSON and safe in HTML. Returns the inner string (no surrounding
    quotes) for use inside an already-quoted template slot.
    """
    dumped = json.dumps(value, ensure_ascii=False)[1:-1]
    return (
        dumped.replace("<", "\\u003c")
              .replace(">", "\\u003e")
              .replace("&", "\\u0026")
    )


def _load_no_audio():
    """Load taxonCodes with no audio on Macaulay Library."""
    if NO_AUDIO_FILE.exists():
        with open(NO_AUDIO_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


_NO_AUDIO = _load_no_audio()


def _build_audio_ref(aid, scientific_name, taxon_code):
    """Build audio reference URL from taxonCode.

    Birds use xeno-canto (by scientific name).
    Others use Macaulay Library (by taxonCode), skipped if no audio.
    """
    if not scientific_name:
        return ""
    if aid.startswith("B"):
        # xeno-canto: Genus-species format
        parts = scientific_name.split()
        if len(parts) >= 2:
            return f"https://xeno-canto.org/species/{parts[0]}-{parts[1]}"
        return ""
    if taxon_code and taxon_code not in _NO_AUDIO:
        return f"https://search.macaulaylibrary.org/catalog?taxonCode={taxon_code}&mediaType=audio"
    return ""


def _load_wikipedia():
    """Load the Wikipedia article titles by scientific name and language."""
    with open(WIKIPEDIA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


_WIKIPEDIA = _load_wikipedia()


def _build_wikipedia_ref(lang, scientific_name):
    """Build the URL of the Wikipedia article, empty for a species without one in the language."""
    title = _WIKIPEDIA.get(scientific_name, {}).get(lang)
    if not title:
        return ""
    return f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'), safe='')}"


def extract_data(wb):
    """Excel workbook → Python dicts"""

    # ── Sheet 名称マッピング (names) ──
    ws_name = wb["名称マッピング"]
    name_map = {}
    for row in ws_name.iter_rows(min_row=2, values_only=True):
        if row[0]:
            name_map[str(row[0])] = {
                "scientificName": row[2] or "",
                "englishName": row[3] or "",
                "altJA": row[4] or "",
                "altEN": row[5] or "",
            }

    # ── Sheet オノマトペマッピング (onomatopoeia) ──
    ws_ono = wb["オノマトペマッピング"]
    ono_map = {}
    for row in ws_ono.iter_rows(min_row=2, values_only=True):
        if row[0]:
            aid = str(row[0])
            if aid not in ono_map:
                ono_map[aid] = []
            ono_map[aid].append({
                "lang": row[2] or "",
                "langName": row[3] or "",
                "onomatopoeia": row[4] or "",
                "scene": row[5] or "",
                "note": row[6] or "",
            })

    # ── Sheet 地域マスター (region master) ──
    ws_rm = wb["地域マスター"]
    region_master = {}
    for row in ws_rm.iter_rows(min_row=2, values_only=True):
        if row[0]:
            region_master[str(row[0])] = {
                "nameJA": row[1] or "",
                "nameEN": row[2] or "",
                "areaCode": row[3] or "",
            }

    # ── Sheet 地域マッピング (region mapping) ──
    ws_reg = wb["地域マッピング"]
    region_map = {}
    for row in ws_reg.iter_rows(min_row=2, values_only=True):
        if row[0]:
            aid = str(row[0])
            rid = str(row[2]) if row[2] else ""
            if aid not in region_map:
                region_map[aid] = []
            if rid:
                region_map[aid].append(rid)

    # ── Sheet 分類マッピング (taxonomy mapping) ──
    ws_tax = wb["分類マッピング"]
    tax_map = {}
    for row in ws_tax.iter_rows(min_row=2, values_only=True):
        if row[0] and row[1]:
            tax_map[(str(row[0]), str(row[1]))] = {
                "scientificName": row[2] or "",
                "englishName": row[3] or "",
            }

    # ── Sheet メインデータ (main data) → animals ──
    ws = wb["メインデータ"]
    animals = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        aid = str(row[0])
        names = name_map.get(aid, {})
        onos = ono_map.get(aid, [])
        regions = region_map.get(aid, [])

        resolved_regions = []
        for rid in regions:
            rm = region_master.get(rid, {})
            resolved_regions.append({
                "id": rid,
                "nameJA": rm.get("nameJA", ""),
                "nameEN": rm.get("nameEN", ""),
            })

        class_en = tax_map.get(("綱", str(row[3])), {}).get("englishName", "") if row[3] else ""
        order_en = tax_map.get(("目", str(row[4])), {}).get("englishName", "") if row[4] else ""
        family_en = tax_map.get(("科", str(row[5])), {}).get("englishName", "") if row[5] else ""

        animal = {
            "id": aid,
            "nameJA": row[1] or "",
            "scientificName": names.get("scientificName", ""),
            "nameEN": names.get("englishName", ""),
            "altJA": names.get("altJA", ""),
            "altEN": names.get("altEN", ""),
            "phylum": row[2] or "",
            "class": row[3] or "",
            "classEN": class_en,
            "order": row[4] or "",
            "orderEN": order_en,
            "family": row[5] or "",
            "familyEN": family_en,
            "hasVoice": row[6] or "",
            "onomatopoeiaJA": row[7] or "",
            "voiceMethod": row[8] or "",
            "habitat": row[9] or "",
            "conservation": row[10] or "",
            "imageRef": row[11] or "",
            "note": row[12] or "",
            "audioRef": _build_audio_ref(aid, names.get("scientificName", ""),
                                         str(row[14]) if len(row) > 14 and row[14] else ""),
            "onomatopoeia": onos,
            "regions": resolved_regions,
        }
        animals.append(animal)

    # ── Regions from sheet 地域マスター (flat) ──
    regions_data = []
    for rid, rm in sorted(region_master.items()):
        regions_data.append({"id": rid, **rm})

    return animals, regions_data


def validate_data(animals, regions):
    """Return the problems found in extracted data; an empty list means it may be published.

    Each ID must fully match ID_PATTERN, each non-empty imageRef must start with
    IMAGE_REF_PREFIX, and no string value of an animal or region may contain "{{".
    """
    errors = []
    for a in animals:
        aid = a["id"]
        if not ID_PATTERN.fullmatch(aid):
            errors.append(f"ID {aid!r} does not match {ID_PATTERN.pattern}")
        image_ref = a.get("imageRef")
        if image_ref and not (isinstance(image_ref, str) and image_ref.startswith(IMAGE_REF_PREFIX)):
            errors.append(f"{aid!r}: imageRef {image_ref!r} does not start with {IMAGE_REF_PREFIX}")

    def check_text(value, where):
        if isinstance(value, str):
            if "{{" in value:
                errors.append(f"{where}: value {value!r} contains '{{{{'")
        elif isinstance(value, dict):
            for key, item in value.items():
                check_text(item, f"{where}.{key}")
        elif isinstance(value, list):
            for idx, item in enumerate(value):
                check_text(item, f"{where}[{idx}]")

    for a in animals:
        check_text(a, f"animal {a['id']!r}")
    for r in regions:
        check_text(r, f"region {r.get('id')!r}")
    return errors


def build_stats(animals):
    """Generate stats for template injection."""
    total = len(animals)
    ono_count = sum(len(a["onomatopoeia"]) for a in animals)
    langs = set()
    for a in animals:
        for o in a["onomatopoeia"]:
            if o["lang"]:
                langs.add(o["lang"])
    return {
        "total_species": total,
        "total_onomatopoeia": ono_count,
        "languages": sorted(langs),
        "language_count": len(langs),
    }


def write_json(data, filepath):
    """Write JSON with UTF-8, no ASCII escaping."""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(filepath)
    print(f"  {filepath.name}: {size:,} bytes")


def _apply_placeholders(html, mapping, skip_warn=None):
    """Replace {{KEY}} placeholders in HTML with values from mapping dict."""
    import re
    for key, value in mapping.items():
        html = html.replace(f"{{{{{key}}}}}", str(value))
    remaining = re.findall(r"\{\{[A-Z_]+\}\}", html)
    if skip_warn:
        remaining = [r for r in remaining if r.strip("{}") not in skip_warn]
    if remaining:
        print(f"  WARNING: unreplaced placeholders: {remaining}")
    return html


def _load_icon_sprite():
    """Return the SVG sprite that both page templates embed at {{ICON_SPRITE}}."""
    with open(ICON_SPRITE_FILE, "r", encoding="utf-8") as f:
        return f.read().strip()


def _icon(name):
    """Inline SVG that draws the sprite symbol icon-<name>. The icon is
    decorative, so it is hidden from assistive technology. Mirrored by
    iconSvg() in templates/index.html and templates/species.html."""
    return (
        f'<svg class="icon" aria-hidden="true" focusable="false">'
        f'<use href="#icon-{name}"/></svg>'
    )


def generate_html(animals, template_path, output_path):
    """Read HTML template and inject data if template exists."""
    if template_path.exists():
        with open(template_path, "r", encoding="utf-8") as f:
            html = f.read()
    else:
        # Fallback: copy from dist if template doesn't exist yet
        fallback = output_path
        if fallback.exists():
            print(f"  Using existing {fallback.name} (no template found)")
            return
        print(f"  WARNING: No template at {template_path} and no existing {output_path.name}")
        return

    stats = build_stats(animals)
    html = _apply_placeholders(html, {
        "SITE_URL": SITE_URL,
        "ICON_SPRITE": _load_icon_sprite(),
        "SPECIES_COUNT": stats['total_species'],
        "LANGUAGE_COUNT": stats['language_count'],
        "ONOMATOPOEIA_COUNT": stats['total_onomatopoeia'],
    })

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    size = os.path.getsize(output_path)
    print(f"  {output_path.name}: {size:,} bytes")


def _parse_svg_points(svg_path):
    """Extract polygon points from favicon SVG path data."""
    import re
    with open(svg_path, "r", encoding="utf-8") as f:
        svg = f.read()
    # Anchor to the `d=` attribute so we don't accidentally match id="..." etc.
    match = re.search(r'(?:^|[\s])d="([^"]+)"', svg)
    if not match:
        return []
    coords = re.findall(r"[\d.]+", match.group(1))
    return [(float(coords[i]), float(coords[i + 1])) for i in range(0, len(coords), 2)]


def _find_cjk_fonts():
    """Find CJK fonts across platforms. Returns dict with 'ja', 'ko', 'zh' keys."""
    import sys as _sys
    if _sys.platform == "win32":
        ja_candidates = ["C:/Windows/Fonts/meiryo.ttc", "C:/Windows/Fonts/msgothic.ttc"]
        ko_candidates = ["C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf"]
        zh_candidates = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc"]
    else:
        # Linux: Noto Sans CJK covers all
        noto = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"]
        ja_candidates = ko_candidates = zh_candidates = noto

    def _find(candidates):
        for p in candidates:
            if Path(p).exists():
                return p
        return None

    ja = _find(ja_candidates)
    return {"ja": ja, "ko": _find(ko_candidates) or ja, "zh": _find(zh_candidates) or ja}


def _ogp_base_image():
    """Create base OGP image (gradient + cat silhouette). Returns (Image, font_path) or None."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    W, H = 1200, 630
    # Green-tinted near-black gradient matching the site accent (#047857/#064e3b).
    img = Image.new("RGB", (W, H), (8, 44, 34))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        r = int(8 + (22 - 8) * y / H)
        g = int(44 + (66 - 44) * y / H)
        b = int(34 + (54 - 34) * y / H)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    favicon = ASSETS_DIR / "favicon.svg"
    raw_points = _parse_svg_points(favicon) if favicon.exists() else []
    if raw_points:
        cx, cy, cat_size = 200, 315, 280
        scale = cat_size / 64.0
        points = [(cx + (x - 32) * scale, cy + (y - 38) * scale) for x, y in raw_points]
        # Emerald-600 fill for the cat silhouette.
        draw.polygon(points, fill=(5, 150, 105))

    return img


def generate_ogp(stats, output_path, base_image=None):
    """Generate top-page OGP image (1200x630) with dynamic stats."""
    from PIL import ImageDraw, ImageFont

    base = base_image or _ogp_base_image()
    if base is None:
        print("  WARNING: Pillow not installed, skipping OGP image generation")
        return

    img = base.copy()
    draw = ImageDraw.Draw(img)

    fonts = _find_cjk_fonts()
    font_path = fonts["ja"]
    if font_path:
        title_font = ImageFont.truetype(font_path, 52)
        sub_font = ImageFont.truetype(font_path, 24)
        en_font = ImageFont.truetype(font_path, 20)
    else:
        title_font = ImageFont.load_default()
        sub_font = ImageFont.load_default()
        en_font = ImageFont.load_default()

    white = (255, 255, 255)
    light = (200, 195, 210)
    draw.text((440, 200), "動物の鳴き声図鑑", fill=white, font=title_font)
    draw.text((440, 280), "Animal Sound Encyclopedia", fill=light, font=en_font)
    draw.text((440, 340),
              f"{stats['total_species']}種 × {stats['language_count']}言語のオノマトペを収録",
              fill=light, font=sub_font)
    draw.rectangle([(440, 380), (750, 383)], fill=(5, 150, 105))

    img.save(output_path, "PNG", optimize=True)
    size = os.path.getsize(output_path)
    print(f"  {output_path.name}: {size:,} bytes")


def generate_species_ogp(animals, dist_dir, base_image=None):
    """Generate per-species OGP images at /species/{id}/ogp.png."""
    from PIL import ImageDraw, ImageFont

    base = base_image or _ogp_base_image()
    if base is None:
        print("  WARNING: Pillow not installed, skipping species OGP")
        return

    fonts = _find_cjk_fonts()
    ja_path = fonts["ja"]
    if ja_path:
        name_font = ImageFont.truetype(ja_path, 48)
        ono_font = ImageFont.truetype(ja_path, 64)
        small_font = ImageFont.truetype(ja_path, 18)
    else:
        name_font = ImageFont.load_default()
        ono_font = ImageFont.load_default()
        small_font = ImageFont.load_default()

    # Per-language sub fonts for onomatopoeia
    lang_fonts = {}
    for lang, fp in fonts.items():
        lang_fonts[lang] = ImageFont.truetype(fp, 22) if fp else ImageFont.load_default()
    # English uses ja font
    lang_fonts["en"] = lang_fonts["ja"]

    white = (255, 255, 255)
    light = (200, 195, 210)
    accent = (5, 150, 105)
    count = 0

    for a in animals:
        img = base.copy()
        draw = ImageDraw.Draw(img)

        # Species name (JA)
        draw.text((440, 160), a["nameJA"], fill=white, font=name_font)

        # English name + scientific name
        en_line = a.get("nameEN", "")
        if a.get("scientificName"):
            en_line += f"  ({a['scientificName']})" if en_line else a["scientificName"]
        draw.text((440, 225), en_line, fill=light, font=small_font)

        # Accent line
        draw.rectangle([(440, 260), (750, 263)], fill=accent)

        # Onomatopoeia (JA) — large
        ja_ono = a.get("onomatopoeiaJA", "")
        if ja_ono:
            draw.text((440, 280), ja_ono, fill=accent, font=ono_font)

        # Other language onomatopoeia (use per-language font)
        other_onos = []
        for o in a.get("onomatopoeia", []):
            if o["lang"] != "ja" and o["onomatopoeia"]:
                label = LANG_LABELS.get(o["lang"], o["lang"])
                other_onos.append((o["lang"], f"{label}: {o['onomatopoeia']}"))
        if other_onos:
            y_pos = 360
            for lang, line in other_onos[:3]:
                font = lang_fonts.get(lang, lang_fonts["ja"])
                draw.text((440, y_pos), line, fill=light, font=font)
                y_pos += 30

        # Site name
        draw.text((440, 470), "動物の鳴き声図鑑", fill=(150, 145, 160), font=small_font)

        out_dir = dist_dir / "species" / a["id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        img.save(out_dir / "ogp.png", "PNG", optimize=True)
        count += 1

    total_size = sum(
        f.stat().st_size for f in (dist_dir / "species").rglob("ogp.png")
    )
    print(f"  {count} species OGP images ({total_size:,} bytes total)")


SPECIES_TEMPLATE = PROJECT_ROOT / "templates" / "species.html"

CONSERVATION_JA = {
    "LC": "低懸念", "NT": "準絶滅危惧", "VU": "危急", "EN": "絶滅危惧",
    "CR": "深刻な危機", "DD": "データ不足", "NE": "未評価", "EW": "野生絶滅", "EX": "絶滅",
}

# Voice-method translations mirror VOICE_METHOD_EN in templates/index.html so
# species pages can switch the displayed voice-method text without round-tripping
# through the Japanese label.
VOICE_METHOD_EN = {
    "声帯": "Vocal cords", "鳴管": "Syrinx", "鳴嚢共鳴": "Vocal sac",
    "翅の振動音": "Wing vibration", "翅の摩擦音": "Wing stridulation", "翅摩擦": "Wing stridulation",
    "喉": "Throat", "喉・鼻": "Throat/Nose", "喉（喉袋共鳴）": "Throat (gular pouch)",
    "気門音": "Spiracle", "浮き袋振動": "Swim bladder", "浮袋振動": "Swim bladder",
    "甲羅振動": "Shell vibration", "殻の開閉音": "Shell clapping", "殻摩擦": "Shell stridulation",
    "触角摩擦音": "Antenna stridulation", "鋏摩擦": "Claw stridulation",
    "歯の摩擦音": "Dental stridulation", "歯ぎしり": "Teeth grinding", "咽頭歯": "Pharyngeal teeth",
    "打撃音": "Percussion", "摂食音": "Feeding sound",
    "尾の発音器": "Tail rattle", "尾部振動": "Tail vibration",
    "キャビテーション": "Cavitation", "その他": "Other", "鳴き声なし": "Silent",
}

LANG_LABELS = {"ja": "日本語", "en": "English", "ko": "한국어", "zh": "中文"}

# Onomatopoeia language names spelled in Japanese, used for the initial
# aria-label on .ono-play buttons (the species page is initially rendered
# in Japanese; JS rewrites the labels per UI language afterwards).
LANG_LABELS_JA = {"ja": "日本語", "en": "英語", "ko": "韓国語", "zh": "中国語"}

# Matches CLASS_INFO in templates/index.html so cards and species pages show
# the same class-specific tag color / icon. "icon" is the name
# of a symbol in templates/icons.svg (icon-<name>).
CLASS_INFO = {
    "鳥綱":     {"en": "Birds",       "icon": "bird",   "css": "class-bird"},
    "哺乳綱":   {"en": "Mammals",     "icon": "paw",    "css": "class-mammal"},
    "昆虫綱":   {"en": "Insects",     "icon": "insect", "css": "class-insect"},
    "両生綱":   {"en": "Amphibians",  "icon": "frog",   "css": "class-amphibian"},
    "爬虫綱":   {"en": "Reptiles",    "icon": "lizard", "css": "class-reptile"},
    "硬骨魚綱": {"en": "Fish",        "icon": "fish",   "css": "class-fish"},
    "甲殻綱":   {"en": "Crustaceans", "icon": "crab",   "css": "class-other"},
    "二枚貝綱": {"en": "Bivalves",    "icon": "shell",  "css": "class-other"},
}
# Used for a class that CLASS_INFO does not list.
CLASS_INFO_FALLBACK = {"icon": "generic", "css": "class-other"}


def _json_for_inline_script(obj):
    """Serialize a Python value to JSON safe to embed inside an inline <script>.

    `json.dumps()` escapes " and \\ but leaves <, >, & alone; in a <script>
    context that lets `</script>` in the payload terminate the block early.
    Encode the HTML-sensitive characters as \\uXXXX so the JSON stays valid
    and the script body cannot be split (OWASP recommendation).
    """
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _build_species_payload(a):
    """Build the i18n-ready species payload that is embedded in species pages."""
    ono = []
    for o in a.get("onomatopoeia", []):
        if o.get("onomatopoeia"):
            ono.append({
                "lang": o.get("lang", ""),
                "ono": o.get("onomatopoeia", ""),
                "scene": o.get("scene", ""),
            })

    voice_method_ja = a.get("voiceMethod", "") or ""
    voice_method_en = VOICE_METHOD_EN.get(voice_method_ja, voice_method_ja)

    return {
        "id": a["id"],
        "name": {
            "ja": a.get("nameJA", ""),
            "en": a.get("nameEN", "") or a.get("nameJA", ""),
        },
        "alt": {
            "ja": a.get("altJA", ""),
            "en": a.get("altEN", ""),
        },
        "scientificName": a.get("scientificName", ""),
        "class": {
            "ja": a.get("class", ""),
            "en": a.get("classEN", "") or a.get("class", ""),
        },
        "order": {
            "ja": a.get("order", ""),
            "en": a.get("orderEN", "") or a.get("order", ""),
        },
        "family": {
            "ja": a.get("family", ""),
            "en": a.get("familyEN", "") or a.get("family", ""),
        },
        "voiceMethod": {
            "ja": voice_method_ja,
            "en": voice_method_en,
        },
        "conservation": a.get("conservation", ""),
        "regions": [
            {"ja": r.get("nameJA", ""), "en": r.get("nameEN", "") or r.get("nameJA", "")}
            for r in a.get("regions", [])
        ],
        "habitat": a.get("habitat", ""),
        "note": a.get("note", ""),
        "hasVoice": a.get("hasVoice", "") == "あり",
        "onomatopoeiaJA": a.get("onomatopoeiaJA", ""),
        "onomatopoeia": ono,
    }


def _build_related_payload(related):
    """Build i18n-ready related-species list (id, name, onomatopoeia per lang)."""
    out = []
    for r in related:
        ono_by_lang = {"ja": "", "en": "", "ko": "", "zh": ""}
        for o in r.get("onomatopoeia", []):
            lang = o.get("lang", "")
            if lang in ono_by_lang and o.get("onomatopoeia") and not ono_by_lang[lang]:
                ono_by_lang[lang] = o["onomatopoeia"]
        if not ono_by_lang["ja"] and r.get("onomatopoeiaJA"):
            ono_by_lang["ja"] = r["onomatopoeiaJA"]
        out.append({
            "id": r["id"],
            "name": {
                "ja": r.get("nameJA", ""),
                "en": r.get("nameEN", "") or r.get("nameJA", ""),
            },
            "ono": ono_by_lang,
        })
    return out


def _build_related_species(current, animals, count=4):
    """Return up to count animals, the closest to current (self excluded), ID-sorted.

    The same family comes first, then the same order, class and phylum. Where a level
    has more animals than places left, the smaller IDs take them.
    """
    related = []
    for level in ("family", "order", "class", "phylum"):
        name = current.get(level, "")
        if not name:
            continue
        used = {current["id"], *(a["id"] for a in related)}
        same = [a for a in animals if a["id"] not in used and a.get(level) == name]
        same.sort(key=lambda a: a["id"])
        related += same[:count - len(related)]

    return sorted(related, key=lambda a: a["id"])


def _build_related_html(related, esc):
    """Build the "Related species" (同じ仲間の動物) section HTML from a list of animal dicts.

    The initial HTML stays Japanese for SEO/no-JS users; the species page's
    client script rewrites .related-item content based on the chosen display
    language using RELATED_DATA.
    """
    if not related:
        return ""
    items = []
    for r in related:
        ono = r.get("onomatopoeiaJA", "") or ""
        ono_span = f'<span class="related-ono">{esc(ono)}</span>' if ono else ""
        items.append(
            f'<a href="/species/{esc(r["id"])}/" class="related-item">'
            f'<span class="related-name">{esc(r["nameJA"])}</span>{ono_span}</a>'
        )
    return (
        '<div class="detail-section">'
        '<h3 data-i18n="related">同じ仲間の動物</h3>'
        f'<div class="related-grid">{"".join(items)}</div>'
        '</div>'
    )


def generate_species_pages(animals, dist_dir):
    """Generate individual HTML pages for each species at /species/{id}/index.html."""
    if not SPECIES_TEMPLATE.exists():
        print("  WARNING: species.html template not found, skipping")
        return 0

    with open(SPECIES_TEMPLATE, "r", encoding="utf-8") as f:
        template = f.read()

    icon_sprite = _load_icon_sprite()
    esc = html_mod.escape
    count = 0
    for a in animals:
        aid = a["id"]

        # Onomatopoeia by language. Each cell ships a Web Speech API play
        # button so visitors can hear how the onomatopoeia sounds in its
        # source language. data-play-lang/data-play-text are read by the
        # species page script (speakOnomatopoeia); aria-label is initially
        # Japanese and rewritten per UI language by updatePlayLabels().
        ono_html_parts = []
        for o in a["onomatopoeia"]:
            if o["onomatopoeia"]:
                lang_label = esc(LANG_LABELS.get(o["lang"], o["lang"]))
                lang_attr = esc(o["lang"])
                ono_text = esc(o["onomatopoeia"])
                # Initial aria-label uses the Japanese language name
                # (e.g. "英語") because the page is rendered in Japanese by
                # default. updatePlayLabels() swaps these per UI language.
                aria_lang_name = esc(LANG_LABELS_JA.get(o["lang"], o["lang"]))
                play_btn = (
                    f'<button type="button" class="ono-play" '
                    f'data-play-lang="{lang_attr}" data-play-text="{ono_text}" '
                    f'aria-label="{aria_lang_name}の発音を再生">'
                    f'{_icon("speaker")}</button>'
                )
                ono_html_parts.append(
                    f'<div class="ono-cell">'
                    f'<div class="ono-cell-lang">{lang_label}</div>'
                    f'<div class="ono-cell-text" lang="{lang_attr}">{ono_text}</div>'
                    f'{"<div class=\"ono-cell-scene\">" + esc(o["scene"]) + "</div>" if o["scene"] else ""}'
                    f'{play_btn}'
                    f'</div>'
                )
        ono_section = ""
        if ono_html_parts:
            ono_section = (
                '<div class="detail-section">'
                '<h3 data-i18n="onoSection">オノマトペ / Onomatopoeia</h3>'
                f'<div class="ono-grid">{"".join(ono_html_parts)}</div></div>'
            )

        # Conservation
        cons = a.get("conservation", "")
        cons_label = CONSERVATION_JA.get(cons, "")
        cons_display = f"{esc(cons)} ({cons_label})" if cons_label else esc(cons)

        # Regions
        regions_text = "、".join(esc(r["nameJA"]) for r in a["regions"]) or esc(a.get("habitat", ""))

        # External links. aria-label announces "new tab" for screen readers;
        # the icon is decorative (aria-hidden) per WAI guidance. `↗` marks the
        # visual affordance for sighted users. The data-link-kind
        # attribute lets the client script rewrite the aria-label per language
        # without re-rendering the anchor element.
        ext = '<span class="ext-mark" aria-hidden="true">↗</span>'
        links = []
        if a.get("imageRef"):
            links.append(
                f'<a href="{esc(a["imageRef"])}" target="_blank" rel="noopener" '
                f'data-link-kind="commons" '
                f'aria-label="Wikimedia Commons (新しいタブで開く)">'
                f'{_icon("camera")} Wikimedia Commons {ext}</a>'
            )
        if a.get("audioRef"):
            audio_label = "xeno-canto" if aid.startswith("B") else "Macaulay Library"
            audio_kind = "xc" if aid.startswith("B") else "ml"
            links.append(
                f'<a href="{esc(a["audioRef"])}" target="_blank" rel="noopener" '
                f'data-link-kind="{audio_kind}" '
                f'aria-label="{audio_label} (新しいタブで開く)">'
                f'{_icon("speaker")} {audio_label} {ext}</a>'
            )
        wiki_ja = _build_wikipedia_ref("ja", a.get("scientificName", ""))
        if wiki_ja:
            links.append(
                f'<a href="{esc(wiki_ja)}" '
                f'target="_blank" rel="noopener" '
                f'data-link-kind="wiki-ja" '
                f'aria-label="Wikipedia 日本語版 (新しいタブで開く)">'
                f'{_icon("book")} Wikipedia (JA) {ext}</a>'
            )
        wiki_en = _build_wikipedia_ref("en", a.get("scientificName", ""))
        if wiki_en:
            links.append(
                f'<a href="{esc(wiki_en)}" '
                f'target="_blank" rel="noopener" '
                f'data-link-kind="wiki-en" '
                f'aria-label="Wikipedia English (opens in new tab)">'
                f'{_icon("book")} Wikipedia (EN) {ext}</a>'
            )
        links_section = ""
        if links:
            links_section = (
                '<div class="detail-section">'
                '<h3 data-i18n="linksSection">外部リンク</h3>'
                '<div class="detail-links">\n' + "\n".join(links) + '\n</div></div>'
            )

        # Description for meta
        ja_ono = a.get("onomatopoeiaJA", "")
        desc = f"{a['nameJA']}（{a.get('nameEN', '')}）の鳴き声"
        if ja_ono:
            desc += f"「{ja_ono}」"
        desc += "。多言語オノマトペと基本情報"

        alt_en = a.get("altEN", "")
        note = a.get("note", "")
        # The note label is i18n-rewritten by the species page script. The
        # value itself stays Japanese (only ja data exists for notes).
        note_html = (
            f'<div class="detail-row"><span class="detail-label" data-i18n="note">備考</span>'
            f'<span>{esc(note)}</span></div>'
            if note else ""
        )
        # JSON-safe values for JSON-LD. json.dumps escapes " and \ but NOT < > &,
        # so values containing "</script>" would break out of the <script> block.
        # Replace HTML-sensitive chars with \uXXXX escapes (OWASP-recommended).
        json_headline_text = f"{a['nameJA']} ({a.get('nameEN', '')})" if a.get('nameEN') else a['nameJA']
        json_headline = _json_for_script(json_headline_text)
        json_desc = _json_for_script(desc)
        class_info = CLASS_INFO.get(a.get("class", ""), CLASS_INFO_FALLBACK)
        related = _build_related_species(a, animals)
        species_payload = _build_species_payload(a)
        related_payload = _build_related_payload(related)
        page = _apply_placeholders(template, {
            "SITE_URL": SITE_URL,
            "ICON_SPRITE": icon_sprite,
            "ID": esc(aid),
            "NAME_JA": esc(a["nameJA"]),
            "NAME_EN": esc(a.get("nameEN", "")),
            "SCIENTIFIC_NAME": esc(a.get("scientificName", "")),
            "ALT_EN": f" ({esc(alt_en)})" if alt_en else "",
            "CLASS": esc(a.get("class", "")),
            "CLASS_CSS": class_info["css"],
            "CLASS_ICON": _icon(class_info["icon"]),
            "ORDER": esc(a.get("order", "")),
            "FAMILY": esc(a.get("family", "")),
            "VOICE_METHOD": esc(a.get("voiceMethod", "") or "—"),
            "CONSERVATION": cons_display,
            "REGIONS": regions_text,
            "NOTE": note_html,
            "DESCRIPTION": esc(desc),
            "ONO_SECTION": ono_section,
            "LINKS_SECTION": links_section,
            "JSON_HEADLINE": json_headline,
            "JSON_DESCRIPTION": json_desc,
            "RELATED_SPECIES": _build_related_html(related, esc),
            "SPECIES_DATA_JSON": _json_for_inline_script(species_payload),
            "RELATED_DATA_JSON": _json_for_inline_script(related_payload),
        }, skip_warn={"SHARE_BUTTONS"})

        # Share buttons
        share_url = f"{SITE_URL}/species/{aid}/"
        share_text = f"{a['nameJA']}（{a.get('nameEN', '')}）の鳴き声"
        eu = quote(share_url, safe="")
        et = quote(share_text, safe="")
        share_html = (
            f'<a class="share-btn" href="https://twitter.com/intent/tweet?text={et}&url={eu}" target="_blank" rel="noopener" data-share-kind="x" aria-label="X (Twitter) \u3067\u5171\u6709 (\u65b0\u3057\u3044\u30bf\u30d6)">X Post</a>'
            f'<a class="share-btn" href="https://www.facebook.com/sharer/sharer.php?u={eu}" target="_blank" rel="noopener" data-share-kind="fb" aria-label="Facebook \u3067\u5171\u6709 (\u65b0\u3057\u3044\u30bf\u30d6)">Facebook</a>'
            f'<a class="share-btn" href="https://social-plugins.line.me/lineit/share?url={eu}" target="_blank" rel="noopener" data-share-kind="line" aria-label="LINE \u3067\u5171\u6709 (\u65b0\u3057\u3044\u30bf\u30d6)">LINE</a>'
            f'<button type="button" class="share-btn" data-share-kind="copy" data-copy-url="{esc(share_url)}">{_icon("clipboard")} <span class="copy-label">URL\u3092\u30b3\u30d4\u30fc</span></button>'
        )
        page = page.replace("{{SHARE_BUTTONS}}", share_html)

        out_dir = dist_dir / "species" / aid
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "index.html", "w", encoding="utf-8") as f:
            f.write(page)
        count += 1

    total_size = sum(
        f.stat().st_size for f in (dist_dir / "species").rglob("index.html")
    )
    print(f"  {count} species pages ({total_size:,} bytes total)")
    return count


def generate_sitemap(animals, output_path):
    """Generate sitemap.xml with top page only."""
    today = date.today().isoformat()
    urls = [f'  <url><loc>{SITE_URL}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>']
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "\n".join(urls) + "\n"
           '</urlset>\n')
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(xml)
    size = os.path.getsize(output_path)
    print(f"  {output_path.name}: {size:,} bytes ({len(urls)} URLs)")


def generate_pwa_icons(dist_dir):
    """Generate 192x192 and 512x512 PWA PNG icons from favicon.svg.

    Chrome Android / Lighthouse PWA audit require raster PNG icons; the
    SVG-only manifest is insufficient. Mirrors the favicon
    palette (#047857 → #064e3b) with the cat silhouette centered.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("  WARNING: Pillow not installed, skipping PWA icons")
        return []

    favicon = ASSETS_DIR / "favicon.svg"
    raw_points = _parse_svg_points(favicon) if favicon.exists() else []

    outputs = []
    for size in (192, 512):
        img = Image.new("RGB", (size, size), (4, 120, 87))
        draw = ImageDraw.Draw(img)
        # Diagonal gradient #047857 → #064e3b (matches favicon.svg).
        for y in range(size):
            t = y / max(size - 1, 1)
            r = int(4 + (6 - 4) * t)
            g = int(120 + (78 - 120) * t)
            b = int(87 + (59 - 87) * t)
            draw.line([(0, y), (size, y)], fill=(r, g, b))
        if raw_points:
            # SVG viewBox is 64x64; scale to 80% of the icon with the cat
            # centered on the icon center.
            scale = size * 0.8 / 64.0
            cx = size / 2
            cy = size / 2
            points = [(cx + (x - 32) * scale, cy + (y - 32) * scale) for x, y in raw_points]
            draw.polygon(points, fill=(255, 255, 255))
        out = dist_dir / f"icon-{size}.png"
        img.save(out, "PNG", optimize=True)
        print(f"  {out.name}: {os.path.getsize(out):,} bytes")
        outputs.append(size)
    return outputs


def generate_manifest(output_path, icon_sizes=None):
    """Generate PWA manifest.json."""
    icons = [
        {"src": "/favicon.svg", "type": "image/svg+xml", "sizes": "any"}
    ]
    for size in (icon_sizes or ()):
        icons.append({
            "src": f"/icon-{size}.png",
            "type": "image/png",
            "sizes": f"{size}x{size}",
            "purpose": "any maskable",
        })
    manifest = {
        "name": "動物の鳴き声図鑑",
        "short_name": "鳴き声図鑑",
        "description": "多言語対応の動物オノマトペ検索サイト",
        "lang": "ja",
        "scope": "/",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#fafaf9",
        "theme_color": "#047857",
        "icons": icons,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"  {output_path.name}: {os.path.getsize(output_path):,} bytes")


def site_digest(site_dir, exclude):
    """Hash every file under site_dir except exclude: relative path and bytes."""
    h = hashlib.sha256()
    for path in sorted(p for p in Path(site_dir).rglob("*") if p.is_file()):
        if path == Path(exclude):
            continue
        h.update(path.relative_to(site_dir).as_posix().encode("utf-8") + b"\0")
        h.update(path.read_bytes() + b"\0")
    return h.hexdigest()[:12]


def generate_sw(output_path):
    """Generate service worker for offline caching.

    Write it after every other file of the site: the cache version is a digest
    of them, so a deploy that changes any of them changes sw.js, the browser
    installs the new worker, and its activate step drops the old cache.
    """
    version = f"v{site_digest(Path(output_path).parent, output_path)}"
    urls_to_cache = [
        "/",
        "/animals.json",
        "/regions.json",
        "/favicon.svg",
        "/manifest.json",
        # the search on / needs it; without it / works offline only as a blank list
        "/fuse.min.js",
    ]
    sw = f"""const CACHE_NAME = "koe-zukan-{version}";
const URLS = {json.dumps(urls_to_cache)};

self.addEventListener("install", e => {{
  // cache: "reload" skips the HTTP cache, so a new version does not store
  // the pages the browser still holds from before the deploy.
  e.waitUntil(caches.open(CACHE_NAME).then(c =>
    c.addAll(URLS.map(u => new Request(u, {{ cache: "reload" }})))
  ));
  self.skipWaiting();
}});

self.addEventListener("activate", e => {{
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
}});

self.addEventListener("fetch", e => {{
  e.respondWith(
    // cache: "no-cache" revalidates with the server, so a miss after a deploy
    // does not store a page the HTTP cache still holds from before it.
    caches.match(e.request).then(r => r || fetch(e.request, {{ cache: "no-cache" }}).then(resp => {{
      if (resp.ok && e.request.method === "GET") {{
        const clone = resp.clone();
        caches.open(CACHE_NAME).then(c => c.put(e.request, clone));
      }}
      return resp;
    }})).catch(() => {{
      if (e.request.mode === "navigate") return caches.match("/");
      return new Response("", {{ status: 503 }});
    }})
  );
}});
"""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(sw)
    print(f"  {output_path.name}: {os.path.getsize(output_path):,} bytes")


def main():
    print(f"=== koe-zukan build ===")
    print(f"Data source: {DATA_FILE}")
    print(f"Output dir:  {DIST_DIR}")
    print()

    if not DATA_FILE.exists():
        print(f"Error: Data file not found: {DATA_FILE}")
        sys.exit(1)

    # Load Excel
    print("Loading Excel...")
    wb = openpyxl.load_workbook(DATA_FILE, data_only=True)
    print(f"  Sheets: {wb.sheetnames}")

    # Extract data
    print("Extracting data...")
    animals, regions = extract_data(wb)
    errors = validate_data(animals, regions)
    if errors:
        print("Error: invalid master data:")
        for err in errors:
            print(f"  {err}")
        sys.exit(1)
    stats = build_stats(animals)
    print(f"  Species: {stats['total_species']}")
    print(f"  Onomatopoeia: {stats['total_onomatopoeia']}")
    print(f"  Languages: {', '.join(stats['languages'])}")

    # Ensure dist directory
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    # Write JSON
    print("Writing JSON...")
    write_json(animals, DIST_DIR / "animals.json")
    write_json(regions, DIST_DIR / "regions.json")

    # Generate HTML
    print("Generating HTML...")
    generate_html(animals, TEMPLATE_FILE, DIST_DIR / "index.html")

    # Generate sitemap
    print("Generating sitemap...")
    generate_sitemap(animals, DIST_DIR / "sitemap.xml")

    # CNAME for GitHub Pages custom domain
    cname_domain = urlparse(SITE_URL).netloc
    with open(DIST_DIR / "CNAME", "w") as f:
        f.write(cname_domain + "\n")
    print(f"  CNAME: {cname_domain}")

    # Generate species pages
    print("Generating species pages...")
    generate_species_pages(animals, DIST_DIR)

    # Generate OGP images
    print("Generating OGP images...")
    ogp_base = _ogp_base_image()
    generate_ogp(stats, DIST_DIR / "ogp.png", ogp_base)
    generate_species_ogp(animals, DIST_DIR, ogp_base)

    # Generate PWA files
    print("Generating PWA files...")
    icon_sizes = generate_pwa_icons(DIST_DIR)
    generate_manifest(DIST_DIR / "manifest.json", icon_sizes)

    # Copy assets
    if ASSETS_DIR.exists():
        print("Copying assets...")
        for src in ASSETS_DIR.iterdir():
            if src.is_file():
                dst = DIST_DIR / src.name
                shutil.copy2(src, dst)
                print(f"  {src.name}: {os.path.getsize(dst):,} bytes")

    # Last, so that its cache version covers every other file of the site
    generate_sw(DIST_DIR / "sw.js")

    print()
    print(f"Build complete! {stats['total_species']} species → {DIST_DIR}/")
    print(f"Deploy the contents of {DIST_DIR}/ to GitHub Pages.")


if __name__ == "__main__":
    main()
