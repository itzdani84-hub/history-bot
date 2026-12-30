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
    for place in ("facebook", "instagram"):
        mine = [x for x in every if x[1] == place]; age = lambda x: (today - datetime.date.fromisoformat(x[0])).days
        due = [x for x in mine if NEWEST <= age(x) <= OLDEST and (today - datetime.date.fromisoformat(x[3].get(place, {}).get("read", "2000-01-01"))).days >= AGAIN]
        if not due: due = [x for x in mine if age(x) >= 1][:1]                        # one post, only to see that the key works
        got, locked = 0, False
        try:
            for _, _, post, home in due[:MOST // 2]:
                numbers = read(token, place, post, home.get("length")); locked |= bool(numbers.pop("locked", False))
                if numbers: home[place] = {**home.get(place, {}), **numbers, "read": today.isoformat()}; got += 1
            print(f"{place.upper()} NUMBERS: read {got} of {len(due[:MOST // 2])} posts" + (f", watch time from {WATCH[place][0]}" if got and not locked else "") + (". Watch time is not allowed yet: the key needs read_insights" if locked else ""))
        except Locked as e: print(f"{place.upper()} NUMBERS: not allowed yet, the key needs read_insights and instagram_manage_insights ({e})")
        except Exception as e: print(f"{place.upper()} NUMBERS skipped:", type(e).__name__, str(e)[:120].replace(token, "***"))
