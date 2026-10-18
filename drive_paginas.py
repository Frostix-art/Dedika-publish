"""Drive propio por pagina (OAuth).

Cada pagina puede tener su propio Google Drive: se autoriza UNA vez con la cuenta de Google de esa pagina
y la app actua como ella. Los videos se guardan en el Drive de esa cuenta (el espacio cuenta contra ella).
Las paginas sin Drive propio siguen en la carpeta general (cuenta de servicio, drive_storage.py).

- Tabla `paginas_drive` (una fila por pagina): carpeta de la pagina, correo de la cuenta, estado y el
  refresh_token CIFRADO con crypto_tokens (Fernet, ENCRYPTION_KEY). Nunca se guarda ni se devuelve en claro.
- Variables de entorno: GOOGLE_OAUTH_CLIENT_ID y GOOGLE_OAUTH_CLIENT_SECRET (cliente OAuth de Google Cloud).
  Opcional: GOOGLE_OAUTH_REDIRECT_URI para fijar la direccion de retorno (si no, se deduce del host).
- Flujo: GET /api/drive/oauth/start -> Google -> GET /api/drive/oauth/callback (crea la carpeta de la
  pagina, YA PUBLICADOS y BANCO DE HISTORIAS dentro de ese Drive y guarda el permiso).
"""
import html
import os
import threading
import time
from urllib.parse import quote, urlencode

import requests
from flask import Blueprint, current_app, jsonify, request

import crypto_tokens
import drive_storage
import registro_videos as reg

bp = Blueprint("drive_paginas", __name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
ABOUT_URL = "https://www.googleapis.com/drive/v3/about"
SCOPE = "https://www.googleapis.com/auth/drive"
CALLBACK_PATH = "/api/drive/oauth/callback"
STATE_SEG = 900  # el enlace de autorizacion vale 15 minutos

_COLS = ("nombre", "folder_id", "email", "refresh_token", "estado", "error",
         "ultima_verificacion", "creado", "cuota_usada", "cuota_limite")
_tablas_ok = set()
_cache = {"t": 0.0, "filas": {}}
_cache_lock = threading.Lock()
_CACHE_SEG = 20


# --------------------------------------------------------------------------- tabla
def _conn():
    conn = reg._conn()
    clave = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or "local"
    if clave not in _tablas_ok:
        conn.execute("CREATE TABLE IF NOT EXISTS paginas_drive ("
                     "clave TEXT PRIMARY KEY, nombre TEXT, folder_id TEXT NOT NULL DEFAULT '', email TEXT, "
                     "refresh_token TEXT, estado TEXT, error TEXT, ultima_verificacion TEXT, creado TEXT, "
                     "cuota_usada INTEGER, cuota_limite INTEGER)")
        conn.commit()
        _tablas_ok.add(clave)
    return conn


def _invalidar():
    with _cache_lock:
        _cache["t"] = 0.0


def _filas(forzar=False):
    with _cache_lock:
        if not forzar and time.time() - _cache["t"] < _CACHE_SEG:
            return _cache["filas"]
    conn = _conn()
    try:
        rows = conn.execute("SELECT clave, " + ", ".join(_COLS) + " FROM paginas_drive").fetchall()
    finally:
        conn.close()
    filas = {r["clave"]: {k: r[k] for k in _COLS} for r in rows}
    with _cache_lock:
        _cache["filas"], _cache["t"] = filas, time.time()
    return filas


def _upsert(clave, **campos):
    """Crea o actualiza la fila de una pagina. Los nombres de campo vienen del codigo, nunca del usuario."""
    conn = _conn()
    try:
        if conn.execute("SELECT clave FROM paginas_drive WHERE clave=?", (clave,)).fetchone():
            sets = ", ".join(f"{k}=?" for k in campos)
            conn.execute(f"UPDATE paginas_drive SET {sets} WHERE clave=?", (*campos.values(), clave))
        else:
            datos = {k: None for k in _COLS}
            datos.update(folder_id="", estado="conectada", creado=_ahora())
            datos.update(campos)
            conn.execute("INSERT INTO paginas_drive (clave, " + ", ".join(_COLS) + ") VALUES (?" + ",?" * len(_COLS) + ")",
                         (clave, *[datos[k] for k in _COLS]))
        conn.commit()
    finally:
        conn.close()
        _invalidar()


def _borrar(clave):
    conn = _conn()
    try:
        conn.execute("DELETE FROM paginas_drive WHERE clave=?", (clave,))
        conn.commit()
    finally:
        conn.close()
        _invalidar()


def _ahora():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# --------------------------------------------------------------------------- consultas (las usa drive_storage / drive_sync)
def cuentas():
    """Claves de las paginas con Drive propio listo (tienen carpeta y permiso guardado)."""
    return [c for c, f in _filas().items() if f["folder_id"] and f["refresh_token"]]


def carpeta(clave):
    f = _filas().get(clave)
    return (f or {}).get("folder_id") or None


def estado_de(clave):
    f = _filas().get(clave)
    return (f or {}).get("estado")


def cuenta_de_pagina(nombre):
    """Clave de la pagina con Drive propio que corresponde a este nombre (o a esta clave); None si usa la carpeta general."""
    filas = _filas()
    if not filas or not nombre:
        return None
    if nombre in filas and filas[nombre]["folder_id"]:
        return nombre
    clave = reg._clave_pagina(reg.RAIZ, nombre)
    if clave and clave in filas and filas[clave]["folder_id"]:
        return clave
    return None


def _cliente():
    return (os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or "").strip(), (os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or "").strip()


def credenciales(clave):
    """Credenciales de Google de la cuenta de la pagina (se renuevan solas con el refresh_token)."""
    from google.oauth2.credentials import Credentials
    f = _filas().get(clave)
    if not f or not f["refresh_token"]:
        raise RuntimeError("La pagina no tiene un Drive propio conectado")
    cid, secreto = _cliente()
    if not cid or not secreto:
        raise RuntimeError("Faltan GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET en el entorno")
    return Credentials(token=None, refresh_token=crypto_tokens.decrypt(f["refresh_token"]), token_uri=TOKEN_URL,
                       client_id=cid, client_secret=secreto, scopes=[SCOPE])


def _url_carpeta(f):
    if not f or not f.get("folder_id"):
        return None
    url = drive_storage.folder_url(f["folder_id"])
    return url + "?authuser=" + quote(f["email"]) if f.get("email") else url  # authuser: abre con esa cuenta si ya esta iniciada


def info_cuenta(clave):
    """Datos publicos de una pagina con Drive propio (sin ningun secreto)."""
    f = _filas().get(clave)
    if not f:
        return {}
    cuota = None
    if f["cuota_usada"] is not None:
        cuota = {"usada": int(f["cuota_usada"]), "limite": int(f["cuota_limite"]) if f["cuota_limite"] else None}
    return {"nombre": f["nombre"], "email": f["email"], "estado": f["estado"], "error": f["error"] or None,
            "carpeta_url": _url_carpeta(f), "cuota": cuota, "ultima_verificacion": f["ultima_verificacion"]}


def estado_pagina(clave):
    """Bloque `drive` de cada tarjeta de /api/paginas."""
    f = _filas().get(clave) if clave else None
    if not f or not f["folder_id"]:
        return {"conectado": False, "estado": "general", "email": None, "carpeta_url": None, "error": None, "cuota": None}
    return dict(info_cuenta(clave), conectado=True)


def marcar_ok(clave):
    f = _filas().get(clave)
    if f and (f["estado"] != "conectada" or f["error"]):
        _upsert(clave, estado="conectada", error="")


def marcar_error(clave, exc):
    """Anota por que fallo Drive en esta pagina, para que la tarjeta lo diga en vez de fallar en silencio."""
    texto = str(exc)
    status = getattr(getattr(exc, "resp", None), "status", None)
    if "invalid_grant" in texto or exc.__class__.__name__ == "RefreshError" or isinstance(exc, crypto_tokens.TokenCryptoError):
        estado = "reautorizar"  # el permiso se revoco o caduco
    elif status in (403, 404):
        estado = "sin_acceso"   # la carpeta ya no existe o no se puede abrir
    else:
        estado = "error"
    if clave in _filas():
        _upsert(clave, estado=estado, error=texto[:300], ultima_verificacion=_ahora())
        if estado == "reautorizar":
            drive_storage.olvidar_cuenta(clave)
    return estado


# --------------------------------------------------------------------------- OAuth
def _redirect_uri():
    """Direccion a la que vuelve Google. Debe estar registrada tal cual en el cliente OAuth."""
    fija = (os.environ.get("GOOGLE_OAUTH_REDIRECT_URI") or "").strip()
    if fija:
        return fija
    dominio = (os.environ.get("RAILWAY_PUBLIC_DOMAIN") or "").strip()
    if dominio:
        return "https://" + dominio + CALLBACK_PATH
    host = request.headers.get("X-Forwarded-Host") or request.host
    proto = (request.headers.get("X-Forwarded-Proto") or request.scheme).split(",")[0].strip()
    host = host.replace("127.0.0.1", "localhost")  # Google solo tiene registrado localhost
    return f"{proto}://{host}{CALLBACK_PATH}"


def _firmador():
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(current_app.secret_key, salt="drive-oauth")


@bp.get("/api/drive/oauth/start")
def oauth_start():
    """Devuelve la direccion de Google para autorizar el Drive de una pagina."""
    clave = request.args.get("clave", "")
    cfg = reg.cargar_paginas()
    if clave not in cfg:
        return jsonify({"ok": False, "message": "Esa pagina no existe en el registro."}), 404
    cid, secreto = _cliente()
    if not cid or not secreto:
        return jsonify({"ok": False, "message": "Faltan GOOGLE_OAUTH_CLIENT_ID y GOOGLE_OAUTH_CLIENT_SECRET en el entorno."}), 400
    redirect = _redirect_uri()
    state = _firmador().dumps({"c": clave, "r": redirect})
    url = AUTH_URL + "?" + urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent select_account", "state": state})
    return jsonify({"ok": True, "url": url, "redirect_uri": redirect})


def _pagina(titulo, texto, ok=True):
    color = "#16a34a" if ok else "#dc2626"
    destino = '<meta http-equiv="refresh" content="4;url=/paginas">' if ok else ""
    return ("<!doctype html><html lang='es'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"{destino}<title>{html.escape(titulo)}</title></head>"
            "<body style='font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;display:flex;align-items:center;"
            "justify-content:center;min-height:100vh;margin:0'>"
            f"<div style='max-width:460px;padding:32px;text-align:center'><h2 style='color:{color}'>{html.escape(titulo)}</h2>"
            f"<p style='line-height:1.5'>{html.escape(texto)}</p>"
            "<p><a href='/paginas' style='color:#38bdf8'>Volver a Paginas</a></p></div></body></html>")


@bp.get(CALLBACK_PATH)
def oauth_callback():
    """Retorno de Google. Es ruta publica (el navegador puede llegar sin sesion si cambio de localhost a 127.0.0.1):
    la protege el `state`, que solo se entrega a un usuario con sesion y vence a los 15 minutos."""
    if request.args.get("error"):
        return _pagina("No se conecto el Drive", request.args.get("error_description") or request.args.get("error"), False), 400
    code = request.args.get("code", "")
    try:
        datos = _firmador().loads(request.args.get("state", ""), max_age=STATE_SEG)
        clave, redirect = datos["c"], datos["r"]
    except Exception:  # noqa: BLE001
        return _pagina("Solicitud no valida", "El enlace de autorizacion vencio o es incorrecto. Vuelve a pulsar Conectar Drive.", False), 400
    cfg = reg.cargar_paginas()
    if not code or clave not in cfg:
        return _pagina("Solicitud no valida", "Falta el codigo de Google o la pagina ya no existe.", False), 400
    cid, secreto = _cliente()
    try:
        r = requests.post(TOKEN_URL, data={"code": code, "client_id": cid, "client_secret": secreto,
                                           "redirect_uri": redirect, "grant_type": "authorization_code"}, timeout=30)
        j = r.json() if r.content else {}
        if r.status_code != 200:
            raise RuntimeError(j.get("error_description") or j.get("error") or r.text[:200])
        if SCOPE not in (j.get("scope") or "").split():
            raise RuntimeError("No diste permiso para usar Google Drive. Vuelve a conectar y deja marcada esa casilla.")
        acceso = j["access_token"]
        about = requests.get(ABOUT_URL, params={"fields": "user(emailAddress),storageQuota(limit,usage)"},
                             headers={"Authorization": "Bearer " + acceso}, timeout=30).json()
        email = ((about.get("user") or {}).get("emailAddress") or "").strip()
        cuota = about.get("storageQuota") or {}
        previo = _filas(True).get(clave)
        refresh = j.get("refresh_token")
        if not refresh and previo and previo["refresh_token"]:
            refresh = crypto_tokens.decrypt(previo["refresh_token"])
        if not refresh:
            raise RuntimeError("Google no entrego un permiso permanente. Vuelve a conectar y acepta todo lo que pide.")
        if previo and previo["folder_id"] and previo["email"] and email and previo["email"].lower() != email.lower():
            return _pagina("Esta pagina ya tiene otro Drive",
                           f"Esta pagina ya guarda sus videos en el Drive de {previo['email']}. Pulsa Desconectar en su tarjeta "
                           f"y conecta de nuevo si quieres cambiar de cuenta.", False), 409
        nombre = cfg[clave].get("nombre") or clave
        _upsert(clave, nombre=nombre, email=email or None, refresh_token=crypto_tokens.encrypt(refresh), estado="conectada",
                error="", ultima_verificacion=_ahora(),
                cuota_usada=int(cuota["usage"]) if str(cuota.get("usage", "")).isdigit() else None,
                cuota_limite=int(cuota["limit"]) if str(cuota.get("limit", "")).isdigit() else None)
        drive_storage.olvidar_cuenta(clave)
        fid = previo["folder_id"] if previo and previo["folder_id"] else None
        if not fid:
            fid, _creada = drive_storage.asegurar_carpeta_cuenta(drive_storage.folder_name_for(nombre), clave)
            _upsert(clave, folder_id=fid)
        drive_storage.ensure_story_folder(fid, clave)
        drive_storage.published_folder_id(create=True, cuenta=clave)
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] no se pudo conectar el Drive de {clave}: {exc}")
        return _pagina("No se pudo conectar el Drive", str(exc)[:300], False), 500
    if reg.modo_db():
        def _sincronizar():
            try:
                import drive_sync
                drive_sync.sincronizar()
            except Exception as exc:  # noqa: BLE001
                print(f"[drive] no se pudo sincronizar tras conectar {clave}: {exc}")
        threading.Thread(target=_sincronizar, daemon=True).start()
    return _pagina("Drive conectado", f"«{cfg[clave].get('nombre') or clave}» ahora guarda sus videos en el Drive de {email or 'esa cuenta'}. "
                                       "En unos segundos vuelves a la app.")


# --------------------------------------------------------------------------- endpoints de la tarjeta
@bp.get("/api/drive/estado")
def drive_estado():
    cid, secreto = _cliente()
    return jsonify({"oauth_configurado": bool(cid and secreto), "cifrado": crypto_tokens.enabled(),
                    "redirect_uri": _redirect_uri(),
                    "paginas": {c: info_cuenta(c) for c in cuentas()}})


@bp.post("/api/drive/probar")
def drive_probar():
    """Comprueba que el permiso sigue vivo y la carpeta existe; refresca el espacio usado."""
    clave = (request.get_json(force=True, silent=True) or {}).get("clave", "")
    f = _filas(True).get(clave)
    if not f or not f["folder_id"]:
        return jsonify({"ok": False, "message": "Esa pagina no tiene Drive propio."}), 404
    try:
        svc = drive_storage.service(clave)
        about = svc.about().get(fields="storageQuota(limit,usage)").execute()
        carpeta_ = svc.files().get(fileId=f["folder_id"], supportsAllDrives=True, fields="id,trashed").execute()
        if carpeta_.get("trashed"):
            raise RuntimeError("La carpeta de la pagina esta en la papelera de Drive.")
        cuota = about.get("storageQuota") or {}
        _upsert(clave, estado="conectada", error="", ultima_verificacion=_ahora(),
                cuota_usada=int(cuota["usage"]) if str(cuota.get("usage", "")).isdigit() else None,
                cuota_limite=int(cuota["limit"]) if str(cuota.get("limit", "")).isdigit() else None)
        return jsonify({"ok": True, "drive": estado_pagina(clave)})
    except Exception as exc:  # noqa: BLE001
        estado = marcar_error(clave, exc)
        return jsonify({"ok": False, "estado": estado, "message": str(exc)[:300], "drive": estado_pagina(clave)})


@bp.post("/api/drive/desconectar")
def drive_desconectar():
    """Quita el Drive propio de la pagina: vuelve a la carpeta general. No borra nada de Drive."""
    clave = (request.get_json(force=True, silent=True) or {}).get("clave", "")
    f = _filas(True).get(clave)
    if not f:
        return jsonify({"ok": False, "message": "Esa pagina no tiene Drive propio."}), 404
    try:  # revocar el permiso en Google (si falla no importa: igual se borra de aqui)
        if f["refresh_token"]:
            requests.post(REVOKE_URL, data={"token": crypto_tokens.decrypt(f["refresh_token"])}, timeout=15)
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] no se pudo revocar el permiso de {clave}: {exc}")
    _borrar(clave)
    drive_storage.olvidar_cuenta(clave)
    return jsonify({"ok": True})


# --------------------------------------------------------------------------- subir videos desde la app
# El navegador sube el archivo DIRECTO a Google (subida reanudable por pedazos): asi el video no pasa por
# Railway. Aqui solo se abre la sesion de subida con el permiso de la cuenta de la pagina.
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
DESTINOS = ("videos", "historias")


def _nombre_seguro(nombre):
    nombre = os.path.basename(str(nombre or "").replace("\\", "/")).strip()
    return "".join(ch for ch in nombre if ch not in '<>:"|?*\x00' and ord(ch) >= 32)[:200]


def _token_acceso(clave):
    from google.auth.transport.requests import Request
    creds = credenciales(clave)
    creds.refresh(Request())
    return creds.token


@bp.post("/api/drive/subir/iniciar")
def subir_iniciar():
    """Abre una sesion de subida en el Drive de la pagina y devuelve su direccion (el navegador sube a ella)."""
    d = request.get_json(force=True, silent=True) or {}
    clave, destino = d.get("clave", ""), d.get("destino") or "videos"
    nombre = _nombre_seguro(d.get("nombre"))
    tipo = (d.get("tipo") or "video/mp4")[:100]
    try:
        tamano = int(d.get("tamano") or 0)
    except (TypeError, ValueError):
        tamano = 0
    f = _filas(True).get(clave)
    if not f or not f["folder_id"] or not f["refresh_token"]:
        return jsonify({"ok": False, "message": "Esa pagina no tiene Drive propio conectado."}), 404
    if f["estado"] == "reautorizar":
        return jsonify({"ok": False, "message": "Hay que volver a autorizar la cuenta de Drive de esta pagina."}), 409
    if destino not in DESTINOS:
        return jsonify({"ok": False, "message": "Destino no valido."}), 400
    if not nombre or os.path.splitext(nombre)[1].lower() not in drive_storage.VIDEO_EXTS:
        return jsonify({"ok": False, "message": "Solo se pueden subir videos (" + ", ".join(sorted(drive_storage.VIDEO_EXTS)) + ")."}), 400
    if tamano <= 0:
        return jsonify({"ok": False, "message": "El archivo esta vacio."}), 400
    try:
        padre = f["folder_id"]
        if destino == "historias":
            padre, _creada = drive_storage.ensure_story_folder(padre, clave)
        headers = {"Authorization": "Bearer " + _token_acceso(clave), "Content-Type": "application/json; charset=UTF-8",
                   "X-Upload-Content-Type": tipo, "X-Upload-Content-Length": str(tamano)}
        origen = request.headers.get("Origin")
        if origen:
            headers["Origin"] = origen  # Google solo deja subir desde el navegador a la direccion que abrio la sesion
        r = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "supportsAllDrives": "true"}, headers=headers,
                          json={"name": nombre, "parents": [padre]}, timeout=30)
        if r.status_code != 200 or not r.headers.get("Location"):
            try:
                detalle = (r.json().get("error") or {}).get("message") or r.text[:200]
            except Exception:  # noqa: BLE001
                detalle = r.text[:200]
            if r.status_code in (401, 403) and "quota" not in detalle.lower():
                marcar_error(clave, RuntimeError(detalle))
            return jsonify({"ok": False, "message": "Google no abrio la subida: " + detalle}), 502
        return jsonify({"ok": True, "url": r.headers["Location"], "nombre": nombre})
    except Exception as exc:  # noqa: BLE001
        estado = marcar_error(clave, exc)
        return jsonify({"ok": False, "estado": estado, "message": str(exc)[:300]}), 500


@bp.post("/api/drive/subir/terminar")
def subir_terminar():
    """Se llama al acabar de subir: refresca el espacio usado y sincroniza para que el video entre a la cola."""
    clave = (request.get_json(force=True, silent=True) or {}).get("clave", "")
    if not _filas(True).get(clave):
        return jsonify({"ok": False, "message": "Esa pagina no tiene Drive propio."}), 404

    def _trabajo():
        try:
            about = drive_storage.service(clave).about().get(fields="storageQuota(limit,usage)").execute()
            cuota = about.get("storageQuota") or {}
            _upsert(clave, ultima_verificacion=_ahora(),
                    cuota_usada=int(cuota["usage"]) if str(cuota.get("usage", "")).isdigit() else None,
                    cuota_limite=int(cuota["limit"]) if str(cuota.get("limit", "")).isdigit() else None)
        except Exception as exc:  # noqa: BLE001
            print(f"[drive] no se pudo refrescar el espacio de {clave}: {exc}")
        if reg.modo_db():
            try:
                import drive_sync
                drive_sync.sincronizar()
            except Exception as exc:  # noqa: BLE001
                print(f"[drive] no se pudo sincronizar tras subir en {clave}: {exc}")
    threading.Thread(target=_trabajo, daemon=True).start()
    return jsonify({"ok": True})
