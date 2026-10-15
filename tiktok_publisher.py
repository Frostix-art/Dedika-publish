import os
"""Modulo TikTok para Eter Publisher.

- Login Kit (OAuth): conecta una o varias cuentas de TikTok con la misma app.
- Content Posting API (video.publish): PUBLICA el video directo en la cuenta
  (Direct Post). Ya no se usa video.upload (borradores).
Las claves salen de .env (TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET,
TIKTOK_REDIRECT_URI). Los tokens se guardan en la tabla tiktok_accounts.
"""
import html
import re
import secrets
import threading
import time
from pathlib import Path

import requests
from flask import Blueprint, jsonify, request

import crypto_tokens

bp = Blueprint("tiktok", __name__)

API = "https://open.tiktokapis.com"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,user.info.profile,user.info.stats,video.list,video.publish,video.upload"
SMALL_LIMIT = 64 * 1024 * 1024   # hasta 64 MB se sube en un solo bloque
CHUNK = 20 * 1024 * 1024         # para videos mas grandes, bloques de 20 MB
VIDEO_MIME = {".mp4": "video/mp4", ".mov": "video/quicktime",
              ".webm": "video/webm", ".m4v": "video/mp4"}

_ctx = {}
_states = {}
_state_page = {}  # state -> clave de la pagina a la que se enlazara la cuenta
_jobs = {}

# Carpeta donde el usuario deja los videos pendientes de subir a TikTok.
# Se puede cambiar con TIKTOK_PENDING_DIR en el .env.
PENDING_DIR_DEFAULT = ""  # sin ruta fija: en la nube los videos vienen de Drive
PENDING_LABEL = "Carpeta de pendientes"


def init(app, get_db, base_dir, library_dir, gemini=None, pages=None):
    _ctx.update(get_db=get_db, base_dir=Path(base_dir), library_dir=Path(library_dir),
                gemini=gemini, pages=pages)
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tiktok_chat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT,
            content TEXT,
            created_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tiktok_accounts (
            open_id TEXT PRIMARY KEY,
            display_name TEXT,
            avatar_url TEXT,
            access_token TEXT,
            refresh_token TEXT,
            access_expires_at REAL,
            refresh_expires_at REAL,
            scope TEXT,
            added_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tiktok_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            open_id TEXT,
            account_name TEXT,
            library_id INTEGER,
            file_name TEXT,
            page_name TEXT,
            publish_id TEXT,
            status TEXT,
            message TEXT,
            created_at TEXT,
            finished_at TEXT
        )
    """)
    if "caption" not in [r[1] for r in conn.execute("PRAGMA table_info(tiktok_drafts)").fetchall()]:
        conn.execute("ALTER TABLE tiktok_drafts ADD COLUMN caption TEXT")
    if "source" not in [r[1] for r in conn.execute("PRAGMA table_info(tiktok_drafts)").fetchall()]:
        conn.execute("ALTER TABLE tiktok_drafts ADD COLUMN source TEXT")
    conn.commit()
    conn.close()
    app.register_blueprint(bp)
    _start_auto_refresh()


# ---------------------------------------------------------------- config
def _cfg():
    vals = {}
    try:
        text = (_ctx["base_dir"] / ".env").read_text(encoding="utf-8", errors="ignore")
        for line in text.splitlines():
            m = re.match(r"\s*(TIKTOK_[A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m:
                vals[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    for k, v in os.environ.items():  # Railway: las variables de entorno mandan
        if k.startswith('TIKTOK_') and v.strip():
            vals[k] = v.strip().strip('"').strip("'")
    return {"key": vals.get("TIKTOK_CLIENT_KEY", ""),
            "secret": vals.get("TIKTOK_CLIENT_SECRET", ""),
            "redirect": vals.get("TIKTOK_REDIRECT_URI", ""),
            "pending_dir": vals.get("TIKTOK_PENDING_DIR") or PENDING_DIR_DEFAULT}


def _token_call(extra):
    c = _cfg()
    data = {"client_key": c["key"], "client_secret": c["secret"]}
    data.update(extra)
    r = requests.post(API + "/v2/oauth/token/", data=data, timeout=30)
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError("Respuesta invalida de TikTok (HTTP %s)" % r.status_code)
    if "access_token" not in j:
        raise RuntimeError(j.get("error_description") or j.get("error") or "TikTok rechazo la solicitud")
    return j


def _save_tokens(conn, open_id, j):
    now = time.time()
    conn.execute(
        "UPDATE tiktok_accounts SET access_token=?, refresh_token=?, access_expires_at=?, "
        "refresh_expires_at=?, scope=? WHERE open_id=?",
        (crypto_tokens.encrypt(j["access_token"]), crypto_tokens.encrypt(j.get("refresh_token")),
         now + int(j.get("expires_in", 86400)),
         now + int(j.get("refresh_expires_in", 31536000)), j.get("scope"), open_id))


def _valid_token(open_id):
    conn = _ctx["get_db"]()
    try:
        row = conn.execute("SELECT * FROM tiktok_accounts WHERE open_id=?", (open_id,)).fetchone()
        if not row:
            raise RuntimeError("Esa cuenta de TikTok no esta conectada")
        if (row["access_expires_at"] or 0) - 300 > time.time():
            return crypto_tokens.decrypt(row["access_token"])
        j = _token_call({"grant_type": "refresh_token",
                         "refresh_token": crypto_tokens.decrypt(row["refresh_token"])})
        _save_tokens(conn, open_id, j)
        conn.commit()
        return j["access_token"]
    finally:
        conn.close()


# ---------------------------------------------------------------- login
def _login_url(page=None):
    """(url, error). Genera la direccion de inicio de sesion de TikTok con un state nuevo."""
    c = _cfg()
    if not c["key"] or not c["secret"] or not c["redirect"]:
        return None, "Faltan TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET / TIKTOK_REDIRECT_URI en .env"
    now = time.time()
    for s in [s for s, t in _states.items() if now - t > 600]:
        _states.pop(s, None)
    # El prefijo le dice a la pagina callback.html (GitHub Pages) a donde reenviar:
    # "cloud." -> Railway, "local." -> la PC (127.0.0.1:8000).
    state = ("cloud." if os.environ.get("DATABASE_URL", "").strip() else "local.") + secrets.token_urlsafe(16)
    _states[state] = now
    if page:
        _state_page[state] = page
    from urllib.parse import urlencode
    return AUTH_URL + "?" + urlencode({
        "client_key": c["key"], "scope": SCOPES, "response_type": "code",
        "redirect_uri": c["redirect"], "state": state}), None


@bp.get("/api/tiktok/login")
def tiktok_login():
    url, err = _login_url(request.args.get("page"))
    if err:
        return jsonify({"error": err}), 400
    return jsonify({"url": url})


def _find_chrome():
    import os
    import shutil
    cands = [os.path.join(os.environ.get(v, ""), *rest) for v, rest in (
        ("PROGRAMFILES", ("Google", "Chrome", "Application", "chrome.exe")),
        ("PROGRAMFILES(X86)", ("Google", "Chrome", "Application", "chrome.exe")),
        ("LOCALAPPDATA", ("Google", "Chrome", "Application", "chrome.exe")))]
    return next((c for c in cands if c and os.path.isfile(c)), None) or shutil.which("chrome")


@bp.post("/api/tiktok/login-chrome")
def tiktok_login_chrome():
    """Abre el inicio de sesion de TikTok en Chrome (o en el navegador predeterminado si no hay Chrome)."""
    import subprocess
    import webbrowser
    url, err = _login_url()
    if err:
        return jsonify({"error": err}), 400
    if os.environ.get("DATABASE_URL", "").strip():  # nube: el navegador de la persona abre la URL
        return jsonify({"ok": True, "browser": "tab", "url": url})
    chrome = _find_chrome()
    try:
        if chrome:
            subprocess.Popen([chrome, url])
            return jsonify({"ok": True, "browser": "chrome"})
    except OSError:
        pass
    webbrowser.open(url)
    return jsonify({"ok": True, "browser": "default"})


def _msg_page(title, text, ok=True):
    color = "#0a7d33" if ok else "#b00020"
    return ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>TikTok</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:520px;margin:12vh auto;padding:0 20px;text-align:center}"
            "h2{color:%s}a{display:inline-block;margin-top:18px;padding:10px 18px;background:#111;color:#fff;border-radius:8px;text-decoration:none}</style>"
            "</head><body><h2>%s</h2><p>%s</p><a href='/paginas'>Volver a Páginas</a></body></html>"
            % (color, html.escape(title), html.escape(text)))


@bp.get("/api/tiktok/callback")
def tiktok_callback():
    if request.args.get("error"):
        return _msg_page("No se conecto la cuenta", request.args.get("error_description") or request.args.get("error"), False), 400
    state = request.args.get("state", "")
    code = request.args.get("code", "")
    if state not in _states or not code:
        return _msg_page("Solicitud no valida", "El enlace de conexion vencio o es incorrecto. Intenta conectar de nuevo.", False), 400
    _states.pop(state, None)
    page = _state_page.pop(state, None)
    try:
        j = _token_call({"grant_type": "authorization_code", "code": code,
                         "redirect_uri": _cfg()["redirect"]})
        r = requests.get(API + "/v2/user/info/",
                         params={"fields": "open_id,union_id,avatar_url,display_name"},
                         headers={"Authorization": "Bearer " + j["access_token"]}, timeout=30)
        user = (r.json().get("data") or {}).get("user") or {}
        open_id = j.get("open_id") or user.get("open_id")
        if not open_id:
            raise RuntimeError("TikTok no devolvio el identificador de la cuenta")
        conn = _ctx["get_db"]()
        conn.execute(
            "INSERT INTO tiktok_accounts (open_id, display_name, avatar_url, added_at) VALUES (?,?,?,?) "
            "ON CONFLICT(open_id) DO UPDATE SET display_name=excluded.display_name, avatar_url=excluded.avatar_url",
            (open_id, user.get("display_name") or open_id, user.get("avatar_url"),
             time.strftime("%Y-%m-%dT%H:%M:%S")))
        _save_tokens(conn, open_id, j)
        conn.commit()
        conn.close()
        if page:
            import registro_videos
            registro_videos.enlazar_pagina(page, "tiktok_open_id", open_id)
        return _msg_page("Cuenta conectada", "Ya puedes publicar videos en %s desde Dedika Studio Publisher." % (user.get("display_name") or "tu cuenta"))
    except Exception as e:  # noqa: BLE001
        return _msg_page("No se pudo conectar", str(e), False), 500


# ---------------------------------------------------------------- cuentas
@bp.get("/api/tiktok/status")
def tiktok_status():
    c = _cfg()
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT open_id, display_name, avatar_url, refresh_expires_at, scope, added_at FROM tiktok_accounts ORDER BY added_at").fetchall()
    conn.close()
    now = time.time()
    return jsonify({
        "configured": bool(c["key"] and c["secret"] and c["redirect"]),
        "has_key": bool(c["key"]), "has_secret": bool(c["secret"]), "has_redirect": bool(c["redirect"]),
        "redirect_uri": c["redirect"],
        "accounts": [{"open_id": r["open_id"], "display_name": r["display_name"],
                      "avatar_url": r["avatar_url"], "scope": r["scope"], "added_at": r["added_at"],
                      "days_left": max(0, int(((r["refresh_expires_at"] or 0) - now) // 86400)),
                      "reconnect_needed": (r["refresh_expires_at"] or 0) < now} for r in rows]})


@bp.delete("/api/tiktok/accounts/<open_id>")
def tiktok_remove(open_id):
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM tiktok_accounts WHERE open_id=?", (open_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- biblioteca
def _resolve_path(rel):
    rel = (rel or "").replace("\\", "/")
    for base in (_ctx["library_dir"], _ctx["base_dir"], _ctx["base_dir"] / "media"):
        p = (base / rel)
        if p.is_file():
            return p
    return None


def _natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _cloud():
    return bool(os.environ.get("DATABASE_URL", "").strip())


class _DriveDir:
    """Hace las veces de 'carpeta' cuando los videos estan en Drive (nube)."""
    def __init__(self, label):
        self.label = label

    def is_dir(self):
        return True

    def __str__(self):
        return self.label

    def __bool__(self):
        return True


def _tokens(texto):
    import registro_videos as rv
    return {t for t in rv.slug(texto or "").split("-") if len(t) >= 3}


def _claves_de_cuenta(open_id):
    """Paginas del registro que corresponden a una cuenta de TikTok (por su nombre).
    Si el nombre no apunta a una sola pagina, devuelve todas."""
    import registro_videos as rv
    cfg = rv.cargar_paginas()
    if open_id:
        # Primero el enlace guardado en Paginas (tiktok_open_id): esa cuenta es de esa pagina.
        enlazadas = [c for c, cp in cfg.items() if cp.get("tiktok_open_id") == open_id]
        if len(enlazadas) == 1:
            return enlazadas, False
        conn = _ctx["get_db"]()
        acc = conn.execute("SELECT display_name FROM tiktok_accounts WHERE open_id=?", (open_id,)).fetchone()
        conn.close()
        mios = _tokens(acc["display_name"]) if acc else set()
        puntos = {}
        for clave, cp in cfg.items():
            puntos[clave] = len(mios & (_tokens(clave) | _tokens(cp.get("nombre"))))
        mejor = max(puntos.values(), default=0)
        ganadoras = [c for c, p in puntos.items() if p == mejor and p > 0]
        if len(ganadoras) == 1:
            return ganadoras, False
    return list(cfg), True


def _drive_pending(open_id=None):
    """Nube: los pendientes de TikTok son los videos de Drive (registro) de la pagina de la cuenta."""
    import registro_videos as rv
    import drive_storage
    claves, todas = _claves_de_cuenta(open_id)
    conn = _ctx["get_db"]()
    rows = conn.execute(
        "SELECT file_name, COUNT(*) n FROM tiktok_drafts WHERE source IN ('carpeta','borrador') AND status='listo' GROUP BY file_name"
    ).fetchall()
    conn.close()
    sent = {r["file_name"]: r["n"] for r in rows}
    items = []
    for clave in claves:
        for j in rv.listar(clave):
            if not j.get("drive_id") or not j.get("en_disco", True):
                continue
            name = j.get("archivo") or ""
            estado = (j.get("tiktok") or {}).get("estado")
            items.append({"file_name": name, "path": drive_storage.cached_path(j["drive_id"], name),
                          "drive_id": j["drive_id"], "clave": clave,
                          "size_mb": round((j.get("drive_size") or 0) / 1048576, 1),
                          "sent_count": max(sent.get(name, 0), 1 if estado in ("publicado", "manual") else 0)})
    items.sort(key=lambda i: (i["clave"], _natural(i["file_name"])))
    return _DriveDir("Drive: " + (", ".join(claves) if not todas else "todas las paginas")), items


def _drive_job(found):
    """Datos para que el envio descargue el original de Drive y anote el estado al terminar."""
    if found.get("drive_id"):
        return {"id": found["drive_id"], "name": found["file_name"], "clave": found["clave"]}
    return None


def _ensure_local(job, path):
    d = job.get("drive")
    if d:
        import drive_storage
        job["message"] = "Descargando de Drive..."
        return drive_storage.ensure_local(d["id"], d["name"])
    return path


def _drive_finish(job, estado):
    """Si el envio vino de Drive y salio bien: anota el estado de TikTok y borra la copia temporal."""
    d = job.get("drive")
    if not d or job.get("status") != "listo":
        return
    try:
        import registro_videos as rv
        rv.marcar(d["clave"], "tiktok", estado, archivo=d["name"])
    except Exception:  # noqa: BLE001
        pass
    try:
        import drive_storage
        drive_storage.cached_path(d["id"], d["name"]).unlink()
    except (OSError, ImportError):
        pass


def _folder_for(open_id):
    """Carpeta de videos de una cuenta (tiktok_folders.json: open_id -> ruta). Si no hay, la general."""
    default = Path(_cfg()["pending_dir"])
    if not open_id:
        return default
    try:
        m = json.loads((_ctx["base_dir"] / "tiktok_folders.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    p = m.get(open_id)
    return Path(p) if p else default


def _pending_files(open_id=None):
    """Videos que hay ahora en la carpeta de la cuenta (o la general), marcando los que ya se enviaron."""
    if _cloud():
        return _drive_pending(open_id)
    d = _folder_for(open_id)
    if str(d) in ("", ".") or not d.is_dir():  # sin carpeta configurada: no hay lista local
        return d, []
    conn = _ctx["get_db"]()
    if open_id:
        rows = conn.execute(
            "SELECT file_name, COUNT(*) n FROM tiktok_drafts WHERE source='carpeta' AND status='listo' AND open_id=? GROUP BY file_name",
            (open_id,)).fetchall()
    else:
        rows = conn.execute(
            "SELECT file_name, COUNT(*) n FROM tiktok_drafts WHERE source='carpeta' AND status='listo' GROUP BY file_name").fetchall()
    sent = {r["file_name"]: r["n"] for r in rows}
    conn.close()
    items = []
    for p in sorted((p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_MIME),
                    key=lambda p: _natural(p.name)):
        items.append({"file_name": p.name, "path": p, "size_mb": round(p.stat().st_size / 1048576, 1),
                      "sent_count": sent.get(p.name, 0)})
    return d, items


@bp.get("/api/tiktok/pending")
def tiktok_pending():
    d, items = _pending_files(request.args.get("open_id") or None)
    return jsonify({"dir": str(d), "exists": d.is_dir(),
                    "items": [{k: v for k, v in i.items() if k != "path"} for i in items]})


@bp.get("/api/tiktok/library")
def tiktok_library():
    conn = _ctx["get_db"]()
    rows = conn.execute(
        "SELECT id, page_name, file_name, relative_path, description, status, added_at FROM media_library "
        "WHERE media_type='video' ORDER BY id DESC LIMIT 400").fetchall()
    sent = {}
    for d in conn.execute("SELECT library_id, COUNT(*) n FROM tiktok_drafts WHERE status='listo' GROUP BY library_id").fetchall():
        sent[d["library_id"]] = d["n"]
    conn.close()
    out = []
    for r in rows:
        item = dict(r)
        if (r["relative_path"] or "").startswith("drive:"):
            item["exists"] = True  # vive en Drive; se descarga al enviar
            item["size_mb"] = None
        else:
            p = _resolve_path(r["relative_path"])
            item["exists"] = bool(p)
            item["size_mb"] = round(p.stat().st_size / 1048576, 1) if p else None
        item["sent_count"] = sent.get(r["id"], 0)
        out.append(item)
    return jsonify({"videos": out})


@bp.get("/api/tiktok/media/<int:lib_id>")
def tiktok_media(lib_id):
    from flask import send_file
    conn = _ctx["get_db"]()
    row = conn.execute("SELECT relative_path, file_name FROM media_library WHERE id=?", (lib_id,)).fetchone()
    conn.close()
    if row and (row["relative_path"] or "").startswith("drive:"):
        import drive_storage
        p = drive_storage.ensure_local(row["relative_path"][len("drive:"):], row["file_name"])
    else:
        p = _resolve_path(row["relative_path"]) if row else None
    if not p:
        return jsonify({"error": "Archivo no encontrado"}), 404
    return send_file(p, mimetype=VIDEO_MIME.get(p.suffix.lower(), "video/mp4"), conditional=True)


@bp.get("/api/tiktok/history")
def tiktok_history():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT * FROM tiktok_drafts ORDER BY id DESC LIMIT 60").fetchall()
    conn.close()
    return jsonify({"items": [dict(r) for r in rows]})


@bp.delete("/api/tiktok/history/<int:draft_id>")
def tiktok_history_delete(draft_id):
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM tiktok_drafts WHERE id=?", (draft_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- subida
def _worker(job_id, open_id, path, caption="", opts=None):
    _worker_inner(job_id, open_id, path, caption, opts)
    job = _jobs[job_id]
    _drive_finish(job, "publicado")
    try:
        conn = _ctx["get_db"]()
        conn.execute(
            "UPDATE tiktok_drafts SET publish_id=?, status=?, message=?, finished_at=? WHERE id=?",
            (job.get("publish_id"), "listo" if job.get("status") == "listo" else "error",
             job.get("message"), time.strftime("%Y-%m-%dT%H:%M:%S"), job.get("draft_id")))
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001
        pass


PRIVACY_LABEL = {"PUBLIC_TO_EVERYONE": "publico", "MUTUAL_FOLLOW_FRIENDS": "solo amigos",
                 "FOLLOWER_OF_CREATOR": "solo seguidores", "SELF_ONLY": "solo yo (privado)"}


def _post_json(url, token, body, what):
    r = requests.post(url, headers={"Authorization": "Bearer " + token,
                                    "Content-Type": "application/json; charset=UTF-8"},
                      json=body, timeout=60)
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError("Respuesta invalida de TikTok al %s (HTTP %s)" % (what, r.status_code))
    err = j.get("error") or {}
    if err.get("code") != "ok":
        code = err.get("code") or "error"
        msg = err.get("message") or ""
        if code == "scope_not_authorized":
            msg = ("la cuenta no dio permiso para publicar directo (video.publish). Quita la cuenta y "
                   "vuelve a conectarla; y en TikTok for Developers activa Direct Post en Content Posting API")
        elif code == "unaudited_client_can_only_post_to_private_accounts":
            msg = ("la app aun no esta auditada: en sandbox solo puede publicar a una cuenta privada "
                   "(pon eter_kpop en privado mientras pruebas) y con privacidad 'solo yo'")
        raise RuntimeError("%s: %s" % (code, msg))
    return j


def _worker_inner(job_id, open_id, path, caption="", opts=None):
    """PUBLICA el video directamente en la cuenta (Direct Post), sin pasar por borradores.

    Con opts (formulario compatible con TikTok) usa exactamente lo que el usuario eligio.
    Sin opts (modo Gema) elige la visibilidad automaticamente."""
    job = _jobs[job_id]
    try:
        path = _ensure_local(job, path)
        size = path.stat().st_size
        job["size_mb"] = round(size / 1048576, 1)
        if size < 1024:
            raise RuntimeError("El archivo esta vacio o es demasiado pequeno")
        token = _valid_token(open_id)
        if size <= SMALL_LIMIT:
            chunk, total = size, 1
        else:
            chunk, total = CHUNK, size // CHUNK
        job.update(status="iniciando", message="Consultando a TikTok que puede publicar esta cuenta...")
        info = _post_json(API + "/v2/post/publish/creator_info/query/", token, {}, "consultar la cuenta")
        cdata = info.get("data") or {}
        options = cdata.get("privacy_level_options") or ["SELF_ONLY"]
        if opts:
            privacy = opts.get("privacy_level")
            if privacy not in options:
                raise RuntimeError("La visibilidad elegida ya no esta disponible para esta cuenta. Vuelve a elegirla.")
            maxd = cdata.get("max_video_post_duration_sec")
            job["max_duration"] = maxd
        else:
            privacy = "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in options else options[0]
        job.update(message="Pidiendo permiso para publicar (%s)..." % PRIVACY_LABEL.get(privacy, privacy))

        def _init(priv):
            post_info = {"title": (caption or "")[:2200], "privacy_level": priv,
                         "disable_duet": False, "disable_comment": False, "disable_stitch": False}
            if opts:
                post_info.update(
                    disable_comment=bool(opts.get("disable_comment")),
                    disable_duet=bool(opts.get("disable_duet")),
                    disable_stitch=bool(opts.get("disable_stitch")),
                    brand_content_toggle=bool(opts.get("brand_content")),
                    brand_organic_toggle=bool(opts.get("brand_organic")))
            return _post_json(API + "/v2/post/publish/video/init/", token, {
                "post_info": post_info,
                "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                                "chunk_size": chunk, "total_chunk_count": total}}, "iniciar la publicacion")
        try:
            j = _init(privacy)
        except RuntimeError as e:
            if not opts and privacy != "SELF_ONLY" and "unaudited_client" in str(e):
                privacy = "SELF_ONLY"
                job.update(message="App sin auditar: reintentando con visibilidad 'solo yo'...")
                j = _init(privacy)
            else:
                raise
        job["privacy"] = privacy
        publish_id = j["data"]["publish_id"]
        upload_url = j["data"]["upload_url"]
        job.update(publish_id=publish_id, status="subiendo", message="Subiendo el video...")
        mime = VIDEO_MIME.get(path.suffix.lower(), "video/mp4")
        with open(path, "rb") as f:
            for i in range(total):
                start = i * chunk
                end = size - 1 if i == total - 1 else start + chunk - 1
                f.seek(start)
                data = f.read(end - start + 1)
                pr = requests.put(upload_url, data=data, timeout=900, headers={
                    "Content-Type": mime,
                    "Content-Range": "bytes %d-%d/%d" % (start, end, size)})
                if pr.status_code not in (200, 201, 206):
                    raise RuntimeError("Fallo la subida (HTTP %s): %s" % (pr.status_code, pr.text[:200]))
                job["progress"] = int((i + 1) / total * 100)
        job.update(status="procesando", message="Video enviado. TikTok lo esta publicando...")
        label = PRIVACY_LABEL.get(privacy, privacy)
        for _ in range(40):
            time.sleep(3)
            sr = requests.post(
                API + "/v2/post/publish/status/fetch/",
                headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8"},
                json={"publish_id": publish_id}, timeout=30)
            try:
                sdata = sr.json().get("data") or {}
            except ValueError:
                sdata = {}
            st = sdata.get("status")
            job["tiktok_status"] = st
            if st == "PUBLISH_COMPLETE":
                job["post_ids"] = sdata.get("publicaly_available_post_id") or []
                job.update(status="listo", message="Publicado en TikTok (visibilidad: %s)." % label)
                return
            if st == "FAILED":
                reason = (sr.json().get("data") or {}).get("fail_reason")
                raise RuntimeError("TikTok no pudo publicar el video (%s)" % reason)
        job.update(status="listo", message="Enviado a TikTok (visibilidad: %s); sigue procesando, revisa tu perfil en un minuto." % label)
    except Exception as e:  # noqa: BLE001
        job.update(status="error", message=str(e))


def _parse_post(body):
    """Valida los ajustes elegidos en el formulario. Devuelve (opts, error); opts=None si no vienen."""
    p = body.get("post")
    if not isinstance(p, dict):
        return None, None
    privacy = p.get("privacy_level")
    if privacy not in PRIVACY_LABEL:
        return None, "Elige la visibilidad del video antes de publicar."
    brand_content = bool(p.get("brand_content"))
    brand_organic = bool(p.get("brand_organic"))
    if p.get("commercial") and not (brand_content or brand_organic):
        return None, "Marcaste contenido comercial: elige 'Tu marca' o 'Contenido de marca'."
    if not p.get("commercial"):
        brand_content = brand_organic = False
    if brand_content and privacy == "SELF_ONLY":
        return None, "El contenido de marca no puede ser privado."
    return {"privacy_level": privacy, "disable_comment": bool(p.get("disable_comment")),
            "disable_duet": bool(p.get("disable_duet")), "disable_stitch": bool(p.get("disable_stitch")),
            "brand_content": brand_content, "brand_organic": brand_organic}, None


@bp.get("/api/tiktok/creator-info")
def tiktok_creator_info():
    open_id = request.args.get("open_id", "")
    try:
        token = _valid_token(open_id)
        j = _post_json(API + "/v2/post/publish/creator_info/query/", token, {}, "consultar la cuenta")
        return jsonify({"ok": True, "info": j.get("data") or {}})
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(e)}), 400


@bp.get("/api/tiktok/pending-media/<path:name>")
def tiktok_pending_media(name):
    from flask import send_file
    d, items = _pending_files(request.args.get("open_id") or None)
    wanted = Path(name).name.lower()
    found = next((i for i in items if i["file_name"].lower() == wanted), None)
    if not found:
        return jsonify({"error": "Archivo no encontrado"}), 404
    if found.get("drive_id"):
        import drive_storage
        found["path"] = drive_storage.ensure_local(found["drive_id"], found["file_name"])
    return send_file(found["path"], mimetype=VIDEO_MIME.get(found["path"].suffix.lower(), "video/mp4"), conditional=True)


@bp.post("/api/tiktok/upload-draft")
def tiktok_upload_draft():
    body = request.get_json(silent=True) or {}
    open_id = body.get("open_id")
    folder_file = body.get("folder_file")
    opts, perr = _parse_post(body)
    if perr:
        return jsonify({"error": perr}), 400
    if open_id and folder_file:
        d, items = _pending_files(open_id)
        wanted = Path(str(folder_file)).name
        found = next((i for i in items if i["file_name"].lower() == wanted.lower()), None)
        if not found:
            return jsonify({"error": "No encontre ese video en la carpeta de pendientes: %s" % wanted}), 404
        conn = _ctx["get_db"]()
        acc = conn.execute("SELECT display_name FROM tiktok_accounts WHERE open_id=?", (open_id,)).fetchone()
        cur = conn.execute(
            "INSERT INTO tiktok_drafts (open_id, account_name, library_id, file_name, page_name, status, message, created_at, caption, source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (open_id, acc["display_name"] if acc else open_id, None, found["file_name"], PENDING_LABEL,
             "enviando", "Preparando...", time.strftime("%Y-%m-%dT%H:%M:%S"), (body.get("caption") or "")[:2200], "carpeta"))
        draft_id = cur.lastrowid
        conn.commit()
        conn.close()
        job_id = secrets.token_hex(6)
        _jobs[job_id] = {"status": "iniciando", "progress": 0, "message": "Preparando...",
                         "file": found["file_name"], "publish_id": None, "draft_id": draft_id}
        if _drive_job(found):
            _jobs[job_id]["drive"] = _drive_job(found)
        threading.Thread(target=_worker, args=(job_id, open_id, found["path"], body.get("caption") or "", opts), daemon=True).start()
        return jsonify({"job_id": job_id, "draft_id": draft_id})
    lib_id = body.get("library_id")
    if not open_id or not lib_id:
        return jsonify({"error": "Falta elegir la cuenta y el video"}), 400
    conn = _ctx["get_db"]()
    row = conn.execute("SELECT file_name, page_name, relative_path FROM media_library WHERE id=?", (lib_id,)).fetchone()
    acc = conn.execute("SELECT display_name FROM tiktok_accounts WHERE open_id=?", (open_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "No encontre ese video en la biblioteca"}), 404
    drive_ref = None
    rel = row["relative_path"] or ""
    if rel.startswith("drive:"):  # video en Drive: se descarga en el envio
        import drive_storage
        import registro_videos as rv
        path = drive_storage.cached_path(rel[len("drive:"):], row["file_name"])
        drive_ref = {"id": rel[len("drive:"):], "name": row["file_name"],
                     "clave": rv._clave_pagina(rv.RAIZ, row["page_name"])}
    else:
        path = _resolve_path(rel)
    if not path:
        conn.close()
        return jsonify({"error": "El archivo no existe en disco: %s" % row["relative_path"]}), 404
    cur = conn.execute(
        "INSERT INTO tiktok_drafts (open_id, account_name, library_id, file_name, page_name, status, message, created_at, caption) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (open_id, acc["display_name"] if acc else open_id, lib_id, row["file_name"], row["page_name"],
         "enviando", "Preparando...", time.strftime("%Y-%m-%dT%H:%M:%S"), (body.get("caption") or "")[:2200]))
    draft_id = cur.lastrowid
    conn.commit()
    conn.close()
    job_id = secrets.token_hex(6)
    _jobs[job_id] = {"status": "iniciando", "progress": 0, "message": "Preparando...",
                     "file": row["file_name"], "publish_id": None, "draft_id": draft_id}
    if drive_ref:
        _jobs[job_id]["drive"] = drive_ref
    threading.Thread(target=_worker, args=(job_id, open_id, path, body.get("caption") or "", opts), daemon=True).start()
    return jsonify({"job_id": job_id, "draft_id": draft_id})


@bp.get("/api/tiktok/jobs/<job_id>")
def tiktok_job(job_id):
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"error": "Trabajo no encontrado"}), 404
    return jsonify(job)


# ---------------------------------------------------------------- Gema (TikTok)
# ---------------------------------------------------------------- borradores (bandeja de TikTok)
SENT_DIR_NAME = "subidos"   # subcarpeta (dentro de la carpeta de la cuenta) a donde se mueve cada video ya enviado


def _move_sent(path):
    """Mueve el video ya cargado a <su carpeta>/subidos. Devuelve la ruta nueva o None si no pudo."""
    import shutil
    try:
        dest_dir = path.parent / SENT_DIR_NAME
        dest_dir.mkdir(exist_ok=True)
        dest = dest_dir / path.name
        n = 1
        while dest.exists():
            dest = dest_dir / ("%s (%d)%s" % (path.stem, n, path.suffix))
            n += 1
        shutil.move(str(path), str(dest))
        return dest
    except OSError:
        return None


def _inbox_inner(job_id, open_id, path):
    """Envia el video como BORRADOR a la bandeja de la cuenta (video.upload). La app no publica:
    el usuario lo abre en el celular, elige visibilidad y publica."""
    job = _jobs[job_id]
    try:
        path = _ensure_local(job, path)
        size = path.stat().st_size
        job["size_mb"] = round(size / 1048576, 1)
        if size < 1024:
            raise RuntimeError("El archivo esta vacio o es demasiado pequeno")
        token = _valid_token(open_id)
        chunk, total = (size, 1) if size <= SMALL_LIMIT else (CHUNK, size // CHUNK)
        job.update(status="iniciando", message="Pidiendo permiso a TikTok para enviar el borrador...")
        try:
            j = _post_json(API + "/v2/post/publish/inbox/video/init/", token, {
                "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                                "chunk_size": chunk, "total_chunk_count": total}}, "iniciar el envio")
        except RuntimeError as e:
            if "scope_not_authorized" in str(e):
                raise RuntimeError("la cuenta no dio el permiso video.upload. Toca 'Iniciar sesion' otra vez "
                                   "para volver a autorizarla.")
            raise
        publish_id = j["data"]["publish_id"]
        upload_url = j["data"]["upload_url"]
        job.update(publish_id=publish_id, status="subiendo", message="Subiendo el video...")
        mime = VIDEO_MIME.get(path.suffix.lower(), "video/mp4")
        with open(path, "rb") as f:
            for i in range(total):
                start = i * chunk
                end = size - 1 if i == total - 1 else start + chunk - 1
                f.seek(start)
                data = f.read(end - start + 1)
                pr = requests.put(upload_url, data=data, timeout=900, headers={
                    "Content-Type": mime,
                    "Content-Range": "bytes %d-%d/%d" % (start, end, size)})
                if pr.status_code not in (200, 201, 206):
                    raise RuntimeError("Fallo la subida (HTTP %s): %s" % (pr.status_code, pr.text[:200]))
                job["progress"] = int((i + 1) / total * 100)
        job.update(status="procesando", message="Video cargado. Esperando a que TikTok lo deje en la bandeja...")
        confirmed = False
        for _ in range(30):
            time.sleep(3)
            sr = requests.post(
                API + "/v2/post/publish/status/fetch/",
                headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8"},
                json={"publish_id": publish_id}, timeout=30)
            try:
                sdata = sr.json().get("data") or {}
            except ValueError:
                sdata = {}
            st = sdata.get("status")
            job["tiktok_status"] = st
            if st in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
                confirmed = True
                break
            if st == "FAILED":
                raise RuntimeError("TikTok no pudo recibir el video (%s)" % sdata.get("fail_reason"))
        if job.get("drive"):
            moved = None
            where = "Anotado en el registro de videos (el original sigue en Drive)."
        else:
            moved = _move_sent(path)
            where = ("Movido a la subcarpeta '%s'." % SENT_DIR_NAME) if moved else \
                    "No pude moverlo de la carpeta (revisa que no este abierto en otro programa)."
        if confirmed:
            job.update(status="listo", moved=bool(moved),
                       message="Borrador en tu bandeja de TikTok: abre la app en el celular y publicalo. " + where)
        else:
            job.update(status="listo", moved=bool(moved),
                       message="Video cargado; TikTok sigue procesandolo. Revisa la bandeja en un minuto. " + where)
    except Exception as e:  # noqa: BLE001
        job.update(status="error", message=str(e))


def _inbox_worker(job_id, open_id, path):
    _inbox_inner(job_id, open_id, path)
    job = _jobs[job_id]
    _drive_finish(job, "manual")  # el borrador queda en la bandeja; la persona lo publica desde el celular
    try:
        conn = _ctx["get_db"]()
        conn.execute(
            "UPDATE tiktok_drafts SET publish_id=?, status=?, message=?, finished_at=? WHERE id=?",
            (job.get("publish_id"), "listo" if job.get("status") == "listo" else "error",
             job.get("message"), time.strftime("%Y-%m-%dT%H:%M:%S"), job.get("draft_id")))
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001
        pass


@bp.post("/api/tiktok/inbox/send")
def tiktok_inbox_send():
    body = request.get_json(silent=True) or {}
    open_id = body.get("open_id")
    folder_file = body.get("folder_file")
    if not open_id or not folder_file:
        return jsonify({"error": "Falta elegir la cuenta y el video"}), 400
    d, items = _pending_files(open_id)
    wanted = Path(str(folder_file)).name
    found = next((i for i in items if i["file_name"].lower() == wanted.lower()), None)
    if not found:
        return jsonify({"error": "No encontre ese video en la carpeta de la cuenta: %s" % wanted}), 404
    conn = _ctx["get_db"]()
    acc = conn.execute("SELECT display_name FROM tiktok_accounts WHERE open_id=?", (open_id,)).fetchone()
    cur = conn.execute(
        "INSERT INTO tiktok_drafts (open_id, account_name, library_id, file_name, page_name, status, message, created_at, caption, source) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (open_id, acc["display_name"] if acc else open_id, None, found["file_name"], "Borrador",
         "enviando", "Preparando...", time.strftime("%Y-%m-%dT%H:%M:%S"), "", "borrador"))
    draft_id = cur.lastrowid
    conn.commit()
    conn.close()
    job_id = secrets.token_hex(6)
    _jobs[job_id] = {"status": "iniciando", "progress": 0, "message": "Preparando...",
                     "file": found["file_name"], "publish_id": None, "draft_id": draft_id}
    if _drive_job(found):
        _jobs[job_id]["drive"] = _drive_job(found)
    threading.Thread(target=_inbox_worker, args=(job_id, open_id, found["path"]), daemon=True).start()
    return jsonify({"job_id": job_id, "draft_id": draft_id})


@bp.post("/api/tiktok/folders")
def tiktok_set_folder():
    """Guarda la carpeta de videos de una cuenta en tiktok_folders.json."""
    body = request.get_json(silent=True) or {}
    open_id = body.get("open_id")
    path = (body.get("path") or "").strip().strip('"')
    if not open_id:
        return jsonify({"error": "Falta la cuenta"}), 400
    if not path or not Path(path).is_dir():
        return jsonify({"error": "Esa carpeta no existe: %s" % path}), 400
    f = _ctx["base_dir"] / "tiktok_folders.json"
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    m[open_id] = str(Path(path))
    f.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"ok": True, "path": m[open_id]})


@bp.post("/api/tiktok/pick-folder")
def tiktok_pick_folder():
    """Abre el selector de carpetas de Windows (la app corre en tu propia PC) y devuelve la ruta elegida."""
    if os.environ.get("DATABASE_URL", "").strip():
        return jsonify({"error": "En la nube no hay carpetas de tu PC: los videos se toman de Drive."}), 501
    import subprocess
    import sys
    code = ("import tkinter as tk\nfrom tkinter import filedialog\n"
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "p=filedialog.askdirectory(title='Carpeta de videos de esta cuenta')\n"
            "print(p or '')\n")
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"
    try:
        out = subprocess.run([exe, "-c", code], capture_output=True, text=True, timeout=300,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify({"error": "No pude abrir el selector de carpetas: %s" % e}), 500
    return jsonify({"path": (out.stdout or "").strip().replace("/", "\\")})


import json
import unicodedata
from datetime import datetime
import reloj


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


GEMA_PROMPT = """Te llamas Gema. Eres la asistente de "Eter Music Publisher" en su pantalla de TIKTOK. Respondes siempre en \
español, breve y directa. Aquí tu trabajo es SOLO publicar en TikTok: tomar videos de la biblioteca o de la carpeta de \
pendientes y PUBLICARLOS de verdad en una cuenta de TikTok conectada (publicación directa, NO borradores). La app está \
en sandbox de pruebas, así que TikTok puede limitar la visibilidad a "solo yo" hasta que la app sea auditada; eso lo \
resuelve la app, tú no lo menciones salvo que te pregunten. No programas fechas ni publicas en Facebook desde aquí: \
para eso existe Gema en la pantalla principal.

Esto es lo que ves ahora mismo (solo lectura):
{context}

Reglas:
- Reconoce las páginas por su nombre: los videos de la biblioteca pertenecen a una página de Facebook. Si el usuario \
dice "los videos de Dedika Studio" o "lo de Cine Express", usa SOLO los videos listados bajo esa página.
- La cuenta de TikTok destino debe ser una de las CUENTAS DE TIKTOK CONECTADAS, con su nombre exacto. Si hay una sola \
cuenta y el usuario no nombra otra, úsala y dilo. Si hay varias y no dice cuál, pregúntale primero. Si no hay ninguna \
conectada, dile que conecte una con el botón "Conectar cuenta".
- Solo puedes usar videos con el "id" listado arriba. Nunca inventes un id. Si la página pedida no tiene videos \
disponibles, dilo claro. Por defecto no repitas videos que ya se enviaron a TikTok, salvo que el usuario lo pida.
- Tú NO publicas nada: solo propones. La app publica cuando el usuario confirma con un botón. Nunca digas que ya \
publicaste o que ya se envió.
- Cuando el usuario pida publicar/enviar/mandar videos, responde con 1-3 líneas diciendo qué página y qué cuenta, \
y al final, en su propio bloque, esto (sin texto extra dentro):

<TIKTOK_PLAN>
[{"media_id": 12, "pagina": "Nombre exacto de la página", "cuenta": "Nombre exacto de la cuenta de TikTok", "description": "texto para TikTok"}]
</TIKTOK_PLAN>

  - Para videos de la CARPETA DE PENDIENTES no hay "media_id" ni página: usa "archivo" con el nombre exacto, por ejemplo \
{"archivo": "1006-1.mp4", "cuenta": "Nombre exacto de la cuenta", "description": "texto"}. Puedes mezclar ambos tipos en un plan.
  - La CARPETA DE PENDIENTES es donde el usuario deja lo que quiere subir a TikTok. Cuando diga "los pendientes", "lo de \
la carpeta", "sube lo que falte" o "qué hay pendiente", usa esa carpeta: dile cuántos hay SIN ENVIAR y propón enviarlos \
todos en orden (el orden de la lista), salvo que pida solo algunos. No repitas los que ya dicen "ya enviado" a menos que \
lo pida. Si no hay ninguno sin enviar, dilo.

  - "description" es el texto que el usuario pegará en TikTok (máximo 2200 caracteres). Puedes mejorarlo o poner \
hashtags si lo pide; si no, usa el texto guardado del video.
  - Máximo 10 videos por plan salvo que el usuario pida más.
- Si el usuario solo pregunta algo (qué videos hay, cuántos faltan, redactar un texto), responde sin bloque <TIKTOK_PLAN>.
"""


def _gema_videos(conn):
    rows = conn.execute(
        "SELECT id, page_name, file_name, relative_path, description FROM media_library "
        "WHERE media_type='video' ORDER BY id DESC LIMIT 600").fetchall()
    sent = {d["library_id"]: d["n"] for d in conn.execute(
        "SELECT library_id, COUNT(*) n FROM tiktok_drafts WHERE status='listo' GROUP BY library_id").fetchall()}
    out = []
    for r in rows:
        if _resolve_path(r["relative_path"]):
            out.append({"id": r["id"], "page_name": r["page_name"] or "", "file_name": r["file_name"],
                        "description": r["description"] or "", "sent": sent.get(r["id"], 0)})
    return out


def _gema_context():
    conn = _ctx["get_db"]()
    accs = conn.execute("SELECT display_name, refresh_expires_at FROM tiktok_accounts ORDER BY added_at").fetchall()
    videos = _gema_videos(conn)
    recent = conn.execute(
        "SELECT file_name, account_name, created_at FROM tiktok_drafts WHERE status='listo' ORDER BY id DESC LIMIT 15").fetchall()
    conn.close()
    now = time.time()
    lines = ["Fecha y hora actuales: " + reloj.texto() + ". " + reloj.REGLA_GEMA]
    lines.append("CUENTAS DE TIKTOK CONECTADAS:")
    if accs:
        for a in accs:
            lines.append('- "%s"%s' % (a["display_name"], " (necesita reconectarse)" if (a["refresh_expires_at"] or 0) < now else ""))
    else:
        lines.append("- ninguna")
    fb = []
    try:
        fb = [a["name"] for a in (_ctx["pages"]() if _ctx.get("pages") else []) if a.get("name")]
    except Exception:  # noqa: BLE001
        pass
    if fb:
        lines.append("PÁGINAS DE FACEBOOK CONFIGURADAS: " + ", ".join(fb))
    by_page = {}
    for v in videos:
        by_page.setdefault(v["page_name"] or "sin página", []).append(v)
    lines.append("VIDEOS DE LA BIBLIOTECA, por página (solo los que existen en esta PC):")
    for page in sorted(by_page):
        items = by_page[page]
        free = [v for v in items if not v["sent"]]
        lines.append("=== Página: %s | %d videos, %d aún sin enviar a TikTok ===" % (page, len(items), len(free)))
        for v in free[:40]:
            lines.append("  id=%d | archivo=%s | texto=%s" % (v["id"], v["file_name"], v["description"][:110].replace("\n", " ")))
        if len(free) > 40:
            lines.append("  (y %d más sin listar)" % (len(free) - 40))
    if not by_page:
        lines.append("(la biblioteca no tiene videos)")
    pdir, pend = _pending_files()
    lines.append("CARPETA DE PENDIENTES PARA TIKTOK (%s):" % pdir)
    if not pdir.is_dir():
        lines.append("  (la carpeta no existe o no se puede leer)")
    else:
        free = [p for p in pend if not p["sent_count"]]
        done = [p for p in pend if p["sent_count"]]
        lines.append("  %d video(s) sin enviar, %d ya enviados" % (len(free), len(done)))
        for p in free:
            lines.append("  archivo=%s | %s MB | SIN ENVIAR" % (p["file_name"], p["size_mb"]))
        for p in done:
            lines.append("  archivo=%s | %s MB | ya enviado %d vez/veces" % (p["file_name"], p["size_mb"], p["sent_count"]))
    if recent:
        lines.append("YA ENVIADOS A TIKTOK (recientes):")
        for d in recent:
            lines.append("  %s -> %s (%s)" % (d["file_name"], d["account_name"], (d["created_at"] or "")[:10]))
    return "\n".join(lines)


def _gema_check_plan(plan):
    """Valida el plan de Gema contra la biblioteca y las cuentas reales."""
    if not isinstance(plan, list) or not plan:
        return None, None
    conn = _ctx["get_db"]()
    accs = [dict(a) for a in conn.execute("SELECT open_id, display_name FROM tiktok_accounts").fetchall()]
    videos = {v["id"]: v for v in _gema_videos(conn)}
    conn.close()
    _pd, pend_items = _pending_files()
    pending = {p["file_name"].lower(): p for p in pend_items}
    problems, out, seen = [], [], set()
    for item in plan[:30]:
        want = _norm(item.get("cuenta")) if isinstance(item, dict) else ""
        acc = next((a for a in accs if _norm(a["display_name"]) == want), None) if want else None
        if not acc and len(accs) == 1:
            acc = accs[0]
        if isinstance(item, dict) and item.get("archivo"):
            fname = Path(str(item["archivo"])).name
            p = pending.get(fname.lower())
            if not p:
                problems.append("«%s» no está en la carpeta de pendientes" % fname)
                continue
            if not acc:
                problems.append("no reconoci la cuenta de TikTok «%s»" % (item.get("cuenta") or ""))
                continue
            if ("f:" + p["file_name"]) in seen:
                continue
            seen.add("f:" + p["file_name"])
            out.append({"media_id": None, "folder_file": p["file_name"], "file_name": p["file_name"],
                        "page_name": PENDING_LABEL, "cuenta": acc["display_name"], "open_id": acc["open_id"],
                        "description": (item.get("description") or "")[:2200]})
            continue
        try:
            mid = int(item.get("media_id"))
        except (TypeError, ValueError, AttributeError):
            problems.append("un elemento del plan no trae un id valido")
            continue
        v = videos.get(mid)
        if not v:
            problems.append("el id %s no existe en la biblioteca de esta PC" % mid)
            continue
        if mid in seen:
            continue
        seen.add(mid)
        if not acc:
            problems.append("no reconoci la cuenta de TikTok «%s»" % (item.get("cuenta") or ""))
            continue
        pag = item.get("pagina")
        if pag and _norm(pag) != _norm(v["page_name"]):
            problems.append("el id %s es de la página «%s», no de «%s»" % (mid, v["page_name"], pag))
            continue
        out.append({"media_id": mid, "file_name": v["file_name"], "page_name": v["page_name"],
                    "cuenta": acc["display_name"], "open_id": acc["open_id"],
                    "description": (item.get("description") or v["description"] or "")[:2200]})
    if problems:
        return None, ("⚠ Cancelé el plan porque no cuadra: " + "; ".join(problems)
                      + ". No se envió nada. Dime de nuevo qué página y qué cuenta quieres.")
    return out, None


def _gema_history(limit=20):
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT role, content FROM tiktok_chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


@bp.get("/api/tiktok/assistant/history")
def tiktok_gema_history():
    return jsonify({"items": _gema_history(40)})


@bp.post("/api/tiktok/assistant/clear")
def tiktok_gema_clear():
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM tiktok_chat")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@bp.post("/api/tiktok/assistant/chat")
def tiktok_gema_chat():
    message = ((request.get_json(force=True, silent=True) or {}).get("message") or "").strip()
    if not message:
        return jsonify({"ok": False, "message": "Mensaje vacio."}), 400
    if not _ctx.get("gemini"):
        return jsonify({"ok": False, "message": "Gema no esta disponible en este servidor."}), 500
    prompt = GEMA_PROMPT.replace("{context}", _gema_context())
    text, error = _ctx["gemini"](prompt, message, history=_gema_history())
    if error:
        return jsonify({"ok": False, "message": error}), 502
    reply, plan = text, None
    m = re.search(r"<TIKTOK_PLAN>(.*?)</TIKTOK_PLAN>", text, re.DOTALL)
    if m:
        reply = (text[:m.start()] + text[m.end():]).strip()
        try:
            plan, warning = _gema_check_plan(json.loads(m.group(1).strip()))
            if warning:
                reply = (reply + "\n\n" + warning).strip()
        except json.JSONDecodeError:
            plan = None
    conn = _ctx["get_db"]()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute("INSERT INTO tiktok_chat (role, content, created_at) VALUES ('user', ?, ?)", (message, now))
    conn.execute("INSERT INTO tiktok_chat (role, content, created_at) VALUES ('model', ?, ?)", (reply, now))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "reply": reply, "plan": plan})


# ---------------------------------------------------------------- analisis
def _stats_db():
    conn = _ctx["get_db"]()
    conn.execute("""CREATE TABLE IF NOT EXISTS tiktok_stats (
        open_id TEXT, day TEXT, follower_count INTEGER, following_count INTEGER,
        likes_count INTEGER, video_count INTEGER, PRIMARY KEY (open_id, day))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS tiktok_video_stats (
        open_id TEXT, video_id TEXT, day TEXT, title TEXT, create_time INTEGER, cover_url TEXT,
        share_url TEXT, duration INTEGER, view_count INTEGER, like_count INTEGER,
        comment_count INTEGER, share_count INTEGER, PRIMARY KEY (open_id, video_id, day))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS tiktok_evaluation (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, data_as_of TEXT, payload TEXT)""")
    conn.commit()
    return conn


def _api_error(j):
    err = (j or {}).get("error") or {}
    if err.get("code") not in (None, "ok"):
        code = err.get("code")
        if code == "scope_not_authorized":
            return "la cuenta no dio permiso de estadisticas: quitala y vuelve a conectarla"
        return "%s: %s" % (code, err.get("message"))
    return None


def _refresh_account(open_id):
    token = _valid_token(open_id)
    hdr = {"Authorization": "Bearer " + token}
    day = time.strftime("%Y-%m-%d")
    out = {"stats": False, "videos": 0, "error": None}
    conn = _stats_db()
    try:
        try:
            r = requests.get(API + "/v2/user/info/", headers=hdr, timeout=30, params={
                "fields": "open_id,display_name,avatar_url,follower_count,following_count,likes_count,video_count"})
            j = r.json()
            e = _api_error(j)
            if e:
                raise RuntimeError(e)
            u = (j.get("data") or {}).get("user") or {}
            conn.execute("INSERT OR REPLACE INTO tiktok_stats VALUES (?,?,?,?,?,?)",
                         (open_id, day, u.get("follower_count"), u.get("following_count"),
                          u.get("likes_count"), u.get("video_count")))
            if u.get("display_name"):
                conn.execute("UPDATE tiktok_accounts SET display_name=?, avatar_url=? WHERE open_id=?",
                             (u.get("display_name"), u.get("avatar_url"), open_id))
            conn.commit()
            out["stats"] = True
        except Exception as ex:  # noqa: BLE001
            out["error"] = str(ex)
        cursor = None
        for _ in range(5):
            body = {"max_count": 20}
            if cursor:
                body["cursor"] = cursor
            try:
                r = requests.post(API + "/v2/video/list/", timeout=30, json=body,
                                  headers=dict(hdr, **{"Content-Type": "application/json; charset=UTF-8"}),
                                  params={"fields": "id,title,create_time,cover_image_url,share_url,duration,"
                                                    "view_count,like_count,comment_count,share_count"})
                j = r.json()
            except Exception as ex:  # noqa: BLE001
                out["error"] = out["error"] or str(ex)
                break
            e = _api_error(j)
            if e:
                out["error"] = out["error"] or e
                break
            d = j.get("data") or {}
            for v in d.get("videos") or []:
                conn.execute("INSERT OR REPLACE INTO tiktok_video_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (open_id, str(v.get("id")), day, v.get("title"), v.get("create_time"),
                              v.get("cover_image_url"), v.get("share_url"), v.get("duration"),
                              v.get("view_count"), v.get("like_count"), v.get("comment_count"),
                              v.get("share_count")))
                out["videos"] += 1
            conn.commit()
            if not d.get("has_more"):
                break
            cursor = d.get("cursor")
    finally:
        conn.close()
    return out


_auto_started = False


def _auto_loop():
    """Guarda la foto diaria de cada cuenta mientras el publicador este abierto."""
    time.sleep(20)
    while True:
        try:
            day = time.strftime("%Y-%m-%d")
            conn = _stats_db()
            accs = conn.execute("SELECT open_id, scope FROM tiktok_accounts").fetchall()
            done = {r["open_id"] for r in conn.execute("SELECT open_id FROM tiktok_stats WHERE day=?", (day,)).fetchall()}
            conn.close()
            for a in accs:
                if a["open_id"] in done or "user.info.stats" not in (a["scope"] or ""):
                    continue
                try:
                    _refresh_account(a["open_id"])
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1800)


def _start_auto_refresh():
    global _auto_started
    if _auto_started:
        return
    _auto_started = True
    threading.Thread(target=_auto_loop, daemon=True).start()


@bp.post("/api/tiktok/analytics/refresh")
def tiktok_analytics_refresh():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT open_id, display_name FROM tiktok_accounts").fetchall()
    conn.close()
    res = []
    for r in rows:
        try:
            o = _refresh_account(r["open_id"])
        except Exception as e:  # noqa: BLE001
            o = {"stats": False, "videos": 0, "error": str(e)}
        o["account"] = r["display_name"]
        res.append(o)
    return jsonify({"ok": True, "results": res})


@bp.get("/api/tiktok/analytics")
def tiktok_analytics():
    from datetime import timedelta
    try:
        days = max(1, min(365, int(request.args.get("days", 30))))
    except ValueError:
        days = 30
    since = (reloj.ahora_local() - timedelta(days=days)).strftime("%Y-%m-%d")
    conn = _stats_db()
    accs = conn.execute("SELECT open_id, display_name, avatar_url, scope FROM tiktok_accounts ORDER BY added_at").fetchall()
    out = []
    for a in accs:
        series = [dict(r) for r in conn.execute(
            "SELECT day, follower_count, following_count, likes_count, video_count FROM tiktok_stats "
            "WHERE open_id=? AND day>=? ORDER BY day", (a["open_id"], since)).fetchall()]
        last = conn.execute("SELECT MAX(day) d FROM tiktok_video_stats WHERE open_id=?", (a["open_id"],)).fetchone()["d"]
        videos = [dict(r) for r in conn.execute(
            "SELECT video_id, title, create_time, cover_url, share_url, duration, view_count, like_count, "
            "comment_count, share_count FROM tiktok_video_stats WHERE open_id=? AND day=? "
            "ORDER BY view_count DESC", (a["open_id"], last)).fetchall()] if last else []
        granted = a["scope"] or ""
        out.append({"open_id": a["open_id"], "display_name": a["display_name"], "avatar_url": a["avatar_url"],
                    "has_stats_scope": "user.info.stats" in granted, "has_video_scope": "video.list" in granted,
                    "series": series, "videos": videos, "videos_day": last})
    conn.close()
    return jsonify({"days": days, "accounts": out})


# ---------------------------------------------------------------- comparador y evaluacion
def _pct(a, b):
    """Cambio porcentual de b respecto a a (None si no se puede calcular)."""
    if a in (None, 0) or b is None:
        return None
    return round((b - a) / a * 100, 2)


@bp.get("/api/tiktok/compare")
def tiktok_compare():
    """Compara las cuentas de TikTok con las fotos diarias guardadas (seguidores, likes, videos y por video)."""
    from datetime import timedelta
    try:
        days = max(1, min(365, int(request.args.get("days", 28))))
    except ValueError:
        days = 28
    since_dt = reloj.ahora_local() - timedelta(days=days)
    since = since_dt.strftime("%Y-%m-%d")
    wanted = {x for x in request.args.get("accounts", "").split(",") if x}
    conn = _stats_db()
    accs = conn.execute("SELECT open_id, display_name, avatar_url, scope FROM tiktok_accounts ORDER BY added_at").fetchall()
    out, last_updated = [], None
    for idx, a in enumerate(accs):
        oid = a["open_id"]
        if wanted and oid not in wanted:
            continue
        rows = conn.execute(
            "SELECT day, follower_count, following_count, likes_count, video_count FROM tiktok_stats "
            "WHERE open_id=? AND day>=? ORDER BY day", (oid, since)).fetchall()
        series, prev = [], None
        for r in rows:
            f = r["follower_count"]
            series.append({"day": r["day"], "followers": f, "likes": r["likes_count"], "videos": r["video_count"],
                           "net": (f - prev) if (prev is not None and f is not None) else None})
            if f is not None:
                prev = f
        first, last = (rows[0], rows[-1]) if rows else (None, None)
        if last and (last_updated is None or last["day"] > last_updated):
            last_updated = last["day"]

        vday = conn.execute("SELECT MAX(day) d FROM tiktok_video_stats WHERE open_id=?", (oid,)).fetchone()["d"]
        vfirst = conn.execute("SELECT MIN(day) d FROM tiktok_video_stats WHERE open_id=? AND day>=?", (oid, since)).fetchone()["d"]
        vids, old = [], {}
        if vday:
            vids = [dict(r) for r in conn.execute(
                "SELECT video_id, title, create_time, cover_url, share_url, duration, view_count, like_count, "
                "comment_count, share_count FROM tiktok_video_stats WHERE open_id=? AND day=?", (oid, vday)).fetchall()]
            if vfirst and vfirst != vday:
                old = {r["video_id"]: r for r in conn.execute(
                    "SELECT video_id, view_count, like_count FROM tiktok_video_stats WHERE open_id=? AND day=?",
                    (oid, vfirst)).fetchall()}
        gained_total, can_gain = 0, bool(old)
        for v in vids:
            o = old.get(v["video_id"])
            v["gained_views"] = ((v["view_count"] or 0) - (o["view_count"] or 0)) if o else None
            if v["gained_views"] is not None:
                gained_total += v["gained_views"]
            views = v["view_count"] or 0
            v["engagement"] = round(((v["like_count"] or 0) + (v["comment_count"] or 0) + (v["share_count"] or 0)) / views * 100, 2) if views else None
        vids.sort(key=lambda v: v["view_count"] or 0, reverse=True)

        views = sum(v["view_count"] or 0 for v in vids)
        likes_v = sum(v["like_count"] or 0 for v in vids)
        comments = sum(v["comment_count"] or 0 for v in vids)
        shares = sum(v["share_count"] or 0 for v in vids)
        wd = [{"videos": 0, "views": 0} for _ in range(7)]
        hr = [{"videos": 0, "views": 0} for _ in range(24)]
        for v in vids:
            if not v["create_time"]:
                continue
            t = datetime.fromtimestamp(v["create_time"])
            for bucket in (wd[t.weekday()], hr[t.hour]):
                bucket["videos"] += 1
                bucket["views"] += v["view_count"] or 0
        out.append({
            "open_id": oid, "display_name": a["display_name"], "avatar_url": a["avatar_url"], "index": idx,
            "has_stats_scope": "user.info.stats" in (a["scope"] or ""), "has_video_scope": "video.list" in (a["scope"] or ""),
            "snapshots": len(rows), "video_snapshot_day": vday,
            "series": series, "videos": vids[:30], "by_weekday": wd, "by_hour": hr,
            "totals": {
                "followers": last["follower_count"] if last else None,
                "followers_delta": (last["follower_count"] - first["follower_count"]) if (first and last and first is not last and None not in (first["follower_count"], last["follower_count"])) else None,
                "followers_pct": _pct(first["follower_count"], last["follower_count"]) if (first and last and first is not last) else None,
                "likes": last["likes_count"] if last else None,
                "likes_delta": (last["likes_count"] - first["likes_count"]) if (first and last and first is not last and None not in (first["likes_count"], last["likes_count"])) else None,
                "videos": last["video_count"] if last else None,
                "views": views, "avg_views": round(views / len(vids), 1) if vids else None,
                "video_likes": likes_v, "comments": comments, "shares": shares,
                "engagement": round((likes_v + comments + shares) / views * 100, 2) if views else None,
                "gained_views": gained_total if can_gain else None,
            },
        })
    conn.close()
    return jsonify({"days": days, "last_updated": last_updated, "accounts": out})


@bp.get("/api/tiktok/evaluation")
def tiktok_evaluation_get():
    """Ultima evaluacion de TikTok escrita por Claude (pantalla 'Analisis de Claude'). No llama a ningun modelo."""
    conn = _stats_db()
    r = conn.execute("SELECT * FROM tiktok_evaluation ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    if not r:
        return jsonify({"empty": True})
    try:
        payload = json.loads(r["payload"])
    except ValueError:
        payload = {}
    return jsonify({"empty": False, "created_at": r["created_at"], "data_as_of": r["data_as_of"], "payload": payload})


@bp.post("/api/tiktok/evaluation")
def tiktok_evaluation_save():
    """Guarda una evaluacion (solo desde esta misma computadora)."""
    # En la nube el acceso ya lo controla el inicio de sesion (auth.py).
    if not os.environ.get("DATABASE_URL", "").strip() and request.remote_addr not in ("127.0.0.1", "::1"):
        return jsonify({"error": "Solo desde esta computadora"}), 403
    body = request.get_json(silent=True) or {}
    payload = body.get("payload")
    if not isinstance(payload, dict):
        return jsonify({"error": "Falta el payload"}), 400
    conn = _stats_db()
    conn.execute("INSERT INTO tiktok_evaluation (created_at, data_as_of, payload) VALUES (?,?,?)",
                 (reloj.ahora_local().isoformat(timespec="seconds"), body.get("data_as_of"), json.dumps(payload, ensure_ascii=False)))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- panel
PANEL_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TikTok - Eter Publisher</title>
<style>
body{font-family:system-ui,sans-serif;max-width:760px;margin:30px auto;padding:0 18px;color:#1b1b1b}
h1{margin-bottom:4px}.muted{color:#666}select,button{font-size:15px;padding:9px 12px;border-radius:8px;border:1px solid #bbb;margin:4px 0}
button{background:#111;color:#fff;border-color:#111;cursor:pointer}button.sec{background:#fff;color:#111}
.card{border:1px solid #ddd;border-radius:10px;padding:12px 14px;margin:8px 0;display:flex;align-items:center;gap:10px}
.card img{width:36px;height:36px;border-radius:50%}.grow{flex:1}select{width:100%}
pre{white-space:pre-wrap;background:#f5f5f5;padding:10px;border-radius:8px;min-height:20px}
.bar{height:10px;background:#eee;border-radius:5px;overflow:hidden}.bar div{height:100%;width:0;background:#fe2c55}
.err{color:#b00020}.ok{color:#0a7d33}
</style></head><body>
<h1>TikTok</h1><p class="muted">Envia tus videos como borrador y publicalos desde el celular.</p>
<div id="cfg" class="err"></div>
<h2>Cuentas conectadas</h2><div id="accounts"></div>
<button id="connect">Conectar una cuenta de TikTok</button>
<h2>Enviar un video como borrador</h2>
<label>Cuenta</label><select id="acc"></select>
<label>Video de la biblioteca</label><select id="vid"></select>
<label>Descripcion guardada (para copiar y pegar en TikTok)</label><pre id="cap"></pre>
<button class="sec" id="copy">Copiar descripcion</button>
<p><button id="send">Enviar borrador a TikTok</button></p>
<div class="bar"><div id="bar"></div></div><p id="log"></p>
<script>
const $=id=>document.getElementById(id);let videos=[];
async function load(){
  const s=await (await fetch('/api/tiktok/status')).json();
  $('cfg').textContent=s.configured?'':'Faltan las claves de TikTok en el archivo .env';
  const box=$('accounts');box.textContent='';$('acc').textContent='';
  if(!s.accounts.length)box.textContent='Aun no hay cuentas conectadas.';
  s.accounts.forEach(a=>{
    const d=document.createElement('div');d.className='card';
    if(a.avatar_url){const i=document.createElement('img');i.src=a.avatar_url;d.appendChild(i);}
    const n=document.createElement('div');n.className='grow';n.textContent=a.display_name+(a.reconnect_needed?' (reconectar)':'');d.appendChild(n);
    const b=document.createElement('button');b.className='sec';b.textContent='Quitar';
    b.onclick=async()=>{if(confirm('Quitar esta cuenta?')){await fetch('/api/tiktok/accounts/'+a.open_id,{method:'DELETE'});load();}};
    d.appendChild(b);box.appendChild(d);
    const o=document.createElement('option');o.value=a.open_id;o.textContent=a.display_name;$('acc').appendChild(o);
  });
  const l=await (await fetch('/api/tiktok/library')).json();videos=l.videos;$('vid').textContent='';
  videos.forEach(v=>{const o=document.createElement('option');o.value=v.id;o.textContent=v.file_name+'  -  '+(v.page_name||'');$('vid').appendChild(o);});
  showCap();
}
function showCap(){const v=videos.find(x=>String(x.id)===$('vid').value);$('cap').textContent=(v&&v.description)||'(este video no tiene descripcion guardada)';}
$('vid').onchange=showCap;
$('copy').onclick=()=>navigator.clipboard.writeText($('cap').textContent);
$('connect').onclick=async()=>{const r=await (await fetch('/api/tiktok/login')).json();if(r.url)location.href=r.url;else alert(r.error);};
$('send').onclick=async()=>{
  if(!$('acc').value||!$('vid').value){alert('Elige una cuenta y un video');return;}
  $('log').className='';$('log').textContent='Enviando...';$('bar').style.width='0';
  const r=await (await fetch('/api/tiktok/upload-draft',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({open_id:$('acc').value,library_id:+$('vid').value})})).json();
  if(r.error){$('log').className='err';$('log').textContent=r.error;return;}
  const t=setInterval(async()=>{
    const j=await (await fetch('/api/tiktok/jobs/'+r.job_id)).json();
    $('bar').style.width=(j.progress||0)+'%';$('log').textContent=j.message;
    if(j.status==='listo'){clearInterval(t);$('log').className='ok';$('bar').style.width='100%';}
    if(j.status==='error'){clearInterval(t);$('log').className='err';}
  },1500);
};
load();
</script></body></html>"""


@bp.get("/api/tiktok/panel")
def tiktok_panel():
    return PANEL_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}
