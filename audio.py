"""Final soundtrack: voice + slow audible music that ducks under the voice + sound effects only where the story needs them."""
import random, subprocess
from pathlib import Path
import sfx


def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def events(scenes):
    ev = []
    for i, s in enumerate(scenes):
        name = (s.get("sfx") or "").strip().lower()
        if name not in sfx.EFFECTS: name = ""
        if not name and i == 0: name = "impact"                       # cold open
        if not name and s.get("chapter") and i > 0: name = "whoosh"   # new chapter
        if name:
            ev.append((max(s["start"] - sfx.LEAD.get(name, 0.3 if name == "whoosh" else 0.0), 0.0), name, sfx.EFFECTS[name][1]))
        elif s.get("map") and i > 0:                                  # a map flies in; all other scene changes are silent
            ev.append((max(s["start"] - 0.3, 0.0), "whoosh", 0.16))
    return ev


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


def mix(scenes, total, out_dir, style, voice="voice.wav", music_level=0.24, mood="", mood_end="", avoid=()):
    out = Path(out_dir)
    music = music_bed(out, style, mood, mood_end, total, turn(scenes, total), avoid)
    ev = events(scenes)
    names = sorted({n for _, n, _ in ev})
    for n in names: sfx.effect(n, out / f"fx_{n}.wav")
    cmd = ["ffmpeg", "-y", "-i", str(out / voice), "-stream_loop", "-1", "-i", str(music)]
    for n in names: cmd += ["-i", str(out / f"fx_{n}.wav")]
    g = f"[0:a]asplit=2[vo][vk];[1:a]volume={music_level}[m0];[m0][vk]sidechaincompress=threshold=0.02:ratio=3.5:attack=20:release=700:makeup=1[md];"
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
        g += "".join(parts) + f"amix=inputs={len(parts)}:normalize=0:duration=longest[fx];"
        mixin += "[fx]"; k = 3
    g += f"{mixin}amix=inputs={k}:duration=first:normalize=0[o]"
    sh(*cmd, "-filter_complex", g, "-map", "[o]", "-t", str(total), "-ac", "2", str(out / "mix.wav"))
    return ev
