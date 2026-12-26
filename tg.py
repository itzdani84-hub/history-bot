"""Telegram: a message on EVERY run, with everything that was made. Nothing here can stop the run."""
import json, os, subprocess, time
from pathlib import Path
import requests

MAX_FILE = 48_000_000       # Telegram bots accept up to 50 MB
SMALL_FILE = 12_000_000     # the second try of a video that got stuck
STALL = 45                  # seconds without any progress: the connection is stuck, waiting longer does not help
BUDGET = 25 * 60            # seconds for everything in one run; after that the remaining videos are only listed
MAX_TEXT, MAX_CAPTION = 4000, 1000


def _size(s): return len(s.encode("utf-16-le")) // 2          # Telegram counts an emoji as two characters


def pieces(text, limit=MAX_TEXT):
    """Long text in parts, cut at line ends (or at spaces) where possible."""
    out, text = [], text.strip()
    while _size(text) > limit:
        part = text[:limit]
        while _size(part) > limit: part = part[:-1]
        cut = max(part.rfind("\n"), 0) or max(part.rfind(" "), 0) or len(part)
        out.append(text[:cut].rstrip()); text = text[cut:].lstrip()
    return out + ([text] if text else [])


def _call(what, method, data, field=None, path=None, timeout=60, tries=3, smaller=None):
    """One request, tried again after a network problem or a busy answer. True only when Telegram accepted it.
    smaller: makes a lighter copy of the file, used after a network problem.
    Only the kind of error is printed: the full text of a network error contains the bot's token."""
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    why = ""
    for n in range(tries):
        wait = 10 * (n + 1)
        try:
            url, data = f"https://api.telegram.org/bot{tok}/{method}", {"chat_id": chat, **data}
            if path:
                with open(path, "rb") as f: r = requests.post(url, data=data, files={field: (Path(path).name, f)}, timeout=(STALL, timeout))
            else: r = requests.post(url, data=data, timeout=timeout)
            if r.ok: print("telegram sent:", what); return True
            why = f"{r.status_code} {r.text[:150]}"
            if r.status_code != 429 and r.status_code < 500: break           # refused: asking again will not help
            if r.status_code == 429:
                try: wait = min(int(r.json()["parameters"]["retry_after"]) + 1, 120)
                except Exception: pass
        except Exception as e:
            why = type(e).__name__; print("telegram try", n + 1, "failed:", what, why)
            if smaller:
                try: path, smaller = smaller(), None
                except Exception as e: print("telegram: no smaller copy:", type(e).__name__)
        if n < tries - 1: time.sleep(wait)
    print("telegram NOT sent:", what, "|", why)
    return False


def _lighter(path, limit=None):
    """A copy small enough for Telegram, or the file itself when it already is."""
    v, limit = Path(path), limit or MAX_FILE
    if v.stat().st_size <= limit: return v
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "format=duration:stream=width,height", "-of", "json", str(v)],
                                     check=True, capture_output=True, text=True).stdout)
    kb = max(int(limit * 0.9 * 8 / 1000 / max(float(info["format"]["duration"]), 1)) - 96, 60)
    tall = info["streams"][0]["height"] > info["streams"][0]["width"]
    small = v.with_name(f"{v.stem}_tg{limit // 1_000_000}.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(v), "-vf", ("scale=720:-2" if tall else "scale=-2:540") if kb > 350 else "scale=-2:360", "-c:v", "libx264", "-preset", "veryfast",
                    "-b:v", f"{kb}k", "-maxrate", f"{kb}k", "-bufsize", f"{kb * 2}k", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(small)], check=True)
    return small


_began = None


def send(text="", photo=None, video=None, file=None, caption=""):
    """Each part is sent on its own, so one refusal does not lose the others. Returns the names of the parts that failed."""
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"): print("telegram: secrets not set, skipped"); return []
    global _began
    _began = _began or time.time()
    bad = []

    def part(what, job):
        try: ok = job()
        except Exception as e: ok = False; print("telegram NOT sent:", what, "|", type(e).__name__)
        if not ok: bad.append(what)

    for t in pieces(text): part("text", lambda: _call("text", "sendMessage", {"text": t, "disable_web_page_preview": True}))
    cap = (pieces(caption, MAX_CAPTION) or [""])[0]
    for path, method, field, wait in ((photo, "sendPhoto", "photo", 120), (video, "sendVideo", "video", 240), (file, "sendDocument", "document", 120)):
        if not path or not Path(path).exists(): continue
        extra = {"caption": cap} if cap else {}
        if field == "video":
            if time.time() - _began > BUDGET: bad.append(Path(path).name); print("telegram NOT sent:", Path(path).name, "| out of time"); continue
            extra["supports_streaming"] = "true"
            part(Path(path).name, lambda: _call(Path(path).name, method, extra, field, _lighter(path), 240, smaller=lambda: _lighter(path, SMALL_FILE)))
        else: part(Path(path).name, lambda: _call(Path(path).name, method, extra, field, path, wait))
    return bad


def script_file(script, path):
    """The whole narration as a text file. Hindi scenes also get the Roman version."""
    lines = [script["title"], ""]
    for s in script["scenes"]:
        t = int(s.get("start", 0))
        if s.get("chapter"): lines += ["", f"## {s['chapter']}"]
        lines.append(f"[{t // 60}:{t % 60:02d}] {s['say']}")
        if s.get("caption") and s["caption"].strip() != s["say"].strip(): lines.append(f"       {s['caption']}")
    Path(path).write_text("\n".join(lines), encoding="utf-8")
    return path


def send_all(report, script, made, out, channel):
    """Everything from one run: report, thumbnail, long video, texts to copy, script, subtitles and the Shorts."""
    import extras
    out = Path(out)
    bad = send(report, photo=out / "thumb.jpg", video=out / "reel.mp4")
    bad += send("📋 DESCRIPTION\n\n" + script.get("description", ""))
    bad += send("🏷 TAGS\n\n" + ", ".join(script.get("tags", [])) + "\n\n#️⃣ HASHTAGS\n\n" + " ".join(script.get("hashtags", [])))
    for name, make in ((f"script_{channel}.txt", lambda p: script_file(script, p)), (f"subtitles_{channel}.srt", lambda p: extras.srt(script["scenes"], p))):
        try: make(out / name); bad += send(file=out / name)
        except Exception as e: bad.append(name); print("telegram file skipped:", name, type(e).__name__)
    for n, m in enumerate(made, 1):
        note = f"🎬 Short {n}" + (f"\nhttps://youtube.com/shorts/{m['id']}" if m.get("id") else "")
        bad += send(photo=m.get("thumb"), caption=f"🖼 Cover of Short {n}")
        bad += send(video=m["path"], caption=note + "\n\n" + m.get("caption", m["title"]))
    if bad: send("⚠️ Could not be sent here: " + ", ".join(bad) + ". The videos are in this run's Artifacts on GitHub.")
    return bad
