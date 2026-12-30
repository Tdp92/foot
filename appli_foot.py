"""Analyse des 5 grands championnats, sans cotes ni pronostics. Données : pitchapi.dev"""
import os, json, math, time, html, pathlib, webbrowser, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

DIR = pathlib.Path(__file__).resolve().parent
LIGUES = {("premierleague","eng"):"Premier League", ("laliga","sp"):"Liga", ("seriea","ita"):"Serie A",
          ("bundesliga","ger"):"Bundesliga", ("ligue1","fr"):"Ligue 1"}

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
    """Niveau offensif d'un match, en 'équivalent buts' : buts, tirs, cadrés, grosses occasions."""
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
    return {"att":moy(danger), "def":moy(lambda m,i: danger(m,1-i)),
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

def actualiser():
    cache = json.loads(lire("cache.json", "{}"))
    adj, maintenant = ajustements(), datetime.now(timezone.utc)
    corps, bons, total = "", 0, 0
    for nom, lid in trouver_ligues().items():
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
                if pret:  # test sur le passé, avec les seules données d'avant match
                    p, _ = estimer(pa, pb)
                    reel = 0 if buts[0]>buts[1] else 1 if buts[0]==buts[1] else 2
                    bons += p.index(max(p)) == reel; total += 1
                x = {"buts": buts, "s": stats(m["id"], cache)}
                hist.setdefault(h["name"], []).append((x,0))
                hist.setdefault(a["name"], []).append((x,1))
            elif pret and quand:
                d = datetime.fromisoformat(quand.replace("Z","+00:00"))
                if not d.tzinfo: d = d.replace(tzinfo=timezone.utc)
                if maintenant - timedelta(hours=3) < d < maintenant + timedelta(days=10):
                    p, s = estimer(pa, pb, adj.get(norm(h["name"]),0), adj.get(norm(a["name"]),0))
                    e = html.escape
                    lignes += (f"<div class=m><small>{d.astimezone():%d/%m %H:%M}</small><b>{e(h['name'])} – {e(a['name'])}</b>"
                      f"<div>1 : {p[0]:.0%} · N : {p[1]:.0%} · 2 : {p[2]:.0%} · score le plus probable {s[0]}-{s[1]}</div>"
                      f"<small>Forme {pa['forme']} / {pb['forme']} · possession {pa['poss']:.0f}% / {pb['poss']:.0f}%</small></div>")
        (DIR/"cache.json").write_text(json.dumps(cache), encoding="utf-8")
        corps += f"<h2>{nom}</h2>" + (lignes or "<p>Aucun match à estimer dans les 10 jours.</p>")
    fiab = f"Test sur la saison : {bons/total:.0%} de bonnes issues sur {total} matchs." if total else ""
    page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
      "<meta http-equiv=refresh content=600><title>Analyse foot</title><style>:root{color-scheme:light dark}"
      "body{font-family:system-ui;max-width:640px;margin:auto;padding:12px}.m{border:1px solid #8886;border-radius:10px;padding:10px;margin:8px 0}"
      "b,small{display:block}</style><h1>Analyse foot</h1>"
      f"<p>Mis à jour le {datetime.now():%d/%m à %H:%M}. {fiab}</p>{corps}")
    (DIR/"analyse.html").write_text(page, encoding="utf-8")

if __name__ == "__main__":
    if os.environ.get("CI"):  # en ligne : une seule mise à jour
        actualiser()
        raise SystemExit
    premier = True
    while True:
        try:
            actualiser()
            if premier: webbrowser.open((DIR/"analyse.html").as_uri()); premier = False
        except Exception as e:
            print("Erreur :", repr(e))
        time.sleep(3*3600)
