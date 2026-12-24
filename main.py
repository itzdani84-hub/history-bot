import array, math, wave, asyncio, base64, json, os, random, re, subprocess, sys, time
from pathlib import Path
import requests

import datetime
import captions, seo, thumb, topics
from common import gemini, youtube, today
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

USED = Path("used_clips.json")
NO_REPEAT = 600  # a clip can return only after this many other clips

def add_clips(scenes):
    key = os.getenv("PIXABAY_API_KEY")
    used = json.loads(USED.read_text()) if USED.exists() else []
    if not key: return used
    recent, found = set(used[-NO_REPEAT:]), {}
    for i, s in enumerate(scenes):
        if i < 3 or s.get("shots"): continue   # never replace the hook or a matching illustration
        q = (s.get("clip") or "").strip().lower()
        if q not in ("ocean waves", "storm clouds", "campfire", "rain", "night sky"): continue  # nothing man-made or modern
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

ART = ["cinematic photorealistic film still", "dramatic classical oil painting", "richly detailed graphic novel art"]

def ai_images(scenes, theme, script, news):
    style = "editorial digital illustration, clearly drawn, not a photograph, no identifiable real people" if news else ART[theme % len(ART)]
    era = script.get("era", "")
    jobs = [(i, f"{style}. Period and setting: {era}. {p}. All clothing, vehicles, buildings and objects belong to that period. No text, no watermark")
            for i, s in enumerate(scenes) for p in (s.get("images") or [])[:2]]
    try:
        import images
        with images.app.run():
            results = list(images.Flux().make.map([p for _, p in jobs], return_exceptions=True))
        for n, ((i, _), data) in enumerate(zip(jobs, results)):
            if not isinstance(data, bytes): continue
            f = OUT/f"ai{n}.jpg"; f.write_bytes(data)
            s = scenes[i]; s.setdefault("shots", []).append(f.resolve().as_uri())
            s.setdefault("image", "data:image/jpeg;base64," + base64.b64encode(data).decode())
        print("AI images:", sum(len(s.get("shots", [])) for s in scenes), "of", len(jobs))
    except Exception as e: print("AI images failed:", e)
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

def write_script(topic):
    L, news = LANGS[CHANNEL], topic["type"] == "news"
    wiki = topic["wiki"]
    length = "28 to 36 scenes, about 650 words" if news else "45 to 55 scenes, about 1100 words"
    rules = f"""This is a RECENT REAL INCIDENT. Today is {today()}. Say "as of" the date early. State only confirmed facts; never guess causes or blame,
never invent dialogue or victims' thoughts, be respectful. If figures differ or may change, say so.
Order: what happened, timeline, response, what is still unknown.""" if news else """Scene 1 is a cold open on the most shocking or mysterious moment, no greeting. Scene 2 poses the question answered only near the end.
Then tell it in order. Every 5-6 scenes end on a mini cliffhanger."""
    s = gemini(f"""Write a YouTube documentary story about "{wiki}" using ONLY facts in the sources below.
Storytelling rules, all strictly truthful:
{rules}
- The first two sentences must make a viewer stay. Short, vivid spoken sentences.
- Halfway, one natural half sentence asking viewers to like. Last scene: ask one opinion question for the comments, then to subscribe.
No gore.
Return JSON: {{"era": "year, place, and the typical clothing, vehicles and architecture of that time, under 30 words",
"cast": "fixed visual description of the main people, under 40 words", "question": "the comment question",
"scenes": [{{"say": "{L['say']}", "caption": "{L['caption']}, with the same number of words in the same order as say",
"map": "only for 2 scenes where location matters, one of them scene 3: {{lat: number, lon: number, label: place name}} as a JSON object, else null",
"fx": "empty unless the story clearly calls for it, then one of: snow, rain, storm, embers, dust, fog, bubbles, stars, leaves, sparks",
"stat": "a full year or a number with its unit from this scene (like 1629 or 300 people), else empty",
"chapter": "short chapter title if a new part starts here, else empty",
"images": ["2 very different English prompts illustrating exactly what is said: vary wide view, action, object close-up, one person, crowd. Every prompt names the period clothing or objects. Show main people only when the sentence is about them, repeating their cast description. Candid action; no text, no gore"],
"clip": "for about every fourth scene, one of: ocean waves, storm clouds, campfire, rain, night sky; else empty",
"search": "2-4 English words naming a real person, place, object or event to find a historical picture of"}}]}}
{length} of narration.
WIKIPEDIA:
{topic['source'][:40000]}
NEWS HEADLINES:
{chr(10).join(topic['headlines'])}""")
    s["wiki"] = wiki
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
        print("VOICE: backup Edge voice used because:", e)
        for i, g in enumerate(groups):
            asyncio.run(edge(" ".join(s["say"] for s in g), OUT/f"e{i}.mp3"))
            sh("ffmpeg","-y","-i",str(OUT/f"e{i}.mp3"),"-af","highpass=f=70,equalizer=f=140:t=q:w=1:g=2,equalizer=f=3500:t=q:w=1:g=2,acompressor=threshold=-18dB:ratio=3:makeup=2",str(OUT/f"v{i}.wav"))

def make_audio(scenes):
    groups = chunks(scenes); narrate(groups)
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8")
    except Exception as e:
        print("::warning::Whisper unavailable, caption timing is estimated:", e); model = None
    t, parts, timed = 0.0, [], []
    for i, g in enumerate(groups):
        w = OUT/f"a{i}.wav"
        sh("ffmpeg","-y","-i",str(OUT/f"v{i}.wav"),"-af","apad=pad_dur=0.6","-ar","44100","-ac","2",str(w))
        d = duration(w)
        words = [x for s in g for x in s["say"].split()]
        heard = []
        if model:
            try: heard = captions.transcribe(w, CHANNEL, model)
            except Exception as e: print("transcribe failed:", e)
        times, ratio = captions.align(words, heard, d)
        print(f"caption alignment part {i}: {ratio:.0%} of words matched")
        k = 0
        for s in g:
            n = len(s["say"].split())
            s["_times"] = [t + x for x in times[k:k + n]]; k += n
            timed.append(s)
        t += d; parts.append(f"file '{w.name}'")
    for i, s in enumerate(timed):
        s["start"] = 0.0 if i == 0 else max(s["_times"][0] - 0.12, timed[i-1]["start"] + 0.5)
    for i, s in enumerate(timed):
        s["end"] = timed[i+1]["start"] if i + 1 < len(timed) else t
        s["phrases"] = captions.phrases(s["caption"], s.pop("_times"), s["end"])
    (OUT/"list.txt").write_text("\n".join(parts))
    sh("ffmpeg","-y","-f","concat","-safe","0","-i",str(OUT/"list.txt"),str(OUT/"voice.wav"))
    mix(scenes, t)
    return t

def slow_music():
    """Original slow pad + soft piano-like notes, generated here, so nobody else owns it."""
    rate, bar, shift = 22050, [6.0, 4.5, 4.5, 7.5, 3.0, 3.0][STYLE], [0.84, 1.0, 0.94, 0.75, 1.12, 1.06][STYLE]
    chords = [[(220,261.6,329.6),(174.6,220,261.6),(130.8,164.8,196),(196,246.9,293.7)],
                            [(146.8,174.6,220),(116.5,146.8,174.6),(174.6,220,261.6),(130.8,164.8,196)],
                            [(164.8,196,246.9),(130.8,164.8,196),(196,246.9,293.7),(146.8,185,220)]][[0, 2, 1, 1, 2, 0][STYLE]]
    pcm = array.array("h")
    for chord in chords:
        for n in range(int(bar * rate)):
            t = n / rate
            fade = min(t / 1.5, (bar - t) / 1.5, 1)
            v = sum(math.sin(math.tau * f * shift * t) for f in chord) * fade
            step = bar / 4; k = int(t / step); u = t - k * step
            v += 1.4 * math.sin(math.tau * chord[k % 3] * 2 * shift * u) * math.exp(-2.5 * u) * min(u * 80, 1) * min((bar - t) * 20, 1)
            pcm.append(int(v * 5000))
    with wave.open(str(OUT/"music.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    return OUT/"music.wav"

def mix(scenes, total):
    tracks = list(Path("music").glob("*.mp3"))
    if tracks: music = ["-stream_loop","-1","-i",str(random.choice(tracks))]
    else:
        music = ["-stream_loop","-1","-i",str(slow_music())]
    sh("ffmpeg","-y","-f","lavfi","-i","anoisesrc=d=0.7:c=pink:a=0.6","-af","highpass=f=300,lowpass=f=3000,afade=t=in:d=0.45,afade=t=out:st=0.45:d=0.25",str(OUT/"whoosh.wav"))
    n = len(scenes)
    fx = f"[2]asplit={n}" + "".join(f"[w{i}]" for i in range(n)) + ";"
    fx += "".join(f"[w{i}]adelay={max(int((s['start']-0.3)*1000),0)}:all=1[d{i}];" for i, s in enumerate(scenes))
    fx += "".join(f"[d{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0,volume=0.25[fx];[1]volume=0.07[m];[0][m][fx]amix=inputs=3:duration=first:normalize=0"
    sh("ffmpeg","-y","-i",str(OUT/"voice.wav"),*music,"-i",str(OUT/"whoosh.wav"),"-filter_complex",fx,"-t",str(total),str(OUT/"mix.wav"))

def render(script, total, theme):
    from playwright.sync_api import sync_playwright
    scenes = script["scenes"]
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(Path("template.html").resolve().as_uri())
        page.evaluate("a => window.load(a[0], a[1], a[2])", [[{k: v for k, v in s.items() if k not in ("frames", "shots")} for s in scenes], theme, script["badge"]])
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
        b.close()

def upload(s, picture, news):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": s["title"], "description": s["description"], "tags": s["tags"], "categoryId": "25" if news else "27",
                        "defaultLanguage": CHANNEL, "defaultAudioLanguage": CHANNEL},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    now = datetime.datetime.now(datetime.timezone.utc)
    when = now.replace(hour=PUBLISH_UTC[CHANNEL], minute=0, second=0, microsecond=0)
    if not news and datetime.timedelta(minutes=10) < when - now:     # news goes out immediately
        body["status"].update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
    yt = youtube()
    vid = yt.videos().insert(part="snippet,status", body=body,
        media_body=MediaFileUpload(str(OUT/"reel.mp4"), resumable=True)).execute()["id"]
    if not picture: print("::warning::No thumbnail was generated"); return vid
    for attempt in range(4):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(picture), mimetype="image/jpeg")).execute()
            print("thumbnail uploaded"); break
        except Exception as e:
            print(f"::warning::Thumbnail upload failed for {vid}: {e}")
            if "403" in str(e):
                print("::warning::Verify the channel's phone number at https://www.youtube.com/verify , then upload out/thumb.jpg by hand"); break
            time.sleep(20 * (attempt + 1))
    return vid

if __name__ == "__main__":
    hist = json.loads(HIST.read_text()) if HIST.exists() else []
    update_stats(hist)
    everything = [h for f in Path(".").glob("history_*.json") for h in json.loads(f.read_text())]
    topic = topics.pick(everything, hist, os.getenv("TOPIC", "").strip())
    news = topic["type"] == "news"
    print("TOPIC:", topic["type"], "-", topic["wiki"])
    script = write_script(topic)
    meta = seo.plan(topic, script, CHANNEL)
    script.update(title=meta["title"], tags=meta["tags"], description=meta["description"],
                  badge=f"AI illustrations • as of {today():%d %b %Y}" if news else "AI illustrations")
    (OUT/"seo.json").write_text(json.dumps({**meta, "topic": topic["wiki"], "type": topic["type"]}, ensure_ascii=False, indent=1))
    if PREVIEW: script["scenes"] = script["scenes"][:5]
    theme = len(hist) + (3 if CHANNEL == "hi" else 0)
    if os.getenv("UPLOAD", "true") != "true": theme = random.randrange(24)
    STYLE = theme % 6
    ai = ai_images(script["scenes"], theme, script, news)
    credits = [] if ai else add_pictures(script["scenes"])
    if not ai: script["badge"] = ""
    picture = thumb.make(meta, news, OUT)
    total = make_audio(script["scenes"])
    used = add_clips(script["scenes"]) if not news else (json.loads(USED.read_text()) if USED.exists() else [])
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
    blocks = [script["description"], script.get("question", "")]
    if len(marks) >= 3: blocks.append("\n".join(f"{int(t)//60}:{int(t)%60:02d} {c}" for t, c in marks))
    blocks.append("Source: https://en.wikipedia.org/wiki/" + script["wiki"].replace(" ", "_"))
    if ai: blocks.append("Illustrations are AI-generated.")
    if any("frames" in s for s in sc): blocks.append("Illustrative footage: Pixabay (pixabay.com)")
    if credits: blocks.append("Pictures (cropped):\n" + "\n".join(credits))
    blocks.append(meta["hashtags"])
    script["description"] = "\n\n".join(b for b in blocks if b).replace("<", "").replace(">", "")[:4900]
    render(script, total, theme)
    if os.getenv("UPLOAD", "true") == "true":
        hist.append({"title": script["title"], "wiki": script["wiki"], "id": upload(script, picture, news), "type": topic["type"], "date": str(today())})
        USED.write_text(json.dumps(used[-3000:]))
    HIST.write_text(json.dumps(hist, ensure_ascii=False, indent=1))
