"""Analyse des 5 grands championnats + synthèse globale football/tennis."""
import tennis, cotes
import re
import io
import csv
import os, json, math, time, html, pathlib, webbrowser, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

DIR = pathlib.Path(__file__).resolve().parent
# Ordre volontaire des championnats dans les onglets et dans l'analyse :
# Premier League, Ligue 1, Liga, Bundesliga, Serie A.
LIGUES = {("premierleague","eng"):"Premier League", ("ligue1","fr"):"Ligue 1",
          ("laliga","sp"):"Liga", ("bundesliga","ger"):"Bundesliga", ("seriea","ita"):"Serie A"}

def lire(nom, defaut=""):
    f = DIR / nom
    return f.read_text(encoding="utf-8-sig") if f.exists() else defaut

def cle():
    c = os.environ.get("PITCHAPI_KEY") or lire("cle.txt").strip()
    if not c:
        c = input("Colle ta clé PitchAPI (gratuite sur pitchapi.dev/get-api-key) : ").strip()
        (DIR/"cle.txt").write_text(c)
    return c

def api(chemin):
    req = urllib.request.Request("https://api.pitchapi.dev/v1"+chemin,
          headers={"X-API-KEY": cle(), "User-Agent": "appli-foot/1.0"})
    time.sleep(0.15)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["data"]

def liste(d, k):
    return d if isinstance(d, list) else d.get(k, [])

def norm(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())

LOGOS = {}  # nom du club ou du championnat -> adresse du logo fournie par PitchAPI

def logo(nom, taille=22):
    initiales = html.escape("".join(mot[0] for mot in nom.split()[:2]).upper())
    url = LOGOS.get(nom)
    img = (f"<img src='{html.escape(url)}' alt='' loading=lazy onload=\"this.parentNode.classList.add('ok')\" onerror='this.remove()'>") if url else ""
    return f"<span class=logo style='--t:{taille}px'>{initiales}{img}</span>"

def trouver_ligues():
    res = {}
    for l in liste(api("/leagues"), "leagues"):
        pays = l.get("country") or l.get("country_code") or ""
        if isinstance(pays, dict): pays = pays.get("name") or pays.get("code") or ""
        for (n, p), nom in LIGUES.items():
            p2 = {"sp":("sp","es"), "ger":("ger","de","deu")}.get(p, (p,))
            if norm(l.get("name")) == n and norm(pays).startswith(p2):
                res[nom] = l["id"]
                LOGOS[nom] = l.get("image_url")
    if len(res) < 5: print("Attention, championnats trouvés :", list(res))
    return res

def stats(mid, cache):
    if mid in cache: return cache[mid]
    out = {}
    noms = {"poss":("ballpossession","ballpossesion"), "tirs":("totalshots",),
            "cadres":("shotsontarget",), "occ":("bigchances","bigchance")}
    def parcourir(x):
        if isinstance(x, list):
            for y in x: parcourir(y)
        elif isinstance(x, dict):
            if "home" in x and "away" in x:
                for k, v in noms.items():
                    if k not in out and (norm(x.get("title")) in v or norm(x.get("key")) in v):
                        try: out[k] = [float(str(x[s]).split()[0].strip("%")) for s in ("home","away")]
                        except (ValueError, IndexError): pass
            for k, y in x.items():
                if k != "stats_halves": parcourir(y)
    try: parcourir(api(f"/matches/{mid}/stats"))
    except urllib.error.HTTPError as e:
        if e.code != 404: raise
    if out: cache[mid] = out
    return out

def ajouter_xg(mid, ids, s, cache):
    """Buts attendus (xG) : somme des tirs de chaque équipe, gardée en cache."""
    if "xg" in s or not all(ids): return s
    try: d = api(f"/matches/{mid}/shots")
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        print("xG indisponible :", mid, e)
        return s
    tirs = {t.get("id", id(t)): t for p in d.get("periods", []) for t in p.get("shots", [])}
    xg = [sum(t.get("expected_goals") or 0 for t in tirs.values() if t.get("team_id")==x) for x in ids]
    if sum(xg) > 0:
        s["xg"] = [round(v,2) for v in xg]
        cache[mid] = s
    return s

SAISONS_PASSEES = ("2021/2022","2022/2023","2023/2024","2024/2025","2025/2026")

def anciens_duels(lid, cache):
    """Résultats des saisons passées : [date, domicile, extérieur, buts dom., buts ext.]."""
    res = []
    for saison in SAISONS_PASSEES:
        k = f"h:{lid}:{saison}"
        if k not in cache:
            try: ms = liste(api(f"/leagues/{lid}/matches?season={saison}&status=all"), "matches")
            except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
                print("Face-à-face indisponible :", saison, e); continue
            cache[k] = [[(m.get("time_utc") or m.get("date") or "")[:10], m["home_team"]["name"], m["away_team"]["name"],
                         m["score_home"], m["score_away"]] for m in ms
                        if m.get("status")=="finished" and m.get("score_home") is not None and m.get("score_away") is not None]
        res += cache[k]
    return res

def joueurs_match(mid, cache):
    """[id, nom, équipe, buts, passes décisives, photo] pour chaque joueur du match."""
    k = f"j:{mid}"
    if k in cache: return cache[k]
    try: d = liste(api(f"/matches/{mid}/players"), "players")
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        print("Joueurs indisponibles :", mid, e); return []
    res = []
    for j in d:
        p = j.get("player") or j
        val = {}
        for groupe in j.get("stats") or []:
            for x in (groupe.get("stats") or {}).values():
                if x.get("key") in ("goals","assists"):
                    val[x["key"]] = (x.get("stat") or {}).get("value") or 0
        res.append([p.get("id") or p.get("player_id"), p.get("name"), j.get("team_id"),
                    val.get("goals",0), val.get("assists",0), p.get("image_url")])
    if res: cache[k] = res
    return res

def joueurs_club(club, equipes, cache):
    """Buts et passes décisives de chaque joueur sur les 5 derniers matchs du club."""
    tid, mids = equipes.get(club, (None, []))
    cumul = {}
    for n, mid in enumerate(mids[-5:]):
        for pid, qui, t, g, a, img in joueurs_match(mid, cache):
            if t != tid or not qui: continue
            x = cumul.setdefault(pid, {"nom":qui, "club":club, "img":img, "g":0, "a":0, "detail":["–"]*len(mids[-5:])})
            x["g"] += g; x["a"] += a
            x["detail"][n] = "⚽"*int(g) + "🅰️"*int(a) or "0"
    return [x for x in cumul.values() if x["g"]+x["a"]]

def recap_buteurs(dom, ext, equipes, cache):
    lignes = ""
    for club in (dom, ext):
        top = sorted(joueurs_club(club, equipes, cache), key=lambda x: (x["g"]+x["a"], x["g"]), reverse=True)[:3]
        lignes += f"<h4 class=club>{logo(club,18)} {html.escape(club)}</h4>"
        for x in top:
            if x["img"]: LOGOS[x["nom"]] = x["img"]
            avis = "🎯 buteur à tenter" if x["g"] >= 3 else "🅰️ passeur à tenter" if x["a"] >= 3 else ""
            lignes += (f"<div class=joueur>{logo(x['nom'],30)}<div><b>{html.escape(x['nom'])}</b><small>{avis}</small></div>"
                       f"<em>{x['g']:.0f} ⚽ · {x['a']:.0f} 🅰️</em></div>")
        if not top: lignes += "<p class=tag>Aucune donnée.</p>"
    return ("<details class=repli><summary>Buteurs et passeurs en forme</summary>"
            f"<p class=tag>Sur les 5 derniers matchs. Vérifie la composition avant de parier.</p>{lignes}</details>")

def buteurs_ligue(nom, equipes, cache):
    """Joueurs les plus décisifs sur les 5 derniers matchs de leur club."""
    joueurs = [x for club in equipes for x in joueurs_club(club, equipes, cache)]
    joueurs.sort(key=lambda x: (x["g"]+x["a"], x["g"]), reverse=True)
    lignes = ""
    for i, x in enumerate(joueurs[:15], 1):
        if x["img"]: LOGOS[x["nom"]] = x["img"]
        cases = "".join(f"<i>{c}</i>" for c in x["detail"])
        lignes += (f"<div class=joueur>{logo(x['nom'],40)}<div><b>{i}. {html.escape(x['nom'])}</b>"
                   f"<small>{logo(x['club'],16)} {html.escape(x['club'])}</small><div class=cinq>{cases}</div></div>"
                   f"<em>{x['g']:.0f} but{'s' if x['g']>1 else ''}<small>{x['a']:.0f} passe{'s' if x['a']>1 else ''} D</small></em></div>")
    return (f"<article><details><summary>{logo(nom,24)} {nom}</summary>"
            f"{lignes or '<p class=vide>Données joueurs indisponibles.</p>'}</details></article>")

def bloc_duels(dom, ext, duels):
    if not duels:
        return "<details class=repli><summary>Face-à-face : aucun match trouvé</summary></details>"
    v = sum(x[3]>x[4] if x[1]==dom else x[4]>x[3] for x in duels)
    n = sum(x[3]==x[4] for x in duels)
    lignes = "".join(f"<p class=duel-ligne><small>{x[0][8:10]}/{x[0][5:7]}/{x[0][:4]}</small> {html.escape(x[1])} <b>{x[3]}-{x[4]}</b> {html.escape(x[2])}</p>" for x in duels)
    buts = sum(x[3]+x[4] for x in duels)/len(duels)
    return (f"<details class=repli><summary>Face-à-face : {html.escape(dom)} {v}V {n}N {len(duels)-v-n}D</summary>"
            f"<p class=tag>{len(duels)} derniers duels · {buts:.1f} buts par match</p>{lignes}</details>")

def cotes_passees(div, cache):
    """Résultats de la saison avec cotes Bet365 (football-data.co.uk)."""
    if div not in cache:
        d = datetime.now()
        an = d.year - (d.month < 7)
        url = f"https://www.football-data.co.uk/mmz4281/{an%100:02d}{(an+1)%100:02d}/{div}.csv"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "appli-sport/1.0"})
            with urllib.request.urlopen(req, timeout=30) as rep:
                cache[div] = list(csv.DictReader(io.StringIO(rep.read().decode("utf-8-sig", "replace"))))
        except Exception as ex:
            print("Cotes passées indisponibles :", div, ex)
            cache[div] = []
    return cache[div]

def completer_cotes(suivi):
    """Note une fois pour toutes la cote du choix conseillé."""
    saisons = {}
    for v in suivi.values():
        if v.get("cote"):
            continue
        try:
            if v.get("sport") == "tennis":
                if v.get("ok") is not None: continue
                bloc = cotes.tennis(v["tour"], v["a"], v["b"], v["date"])
                trouve = dict(re.findall(r"(1|2) <b>([\d.,]+)</b>", bloc))
                cle = "1" if v["choix_a"] else "2"
            else:
                equipes, ligue, jour = v["match"].rsplit(" · ", 2)
                dom, ext = equipes.split(" – ", 1)
                j, mois = map(int, jour.split("/"))
                cle = ("1", "Nul", "2")[v["choix"]]
                if v.get("ok") is None:
                    an = datetime.now().year
                    an += 1 if mois < datetime.now().month - 6 else 0
                    bloc = cotes.foot(ligue, dom, ext, f"{an}-{mois:02d}-{j:02d}")
                    trouve = dict(re.findall(r"(1|Nul|2) <b>([\d.,]+)</b>", bloc))
                else:
                    trouve = {}
                    for m in cotes_passees(cotes.LIGUES[ligue], saisons):
                        d = datetime.strptime(m["Date"], "%d/%m/%Y")
                        if d.month == mois and abs(d.day - j) <= 1 and min(cotes.proche(dom, m["HomeTeam"]), cotes.proche(ext, m["AwayTeam"])) >= .75:
                            trouve = {"1": m.get("B365H"), "Nul": m.get("B365D"), "2": m.get("B365A")}
                            break
            if trouve.get(cle):
                v["cote"] = float(trouve[cle].replace(",", "."))
        except Exception as ex:
            print("Cote non notée :", v.get("match"), repr(ex))

def bloc_argent(suivi):
    """Ce que donnerait 1 € sur chaque pronostic enregistré."""
    finis = [v for v in suivi.values() if v.get("ok") is not None]
    joues = [v for v in finis if v.get("cote")]
    if not joues:
        return "<article class=synthese><h3>💶 1 € par pronostic</h3><p>Pas encore de pronostic terminé avec une cote.</p></article>"
    gain = lambda v: v["cote"] - 1 if v["ok"] else -1
    euros = lambda x: f"{x:+.2f} €".replace(".", ",")
    lignes = ""
    for titre, groupe in (("Total", joues), ("⚽ Football", [v for v in joues if v.get("sport") != "tennis"]),
                          ("🎾 Tennis", [v for v in joues if v.get("sport") == "tennis"]),
                          ("Confiance 60 % et plus", [v for v in joues if v["conf"] >= .60])):
        if groupe:
            g = sum(map(gain, groupe))
            lignes += (f"<p class=duel-ligne><b>{titre}</b> : <b style='color:{'#0f9d62' if g >= 0 else '#d0392f'}'>{euros(g)}</b>"
                       f" pour {len(groupe)} € misés ({g/len(groupe):+.0%})</p>")
    courbe, cumul = [0], 0
    for v in joues:
        cumul += gain(v); courbe.append(cumul)
    bas, haut = min(courbe), max(courbe)
    y = lambda x: 5 + 70 * (haut - x) / ((haut - bas) or 1)
    points = " ".join(f"{300*i/(len(courbe)-1):.1f},{y(x):.1f}" for i, x in enumerate(courbe))
    graphe = (f"<svg viewBox='0 0 300 80' width=100%><line x1=0 x2=300 y1={y(0):.1f} y2={y(0):.1f} stroke='#8886' stroke-dasharray=4 />"
              f"<polyline points='{points}' fill=none stroke='#7b6cf6' stroke-width=2 /></svg>")
    return (f"<article class=synthese><h3>💶 1 € par pronostic</h3>{lignes}{graphe}"
            f"<p class=tag>{len(finis)-len(joues)} pronostic(s) sans cote, non comptés. Simulation, cotes Winamax, Bet365 ou autre source selon le match.</p></article>")

def bloc_recap(titre, entrees, forte, moyenne):
    """Réussite et gain à 1 € par niveau de confiance."""
    finis = [v for v in entrees if v.get("ok") is not None]
    hors_nul = [v for v in finis if v.get("choix") != 1]
    groupes = (("Confiance forte", [v for v in hors_nul if v["conf"] >= forte]),
               ("Moyenne", [v for v in hors_nul if moyenne <= v["conf"] < forte]),
               ("Faible", [v for v in hors_nul if v["conf"] < moyenne]),
               ("Matchs nuls", [v for v in finis if v.get("choix") == 1]),
               ("TOTAL", finis))
    lignes = ""
    for nom, g in groupes:
        avec = [v for v in g if v.get("cote")]
        gain = sum(v["cote"]-1 if v["ok"] else -1 for v in avec)
        reussite = f"{sum(v['ok'] for v in g)}/{len(g)} · {sum(v['ok'] for v in g)/len(g):.0%}" if g else "–"
        argent = (f"<b style='color:{'#0f9d62' if gain >= 0 else '#d0392f'}'>{gain:+.2f} €</b><br><small>{len(avec)} € misés</small>"
                  if avec else "–").replace(".", ",")
        lignes += f"<tr><td>{nom}</td><td>{reussite}</td><td>{argent}</td></tr>"
    derniers = "".join(f"<p class=duel-ligne>{'✅' if v['ok'] else '❌'} {html.escape(v['match'])}</p>" for v in finis[::-1][:15])
    return (f"<article class=synthese><h3>{titre}</h3><table class=recap><tr><th></th><th>Réussite</th><th>À 1 €</th></tr>{lignes}</table>"
            f"<details class=repli><summary>Derniers pronostics</summary>{derniers}</details>"
            f"<p class=tag>{len(entrees)-len(finis)} en attente</p></article>")

def danger(m, i):
    """Niveau offensif d'un match, en 'équivalent buts'."""
    s, buts = m["s"], m["buts"][i]
    if "xg" in s: return .65*s["xg"][i] + .35*buts
    parts = [(buts, .35)]
    for k, coef, poids in (("occ",.5,.30), ("cadres",.3,.20), ("tirs",.11,.15)):
        if k in s: parts.append((s[k][i]*coef, poids))
    return sum(v*p for v,p in parts) / sum(p for _,p in parts)

def profil(hist):
    der = hist[-10:]
    poids = [1 + j/5 for j in range(len(der))]
    moy = lambda f: sum(f(m,i)*p for (m,i),p in zip(der,poids)) / sum(poids)
    pts = "".join("V" if m["buts"][i]>m["buts"][1-i] else "N" if m["buts"][i]==m["buts"][1-i] else "D" for m,i in hist[-5:])
    cinq = hist[-5:]
    def m5(cle, adverse=False):
        v = [m["s"][cle][1-i if adverse else i] for m,i in cinq if cle in m["s"]]
        return sum(v)/len(v) if v else None
    creer, subir = sum(danger(m,i) for m,i in cinq), sum(danger(m,1-i) for m,i in cinq)
    points = sum({"V":3,"N":1,"D":0}[c] for c in pts) / (3*len(pts))
    return {"indice": round(50*points + 50*creer/max(.01,creer+subir)),
            "bp": sum(m["buts"][i] for m,i in cinq)/len(cinq), "bc": sum(m["buts"][1-i] for m,i in cinq)/len(cinq),
            "occ": m5("occ"), "tirs": m5("tirs"), "cadres": m5("cadres"),
            "serie": [(danger(m,i), danger(m,1-i)) for m,i in hist[-8:]],
            "att":moy(danger), "def":moy(lambda m,i: danger(m,1-i)),
            "poss":moy(lambda m,i: m["s"].get("poss",[50,50])[i]), "forme":pts}

def forces(joues, h, a, demi=100, mesure=None):
    """Buts attendus selon la force des adversaires, la récence et le lieu."""
    poids = [.5**((len(joues)-1-k)/demi) for k in range(len(joues))]  # les matchs récents pèsent plus
    obs = [((mesure or danger)(m,0), (mesure or danger)(m,1)) for m in joues]
    mu = [sum(w*o[i] for w,o in zip(poids,obs))/sum(poids) for i in (0,1)]
    moy = sum(mu)/2
    equipes = {m[c] for m in joues for c in ("home","away")}
    att, deff = dict.fromkeys(equipes,1.0), dict.fromkeys(equipes,1.0)
    def ratio(t, lieux, pour, k):
        haut = bas = k*moy
        for w,o,m in zip(poids,obs,joues):
            for i in lieux:
                if m[("home","away")[i]] != t: continue
                adv = m[("away","home")[i]]
                j = i if pour else 1-i
                haut += w*o[j]
                bas += w*mu[j]*(att[t]*deff[adv] if pour else att[adv]*deff[t])
        return haut/bas
    for _ in range(12):
        att = {t: att[t]*ratio(t,(0,1),True,3) for t in equipes}
        deff = {t: deff[t]*ratio(t,(0,1),False,3) for t in equipes}
    # correction propre au lieu : h à domicile, a à l'extérieur
    return (mu[0]*att[h]*deff[a]*ratio(h,(0,),True,4)*ratio(a,(1,),False,4),
            mu[1]*att[a]*deff[h]*ratio(a,(1,),True,4)*ratio(h,(0,),False,4))

# banc d'essai : poids de la forme (demi-vie en matchs du championnat, environ 10 par journée)
VARIANTES = (("Forme xG très récente (3 journées)", 30), ("Forme xG récente (5 journées)", 50),
             ("Forme xG moyenne (8 journées)", 80), ("Forme xG longue (15 journées)", 150))

def surtout_xg(m, i):
    return .8*m["s"]["xg"][i] + .2*m["buts"][i] if "xg" in m["s"] else danger(m, i)

def tester_variantes(hist, h, a, buts):
    """Chaque dosage pronostique le match avec les seules données d'avant."""
    joues = sorted((m for l in hist.values() for m,i in l if i==0), key=lambda m: m["date"])
    reel = (buts[0] < buts[1]) - (buts[0] > buts[1])
    res = []
    for _, demi in VARIANTES:
        xa, xb = forces(joues, h, a, demi, surtout_xg)
        pois = lambda l,k: math.exp(-l)*l**k/math.factorial(k)
        un = sum(pois(xa,i)*pois(xb,j) for i in range(10) for j in range(i))
        deux = sum(pois(xa,i)*pois(xb,j) for j in range(10) for i in range(j))
        nul = sum(pois(xa,i)*pois(xb,i) for i in range(10))
        choix = max((un,-1), (nul,0), (deux,1))[1]
        res.append(choix == reel)
    # autres méthodes, pour comparaison
    res.append(reel == -1)  # toujours l'équipe à domicile
    rangs = classer(hist)
    res.append(reel == (-1 if rangs[h] < rangs[a] else 1))  # la mieux classée
    xa, xb = forces(joues, h, a, 100, lambda m,i: m["buts"][i])  # buts seuls, sans xG
    res.append(reel == (-1 if xa >= xb else 1))
    xa, xb = forces(joues, h, a, 80, surtout_xg)
    res.append(reel == (-1 if xa >= xb else 1))  # xG sans jamais annoncer de nul
    return res

def bloc_diagnostic(diag):
    """diag : (championnat, pronostic, résultat réel) avec 0 = domicile, 1 = nul, 2 = extérieur."""
    if not diag: return ""
    def ligne(nom, g):
        return f"<p class=duel-ligne><b>{nom}</b> : {sum(p==v for _,p,v in g)/len(g):.0%} réussis ({len(g)} matchs)</p>" if g else ""
    n = len(diag)
    rates = [x for x in diag if x[1] != x[2]]
    corps = "".join(ligne(t, [x for x in diag if x[1]==k]) for k,t in enumerate(("Quand j'annonce le domicile", "Quand j'annonce le nul", "Quand j'annonce l'extérieur")))
    corps += "".join(ligne(l, [x for x in diag if x[0]==l]) for l in dict.fromkeys(x[0] for x in diag))
    if rates:
        corps += f"<p class=duel-ligne><b>Erreurs dues à un nul non vu</b> : {sum(v==1 for _,_,v in rates)/len(rates):.0%} des ratés</p>"
    return (f"<article class=synthese><h3>🔍 Pourquoi je me trompe</h3>{corps}"
            f"<p class=tag>Nuls réels : {sum(v==1 for _,_,v in diag)/n:.0%} des matchs.</p></article>")

def bloc_banc(essais):
    """essais : une liste par championnat, dans l'ordre des matchs."""
    moities = ([], [])
    for l in essais:
        moities[0].extend(l[:len(l)//2]); moities[1].extend(l[len(l)//2:])
    if not moities[0]: return ""
    taux = lambda m,k: sum(x[k] for x in m)/max(1,len(m))
    noms = (["Modèle actuel"] + [n for n,_ in VARIANTES]
            + ["Toujours le domicile", "La mieux classée", "Buts seuls (sans xG)", "xG sans aucun nul"])
    lignes = "".join(f"<p class=duel-ligne><b>{n}</b><br>1re moitié {taux(moities[0],k):.1%} · 2e moitié {taux(moities[1],k):.1%}</p>"
                     for k,n in enumerate(noms))
    return (f"<article class=synthese><h3>🧪 Comparaison des méthodes</h3>{lignes}"
            f"<p class=tag>{len(moities[0])+len(moities[1])} matchs. Les pronostics affichés utilisent toujours le modèle actuel.</p></article>")

def bilan(matchs):
    n = max(1, len(matchs))
    res = ["V" if m["buts"][i]>m["buts"][1-i] else "N" if m["buts"][i]==m["buts"][1-i] else "D" for m,i in matchs]
    return {"n":len(matchs), "V":res.count("V"), "N":res.count("N"), "D":res.count("D"),
            "bp":sum(m["buts"][i] for m,i in matchs)/n, "bc":sum(m["buts"][1-i] for m,i in matchs)/n,
            "ppm":(3*res.count("V")+res.count("N"))/n, "serie":res[-5:]}

def contexte(hist, rangs, h, a, quand, anciens=()):
    """Infos en plus de la forme : saison, domicile/extérieur, repos, face-à-face."""
    ha, hb = hist[h], hist[a]
    def repos(x):
        try: return (datetime.fromisoformat(quand[:10]) - datetime.fromisoformat(x[-1][0]["date"][:10])).days
        except ValueError: return 7
    saison = [[m["date"][:10], m["home"], m["away"], *m["buts"]] for m,i in ha]
    duels = sorted((x for x in [*anciens, *saison] if {x[1],x[2]} == {h,a} and x[0] < quand[:10]), reverse=True)[:6]
    ecarts = [x[3]-x[4] if x[1]==h else x[4]-x[3] for x in duels]
    joues = sorted((m for l in hist.values() for m,i in l if i==0), key=lambda m: m["date"])
    return {"modele": forces(joues, h, a),
            "bilan": (bilan([x for x in ha if x[1]==0]), bilan([x for x in hb if x[1]==1])),
            "repos": (repos(ha), repos(hb)), "rang": (rangs.get(h), rangs.get(a)),
            "duels": duels, "duel": sum(ecarts)/(len(ecarts)+2)}

def classer(hist):
    def cle(n):
        d = [m["buts"][i]-m["buts"][1-i] for m,i in hist[n]]
        return (sum(3 if x>0 else 1 if x==0 else 0 for x in d), sum(d))
    return {n:r for r,n in enumerate(sorted(hist, key=cle, reverse=True), 1)}

def score_probable(xa, xb):
    """Score cohérent avec le total de buts attendu, pas seulement la case la plus fréquente."""
    total, ecart = int(xa+xb+.5), xa-xb
    if abs(ecart) < .25:
        k = int(total/2+.5)
        return k, k
    fort = int((total+abs(ecart))/2+.5)
    faible = max(0, total-fort)
    fort = max(fort, faible+1)
    return (fort, faible) if ecart > 0 else (faible, fort)

def estimer(a, b, c, adj_a=0, adj_b=0):
    base = ((a["att"]+b["def"])/2*1.10*(1+(a["poss"]-50)*.003),
            (b["att"]+a["def"])/2*.90*(1+(b["poss"]-50)*.003))
    x = []
    for i,adj in enumerate((adj_a, adj_b)):
        v = .80*c["modele"][i] + .20*base[i]
        v *= (1+adj/100) * (.95 if c["repos"][i] < 4 else 1)
        v *= 1 + max(-.06, min(.06, c["duel"]*.03*(1 if i==0 else -1)))
        x.append(max(.2, v))
    xa, xb = x
    pois = lambda l,k: math.exp(-l)*l**k/math.factorial(k)
    g = {(i,j): pois(xa,i)*pois(xb,j) for i in range(10) for j in range(10)}
    rho = -.08  # les 0-0 et 1-1 sont plus fréquents que ne le dit le calcul simple
    for case, coef in (((0,0), 1-xa*xb*rho), ((0,1), 1+xa*rho), ((1,0), 1+xb*rho), ((1,1), 1-rho)):
        g[case] *= coef
    t = sum(g.values())
    proba = lambda f: sum(v for (i,j),v in g.items() if f(i,j))/t
    p = [proba(lambda i,j:i>j), proba(lambda i,j:i==j), proba(lambda i,j:i<j)]
    buts = {"xa":xa, "xb":xb, "plus":proba(lambda i,j:i+j>2), "deux":proba(lambda i,j:i>0 and j>0)}
    return p, score_probable(xa, xb), buts

def ajustements():
    res = {}
    for ligne in lire("forme.csv").splitlines():
        try:
            nom, v = ligne.split(";")
            res[norm(nom)] = max(-15, min(15, float(v.replace(",", "."))))
        except ValueError: pass
    return res

ENTETE = """<!doctype html><html lang=fr><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><meta name=theme-color content="#0f5c3a">
<meta http-equiv=refresh content=1800><title>Analyse sport</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Condensed:wght@600;700&display=swap" rel=stylesheet>
<style>
:root{color-scheme:light dark;--fond:#eef3ef;--carte:#fff;--texte:#10231a;--doux:#5d7066;--a:#0f8a50;--n:#b9c4be;--b:#2558c7}
@media(prefers-color-scheme:dark){:root{--fond:#0c1812;--carte:#15251c;--texte:#eef6f1;--doux:#93a99d;--a:#35c67f;--n:#4a5b52;--b:#6b97ff}}
*{box-sizing:border-box}body{margin:0;background:var(--fond);color:var(--texte);font:15px Barlow,system-ui,sans-serif}
header{background:repeating-linear-gradient(90deg,#0f5c3a 0 48px,#126a43 48px 96px);color:#fff;padding:22px 16px 16px}
h1{margin:0;font:700 38px "Barlow Condensed",sans-serif}header p{margin:4px 0 0;opacity:.85;font-size:13px}
nav{position:sticky;top:0;display:flex;gap:6px;overflow-x:auto;padding:10px 12px;background:var(--fond)}
button{flex:none;border:0;border-radius:6px;padding:9px 13px;background:var(--carte);color:var(--texte);font:600 17px "Barlow Condensed",sans-serif}
button.on{background:var(--texte);color:var(--fond)}main{max-width:600px;margin:auto;padding:0 12px 30px}
article{background:var(--carte);border-radius:12px;padding:14px;margin-bottom:10px}
time,.pied{color:var(--doux);font-size:13px}
.eq{display:flex;justify-content:space-between;align-items:center;margin-top:8px}
.eq b{font:700 23px "Barlow Condensed",sans-serif}.eq strong{font:700 30px "Barlow Condensed",sans-serif;min-width:24px;text-align:right}
.f{display:flex;gap:3px;margin-top:2px}.f i{width:24px;height:24px;border-radius:5px;font:700 13px/24px Barlow,sans-serif;text-align:center;color:#fff;font-style:normal}
.V{background:#14804a}.N{background:#7b877f}.D{background:#c0392f}
.barre{display:flex;gap:2px;height:8px;margin:12px 0 5px}.barre span{border-radius:2px}
.pc{display:flex;justify-content:space-between;font-weight:600}.pied{margin-top:6px}.vide{text-align:center;color:var(--doux);padding:30px}
.face{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center;text-align:center}
.face .eq{display:flex;flex-direction:column;align-items:center;gap:3px}.face>strong{font:700 34px "Barlow Condensed",sans-serif}
.rond{width:64px;height:64px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--c) calc(var(--v)*1%),#8884 0)}
.rond span{width:50px;height:50px;border-radius:50%;background:var(--carte);display:grid;place-items:center;font:700 24px "Barlow Condensed",sans-serif}
summary{padding:10px 0 4px;font-weight:600;cursor:pointer}
.duel{display:grid;grid-template-columns:30px 1fr 112px 1fr 30px;gap:5px;align-items:center;font-size:13px;margin:7px 0;text-align:center}
.duel u{display:flex;height:8px;background:#8883;border-radius:4px;text-decoration:none;overflow:hidden}
.duel u s{background:var(--a)}.duel u.r{justify-content:flex-end}.duel u.r s{background:var(--b)}
.rang{display:grid;grid-template-columns:1fr auto;gap:3px;margin:12px 0}.rang u{grid-column:1/-1}
.rang em{font-weight:600;font-style:normal}.rang small{color:var(--doux)}
.historique-equipe{grid-column:1/-1;margin-top:3px}
.historique-equipe summary{font-size:13px;color:var(--a);padding:5px 0}
.liste-derniers{display:grid;gap:5px;padding:4px 0 2px}
.dernier-match{display:grid;grid-template-columns:22px 1fr auto;gap:8px;align-items:center;font-size:13px}
.dernier-match i{width:19px;height:19px;border-radius:4px;color:#fff;text-align:center;font:700 11px/19px Barlow,sans-serif;font-style:normal}
.dernier-match span{color:var(--doux)}
.dernier-match b{font-variant-numeric:tabular-nums}
.synthese h2{font:700 25px "Barlow Condensed",sans-serif;margin:8px 0}
.synthese h3{font:700 20px "Barlow Condensed",sans-serif;margin:4px 0 12px}
.synthese .rang{padding:9px 0;border-bottom:1px solid #8883}
.synthese .rang:last-child{border:0}.tag{font-size:12px;color:var(--doux)}
.coup{display:flex;gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid #8883}.coup:last-child{border:0}
.coup em{flex:none;min-width:58px;text-align:center;border-radius:8px;padding:6px;background:var(--a);color:#fff;font:700 20px "Barlow Condensed",sans-serif}
.coup b{display:block}.coup small{color:var(--doux)}
.bloc-forme{margin-top:12px;display:grid;gap:4px}.bloc-forme h4{margin:0;font:700 17px "Barlow Condensed",sans-serif}
.dernier-match.Vl{background:#14804a22;border-radius:5px}.dernier-match span b{color:var(--texte)}
/* nouveau design */
:root{--fond:#f1f2fb;--carte:#fff;--texte:#14163a;--doux:#62668a;--a:#00a86b;--n:#c3c5d9;--b:#5b4df5}
@media(prefers-color-scheme:dark){:root{--fond:#0d0e1f;--carte:#181a33;--texte:#f2f3ff;--doux:#a0a4c8;--a:#22d392;--n:#474a6b;--b:#8d82ff}}
header{background:linear-gradient(120deg,#2a1b8f,#6d28d9 55%,#db2777)}
button{border-radius:20px}button.on{background:linear-gradient(120deg,#5b4df5,#db2777);color:#fff}
article{border-radius:18px;box-shadow:0 4px 16px #14163a1c}
.haut{--v:#e11d62}.moyen{--v:#c96a00}.fort{--v:#078a55}
.verdict{display:flex;justify-content:space-between;align-items:center;gap:10px;background:var(--v);color:#fff;border-radius:12px;padding:10px 12px;margin:8px 0 12px}
.verdict b{font:700 21px "Barlow Condensed",sans-serif;min-width:0}.verdict span{text-align:right;font-size:11px;flex:none}
.verdict strong{display:block;font:700 30px/1 "Barlow Condensed",sans-serif}
.face{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:start;gap:6px}
.face .eq{min-width:0;border:2px solid transparent;border-radius:14px;padding:8px 2px;margin:0}
.face .f{gap:2px}.face .f i{width:19px;height:19px;font:700 11px/19px Barlow,sans-serif}
.face .eq b{font-size:17px;hyphens:auto;overflow-wrap:anywhere;line-height:1.1}
.face .eq.favori{border-color:var(--v);background:color-mix(in srgb,var(--v) 14%,transparent)}
.face>strong{white-space:nowrap;align-self:center;background:var(--texte);color:var(--carte);border-radius:12px;padding:4px 11px;font-size:32px}
.coup em{background:var(--v,#5b4df5);white-space:nowrap}
.logo{display:inline-grid;place-items:center;position:relative;width:var(--t);height:var(--t);flex:none;vertical-align:middle;border-radius:50%;background:#fff;color:#2a1b8f;font:700 calc(var(--t)*.38)/1 Barlow,sans-serif;overflow:hidden}
.logo.ok{font-size:0!important}.logo img{position:absolute;inset:10%;width:80%;height:80%;object-fit:contain}
.ligue{display:flex;align-items:center;gap:12px;margin:4px 0 10px;padding:14px;border-radius:18px;color:#fff;background:linear-gradient(120deg,#2a1b8f,#6d28d9 55%,#db2777);font:700 28px "Barlow Condensed",sans-serif}
.coup>div{flex:1;min-width:0}.duo{display:flex;flex:none;gap:3px}
.face .rond span{background:#fff}
header{position:relative;overflow:hidden}header::after{content:"⚽";position:absolute;right:-10px;top:-14px;font-size:110px;opacity:.22}
.lieux{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}.lieux>div{background:#8881;border-radius:12px;padding:9px;min-width:0}
.lieux small,.lieux span{display:block;font-size:12px;color:var(--doux)}.lieux strong{display:block;font:700 20px "Barlow Condensed",sans-serif}
.lieux .f{gap:2px}.lieux .f i{width:19px;height:19px;font:700 11px/19px Barlow,sans-serif}
.alerte{margin-top:8px;border-radius:10px;padding:8px 10px;background:#c96a0026;font-weight:600;font-size:13px}
.repli{border-top:1px solid #8883;margin-top:6px}
.joueur{display:flex;gap:10px;align-items:center;padding:9px 0;border-bottom:1px solid #8883}.joueur>div{flex:1;min-width:0}
.joueur small{display:block;color:var(--doux)}.joueur em{font:700 20px "Barlow Condensed",sans-serif;font-style:normal;text-align:right;white-space:nowrap}
.cinq{display:flex;gap:3px;margin-top:4px}.cinq i{flex:1;min-width:0;background:#8882;border-radius:5px;font-size:11px;font-style:normal;text-align:center;padding:2px 0}
.duel-ligne{margin:6px 0;font-size:14px}
.club{margin:10px 0 0}
.score-stats{display:flex;align-items:baseline;gap:10px}.score-stats strong{font:700 48px "Barlow Condensed",sans-serif;color:var(--a)}
.jauge{display:block;height:8px;border-radius:4px;background:#8883;overflow:hidden;text-decoration:none}.jauge s{display:block;height:100%;background:var(--a)}
.nul{--v:#7c3aed}.recap{width:100%;border-collapse:collapse;font-size:13px}.recap td,.recap th{padding:7px 2px;text-align:right;border-bottom:1px solid #8883}
.recap td:first-child{text-align:left}.recap tr:last-child td{font-weight:700;border:0}
</style>"""
SCRIPT = """<script>
function voir(i){for(let k=0;k<20;k++){const s=document.getElementById('s'+k),o=document.getElementById('o'+k);
if(s){s.hidden=k!=i;o.className=k==i?'on':''}}history.replaceState(null,'','#'+i)}
voir(Number(location.hash.slice(1))||0)</script>"""

def niveau(n):
    return ("En feu","#14a05c") if n>=70 else ("En forme","#5a9e2f") if n>=55 else ("Moyen","#d08a12") if n>=40 else ("En difficulté","#c0392f")

def forme_detail(nom, hist, rangs):
    lignes = ""
    for m,i in reversed(hist[-5:]):
        pour, contre = m["buts"][i], m["buts"][1-i]
        res = "V" if pour>contre else "N" if pour==contre else "D"
        adv = m["away"] if i==0 else m["home"]
        rang = f" ({rangs[adv]}e)" if adv in rangs else ""
        mot = {"V":"Bat","N":"Nul contre","D":"Perd contre"}[res]
        lignes += (f"<div class='dernier-match {res}l'><i class={res}>{res}</i>"
                   f"<span>{mot} {logo(adv,18)} <b>{html.escape(adv)}</b>{rang} {'dom.' if i==0 else 'ext.'}</span><b>{pour}–{contre}</b></div>")
    return f"<details class=repli><summary>{logo(nom,24)} {html.escape(nom)} : 5 derniers matchs</summary><div class=bloc-forme>{lignes}</div></details>"

def niveau_confiance(v):
    return ("fort","forte") if v>=.60 else ("moyen","moyenne") if v>=.45 else ("haut","faible")

def bloc_lieux(dom, ext, bilans):
    cases = ""
    for nom, titre, b in ((dom,"à domicile",bilans[0]), (ext,"à l'extérieur",bilans[1])):
        pastilles = "".join(f"<i class={x}>{x}</i>" for x in b["serie"])
        cases += (f"<div><small>{html.escape(nom)} {titre}</small><strong>{b['ppm']:.1f} pts/match</strong>"
                  f"<span>{b['V']}V {b['N']}N {b['D']}D</span><span>{b['bp']:.1f} marqués · {b['bc']:.1f} encaissés</span>"
                  f"<div class=f>{pastilles}</div></div>")
    return f"<div class=lieux>{cases}</div>"

def fragile(p, c):
    """Favori qui prend peu de points dans la configuration du match."""
    k = 0 if p[0] >= p[2] else 1
    return c["bilan"][k]["n"] >= 3 and c["bilan"][k]["ppm"] < 1.2

def nul_conseille(p):
    """Équipes proches et probabilité de nul élevée pour du foot."""
    return p[1] >= .27 and abs(p[0]-p[2]) <= .10

def choisir(p):
    return 1 if nul_conseille(p) else 0 if p[0] >= p[2] else 2

def carte(d, dom, ext, pa, pb, p, score, buts, c, ha, hb, rangs):
    e = html.escape
    def equipe(nom, prof, rang, fav):
        mot, coul = niveau(prof["indice"])
        f = "".join(f"<i class={x}>{x}</i>" for x in prof["forme"])
        return (f"<div class='eq{fav}'><div class=rond style='--v:{prof['indice']};--c:{coul}'><span>{logo(nom,40)}</span></div>"
                f"<b>{e(nom)}</b><small style='color:{coul}'>{rang}e · {mot} {prof['indice']}</small><div class=f>{f}</div></div>")
    duels = ""
    for titre, cle in (("Buts marqués","bp"),("Buts encaissés","bc"),("Grosses occasions","occ"),("Tirs","tirs"),("Tirs cadrés","cadres"),("Possession %","poss")):
        x, y = pa[cle], pb[cle]
        if x is None or y is None: continue
        haut = max(x, y) or 1
        duels += (f"<div class=duel><b>{x:.1f}</b><u><s style='width:{x/haut:.0%}'></s></u><span>{titre}</span>"
                  f"<u class=r><s style='width:{y/haut:.0%}'></s></u><b>{y:.1f}</b></div>")
    k = 0 if p[0] >= p[2] else 2
    indecis = p[k] < .40 and abs(buts["xa"]-buts["xb"]) < .25
    classe, mot_conf = niveau_confiance(p[k])
    gagnant = "Match indécis" if indecis else f"★ {e(dom if k==0 else ext)} favori"
    h, g = score
    nul = nul_conseille(p)
    if nul:
        k, indecis, classe = 1, False, "nul"
        mot_conf = "nul : signal fort" if p[1] >= .30 and abs(p[0]-p[2]) <= .06 else "nul conseillé"
        gagnant = "🤝 Je mise sur le nul"
        h = g = min(2, int((buts["xa"]+buts["xb"])/2 + .3))
    if not indecis and not nul:  # le score affiché doit suivre le favori
        if k == 0 and h <= g: h, g = max(g,1)+(g==0), max(g,1)-(g>0)
        if k == 2 and g <= h: g, h = max(h,1)+(h==0), max(h,1)-(h>0)
    score = (h, g)
    fav = ["", ""]
    if not indecis and not nul: fav[k//2] = " favori"
    barre = "".join(f"<span style='width:{v:.1%};background:var(--{k})'></span>" for v,k in zip(p,("a","n","b")))
    return (f"<article><div class={classe}><time>{d:%d/%m à %H:%M}</time><div class=verdict><b>{gagnant}</b><span><strong>{p[k]:.0%}</strong>{mot_conf if nul else 'confiance '+mot_conf}</span></div><div class=face>{equipe(dom,pa,c['rang'][0],fav[0])}<strong>{score[0]}-{score[1]}</strong>{equipe(ext,pb,c['rang'][1],fav[1])}</div></div>"
            f"{bloc_duels(dom,ext,c['duels'])}"
            f"<details class=repli><summary>Bilan domicile / extérieur</summary>{bloc_lieux(dom,ext,c['bilan'])}</details>"
            f"{'<div class=alerte>⚠ Favori faible dans cette configuration (domicile/extérieur) : prudence</div>' if fragile(p,c) and not indecis and not nul else ''}"
            f"<div class=barre>{barre}</div><div class=pc><span>1 : {p[0]:.0%}</span><span>Nul : {p[1]:.0%}</span><span>2 : {p[2]:.0%}</span></div>"
            f"<div class=pied>Buts attendus {buts['xa']:.1f} – {buts['xb']:.1f} · +2,5 buts {buts['plus']:.0%} · les deux marquent {buts['deux']:.0%}</div>"
            f"{forme_detail(dom,ha,rangs)}{forme_detail(ext,hb,rangs)}"
            f"<details><summary>Stats par match (5 derniers)</summary>{duels}</details>"
            "</article>")

def classement(hist):
    lignes = ""
    equipes = sorted(((n, profil(h)) for n,h in hist.items() if len(h)>=4), key=lambda x: -x[1]["indice"])
    for rang,(n,p) in enumerate(equipes, 1):
        occ = "–" if p["occ"] is None else f"{p['occ']:.1f}"
        cinq = hist[n][-5:]
        derniers = ""
        for match, cote in reversed(cinq):
            buts_equipe = match["buts"][cote]
            buts_adv = match["buts"][1-cote]
            adversaire = match["away"] if cote == 0 else match["home"]
            resultat = "V" if buts_equipe > buts_adv else "N" if buts_equipe == buts_adv else "D"
            classe = "V" if resultat == "V" else "N" if resultat == "N" else "D"
            lieu = "dom." if cote == 0 else "ext."
            derniers += (f"<div class='dernier-match'><i class='{classe}'>{resultat}</i>"
                         f"<span>{lieu} vs {html.escape(adversaire)}</span>"
                         f"<b>{buts_equipe}–{buts_adv}</b></div>")
        detail = (f"<details class='historique-equipe'><summary>Voir les 5 derniers matchs</summary>"
                  f"<div class='liste-derniers'>{derniers}</div></details>")
        lignes += (f"<div class='rang'><b>{rang}. {logo(n,22)} {html.escape(n)}</b><em>{p['indice']}</em>"
                   f"<u><s style='width:{p['indice']}%;background:{niveau(p['indice'])[1]}'></s></u>"
                   f"<small>{occ} grosses occasions, {p['bp']:.1f} buts par match</small>{detail}</div>")
    return f"<article><details><summary>Classement des clubs en forme</summary>{lignes}</details></article>" if lignes else ""

def bloc_synthese(titre, elements, vide):
    s = f"<article class=synthese><h3>{titre}</h3>"
    for x in elements[:5]:
        s += (f"<div class='coup {niveau_confiance(x['v'])[0] if 'v' in x else ''}'><em>{html.escape(x['score'])}</em><div><b>{html.escape(x.get('pari') or x['match'])}</b>"
              f"<small>{html.escape(x['match'] if x.get('pari') else x['raison'])}</small></div><span class=duo>{''.join(logo(c,28) for c in x.get('clubs',()))}</span></div>")
    return s + ("" if elements else f"<p class=vide>{vide}</p>") + "</article>"

def page_synthese(victoires, buts, risques, fav_tennis, surprise_tennis):
    return ("<section id=s0>"
            + bloc_synthese("🎯 Vainqueurs les plus probables", victoires, "Aucun favori assez net.")
            + bloc_synthese("⚽ Paris sur les buts", buts, "Rien d'assez net.")
            + bloc_synthese("⚡ Coups risqués : outsider ou nul", risques, "Aucun outsider intéressant.")
            + bloc_synthese("🎾 Favoris tennis", fav_tennis, "Aucun favori assez net.")
            + bloc_synthese("🔥 Surprises tennis", surprise_tennis, "Aucune surprise intéressante.")
            + "<p class=tag>Estimations statistiques sur 10 jours, sans les cotes. Aucun pari n'est sûr.</p></section>")

def trouver_ligues_ordonnees():
    ids = trouver_ligues()
    return [(nom, ids[nom]) for nom in LIGUES.values() if nom in ids]

# ============================================================
# ENRICHISSEMENT FOOTBALL : ESPN + DONNEES EXISTANTES PITCHAPI
# Classements, bilans domicile/extérieur et indisponibilités
# ============================================================

ESPN_LIGUES = {"Premier League": "eng.1", "Ligue 1": "fra.1", "Liga": "esp.1",
               "Bundesliga": "ger.1", "Serie A": "ita.1"}
DONNEES_ESPN = {}

def espn_requete(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print("ESPN indisponible :", e)
        return {}

def espn_norm(nom):
    return norm(nom).replace("footballclub", "").replace("fc", "")

def espn_extraire_lignes(objet):
    """Parcourt les structures imbriquées des classements ESPN."""
    lignes = []
    if isinstance(objet, dict):
        if "team" in objet and isinstance(objet.get("stats"), list):
            stats = {s.get("name", ""): s.get("value") for s in objet["stats"] if isinstance(s, dict)}
            lignes.append({"nom": objet.get("team", {}).get("displayName", ""),
                           "rang": stats.get("rank") or objet.get("rank") or objet.get("playoffSeed"),
                           "stats": stats})
        for valeur in objet.values():
            lignes.extend(espn_extraire_lignes(valeur))
    elif isinstance(objet, list):
        for valeur in objet:
            lignes.extend(espn_extraire_lignes(valeur))
    return lignes

def espn_nombre(stats, *cles):
    for cle in cles:
        if stats.get(cle) is not None:
            try: return float(stats[cle])
            except (TypeError, ValueError): pass
    return 0.0

def charger_espn(ligue):
    code = ESPN_LIGUES.get(ligue)
    if not code:
        return {}
    maintenant = time.time()
    cache_path = DIR / "cache_espn.json"
    try: cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except Exception: cache = {}
    if code in cache and maintenant - cache[code].get("timestamp", 0) < 21600:
        DONNEES_ESPN[ligue] = cache[code]["data"]
        return cache[code]["data"]

    classement_json = espn_requete("https://site.api.espn.com/apis/v2/sports/soccer/" + code + "/standings")
    absences_json = espn_requete("https://site.api.espn.com/apis/site/v2/sports/soccer/" + code + "/injuries")

    equipes = {}
    for ligne in espn_extraire_lignes(classement_json):
        nom, s = ligne["nom"], ligne["stats"]
        if not nom: continue
        equipes[espn_norm(nom)] = {
            "nom": nom, "rang": ligne["rang"],
            "points": espn_nombre(s, "points"), "joues": espn_nombre(s, "gamesPlayed"),
            "victoires": espn_nombre(s, "wins"), "nuls": espn_nombre(s, "ties", "draws"),
            "defaites": espn_nombre(s, "losses"),
            "buts_pour": espn_nombre(s, "pointsFor", "goalsFor"),
            "buts_contre": espn_nombre(s, "pointsAgainst", "goalsAgainst"),
            "forme": s.get("streak", "")}

    # Récupération des indisponibilités publiées par ESPN
    absences = {}
    def parcourir_absences(obj):
        if isinstance(obj, dict):
            nom_equipe = (obj.get("displayName") or obj.get("team", {}).get("displayName")
                          if isinstance(obj.get("team"), dict) else obj.get("displayName"))
            if nom_equipe:
                absences.setdefault(espn_norm(nom_equipe), [])
            athlete = obj.get("athlete")
            if isinstance(athlete, dict):
                nom_joueur = athlete.get("displayName", "")
                statut = (obj.get("status", {}).get("type", {}).get("description")
                          if isinstance(obj.get("status"), dict) else obj.get("status", ""))
                if nom_joueur:
                    for cle in absences:
                        absences[cle].append({"joueur": nom_joueur,
                                              "statut": str(statut or "Indisponibilité signalée")})
            for valeur in obj.values():
                parcourir_absences(valeur)
        elif isinstance(obj, list):
            for valeur in obj:
                parcourir_absences(valeur)
    parcourir_absences(absences_json)

    resultat = {"classement": equipes, "absences": absences, "source": "ESPN"}
    cache[code] = {"timestamp": maintenant, "data": resultat}
    try: cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except Exception: pass
    DONNEES_ESPN[ligue] = resultat
    print(f"ESPN : {len(equipes)} équipes récupérées pour {ligue}")
    return resultat

def espn_trouver_equipe(donnees, nom):
    equipes = donnees.get("classement", {})
    cle = espn_norm(nom)
    if cle in equipes:
        return equipes[cle]
    proches = [v for k, v in equipes.items() if cle and (cle in k or k in cle)]
    return proches[0] if len(proches) == 1 else None

def espn_enrichir_rangs(ligue, rangs):
    donnees = DONNEES_ESPN.get(ligue, {})
    resultat = dict(rangs)
    for nom in rangs:
        info = espn_trouver_equipe(donnees, nom)
        if info and info.get("rang"):
            try: resultat[nom] = int(info["rang"])
            except (TypeError, ValueError): pass
    return resultat

def espn_infos_match(ligue, domicile, exterieur):
    donnees = DONNEES_ESPN.get(ligue, {})
    absences = donnees.get("absences", {})
    return {"domicile": espn_trouver_equipe(donnees, domicile),
            "exterieur": espn_trouver_equipe(donnees, exterieur),
            "absences_domicile": absences.get(espn_norm(domicile), []),
            "absences_exterieur": absences.get(espn_norm(exterieur), [])}

def actualiser():
    cache = json.loads(lire("cache.json", "{}"))
    suivi = json.loads(lire("suivi.json", "{}"))
    adj, maintenant = ajustements(), datetime.now(timezone.utc)
    corps, onglets, bons, total, bons_buts = "", "", 0, 0, 0
    victoires, paris_buts, risques = [], [], []
    buteurs = ""
    nuls_test = [0, 0]
    diag = []
    essais = []
    for ligue_index, (nom, lid) in enumerate(trouver_ligues_ordonnees(), 1):
        charger_espn(nom)
        print("Analyse :", nom)
        matchs = liste(api(f"/leagues/{lid}/matches?status=all"), "matches")
        hist, lignes = {}, ""
        equipes = {}
        essais.append([])
        anciens = anciens_duels(lid, cache)
        for m in sorted(matchs, key=lambda m: m.get("time_utc") or m.get("date") or ""):
            quand = m.get("time_utc") or m.get("date") or ""
            h, a = m["home_team"], m["away_team"]
            for t in (h, a):
                if t.get("image_url"): LOGOS[t["name"]] = t["image_url"]
            ligue = m.get("league") or {}
            if not LOGOS.get(nom): LOGOS[nom] = ligue.get("image_url")
            pret = len(hist.get(h["name"], [])) >= 4 and len(hist.get(a["name"], [])) >= 4
            joue = m.get("status") == "finished" and m.get("score_home") is not None
            if pret:
                pa, pb = profil(hist[h["name"]]), profil(hist[a["name"]])
                rangs = espn_enrichir_rangs(nom, classer(hist))
                c = contexte(hist, rangs, h["name"], a["name"], quand, anciens)
            if joue:
                v = suivi.get(str(m["id"]))
                if v and v.get("ok") is None:
                    v["ok"] = v["choix"] == (0 if m["score_home"]>m["score_away"] else 1 if m["score_home"]==m["score_away"] else 2)

                buts = [m["score_home"], m["score_away"]]
                if pret:
                    p, _, b = estimer(pa, pb, c)
                    bons_buts += (b["plus"] >= .5) == (sum(buts) > 2)
                    essais[-1].append([p.index(max(p)) == (0 if buts[0]>buts[1] else 1 if buts[0]==buts[1] else 2),
                                       *tester_variantes(hist, h["name"], a["name"], buts)])
                    reel = 0 if buts[0]>buts[1] else 1 if buts[0]==buts[1] else 2
                    bons += choisir(p) == reel
                    diag.append((nom, choisir(p), reel))
                    if nul_conseille(p):
                        nuls_test[0] += reel == 1
                        nuls_test[1] += 1
                    total += 1
                x = {"buts": buts, "s": ajouter_xg(m["id"], (h.get("id"), a.get("id")), stats(m["id"], cache), cache), "date": quand,
                     "home": h["name"], "away": a["name"]}
                for t in (h, a):
                    equipes.setdefault(t["name"], (t.get("id"), []))[1].append(m["id"])
                hist.setdefault(h["name"], []).append((x,0))
                hist.setdefault(a["name"], []).append((x,1))
            elif pret and quand:
                d = datetime.fromisoformat(quand.replace("Z","+00:00"))
                if not d.tzinfo: d = d.replace(tzinfo=timezone.utc)
                if maintenant - timedelta(hours=3) < d < maintenant + timedelta(days=10):
                    nh, na = h["name"], a["name"]
                    p, s, b = estimer(pa, pb, c, adj.get(norm(nh),0), adj.get(norm(na),0))
                    local = d.astimezone()
                    lignes += carte(local, nh, na, pa, pb, p, s, b, c, hist[nh], hist[na], rangs)
                    lignes = lignes.removesuffix("</article>") + recap_buteurs(nh, na, equipes, cache) + "</article>"
                    lignes = cotes.inserer(lignes, "<div class=barre>", cotes.foot(nom, nh, na, quand))
                    label = f"{nh} – {na} · {nom} · {local:%d/%m}"
                    def coup(liste_, pari, v):
                        liste_.append({"clubs": (nh, na), "match": label, "pari": pari, "score": f"{v:.0%}", "v": v})
                    k = choisir(p)
                    if d > maintenant:  # pronostic figé au coup d'envoi
                        suivi[str(m["id"])] = {"match": label, "choix": k, "conf": round(p[k],3), "ok": None}
                    if k == 1: coup(risques, "Match nul", p[1])
                    elif p[k] >= .55 and not fragile(p,c): coup(victoires, f"{nh if k==0 else na} gagne", p[k])
                    choix = max((("Plus de 2,5 buts", b["plus"]), ("Moins de 2,5 buts", 1-b["plus"]),
                                 ("Les deux équipes marquent", b["deux"])), key=lambda x: x[1])
                    if choix[1] >= .60: coup(paris_buts, *choix)
                    nom_out, outsider, favori = (na, pb, pa) if k==0 else (nh, pa, pb)
                    if 1-p[k] >= .45 and outsider["indice"]-favori["indice"] >= 8:
                        coup(risques, f"{nom_out} gagne ou nul", 1-p[k])
        buteurs += buteurs_ligue(nom, equipes, cache)
        (DIR/"cache.json").write_text(json.dumps(cache), encoding="utf-8")
        onglets += f"<button onclick='voir({ligue_index})' id=o{ligue_index}>{logo(nom,20)} {nom}</button>"
        corps += f"<section id=s{ligue_index}><h2 class=ligue>{logo(nom,52)} {nom}</h2>" + classement(hist) + (lignes or "<p class=vide>Pas de match à estimer dans les 10 prochains jours.</p>") + "</section>"

    onglets += "<button onclick='voir(8)' id=o8>⚽ Buteurs</button>"
    corps += f"<section id=s8><p class=tag>5 derniers matchs de championnat de chaque club, du plus ancien au plus récent.</p>{buteurs}</section>"

    tennis_sections = tennis.sections(suivi)
    fav_tennis = getattr(tennis, "FAVORIS", [])
    surprise_tennis = getattr(tennis, "SURPRISES", [])
    for i,(titre,contenu) in enumerate(tennis_sections, 6):
        onglets += f"<button onclick='voir({i})' id=o{i}>{titre}</button>"
        corps += f"<section id=s{i}>{contenu}</section>"

    for l in (victoires, paris_buts, risques):
        l.sort(key=lambda x: x["v"], reverse=True)
    fav_tennis.sort(key=lambda x: int(x["score"].rstrip("%")), reverse=True)
    surprise_tennis.sort(key=lambda x: int(x["score"].split("/")[0]), reverse=True)
    completer_cotes(suivi)
    onglets += "<button onclick='voir(9)' id=o9>📊 Mes stats</button>"
    backtest = f"<p class=tag>Test sur les matchs passés : {bons/total:.0%} de bons résultats sur {total} matchs.</p>" if total else ""
    corps += ("<section id=s9><h2 class=ligue>📊 Mes stats</h2>"
              + bloc_argent(suivi)
              + bloc_recap("⚽ Football", [v for v in suivi.values() if v.get("sport")!="tennis"], .60, .45)
              + bloc_recap("🎾 Tennis", [v for v in suivi.values() if v.get("sport")=="tennis"], .68, .58)
              + (f"<p class=tag>Test sur matchs passés : {bons/total:.0%} sur {total} matchs"
                 + (f", nuls conseillés réussis {nuls_test[0]}/{nuls_test[1]}" if nuls_test[1] else "") + ".</p>" if total else "")
              + bloc_diagnostic(diag)
              + bloc_banc(essais)
              + "</section>")
    (DIR/"suivi.json").write_text(json.dumps(suivi, ensure_ascii=False), encoding="utf-8")
    synthese = page_synthese(victoires, paris_buts, risques, fav_tennis, surprise_tennis)
    fiab = f"Foot : bon résultat trouvé {bons/total:.0%} du temps  · plus/moins de 2,5 buts : {bons_buts/total:.0%} ({total} matchs testés)" if total else ""
    page = (ENTETE + f"<header><h1>Analyse sport</h1><p>Actualisé le {datetime.now():%d/%m à %H:%M}<br>{fiab}</p></header>"
            f"<nav><button onclick='voir(0)' id=o0>Vue globale</button>{onglets}</nav><main>{synthese}{corps}</main>" + SCRIPT)
    (DIR/"analyse.html").write_text(page, encoding="utf-8")

if __name__ == "__main__":
    if os.environ.get("CI"):
        actualiser()
        raise SystemExit
    premier = True
    while True:
        try:
            actualiser()
            if premier:
                webbrowser.open((DIR/"analyse.html").as_uri())
                premier = False
        except Exception as e:
            print("Erreur :", repr(e))
        time.sleep(3*3600)
