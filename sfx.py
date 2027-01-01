"""Original music bed and sound effects, generated here (nobody else owns them). numpy only."""
import wave
from pathlib import Path
import numpy as np

SR = 44100


def _n(sec): return int(sec * SR)
def _t(sec): return np.arange(_n(sec)) / SR


def fnoise(sec, lo, hi, seed=1):
    """Band-limited noise using the FFT."""
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(_n(sec)); X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f < lo) | (f > hi)] = 0
    y = np.fft.irfft(X, len(x))
    return y / (np.abs(y).max() + 1e-9)


def env(sec, attack, release):
    t = _t(sec)
    return np.minimum(t / max(attack, 1e-3), 1) * np.minimum((sec - t) / max(release, 1e-3), 1).clip(0, 1)


def reverb(x, tail=0.5, mix=0.3):
    out = x.copy()
    for d, g in ((0.037, .5), (0.071, .38), (0.113, .26), (0.167, .18)):
        k = int(d * SR)
        out[k:] += x[:-k] * g * mix * 2
    return out


def norm(x, peak=0.9): return x / (np.abs(x).max() + 1e-9) * peak


def whoosh():  t = _t(0.9); return norm(fnoise(.9, 300, 4000, 2) * np.sin(np.pi * t / .9) ** 2)
def impact():
    t = _t(2.2); f = 36 + 90 * np.exp(-t * 14)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
    hit = fnoise(2.2, 60, 900, 3) * np.exp(-t * 18) * 0.6
    return norm(reverb(body + hit, mix=.4))
def riser():
    t = _t(2.6); a = (t / 2.6) ** 2
    s = np.sin(2 * np.pi * np.cumsum(180 + 900 * (t / 2.6) ** 2) / SR) * a * .4 + fnoise(2.6, 800, 6000, 4) * a * .8
    return norm(s * np.minimum((2.6 - t) / .05, 1))
def heartbeat():
    out = np.zeros(_n(3.8))
    for k in range(4):
        for off in (0, .3):
            i = _n(k * .95 + off); t = _t(.22); th = np.sin(2 * np.pi * 58 * t) * np.exp(-t * 22) * (1 if off == 0 else .75)
            out[i:i + len(th)] += th[:len(out) - i]
    return norm(out)
def thunder():
    t = _t(4.0); lfo = .6 + .4 * np.sin(2 * np.pi * 1.3 * t + 1.7)
    return norm(fnoise(4.0, 25, 220, 5) * np.exp(-t * .9) * lfo * np.minimum(t / .08, 1))
def wind():  t = _t(5.0); return norm(fnoise(5.0, 180, 1100, 6) * (.55 + .45 * np.sin(2 * np.pi * .35 * t)) * env(5.0, 1.2, 1.5))
def waves(): t = _t(5.5); return norm(fnoise(5.5, 80, 1400, 7) * (.5 + .5 * np.sin(2 * np.pi * .2 * t - 1)) ** 1.5 * env(5.5, 1, 1.5))
def bell():
    t = _t(3.5); x = sum(a * np.sin(2 * np.pi * 392 * r * t) * np.exp(-t * d) for r, a, d in ((1, 1, 1.1), (2.76, .5, 1.8), (5.4, .3, 2.6), (8.93, .15, 3.5)))
    return norm(reverb(x, mix=.25))
def tick():
    out = np.zeros(_n(3.2))
    for k in range(6):
        i = _n(k * .5); c = fnoise(.03, 1500, 7000, 10 + k) * np.exp(-_t(.03) * 140); out[i:i + len(c)] += c
    return norm(out, .8)
def creak():
    t = _t(1.8); f = 95 + 45 * np.sin(2 * np.pi * 1.1 * t) + 30 * t
    saw = ((np.cumsum(f) / SR) % 1) * 2 - 1
    y = saw * (fnoise(1.8, 20, 60, 11) * .3 + .7) * env(1.8, .15, .5)
    X = np.fft.rfft(y); fr = np.fft.rfftfreq(len(y), 1 / SR); X[(fr < 250) | (fr > 1400)] = 0
    return norm(np.fft.irfft(X, len(y)))


EFFECTS = {"whoosh": (whoosh, .35), "impact": (impact, .9), "riser": (riser, .55), "heartbeat": (heartbeat, .7), "thunder": (thunder, .8),
           "wind": (wind, .5), "waves": (waves, .5), "bell": (bell, .45), "tick": (tick, .5), "creak": (creak, .5)}
# real recordings in sounds/ (see CREDITS.txt there), with their volume
FILES = {"page": 1.26, "map": 1.26, "paper": 1.26, "horses": 1.26, "door": 1.47, "fire": 1.47, "typewriter": 1.16, "steps": 1.26, "snowsteps": 1.26,
         "birds": 1.47, "crickets": 1.47, "cannon": 1.12, "rain": 1.37}
ROOT = Path(__file__).resolve().parent / "sounds"
EFFECTS.update({n: (EFFECTS.get(n, (None,))[0], v) for n, v in FILES.items() if (ROOT / f"{n}.mp3").is_file()})
LEAD = {"riser": 2.4, "impact": 0.1, "thunder": 0.3}      # seconds before the scene start where the sound begins


def save(x, path, sr=SR):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32000).astype("<i2").tobytes())


def effect(name, path):
    """The path of the sound: the recording when there is one, else made here."""
    real = ROOT / f"{name}.mp3"
    if name in FILES and real.is_file(): return real
    fn, _ = EFFECTS[name]; save(fn(), path); return path


def music(path, style=0, seconds=96):
    """Slow, warm and clearly audible: soft pad chords, a low drone, a gentle pulse and a quiet shimmer. Loops."""
    bar = [6.0, 4.5, 4.5, 7.5, 5.0, 5.0][style % 6]
    shift = [0.84, 1.0, 0.94, 0.75, 1.12, 1.06][style % 6]
    prog = [[(220, 261.6, 329.6), (174.6, 220, 261.6), (130.8, 164.8, 196), (196, 246.9, 293.7)],
            [(146.8, 174.6, 220), (116.5, 146.8, 174.6), (174.6, 220, 261.6), (130.8, 164.8, 196)],
            [(164.8, 196, 246.9), (130.8, 164.8, 196), (196, 246.9, 293.7), (146.8, 185, 220)]][[0, 2, 1, 1, 2, 0][style % 6]]
    seg = []
    for chord in prog:
        t = _t(bar); fade = np.minimum(np.minimum(t / 1.6, (bar - t) / 1.6), 1)
        pad = sum(np.sin(2 * np.pi * f * shift * t) + .4 * np.sin(2 * np.pi * f * shift * 2.003 * t) for f in chord) * fade * .35
        drone = np.sin(2 * np.pi * chord[0] * shift * .5 * t) * .55 * fade
        step = bar / 4; k = (t // step).astype(int); u = t - k * step
        notes = np.zeros_like(t)
        for i, f in enumerate(chord): pass
        fk = np.array(chord)[k % 3] * shift * 2
        notes = np.sin(2 * np.pi * fk * u) * np.exp(-2.2 * u) * np.minimum(u * 80, 1) * .55
        shimmer = np.sin(2 * np.pi * chord[2] * shift * 4 * t) * .06 * (.5 + .5 * np.sin(2 * np.pi * .25 * t)) * fade
        pulse = np.zeros_like(t); beat = 1.5
        pk = (t % beat); pulse = np.sin(2 * np.pi * 52 * pk) * np.exp(-pk * 9) * .38 * fade
        seg.append(pad + drone + notes + shimmer + pulse)
    one = np.concatenate(seg); reps = int(np.ceil(seconds / (len(one) / SR)))
    x = np.tile(one, reps)[:_n(seconds)]
    x = reverb(x, mix=.25)
    save(norm(x, .8), path)
    return path
