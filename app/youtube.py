"""YouTube por grupo: cada grupo conecta SU canal de YouTube con OAuth (el dueno del canal entra con su Google y autoriza).

Como funciona (igual que Drive, y portado de la app anterior):
- "Conectar YouTube" lleva a Google (acceso offline). El permiso de renovacion (refresh token) se guarda CIFRADO en Postgres.
- Permisos: subir videos y leer el canal (youtube.upload + youtube.readonly). Nunca se pide ni se guarda una contrasena.
- Se usa el cliente OAuth YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET (el de la app anterior, cuyos videos salen publicos
  aunque la app no este verificada). Si no estan puestos, se usan los de Google de la app.
- Un canal solo puede estar en un grupo de la misma persona. Cada persona solo ve sus propios canales.
- Este modulo solo CONECTA y comprueba el canal. Subir y programar videos se construye aparte.
"""
import secrets
import time
from urllib.parse import urlencode

import requests
from flask import Blueprint, current_app, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import cifrado, config
from .auth import current_user
from .db import ahora

bp = Blueprint("youtube", __name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
CALLBACK = "/api/youtube/oauth/callback"
SCOPE_SUBIR = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_LEER = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = SCOPE_SUBIR + " " + SCOPE_LEER
COOKIE = "dk_youtube"

_tokens = {}  # grupo_id -> (access_token, vence). Solo en memoria; el refresh token vive cifrado en Postgres.


class YoutubeError(Exception):
    def __init__(self, mensaje, estado=502, reautorizar=False):
        super().__init__(mensaje)
        self.mensaje, self.estado, self.reautorizar = mensaje, estado, reautorizar


@bp.errorhandler(YoutubeError)
def _error_youtube(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _cliente():
    """(client_id, client_secret) de YouTube; si no hay propios, los de Google de la app."""
    c = _cfg()
    return (c.get("YOUTUBE_CLIENT_ID") or c.get("GOOGLE_CLIENT_ID") or "",
            c.get("YOUTUBE_CLIENT_SECRET") or c.get("GOOGLE_CLIENT_SECRET") or "")


def _http(metodo, url, **kw):
    """Todas las llamadas a Google pasan por aqui (se sustituye en las pruebas)."""
    kw.setdefault("timeout", 30)
    return requests.request(metodo, url, **kw)


def _redirect_uri():
    base = _cfg()["APP_URL"] or request.host_url.rstrip("/")
    return base + CALLBACK


def _firmador():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="youtube-oauth")


# --------------------------------------------------------------------------- datos
def _grupo(usuario_id, grupo_id):
    f = _db().uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, usuario_id))
    if not f:
        raise YoutubeError("Ese grupo no existe.", 404)
    return f


def _cuenta(grupo_id):
    u = current_user()
    _grupo(u["id"], grupo_id)
    c = _db().uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        raise YoutubeError("Este grupo todavía no tiene YouTube conectado.", 409)
    return c


def _publica(c):
    if not c:
        return {"conectado": False}
    return {"conectado": True, "canal_id": c["canal_id"], "titulo": c["titulo"], "usuario": c["usuario"],
            "foto": c["foto"], "estado": c["estado"], "conectado_en": c["conectado"], "verificado": c["verificado"]}


def _marcar(grupo_id, estado):
    _db().run("UPDATE youtube_cuentas SET estado = %s WHERE grupo_id = %s", (estado, grupo_id))
    _tokens.pop(grupo_id, None)


# --------------------------------------------------------------------------- acceso a Google
def _token(c):
    """Access token vigente del canal (lo renueva con el refresh token guardado cifrado)."""
    t = _tokens.get(c["grupo_id"])
    if t and t[1] > time.time() + 60:
        return t[0]
    refresh = cifrado.descifrar(_cfg(), c["refresh_enc"])
    if not refresh:
        _marcar(c["grupo_id"], "reautorizar")
        raise YoutubeError("Hay que volver a autorizar este canal de YouTube.", 401, reautorizar=True)
    cid, secreto = _cliente()
    try:
        r = _http("POST", TOKEN_URL, data={"client_id": cid, "client_secret": secreto,
                                           "refresh_token": refresh, "grant_type": "refresh_token"})
    except requests.RequestException:
        raise YoutubeError("No pude comunicarme con Google. Inténtalo de nuevo en un momento.")
    if r.status_code != 200:
        if r.status_code in (400, 401) and "invalid_grant" in r.text:
            _marcar(c["grupo_id"], "reautorizar")
            raise YoutubeError("Google ya no tiene el permiso de este canal. Hay que volver a autorizarlo.", 401, reautorizar=True)
        raise YoutubeError("Google no pudo renovar el acceso ahora. Inténtalo de nuevo en un momento.")
    j = r.json()
    _tokens[c["grupo_id"]] = (j["access_token"], time.time() + int(j.get("expires_in", 3600)))
    if c["estado"] != "conectado":
        _db().run("UPDATE youtube_cuentas SET estado = 'conectado' WHERE grupo_id = %s", (c["grupo_id"],))
    return j["access_token"]


def _traducir(r):
    """Convierte una respuesta de error de YouTube en un mensaje claro."""
    try:
        motivos = [e.get("reason", "") for e in (r.json().get("error") or {}).get("errors", [])]
    except (ValueError, AttributeError):
        motivos = []
    if "quotaExceeded" in motivos or "dailyLimitExceeded" in motivos:
        return YoutubeError("YouTube llegó al límite diario de la cuota. Se restablece a medianoche (hora del Pacífico).", 429)
    if "youtubeSignupRequired" in motivos or "channelNotFound" in motivos:
        return YoutubeError("Esa cuenta de Google no tiene un canal de YouTube.", 409)
    if r.status_code == 403:
        return YoutubeError("YouTube no permitió esa acción con este canal.", 403)
    return YoutubeError("YouTube no respondió bien. Inténtalo de nuevo en un momento.")


def _leer_canal(access_token):
    """El canal de la cuenta que autorizo: {canal_id, titulo, usuario, foto}. Se sustituye en las pruebas."""
    try:
        r = _http("GET", API + "/channels", headers={"Authorization": "Bearer " + access_token},
                  params={"part": "snippet", "mine": "true"})
    except requests.RequestException:
        raise YoutubeError("No pude comunicarme con YouTube. Inténtalo de nuevo en un momento.")
    if r.status_code == 401:
        raise YoutubeError("Hay que volver a autorizar este canal de YouTube.", 401, reautorizar=True)
    if r.status_code >= 400:
        raise _traducir(r)
    items = (r.json() or {}).get("items") or []
    if not items:
        raise YoutubeError("Esa cuenta de Google no tiene un canal de YouTube. Al conectar, elige un canal.", 409)
    sn = items[0].get("snippet") or {}
    mini = sn.get("thumbnails") or {}
    foto = ((mini.get("medium") or mini.get("default") or {}).get("url")) or None
    return {"canal_id": items[0]["id"], "titulo": sn.get("title") or items[0]["id"], "usuario": sn.get("customUrl"), "foto": foto}


# --------------------------------------------------------------------------- conectar
def _volver(motivo, grupo_id=None):
    base = config.ruta_principal(current_app.config["DK"])
    destino = base + ("?youtube=error&motivo=" + motivo if motivo else "?youtube=ok&grupo=" + (grupo_id or ""))
    resp = redirect(destino)
    resp.delete_cookie(COOKIE, path="/api/youtube")
    return resp


@bp.get("/api/youtube/cuentas")
def cuentas():
    u = current_user()
    grupos = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (u["id"],))
    filas = {f["grupo_id"]: f for f in _db().run(
        "SELECT y.* FROM youtube_cuentas y JOIN grupos g ON g.id = y.grupo_id WHERE g.usuario_id = %s", (u["id"],))}
    return jsonify({"cuentas": [dict(_publica(filas.get(g["id"])), grupo_id=g["id"]) for g in grupos]})


@bp.get("/api/youtube/conectar/<grupo_id>")
def conectar(grupo_id):
    u = current_user()
    if not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"])):
        return _volver("grupo_no_existe")
    cid, secreto = _cliente()
    if not (cid and secreto):
        return _volver("youtube_no_configurado")
    nonce = secrets.token_urlsafe(16)
    estado = _firmador().dumps({"n": nonce, "g": grupo_id, "u": u["id"]})
    url = AUTH_URL + "?" + urlencode({
        "client_id": cid, "redirect_uri": _redirect_uri(), "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent select_account", "state": estado})
    resp = redirect(url)
    resp.set_cookie(COOKIE, nonce, max_age=600, httponly=True, secure=request.is_secure, samesite="Lax", path="/api/youtube")
    return resp


def _canjear(code):
    """Cambia el codigo de Google por los tokens. Se sustituye en las pruebas."""
    cid, secreto = _cliente()
    r = _http("POST", TOKEN_URL, data={"code": code, "client_id": cid, "client_secret": secreto,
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
        permisos = (tok.get("scope") or "").split()
        if SCOPE_SUBIR not in permisos or SCOPE_LEER not in permisos:
            return _volver("faltan_permisos")
        if not tok.get("refresh_token"):
            return _volver("sin_permiso_offline")
        canal = _leer_canal(tok["access_token"])
        if _db().uno("SELECT y.grupo_id FROM youtube_cuentas y JOIN grupos g ON g.id = y.grupo_id "
                     "WHERE y.canal_id = %s AND y.grupo_id <> %s AND g.usuario_id <> %s", (canal["canal_id"], grupo_id, u["id"])):
            return _volver("canal_otro_usuario")
        otra = _db().uno("SELECT y.grupo_id FROM youtube_cuentas y JOIN grupos g ON g.id = y.grupo_id "
                         "WHERE y.canal_id = %s AND y.grupo_id <> %s", (canal["canal_id"], grupo_id))
        if otra:
            return _volver("canal_repetido")  # cada grupo debe tener su propio canal
    except YoutubeError as e:
        print(f"[youtube] no se pudo leer el canal: {e.mensaje}")
        return _volver("sin_canal" if e.estado == 409 else "google_fallo")
    except Exception as exc:  # noqa: BLE001
        print(f"[youtube] fallo al conectar: {exc}")
        return _volver("google_fallo")
    enc = cifrado.cifrar(_cfg(), tok["refresh_token"])
    _db().run("DELETE FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,))
    _db().run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, foto, refresh_enc, estado, conectado, verificado) "
              "VALUES (%s, %s, %s, %s, %s, %s, 'conectado', %s, %s)",
              (grupo_id, canal["canal_id"], canal["titulo"], canal["usuario"], canal.get("foto"), enc, ahora(), ahora()))
    _tokens.pop(grupo_id, None)
    return _volver(None, grupo_id)


@bp.delete("/api/youtube/cuentas/<grupo_id>")
def desconectar(grupo_id):
    """Quita la conexion de este grupo. No borra nada en el canal."""
    u = current_user()
    _grupo(u["id"], grupo_id)
    c = _db().uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,))
    if c:
        refresh = cifrado.descifrar(_cfg(), c["refresh_enc"])
        if refresh:
            try:
                _http("POST", REVOKE_URL, data={"token": refresh}, timeout=10)
            except requests.RequestException:
                pass  # si Google no responde, igual se quita de aqui
        _db().run("DELETE FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,))
    _tokens.pop(grupo_id, None)
    return jsonify({"cuenta": {"conectado": False, "grupo_id": grupo_id}})


@bp.get("/api/youtube/cuentas/<grupo_id>/estado")
def estado(grupo_id):
    """"Probar": lee el canal con el permiso guardado. Si Google ya no lo reconoce, lo marca para reautorizar."""
    c = _cuenta(grupo_id)
    try:
        canal = _leer_canal(_token(c))
    except YoutubeError as e:
        if e.reautorizar:
            _marcar(grupo_id, "reautorizar")
            return jsonify({"estado": "reautorizar", **_publica(_db().uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,)))})
        raise
    if canal["canal_id"] != c["canal_id"]:
        _marcar(grupo_id, "reautorizar")
        return jsonify({"estado": "reautorizar", "error": "El permiso guardado ya no apunta al mismo canal."})
    _db().run("UPDATE youtube_cuentas SET estado = 'conectado', titulo = %s, usuario = %s, foto = %s, verificado = %s WHERE grupo_id = %s",
              (canal["titulo"], canal["usuario"], canal.get("foto") or c["foto"], ahora(), grupo_id))
    return jsonify({"estado": "conectado", **_publica(_db().uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,)))})
