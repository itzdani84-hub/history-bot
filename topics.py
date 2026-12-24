"""Pick the topic from real demand data: breaking incidents first, otherwise the strongest history topic."""
import math, random, re, statistics, datetime
import xml.etree.ElementTree as ET
from urllib.parse import quote
import requests
from common import UA, gemini, youtube_read, today

WIKI = "https://en.wikipedia.org/w/api.php"
NEWS_QUERIES = ["plane crash", "train crash", "ship sinking", "earthquake", "building collapse", "major fire", "flood disaster", "volcano eruption", "dramatic rescue"]
NEWS_MIN_VIEWS = 30000      # Wikipedia views in the last few days before an incident counts as "big"
NEWS_MIN_OUTLETS = 2
CATEGORIES = ["shipwrecks and disasters at sea", "aviation disasters", "wars and daring military operations", "unsolved mysteries",
    "spies and espionage", "ancient empires and their fall", "natural disasters", "great escapes and survival",
    "South Asian history", "exploration and expeditions", "famous heists and deceptions", "industrial and engineering disasters"]

def wiki_source(title):
    r = requests.get(WIKI, headers=UA, timeout=30, params={"action": "query", "format": "json", "prop": "extracts",
        "explaintext": 1, "redirects": 1, "titles": title})
    r.raise_for_status()
    page = next(iter(r.json()["query"]["pages"].values()))
    return page.get("title", title), page.get("extract", "")

def pageviews(title, days):
    end = today(); start = end - datetime.timedelta(days=days)
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
           f"{quote(title.replace(' ', '_'), safe='')}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    try: return sum(i["views"] for i in requests.get(url, headers=UA, timeout=30).json().get("items", []))
    except Exception: return 0

def competitors(query):
    """Top YouTube videos for a topic: proof that people watch it, and SEO reference."""
    try:
        yt = youtube_read()
        found = yt.search().list(part="id", q=query, type="video", maxResults=10, order="relevance", videoDuration="medium").execute()
        ids = ",".join(i["id"]["videoId"] for i in found["items"])
        items = yt.videos().list(part="snippet,statistics", id=ids).execute()["items"] if ids else []
        out = [{"title": i["snippet"]["title"], "tags": i["snippet"].get("tags", [])[:12],
                "views": int(i["statistics"].get("viewCount", 0))} for i in items]
        return sorted(out, key=lambda v: -v["views"])[:6]
    except Exception as e:
        print("YouTube research skipped:", str(e)[:200]); return []

def headlines(query):
    try:
        r = requests.get("https://news.google.com/rss/search", headers=UA, timeout=30,
            params={"q": query + " when:5d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
        r.raise_for_status()
        return [{"title": i.findtext("title", ""), "outlet": i.findtext("source", ""), "date": i.findtext("pubDate", "")}
                for i in ET.fromstring(r.content).findall(".//item")[:12]]
    except Exception as e:
        print("news skipped:", e); return []

def breaking_news(covered):
    heads = [h for q in NEWS_QUERIES for h in headlines(q)[:6]]
    if not heads: return None
    try:
        events = gemini(f"""Today is {today()}. From these headlines, list up to 5 major specific incidents (accidents, disasters, rescues)
that happened in the last 7 days and have worldwide interest. No politics, crime, shootings, war or opinion pieces.
Return JSON {{"events":[{{"wiki":"likely English Wikipedia article title","query":"3-6 word news search"}}]}}
HEADLINES:\n""" + "\n".join(f"- {h['title']} ({h['date']})" for h in heads), fatal=False)["events"]
    except Exception as e:
        print("news selection skipped:", e); return None
    best = None
    for e in events[:5]:
        try:
            hit = requests.get(WIKI, headers=UA, timeout=30, params={"action": "query", "format": "json", "list": "search",
                "srsearch": e["wiki"], "srlimit": 1}).json()["query"]["search"]
            if not hit: continue
            title, text = wiki_source(hit[0]["title"])
            news = headlines(e["query"])
            views = pageviews(title, 5)
            outlets = {h["outlet"] for h in news}
            # the article must be about a recent event, not an old incident with a similar name
            recent = str(today().year) in text[:600] or str((today() - datetime.timedelta(days=7)).year) in text[:600]
            ok = title.lower() not in covered and len(text) > 2500 and recent and len(outlets) >= NEWS_MIN_OUTLETS and views >= NEWS_MIN_VIEWS
            print(f"NEWS {title}: {views} views, {len(outlets)} outlets -> {'ok' if ok else 'no'}")
            if ok and (not best or views > best["views"]):
                best = {"type": "news", "wiki": title, "source": text, "views": views,
                        "headlines": [f"{h['outlet']}: {h['title']} ({h['date']})" for h in news]}
        except Exception as ex: print("news candidate skipped:", ex)
    if best: best["competitors"] = competitors(best["wiki"])
    return best

def history_topic(covered, best_past):
    cats = random.sample(CATEGORIES, 6)
    ideas = gemini(f"""Suggest 36 real historical incidents for a storytelling documentary channel, 6 from each category: {cats}.
Choose ones that are already hugely popular (famous documentaries, millions of views), with a strong mystery, danger or survival hook.
Our best past videos: {best_past}. Never suggest these: {sorted(covered)}.
Return JSON {{"topics":["exact English Wikipedia article title"]}}""")["topics"]
    ideas = [t for t in dict.fromkeys(ideas) if t.strip().lower() not in covered]
    ranked = sorted(((pageviews(t, 90), t) for t in ideas), reverse=True)[:8]     # shortlist by reader demand
    scored = []
    for views, t in ranked:
        comp = competitors(t + " documentary")
        yt = statistics.median([c["views"] for c in comp[:3]]) if comp else 0
        scored.append({"wiki": t, "wiki_views": views, "youtube_views": yt, "competitors": comp})
    top = lambda k: max((math.log1p(s[k]) for s in scored), default=1) or 1
    w, y = top("wiki_views"), top("youtube_views")
    for s in scored:
        s["score"] = round(40 * math.log1p(s["wiki_views"]) / w + 60 * math.log1p(s["youtube_views"]) / y, 1)
    scored.sort(key=lambda s: -s["score"])
    print("TOPIC RANKING (score, wiki views 90d, typical top YouTube views):")
    for s in scored: print(f"  {s['score']:5} {s['wiki_views']:>9} {int(s['youtube_views']):>11}  {s['wiki']}")
    for s in scored:
        title, text = wiki_source(s["wiki"])
        if len(text) > 6000 and title.lower() not in covered:
            return {**s, "type": "history", "wiki": title, "source": text, "headlines": []}
    raise SystemExit("no good source article")

def pick(all_history, own_history, forced=""):
    covered = {str(h.get("wiki")).strip().lower() for h in all_history}
    if forced:
        title, text = wiki_source(forced)
        if len(text) < 1500: raise SystemExit("TOPIC: article not found or too short")
        return {"type": "history", "wiki": title, "source": text, "headlines": [], "competitors": competitors(title)}
    mine = {str(h.get("wiki")).strip().lower() for h in own_history}   # each channel may cover the same news once
    news = breaking_news(mine)
    if news: return news
    best = [h["title"] for h in sorted(own_history, key=lambda h: h.get("views", 0), reverse=True)[:5]]
    return history_topic(covered, best)
