import asyncio, base64, json, os, re, subprocess, sys, time
from pathlib import Path
import requests

NICHE = "real incidents from history, told as gripping true stories"
import datetime
CHANNEL = os.getenv("CHANNEL") or ("en" if datetime.date.today().toordinal() % 2 else "hi")
LANGS = {
    "en": {"voice": "en-US-AndrewNeural", "say": "2-3 sentences of spoken English", "caption": "exactly the same text as say"},
    "hi": {"voice": "hi-IN-MadhurNeural", "say": "2-3 sentences of spoken Hindi in Devanagari", "caption": "the same words written in Roman Hinglish"},
}
VOICE = LANGS[CHANNEL]["voice"]
FPS = 24
OUT = Path("out"); OUT.mkdir(exist_ok=True)
HIST = Path(f"history_{CHANNEL}.json")
if os.getenv(f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"):
    os.environ["YT_REFRESH_TOKEN"] = os.environ[f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"]

def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout
def duration(p): return float(sh("ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(p)))

def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=c)

def add_pictures(scenes):
    ua = {"User-Agent": "reel-bot/1.0 (personal video project)"}
    credits, used = [], set()
    for s in scenes:
        time.sleep(1)
        try:
            r = requests.get("https://commons.wikimedia.org/w/api.php", headers=ua, timeout=30, params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 15,
                "gsrsearch": s.get("search", "") + " filetype:bitmap", "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata", "iiurlwidth": 1280})
            r.raise_for_status()
            for page in sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda x: x["index"]):
                info = page["imageinfo"][0]; meta = info.get("extmetadata", {})
                lic = meta.get("LicenseShortName", {}).get("value", "")
                free = lic.lower().startswith(("public domain", "pd", "cc0")) or (lic.startswith("CC BY ") and "SA" not in lic)
                if not free or info["mime"] not in ("image/jpeg", "image/png") or page["title"] in used: continue
                img = requests.get(info.get("thumburl", info["url"]), headers=ua, timeout=60); img.raise_for_status()
                s["image"] = f"data:{info['mime']};base64," + base64.b64encode(img.content).decode()
                used.add(page["title"])
                author = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()[:60]
                credits.append(f"{author or 'Unknown'}, {lic}: {info['descriptionurl']}")
                break
        except Exception as e: print("picture skipped:", e)
        print(s.get("search"), "->", "picture" if "image" in s else "emoji")
    return credits

def update_stats(hist):
    ids = [h["id"] for h in hist if h.get("id")][-50:]
    if not ids or not os.getenv("YT_REFRESH_TOKEN"): return
    try:
        items = youtube().videos().list(part="statistics", id=",".join(ids)).execute()["items"]
        views = {i["id"]: int(i["statistics"].get("viewCount", 0)) for i in items}
        for h in hist:
            if h.get("id") in views: h["views"] = views[h["id"]]
    except Exception as e: print("stats skipped:", e)

def gemini(prompt):
    for attempt in range(4):
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}, timeout=300)
        if r.ok: return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        print(r.status_code, r.text[:300]); time.sleep(30 * (attempt + 1))
    sys.exit("Gemini failed")

def gemini(prompt):
    for attempt in range(4):
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}, timeout=300)
        if r.ok: return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        print(r.status_code, r.text[:300]); time.sleep(30 * (attempt + 1))
    sys.exit("Gemini failed")

def wikipedia(title):
    r = requests.get("https://en.wikipedia.org/w/api.php", headers={"User-Agent": "reel-bot/1.0 (personal video project)"}, timeout=30,
        params={"action": "query", "format": "json", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title})
    r.raise_for_status()
    return next(iter(r.json()["query"]["pages"].values())).get("extract", "")

def write_script(hist):
    best = [h["title"] for h in sorted(hist, key=lambda h: h.get("views", 0), reverse=True)[:5]]
    used = [h.get("wiki") for f in Path(".").glob("history_*.json") for h in json.loads(f.read_text())]
    for _ in range(3):
        wiki = gemini(f'Pick one topic about {NICHE}. Not any of: {used}. Similar appeal to: {best}. Return JSON {{"wiki": "exact English Wikipedia article title"}}')["wiki"]
        source = wikipedia(wiki)
        if len(source) > 6000: break
    else: sys.exit("no good source article")
    L = LANGS[CHANNEL]
    s = gemini(f"""Write an 8-10 minute YouTube documentary story about "{wiki}" using ONLY facts in the source below.
Storytelling: tense opening hook, background, build-up, the incident, aftermath, closing line. No gore.
Return JSON: {{"title": "under 80 chars", "description": "...", "tags": ["..."],
"scenes": [{{"say": "{L['say']}", "caption": "{L['caption']}", "heading": "2-5 words in English", "emoji": "one emoji",
"search": "2-4 English words naming a real person, place, object or event to find a historical picture of"}}]}}
35 to 45 scenes, about 1200-1400 words of narration in total.
SOURCE:
{source[:40000]}""")
    s["wiki"] = wiki
    s["description"] += "\n\nSource: https://en.wikipedia.org/wiki/" + wiki.replace(" ", "_")
    return s

async def speak(scenes):
    import edge_tts
    for i, s in enumerate(scenes):
        await edge_tts.Communicate(s["say"], VOICE, rate="+8%").save(str(OUT / f"v{i}.mp3"))

def make_audio(scenes):
    t, parts = 0.0, []
    for i, s in enumerate(scenes):
        d = duration(OUT / f"v{i}.mp3") + 0.25
        w = OUT / f"a{i}.wav"
        sh("ffmpeg","-y","-i",str(OUT/f"v{i}.mp3"),"-f","lavfi","-i","sine=frequency=700:duration=0.07",
           "-filter_complex",f"[1]volume=0.25[p];[0]apad=whole_dur={d}[v];[v][p]amix=duration=first:normalize=0","-ar","44100","-ac","2",str(w))
        d = duration(w); s["start"], s["end"] = t, t + d; t += d; parts.append(f"file '{w.name}'")
    (OUT/"list.txt").write_text("\n".join(parts))
    sh("ffmpeg","-y","-f","concat","-safe","0","-i",str(OUT/"list.txt"),str(OUT/"voice.wav"))
    return t

def render(scenes, total):
    from playwright.sync_api import sync_playwright
    ff = subprocess.Popen(["ffmpeg","-y","-loglevel","error","-f","image2pipe","-framerate",str(FPS),"-i","-",
        "-i",str(OUT/"voice.wav"),"-af","loudnorm=I=-14:TP=-1.5","-c:v","libx264","-pix_fmt","yuv420p",
        "-c:a","aac","-ar","44100","-shortest",str(OUT/"reel.mp4")], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(Path("template.html").resolve().as_uri())
        page.evaluate("s => window.load(s)", scenes)
        for f in range(int(total * FPS)):
            page.evaluate("t => window.seek(t)", f / FPS)
            shot = page.screenshot(type="jpeg", quality=90)
            if f == FPS * 2: (OUT/"thumb.jpg").write_bytes(shot)
            ff.stdin.write(shot)
        b.close()
    ff.stdin.close()
    if ff.wait(): sys.exit("ffmpeg failed")

def upload(s):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": s["title"][:100], "description": s["description"][:4900].replace("<", "").replace(">", ""), "tags": s["tags"][:10], "categoryId": "27"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    yt = youtube()
    vid = yt.videos().insert(part="snippet,status", body=body,
        media_body=MediaFileUpload(str(OUT/"reel.mp4"), resumable=True)).execute()["id"]
    try: yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(OUT/"thumb.jpg"))).execute()
    except Exception as e: print("thumbnail skipped:", e)
    return vid

if __name__ == "__main__":
    hist = json.loads(HIST.read_text()) if HIST.exists() else []
    update_stats(hist)
    script = write_script(hist)
    credits = add_pictures(script["scenes"])
    if credits: script["description"] = (script["description"] + "\n\nPictures (cropped):\n" + "\n".join(credits))[:4900].replace("<", "").replace(">", "")
    asyncio.run(speak(script["scenes"]))
    render(script["scenes"], make_audio(script["scenes"]))
    if os.getenv("UPLOAD", "true") == "true":
        hist.append({"title": script["title"], "topic": script["topic"], "id": upload(script)})
    HIST.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
