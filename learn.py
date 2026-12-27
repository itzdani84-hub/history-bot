"""Learns from earlier videos: how long people watch, where they leave, and which thumbnails get clicks.
Needs the wider YouTube permission (see SETUP_NEW.md). Without it everything here is skipped."""
import csv, datetime, io
import requests

MIN_VIEWS = 50          # less than this is noise, not a lesson
REASONS_A_RUN = 3       # how many videos are studied in one run (each one is a Gemini request)
SHORT_DAYS = 3          # a Short needs this long to collect views before it is compared with others


def retention(analytics, hist):
    """Fills in the watch time of each video. Returns {video id: [[part of the video 0..1, share still watching], ...]}."""
    curves = {}
    today = datetime.date.today().isoformat()
    for h in [h for h in hist if h.get("id")][-15:]:
        try:
            base = dict(ids="channel==MINE", startDate="2020-01-01", endDate=today, filters=f"video=={h['id']}")
            r = analytics.reports().query(metrics="views,averageViewPercentage", **base).execute().get("rows")
            if not r or r[0][0] < MIN_VIEWS: continue
            h["watched_pct"] = round(r[0][1], 1)
            curve = analytics.reports().query(metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", **base).execute().get("rows") or []
            if len(curve) > 10 and h.get("length"):
                curves[h["id"]] = curve; h["curve_views"] = r[0][0]
                at30 = min(curve, key=lambda x: abs(x[0] * h["length"] - 30))
                h["left_at_30s"] = round(at30[1] * 100)
                after = [(a[1] - b[1], b[0]) for a, b in zip(curve, curve[1:]) if b[0] * h["length"] > 30 and b[0] < 0.95]
                if after and h.get("marks"):
                    t = max(after)[1] * h["length"]
                    h["drop_line"] = next((text for start, text in reversed(h["marks"]) if start <= t), "")
        except Exception as e:
            print("watch-time learning skipped:", str(e)[:160]); return curves
    for x in [x for h in hist[-15:] for x in h.get("shorts", []) if x.get("views", 0) >= MIN_VIEWS]:
        try:
            r = analytics.reports().query(metrics="views,averageViewPercentage", ids="channel==MINE", startDate="2020-01-01", endDate=today,
                                          filters=f"video=={x['id']}").execute().get("rows")
            if r and r[0][0] >= MIN_VIEWS: x["watched_pct"] = round(r[0][1], 1)
        except Exception as e:
            print("Shorts watch-time skipped:", str(e)[:160]); break
    return curves


def script_with_viewers(h, curve):
    """The script of a video, one line per spoken part: when it starts, how many still watch, and what it lost.
    Every video slowly loses viewers, so a part is marked only when it did clearly better or worse than the other parts."""
    end, marks = h["length"], h["marks"]
    def at(t):                                                   # YouTube gives about 100 points a video: read between them
        x = min(max(t / end, curve[0][0]), curve[-1][0])
        k = next(k for k, p in enumerate(curve) if p[0] >= x)
        if k == 0: return curve[0][1]
        (x0, y0), (x1, y1) = curve[k - 1], curve[k]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    parts = []
    for start, text in marks:                                    # the loss in the same 24 seconds around every line, so long lines are not blamed for being long
        a, b = at(start - 6), at(start + 18)
        parts.append([start, text, at(start), (a - b) / a if a > 0 else 0.0])
    middle = [i for i, p in enumerate(parts) if 36 < p[0] < end * 0.95 - 18]         # the opening and the goodbye always lose people
    usual = sorted(parts[i][3] for i in middle)[len(middle) // 2] if middle else 0
    def pick(order, clear):
        got = []
        for i in order:
            if len(got) < 3 and clear(parts[i][3]) and all(abs(parts[i][0] - parts[j][0]) > 30 for j in got): got.append(i)
        return got
    lost = pick(sorted(middle, key=lambda i: -parts[i][3]), lambda x: x > max(usual * 1.5, 0.02))
    kept = pick(sorted(middle, key=lambda i: parts[i][3]), lambda x: x < usual * 0.6)
    if not lost: return ""                                       # nothing stands out, so there is nothing to explain
    out = []
    for i, (start, text, a, _) in enumerate(parts):
        tag = " <<< MANY LEFT HERE" if i in lost else " <<< PEOPLE STAYED AROUND HERE" if i in kept else ""
        out.append(f"[{int(start) // 60}:{int(start) % 60:02d}, {a * 100:.0f}% watching] {text}{tag}")
    return "\n".join(out)


def reasons(gemini, hist, curves):
    """Compares where people stayed with where they left, and writes down the likely reason. Studied again when the views have doubled."""
    todo = [h for h in hist if h.get("id") in curves and h.get("marks") and h.get("curve_views", 0) >= 2 * h.get("why", {}).get("views", 0)]
    for h in todo[-REASONS_A_RUN:]:
        try:
            script = script_with_viewers(h, curves[h["id"]])
            if not script: continue
            a = gemini(f"""You study why people keep watching or stop watching a YouTube documentary. Below is the script of one video, "{h['title']}".
Each line shows its time, how many viewers were still watching, and its words (in older videos the words are cut short).
Compare the parts marked MANY LEFT HERE with the parts marked PEOPLE STAYED AROUND HERE. Read what came just before each one too.
YouTube does not tell us why anyone left, so give only the most likely reason that the script itself supports, for example: a question was already answered, a list of
numbers or names, a repeated fact, a side story, or no open question left. Do not guess about the pictures, the voice or the music. If nothing in the script explains it, use an empty text.
Write simple English and describe the KIND of moment, so that it helps with a completely different story.
SCRIPT:
{script}
Return JSON: {{"stayed": "why people probably stayed, one sentence", "left": "why people probably left, one sentence", "next_time": "one thing to do in the next script, one sentence"}}""")
            if isinstance(a, list): a = a[0]
            h["why"] = {"views": h["curve_views"], **{k: str(a.get(k) or "").strip()[:300] for k in ("stayed", "left", "next_time")}}
            print("LEARNED from", h["title"], h["why"])
        except Exception as e:
            print("reason learning skipped:", str(e)[:160]); return


def clicks(reporting, creds_token, hist):
    """Thumbnail impressions and click rate come from YouTube's daily reach report. The first report arrives about 2 days after the job is made."""
    try:
        jobs = reporting.jobs().list().execute().get("jobs", [])
        job = next((j for j in jobs if j["reportTypeId"] == "channel_reach_basic_a1"), None)
        if not job:
            reporting.jobs().create(body={"reportTypeId": "channel_reach_basic_a1", "name": "reel-bot reach"}).execute()
            print("click reports switched on; data arrives in about 2 days"); return
        reports = reporting.jobs().reports().list(jobId=job["id"]).execute().get("reports", [])
        newest = {}                                                   # one report per day, newest version
        for r in sorted(reports, key=lambda r: r["createTime"]): newest[r["startTime"]] = r
        seen, got = {}, 0
        for _, r in sorted(newest.items())[-45:]:
            d = requests.get(r["downloadUrl"], headers={"Authorization": "Bearer " + creds_token()}, timeout=60); d.raise_for_status()
            for row in csv.DictReader(io.StringIO(d.text)):
                n = float(row.get("video_thumbnail_impressions") or 0)
                v = seen.setdefault(row["video_id"], [0, 0])
                v[0] += n; v[1] += n * float(row.get("video_thumbnail_impressions_ctr") or 0)
        for h in hist:
            v = seen.get(h.get("id"))
            if v and v[0] >= 200: h["ctr"] = round(v[1] / v[0], 4); got += 1
        print("click rate known for", got, "videos")
    except Exception as e:
        print("click learning skipped:", str(e)[:160])


def split(items):
    """The best (up to 3) and the worst (up to 2) of a list sorted best first. Nothing is ever in both."""
    k = min(3, len(items) // 2)
    return items[:k], items[k:][-2:]


def shorts_notes(hist):
    """Which Shorts did well. Views work with the normal permission; watch time is added when it is known."""
    old = (datetime.date.today() - datetime.timedelta(days=SHORT_DAYS)).isoformat()
    done = sorted([x for h in hist[-30:] if h.get("date", "9") <= old for x in h.get("shorts", []) if "views" in x], key=lambda x: -x["views"])
    if len(done) < 4 or done[0]["views"] < MIN_VIEWS: return []
    show = lambda x: f"{x['title']} [{x.get('hook', '')}] ({x['views']} views" + (f", {x['watched_pct']:.0f}% watched)" if x.get("watched_pct") else ")")
    best, worst = split(done)
    return ["Our Shorts with the most views, title [words on top]: " + "; ".join(map(show, best)) + ". Choose moments, hooks and titles for the new Shorts that work the same way, without copying them.",
            "Our Shorts with the fewest views: " + "; ".join(map(show, worst)) + ". Avoid that kind."]


def notes(hist):
    """A short lesson for the writer. Empty until there is enough data."""
    out = []
    watched = sorted([h for h in hist if h.get("watched_pct")], key=lambda h: -h["watched_pct"])
    if len(watched) >= 3:
        best, worst = split(watched)
        out.append("Viewers watched most of: " + "; ".join(h["title"] for h in best))
        out.append("Viewers left early on: " + "; ".join(h["title"] for h in worst))
    for h in [h for h in hist if h.get("why") or h.get("drop_line")][-3:]:
        why = h.get("why", {})
        if any(why.get(k) for k in ("stayed", "left", "next_time")):
            out.append(f"From our video \"{h['title']}\" (likely reasons, not certain):" + "".join(f" {label}: {why[k]}" for k, label in
                       (("stayed", "Viewers stayed"), ("left", "Viewers left"), ("next_time", "Next time")) if why.get(k)))
        elif h.get("drop_line"):
            out.append(f"Many viewers of \"{h['title']}\" left around this line: \"{h['drop_line'][:200]}\".")
    low = [h["left_at_30s"] for h in hist[-10:] if h.get("left_at_30s")]
    if low: out.append(f"Only about {round(sum(low) / len(low))}% are still watching after 30 seconds, so make the opening stronger.")
    ctr = sorted([h for h in hist if h.get("ctr")], key=lambda h: -h["ctr"])
    if len(ctr) >= 3:
        out.append("Titles and thumbnail words that got the most clicks: " + "; ".join(f"{h['title']} [{h.get('thumb_text', '')}]" for h in ctr[:3]))
    out += shorts_notes(hist)
    return ("LESSONS FROM OUR EARLIER VIDEOS:\n" + "\n".join(out)) if out else ""
