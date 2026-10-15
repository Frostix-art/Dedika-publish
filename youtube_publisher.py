import os
"""Modulo YouTube para Eter Publisher.

- OAuth de Google: conecta UN canal por conexion (si la cuenta de Google tiene muchos
  canales, Google deja elegir cual; solo se conectan los que tu quieras).
- YouTube Data API v3: sube videos con subida reanudable (videos.insert).
- Gema (Gemini) lee la carpeta de videos de cada canal y propone titulo, descripcion y
  privacidad; la app sube cuando el usuario confirma.
Las claves salen de .env (YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REDIRECT_URI).
Los tokens se guardan en la tabla youtube_channels (base local, nunca en el chat).
Opcional en .env: YOUTUBE_ALLOWED_CHANNELS=Canal 1, Canal 2 (solo se aceptan esos canales,
por nombre o por ID) y YOUTUBE_PENDING_DIR (carpeta general de videos).
"""
import html
import json
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests
from flask import Blueprint, jsonify, request

import crypto_tokens

bp = Blueprint("youtube", __name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload "
          "https://www.googleapis.com/auth/youtube.readonly")
CHUNK = 8 * 1024 * 1024          # multiplo de 256 KB, como pide la subida reanudable
# Segun la pagina oficial de cuotas de YouTube Data API (actualizada 2026-10-08), videos.insert tiene su
# propio cupo: 100 subidas por dia por proyecto, a 1 por llamada. Se reinicia a medianoche del Pacifico.
DAILY_UPLOADS = 100              # subidas al dia para todo el proyecto
VIDEO_MIME = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
              ".m4v": "video/mp4", ".avi": "video/x-msvideo", ".mkv": "video/x-matroska"}
PRIVACIES = ("private", "unlisted", "public")
PRIVACY_ES = {"private": "privado", "unlisted": "no listado", "public": "publico"}
SENT_DIR_NAME = "subidos"        # subcarpeta a donde se mueve cada video ya subido

_ctx = {}
_states = {}
_state_page = {}  # state -> clave de la pagina a la que se enlazara el canal
_jobs = {}


def init(app, get_db, base_dir, gemini=None):
    _ctx.update(get_db=get_db, base_dir=Path(base_dir), gemini=gemini)
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS youtube_channels (
            channel_id TEXT PRIMARY KEY,
            title TEXT,
            thumbnail TEXT,
            custom_url TEXT,
            subscribers INTEGER,
            access_token TEXT,
            refresh_token TEXT,
            access_expires_at REAL,
            scope TEXT,
            added_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS youtube_uploads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT,
            channel_title TEXT,
            file_name TEXT,
            title TEXT,
            description TEXT,
            privacy TEXT,
            video_id TEXT,
            url TEXT,
            status TEXT,
            message TEXT,
            created_at TEXT,
            finished_at TEXT,
            ts REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS youtube_chat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT,
            content TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()
    app.register_blueprint(bp)
    _start_auto_refresh()


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


# ---------------------------------------------------------------- config
def _cfg():
    vals = {}
    try:
        text = (_ctx["base_dir"] / ".env").read_text(encoding="utf-8", errors="ignore")
        for line in text.splitlines():
            m = re.match(r"\s*(YOUTUBE_[A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m:
                vals[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    for k, v in os.environ.items():  # Railway: las variables de entorno mandan
        if k.startswith('YOUTUBE_') and v.strip():
            vals[k] = v.strip().strip('"').strip("'")
    return {"id": vals.get("YOUTUBE_CLIENT_ID", ""),
            "secret": vals.get("YOUTUBE_CLIENT_SECRET", ""),
            "redirect": vals.get("YOUTUBE_REDIRECT_URI", ""),
            "pending_dir": vals.get("YOUTUBE_PENDING_DIR", ""),
            "allowed": vals.get("YOUTUBE_ALLOWED_CHANNELS", "")}


def _allowed(channel_id, title):
    raw = _cfg()["allowed"]
    wanted = [w.strip() for w in raw.split(",") if w.strip()]
    if not wanted:
        return True
    return any(w == channel_id or _norm(w) == _norm(title) for w in wanted)


def _token_call(extra):
    c = _cfg()
    data = {"client_id": c["id"], "client_secret": c["secret"]}
    data.update(extra)
    r = requests.post(TOKEN_URL, data=data, timeout=30)
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError("Respuesta invalida de Google (HTTP %s)" % r.status_code)
    if "access_token" not in j:
        err = j.get("error") or ""
        if err == "invalid_grant":
            raise RuntimeError("La conexion de este canal vencio o fue revocada. Vuelve a conectarlo.")
        raise RuntimeError(j.get("error_description") or err or "Google rechazo la solicitud")
    return j


def _valid_token(channel_id):
    conn = _ctx["get_db"]()
    try:
        row = conn.execute("SELECT * FROM youtube_channels WHERE channel_id=?", (channel_id,)).fetchone()
        if not row:
            raise RuntimeError("Ese canal de YouTube no esta conectado")
        access = crypto_tokens.decrypt(row["access_token"])
        refresh = crypto_tokens.decrypt(row["refresh_token"])
        if access and (row["access_expires_at"] or 0) - 120 > time.time():
            return access
        if not refresh:
            raise RuntimeError("Este canal necesita reconectarse (no hay permiso guardado).")
        try:
            j = _token_call({"grant_type": "refresh_token", "refresh_token": refresh})
        except RuntimeError as e:
            if "revocada" in str(e):
                conn.execute("UPDATE youtube_channels SET refresh_token='', access_token='' WHERE channel_id=?",
                             (channel_id,))
                conn.commit()
            raise
        conn.execute("UPDATE youtube_channels SET access_token=?, access_expires_at=? WHERE channel_id=?",
                     (crypto_tokens.encrypt(j["access_token"]), time.time() + int(j.get("expires_in", 3600)),
                      channel_id))
        conn.commit()
        return j["access_token"]
    finally:
        conn.close()


# ---------------------------------------------------------------- login
def _login_url(page=None):
    """(url, error). Direccion de inicio de sesion de Google con un state nuevo."""
    c = _cfg()
    if not c["id"] or not c["secret"] or not c["redirect"]:
        return None, "Faltan YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REDIRECT_URI en .env"
    now = time.time()
    for s in [s for s, t in _states.items() if now - t > 600]:
        _states.pop(s, None)
    state = secrets.token_urlsafe(16)
    _states[state] = now
    if page:
        _state_page[state] = page
    return AUTH_URL + "?" + urlencode({
        "client_id": c["id"], "redirect_uri": c["redirect"], "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "prompt": "consent select_account",
        "state": state}), None


@bp.get("/api/youtube/login")
def youtube_login():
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


@bp.post("/api/youtube/login-chrome")
def youtube_login_chrome():
    """Abre el inicio de sesion de Google en Chrome (o en el navegador predeterminado)."""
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
    return ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>YouTube</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:520px;margin:12vh auto;padding:0 20px;text-align:center}"
            "h2{color:%s}a{display:inline-block;margin-top:18px;padding:10px 18px;background:#111;color:#fff;border-radius:8px;text-decoration:none}</style>"
            "</head><body><h2>%s</h2><p>%s</p><a href='/paginas'>Volver a Páginas</a></body></html>"
            % (color, html.escape(title), html.escape(text)))


def _yt_error(r):
    """Mensaje claro a partir de una respuesta de error de la API de YouTube."""
    try:
        e = (r.json() or {}).get("error") or {}
    except ValueError:
        e = {}
    reasons = [x.get("reason") for x in (e.get("errors") or []) if isinstance(x, dict)]
    msg = e.get("message") or ("HTTP %s" % r.status_code)
    if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
        return ("Se agoto la cuota diaria de YouTube (unos %d videos al dia para todo el proyecto). "
                "Se reinicia a medianoche, hora del Pacifico." % DAILY_UPLOADS)
    if "uploadLimitExceeded" in reasons:
        return "Este canal llego a su limite de subidas por hoy. Intenta mas tarde."
    if "accessNotConfigured" in reasons or "SERVICE_DISABLED" in str(e):
        return "La YouTube Data API v3 no esta activada en el proyecto de Google Cloud."
    if "youtubeSignupRequired" in reasons:
        return "Esa cuenta de Google no tiene un canal de YouTube."
    if "forbidden" in reasons or r.status_code == 403:
        return "YouTube no dio permiso (%s)." % msg
    if r.status_code == 401:
        return "El permiso del canal ya no es valido. Vuelve a conectarlo."
    return msg


def _fetch_channel(access_token):
    r = requests.get(API + "/channels", params={"part": "snippet,statistics", "mine": "true"},
                     headers={"Authorization": "Bearer " + access_token}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(_yt_error(r))
    items = (r.json() or {}).get("items") or []
    if not items:
        raise RuntimeError("Esa cuenta de Google no tiene un canal de YouTube. Elige otro canal al conectar.")
    it = items[0]
    sn = it.get("snippet") or {}
    thumbs = sn.get("thumbnails") or {}
    thumb = (thumbs.get("default") or thumbs.get("medium") or {}).get("url")
    subs = (it.get("statistics") or {}).get("subscriberCount")
    return {"channel_id": it["id"], "title": sn.get("title") or it["id"], "thumbnail": thumb,
            "custom_url": sn.get("customUrl"), "subscribers": int(subs) if subs and str(subs).isdigit() else None}


@bp.get("/api/youtube/callback")
def youtube_callback():
    if request.args.get("error"):
        return _msg_page("No se conecto el canal", request.args.get("error_description") or request.args.get("error"), False), 400
    state = request.args.get("state", "")
    code = request.args.get("code", "")
    if state not in _states or not code:
        return _msg_page("Solicitud no valida", "El enlace de conexion vencio o es incorrecto. Intenta conectar de nuevo.", False), 400
    _states.pop(state, None)
    page = _state_page.pop(state, None)
    try:
        j = _token_call({"grant_type": "authorization_code", "code": code,
                         "redirect_uri": _cfg()["redirect"]})
        ch = _fetch_channel(j["access_token"])
        if not _allowed(ch["channel_id"], ch["title"]):
            return _msg_page("Canal no permitido",
                             "El canal «%s» no esta en tu lista de canales permitidos (YOUTUBE_ALLOWED_CHANNELS). "
                             "No se conecto. Conecta de nuevo y elige otro canal." % ch["title"], False), 403
        now = time.time()
        conn = _ctx["get_db"]()
        old = conn.execute("SELECT refresh_token FROM youtube_channels WHERE channel_id=?", (ch["channel_id"],)).fetchone()
        refresh = (j.get("refresh_token") or (crypto_tokens.decrypt(old["refresh_token"]) if old else "")
                   or "")
        conn.execute(
            "INSERT INTO youtube_channels (channel_id, title, thumbnail, custom_url, subscribers, access_token, "
            "refresh_token, access_expires_at, scope, added_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(channel_id) DO UPDATE SET title=excluded.title, thumbnail=excluded.thumbnail, "
            "custom_url=excluded.custom_url, subscribers=excluded.subscribers, access_token=excluded.access_token, "
            "refresh_token=excluded.refresh_token, access_expires_at=excluded.access_expires_at, scope=excluded.scope",
            (ch["channel_id"], ch["title"], ch["thumbnail"], ch["custom_url"], ch["subscribers"],
             crypto_tokens.encrypt(j["access_token"]),
             crypto_tokens.encrypt(refresh), now + int(j.get("expires_in", 3600)), j.get("scope"), time.strftime("%Y-%m-%dT%H:%M:%S")))
        conn.commit()
        conn.close()
        if page and _reg:
            _reg.enlazar_pagina(page, "youtube_channel_id", ch["channel_id"])
        return _msg_page("Canal conectado", "Ya puedes subir videos a «%s» desde Dedika Studio Publisher." % ch["title"])
    except Exception as e:  # noqa: BLE001
        return _msg_page("No se pudo conectar", str(e), False), 500


# ---------------------------------------------------------------- cuota
def _pacific_day(ts):
    """Dia calendario en hora del Pacifico (la cuota de YouTube se reinicia a medianoche de ahi)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ts, ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        from datetime import timedelta
        return (datetime.fromtimestamp(ts, timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


def _uploads_today(conn=None):
    own = conn is None
    conn = conn or _ctx["get_db"]()
    today = _pacific_day(time.time())
    rows = conn.execute("SELECT ts FROM youtube_uploads WHERE status='listo' AND ts IS NOT NULL").fetchall()
    if own:
        conn.close()
    return sum(1 for r in rows if _pacific_day(r["ts"]) == today)


# ---------------------------------------------------------------- canales y carpetas
try:
    import registro_videos as _reg
except Exception:  # noqa: BLE001
    _reg = None


def _clave_canal(title):
    """Pagina del registro (F:\\ETER PUBLISARE) que corresponde al canal, por su nombre."""
    if not _reg or not title:
        return None
    try:
        s = _reg.slug(title)
        for clave, cp in _reg.cargar_paginas().items():
            for n in (clave, cp.get("nombre", "")):
                sn = _reg.slug(n)
                if sn and (sn in s or s in sn):
                    return clave
    except Exception:  # noqa: BLE001
        return None
    return None


def _clave_de_canal(channel_id, title=None):
    """Pagina a la que pertenece un canal de YouTube. Manda el enlace guardado en Paginas
    (youtube_channel_id); solo si no hay enlace se adivina por el nombre del canal."""
    if _reg and channel_id:
        try:
            for clave, cp in _reg.cargar_paginas().items():
                if cp.get("youtube_channel_id") == channel_id:
                    return clave
        except Exception:  # noqa: BLE001
            pass
    return _clave_canal(title)


def _reg_estados(d):
    """{archivo: estado en YouTube} segun los JSON del registro, si la carpeta es del registro."""
    out = {}
    try:
        d = Path(d)
        if not _reg or d.parent.name != _reg.VIDEOS:
            return out
        for j in _reg.listar(d.name):
            out[j.get("archivo")] = (j.get("youtube") or {}).get("estado")
    except Exception:  # noqa: BLE001
        pass
    return out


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


def _drive_pending(channel_id):
    """Nube: los videos del canal son los de su pagina que estan en Drive (registro)."""
    if not _reg:
        return None, []
    import drive_storage
    conn = _ctx["get_db"]()
    ch = conn.execute("SELECT title FROM youtube_channels WHERE channel_id=?", (channel_id,)).fetchone()
    rows = conn.execute(
        "SELECT file_name, COUNT(*) n FROM youtube_uploads WHERE status='listo' AND channel_id=? GROUP BY file_name",
        (channel_id,)).fetchall()
    conn.close()
    clave = _clave_de_canal(channel_id, ch["title"] if ch else None)
    if not clave:
        return None, []
    sent = {r["file_name"]: r["n"] for r in rows}
    items = []
    for j in _reg.listar(clave):
        if not j.get("drive_id") or not j.get("en_disco", True):
            continue
        name = j.get("archivo") or ""
        estado = (j.get("youtube") or {}).get("estado")
        items.append({"file_name": name, "path": drive_storage.cached_path(j["drive_id"], name),
                      "drive_id": j["drive_id"], "clave": clave,
                      "size_mb": round((j.get("drive_size") or 0) / 1048576, 1),
                      "sent_count": max(sent.get(name, 0), 1 if estado in ("publicado", "programado") else 0)})
    items.sort(key=lambda i: _natural(i["file_name"]))
    return _DriveDir("Drive: " + clave), items


def _registrar_subida(path, video_id, privacidad, publish_local=None, clave=None, archivo=None):
    clave = clave or path.parent.name
    archivo = archivo or path.name
    try:
        if publish_local:
            _reg.marcar(clave, "youtube", "programado", archivo=archivo,
                        fecha=publish_local[:16], video_id=video_id, privacidad="publico (programado)")
            return
        _reg.marcar(clave, "youtube", "publicado", archivo=archivo,
                    video_id=video_id, privacidad=privacidad)
    except Exception:  # noqa: BLE001
        pass


def _folder_for(channel_id):
    """Carpeta de videos de un canal (youtube_folders.json: channel_id -> ruta). Si no hay, la general o None."""
    try:
        m = json.loads((_ctx["base_dir"] / "youtube_folders.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    if _reg:
        try:
            conn = _ctx["get_db"]()
            r = conn.execute("SELECT title FROM youtube_channels WHERE channel_id=?", (channel_id,)).fetchone()
            conn.close()
            clave = _clave_de_canal(channel_id, r["title"] if r else None)
            if clave:
                return _reg.RAIZ / _reg.VIDEOS / clave
        except Exception:  # noqa: BLE001
            pass
    p = m.get(channel_id)
    if p:
        return Path(p)
    general = _cfg()["pending_dir"]
    return Path(general) if general else None


def _pending_files(channel_id):
    """Videos que hay ahora en la carpeta del canal, marcando los que ya se subieron."""
    if _cloud():
        return _drive_pending(channel_id)
    d = _folder_for(channel_id)
    if not d or not d.is_dir():
        return d, []
    conn = _ctx["get_db"]()
    rows = conn.execute(
        "SELECT file_name, COUNT(*) n FROM youtube_uploads WHERE status='listo' AND channel_id=? GROUP BY file_name",
        (channel_id,)).fetchall()
    conn.close()
    sent = {r["file_name"]: r["n"] for r in rows}
    estados = _reg_estados(d)
    items = []
    for p in sorted((p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_MIME),
                    key=lambda p: _natural(p.name)):
        items.append({"file_name": p.name, "path": p, "size_mb": round(p.stat().st_size / 1048576, 1),
                      "sent_count": max(sent.get(p.name, 0), 1 if estados.get(p.name) == "publicado" else 0)})
    return d, items


def _channels(conn=None):
    own = conn is None
    conn = conn or _ctx["get_db"]()
    rows = conn.execute("SELECT * FROM youtube_channels ORDER BY added_at").fetchall()
    if own:
        conn.close()
    return [dict(r) for r in rows]


@bp.get("/api/youtube/status")
def youtube_status():
    c = _cfg()
    chans = []
    for ch in _channels():
        d, items = _pending_files(ch["channel_id"])
        chans.append({"channel_id": ch["channel_id"], "title": ch["title"], "thumbnail": ch["thumbnail"],
                      "custom_url": ch["custom_url"], "subscribers": ch["subscribers"], "added_at": ch["added_at"],
                      "reconnect_needed": not ch["refresh_token"],
                      "folder": str(d) if d else "", "folder_exists": bool(d and d.is_dir()),
                      "pending": len([i for i in items if not i["sent_count"]]), "videos_in_folder": len(items)})
    return jsonify({
        "configured": bool(c["id"] and c["secret"] and c["redirect"]),
        "has_id": bool(c["id"]), "has_secret": bool(c["secret"]), "has_redirect": bool(c["redirect"]),
        "redirect_uri": c["redirect"],
        "allowed": [w.strip() for w in c["allowed"].split(",") if w.strip()],
        "uploads_today": _uploads_today(), "uploads_limit": DAILY_UPLOADS,
        "channels": chans})


@bp.delete("/api/youtube/channels/<channel_id>")
def youtube_remove(channel_id):
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM youtube_channels WHERE channel_id=?", (channel_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@bp.get("/api/youtube/pending")
def youtube_pending():
    cid = request.args.get("channel_id") or ""
    d, items = _pending_files(cid)
    return jsonify({"dir": str(d) if d else "", "exists": bool(d and d.is_dir()),
                    "items": [{k: v for k, v in i.items() if k != "path"} for i in items]})


@bp.post("/api/youtube/folders")
def youtube_set_folder():
    """Guarda la carpeta de videos de un canal en youtube_folders.json."""
    body = request.get_json(silent=True) or {}
    cid = body.get("channel_id")
    path = (body.get("path") or "").strip().strip('"')
    if not cid:
        return jsonify({"error": "Falta el canal"}), 400
    if not path or not Path(path).is_dir():
        return jsonify({"error": "Esa carpeta no existe: %s" % path}), 400
    f = _ctx["base_dir"] / "youtube_folders.json"
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    m[cid] = str(Path(path))
    f.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"ok": True, "path": m[cid]})


@bp.post("/api/youtube/pick-folder")
def youtube_pick_folder():
    """Abre el selector de carpetas de Windows (la app corre en tu propia PC) y devuelve la ruta elegida."""
    if os.environ.get("DATABASE_URL", "").strip():
        return jsonify({"error": "En la nube no hay carpetas de tu PC: los videos se toman de Drive."}), 501
    import subprocess
    import sys
    code = ("import tkinter as tk\nfrom tkinter import filedialog\n"
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "p=filedialog.askdirectory(title='Carpeta de videos de este canal')\n"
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


# ---------------------------------------------------------------- subida
def _move_sent(path):
    """Mueve el video ya subido a <su carpeta>/subidos. Devuelve la ruta nueva o None si no pudo."""
    import shutil
    if _reg and path.parent.parent.name == _reg.VIDEOS:
        return None  # videos del registro: no se mueven, el estado lo lleva el JSON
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


def _clean_text(s, limit):
    """YouTube no admite < ni > en titulo ni descripcion."""
    s = (s or "").replace("<", "").replace(">", "").strip()
    return s[:limit]


def _clean_tags(tags):
    out, total = [], 0
    for t in (tags or [])[:15]:
        t = _clean_text(str(t).replace(",", " "), 60)
        if t and total + len(t) <= 400:
            out.append(t)
            total += len(t)
    return out


def _resume_state(loc, size):
    """Pregunta a YouTube cuantos bytes lleva recibidos. Devuelve ('done', json) o ('partial', offset)."""
    r = requests.put(loc, headers={"Content-Length": "0", "Content-Range": "bytes */%d" % size}, timeout=60)
    if r.status_code in (200, 201):
        try:
            return "done", r.json()
        except ValueError:
            return "done", {}
    if r.status_code == 308:
        rng = r.headers.get("Range")
        return "partial", (int(rng.split("-")[1]) + 1 if rng and "-" in rng else 0)
    raise RuntimeError(_yt_error(r))


def _upload_inner(job_id, channel_id, path, meta):
    job = _jobs[job_id]
    try:
        if meta.get("drive_id"):
            import drive_storage
            job["message"] = "Descargando de Drive..."
            path = drive_storage.ensure_local(meta["drive_id"], meta["archivo"])
        size = path.stat().st_size
        job["size_mb"] = round(size / 1048576, 1)
        if size < 1024:
            raise RuntimeError("El archivo esta vacio o es demasiado pequeno")
        token = _valid_token(channel_id)
        mime = VIDEO_MIME.get(path.suffix.lower(), "video/mp4")
        status_body = {"privacyStatus": meta["privacy"], "selfDeclaredMadeForKids": False}
        if meta.get("publish_at"):
            # YouTube exige "private" + publishAt: lo publica solo a esa hora (sin que la app este abierta)
            status_body["privacyStatus"] = "private"
            status_body["publishAt"] = meta["publish_at"]
        body = {"snippet": {"title": meta["title"], "description": meta["description"],
                            "tags": meta["tags"], "categoryId": "22"},
                "status": status_body}
        job.update(status="iniciando", message="Pidiendo permiso a YouTube para subir el video...")
        r = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
                          headers={"Authorization": "Bearer " + token,
                                   "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": mime},
                          timeout=60)
        if r.status_code != 200 or not r.headers.get("Location"):
            raise RuntimeError(_yt_error(r))
        loc = r.headers["Location"]
        job.update(status="subiendo", message="Subiendo el video...")
        sent, tries, result = 0, 0, None
        with open(path, "rb") as f:
            while result is None:
                f.seek(sent)
                data = f.read(CHUNK)
                end = sent + len(data) - 1
                try:
                    pr = requests.put(loc, data=data, timeout=900, headers={
                        "Content-Length": str(len(data)), "Content-Type": mime,
                        "Content-Range": "bytes %d-%d/%d" % (sent, end, size)})
                    status = pr.status_code
                except requests.RequestException:
                    pr, status = None, 599
                if status in (200, 201):
                    result = pr.json()
                elif status == 308:
                    rng = pr.headers.get("Range")
                    sent = int(rng.split("-")[1]) + 1 if rng and "-" in rng else 0
                    job["progress"] = int(sent / size * 100)
                    tries = 0
                elif status >= 500:
                    tries += 1
                    if tries > 6:
                        raise RuntimeError("YouTube no respondio despues de varios intentos (HTTP %s)" % status)
                    time.sleep(min(30, 2 ** tries))
                    try:
                        kind, val = _resume_state(loc, size)
                    except requests.RequestException:
                        continue
                    if kind == "done":
                        result = val
                    else:
                        sent = val
                else:
                    raise RuntimeError(_yt_error(pr))
        job["progress"] = 100
        vid = (result or {}).get("id")
        real = ((result or {}).get("status") or {}).get("privacyStatus") or meta["privacy"]
        if meta.get("drive_id"):
            moved = None
            where = "Anotado en el registro de videos (el original sigue en Drive)."
            _registrar_subida(path, vid, real, meta.get("publish_local"),
                              clave=meta.get("clave"), archivo=meta.get("archivo"))
            try:
                path.unlink()  # la copia temporal ya no hace falta
            except OSError:
                pass
        elif _reg and path.parent.parent.name == _reg.VIDEOS:
            moved = None
            where = "Anotado en el registro de videos (el archivo no se mueve)."
            _registrar_subida(path, vid, real, meta.get("publish_local"))
        else:
            moved = _move_sent(path)
            where = ("Movido a la subcarpeta '%s'." % SENT_DIR_NAME) if moved else \
                    "No pude moverlo de la carpeta (revisa que no este abierto en otro programa)."
        note = ""
        sched = meta.get("publish_local")
        if sched:
            head = "Video subido y programado: YouTube lo publica solo el %s (publico)." % sched.replace("T", " ")[:16]
        else:
            head = "Video subido (%s)." % PRIVACY_ES.get(real, real)
        if not sched and real != meta["privacy"]:
            note = (" YouTube lo dejo %s aunque pediste %s." %
                    (PRIVACY_ES.get(real, real), PRIVACY_ES.get(meta["privacy"], meta["privacy"])))
        job.update(status="listo", video_id=vid, url=("https://youtu.be/%s" % vid) if vid else None,
                   real_privacy=real, moved=bool(moved),
                   message=head + note + " " + where)
    except Exception as e:  # noqa: BLE001
        job.update(status="error", message=str(e))


def _upload_worker(job_id, channel_id, path, meta):
    _upload_inner(job_id, channel_id, path, meta)
    job = _jobs[job_id]
    try:
        conn = _ctx["get_db"]()
        conn.execute(
            "UPDATE youtube_uploads SET video_id=?, url=?, privacy=?, status=?, message=?, finished_at=?, ts=? WHERE id=?",
            (job.get("video_id"), job.get("url"), job.get("real_privacy") or meta["privacy"],
             "listo" if job.get("status") == "listo" else "error", job.get("message"),
             time.strftime("%Y-%m-%dT%H:%M:%S"), time.time(), job.get("history_id")))
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001
        pass


def _start_upload(channel_id, file_name, title, description, privacy, tags, publish_at=None):
    """Valida y arranca una subida. Devuelve (job_id, history_id, error, http_status)."""
    if publish_at:
        # Regla del proyecto: ninguna red programa por su lado. La programacion vive
        # en local (cola de Super Gema) y el video se sube a su hora como uno normal.
        return None, None, ("YouTube ya no programa dentro de la red: la app guarda la programacion "
                            "en local y sube el video cuando llega la hora."), 400
    conn = _ctx["get_db"]()
    ch = conn.execute("SELECT channel_id, title, refresh_token FROM youtube_channels WHERE channel_id=?",
                      (channel_id,)).fetchone()
    if not ch:
        conn.close()
        return None, None, "Ese canal no esta conectado", 404
    if not ch["refresh_token"]:
        conn.close()
        return None, None, "Este canal necesita reconectarse", 400
    used = _uploads_today(conn)
    if used >= DAILY_UPLOADS:
        conn.close()
        return None, None, ("Ya se subieron %d videos hoy, que es el maximo de la cuota diaria de YouTube. "
                            "Se reinicia a medianoche, hora del Pacifico." % used), 429
    d, items = _pending_files(channel_id)
    wanted = Path(str(file_name)).name
    found = next((i for i in items if i["file_name"].lower() == wanted.lower()), None)
    if not found:
        conn.close()
        return None, None, "No encontre ese video en la carpeta del canal: %s" % wanted, 404
    title = _clean_text(title, 100) or _clean_text(Path(wanted).stem, 100)
    description = _clean_text(description, 4900)
    privacy = privacy if privacy in PRIVACIES else "private"
    publish_utc = publish_local = None
    if publish_at:
        try:
            dt = datetime.fromisoformat(str(publish_at)).astimezone()  # sin zona = hora local de la PC
        except (TypeError, ValueError):
            conn.close()
            return None, None, "La fecha de programacion no es valida", 400
        if dt <= datetime.now().astimezone() + timedelta(minutes=2):
            conn.close()
            return None, None, "La hora de publicacion ya paso o esta a menos de 2 minutos", 400
        publish_utc = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        publish_local = dt.strftime("%Y-%m-%dT%H:%M:%S")
        privacy = "public"  # al llegar la hora YouTube lo deja publico
    cur = conn.execute(
        "INSERT INTO youtube_uploads (channel_id, channel_title, file_name, title, description, privacy, status, "
        "message, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (channel_id, ch["title"], found["file_name"], title, description, privacy, "enviando", "Preparando...",
         time.strftime("%Y-%m-%dT%H:%M:%S")))
    hid = cur.lastrowid
    conn.commit()
    conn.close()
    job_id = secrets.token_hex(6)
    _jobs[job_id] = {"status": "iniciando", "progress": 0, "message": "Preparando...",
                     "file": found["file_name"], "history_id": hid}
    meta = {"title": title, "description": description, "privacy": privacy, "tags": _clean_tags(tags),
            "publish_at": publish_utc, "publish_local": publish_local}
    if found.get("drive_id"):
        meta.update(drive_id=found["drive_id"], clave=found["clave"], archivo=found["file_name"])
    threading.Thread(target=_upload_worker, args=(job_id, channel_id, found["path"], meta), daemon=True).start()
    return job_id, hid, None, 200


@bp.post("/api/youtube/upload")
def youtube_upload():
    b = request.get_json(silent=True) or {}
    if not b.get("channel_id") or not b.get("folder_file"):
        return jsonify({"error": "Falta elegir el canal y el video"}), 400
    job_id, hid, err, code = _start_upload(b["channel_id"], b["folder_file"], b.get("title"),
                                           b.get("description"), b.get("privacy"), b.get("tags"), b.get("publish_at"))
    if err:
        return jsonify({"error": err}), code
    return jsonify({"job_id": job_id, "history_id": hid})


@bp.get("/api/youtube/jobs/<job_id>")
def youtube_job(job_id):
    j = _jobs.get(job_id)
    if not j:
        return jsonify({"error": "Envio no encontrado"}), 404
    return jsonify(j)


@bp.get("/api/youtube/history")
def youtube_history():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT * FROM youtube_uploads ORDER BY id DESC LIMIT 60").fetchall()
    conn.close()
    return jsonify({"items": [dict(r) for r in rows]})


@bp.delete("/api/youtube/history/<int:hid>")
def youtube_history_delete(hid):
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM youtube_uploads WHERE id=?", (hid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- estadisticas
# Usa la YouTube Data API con el permiso youtube.readonly que ya se pide al conectar el canal.
# Cada refresco cuesta ~10 unidades de cuota (channels.list + playlistItems.list + videos.list).
# Como el dueno esta autenticado, tambien salen las estadisticas de videos privados y no listados.
def _stats_db():
    conn = _ctx["get_db"]()
    conn.execute("""CREATE TABLE IF NOT EXISTS youtube_channel_stats (
        channel_id TEXT, day TEXT, subscribers INTEGER, views INTEGER, video_count INTEGER,
        hidden_subs INTEGER, PRIMARY KEY (channel_id, day))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS youtube_video_stats (
        channel_id TEXT, video_id TEXT, day TEXT, title TEXT, published_at TEXT, thumbnail TEXT,
        duration INTEGER, privacy TEXT, views INTEGER, likes INTEGER, comments INTEGER,
        PRIMARY KEY (channel_id, video_id, day))""")
    conn.commit()
    return conn


def _to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _iso_seconds(s):
    """Duracion ISO 8601 de YouTube (PT1H2M3S) a segundos."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", s or "")
    if not m:
        return None
    d, h, mi, sec = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + sec


def _yt_get(path, token, params):
    r = requests.get(API + path, params=params, headers={"Authorization": "Bearer " + token}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(_yt_error(r))
    return r.json() or {}


def _refresh_channel(channel_id, max_videos=300):
    """Guarda la foto de hoy del canal y de sus videos. Lanza RuntimeError si no puede leer el canal."""
    token = _valid_token(channel_id)
    day = time.strftime("%Y-%m-%d")
    out = {"stats": False, "videos": 0, "error": None}
    j = _yt_get("/channels", token, {"part": "snippet,statistics,contentDetails", "mine": "true"})
    items = j.get("items") or []
    if not items:
        raise RuntimeError("YouTube no devolvio datos de este canal")
    it = items[0]
    st = it.get("statistics") or {}
    sn = it.get("snippet") or {}
    uploads = ((it.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    thumbs = sn.get("thumbnails") or {}
    thumb = (thumbs.get("default") or thumbs.get("medium") or {}).get("url")
    conn = _stats_db()
    try:
        conn.execute("INSERT OR REPLACE INTO youtube_channel_stats VALUES (?,?,?,?,?,?)",
                     (channel_id, day, _to_int(st.get("subscriberCount")), _to_int(st.get("viewCount")),
                      _to_int(st.get("videoCount")), 1 if st.get("hiddenSubscriberCount") else 0))
        conn.execute("UPDATE youtube_channels SET title=?, thumbnail=COALESCE(?, thumbnail), subscribers=? "
                     "WHERE channel_id=?", (sn.get("title") or channel_id, thumb,
                                            _to_int(st.get("subscriberCount")), channel_id))
        conn.commit()
        out["stats"] = True
        try:
            ids, page = [], None
            while uploads and len(ids) < max_videos:
                params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
                if page:
                    params["pageToken"] = page
                pj = _yt_get("/playlistItems", token, params)
                ids += [x["contentDetails"]["videoId"] for x in pj.get("items") or []
                        if (x.get("contentDetails") or {}).get("videoId")]
                page = pj.get("nextPageToken")
                if not page:
                    break
            ids = ids[:max_videos]
            for i in range(0, len(ids), 50):
                vj = _yt_get("/videos", token, {"part": "snippet,statistics,contentDetails,status",
                                                "id": ",".join(ids[i:i + 50])})
                for v in vj.get("items") or []:
                    vs = v.get("statistics") or {}
                    vsn = v.get("snippet") or {}
                    th = vsn.get("thumbnails") or {}
                    conn.execute(
                        "INSERT OR REPLACE INTO youtube_video_stats VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (channel_id, v["id"], day, vsn.get("title"), vsn.get("publishedAt"),
                         (th.get("medium") or th.get("default") or {}).get("url"),
                         _iso_seconds((v.get("contentDetails") or {}).get("duration")),
                         (v.get("status") or {}).get("privacyStatus"),
                         _to_int(vs.get("viewCount")), _to_int(vs.get("likeCount")),
                         _to_int(vs.get("commentCount"))))
                    out["videos"] += 1
                conn.commit()
        except Exception as ex:  # noqa: BLE001
            out["error"] = str(ex)
    finally:
        conn.close()
    return out


_auto_started = False


def _auto_loop():
    """Guarda la foto diaria de cada canal mientras el publicador este abierto."""
    time.sleep(30)
    while True:
        try:
            day = time.strftime("%Y-%m-%d")
            conn = _stats_db()
            chans = conn.execute("SELECT channel_id FROM youtube_channels WHERE refresh_token != ''").fetchall()
            done = {r["channel_id"] for r in conn.execute(
                "SELECT channel_id FROM youtube_channel_stats WHERE day=?", (day,)).fetchall()}
            conn.close()
            for c in chans:
                if c["channel_id"] in done:
                    continue
                try:
                    _refresh_channel(c["channel_id"])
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


@bp.post("/api/youtube/analytics/refresh")
def youtube_analytics_refresh():
    res = []
    for ch in _channels():
        if not ch["refresh_token"]:
            res.append({"channel": ch["title"], "stats": False, "videos": 0,
                        "error": "necesita reconectarse (quitalo y vuelve a conectarlo)"})
            continue
        try:
            o = _refresh_channel(ch["channel_id"])
        except Exception as e:  # noqa: BLE001
            o = {"stats": False, "videos": 0, "error": str(e)}
        o["channel"] = ch["title"]
        res.append(o)
    return jsonify({"ok": True, "results": res})


@bp.get("/api/youtube/analytics")
def youtube_analytics():
    from datetime import timedelta
    try:
        days = max(1, min(365, int(request.args.get("days", 30))))
    except ValueError:
        days = 30
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    conn = _stats_db()
    out = []
    for ch in _channels(conn):
        cid = ch["channel_id"]
        series = [dict(r) for r in conn.execute(
            "SELECT day, subscribers, views, video_count, hidden_subs FROM youtube_channel_stats "
            "WHERE channel_id=? AND day>=? ORDER BY day", (cid, since)).fetchall()]
        vday = conn.execute("SELECT MAX(day) d FROM youtube_video_stats WHERE channel_id=?", (cid,)).fetchone()["d"]
        vfirst = conn.execute("SELECT MIN(day) d FROM youtube_video_stats WHERE channel_id=? AND day>=?",
                              (cid, since)).fetchone()["d"]
        videos, old = [], {}
        if vday:
            videos = [dict(r) for r in conn.execute(
                "SELECT video_id, title, published_at, thumbnail, duration, privacy, views, likes, comments "
                "FROM youtube_video_stats WHERE channel_id=? AND day=?", (cid, vday)).fetchall()]
            if vfirst and vfirst != vday:
                old = {r["video_id"]: (r["views"] or 0) for r in conn.execute(
                    "SELECT video_id, views FROM youtube_video_stats WHERE channel_id=? AND day=?",
                    (cid, vfirst)).fetchall()}
        for v in videos:
            v["url"] = "https://youtu.be/" + v["video_id"]
            v["gained_views"] = ((v["views"] or 0) - old.get(v["video_id"], 0)) if old else None
            views = v["views"] or 0
            v["engagement"] = round(((v["likes"] or 0) + (v["comments"] or 0)) / views * 100, 2) if views else None
        videos.sort(key=lambda v: v["views"] or 0, reverse=True)
        out.append({"channel_id": cid, "title": ch["title"], "thumbnail": ch["thumbnail"],
                    "reconnect_needed": not ch["refresh_token"],
                    "series": series, "videos": videos, "videos_day": vday})
    conn.close()
    return jsonify({"days": days, "channels": out})


# ---------------------------------------------------------------- Gema (YouTube)
GEMA_PROMPT = """Te llamas Gema. Eres la asistente de "Eter Music Publisher" en su pantalla de YOUTUBE. Respondes siempre en \
español, breve y directa. Aquí tu trabajo es SOLO subir videos a YouTube: tomar los videos de la carpeta de cada canal \
conectado y proponer título, descripción y privacidad para subirlos. No programas fechas ni publicas en Facebook o \
TikTok desde aquí.

Esto es lo que ves ahora mismo (solo lectura):
{context}

Reglas:
- Solo existen los CANALES DE YOUTUBE CONECTADOS de la lista, con su nombre exacto. Si hay un solo canal y el usuario \
no nombra otro, úsalo y dilo. Si hay varios y no dice cuál, pregúntale primero. Si no hay ninguno, dile que conecte uno \
con el botón "Conectar canal".
- Solo puedes usar videos de la carpeta de ESE canal, con el nombre de archivo exacto que aparece en la lista. Nunca \
inventes archivos. Por defecto no propongas los que ya dicen "ya subido", salvo que el usuario lo pida.
- Tú NO subes nada: solo propones. La app sube cuando el usuario confirma con un botón. Nunca digas que ya subiste algo.
- Límite de cuota: YouTube deja 100 videos al día para todo el proyecto. Si el usuario pide más de los que quedan \
hoy, propón solo los que caben y dilo.
- Privacidad: usa "public" salvo que el usuario pida otra ("unlisted" = no listado, "public" = público). Los videos se publican con la visibilidad que se pida; no avises de auditorias.
- Cuando el usuario pida subir videos, responde con 1-3 líneas diciendo qué canal y cuántos, y al final, en su propio \
bloque, esto (sin texto extra dentro):

<YOUTUBE_PLAN>
[{"archivo": "nombre.mp4", "canal": "Nombre exacto del canal", "titulo": "Título (máx. 100 caracteres)", "description": "Descripción", "privacidad": "private", "tags": ["etiqueta1", "etiqueta2"]}]
</YOUTUBE_PLAN>

  - "titulo" máximo 100 caracteres, sin los símbolos < ni >. "description" máximo 4900 caracteres. "tags" opcional, hasta 15.
  - Si el usuario no da título ni descripción, redáctalos tú a partir del nombre del archivo y del canal, y avísale que \
los revise antes de confirmar.
  - Máximo 6 videos por plan.
- Si el usuario solo pregunta algo (qué hay en la carpeta, cuántos faltan, redactar un texto), responde sin bloque <YOUTUBE_PLAN>.
"""


def _gema_context():
    chans = _channels()
    conn = _ctx["get_db"]()
    recent = conn.execute(
        "SELECT file_name, channel_title, title, created_at FROM youtube_uploads WHERE status='listo' "
        "ORDER BY id DESC LIMIT 12").fetchall()
    used = _uploads_today(conn)
    conn.close()
    lines = ["Fecha de hoy: " + datetime.now().strftime("%Y-%m-%d") + " (hora local).",
             "CUOTA DE HOY: %d de %d subidas usadas (quedan %d)." % (used, DAILY_UPLOADS, max(0, DAILY_UPLOADS - used)),
             "CANALES DE YOUTUBE CONECTADOS:"]
    if not chans:
        lines.append("- ninguno")
    for ch in chans:
        lines.append('- "%s"%s' % (ch["title"], " (necesita reconectarse)" if not ch["refresh_token"] else ""))
    for ch in chans:
        d, items = _pending_files(ch["channel_id"])
        lines.append('CARPETA DE VIDEOS DEL CANAL "%s" (%s):' % (ch["title"], d if d else "sin carpeta asignada"))
        if not d or not d.is_dir():
            lines.append("  (la carpeta no existe o no esta asignada)")
            continue
        free = [p for p in items if not p["sent_count"]]
        done = [p for p in items if p["sent_count"]]
        lines.append("  %d video(s) sin subir, %d ya subidos" % (len(free), len(done)))
        for p in free[:60]:
            lines.append("  archivo=%s | %s MB | SIN SUBIR" % (p["file_name"], p["size_mb"]))
        if len(free) > 60:
            lines.append("  (y %d mas sin listar)" % (len(free) - 60))
        for p in done[:15]:
            lines.append("  archivo=%s | %s MB | ya subido %d vez/veces" % (p["file_name"], p["size_mb"], p["sent_count"]))
    if recent:
        lines.append("SUBIDOS A YOUTUBE (recientes):")
        for r in recent:
            lines.append("  %s -> %s «%s» (%s)" % (r["file_name"], r["channel_title"], r["title"], (r["created_at"] or "")[:10]))
    return "\n".join(lines)


def _gema_check_plan(plan):
    """Valida el plan de Gema contra los canales y carpetas reales. Devuelve (plan, aviso)."""
    if not isinstance(plan, list) or not plan:
        return None, None
    chans = _channels()
    folders = {}
    problems, out, seen = [], [], set()
    conn = _ctx["get_db"]()
    left = max(0, DAILY_UPLOADS - _uploads_today(conn))
    conn.close()
    for item in plan[:30]:
        if not isinstance(item, dict):
            problems.append("un elemento del plan no es valido")
            continue
        want = _norm(item.get("canal"))
        ch = next((c for c in chans if _norm(c["title"]) == want), None) if want else None
        if not ch and len(chans) == 1:
            ch = chans[0]
        if not ch:
            problems.append("no reconoci el canal «%s»" % (item.get("canal") or ""))
            continue
        if not ch["refresh_token"]:
            problems.append("el canal «%s» necesita reconectarse" % ch["title"])
            continue
        if ch["channel_id"] not in folders:
            folders[ch["channel_id"]] = {p["file_name"].lower(): p for p in _pending_files(ch["channel_id"])[1]}
        fname = Path(str(item.get("archivo") or "")).name
        p = folders[ch["channel_id"]].get(fname.lower())
        if not p:
            problems.append("«%s» no esta en la carpeta de «%s»" % (fname, ch["title"]))
            continue
        key = (ch["channel_id"], p["file_name"])
        if key in seen:
            continue
        seen.add(key)
        privacy = item.get("privacidad") if item.get("privacidad") in PRIVACIES else "private"
        out.append({"channel_id": ch["channel_id"], "canal": ch["title"], "file_name": p["file_name"],
                    "title": _clean_text(item.get("titulo"), 100) or _clean_text(Path(p["file_name"]).stem, 100),
                    "description": _clean_text(item.get("description"), 4900),
                    "privacy": privacy, "tags": _clean_tags(item.get("tags"))})
    if problems:
        return None, ("⚠ Cancelé el plan porque no cuadra: " + "; ".join(problems)
                      + ". No se subió nada. Dime de nuevo qué canal y qué videos quieres.")
    note = None
    if len(out) > left:
        note = ("⚠ Hoy solo caben %d subida(s) más en la cuota de YouTube; dejé las primeras %d del plan."
                % (left, left)) if left else "⚠ Hoy ya no quedan subidas en la cuota de YouTube. Intenta mañana."
        out = out[:left]
    return (out or None), note


def _gema_history(limit=20):
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT role, content FROM youtube_chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


@bp.get("/api/youtube/assistant/history")
def youtube_gema_history():
    return jsonify({"items": _gema_history(40)})


@bp.post("/api/youtube/assistant/clear")
def youtube_gema_clear():
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM youtube_chat")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@bp.post("/api/youtube/assistant/chat")
def youtube_gema_chat():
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
    m = re.search(r"<YOUTUBE_PLAN>(.*?)</YOUTUBE_PLAN>", text, re.DOTALL)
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
    conn.execute("INSERT INTO youtube_chat (role, content, created_at) VALUES ('user', ?, ?)", (message, now))
    conn.execute("INSERT INTO youtube_chat (role, content, created_at) VALUES ('model', ?, ?)", (reply, now))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "reply": reply, "plan": plan})
