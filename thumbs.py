"""World-class thumbnails. The image AI (Flux on Modal) paints the WHOLE thumbnail including the lettering, in one of
6 different designs. Several versions are made, Gemini (vision) checks the spelling and picks the one that will get the most
clicks. If no version has perfect lettering, a clean picture is graded and lettered with a bold font as a safe fallback."""
import base64, io, json, os, random, re
from pathlib import Path

STYLES = [
    ("marble", 'Giant 3D chiseled cracked marble letters with golden edges reading "{main}" at the top left, and under it a torn red brush-stroke banner with bold white condensed letters reading "{sub}".'),
    ("impact", 'Huge bold condensed sans-serif letters, white and bright yellow with thick black outline and drop shadow, reading "{main}" on the left side in two or three stacked lines, plus a thick red circle and curved arrow pointing at the most important detail of the picture. Smaller text "{sub}" in a red label.'),
    ("bigword", 'One enormous word "{main}" in clean ultra-bold white letters with a soft warm glow, placed over the empty side of the picture, and a small yellow label "{sub}" underneath. Cinematic teal and orange color grade.'),
    ("redkicker", 'A small white spaced-out caps kicker line "{sub}" above a massive headline "{main}" in heavy condensed letters, the key word in bright red, white text with black stroke, aligned left, magazine-cover quality.'),
    ("neon", 'Glowing neon-lit bold block letters reading "{main}" with a vivid rim light matching the scene colors, a sharp thin label "{sub}" below, dark moody background, ultra high contrast.'),
    ("vintage", 'Distressed vintage poster lettering in cream and black reading "{main}" in a heavy slab serif, with a red stamp-style label "{sub}", dramatic sepia and crimson grade, gritty film texture.'),
]
COMMON = "YouTube thumbnail, 16:9, ultra detailed, high contrast, vivid saturated colors, dramatic cinematic lighting, sharp focus, professional graphic design, the lettering must be perfectly spelled and fully visible, no other text, no watermark, no logos"


BRAND_STYLE = os.getenv("THUMB_STYLE") or "impact"   # one design, so viewers recognise the channel


def pick_styles(hist, k=2):
    s = next((s for s in STYLES if s[0] == BRAND_STYLE), STYLES[1])
    return [s] * k


def jobs(script, hist):
    """[(label, prompt)] : 4 lettered versions (2 designs x 2 scenes) + 1 clean picture for the fallback."""
    vis = [v for v in (script.get("thumb_prompts") or [script.get("thumb_prompt")]) if v][:2] or [script["title"]]
    while len(vis) < 2: vis.append(vis[0])
    main = script.get("thumb_text") or script["title"][:20]
    sub = script.get("thumb_sub") or ""
    out = []
    for st, (name, typo) in enumerate(pick_styles(hist, 2)):
        for v, visual in enumerate(vis):
            out.append((f"{name}|{v}", f"{visual}. {typo.format(main=main.upper(), sub=(sub or main).upper())} {COMMON}"))
    out.append(("clean|0", f"{vis[0]}. Empty dark space on the left third for lettering, no text at all, {COMMON.replace('the lettering must be perfectly spelled and fully visible, ', '')}"))
    return out


def vision_prompt(main, sub, n):
    return (f"These are {n} candidate YouTube thumbnails (in order, index 0..{n-1}). The lettering that SHOULD appear: main text \"{main.upper()}\""
            + (f" and label \"{sub.upper()}\"" if sub else "") + ".\nFor each image say: text_ok = true ONLY if the main text is present, spelled exactly right, complete and easy to read, "
            "with no gibberish or misspelled extra words; appeal = 1-10 how strongly it would make people click (strong subject, emotion, contrast, clean composition, readable at phone size).\n"
            'Return JSON: {"results": [{"i": 0, "text_ok": true, "appeal": 8}]}')


def choose(gemini_vision, imgs, labels, main, sub):
    """imgs: list of bytes (lettered versions only). Returns index or None."""
    try:
        res = gemini_vision(vision_prompt(main, sub, len(imgs)), imgs)["results"]
        good = [r for r in res if r.get("text_ok") and 0 <= int(r.get("i", -1)) < len(imgs)]
        print("thumbnail check:", [(labels[int(r['i'])], r.get('text_ok'), r.get('appeal')) for r in res])
        if good: return int(max(good, key=lambda r: float(r.get("appeal", 0)))["i"])
    except Exception as e:
        print("thumbnail vision check skipped:", repr(e)[:140])
    return None


# ---------- safe fallback: grade a clean picture and letter it ourselves ----------
def _font(size):
    from PIL import ImageFont
    p = Path("out/Anton.ttf")
    if not p.exists():
        try:
            import requests
            r = requests.get("https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf", timeout=30); r.raise_for_status()
            p.parent.mkdir(exist_ok=True); p.write_bytes(r.content)
        except Exception: pass
    for f in (str(p), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try: return ImageFont.truetype(f, size)
        except Exception: continue
    return ImageFont.load_default()


def compose(clean_bytes, main, sub="", accent=(255, 214, 0)):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps
    import numpy as np
    im = ImageOps.fit(Image.open(io.BytesIO(clean_bytes)).convert("RGB"), (1280, 720), Image.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.18); im = ImageEnhance.Color(im).enhance(1.22); im = ImageEnhance.Sharpness(im).enhance(1.4)
    a = np.asarray(im).astype(float)
    yy, xx = np.mgrid[0:720, 0:1280]
    vig = 1 - 0.55 * (((xx - 640) / 640) ** 2 + ((yy - 360) / 360) ** 2) ** 1.2
    g = np.asarray(im.convert("L")).astype(float)
    left_calm = g[:, :500].std() <= g[:, 780:].std()          # put the text on the calmer side
    side = np.linspace(1, 0, 1280) if left_calm else np.linspace(0, 1, 1280)
    shade = 1 - 0.55 * side[None, :] ** 1.6
    im = Image.fromarray(np.clip(a * (vig * shade)[..., None], 0, 255).astype("uint8"))
    words = main.upper().split()
    lines = [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)] if len(words) > 2 else words or [main.upper()]
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    size = 190
    while size > 70:
        f = _font(size); w = max(d.textlength(l, font=f) for l in lines)
        if w <= 640 and size * 1.05 * len(lines) <= 470: break
        size -= 6
    f = _font(size); x0 = 50 if left_calm else 1280 - 50 - int(max(d.textlength(l, font=f) for l in lines))
    y = 60
    for k, l in enumerate(lines):
        fill = (255, 255, 255) if k % 2 == 0 else accent
        d.text((x0 + 8, y + 10), l, font=f, fill=(0, 0, 0, 200), stroke_width=14, stroke_fill=(0, 0, 0, 200))
        d.text((x0, y), l, font=f, fill=fill + (255,), stroke_width=10, stroke_fill=(0, 0, 0, 255))
        y += int(size * 1.05)
    if sub:
        fs = _font(58); tw = int(d.textlength(sub.upper(), font=fs))
        d.rectangle((x0 - 6, y + 16, x0 + tw + 34, y + 96), fill=(205, 20, 20, 255))
        d.text((x0 + 14, y + 22), sub.upper(), font=fs, fill=(255, 255, 255, 255))
    glow = layer.filter(ImageFilter.GaussianBlur(14))
    im = Image.alpha_composite(im.convert("RGBA"), glow); im = Image.alpha_composite(im, layer).convert("RGB")
    return im


def save_jpg(im, path, max_bytes=1_900_000):
    from PIL import Image
    if not hasattr(im, "save"): im = Image.open(io.BytesIO(im)).convert("RGB")
    im = im.convert("RGB").resize((1280, 720)) if im.size != (1280, 720) else im.convert("RGB")
    for q in (92, 88, 84, 78, 70):
        im.save(path, "JPEG", quality=q, optimize=True)
        if os.path.getsize(path) <= max_bytes: break
    return path


def build(results, labels, script, gemini_vision, out_path):
    """results: bytes|None for each label. Writes out_path. Returns the chosen style name."""
    main = script.get("thumb_text") or script["title"][:20]; sub = script.get("thumb_sub") or ""
    lettered = [(i, labels[i], r) for i, r in enumerate(results) if r and not labels[i].startswith("clean")]
    clean = next((r for i, r in enumerate(results) if r and labels[i].startswith("clean")), None)
    if lettered:
        k = choose(gemini_vision, [r for _, _, r in lettered], [l for _, l, _ in lettered], main, sub)
        if k is not None:
            save_jpg(lettered[k][2], out_path); return lettered[k][1].split("|")[0]
    pic = clean or (lettered[0][2] if lettered else None)
    if pic is None: return None
    save_jpg(compose(pic, main, sub), out_path)
    return "composed"
