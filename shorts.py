"""2-3 vertical Shorts cut from the long video's scenes."""
import render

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


def make(script, theme, count=3):
    """Returns [{path, hook, title}]. A failed Short never stops the video."""
    made = []
    for n, (a, b, hook, title) in enumerate(windows(script["scenes"], script.get("shorts"), count)):
        path = render.OUT / f"short{n + 1}.mp4"
        try:
            render.film(script["scenes"], theme, a, b, path, size=(1080, 1920), short={"hook": hook or script["title"][:40], "end": b})
            made.append({"path": path, "hook": hook, "title": title or script["title"]})
        except Exception as e: print("short skipped:", repr(e)[:200])
    return made
