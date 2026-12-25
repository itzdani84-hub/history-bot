"""Learns from earlier videos: how long people watch, where they leave, and which thumbnails get clicks.
Needs the wider YouTube permission (see SETUP_NEW.md). Without it everything here is skipped."""
import csv, datetime, io
import requests

MIN_VIEWS = 50          # less than this is noise, not a lesson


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


def notes(hist):
    """A short lesson for the writer. Empty until there is enough data."""
    out = []
    watched = sorted([h for h in hist if h.get("watched_pct")], key=lambda h: -h["watched_pct"])
    if len(watched) >= 3:
        out.append("Viewers watched most of: " + "; ".join(h["title"] for h in watched[:3]))
        out.append("Viewers left early on: " + "; ".join(h["title"] for h in watched[-2:]))
    for h in [h for h in hist if h.get("drop_line")][-3:]:
        out.append(f"Many viewers left right after a line like: \"{h['drop_line']}\". Avoid slow moments like that.")
    low = [h["left_at_30s"] for h in hist[-10:] if h.get("left_at_30s")]
    if low: out.append(f"Only about {round(sum(low) / len(low))}% are still watching after 30 seconds, so make the opening stronger.")
    ctr = sorted([h for h in hist if h.get("ctr")], key=lambda h: -h["ctr"])
    if len(ctr) >= 3:
        out.append("Titles and thumbnail words that got the most clicks: " + "; ".join(f"{h['title']} [{h.get('thumb_text', '')}]" for h in ctr[:3]))
    return ("LESSONS FROM OUR EARLIER VIDEOS:\n" + "\n".join(out)) if out else ""
