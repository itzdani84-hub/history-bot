"""Which of the 10 themes works best on this channel, and a few extra turns for it. From START on.
A theme wins only with at least 3 videos that are old enough, and when its MIDDLE video (never one lucky hit) has 500+ views and clearly beats the
channel's usual views on the same platform. Winners get 4 of every 10 videos together, the other 6 go to the other themes in turn, so the channel stays mixed.
Everything is checked again before every video. A problem here never stops a video: then the themes simply take turns as before."""
import datetime
import learn

START = datetime.date(2027, 1, 31)
KEYS = ("survival", "disasters", "mysteries", "escapes", "expeditions", "wars and spies", "engineering failures", "ancient civilizations", "extreme nature", "medical and scientific")      # same order as topics.CATEGORIES
LATEST = 60                        # only this many of the newest videos are compared, so old lessons fade
MIN_THEME, MIN_OTHERS = 3, 5       # videos of the theme, and of the other themes, that can be compared on one platform
WIN, STAY = 1.5, 1.2               # times the usual views: to become a winner, and to remain one (so it does not switch on and off every day)
EXTRA = (1, 3, 6, 8)               # these videos of every 10 go to the winners
MOST = 2                           # never more than this many winners at the same time


def sort_out(brain, names):
    """The real theme of each story, as {position: key}. One small text request."""
    if not names: return {}
    a = brain("Put each true story into the ONE theme that fits it best, by what the story is mainly about.\nThemes: " + "; ".join(KEYS) +
              '.\nHelp: a machine, building, ship or rocket that failed because of its design or a wrong decision = engineering failures. A robbery, hijacking or prison break = escapes. A volcano, storm, animal or flood = extreme nature. '
              'A person or group fighting to stay alive = survival. Unexplained deaths or people who vanished = mysteries. Ancient Rome, Egypt, Greece and other old empires = ancient civilizations.\n'
              'Return JSON: {"themes": [{"n": number, "theme": "exactly one of the themes"}]}\n\n' + "\n".join(f"{i}. {x}" for i, x in enumerate(names, 1)))
    out = {}
    for x in (a[0] if isinstance(a, list) else a)["themes"]:
        try: i, k = int(x["n"]) - 1, str(x["theme"]).strip().lower()
        except (KeyError, TypeError, ValueError): continue
        if 0 <= i < len(names) and k in KEYS: out[i] = k
    return out


def label(hist, brain):
    """Saves the theme of every video that has none yet. Nothing else in the history is touched."""
    todo = [h for h in hist if h.get("wiki") and h.get("mode") != "legend" and h.get("theme") not in KEYS][-40:]
    if not todo: return
    try:
        for i, k in sort_out(brain, [h["wiki"] for h in todo]).items(): todo[i]["theme"] = k
        print("THEMES saved:", "; ".join(f"{h['wiki']} = {h.get('theme', '?')}" for h in todo))
    except Exception as e: print("themes not saved today:", repr(e)[:120])


def strength(hist, place):
    """{theme: (how many times the usual views its middle video has, that video's views, number of videos)} on one platform. usual = the middle video of all OTHER themes."""
    done = [h for h in hist[-LATEST:] if h.get("id") and h.get("theme") in KEYS and learn.old_enough(h) and "views" in learn.on(h, place)]
    out = {}
    for k in KEYS:
        mine, rest = ([learn.on(h, place)["views"] for h in done if (h["theme"] == k) == same] for same in (True, False))
        if len(mine) < MIN_THEME or len(rest) < MIN_OTHERS: continue
        middle = learn.middle_of(mine)
        out[k] = (middle / max(learn.middle_of(rest), 1), middle, len(mine))
    return out


def before(hist):
    """The winners when the last video was made."""
    return [k for k in (hist[-1].get("winners") or []) if k in KEYS] if hist else []


def winners(hist, today=None):
    """[(theme, times the usual, platform)] best first. Empty before START and while nothing is clearly better."""
    if (today or datetime.date.today()) < START: return []
    places = {p: strength(hist, p) for p in ("youtube", "facebook")}; old = before(hist); found = []
    for k in KEYS:
        got = [(s[k][0], p) for p, s in places.items() if k in s and s[k][1] >= learn.MIN_VIEWS and s[k][0] >= (STAY if k in old else WIN)]
        if got: found.append((k, *max(got)))
    return sorted(found, key=lambda x: -x[1])[:MOST]


def turn(n, won):
    """(number of today's theme, is it an extra turn) for video number n."""
    if not won: return n % len(KEYS), False
    slot = n % 10
    if slot in EXTRA: return KEYS.index(won[(n // 10 * len(EXTRA) + EXTRA.index(slot)) % len(won)]), True
    others = [i for i, k in enumerate(KEYS) if k not in won]
    normal = [s for s in range(10) if s not in EXTRA]
    return others[(n // 10 * len(normal) + normal.index(slot)) % len(others)], False


def news(hist, won):
    """The Telegram text when a theme starts or stops winning, else ""."""
    old, now = before(hist), [k for k, _, _ in won]
    lines = [f"🏆 \"{k}\" is winning: usually {x:.1f} times the normal views on {p.capitalize()}. It gets extra turns now." for k, x, p in won if k not in old]
    lines += [f"↩️ \"{k}\" is no longer clearly better, so it has no extra turns now." for k in old if k not in now]
    return "\n".join(lines + ["Winners get 4 of every 10 videos, the rest stays mixed."]) if lines else ""
