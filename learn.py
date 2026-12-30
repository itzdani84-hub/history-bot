"""Learns from earlier videos: how long people watch, where they leave, and which thumbnails get clicks.
The Facebook and Instagram numbers come from places.py and follow the same strict rules.
Needs the wider YouTube permission (see SETUP_NEW.md). Without it everything here is skipped."""
import csv, datetime, io
import requests

# Strict on purpose: a video with few views says more about luck than about the video, so it teaches nothing, neither good nor bad.
MIN_VIEWS = 200         # a long video below this is ignored
MIN_SHORT_VIEWS = 300   # a Short below this is ignored
MIN_SHOWN = 1000        # a click rate counts only when YouTube showed the thumbnail this often
MIN_DAYS = 7            # a younger video is still collecting views, so it is not judged yet
MIN_VIDEOS = 3          # one or two videos are not a pattern: no lesson before this many count
MIN_COMPARE = 5         # best and worst are named only when this many can be compared
REASONS_A_RUN = 3       # how many videos are studied in one run (each one is a Gemini request)


def old_enough(h):
    return h.get("date", "9") <= (datetime.date.today() - datetime.timedelta(days=MIN_DAYS)).isoformat()


def counts(h):
    """True if a long video has enough views and age to teach something."""
    return bool(h.get("id")) and old_enough(h) and h.get("views", 0) >= MIN_VIEWS


def middle_of(numbers):
    s = sorted(numbers); n = len(s)
    return (s[n // 2] + s[(n - 1) // 2]) / 2 if s else 0


def top_topics(hist):
    """Videos that clearly beat the channel's usual views (twice as many), best first. Empty until enough videos are old enough."""
    found = {}
    for place in ("youtube", "facebook"):                        # each place is compared only with itself
        old = [h for h in hist if h.get("id") and old_enough(h) and "views" in on(h, place)][-30:]
        if len(old) < MIN_COMPARE: continue
        views = lambda h: on(h, place)["views"]
        usual = middle_of([views(h) for h in old])
        for h in old:
            if views(h) >= max(MIN_VIEWS, 2 * usual): found[h["id"]] = (max(found.get(h["id"], (0,))[0], views(h) / max(usual, 1)), h)
    return [h for _, h in sorted(found.values(), key=lambda x: -x[0])[:5]]


def retention(analytics, hist):
    """Fills in the watch time of each video. Returns {video id: [[part of the video 0..1, share still watching], ...]}."""
    curves = {}
    today = datetime.date.today().isoformat()
    for h in [h for h in hist if counts(h)][-15:]:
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
    for x in [x for h in hist[-15:] for x in h.get("shorts", []) if old_enough(h) and x.get("views", 0) >= MIN_SHORT_VIEWS][-30:]:
        try:
            r = analytics.reports().query(metrics="views,averageViewPercentage", ids="channel==MINE", startDate="2020-01-01", endDate=today,
                                          filters=f"video=={x['id']}").execute().get("rows")
            if r and r[0][0] >= MIN_SHORT_VIEWS: x["watched_pct"] = round(r[0][1], 1)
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
            if v and v[0] > 0: h["ctr"] = round(v[1] / v[0], 4); h["shown"] = int(v[0]); got += v[0] >= MIN_SHOWN
        print("click rate known well enough for", got, "videos")
    except Exception as e:
        print("click learning skipped:", str(e)[:160])


def apart(items, value, step):
    """(best up to 3, worst up to 2) that are clearly better or worse than the usual one. Small differences are left out."""
    usual = middle_of([value(x) for x in items]); order = sorted(items, key=lambda x: -value(x))
    return [x for x in order if value(x) >= usual * step][:3], [x for x in order if value(x) <= usual / step][-2:]


def clicked(hist):
    """Videos whose click rate is above the channel's by much more than luck can explain (3 times the usual wobble), best first."""
    known = [h for h in hist if h.get("ctr") is not None and h.get("shown", 0) >= MIN_SHOWN and old_enough(h)]
    if len(known) < MIN_COMPARE: return []
    out = []
    for h in known:
        rest = [x for x in known if x is not h]; n = sum(x["shown"] for x in rest); p = sum(x["ctr"] * x["shown"] for x in rest) / n
        luck = 3 * (p * (1 - p) * (1 / n + 1 / h["shown"])) ** 0.5
        if h["ctr"] > p + luck: out.append(h)
    return sorted(out, key=lambda h: -h["ctr"])[:3]


PLACES = ("youtube", "facebook", "instagram")


def on(x, place):
    """The numbers of one video or Short on one place. YouTube's are kept in the video itself."""
    return x if place == "youtube" else x.get(place) or {}


def shorts_that_count(hist, place):
    return [x for h in hist[-30:] if old_enough(h) for x in h.get("shorts", []) if on(x, place).get("views", 0) >= MIN_SHORT_VIEWS]


def shorts_notes(hist):
    """Which Shorts did well on each place. Only Shorts with enough views and age are compared, and only clear differences are named.
    The places are never mixed: 500 views on Instagram and 500 on YouTube do not mean the same."""
    out = []; said = 0
    for place in PLACES:
        done = shorts_that_count(hist, place)
        if len(done) < MIN_COMPARE: continue
        get = lambda x: on(x, place)
        show = lambda x: f"{x['title']} [{x.get('hook', '')}] ({get(x)['views']} views" + (f", {get(x)['watched_pct']:.0f}% watched)" if get(x).get("watched_pct") else ")")
        best, _ = apart(done, lambda x: get(x)["views"], 2)
        seen = [x for x in done if get(x).get("watched_pct")]
        _, worst = apart(seen, lambda x: get(x)["watched_pct"], 1.25) if len(seen) >= MIN_COMPARE else ([], [])        # weak = people swiped away, not just few views
        worst = [x for x in worst if x not in best]; name = {"youtube": "YouTube", "facebook": "Facebook", "instagram": "Instagram"}[place]
        if best: out.append(f"Our Shorts with the most views on {name}, title [words on top]: " + "; ".join(map(show, best)) + ". Choose moments, hooks and titles for the new Shorts that work the same way, without copying them.")
        if worst: out.append(f"Our Shorts that people left early on {name}: " + "; ".join(map(show, worst)) + ". Avoid that kind.")
        said += bool(best or worst)
    if said > 1: out.append("The same Shorts go to all these places. What two or more places show counts most; if they disagree, follow YouTube.")
    return out


def facebook_notes(hist):
    """The long videos on Facebook, with the same strict rules as on YouTube."""
    done = [h for h in hist if h.get("id") and old_enough(h) and on(h, "facebook").get("views", 0) >= MIN_VIEWS and on(h, "facebook").get("watched_pct")]
    if len(done) < MIN_COMPARE: return []
    best, worst = apart(done, lambda h: h["facebook"]["watched_pct"], 1.25)
    return ([("On Facebook, viewers watched most of: " + "; ".join(h["title"] for h in best))] if best else []) + ([("On Facebook, viewers left early on: " + "; ".join(h["title"] for h in worst))] if worst else [])


def notes(hist):
    """A short lesson for the writer. Empty until there is enough solid data."""
    out = []; solid = [h for h in hist if counts(h)]
    watched = [h for h in solid if h.get("watched_pct")]
    if len(watched) >= MIN_COMPARE:
        best, worst = apart(watched, lambda h: h["watched_pct"], 1.25)
        if best: out.append("Viewers watched most of: " + "; ".join(h["title"] for h in best))
        if worst: out.append("Viewers left early on: " + "; ".join(h["title"] for h in worst))
    studied = [h for h in solid if h.get("curve_views", 0) >= MIN_VIEWS]
    if len(studied) >= MIN_VIDEOS:
        lines = []
        for h in [h for h in studied if h.get("why", {}).get("views", 0) >= MIN_VIEWS or h.get("drop_line")][-5:]:
            why = h.get("why", {}) if h.get("why", {}).get("views", 0) >= MIN_VIEWS else {}
            if any(why.get(k) for k in ("stayed", "left", "next_time")):
                lines.append(f"From our video \"{h['title']}\" (likely reasons, not certain):" + "".join(f" {label}: {why[k]}" for k, label in
                             (("stayed", "Viewers stayed"), ("left", "Viewers left"), ("next_time", "Next time")) if why.get(k)))
            elif h.get("drop_line"):
                lines.append(f"Many viewers of \"{h['title']}\" left around this line: \"{h['drop_line'][:200]}\".")
        if len(lines) > 1: lines.append("Follow a lesson only if at least two of these videos point the same way. What only one video shows may be chance, so ignore it.")
        out += lines
        low = [h["left_at_30s"] for h in studied[-10:] if h.get("left_at_30s")]
        if len(low) >= MIN_VIDEOS and middle_of(low) < 60: out.append(f"Only about {round(middle_of(low))}% are still watching after 30 seconds, so make the opening stronger.")
    ctr = clicked(hist)
    if ctr: out.append("Titles and thumbnail words that clearly got more clicks: " + "; ".join(f"{h['title']} [{h.get('thumb_text', '')}]" for h in ctr))
    out += facebook_notes(hist) + shorts_notes(hist)
    return ("LESSONS FROM OUR EARLIER VIDEOS:\n" + "\n".join(out)) if out else ""


def status(hist):
    """One line for the log: how much solid data there is."""
    long = {"YouTube": sum(map(counts, hist)), "Facebook": sum(old_enough(h) and on(h, "facebook").get("views", 0) >= MIN_VIEWS for h in hist)}
    shorts = {p: len(shorts_that_count(hist, p.lower())) for p in ("YouTube", "Facebook", "Instagram")}
    line = lambda d: ", ".join(f"{k} {v}" for k, v in d.items())
    return (f"LEARNING: long videos that count ({MIN_VIEWS}+ views, {MIN_DAYS}+ days): {line(long)}. Shorts that count ({MIN_SHORT_VIEWS}+ views): {line(shorts)}. "
            + ("Lessons are used." if notes(hist) else "Not enough yet, so no lessons are used."))
