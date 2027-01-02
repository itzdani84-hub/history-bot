"""Final soundtrack: voice + slow audible music that ducks under the voice + sound effects only where the story needs them."""
import random, re, subprocess
from pathlib import Path
import sfx


def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout


# A sound that fits what is seen, and the years in which it existed
FITS = [("cannon", r"cannons?|artillery|cannon fire", 1350, 1950), 
        
        ("typewriter", r"typewriters?|typing", 1875, 1990), ("horses", r"horses?|carriages?|cavalry|horse-drawn", -3000, 1930),
        ("snowsteps", r"(?:walk|trudg|march|trek|climb|stumbl)\w* .{0,40}snow\w*|footprints in the snow", -9999, 2100), ("fire", r"fireplace|campfire|bonfire|torch(?:es|light|lit)?|flames|burning|hearth", -9999, 2100),
        ("rain", r"rain|rainy|raining|downpour|drizzle", -9999, 2100), ("waves", r"waves|rough sea|stormy sea|open sea|shore|beach|ocean", -9999, 2100),
        ("thunder", r"thunder\w*|lightning", -9999, 2100), ("wind", r"blizzard|howling wind|windswept|snowstorm|icy plain|desert dunes", -9999, 2100),
        ("crickets", r"(?:night|moonlit|midnight).{0,50}(?:forest|field|garden|village|jungle)|(?:forest|field|garden|village|jungle).{0,50}(?:night|midnight|moonlit)", -9999, 2100),
        ("birds", r"(?:sunny|morning|spring|summer).{0,50}(?:garden|forest|park|meadow|orchard|field)|(?:garden|forest|park|meadow|orchard|field).{0,50}(?:sunny|morning|spring|summer|sunlight)", -9999, 2100),
        ("steps", r"(?:walk|pac|hurr|run|strid)\w* .{0,40}(?:corridor|hallway|stairs|staircase|tunnel)", -9999, 2100), ("door", r"(?:open|clos|slam|lock|knock)\w* .{0,25}doors?", -9999, 2100),
        ("bell", r"church bells?|bell tower|ringing bell", 600, 2100), ("paper", r"(?:read|open|unfold|hold|sign|writ)\w* .{0,30}(?:letters?|papers?|documents?|newspapers?)", -2000, 2100),
        ("page", r"(?:old|open|leather|dusty) .{0,20}books?|turning pages|diary|journal", 300, 2100), ("tick", r"clocks?|pocket watch", 1400, 2100)]
YEARS = {n: (a, b) for n, _, a, b in FITS}
CHAPTER = ("page", "whoosh", "bell", "paper")      # a new chapter and a map take turns, so that no sound becomes a habit
MAP = ("map", "page", "paper")
MOST = {"whoosh": 2, "map": 4}                     # every other sound at most 3 times in a video


def year_of(s):
    m = re.search(r"-?\d{1,4}", str(s.get("year") if s.get("year") is not None else "")); return int(m.group()) if m else None


def possible(name, s):
    """False for a sound that did not exist in the year of the scene (a typewriter in 1700). An unknown year allows only the old ones."""
    a, b = YEARS.get(name, (-9999, 2100)); y = year_of(s)
    return a <= y <= b if y is not None else (a <= 300 and b >= 2100)


def fitting(s):
    text = f"{s.get('place') or ''}. {(s.get('images') or [''])[0] if isinstance(s.get('images'), list) else ''}"
    return [n for n, rx, _, _ in FITS if n in sfx.EFFECTS and possible(n, s) and re.search(rf"\b(?:{rx})\b", text, re.I)]


def events(scenes):
    """One sound for a scene at most: the writer's choice, a new chapter, a map, then quiet stretches get the sound of the place. Nothing repeats too soon."""
    got = {}                                                          # scene number: (name, volume)
    def free(n, i, space=75):
        mine = [scenes[k]["start"] for k, v in got.items() if v[0] == n]
        return n in sfx.EFFECTS and len(mine) < MOST.get(n, 3) and all(abs(t - scenes[i]["start"]) >= space for t in mine)
    for i, s in enumerate(scenes):
        name = str(s.get("sfx") or "").strip().lower()
        if name not in sfx.EFFECTS or not possible(name, s): name = ""
        if i == 0: got[i] = (name or "impact", None); continue        # cold open
        if name and not free(name, i): name = ""
        quiet = None
        if not name and s.get("chapter"): k = sum(bool(x.get("chapter")) for x in scenes[:i]) % len(CHAPTER); name = next((n for n in (*fitting(s), *CHAPTER[k:], *CHAPTER[:k]) if possible(n, s) and free(n, i)), "")
        elif not name and s.get("map"):
            name = next((n for n in MAP if free(n, i, 20)), ""); quiet = .9
        elif not name and s.get("sfx"): name = next((n for n in fitting(s) if free(n, i)), "")       # instead of a choice that came too often
        if name: got[i] = (name, quiet)
    for i, s in enumerate(scenes[:-1]):                               # the quiet stretches, but never into grief or silence
        if i in got or s.get("map") or s.get("camera") == "still": continue
        if any(abs(scenes[k]["start"] - s["start"]) < 11 for k in got): continue
        name = next((n for n in fitting(s) if free(n, i)), "")
        if name: got[i] = (name, sfx.EFFECTS[name][1] * .8)
    return [(max(scenes[i]["start"] - sfx.LEAD.get(n, 0.3 if n in ("whoosh", "map", "page", "paper") else 0.0), 0.0), n, v if v is not None else sfx.EFFECTS[n][1])
            for i, (n, v) in sorted(got.items())]


MOODS = ("dark", "epic", "sad", "mystery")


USED = []                          # the tracks of this video, saved with it so that the next videos take others


def pick_track(mood, root="music", avoid=()):
    """A real track from music/<mood>/, else any track in music/, else None. Tracks in `avoid` are only used when nothing else is left."""
    ok = lambda p: p.is_file() and p.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg", ".flac")
    every = sorted(p for p in Path(root).rglob("*") if ok(p))
    mine = [p for p in every if mood in MOODS and p.parent.name == mood]
    for group in ([p for p in mine if p.name not in avoid], [p for p in every if p.name not in avoid] if mine else [], mine, every):
        if group: return random.choice(group)
    return None


def turn(scenes, total):
    """Where the music changes: at the new chapter nearest to 55 % of the video."""
    marks = [s["start"] for s in scenes if s.get("chapter") and .4 * total < s["start"] < .75 * total]
    return min(marks, key=lambda t: abs(t - .55 * total)) if marks else .55 * total


def music_bed(out, style, mood, mood_end="", total=0, change=0, avoid=()):
    first = pick_track(mood, avoid=avoid)
    if first:
        second = pick_track(mood_end if mood_end in MOODS and mood_end != mood else "", avoid=[*avoid, first.name]) if total > 240 else None
        for tracks in ([first, second] if second and second != first else [first], [first]):
            try:
                level = "loudnorm=I=-18:TP=-2,aresample=44100,aformat=channel_layouts=stereo"
                if len(tracks) == 2:                             # the second track rises while the first one fades
                    sh("ffmpeg", "-y", "-stream_loop", "-1", "-t", f"{change + 3:.2f}", "-i", str(first), "-stream_loop", "-1", "-t", f"{total - change + 3:.2f}", "-i", str(second),
                       "-filter_complex", f"[0:a]{level}[a];[1:a]{level}[b];[a][b]acrossfade=d=5:c1=tri:c2=tri[o]", "-map", "[o]", str(out / "music.wav"))
                else: sh("ffmpeg", "-y", "-i", str(first), "-vn", "-af", level, str(out / "music.wav"))
                USED[:] = [p.name for p in tracks]
                print("MUSIC:", " then ".join(map(str, tracks)), f"(changes at {change:.0f} s)" if len(tracks) == 2 else ""); return out / "music.wav"
            except Exception as e: print("music file skipped:", tracks[-1], type(e).__name__)
    print("MUSIC: computer-made (add files to the music folder to use real music)")
    return sfx.music(out / "music.wav", style)


LOUD = {"impact": -23, "thunder": -26, "cannon": -28, "rain": -32, "heartbeat": -28, "tick": -29}          # the loudest moment of a sound in dB; the narrator speaks at about -12
NORMAL = -26

def even(path, name, volume):
    """The volume that gives this sound the same loudness as all others, so that none of them covers the voice."""
    import numpy as np
    try:
        x = np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], check=True, capture_output=True).stdout, "<f4")
        p = np.convolve(x.astype(float) ** 2, np.ones(1600) / 1600, "same").max() ** .5
        return min(10 ** (LOUD.get(name, NORMAL) / 20) / p, 3) * volume / sfx.EFFECTS[name][1]
    except Exception as e: print("loudness not measured:", name, type(e).__name__); return volume * .3


def mix(scenes, total, out_dir, style, voice="voice.wav", music_level=0.24, mood="", mood_end="", avoid=()):
    out = Path(out_dir)
    music = music_bed(out, style, mood, mood_end, total, turn(scenes, total), avoid)
    ev = events(scenes)
    names = sorted({n for _, n, _ in ev})
    files = {n: sfx.effect(n, out / f"fx_{n}.wav") for n in names}
    base = {n: even(files[n], n, sfx.EFFECTS[n][1]) for n in names}
    ev = [(t, n, round(base[n] * v / sfx.EFFECTS[n][1], 4)) for t, n, v in ev]
    cmd = ["ffmpeg", "-y", "-i", str(out / voice), "-stream_loop", "-1", "-i", str(music)]
    for n in names: cmd += ["-i", str(files[n])]
    g = f"[0:a]asplit=3[vo][vk][vf];[1:a]volume={music_level}[m0];[m0][vk]sidechaincompress=threshold=0.02:ratio=3.5:attack=20:release=700:makeup=1[md];"
    mixin = "[vo][md]"; k = 2
    if ev:
        uses = {n: [e for e in ev if e[1] == n] for n in names}
        parts = []
        for idx, n in enumerate(names):
            u = uses[n]; src = f"[{idx + 2}:a]"
            if len(u) > 1:
                g += f"{src}asplit={len(u)}" + "".join(f"[s{idx}_{j}]" for j in range(len(u))) + ";"
            for j, (t, _, gain) in enumerate(u):
                lab = f"[s{idx}_{j}]" if len(u) > 1 else src
                g += f"{lab}adelay={int(t * 1000)}:all=1,volume={gain}[d{idx}_{j}];"
                parts.append(f"[d{idx}_{j}]")
        g += "".join(parts) + f"amix=inputs={len(parts)}:normalize=0:duration=longest[f0];[f0][vf]sidechaincompress=threshold=0.05:ratio=2.5:attack=15:release=400:makeup=1[fx];"   # quieter while he speaks
        mixin += "[fx]"; k = 3
    else: g = g.replace("asplit=3[vo][vk][vf]", "asplit=2[vo][vk]")
    g += f"{mixin}amix=inputs={k}:duration=first:normalize=0[o]"
    sh(*cmd, "-filter_complex", g, "-map", "[o]", "-t", str(total), "-ac", "2", str(out / "mix.wav"))
    return ev
