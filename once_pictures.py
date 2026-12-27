"""One time only: the picture post for the English video of 27 December (it was made before picture posts existed)."""
import base64, datetime, json, os, subprocess, sys
from pathlib import Path
import requests, imageio_ffmpeg
import social, tg

FF = imageio_ffmpeg.get_ffmpeg_exe()
# scene number -> second near the end of that scene, when the labels have gone
SCENES = {22: 195.6, 26: 230.6, 28: 248.6, 29: 258.6, 30: 269.6, 32: 290.6, 38: 342.6, 39: 352.6, 40: 361.6, 42: 377.6, 65: 602.6, 96: 927.6}
SAFE = [22, 30, 40, 42]
TEXT = """Dyatlov Pass Incident: What Killed the 9 Hikers in 1959?

One freezing night in February 1959, nine young hikers left their tent through cuts made from the inside.

Outside it was about minus forty degrees. Their coats, boots and warm gear stayed behind.

Their footprints led down the mountain at a calm, steady pace. Nobody seemed to be running.

Weeks later, searchers found the tent half-buried in the snow, and nobody in it.

These were experienced hikers. So what could make them leave the only shelter they had?

What theory do you believe truly explains why the hikers fled their tent that night?

#DyatlovPass #UnsolvedMystery #Documentary #TrueStory

Pictures are AI illustrations.

Watch the full video:
https://youtu.be/5guUgj7c3DY"""


def choose(files):
    ask = f"""These {len(files)} pictures are frames from a documentary about the 1959 Dyatlov Pass hikers, in story order. Their numbers, in the same order: {list(files)}.
Choose the 4 best for a Facebook post: strong, clearly different from each other, and no written words, labels, maps, charts or numbers on them, no half-finished fades, no dead bodies, blood or injuries, no distorted faces or hands.
Return JSON: {{"best": [4 numbers from the list]}}"""
    parts = [{"text": ask}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(small(p)).decode()}} for p in files.values()]
    for model in ("gemini-3.8-flash", "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", timeout=90, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                              json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
            if not r.ok: print(model, r.status_code); continue
            a = json.loads("".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]))
            best = sorted({int(x) for x in (a[0] if isinstance(a, list) else a)["best"]} & set(files))
            if len(best) == 4: print("chosen by", model); return best
        except Exception as e: print(model, type(e).__name__)
    print("chosen without Gemini"); return [i for i in SAFE if i in files]


def small(p, width=512): return subprocess.run([FF, "-loglevel", "error", "-i", str(p), "-vf", f"scale={width}:-2", "-q:v", "6", "-f", "mjpeg", "-"], capture_output=True, check=True).stdout


video, files = sys.argv[1], {}
for i, t in SCENES.items():
    p = Path(f"picture{i}.jpg")
    subprocess.run([FF, "-y", "-loglevel", "error", "-ss", str(t), "-i", video, "-frames:v", "1", "-q:v", "2", str(p)], check=True)
    if p.exists() and p.stat().st_size > 20000: files[i] = p
best = choose(files); print("RESULT pictures", best)
for i in best: print(f"SEE {i} " + base64.b64encode(small(files[i], 360)).decode())
if len(best) != 4: raise SystemExit("RESULT not posted: fewer than 4 pictures")
page, token, _ = social.keys("en")
pictures, now = [files[i] for i in best], datetime.datetime.now(social.UTC)
try:
    post = social.facebook_album(page, token, pictures, TEXT, now + datetime.timedelta(minutes=25)); how = "waiting, goes public in 25 minutes"
except RuntimeError as e:                      # a refusal: nothing was posted, so post it straight away instead
    print("RESULT scheduling refused:", str(e)[:300])
    post = social.facebook_album(page, token, pictures, TEXT, now); how = "public now"
print("RESULT OK", how, post)
tg._call("picture post", "sendMessage", {"text": f"English Facebook picture post: OK ({how})"})
