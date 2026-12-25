"""Thumbnails. The image AI (Flux on Modal) paints ONLY the picture. The words, red circle and arrow are drawn by code,
so spelling and numbers are always right. Gemini (vision) picks the best picture and says where the main thing in it is."""
import io, math, os
from pathlib import Path

COMMON = ("photorealistic YouTube thumbnail background, 16:9, ultra detailed, high contrast, dramatic cinematic lighting, sharp focus, "
          "one clear main subject on the right side, calm darker empty space on the left. One single continuous picture, never split into panels. Absolutely no text, letters, numbers, signs, logos, "
          "watermarks, arrows or circles")
STYLE_NAME = "impact"


def jobs(script, hist):
    """[(label, prompt)] : 2 takes of each of the 2 picture ideas."""
    vis = [v for v in (script.get("thumb_prompts") or [script.get("thumb_prompt")]) if v][:2] or [script["title"]]
    while len(vis) < 2: vis.append(vis[0])
    return [(f"clean|{v}{take}", f"{visual}. {COMMON}") for v, visual in enumerate(vis) for take in "ab"]


def vision_prompt(n):
    return (f"These are {n} candidate thumbnail pictures (in order, index 0..{n-1}). Text will be added later. For each say: clean = false if it contains ANY "
            "letters, numbers, logos, arrows or drawn shapes, or has badly deformed people or objects; appeal = 1-10 how strongly it would make people click; "
            "box = [ymin, xmin, ymax, xmax] on a 0-1000 scale around the single most important thing.\n"
            'Return JSON: {"results": [{"i": 0, "clean": true, "appeal": 8, "box": [300, 550, 750, 900]}]}')


def choose(gemini_vision, imgs):
    """Returns (index, box or None)."""
    try:
        res = [r for r in gemini_vision(vision_prompt(len(imgs)), imgs)["results"] if 0 <= int(r.get("i", -1)) < len(imgs)]
        print("thumbnail check:", [(r["i"], r.get("clean"), r.get("appeal")) for r in res])
        best = max(res, key=lambda r: (bool(r.get("clean")), float(r.get("appeal", 0))))
        box = best.get("box")
        if not (isinstance(box, list) and len(box) == 4 and box[0] < box[2] and box[1] < box[3]): box = None
        return int(best["i"]), box
    except Exception as e:
        print("thumbnail vision check skipped:", repr(e)[:140])
    return 0, None


# ---------- grade the picture and letter it ----------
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


def mark(d, box, left_text, text_end, bottom):
    """Red circle around the subject and an arrow to it. Skipped when the subject is too big or would sit under the words."""
    y1, x1, y2, x2 = box[0] * 0.72, box[1] * 1.28, box[2] * 0.72, box[3] * 1.28
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    r = max(x2 - x1, y2 - y1) / 2 * 1.15
    if r > 250 or (cx - r < text_end + 20 if left_text else cx + r > text_end - 20): return
    r = max(r, 70)
    red = (230, 20, 20, 255)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=red, width=14)
    # arrow from below the words' side up to the edge of the circle
    sx, sy = (cx - r - 190 if left_text else cx + r + 190), min(cy + r + 110, 690)
    sx = max(40, min(sx, 1240))
    if sy < bottom + 30 and (sx < text_end if left_text else sx > text_end): return
    dist = math.hypot(cx - sx, cy - sy)
    if dist < r + 90: return
    ux, uy = (cx - sx) / dist, (cy - sy) / dist
    tx, ty = cx - ux * (r + 12), cy - uy * (r + 12)
    bx, by = tx - ux * 48, ty - uy * 48
    d.line((sx, sy, bx, by), fill=red, width=24)
    d.polygon([(tx, ty), (bx - uy * 36, by + ux * 36), (bx + uy * 36, by - ux * 36)], fill=red)


def compose(clean_bytes, main, sub="", accent=(255, 214, 0), box=None):
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps
    import numpy as np
    im = ImageOps.fit(Image.open(io.BytesIO(clean_bytes)).convert("RGB"), (1280, 720), Image.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.18); im = ImageEnhance.Color(im).enhance(1.22); im = ImageEnhance.Sharpness(im).enhance(1.4)
    a = np.asarray(im).astype(float)
    yy, xx = np.mgrid[0:720, 0:1280]
    vig = 1 - 0.55 * (((xx - 640) / 640) ** 2 + ((yy - 360) / 360) ** 2) ** 1.2
    g = np.asarray(im.convert("L")).astype(float)
    left_calm = g[:, :500].std() <= g[:, 780:].std()          # put the text on the calmer side
    if box: left_calm = (box[1] + box[3]) / 2 >= 500          # words go opposite the subject
    side = np.linspace(1, 0, 1280) if left_calm else np.linspace(0, 1, 1280)
    shade = 1 - 0.55 * side[None, :] ** 1.6
    im = Image.fromarray(np.clip(a * (vig * shade)[..., None], 0, 255).astype("uint8"))
    words = main.upper().split()
    lines = words if 0 < len(words) <= 3 else [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)] or [main.upper()]
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    size = 190
    while size > 70:
        f = _font(size); w = max(d.textlength(l, font=f) for l in lines)
        if w <= 600 and size * 1.08 * len(lines) <= 500: break
        size -= 6
    f = _font(size); x0 = 50 if left_calm else 1280 - 50 - int(max(d.textlength(l, font=f) for l in lines))
    y = 50
    widest = int(max(d.textlength(l, font=f) for l in lines))
    for k, l in enumerate(lines):
        fill = (255, 255, 255) if k % 2 == 0 else accent
        d.text((x0 + 8, y + 10), l, font=f, fill=(0, 0, 0, 200), stroke_width=14, stroke_fill=(0, 0, 0, 200))
        d.text((x0, y), l, font=f, fill=fill + (255,), stroke_width=10, stroke_fill=(0, 0, 0, 255))
        y += int(size * 1.08)
    if sub:
        px = 58
        while px > 30 and d.textlength(sub.upper(), font=_font(px)) > 600: px -= 4
        fs = _font(px); tw = int(d.textlength(sub.upper(), font=fs))
        widest = max(widest, tw + 40)
        if not left_calm: x0 = min(x0, 1280 - 50 - tw - 34)
        d.rectangle((x0 - 6, y + 16, x0 + tw + 34, y + 96), fill=(205, 20, 20, 255))
        d.text((x0 + 14, y + 22), sub.upper(), font=fs, fill=(255, 255, 255, 255))
    if box: mark(d, box, left_calm, x0 + widest if left_calm else x0, y + (100 if sub else 0))
    glow = layer.filter(ImageFilter.GaussianBlur(14))
    im = Image.alpha_composite(im.convert("RGBA"), glow); im = Image.alpha_composite(im, layer).convert("RGB")
    return im


def compose_short(pic_bytes, text, label=""):
    """A tall 1080x1920 cover for a Short: the scene's own picture with a few big words drawn by code."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps
    im = ImageOps.fit(Image.open(io.BytesIO(pic_bytes)).convert("RGB"), (1080, 1920), Image.LANCZOS)
    im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.18)).enhance(1.2).convert("RGBA")
    ramp = Image.linear_gradient("L").resize((1080, 1100)).point(lambda v: int(v * 0.85))
    shade = Image.new("RGBA", (1080, 1100), (0, 0, 0, 255)); shade.putalpha(ramp)
    im.alpha_composite(shade, (0, 820))
    d = ImageDraw.Draw(im)
    words = text.upper().split()[:6] or ["WATCH THIS"]
    lines = [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)]
    size = 210
    while size > 80 and max(d.textlength(l, font=_font(size)) for l in lines) > 960: size -= 8
    f, y = _font(size), 1420 - int(size * 1.15) * len(lines)      # above the buttons the apps draw at the bottom
    for k, l in enumerate(lines):
        x = (1080 - d.textlength(l, font=f)) / 2
        d.text((x, y), l, font=f, fill=(255, 214, 0) if k % 2 else (255, 255, 255), stroke_width=12, stroke_fill=(0, 0, 0))
        y += int(size * 1.15)
    if label:
        fs = _font(60); w = d.textlength(label.upper(), font=fs)
        d.rectangle((540 - w / 2 - 24, y + 20, 540 + w / 2 + 24, y + 110), fill=(205, 20, 20))
        d.text((540 - w / 2, y + 26), label.upper(), font=fs, fill=(255, 255, 255))
    return im.convert("RGB")


def save_short(im, path):
    for q in (92, 86, 78, 70):
        im.save(path, "JPEG", quality=q)
        if os.path.getsize(path) <= 1_900_000: break
    return path


def save_jpg(im, path, max_bytes=1_900_000):
    from PIL import Image
    if not hasattr(im, "save"): im = Image.open(io.BytesIO(im)).convert("RGB")
    im = im.convert("RGB").resize((1280, 720)) if im.size != (1280, 720) else im.convert("RGB")
    for q in (92, 88, 84, 78, 70):
        im.save(path, "JPEG", quality=q, optimize=True)
        if os.path.getsize(path) <= max_bytes: break
    return path


def build(results, labels, script, gemini_vision, out_path):
    """results: picture bytes|None for each label. Writes out_path. Returns the design name."""
    pics = [r for r in results if r]
    if not pics: return None
    k, box = choose(gemini_vision, pics)
    main = script.get("thumb_text") or script["title"][:20]
    save_jpg(compose(pics[k], main, script.get("thumb_sub") or "", box=box), out_path)
    return STYLE_NAME
