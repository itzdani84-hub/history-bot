"""2-3 vertical Shorts cut from the long video's scenes."""
import base64, subprocess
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


def make(script, theme, count=3):
    """Returns [{path, hook, title, thumb}]. A failed Short never stops the video."""
    made = []
    for n, (a, b, hook, title) in enumerate(windows(script["scenes"], script.get("shorts"), count)):
        path = render.OUT / f"short{n + 1}.mp4"
        try:
            render.film(script["scenes"], theme, a, b, path, size=(1080, 1920), short={"hook": hook or script["title"][:40], "end": b})
            made.append({"path": path, "hook": hook, "title": title or script["title"], "thumb": cover(script, a, b, hook, title, path)})
        except Exception as e: print("short skipped:", repr(e)[:200])
    return made
