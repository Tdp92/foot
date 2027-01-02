"""Cotes football et tennis : Winamax, Bet365, Flashscore et Pronosoft."""

import urllib.parse
import time
import csv, io, re, html, unicodedata, urllib.request, json
import threading
import uuid
from datetime import datetime, date
from difflib import SequenceMatcher

# ============================================================
# FOOTBALL
# ============================================================

LIGUES = {
    "Premier League": "E0",
    "Ligue 1": "F1",
    "Liga": "SP1",
    "Bundesliga": "D1",
    "Serie A": "I1"
}

WINAMAX_LIGUES = {
    "Premier League": 1,
    "Ligue 1": 4,
    "Liga": 36,
    "Bundesliga": 42,
    "Serie A": 33
}

ALIAS = {
    "man united": "manchester united",
    "man city": "manchester city",
    "nott'm forest": "nottingham forest",
    "wolves": "wolverhampton wanderers",
    "paris sg": "paris saint germain",
    "ath madrid": "atletico madrid",
    "ath bilbao": "athletic bilbao",
    "m'gladbach": "borussia monchengladbach",
    "ein frankfurt": "eintracht frankfurt",
    "sociedad": "real sociedad",
    "betis": "real betis",
    "celta": "celta vigo",
    "espanol": "espanyol",
    "vallecano": "rayo vallecano",
    "st etienne": "saint etienne",
    "fc koln": "koln",
    "leverkusen": "bayer leverkusen"
}

MATCHS = None

WINAMAX_CACHE = None
WINAMAX_TIMESTAMP = 0
WINAMAX_TTL = 300
WINAMAX_LOCK = threading.Lock()


def charger():
    global MATCHS

    if MATCHS is None:
        try:
            req = urllib.request.Request(
                "https://www.football-data.co.uk/fixtures.csv",
                headers={"User-Agent": "appli-sport/1.0"}
            )

            with urllib.request.urlopen(req, timeout=30) as r:
                MATCHS = list(csv.DictReader(
                    io.StringIO(r.read().decode("utf-8-sig", "replace"))
                ))

        except Exception as ex:
            print("Cotes Bet365 indisponibles :", ex)
            MATCHS = []

    return MATCHS


def mots(nom):
    nom = str(nom or "")
    nom = ALIAS.get(nom.lower(), nom)

    s = unicodedata.normalize("NFKD", nom)
    s = s.encode("ascii", "ignore").decode().lower().replace("-", " ")

    return [
        m for m in s.split()
        if m not in ("fc", "cf", "afc", "sc", "ac", "as", "club", "de")
    ]


def proche(a, b):
    x, y = mots(a), mots(b)

    if x and y and (set(x) <= set(y) or set(y) <= set(x)):
        return 1

    return SequenceMatcher(
        None, " ".join(x), " ".join(y)
    ).ratio()


# ============================================================
# WINAMAX — RECUPERATION DES CINQ CHAMPIONNATS
# ============================================================

def charger_winamax(force=False):
    """
    Récupère les matchs, paris, sélections et cotes Winamax.
    Les données sont conservées en mémoire pendant 5 minutes.
    """

    global WINAMAX_CACHE, WINAMAX_TIMESTAMP

    with WINAMAX_LOCK:

        if (
            not force
            and WINAMAX_CACHE is not None
            and time.time() - WINAMAX_TIMESTAMP < WINAMAX_TTL
        ):
            return WINAMAX_CACHE

        try:
            import socketio

        except ImportError:
            print("Winamax : dépendances Socket.IO absentes.")
            return WINAMAX_CACHE or {}

        sio = socketio.Client(
            reconnection=False,
            logger=False,
            engineio_logger=False
        )

        evenements = []

        @sio.on("connect")
        def connect():
            print("WINAMAX SOCKET CONNECTE")

            for ligue, tournoi_id in WINAMAX_LIGUES.items():

                sio.emit("m", {
                    "route": f"tournament:{tournoi_id}",
                    "requestId": str(uuid.uuid4())
                })

                print("WINAMAX : championnat demandé :", ligue, tournoi_id)

        @sio.on("m")
        def recevoir(data):
            if isinstance(data, dict):
                evenements.append(data)

        @sio.on("message")
        def recevoir_message(data):
            if isinstance(data, dict):
                evenements.append(data)

        try:
            sio.connect(
                "https://sports-eu-west-3.winamax.fr",
                transports=["websocket"],
                socketio_path="/uof-sports-server/socket.io/",
                headers={
                    "Origin": "https://www.winamax.fr"
                }
            )

            # Laisse le temps aux cinq réponses d'arriver.
            sio.sleep(15)

            donnees = {
                "matches": {},
                "bets": {},
                "outcomes": {},
                "odds": {}
            }

            def fusionner(obj):
                if not isinstance(obj, dict):
                    return

                # Certaines réponses peuvent être encapsulées dans data.
                if isinstance(obj.get("data"), dict):
                    fusionner(obj["data"])

                for cle in ("matches", "bets", "outcomes", "odds"):
                    valeur = obj.get(cle)

                    if isinstance(valeur, dict):
                        donnees[cle].update(valeur)

            for evenement in evenements:
                fusionner(evenement)

            if donnees["matches"]:
                WINAMAX_CACHE = donnees
                WINAMAX_TIMESTAMP = time.time()

                print(
                    "WINAMAX :",
                    len(donnees["matches"]),
                    "matchs récupérés |",
                    len(donnees["bets"]),
                    "paris |",
                    len(donnees["odds"]),
                    "cotes"
                )

            else:
                print("WINAMAX : aucun match récupéré")

        except Exception as ex:
            print("Erreur récupération Winamax :", repr(ex))

        finally:
            if sio.connected:
                sio.disconnect()

        return WINAMAX_CACHE or {}


def winamax_date(match):
    """Convertit la date Winamax en date française."""

    valeur = (
        match.get("matchStart")
        or match.get("startTime")
        or match.get("startDate")
        or match.get("date")
    )

    if valeur is None:
        return None

    try:
        if isinstance(valeur, (int, float)):
            timestamp = float(valeur)

            if timestamp > 100000000000:
                timestamp /= 1000

            return datetime.fromtimestamp(timestamp).date()

        texte = str(valeur)

        try:
            return datetime.fromisoformat(
                texte.replace("Z", "+00:00")
            ).date()
        except ValueError:
            pass

        for format_date in (
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%Y-%m-%d %H:%M:%S"
        ):
            try:
                return datetime.strptime(
                    texte[:19], format_date
                ).date()
            except ValueError:
                continue

    except (ValueError, TypeError, OSError):
        pass

    return None


def winamax_equipes(match):
    """Extrait les deux équipes du match Winamax."""

    titre = str(match.get("title") or "")

    separateurs = [
        r"\s+-\s+",
        r"\s+–\s+",
        r"\s+—\s+",
        r"\s+vs\.?\s+"
    ]

    for separateur in separateurs:
        equipes = re.split(separateur, titre, maxsplit=1, flags=re.I)

        if len(equipes) == 2:
            return equipes[0].strip(), equipes[1].strip()

    # Autres formats possibles
    domicile = (
        match.get("homeTeam")
        or match.get("home")
        or match.get("homeName")
    )

    exterieur = (
        match.get("awayTeam")
        or match.get("away")
        or match.get("awayName")
    )

    def nom_equipe(valeur):
        if isinstance(valeur, dict):
            return (
                valeur.get("name")
                or valeur.get("title")
                or valeur.get("label")
                or ""
            )
        return str(valeur or "")

    if domicile and exterieur:
        return nom_equipe(domicile), nom_equipe(exterieur)

    return "", ""


def winamax_nombre(valeur):
    """Convertit une cote Winamax en cote décimale."""

    if isinstance(valeur, dict):
        valeur = (
            valeur.get("value")
            or valeur.get("odd")
            or valeur.get("odds")
            or valeur.get("decimal")
        )

    try:
        cote = float(valeur)
    except (ValueError, TypeError):
        return None

    # Certaines réponses fournissent les cotes en centièmes.
    if cote > 100:
        cote /= 100

    if cote <= 1 or cote > 100:
        return None

    return cote


def winamax_pari(match_id, match, paris):
    """Retrouve le marché résultat 1N2 du match."""

    bet_id = match.get("mainBetId")

    pari = paris.get(str(bet_id), paris.get(bet_id))

    if isinstance(pari, dict):
        template = str(pari.get("template", "")).lower()

        if (
            template == "3way"
            and len(pari.get("outcomes", [])) == 3
        ):
            return pari

    # Si le pari principal n'est pas le marché 1N2,
    # recherche dans les autres marchés du match.
    for p in paris.values():

        if not isinstance(p, dict):
            continue

        if str(p.get("matchId")) != str(match_id):
            continue

        if len(p.get("outcomes", [])) != 3:
            continue

        template = str(p.get("template", "")).lower()
        titre = str(p.get("betTitle", "")).lower()

        if (
            template == "3way"
            or "résultat" in titre
            or "resultat" in titre
            or p.get("marketId") == 1
        ):
            return p

    return None


def winamax_cotes_1n2(match_id, match, donnees):
    """Récupère les trois cotes du marché résultat."""

    paris = donnees.get("bets", {})
    selections = donnees.get("outcomes", {})
    cotes = donnees.get("odds", {})

    pari = winamax_pari(match_id, match, paris)

    if not pari:
        return None

    identifiants = pari.get("outcomes", [])

    if len(identifiants) != 3:
        return None

    valeurs = []

    for outcome_id in identifiants:

        selection = selections.get(
            str(outcome_id),
            selections.get(outcome_id, {})
        )

        cote_brute = cotes.get(
            str(outcome_id),
            cotes.get(outcome_id)
        )

        if cote_brute is None and isinstance(selection, dict):
            cote_brute = selection.get("odds")

        cote = winamax_nombre(cote_brute)

        if cote is None:
            return None

        label = ""

        if isinstance(selection, dict):
            label = str(
                selection.get("label")
                or selection.get("name")
                or selection.get("title")
                or ""
            ).lower()

        valeurs.append((label, cote))

    # Les trois issues sont normalement ordonnées 1 / N / 2.
    # Si les libellés sont explicites, on les utilise.
    resultat = {"1": None, "N": None, "2": None}

    for label, cote in valeurs:

        label = label.strip()

        if label in ("1", "home", "domicile"):
            resultat["1"] = cote

        elif label in ("n", "x", "nul", "draw", "match nul"):
            resultat["N"] = cote

        elif label in ("2", "away", "extérieur", "exterieur"):
            resultat["2"] = cote

    # Si les libellés ne sont pas exploitables,
    # on conserve l'ordre des trois issues du marché.
    if not all(resultat.values()):
        resultat = {
            "1": valeurs[0][1],
            "N": valeurs[1][1],
            "2": valeurs[2][1]
        }

    return resultat


def cotes_match_winamax(ligue, dom, ext, quand):
    """Recherche les cotes Winamax du match demandé."""

    donnees = charger_winamax()

    matchs = donnees.get("matches", {})

    if not matchs:
        return None

    tournoi_id = WINAMAX_LIGUES.get(ligue)

    if tournoi_id is None:
        return None

    try:
        date_demandee = date.fromisoformat(str(quand)[:10])
    except (ValueError, TypeError):
        date_demandee = None

    meilleur = None
    meilleur_score = 0
    meilleur_inverse = False

    for match_id, match in matchs.items():

        if not isinstance(match, dict):
            continue

        if str(match.get("tournamentId")) != str(tournoi_id):
            continue

        domicile, exterieur = winamax_equipes(match)

        if not domicile or not exterieur:
            continue

        direct = min(
            proche(dom, domicile),
            proche(ext, exterieur)
        )

        inverse = min(
            proche(dom, exterieur),
            proche(ext, domicile)
        )

        score = max(direct, inverse)

        if score < 0.75:
            continue

        # Vérification de la date lorsque disponible.
        date_match = winamax_date(match)

        if (
            date_demandee
            and date_match
            and abs((date_match - date_demandee).days) > 1
        ):
            continue

        if score > meilleur_score:
            meilleur = (match_id, match)
            meilleur_score = score
            meilleur_inverse = inverse > direct

    if not meilleur:
        return None

    match_id, match = meilleur

    resultat = winamax_cotes_1n2(
        match_id,
        match,
        donnees
    )

    if not resultat:
        return None

    # Si les équipes sont inversées, on inverse les cotes 1 et 2.
    if meilleur_inverse:
        resultat["1"], resultat["2"] = (
            resultat["2"],
            resultat["1"]
        )

    return resultat


# ============================================================
# BET365 — SECOURS FOOTBALL
# ============================================================

def foot(ligue, dom, ext, quand):

    # 1. Priorité aux cotes Winamax.
    try:
        resultat = cotes_match_winamax(
            ligue, dom, ext, quand
        )

        if resultat:
            return (
                "<p style='margin:8px 0 0;font-size:12px;"
                "text-align:center;color:var(--doux)'>"
                "Cotes Winamax : "
                f"1 <b>{resultat['1']:.2f}</b> | "
                f"Nul <b>{resultat['N']:.2f}</b> | "
                f"2 <b>{resultat['2']:.2f}</b>"
                "</p>"
            )

    except Exception as ex:
        print("Erreur cotes Winamax :", repr(ex))

    # 2. Secours Bet365.
    best, score = None, .75

    for m in charger():

        if m.get("Div") != LIGUES.get(ligue):
            continue

        try:
            ecart = abs(
                (
                    datetime.strptime(
                        m["Date"], "%d/%m/%Y"
                    ).date()
                    - date.fromisoformat(quand[:10])
                ).days
            )

        except (KeyError, ValueError):
            continue

        s = min(
            proche(dom, m["HomeTeam"]),
            proche(ext, m["AwayTeam"])
        )

        if s >= score and ecart <= 1:
            best, score = m, s

    if not best:
        return ""

    cases = " | ".join(
        f"{t} <b>{html.escape(best[c])}</b>"
        for t, c in (
            ("1", "B365H"),
            ("Nul", "B365D"),
            ("2", "B365A")
        )
        if best.get(c)
    )

    return (
        f"<p style='margin:8px 0 0;font-size:12px;"
        f"text-align:center;color:var(--doux)'>"
        f"Cotes Bet365 : {cases}</p>"
    ) if cases else ""


# ============================================================
# PRONOSOFT — TENNIS
# ============================================================

PRONOSOFT = (
    "https://www.pronosoft.com/fr/parions_sport/"
    "liste-parions-sport-plein-ecran.htm"
)

LIGNES = None


def lignes_pronosoft():
    """Cellules de chaque ligne de la liste ParionsSport."""

    global LIGNES

    if LIGNES is None:
        LIGNES = []

        try:
            req = urllib.request.Request(
                PRONOSOFT,
                headers={
                    "User-Agent": "Mozilla/5.0 (appli-sport, usage personnel)"
                }
            )

            with urllib.request.urlopen(req, timeout=30) as r:
                brut = r.read()

                page = brut.decode(
                    r.headers.get_content_charset() or "utf-8",
                    "replace"
                )

            for tr in re.split(
                r"<tr\b", page, flags=re.I
            )[1:]:

                cellules = re.findall(
                    r"<td\b[^>]*>(.*?)</td>",
                    tr,
                    flags=re.I | re.S
                )

                LIGNES.append([
                    html.unescape(
                        re.sub(r"<[^>]+>", " ", c)
                    ).strip()
                    for c in cellules
                ])

        except Exception as ex:
            print("Cotes tennis indisponibles :", ex)

    return LIGNES


# ============================================================
# FLASHSCORE — COTES TENNIS SANS CLE API
# ============================================================

FS_FEED = "https://www.flashscore.com/x/feed/f_2_0_2_en-gb_1"
FS_ODDS = "https://global.ds.lsapp.eu/odds/pq_graphql"

FS_HEADERS = {
    "x-fsign": "SW9D1eZo",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
    ),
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

    req = urllib.request.Request(
        url,
        headers=FS_HEADERS
    )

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

    ta = [
        t for t in re.findall(r"[a-z]+", x)
        if len(t) >= 4
    ]

    tb = [
        t for t in re.findall(r"[a-z]+", y)
        if len(t) >= 4
    ]

    if ta and tb and (ta[-1] in tb or tb[-1] in ta):
        return 1

    return SequenceMatcher(None, x, y).ratio()


def fs_matchs():

    global FS_MATCH_CACHE, FS_MATCH_CACHE_DATE

    if (
        FS_MATCH_CACHE is not None
        and time.time() - FS_MATCH_CACHE_DATE < 600
    ):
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

        print(
            "Flashscore tennis :",
            len(matchs),
            "matchs récupérés"
        )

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
        data = json.loads(
            fs_get(
                FS_ODDS,
                {
                    "_hash": "oce",
                    "eventId": event_id,
                    "projectId": "2",
                    "geoIpCode": "FR",
                }
            )
        )

        evenement = (
            data.get("data", {}).get("findOddsByEventId")
            or {}
        )

        bookmakers = {}

        for item in evenement.get(
            "settings", {}
        ).get("bookmakers", []):

            bk = item.get("bookmaker", {})

            bookmakers[str(bk.get("id"))] = bk.get(
                "name", "Bookmaker"
            )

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
                "book": bookmakers.get(
                    bk_id, "Bookmaker"
                ),
                "cote1": cote1,
                "cote2": cote2,
            })

    except Exception as ex:
        print("Flashscore cotes indisponibles :", ex)

    FS_ODDS_CACHE[event_id] = resultats

    return resultats


def tennis_pronosoft(tour, a, b, quand):

    colle = lambda t: re.sub(
        r"[^a-z]",
        "",
        unicodedata.normalize("NFKD", t)
        .encode("ascii", "ignore").decode().lower()
    )

    def famille(nom):
        m = mots(nom)
        return colle(m[1] if len(m) > 1 else m[0])[:7]

    x, y = famille(a), famille(b)

    for c in lignes_pronosoft():

        i = next(
            (
                i for i in range(len(c) - 3)
                if c[i].isdigit()
                and c[i + 2] == "0"
                and re.fullmatch(r"\d+,\d+", c[i + 1])
                and re.fullmatch(r"\d+,\d+", c[i + 3])
            ),
            None
        )

        if i is None:
            continue

        affiche = next(
            (
                t for t in c[:i]
                if x in colle(t[:60])
                and y in colle(t[:60])
            ),
            None
        )

        if not affiche or "/" in affiche[:60]:
            continue

        un, deux = c[i + 1], c[i + 3]

        if colle(affiche).find(x) > colle(affiche).find(y):
            un, deux = deux, un

        return (
            f"<p style='margin:8px 0 0;font-size:12px;"
            f"text-align:center;color:var(--doux)'>"
            f"Cotes ParionsSport : "
            f"1 <b>{un}</b> | 2 <b>{deux}</b></p>"
        )

    return ""


def tennis(tour, a, b, quand):

    # Recherche du match sur Flashscore.
    for m in fs_matchs():

        s1 = fs_score(a, m["joueur1"])
        s2 = fs_score(b, m["joueur2"])

        inverse1 = fs_score(a, m["joueur2"])
        inverse2 = fs_score(b, m["joueur1"])

        direct = min(s1, s2)
        inverse = min(inverse1, inverse2)

        if max(direct, inverse) < 0.78:
            continue

        # Vérification de la date.
        try:
            d = date.fromtimestamp(int(m["date"]))

            if quand and abs(
                (d - date.fromisoformat(quand[:10])).days
            ) > 1:
                continue

        except (ValueError, TypeError, OSError):
            pass

        cotes = fs_cotes(m["id"])

        if not cotes:
            continue

        best1 = None
        best2 = None

        for c in cotes:

            cote1, cote2 = (
                (c["cote1"], c["cote2"])
                if direct >= inverse
                else (c["cote2"], c["cote1"])
            )

            if best1 is None or cote1 > best1["cote"]:
                best1 = {
                    "cote": cote1,
                    "book": c["book"]
                }

            if best2 is None or cote2 > best2["cote"]:
                best2 = {
                    "cote": cote2,
                    "book": c["book"]
                }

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

    # Secours : Pronosoft.
    return tennis_pronosoft(tour, a, b, quand)


# ============================================================
# INSERTION DANS L'APPLICATION
# ============================================================

def inserer(page, marque, bloc):
    """Place le bloc devant la dernière occurrence de la marque."""

    i = page.rfind(marque)

    return page if i < 0 else page[:i] + bloc + page[i:]


# ============================================================
# TEST DE CONNEXION WINAMAX
# ============================================================

def tester_winamax():

    import socketio
    import threading
    import uuid

    sio = socketio.Client(
        reconnection=False,
        logger=False,
        engineio_logger=False
    )

    evenement = threading.Event()
    resultat = {"trouve": False}

    @sio.on("connect")
    def connect():

        print("WINAMAX CONNECTE")

        rid = str(uuid.uuid4())

        sio.emit("m", {
            "route": "tournament:4",
            "menu": True,
            "requestId": rid
        })

        print("CATALOGUE DES CHAMPIONNATS DEMANDE")

    @sio.on("m")
    def message(data):

        if not isinstance(data, dict):
            return

        tournois = data.get("tournaments", {})

        if not isinstance(tournois, dict) or not tournois:
            return

        resultat["trouve"] = True

        print("\nNOMBRE DE TOURNOIS :", len(tournois))
        print("\n========== CHAMPIONNATS ESPAGNOLS ==========")

        mots_cles = [
            "liga",
            "laliga",
            "primera",
            "division",
            "espagne",
            "spain",
            "spanish"
        ]

        trouves = 0

        for tournoi_id, tournoi in tournois.items():

            if not isinstance(tournoi, dict):
                continue

            nom = str(tournoi.get("tournamentName", ""))
            nom_min = nom.lower()

            if any(mot in nom_min for mot in mots_cles):

                print(
                    "ID :", tournoi_id,
                    "| NOM :", nom
                )

                trouves += 1

        print(
            "\nNOMBRE DE COMPETITIONS CORRESPONDANTES :",
            trouves
        )

        print("\n========== CATALOGUE COMPLET ==========")

        for tournoi_id, tournoi in tournois.items():

            if isinstance(tournoi, dict):

                print(
                    "ID :", tournoi_id,
                    "| NOM :", tournoi.get(
                        "tournamentName", tournoi
                    )
                )

        evenement.set()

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

        evenement.wait(timeout=15)

        if not resultat["trouve"]:
            print("CATALOGUE NON RECUPERE")

    except Exception as e:
        print("ERREUR WINAMAX :", repr(e))

    finally:
        if sio.connected:
            sio.disconnect() 


# ============================================================
# AJOUT : WINAMAX TENNIS + COTES SOUS LE SCORE
# (à coller tout à la fin de cotes.py)
# ============================================================

_tennis_secours = tennis  # Flashscore puis Pronosoft
WINAMAX_TENNIS = None
WINAMAX_TENNIS_DATE = 0


def charger_winamax_tennis():
    global WINAMAX_TENNIS, WINAMAX_TENNIS_DATE

    if WINAMAX_TENNIS is not None and time.time() - WINAMAX_TENNIS_DATE < WINAMAX_TTL:
        return WINAMAX_TENNIS

    donnees = {"matches": {}, "bets": {}, "outcomes": {}, "odds": {}}
    demandes = set()

    try:
        import socketio
        sio = socketio.Client(reconnection=False)

        def demander(route):
            sio.emit("m", {"route": route, "requestId": str(uuid.uuid4())})

        def fusionner(obj):
            if not isinstance(obj, dict):
                return
            if isinstance(obj.get("data"), dict):
                fusionner(obj["data"])
            for c in donnees:
                if isinstance(obj.get(c), dict):
                    donnees[c].update(obj[c])
            # demande chaque tournoi de tennis découvert
            for m in list(donnees["matches"].values()):
                if isinstance(m, dict) and str(m.get("sportId")) == "5":
                    t = m.get("tournamentId")
                    if t and t not in demandes:
                        demandes.add(t)
                        demander(f"tournament:{t}")

        sio.on("connect", lambda: demander("sport:5"))
        sio.on("m", fusionner)
        sio.on("message", fusionner)

        try:
            sio.connect("https://sports-eu-west-3.winamax.fr", transports=["websocket"],
                        socketio_path="/uof-sports-server/socket.io/",
                        headers={"Origin": "https://www.winamax.fr"})
            sio.sleep(20)
        finally:
            if sio.connected:
                sio.disconnect()

    except Exception as ex:
        print("Winamax tennis indisponible :", repr(ex))

    print("Winamax tennis :", len(demandes), "tournois")
    WINAMAX_TENNIS, WINAMAX_TENNIS_DATE = donnees, time.time()
    return donnees


def meme_joueur(joueur, nom):
    j = mots(joueur)
    n = mots(str(nom).replace(".", " "))
    return any(t in n for t in (j[1:] or j) if len(t) > 1)


def tennis_winamax(a, b, quand):
    d = charger_winamax_tennis()

    for match_id, m in d["matches"].items():
        if not isinstance(m, dict) or str(m.get("sportId")) != "5":
            continue

        un, deux = winamax_equipes(m)
        if "/" in un + deux:  # doubles
            continue

        direct = meme_joueur(a, un) and meme_joueur(b, deux)
        inverse = meme_joueur(a, deux) and meme_joueur(b, un)
        if not (direct or inverse):
            continue

        jour = winamax_date(m)
        try:
            if jour and quand and abs((jour - date.fromisoformat(quand[:10])).days) > 2:
                continue
        except ValueError:
            pass

        principal = str(m.get("mainBetId"))
        paris = [d["bets"].get(principal)] + [
            p for p in d["bets"].values()
            if isinstance(p, dict) and str(p.get("matchId")) == str(match_id)
            and "vainqueur" in str(p.get("betTitle", "")).lower()
        ]

        for p in paris:
            ids = p.get("outcomes", []) if isinstance(p, dict) else []
            if len(ids) != 2:
                continue
            c = [winamax_nombre(d["odds"].get(str(i))) for i in ids]
            if all(c):
                return c if direct else c[::-1]

    return None


def tennis(tour, a, b, quand):
    c = tennis_winamax(a, b, quand)

    if c:
        return ("<p style='margin:8px 0 0;font-size:12px;text-align:center;color:var(--doux)'>"
                f"Cotes Winamax : 1 <b>{c[0]:.2f}</b> | 2 <b>{c[1]:.2f}</b></p>")

    return _tennis_secours(tour, a, b, quand)


def inserer(page, marque, bloc):
    """Place les cotes juste sous les deux joueurs/équipes et le score."""
    debut = page.rfind("<article")
    reperes = [page.find(r, debut) for r in
               ("<div class=alerte>", "<details class=repli><summary>Face")]
    reperes = [i for i in reperes if i >= 0]
    i = min(reperes) if debut >= 0 and reperes else page.rfind(marque)
    return page if i < 0 else page[:i] + bloc + page[i:]



# ============================================================
# AJOUT 2 : COTES LISIBLES + BILAN AVANT LE FACE-A-FACE
# (à coller tout à la fin de cotes.py, après le premier ajout)
# ============================================================

_inserer_precedent = inserer


def habiller(bloc):
    """Transforme la ligne de cotes en grandes cases."""
    valeurs = re.findall(r"(1|Nul|2) <b>([\d.,]+)</b>(?: \(([^)]*)\))?", bloc)
    titre = re.search(r">([^<>]*[Cc]otes [^<>:]*?) :", bloc)

    if not valeurs or not titre:
        return bloc

    source = titre.group(1)
    couleur = "#d0021b" if "Winamax" in source else "#5b4df5"

    cases = "".join(
        "<div style='flex:1;text-align:center;border-radius:10px;padding:6px 2px;"
        f"border:2px solid {couleur}'>"
        f"<div style='font-size:12px;color:var(--doux)'>{nom}</div>"
        "<div style='font:700 24px \"Barlow Condensed\",sans-serif;color:var(--texte)'>"
        f"{cote.replace('.', ',')}</div>"
        + (f"<div style='font-size:10px;color:var(--doux)'>{livre}</div>" if livre else "")
        + "</div>"
        for nom, cote, livre in valeurs
    )

    return (
        "<div style='margin:10px 0 4px'>"
        f"<div style='display:inline-block;background:{couleur};color:#fff;border-radius:6px;"
        f"padding:2px 8px;font-size:12px;font-weight:600;margin-bottom:5px'>{source}</div>"
        f"<div style='display:flex;gap:6px'>{cases}</div></div>"
    )


def bilan_avant_duels(page):
    """Dans la dernière carte, remonte le bilan domicile/extérieur."""
    debut = page.rfind("<article")
    duels = page.find("<details class=repli><summary>Face", debut)
    bilan = page.find("<details class=repli><summary>Bilan", debut)

    if debut < 0 or duels < 0 or bilan < duels:
        return page

    fin = page.find("</details>", bilan) + len("</details>")
    return page[:duels] + page[bilan:fin] + page[duels:bilan] + page[fin:]


def inserer(page, marque, bloc):
    page = _inserer_precedent(page, marque, habiller(bloc))
    return bilan_avant_duels(page)
 


# ============================================================
# AJOUT 5 : PETITES CASES, LE PRONOSTIC SEUL EN VERT
# (à coller tout à la fin de cotes.py)
# ============================================================

_inserer_avant_5 = inserer
PRONOSTIC = None


def habiller(bloc):
    """Petites cases 1 / N / 2, celle du pronostic en vert."""
    valeurs = re.findall(r"(1|Nul|2) <b>([\d.,]+)</b>", bloc)
    titre = re.search(r">([^<>]*[Cc]otes [^<>:]*?) :", bloc)

    if not valeurs or not titre:
        return bloc

    source = titre.group(1).replace("Meilleures cotes ", "").replace("Cotes ", "")
    cases = ""

    for nom, cote in valeurs:
        style = ("background:#0f8a55;color:#fff" if nom == PRONOSTIC
                 else "background:#8882;color:var(--texte)")
        cases += (
            f"<div style='{style};border-radius:8px;min-width:52px;padding:2px 6px;text-align:center'>"
            f"<div style='font-size:11px;opacity:.8'>{'N' if nom == 'Nul' else nom}</div>"
            f"<div style='font-size:15px;font-weight:600'>{cote.replace('.', ',')}</div></div>"
        )

    return (
        "<div style='margin:8px 0 2px'>"
        f"<div style='display:flex;justify-content:center;gap:6px'>{cases}</div>"
        f"<div style='text-align:center;font-size:10px;color:var(--doux)'>{source}</div></div>"
    )


def inserer(page, marque, bloc):
    global PRONOSTIC
    carte = page[page.rfind("<article"):]
    joueurs = re.findall(r"<div class='eq( favori)?'>", carte)

    if " favori" in joueurs:
        PRONOSTIC = "1" if joueurs.index(" favori") == 0 else "2"
    else:
        PRONOSTIC = "Nul"  # match indécis

    return _inserer_avant_5(page, marque, bloc)


# ============================================================
# AJOUT 6 : POURCENTAGES JUSTE APRES LES COTES, MENUS ENSUITE
# (à coller tout à la fin de cotes.py)
# ============================================================

_inserer_avant_6 = inserer


def remonter_pourcentages(page):
    """Dans la dernière carte, place la barre 1/N/2 et les buts avant les menus."""
    debut = page.rfind("<article")
    barre = page.find("<div class=barre>", debut)
    pied = page.find("<div class=pied>", barre)
    menus = page.find("<details", debut)

    if debut < 0 or barre < 0 or pied < 0 or menus < 0 or barre < menus:
        return page

    fin = page.find("</div>", pied) + len("</div>")
    resume = page[barre:fin]
    page = page[:barre] + page[fin:]

    # l'éventuelle alerte reste avec le résumé, au-dessus des menus
    alerte = page.find("<div class=alerte>", debut)
    if alerte >= 0:
        fin_alerte = page.find("</div>", alerte) + len("</div>")
        resume += page[alerte:fin_alerte]
        page = page[:alerte] + page[fin_alerte:]

    menus = page.find("<details", debut)
    return page[:menus] + resume + page[menus:]


def inserer(page, marque, bloc):
    return remonter_pourcentages(_inserer_avant_6(page, marque, bloc))
