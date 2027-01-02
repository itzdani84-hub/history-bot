"""Tries every saved key with one small reading question. Posts nothing, changes nothing, uses no video or voice quota.
Run it on GitHub: Actions -> "Check my keys" -> Run workflow. The log of this repo is public, so only names are shown, never a key."""
import os, subprocess, sys, time
import requests

GRAPH = "https://graph.facebook.com/v26.0"
CHANNELS = (("EN", "English"), ("HI", "Hindi"))
NEEDS = {"pages_manage_posts": "Facebook posts", "instagram_content_publish": "Instagram posts"}
R, bad = [], []
key = lambda n: os.getenv(n, "").strip()


def get(url, **k):
    """The answer as a dict, or a RuntimeError with only the service's own short message (an address could contain a key)."""
    try: r = requests.request(k.pop("method", "GET"), url, timeout=60, **k)
    except requests.RequestException as e: raise RuntimeError(f"no answer ({type(e).__name__}), please try again later")
    try: d = r.json()
    except ValueError: d = {}
    if r.ok: return d
    e = d.get("error") if isinstance(d, dict) else None
    raise RuntimeError(f"refused ({r.status_code}): " + str((e.get("message") if isinstance(e, dict) else d.get("error_description") or e) or "no reason given")[:160])


def look(what, names, job):
    gone = [n for n in names if not key(n)]
    if gone: R.append(f"➖ {what}: not saved ({', '.join(gone)})"); return
    try: R.append(f"✅ {what}: {job()}")
    except Exception as e: bad.append(what); R.append(f"❌ {what}: {e if isinstance(e, RuntimeError) else type(e).__name__}")


def youtube(c):
    t = get("https://oauth2.googleapis.com/token", method="POST", data=dict(client_id=key("YT_CLIENT_ID"), client_secret=key("YT_CLIENT_SECRET"), refresh_token=key(f"YT_REFRESH_TOKEN_{c}"), grant_type="refresh_token"))["access_token"]
    I = get("https://www.googleapis.com/youtube/v3/channels", params=dict(part="snippet", mine="true"), headers={"Authorization": f"Bearer {t}"}).get("items")
    if not I: raise RuntimeError("the key works, but it has no channel")
    return I[0]["snippet"]["title"]


def graph(what, c, fields):
    return get(f"{GRAPH}/{what}", params={"fields": fields}, headers={"Authorization": f"OAuth {key('FB_PAGE_TOKEN_' + c)}"})


def life(c):
    """Until when the Page key works, and whether it is still allowed to post."""
    t = key(f"FB_PAGE_TOKEN_{c}"); d = get(f"{GRAPH}/debug_token", params={"input_token": t}, headers={"Authorization": f"OAuth {t}"})["data"]
    if not d.get("is_valid"): raise RuntimeError("the key is no longer valid, a new one is needed")
    lost = [v for k, v in NEEDS.items() if k not in d.get("scopes", []) and (k != "instagram_content_publish" or key(f"IG_USER_ID_{c}"))]
    if lost: raise RuntimeError("no permission any more for " + " and ".join(lost))
    end = d.get("expires_at") or 0
    if end and end - time.time() < 7 * 86400: raise RuntimeError(f"ends in {max(0, (end - time.time()) / 86400):.1f} days, a new one is needed")
    return "may post, " + ("never expires" if not end else time.strftime("works until %d %b %Y", time.gmtime(end)))


def modal():
    if subprocess.run([sys.executable, "-m", "modal", "volume", "list"], capture_output=True, timeout=120).returncode: raise RuntimeError("the key is not accepted")
    return "accepted"


def main():
    for c, name in CHANNELS:
        look(f"{name} YouTube", ("YT_CLIENT_ID", "YT_CLIENT_SECRET", f"YT_REFRESH_TOKEN_{c}"), lambda: youtube(c))
        look(f"{name} Facebook", (f"FB_PAGE_ID_{c}", f"FB_PAGE_TOKEN_{c}"), lambda: graph(key(f"FB_PAGE_ID_{c}"), c, "name")["name"])
        look(f"{name} Facebook key", (f"FB_PAGE_TOKEN_{c}",), lambda: life(c))
        look(f"{name} Instagram", (f"IG_USER_ID_{c}", f"FB_PAGE_TOKEN_{c}"), lambda: "@" + graph(key(f"IG_USER_ID_{c}"), c, "username")["username"])
    look("Gemini", ("GEMINI_API_KEY",), lambda: get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1}, headers={"x-goog-api-key": key("GEMINI_API_KEY")}) and "accepted")
    look("Groq", ("GROQ_API_KEY",), lambda: get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {key('GROQ_API_KEY')}"}) and "accepted")
    look("Modal", ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"), modal)
    look("Pixabay", ("PIXABAY_API_KEY",), lambda: "accepted" if "hits" in get("https://pixabay.com/api/", params={"key": key("PIXABAY_API_KEY"), "q": "sea", "per_page": 3}) else "no answer")
    text = "🔑 History bot keys\n" + "\n".join(R) + ("\n\nPlease renew: " + ", ".join(bad) if bad else "\n\nEverything that is saved works."); print(text)
    if key("TELEGRAM_BOT_TOKEN") and key("TELEGRAM_CHAT_ID"):
        try: get(f"https://api.telegram.org/bot{key('TELEGRAM_BOT_TOKEN')}/sendMessage", method="POST", data={"chat_id": key("TELEGRAM_CHAT_ID"), "text": text}); print("✅ Telegram: message sent")
        except RuntimeError as e: bad.append("Telegram"); print(f"❌ Telegram: {e}")
    else: print("➖ Telegram: not saved")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__": main()
