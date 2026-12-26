"""Learns from earlier videos: how long people watch, where they leave, and which thumbnails get clicks.
Needs the wider YouTube permission (see SETUP_NEW.md). Without it everything here is skipped."""
import csv, datetime, io
import requests

MIN_VIEWS = 50          # less than this is noise, not a lesson
SHORT_DAYS = 3          # a Short needs this long to collect views before it is compared with others


def retention(analytics, hist):
    today = datetime.date.today().isoformat()
    for h in [h for h in hist if h.get("id")][-15:]:
        try:
            base = dict(ids="channel==MINE", startDate="2020-01-01", endDate=today, filters=f"video=={h['id']}")
            r = analytics.reports().query(metrics="views,averageViewPercentage", **base).execute().get("rows")
            if not r or r[0][0] < MIN_VIEWS: continue
            h["watched_pct"] = round(r[0][1], 1)
            curve = analytics.reports().query(metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", **base).execute().get("rows") or []
            if len(curve) > 10 and h.get("length"):
                at30 = min(curve, key=lambda x: abs(x[0] * h["length"] - 30))
                h["left_at_30s"] = round(at30[1] * 100)
                after = [(a[1] - b[1], b[0]) for a, b in zip(curve, curve[1:]) if b[0] * h["length"] > 30 and b[0] < 0.95]
                if after and h.get("marks"):
                    t = max(after)[1] * h["length"]
                    h["drop_line"] = next((text for start, text in reversed(h["marks"]) if start <= t), "")
        except Exception as e:
            print("watch-time learning skipped:", str(e)[:160]); return
    for x in [x for h in hist[-15:] for x in h.get("shorts", []) if x.get("views", 0) >= MIN_VIEWS]:
        try:
            r = analytics.reports().query(metrics="views,averageViewPercentage", ids="channel==MINE", startDate="2020-01-01", endDate=today,
                                          filters=f"video=={x['id']}").execute().get("rows")
            if r and r[0][0] >= MIN_VIEWS: x["watched_pct"] = round(r[0][1], 1)
        except Exception as e:
            print("Shorts watch-time skipped:", str(e)[:160]); return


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
    for h in [h for h in hist if h.get("drop_line")][-3:]:
        out.append(f"Many viewers left right after a line like: \"{h['drop_line']}\". Avoid slow moments like that.")
    low = [h["left_at_30s"] for h in hist[-10:] if h.get("left_at_30s")]
    if low: out.append(f"Only about {round(sum(low) / len(low))}% are still watching after 30 seconds, so make the opening stronger.")
    ctr = sorted([h for h in hist if h.get("ctr")], key=lambda h: -h["ctr"])
    if len(ctr) >= 3:
        out.append("Titles and thumbnail words that got the most clicks: " + "; ".join(f"{h['title']} [{h.get('thumb_text', '')}]" for h in ctr[:3]))
    out += shorts_notes(hist)
    return ("LESSONS FROM OUR EARLIER VIDEOS:\n" + "\n".join(out)) if out else ""
