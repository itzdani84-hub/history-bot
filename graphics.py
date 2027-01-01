"""History graphics and pacing. Checks what the writer asked for (map routes, day counter, timeline, title card),
so a wrong number or a missing field only removes that one graphic and never breaks the video."""
import random, re

OPENING = 5             # the first scenes are the fast cold open; the title card comes right after them
PACES = ("fast", "normal", "slow")


def fewer_maps(scenes, gap=30):
    """At most two maps in a minute: a map that comes too soon after the last one makes room for the pictures of its scene."""
    last, out = None, 0
    for s in scenes:
        if not s.get("map"): continue
        if last is not None and s["start"] - last < gap and s.get("images"): s["map"] = None; out += 1
        else: last = s["start"]
    if out: print("MAPS:", out, "left out, they came too soon after another one")


def _number(x, low, high):
    try: x = float(x)
    except (TypeError, ValueError): return None
    return x if low <= x <= high else None


def short(text, n):
    """Never cut inside a word: what does not fit goes from the last comma or space on."""
    t = " ".join(str(text or "").split())
    if len(t) <= n: return t
    cut = t[:n + 1]
    return (cut[:cut.rfind(",")] if "," in cut[4:] else cut[:cut.rfind(" ")] if " " in cut else t[:n]).strip(" ,.-")


MONTHS = r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)\b"
def date(text):
    t = " ".join(str(text or "").split())
    return short(re.sub(MONTHS, r"\1", t, flags=re.I) if len(t) > 11 else t, 14)


def tidy(scenes):
    """One thing at a time on the screen: no number twice, no number without digits, and no map that looks like an earlier one."""
    seen = []
    for i, s in enumerate(scenes):
        t = " ".join(str(s.get("stat") or "").split())
        if t and (not re.search(r"\d", t) or len(t) > 18 or i == len(scenes) - 1 or s.get("tl")): t = ""          # the timeline already shows the date
        s["stat"] = t
        if t: s["overlay"] = ""
        m = s.get("map")
        if m:
            key = [(p["lat"], p["lon"]) for p in m.get("route") or [m]]
            if any(len(k) == len(key) and all(abs(a[0] - b[0]) < 1.5 and abs(a[1] - b[1]) < 1.5 for a, b in zip(k, key)) for k in seen): s["map"] = None
            else: seen.append(key)


def _place(p):
    if not isinstance(p, dict): return None
    lat, lon = _number(p.get("lat"), -85, 85), _number(p.get("lon"), -180, 180)
    return None if lat is None or lon is None else {"lat": lat, "lon": lon, "label": short(p.get("label"), 32)}


def clean_map(m):
    """A place, or a place with a route of 2-6 stops."""
    if not isinstance(m, dict): return None
    route = [p for p in map(_place, m.get("route") if isinstance(m.get("route"), list) else []) if p][:6]
    if len(route) >= 2 and max(p["lon"] for p in route) - min(p["lon"] for p in route) < 180:
        if any(abs(a["lat"] - b["lat"]) + abs(a["lon"] - b["lon"]) > 0.05 for a, b in zip(route, route[1:])):
            return {**route[0], "route": route}
    return _place(m) or (route[0] if route else None)


FX = ("snow", "rain", "storm", "embers", "dust", "fog", "bubbles", "stars", "leaves", "sparks", "scratches")
LIGHTS = ("sunny", "golden", "cold", "night", "storm", "fire", "indoor", "plain")
CAMERAS = ("push", "pull", "drift", "rise", "still", "shake")
# When the writer names no light, the picture descriptions decide.
LIGHT_WORDS = (("night", r"\b(night|midnight|moonlit|moonlight|starry|darkness)\b"), ("fire", r"\b(fire|flames?|burning|lava|erupt\w*|explosion|explod\w*|inferno)\b"),
               ("cold", r"\b(snow\w*|ice|icy|frozen|glacier|arctic|antarctic|blizzard|winter|frost\w*)\b"), ("storm", r"\b(storm\w*|rain\w*|thunder\w*|grey sky|overcast|fog\w*|mist\w*)\b"),
               ("golden", r"\b(sunset|sunrise|dawn|dusk|golden hour)\b"), ("indoor", r"\b(room|office|interior|cabin|cell|corridor|tunnel|vault|cockpit|courtroom|laboratory|candle\w*|lamp\w*)\b"),
               ("sunny", r"\b(sunny|bright|sunlight|daylight|blue sky|noon|midday|tropical|beach|desert)\b"))


def light_of(s):
    if s.get("light") in LIGHTS: return s["light"]
    text = " ".join(str(x) for x in s.get("images") or []).lower()
    hits = [(len(re.findall(p, text)), -n, k) for n, (k, p) in enumerate(LIGHT_WORDS)]
    return max(hits)[2] if max(hits)[0] else "plain"


def camera_of(s, rnd, before):
    """How the camera moves in this scene. What the writer asked for comes first, but never the same move three scenes in a row."""
    want = s.get("camera")
    if s["pace"] != "fast" and want == "shake": want = "push"                          # shaking only in action
    if want in CAMERAS and before[-2:] != [want, want]: return want
    choice = {"fast": ["push", "drift", "shake", "pull"], "slow": ["still", "pull", "drift"]}.get(s["pace"], ["drift", "push", "rise", "pull"])
    return rnd.choice([c for c in choice if c not in before[-1:]])


def look(scenes):
    """Light, camera and scene change of every scene, so that the picture follows the story and not a fixed pattern."""
    rnd, moves, loud = random.Random(" ".join(str(s.get("say", ""))[:20] for s in scenes[:8])), [], -9
    extra = {"dust": 0, "scratches": 0, "sparks": 0, "embers": 0}
    for i, s in enumerate(scenes):
        s["fx"] = s.get("fx") if s.get("fx") in FX else ""
        if s["fx"] in extra:                                                          # these get tiring: in at most one scene of eight
            extra[s["fx"]] += 1
            if extra[s["fx"]] > max(2, len(scenes) // 8): s["fx"] = ""
        s["light"] = light_of(s)
        if s["fx"] == "snow" and s["light"] in ("sunny", "golden", "fire"): s["fx"] = ""       # no snow in the sun
        s["camera"] = camera_of(s, rnd, moves); moves.append(s["camera"])
        big = s.get("sfx") in ("impact", "thunder")
        if i == 0: s["cut"] = "cut"
        elif s.get("chapter"): s["cut"] = "black"                                      # a new part starts out of the dark
        elif big and i - loud >= 8: s["cut"] = "flash"; loud = i                       # the white flash only for big moments, far apart
        elif s["pace"] == "slow" or (s["pace"] == "normal" and rnd.random() < .35): s["cut"] = "soft"
        else: s["cut"] = "cut"


def prepare(script):
    """Changes script["scenes"] in place."""
    scenes, legend = script["scenes"], script.get("mode") == "legend"
    day = 0
    for i, s in enumerate(scenes):
        s["pace"] = "fast" if i < OPENING - 1 else s.get("pace") if s.get("pace") in PACES else "normal"
        s["map"] = None if legend else clean_map(s.get("map"))
        n = _number(s.pop("day", None), 1, 9999)
        if n and not legend and i >= OPENING and int(n) > day: s["counter"] = [day, int(n)]; day = int(n)
    look(scenes)
    title = str(script.get("film_title") or "").strip()[:36]
    if title and len(scenes) > OPENING + 5:
        s = scenes[OPENING]; s["titlecard"] = title; s["map"] = None; s["stat"] = ""; s.pop("counter", None)
    items, at = [], []
    for x in script.get("timeline") or [] if not legend and isinstance(script.get("timeline"), list) else []:
        n = _number(x.get("scene"), 1, len(scenes)) if isinstance(x, dict) else None
        when, what = (date(x.get("when")), short(x.get("what"), 22)) if n else ("", "")
        if when and (not at or n - 1 > at[-1]): items.append([when, what]); at.append(int(n) - 1)
        if len(items) == 5: break
    if len(items) >= 3:
        for k, i in enumerate(at):
            s = scenes[i]
            if i > OPENING and i < len(scenes) - 1 and not s["map"]: s["tl"] = {"items": items, "at": k}
    tidy(scenes)
    return script


HOLD = {"fast": 1.7, "normal": 2.5, "slow": 4.5}      # seconds before the framing changes
LEAST = {"fast": 1.2, "normal": 2.0, "slow": 3.2}     # a picture is never shorter than about this, so a short scene uses fewer pictures


def fits(s, seconds):
    """How many different pictures there is time for in this many seconds of the scene."""
    return max(1, int(seconds / LEAST[s.get("pace") if s.get("pace") in HOLD else "normal"]))

def framing(s, b, n):
    """The camera move of cut number b in a scene: [move, direction]. The first cut has the scene's own move, later ones a quieter one."""
    move, rnd = s.get("camera") or "drift", random.Random(f"{s.get('start')}{n}")
    side = 1 if rnd.random() < .5 else -1
    if b and move != "shake": move = {"push": "drift", "pull": "still", "drift": "push", "rise": "drift", "still": "still"}[move] if b % 2 else move
    return [move, side * (-1 if b % 2 else 1)]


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
