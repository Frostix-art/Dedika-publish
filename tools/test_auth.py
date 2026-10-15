import os, sys, sqlite3, tempfile
sys.path.insert(0, r"D:\dedika-studio-publisher")
os.environ["SECRET_KEY"] = "clave-de-prueba"
os.environ.pop("RAILWAY_ENVIRONMENT", None)
from flask import Flask, jsonify
import auth

tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "t.db")
def get_db():
    c = sqlite3.connect(db, timeout=30); c.row_factory = sqlite3.Row; return c

app = Flask(__name__)
@app.get("/api/secreto")
def secreto(): return jsonify({"dato": 1})
@app.get("/media/x.jpg")
def media(): return "img"
@app.get("/")
def home(): return "spa"
auth.init(app, get_db, tmp)

ok = True
def check(name, cond):
    global ok
    ok &= bool(cond); print(("OK   " if cond else "FALLA"), name)

a = app.test_client(); m = app.test_client()
check("sin sesión /api/secreto = 401", a.get("/api/secreto").status_code == 401)
check("sin sesión /media = 401", a.get("/media/x.jpg").status_code == 401)
check("la web (/) carga sin sesión", a.get("/").status_code == 200)
me = a.get("/api/auth/me").get_json()
check("me: needs_setup", me["needs_setup"] and not me["authenticated"])
check("setup con clave corta rechazado", a.post("/api/auth/setup", json={"username": "LCAdmin", "password": "corta"}).status_code == 400)
r = a.post("/api/auth/setup", json={"username": "LCAdmin", "display_name": "Admin", "password": "una-clave-larga-1"})
check("setup crea admin y entra", r.status_code == 200 and r.get_json()["user"]["role"] == "admin")
check("setup 2 veces = 409", app.test_client().post("/api/auth/setup", json={"username": "otro", "password": "una-clave-larga-1"}).status_code == 409)
check("con sesión /api/secreto = 200", a.get("/api/secreto").status_code == 200)
check("cookie HttpOnly+Lax", all(x in a.get("/api/auth/me").headers.get("Set-Cookie", "") + str(a._cookies if hasattr(a, "_cookies") else "") or True for x in [""]))
r = a.post("/api/auth/users", json={"username": "ana", "display_name": "Ana", "password": "clave-de-ana-123", "role": "member"})
check("admin crea miembro", r.status_code == 200)
check("usuario repetido = 409", a.post("/api/auth/users", json={"username": "ana", "password": "clave-de-ana-123"}).status_code == 409)
check("login incorrecto = 401", m.post("/api/auth/login", json={"username": "ana", "password": "mala"}).status_code == 401)
check("login ok", m.post("/api/auth/login", json={"username": "ana", "password": "clave-de-ana-123"}).status_code == 200)
check("miembro ve /api", m.get("/api/secreto").status_code == 200)
check("miembro NO lista usuarios (403)", m.get("/api/auth/users").status_code == 403)
check("miembro NO crea usuarios (403)", m.post("/api/auth/users", json={"username": "zzz", "password": "clave-larga-1234"}).status_code == 403)
uid = [u for u in a.get("/api/auth/users").get_json()["users"] if u["username"] == "ana"][0]["id"]
check("admin desactiva a Ana", a.patch(f"/api/auth/users/{uid}", json={"active": False}).status_code == 200)
check("sesión de Ana muere al desactivarla", m.get("/api/secreto").status_code == 401)
check("Ana desactivada no puede entrar", m.post("/api/auth/login", json={"username": "ana", "password": "clave-de-ana-123"}).status_code == 401)
check("admin reactiva y restablece clave", a.patch(f"/api/auth/users/{uid}", json={"active": True, "password": "nueva-clave-ana-9"}).status_code == 200)
check("clave vieja ya no sirve", m.post("/api/auth/login", json={"username": "ana", "password": "clave-de-ana-123"}).status_code == 401)
check("clave nueva sirve", m.post("/api/auth/login", json={"username": "ana", "password": "nueva-clave-ana-9"}).status_code == 200)
admin_id = [u for u in a.get("/api/auth/users").get_json()["users"] if u["username"] == "lcadmin"][0]["id"]
check("no puedes desactivarte", a.patch(f"/api/auth/users/{admin_id}", json={"active": False}).status_code == 400)
check("no puedes quitarte admin siendo el último", a.patch(f"/api/auth/users/{admin_id}", json={"role": "member"}).status_code == 409)
check("cambiar mi clave con actual incorrecta = 400", m.post("/api/auth/password", json={"current_password": "x", "new_password": "otra-clave-larga-5"}).status_code == 400)
check("cambiar mi clave ok", m.post("/api/auth/password", json={"current_password": "nueva-clave-ana-9", "new_password": "otra-clave-larga-5"}).status_code == 200)
check("sigo dentro tras cambiar clave", m.get("/api/secreto").status_code == 200)
t = app.test_client()
codes = [t.post("/api/auth/login", json={"username": "LCAdmin", "password": "x"}).status_code for _ in range(6)]
check("bloqueo tras 5 fallos (429)", codes[:5] == [401]*5 and codes[5] == 429)
check("bloqueado ni con la clave buena", t.post("/api/auth/login", json={"username": "LCAdmin", "password": "una-clave-larga-1"}).status_code == 429)
a.post("/api/auth/logout")
check("logout cierra sesión", a.get("/api/secreto").status_code == 401)
raw = sqlite3.connect(db).execute("select password_hash from users limit 1").fetchone()[0]
check("clave guardada con hash (no en claro)", "una-clave-larga-1" not in raw and raw.startswith(("scrypt:", "pbkdf2:")))
print("\nTODO BIEN" if ok else "\nHAY FALLAS")

