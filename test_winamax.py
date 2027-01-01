import urllib.request

url = "https://www.winamax.fr/paris-sportifs/"
try:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        print("OK", r.status, r.headers.get("Content-Type"))
        print(r.read(300).decode("utf-8", "replace"))
except Exception as e:
    print("ERREUR :", repr(e))
