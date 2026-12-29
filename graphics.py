"""History graphics and pacing. Checks what the writer asked for (map routes, day counter, timeline, title card),
so a wrong number or a missing field only removes that one graphic and never breaks the video."""

OPENING = 5             # the first scenes are the fast cold open; the title card comes right after them
PACES = ("fast", "normal", "slow")


def _number(x, low, high):
    try: x = float(x)
    except (TypeError, ValueError): return None
    return x if low <= x <= high else None


def _place(p):
    if not isinstance(p, dict): return None
    lat, lon = _number(p.get("lat"), -85, 85), _number(p.get("lon"), -180, 180)
    return None if lat is None or lon is None else {"lat": lat, "lon": lon, "label": str(p.get("label") or "")[:28]}


def clean_map(m):
    """A place, or a place with a route of 2-6 stops."""
    if not isinstance(m, dict): return None
    route = [p for p in map(_place, m.get("route") if isinstance(m.get("route"), list) else []) if p][:6]
    if len(route) >= 2 and max(p["lon"] for p in route) - min(p["lon"] for p in route) < 180:
        if any(abs(a["lat"] - b["lat"]) + abs(a["lon"] - b["lon"]) > 0.05 for a, b in zip(route, route[1:])):
            return {**route[0], "route": route}
    return _place(m) or (route[0] if route else None)


def prepare(script):
    """Changes script["scenes"] in place."""
    scenes, legend = script["scenes"], script.get("mode") == "legend"
    day = 0
    for i, s in enumerate(scenes):
        s["pace"] = "fast" if i < OPENING - 1 else s.get("pace") if s.get("pace") in PACES else "normal"
        s["map"] = None if legend else clean_map(s.get("map"))
        n = _number(s.pop("day", None), 1, 9999)
        if n and not legend and i >= OPENING and int(n) > day: s["counter"] = [day, int(n)]; day = int(n)
    title = str(script.get("film_title") or "").strip()[:36]
    if title and len(scenes) > OPENING + 5:
        s = scenes[OPENING]; s["titlecard"] = title; s["map"] = None; s["stat"] = ""; s.pop("counter", None)
    items, at = [], []
    for x in script.get("timeline") or [] if not legend and isinstance(script.get("timeline"), list) else []:
        n = _number(x.get("scene"), 1, len(scenes)) if isinstance(x, dict) else None
        when, what = (str(x.get("when") or "")[:14], str(x.get("what") or "")[:26]) if n else ("", "")
        if when and (not at or n - 1 > at[-1]): items.append([when, what]); at.append(int(n) - 1)
        if len(items) == 5: break
    if len(items) >= 3:
        for k, i in enumerate(at):
            s = scenes[i]
            if i > OPENING and i < len(scenes) - 1 and not s["map"]: s["tl"] = {"items": items, "at": k}
    return script


HOLD = {"fast": 1.7, "normal": 2.5, "slow": 4.5}      # seconds before the framing changes
LEAST = {"fast": 1.2, "normal": 2.0, "slow": 3.2}     # a picture is never shorter than about this, so a short scene uses fewer pictures


def fits(s, seconds):
    """How many different pictures there is time for in this many seconds of the scene."""
    return max(1, int(seconds / LEAST[s.get("pace") if s.get("pace") in HOLD else "normal"]))

def beats(s, short=False, fps=24):
    """The cuts inside one scene: [(second it starts, picture or None for the moving clip, view 0 wide / 1-2 closer)]."""
    d = s["end"] - s["start"]
    shots = (s.get("tall") if short else None) or s.get("shots") or []
    clip = len(s.get("frames") or []) / fps if not (short and s.get("tall")) else 0
    out = []
    if clip:
        out.append((0.0, None, 0))
        if clip >= d - 0.5 or not shots: return out        # the clip fills the scene, its last picture is held
        shots = shots[1:] or shots                         # the clip began with the first picture, so go on with the next one
    if not shots: return out
    pace = s.get("pace") if s.get("pace") in HOLD else "normal"
    rest = d - clip
    shots = shots[:fits(s, rest)]; m = len(shots)
    n = max(m, round(rest / HOLD[pace]), 1)
    for b in range(n):
        if pace == "fast": k, view = b % m, b // m % 3              # jump between the pictures
        else: k = b * m // n; view = (b - -(-k * n // m)) % 3      # stay with one picture, then the next
        if clip and m == 1 and len(s.get("shots") or []) == 1: view = 1 + b % 2      # same picture as the clip: closer, so it does not jump back
        out.append((clip + rest * b / n, shots[k], view))
    return out
