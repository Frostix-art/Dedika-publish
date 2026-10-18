"""Inicio de sesion con Google (OAuth 2.0, flujo de codigo en el servidor).

La primera vez que alguien entra con Google se crea su cuenta. Despues entra directo.
Sesiones: cookie con un token al azar; en la base solo se guarda su huella (SHA-256).

Reglas de acceso (variables en Railway):
- REGISTRO_ABIERTO=true  -> cualquier cuenta de Google puede crear su cuenta. false -> solo ADMIN_EMAILS.
- ADMIN_EMAILS           -> esos correos son administradores. Si no se define, el primer usuario lo es.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlencode, urlparse

import requests
from flask import Blueprint, current_app, g, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import config
from .db import ahora, nuevo_id

bp = Blueprint("auth", __name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CALLBACK = "/api/auth/google/callback"
COOKIE_SESION = "dk_sesion"
COOKIE_OAUTH = "dk_oauth"
PUBLICAS = {"/api/config", "/api/auth/me", "/api/auth/logout", "/api/auth/google/start", CALLBACK}


def _cfg():
    return current_app.config["DK"]


def _db():
    return current_app.config["DB"]


def _huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


def redirect_uri():
    """Direccion a la que vuelve Google. Debe estar registrada tal cual en Google Cloud."""
    base = _cfg()["APP_URL"] or request.host_url.rstrip("/")
    return base + CALLBACK


def _firmador():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="google-login")


def publico(u):
    return {"id": u["id"], "email": u["email"], "nombre": u["nombre"], "foto": u["foto"], "rol": u["rol"]}


# --------------------------------------------------------------------------- Google (se sustituyen en las pruebas)
def _intercambiar_codigo(code, redirect):
    cfg = _cfg()
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": cfg["GOOGLE_CLIENT_ID"], "client_secret": cfg["GOOGLE_CLIENT_SECRET"],
        "redirect_uri": redirect, "grant_type": "authorization_code"}, timeout=20)
    if r.status_code != 200:
        raise RuntimeError("Google rechazo el codigo: " + r.text[:200])
    return r.json()


def _verificar_id_token(id_token_jwt):
    """Comprueba la firma de Google y que el token es para esta app."""
    from google.auth.transport import requests as greq
    from google.oauth2 import id_token
    return id_token.verify_oauth2_token(id_token_jwt, greq.Request(), _cfg()["GOOGLE_CLIENT_ID"])


# --------------------------------------------------------------------------- sesion
def _crear_sesion(usuario_id):
    db = _db()
    token = secrets.token_urlsafe(32)
    ahora_ = ahora()
    vence = (datetime.now(timezone.utc) + timedelta(days=_cfg()["SESION_DIAS"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("DELETE FROM sesiones WHERE vence < %s", (ahora_,))
    db.run("INSERT INTO sesiones (token_hash, usuario_id, creada, vence, ip, agente) VALUES (%s, %s, %s, %s, %s, %s)",
           (_huella(token), usuario_id, ahora_, vence, (request.remote_addr or "")[:64],
            (request.headers.get("User-Agent") or "")[:200]))
    return token


def current_user():
    if "dk_usuario" in g:
        return g.dk_usuario
    g.dk_usuario = None
    token = request.cookies.get(COOKIE_SESION)
    if token:
        g.dk_usuario = _db().uno(
            "SELECT u.* FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id "
            "WHERE s.token_hash = %s AND s.vence > %s AND u.estado = 'activo'", (_huella(token), ahora()))
    return g.dk_usuario


def admin_requerido(vista):
    @wraps(vista)
    def envoltura(*a, **k):
        u = current_user()
        if not u:
            return jsonify({"error": "No has iniciado sesion."}), 401
        if u["rol"] != "admin":
            return jsonify({"error": "Solo para administradores."}), 403
        return vista(*a, **k)
    return envoltura


@bp.before_app_request
def _guardia():
    """Todo /api/ exige sesion salvo las rutas publicas; las escrituras exigen venir de esta misma pagina."""
    ruta = request.path
    if not ruta.startswith("/api/"):
        return None
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origen = request.headers.get("Origin")
        if not origen or urlparse(origen).netloc != request.host:
            return jsonify({"error": "Origen no permitido."}), 403
    if ruta in PUBLICAS:
        return None
    if not current_user():
        return jsonify({"error": "No has iniciado sesion."}), 401
    return None


# --------------------------------------------------------------------------- cuentas
def _usuario_para(info, email):
    """(usuario, None) si puede entrar; (None, motivo) si no."""
    cfg, db = _cfg(), _db()
    admins = cfg["ADMIN_EMAILS"]
    u = db.uno("SELECT * FROM usuarios WHERE google_sub = %s", (info["sub"],))
    if u is None:
        if db.uno("SELECT id FROM usuarios WHERE email = %s", (email,)):
            return None, "cuenta_duplicada"
        if not (cfg["REGISTRO_ABIERTO"] or email in admins):
            return None, "registro_cerrado"
        total = db.uno("SELECT COUNT(*) AS n FROM usuarios")["n"]
        rol = "admin" if (email in admins or (not admins and total == 0)) else "miembro"
        try:
            db.run("INSERT INTO usuarios (id, google_sub, email, nombre, foto, rol, estado, creado, ultimo_acceso) "
                   "VALUES (%s, %s, %s, %s, %s, %s, 'activo', %s, %s)",
                   (nuevo_id(), info["sub"], email, info.get("name") or email.split("@")[0], info.get("picture"),
                    rol, ahora(), ahora()))
        except Exception:  # noqa: BLE001  (dos entradas a la vez: la otra ya la creo)
            pass
        u = db.uno("SELECT * FROM usuarios WHERE google_sub = %s", (info["sub"],))
        return (u, None) if u else (None, "google_fallo")
    if u["estado"] != "activo":
        return None, "bloqueado"
    rol = "admin" if (email in admins or u["rol"] == "admin") else u["rol"]
    db.run("UPDATE usuarios SET nombre = %s, foto = %s, rol = %s, ultimo_acceso = %s WHERE id = %s",
           (info.get("name") or u["nombre"], info.get("picture") or u["foto"], rol, ahora(), u["id"]))
    return db.uno("SELECT * FROM usuarios WHERE id = %s", (u["id"],)), None


def _volver(codigo):
    resp = redirect("/?error=" + codigo)
    resp.delete_cookie(COOKIE_OAUTH, path="/api/auth")
    return resp


@bp.get("/api/config")
def configuracion():
    cfg = _cfg()
    faltan = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET") if not cfg[k]]
    return jsonify({"google_listo": config.google_listo(cfg), "faltan": faltan,
                    "registro_abierto": cfg["REGISTRO_ABIERTO"], "redirect_uri": redirect_uri()})


@bp.get("/api/auth/google/start")
def google_start():
    cfg = _cfg()
    if not config.google_listo(cfg):
        return redirect("/?error=google_no_configurado")
    nonce = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urlencode({
        "client_id": cfg["GOOGLE_CLIENT_ID"], "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": "openid email profile", "state": _firmador().dumps(nonce), "prompt": "select_account"})
    resp = redirect(url)
    resp.set_cookie(COOKIE_OAUTH, nonce, max_age=600, httponly=True, secure=request.is_secure, samesite="Lax", path="/api/auth")
    return resp


@bp.get(CALLBACK)
def google_callback():
    if request.args.get("error"):
        return _volver("cancelado")
    try:
        nonce = _firmador().loads(request.args.get("state", ""), max_age=600)
    except BadSignature:
        return _volver("estado_invalido")
    if not secrets.compare_digest(nonce, request.cookies.get(COOKIE_OAUTH, "")) or not request.args.get("code"):
        return _volver("estado_invalido")
    try:
        info = _verificar_id_token(_intercambiar_codigo(request.args["code"], redirect_uri())["id_token"])
    except Exception as exc:  # noqa: BLE001
        print(f"[auth] fallo el inicio con Google: {exc}")
        return _volver("google_fallo")
    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified"):
        return _volver("correo_no_verificado")
    usuario, motivo = _usuario_para(info, email)
    if motivo:
        return _volver(motivo)
    resp = redirect("/")
    resp.set_cookie(COOKIE_SESION, _crear_sesion(usuario["id"]), max_age=_cfg()["SESION_DIAS"] * 86400, httponly=True,
                    secure=request.is_secure, samesite="Lax", path="/")
    resp.delete_cookie(COOKIE_OAUTH, path="/api/auth")
    return resp


@bp.get("/api/auth/me")
def yo():
    u = current_user()
    return jsonify({"usuario": publico(u) if u else None})


@bp.post("/api/auth/logout")
def salir():
    token = request.cookies.get(COOKIE_SESION)
    if token:
        _db().run("DELETE FROM sesiones WHERE token_hash = %s", (_huella(token),))
    resp = jsonify({"ok": True})
    resp.delete_cookie(COOKIE_SESION, path="/")
    return resp
