"""Drive por grupo: cada grupo conecta SU cuenta de Google Drive (obligatorio) y el espacio se gasta en esa cuenta.

Como funciona:
- "Conectar Drive" lleva a Google (OAuth, acceso offline). El permiso de renovacion (refresh token) se guarda CIFRADO en Postgres.
- Al conectar se crea (o se reutiliza) en esa cuenta la carpeta DEDIKA APP y dentro YA PUBLICADOS (la cache de lo ya publicado).
- La app NO guarda archivos ni los recibe: lista las carpetas en vivo desde Drive (por eso los nombres salen identicos a Drive)
  y la subida va del navegador directo a Google (sesion de subida reanudable que abre este servidor).
- La app solo puede tocar lo que esta dentro de DEDIKA APP de cada cuenta. Cada usuario solo ve los Drive de sus grupos.
"""
import re
import secrets
import time
from urllib.parse import urlencode

import requests
from flask import Blueprint, Response, current_app, jsonify, redirect, request, stream_with_context
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import auth, cifrado, config
from .auth import current_user
from .db import ahora

bp = Blueprint("drive", __name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/drive/v3"
SUBIDA = "https://www.googleapis.com/upload/drive/v3/files"
CALLBACK = "/api/drive/oauth/callback"
SCOPE_DRIVE = "https://www.googleapis.com/auth/drive"
SCOPES = "openid email " + SCOPE_DRIVE
COOKIE = "dk_drive"
CARPETA = "application/vnd.google-apps.folder"
RAIZ = "DEDIKA APP"
PUBLICADOS = "YA PUBLICADOS"
BANCO_HISTORIAS = "BANCO DE HISTORIAS"
IMAGENES = "IMAGENES"
MAX_NOMBRE = 200
MAX_BYTES = 10 * 1024 ** 3        # tope por archivo
MAX_CONTADAS = 40                 # carpetas a las que se les cuentan los archivos en cada listado
MAX_ARBOL = 12                    # niveles de carpetas que se recorren hacia arriba
LOTE_VACIAR = 60                  # borrados por llamada al vaciar la cache
ID_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,120}$")
CAMPOS = "id,name,mimeType,size,modifiedTime,webViewLink,thumbnailLink,videoMediaMetadata(durationMillis)"

_tokens = {}  # grupo_id -> (access_token, vence). Solo en memoria; el refresh token vive cifrado en Postgres.


class DriveError(Exception):
    def __init__(self, mensaje, estado=502, reautorizar=False):
        super().__init__(mensaje)
        self.mensaje, self.estado, self.reautorizar = mensaje, estado, reautorizar


@bp.errorhandler(DriveError)
def _error_drive(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _http(metodo, url, **kw):
    """Todas las llamadas a Google pasan por aqui (se sustituye en las pruebas)."""
    kw.setdefault("timeout", 30)
    return requests.request(metodo, url, **kw)


def _redirect_uri():
    base = _cfg()["APP_URL"] or request.host_url.rstrip("/")
    return base + CALLBACK


def _firmador():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="drive-oauth")


# --------------------------------------------------------------------------- datos
def _grupo(usuario_id, grupo_id):
    f = _db().uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, usuario_id))
    if not f:
        raise DriveError("Ese grupo no existe.", 404)
    return f


def _cuenta(grupo_id):
    """La cuenta de Drive del grupo (ya comprobado que es del usuario) o error claro."""
    u = current_user()
    _grupo(u["id"], grupo_id)
    c = _db().uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        raise DriveError("Este grupo todavía no tiene Drive conectado.", 409)
    return c


def _publica(c):
    if not c:
        return {"conectado": False}
    return {"conectado": True, "email": c["email"], "foto": c["foto"], "estado": c["estado"], "conectado_en": c["conectado"],
            "verificado": c["verificado"]}


def _marcar(grupo_id, estado):
    _db().run("UPDATE drive_cuentas SET estado = %s WHERE grupo_id = %s", (estado, grupo_id))
    _tokens.pop(grupo_id, None)


# --------------------------------------------------------------------------- acceso a Google
def _token(c):
    t = _tokens.get(c["grupo_id"])
    if t and t[1] > time.time() + 60:
        return t[0]
    refresh = cifrado.descifrar(_cfg(), c["refresh_enc"])
    if not refresh:
        _marcar(c["grupo_id"], "reautorizar")
        raise DriveError("Hay que volver a autorizar esta cuenta de Drive.", 401, reautorizar=True)
    try:
        r = _http("POST", TOKEN_URL, data={"client_id": _cfg()["GOOGLE_CLIENT_ID"], "client_secret": _cfg()["GOOGLE_CLIENT_SECRET"],
                                           "refresh_token": refresh, "grant_type": "refresh_token"})
    except requests.RequestException:
        raise DriveError("No pude comunicarme con Google. Inténtalo de nuevo en un momento.")
    if r.status_code != 200:
        if r.status_code in (400, 401) and "invalid_grant" in r.text:
            _marcar(c["grupo_id"], "reautorizar")
            raise DriveError("Google ya no tiene el permiso de esta cuenta. Hay que volver a autorizarla.", 401, reautorizar=True)
        raise DriveError("Google no pudo renovar el acceso ahora. Inténtalo de nuevo en un momento.")
    j = r.json()
    _tokens[c["grupo_id"]] = (j["access_token"], time.time() + int(j.get("expires_in", 3600)))
    if c["estado"] != "conectado":
        _db().run("UPDATE drive_cuentas SET estado = 'conectado' WHERE grupo_id = %s", (c["grupo_id"],))
    return j["access_token"]


def _traducir(r):
    """Convierte una respuesta de error de Google en un mensaje claro."""
    try:
        motivo = (r.json().get("error") or {}).get("errors", [{}])[0].get("reason", "")
    except (ValueError, AttributeError, IndexError):
        motivo = ""
    if r.status_code == 404:
        return DriveError("Eso ya no existe en Drive.", 404)
    if motivo in ("storageQuotaExceeded", "quotaExceeded"):
        return DriveError("La cuenta de Drive está llena. Libera espacio en Almacenamiento.", 507)
    if motivo in ("userRateLimitExceeded", "rateLimitExceeded") or r.status_code == 429:
        return DriveError("Google pide ir más despacio. Inténtalo en unos segundos.", 429)
    if r.status_code == 403:
        return DriveError("Google no permitió esa acción en Drive.", 403)
    return DriveError("Drive no respondió bien. Inténtalo de nuevo en un momento.")


def _api(c, metodo, ruta, **kw):
    """Llamada a la API de Drive con la cuenta del grupo. Devuelve el JSON (o {} si no hay cuerpo)."""
    extra = kw.pop("headers", None) or {}
    for intento in (1, 2):
        cab = dict(extra, Authorization="Bearer " + _token(c))
        try:
            r = _http(metodo, API + ruta, headers=cab, **kw)
        except requests.RequestException:
            raise DriveError("No pude comunicarme con Drive. Inténtalo de nuevo en un momento.")
        if r.status_code == 401 and intento == 1:
            _tokens.pop(c["grupo_id"], None)
            continue
        if r.status_code == 401:
            _marcar(c["grupo_id"], "reautorizar")
            raise DriveError("Hay que volver a autorizar esta cuenta de Drive.", 401, reautorizar=True)
        if r.status_code >= 400:
            raise _traducir(r)
        return r.json() if r.content else {}
    return {}


def _id(valor):
    v = str(valor or "")
    if not ID_VALIDO.match(v):
        raise DriveError("Carpeta o archivo no válido.", 400)
    return v


def _nombre(valor):
    n = " ".join(str(valor or "").split())[:MAX_NOMBRE]
    if not n:
        raise DriveError("Escribe un nombre.", 400)
    return n


def _cadena(c, elemento_id):
    """Camino desde DEDIKA APP hasta el elemento: [{id, nombre}, ...]. Si no esta dentro de DEDIKA APP, se rechaza."""
    elemento_id = _id(elemento_id)
    cadena, actual = [], elemento_id
    for _ in range(MAX_ARBOL):
        f = _api(c, "GET", f"/files/{actual}", params={"fields": "id,name,parents,trashed"})
        if f.get("trashed"):
            raise DriveError("Eso está en la papelera de Drive.", 404)
        cadena.append({"id": f["id"], "nombre": f.get("name", "")})
        if f["id"] == c["root_id"]:
            return list(reversed(cadena))
        padres = f.get("parents") or []
        if not padres:
            break
        actual = padres[0]
    raise DriveError("Eso está fuera de la carpeta DEDIKA APP de esta cuenta.", 403)


def _entrada(f):
    e = {"id": f["id"], "nombre": f.get("name", ""), "carpeta": f.get("mimeType") == CARPETA,
         "tamano": int(f["size"]) if f.get("size") else None, "modificado": f.get("modifiedTime"),
         "enlace": f.get("webViewLink"), "miniatura": f.get("thumbnailLink")}
    ms = (f.get("videoMediaMetadata") or {}).get("durationMillis")
    if ms:  # solo videos que Drive ya proceso; se omite si no esta (no cambia la forma anterior)
        try:
            e["duracion_seg"] = round(int(ms) / 1000, 1)
        except (TypeError, ValueError):
            pass
    return e


def _hijos(c, carpeta_id, tope=1000):
    salida, pagina = [], None
    while len(salida) < tope:
        params = {"q": f"'{carpeta_id}' in parents and trashed = false", "fields": f"nextPageToken,files({CAMPOS})",
                  "orderBy": "folder,name_natural", "pageSize": 200}
        if pagina:
            params["pageToken"] = pagina
        j = _api(c, "GET", "/files", params=params)
        salida += j.get("files", [])
        pagina = j.get("nextPageToken")
        if not pagina:
            break
    return salida


def _foto(c):
    """Foto de la cuenta de Google de este Drive (la API de Drive la entrega con el permiso que ya tenemos). None si no hay."""
    try:
        return (_api(c, "GET", "/about", params={"fields": "user(photoLink)"}).get("user") or {}).get("photoLink") or None
    except DriveError:
        return None


def _foto_con_token(access_token):
    """Lo mismo al conectar, cuando todavia no hay cuenta guardada: solo se tiene el access token recien canjeado."""
    try:
        r = _http("GET", API + "/about", headers={"Authorization": "Bearer " + access_token}, params={"fields": "user(photoLink)"})
        return ((r.json() or {}).get("user") or {}).get("photoLink") or None if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def _uso(c):
    j = _api(c, "GET", "/about", params={"fields": "storageQuota"}).get("storageQuota", {})
    limite = j.get("limit")
    return {"usado": int(j.get("usage") or 0), "limite": int(limite) if limite else None}


def _buscar_o_crear(token, nombre, padre):
    cab = {"Authorization": "Bearer " + token}
    q = f"name = '{nombre}' and mimeType = '{CARPETA}' and '{padre}' in parents and trashed = false"
    r = _http("GET", API + "/files", headers=cab, params={"q": q, "fields": "files(id)", "pageSize": 1})
    if r.status_code != 200:
        raise DriveError("No pude preparar las carpetas en Drive.")
    hallados = r.json().get("files") or []
    if hallados:
        return hallados[0]["id"]
    r = _http("POST", API + "/files", headers=cab, params={"fields": "id"},
              json={"name": nombre, "mimeType": CARPETA, "parents": [padre]})
    if r.status_code >= 400:
        raise _traducir(r)
    return r.json()["id"]


MAX_RAICES = 20   # grupos que pueden compartir una misma cuenta de Google (DEDIKA APP ... DEDIKA APP-20)


def _raiz_del_grupo(token, email, grupo_id):
    """Carpeta raiz de este grupo en esa cuenta de Google. Si otro grupo ya usa la misma cuenta, esta lleva -2, -3... (la primera
    libre) para no mezclar los videos de cada grupo. Si el grupo ya tenia esa cuenta conectada, conserva su carpeta."""
    previa = _db().uno("SELECT root_id FROM drive_cuentas WHERE grupo_id = %s AND email = %s", (grupo_id, email))
    if previa:
        return previa["root_id"]
    ocupadas = {f["root_id"] for f in _db().run("SELECT root_id FROM drive_cuentas WHERE email = %s AND grupo_id <> %s", (email, grupo_id))}
    for k in range(1, MAX_RAICES + 1):
        raiz = _buscar_o_crear(token, RAIZ if k == 1 else f"{RAIZ}-{k}", "root")
        if raiz not in ocupadas:
            return raiz
    raise DriveError("Esa cuenta de Google ya la usan demasiados grupos.", 409)


# --------------------------------------------------------------------------- conectar
def _volver(motivo, grupo_id=None):
    base = config.ruta_principal(current_app.config["DK"])
    destino = base + ("?drive=error&motivo=" + motivo if motivo else "?drive=ok&grupo=" + (grupo_id or ""))
    resp = redirect(destino)
    resp.delete_cookie(COOKIE, path="/api/drive")
    return resp


@bp.get("/api/drive/cuentas")
def cuentas():
    u = current_user()
    grupos = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (u["id"],))
    filas = {f["grupo_id"]: f for f in _db().run(
        "SELECT d.* FROM drive_cuentas d JOIN grupos g ON g.id = d.grupo_id WHERE g.usuario_id = %s", (u["id"],))}
    return jsonify({"cuentas": [dict(_publica(filas.get(g["id"])), grupo_id=g["id"]) for g in grupos]})


@bp.get("/api/drive/conectar/<grupo_id>")
def conectar(grupo_id):
    u = current_user()
    if not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"])):
        return _volver("grupo_no_existe")
    cfg = _cfg()
    if not config.google_listo(cfg):
        return _volver("google_no_configurado")
    nonce = secrets.token_urlsafe(16)
    estado = _firmador().dumps({"n": nonce, "g": grupo_id, "u": u["id"]})
    url = AUTH_URL + "?" + urlencode({
        "client_id": cfg["GOOGLE_CLIENT_ID"], "redirect_uri": _redirect_uri(), "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent select_account", "state": estado})
    resp = redirect(url)
    resp.set_cookie(COOKIE, nonce, max_age=600, httponly=True, secure=request.is_secure, samesite="Lax", path="/api/drive")
    return resp


def _canjear(code):
    """Cambia el codigo de Google por los tokens. Se sustituye en las pruebas."""
    cfg = _cfg()
    r = _http("POST", TOKEN_URL, data={"code": code, "client_id": cfg["GOOGLE_CLIENT_ID"], "client_secret": cfg["GOOGLE_CLIENT_SECRET"],
                                       "redirect_uri": _redirect_uri(), "grant_type": "authorization_code"})
    if r.status_code != 200:
        raise RuntimeError("Google rechazo el codigo: " + r.text[:200])
    return r.json()


@bp.get(CALLBACK)
def retorno():
    if request.args.get("error"):
        return _volver("cancelado")
    try:
        d = _firmador().loads(request.args.get("state", ""), max_age=600)
    except BadSignature:
        return _volver("estado_invalido")
    u = current_user()
    if (not u or d.get("u") != u["id"] or not request.args.get("code")
            or not secrets.compare_digest(str(d.get("n")), request.cookies.get(COOKIE, ""))):
        return _volver("estado_invalido")
    grupo_id = d["g"]
    if not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"])):
        return _volver("grupo_no_existe")
    try:
        tok = _canjear(request.args["code"])
        if SCOPE_DRIVE not in (tok.get("scope") or "").split():
            return _volver("faltan_permisos")
        if not tok.get("refresh_token"):
            return _volver("sin_permiso_offline")
        email = (auth._verificar_id_token(tok["id_token"]).get("email") or "").strip().lower()
        if not email:
            return _volver("google_fallo")
        # El Drive SI se puede compartir: dos grupos pueden usar la misma cuenta de Google. Cada grupo tiene su propia carpeta
        # (DEDIKA APP, DEDIKA APP-2, DEDIKA APP-3...) para no mezclar sus videos y poder ubicarse.
        raiz = _raiz_del_grupo(tok["access_token"], email, grupo_id)
        publicados = _buscar_o_crear(tok["access_token"], PUBLICADOS, raiz)
        _buscar_o_crear(tok["access_token"], BANCO_HISTORIAS, raiz)   # el banco de historias nace con el Drive, no a mano
        _buscar_o_crear(tok["access_token"], IMAGENES, raiz)          # igual la carpeta IMAGENES (fotos para Facebook)
        foto = _foto_con_token(tok["access_token"])
    except DriveError as e:
        print(f"[drive] no se pudieron preparar las carpetas: {e.mensaje}")
        return _volver("carpetas_fallo")
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] fallo al conectar: {exc}")
        return _volver("google_fallo")
    enc = cifrado.cifrar(_cfg(), tok["refresh_token"])
    _db().run("DELETE FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    _db().run("INSERT INTO drive_cuentas (grupo_id, email, foto, refresh_enc, estado, root_id, publicados_id, conectado, verificado) "
              "VALUES (%s, %s, %s, %s, 'conectado', %s, %s, %s, %s)", (grupo_id, email, foto, enc, raiz, publicados, ahora(), ahora()))
    _tokens.pop(grupo_id, None)
    return _volver(None, grupo_id)


@bp.delete("/api/drive/cuentas/<grupo_id>")
def desconectar(grupo_id):
    """Quita la conexion de este grupo. No borra nada en Drive."""
    u = current_user()
    _grupo(u["id"], grupo_id)
    c = _db().uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if c:
        refresh = cifrado.descifrar(_cfg(), c["refresh_enc"])
        if refresh:
            try:
                _http("POST", REVOKE_URL, data={"token": refresh}, timeout=10)
            except requests.RequestException:
                pass  # si Google no responde, igual se quita de aqui
        _db().run("DELETE FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    _tokens.pop(grupo_id, None)
    return jsonify({"cuenta": {"conectado": False, "grupo_id": grupo_id}})


@bp.get("/api/drive/cuentas/<grupo_id>/estado")
def estado(grupo_id):
    """"Probar": pide a Google el espacio usado. Si el permiso se perdio, lo marca para reautorizar."""
    c = _cuenta(grupo_id)
    try:
        uso = _uso(c)
    except DriveError as e:
        if e.reautorizar:
            return jsonify({"estado": "reautorizar", **_publica(_db().uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,)))})
        raise
    _db().run("UPDATE drive_cuentas SET estado = 'conectado', foto = %s, verificado = %s WHERE grupo_id = %s",
              (_foto(c) or c["foto"], ahora(), grupo_id))
    return jsonify({"estado": "conectado", **uso})


# --------------------------------------------------------------------------- explorar y subir
@bp.get("/api/drive/cuentas/<grupo_id>/carpeta")
def carpeta(grupo_id):
    c = _cuenta(grupo_id)
    ruta = _cadena(c, request.args.get("id") or c["root_id"])
    todos = [_entrada(f) for f in _hijos(c, ruta[-1]["id"])]
    for x in todos[:MAX_CONTADAS]:       # cuantos archivos tiene cada carpeta dentro (solo los directos, sin contar subcarpetas)
        if x["carpeta"]:
            try:
                x["archivos"] = sum(1 for h in _hijos(c, x["id"]) if h.get("mimeType") != CARPETA)
            except DriveError:
                x["archivos"] = None     # si Drive no contesta, la carpeta se muestra sin numero
    return jsonify({"ruta": ruta, "carpetas": [x for x in todos if x["carpeta"]], "archivos": [x for x in todos if not x["carpeta"]],
                    "publicados_id": c["publicados_id"]})


def _cuerpo():
    return request.get_json(silent=True) or {}


@bp.post("/api/drive/cuentas/<grupo_id>/carpetas")
def nueva_carpeta(grupo_id):
    c = _cuenta(grupo_id)
    d = _cuerpo()
    padre = _cadena(c, d.get("padre") or c["root_id"])[-1]["id"]
    f = _api(c, "POST", "/files", params={"fields": CAMPOS}, json={"name": _nombre(d.get("nombre")), "mimeType": CARPETA, "parents": [padre]})
    return jsonify({"carpeta": _entrada(f)}), 201


@bp.post("/api/drive/cuentas/<grupo_id>/subidas")
def subida(grupo_id):
    """Abre una sesion de subida reanudable en la cuenta del grupo. El navegador manda el archivo directo a Google."""
    c = _cuenta(grupo_id)
    d = _cuerpo()
    padre = _cadena(c, d.get("padre") or c["root_id"])[-1]["id"]
    nombre = _nombre(d.get("nombre"))
    tamano = d.get("tamano")
    if not isinstance(tamano, int) or isinstance(tamano, bool) or tamano <= 0:
        raise DriveError("El archivo está vacío.", 400)
    if tamano > MAX_BYTES:
        raise DriveError("Ese archivo es demasiado grande (máximo 10 GB).", 400)
    tipo = str(d.get("tipo") or "application/octet-stream")[:100]
    cab = {"Authorization": "Bearer " + _token(c), "Content-Type": "application/json; charset=UTF-8",
           "X-Upload-Content-Type": tipo, "X-Upload-Content-Length": str(tamano),
           "Origin": request.headers.get("Origin", "")}  # con el Origin, Google deja que el navegador suba directo (CORS)
    try:
        r = _http("POST", SUBIDA, params={"uploadType": "resumable", "fields": CAMPOS}, headers=cab,
                  json={"name": nombre, "parents": [padre]})
    except requests.RequestException:
        raise DriveError("No pude comunicarme con Drive. Inténtalo de nuevo en un momento.")
    if r.status_code in (401,):
        _marcar(grupo_id, "reautorizar")
        raise DriveError("Hay que volver a autorizar esta cuenta de Drive.", 401, reautorizar=True)
    if r.status_code >= 400 or not r.headers.get("Location"):
        raise _traducir(r)
    return jsonify({"url": r.headers["Location"]})


_vistos = {}  # (grupo_id, archivo_id) -> vence: videos ya comprobados dentro de DEDIKA APP (el navegador pide muchos tramos seguidos)
VISTO_SEG = 600
PASO_VISTA = 256 * 1024


@bp.get("/api/drive/cuentas/<grupo_id>/archivos/<archivo_id>/vista")
def vista_previa(grupo_id, archivo_id):
    """Vista previa de un video: reenvia a Drive el tramo (Range) que pide el navegador, sin guardar nada.
    Solo videos dentro de DEDIKA APP de la cuenta del grupo (del usuario con sesion)."""
    c = _cuenta(grupo_id)
    fid = _id(archivo_id)
    clave = (grupo_id, fid)
    if _vistos.get(clave, 0) < time.time():
        _cadena(c, fid)
        tipo = str(_api(c, "GET", f"/files/{fid}", params={"fields": "id,mimeType"}).get("mimeType") or "")
        if not tipo.startswith("video/"):
            raise DriveError("Solo se puede ver la vista previa de videos.", 415)
        if len(_vistos) > 500:
            _vistos.clear()
        _vistos[clave] = time.time() + VISTO_SEG
    cab = {"Authorization": "Bearer " + _token(c)}
    if request.headers.get("Range"):
        cab["Range"] = request.headers["Range"]
    try:
        r = _http("GET", f"{API}/files/{fid}", params={"alt": "media"}, headers=cab, stream=True, timeout=(10, 60))
    except requests.RequestException:
        raise DriveError("No pude comunicarme con Drive. Inténtalo de nuevo en un momento.")
    if r.status_code == 401:
        _tokens.pop(grupo_id, None)
        raise DriveError("Drive pidió renovar el acceso. Inténtalo de nuevo.", 401)
    if r.status_code >= 400 and r.status_code != 416:
        error = _traducir(r)
        r.close()
        raise error

    def trozos():
        try:
            yield from r.iter_content(PASO_VISTA)
        finally:
            r.close()

    salida = Response(stream_with_context(trozos()), status=r.status_code, mimetype=r.headers.get("Content-Type") or "video/mp4")
    for k in ("Content-Length", "Content-Range"):
        if r.headers.get(k):
            salida.headers[k] = r.headers[k]
    salida.headers["Accept-Ranges"] = "bytes"
    salida.headers["Cache-Control"] = "private, max-age=300"
    return salida


def _no_raiz(c, ruta):
    if ruta[-1]["id"] in (c["root_id"], c["publicados_id"]):
        raise DriveError("Esa carpeta es parte de la estructura de la app y no se cambia.", 400)


def mover(c, elemento_id, destino_id):
    """Cambia un archivo o carpeta de carpeta, siempre dentro de DEDIKA APP (conserva su id, nombre y enlaces).
    Devuelve True si lo movio, False si ya estaba en esa carpeta. Lo usa Gema (planes.py) al confirmar la persona."""
    ruta = _cadena(c, elemento_id)
    ruta_destino = _cadena(c, destino_id)
    _no_raiz(c, ruta)
    if ruta[-1]["id"] in [x["id"] for x in ruta_destino]:
        raise DriveError("Una carpeta no se puede meter dentro de sí misma.", 400)
    padres = _api(c, "GET", f"/files/{_id(elemento_id)}", params={"fields": "id,parents"}).get("parents") or []
    if ruta_destino[-1]["id"] in padres:
        return False
    params = {"addParents": ruta_destino[-1]["id"], "fields": "id"}
    if padres:
        params["removeParents"] = ",".join(padres)
    _api(c, "PATCH", f"/files/{_id(elemento_id)}", params=params)
    return True


@bp.patch("/api/drive/cuentas/<grupo_id>/archivos/<elemento_id>")
def renombrar(grupo_id, elemento_id):
    c = _cuenta(grupo_id)
    _no_raiz(c, _cadena(c, elemento_id))
    f = _api(c, "PATCH", f"/files/{_id(elemento_id)}", params={"fields": CAMPOS}, json={"name": _nombre(_cuerpo().get("nombre"))})
    return jsonify({"archivo": _entrada(f)})


@bp.delete("/api/drive/cuentas/<grupo_id>/archivos/<elemento_id>")
def eliminar(grupo_id, elemento_id):
    """Normal: a la papelera de Drive (se puede recuperar). Definitivo: solo dentro de YA PUBLICADOS, para liberar espacio."""
    c = _cuenta(grupo_id)
    ruta = _cadena(c, elemento_id)
    _no_raiz(c, ruta)
    if request.args.get("definitivo") == "1":
        if c["publicados_id"] not in [x["id"] for x in ruta]:
            raise DriveError("Solo se borra definitivamente dentro de YA PUBLICADOS.", 400)
        _api(c, "DELETE", f"/files/{_id(elemento_id)}")
    else:
        _api(c, "PATCH", f"/files/{_id(elemento_id)}", json={"trashed": True})
    return jsonify({"ok": True})


# --------------------------------------------------------------------------- almacenamiento (cache de YA PUBLICADOS)
def _archivos_de(c, carpeta_id, tope_carpetas=25, tope_archivos=1000):
    """Todos los archivos dentro de una carpeta (recorre subcarpetas). (lista, parcial)."""
    pendientes, archivos, vistas, parcial = [(carpeta_id, "")], [], 0, False
    while pendientes:
        if vistas >= tope_carpetas:
            parcial = True
            break
        actual, prefijo = pendientes.pop(0)
        vistas += 1
        for f in _hijos(c, actual):
            if f.get("mimeType") == CARPETA:
                pendientes.append((f["id"], prefijo + f.get("name", "") + " / "))
            else:
                e = _entrada(f)
                e["ruta"] = prefijo.rstrip(" /")
                archivos.append(e)
        if len(archivos) >= tope_archivos:
            parcial = True
            break
    return archivos, parcial


@bp.get("/api/drive/cuentas/<grupo_id>/almacenamiento")
def almacenamiento(grupo_id):
    c = _cuenta(grupo_id)
    archivos, parcial = _archivos_de(c, c["publicados_id"])
    archivos.sort(key=lambda a: a["modificado"] or "", reverse=True)
    return jsonify({"carpeta_id": c["publicados_id"], "archivos": archivos, "parcial": parcial,
                    "total": sum(a["tamano"] or 0 for a in archivos), **_uso(c)})


@bp.post("/api/drive/cuentas/<grupo_id>/almacenamiento/vaciar")
def vaciar(grupo_id):
    """Borra definitivamente lo de YA PUBLICADOS, por lotes (el navegador repite hasta que 'quedan' sea falso)."""
    c = _cuenta(grupo_id)
    hijos = _hijos(c, c["publicados_id"], tope=LOTE_VACIAR + 1)
    for f in hijos[:LOTE_VACIAR]:
        _api(c, "DELETE", f"/files/{_id(f['id'])}")
    return jsonify({"borrados": min(len(hijos), LOTE_VACIAR), "quedan": len(hijos) > LOTE_VACIAR})
