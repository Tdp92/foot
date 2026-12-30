"""Analyse des 5 grands championnats + synthèse globale football/tennis."""
import tennis
import os, json, math, time, html, pathlib, webbrowser, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

DIR = pathlib.Path(__file__).resolve().parent
LIGUES = {("premierleague","eng"):"Premier League", ("ligue1","fr"):"Ligue 1", ("laliga","sp"):"Liga",
          ("seriea","ita"):"Serie A", ("bundesliga","ger"):"Bundesliga"}
CODES_FD = {"Premier League":"PL", "Ligue 1":"FL1", "Liga":"PD", "Serie A":"SA", "Bundesliga":"BL1"}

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

def trouver_ligues():
    res = {}
    for l in liste(api("/leagues"), "leagues"):
        pays = l.get("country") or l.get("country_code") or ""
        if isinstance(pays, dict): pays = pays.get("name") or pays.get("code") or ""
        for (n, p), nom in LIGUES.items():
            p2 = {"sp":("sp","es"), "ger":("ger","de","deu")}.get(p, (p,))
            if norm(l.get("name")) == n and norm(pays).startswith(p2):
                res[nom] = l["id"]
    if len(res) < 5: print("Attention, championnats trouvés :", list(res))
    return res

def football_data(chemin):
    """Source facultative football-data.org : classement officiel si un token est fourni."""
    token = os.environ.get("FOOTBALL_DATA_TOKEN") or lire("football_data_key.txt").strip()
    if not token:
        return None
    req = urllib.request.Request("https://api.football-data.org/v4" + chemin,
          headers={"X-Auth-Token": token, "User-Agent": "analyse-sport/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def classement_officiel(nom):
    try:
        data = football_data(f"/competitions/{CODES_FD[nom]}/standings")
        table = data["standings"][0]["table"]
        return {norm(x["team"]["name"]): x["position"] for x in table}
    except Exception as e:
        if os.environ.get("FOOTBALL_DATA_TOKEN") or lire("football_data_key.txt").strip():
            print("Classement football-data indisponible pour", nom, repr(e))
        return {}

def classement_calcule(matchs):
    """Classement courant reconstitué avec les résultats terminés de PitchAPI."""
    tab = {}
    for m in matchs:
        if m.get("status") != "finished" or m.get("score_home") is None:
            continue
        h, a = m.get("home_team", {}).get("name"), m.get("away_team", {}).get("name")
        if not h or not a: continue
        for n in (h, a):
            tab.setdefault(n, {"pts":0,"j":0,"v":0,"n":0,"d":0,"bp":0,"bc":0})
        x, y = int(m["score_home"]), int(m["score_away"])
        H, A = tab[h], tab[a]
        H["j"]+=1; A["j"]+=1; H["bp"]+=x; H["bc"]+=y; A["bp"]+=y; A["bc"]+=x
        if x>y: H["pts"]+=3; H["v"]+=1; A["d"]+=1
        elif x<y: A["pts"]+=3; A["v"]+=1; H["d"]+=1
        else: H["pts"]+=1; A["pts"]+=1; H["n"]+=1; A["n"]+=1
    ordre=sorted(tab, key=lambda n:(-tab[n]["pts"], -(tab[n]["bp"]-tab[n]["bc"]), -tab[n]["bp"], n))
    return {norm(n):i+1 for i,n in enumerate(ordre)}, tab, ordre

def adversaire_recent(hist, nom, rangs):
    """Affiche les cinq derniers scores, avec adversaire, lieu et rang adverse."""
    items=[]
    for match, cote in hist[-5:]:
        adv=match.get("adversaire", "Adversaire inconnu")
        rang=rangs.get(norm(adv))
        score=match["buts"]
        pour, contre=score[cote], score[1-cote]
        resultat="V" if pour>contre else "N" if pour==contre else "D"
        lieu="Domicile" if cote==0 else "Extérieur"
        items.append(f"<div class='recent-ligne'><i class='{resultat}'>{resultat}</i><span><b>{html.escape(adv)}</b><small>{lieu} · {('n° '+str(rang)) if rang else 'rang indisponible'}</small></span><strong>{pour}-{contre}</strong></div>")
    return "".join(items) or "<small>Pas assez de résultats récents.</small>"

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
    cache[mid] = out
    return out

def danger(m, i):
    """Niveau offensif d'un match, en 'équivalent buts'."""
    s, buts = m["s"], m["buts"][i]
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

def estimer(a, b, adj_a=0, adj_b=0):
    """Poisson simple enrichi : forme récente, attaque/défense et avantage domicile."""
    # Un peu plus de poids au niveau offensif observé, sans sur-réagir à la possession.
    xa = max(.25, (a["att"]*.58 + b["def"]*.42) * 1.13 * (1+(a["poss"]-50)*.002) * (1+adj_a/100))
    xb = max(.20, (b["att"]*.58 + a["def"]*.42) * .94 * (1+(b["poss"]-50)*.002) * (1+adj_b/100))
    pois = lambda l,k: math.exp(-l)*l**k/math.factorial(k)
    g = {(i,j): pois(xa,i)*pois(xb,j) for i in range(9) for j in range(9)}
    # Correction légère des scores bas (nul 0-0 et 1-1) pour éviter de les gonfler.
    g[(0,0)] *= .92
    g[(1,1)] *= 1.06
    t = sum(g.values())
    p = [sum(v for (i,j),v in g.items() if c(i,j))/t for c in (lambda i,j:i>j, lambda i,j:i==j, lambda i,j:i<j)]
    scores=sorted(g.items(), key=lambda z:z[1], reverse=True)
    return p, scores[0][0], [(sc, val/t) for sc,val in scores[:3]], (xa,xb)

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
.f{display:flex;gap:3px;margin-top:2px}.f i{width:16px;height:16px;border-radius:3px;font:700 10px/16px Barlow,sans-serif;text-align:center;color:#fff;font-style:normal}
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
.synthese h2{font:700 25px "Barlow Condensed",sans-serif;margin:8px 0}
.synthese h3{font:700 20px "Barlow Condensed",sans-serif;margin:4px 0 12px}
.synthese .rang{padding:9px 0;border-bottom:1px solid #8883}
.synthese .rang:last-child{border:0}.tag{font-size:12px;color:var(--doux)}
.recent{margin-top:9px;padding-top:5px;border-top:1px solid #8883}.recent-ligne{display:grid;grid-template-columns:22px 1fr auto;gap:8px;align-items:center;padding:5px 0;border-bottom:1px solid #8882;font-size:13px}.recent-ligne i{font-style:normal;text-align:center;border-radius:4px;color:#fff;font-size:11px;padding:3px}.recent-ligne small{display:block;color:var(--doux);font-size:11px}.recent-ligne strong{font:700 17px "Barlow Condensed",sans-serif}.score-alt{font-size:12px;color:var(--doux);margin-top:5px}.classement-mini{font-size:12px;color:var(--doux)}
</style>"""
SCRIPT = """<script>
function voir(i){for(let k=0;k<8;k++){const s=document.getElementById('s'+k),o=document.getElementById('o'+k);
if(s){s.hidden=k!=i;o.className=k==i?'on':''}}history.replaceState(null,'','#'+i)}
voir(Number(location.hash.slice(1))||0)</script>"""

def niveau(n):
    return ("En feu","#14a05c") if n>=70 else ("En forme","#5a9e2f") if n>=55 else ("Moyen","#d08a12") if n>=40 else ("En difficulté","#c0392f")

def graphe(nom, prof):
    haut = max(max(x) for x in prof["serie"]) or 1
    barres = "".join(f"<rect x={k*34+4} y={60-c/haut*56:.0f} width=12 height={c/haut*56:.0f} fill='#14a05c'/>"
                     f"<rect x={k*34+17} y={60-d/haut*56:.0f} width=12 height={d/haut*56:.0f} fill='#c0392f'/>"
                     for k,(c,d) in enumerate(prof["serie"]))
    return f"<p>{html.escape(nom)}</p><svg viewBox='0 0 276 62' width=100%>{barres}</svg>"

def carte(d, dom, ext, pa, pb, p, score, buts_alt, hist_a, hist_b, rangs, buts_attendus):
    e = html.escape
    def equipe(nom, prof):
        mot, coul = niveau(prof["indice"])
        f = "".join(f"<i class={c}>{c}</i>" for c in prof["forme"])
        return (f"<div class=eq><div class=rond style='--v:{prof['indice']};--c:{coul}'><span>{prof['indice']}</span></div>"
                f"<b>{e(nom)}</b><small style='color:{coul}'>{mot}</small><div class=f>{f}</div></div>")
    duels = ""
    for titre, cle in (("Buts marqués","bp"),("Buts encaissés","bc"),("Grosses occasions","occ"),("Tirs","tirs"),("Tirs cadrés","cadres"),("Possession %","poss")):
        x, y = pa[cle], pb[cle]
        if x is None or y is None: continue
        haut = max(x, y) or 1
        duels += (f"<div class=duel><b>{x:.1f}</b><u><s style='width:{x/haut:.0%}'></s></u><span>{titre}</span>"
                  f"<u class=r><s style='width:{y/haut:.0%}'></s></u><b>{y:.1f}</b></div>")
    barre = "".join(f"<span style='width:{v:.1%};background:var(--{c})'></span>" for v,c in zip(p,("a","n","b")))
    return (f"<article><time>{d:%d/%m à %H:%M}</time><div class=face>{equipe(dom,pa)}<strong>{score[0]}-{score[1]}</strong>{equipe(ext,pb)}</div>"
            f"<div class=barre>{barre}</div><div class=pc><span>1 : {p[0]:.0%}</span><span>Nul : {p[1]:.0%}</span><span>2 : {p[2]:.0%}</span></div>"
            f"<div class=score-alt>Autres scores crédibles : {buts_alt[0][0][0]}-{buts_alt[0][0][1]} ({buts_alt[0][1]:.0%}) · {buts_alt[1][0][0]}-{buts_alt[1][0][1]} ({buts_alt[1][1]:.0%}) · Buts attendus : {buts_attendus[0]:.1f} – {buts_attendus[1]:.1f}</div>"
            f"<details open><summary>5 derniers résultats de chaque équipe</summary><b>{e(dom)}</b><div class=recent>{adversaire_recent(hist_a,dom,rangs)}</div><b>{e(ext)}</b><div class=recent>{adversaire_recent(hist_b,ext,rangs)}</div></details>"
            f"<details><summary>Statistiques comparées (5 derniers matchs)</summary>{duels}</details>"
            f"<details><summary>Graphiques : danger créé (vert) et subi (rouge)</summary>{graphe(dom,pa)}{graphe(ext,pb)}</details></article>")

def classement(hist, table=None, ordre=None, source_classement=""):
    table = table or {}
    ordre = ordre or []
    lignes_table = ""
    for pos,n in enumerate(ordre,1):
        t=table[n]
        lignes_table += f"<div class=rang><b>{pos}. {html.escape(n)}</b><em>{t['pts']} pts</em><small>{t['j']} matchs · {t['v']}V {t['n']}N {t['d']}D · diff. {t['bp']-t['bc']:+d}</small></div>"
    lignes = ""
    equipes = sorted(((n, profil(h)) for n,h in hist.items() if len(h)>=4), key=lambda x: -x[1]["indice"])
    for rang,(n,p) in enumerate(equipes, 1):
        occ = "–" if p["occ"] is None else f"{p['occ']:.1f}"
        lignes += (f"<div class=rang><b>{rang}. {html.escape(n)}</b><em>{p['indice']}</em>"
                   f"<u><s style='width:{p['indice']}%;background:{niveau(p['indice'])[1]}'></s></u>"
                   f"<small>{occ} grosses occasions, {p['bp']:.1f} buts par match</small></div>")
    return (f"<article><details open><summary>Classement actuel · {html.escape(source_classement)}</summary>{lignes_table}</details><details><summary>Classement de forme</summary>{lignes}</details></article>") if lignes or lignes_table else ""

def bloc_synthese(titre, elements, vide):
    s = f"<article class='synthese'><h3>{titre}</h3>"
    if not elements:
        s += f"<p class=vide>{vide}</p>"
    else:
        for i,x in enumerate(elements[:5],1):
            s += (f"<div class=rang><b>{i}. {html.escape(x['match'])}</b><em>{html.escape(x['score'])}</em>"
                  f"<small>{html.escape(x['raison'])}</small></div>")
    return s + "</article>"

def page_synthese(fav_foot, surprise_foot, fav_tennis, surprise_tennis):
    return ("<section id='s0'><article class=synthese><h2>Vue globale</h2>"
            "<p class=tag>Les sélections les plus intéressantes selon les statistiques récentes de tes modèles. "
            "Les scores sont des indices de confiance, pas des probabilités garanties.</p></article>"
            + bloc_synthese("⚽ Favoris football", fav_foot, "Aucun favori ne dépasse le seuil retenu.")
            + bloc_synthese("⚡ Surprises football", surprise_foot, "Aucune surprise ne remplit les critères.")
            + bloc_synthese("🎾 Favoris tennis", fav_tennis, "Aucun favori suffisamment net.")
            + bloc_synthese("🔥 Surprises tennis", surprise_tennis, "Aucune surprise suffisamment intéressante.")
            + "</section>")

def actualiser():
    cache = json.loads(lire("cache.json", "{}"))
    adj, maintenant = ajustements(), datetime.now(timezone.utc)
    corps, onglets, bons, total = "", "", 0, 0
    favoris_foot, surprises_foot = [], []
    ligues_trouvees = trouver_ligues()
    for ligue_index, nom in enumerate(LIGUES.values(), 1):
        lid = ligues_trouvees.get(nom)
        if not lid:
            print("Championnat non trouvé :", nom)
            onglets += f"<button onclick='voir({ligue_index})' id=o{ligue_index}>{nom}</button>"
            corps += f"<section id=s{ligue_index}><p class=vide>Championnat indisponible dans PitchAPI.</p></section>"
            continue
        print("Analyse :", nom)
        matchs = liste(api(f"/leagues/{lid}/matches?status=all"), "matches")
        rangs_officiels = classement_officiel(nom)
        rangs_calc, table, ordre = classement_calcule(matchs)
        rangs = rangs_officiels or rangs_calc
        source_rang = "Football-data.org" if rangs_officiels else "reconstitué depuis les résultats PitchAPI"
        hist, lignes = {}, ""
        for m in sorted(matchs, key=lambda m: m.get("time_utc") or m.get("date") or ""):
            quand = m.get("time_utc") or m.get("date") or ""
            h, a = m["home_team"], m["away_team"]
            hn, an = h["name"], a["name"]
            pret = len(hist.get(hn, [])) >= 4 and len(hist.get(an, [])) >= 4
            joue = m.get("status") == "finished" and m.get("score_home") is not None
            if pret:
                pa, pb = profil(hist[hn]), profil(hist[an])
            if joue:
                buts = [int(m["score_home"]), int(m["score_away"])]
                if pret:
                    ptest, _, _, _ = estimer(pa, pb)
                    reel = 0 if buts[0]>buts[1] else 1 if buts[0]==buts[1] else 2
                    bons += ptest.index(max(ptest)) == reel
                    total += 1
                sm = stats(m["id"], cache)
                x = {"buts": buts, "s": sm, "adversaire": an}
                y = {"buts": buts, "s": sm, "adversaire": hn}
                hist.setdefault(hn, []).append((x,0))
                hist.setdefault(an, []).append((y,1))
            elif pret and quand:
                try:
                    d = datetime.fromisoformat(quand.replace("Z","+00:00"))
                    if not d.tzinfo: d = d.replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if maintenant - timedelta(hours=3) < d < maintenant + timedelta(days=10):
                    p, score, scores, buts_attendus = estimer(pa, pb, adj.get(norm(hn),0), adj.get(norm(an),0))
                    lignes += carte(d.astimezone(), hn, an, pa, pb, p, score, scores[1:3], hist[hn], hist[an], rangs, buts_attendus)
                    match_label = f"{hn} – {an} ({nom})"
                    # Favori plus ouvert : dès 58 %, mais trié ensuite par probabilité.
                    if max(p[0],p[2]) >= 0.58:
                        idx = 0 if p[0] > p[2] else 2
                        equipe_fav = hn if idx == 0 else an
                        favoris_foot.append({"match":match_label,"score":f"{p[idx]:.0%}","raison":f"{equipe_fav} ressort en tête du modèle ; forme récente et dynamique prises en compte."})
                    # On accepte davantage de surprises : outsider à partir de 18 %, si forme au moins comparable.
                    if p[0] > p[2]:
                        proba_out, outsider, favori, nom_out = p[2], pb, pa, an
                    else:
                        proba_out, outsider, favori, nom_out = p[0], pa, pb, hn
                    ecart = outsider["indice"] - favori["indice"]
                    if 0.18 <= proba_out <= 0.46 and ecart >= 3:
                        score_surprise = min(90, int(proba_out*100 + max(0,ecart)*1.3))
                        surprises_foot.append({"match":match_label,"score":f"{score_surprise}/100","raison":f"{nom_out} est outsider, mais sa forme récente est meilleure de {ecart:.0f} points."})
        (DIR/"cache.json").write_text(json.dumps(cache), encoding="utf-8")
        onglets += f"<button onclick='voir({ligue_index})' id=o{ligue_index}>{nom}</button>"
        corps += f"<section id=s{ligue_index}>" + classement(hist, table, ordre, source_rang) + (lignes or "<p class=vide>Pas de match à estimer dans les 10 prochains jours.</p>") + "</section>"

    tennis_sections = tennis.sections()
    fav_tennis = getattr(tennis, "FAVORIS", [])
    surprise_tennis = getattr(tennis, "SURPRISES", [])
    for i,(titre,contenu) in enumerate(tennis_sections, 6):
        onglets += f"<button onclick='voir({i})' id=o{i}>{titre}</button>"
        corps += f"<section id=s{i}>{contenu}</section>"

    favoris_foot.sort(key=lambda x: int(x["score"].rstrip("%")), reverse=True)
    surprises_foot.sort(key=lambda x: int(x["score"].split("/")[0]), reverse=True)
    fav_tennis.sort(key=lambda x: int(x["score"].rstrip("%")), reverse=True)
    surprise_tennis.sort(key=lambda x: int(x["score"].split("/")[0]), reverse=True)
    synthese = page_synthese(favoris_foot, surprises_foot, fav_tennis, surprise_tennis)
    fiab = f"Test rétrospectif : résultat exact 1N2 correct dans {bons/total:.0%} des cas ({total} matchs comparés)" if total else ""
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
