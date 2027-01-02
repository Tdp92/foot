"""Cotes publiques (football-data.co.uk), sans clé : affichage seulement, jamais dans les calculs."""
import urllib.parse
import time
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

# ============================================================
# FLASHscore — COTES TENNIS SANS CLE API
# ============================================================

FS_FEED = "https://www.flashscore.com/x/feed/f_2_0_2_en-gb_1"
FS_ODDS = "https://global.ds.lsapp.eu/odds/pq_graphql"

FS_HEADERS = {
    "x-fsign": "SW9D1eZo",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Referer": "https://www.flashscore.com/",
    "Origin": "https://www.flashscore.com",
    "Accept": "*/*",
}

FS_MATCH_CACHE = None
FS_MATCH_CACHE_DATE = 0
FS_ODDS_CACHE = {}


def fs_get(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)

    req = urllib.request.Request(url, headers=FS_HEADERS)

    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def fs_norm(nom):
    return "".join(
        c for c in unicodedata.normalize("NFKD", str(nom))
        .encode("ascii", "ignore").decode().lower()
        if c.isalnum()
    )


def fs_score(a, b):
    x, y = fs_norm(a), fs_norm(b)

    if not x or not y:
        return 0

    if x == y:
        return 1

    # Compare aussi les noms de famille
    ta = [t for t in re.findall(r"[a-z]+", x) if len(t) >= 4]
    tb = [t for t in re.findall(r"[a-z]+", y) if len(t) >= 4]

    if ta and tb and (ta[-1] in tb or tb[-1] in ta):
        return 1

    return SequenceMatcher(None, x, y).ratio()


def fs_matchs():
    global FS_MATCH_CACHE, FS_MATCH_CACHE_DATE

    if FS_MATCH_CACHE is not None and time.time() - FS_MATCH_CACHE_DATE < 600:
        return FS_MATCH_CACHE

    matchs = []
    courant = ""
    simple = False

    try:
        page = fs_get(FS_FEED)

        for section in page.split("~"):
            champs = {}

            for morceau in section.split(chr(0xAC)):
                if chr(0xF7) in morceau:
                    k, v = morceau.split(chr(0xF7), 1)
                    champs[k] = v

            if "ZA" in champs:
                courant = champs["ZA"]
                titre = courant.lower()
                simple = (
                    "singles" in titre
                    and ("atp" in titre or "wta" in titre)
                )
                continue

            if not simple or "AA" not in champs:
                continue

            if champs.get("AB") == "3":
                continue

            matchs.append({
                "id": champs["AA"],
                "joueur1": champs.get("AE", ""),
                "joueur2": champs.get("AF", ""),
                "date": champs.get("AD", "0"),
                "tournoi": courant,
            })

        FS_MATCH_CACHE = matchs
        FS_MATCH_CACHE_DATE = time.time()

        print("Flashscore tennis :", len(matchs), "matchs récupérés")

    except Exception as ex:
        print("Flashscore matchs indisponibles :", ex)

        if FS_MATCH_CACHE is None:
            FS_MATCH_CACHE = []

    return FS_MATCH_CACHE


def fs_cotes(event_id):
    if event_id in FS_ODDS_CACHE:
        return FS_ODDS_CACHE[event_id]

    resultats = []

    try:
        data = json.loads(fs_get(
            FS_ODDS,
            {
                "_hash": "oce",
                "eventId": event_id,
                "projectId": "2",
                "geoIpCode": "FR",
            }
        ))

        evenement = data.get("data", {}).get("findOddsByEventId") or {}

        bookmakers = {}

        for item in evenement.get("settings", {}).get("bookmakers", []):
            bk = item.get("bookmaker", {})
            bookmakers[str(bk.get("id"))] = bk.get("name", "Bookmaker")

        for item in evenement.get("odds", []):
            if item.get("bettingType") != "HOME_AWAY":
                continue

            if item.get("bettingScope") != "FULL_TIME":
                continue

            valeurs = item.get("odds", [])

            if len(valeurs) < 2:
                continue

            try:
                cote1 = float(valeurs[0]["value"])
                cote2 = float(valeurs[1]["value"])
            except (TypeError, ValueError, KeyError):
                continue

            if cote1 <= 1 or cote2 <= 1:
                continue

            bk_id = str(item.get("bookmakerId", ""))

            resultats.append({
                "book": bookmakers.get(bk_id, "Bookmaker"),
                "cote1": cote1,
                "cote2": cote2,
            })

    except Exception as ex:
        print("Flashscore cotes indisponibles :", ex)

    FS_ODDS_CACHE[event_id] = resultats
    return resultats

def tennis_pronosoft(tour, a, b, quand):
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

def tennis(tour, a, b, quand):
    # Recherche du match sur Flashscore
    for m in fs_matchs():
        s1 = fs_score(a, m["joueur1"])
        s2 = fs_score(b, m["joueur2"])

        inverse1 = fs_score(a, m["joueur2"])
        inverse2 = fs_score(b, m["joueur1"])

        direct = min(s1, s2)
        inverse = min(inverse1, inverse2)

        if max(direct, inverse) < 0.78:
            continue

        # Vérification de la date
        try:
            d = date.fromtimestamp(int(m["date"]))
            if quand and abs((d - date.fromisoformat(quand[:10])).days) > 1:
                continue
        except (ValueError, TypeError, OSError):
            pass

        cotes = fs_cotes(m["id"])

        if not cotes:
            continue

        # Meilleure cote de chaque joueur
        best1 = None
        best2 = None

        for c in cotes:
            cote1, cote2 = (
                (c["cote1"], c["cote2"])
                if direct >= inverse
                else (c["cote2"], c["cote1"])
            )

            if best1 is None or cote1 > best1["cote"]:
                best1 = {"cote": cote1, "book": c["book"]}

            if best2 is None or cote2 > best2["cote"]:
                best2 = {"cote": cote2, "book": c["book"]}

        if best1 and best2:
            return (
                "<p style='margin:8px 0 0;font-size:12px;"
                "text-align:center;color:var(--doux)'>"
                "Meilleures cotes Flashscore : "
                f"1 <b>{best1['cote']:.2f}</b> "
                f"({html.escape(best1['book'])}) | "
                f"2 <b>{best2['cote']:.2f}</b> "
                f"({html.escape(best2['book'])})"
                "</p>"
            )

    # Secours : Pronosoft
    return tennis_pronosoft(tour, a, b, quand)

def inserer(page, marque, bloc):
    """Place le bloc devant la dernière occurrence de la marque (la carte en cours)."""
    i = page.rfind(marque)
    return page if i < 0 else page[:i] + bloc + page[i:]


def tester_winamax():
    import socketio

    sio = socketio.Client(
        reconnection=False,
        logger=False,
        engineio_logger=False
    )

    recherches = [
        "real madrid",
        "barcelone",
        "barcelona",
        "atletico madrid",
        "atlético madrid",
        "sevilla",
        "séville",
        "valencia",
        "valence",
        "villarreal",
        "vila-real",
        "real betis",
        "betis",
        "athletic bilbao",
        "athletic club",
        "real sociedad",
        "girona",
        "getafe",
        "celta vigo",
        "osasuna",
        "espanyol",
        "mallorca",
        "rayo vallecano"
    ]

    championnats = [1, 4, 29, 33, 42, 83, 95, 833, 3657]

    resultats = set()
    compteur = {"messages": 0}

    def analyser(data):
        if not isinstance(data, dict):
            return

        matches = data.get("matches", {})

        if not isinstance(matches, dict):
            return

        for match_id, match in matches.items():
            if not isinstance(match, dict):
                continue

            nom = str(match.get("title", "")).lower()

            for equipe in recherches:
                if equipe in nom:
                    resultat = (
                        str(match.get("title")),
                        str(match_id),
                        str(match.get("tournamentId"))
                    )

                    if resultat not in resultats:
                        resultats.add(resultat)

                        print("\n================================")
                        print("MATCH TROUVE :", resultat[0])
                        print("ID MATCH :", resultat[1])
                        print("ID CHAMPIONNAT :", resultat[2])
                        print("================================")

    @sio.on("connect")
    def connect():
        print("WINAMAX CONNECTE")

        for tournoi_id in championnats:
            sio.emit("m", {
                "route": f"tournament:{tournoi_id}"
            })

            print("RECHERCHE CHAMPIONNAT ID :", tournoi_id)

    @sio.on("m")
    def message(data):
        compteur["messages"] += 1
        analyser(data)

    @sio.on("message")
    def message_standard(data):
        compteur["messages"] += 1
        analyser(data)

    @sio.on("disconnect")
    def disconnect():
        print("WINAMAX DECONNECTE")

    try:
        sio.connect(
            "https://sports-eu-west-3.winamax.fr",
            transports=["websocket"],
            socketio_path="/uof-sports-server/socket.io/",
            headers={
                "Origin": "https://www.winamax.fr"
            }
        )

        sio.sleep(15)

        print("\n========== BILAN ==========")
        print("MESSAGES RECUS :", compteur["messages"])
        print("MATCHS REPERES :", len(resultats))

        if not resultats:
            print("AUCUN MATCH TROUVE")

    except Exception as e:
        print("ERREUR WINAMAX :", repr(e))

    finally:
        if sio.connected:
            sio.disconnect()
