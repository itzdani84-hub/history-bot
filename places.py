"""Reads how our posts do on Facebook and Instagram, so learn.py can learn from them like it does from YouTube.
Needs a Page token with read_insights and instagram_manage_insights. Without them this is skipped, and posting is not touched.
The numbers are kept in history_*.json next to the YouTube ones: h["facebook"], h["shorts"][n]["facebook"] and ["instagram"]."""
import datetime, json
import requests
import learn, social

NEWEST, OLDEST = 7, 35      # days: younger posts are still collecting views, older ones hardly change
AGAIN = 3                   # days until the same post is read again
MOST = 60                   # posts read in one run at most
# Meta renames its numbers now and then, so a few names are tried and the first one that answers is used.
VIEWS = {"facebook": ["blue_reels_play_count", "fb_reels_total_plays", "post_media_view", "total_video_views", "post_video_views"], "instagram": ["views"]}
WATCH = {"facebook": ["post_video_avg_time_watched", "total_video_avg_time_watched"], "instagram": ["ig_reels_avg_watch_time"]}   # all in milliseconds


class Locked(Exception): """The key is not allowed to read numbers, or Meta asks us to slow down."""


def get(token, path, **params):
    """The answer, or None when Meta does not know this number for this post."""
    r = requests.get(f"{social.GRAPH}/{path}", params=params, headers={"Authorization": f"OAuth {token}"}, timeout=60)
    if r.ok: return r.json()
    try: e = r.json().get("error", {})
    except ValueError: e = {}
    code = e.get("code")
    if code in (3, 4, 10, 17, 32, 80001, 80002, 102, 190) or (isinstance(code, int) and 200 <= code <= 299): raise Locked(f"{code}: {str(e.get('message'))[:160]}")
    return None


def number(answer):
    """The one number in an insights answer. Meta sends an empty list when it has nothing yet."""
    for d in (answer or {}).get("data", []):
        v = (d.get("values") or [{}])[0].get("value", (d.get("total_value") or {}).get("value"))
        if isinstance(v, dict): v = sum(x for x in v.values() if isinstance(x, (int, float))) if v else None
        if isinstance(v, (int, float)) and not isinstance(v, bool): return v
    return None


def first(token, place, post, names):
    """Asks for the names in turn. The one that worked moves to the front, so the next post needs one question."""
    edge = "video_insights" if place == "facebook" else "insights"
    for name in list(names):
        v = number(get(token, f"{post}/{edge}", metric=name))
        if v is not None:
            names.remove(name); names.insert(0, name)
            return v
    return None


def read(token, place, post, length):
    """{"views": ..., "watched_pct": ...} of one post."""
    out, views = {}, None
    if place == "facebook": views = (get(token, post, fields="views") or {}).get("views")      # the same number people see under the video
    if not isinstance(views, (int, float)): views = first(token, place, post, VIEWS[place])
    if views is not None: out["views"] = int(views)
    try: ms = first(token, place, post, WATCH[place])
    except Locked:
        if not out: raise
        out["locked"] = True; return out                          # the views are open to the present key, the watch time is not
    if ms and length and 0 < ms / 10 / length <= 300: out["watched_pct"] = round(ms / 10 / length, 1)       # a Short can be watched more than once
    return out


# The other numbers. Each is asked for alone, because Meta answers nothing at all when one name in a list is unknown to it.
MORE = {"facebook": ["post_video_likes_by_reaction_type", "post_video_social_actions", "post_video_followers"],
        "instagram": ["likes", "comments", "shares", "saved", "follows", "reels_skip_rate"]}
NAMES = {"post_video_likes_by_reaction_type": "likes", "post_video_followers": "followers", "follows": "followers", "saved": "saves", "reels_skip_rate": "skipped_pct"}
CURVE = "post_video_retention_graph"
SLOW = ("4", "17", "32", "80001", "80002", "102", "190")      # Meta asks us to slow down, or the key is dead: stop asking


def raw(answer):
    d = ((answer or {}).get("data") or [{}])[0]
    return (d.get("values") or [{}])[0].get("value", (d.get("total_value") or {}).get("value"))


def more(token, place, post, gone, long=False):
    """Likes, comments, shares, saves, new followers and, for a long Facebook video, where people leave. What Meta does not give is left out and not asked again in this run."""
    out, edge = {}, "video_insights" if place == "facebook" else "insights"
    def ask(path, name, **params):
        if (place, long, name) in gone: return None
        try: a = get(token, path, **params)
        except Locked as e:
            if str(e).split(":")[0] in SLOW: raise
            a = None
        if a is None: gone.add((place, long, name))
        return a
    for name in MORE[place]:
        v = raw(ask(f"{post}/{edge}", name, metric=name))
        if name == "post_video_social_actions":
            if isinstance(v, dict):
                for k, n in v.items():
                    key = {"share": "shares", "comment": "comments"}.get(str(k).lower())
                    if key and isinstance(n, (int, float)): out[key] = int(n)
            continue
        if isinstance(v, dict): v = sum(x for x in v.values() if isinstance(x, (int, float)))
        if isinstance(v, (int, float)) and not isinstance(v, bool): out[NAMES.get(name, name)] = round(v, 1) if name == "reels_skip_rate" else int(v)
    if place == "facebook":
        if "comments" not in out:
            n = ((ask(post, "comment count", fields="comments.summary(true).limit(0)") or {}).get("comments") or {}).get("summary", {}).get("total_count")
            if isinstance(n, int): out["comments"] = n
        if long:
            v = raw(ask(f"{post}/{edge}", CURVE, metric=CURVE))
            if isinstance(v, dict) and len(v) > 10: out["curve"] = {str(k): round(x, 3) for k, x in v.items() if isinstance(x, (int, float))}
    return out


def leaving(curve, h):
    """{"left_at_30s", "drop_line"} from Facebook's curve: 41 points, evenly spread over the video."""
    p = [x for _, x in sorted((int(k), x) for k, x in curve.items() if str(k).isdigit())]
    if len(p) < 11 or not h.get("length") or max(p) <= 0: return {}
    if max(p) > 1.5: p = [x / 100 for x in p]                          # sometimes 0..100 instead of 0..1
    step = h["length"] / (len(p) - 1); i = min(int(30 / step), len(p) - 2)
    out = {"left_at_30s": round(100 * (p[i] + (p[i + 1] - p[i]) * (30 / step - i)))}
    lost = [(p[k] - p[k + 1], k + 1) for k in range(len(p) - 1) if k * step >= 30 and (k + 1) / (len(p) - 1) < 0.95]
    if lost and h.get("marks") and max(lost)[0] > 0.02:
        t = max(lost)[1] * step; out["drop_line"] = next((text for start, text in reversed(h["marks"]) if start <= t), "")
    return out


def posts_of(channel, hist):
    """[(date, place, post number, where its numbers go)], newest first."""
    films = {h["id"]: h for h in hist if h.get("id")}; out = []
    for f in social.POSTS.glob(f"{channel}-*.json"):
        d = json.loads(f.read_text()); h = films.get(d.get("youtube"))
        if not h or not h.get("date"): continue
        if d.get("facebook"): out.append((h["date"], "facebook", d["facebook"], h))
        shorts = {x["id"]: x for x in h.get("shorts", [])}
        for s in d.get("shorts", []):
            x = shorts.get(s.get("youtube"))
            if x is not None: out += [(h["date"], p, s[p], x) for p in ("facebook", "instagram") if s.get(p)]
    return sorted(out, key=lambda x: x[0], reverse=True)


def update(channel, hist):
    """Fills in the numbers and prints one line per place. Never stops the run."""
    try:
        token, today = social.keys(channel)[1], datetime.date.today()
        if not token: return
        every = posts_of(channel, hist)
    except Exception as e: print("Facebook and Instagram numbers skipped:", str(e)[:160]); return
    gone = set()
    for place in ("facebook", "instagram"):
        mine = [x for x in every if x[1] == place]; age = lambda x: (today - datetime.date.fromisoformat(x[0])).days
        due = [x for x in mine if NEWEST <= age(x) <= OLDEST and (today - datetime.date.fromisoformat(x[3].get(place, {}).get("read", "2000-01-01"))).days >= AGAIN]
        if not due: due = [x for x in mine if age(x) >= 1][:1]                        # one post, only to see that the key works
        got, locked, seen = 0, False, set()
        try:
            for _, _, post, home in due[:MOST // 2]:
                numbers = read(token, place, post, home.get("length")); locked |= bool(numbers.pop("locked", False))
                if numbers:
                    home[place] = {**home.get(place, {}), **numbers}                   # kept, even if the questions below fail
                    extra = more(token, place, post, gone, "marks" in home or "shorts" in home); curve = extra.pop("curve", None); seen |= set(extra)
                    numbers.update(extra, **(leaving(curve, home) if curve else {}))
                if numbers: home[place] = {**home.get(place, {}), **numbers, "read": today.isoformat()}; got += 1
            print(f"{place.upper()} NUMBERS: read {got} of {len(due[:MOST // 2])} posts" + (f", watch time from {WATCH[place][0]}" if got and not locked else "") + (". Watch time is not allowed yet: the key needs read_insights" if locked else "") + (f". Also read: {', '.join(sorted(seen))}" if seen else "") + (". Not given by Meta: " + ", ".join(sorted({n for p, _, n in gone if p == place})) if any(p == place for p, _, _ in gone) else ""))
        except Locked as e: print(f"{place.upper()} NUMBERS: not allowed yet, the key needs read_insights and instagram_manage_insights ({e})")
        except Exception as e: print(f"{place.upper()} NUMBERS skipped:", type(e).__name__, str(e)[:120].replace(token, "***"))
