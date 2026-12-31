"""The spoken question at the end of each Short, and where the full story is, in the narrator's own voice.
The questions are said at the very end of the LAST voice recording of the long video, after its last sentence, so no extra voice request is needed.
They are then cut off: the long video never has them. When a cut is not certain, the questions are thrown away and that recording is made again without them,
so the long video is always clean and the Shorts look as they did before (question on screen only)."""
import re, subprocess
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
import shorts

PAUSE = " <long pause> "
MAX_TOTAL = 59.0                       # an Instagram Story may last 60 seconds
LEAD, TAIL = 0.2, 0.5                  # quiet before each line and at the end
TRIM = "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.05"
LONGEST = 6.0                          # both lines together, pauses included; a slow reading is made up to 12 % quicker
WORDS = 10                             # a question with more words is made shorter
FULL = "full"                          # the name of the line about the full story, said once and used in every Short
WHERE = {"en": "Full story in the description.", "hi": "पूरी कहानी डिस्क्रिप्शन में।"}
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def ready(script, channel, brain, count=3):
    """One small text request after the script is finished: a question that is too long is made short, and Hindi gets it in Devanagari for the voice.
    Good English questions stay word for word. If it fails, nothing changes."""
    wanted = [w for w in (script.get("shorts") or [])[:count] if isinstance(w, dict) and str(w.get("question") or "").strip()]
    good = lambda w, q: bool(shorts.question({"shorts": [{**w, "question": q}]}, str(w.get("title") or "")[:80]))
    if not wanted or (channel != "hi" and all(good(w, w["question"]) and len(w["question"].split()) <= WORDS for w in wanted)): return
    try:
        roman = channel == "hi"
        a = brain(f"""These questions are asked at the end of short history videos.
For each one write "short": the same question in at most {WORDS} words and 60 characters, quick to say in 3 seconds, in {"the same simple Roman Urdu/Hindi (Latin letters)" if roman else "simple spoken English"}. First the situation in a few words, then TWO short choices for the viewer joined by the word '{"ya" if roman else "or"}'. It must contain the word '{"aap" if roman else "you"}' and end with a question mark. It must sound natural when a person says it aloud: whole, correct words, never like a headline.
{"Like: Toofan mein aap jahaz par rukte ya kashti lete?" if roman else "Like: Storm coming: would you stay aboard, or take the boat?"}
Keep the meaning and add no new facts. If a question already has at most {WORDS} words, copy it exactly. Never use the words comment, like, share, yes or no.
{'Also write "say": exactly the words of "short", in Devanagari letters, for the voice.' if roman else ''}
Return JSON: {{"questions": [{{"n": number, "short": "..."{', "say": "..."' if roman else ''}}}]}}

""" + "\n".join(f"{n}. {w['question']}" for n, w in enumerate(wanted, 1)))
        for x in (a[0] if isinstance(a, list) else a)["questions"]:
            n = int(x["n"]) - 1
            if not 0 <= n < len(wanted): continue
            w, short = wanted[n], " ".join(str(x.get("short") or "").split())
            if roman and good(w, short): w["question"], w["question_say"] = short, str(x.get("say") or "")      # the card and the voice say the same words
            elif (not good(w, w["question"]) or len(w["question"].split()) > WORDS) and good(w, short) and len(short) < len(w["question"]): print("question made shorter:", w["question"], "->", short); w["question"] = short
    except Exception as e: print("questions stay as they are:", repr(e)[:150])


def spoken(script, channel, count=3):
    """[(title of the Short, the words to say)] for the Shorts whose question is good. Hindi needs the same question in Devanagari letters."""
    out = []
    for w in (script.get("shorts") or [])[:count]:
        if not isinstance(w, dict): continue
        title = str(w.get("title") or "")[:80]; q = shorts.question(script, title)
        if not q: continue
        say = q
        if channel == "hi":
            say = " ".join(str(w.get("question_say") or "").split())
            letters = [c for c in say if c.isalpha() or DEVANAGARI.match(c)]
            same_length = .6 <= len(say.split()) / max(len(q.split()), 1) <= 1.6
            if not letters or sum(bool(DEVANAGARI.match(c)) for c in letters) < .95 * len(letters) or not say.endswith(("?", "؟")) or not same_length or len(say) > 130:
                print("spoken question not used:", say[:80]); continue
        if re.search(r"[<>\[\]{}*_#]", say): continue
        out.append((title, say))
    return out + ([(FULL, WHERE[channel])] if count else [])


# speech recognition often writes the Hindi voice in Urdu letters, so both alphabets are compared by their consonant sounds
SOUND = {c: k for k, group in {"k": "कखکكخق", "g": "गघگغ", "c": "चछچ", "j": "जझجزذضظژ", "t": "टठतथتٹطۃ", "d": "डढदधدڈ", "n": "ङञणनंँنں", "p": "पफپف", "b": "बभب",
                               "m": "मم", "r": "रرڑ", "l": "लل", "s": "शषसسشصث"}.items() for c in group}


def plain(text):
    text = str(text).lower()
    if not re.search(r"[\u0600-\u06ff\u0900-\u097f]", text): return re.sub(r"[^\w]", "", text)
    text = re.sub("[ड\u0922]\u093c|[\u095c\u095d]", "र", text).replace("\u095b", "ज").replace("\u095e", "फ")
    return "".join(SOUND.get(c, c if c.isascii() and c.isalnum() else "") for c in text)


def alike(a, b): return SequenceMatcher(None, plain(a), plain(b), autojunk=False).ratio()


def silences(path, floor=-35, least=0.3):
    log = subprocess.run(["ffmpeg", "-i", str(path), "-af", f"silencedetect=noise={floor}dB:d={least}", "-f", "null", "-"], capture_output=True, text=True).stderr
    return [(float(a), float(b)) for a, b in zip(re.findall(r"silence_start: ([\d.]+)", log), re.findall(r"silence_end: ([\d.]+)", log))]


def find_cuts(words, quiet, length, last_line, texts, least=0.6):
    """The pauses [(start, end)] before each question, or None when it is not certain. words = recognised [(word, start, end)]."""
    n = len(texts)
    if len(words) < 8: return None
    tail = sum(len(t.split()) for t in texts)
    from_ = length - max(tail / 1.3 + 3 * n, 15)                       # only the end of the recording is searched
    gaps = [g for g in quiet if g[0] > max(from_, 1) and g[1] < length - 1][-18:]
    text = lambda a, b: " ".join(w for w, x, y in words if a <= (x + y) / 2 < b)
    piece = {}
    def score(k, a, b):
        if (k, a, b) not in piece: piece[k, a, b] = alike(text(a, b), texts[k])
        return piece[k, a, b]
    best = (0, None)
    for c in combinations(gaps, n):
        ends = [g[0] for g in c[1:]] + [length]
        s = [score(k, c[k][1] - .05, ends[k] + .05) for k in range(n)]
        if min(s) > best[0] or (best[1] and min(s) == best[0] and sum(s) > sum(best[2])): best = (min(s), c, s)
    if not best[1]: return None
    cuts, first = best[1], best[1][0]
    want = last_line.split()[-7:]                                         # the story's last words must be complete and right before the first cut
    before = [w for w, x, y in words if (x + y) / 2 < first[0] + .05][-len(want):]
    end_ok = alike(" ".join(before), " ".join(want))
    print("spoken questions: match", [round(x, 2) for x in best[2]], "story end", round(end_ok, 2), "pauses", [round(b - a, 2) for a, b in cuts])
    return cuts if best[0] >= least and end_ok >= least else None


def split(path, last_line, asks, channel, words=None):
    """Cuts the questions off the end of `path` and saves them as out/ask0.wav, ask1.wav... Returns {title: file}, or None if nothing was changed."""
    import align
    path = Path(path)
    length = seconds(path)
    cuts = find_cuts(words if words is not None else align.whisper_words(path, channel), silences(path), length, last_line, [t for _, t in asks], .6 if channel == "en" else .5)
    if not cuts: return None
    files, ends = {}, [g[0] for g in cuts[1:]] + [length]
    for k, (title, _) in enumerate(asks):
        a, b = max(cuts[k][1] - .08, 0), min(ends[k] + .12, length)
        if not 1.2 <= b - a <= 12: return None
        f = path.with_name(f"ask{k}.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(path), "-af", TRIM + ",afade=t=in:d=0.02,areverse," + TRIM + ",afade=t=in:d=0.05,areverse", "-ar", "44100", "-ac", "2", str(f)], check=True)
        if seconds(f) < 1: return None
        files[title] = f
    clean = path.with_name(path.stem + "_clean.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-t", f"{cuts[0][0] + .25:.3f}", str(clean)], check=True)
    clean.replace(path)                                                   # last step: only now the long video's voice changes
    return files


def rough(path, before, asks, channel="en"):
    """Last resort, when the questions could not be cut with certainty and a new recording is not possible either: the recording ends at the most
    likely pause. before = all lines of the story in this recording. A little of a question may stay, but the story is not cut short."""
    import align
    path = Path(path); length = seconds(path); quiet = silences(path)
    n, tail = len(" ".join(before).split()), sum(len(t.split()) + 2 for _, t in asks)
    guess = length * n / (n + tail)
    best = find_cuts(align.whisper_words(path, channel), quiet, length, before[-1], [t for _, t in asks], .35)
    later = [g for g in quiet if g[0] > guess - .5]
    cut = min(best[0][0] if best else later[0][0] if later else length, length - .25) + .25
    clean = path.with_name(path.stem + "_clean.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-t", f"{cut:.3f}", str(clean)], check=True); clean.replace(path)


def seconds(path): return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout)


def fitting(start, end, voices):
    """The recordings that fit into this Short, most important first: the question, then where the full story is."""
    keep, total = [], end - start + TAIL
    for v in voices:
        total += LEAD + seconds(v)
        if total > MAX_TOTAL: break
        keep.append(v)
    return keep


def sound(out, start, end, voices):
    """The Short's sound: its part of the long video, then the voices one after the other over the same music, quieter. Returns (file, extra seconds)."""
    out = Path(out)
    ask = out / (Path(voices[0]).stem + f"_{start:.0f}_say.wav")
    n = len(voices)
    speech = sum(seconds(v) for v in voices)
    quick = min(max(speech / (LONGEST - TAIL - n * LEAD), 1), 1.12)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *[x for v in voices for x in ("-i", str(v))], "-filter_complex",
                    "".join(f"[{i}:a]adelay={int(LEAD * 1000) if i else 0}:all=1[a{i}];" for i in range(n)) + "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,atempo={quick:.3f}[o]", "-map", "[o]", str(ask)], check=True)
    more = LEAD + seconds(ask) + TAIL
    f = out / (ask.stem + "_mix.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(out / "mix.wav"),
                    "-stream_loop", "-1", "-i", str(out / "music.wav"), "-i", str(ask), "-filter_complex",
                    f"[0:a]aresample=44100,aformat=channel_layouts=stereo[a];[1:a]atrim=start={end:.3f}:duration={more:.3f},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=stereo,volume=0.10[m];"
                    f"[2:a]adelay={int(LEAD * 1000)}:all=1,apad[v];[m][v]amix=inputs=2:duration=first:normalize=0[b];[a][b]concat=n=2:v=0:a=1[o]",
                    "-map", "[o]", str(f)], check=True)
    return f, more
