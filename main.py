import array, math, wave, asyncio, base64, json, os, random, re, subprocess, sys, time
from pathlib import Path
import requests

NICHE = "real incidents from history, told as gripping true stories"
import datetime
CHANNEL = os.getenv("CHANNEL") or ("en" if datetime.date.today().toordinal() % 2 else "hi")
LANGS = {
    "en": {"voice": "en-US-AndrewMultilingualNeural", "rate": "-4%", "pitch": "-3Hz", "gemini": "Charon", "style": "deep, gripping documentary narrator", "say": "1-2 short sentences of spoken English", "caption": "exactly the same text as say"},
    "hi": {"voice": "hi-IN-MadhurNeural", "rate": "-2%", "pitch": "-4Hz", "gemini": "Algieba", "style": "warm, suspenseful Hindi storyteller", "say": "1-2 short sentences of spoken Hindi in Devanagari", "caption": "the same words written in Roman Hinglish"},
}
VOICE = LANGS[CHANNEL]["voice"]
RENDER_MINUTES = 9
STYLE = 0  # set per video
PUBLISH_UTC = {"en": 19, "hi": 13}  # 2 PM US Eastern (winter) / 6 PM Pakistan
OUT = Path("out"); OUT.mkdir(exist_ok=True)
HIST = Path(f"history_{CHANNEL}.json")
if os.getenv(f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"):
    os.environ["YT_REFRESH_TOKEN"] = os.environ[f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"]

PREVIEW = os.getenv("PREVIEW") == "true"  # short sample, never uploads
if PREVIEW: os.environ["UPLOAD"] = "false"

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
                free = lic.lower().startswith(("public domain", "pd", "cc0"))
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

USED = Path("used_clips.json")
NO_REPEAT = 600  # a clip can return only after this many other clips

def add_clips(scenes):
    key = os.getenv("PIXABAY_API_KEY")
    used = json.loads(USED.read_text()) if USED.exists() else []
    if not key: return used
    recent, found = set(used[-NO_REPEAT:]), {}
    for i, s in enumerate(scenes):
        q = (s.get("clip") or "").strip().lower()
        if q not in ("ocean waves", "storm clouds", "campfire", "fog", "desert dunes", "forest", "mountains", "rain", "night sky"): continue  # nothing man-made or modern
        try:
            if q not in found:
                r = requests.get("https://pixabay.com/api/videos/", params={"key": key, "q": q, "per_page": 100, "safesearch": "true", "video_type": "film"}, timeout=30)
                if not r.ok: print("Pixabay", r.status_code); continue
                found[q] = r.json()["hits"]
            fresh = [h for h in found[q] if h["id"] not in recent]
            if not fresh: continue
            hit = random.choice(fresh[:25])
            src, d = OUT/f"clip{i}.mp4", OUT/f"clip{i}"; d.mkdir(exist_ok=True)
            data = requests.get(hit["videos"]["medium"]["url"], timeout=120); data.raise_for_status(); src.write_bytes(data.content)
            sh("ffmpeg","-y","-stream_loop","-1","-i",str(src),"-t",str(min(4.0, s["end"] - s["start"])),"-an",
               "-vf","fps=12,scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720","-q:v","4",str(d/"%05d.jpg"))
            s["frames"] = [f.resolve().as_uri() for f in sorted(d.glob("*.jpg"))]
            s["image"] = "data:image/jpeg;base64," + base64.b64encode((d/"00001.jpg").read_bytes()).decode()
            recent.add(hit["id"]); used.append(hit["id"])
        except Exception as e: print("clip skipped:", type(e).__name__)
        print("clip", q, "->", "added" if "frames" in s else "kept picture")
    return used

ART = ["cinematic photorealistic film still", "dramatic oil painting", "graphic novel art with bold ink", "vintage sepia photograph", "soft watercolor illustration", "detailed 3D render, moody light"]

def ai_images(scenes, theme, script, hist=()):
    import thumbs
    jobs = [(i, f"{p}. {ART[theme % 6]}, no text, no watermark") for i, s in enumerate(scenes) for p in (s.get("images") or [])[:2]]
    tj = []
    try: tj = thumbs.jobs(script, list(hist)) if (script.get("thumb_prompts") or script.get("thumb_prompt")) else []
    except Exception as e: print("thumbnail prompts skipped:", e)
    jobs += [(("t", lab), p) for lab, p in tj]
    got = {}
    try:
        import images
        with images.app.run():
            results = list(images.Flux().make.map([p for _, p in jobs], return_exceptions=True))
        for n, ((i, _), data) in enumerate(zip(jobs, results)):
            if not isinstance(data, bytes): continue
            if isinstance(i, tuple): got[i[1]] = data; continue
            f = OUT/f"ai{n}.jpg"; f.write_bytes(data)
            s = scenes[i]; s.setdefault("shots", []).append(f.resolve().as_uri())
            s.setdefault("image", "data:image/jpeg;base64," + base64.b64encode(data).decode())
        print("AI images:", sum(len(s.get("shots", [])) for s in scenes), "of", len(jobs) - len(tj), "| thumbnail versions:", len(got), "of", len(tj))
    except Exception as e: print("AI images failed:", e)
    if tj and got:
        try:
            labels = [l for l, _ in tj]
            style = thumbs.build([got.get(l) for l in labels], labels, script, gemini_vision, str(OUT/"thumb.jpg"))
            script["thumb_style"] = style; print("THUMBNAIL made, design:", style)
        except Exception as e: print("thumbnail build failed:", repr(e)[:200])
    return any(s.get("shots") for s in scenes)

def update_stats(hist):
    ids = [h["id"] for h in hist if h.get("id")][-50:]
    if not ids or not os.getenv("YT_REFRESH_TOKEN"): return
    try:
        items = youtube().videos().list(part="statistics", id=",".join(ids)).execute()["items"]
        views = {i["id"]: int(i["statistics"].get("viewCount", 0)) for i in items}
        for h in hist:
            if h.get("id") in views: h["views"] = views[h["id"]]
    except Exception as e: print("stats skipped:", e)

GEMINI_MODELS = ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

def _gen(body, models=GEMINI_MODELS, tries=2, timeout=300):
    """Calls Gemini with model fallback. Returns the response text. Raises RuntimeError if everything fails."""
    last = ""
    for model in models:
        for attempt in range(tries):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=timeout)
                if r.ok:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    return "".join(p.get("text", "") for p in parts)
                last = f"{model} {r.status_code} {r.text[:200]}"; print(last)
                if r.status_code in (404, 400, 429): break                  # unusable name, or this model's quota is used up: next model at once
                if attempt < tries - 1: time.sleep(20 * (attempt + 1))        # 503 busy: short wait, then another model
            except Exception as e:
                last = f"{model} {type(e).__name__}"; print("Gemini error:", last); time.sleep(15)
    raise RuntimeError("Gemini failed: " + last)

def _backup_text(prompt):
    """Free backup brains used only when every Gemini model failed. Needs a free key in GROQ_API_KEY and/or OPENROUTER_API_KEY. Returns JSON text."""
    prompt = prompt[:26000] if len(prompt) > 26000 else prompt     # free plans accept fewer tokens per minute
    tries = []
    if os.getenv("GROQ_API_KEY"):
        for m in ("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "llama-3.1-8b-instant"):
            tries.append(("https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"], m))
    if os.getenv("OPENROUTER_API_KEY"):
        for m in ("meta-llama/llama-3.3-70b-instruct:free", "openai/gpt-oss-120b:free", "openrouter/free"):
            tries.append(("https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"], m))
    for url, key, model in tries:
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + key}, timeout=240,
                              json={"model": model, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}, "temperature": 0.7, "max_tokens": 9000})
            if r.ok:
                txt = r.json()["choices"][0]["message"]["content"]
                if txt and txt.strip(): print("BACKUP BRAIN used:", model); return txt
            print("backup", model, r.status_code, r.text[:120])
        except Exception as e:
            print("backup", model, type(e).__name__)
    raise RuntimeError("no backup brain available")

def gemini(prompt, images=None):
    """JSON answer. `images` = optional list of jpeg bytes shown to the model (vision)."""
    parts = [{"text": prompt}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(i).decode()}} for i in (images or [])]
    try:
        txt = _gen({"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
    except RuntimeError:
        if images: raise                 # picture checks cannot use the text-only backups
        txt = _backup_text(prompt)
    try: return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}|\[.*\]", txt, re.S)
        if m: return json.loads(m.group(0))
        raise

def gemini_search(prompt):
    """Plain-text answer grounded in live Google Search (cannot be combined with JSON mode)."""
    return _gen({"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}, models=GEMINI_MODELS[:4], tries=2, timeout=240)

def gemini_vision(prompt, images): return gemini(prompt, images)

def wikipedia(title):
    r = requests.get("https://en.wikipedia.org/w/api.php", headers={"User-Agent": "reel-bot/1.0 (personal video project)"}, timeout=30,
        params={"action": "query", "format": "json", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title})
    r.raise_for_status()
    return next(iter(r.json()["query"]["pages"].values())).get("extract", "")

def write_script(hist):
    import topics, seo
    used = [h.get("wiki") for f in Path(".").glob("history_*.json") for h in json.loads(f.read_text())]
    n = len(hist) if os.getenv("UPLOAD", "true") == "true" else random.randrange(1000)
    pick = topics.choose(gemini, gemini_search, hist, used, n)
    wiki, source, mode = pick["wiki"], pick["source"], pick["mode"]
    L = LANGS[CHANNEL]
    long_story = len(source) > 14000
    n_scenes, words = ("45 to 55", "about 1100") if long_story else ("32 to 40", "about 800")
    news_rule = ("This is a RECENT real incident. Be respectful to victims, state only what the source says, say 'according to reports' or 'investigators say' where it is uncertain, "
                 "never speculate about blame, no graphic details. Open with the most striking confirmed fact." if mode == "news" else "")
    s = gemini(f"""Write an 8 minute YouTube documentary story about "{wiki}" using ONLY facts in the source below. {news_rule}
This must keep people watching to the very end. Retention rules, all strictly truthful to the source:
- Scene 1: a 5-second cold open on the single most shocking moment or fact, no greeting, no "welcome". Scene 2 poses the big question that is only answered near the end (an open loop).
- Then go back and tell it in order. Short, vivid spoken sentences, concrete details (numbers, names, places), emotion and stakes. Never explain what a viewer can see.
- Every 6-8 scenes: a pattern interrupt, either a sharp mini cliffhanger ("But what happened next...") or a surprising fact or a direct question to the viewer.
- Halfway: one natural half sentence asking viewers to like. Last scene: a real payoff that answers the opening question, then ONE opinion question for the comments, then ask to subscribe and tease that another incredible story is coming.
No gore, no invented facts, no invented quotes.
Return JSON: {{"title": "under 70 chars", "description": "3 sentences", "tags": ["..."], "cast": "fixed visual description of the main people and place (age, face, clothing, era), under 40 words", "question": "the comment question",
"thumb_text": "2-3 BIG curiosity words in Latin letters, true to the story", "thumb_sub": "1-3 word label, e.g. a year or 'TRUE STORY'",
"thumb_prompts": ["two English picture descriptions for the thumbnail, completely different: first = extreme close-up of ONE person's face or one striking object with strong emotion or danger, second = a huge dramatic wide scene with one tiny human figure. Photorealistic, high contrast, empty space on one side, no text, no gore"],
"scenes": [{{"say": "{L['say']}", "caption": "{L['caption']}", "heading": "2-5 words in English", "emoji": "one emoji", "map": "only for 2 scenes where location matters, one of them scene 3: {{lat: number, lon: number, label: place name}} as a JSON object, else null", "fx": "empty unless the story clearly calls for it, then one of: snow, rain, storm, embers, dust, fog, bubbles, stars, leaves, sparks or scratches", "stat": "a year, date or number from this scene, else empty", "chapter": "short chapter title if a new part starts here, else empty",
"sfx": "ONLY where it really helps (about 1 scene in 5, never in the last scene), one of: impact, riser, heartbeat, thunder, wind, waves, bell, tick, creak, whoosh; else empty",
"images": ["2 very different English prompts for AI illustrations of exactly what is said: vary wide landscape, action, close-up of an object, one person, crowd. Show the main people only when the sentence is about them, and then repeat their cast description. Candid action, never posing for the camera. State the year; nothing modern; no text in image, no gore"], "clip": "for about every third scene, exactly one of: ocean waves, storm clouds, campfire, fog, desert dunes, forest, mountains, rain, night sky; else empty", "search": "2-4 English words naming a real person, place, object or event to find a historical picture of"}}]}}
{n_scenes} scenes, {words} words of narration in total.
SOURCE:
{source[:40000]}""")
    if isinstance(s, list): s = s[0]
    s["wiki"], s["mode"] = wiki, mode
    # researched SEO (title, description, tags, hashtags, thumbnail words)
    outline = "\n".join(f"- {x.get('heading', '')}: {x.get('say', '')[:90]}" for x in s["scenes"][:60])
    clean_desc = seo.clean_text(s.get("description", ""))
    fb = {"title": s.get("title", wiki), "description": clean_desc, "tags": s.get("tags", []), "thumb_text": s.get("thumb_text", "")}
    meta = seo.build(gemini, gemini_search, wiki, outline, fb, CHANNEL, CHANNEL)
    s["title"], s["tags"], s["hashtags"], s["seo_desc"] = meta["title"], meta["tags"], meta["hashtags"], meta["description"] or clean_desc
    if meta.get("thumb_text") and not s.get("thumb_text"): s["thumb_text"] = meta["thumb_text"]
    s["thumb_text"] = (meta.get("thumb_text") or s.get("thumb_text") or s["title"][:18])
    print("TITLE:", s["title"]); print("HASHTAGS:", " ".join(s["hashtags"])); print("TAGS:", ", ".join(s["tags"]))
    s["description"] = s["seo_desc"]
    return s

def chunks(scenes):
    out, cur = [], []
    for s in scenes:
        cur.append(s)
        if sum(len(x["say"]) for x in cur) > 1300: out.append(cur); cur = []
    return out + ([cur] if cur else [])

def gemini_tts(text, path):
    L = LANGS[CHANNEL]
    for model in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
        for attempt in range(3):
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=600,
                json={"contents": [{"role": "user", "parts": [{"text": text, "speech_metadata": {"style": L["style"]}}]}],
                      "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": L["gemini"]}}}})
            if r.ok:
                path.write_bytes(base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])); return
            print(model, r.status_code, r.text[:300])
            if r.status_code == 429 and "PerDay" in r.text: break
            time.sleep(35 * (attempt + 1))
    raise RuntimeError("Gemini TTS unavailable")

async def edge(text, path):
    import edge_tts
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, VOICE, rate=LANGS[CHANNEL]["rate"], pitch=LANGS[CHANNEL]["pitch"]).save(str(path)); return
        except Exception as e:
            if attempt == 3: raise
            print("Edge retry:", e); await asyncio.sleep(10 * (attempt + 1))

def narrate(groups):
    try:
        for i, g in enumerate(groups): gemini_tts(" <long pause> ".join(s["say"] for s in g), OUT/f"v{i}.wav")
        print("VOICE: Gemini")
    except Exception as e:
        if CHANNEL == "hi":
            # the Microsoft Hindi voice is never used: stop, tell the owner by Telegram, no video today
            raise RuntimeError(f"Hindi voice (Gemini) unavailable, no video made today: {str(e)[:150]}")
        print("VOICE: backup Edge voice used because:", e)
        for i, g in enumerate(groups):
            asyncio.run(edge(" ".join(s["say"] for s in g), OUT/f"e{i}.mp3"))
            sh("ffmpeg","-y","-i",str(OUT/f"e{i}.mp3"),"-af","highpass=f=70,equalizer=f=140:t=q:w=1:g=2,equalizer=f=3500:t=q:w=1:g=2,acompressor=threshold=-18dB:ratio=3:makeup=2",str(OUT/f"v{i}.wav"))

def make_audio(scenes):
    groups = chunks(scenes); narrate(groups)
    t, parts = 0.0, []
    for i, g in enumerate(groups):
        w = OUT/f"a{i}.wav"
        sh("ffmpeg","-y","-i",str(OUT/f"v{i}.wav"),"-af","apad=pad_dur=0.6","-ar","44100","-ac","2",str(w))
        d = duration(w)
        log = subprocess.run(["ffmpeg","-i",str(w),"-af","silencedetect=noise=-35dB:d=0.25","-f","null","-"], capture_output=True, text=True).stderr
        mids = [(float(x) + float(y)) / 2 for x, y in zip(re.findall(r"silence_start: ([\d.]+)", log), re.findall(r"silence_end: ([\d.]+)", log))]
        import align
        align.align_chunk(g, d, t, mids, align.whisper_words(w, CHANNEL))
        t += d; parts.append(f"file '{w.name}'")
    (OUT/"list.txt").write_text("\n".join(parts))
    sh("ffmpeg","-y","-f","concat","-safe","0","-i",str(OUT/"list.txt"),str(OUT/"voice.wav"))
    import audio
    ev = audio.mix(scenes, t, OUT, STYLE)
    print("sound effects:", [(round(x[0]), x[1]) for x in ev])
    return t

def render(script, total, theme):
    from playwright.sync_api import sync_playwright
    scenes = script["scenes"]
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(Path("template.html").resolve().as_uri())
        page.evaluate("a => window.load(a[0], a[1])", [[{k: v for k, v in s.items() if k not in ("frames", "shots")} for s in scenes], theme])
        def draw(t):
            page.evaluate("t => window.seek(t)", t)
            s = next((s for s in scenes if t < s["end"]), scenes[-1])
            l, d = max(t - s["start"], 0), s["end"] - s["start"]
            fr, sh_ = s.get("frames"), s.get("shots")
            if fr and (l < len(fr) / 12 or not sh_): seq, k = fr, int(l * 12)
            else: seq, k = sh_, int(l / d * len(sh_ or [1]))
            if seq: page.evaluate("u => window.clip(u)", seq[min(k, len(seq) - 1)])
        cdp = page.context.new_cdp_session(page)
        grab = lambda: base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 85, "optimizeForSpeed": True})["data"])
        t0 = time.time()
        for k in range(12):
            draw(total * k / 12); grab()
        per = (time.time() - t0) / 12
        fps = int(max(12, min(24, RENDER_MINUTES * 60 / (total * per))))
        print(f"{total/60:.1f} min video, {per:.2f}s per frame, {fps} fps")
        ff = subprocess.Popen(["ffmpeg","-y","-loglevel","error","-f","image2pipe","-framerate",str(fps),"-i","-",
            "-i",str(OUT/"mix.wav"),"-vf","noise=alls=6:allf=t","-af","loudnorm=I=-14:TP=-1.5","-c:v","libx264","-preset","veryfast","-crf","23",
            "-r","24","-pix_fmt","yuv420p","-c:a","aac","-ar","44100","-shortest",str(OUT/"reel.mp4")], stdin=subprocess.PIPE)
        for f in range(int(total * fps)):
            draw(f / fps)
            ff.stdin.write(grab())
        ff.stdin.close()
        if ff.wait(): sys.exit("ffmpeg failed")
        if not (OUT/"thumb.jpg").exists():                      # last resort only: the AI thumbnail normally exists already
            page = b.new_page(viewport={"width": 1280, "height": 720})
            page.goto(Path("template.html").resolve().as_uri())
            pic = next((s["image"] for s in sorted(scenes, key=lambda x: "frames" in x) if s.get("image")), "")
            page.evaluate("a => window.thumb(a[0], a[1], a[2])", [script.get("thumb_text") or script["title"][:30], pic, theme])
            page.screenshot(path=str(OUT/"thumb.jpg"), type="jpeg", quality=88)
        b.close()

def set_thumbnail(yt, vid):
    from googleapiclient.http import MediaFileUpload
    path = OUT/"thumb.jpg"
    if not path.exists(): print("THUMBNAIL: no file was made"); return False
    note = ""
    for attempt in range(4):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
            print("THUMBNAIL uploaded"); note = "Thumbnail uploaded."; ok = True; break
        except Exception as e:
            code = getattr(getattr(e, "resp", None), "status", "?"); body = getattr(e, "content", b"")
            body = body.decode("utf8", "ignore")[:300] if isinstance(body, bytes) else str(e)[:300]
            print(f"THUMBNAIL attempt {attempt + 1} failed: HTTP {code} {body}")
            if code == 403 and "custom" in body.lower(): break          # waiting will not fix a missing permission
            time.sleep(25 * (attempt + 1))
    else: ok = False
    if not ok:
        note = ("THUMBNAIL NOT UPLOADED. Download it from this run's Artifacts and set it by hand. Most common reason: the YouTube channel is not phone-verified "
                "(youtube.com/verify; custom thumbnails can take up to 24 hours to switch on after verifying).")
        print(note)
    try:
        if os.getenv("GITHUB_STEP_SUMMARY"): Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a").write(f"### Video {vid} ({CHANNEL})\n{note}\n")
    except Exception: pass
    return ok

def upload(s):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": s["title"][:100], "description": s["description"][:4900].replace("<", "").replace(">", ""), "tags": s["tags"][:30], "categoryId": "27",
                        "defaultLanguage": "hi" if CHANNEL == "hi" else "en", "defaultAudioLanguage": "hi" if CHANNEL == "hi" else "en"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    now = datetime.datetime.now(datetime.timezone.utc)
    when = now.replace(hour=PUBLISH_UTC[CHANNEL], minute=0, second=0, microsecond=0)
    if datetime.timedelta(minutes=10) < when - now:
        body["status"].update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
    yt = youtube()
    vid = yt.videos().insert(part="snippet,status", body=body,
        media_body=MediaFileUpload(str(OUT/"reel.mp4"), resumable=True)).execute()["id"]
    time.sleep(20)
    set_thumbnail(yt, vid)
    return vid

# ---------- Telegram: a message on EVERY run (success or failure) ----------
def tg_send(text="", photo=None, video=None):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat: print("telegram: secrets not set, skipped"); return
    base = f"https://api.telegram.org/bot{tok}/"
    try:
        if text: requests.post(base + "sendMessage", data={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}, timeout=60)
        if photo and Path(photo).exists():
            requests.post(base + "sendPhoto", data={"chat_id": chat}, files={"photo": open(photo, "rb")}, timeout=120)
        if video and Path(video).exists():
            v = Path(video)
            if v.stat().st_size > 48_000_000:      # Telegram bots accept up to 50 MB: make a lighter copy
                dur = float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v)).strip() or 60)
                kb = int(44_000_000 * 8 / 1000 / max(dur, 1)) - 96
                small = v.with_name("tg_small.mp4")
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(v), "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{max(kb, 200)}k",
                                "-maxrate", f"{max(kb, 200)}k", "-bufsize", f"{max(kb, 200)*2}k", "-c:a", "aac", "-b:a", "96k", str(small)], check=True)
                v = small
            r = requests.post(base + "sendVideo", data={"chat_id": chat, "supports_streaming": "true"}, files={"video": open(v, "rb")}, timeout=600)
            if not r.ok: print("telegram video:", r.status_code, r.text[:150])
        print("telegram: sent")
    except Exception as e:
        print("telegram failed:", repr(e)[:150])


def _crash_hook(et, ev, tb):
    import traceback
    sys.__excepthook__(et, ev, tb)
    tg_send(f"❌ reel-bot ({CHANNEL}) FAILED\n{et.__name__}: {str(ev)[:600]}")
sys.excepthook = _crash_hook


if __name__ == "__main__":
    hist = json.loads(HIST.read_text()) if HIST.exists() else []
    update_stats(hist)
    script = write_script(hist)
    if PREVIEW: script["scenes"] = script["scenes"][:5]
    theme = len(hist) + (3 if CHANNEL == "hi" else 0)
    if os.getenv("UPLOAD", "true") != "true": theme = random.randrange(24)
    STYLE = theme % 6
    ai = ai_images(script["scenes"], theme, script, hist)
    if not ai: add_pictures(script["scenes"])        # public-domain / CC0 pictures only, so no credit line is needed
    total = make_audio(script["scenes"])
    used = add_clips(script["scenes"])
    sc = script["scenes"]
    sc[len(sc) // 2]["cta"] = "like"; sc[-1]["cta"] = "end"
    if any(s.get("map") for s in sc):
        try:
            world = requests.get("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson", timeout=60).json()
            rings = [r for f in world["features"] for poly in ([f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"]) for r in poly[:1]]
            for s in sc:
                if isinstance(s.get("map"), dict): s["world"] = rings
        except Exception as e: print("map skipped:", e)
    marks = [(0, "The story begins")]
    for s in sc:
        if s.get("chapter") and s["start"] - marks[-1][0] >= 15: marks.append((s["start"], s["chapter"]))
    import seo
    chapters = "\n".join(f"{int(t)//60}:{int(t)%60:02d} {c}" for t, c in marks) if len(marks) >= 3 else ""
    script["description"] = seo.final_description({"description": script["description"], "hashtags": script.get("hashtags", [])}, script.get("question", ""), chapters)
    print("DESCRIPTION:\n" + script["description"])
    render(script, total, theme)
    if os.getenv("UPLOAD", "true") == "true":
        hist.append({"title": script["title"], "wiki": script["wiki"], "mode": script.get("mode", "history"), "thumb_style": script.get("thumb_style"),
                     "date": datetime.date.today().isoformat(), "id": upload(script)})
        USED.write_text(json.dumps(used[-3000:]))
    HIST.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
    up = os.getenv("UPLOAD", "true") == "true"
    vid = hist[-1].get("id") if up and hist else None
    msg = (f"✅ reel-bot ({CHANNEL}) {'UPLOADED' if vid else 'preview made (not uploaded)'}\n\n{script['title']}\n"
           f"Topic: {script.get('wiki','')} [{script.get('mode','')}]\nThumbnail design: {script.get('thumb_style','-')}\nLength: {total/60:.1f} min")
    if vid: msg += f"\nhttps://youtu.be/{vid}"
    tg_send(msg, photo=OUT / "thumb.jpg", video=OUT / "reel.mp4")
