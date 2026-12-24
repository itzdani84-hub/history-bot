"""Final soundtrack: voice + slow audible music that ducks under the voice + sound effects only where the story needs them."""
import subprocess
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
    return ev


def mix(scenes, total, out_dir, style, voice="voice.wav", music_level=0.24):
    out = Path(out_dir)
    music = sfx.music(out / "music.wav", style)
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
