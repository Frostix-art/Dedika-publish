"""Saca tokens de pagina PERMANENTES y los guarda en .env (PAGE_N_TOKEN).

Uso (PowerShell), con las variables en memoria, nunca en archivos:
  $env:FB_APP_ID='...'; $env:FB_APP_SECRET='...'; $env:FB_USER_TOKEN='...'
  python tools\\get_page_token.py --list      # lista paginas y sus IDs
  python tools\\get_page_token.py 1 4         # actualiza PAGE_1 y PAGE_4
  python tools\\get_page_token.py --all       # todas las PAGE_N con ID en .env
"""
import os, re, sys, json, urllib.request, urllib.parse

ENV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
G = "https://graph.facebook.com/v21.0"
APP_ID, SECRET, USER = (os.environ.get(k, "") for k in ("FB_APP_ID", "FB_APP_SECRET", "FB_USER_TOKEN"))
if not (APP_ID and SECRET and USER):
    sys.exit("Faltan FB_APP_ID, FB_APP_SECRET o FB_USER_TOKEN en el entorno.")

def get(path, **p):
    try:
        with urllib.request.urlopen(G + path + "?" + urllib.parse.urlencode(p), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())

ex = get("/oauth/access_token", grant_type="fb_exchange_token", client_id=APP_ID,
         client_secret=SECRET, fb_exchange_token=USER)
if "access_token" not in ex:
    sys.exit("Error en el intercambio: " + str(ex.get("error", {}).get("message")))
acc = get("/me/accounts", access_token=ex["access_token"], fields="id,name,access_token", limit=100)
if "error" in acc:
    sys.exit("Error /me/accounts: " + acc["error"].get("message", ""))
pages = {p["id"]: p for p in acc["data"]}

args = sys.argv[1:]
if not args or args[0] == "--list":
    for p in pages.values():
        print(p["id"], p["name"])
    sys.exit()

txt = open(ENV, encoding="utf-8").read()
ids = {m.group(1): m.group(2).strip() for m in re.finditer(r"^PAGE_(\d+)_ID=(.+)$", txt, re.M)}
nums = list(ids) if args[0] == "--all" else args
for n in nums:
    pid = ids.get(n)
    p = pages.get(pid)
    if not p:
        print(f"PAGE_{n}: ID {pid} no aparece en /me/accounts (revisa rol de admin o permisos al generar el token)"); continue
    d = get("/debug_token", input_token=p["access_token"], access_token=APP_ID + "|" + SECRET).get("data", {})
    if d.get("is_valid") and d.get("expires_at") == 0:
        line = f"PAGE_{n}_TOKEN=" + p["access_token"]
        if re.search(rf"^PAGE_{n}_TOKEN=", txt, re.M):
            txt = re.sub(rf"^PAGE_{n}_TOKEN=.*$", lambda m: line, txt, flags=re.M)
        else:
            txt = txt.rstrip("\n") + "\n" + line + "\n"
        print(f"PAGE_{n} ({p['name']}): guardado, permanente")
    else:
        print(f"PAGE_{n} ({p['name']}): NO permanente (expires_at={d.get('expires_at')}), no se guardo")
open(ENV, "w", encoding="utf-8", newline="").write(txt)
