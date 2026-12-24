"""Title, description, tags, hashtags and the thumbnail idea, built from real search data."""
import json, re
import requests
from common import gemini

def suggestions(query):
    """What people actually type into YouTube search (autocomplete)."""
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search", timeout=20,
            params={"client": "firefox", "ds": "yt", "q": query})
        return r.json()[1][:10]
    except Exception: return []

def plan(topic, script, channel):
    name = re.sub(r"\s*\(.*?\)", "", topic["wiki"])
    typed = list(dict.fromkeys(q for x in (name, name + " story", name + (" hindi" if channel == "hi" else " documentary")) for q in suggestions(x)))
    lang = "Roman Hinglish (searchable names kept in English)" if channel == "hi" else "English"
    story = " ".join(s["say"] for s in script["scenes"])[:9000]
    m = gemini(f"""You are a YouTube SEO and packaging expert. Language of title and description: {lang}.
REAL SEARCHES people type: {typed}
TOP VIDEOS on this topic (title, views, tags): {json.dumps(topic.get('competitors', []), ensure_ascii=False)}
STORY: {story}
Rules: everything must be true to the story (no clickbait the video does not deliver); never copy a competitor title.
- titles: 6 options, 45-70 characters, main search phrase near the start plus a curiosity gap; then "best" = index of the strongest.
- description: 3 short original paragraphs. The first 150 characters contain the main search phrase and a hook. Use related search phrases naturally. No hashtags, links or timestamps.
- tags: 15-20, specific to broad, taken from the real searches and competitor tags where relevant.
- hashtags: exactly 3.
- thumb_text: 2-4 punchy words that ADD curiosity and do not repeat the title.
- thumb_scene: one vivid picture for the thumbnail: a single focal subject, strong emotion or danger, historically accurate clothing and objects.
Return JSON {{"titles":[],"best":0,"description":"","tags":[],"hashtags":[],"thumb_text":"","thumb_scene":""}}""")
    title = m["titles"][int(m.get("best", 0)) % len(m["titles"])].replace("<", "").replace(">", "")[:100]
    tags, size = [], 0
    for t in m["tags"]:
        t = re.sub(r'[<>,"]', "", str(t)).strip()
        if t and size + len(t) + 3 <= 450: tags.append(t); size += len(t) + 3      # YouTube limit is 500 incl. quotes
    hashtags = " ".join("#" + re.sub(r"\W", "", h) for h in m["hashtags"][:3])
    return {**m, "title": title, "tags": tags, "hashtags": hashtags, "searches": typed}
