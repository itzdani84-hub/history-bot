"""Films template.html. The video is cut into parts that are filmed at the same time (one per CPU core), for smooth motion."""
import base64, os, subprocess, time
import graphics
from multiprocessing import get_context
from pathlib import Path

OUT = Path("out")
CLIP_FPS = 24
TARGET_FPS, MIN_FPS = 24, 15
ARGS = ["--allow-file-access-from-files", "--enable-unsafe-swiftshader"]     # lets the page read the pictures for the 3D effect, without a graphics card
HIDDEN = ("frames", "shots", "tall", "depth")                            # used here in Python, too big to send to the page
RENDER_MINUTES = 50          # if filming would take longer than this, use fewer frames per second


def _open(browser, scenes, theme, size, short):
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})
    page.goto(Path("template.html").resolve().as_uri())
    if short: page.evaluate("a => window.vertical(a)", short)
    page.evaluate("on => window.captions(on)", os.getenv("CAPTIONS") == "on")
    page.evaluate("a => window.load(a[0], a[1])", [[{**{k: v for k, v in s.items() if k not in HIDDEN}, "full": bool(s.get("tall"))} for s in scenes], theme])
    cuts = [graphics.beats(s, bool(short), CLIP_FPS) for s in scenes]
    cdp = page.context.new_cdp_session(page)

    def shoot(t):
        page.evaluate("t => window.seek(t)", t)
        i = next((i for i, s in enumerate(scenes) if t < s["end"]), len(scenes) - 1)
        s = scenes[i]; l, d = max(t - s["start"], 0), s["end"] - s["start"]
        url = depth = None; view = q = b = 0; z, a = d, 0
        if cuts[i]:
            b = max(n for n, c in enumerate(cuts[i]) if c[0] <= l + 1e-6)
            a, url, view = cuts[i][b]; z = cuts[i][b + 1][0] if b + 1 < len(cuts[i]) else d
            if url is None: fr = s["frames"]; url = fr[min(int(l * CLIP_FPS + 1e-6), len(fr) - 1)]
            else: depth = (s.get("depth") or {}).get(url)
            q = min((l - a) / max(z - a, 0.1), 1)
        page.evaluate("a => window.show(...a)", [url, depth, view, q, i + b, *graphics.framing(s, b, len(cuts[i])), z - a, l, s.get("pace") or "normal"])
        return base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 85, "optimizeForSpeed": True})["data"])
    return page, shoot


def _part(job):
    """Films frames first..last (seconds = start + n/fps) into one silent mp4."""
    scenes, theme, size, short, start, first, last, fps, path = job
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(args=ARGS)
        _, shoot = _open(b, scenes, theme, size, short)
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-", "-vf", "noise=alls=6:allf=t",
                               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-r", str(fps), "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
        for n in range(first, last): ff.stdin.write(shoot(start + n / fps))
        ff.stdin.close()
        if ff.wait(): raise RuntimeError("ffmpeg failed")
        b.close()
    return path


def film(scenes, theme, start, end, out, size=(1920, 1080), short=None, workers=None, sound=None):
    """Writes the part of the video between `start` and `end` seconds, with the matching sound from out/mix.wav, or with its own `sound`."""
    from playwright.sync_api import sync_playwright
    workers = workers or max(1, min(os.cpu_count() or 2, 4))
    total = end - start
    with sync_playwright() as p:                       # measure the speed of this computer
        b = p.chromium.launch(args=ARGS)
        _, shoot = _open(b, scenes, theme, size, short)
        t0 = time.time()
        for k in range(12): shoot(start + total * k / 12)
        per = (time.time() - t0) / 12
        b.close()
    fps = int(max(MIN_FPS, min(TARGET_FPS, RENDER_MINUTES * 60 * workers * 0.6 / (total * per))))
    frames = int(total * fps)
    workers = min(workers, max(1, frames // (fps * 5)))
    print(f"{total/60:.1f} min of video, {per:.2f}s per frame, {fps} fps, {workers} parts at once")
    cut = [frames * i // workers for i in range(workers + 1)]
    name = Path(out).stem
    jobs = [(scenes, theme, size, short, start, cut[i], cut[i + 1], fps, str(OUT / f"{name}_part{i}.mp4")) for i in range(workers)]
    with get_context("spawn").Pool(workers) as pool: parts = pool.map(_part, jobs)
    listing = OUT / f"{name}_parts.txt"
    listing.write_text("\n".join(f"file '{Path(x).name}'" for x in parts))
    fade = f"afade=t=in:d=0.2,afade=t=out:st={max(total - 0.4, 0):.2f}:d=0.4," if short else ""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-ss", f"{0 if sound else start:.3f}", "-t", f"{total:.3f}",
                    "-i", str(sound or OUT / "mix.wav"), "-af", fade + "loudnorm=I=-14:TP=-1.5", "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-shortest", str(out)], check=True)
    for x in parts: Path(x).unlink()


def thumb_fallback(script, theme):
    """Last resort only: the AI thumbnail normally exists already."""
    from playwright.sync_api import sync_playwright
    scenes = script["scenes"]
    with sync_playwright() as p:
        b = p.chromium.launch(args=ARGS)
        page = b.new_page(viewport={"width": 1280, "height": 720})
        page.goto(Path("template.html").resolve().as_uri())
        pic = next((s["image"] for s in sorted(scenes, key=lambda x: "frames" in x) if s.get("image")), "")
        page.evaluate("a => window.thumb(a[0], a[1], a[2])", [script.get("thumb_text") or script["title"][:30], pic, theme])
        page.screenshot(path=str(OUT / "thumb.jpg"), type="jpeg", quality=88)
        b.close()
