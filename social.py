"""Facebook (long video, Shorts and a picture post) and Instagram (Shorts only). A channel without keys is simply skipped.

Keys, one set per channel (HI or EN): FB_PAGE_ID_HI, FB_PAGE_TOKEN_HI, IG_USER_ID_HI.
Facebook can schedule, so it gets everything during the daily run. Instagram cannot, so its Shorts are written
to social_queue/ and the small "instagram" workflow posts each one at its time:  python social.py
"""
import datetime, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import requests

VERSION = os.getenv("GRAPH_VERSION") or "v26.0"
GRAPH, VIDEO = f"https://graph.facebook.com/{VERSION}", f"https://graph-video.facebook.com/{VERSION}"
QUEUE = Path("social_queue")
POSTS = QUEUE / "posts"                  # one small file per video: the number of every post, to look up its views later
UTC = datetime.timezone.utc


def keys(channel):
    return [os.getenv(f"{n}_{channel.upper()}", "").strip() for n in ("FB_PAGE_ID", "FB_PAGE_TOKEN", "IG_USER_ID")]


def check(r):
    if not r.ok: raise RuntimeError(f"{r.status_code}: {r.text[:300]}")     # never print request URLs or tokens
    return r.json()


def when(at):
    """Facebook only schedules things at least 10 minutes ahead."""
    if at - datetime.datetime.now(UTC) > datetime.timedelta(minutes=15): return int(at.timestamp())
    return None


def cover(token, video_id, thumb):
    """Sets the picture on a Facebook video. The video is already up, so a refusal is only printed."""
    if not thumb or not Path(thumb).exists(): return
    try:
        with open(thumb, "rb") as f:
            check(requests.post(f"{GRAPH}/{video_id}/thumbnails", data={"access_token": token, "is_preferred": "true"},
                                files={"source": ("thumb.jpg", f, "image/jpeg")}, timeout=120))
    except Exception as e: print("Facebook thumbnail not set:", str(e)[:200])


def ai_label(token, number, what):
    """The AI label on posts whose upload has no place for it. Sent after posting, so a refusal can never stop or change the post."""
    for attempt in range(2):
        try:
            r = requests.post(f"https://graph.facebook.com/{('v27.0', VERSION)[attempt]}/{number}", data={"is_ai_generated": "true", "access_token": token}, timeout=60)
            if r.ok: print(f"AI label on the {what}: OK"); return True
            last = r.text[:200]
        except Exception as e: last = type(e).__name__
        if attempt == 0: time.sleep(20)
    print(f"AI label on the {what}: not accepted, the post stays as it is:", last); return False


def facebook_video(page, token, path, title, description, at, thumb=None):
    """The long video, sent in pieces to the Page's videos."""
    url = f"{VIDEO}/{page}/videos"
    s = check(requests.post(url, data={"access_token": token, "upload_phase": "start", "file_size": Path(path).stat().st_size}, timeout=60))
    with open(path, "rb") as f:
        start, end = int(s["start_offset"]), int(s["end_offset"])
        while start < end:
            f.seek(start); chunk = f.read(end - start)
            for attempt in range(4):
                try:
                    r = check(requests.post(url, data={"access_token": token, "upload_phase": "transfer", "upload_session_id": s["upload_session_id"],
                                                       "start_offset": start}, files={"video_file_chunk": ("part.mp4", chunk)}, timeout=600))
                    break
                except Exception:
                    if attempt == 3: raise
                    time.sleep(20)
            start, end = int(r["start_offset"]), int(r["end_offset"])
    data = {"access_token": token, "upload_phase": "finish", "upload_session_id": s["upload_session_id"], "title": title[:250], "description": description[:4900]}
    if when(at): data.update(published="false", scheduled_publish_time=when(at))
    check(requests.post(url, data=data, timeout=300))
    cover(token, s["video_id"], thumb)
    ai_label(token, s["video_id"], "long video")
    return s["video_id"]


def facebook_reel(page, token, path, title, description, at, thumb=None):
    s = check(requests.post(f"{GRAPH}/{page}/video_reels", data={"upload_phase": "start", "access_token": token}, timeout=60))
    with open(path, "rb") as f:
        check(requests.post(s["upload_url"], data=f, timeout=900, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(Path(path).stat().st_size)}))
    state = {"video_state": "SCHEDULED", "scheduled_publish_time": when(at)} if when(at) else {"video_state": "PUBLISHED"}
    check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=60, data={
        "upload_phase": "finish", "video_id": s["video_id"], "title": title[:250], "description": description,
        "is_ai_generated": "true", "access_token": token, **state}))
    cover(token, s["video_id"], thumb)
    return s["video_id"]


def remember(channel, run, change):
    """Saves post numbers for learning later. A problem here is only printed."""
    try:
        POSTS.mkdir(parents=True, exist_ok=True)
        f = POSTS / f"{channel}-{run}.json"
        data = json.loads(f.read_text()) if f.exists() else {"channel": channel, "run": run, "shorts": []}
        change(data)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    except Exception as e: print("post number not saved:", str(e)[:150])


def facebook_link(token, video_id):
    """The address of a video on Facebook. It opens for everyone once the video is public."""
    try:
        path = check(requests.get(f"{GRAPH}/{video_id}", params={"fields": "permalink_url"}, headers={"Authorization": f"OAuth {token}"}, timeout=60)).get("permalink_url") or ""
        if path.startswith("/"): return "https://www.facebook.com" + path
        if path.startswith("https://"): return path
    except Exception as e: print("Facebook address not read:", str(e)[:150])
    return f"https://www.facebook.com/watch/?v={video_id}"


def with_title(title, description):
    """Facebook does not show a video's title in the post, so the text starts with it."""
    title, description = str(title or "").strip(), str(description or "").strip()
    return description if not title or description.lower().startswith(title.lower()) else f"{title}\n{description}"


FACEBOOK_MAX = 400          # Facebook advises 10 to 400 letters under a video

def facebook_text(title, description, question="", note=""):
    """The long video's text for Facebook: title, a legend note if there is one, as many whole sentences as fit, the question and the
    hashtags. No chapters. YouTube keeps the long text. If anything goes wrong, the long text is used as before."""
    try:
        title, question, note = (" ".join(str(x or "").split()) for x in (title, question, note))
        parts = [p.strip() for p in str(description or "").split("\n\n") if p.strip()]
        tags = next((p.split() for p in reversed(parts) if p.startswith("#")), [])
        body = [p for p in parts if not p.startswith("#") and not re.match(r"\d+:\d\d", p) and " ".join(p.split()) not in (note, question, title)]
        said = [x.strip() for x in re.split(r"(?<=[.!?।])\s+", " ".join(" ".join(body).split())) if x.strip()]
        if not question: question = next((x for x in said if x.endswith("?")), "")
        said = [x for x in said if x != question]
        build = lambda n: "\n\n".join(x for x in (title, note, " ".join(said[:n]), question, " ".join(tags)) if x)
        while tags and len(build(0)) > FACEBOOK_MAX: tags.pop()
        if len(build(0)) > FACEBOOK_MAX: question = ""
        n = 0
        while n < len(said) and len(build(n + 1)) <= FACEBOOK_MAX: n += 1
        text = build(n)
        return text if len(text) >= 10 else with_title(title, description)
    except Exception as e: print("short Facebook text not made:", repr(e)[:150]); return with_title(title, description)

def facebook_reel_text(m, full):
    """A reel's text with the link to the full video. Only when it is over 400 letters: first the short hook line goes, then the topic line, then hashtags."""
    try:
        parts = m["caption"].split("\n\n"); text = lambda: "\n\n".join(parts) + full
        for gone in (lambda p: p == m.get("hook"), lambda p: re.match(r"History (?:documentary|legend): ", p)):
            if len(text()) > FACEBOOK_MAX: parts = [p for p in parts if not gone(p)]
        while len(text()) > FACEBOOK_MAX and parts[-1].startswith("#") and " " in parts[-1]: parts[-1] = parts[-1].rsplit(" ", 1)[0]
        return text()
    except Exception as e: print("reel text not shortened:", repr(e)[:150]); return m["caption"] + full


def share(channel, long_path, title, description, shorts, times, long_time, youtube_id, question="", note=""):
    """shorts = [{path, hook, title, caption, id}], times = when each Short goes out. Each Facebook Short's text ends with a link to
    the full video on Facebook, or on YouTube if Facebook did not take it (links cannot be opened on Instagram).
    Returns (lines for the Telegram report, that link). Nothing here can stop the run: YouTube is already done."""
    page, token, ig = keys(channel)
    lines = []
    link, run = f"https://youtu.be/{youtube_id}", os.getenv("GITHUB_RUN_ID", "local")
    posts = {"date": datetime.datetime.now(UTC).date().isoformat(), "title": title, "youtube": youtube_id,
             "shorts": [{"youtube": m.get("id"), "title": m["title"], "hook": m["hook"]} for m in shorts]}

    def attempt(what, job):
        number = None
        try: number = job(); lines.append(f"{what}: OK")
        except Exception as e: lines.append(f"{what}: FAILED {str(e)[:200]}")
        print(lines[-1])
        return number

    if page and token:
        posts["facebook"] = attempt("Facebook video", lambda: facebook_video(page, token, long_path, title, facebook_text(title, description, question, note), long_time, Path(long_path).with_name("thumb.jpg")))
        if posts["facebook"]: link = facebook_link(token, posts["facebook"])
        full = f"\n\n{WORDS[channel][0]}\n{link}"
        for n, (m, at) in enumerate(zip(shorts, times), 1):
            posts["shorts"][n - 1]["facebook"] = attempt(f"Facebook Short {n}", lambda: facebook_reel(page, token, m["path"], m["title"], facebook_reel_text(m, full), at, m.get("thumb")))
    if ig and token and shorts:
        QUEUE.mkdir(exist_ok=True)
        items = [{"due": at.isoformat(), "file": Path(m["path"]).name, "caption": m["caption"][:2100] + "\n\n" + WHERE[channel], "tries": 0} for m, at in zip(shorts, times)]
        (QUEUE / f"{channel}-{run}.json").write_text(json.dumps({"channel": channel, "run": run, "items": items}, ensure_ascii=False, indent=1))
        lines.append(f"Instagram: {len(items)} Shorts waiting for their times"); print(lines[-1])
    remember(channel, run, lambda d: d.update(posts))
    return lines, link


# ---------- the picture post (Facebook only) ----------
PICTURES_LATER = 4                       # hours after the long video
WHERE = {"hi": "Poori kahani hamare YouTube channel aur Facebook page par hai.", "en": "The full story is on our YouTube channel and Facebook page."}   # links cannot be opened on Instagram
WORDS = {"hi": ("Poori video yahan dekhein:", "Tasveerein AI se banayi gayi hain."),
         "en": ("Watch the full video:", "Pictures are AI illustrations.")}


def picture_files(scenes):
    """{scene number: its first generated picture}. Pictures from other websites are never posted."""
    from urllib.parse import unquote, urlparse
    found = {}
    for i, s in enumerate(scenes):
        for uri in (s.get("shots") or [])[:1]:
            path = Path(unquote(urlparse(uri).path))
            if uri.startswith("file:") and path.exists(): found[i] = path
    return found


def four(found, wanted):
    """The wanted scenes, in story order. Missing ones are filled with scenes spread over the whole story."""
    have = sorted(found)
    order = [i for i in wanted if i in found] + [have[int((len(have) - 1) * x)] for x in (0.03, 0.35, 0.62, 0.85)] + have
    return [found[i] for i in sorted(list(dict.fromkeys(order))[:4])]


def strongest_first(gemini, files):
    """Facebook shows the first picture big and the other three small, so the strongest one goes first. The rest stay in story order."""
    import io
    from PIL import Image
    try:
        small = []
        for p in files:
            t = Image.open(p).convert("RGB"); t.thumbnail((640, 640)); b = io.BytesIO(); t.save(b, "JPEG", quality=80); small.append(b.getvalue())
        a = gemini(f"""These {len(files)} pictures go into one Facebook post. The first one is shown big, the others small.
Which one would make most people stop scrolling? Prefer one clear subject, strong mood or mystery, good light that is easy to see on a small phone, and no mistakes such as strange hands or faces.
Return JSON: {{"best": number from 1 to {len(files)}}}""", small)
        n = int((a[0] if isinstance(a, list) else a)["best"]) - 1
        if not 0 <= n < len(files): raise ValueError("no such picture")
        print("Facebook pictures: number", n + 1, "goes first")
        return [files[n]] + files[:n] + files[n + 1:]
    except Exception as e: print("Facebook pictures: in story order, because", str(e)[:150]); return files


def picture_text(channel, gemini, script, found):
    """(story text, wanted scenes). If Gemini cannot help, the start of the video description is used."""
    plain = []
    for part in script["description"].split("\n\n"):         # leave out the chapters, the hashtags and the comment question
        if part.strip() and not part.startswith("#") and part[:4] != "0:00" and part.strip() != script.get("question", "").strip(): plain.append(part.strip())
    try:
        story = "\n".join(f"{i}. {s.get('say', '')}" + (f" [PICTURE: {str((s.get('images') or [''])[0])[:160]}]" if i in found else "") for i, s in enumerate(script["scenes"]))
        a = gemini(f"""Write a Facebook post for a picture post about this documentary, "{script['title']}". Four pictures from it are shown under your text.
Language: {"simple Roman Urdu/Hindi (Latin letters), like people write on Facebook" if channel == "hi" else "simple, natural English"}.
4 to 6 short lines, each line one or two sentences, 60 to 110 words in total, an empty line between lines. The first line must make people stop scrolling.
Use only facts from the script. Do not tell how it ended or what the answer is: make people want the full video. Respectful to victims, nothing gory.
No title, no link, no hashtags, no emojis at the start of lines, no question to the reader (these are added later).
Also choose 4 scenes whose PICTURE looks strongest and clearly different from each other, spread over the story and in story order. No dead bodies, no blood.
SCRIPT, scene by scene:
{story}
Return JSON: {{"text": "the post", "scenes": [4 scene numbers]}}""")
        if isinstance(a, list): a = a[0]
        text = str(a.get("text") or "").strip()
        wanted = [int(x) for x in a.get("scenes") or [] if str(x).strip().isdigit()][:4]
        if 100 <= len(text) <= 1500 and "http" not in text: return text, wanted
        print("Facebook pictures: the written text was not usable, using the description")
    except Exception as e: print("Facebook pictures: text from the description, because", str(e)[:150])
    return "\n\n".join(plain[:3])[:1500], []


def facebook_album(page, token, files, message, at):
    """One post with several pictures. They are sent hidden first, then joined into one post that Facebook publishes at its time."""
    for attempt in range(2):
        later = when(at)
        hidden = {"access_token": token, "published": "false", **({"temporary": "true"} if later and attempt == 0 else {})}
        try:
            ids = []
            for p in files:
                with open(p, "rb") as f:
                    ids.append(check(requests.post(f"{GRAPH}/{page}/photos", data=hidden, files={"source": (Path(p).name, f, "image/jpeg")}, timeout=180))["id"])
            data = {"access_token": token, "message": message, **{f"attached_media[{n}]": json.dumps({"media_fbid": i}) for n, i in enumerate(ids)}}
            if later: data.update(published="false", scheduled_publish_time=later, unpublished_content_type="SCHEDULED")
            number = check(requests.post(f"{GRAPH}/{page}/feed", data=data, timeout=120))["id"]
            ai_label(token, number, "picture post")
            return number
        except RuntimeError as e:                # Facebook said no, so nothing was posted: one more try the other way
            if attempt or not later: raise
            print("Facebook pictures, first way refused:", str(e)[:200])


def share_pictures(channel, gemini, script, link, at, note=""):
    """A post with 4 pictures of the video and a short text. Returns lines for the Telegram report and never stops the run."""
    page, token, _ = keys(channel)
    if not (page and token): return []
    try:
        found = picture_files(script["scenes"])
        if len(found) < 4: raise RuntimeError("fewer than 4 generated pictures")
        text, wanted = picture_text(channel, gemini, script, found)
        full, ai = WORDS[channel]
        message = "\n\n".join(x for x in (script["title"], text, note, script.get("question", ""), " ".join(script.get("hashtags", [])[:4]), ai, f"{full}\n{link}") if x)
        number = facebook_album(page, token, strongest_first(gemini, four(found, wanted)), message, at)
        remember(channel, os.getenv("GITHUB_RUN_ID", "local"), lambda d: d.update(facebook_pictures=str(number).split("_")[-1]))
        line = "Facebook pictures: OK"
    except Exception as e: line = f"Facebook pictures: FAILED {str(e)[:200]}"
    print(line)
    return [line]


# ---------- the "instagram" workflow ----------
def pending():
    """[(file, data, item)] whose time has come."""
    now, out = datetime.datetime.now(UTC) + datetime.timedelta(minutes=10), []
    for f in sorted(QUEUE.glob("*.json")):
        data = json.loads(f.read_text())
        out += [(f, data, i) for i in data["items"] if not i.get("done") and datetime.datetime.fromisoformat(i["due"]) <= now]
    return out


def instagram_file(path, width):
    """The packing Instagram accepted in testing: no edit lists, 128k sound, closed groups, index first."""
    import imageio_ffmpeg
    out = f"{str(path)[:-4]}_instagram{width}.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(path), "-vf", f"scale={width}:-2", "-c:v", "libx264", "-preset", "veryfast",
                    "-pix_fmt", "yuv420p", "-r", "24", "-g", "48", "-bf", "0", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart", "-use_editlist", "0", out], check=True)
    return out


def instagram_upload(user, auth, path, caption, kind="REELS"):
    """Sends one copy. Returns its id once Instagram has it ready. Nothing is posted here, so trying again is safe."""
    ask = lambda label: requests.post(f"{GRAPH}/{user}/media", headers=auth, timeout=60, data={"media_type": kind, "upload_type": "resumable", **({"caption": caption} if caption else {}), **label})
    first = ask({"is_ai_generated": "true"})                  # Instagram shows its AI label on the post
    if not first.ok and "is_ai_generated" in first.text:
        print(f"instagram: AI label not accepted for {kind}, sent without it:", first.text[:150], flush=True); first = ask({})
    box = check(first)
    with open(path, "rb") as f:
        sent = requests.post(box["uri"], data=f, timeout=900, headers={**auth, "offset": "0", "file_size": str(os.path.getsize(path))})
    # Instagram answers "ProcessingFailedError" when it needs more than about 30 seconds, yet sometimes finishes just after.
    end = time.time() + (600 if sent.ok else 45)
    while True:
        r = check(requests.get(f"{GRAPH}/{box['id']}", headers=auth, timeout=60, params={"fields": "status_code,status"}))
        if r["status_code"] == "FINISHED": return box["id"]
        if (r["status_code"] == "ERROR" and sent.ok) or time.time() > end:
            raise RuntimeError(f"{sent.status_code} {'' if sent.ok else sent.text[:150]} {r.get('status')}")
        time.sleep(5)


def instagram_publish(user, auth, box):
    """The only step that posts. Sent once: after an unclear answer it asks whether the post went out, so it cannot post twice.
    Returns the number of the post, or None when only the question confirmed it."""
    try: return check(requests.post(f"{GRAPH}/{user}/media_publish", headers=auth, timeout=120, data={"creation_id": box})).get("id")
    except Exception as e:
        time.sleep(15)
        r = requests.get(f"{GRAPH}/{box}", headers=auth, timeout=60, params={"fields": "status_code"})
        if not (r.ok and r.json().get("status_code") == "PUBLISHED"): raise RuntimeError(f"Instagram did not post it: {str(e)[:200]}")


INSTAGRAM_WIDTHS = (1080, 1080, 720, 720, 540, 540, 540)     # best picture first; in testing 540 was accepted every time


def instagram_reel(user, token, path, caption):
    auth, copies, problem = {"Authorization": f"OAuth {token}"}, {}, None
    for width in INSTAGRAM_WIDTHS:
        try:
            copies[width] = copies.get(width) or instagram_file(path, width)
            box = instagram_upload(user, auth, copies[width], caption)
        except Exception as e:
            problem = str(e)[:200]; print(f"instagram: copy {width} wide not accepted, trying again:", problem, flush=True); continue
        print(f"instagram: accepted the copy {width} wide", flush=True)
        return instagram_publish(user, auth, box)
    raise RuntimeError(f"Instagram refused every copy: {problem}")


# ---------- Stories: every Short is also a Story for 24 hours, on Facebook and on Instagram ----------
def facebook_story(page, token, path):
    """A Page Story. Facebook cannot schedule these, so this runs at the Short's time. The last step is sent once, so nothing is posted twice."""
    s = check(requests.post(f"{GRAPH}/{page}/video_stories", data={"upload_phase": "start", "access_token": token}, timeout=60))
    with open(path, "rb") as f:
        check(requests.post(s["upload_url"], data=f, timeout=900, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(Path(path).stat().st_size)}))
    r = check(requests.post(f"{GRAPH}/{page}/video_stories", data={"upload_phase": "finish", "video_id": s["video_id"], "access_token": token}, timeout=120))
    if r.get("success") is False: raise RuntimeError(f"not accepted: {str(r)[:150]}")


def instagram_story(user, token, path):
    auth, problem = {"Authorization": f"OAuth {token}"}, None
    for width in (1080, 720, 540):
        try: box = instagram_upload(user, auth, instagram_file(path, width), "", "STORIES")
        except Exception as e: problem = str(e)[:200]; print(f"instagram story: copy {width} wide not accepted:", problem, flush=True); continue
        return instagram_publish(user, auth, box)
    raise RuntimeError(f"Instagram refused every copy: {problem}")


def stories(channel, path):
    """Returns one line for each place. A Story that fails is only reported: it never stops or repeats a post."""
    page, token, ig = keys(channel)
    lines = []
    for name, wanted, job in (("Facebook", page, lambda: facebook_story(page, token, path)), ("Instagram", ig, lambda: instagram_story(ig, token, path))):
        if not (wanted and token): continue
        try: job(); lines.append(f"✅ {name} Story: posted")
        except Exception as e: lines.append(f"❌ {name} Story: FAILED {str(e)[:200]}")
        print(lines[-1], flush=True)
    return lines


def fetch(run):
    folder = Path("dl") / run
    if not folder.exists():
        subprocess.run(["gh", "run", "download", run, "-n", "reel", "-D", str(folder)], check=True)
    return folder


def post_due():
    import tg
    failed, posted, told = [], set(), []
    for f, data, item in pending():
        if data["channel"] in posted: continue                 # never two at once on one account
        _, token, ig = keys(data["channel"])
        if not (token and ig): continue
        try:
            path = next(fetch(data["run"]).rglob(item["file"]))
            number = instagram_reel(ig, token, path, item["caption"])
            item["done"] = "posted"; posted.add(data["channel"]); print("posted", item["file"], "from run", data["run"])
            news = (f"✅ Instagram ({data['channel']}): posted\n\n{item['caption']}")
        except Exception as e:
            item["tries"] += 1; failed.append(str(e)[:250]); print("FAILED:", failed[-1])
            if item["tries"] >= 3: item["done"] = "gave up"
            news = (f"❌ Instagram ({data['channel']}): FAILED, {'giving up after 3 tries' if item.get('done') else 'will try again'}\n{failed[-1]}\n\n{item['caption']}")
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        if item.get("done") == "posted":
            def add(d, n=data["items"].index(item)):
                while len(d["shorts"]) <= n: d["shorts"].append({})
                d["shorts"][n]["instagram"] = number
            remember(data["channel"], data["run"], add)
        tg.send(news)                                          # after saving: a slow Telegram can never cause a second post
        if item.get("done") == "posted": told.append((data["channel"], path))
    for channel, path in told:                                 # last, so that a Story can never hold up a post
        lines = stories(channel, path)
        if lines: tg.send(f"Stories ({channel})\n" + "\n".join(lines))
    for f in QUEUE.glob("*.json"):
        if all(i.get("done") for i in json.loads(f.read_text())["items"]): f.unlink()
    if failed: sys.exit("Instagram failed: " + "; ".join(failed))


if __name__ == "__main__":
    post_due()
