"""Facebook (long video and Shorts) and Instagram (Shorts only). A channel without keys is simply skipped.

Keys, one set per channel (HI or EN): FB_PAGE_ID_HI, FB_PAGE_TOKEN_HI, IG_USER_ID_HI.
Facebook can schedule, so it gets everything during the daily run. Instagram cannot, so its Shorts are written
to social_queue/ and the small "instagram" workflow posts each one at its time:  python social.py
"""
import datetime, json, os, shutil, subprocess, sys, time
from pathlib import Path
import requests

VERSION = os.getenv("GRAPH_VERSION") or "v26.0"
GRAPH, VIDEO = f"https://graph.facebook.com/{VERSION}", f"https://graph-video.facebook.com/{VERSION}"
QUEUE = Path("social_queue")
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


def share(channel, long_path, title, description, shorts, times, long_time):
    """shorts = [{path, hook, title, caption}], times = when each Short goes out. Returns lines for the Telegram report.
    Nothing here can stop the run: YouTube is already done."""
    page, token, ig = keys(channel)
    lines = []

    def attempt(what, job):
        try: job(); lines.append(f"{what}: OK")
        except Exception as e: lines.append(f"{what}: FAILED {str(e)[:200]}")
        print(lines[-1])

    if page and token:
        attempt("Facebook video", lambda: facebook_video(page, token, long_path, title, description, long_time, Path(long_path).with_name("thumb.jpg")))
        for n, (m, at) in enumerate(zip(shorts, times), 1):
            attempt(f"Facebook Short {n}", lambda: facebook_reel(page, token, m["path"], m["title"], m["caption"], at, m.get("thumb")))
    if ig and token and shorts:
        QUEUE.mkdir(exist_ok=True)
        run = os.getenv("GITHUB_RUN_ID", "local")
        items = [{"due": at.isoformat(), "file": Path(m["path"]).name, "caption": m["caption"][:2200], "tries": 0} for m, at in zip(shorts, times)]
        (QUEUE / f"{channel}-{run}.json").write_text(json.dumps({"channel": channel, "run": run, "items": items}, ensure_ascii=False, indent=1))
        lines.append(f"Instagram: {len(items)} Shorts waiting for their times"); print(lines[-1])
    return lines


# ---------- the "instagram" workflow ----------
def pending():
    """[(file, data, item)] whose time has come."""
    now, out = datetime.datetime.now(UTC) + datetime.timedelta(minutes=10), []
    for f in sorted(QUEUE.glob("*.json")):
        data = json.loads(f.read_text())
        out += [(f, data, i) for i in data["items"] if not i.get("done") and datetime.datetime.fromisoformat(i["due"]) <= now]
    return out


def instagram_file(path):
    """The packing Instagram accepted in testing: no edit lists, 128k sound, closed groups, index first."""
    import imageio_ffmpeg
    out = str(path)[:-4] + "_instagram.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(path), "-c:v", "libx264", "-preset", "veryfast",
                    "-pix_fmt", "yuv420p", "-r", "24", "-g", "48", "-bf", "0", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart", "-use_editlist", "0", out], check=True)
    return out


def instagram_reel(user, token, path, caption):
    auth = {"Authorization": f"OAuth {token}"}
    box = check(requests.post(f"{GRAPH}/{user}/media", headers=auth, timeout=60, data={"media_type": "REELS", "upload_type": "resumable", "caption": caption}))
    with open(path, "rb") as f:
        check(requests.post(box["uri"], data=f, timeout=900, headers={**auth, "offset": "0", "file_size": str(os.path.getsize(path))}))
    for _ in range(60):
        r = check(requests.get(f"{GRAPH}/{box['id']}", headers=auth, timeout=60, params={"fields": "status_code,status"}))
        if r["status_code"] == "FINISHED": break
        if r["status_code"] == "ERROR": raise RuntimeError(f"Instagram could not process the video: {r.get('status')}")
        time.sleep(10)
    else: raise RuntimeError("Instagram processing timed out")
    check(requests.post(f"{GRAPH}/{user}/media_publish", headers=auth, timeout=60, data={"creation_id": box["id"]}))


def fetch(run):
    folder = Path("dl") / run
    if not folder.exists():
        subprocess.run(["gh", "run", "download", run, "-n", "reel", "-D", str(folder)], check=True)
    return folder


def post_due():
    import tg
    failed, posted = [], set()
    for f, data, item in pending():
        if data["channel"] in posted: continue                 # never two at once on one account
        _, token, ig = keys(data["channel"])
        if not (token and ig): continue
        try:
            path = next(fetch(data["run"]).rglob(item["file"]))
            instagram_reel(ig, token, instagram_file(path), item["caption"])
            item["done"] = "posted"; posted.add(data["channel"]); print("posted", item["file"], "from run", data["run"])
            news = (f"✅ Instagram ({data['channel']}): posted\n\n{item['caption']}")
        except Exception as e:
            item["tries"] += 1; failed.append(str(e)[:250]); print("FAILED:", failed[-1])
            if item["tries"] >= 3: item["done"] = "gave up"
            news = (f"❌ Instagram ({data['channel']}): FAILED, {'giving up after 3 tries' if item.get('done') else 'will try again'}\n{failed[-1]}\n\n{item['caption']}")
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        tg.send(news)                                          # after saving: a slow Telegram can never cause a second post
    for f in QUEUE.glob("*.json"):
        if all(i.get("done") for i in json.loads(f.read_text())["items"]): f.unlink()
    if failed: sys.exit("Instagram failed: " + "; ".join(failed))


if __name__ == "__main__":
    post_due()
