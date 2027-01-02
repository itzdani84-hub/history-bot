"""The last safety checks, so that no platform removes a video: the finished pictures (free, on this machine) and the whole text before anything is drawn.
If a check itself cannot run, the video goes on as before and the Telegram report says so."""
import json, re
from pathlib import Path

SKIPPED = Path("history_skipped.json")      # stories that were stopped; the name starts with history_ so that they are never picked again and are saved with the rest
NOTES = []                                  # lines for the Telegram report

# ---------- pictures ----------
NEVER = {"FEMALE_GENITALIA_EXPOSED": .3, "MALE_GENITALIA_EXPOSED": .3, "ANUS_EXPOSED": .3, "FEMALE_BREAST_EXPOSED": .4, "BUTTOCKS_EXPOSED": .4}
WITH_CHILD = {**{k: .25 for k in NEVER}, "MALE_BREAST_EXPOSED": .3, "BELLY_EXPOSED": .3}      # with a baby or child in the picture also a bare chest or belly
_eye = None


def eye():
    global _eye
    if _eye is None:
        try:
            from nudenet import NudeDetector
            _eye = NudeDetector()
        except Exception as e:
            _eye = False; print("picture safety check not available:", repr(e)[:150]); NOTES.append("⚠️ The picture safety check could not run today. Please look through the video once.")
    return _eye


def undressed(picture, child=False):
    """What is wrong with this picture, or "" when it is fine (or cannot be checked)."""
    data = picture[0] if isinstance(picture, tuple) else picture
    if not isinstance(data, bytes) or not eye(): return ""
    try:
        limits = WITH_CHILD if child else NEVER
        return ", ".join(sorted({d["class"].lower() for d in eye().detect(data) if d["score"] >= limits.get(d["class"], 9)}))
    except Exception as e: print("one picture not checked:", repr(e)[:100]); return ""


COVER = " Everyone in the picture, of every age, is fully dressed in thick ordinary clothes with long sleeves, covered from the neck to the feet."

# ---------- words ----------
RULES = """- a child as the victim, as a killer or as the accused; a missing or kidnapped child; any abuse of a child; any sexual hint near a child
- sexual violence or sexual content of any kind
- suicide or self-harm told in detail, shown, or as the main subject
- a terror attack, a mass shooting, a massacre or a serial killer as the main subject, or praise for a violent group or person
- hate against a religion, people or country
- cruel details of wounds, torture, blood or dead bodies, in words or in a picture description
- a real person who was never convicted called guilty as if it were proven
- a picture description with a baby or child who is not fully dressed, is bathed, fed at the breast, hurt or dead"""


def text_of(s):
    rows = [f"TITLE: {s.get('title', '')}", f"THUMBNAIL WORDS: {s.get('thumb_text', '')}", f"DESCRIPTION: {s.get('description', '')}", f"TAGS: {', '.join(map(str, s.get('tags') or []))}", f"QUESTION: {s.get('question', '')}"]
    rows += [f"SHORT: {w.get('title', '')} | {w.get('hook', '')} | {w.get('question', '')}" for w in s.get("shorts") or [] if isinstance(w, dict)]
    rows += [f"THUMBNAIL PICTURE: {p}" for p in s.get("thumb_prompts") or []]
    for n, x in enumerate(s["scenes"], 1):
        rows.append(f"{n}. SAYS: {x.get('caption') or x.get('say', '')}")
        rows += [f"   {n}.{k} PICTURE: {p}" for k, p in enumerate(x.get("images") or [], 1)]
    return "\n".join(rows)


def _ask(ask, s):
    a = ask(f"""You are the safety editor of a history channel. Decide whether Facebook, Instagram or YouTube could remove this video or stop recommending it.
Look only for these things:
{RULES}
Ordinary history is fine and must NOT be stopped: shipwrecks, air crashes, disasters, expeditions, old wars and battles, robberies, people who died, children mentioned in passing as passengers or family members, calm words such as "killed" or "bodies were found".
"stop" only if the STORY ITSELF is about one of these things, so that changing a few words cannot help. Otherwise "ok".
"pictures": only picture descriptions that break a rule, written again in the same style, 15 to 45 words, with everybody calm, unhurt and fully dressed. Usually an empty list.
Return JSON: {{"verdict": "ok" or "stop", "reason": "under 20 words", "pictures": [{{"scene": number, "picture": number, "prompt": "the new description"}}]}}

{text_of(s)}""")
    if not isinstance(a, dict) or str(a.get("verdict")).lower() not in ("ok", "stop"): raise ValueError("no clear answer")
    return a


def check_text(ask, s, harm):
    """Returns the reason why this video must not be posted, or "". A stop needs two answers that agree, so that one mistake cannot cost a day.
    harm = the word filter of topics.py for children, read over the finished English text as well."""
    spoken = " ".join(str(x.get("say", "")) for x in s["scenes"])
    found = harm.search(" . ".join([str(s.get("title", "")), str(s.get("description", "")), spoken]))
    try:
        a = _ask(ask, s)
        for f in a.get("pictures") or []:
            try:
                n, k, p = int(f["scene"]) - 1, int(f["picture"]) - 1, " ".join(str(f["prompt"]).split())
                if n >= 0 and k >= 0 and 40 <= len(p) <= 700: s["scenes"][n]["images"][k] = p; print(f"  picture {n + 1}.{k + 1} made safe")
            except (KeyError, ValueError, IndexError, TypeError): continue
        if str(a["verdict"]).lower() == "stop":
            b = _ask(ask, s)
            if found or str(b["verdict"]).lower() == "stop": return str(a.get("reason") or "risky story")[:200]
            print("SAFETY CHECK: two different answers, the story stays:", a.get("reason"))
    except Exception as e:
        print("safety check of the text failed:", repr(e)[:150])
        if found: return f"words about harm to a child: {found.group(0)[:80]}"
        NOTES.append("⚠️ The safety check of the text could not run today. Please read the title and the script once.")
        return ""
    print("SAFETY CHECK: the text is fine" + (f" (looked at: {found.group(0)[:60]})" if found else "")); return ""


def remember(wiki, reason, today):
    old = json.loads(SKIPPED.read_text()) if SKIPPED.exists() else []
    SKIPPED.write_text(json.dumps((old + [{"wiki": wiki, "why": reason, "date": today}])[-300:], ensure_ascii=False, indent=1))


def stopped():
    try: return {str(x.get("wiki", "")).strip().lower() for x in json.loads(SKIPPED.read_text())}
    except Exception: return set()
