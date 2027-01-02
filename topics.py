"""Topic selection that never fails.
1. Collect MANY candidates from several places: web-grounded research of stories that already got millions of views,
   trending Wikipedia pages, fresh news headlines, 'on this day' anniversaries and a built-in bank of proven stories.
2. Check every title really exists on Wikipedia with enough text, measure real demand (Wikipedia page views of the last year).
3. Rank: Gemini story score + proven demand. Cycle: normally evergreen stories, every 3rd video prefers a recent incident,
   a truly breaking story (urgency 9-10) jumps the queue.
4. Mix: evergreen stories take turns, one famous, then one lesser-known but very gripping."""
import datetime, json, math, re, urllib.parse
import xml.etree.ElementTree as ET
import requests
import learn

UA = {"User-Agent": "reel-bot/1.0 (personal video project)"}
SKIP = ("Main_Page", "Special:", "Wikipedia:", "Portal:", "File:", "Help:", "Category:", "Template:", "Talk:", "User:", "Draft:")
NEWS_QUERIES = ["plane crash", "shipwreck OR ferry sinking", "disaster", "explosion OR fire tragedy", "earthquake OR tsunami OR volcano",
                "mystery solved OR discovered OR found", "rescue OR survivors", "historic discovery archaeologists"]
FAMOUS = 500_000         # Wikipedia reads a year: from here on a story counts as famous
MIN_EVERGREEN, MIN_NEWS = 12000, 3500   # a 10 minute video needs a long article

# Rotating themes. Not only history: survival, mysteries, disasters, crime, exploration, engineering failures, nature.
CATEGORIES = ["survival against all odds (stranded, lost, castaways, trapped in snow or at sea)", "disasters and tragedies that shocked the world",
              "unsolved mysteries and disappearances", "daring escapes, heists and cons", "exploration and expeditions that went wrong",
              "wars, spies and secret operations", "engineering failures and accidents that changed the world", "ancient civilizations and their sudden end",
              "extreme nature: storms, volcanoes, animals, deadly places", "medical and scientific mysteries and discoveries"]

# Proven, high-interest stories (all have long Wikipedia articles). Used as seeds and as the never-fail fallback.
BANK = ["Uruguayan Air Force Flight 571", "Donner Party", "Aron Ralston", "Juliane Koepcke", "Alexander Selkirk", "Ada Blackjack", "Hugh Glass",
        "Touching the Void", "Endurance (1912 ship)", "Apollo 13", "Chernobyl disaster", "Sinking of the Titanic", "Mary Celeste", "Flight MH370",
        "D. B. Cooper", "Dyatlov Pass incident", "Roanoke Colony", "Tunguska event", "Eruption of Mount Vesuvius in 79 AD", "Great Escape (film)",
        "Colditz Castle", "Alcatraz Federal Penitentiary", "Frank Morris", "Franklin's lost expedition", "Mount Everest disaster (1996)", "Tenerife airport disaster",
        "Andrea Gail", "Essex (whaleship)", "Batavia (1628 ship)", "Shackleton–Rowett Expedition", "Tom Crean (explorer)", "Mawson's Huts",
        "Vajont Dam", "Banqiao Dam", "Bhopal disaster", "Hindenburg disaster", "Space Shuttle Challenger disaster", "Lake Nyos", "Pompeii",
        "Library of Alexandria", "Oak Island", "Bermuda Triangle", "Sinking of the Lusitania", "Siege of Leningrad", "Operation Mincemeat", "Cicero (spy)",
        "Gardner Museum theft", "Antwerp diamond heist", "Great Train Robbery (1963)", "Lost Colony of Roanoke", "Rescue of the Chilean miners", "Thai cave rescue",
        "Karluk (ship)", "Wrangel Island", "Tristan da Cunha", "Little Diomede", "Robert Falcon Scott", "Terra Nova Expedition", "Apollo 1", "Kursk submarine disaster",
        "Lost Battalion", "Bounty (ship)", "Pitcairn Islands", "Krakatoa", "Halifax Explosion", "Great Molasses Flood", "Johnstown Flood", "Texas City disaster",
        "Eastland disaster", "SS Edmund Fitzgerald", "Mont Blanc (ship)", "Piper Alpha", "Deepwater Horizon explosion", "Vasa (ship)", "Mary Rose", "HMS Erebus"]


def _get(url, **kw):
    last = None
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=30, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            last = e
            import time; time.sleep(2 * (i + 1))
    raise last


def trending_pages(limit=120, today=None):
    """Most-read English Wikipedia articles of the last days (a fresh incident shows up here first)."""
    today = today or datetime.date.today()
    best = {}
    for back in (1, 2, 3):
        d = today - datetime.timedelta(days=back)
        try:
            items = _get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{d.year}/{d.month:02}/{d.day:02}").json()["items"][0]["articles"]
        except Exception as e:
            print("trending skipped:", d, type(e).__name__); continue
        for a in items:
            t = a["article"]
            if t.startswith(SKIP) or t.startswith(("List_of", "Deaths_in", "-")): continue
            best[t] = best.get(t, 0) + a["views"]
    return [t.replace("_", " ") for t, _ in sorted(best.items(), key=lambda x: -x[1])[:limit]]


def news_headlines():
    out, seen = [], set()
    for q in NEWS_QUERIES:
        try:
            xml = _get("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:7d") + "&hl=en-US&gl=US&ceid=US:en").text
            for it in ET.fromstring(xml).iter("item"):
                title = re.sub(r"\s+-\s+[^-]+$", "", (it.findtext("title") or "").strip())
                key = re.sub(r"\W+", "", title.lower())[:40]
                if title and key not in seen:
                    seen.add(key); out.append(title)
        except Exception as e:
            print("news skipped:", q, type(e).__name__)
    return out[:70]


def on_this_day(today=None, limit=30):
    today = today or datetime.date.today()
    try:
        ev = _get(f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/events/{today.month:02}/{today.day:02}").json()["events"]
    except Exception as e:
        print("on-this-day skipped:", type(e).__name__); return []
    out = []
    for e in ev:
        pages = [p.get("titles", {}).get("normalized") or p.get("title", "") for p in e.get("pages", [])]
        if pages and e.get("year"):
            out.append(f"{e['year']}: {e['text'][:140]} [{pages[0]}]")
    return out[-limit:]


def wiki_check(title):
    """Returns (canonical_title, plain_text) or None if the article does not exist.
    Wikipedia sometimes refuses a burst of requests (429), so a failed call is retried with longer waits, not treated as 'missing'."""
    import time
    for i in range(5):
        try:
            r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=40,
                             params={"action": "query", "format": "json", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title})
            if r.status_code in (429, 503): raise RuntimeError(f"busy {r.status_code}")
            r.raise_for_status()
            page = next(iter(r.json()["query"]["pages"].values()))
            if "missing" in page or "invalid" in page: return None
            return page["title"], page.get("extract", "")
        except Exception as e:
            print(f"    wikipedia retry {i+1} for {title}: {type(e).__name__}")
            time.sleep(3 * (i + 1))
    return None


SENSITIVE = re.compile(r"jonben|killing of|murder of|\brape\b|sexual|child abuse|abuse|suicide|school shooting|mass shooting|massacre|serial killer|"
                       r"genocide|holocaust|terror(ist)? attack|9/11|september 11|\bisis\b|beheading|pedophil|molest|assassination of a child", re.I)


# A child as victim, as killer or as abused: Meta removed such a documentary (Mary Bell, 2 January 2027) as child exploitation. Titles alone do not show it, so the article is read too.
_KID = (r"(?:(?<!little )\bboys?\b|\bgirls?\b|(?<!women and )(?<!women, )(?<!wife and )(?<!men, women, and )\bchild(?:ren)?\b(?!['’]s)|\bschool(?:child(?:ren)?|boys?|girls?)\b|\bpupils\b|\btoddlers?\b|\binfants?\b|\bbab(?:y|ies)\b|\bjuveniles?\b|\bteenage(?:rs?)?\b|\bminors\b|"
        r"\b(?:[1-9]|1[0-7]|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen)[- ]year[- ]olds?\b|\bson and daughter\b)")
_HARM = r"(?:\bmurder\w*|\bkill\w*|\bmanslaughter|\bstrangl\w*|\bsmother\w*|\babduct\w*|\bkidnap\w*|\btortur\w*|\bimprison\w*|\bcaptiv\w*|\bdisappear\w*|\bdeaths? of\b|\bsacrific\w*|\binfanticid\w*)"
CHILD_CASE = re.compile(rf"{_KID}[^.;]{{0,110}}{_HARM}|{_HARM}[^.;]{{0,110}}{_KID}", re.I)
CHILD_ABUSE = re.compile(r"\b(?:child|children|childhood|minors?|girls?|boys?|daughters?|sons?)\b[^.;]{0,40}\b(?:sexual\w*|abus\w*|molest\w*|rap(?:e|ed|ing)|prostitut\w*|incest\w*)|\b(?:sexual\w*|abus\w*|molest\w*|rap(?:e|ed|ing)|prostitut\w*)[^.;]{0,40}\b(?:child|children|childhood|minors?|girls?|boys?|daughters?)\b|\bp(?:a|ae|e)dophil\w*|\bchild (?:killer|murderer|bride|pornograph\w*)", re.I)


def about_child_harm(title, text=""):
    lead = f"{title or ''}. {(text or '')[:900]}"                     # the subject itself; children among many victims further down are ordinary history
    return bool(CHILD_CASE.search(lead) or CHILD_ABUSE.search(lead)) or len(CHILD_ABUSE.findall(text or "")) >= 2


# The main subject of a story stands in the first lines of its article. Old wars, hijackings and accidents stay allowed.
GRIM = re.compile(r"\b(?:died by|death by|committed|mass|murder[–-]) ?suicide|\btook (?:his|her|their) own li(?:fe|ves)|\bkilled (?:himself|herself|themselves)\b|\bsuicide (?:attack|bomb)\w*|\bself-immolat\w*|\bterror(?:ist)? (?:attack|bombing)s?|\bcar bomb\w*|"
                  r"\bmass (?:shooting|stabbing|murder|killing)\w*|\bspree kill\w*|\bserial (?:killer|rapist)\w*|\bgenocid\w*|\bethnic cleansing|\bextermination camp|\bconcentration camp|\bsex(?:ual)? (?:assault|abuse|crime|offen[cs]e|traffick|slave)\w*|\brap(?:ed|ist|ists)\b|\bcannibal (?:killer|murderer)", re.I)


def is_sensitive(title, text=""):
    """Videos about child victims, sexual crime, suicide or mass-killing are demonetised or removed by YouTube: never pick them."""
    return about_child_harm(title, text) or bool(GRIM.search((text or "")[:450])) or bool(SENSITIVE.search(title or "")) or len(re.findall(r"\b(raped|molested|sexually assaulted|strangled|garrote)\b", (text or "")[:6000], re.I)) >= 1


def yearly_views(title, today=None):
    """Real demand: how many times people opened this Wikipedia article in the last 12 months."""
    today = today or datetime.date.today()
    start = (today - datetime.timedelta(days=370)).strftime("%Y%m%d00"); end = today.strftime("%Y%m%d00")
    try:
        t = urllib.parse.quote(title.replace(" ", "_"), safe="")
        items = _get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{t}/monthly/{start}/{end}").json()["items"]
        return sum(i["views"] for i in items[-12:])
    except Exception:
        return 0


def demand_points(views):
    """0..10. 10k views a year = 0, 1M = 6.6, 10M+ = 10."""
    return max(0.0, min(10.0, (math.log10(max(views, 1)) - 4) * 3.3))


def _json_from(text):
    if isinstance(text, (dict, list)): return text
    m = re.search(r"\{.*\}|\[.*\]", text or "", re.S)
    return json.loads(m.group(0)) if m else None


def research_prompt(category, used):
    return f"""Use Google Search. I run a YouTube documentary channel of gripping TRUE stories. I want topics that ALREADY proved they get huge views.
Find 14 true stories whose YouTube videos or articles got MILLIONS of views (aim for 5M+ views), a mix of:
- survival stories (for example people stranded, lost, trapped in snow, on islands, at sea, in mountains),
- disasters, mysteries and disappearances, escapes, heists, expeditions that went wrong, engineering failures, extreme nature, scientific/medical mysteries,
- plus anything that is trending right now this week (a fresh real incident people are searching for).
Focus this time on: {category}.
NOT politics, NOT elections, NOT active wars, NOT celebrity gossip, NOT gory. Not any of: {used}
Never a story whose victims are mainly children, a child who kills or is accused of a crime, a missing or kidnapped child, or any abuse of a child.
Every story needs its own English Wikipedia article. Reply with JSON only (no markdown):
{{"candidates": [{{"wiki": "exact English Wikipedia article title", "kind": "evergreen|news|anniversary", "score": 1-10, "urgency": 1-10, "why": "short", "proof": "example viral video title and its view count"}}]}}"""


def shortlist_prompt(category, used, best, trending, news, anniv):
    return f"""You are the editor of a YouTube channel that tells gripping TRUE stories (survival, disasters, mysteries, escapes, heists, expeditions, spies, discoveries, history).
Today is {datetime.date.today().isoformat()}.
Build a shortlist of 10 DIFFERENT candidates and score each. Every candidate must be a real topic with its own English Wikipedia article.
Ideas: A) TRENDING Wikipedia pages (last 3 days): {trending}
B) FRESH NEWS headlines (last 7 days): {news}
C) ON THIS DAY: {anniv}
D) EVERGREEN with proven huge audience, category "{category}".
Rules: at least 3 "news" (recent real incident or discovery from A or B, only if suitable ones exist), at least 2 "anniversary", the rest "evergreen" (a mix: famous stories that already have millions of views on YouTube, and at least 3 gripping lesser-known ones).
ONLY accidents, disasters, crimes, survival, exploration, discoveries, mysteries, history. NO politics, elections, active wars, celebrity private life, sports results, products, gore.
NEVER a story whose victims are mainly children, a child who kills or is accused of a crime, a missing or kidnapped child, or any abuse of a child. Not even a famous or trending one.
Never choose anything about: {used}
Best performers on this channel so far: {best or "not known yet"}
Score 1-10: "score" = how gripping and shareable as an 8 minute story, "urgency" = how time-sensitive (10 = huge incident right now, 1 = timeless).
Return JSON: {{"candidates": [{{"wiki": "exact English Wikipedia title", "kind": "news|anniversary|evergreen", "score": 1-10, "urgency": 1-10, "why": "one short sentence"}}]}}"""


def evergreen_pick(rest, hist):
    """Takes turns: a famous story, then a lesser-known one. If today's list has none of the wanted kind, the best story wins."""
    last = next((h for h in reversed(hist) if h.get("mode", "history") == "history"), None)
    want_famous = bool(last) and last.get("famous") is False               # older entries have no mark: they were all famous
    if want_famous: good = [c for c in rest if c["views"] >= FAMOUS]
    else:                                                                  # 0 views means the count failed, so it is not a sign of 'lesser-known'
        good = sorted([c for c in rest if c["kind"] == "evergreen" and 0 < c["views"] < FAMOUS and c["score"] >= 7], key=lambda c: (-c["score"], -c["rank"]))
    print("TURN:", "famous story" if want_famous else "lesser-known story", "" if good else "(none today, taking the best one)")
    return (good or rest)[0]


_HOT = {"trending": [], "news": []}


def collect(gemini, gemini_search, category, used_text, best):
    cands = []
    trending, news, anniv = trending_pages(), news_headlines(), on_this_day()
    _HOT["trending"], _HOT["news"] = trending, news
    print(f"CANDIDATE SOURCES: {len(trending)} trending pages, {len(news)} headlines, {len(anniv)} anniversaries")
    # 1) web research for proven viral stories (needs Google Search grounding, may fail: that is fine)
    try:
        data = _json_from(gemini_search(research_prompt(category, used_text)))
        got = data.get("candidates", []) if isinstance(data, dict) else data or []
        for c in got: c["src"] = "research"
        cands += got; print("web research candidates:", len(got))
    except Exception as e:
        print("web research skipped:", repr(e)[:140])
    # 2) shortlist from trending/news/anniversaries
    try:
        got = gemini(shortlist_prompt(category, used_text, best, trending[:80], news[:50], anniv))
        got = got["candidates"] if isinstance(got, dict) else got[0]["candidates"] if got and "candidates" in got[0] else got      # sometimes only the list comes back
        for c in got: c["src"] = "shortlist"
        cands += got; print("shortlist candidates:", len(got))
    except SystemExit:
        pass
    except Exception as e:
        print("shortlist skipped:", repr(e)[:140])
    # 3) the bank (always there; also seeds a few for the ranking)
    import random
    for t in random.sample(BANK, 8): cands.append({"wiki": t, "kind": "evergreen", "score": 7, "urgency": 1, "why": "proven classic", "src": "bank"})
    return cands


def choose(gemini, gemini_search, hist, taken_all, n, won=(), brain=None):
    """Returns dict(wiki, source, mode, why, proof). Never returns None: falls back to the bank."""
    extra, theme = False, n % len(CATEGORIES)
    try: import themes; theme, extra = themes.turn(n, list(won))
    except Exception as e: print("themes take turns as before:", repr(e)[:120])
    category = CATEGORIES[theme]
    print("TOPIC THEME:", category, "(extra turn for a winner)" if extra else "")
    taken = {str(t).strip().lower() for t in taken_all if t}
    channel_used = {str(h.get("wiki", "")).strip().lower() for h in hist}
    used_text = sorted(taken)[-120:]
    best = [h.get("title", "") for h in learn.top_topics(hist)] + learn.loved_topics(hist)          # clearly better than usual, never luck
    best = list(dict.fromkeys(best))[:8]
    try:
        cands = collect(gemini, gemini_search, category, used_text, best)
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt): raise
        print("collect failed:", repr(e)[:150]); cands = []
    checked, seen = [], set()
    import safety; halted = safety.stopped()
    for c in cands:
        if not isinstance(c, dict) or not c.get("wiki"): continue
        kind = c.get("kind", "evergreen")
        import time; time.sleep(0.6)
        got = wiki_check(c["wiki"])
        if not got: print("  skip (no article):", c["wiki"]); continue
        title, text = got
        if title.strip().lower() in halted: print("  skip (stopped by the safety check before):", title); continue
        if is_sensitive(title, text): print("  skip (sensitive topic):", title); continue
        if kind == "news":
            # Gemini often calls old stories 'news'. Real news = the article is in this week's most-read list or a headline names it.
            key = re.sub(r"\s*\(.*?\)", "", title).lower().strip()
            hot = any(key == re.sub(r"\s*\(.*?\)", "", str(t)).lower().strip() for t in _HOT["trending"]) or any(key and key in str(h).lower() for h in _HOT["news"])
            if not hot: print("  not really news, treated as evergreen:", title); kind = "evergreen"
        low = title.strip().lower()
        if low in seen: continue
        seen.add(low)
        if len(text) < (MIN_NEWS if kind == "news" else MIN_EVERGREEN): print(f"  skip (too short {len(text)}):", title); continue
        if low in channel_used or (kind != "news" and low in taken): print("  skip (already used):", title); continue
        views = yearly_views(title)
        d = demand_points(views)
        story = float(c.get("score", 5))
        rank = story * 0.55 + d * 0.45
        checked.append({"wiki": title, "source": text, "kind": kind, "score": story, "urgency": float(c.get("urgency", 1)), "why": c.get("why", ""),
                        "proof": c.get("proof", ""), "views": views, "rank": rank})
    for c in sorted(checked, key=lambda c: -c["rank"])[:12]:
        print(f"  candidate: rank {c['rank']:.1f} story {c['score']:.0f} urgency {c['urgency']:.0f} views/yr {c['views']:,} [{c['kind']}] {c['wiki']}")
    # Nothing interesting found (no fresh story scored 7+, and no proven classic left unused): tell an invented legend instead.
    if not any(c["score"] >= 7 for c in checked):
        print("NO interesting true story found: making a fictional legend")
        return {"wiki": "", "source": "", "mode": "legend", "why": "no strong true story today", "proof": ""}
    recent_news = any(h.get("mode") == "news" for h in hist[-2:])
    news_c = sorted([c for c in checked if c["kind"] == "news"], key=lambda c: -(c["urgency"] * 0.5 + c["rank"] * 0.5))
    rest = sorted([c for c in checked if c["kind"] != "news"], key=lambda c: -c["rank"])
    breaking = [c for c in news_c if c["urgency"] >= 9 and c["score"] >= 7]
    if breaking and not recent_news: pick, mode = breaking[0], "news"
    elif n % 3 == 2 and news_c and news_c[0]["score"] >= 6: pick, mode = news_c[0], "news"
    elif rest:
        if extra and brain:                                                 # an extra turn is only real when the story belongs to the winning theme
            try:
                few = [c for c in rest if c["score"] >= 7][:15]; kinds = themes.sort_out(brain, [c["wiki"] for c in few])
                rest = [c for i, c in enumerate(few) if kinds.get(i) == themes.KEYS[theme]] or rest
            except Exception as e: print("extra turn: best story of all themes instead:", repr(e)[:120])
        pick, mode = evergreen_pick(rest, hist), "history"
    else: pick, mode = news_c[0], "news"
    print(f"PICKED [{mode}]: {pick['wiki']} | {pick['views']:,} reads/yr | {pick['why']} | {pick['proof']}")
    return {"wiki": pick["wiki"], "source": pick["source"], "mode": mode, "why": pick["why"], "proof": pick["proof"],
            "famous": pick["views"] >= FAMOUS if pick["views"] else None}
