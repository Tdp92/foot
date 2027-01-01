"""Onglets tennis : résultats TennisMyLife (usage personnel), matchs à venir Live Tennis API."""
import os, csv, io, json, html, time, unicodedata, urllib.request, urllib.parse
from datetime import datetime

# Ces listes sont remplies à chaque appel de sections(), puis lues par appli_foot.py.
FAVORIS = []
SURPRISES = []

def lire_url(url, entetes=None):
    entetes = entetes or {}
    req = urllib.request.Request(url, headers={"User-Agent": "appli-sport/1.0", **entetes})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")

PHOTOS = {}

def photo(nom):
    """Portrait du joueur : Wikipédia (plusieurs langues), puis TheSportsDB."""
    if nom in PHOTOS:
        return PHOTOS[nom]
    PHOTOS[nom] = ""
    entetes = {"User-Agent": "appli-sport/1.0 (https://github.com/Tdp92/foot)"}
    titre = urllib.parse.quote(nom.replace(" ", "_"))
    for langue in ("en", "fr", "es", "de", "it"):
        for page in (titre, titre + "_(tennis)"):
            try:
                d = json.loads(lire_url(f"https://{langue}.wikipedia.org/api/rest_v1/page/summary/{page}", entetes))
            except Exception:
                continue
            texte = (d.get("description", "") + d.get("extract", "")).lower()
            if "tenni" in texte and d.get("thumbnail"):
                PHOTOS[nom] = d["thumbnail"]["source"]
                return PHOTOS[nom]
    try:
        time.sleep(2)  # offre gratuite : environ 30 requêtes par minute
        d = json.loads(lire_url("https://www.thesportsdb.com/api/v1/json/123/searchplayers.php?p=" + titre, entetes))
        for x in d.get("player") or []:
            if x.get("strSport") == "Tennis" and (x.get("strCutout") or x.get("strThumb")):
                PHOTOS[nom] = x.get("strCutout") or x["strThumb"]
                break
    except Exception as ex:
        print("Photo introuvable :", nom, ex)
    return PHOTOS[nom]

def cle(nom):
    s = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower().replace("-", " ").split()
    return (s[-1], s[0][0]) if s else ("", "")

def historique(tour):
    an = datetime.now().year
    fichiers = [f"{y}{s}.csv" for y in range(an-5, an+1) for s in (("", "_challenger") if tour=="atp" else ("_wta",))]
    fichiers += ["ongoing_tourneys.csv", "challenger_ongoing_tourneys.csv"] if tour=="atp" else ["wta_ongoing_tourneys.csv"]
    lignes = {}
    for f in fichiers:
        try:
            texte = lire_url("https://stats.tennismylife.org/data/" + f)
        except Exception as e:
            print("Fichier absent :", f, e)
            continue
        for l in csv.DictReader(io.StringIO(texte)):
            lignes[(l.get("tourney_id"), l.get("match_num"), l.get("winner_name"))] = l
    tours = ["R128","R64","R32","R16","RR","QF","SF","BR","F"]
    joueurs = {}
    for l in sorted(lignes.values(), key=lambda l: (l.get("tourney_date") or "", tours.index(l["round"]) if l.get("round") in tours else 0)):
        if "W/O" in (l.get("score") or ""):
            continue
        for moi, lui, gagne in (("winner","loser",True), ("loser","winner",False)):
            rang = lambda x: int(float(l[x+"_rank"])) if l.get(x+"_rank") else None
            joueurs.setdefault(cle(l.get(moi+"_name") or ""), []).append(
                {"v": gagne, "surf": (l.get("surface") or "").lower(), "rang": rang(moi), "adv": rang(lui), "nom": l.get(lui+"_name"),
                     "date": l.get("tourney_date") or "", "tournoi": l.get("tourney_name") or "", "score": l.get("score") or ""})
    return joueurs

def profil(matchs, surface):
    dix = matchs[-10:]
    sur = [m for m in matchs if m["surf"] == surface][-15:]
    rang = next((m["rang"] for m in reversed(matchs) if m["rang"]), None)
    forme = 100*sum(m["v"] for m in dix)/len(dix)
    terrain = 100*sum(m["v"] for m in sur)/len(sur) if len(sur) >= 3 else None
    qualite = sum(100/(1+m["adv"]/50) for m in dix if m["v"] and m["adv"])/len(dix)
    exploits = [m for m in dix if m["v"] and m["adv"] and rang and m["adv"] < rang]
    meilleur = min((m for m in dix if m["v"] and m["adv"]), key=lambda m: m["adv"], default=None)
    parts = [(forme,.4), (qualite,.25)] + ([(terrain,.35)] if terrain is not None else [])
    return {"rang": rang, "forme": forme, "terrain": terrain, "qualite": qualite, "exploits": len(exploits),
            "meilleur": meilleur, "serie": [m["v"] for m in dix], "indice": sum(v*p for v,p in parts)/sum(p for _,p in parts)}

SURFACES = {"clay":("🟠","Terre battue","#c2561f"), "grass":("🟢","Gazon","#2f7d3a"), "hard":("🔵","Dur","#1f62b5")}

STYLE = """<style>
.court{color:#fff;border-radius:12px;padding:8px 12px;font-weight:600;display:flex;justify-content:space-between;gap:8px;margin-bottom:8px}
.face .rond b{position:relative;overflow:hidden;width:50px;height:50px;border-radius:50%;background:#fff;color:#2a1b8f;display:grid;place-items:center;font:700 19px "Barlow Condensed",sans-serif}
.vs{align-self:center;font:700 22px "Barlow Condensed",sans-serif;color:var(--doux)}
.face .rond img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top;background:#fff}
.face .rond{width:84px;height:84px}.face .rond b{width:72px!important;height:72px!important}
</style>"""

def face_a_face(matchs, na, nb):
    """Duels entre les deux joueurs, vus du côté du premier (les plus récents d'abord)."""
    duels = [m for m in matchs if cle(m["nom"] or "") == cle(nb)][::-1]
    if not duels:
        return "<details class=repli><summary>Face-à-face : aucun duel trouvé</summary></details>"
    e = html.escape
    v = sum(m["v"] for m in duels)
    lignes = "".join(f"<p class=duel-ligne><small>{m['date'][6:8]}/{m['date'][4:6]}/{m['date'][:4]} · {e(m['tournoi'])} · {e(m['surf'])}</small><br>"
                     f"Victoire <b>{e(na if m['v'] else nb)}</b> {e(m['score'])}</p>" for m in duels)
    return (f"<details class=repli><summary>Face-à-face : {e(na)} {v} – {len(duels)-v} {e(nb)}</summary>{lignes}</details>")

def carte(m, a, b, na, nb, surface, duels_directs):
    e = html.escape
    # mêmes seuils que la vue globale
    verdict, classe, chiffre, legende, favori, alerte = "Match ouvert", "haut", "–", "pas d'avantage net", "", ""
    if a["rang"] and b["rang"] and a["rang"] != b["rang"]:
        (out, nom_out), (fav, nom_fav) = ((a,na),(b,nb)) if a["rang"] > b["rang"] else ((b,nb),(a,na))
        ecart = out["indice"] - fav["indice"]
        if ecart >= 3:
            verdict, classe, favori = f"🔥 Surprise : {e(nom_out)}", "moyen", nom_out
            chiffre, legende = f"{min(95, int(55+ecart*1.5))}/100", "score surprise"
        elif ecart <= -8:
            conf = min(95, int(60 - ecart*.8 + min(abs(a['rang']-b['rang']),100)/10))
            verdict, classe, favori = f"★ {e(nom_fav)} favori", "fort", nom_fav
            chiffre, legende = f"{conf}%", "confiance"
        if -7 < ecart <= 3:
            alerte = f"<div class=alerte>⚡ Surprise possible de {e(nom_out)}</div>"

    def joueur(nom, p):
        initiales = "".join(x[0] for x in nom.split()[:2]).upper()
        f = "".join(f"<i class={'V' if v else 'D'}>{'V' if v else 'D'}</i>" for v in p["serie"][-5:])
        url = photo(nom)
        img = f"<img src='{e(url)}' alt='' onerror='this.remove()'>" if url else ""
        return (f"<div class='eq{' favori' if nom==favori else ''}'><div class=rond style='--v:{p['indice']:.0f};--c:#6d28d9'><b>{e(initiales)}{img}</b></div>"
                f"<b>{e(nom)}</b><small>n° {p['rang'] or '?'} · indice {p['indice']:.0f}</small><div class=f>{f}</div></div>")

    def exploits(nom, p):
        mm = p["meilleur"]
        detail = f"Meilleure victoire : {e(mm['nom'])} (n° {mm['adv']})." if mm else "Aucune victoire récente."
        serie = "".join(f"<i class={'V' if v else 'D'}>{'V' if v else 'D'}</i>" for v in p["serie"])
        return f"<p><b>{e(nom)}</b><br>{detail} {p['exploits']} victoire(s) contre mieux classé.</p><div class=f>{serie}</div>"

    duels = ""
    for titre, k in (("Forme %","forme"), ("Surface %","terrain"), ("Niveau battu","qualite")):
        x, y = a[k], b[k]
        if x is None or y is None:
            continue
        h = max(x,y) or 1
        duels += (f"<div class=duel><b>{x:.0f}</b><u><s style='width:{x/h:.0%}'></s></u><span>{titre}</span>"
                  f"<u class=r><s style='width:{y/h:.0%}'></s></u><b>{y:.0f}</b></div>")
    icone, nom_surface, couleur = SURFACES.get(surface, ("🎾", surface or "Surface inconnue", "#5b4df5"))
    quand = (m.get("scheduled_time") or "")[:10]
    return (f"<article><div class={classe}><div class=court style='background:{couleur}'><span>{icone} {e(m.get('tournament') or '')}</span>"
            f"<span>{quand[8:]}/{quand[5:7]} · {e(nom_surface)}</span></div>"
            f"<div class=verdict><b>{verdict}</b><span><strong>{chiffre}</strong>{legende}</span></div>"
            f"<div class=face>{joueur(na,a)}<span class=vs>VS</span>{joueur(nb,b)}</div></div>{alerte}"
            f"{duels_directs}"
            f"<details class=repli><summary>Comparatif</summary>{duels}</details>"
            f"<details class=repli><summary>10 derniers matchs et exploits</summary>{exploits(na,a)}{exploits(nb,b)}</details></article>")

def sections():
    """Renvoie les onglets ATP/WTA et alimente les classements de la vue globale."""
    global FAVORIS, SURPRISES
    FAVORIS, SURPRISES = [], []
    res, k = [], os.environ.get("TENNIS_KEY")
    for tour in ("atp", "wta"):
        contenu = ""
        try:
            if not k:
                raise RuntimeError("Ajoute le secret TENNIS_KEY sur GitHub.")
            url = f"https://api.livetennisapi.com/api/public/v1/matches?status=upcoming&tour={tour}&draw=singles&limit=100"
            avenir = json.loads(lire_url(url, {"X-API-Key": k}))["data"]
            h = historique(tour)
            for m in sorted(avenir, key=lambda m: m.get("scheduled_time") or ""):
                na, nb = (m["players"][p]["name"] for p in ("p1","p2"))
                surface = (m.get("surface") or "").lower()
                if len(h.get(cle(na), [])) < 4 or len(h.get(cle(nb), [])) < 4:
                    continue
                pa, pb = profil(h[cle(na)], surface), profil(h[cle(nb)], surface)
                contenu += carte(m, pa, pb, na, nb, surface, face_a_face(h[cle(na)], na, nb))
                date = (m.get("scheduled_time") or "")[:10]
                tournoi = m.get("tournament") or tour.upper()
                label = f"{na} – {nb} ({tournoi})"
                # Favori selon le classement, pondéré par l'indice de forme.
                if pa["rang"] and pb["rang"] and pa["rang"] != pb["rang"]:
                    fav, outsider = (pa, pb) if pa["rang"] < pb["rang"] else (pb, pa)
                    nom_fav = na if fav is pa else nb
                    nom_out = nb if fav is pa else na
                    diff_rang = abs(pa["rang"] - pb["rang"])
                    ecart_indice = fav["indice"] - outsider["indice"]
                    if ecart_indice >= 8:
                        confiance = min(95, int(60 + ecart_indice * 0.8 + min(diff_rang,100)/10))
                        FAVORIS.append({"match": label, "score": f"{confiance}%", "raison": f"{nom_fav} est mieux classé et possède un indice supérieur de {ecart_indice:.0f} points."})
                    # Outsider : classement inférieur mais dynamique statistique meilleure.
                    ecart_surprise = outsider["indice"] - fav["indice"]
                    if ecart_surprise >= 3:
                        score = min(95, int(55 + ecart_surprise * 1.5))
                        SURPRISES.append({"match": label, "score": f"{score}/100", "raison": f"{nom_out} est moins bien classé mais son indice récent est supérieur de {ecart_surprise:.0f} points."})
        except Exception as e:
            print("Tennis", tour, repr(e))
            contenu = f"<p class=vide>Tennis indisponible : {html.escape(str(e))}</p>"
        contenu = contenu or "<p class=vide>Aucun match à analyser pour le moment.</p>"
        entete = f"<h2 class=ligue>🎾 Tennis {tour.upper()}</h2>"
        res.append(("🎾 Tennis " + tour.upper(), STYLE + entete + contenu))
    return res
