import array, math, wave, asyncio, base64, json, os, random, re, subprocess, sys, time
from pathlib import Path
import requests

NICHE = "real incidents from history, told as gripping true stories"
import datetime
CHANNEL = os.getenv("CHANNEL") or ("en" if datetime.date.today().toordinal() % 2 else "hi")
LANGS = {
    "en": {"voice": "en-US-AndrewMultilingualNeural", "rate": "-4%", "pitch": "-3Hz", "gemini": "Charon", "style": "calm, serious documentary narrator, measured pace, quiet suspense", "say": "1-2 sentences of calm spoken English", "caption": "exactly the same text as say"},
    "hi": {"voice": "hi-IN-MadhurNeural", "rate": "-2%", "pitch": "-4Hz", "gemini": "Algieba", "style": "calm, serious Urdu documentary narrator, measured pace, quiet suspense", "say": "1-2 sentences of calm spoken Urdu-flavoured Hindustani (the everyday Urdu words a Pakistani documentary narrator uses, such as waqiat, pur-israr, haqeeqat), written in Devanagari so the voice reads it correctly", "caption": "the same words written in Roman Hinglish"},
}
VOICE = LANGS[CHANNEL]["voice"]
RENDER_MINUTES = 9
STYLE = 0  # music bed number
BRAND_THEME = 0  # one fixed look for the channel: colours, fonts, layout and art style
ASK = {k: f"one short question to the viewer about this part, {v}, 40 to 85 characters, ending with a question mark. It names the situation of this part and asks what the VIEWER would do there, never what happened, with TWO choices joined by the word '{o}', like: {e} Each part has a different situation and different choices, never this example. "
          "The situation must be true to this script. Respectful to victims, nothing about the guilt of real people, not answerable with yes or no, and never the words comment, like, share or tag" for k, v, o, e in (
    ("hi", "in simple Roman Urdu/Hindi (Latin letters)", "ya", "Toofan aa raha ho, aap jahaz par rukte ya kashti mein utar jaate?"),
    ("en", "in simple English", "or", "A storm is coming: would you stay on the ship, or take the small boat?"))}
WINNERS = []  # themes that get extra turns today (themes.py)
PLAYLISTS = ["Survival Stories", "Disasters", "Unsolved Mysteries", "Escapes and Heists", "Expeditions", "Wars and Spies", "History"]
LEGEND_NOTE = {"en": "A legend-style tale. Nothing in it is confirmed, and parts are imagined for storytelling.",
               "hi": "Lok-kahani andaaz ki daastaan. Is ki koi tasdeeq nahi, aur kuch hissay kahani ke liye tasawwur kiye gaye hain."}
PUBLISH_UTC = {"en": 19, "hi": 13}  # 2 PM US Eastern (winter) / 6 PM Pakistan
OUT = Path("out"); OUT.mkdir(exist_ok=True)
HIST = Path(f"history_{CHANNEL}.json")
if os.getenv(f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"):
    os.environ["YT_REFRESH_TOKEN"] = os.environ[f"YT_REFRESH_TOKEN_{CHANNEL.upper()}"]

PREVIEW = os.getenv("PREVIEW") == "true"  # short sample, never uploads
if PREVIEW: os.environ["UPLOAD"] = "false"

def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout
def duration(p): return float(sh("ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(p)))

def youtube(api="youtube", version="v3"):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token")
    return build(api, version, credentials=c)

def add_pictures(scenes):
    ua = {"User-Agent": "reel-bot/1.0 (personal video project)"}
    credits, used = [], set()
    for s in scenes:
        time.sleep(1)
        try:
            r = requests.get("https://commons.wikimedia.org/w/api.php", headers=ua, timeout=30, params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 15,
                "gsrsearch": s.get("search", "") + " filetype:bitmap", "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata", "iiurlwidth": 1280})
            r.raise_for_status()
            for page in sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda x: x["index"]):
                info = page["imageinfo"][0]; meta = info.get("extmetadata", {})
                lic = meta.get("LicenseShortName", {}).get("value", "")
                free = lic.lower().startswith(("public domain", "pd", "cc0"))
                if not free or info["mime"] not in ("image/jpeg", "image/png") or page["title"] in used: continue
                img = requests.get(info.get("thumburl", info["url"]), headers=ua, timeout=60); img.raise_for_status()
                s["image"] = f"data:{info['mime']};base64," + base64.b64encode(img.content).decode()
                used.add(page["title"])
                author = re.sub("<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()[:60]
                credits.append(f"{author or 'Unknown'}, {lic}: {info['descriptionurl']}")
                break
        except Exception as e: print("picture skipped:", e)
        print(s.get("search"), "->", "picture" if "image" in s else "emoji")
    return credits

USED = Path("used_clips.json")
from render import CLIP_FPS
NO_REPEAT = 600  # a clip can return only after this many other clips

def add_clips(scenes):
    key = os.getenv("PIXABAY_API_KEY")
    used = json.loads(USED.read_text()) if USED.exists() else []
    # Random stock videos did not match the story (a green summer forest in a snow story), so they are off.
    if not key or os.getenv("CLIPS") != "on": return used
    recent, found = set(used[-NO_REPEAT:]), {}
    for i, s in enumerate(scenes):
        q = (s.get("clip") or "").strip().lower()
        if q not in ("ocean waves", "storm clouds", "campfire", "fog", "desert dunes", "forest", "mountains", "rain", "night sky"): continue  # nothing man-made or modern
        try:
            if q not in found:
                r = requests.get("https://pixabay.com/api/videos/", params={"key": key, "q": q, "per_page": 100, "safesearch": "true", "video_type": "film"}, timeout=30)
                if not r.ok: print("Pixabay", r.status_code); continue
                found[q] = r.json()["hits"]
            fresh = [h for h in found[q] if h["id"] not in recent]
            if not fresh: continue
            hit = random.choice(fresh[:25])
            src, d = OUT/f"clip{i}.mp4", OUT/f"clip{i}"; d.mkdir(exist_ok=True)
            data = requests.get(hit["videos"]["medium"]["url"], timeout=120); data.raise_for_status(); src.write_bytes(data.content)
            sh("ffmpeg","-y","-stream_loop","-1","-i",str(src),"-t",str(min(4.0, s["end"] - s["start"])),"-an",
               "-vf",f"fps={CLIP_FPS},scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080","-q:v","4",str(d/"%05d.jpg"))
            s["frames"] = [f.resolve().as_uri() for f in sorted(d.glob("*.jpg"))]
            s["image"] = "data:image/jpeg;base64," + base64.b64encode((d/"00001.jpg").read_bytes()).decode()
            recent.add(hit["id"]); used.append(hit["id"])
        except Exception as e: print("clip skipped:", type(e).__name__)
        print("clip", q, "->", "added" if "frames" in s else "kept picture")
    return used

PICTURES = 3     # for every scene
SMALLER = True   # draws at 1600 instead of 1920 (30% less to pay for) and enlarges here for free. False = full size as before
DRAW = (1600, 912) if SMALLER else (1920, 1088)

def enlarge(data):
    """The small picture at the size the video needs, a little sharpened. If that fails, the small one is used as it is."""
    try:
        import io
        from PIL import Image, ImageFilter, ImageOps
        img = Image.open(io.BytesIO(data)).convert("RGB")
        full = (1920, 1088) if img.width > img.height else (1088, 1920)
        if img.width >= full[0]: return data
        img = ImageOps.fit(img, full, Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 55, 2))
        out = io.BytesIO(); img.save(out, "JPEG", quality=92); return out.getvalue()
    except Exception as e: print("picture not enlarged:", type(e).__name__); return data
ART = ["cinematic photorealistic film still", "dramatic oil painting", "graphic novel art with bold ink", "vintage sepia photograph", "soft watercolor illustration", "detailed 3D render, moody light"]

PEOPLE = re.compile(r"HERO|\b(guests?|visitors?|dancers?|couples?|musicians?|band|orchestra|audience|onlookers?|bystanders?|rescuers?|firefighters?|nurses?|judges?|lawyers?|students?|mourners?|relatives|man|men|woman|women|boys?|girls?|child|children|person|people|crowd|crew|soldiers?|sailors?|officers?|guards?|villagers?|passengers?|survivors?|workers?|engineers?|scientists?|"
                    r"pilots?|captain|captives?|hostages?|prisoners?|police|commandos?|thieves|thief|family|families|father|mother|explorers?|doctors?|reporters?|priests?|king|queen|face|faces|hands)\b", re.I)
HAPPY = re.compile(r"\b(smil\w*|laugh\w*|grin\w*|joy\w*|happy|happily|cheer\w*|celebrat\w*|danc\w*|hug\w*|reunit\w*|reunion)\b", re.I)

def faces(prompt):
    """Without this the picture AI makes nearly everyone smile, also in the middle of a tragedy."""
    if HAPPY.search(prompt) or not PEOPLE.search(prompt): return ""
    return " Serious, tense, natural faces with closed mouths, eyes on what they are doing, unposed like a news photograph."

YOUNG = re.compile(r"\b(bab(?:y|ies)|newborns?|infants?|toddlers?|child|children|kids?|boys?|girls?|sons?|daughters?|schoolchildren|schoolboys?|schoolgirls?|pupils|teen\w*|young teenager|cradle|crib|cot|nursery|childbirth|birth|born|(?:[1-9]|1[0-7])[- ]years?[- ]old)\b", re.I)
BARE = re.compile(r"\b(?:half[- ])?(?:naked|nude|undress\w*|unclothed|topless|shirtless|bare[- ]?(?:chest\w*|back\w*|skin\w*|shoulder\w*|bod\w*|leg\w*|torso\w*)|in (?:his|her|their) underwear|underwear|nappy|diapers?|swimsuits?|loincloths?|wrapped in a towel)\b,?\s*", re.I)
NURSE = re.compile(r"\b(?:breast[- ]?feed\w*|nursing (?=(?:a|an|the|her|his)\b)|suckling|(?:being )?(?:bathed|bathing|washed|washing)(?= (?:a|an|the|her|his|their) (?:\w+ )?(?:bab|child|infant|newborn|son|daughter|boy|girl)))\b", re.I)

def dressed(prompt):
    """Every baby and child in a picture is fully dressed, always. Meta removed a video over one undressed baby."""
    if not YOUNG.search(prompt): return prompt
    p = re.sub(r"\s{2,}", " ", NURSE.sub("gently holding", BARE.sub("", prompt))).strip()
    p = re.sub(r"\b(newborn baby|newborn|baby|infant)\b(?! (?:clothes|blanket|bottle|carriage|shoes?|suit|bed))", r"\1 in a long-sleeved baby suit, wrapped in a thick blanket up to the chin,", p, count=1, flags=re.I)
    return p.rstrip(" ,.") + ". Every baby and every child is fully dressed in ordinary thick clothes with long sleeves, covered from the neck to the feet."

SITE = re.compile(r"\b(arenas?|amphitheat\w+|colosseum|stadium|circus|palaces?|castles?|temples?|streets?|squares?|forum|markets?|harbou?rs?|ports?|rooms?|halls?|interior|buildings?|architecture|courtyards?|crowds?|sunny|sunlight|bright|night|dawn|dusk|noon|midday|daylight|morning|evening)\b", re.I)

def place_of(s):
    """Where this one scene happens, so that a baby, a library and a battle do not all stand in front of the same building."""
    p = re.sub(r"\s+", " ", str(s.get("place") or "")).strip().rstrip(".")[:140]
    return f" The whole background is this place: {p}." if p else ""

STAGES = ((3, "baby"), (10, "small child"), (15, "young teenager with a smooth child's face, no beard, thin arms"), (20, "teenager with a smooth young face, no beard"), (40, "young adult"), (60, "middle-aged adult"), (200, "very old person with grey hair and wrinkles"))
def stage_of(age): return next(n for n, (top, _) in enumerate(STAGES) if age < top)

def age_of(value):
    m = re.search(r"\d+", str(value if value is not None else ""))
    return int(m.group()) if m and int(m.group()) < 115 else None

def hero_look(script, age):
    """How the main person looks at this age. One description for a whole life would put a grown man into his own childhood."""
    bare = lambda t: re.sub(r"^\s*HERO\s*:\s*", "", str(t or "")).strip().rstrip(".")
    hero = bare(script.get("hero"))
    if age is None: return hero
    looks = [(age_of(x.get("age")), bare(x.get("look"))) for x in script.get("hero_ages") or [] if isinstance(x, dict)]
    near = [(abs(a - age), look) for a, look in looks if a is not None and look and stage_of(a) == stage_of(age)]
    if near: look = min(near)[1]
    else:                                        # not described by the script: the same person without the words that belong to another age
        look = re.sub(r"\b(?:\d+[- ]years?[- ]old|(?:(?:short|long|full|thick|trimmed|light|neat) )*beard(?:ed)?|(?:leather|iron|bronze|metal|full) armou?r|in (?:his|her) (?:early |mid |late )?\w+ies|aged? \d+|muscular|athletic|beard(?:ed)?|stubble|moustache|wrinkle[sd]?|gr[ae]y|elderly|old|young|teenage|teenager|middle-aged|adult|armou?r|breastplate)\b", "", hero, flags=re.I)
    look = re.sub(r"\b\d+[- ]years?[- ]old\b", "", look, flags=re.I)
    if age < 18: look = re.sub(r"\bman\b", "boy", re.sub(r"\bwoman\b", "girl", look))
    look = re.sub(r"\s+", " ", re.sub(r"\s*,(?:\s*,)+", ",", look)).strip(" ,")
    return f"{look}, exactly {age} years old, a {STAGES[stage_of(age)][1]}"

def steady_ages(scenes):
    """The age of the main person for every scene, so that one person never gets two portraits by accident. A scene without an age takes it from
    its year, else from the nearest scene that has one. Grown-up ages close to the main age all become the main age: nobody changes in a few years."""
    known = {i: age_of(s.get("hero_age")) for i, s in enumerate(scenes)}
    known = {i: a for i, a in known.items() if a is not None}
    if not known: return [None] * len(scenes), None
    ages = list(known.values()); main = max(sorted(set(ages)), key=ages.count)
    born = sorted(year_of(scenes[i].get("year")) - a for i, a in known.items() if year_of(scenes[i].get("year")) is not None)
    out = []
    for i, s in enumerate(scenes):
        a = known.get(i)
        if a is None:
            y = year_of(s.get("year")); a = y - born[len(born) // 2] if born and y is not None else None
            if a is None or not min(ages) <= a <= max(ages): a = known[min(known, key=lambda k: abs(k - i))]
        out.append(main if min(a, main) >= 20 and abs(a - main) <= 10 else a)
    return out, main

def aged(prompt, age):
    """A prompt sometimes repeats an age; it must not fight the age of the scene."""
    if age is None: return prompt
    prompt = re.sub(r"\b\d+[- ]year[- ]old\b", f"{age}-year-old", prompt)
    return re.sub(rf"\b{age}-year-old((?: \w+)?) (man|woman)\b", lambda m: f"{age}-year-old{m[1]} {'boy' if m[2] == 'man' else 'girl'}", prompt) if age < 18 else prompt

def period(setting, scenes=()):
    """What every picture of the story shares: country, year and clothes. One building or one time of day in it would end up behind every
    picture, so those parts are left out when the scenes bring their own place."""
    parts = [x.strip() for x in str(setting or "").strip().rstrip(".").split(",") if x.strip()]
    if sum(bool(s.get("place")) for s in scenes) * 2 > len(scenes): parts = [x for x in parts if not SITE.search(x)]
    return f" Country, period and clothing: {', '.join(parts)}." if parts else ""

TRAFFIC = re.compile(r"\b(cars?|trucks?|lorr(?:y|ies)|vans?|bus(?:es)?|taxis?|ambulances?|vehicles?|traffic|streets?|roads?|highways?|parking|motorcycles?|carriages?|wagons?|carts?|convoys?|jeeps?|fire engines?)\b", re.I)
PAPER = re.compile(r"\b(signs?|pages?|papers?|signboards?|stamps?|stamped|newspapers?|headlines?|posters?|banners?|certificates?|licen[cs]es?|documents?|letters?|reports?|blackboards?|chalkboards?|labels?|plaques?|billboards?|marquees?|charts?|calendars?|folders?|files?|books?|paperwork|blueprints?|screens?)\b", re.I)
SAYS = re.compile(r"""[,\s]*\b(?:(?:that|which) (?:says?|reads?)|reading|saying|label+ed|titled|marked|stamped|(?:with|showing|bearing) the (?:words?|text|title|name|headline))(?: with| as)?\s*(?:"[^"]{1,80}"|“[^”]{1,80}”|(?<!\w)'[^']{1,80}'(?!\w))""", re.I)

def year_of(value):
    m = re.search(r"-?\d{1,4}", str(value if value is not None else ""))
    return int(m.group()) if m else None

def era_of(script, year):
    """How that time looked, in the writer's words: the entry of the last period that had begun by then."""
    eras = sorted(((year_of(x.get("from")), x) for x in script.get("eras") or [] if isinstance(x, dict) and year_of(x.get("from")) is not None), key=lambda x: x[0])
    if not eras or year is None: return None
    return ([x for y, x in eras if y <= year] or [eras[0][1]])[-1]

INSIDE = re.compile(r"\b(inside|indoors?|interior|rooms?|bedrooms?|bedside|beds?|wards?|hospitals?|clinics?|asylums?|laborator(?:y|ies)|labs?|offices?|stud(?:y|ies) (?:lined|filled|with)|librar(?:y|ies)|kitchens?|cellars?|basements?|corridors?|hallways?|courtrooms?|classrooms?|lecture halls?|parlou?rs?|dining|cabins?|desks?|sofas?|armchairs?|fireplaces?)\b", re.I)
OUTSIDE = re.compile(r"\b(outside|outdoors?|streets?|roads?|docks?|harbou?rs?|decks?|fields?|forests?|gardens?|courtyards?|squares?|markets?|beach(?:es)?|mountains?|platforms?|cemeter(?:y|ies))\b", re.I)
HEADGEAR = r"(?:hats?|caps?|bonnets?|bowlers?|fedoras?|homburgs?|cloches?|derbys?|derbies|berets?|trilb(?:y|ies)|boaters?)"
OVERCOAT = r"(?:overcoats?|greatcoats?|topcoats?|(?:heavy|winter|long|dark|thick|wool|woolen|woollen)(?: \w+)? coats?|scarves|scarf|gloves)"
PATIENT = re.compile(r"\b(patients?|hospitals?|wards?|asylums?|clinics?|sickbeds?)\b", re.I)
SEVERAL = re.compile(r"\b(crowds?|groups?|people|men|women|children|families|family|couples?|audience|onlookers?|bystanders?|soldiers|workers|villagers|passengers|students|mourners|relatives|doctors|nurses|patients|officers|guards|sailors|others|crew|several|many|dozens|hundreds|thousands|rows? of)\b", re.I)

def inside(scene, prompt):
    """True when the picture shows the inside of a building. What the picture itself says counts more than the place of the scene."""
    for text in (prompt, str((scene or {}).get("place") or "")):
        a, b = bool(INSIDE.search(text)), bool(OUTSIDE.search(text))
        if a != b: return a
    return (scene or {}).get("light") == "indoor"

def undressed_for_indoors(text):
    """The clothes of a time without hats and overcoats: named for every picture, they ended up on people in bed."""
    out = []
    for part in re.split(r"\s*;\s*", text):
        bits = [b for b in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", part) if b.strip()]
        kept = []
        for n, b in enumerate(bits):
            c = re.sub(rf"\s*\b(?:(?:under|with|in|wearing)\s+)?(?:(?!(?:men|women|and|with|in|wear|wearing)\b)[\w-]+\s+){{0,3}}?(?:{HEADGEAR}|{OVERCOAT})\b", "", b, flags=re.I).strip()
            if c == b.strip() or len(c.split()) > 2: kept.append(c)
            elif n == 0 and re.match(r"(?:men|women)\b", c, re.I): kept.append(re.match(r"\w+", c)[0] + " in")       # "men in dark hats, suits": the suits stay with the men
        t = ", ".join(kept).replace(" in, ", " in ")
        if len(t.split()) > 2: out.append(re.sub(r"\s+(?:in|with)$", "", t))
    return "; ".join(out)

def clothes(people, prompt, indoors):
    """Only the clothes this picture needs: of a man for one man, without hats and coats in a room, and nothing for a picture that names its own hat."""
    people = re.sub(r"\s*(?:[,;]\s*(?:and\s+)?|\band\s+)(?=women\b)", "; ", people, flags=re.I)
    if indoors and not re.search(rf"\b{HEADGEAR}\b", prompt, re.I): people = undressed_for_indoors(people)
    he, she = (bool(re.search(rf"\b(?:{w})\b", prompt, re.I)) for w in ("man|men|boys?|father|husband|king|priest", "woman|women|girls?|mother|wife|queen|nurses?"))
    m = re.match(r"(.*?)[;,.]?\s*\b((?:and )?women\b.*)", people, re.I | re.S)
    if m and he != she and not re.search(r"\b(people|crowds?|famil(?:y|ies)|couples?|audience|passengers|villagers)\b", prompt, re.I):
        part = re.sub(r"^and ", "", (m[1] if he else m[2]).strip(" ;,."), flags=re.I)
        if len(part.split()) > 3: people = part
        elif he and not she and re.match(r"women\b", people, re.I): people = ""          # nothing was left for the man
    return people.strip(" ;,.")

MODERN = re.compile(r"\b(laborator(?:y|ies)|labs?|offices?|universit(?:y|ies)|conference|seminar|classrooms?|lecture|museums?|archives?|librar(?:y|ies)|studio|meeting)\b", re.I)
LONG_AGO = re.compile(r"\b(ships?|fleets?|galleys?|shipwrecks?|boats?|rowers?|rowing|oars?|camels?|caravans?|chariots?|cavalry|horse(?:s|men)?|soldiers?|warriors?|arm(?:y|ies)|archers?|raiders?|battle\w*|palaces?|villagers?|peasants?|farmers?|harvest\w*|king|queen|pharaoh|emperor)\b", re.I)
NOW = re.compile(r"\b(computers?|laptops?|monitors?|microscopes?|tablet computers?|lab coats?|gloves|scholars?|scientists?|researchers?|historians?|archaeologists?|professors?|glass case|display|model|replica|photos?|photographs?|screens?|projector|excavat\w*|modern|relief|statue|carving|painting|map)\b", re.I)
SHIPS = re.compile(r"\b(ships?|warships?|fleets?|galleys?|boats?|vessels?|harbou?rs?|ports?|docks?)\b", re.I)
SHIP_WORD = re.compile(r"\b(ships?|warships?|galleys?|boats?|vessels?|barges?|brigs?|brigantines?|schooners?|steamers?|sails?|sailing|hulls?|masts?|oars?|rafts?|canoes?|longships?|triremes?)\b", re.I)

def scene_of(scenes, scene, prompt):
    """The scene a picture belongs to. A picture of long ago inside a scene that talks about scholars of today gets neither their room nor
    their year: that put a ship into an office and camels into a laboratory."""
    if not scene or not MODERN.search(str(scene.get("place") or "")) or NOW.search(prompt) or not LONG_AGO.search(prompt): return scene
    old = [y for y in (year_of(s.get("year")) for s in scenes) if y is not None and y < 1900]
    return {**scene, "place": "", "light": "", "year": max(set(old), key=old.count)} if old else scene

def transport(text, ships):
    """Of 'wooden sailing ships with one mast; two-wheeled chariots' only the ships, or only what moves on land."""
    parts = [p.strip() for p in re.split(r"\s*[;,]\s*(?:and\s+)?|\s+and\s+(?=(?:[\w-]+\s+){0,4}(?:ships?|boats?|galleys?|carts?|wagons?|chariots?|carriages?|cars?|trucks?|trains?)\b)", text) if p.strip()]
    out, sea = [], False
    for p in parts:
        if SHIP_WORD.search(p): sea = True
        elif re.search(r"\b(carts?|wagons?|chariots?|carriages?|cars?|sedans?|trucks?|lorries|buses|trains?|trams?|horses?|donkeys?|oxen|camels?|motor\w*|vans?|coaches|bicycles?|mules?)\b", p, re.I): sea = False
        if sea == ships: out.append(p)
    return ", ".join(out)

def near(year, start):
    """Whether the looks noted for the year `start` are right for `year`. Looks change fast in modern times and slowly long ago."""
    back, on = (10, 15) if year >= 1850 else (30, 60) if year >= 1500 else (100, 150)
    return -back <= year - start <= on

def century(year):
    n = (abs(year) - 1) // 100 + 1; end = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{end} century{' BC' if year < 0 else ''}"

def when(script, scenes, scene, prompt):
    """The time and country of one picture. Clothes are named only when people are in it and vehicles only when the picture is about traffic:
    whatever is named gets drawn, and that put old cars into a hotel hall and men in suits around a close-up of a bolt."""
    years = [y for y in (year_of(s.get("year")) for s in scenes) if y is not None]
    year = year_of(scene.get("year")) if scene else None
    if year is None and years: year = max(set(years), key=years.count)
    era = era_of(script, year)
    if not era: return period(script.get("setting"), scenes)
    if not near(year, year_of(era["from"])): era = {}          # better none than those of another age: 1580 got the cars of 1917
    bare = lambda k: re.sub(r"\s+", " ", str(era.get(k) or "")).strip().rstrip(".")[:170]
    text = prompt + " " + str((scene or {}).get("place") or "")
    country = str(script.get("country") or "").strip().rstrip(".")[:40]
    out = f" {country + ', ' if country else ''}{'the year ' if year > 0 else ''}{abs(year)}{' BC' if year < 0 else ''}."
    if PEOPLE.search(prompt):
        indoors = inside(scene, prompt)
        sick = [t for w, t in ((r"patients?|sick|ill|in bed|on a bed", "the patient wears a plain nightshirt"), (r"doctors?|physicians?|surgeons?|nurses?", "medical staff wear white"))
                if re.search(rf"\b(?:{w})\b", prompt, re.I)] if indoors and year >= 1850 and PATIENT.search(text) else []
        if prompt.startswith("HERO") and not SEVERAL.search(prompt): pass          # the central person brings their own clothes
        elif sick: out += f" In the style of that year {' and '.join(sick)}, bareheaded."
        else:
            wear = clothes(bare("people"), prompt, indoors) if bare("people") else f"plain {century(year)} clothing" if year < 1850 else ""
            if wear: out += f" {'Dressed' if indoors else 'People look'} like this: {wear}{', bareheaded' if indoors and 1700 <= year and not re.search(HEADGEAR, prompt + wear, re.I) else ''}."
        if not SEVERAL.search(prompt): out += " Only the people described are in the picture."
    land, sea = transport(bare("vehicles"), False), transport(bare("vehicles"), True)
    if SHIPS.search(prompt):
        sea = sea or ("small wooden ships with a rounded hull, one mast, one square sail and rows of oars" if year < 1300 else "")
        if sea: out += f" Ships float on the water and look like this: {sea}."
    if TRAFFIC.search(text if year >= 1850 else re.sub(r"\b(?:streets?|roads?)\b", "", prompt)):          # an old street is not full of carts, and never of ships
        if land: out += f" Vehicles look like this: {land}."
        elif year < 1830: out += " Vehicles look like this: wooden carts and wagons pulled by horses or oxen."
    return out

def unwritten(prompt):
    """The picture AI cannot spell. Words it is asked to write are taken out, and paper or signs stay too blurred to read."""
    prompt = prompt.strip().rstrip("."); p = SAYS.sub("", prompt)
    return p, " All writing is tiny, blurred and out of focus." if p != prompt or PAPER.search(p) else ""

def check_pictures(s):
    """Before anything is drawn, a second look at every picture description next to the words spoken over it. Only wrong ones are written again.
    A free text question; if it fails, the pictures stay as they are."""
    rows = [f"{n}. [{'age of the central person: ' + str(x['hero_age']) + '; ' if x.get('hero_age') not in (None, '') else ''}year: {x.get('year', '')}; place: {x.get('place', '')}; light: {x.get('light', '')}] SAYS: {x.get('say', '')}\n"
            + "\n".join(f"   {n}.{k} {p}" for k, p in enumerate(x.get("images") or [], 1)) for n, x in enumerate(s["scenes"], 1)]
    ages = "; ".join(f"at {x.get('age')}: {x.get('look')}" for x in s.get("hero_ages") or [] if isinstance(x, dict))
    a = gemini(f"""You are the strict continuity editor of a history documentary. Below is every scene: what the narrator SAYS and the descriptions of the pictures shown at that moment.
Story: {s.get('title', '')}. Time and country: {s.get('setting', '')}. Central person (HERO): {s.get('hero', '') or 'none'}. {ages}
Find the pictures a careful viewer would call wrong, for example:
- the wrong age: a grown man while his childhood is told, a young man when he is old
- the wrong person: the central person although somebody else is meant, a man for a woman, a person alive after their death or still a stranger before they appear
- the wrong moment: a wedding, a battle or a death that is not being told here; an outcome shown before it happens
- the wrong place, season, weather or time of day; the wrong number of people or things
- a feeling that does not fit, such as laughing people in a murder
- an object, vehicle, uniform, weapon or building that did not exist yet, or one that was already decades old by the year of the scene (hats and round 1940s cars in 1981), or a word so vague that a wrong one would be drawn
- things of a later age in an old story: armour, helmets, columns, thrones, flags, bound books and ships with several masts that came centuries after the year of the scene (in 1200 BC no Roman armour, Greek temple columns, riders with flags or paper books: linen and wool, bronze spears, mud-brick walls, clay tablets, ships with one sail)
- two worlds in one picture: every picture of a scene is drawn in the place of that scene, so a ship, camels or warriors cannot be in a scene whose place is an office or a laboratory. Describe what the scholar there really holds or looks at instead
- the central person shown as a stranger: the narrator says what the central person does (writes, rules, flees), but the picture shows an unnamed man, king or writer doing it without HERO: at the start. Write it again with HERO: at the start. Other people never get HERO:
- a part inside a building shown outdoors, or the outside shown for something that happened inside
- people standing calmly around in danger, or suits and party clothes on people doing dirty work
- a picture whose main subject is writing: a sign, a stamp, a headline, a page, a chart. The picture AI cannot spell. Show the people or the object instead
- a technical part only named and not described: say its shape, size, material and what is broken, so that it cannot become something else
- a picture that has nothing to do with the sentence
Leave every good picture alone. Do not change pictures for taste. For each wrong one write the full new description in English in the same style, 15 to 45 words. Keep HERO: at the start if the central person is the main subject and never write their age or looks after it; otherwise do not use HERO.
Return JSON: {{"fix": [{{"scene": number, "picture": number, "wrong": "what is wrong in under 12 words", "prompt": "the new description"}}]}}. An empty list if all is right.

{chr(10).join(rows)}""")
    done = 0
    for f in (a.get("fix") if isinstance(a, dict) else a) or []:
        try:
            n, k, p = int(f["scene"]) - 1, int(f["picture"]) - 1, " ".join(str(f["prompt"]).split())
            pics = s["scenes"][n]["images"]
            if n < 0 or k < 0 or not 40 <= len(p) <= 700 or p == pics[k]: continue
            pics[k] = p; done += 1; print(f"  picture {n + 1}.{k + 1} changed: {str(f.get('wrong', ''))[:90]}")
        except (KeyError, ValueError, IndexError, TypeError): continue
    print("PICTURE CHECK:", done, "of", sum(len(x.get("images") or []) for x in s["scenes"]), "descriptions corrected")

ORDER = "एक|दो|तीन|चार|पांच|पाँच|पाच|छह|छः|सात|आठ|नौ|दस"
def no_stage_talk(scenes):
    """The narrator never says 'scene five': that is a word from the instructions, not from the story."""
    for s in scenes:
        for k in ("say", "caption"):
            t = re.sub(rf"(?:सीन|दृश्य)\s*(?:नंबर\s*)?(?:\d+|(?:{ORDER})(?!\S))", "शुरुआत", str(s.get(k) or ""))
            t = re.sub(r"(?<!the )(?<!crime )\bscene\s*(?:number\s*)?(?:\d+|one|two|three|four|five|six|ek|do|teen|cha+r|pa+nch|chhe)\b(?!\s+(?:hours?|minutes?|days?|weeks?|months?|years?|men|women|people))",
                       "the beginning" if CHANNEL == "en" else "shuruaat", t, flags=re.I)
            if t != s.get(k) and s.get(k): print("stage talk taken out:", s[k][:80]); s[k] = t

def ai_images(scenes, theme, script, hist=(), tall=()):
    """tall: numbers of the scenes that appear in a Short. They also get upright pictures that fill a phone screen."""
    import depth as measure, graphics, thumbs, time
    hero = (script.get("hero") or "").strip()
    def full_text(p, s):
        p, blur = unwritten(p); s = scene_of(scenes, s, p)
        if re.search(r"\b(?:clay tablets?|stel(?:e|a|ae|es)|inscri\w+)\b", p, re.I): blur = " Its carved marks are tiny, shallow, worn and out of focus."
        return f"{p}.{place_of(s)}{faces(p)}{when(script, scenes, s, p)}{blur}"
    # only the pictures there is time to show; a scene that opens with a stock clip needs them all
    use = lambda s: (s.get("images") or [])[:PICTURES if os.getenv("CLIPS") == "on" else min(PICTURES, graphics.fits(s, s["end"] - s["start"]))]
    jobs = [(i, f"{full_text(p, s)} {ART[theme % 6]}, one single continuous picture, not split into panels, not a collage, no text, no watermark") for i, s in enumerate(scenes) for p in use(s)]
    jobs += [(("tall", i), f"{full_text(p, scenes[i])} {ART[theme % 6]}, tall vertical framing, main subject large and in the middle, one single continuous picture, not a collage, no text, no watermark")
             for i in sorted(tall) for p in use(scenes[i])]
    full = sum(len((s.get("images") or [])[:PICTURES]) * (2 if i in tall else 1) for i, s in enumerate(scenes))
    tj = []
    try: tj = thumbs.jobs(script, list(hist)) if (script.get("thumb_prompts") or script.get("thumb_prompt")) else []
    except Exception as e: print("thumbnail prompts skipped:", e)
    jobs += [(("t", lab), p + when(script, scenes, None, p)) for lab, p in tj]
    got = {}
    try:
        import images
        here = measure.ready()                                              # depth on this free machine, else on Modal as before
        drawn, seen, redone = [], [], set()
        try:
            with images.app.run():
                flux, refs = images.Flux(), {}                              # one portrait for every stage of life that is shown
                ages, main_age = steady_ages(scenes)
                age_at = lambda i: main_age if isinstance(i, tuple) and i[0] == "t" else ages[i[1] if isinstance(i, tuple) else i]
                stage = lambda i: None if age_at(i) is None else stage_of(age_at(i))
                shown = [age_at(i) for i, p in jobs if hero and "HERO:" in p]
                for a in sorted(set(shown), key=lambda a: (a != main_age, -shown.count(a))):      # the main age first: the other grown-up portraits are drawn after its face
                    k = None if a is None else stage_of(a)
                    if k in refs: continue
                    small = a is not None and a < 18
                    first = refs.get(stage_of(main_age)) if a is not None and min(a, main_age) >= 20 else None
                    ask = dressed(f"Portrait of {hero_look(script, a)}. Head and shoulders, plain background, {ART[theme % 6]}, no text")
                    try:
                        refs[k] = flux.make.remote(ask, first, DRAW, False, bool(first))
                        if safety.undressed(refs[k], small):
                            print("PORTRAIT drawn again, fully dressed"); refs[k] = flux.make.remote(BARE.sub("", ask) + safety.COVER, first, DRAW, False, bool(first))
                            if safety.undressed(refs[k], small): refs[k] = None
                    except Exception as e: refs[stage(i)] = None; print("portrait failed, faces may differ:", type(e).__name__)
                if refs: print("PORTRAITS:", ", ".join("one age" if k is None else STAGES[k][1].split(" with")[0] for k in refs))
                kind = lambda i: i[0] if isinstance(i, tuple) else "wide"
                args = [(dressed(aged(p, age_at(i)).replace("HERO:", f"{hero_look(script, age_at(i))}," if hero else "").strip() if "HERO:" in p else p), refs.get(stage(i)) if "HERO:" in p else None, DRAW[::-1] if kind(i) == "tall" else DRAW, kind(i) != "t" and not here) for i, p in jobs]
                t0 = time.time(); came = []; child = lambda n: bool(YOUNG.search(args[n][0]))
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(1) as looks:      # every picture is checked while the next ones are drawn
                    for d in flux.make.starmap(args, return_exceptions=True): drawn.append(d); came.append(time.time()); seen.append(looks.submit(safety.undressed, d, child(len(drawn) - 1)))
                    bad = [n for n, f in enumerate(seen) if f.result()]
                redone.update(bad)
                for n in bad: print(f"  unsafe picture {n}: {seen[n].result()}, drawn again fully dressed"); drawn[n] = None; args[n] = (BARE.sub("", args[n][0]) + safety.COVER, None, *args[n][2:])
                lost = [n for n, d in enumerate(drawn) if not isinstance(d, (bytes, tuple))]
                if lost and len(lost) < len(jobs) // 4:                         # there are no spare pictures any more, so a failed one gets a second try
                    print("drawing again:", len(lost), repr(drawn[lost[0]])[:150])
                    try:
                        for n, d in zip(lost, list(flux.make.starmap([args[n] for n in lost], return_exceptions=True))): drawn[n] = None if safety.undressed(d, child(n)) else d
                    except Exception as e: print("second try failed:", type(e).__name__)
                print("PICTURE SAFETY:", "not checked" if not safety.eye() else f"{len(drawn)} checked, {len(bad)} drawn again, {sum(drawn[n] is None for n in bad)} left out")
                try:
                    half = len(came) // 2
                    if half > 1: print(f"seconds per picture: first half {(came[half - 1] - t0) / half:.2f} (with the start), second half {(came[-1] - came[half - 1]) / (len(came) - half):.2f} | way:", flux.how.remote())
                except Exception as e: print("drawing speed not known:", type(e).__name__)
                print(f"drawing took {time.time() - t0:.0f} s for {len(jobs)} pictures; {full - (len(jobs) - len(tj))} that would never be seen were left out")
        except Exception as e:
            if len(drawn) < len(jobs) * 0.75: raise                         # nearly all pictures arrived: keep them
            print("Modal closed with an error:", repr(e)[:150])
        for n, f in enumerate(seen):
            if n not in redone and f.result(): drawn[n] = None                # Modal broke off before this unsafe picture could be drawn again
        t0 = time.time()                                                    # Modal is closed from here on, so nothing below costs anything
        for n, ((i, _), data) in enumerate(zip(jobs, drawn)):
            data, depth = data if isinstance(data, tuple) else (data, None)
            if not isinstance(data, bytes): continue
            if here and kind(i) != "t": depth = measure.measure(data)
            if kind(i) == "t": got[i[1]] = data; continue
            f = OUT/f"ai{n}.jpg"; f.write_bytes(enlarge(data)); uri = f.resolve().as_uri()
            s = scenes[i[1] if kind(i) == "tall" else i]
            if depth: s.setdefault("depth", {})[uri] = "data:image/jpeg;base64," + base64.b64encode(depth).decode()
            if kind(i) == "tall": s.setdefault("tall", []).append(uri); continue
            s.setdefault("shots", []).append(uri)
            s.setdefault("image", "data:image/jpeg;base64," + base64.b64encode(data).decode())
        print(f"saving and depth took {time.time() - t0:.0f} s,", "depth on GitHub" if here else "depth on Modal")
        count = lambda key: sum(len(s.get(key) or ()) for s in scenes)
        print("AI images:", count("shots"), "wide,", count("tall"), "upright, of", len(jobs) - len(tj), "| with 3D depth:", count("depth"), "| thumbnail versions:", len(got), "of", len(tj))
    except Exception as e: print("AI images failed:", e)
    if tj and got:
        try:
            labels = [l for l, _ in tj]
            style = thumbs.build([got.get(l) for l in labels], labels, script, gemini_vision, str(OUT/"thumb.jpg"))
            script["thumb_style"] = style; print("THUMBNAIL made, design:", style)
        except Exception as e: print("thumbnail build failed:", repr(e)[:200])
    return any(s.get("shots") for s in scenes)

def update_stats(hist):
    films = [h for h in hist if h.get("id")][-50:]
    films += [x for h in hist[-30:] for x in h.get("shorts", [])]          # each Short is counted like a video
    if not films or not os.getenv("YT_REFRESH_TOKEN"): return
    try:
        yt = youtube()
        for i in range(0, len(films), 50):                                 # YouTube answers for 50 videos at a time
            part = films[i:i + 50]
            items = yt.videos().list(part="statistics,contentDetails", id=",".join(x["id"] for x in part)).execute()["items"]
            views = {v["id"]: int(v["statistics"].get("viewCount", 0)) for v in items}
            seconds = {v["id"]: sum(int(n) * k for n, k in zip(re.fullmatch(r"P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"]).groups(default=0), (3600, 60, 1)))
                       for v in items if re.fullmatch(r"P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v.get("contentDetails", {}).get("duration", ""))}
            for x in part:
                if x["id"] in views: x["views"] = views[x["id"]]
                if x["id"] in seconds and not x.get("length"): x["length"] = seconds[x["id"]]      # to know which share of a Short was watched
    except Exception as e: print("stats skipped:", e)

GEMINI_MODELS = ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

def _gen(body, models=GEMINI_MODELS, tries=2, timeout=600):
    """Calls Gemini with model fallback. Returns the response text. Raises RuntimeError if everything fails."""
    last = ""
    for model in models:
        for attempt in range(tries):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=timeout)
                if r.ok:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    return "".join(p.get("text", "") for p in parts)
                last = f"{model} {r.status_code} {r.text[:200]}"; print(last)
                if r.status_code in (404, 400, 429): break                  # unusable name, or this model's quota is used up: next model at once
                if attempt < tries - 1: time.sleep(20 * (attempt + 1))        # 503 busy: short wait, then another model
            except Exception as e:
                last = f"{model} {type(e).__name__}"; print("Gemini error:", last); time.sleep(15)
    raise RuntimeError("Gemini failed: " + last)

def _backup_text(prompt):
    """Free backup brains used only when every Gemini model failed. Needs a free key in GROQ_API_KEY and/or OPENROUTER_API_KEY. Returns JSON text."""
    prompt = prompt[:26000] if len(prompt) > 26000 else prompt     # free plans accept fewer tokens per minute
    tries = []
    if os.getenv("GROQ_API_KEY"):
        for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
            tries.append(("https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"], m))
    if os.getenv("OPENROUTER_API_KEY"):
        for m in ("meta-llama/llama-3.3-70b-instruct:free", "openai/gpt-oss-120b:free", "openrouter/free"):
            tries.append(("https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"], m))
    for url, key, model in tries:
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + key}, timeout=240,
                              json={"model": model, "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}, "temperature": 0.7, "max_tokens": 9000})
            if r.ok:
                txt = r.json()["choices"][0]["message"]["content"]
                if txt and txt.strip(): print("BACKUP BRAIN used:", model); return txt
            print("backup", model, r.status_code, r.text[:120])
        except Exception as e:
            print("backup", model, type(e).__name__)
    raise RuntimeError("no backup brain available")

def _loads(txt):
    try: return json.loads(txt)
    except Exception:
        m = re.search(r"\{.*\}|\[.*\]", txt, re.S)
        if m: return json.loads(m.group(0))
        raise

def seo_brain(outline="", short=""):
    """The AI for the SEO work only: Groq first, because it is quick and not crowded, then Gemini. Groq's free plan takes about 8,000
    tokens a minute, so it gets a shorter outline, a small answer limit, and one wait of a minute when it asks for it."""
    def ask(prompt):
        small = prompt.replace(outline, short) if outline else prompt
        for model in (("openai/gpt-oss-120b", "openai/gpt-oss-120b", "openai/gpt-oss-20b") if os.getenv("GROQ_API_KEY") else ()):
            try:
                r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]}, timeout=90,
                                  json={"model": model, "messages": [{"role": "user", "content": small}], "response_format": {"type": "json_object"}, "temperature": 0.7,
                                        "reasoning_effort": "low", "max_completion_tokens": 3000})
                if r.ok:
                    out = _loads(r.json()["choices"][0]["message"]["content"])
                    if isinstance(out, dict) and out: print("SEO brain: Groq", model); return out
                print("SEO brain:", model, r.status_code, r.text[:200])
                if r.status_code == 429: time.sleep(62)
                elif r.status_code in (401, 403): break
            except Exception as e: print("SEO brain:", model, type(e).__name__)
        print("SEO brain: Gemini"); return gemini(prompt)
    return ask

def gemini(prompt, images=None):
    """JSON answer. `images` = optional list of jpeg bytes shown to the model (vision)."""
    parts = [{"text": prompt}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(i).decode()}} for i in (images or [])]
    try:
        txt = _gen({"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
    except RuntimeError:
        if images: raise                 # picture checks cannot use the text-only backups
        txt = _backup_text(prompt)
    return _loads(txt)

def gemini_search(prompt):
    """Plain-text answer grounded in live Google Search (cannot be combined with JSON mode)."""
    return _gen({"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}, models=GEMINI_MODELS[:4], tries=2, timeout=240)

def gemini_vision(prompt, images): return gemini(prompt, images)

def wikipedia(title):
    r = requests.get("https://en.wikipedia.org/w/api.php", headers={"User-Agent": "reel-bot/1.0 (personal video project)"}, timeout=30,
        params={"action": "query", "format": "json", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": title})
    r.raise_for_status()
    return next(iter(r.json()["query"]["pages"].values())).get("extract", "")

def full_source(text, limit=150000):
    """The whole article (without the reference lists). Only a huge one is shortened, keeping its beginning AND end."""
    text = re.split(r"\n==+ *(?:References|External links|Further reading|See also|Notes) *==+", text)[0]
    if len(text) <= limit: return text
    return text[:limit * 2 // 3] + "\n[...]\n" + text[-limit // 3:]

WORDS = int(os.getenv("VIDEO_WORDS") or 2100)     # 2100 words is about 15 minutes; 1400 is about 10

def word_count(s): return sum(len(x.get("say", "").split()) for x in s.get("scenes", []))

def right_length(s): return WORDS * 0.9 <= word_count(s) <= WORDS * 1.1      # within 10% of the wanted length

def rearrange(s, order):
    """Puts the scenes in a new order (some dropped, some new) and corrects the scene numbers that point to them."""
    where = {id(x): i for i, x in enumerate(order)}
    new = []                                                 # old number -> new number; a dropped scene points to the next one that stayed
    for i, x in enumerate(s["scenes"]):
        new.append(next((where[id(y)] for y in s["scenes"][i:] if id(y) in where), len(order) - 1) + 1)
    def move(d, key):
        try: d[key] = new[min(max(int(d[key]), 1), len(new)) - 1]
        except (KeyError, TypeError, ValueError): pass
    for d in s.get("shorts") or []:
        if isinstance(d, dict): move(d, "from"); move(d, "to")
    for d in s.get("timeline") or []:
        if isinstance(d, dict): move(d, "scene")
    s["scenes"] = order

HINDI = re.compile("[\u0900-\u097f]")

def fix_language(s, tries=3):
    """Hindi channel only: the voice needs Devanagari. A small model sometimes writes English or Roman letters, or copies the source; those scenes are written again."""
    if CHANNEL != "hi": return s
    L, scenes = LANGS[CHANNEL], s["scenes"]
    def wrong(x):
        say = str(x.get("say", "")); letters = re.findall(r"[^\W\d_]", say)
        return len(letters) > 0 and len(HINDI.findall(say)) < .5 * len(letters)
    for _ in range(tries):
        bad = [i for i, x in enumerate(scenes) if wrong(x)]
        if not bad: return s
        print("scenes in the wrong script, writing again:", len(bad))
        for k in range(0, len(bad), 25):
            part = bad[k:k + 25]
            try:
                a = gemini(f"""These lines of a documentary narration must be spoken by a Hindi voice. Write each one again with exactly the same meaning, facts, names and numbers and about the same length.
"say": {L["say"]}. Every word in Devanagari letters, names too.
"caption": {L["caption"]} (Latin letters), the same sentence as "say", not English.
{json.dumps([{"scene": i, "text": scenes[i]["say"]} for i in part], ensure_ascii=False)}
Return JSON: {{"scenes": [{{"scene": number, "say": "...", "caption": "..."}}]}}""")
                for x in (a if isinstance(a, list) else a["scenes"]):
                    i = int(x["scene"])
                    if i in part and x.get("caption") and x.get("say") and not wrong(x): scenes[i].update(say=x["say"], caption=x["caption"])
            except Exception as e: print("writing again failed:", type(e).__name__, str(e)[:120])
    left = sum(map(wrong, scenes))
    if left > len(scenes) // 10: raise RuntimeError(f"{left} scenes are still not in Hindi")
    return s

def fix_length(s, prompt, tries=3):
    """The writer often misses the length (2953 words became a 21 minute video), and rewriting everything overshoots the other way.
    So whole scenes are removed or added, and the program does the counting."""
    for _ in range(tries):
        if right_length(s): break
        have, scenes = word_count(s), s["scenes"]
        size = lambda x: len(str(x.get("say", "")).split())
        numbered = "\n".join(f"{i}. [{size(x)} words] {x.get('say', '')}" for i, x in enumerate(scenes, 1))
        print("script too", "long:" if have > WORDS else "short:", have, "words, wanted", WORDS)
        try:
            if have > WORDS:
                r = gemini(f"This is the narration of a video, scene by scene. It is {have - WORDS} words too long.\nChoose scenes to delete, the least important first, with at least {have - WORDS + 150} words together. "
                           "Never the opening (scenes 1 to 6), the last 3 scenes, a turning point, a scene that asks the viewer something or the scene right after it, the answer to the big question, or a scene that later scenes need to make sense. Side details and repeated points go first.\n"
                           'Where a neighbour no longer reads naturally after a deletion, give its corrected text in the same language and script, about as long as before.\n'
                           f'Return JSON: {{"delete": [scene numbers], "repair": [{{"scene": number, "say": "...", "caption": "{LANGS[CHANNEL]["caption"]}"}}]}}\n\n{numbered}')
                r = r[0] if isinstance(r, list) and r and isinstance(r[0], dict) else r
                gone = set()
                for n in r["delete"]:
                    i = int(n) - 1
                    if have <= WORDS * 1.03: break
                    if 6 <= i < len(scenes) - 3 and i not in gone and have - size(scenes[i]) >= WORDS * 0.93: gone.add(i); have -= size(scenes[i])
                for x in r.get("repair") or []:
                    i = int(x["scene"]) - 1
                    if 0 <= i < len(scenes) and i not in gone and x.get("say") and x.get("caption") and size(x) <= size(scenes[i]) + 6: scenes[i].update(say=x["say"], caption=x["caption"])
                rearrange(s, [x for i, x in enumerate(scenes) if i not in gone])
            else:
                need = WORDS - have
                r = gemini(prompt + f"\n\nTHE SCRIPT SO FAR ({have} words):\n{numbered}\n\nIt is {need} words too short. Do NOT return the script again. Write only about {max(1, round(need / 23))} NEW scenes of about 23 words each, "
                           "with real detail that is not told yet, spread over the story, that fit between the scenes above. None before scene 6 and none after the third last scene.\n"
                           'Return JSON: {"add": [{"after": number of the scene above that it follows, "scene": {one scene in exactly the format described before}}]}')
                r = r[0] if isinstance(r, list) and r and isinstance(r[0], dict) and "add" in r[0] else r
                extra = {}
                for x in r["add"] if isinstance(r, dict) else r:
                    n, new = min(max(int(x["after"]), 6), len(scenes) - 3), x["scene"]
                    if not new.get("say") or have + size(new) > WORDS * 1.07: continue
                    new.setdefault("caption", new["say"]); extra.setdefault(n, []).append(new); have += size(new)
                rearrange(s, [y for i, x in enumerate(scenes, 1) for y in [x] + extra.get(i, [])])
        except Exception as e: print("length fix failed, trying again:", type(e).__name__, str(e)[:120])
    return s

def once_each(scenes, key, gap=3):
    """A big stamp or word is shown only once in the video, and never in scenes close together."""
    seen, last = set(), -gap
    for i, x in enumerate(scenes):
        v = str(x.get(key) or "").strip()
        norm = re.sub(r"\W+", "", v.lower())
        if v and (norm in seen or i - last < gap): x[key] = ""
        elif v: seen.add(norm); last = i

def write_script(hist):
    import topics, seo, learn
    used = [h.get("wiki") for f in Path(".").glob("history_*.json") for h in json.loads(f.read_text())]
    n = len(hist) if os.getenv("UPLOAD", "true") == "true" else random.randrange(1000)
    won = [k for k in WINNERS]
    if os.getenv("STORY") == "legend": pick = {"wiki": "", "source": "", "mode": "legend"}
    else: pick = topics.choose(gemini, gemini_search, hist, used, n, won, seo_brain())
    wiki, source, mode = pick["wiki"], pick["source"], pick["mode"]
    legend = mode == "legend"
    L = LANGS[CHANNEL]
    news_rule = ("This is a RECENT real incident. Be respectful to victims, state only what the source says, say 'according to reports' or 'investigators say' where it is uncertain, "
                 "never speculate about blame, no graphic details. Open with the most striking confirmed fact." if mode == "news" else "")
    if legend:
        task = f"Write a {WORDS // 140} to {WORDS // 130} minute YouTube story: an ORIGINAL, FICTIONAL village legend of mystery, told like an old tale people still whisper about."
        rules = f"""This story is invented. Invent the village and every person in it. Never use a real person, real place, real company, real religion or real community, and never present it as proven history.
No exact dates, no statistics, no news style. Set "map" to null and "stat" to empty in every scene.
End in a gripping way that leaves the mystery open: people there still believe it, nothing has ever been confirmed, some call it only a rumour, and God knows best. Word this freshly each time and keep the suspense up to the last line. Do not announce that the story is made up.
Do not repeat any of these earlier titles: {[h.get("title") for h in hist if h.get("mode") == "legend"][-20:]}"""
        ending_source = ""
    else:
        task = f'Write a {WORDS // 140} to {WORDS // 130} minute YouTube documentary story about "{wiki}" using ONLY facts in the source below. {news_rule}'
        rules = "No invented facts, no invented quotes. Use the WHOLE source, including how the story ended."
        ending_source = "SOURCE:\n" + full_source(source)
    prompt = f"""{task}
Tell it the way a popular Urdu mystery-documentary narrator does: a calm, serious storyteller who builds the story layer by layer. Write every line yourself; never copy another channel's wording, greetings or catchphrases.
- Cold open = the first 5 scenes (about 30 seconds, no greeting, no "tonight we explore"). Scene 1 drops the viewer into the single most dramatic moment of the story, as if it is happening now. Scenes 2, 3 and 4 raise the stakes with one concrete, surprising fact each. Each of these four scenes is ONE short sentence of 6 to 14 words. Scene 5 is a promise: it names the one thing that does not fit or is missing, and says we will find out why. Promise only what this script really delivers near the end, even if the honest answer is that nobody knows and why. Never answer it early; remind the viewer of it once in the middle.
- Scene 6 is where the film's title appears on screen and the story starts from its beginning. Paint the place: where it is, what it looks like, how quiet or dangerous it feels.
- Choose ONE person to follow from scene 6 to the end, with what they wanted and feared, and come back to them in every chapter where they have a part. If the source names nobody suitable, follow a real group (the crew, the families) and never invent a person or their thoughts in a true story.
- Introduce the people as ordinary people with an ordinary hope, before trouble starts. Then tell events in time order, with concrete years, numbers and names where the story has them.
- Organise it into 6 to 8 chapters of similar length. End each chapter on a turn that pulls the viewer into the next one.
- Now and then speak to the viewer's doubt ("You may be wondering why anyone would stay there...") and then answer it.
- When there is older background or folklore, step back in time to tell it, then return ("Now let us go back to...").
- Explain any hard word or idea in one simple sentence.
- Near the end, weigh it honestly: what supports the story, what argues against it, what is still unanswered. Add one or two thoughts of your own about what it teaches. This is what makes our video more than a retelling.
- The choice: once, near the middle, at the hardest decision of the story, stop just before what they did. Tell the viewer in one or two sentences what these people knew at that moment and then ask the viewer directly, as 'you', in a sentence that ends with a question mark: would you do this, or that? The very next scene must tell what they really did, or what is known about it. Do not ask for comments here.
- The like: once, right after the most moving moment around the middle, one short sentence that gives a reason from this story (such as: if you think their names should be remembered, leave a like). At least 3 scenes away from the choice, never in the middle of tension.
- The theories: once, near the end, just before you weigh the evidence, put two real explanations or two honest opinions side by side, fairly, and ask the viewer to write in the comments which one they believe. What scholars still argue about is told as a theory ("many scholars think", "around"), also earlier in the script, never as the one proven truth. Only what the source supports; never ask viewers to guess the guilt of a real person who was not convicted. If nothing is open, ask which decision was the mistake.
- The ending: say where things stand today, answer the promise from the opening clearly, give a short warm goodbye asking to subscribe, and let the very last sentence be one quiet line about the person we followed that stays with the viewer.
- These are the only requests in the whole video. No begging, no "comment below" anywhere else, no suspense that is not paid off. Never word them the same way as in the examples.
- The narrator tells a story and never talks about the script: never say the words scene, chapter, cold open, promise number or video part. To return to the promise, name the mystery itself ("So why did he never come back?").
{rules}
No gore. Children: never tell, hint at or ask about the abuse of a child, never describe how a child was hurt or died, and never describe a picture of a baby or child who is not fully dressed, being bathed, fed at the breast, hurt or dead.
{learn.notes(hist)}
Return JSON: {{"title": "under 70 chars", "description": "3 sentences", "tags": ["..."], "question": "the theories question of the script as one short sentence with both sides, for the description",
"hero": "if one person is central to the story: visual description (face, hair, skin, build, clothing, era) as they look in most of the story, under 40 words, else empty",
"hero_ages": [{{"age": "number", "look": "how the central person looks at that age in under 30 words: boy, girl, man or woman, face, hair, beard or none, build, clothing of that time of life"}}, "one entry for every stage of life the story shows, for example 5, 13, 18, 31; [] if there is no central person"],
"setting": "only what is true for EVERY picture of the story: country, year or century, and how the people dressed then, under 20 words. Never a building, arena, room, street, weather or time of day: those belong to each scene",
"country": "the country where most of the story happens, 1 to 3 words",
"eras": [{{"from": "year as a number, negative for BC", "people": "how ordinary people really looked in that country from this year on: haircuts, clothes of men and of women, head bare or covered, under 25 words. After about 1965 men mostly wear no hats", "vehicles": "the shape and look of the cars, trucks or carts of exactly those years, under 20 words (such as: long boxy sedans with square headlights and chrome bumpers, for 1980)"}}, "at least one, and a new entry whenever the years of the scenes move on by more than about 12 years: a story of 1981 with a memorial in 2015 needs both 1978 and 2015, and a scene that looks back to 1580 in a story of 1917 needs its own entry for 1580"],
"film_title": "2-4 powerful English words, like the title of a film",
"timeline": [{{"when": "year or short date in English", "what": "2-3 English words", "scene": "number of the scene that tells it"}}, "3 to 5 turning points of the story in time order, only dates the story really has, none in the first 7 scenes or the last scene; [] if it has fewer than 3"],
"mood": "music for the first half, one of: dark, epic, sad, mystery", "mood_end": "music for the second half, where the story turns: a different one of the same four", "playlist": "one of: {', '.join(PLAYLISTS)}",
"thumb_text": "2-3 BIG curiosity words in Latin letters", "thumb_sub": "1-3 word label",
"thumb_prompts": ["two English picture descriptions for the thumbnail, completely different: first = extreme close-up of ONE person's face with strong emotion, the story's main danger clearly visible behind them (never a microphone, radio or other side object as the main subject), second = a huge dramatic wide scene of the biggest event of the story as it happens (eruption, flood, collapse, battle) with one tiny human figure. Photorealistic, high contrast, empty space on one side, no text, no gore. If it shows the central person, start with HERO:"],
"shorts": [{{"from": "first scene number of a gripping 30-50 second part", "to": "last scene number", "hook": "3-6 English words shown on top", "title": "under 70 chars", "question": "{ASK[CHANNEL]}"}}, "3 different parts in total"],
"about": "what this story is in 3 to 7 plain English words that everyone knows, the kind of event, place and time instead of only its name, such as: volcano disaster in ancient Greece",
"scenes": [{{"say": "{L['say']}", "caption": "{L['caption']}", "heading": "2-5 words in English", "overlay": "only for about 1 scene in 3: one or two BIG English words for the key thing being said, else empty", "emoji": "one emoji", "map": "only for 2 or 3 scenes where location matters, never in the first 6 scenes, one of them near scene 8: {{lat: number, lon: number, label: place name}} as a JSON object, else null. When people travel, use a journey instead: {{lat, lon, label, route: [{{lat, lon, label}}, 2 to 6 real stops in order]}}", "day": "only when the story counts days (day 10 of being lost, day 3 of the siege) and this scene reaches a new one: that number, else null",
"place": "where exactly THIS scene happens, with its weather and time of day, 5 to 14 English words, true to the story (such as: a steam-filled marble bath inside the palace, at night, lit by oil lamps). Different scenes happen in different places: a birth in a bedroom, a study in a library, a march on a muddy road. The most famous building of the story belongs only in the scenes that really happen there, never in more than 1 scene in 4",
"year": "the year THIS scene tells about, as a number, negative for BC",
"hero_age": "how old the central person is at the moment this scene tells about, as a number worked out from the birth year and the year of the scene (a scene in 172 about somebody born in 161 is 11); empty if there is no central person or the age is not known",
"pace": "fast for danger and action, slow for grief, silence and reflection, else normal", "fx": "empty unless the story clearly calls for it, then one of: snow, rain, storm, embers, dust, fog, bubbles, stars, leaves, sparks or scratches. Only what is really in the air at that place and moment: never snow outside a snowy place, most scenes have none",
"light": "the light of this scene as it really was, one of: sunny, golden (sunrise or sunset), cold (snow, ice), night, storm (rain, grey sky), fire, indoor, plain", "camera": "how the camera feels here, one of: push (tension, a face), pull (revealing how big or how lonely it is), drift (landscapes, journeys), rise (towers, ships, mountains), still (grief, silence, a hard fact), shake (only in the middle of a disaster or chase)", "stat": "only when this scene states a NEW important year, date or number, under 14 characters and with digits, else empty. Never in the last scene, never together with an overlay. Never repeat one already used", "chapter": "short chapter title if a new part starts here, else empty",
"sfx": "ONLY where it fits exactly what is seen or said (about 1 scene in 3, never in the last scene), and use many different ones, the same one at most 3 times in the whole video. One of: impact (a shock), riser (something is about to happen), heartbeat (fear), thunder, wind, waves, rain, fire, birds (calm day outside), crickets (night outside), horses, cannon, steps (someone walking inside), snowsteps, door, creak, bell, tick (time running out), paper, page (an old book), typewriter, whoosh (at most once); else empty",
"images": ["exactly {PICTURES} very different English prompts for AI illustrations of exactly what is said, one string each, showing three different things or moments: vary wide landscape, action, close-up of an object, one person, crowd. Never give two scenes in a row the same view (for example mountain, forest or lake again); show people doing things and what changes. At least two of every three pictures must have people in the middle of an action (running, digging, arguing, carrying, searching, reacting), and show the object the sentence names (for example the bell itself). Show the central person only when the sentence is about them, and then START that prompt with HERO: followed only by what they do, never their age or looks. Any picture of them must fit hero_age: in childhood scenes a child, never a grown man. For every other person say how old they are when it matters (a small boy, an old man). Candid action, never posing for the camera. Name the feeling on every visible face (fear, worry, exhaustion, concentration, grief, anger); nobody smiles unless the sentence itself is happy. No two people simply facing each other, talking or shaking hands, unless the sentence says exactly that. State the era; nothing from a later time. The picture AI does not know history and guesses modern things, so spell out what every vehicle, weapon, tool, uniform and garment looked like then (a two-wheeled wooden chariot pulled by four horses, never only chariot; a wooden board covered with wax, never only tablet; Roman soldiers in iron plate armour and red tunics, never only soldiers); Never ask for a picture whose subject is writing (signs, stamps, headlines, certificates, blackboards, charts), because the picture AI cannot spell: show people or objects instead. A technical part needs its shape, size, material and damage in plain words (two long thin steel rods hanging from a ceiling, one snapped), never only its name. Something inside a building is shown inside. No gore"], "clip": "for about every third scene, exactly one of: ocean waves, storm clouds, campfire, fog, desert dunes, forest, mountains, rain, night sky; else empty", "search": "2-4 English words naming a real person, place, object or event to find a historical picture of"}}]}}
{WORDS // 25} to {WORDS // 21} scenes, about {WORDS} words of narration in total. This length is required.
{ending_source}"""
    def ask():
        for left in (2, 1, 0):                      # a long answer is sometimes broken: ask again instead of losing the video
            try:
                r = gemini(prompt); r = r[0] if isinstance(r, list) else r
                if r["scenes"]: return r
                raise ValueError("no scenes")
            except (ValueError, KeyError, IndexError, TypeError) as e:
                print("script answer was broken:", type(e).__name__, str(e)[:80])
                if not left: raise
    s = fix_language(fix_length(fix_language(ask()), prompt))
    no_stage_talk(s["scenes"])
    try: check_pictures(s)
    except Exception as e: print("picture check skipped:", repr(e)[:150])
    print("SCRIPT:", word_count(s), "words,", len(s["scenes"]), "scenes")
    once_each(s["scenes"], "stat"); once_each(s["scenes"], "overlay", 2)
    s["wiki"], s["mode"] = wiki or f"legend: {s.get('title', '')}", mode
    s["famous"] = pick.get("famous")
    if legend:
        s["playlist"], s["thumb_sub"] = "Legends and Folk Tales", "LEGEND"
        for x in s["scenes"]: x["map"], x["stat"] = None, ""
    import graphics
    graphics.prepare(s)
    # researched SEO (title, description, tags, hashtags, thumbnail words)
    outline = "\n".join(f"- {x.get('heading', '')}: {x.get('say', '')[:90]}" for x in s["scenes"])
    clean_desc = seo.clean_text(s.get("description", ""))
    fb = {"title": s.get("title", wiki), "description": clean_desc, "tags": s.get("tags", []), "thumb_text": s.get("thumb_text", "")}
    try: import keywords; found = None if legend else keywords.gather(CHANNEL, wiki)
    except Exception as e: found = None; print("search words skipped:", repr(e)[:120])
    brain = seo_brain(outline, "\n".join(f"- {str(x.get('heading') or '')[:40]}: {x.get('say', '')[:60]}" for x in s["scenes"][::3]))
    meta = seo.build(brain, gemini_search, s.get("title", "") if legend else wiki, outline + "\n" + learn.notes(hist), fb, CHANNEL, CHANNEL, legend=legend, found=found, source="" if legend else full_source(str(source)), script=[x.get("say", "") for x in s["scenes"]],
                     facts=set().union(*(seo.numbers(str(x.get("say", "")) + " " + str(x.get("stat") or "")) for x in s["scenes"]), seo.numbers(wiki), seo.numbers("" if legend else str(source)), seo.dates("" if legend else str(source)), *(seo.dates(str(x.get("say", ""))) for x in s["scenes"])))
    s["title"], s["tags"], s["hashtags"], s["seo_desc"] = meta["title"], meta["tags"], meta["hashtags"], meta["description"] or clean_desc
    if legend and not re.search(r"legend|kahani", s["title"], re.I): s["title"] = s["title"][:68] + " | Legend"
    s["thumb_text"] = meta.get("thumb_text") or s.get("thumb_text") or s["title"][:18]
    print("TITLE:", s["title"]); print("HASHTAGS:", " ".join(s["hashtags"])); print("TAGS:", ", ".join(s["tags"]))
    s["description"], s["more_tags"] = s["seo_desc"], []
    if found:                                                    # more keywords on top; the ones above stay as they are
        try:
            s["more_tags"], s["more_short_tags"], line = keywords.extra(brain, CHANNEL, wiki, s["title"], s["tags"], found)
            used = sum(x in s["description"].lower() for x in dict.fromkeys(found.get("youtube", []) + found.get("google", [])))
            if line and used < 2: s["description"] += "\n\n" + line
        except Exception as e: print("extra keywords skipped:", repr(e)[:120])
    return s

def chunks(scenes):
    out, cur = [], []
    for s in scenes:
        cur.append(s)
        if sum(len(x["say"]) for x in cur) > 1800: out.append(cur); cur = []
    return out + ([cur] if cur else [])

def gemini_tts(text, path):
    L = LANGS[CHANNEL]
    for model in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
        for attempt in range(3):
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=600,
                json={"contents": [{"role": "user", "parts": [{"text": text, "speech_metadata": {"style": L["style"]}}]}],
                      "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": L["gemini"]}}}})
            if r.ok:
                path.write_bytes(base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])); return
            print(model, r.status_code, r.text[:300])
            if r.status_code == 429 and "PerDay" in r.text: break
            time.sleep(35 * (attempt + 1))
    raise RuntimeError("Gemini TTS unavailable")

async def edge(text, path):
    import edge_tts
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, VOICE, rate=LANGS[CHANNEL]["rate"], pitch=LANGS[CHANNEL]["pitch"]).save(str(path)); return
        except Exception as e:
            if attempt == 3: raise
            print("Edge retry:", e); await asyncio.sleep(10 * (attempt + 1))

def narrate(groups, after=()):
    """`after` = questions for the Shorts, said at the end of the last recording. Returns True when they are in it."""
    try:
        for i, g in enumerate(groups): gemini_tts(" <long pause> ".join([s["say"] for s in g] + (list(after) if i == len(groups) - 1 else [])), OUT/f"v{i}.wav")
        print("VOICE: Gemini"); return bool(after)
    except Exception as e:
        if CHANNEL == "hi":
            # the Microsoft Hindi voice is never used: stop, tell the owner by Telegram, no video today
            raise RuntimeError(f"Hindi voice (Gemini) unavailable, no video made today: {str(e)[:150]}")
        print("VOICE: backup Edge voice used because:", e)
        for i, g in enumerate(groups):
            asyncio.run(edge(" ".join(s["say"] for s in g), OUT/f"e{i}.mp3"))
            sh("ffmpeg","-y","-i",str(OUT/f"e{i}.mp3"),"-af","highpass=f=70,equalizer=f=140:t=q:w=1:g=2,equalizer=f=3500:t=q:w=1:g=2,acompressor=threshold=-18dB:ratio=3:makeup=2",str(OUT/f"v{i}.wav"))

def make_audio(scenes, mood="", mood_end="", avoid=(), asks=()):
    """asks = [(title of a Short, its question)]. Returns (length, {title: recording of the question})."""
    groups = chunks(scenes); said = {}
    if narrate(groups, [x for _, x in asks]):
        last = OUT/f"v{len(groups) - 1}.wav"
        import asks as spoken
        try: said = spoken.split(last, scenes[-1]["say"], asks, CHANNEL) or {}
        except Exception as e: print("spoken questions skipped:", repr(e)[:150])
        if not said:                                            # not certain where the story ends: record its last part again, without the questions
            print("spoken questions not used: the last part is recorded again without them")
            try: gemini_tts(" <long pause> ".join(s["say"] for s in groups[-1]), last)
            except Exception as e: print("no new recording, cut by its pauses:", repr(e)[:120]); spoken.rough(last, [s["say"] for s in groups[-1]], asks, CHANNEL)
    t, parts = 0.0, []
    for i, g in enumerate(groups):
        w = OUT/f"a{i}.wav"
        sh("ffmpeg","-y","-i",str(OUT/f"v{i}.wav"),"-af","apad=pad_dur=0.6","-ar","44100","-ac","2",str(w))
        d = duration(w)
        log = subprocess.run(["ffmpeg","-i",str(w),"-af","silencedetect=noise=-35dB:d=0.25","-f","null","-"], capture_output=True, text=True).stderr
        mids = [(float(x) + float(y)) / 2 for x, y in zip(re.findall(r"silence_start: ([\d.]+)", log), re.findall(r"silence_end: ([\d.]+)", log))]
        import align
        align.align_chunk(g, d, t, mids, align.whisper_words(w, CHANNEL))
        t += d; parts.append(f"file '{w.name}'")
    (OUT/"list.txt").write_text("\n".join(parts))
    sh("ffmpeg","-y","-f","concat","-safe","0","-i",str(OUT/"list.txt"),str(OUT/"voice.wav"))
    import audio, graphics
    graphics.fewer_maps(scenes)
    ev = audio.mix(scenes, t, OUT, STYLE, mood=mood, mood_end=mood_end, avoid=avoid)
    print("sound effects:", [(round(x[0]), x[1]) for x in ev])
    return t, said

def set_thumbnail(yt, vid):
    from googleapiclient.http import MediaFileUpload
    path = OUT/"thumb.jpg"
    if not path.exists(): print("THUMBNAIL: no file was made"); return False
    note, ok = "", False
    for attempt in range(4):
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
            print("THUMBNAIL uploaded"); note = "Thumbnail uploaded."; ok = True; break
        except Exception as e:
            code = getattr(getattr(e, "resp", None), "status", "?"); body = getattr(e, "content", b"")
            body = body.decode("utf8", "ignore")[:300] if isinstance(body, bytes) else str(e)[:300]
            print(f"THUMBNAIL attempt {attempt + 1} failed: HTTP {code} {body}")
            if code == 403 and "custom" in body.lower(): break          # waiting will not fix a missing permission
            time.sleep(25 * (attempt + 1))
    if not ok:
        note = ("THUMBNAIL NOT UPLOADED. Download it from this run's Artifacts and set it by hand. Most common reason: the YouTube channel is not phone-verified "
                "(youtube.com/verify; custom thumbnails can take up to 24 hours to switch on after verifying).")
        print(note)
    try:
        if os.getenv("GITHUB_STEP_SUMMARY"): Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a").write(f"### Video {vid} ({CHANNEL})\n{note}\n")
    except Exception: pass
    return ok

def publish_time(hours_later=0):
    """When the long video goes public (today at the usual hour, or now if that has passed), plus `hours_later`."""
    now = datetime.datetime.now(datetime.timezone.utc)
    when = now.replace(hour=PUBLISH_UTC[CHANNEL], minute=0, second=0, microsecond=0)
    if when - now <= datetime.timedelta(minutes=10): when = now
    return when + datetime.timedelta(hours=hours_later)

def send_video(yt, path, body, hours_later=0):
    """Uploads in pieces and retries each piece, so a network hiccup does not lose the video."""
    from googleapiclient.http import MediaFileUpload
    when = publish_time(hours_later)
    if when - datetime.datetime.now(datetime.timezone.utc) > datetime.timedelta(minutes=10):
        body["status"].update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), chunksize=8 * 1024 * 1024, resumable=True))
    done = None
    while done is None: _, done = req.next_chunk(num_retries=8)
    return done["id"]

def short_thumbnail(yt, vid, path):
    """YouTube only keeps a Short's thumbnail if it is sent after processing has finished."""
    from googleapiclient.http import MediaFileUpload
    for _ in range(40):
        try:
            items = yt.videos().list(part="processingDetails", id=vid).execute().get("items") or [{}]
            if items[0].get("processingDetails", {}).get("processingStatus") in ("succeeded", "failed", "terminated"): break
        except Exception as e:
            print("cannot check processing:", str(e)[:120]); time.sleep(180); break
        time.sleep(15)
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
        print("short thumbnail uploaded:", vid)
    except Exception as e: print("short thumbnail failed (is the channel phone-verified?):", str(e)[:200])

def topic_line(script):
    """One plain line that tells Facebook and Instagram what the reel is about."""
    about = " ".join(str(script.get("about") or script.get("wiki") or "").split()).strip(" .")
    if not about or len(about) > 90: return ""
    return ("History legend: " if script.get("mode") == "legend" else "History documentary: ") + about

def topic_tags(script):
    """Three names of this story and one broad topic."""
    mine = [t for t in script.get("hashtags", []) if t.lower() != "#historydocumentary"][:3]
    return " ".join(mine + ["#HistoryDocumentary"])

def upload_shorts(yt, made, long_id, script):
    ids = []
    for n, (m, later) in enumerate(zip(made, (2, 7, 24))):
        try:
            title = m["title"][:100].replace("<", "").replace(">", "")
            if script["mode"] == "legend" and not re.search(r"legend|kahani", title, re.I): title = title[:90] + " (Legend)"
            desc = "\n\n".join(x for x in (m["hook"], (f"{script['name']} ki sacchi kahani ka ek hissa." if CHANNEL == "hi" else f"Part of the true story of {script['name']}.") if script.get("name") else "", f"Full story: https://youtu.be/{long_id}", LEGEND_NOTE[CHANNEL] if script["mode"] == "legend" else "",
                                            "#Shorts " + " ".join(script.get("hashtags", [])[:2])) if x)
            body = {"snippet": {"title": title, "description": desc, "tags": script["tags"][:15] + script.get("more_short_tags", []), "categoryId": "27"},
                    "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
            ids.append(send_video(yt, m["path"], body, later)); print("short uploaded:", ids[-1])
            m["id"] = ids[-1]
            if m.get("thumb"): short_thumbnail(yt, ids[-1], m["thumb"])
        except Exception as e: print(f"short {n + 1} upload failed:", str(e)[:200])
    return ids

def upload(s):
    body = {"snippet": {"title": s["title"][:100], "description": s["description"][:4900].replace("<", "").replace(">", ""), "tags": s["tags"][:30] + s.get("more_tags", []), "categoryId": "27",
                        "defaultLanguage": "hi" if CHANNEL == "hi" else "en", "defaultAudioLanguage": "hi" if CHANNEL == "hi" else "en"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    yt = youtube()
    vid = send_video(yt, OUT/"reel.mp4", body)
    time.sleep(20)
    s["thumb_ok"] = set_thumbnail(yt, vid)
    return vid

# ---------- Telegram: a message on EVERY run (success or failure) ----------
import tg, safety

def _crash_hook(et, ev, tb):
    import traceback
    sys.__excepthook__(et, ev, tb)
    tg.send(f"❌ reel-bot ({CHANNEL}) FAILED\n{et.__name__}: {str(ev)[:600]}", video=OUT / "reel.mp4")   # a finished video is never lost
sys.excepthook = _crash_hook


def learn_from_results(hist):
    if not os.getenv("YT_REFRESH_TOKEN"): return
    import learn
    try:
        curves = learn.retention(youtube("youtubeAnalytics", "v2"), hist)
        learn.reasons(gemini, hist, curves)
        learn.reactions(youtube("youtubeAnalytics", "v2"), hist)
        import keywords
        keywords.found_us(youtube("youtubeAnalytics", "v2"), CHANNEL)
        keywords.daily(CHANNEL)                                   # fresh searches every day
        def token():
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
                client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token")
            c.refresh(Request()); return c.token
        learn.clicks(youtube("youtubereporting", "v1"), token, hist)
    except Exception as e: print("learning skipped:", str(e)[:160])

def save_history(hist): HIST.write_text(json.dumps(hist, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    import render, shorts, extras, audio
    hist = json.loads(HIST.read_text()) if HIST.exists() else []
    update_stats(hist)
    learn_from_results(hist)
    try: import places; places.update(CHANNEL, hist)              # Facebook and Instagram, by the same rules
    except Exception as e: print("Facebook and Instagram numbers skipped:", repr(e)[:120])
    try: import learn; print(learn.status(hist))
    except Exception as e: print("learning status skipped:", repr(e)[:120])
    try:
        import themes; themes.label(hist, seo_brain()); found = themes.winners(hist); WINNERS[:] = [k for k, _, _ in found]
        print("WINNING THEMES:", found or f"none (extra turns start on {themes.START})"); theme_news = themes.news(hist, found)
    except Exception as e: WINNERS.clear(); theme_news = ""; print("themes skipped:", repr(e)[:120])
    script = write_script(hist)
    if PREVIEW:                                                  # the cold open, the title card, a little of the story, and up to 2 later scenes that show the graphics
        later = script["scenes"][9:]
        show = [next((x for x in later if x.get(k)), None) for k in ("map", "tl", "counter")]
        keep = {id(x) for x in show[:2] + ([] if all(show[:2]) else show[2:]) if x}
        script["scenes"] = script["scenes"][:9] + [x for x in later if id(x) in keep]
    theme = BRAND_THEME
    STYLE = len(hist) % 6
    count = int(os.getenv("SHORTS") or 3)
    if PREVIEW: count = min(count, 1)
    try: import asks; asks.ready(script, CHANNEL, seo_brain(), count) if count else None; asked = asks.spoken(script, CHANNEL, count)
    except Exception as e: asked = []; print("spoken questions skipped:", repr(e)[:150])
    import topics
    risky = safety.check_text(gemini, script, topics.CHILD_ABUSE)            # before anything is spoken or drawn, so a stopped story costs nothing
    if risky:
        print("STOPPED, not posted:", risky)
        if os.getenv("UPLOAD", "true") == "true" and not PREVIEW: safety.remember(script["wiki"], risky, datetime.date.today().isoformat())
        tg.send(f"🛑 reel-bot ({CHANNEL}): today's video was stopped by the safety check and NOT posted.\n\n{script['title']}\nTopic: {script['wiki']}\nReason: {risky}\n\nNothing to do: the next run takes another story.")
        sys.exit(0)
    total, said = make_audio(script["scenes"], script.get("mood", ""), script.get("mood_end", ""), [m for h in hist[-3:] for m in h.get("music", [])], asked)               # the voice first: it decides which scenes fit into the Shorts
    cuts = shorts.windows(script["scenes"], script.get("shorts"), count) if count else []
    tall = {i for i, s in enumerate(script["scenes"]) for a, b, *_ in cuts if a <= s["start"] < b}
    ai = ai_images(script["scenes"], theme, script, hist, tall)
    if not ai and script["mode"] != "legend": add_pictures(script["scenes"])   # real old photos never go into an invented story
    used = add_clips(script["scenes"])
    sc = script["scenes"]
    sc[len(sc) // 2].update(cta="like", overlay=""); sc[-1].update(cta="end", overlay="", stat="")      # the button and a big word would cover each other
    if any(s.get("map") for s in sc):
        try:
            world = requests.get("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson", timeout=60).json()
            rings = [r for f in world["features"] for poly in ([f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"]) for r in poly[:1]]
            for s in sc:
                if isinstance(s.get("map"), dict): s["world"] = rings
        except Exception as e: print("map skipped:", e)
    marks = [(0, "The story begins")]
    for s in sc:
        if s.get("chapter") and s["start"] - marks[-1][0] >= 15: marks.append((s["start"], s["chapter"]))
    import seo
    chapters = "\n".join(f"{int(t)//60}:{int(t)%60:02d} {c}" for t, c in marks) if len(marks) >= 3 else ""
    script["description"] = seo.final_description({"description": script["description"], "hashtags": script.get("hashtags", [])}, script.get("question", ""), chapters)
    if script["mode"] == "legend": script["description"] = LEGEND_NOTE[CHANNEL] + "\n\n" + script["description"]
    print("DESCRIPTION:\n" + script["description"])
    render.film(sc, theme, 0, total, OUT / "reel.mp4")
    if not (OUT/"thumb.jpg").exists(): render.thumb_fallback(script, theme)
    up = os.getenv("UPLOAD", "true") == "true"
    vid, short_ids, made, shared = None, [], [], []
    if up:
        vid = upload(script)
        hist.append({"title": script["title"], "wiki": script["wiki"], "mode": script["mode"], "famous": script.get("famous"), "music": audio.USED[:], "thumb_style": script.get("thumb_style"), "thumb_text": script.get("thumb_text"),
                     "date": datetime.date.today().isoformat(), "id": vid, "length": round(total), **({"winners": WINNERS[:]} if WINNERS else {}),
                     "marks": [(round(s["start"]), s["say"]) for s in sc]})
        for h in hist[:-30]: h.pop("marks", None)
        save_history(hist)                                       # saved at once: a later problem cannot repeat this story
        USED.write_text(json.dumps(used[-3000:]))
    else:
        save_history(hist)
    if count: made = shorts.make(script, theme, count, CHANNEL, said)
    script["name"] = "" if script["mode"] == "legend" else seo.story_name(script["title"], script.get("wiki"))
    for m in made: m["title"] = seo.named(m["title"], script["name"])
    if made: print("SHORT TITLES:", " || ".join(m["title"] for m in made))
    if up:
        yt = youtube()
        short_ids = upload_shorts(yt, made, vid, script)
        hist[-1]["shorts"] = [{"id": m["id"], "title": m["title"], "hook": m["hook"]} for m in made if m.get("id")]
        save_history(hist)                                       # so the next runs can learn which Shorts work
        done = {"Subtitles": extras.add_captions(yt, vid, sc, CHANNEL)}
        if script.get("playlist"): done[f"Playlist \"{script['playlist']}\""] = extras.add_to_playlist(yt, vid, script["playlist"])
        import social
    for m in made: m["caption"] = "\n\n".join(x for x in (m.get("question"), m["title"], m["hook"], topic_line(script), LEGEND_NOTE[CHANNEL] if script["mode"] == "legend" else "", topic_tags(script)) if x)
    if up:
        shared = [f"{k}: {'OK' if ok else 'FAILED (the YouTube permission may be missing: SETUP_NEW.md, step 3)'}" for k, ok in done.items()]
        lines, full_video = social.share(CHANNEL, OUT/"reel.mp4", script["title"], script["description"], made,
                              [publish_time(h) for h in (2, 7, 24)], publish_time(), vid, script.get("question", ""),
                              LEGEND_NOTE[CHANNEL] if script["mode"] == "legend" else "")
        shared += lines
        if script.get("playlist") and any(x == "Facebook video: OK" for x in lines):
            shared.append(f"👉 By hand, because Facebook does not let bots do it: add this video to your Facebook playlist \"{script['playlist']}\"")
        shared += social.share_pictures(CHANNEL, gemini, script, full_video, publish_time(social.PICTURES_LATER),
                                        LEGEND_NOTE[CHANNEL] if script["mode"] == "legend" else "")
    msg = (f"✅ reel-bot ({CHANNEL}) {'UPLOADED' if vid else 'preview made (not uploaded)'}\n\n{script['title']}\n"
           f"Topic: {script.get('wiki','')} [{script.get('mode','')}]\nThumbnail design: {script.get('thumb_style','-')}\nLength: {total/60:.1f} min\nShorts: {len(made)} made, {len(short_ids)} uploaded")
    if vid: msg += f"\nhttps://youtu.be/{vid}"
    if vid and not script.get("thumb_ok"): msg += "\n⚠️ YouTube refused the thumbnail. Check youtube.com/verify, then set it by hand."
    if short_ids: msg += "\n\nShorts (in YouTube Studio, set 'Related video' on each to the long video):\n" + "\n".join(f"https://youtube.com/shorts/{i}" for i in short_ids)
    if shared: msg += "\n\n" + "\n".join(shared)
    if safety.NOTES: msg += "\n\n" + "\n".join(safety.NOTES)
    if theme_news and up: tg.send(theme_news)
    tg.send_all(msg, script, made, OUT, CHANNEL)
