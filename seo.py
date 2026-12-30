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


def true_numbers(text, facts):
    """False when the text has a number of two or more digits that the video never says. Without facts nothing can be checked."""
    return not facts or all(len(n) < 2 or n in facts for n in numbers(text))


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
    return "\n".join(l for l in (s or "").splitlines() if not BAD.search(l)).strip()


def finalize(seo, fallback):
    """Validates / repairs the result so YouTube never rejects it."""
    title = re.sub(r"\s+", " ", (seo.get("title") or fallback["title"])).strip().strip('"')
    if BAD.search(title) or len(title) < 10: title = fallback["title"]
    if len(title) > 80: title = title[:79].rsplit(" ", 1)[0]
    desc = clean_text(seo.get("description") or fallback["description"])[:1300]
    tags, total = [], 0
    for t in (seo.get("tags") or fallback.get("tags") or []):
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


def build(gemini, gemini_search, topic, outline, fallback, channel, lang, legend=False, found=None, facts=()):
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
        out = gemini(write_prompt(topic, research, outline, channel, lang, found) + extra)
        if isinstance(out, list) and out: out = out[0]
        best = None if legend else best_option(out.get("options"), found, facts)
        if best:
            print("TITLE OPTIONS:", " | ".join(f"{o.get('title')} [{o.get('thumb_text')}] {o.get('score')}" for o in out["options"] if isinstance(o, dict)))
            out["title"], out["thumb_text"] = best["title"], best["thumb_text"]
        if not true_numbers(str(out.get("title")), facts): print("title had a wrong number:", out.get("title")); out["title"] = fallback["title"]
        if not true_numbers(str(out.get("thumb_text")), facts): out["thumb_text"] = fallback.get("thumb_text")
        if out.get("description"):                               # only the sentence with the wrong number is taken out
            out["description"] = "\n".join(" ".join(x for x in re.split(r"(?<=[.!?])\s+", l) if true_numbers(x, facts)) for l in str(out["description"]).split("\n"))
        return finalize(out, fallback)
    except Exception as e:
        print("SEO writer skipped:", repr(e)[:120])
        return finalize({}, fallback)


def final_description(seo, question, chapters_text):
    """hook + body + comment question + chapters + hashtags (hashtags last, three of them show above the title)."""
    parts = [seo["description"]]
    if question and question not in seo["description"]: parts.append(question)
    if chapters_text: parts.append(chapters_text)
    parts.append(" ".join(seo["hashtags"]))
    return clean_text("\n\n".join(p for p in parts if p))[:4900]
