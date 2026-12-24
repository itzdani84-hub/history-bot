"""Real word timing: Whisper listens to the narration and the known script is aligned to it."""
import difflib, re, unicodedata

def norm(w): return "".join(c for c in unicodedata.normalize("NFC", w.lower()) if unicodedata.category(c)[0] in "LMN" and c != "\u093c")

def transcribe(path, lang, model):
    segments, _ = model.transcribe(str(path), language=lang, word_timestamps=True, vad_filter=False)
    return [(w.word, w.start, w.end) for s in segments for w in s.words]

def align(words, heard, total):
    """Start time for every script word. Matched words use Whisper; the rest are filled in between by length."""
    a, b = [norm(w) for w in words], [norm(h[0]) for h in heard]
    times = [None] * len(words)
    for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(block.size): times[block.a + k] = heard[block.b + k][1]
    matched = sum(t is not None for t in times)
    anchors = [(-1, 0.0)] + [(i, t) for i, t in enumerate(times) if t is not None] + [(len(words), total)]
    for (i, t0), (j, t1) in zip(anchors, anchors[1:]):
        if j - i < 2: continue
        lo = i if i >= 0 else 0
        span = [len(words[k]) + 1 for k in range(lo, j)]
        acc = 0
        for k, size in zip(range(lo, j), span):
            if k > i: times[k] = t0 + (t1 - t0) * acc / sum(span)
            acc += size
    for i in range(1, len(times)): times[i] = max(times[i], times[i - 1])
    return times, matched / max(len(words), 1)

def phrases(caption, say_times, end):
    """Short one-line caption chunks, each word lit when it is spoken."""
    words = caption.split()
    n, m = len(say_times), len(words)
    if not n or not m: return []
    t = [say_times[round(j * (n - 1) / max(m - 1, 1))] for j in range(m)]
    out, cur = [], []
    for j, w in enumerate(words):
        if cur and (len(cur) >= 5 or len(" ".join(x[0] for x in cur) + " " + w) > 30): out.append(cur); cur = []
        cur.append([w, t[j]])
        if re.search(r"[.!?,;:\u0964]$", w) and len(cur) >= 2: out.append(cur); cur = []
    if cur: out.append(cur)
    return [{"t0": p[0][1], "t1": out[i + 1][0][1] if i + 1 < len(out) else end, "words": p} for i, p in enumerate(out)]
