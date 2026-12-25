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


def write_prompt(topic, research, outline, channel, lang):
    hi = lang == "hi"
    lang_rules = ("The audience is Hindi/Urdu speaking (Pakistan and India). Title in Roman Hinglish with the main English keyword kept, e.g. 'Batavia Shipwreck: Samundar Ka Sabse Khaufnaak Raaz'. "
                  "Description in simple Roman Hinglish. Tags: mix of English keywords, Hinglish phrases and 3 Hindi (Devanagari) phrases." if hi else
                  "The audience is English speaking worldwide (US, UK, India, Pakistan). Everything in English.")
    return f"""You are a YouTube SEO expert. Write the publishing text for a documentary video about "{topic}".
{lang_rules}
RESEARCH (use it, do not copy blindly):
{research or '(no research available: rely on your own knowledge of what ranks)'}
VIDEO OUTLINE:
{outline}
Rules:
- title: max 65 characters, main keyword in the first 40 characters, a curiosity gap or stakes, a number or year if natural, true to the story, no ALL CAPS shouting, no clickbait lies.
- description: first 2 lines (max 150 characters total before 'show more') = strongest hook + main keyword. Then 2 short paragraphs naturally using 6-10 searched phrases. Then ONE engagement question for the comments. NO timestamps (added separately), NO hashtags (added separately), NO links, NO mention of sources, Wikipedia, Pixabay, AI or image tools. Max 1300 characters.
- tags: 18-25 tags, mix of broad ("true story", "documentary"), specific (names, places, years) and long-tail searched phrases. Each tag under 30 characters. Total under 450 characters.
- hashtags: exactly 5, the first 3 are the most important (YouTube shows them above the title). Format "#Word", no spaces.
- thumb_text: 2-3 BIG words that create curiosity (examples: "BURIED ALIVE", "13 YEARS ALONE", "NOBODY SURVIVED"). Latin letters.
Return JSON: {{"title": "...", "description": "...", "tags": ["..."], "hashtags": ["#..."], "thumb_text": "..."}}"""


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


def build(gemini, gemini_search, topic, outline, fallback, channel, lang, legend=False):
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
        out = gemini(write_prompt(topic, research, outline, channel, lang) + extra)
        if isinstance(out, list) and out: out = out[0]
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
