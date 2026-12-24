"""Fully AI-designed thumbnails: several candidates, Gemini checks spelling and picks the best. No HTML template."""
import base64, os, subprocess
from pathlib import Path
import requests
from common import gemini

MODEL = os.getenv("GEMINI_IMAGE_MODEL") or "gemini-nano-banana-3"   # paid model: needs billing on the Gemini key
VARIANTS = int(os.getenv("THUMB_VARIANTS") or 3)
STYLES = ["extreme close-up face filling one side, the danger behind, warm light on face against cold blue background",
          "epic wide cinematic moment with one tiny human against something enormous",
          "one mysterious object in sharp close-up, dramatic rim light, dark background"]

def brief(m, i, news):
    look = "bold editorial illustration (clearly not a photograph, no real identifiable people)" if news else "hyper-real cinematic movie-poster art"
    return (f"Design a finished, world-class YouTube thumbnail, 16:9, {look}. Scene: {m['thumb_scene']}. Composition: {STYLES[i % 3]}. "
            f"Add the headline \"{m['thumb_text'].upper()}\" spelled exactly like that, as huge custom movie-poster lettering built into the artwork, "
            "with depth, texture and strong contrast, readable on a small phone screen. The lettering must not cover any face or the focal subject. "
            "No other text, no logos, no watermark, no flat coloured boxes or banners, no frame border, no gore. Keep the bottom-right corner clear.")

def nano(prompt):
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=300,
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "16:9", "imageSize": "2K"}}})
    if not r.ok: raise RuntimeError(f"{MODEL} {r.status_code}: {r.text[:200]}")
    return next(base64.b64decode(p["inlineData"]["data"]) for p in r.json()["candidates"][0]["content"]["parts"] if "inlineData" in p)

def flux(prompts):
    import images
    with images.app.run():
        return [x for x in images.Flux().make.map(prompts, return_exceptions=True) if isinstance(x, bytes)]

def fit(data, path):
    raw = path.with_suffix(".raw"); raw.write_bytes(data)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-vf",
        "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", "-q:v", "3", "-f", "image2", str(path)], check=True)
    raw.unlink()
    return path.read_bytes()

def judge(cands, text):
    """Returns the best correctly spelled candidate, or None."""
    try:
        v = gemini(f"""{len(cands)} thumbnail candidates in order (index from 0). The only allowed text is exactly "{text.upper()}".
For each, read the lettering letter by letter. ok=true only if it matches exactly, no extra or garbled text, no broken faces or hands.
score 0-100 for click appeal at phone size. Return JSON {{"results":[{{"index":0,"read":"","ok":true,"score":0}}]}}""", images=cands, fatal=False)["results"]
        good = sorted((r for r in v if r["ok"] and 0 <= r["index"] < len(cands)), key=lambda r: -r["score"])
        print("thumbnail check:", v)
        return cands[good[0]["index"]] if good else None
    except Exception as e:
        print("thumbnail check failed:", e); return None

def make(m, news, out):
    cands = []
    for i in range(VARIANTS):
        try: cands.append(fit(nano(brief(m, i, news)), out / f"thumb_{i}.jpg"))
        except Exception as e: print("AI designer failed:", e); break
    best = judge(cands, m["thumb_text"]) if cands else None
    if not best:
        print("::warning::Using FLUX backup thumbnail (enable Gemini billing for the best designer)")
        try:
            cands = [fit(d, out / f"thumb_f{i}.jpg") for i, d in enumerate(flux([brief(m, i, news) for i in range(4)]))]
            best = judge(cands, m["thumb_text"]) if cands else None
            if not best:      # never ship misspelled lettering: clean artwork without text instead
                art = flux([f"{m['thumb_scene']}, cinematic movie-poster art, vivid contrast, one focal subject, no text"])
                best = art[0] if art else None
        except Exception as e: print("FLUX thumbnail failed:", e)
    if not best: return None
    fit(best, out / "thumb.jpg")
    return out / "thumb.jpg"
