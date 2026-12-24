import base64, json, os, sys, time, datetime
import requests

UA = {"User-Agent": "reel-bot/1.0 (personal video project)"}
TEXT_MODELS = ["gemini-flash-latest", "gemini-3.5-flash", "gemini-3.5-flash-lite"]

def gemini(prompt, images=(), fatal=True):
    """JSON answer from Gemini, with model fallback. images = list of JPEG/PNG bytes to look at."""
    parts = [{"text": prompt}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(i).decode()}} for i in images]
    for model in TEXT_MODELS:
        for attempt in range(3):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=300,
                    json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
                if r.ok: return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                print(model, r.status_code, r.text[:250])
                if r.status_code in (400, 404) or "PerDay" in r.text: break
            except Exception as e: print(model, type(e).__name__, e)
            time.sleep(30 * (attempt + 1))
    if fatal: sys.exit("Gemini failed on all models")
    raise RuntimeError("Gemini unavailable")

def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=c)

def youtube_read():
    """Searching needs an API key (or a token with read scope; an upload-only token cannot search)."""
    if os.getenv("YT_API_KEY"):
        from googleapiclient.discovery import build
        return build("youtube", "v3", developerKey=os.environ["YT_API_KEY"])
    return youtube()

def today(): return datetime.datetime.now(datetime.timezone.utc).date()
