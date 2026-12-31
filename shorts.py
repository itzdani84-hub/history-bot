"""2-3 vertical Shorts cut from the long video's scenes."""
import base64, re, subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse
import render, thumbs

MIN_SEC, MAX_SEC = 25, 58


def windows(scenes, wanted, count=3):
    """[(start_seconds, end_seconds, hook, title)], non-overlapping, whole scenes only, 25-58 seconds."""
    out, taken = [], set()

    def add(i, j, hook, title):
        i = max(0, min(i, len(scenes) - 1)); j = max(i, min(j, len(scenes) - 1))
        length = lambda: scenes[j]["end"] - scenes[i]["start"]
        while length() > MAX_SEC and j > i: j -= 1
        while length() < MIN_SEC and j + 1 < len(scenes) and scenes[j + 1]["end"] - scenes[i]["start"] <= MAX_SEC: j += 1
        span = set(range(i, j + 1))
        if span & taken or length() > MAX_SEC or length() < 12: return
        taken.update(span); out.append((scenes[i]["start"], scenes[j]["end"], hook, title))

    for w in wanted or []:
        if len(out) >= count: break
        try: add(int(w["from"]) - 1, int(w["to"]) - 1, str(w.get("hook") or "")[:50], str(w.get("title") or "")[:80])
        except (KeyError, TypeError, ValueError): continue
    for frac in (0, 0.4, 0.7, 0.2, 0.55):                    # fill up if the writer gave bad numbers
        if len(out) >= count: break
        i = int(len(scenes) * frac)
        add(i, i + 2, scenes[i].get("heading", ""), scenes[i].get("heading", ""))
    return out


SAY = {"hi": "Apna jawab comments mein likhein", "en": "Tell us in the comments"}
BAIT = re.compile(r"\b(comment|like|share|tag|follow|subscribe|type|vote|yes|no|haan|nahi|naheen)\b", re.I)    # Facebook hides posts that beg like this


def question(script, title):
    """The question of the Short with this title, or "" when it is missing, too long or begs for reactions."""
    for w in script.get("shorts") or []:
        if isinstance(w, dict) and title and str(w.get("title") or "")[:80] == title:
            q = " ".join(str(w.get("question") or "").split())
            if q.endswith("?") and 12 <= len(q) <= 115 and re.search(r"\b(or|ya)\b", q, re.I) and re.search(r"\b(you|aap)\b", q, re.I) and not BAIT.search(q): return q
            if q: print("short question not used:", q[:120])
    return ""


def peak(scenes, a, b):
    """The strongest moment inside the Short: a scene with a big sound or fast cuts, else a little after the middle. Never near the question."""
    first, last = a + .3 * (b - a), b - 8.5
    marks = [(bool(s.get("sfx") in ("impact", "thunder")) * 2 + (s.get("pace") == "fast"), s["start"] + .6) for s in scenes if first <= s["start"] <= last]
    best = max(marks, key=lambda m: m[0]) if marks else (0, 0)
    return best[1] if best[0] else max(a + 1, min(a + .55 * (b - a), last))


def picture(scenes):
    """The first picture among these scenes, as bytes."""
    for s in scenes:
        if s.get("tall"): return Path(unquote(urlparse(s["tall"][0]).path)).read_bytes()
    for s in scenes:
        if s.get("shots"): return Path(unquote(urlparse(s["shots"][0]).path)).read_bytes()
        if str(s.get("image", "")).startswith("data:"): return base64.b64decode(s["image"].split(",", 1)[1])
    return None


def cover(script, a, b, hook, title, path):
    """Makes the Short's thumbnail and shows it for the first quarter second, so every app has it as the cover.
    Returns the thumbnail's path, or None (the Short is still used)."""
    try:
        data = picture([s for s in script["scenes"] if a <= s["start"] < b]) or picture(script["scenes"])
        if not data: return None
        text = next((t for t in (hook, title, script.get("thumb_text")) if t and t.isascii()), "")
        jpg = path.with_suffix(".jpg")
        thumbs.save_short(thumbs.compose_short(data, text, "Legend" if script.get("mode") == "legend" else ""), jpg)
        out = path.with_name(path.stem + "_cover.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-i", str(jpg), "-filter_complex",
                        "[0:v][1:v]overlay=enable='lt(t,0.25)',format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                        "-c:a", "copy", str(out)], check=True)
        out.replace(path)
        return jpg
    except Exception as e:
        print("short thumbnail skipped:", repr(e)[:200])
        return None


def aloud(scenes, a, b, voices):
    """(scenes, new end, sound file) for a Short whose question (and where the full story is) is also spoken: its last picture stays while the narrator speaks. (scenes, b, None) when it does not fit."""
    if not voices: return scenes, b, None
    try:
        import asks
        keep = asks.fitting(a, b, voices)
        if len(keep) < len(voices): print(f"this Short is {b - a:.0f} seconds long: {len(keep)} of {len(voices)} spoken lines fit")
        if not keep: return scenes, b, None
        f, more = asks.sound(render.OUT, a, b, keep)
        i = next(i for i, s in enumerate(scenes) if s["end"] >= b - .01)
        return scenes[:i] + [{**scenes[i], "end": b + more}], b + more, f
    except Exception as e: print("spoken question skipped:", repr(e)[:150]); return scenes, b, None


def make(script, theme, count=3, channel="en", said=None):
    """said = {title: recording of the question}. Returns [{path, hook, title, thumb}]. A failed Short never stops the video."""
    made = []
    for n, (a, b, hook, title) in enumerate(windows(script["scenes"], script.get("shorts"), count)):
        path = render.OUT / f"short{n + 1}.mp4"
        ask = question(script, title)
        try:
            like = peak(script["scenes"], a, b) if b - a > 16 else 0
            film = lambda sc, end, sound: render.film(sc, theme, a, end, path, size=(1080, 1920), sound=sound,
                        short={"hook": hook or script["title"][:40], "end": end, "ask": ask, "say": SAY[channel], "like": like, "hold": max(5.5, end - b)})
            sc, end, sound = aloud(script["scenes"], a, b, [v for v in ((said or {}).get(title) if ask else None, (said or {}).get("full")) if v])
            try: film(sc, end, sound)
            except Exception as e:
                if not sound: raise
                print("spoken question skipped, the Short is filmed without it:", repr(e)[:150]); film(script["scenes"], b, None)
            if sound: print(f"SHORT {n + 1}: the narrator speaks at the end")
            made.append({"path": path, "hook": hook, "title": title or script["title"], "question": ask, "thumb": cover(script, a, b, hook, title, path)})
        except Exception as e: print("short skipped:", repr(e)[:200])
    return made
