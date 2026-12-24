"""Caption timing. Real word times from speech recognition when available (faster-whisper), otherwise a pause-aware estimate.
Everything here is safe: if recognition fails, the estimate is used and the video is still made."""
import re

_MODEL = {}


def whisper_words(path, lang):
    """[(word, start, end)] or [] if faster-whisper is not available."""
    try:
        from faster_whisper import WhisperModel
        if "m" not in _MODEL: _MODEL["m"] = WhisperModel("base", device="cpu", compute_type="int8")
        import subprocess, numpy as np
        # decode the audio ourselves (avoids the 'av' package, whose version caused: open() got an unexpected keyword 'metadata_errors')
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, dtype=np.float32)
        segs, _ = _MODEL["m"].transcribe(audio, language=lang, word_timestamps=True, vad_filter=False, beam_size=1, condition_on_previous_text=False)
        out = [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or []) if w.word.strip()]
        print(f"  speech recognition: {len(out)} words")
        return out
    except Exception as e:
        print("  speech recognition not used:", type(e).__name__, str(e)[:100])
        return []


def weight(word):
    w = len(re.sub(r"\W", "", word, flags=re.UNICODE)) + 1.5
    if word.endswith((",", ";", ":")): w += 2.5
    if word.endswith((".", "?", "!", "…")): w += 5
    return w


def estimate(words, span):
    """Start time (seconds from scene start) of every word, weighted by length and punctuation pauses, inside `span` seconds."""
    ws = [weight(w) for w in words]; tot = sum(ws) or 1.0
    out, acc = [], 0.0
    for w in ws:
        out.append(span * acc / tot); acc += w
    return out


def caption_times(caption, sub, span):
    """caption: text shown on screen. sub: recognised words inside this scene as [(word, start, end)] relative to scene start. span: speaking seconds."""
    words = caption.split()
    n = len(words)
    if n == 0: return []
    if len(sub) >= max(2, n // 3):
        t = [sub[min(int(k * len(sub) / n), len(sub) - 1)][1] for k in range(n)]
    else:
        t = estimate(words, span)
    for i in range(1, n):                      # strictly non-decreasing
        t[i] = max(t[i], t[i - 1])
    return [round(x, 3) for x in t]


def align_chunk(g, d, t0, silences, ww):
    """g: scenes of one audio chunk (need 'say','caption'). d: chunk duration. t0: chunk offset. silences: middles of silences (s).
    ww: recognised words [(word,start,end)] for the chunk or []. Sets start, end and wt on every scene."""
    nw = [max(len(s["say"].split()), 1) for s in g]; tot = sum(nw)
    wts = [sum(weight(w) for w in s["say"].split()) or 1 for s in g]; wtot = sum(wts)
    cum = wcum = 0; last = 0.0
    for j, s in enumerate(g):
        cum += nw[j]; wcum += wts[j]
        if j == len(g) - 1: end = d
        else:
            if len(ww) >= 4:
                k = min(max(round(cum / tot * len(ww)), 1), len(ww) - 1)
                guess, win = (ww[k - 1][2] + ww[k][1]) / 2, 1.2
            else:
                guess, win = d * wcum / wtot, 4.0
            near = [x for x in silences if abs(x - guess) < win and x > last + 1]
            end = min(near, key=lambda x: abs(x - guess)) if near else guess
            end = max(end, last + 0.8)
        sub = [(w, a - last, b - last) for w, a, b in ww if a >= last - 0.05 and a < end]
        speaking = max((end - last) - 0.45, 0.5)
        s["start"], s["end"] = t0 + last, t0 + end
        s["wt"] = caption_times(s.get("caption") or s["say"], sub, speaking)
        last = end
