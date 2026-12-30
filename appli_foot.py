"""Analyse des 5 grands championnats + synthèse globale football/tennis."""
import tennis
import os, json, math, time, html, pathlib, webbrowser, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

DIR = pathlib.Path(__file__).resolve().parent
# Ordre volontaire des championnats dans les onglets et dans l'analyse :
# Premier League, Ligue 1, Liga, Serie A, Bundesliga.
LIGUES = {("premierleague","eng"):"Premier League", ("ligue1","fr"):"Ligue 1",
          ("laliga","sp"):"Liga", ("seriea","ita"):"Serie A", ("bundesliga","ger"):"Bundesliga"}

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
    xa = max(.2, (a["att"]+b["def"])/2 * 1.10 * (1+(a["poss"]-50)*.003) * (1+adj_a/100))
    xb = max(.2, (b["att"]+a["def"])/2 * 0.90 * (1+(b["poss"]-50)*.003) * (1+adj_b/100))
    pois = lambda l,k: math.exp(-l)*l**k/math.factorial(k)
    g = {(i,j): pois(xa,i)*pois(xb,j) for i in range(9) for j in range(9)}
    t = sum(g.values())
    p = [sum(v for (i,j),v in g.items() if c(i,j))/t for c in (lambda i,j:i>j, lambda i,j:i==j, lambda i,j:i<j)]
    return p, max(g, key=g.get)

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

def carte(d, dom, ext, pa, pb, p, score):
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
            f"<details><summary>Stats par match (5 derniers)</summary>{duels}</details>"
            f"<details><summary>Graphiques : danger créé (vert) et subi (rouge)</summary>{graphe(dom,pa)}{graphe(ext,pb)}</details></article>")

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
        lignes += (f"<div class='rang'><b>{rang}. {html.escape(n)}</b><em>{p['indice']}</em>"
                   f"<u><s style='width:{p['indice']}%;background:{niveau(p['indice'])[1]}'></s></u>"
                   f"<small>{occ} grosses occasions, {p['bp']:.1f} buts par match</small>{detail}</div>")
    return f"<article><details open><summary>Classement des clubs en forme</summary>{lignes}</details></article>" if lignes else ""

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
    for ligue_index, (nom, lid) in enumerate(trouver_ligues().items(), 1):
        print("Analyse :", nom)
        matchs = liste(api(f"/leagues/{lid}/matches?status=all"), "matches")
        hist, lignes = {}, ""
        for m in sorted(matchs, key=lambda m: m.get("time_utc") or m.get("date") or ""):
            quand = m.get("time_utc") or m.get("date") or ""
            h, a = m["home_team"], m["away_team"]
            pret = len(hist.get(h["name"], [])) >= 4 and len(hist.get(a["name"], [])) >= 4
            joue = m.get("status") == "finished" and m.get("score_home") is not None
            if pret:
                pa, pb = profil(hist[h["name"]]), profil(hist[a["name"]])
            if joue:
                buts = [m["score_home"], m["score_away"]]
                if pret:
                    p, _ = estimer(pa, pb)
                    reel = 0 if buts[0]>buts[1] else 1 if buts[0]==buts[1] else 2
                    bons += p.index(max(p)) == reel
                    total += 1
                x = {"buts": buts, "s": stats(m["id"], cache),
                     "home": h["name"], "away": a["name"]}
                hist.setdefault(h["name"], []).append((x,0))
                hist.setdefault(a["name"], []).append((x,1))
            elif pret and quand:
                d = datetime.fromisoformat(quand.replace("Z","+00:00"))
                if not d.tzinfo: d = d.replace(tzinfo=timezone.utc)
                if maintenant - timedelta(hours=3) < d < maintenant + timedelta(days=10):
                    p, s = estimer(pa, pb, adj.get(norm(h["name"]),0), adj.get(norm(a["name"]),0))
                    lignes += carte(d.astimezone(), h["name"], a["name"], pa, pb, p, s)
                    match_label = f"{h['name']} – {a['name']} ({nom})"
                    # Favori : probabilité estimée de victoire >= 65 %, hors match trop équilibré.
                    if max(p[0],p[2]) >= 0.65:
                        idx = 0 if p[0] > p[2] else 2
                        equipe_fav = h["name"] if idx == 0 else a["name"]
                        favoris_foot.append({
                            "match": match_label, "score": f"{p[idx]:.0%}",
                            "raison": f"{equipe_fav} : favori net selon le modèle."
                        })
                    # Surprise : outsider estimé entre 20 et 45 %, avec indice de forme nettement meilleur.
                    if p[0] > p[2]:
                        proba_out, outsider, favori, nom_out = p[2], pb, pa, a["name"]
                    else:
                        proba_out, outsider, favori, nom_out = p[0], pa, pb, h["name"]
                    ecart = outsider["indice"] - favori["indice"]
                    if 0.20 <= proba_out <= 0.45 and ecart >= 8:
                        score_surprise = min(95, int(proba_out*100 + ecart*1.5))
                        surprises_foot.append({
                            "match": match_label, "score": f"{score_surprise}/100",
                            "raison": f"{nom_out} est outsider mais possède un indice de forme supérieur de {ecart:.0f} points."
                        })
        (DIR/"cache.json").write_text(json.dumps(cache), encoding="utf-8")
        onglets += f"<button onclick='voir({ligue_index})' id=o{ligue_index}>{nom}</button>"
        corps += f"<section id=s{ligue_index}>" + classement(hist) + (lignes or "<p class=vide>Pas de match à estimer dans les 10 prochains jours.</p>") + "</section>"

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
    fiab = f"Foot : bon résultat trouvé {bons/total:.0%} du temps ({total} matchs testés)" if total else ""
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
