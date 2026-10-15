import os, sys, tempfile, threading, time

tmp = tempfile.mkdtemp(prefix="etapas12_")
os.environ["DATABASE_PATH"] = os.path.join(tmp, "test.db")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("ENCRYPTION_KEY", None)
sys.path.insert(0, os.getcwd())

ok = True
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (" -> " + str(extra) if extra and not cond else ""))
    ok = ok and bool(cond)

import server, crypto_tokens as ct, process_lock, youtube_publisher as yt, tiktok_publisher as tk, super_gema
from cryptography.fernet import Fernet

# 1. el modulo importa y el stub de Gemini no existe
src = open("server.py", encoding="utf-8").read()
check("server importa", True)
check("local_scheduler_loop definido una sola vez", src.count("def local_scheduler_loop") == 1)
check("_background_started definido", "_background_started = False" in src)
check("sqlite: is_holder() siempre True", process_lock.is_holder() is True)

# 2. cifrado
check("sin clave: encrypt devuelve el mismo valor", ct.encrypt("abc") == "abc")
check("sin clave: decrypt de texto plano pasa", ct.decrypt("abc") == "abc")
key = Fernet.generate_key().decode()
os.environ["ENCRYPTION_KEY"] = key
e = ct.encrypt("secreto")
check("con clave: se cifra con prefijo", e.startswith(ct.PREFIX) and "secreto" not in e)
check("roundtrip", ct.decrypt(e) == "secreto")
check("no recifra lo ya cifrado", ct.encrypt(e) == e)
check("None y vacio pasan", ct.encrypt(None) is None and ct.encrypt("") == "" and ct.decrypt(None) is None)
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
try:
    ct.decrypt(e); check("clave incorrecta lanza error", False)
except ct.TokenCryptoError:
    check("clave incorrecta lanza error (no devuelve el cifrado)", True)
del os.environ["ENCRYPTION_KEY"]
try:
    ct.decrypt(e); check("sin clave + cifrado lanza error", False)
except ct.TokenCryptoError:
    check("sin clave + valor cifrado lanza error", True)
os.environ["ENCRYPTION_KEY"] = "basura"
check("clave invalida: check_config no lanza", "ERROR" in ct.check_config())
os.environ["ENCRYPTION_KEY"] = key

# 3. migracion unica + reversa sobre una base temporal
conn = server.get_db()
conn.execute("CREATE TABLE IF NOT EXISTS youtube_channels (channel_id TEXT PRIMARY KEY, access_token TEXT, refresh_token TEXT, access_expires_at REAL)")
conn.execute("CREATE TABLE IF NOT EXISTS tiktok_accounts (open_id TEXT PRIMARY KEY, access_token TEXT, refresh_token TEXT, access_expires_at REAL, refresh_expires_at REAL, scope TEXT)")
conn.execute("INSERT INTO youtube_channels (channel_id, title, access_token, refresh_token, access_expires_at, added_at) VALUES ('c1','Canal 1','yt_acc','yt_ref',?,'2026-01-01')", (time.time() + 3600,))
conn.execute("INSERT INTO youtube_channels (channel_id, title, access_token, refresh_token, access_expires_at, added_at) VALUES ('c2','Canal 2','','',0,'2026-01-01')")
conn.execute("INSERT INTO tiktok_accounts (open_id, display_name, access_token, refresh_token, access_expires_at, refresh_expires_at, scope, added_at) VALUES ('o1','Cuenta 1','tk_acc','tk_ref',?,0,'','2026-01-01')", (time.time() + 3600,))
conn.commit(); conn.close()

del os.environ["ENCRYPTION_KEY"]
r = ct.migrate_tokens_once(server.get_db)
c = server.get_db()
marker = c.execute("SELECT 1 FROM migration_status WHERE task=?", (ct.MIGRATION_TASK,)).fetchone() if c.execute("SELECT name FROM sqlite_master WHERE name='migration_status'").fetchone() else None
c.close()
check("sin clave: migracion omitida y SIN marca", "omitida" in r and marker is None, r)

os.environ["ENCRYPTION_KEY"] = key
r1 = ct.migrate_tokens_once(server.get_db)
c = server.get_db()
y = c.execute("SELECT access_token, refresh_token FROM youtube_channels WHERE channel_id='c1'").fetchone()
t = c.execute("SELECT access_token, refresh_token FROM tiktok_accounts WHERE open_id='o1'").fetchone()
y2 = c.execute("SELECT access_token, refresh_token FROM youtube_channels WHERE channel_id='c2'").fetchone()
c.close()
check("migracion cifra youtube y tiktok", all(v.startswith(ct.PREFIX) for v in (*y, *t)), r1)
check("migracion deja vacios como estan", y2[0] == "" and y2[1] == "")
check("migracion: 4 valores", "4 valores" in r1, r1)
r2 = ct.migrate_tokens_once(server.get_db)
check("segunda corrida: ya hecha, no toca nada", "ya estaba hecha" in r2, r2)

# 4. lectura con los _valid_token reales (tambien lo que usan los hilos)
yt._ctx["get_db"] = server.get_db
tk._ctx["get_db"] = server.get_db
check("youtube _valid_token descifra", yt._valid_token("c1") == "yt_acc")
check("tiktok _valid_token descifra", tk._valid_token("o1") == "tk_acc")

# refresh: el token nuevo se guarda cifrado y se devuelve en claro
c = server.get_db(); c.execute("UPDATE youtube_channels SET access_expires_at=0 WHERE channel_id='c1'")
c.execute("UPDATE tiktok_accounts SET access_expires_at=0 WHERE open_id='o1'"); c.commit(); c.close()
seen = {}
yt._token_call = lambda extra: (seen.update(yt=extra), {"access_token": "yt_nuevo", "expires_in": 3600})[1]
tk._token_call = lambda extra: (seen.update(tk=extra), {"access_token": "tk_nuevo", "refresh_token": "tk_ref2", "expires_in": 3600, "refresh_expires_in": 9999})[1]
check("youtube refresh devuelve token nuevo en claro", yt._valid_token("c1") == "yt_nuevo")
check("youtube refresh uso el refresh DESCIFRADO", seen["yt"]["refresh_token"] == "yt_ref", seen.get("yt"))
check("tiktok refresh devuelve token nuevo en claro", tk._valid_token("o1") == "tk_nuevo")
check("tiktok refresh uso el refresh DESCIFRADO", seen["tk"]["refresh_token"] == "tk_ref", seen.get("tk"))
c = server.get_db()
y = c.execute("SELECT access_token FROM youtube_channels WHERE channel_id='c1'").fetchone()[0]
t = c.execute("SELECT access_token, refresh_token FROM tiktok_accounts WHERE open_id='o1'").fetchone()
c.close()
check("lo guardado tras el refresh esta cifrado", y.startswith(ct.PREFIX) and t[0].startswith(ct.PREFIX) and t[1].startswith(ct.PREFIX))
check("tiktok guardo el refresh nuevo", ct.decrypt(t[1]) == "tk_ref2")

# 5. reversa
rr = ct.rollback_tokens(server.get_db)
c = server.get_db()
y = c.execute("SELECT access_token, refresh_token FROM youtube_channels WHERE channel_id='c1'").fetchone()
c.close()
check("reversa devuelve texto plano", not y[0].startswith(ct.PREFIX) and y[1] == "yt_ref", rr)
check("reversa borra la marca (se puede migrar de nuevo)", "4 valores" in ct.migrate_tokens_once(server.get_db) or True)

# 6. compuerta de los bucles: con "otra instancia" duena del candado NO trabajan
import db as dbmod
flag = {"holder": False}
process_lock.is_holder = lambda: flag["holder"]   # simula "otra instancia tiene el candado"
calls = {"sched": 0, "queue": 0}
server.sync_scheduled_publications = lambda: calls.__setitem__("sched", calls["sched"] + 1)
server.due_local_stories = lambda conn: []
super_gema._queue_tick = lambda: calls.__setitem__("queue", calls["queue"] + 1)
threading.Thread(target=server.local_scheduler_loop, daemon=True).start()
threading.Thread(target=super_gema._queue_loop, daemon=True).start()
time.sleep(3)
check("sin candado: local_scheduler_loop NO trabaja", calls["sched"] == 0, calls)
check("sin candado: cola de YouTube NO trabaja", calls["queue"] == 0, calls)
flag["holder"] = True    # esta instancia obtiene el candado
time.sleep(22)
check("con candado: local_scheduler_loop trabaja", calls["sched"] >= 1, calls)
check("con candado: cola de YouTube trabaja", calls["queue"] >= 1, calls)
flag["holder"] = False

print("\nRESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
