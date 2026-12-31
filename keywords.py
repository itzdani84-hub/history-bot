"""Keywords for SEO only: they never choose the topics. The SEO writer gets the real searches for the title, description, tags and
thumbnail words (gather), and what it did not use is added behind its own tags, which all stay (extra).
Three sources: what people type into YouTube and Google (free search suggestions, no key), the words people really used to find this
channel (YouTube Analytics), and ideas from the AI. Everything found is kept in keywords_<channel>.json. Nothing here can stop a run."""
import datetime, json, re
from pathlib import Path
import requests
import seo

URL = "https://suggestqueries.google.com/complete/search"
ROOM = 480                  # YouTube allows 500 characters of tags, and counts 2 more for every tag with a space in it
MOST = 8                    # extra tags at most
KEEP = 400                  # stories kept in the file
# Searches for something else: films, series, holidays, other languages, other channels' words. Such tags would mislead viewers, which YouTube forbids.
WRONG = re.compile(r"\b(movies?|films?|trailer|songs?|lyrics|cast|netflix|loki|episodes?|season|games?|gta|roblox|minecraft|lego|tours?|hike|hotels?|tickets?|boat|books?|pdf|ppt|essay|wikipedia|wiki|reddit|quora|"
                   r"buzzfeed|reaction|edit|status|download|live|tamil|telugu|malayalam|kannada|bengali|bangla|marathi|punjabi|gujarati|bod(?:y|ies)|autopsy|gore|near me|solved|breaking news|crime tak|where are they now|case study|name|map)\b|मूवी|फिल्म", re.I)
SMALL = {"the", "of", "and", "in", "on", "at", "a", "an", "to", "for", "disaster", "accident", "incident", "war", "flight", "operation", "murder", "case", "history", "death", "great", "street"}


def words(t): return re.findall(r"\w+", t.lower())


def suggestions(q, youtube, country, lang):
    r = requests.get(URL, timeout=15, params={"client": "firefox", "ie": "utf-8", "oe": "utf-8", "hl": lang, "gl": country, "q": q, **({"ds": "yt"} if youtube else {})})
    r.raise_for_status()
    return [re.sub(r"\s+", " ", str(x)).strip().lower() for x in r.json()[1]]


def searched(topic, lang):
    """{"youtube": [...], "google": [...]}: what people type, most common first."""
    name = re.sub(r"\s*\(.*?\)", "", topic).strip()
    short = " ".join(w for w in name.split() if w.lower() not in SMALL)
    asks = [(name, 1), (name, 0)] + ([(short, 1), (short, 0)] if short and short != name else []) + [(f"{name} documentary", 1), (f"what happened {name}", 1)] + ([(f"{name} in hindi", 1), (f"{name} story", 1)] if lang == "hi" else [(f"{name} explained", 1), (f"why {name}", 1)])
    found, failed = {"youtube": [], "google": []}, 0
    for q, yt in asks:
        try: got = suggestions(q, yt, "IN" if lang == "hi" else "US", "hi" if lang == "hi" else "en")
        except Exception as e: failed += 1; print("search suggestions not read:", type(e).__name__); got = []
        if failed > 1 and not any(found.values()): break
        found["youtube" if yt else "google"] += [x for x in got if x not in found["youtube"] + found["google"]]
    return found


def fits(phrase, topic, lang):
    """A search for this very story, not for a film, a holiday or another language."""
    main = [w for w in words(re.sub(r"\(.*?\)", "", topic)) if w not in SMALL and (len(w) > 2 or w.isdigit())] or words(topic)
    return (3 <= len(phrase) <= 60 and sum(w in words(phrase) for w in main) >= min(2, len(main)) and (len(main) < 3 or main[-1] in words(phrase)) and not WRONG.search(phrase) and not seo.BAD.search(phrase)
            and not (lang != "hi" and re.search(r"\b(hindi|urdu)\b", phrase, re.I)))


def ask_ai(gemini, topic, title, tags, found, ours, lang):
    """The AI adds its own ideas and one sentence for the description."""
    a = gemini(f"""A YouTube documentary titled "{title}" about "{topic}" ({'Hindi/Urdu audience, spoken in Hindi' if lang == 'hi' else 'English audience worldwide'}) already has these tags: {tags}
People really search for: {found}
Words that already brought viewers to this channel: {ours or 'not known yet'}
1. "ideas": 12 more search phrases for exactly this story, the way real people type them: names, places, years, questions, simple words, common misspellings{', some in Roman Hinglish' if lang == 'hi' else ''}. Each 2 to 5 words and under 30 characters. True to the documentary. Nothing about films, series, songs, tourism or other channels, no graphic words, none of the tags above.
2. "line": one natural sentence for the video description, 12 to 30 words, in {'simple Roman Hinglish (Latin letters)' if lang == 'hi' else 'English'}, that uses 2 or 3 of the most searched phrases and is correct for this story. Not a list of keywords, no links, no hashtags.
3. "drop": from the real searches above, those that are about something else than this story: another person or place with the same name, a film or its characters, slang, nonsense, or anything untrue for it.
Return JSON: {{"ideas": ["..."], "line": "...", "drop": ["..."]}}""")
    if isinstance(a, list): a = a[0]
    if {"ideas", "line", "drop"} & {str(x).strip().lower() for x in a.get("ideas") or []}: raise ValueError("the answer was mixed up")      # its own labels came back as ideas
    line = re.sub(r"\s+", " ", str(a.get("line") or "")).strip()
    if not 40 <= len(line) <= 260 or seo.BAD.search(line) or re.search(r"https?:|#|<|>", line) or line.count(",") > 4: line = ""
    return [re.sub(r"\s+", " ", re.sub(r"[<>#,\"]", "", str(x))).strip().lower() for x in a.get("ideas") or []], line, {str(x).strip().lower() for x in a.get("drop") or []}


def size(tags): return sum(len(t) + (2 if " " in t else 0) + 1 for t in tags)


def choose(tags, lists):
    """New tags that still fit, taking turns between the sources. A phrase with the same words as one already there adds nothing."""
    have, out = {frozenset(words(t)) for t in tags}, []
    queue = [x for group in zip(*[l + [None] * (20 - len(l[:20])) for l in (l[:20] for l in lists)]) for x in group if x]
    for t in queue:
        k = frozenset(words(t))
        if len(out) < MOST and len(t) <= 40 and k not in have and size(tags + out + [t]) <= ROOM: out.append(t); have.add(k)
    return out


def file(channel): return Path(f"keywords_{channel}.json")


def load(channel):
    try: d = json.loads(file(channel).read_text())
    except Exception: d = {}
    return {"found_us": d.get("found_us") or {}, "days": d.get("days") or [], "first_seen": d.get("first_seen") or {}, "stories": d.get("stories") or []}


def save(channel, d):
    d["stories"], d["days"] = d["stories"][-KEEP:], d["days"][-60:]
    d["first_seen"] = dict(sorted(d["first_seen"].items(), key=lambda x: x[1])[-5000:])
    file(channel).write_text(json.dumps(d, ensure_ascii=False, indent=1))


def found_us(analytics, channel):
    """The words people typed into YouTube before they opened one of our videos."""
    try:
        r = analytics.reports().query(ids="channel==MINE", startDate="2020-01-01", endDate=datetime.date.today().isoformat(), metrics="views", dimensions="insightTrafficSourceDetail",
                                      filters="insightTrafficSourceType==YT_SEARCH", sort="-views", maxResults=25).execute().get("rows") or []
        d = load(channel); d["found_us"] = {str(k): int(v) for k, v in r}; save(channel, d)
        print(f"KEYWORDS: {len(r)} searches have brought viewers so far" + (": " + ", ".join(str(k) for k, _ in r[:5]) if r else ""))
    except Exception as e: print("search words not read:", str(e)[:160])


SUBJECTS = ["unsolved mystery", "history documentary", "plane crash", "shipwreck", "survival story", "lost city", "bank heist", "prison escape", "disappearance of",
            "ancient civilization", "expedition disaster", "spy story", "volcano eruption", "train disaster"]


def daily(channel):
    """Today's searches in our kinds of story: the words people use now, for titles and descriptions. Every subject is asked plainly and once more with a letter that changes
    each day, so new searches keep coming in. Returns the ones never seen before first."""
    try:
        d, today = load(channel), datetime.date.today()
        if d["days"] and d["days"][-1]["date"] == today.isoformat(): return d["days"][-1]["new"] + d["days"][-1]["seen"]
        found, failed = [], 0
        for n, s in enumerate(SUBJECTS):
            for q in (s, f"{s} {chr(97 + (today.toordinal() + 5 * n) % 26)}"):
                if failed > 2: break
                try: found += [x for x in suggestions(q, True, "IN" if channel == "hi" else "US", "hi" if channel == "hi" else "en")]
                except Exception as e: failed += 1; print("daily searches:", type(e).__name__)
        found = [x for x in dict.fromkeys(found) if 8 <= len(x) <= 70 and x not in SUBJECTS and not WRONG.search(x) and not seo.BAD.search(x)]
        new = [x for x in found if x not in d["first_seen"]]
        for x in new: d["first_seen"][x] = today.isoformat()
        seen = [x for x in found if x not in new]
        if found: d["days"].append({"date": today.isoformat(), "new": new, "seen": seen}); save(channel, d)
        print(f"DAILY SEARCHES: {len(found)} found, {len(new)} never seen before" + (": " + ", ".join(new[:6]) if new else ""))
        return new + seen
    except Exception as e: print("daily searches skipped:", repr(e)[:160]); return []


def gather(channel, topic):
    """The real searches for one story, the words that already brought viewers here, and today's searches. Never raises."""
    try:
        d = load(channel); found = searched(topic, channel)
        out = {k: [x for x in v if fits(x, topic, channel)] for k, v in found.items()}
        out["ours"], out["day"] = list(d["found_us"])[:15], daily(channel)[:50]
        print(f"KEYWORDS: {len(out['youtube'])} searches from YouTube and {len(out['google'])} from Google for this story")
        return out
    except Exception as e: print("search words skipped:", repr(e)[:160]); return {"youtube": [], "google": [], "ours": [], "day": []}


def extra(gemini, channel, topic, title, tags, good):
    """(extra tags for the long video, extra tags for its Shorts, one more sentence for the description or "")."""
    try:
        d = load(channel)
        ours = [x for x in d["found_us"] if fits(x, topic, channel)]
        ideas, line, drop = [], "", None
        for _ in range(2):
            try: ideas, line, drop = ask_ai(gemini, topic, title, tags, (good["youtube"] + good["google"])[:30], list(d["found_us"])[:15], channel); break
            except Exception as e: print("keyword ideas skipped:", repr(e)[:120])
        if drop is None: good, drop = {k: good.get(k, [])[:2] for k in ("youtube", "google")}, set()      # nobody checked them: only the most typed ones
        about = set(words(" ".join([topic, title, *map(str, tags)]))) - SMALL
        ideas = [x for x in ideas if len(words(x)) > 1 and about & set(words(x))]
        ideas = [x for x in ideas if 3 <= len(x) <= 30 and not WRONG.search(x) and not seo.BAD.search(x)]
        good = {k: [x for x in good.get(k, []) if x not in drop] for k in ("youtube", "google")}
        lists = [ours, good["youtube"], good["google"], ideas]
        new, short = choose(tags, lists), choose(tags[:15], lists)          # Shorts use the first 15 tags, so they have more room
        d["stories"].append({"date": datetime.date.today().isoformat(), "topic": topic, "title": title, "tags": tags, "added": new, "added_shorts": short, "line": line, "youtube": good["youtube"], "google": good["google"], "ai": ideas})
        save(channel, d)
        print(f"KEYWORDS: {len(ideas)} more ideas from the AI; added to the tags: {', '.join(new) or 'none, the tags are full'}; to the Shorts: {', '.join(short) or 'none'}")
        return new, short, line
    except Exception as e: print("extra keywords skipped:", repr(e)[:160]); return [], [], ""
