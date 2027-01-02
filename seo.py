"""Researched SEO: title, description, tags and hashtags. Step 1 researches what people really search and which titles
already win (Google Search grounding, optional). Step 2 writes everything from that research. Always has a safe fallback.
Never mentions sources, Wikipedia, Pixabay or AI tools in the public text."""
import re

BAD = re.compile(r"pixabay|wikipedia|wikimedia|source:|sources:|ai[- ]generated|illustrative footage|public domain", re.I)


def research_prompt(topic, lang_note):
    return f"""Use Google Search. I am publishing a YouTube video (about 15 minutes, {lang_note}) on this true story: "{topic}".
Research and report in plain text, compactly:
1. The 12 phrases people actually type into YouTube/Google about this story (search suggestions, "people also ask"), most searched first.
2. The 6 best-performing existing YouTube video titles about it, with their approximate views, and what makes them click-worthy.
3. 8 hashtags that are used and trending for this topic.
4. 3 things viewers are most curious about (the questions the video must answer).
No fluff."""


def searches_text(found):
    """The real searches for the writer. Empty when none were read."""
    if not found or not (found.get("youtube") or found.get("google")): return ""
    return f"""
REAL SEARCHES people type today, most common first. These matter most:
YouTube: {found.get("youtube", [])[:25]}
Google: {found.get("google", [])[:20]}
Searches that already brought viewers to this channel: {found.get("ours") or "not known yet"}
Words people use today for this kind of video (only a hint for wording in the title; never put these phrases into the description): {found.get("day", [])[:40]}
Leave out any search that is about something else than this story."""


def numbers(text):
    """Every number, also when written with Hindi digits: 2,071 and २०७१ are both 2071."""
    return {str(int(n)) for n in re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", text or ""))}


MONTHS = {m: n for n, l in enumerate(("january jan janvary", "february feb farvari", "march", "april", "may", "june jun", "july jul", "august aug agast", "september sept sep sitambar", "october oct oktober aktubar", "november nov navambar", "december dec disambar"), 1) for m in l.split()}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))


def dates(text):
    """Every day with its month, as 'day/month': 31 October, October 31st and 31 Oct are all '31/10'."""
    t = str(text or "").lower()
    return ({f"{int(d)}/{MONTHS[m]}" for d, m in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_M})\b", t)}
            | {f"{int(d)}/{MONTHS[m]}" for m, d in re.findall(rf"\b({_M})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\d)", t)})


def true_numbers(text, facts):
    """False when the text has a number of two or more digits, or a day with its month, that the story never has. Without facts nothing can be checked."""
    return not facts or (all(len(n) < 2 or n in facts for n in numbers(text)) and dates(text) <= set(facts))


ABBR = re.compile(r"(?:\b[A-Z]|\b(?:Mr|Mrs|Ms|Dr|St|Lt|Col|Gen|Capt|Sgt|Jr|Sr|Prof|No|vs|approx|c))\.$")


def sentences(line):
    """The sentences of one line. "U.S. history", "Jack D. Gillum" and "Dr. Lee" are not ends of sentences."""
    out = []
    for x in re.split(r"(?<=[.!?।])\s+", str(line or "").strip()):
        if out and ABBR.search(out[-1]): out[-1] += " " + x
        elif x: out.append(x)
    return out


def evidence(source, text, limit=8000):
    """The parts of the article needed to check a text: its beginning, and every sentence with a name from the text."""
    source = re.sub(r"\s+", " ", source or "")
    head = min(3000, limit // 2)
    lead, rest = source[:head], sentences(source[head:])
    names = {w for w in re.findall(r"\b[A-Z][a-z]{3,}", text) if w.lower() not in MONTHS}
    common = {w for w in names if sum(w in x for x in rest) > 25}                     # the main name is everywhere and proves nothing
    room, out = limit - len(lead), []
    for x in sorted(rest, key=lambda x: -sum(w in x for w in names - common)):
        if not any(w in x for w in names - common) or room < len(x): break
        out.append(x); room -= len(x) + 1
    return lead + "\n" + "\n".join(x for x in rest if x in out)


def told(script, limit):
    """What the video says, short enough for the checker: all of it, or evenly chosen sentences of it."""
    lines = [re.sub(r"\s+", " ", str(x)).strip() for x in script or [] if str(x).strip()]
    size = sum(len(x) + 1 for x in lines)
    if size <= limit: return "\n".join(lines)
    step = size / limit
    return "\n".join(lines[int(i * step)] for i in range(int(len(lines) / step)))


def _plain(x): return " ".join(re.findall(r"\w+", str(x).lower()))


def check(gemini, topic, source, out, facts, script=()):
    """A second reading against the article and the narration. A sentence is only ever TAKEN OUT, never rewritten, and only when
    the checker copies the words that contradict it and those words really stand in the article or the narration. Never raises."""
    try:
        lines = [sentences(l) for l in str(out.get("description") or "").split("\n")]
        flat = [x for l in lines for x in l]
        text = " ".join([str(out.get("title"))] + flat + [str(x) for x in out.get("tags") or []])
        words = "".join(map(str, script or []))
        hindi = len(re.findall(r"[\u0900-\u097f]", words)) > 0.3 * max(1, len(words))   # Hindi letters cost far more of Groq's limit
        ev, say = evidence(source, text, 6500 if hindi else 5000), told(script, 4000 if hindi else 12500)
        a = gemini(f"""You are a strict fact checker for a true documentary about "{topic}".
ARTICLE (only parts of it):
{ev}

NARRATION of the video:
{say}

TITLE: {out.get('title')}
SENTENCES of the description:
{chr(10).join(f"{i}. {x}" for i, x in enumerate(flat, 1))}
TAGS: {out.get('tags')}
Find every sentence that says something DIFFERENT from the article or the narration: a wrong date, name, place, number, cause, or order of events (who was dead before what), a number that belongs to something else, or a person or event that exists only in films, series or games. Something that is only not mentioned is NOT an error, because you see only parts. Questions and opinions are not errors. Do not use your own knowledge.
For each error copy the words that prove it, exactly, letter by letter, from the article or the narration.
Return JSON: {{"wrong": [{{"n": 1, "why": "short", "proof": "copied words, 5 to 25 of them"}}], "percent": [{{"n": 2, "source": "copied sentence", "source_counts": "...", "here_counts": "...", "same": true}}], "title_wrong": null, "bad_tags": ["tags about something else than this story, or not a real search phrase"]}}
"percent": one entry for EVERY sentence of the description with a percentage or a share. First copy the sentence of the narration or the article with that share ("source", empty if there is none), then say in plain words what the share is OF there ("source_counts": such as: places with NO real destruction) and what it is OF in the description ("here_counts": such as: places that WERE destroyed), and only then "same": true if both count the same thing, false if one is the opposite of the other or "source" is empty.
"title_wrong" is null, or {{"why": "short", "proof": "copied words"}} with the same rule.""")
        if isinstance(a, list): a = a[0]
        ground = _plain(source) + " | " + _plain(" ".join(map(str, script or [])))
        def proven(x): return isinstance(x, dict) and len(_plain(x.get("proof")).split()) >= 4 and _plain(x.get("proof")) in ground
        gone, claims = {}, [x for x in a.get("wrong") or [] if isinstance(x, dict)]
        for x in claims:
            try: n = int(x.get("n"))
            except (TypeError, ValueError): continue
            if 1 <= n <= len(flat) and proven(x) and not flat[n - 1].endswith("?"): gone[n] = str(x.get("why"))
        same = {str(x.get("n")) for x in a.get("percent") or [] if isinstance(x, dict) and x.get("same") is True}
        for k, x in enumerate(flat, 1):                  # a share turned around says the opposite, so it stays only when it was confirmed
            if re.search(r"\d\s*(?:%|percent|per cent)", x, re.I) and str(k) not in same and not x.endswith("?"): gone.setdefault(k, "share not confirmed")
        n, kept = 0, []
        for l in lines:
            row = []
            for x in l:
                n += 1
                if n not in gone: row.append(x)
            kept.append(" ".join(row))
        if gone: out["description"] = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
        bad = {str(x).strip().lower() for x in a.get("bad_tags") or []}
        if len(bad) <= len(out.get("tags") or []) / 2: out["tags"] = [t for t in out.get("tags") or [] if str(t).strip().lower() not in bad]
        print(f"FACT CHECK: {len(gone)} of {len(flat)} sentences taken out, {max(0, len(claims) - len(gone))} claims without proof ignored" + "".join(f" | {flat[k - 1][:90]} ({w[:80]})" for k, w in gone.items()))
        return not proven(a.get("title_wrong"))
    except Exception as e: print("fact check skipped:", repr(e)[:120]); return True


def whole(description, spare, title):
    """The description must open with a whole sentence, because its first line is what people see in the search results."""
    rows = [r.strip() for r in str(description or "").strip().split("\n")]
    if len(rows[0]) >= 25 and not (len(rows[0]) < 45 and ABBR.search(rows[0])): return "\n".join(rows)
    s = next((x for x in sentences(re.sub(r"\s+", " ", str(spare or ""))) if len(x) >= 40 and x[-1] in ".!?।" and not BAD.search(x)), str(title or "").rstrip(".") + ".")
    print("first line of the description was not whole:", rows[0][:80])
    rows = rows[1:]                                                                   # the broken piece itself goes
    return re.sub(r"\n{3,}", "\n\n", "\n".join([s] + rows)).strip()


def best_option(options, found, facts=()):
    """The strongest title and thumbnail pair: the writer's own score, plus points that can be checked."""
    names = [set(re.findall(r"\w+", x.lower())) for x in ((found or {}).get("youtube", []) + (found or {}).get("google", []))[:12]]
    def points(o):
        title, thumb = str(o.get("title") or ""), str(o.get("thumb_text") or "")
        if not 10 <= len(title) <= 80 or BAD.search(title) or not true_numbers(title + " " + thumb, facts): return -99
        try: p = min(10, max(0, float(o.get("score") or 0)))
        except (TypeError, ValueError): p = 0
        front, t = set(re.findall(r"\w+", title[:45].lower())), set(re.findall(r"\w+", thumb.lower()))
        p += 3 * any(n and n <= front for n in names)                                     # a real search stands at the front
        p += 1 if len(title) <= 65 else -2                                                # longer titles are cut off on phones
        p += 1 if 1 <= len(thumb.split()) <= 3 and len(thumb) <= 20 else -3               # must be readable on a small phone
        p -= 2 * (len(t & set(re.findall(r"\w+", title.lower()))) > 1)                    # the picture should add something new
        return p
    good = [o for o in options or [] if isinstance(o, dict)]
    return max(good, key=points) if good and max(map(points, good)) > -99 else None


def write_prompt(topic, research, outline, channel, lang, found=None):
    hi = lang == "hi"
    lang_rules = ("The audience is Hindi/Urdu speaking (Pakistan and India). Title in Roman Hinglish with the main English keyword kept, e.g. 'Batavia Shipwreck: Samundar Ka Sabse Khaufnaak Raaz'. "
                  "Description in simple Roman Hinglish. Tags: mix of English keywords, Hinglish phrases and 3 Hindi (Devanagari) phrases." if hi else
                  "The audience is English speaking worldwide (US, UK, India, Pakistan). Everything in English.")
    return f"""You are a YouTube SEO expert. Write the publishing text for a documentary video about "{topic}".
{lang_rules}
RESEARCH (use it, do not copy blindly):
{research or '(no research available: rely on your own knowledge of what ranks)'}{searches_text(found)}
VIDEO OUTLINE:
{outline}
Rules:
- title: max 65 characters, main keyword in the first 40 characters, a curiosity gap or stakes, a number or year if natural, true to the story, no ALL CAPS shouting, no clickbait lies.
- description: first 2 lines (max 150 characters total before 'show more') = strongest hook + main keyword. Then 2 short paragraphs naturally using 6-10 searched phrases. Then ONE engagement question for the comments. NO timestamps (added separately), NO hashtags (added separately), NO links, NO mention of sources, Wikipedia, Pixabay, AI or image tools. Max 1300 characters.
- tags: 18-25 tags, mix of broad ("true story", "documentary"), specific (names, places, years) and long-tail searched phrases. Each tag under 30 characters. Total under 450 characters.
- hashtags: exactly 5, the first 3 are the most important (YouTube shows them above the title). Format "#Word", no spaces.
- thumb_text: 2-3 BIG words that create curiosity (examples: "BURIED ALIVE", "13 YEARS ALONE", "NOBODY SURVIVED"). Latin letters.
- Every fact, name and number must come from the outline; never change or round one. Sentences read naturally, like a good writer wrote them: a searched phrase that does not fit is left out, and no phrase is used more than twice. Never write a sentence whose only purpose is to hold keywords (such as "if you like history documentaries in Hindi, watch this").
- The second paragraph starts with 2 plain sentences that a search engine or an AI assistant could quote as the answer to the most searched question about this story: the full name of the person or event, what happened, where, and the exact date or year. Say honestly what is still unknown. Do not give away how the video ends.
- options: write 5 clearly different title + thumb_text pairs. Every title follows the title rules and has the most searched name of the story at its front, spelled the way people type it. Use different angles: the question, the number, the moment of danger, the unanswered part, the human being. thumb_text never repeats the title: it adds the feeling or the shock, is readable on a small phone, and is TRUE for this story. Score each pair 1-10 for how many people would click AND not feel cheated.
Return JSON: {{"options": [{{"title": "...", "thumb_text": "...", "score": 1}}], "title": "...", "description": "...", "tags": ["..."], "hashtags": ["#..."], "thumb_text": "..."}}"""


def clean_text(s):
    """Without forbidden lines, and without the labels an AI sometimes copies along ("TITLE: ..." goes, "DESCRIPTION:" loses only the label)."""
    s = re.sub(r"(?im)^[ \t*#]*(?:title|tags|hashtags)[ \t*]*:.*(?:\n|$)", "", s or "")
    s = re.sub(r"(?im)^[ \t*#]*description[ \t*]*:[ \t*]*", "", s)
    return "\n".join(l for l in (s or "").splitlines() if not BAD.search(l)).strip()


def finalize(seo, fallback):
    """Validates / repairs the result so YouTube never rejects it."""
    title = re.sub(r"\s+", " ", (seo.get("title") or fallback["title"])).strip().strip('"')
    if BAD.search(title) or len(title) < 10: title = fallback["title"]
    if len(title) > 80: title = title[:79].rsplit(" ", 1)[0]
    desc = clean_text(seo.get("description") or fallback["description"])[:1300]
    tags, total = [], 0
    for t in (seo.get("tags") or fallback.get("tags") or []):
        if re.search(r"[\x00-\x1f\x7f\\]", str(t).strip()): continue                    # a tag that arrived broken
        t = re.sub(r"[<>#,]", "", str(t)).strip()
        if not t or len(t) > 30 or BAD.search(t) or t.lower() in (x.lower() for x in tags): continue
        if total + len(t) + 1 > 450: break
        tags.append(t); total += len(t) + 1
    hs = []
    for h in (seo.get("hashtags") or []):
        h = "#" + re.sub(r"[^\w]", "", str(h).replace("#", ""), flags=re.UNICODE)
        if len(h) > 2 and h.lower() not in (x.lower() for x in hs) and not BAD.search(h): hs.append(h)
    for t in tags:                       # top up to 5 hashtags from the tags
        if len(hs) >= 5: break
        h = "#" + re.sub(r"[^\w]", "", t.title(), flags=re.UNICODE)
        if len(h) > 3 and h.lower() not in (x.lower() for x in hs): hs.append(h)
    thumb = re.sub(r"[^A-Za-z0-9 ?!$%'&-]", "", seo.get("thumb_text") or fallback.get("thumb_text") or "")[:28].strip().upper()
    return {"title": title, "description": desc, "tags": tags, "hashtags": hs[:5], "thumb_text": thumb or title.upper()[:20]}


def build(gemini, gemini_search, topic, outline, fallback, channel, lang, legend=False, found=None, facts=(), source="", script=()):
    """gemini(prompt)->json, gemini_search(prompt)->text. Returns a dict, never raises."""
    research = ""
    try:
        if legend: raise LookupError("fictional story, nothing to research")
        research = gemini_search(research_prompt(topic, "Hindi/Urdu audience" if lang == "hi" else "English"))[:5000]
        print("SEO research ok:", len(research), "chars")
    except Exception as e:
        print("SEO research skipped:", repr(e)[:120])
    try:
        extra = ("\nIMPORTANT: this story is FICTION, a legend. Never call it true, real or a documentary. Put the word Legend or Kahani in the title and no 'true story' tags." if legend else "")
        if source: extra += "\nTHE TRUE FACTS (dates, names and the order of events must agree with this):\n" + re.sub(r"\s+", " ", source)[:3500]
        out = gemini(write_prompt(topic, research, outline, channel, lang, found) + extra)
        if isinstance(out, list) and out: out = out[0]
        best = None if legend else best_option(out.get("options"), found, facts)
        if best:
            print("TITLE OPTIONS:", " | ".join(f"{o.get('title')} [{o.get('thumb_text')}] {o.get('score')}" for o in out["options"] if isinstance(o, dict)))
            out["title"], out["thumb_text"] = best["title"], best["thumb_text"]
        if source and not check(gemini, topic, source, out, facts, script): print("title was not true:", out.get("title")); out["title"] = fallback["title"]
        if not true_numbers(str(out.get("title")), facts): print("title had a wrong number:", out.get("title")); out["title"] = fallback["title"]
        if not true_numbers(str(out.get("thumb_text")), facts): out["thumb_text"] = fallback.get("thumb_text")
        if out.get("description"):                               # only the sentence with the wrong number is taken out
            out["description"] = "\n".join(" ".join(x for x in sentences(l) if true_numbers(x, facts)) for l in str(out["description"]).split("\n"))
            spare = " ".join(x for x in sentences(re.sub(r"\s+", " ", str(fallback.get("description") or ""))) if true_numbers(x, facts))
            out["description"] = whole(out["description"], spare, out.get("title"))
        return finalize(out, fallback)
    except Exception as e:
        print("SEO writer skipped:", repr(e)[:120])
        return finalize({}, fallback)


COMMON = set("""disaster incident flight ship shipwreck escape collapse attack invasion death murder robbery crash accident explosion expedition lost raid eruption mystery story
case fire war battle siege massacre island the and of true king queen emperor walkway bridge space shuttle air force airlines airways bank great city street history legend""".split())


def story_name(title, wiki):
    """What people type to find this story: the front of the long video's title, without the year. "Hyatt Regency Walkway Collapse"."""
    head = re.split(r"\s*[:|–—]\s*", str(title or ""))[0].strip() if re.search(r"[:|–—]", str(title or "")) else ""
    plain = re.sub(r"\s*\(.*?\)", "", str(wiki or "")).strip()
    known = {w for w in re.findall(r"\w+", plain.lower()) if len(w) > 2}
    name = head if 4 <= len(head) <= 45 and known & set(re.findall(r"\w+", head.lower())) else plain
    return re.sub(r"\s+(?:in\s+)?(?:1\d{3}|20\d\d)$", "", name).strip()


def named(title, name, limit=95):
    """A Short's title with the story's name in it, so that a search can find it. Nothing changes when the name is already there."""
    title = str(title or "").strip()
    keys = {w for w in re.findall(r"\w+", name.lower()) if (len(w) > 3 and w not in COMMON and not w.isdigit()) or (w.isdigit() and len(w) == 3)}
    if not name or not title or keys & set(re.findall(r"\w+", title.lower())) or len(title) + len(name) + 3 > limit: return title
    return f"{title} | {name}"


def final_description(seo, question, chapters_text):
    """hook + body + comment question + chapters + hashtags (hashtags last, three of them show above the title)."""
    parts = [seo["description"]]
    if question and question not in seo["description"]: parts.append(question)
    if chapters_text: parts.append(chapters_text)
    parts.append(" ".join(seo["hashtags"]))
    return clean_text("\n\n".join(p for p in parts if p))[:4900]
