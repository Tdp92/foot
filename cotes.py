"""Cotes publiques (football-data.co.uk), sans clé : affichage seulement, jamais dans les calculs."""
import csv, io, re, html, unicodedata, urllib.request
from datetime import datetime, date
from difflib import SequenceMatcher

LIGUES = {"Premier League":"E0", "Ligue 1":"F1", "Liga":"SP1", "Bundesliga":"D1", "Serie A":"I1"}
# abréviations du fichier -> noms courants
ALIAS = {"man united":"manchester united", "man city":"manchester city", "nott'm forest":"nottingham forest",
         "wolves":"wolverhampton wanderers", "paris sg":"paris saint germain", "ath madrid":"atletico madrid",
         "ath bilbao":"athletic bilbao", "m'gladbach":"borussia monchengladbach", "ein frankfurt":"eintracht frankfurt",
         "sociedad":"real sociedad", "betis":"real betis", "celta":"celta vigo", "espanol":"espanyol",
         "vallecano":"rayo vallecano", "st etienne":"saint etienne", "fc koln":"koln", "leverkusen":"bayer leverkusen"}
MATCHS = None

def charger():
    global MATCHS
    if MATCHS is None:
        try:
            req = urllib.request.Request("https://www.football-data.co.uk/fixtures.csv", headers={"User-Agent":"appli-sport/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                MATCHS = list(csv.DictReader(io.StringIO(r.read().decode("utf-8-sig", "replace"))))
        except Exception as ex:
            print("Cotes indisponibles :", ex)
            MATCHS = []
    return MATCHS

def mots(nom):
    nom = ALIAS.get(nom.lower(), nom)
    s = unicodedata.normalize("NFKD", nom).encode("ascii","ignore").decode().lower().replace("-"," ")
    return [m for m in s.split() if m not in ("fc","cf","afc","sc","ac","as","club","de")]

def proche(a, b):
    x, y = mots(a), mots(b)
    if x and y and (set(x) <= set(y) or set(y) <= set(x)): return 1
    return SequenceMatcher(None, " ".join(x), " ".join(y)).ratio()

def foot(ligue, dom, ext, quand):
    best, score = None, .75
    for m in charger():
        if m.get("Div") != LIGUES.get(ligue): continue
        try: ecart = abs((datetime.strptime(m["Date"], "%d/%m/%Y").date() - date.fromisoformat(quand[:10])).days)
        except (KeyError, ValueError): continue
        s = min(proche(dom, m["HomeTeam"]), proche(ext, m["AwayTeam"]))
        if s >= score and ecart <= 1: best, score = m, s
    if not best: return ""
    cases = " | ".join(f"{t} <b>{html.escape(best[c])}</b>" for t,c in (("1","B365H"),("Nul","B365D"),("2","B365A")) if best.get(c))
    return (f"<p style='margin:8px 0 0;font-size:12px;text-align:center;color:var(--doux)'>Cotes Bet365 : {cases}</p>") if cases else ""

PRONOSOFT = "https://www.pronosoft.com/fr/parions_sport/liste-parions-sport-plein-ecran.htm"
LIGNES = None

def lignes_pronosoft():
    """Cellules de chaque ligne de la liste ParionsSport."""
    global LIGNES
    if LIGNES is None:
        LIGNES = []
        try:
            req = urllib.request.Request(PRONOSOFT, headers={"User-Agent":"Mozilla/5.0 (appli-sport, usage personnel)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                brut = r.read()
                page = brut.decode(r.headers.get_content_charset() or "utf-8", "replace")
            for tr in re.split(r"<tr\b", page, flags=re.I)[1:]:
                cellules = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, flags=re.I|re.S)
                LIGNES.append([html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in cellules])
        except Exception as ex:
            print("Cotes tennis indisponibles :", ex)
    return LIGNES

def tennis(tour, a, b, quand):
    colle = lambda t: re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", t).encode("ascii","ignore").decode().lower())
    def famille(nom):
        m = mots(nom)
        return colle(m[1] if len(m) > 1 else m[0])[:7]
    x, y = famille(a), famille(b)
    for c in lignes_pronosoft():
        # numéro du pari, cote 1, nul inexistant (0), cote 2
        i = next((i for i in range(len(c)-3) if c[i].isdigit() and c[i+2] == "0"
                  and re.fullmatch(r"\d+,\d+", c[i+1]) and re.fullmatch(r"\d+,\d+", c[i+3])), None)
        if i is None: continue
        affiche = next((t for t in c[:i] if x in colle(t[:60]) and y in colle(t[:60])), None)
        if not affiche or "/" in affiche[:60]: continue
        un, deux = c[i+1], c[i+3]
        if colle(affiche).find(x) > colle(affiche).find(y): un, deux = deux, un
        return (f"<p style='margin:8px 0 0;font-size:12px;text-align:center;color:var(--doux)'>"
                f"Cotes ParionsSport : 1 <b>{un}</b> | 2 <b>{deux}</b></p>")
    return ""

def inserer(page, marque, bloc):
    """Place le bloc devant la dernière occurrence de la marque (la carte en cours)."""
    i = page.rfind(marque)
    return page if i < 0 else page[:i] + bloc + page[i:]
