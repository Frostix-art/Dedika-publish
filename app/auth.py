"""Inicio de sesion con Google (OAuth 2.0, flujo de codigo en el servidor).

La primera vez que alguien entra con Google se crea su cuenta. Despues entra directo.
Sesiones: cookie con un token al azar; en la base solo se guarda su huella (SHA-256).

Reglas de acceso:
- Con REGISTRO_ABIERTO=false solo entran los administradores y los correos de la LISTA DE ACCESO (tabla correos_autorizados), que maneja
  el administrador desde Configuracion. Quien entra sin estar en la lista no recibe cuenta: queda anotado como solicitud (con su correo ya
  verificado por Google) y ve una pagina que le explica como pedir acceso.
- ADMIN_EMAILS           -> esos correos son administradores. Si no se define, el primer usuario lo es.
- REGISTRO_ABIERTO=true  -> (por defecto) cualquier cuenta de Google crea su propia cuenta con rol miembro. Con false, solo entra la lista de acceso.
- CONTACTO_ACCESO        -> texto opcional que ve quien no esta en la lista (un WhatsApp, un correo...).
- DEMO_EMAIL + DEMO_PASSWORD -> cuenta de prueba para quien revisa la app: entra con correo y contrasena, sin Google, y solo ve datos de
  ejemplo (no es un usuario de la base; ver "cuenta de prueba" mas abajo). Sin las dos variables, esa entrada no existe.
"""
import hashlib
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import quote, urlencode, urlparse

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
COOKIE_DEMO = "dk_demo"
DEMO_HORAS = 8
PUBLICAS = {"/api/config", "/api/auth/me", "/api/auth/logout", "/api/auth/google/start", CALLBACK, "/api/auth/demo",
            # TikTok oficial (Sandbox) de /publicador: esa pagina no tiene login; ver app/tiktok_oficial.py
            "/api/tiktok/oauth/iniciar", "/api/tiktok/oauth/callback", "/api/tiktok/oauth/estado",
            "/api/tiktok/oauth/subir", "/api/tiktok/oauth/desconectar", "/api/tiktok/oauth/creador"}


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


# --------------------------------------------------------------------------- cuenta de prueba (para quien revisa la app)
# DEMO_EMAIL + DEMO_PASSWORD (Railway) activan una entrada con correo y contraseña, sin Google. NO crea ningun usuario en la base:
# da una cookie firmada que solo hace que /api/auth/me devuelva el usuario demo. Como current_user() no la ve, todas las rutas
# reales de la API le responden 401: la pantalla usa sus datos de ejemplo en memoria y no puede leer, publicar ni conectar nada real.
_FALLOS_DEMO = {}      # ip -> momentos (time.time) de sus intentos fallidos recientes (por proceso)
MAX_FALLOS_DEMO = 5    # intentos fallidos por IP dentro de la ventana
VENTANA_DEMO = 900     # segundos


def demo_activo():
    cfg = _cfg()
    return bool(cfg.get("DEMO_EMAIL") and cfg.get("DEMO_PASSWORD"))


def _firmador_demo():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="demo-login")


def _marca_demo():
    """Huella de las credenciales actuales: si cambias la contrasena en Railway, las sesiones de prueba abiertas dejan de valer."""
    cfg = _cfg()
    return _huella(cfg["DEMO_EMAIL"] + "\n" + cfg["DEMO_PASSWORD"])[:20]


def _igual(a, b):
    return secrets.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


def usuario_demo():
    """El usuario de la cuenta de prueba si trae una cookie firmada vigente; si no, None."""
    if not demo_activo():
        return None
    token = request.cookies.get(COOKIE_DEMO)
    if not token:
        return None
    try:
        marca = _firmador_demo().loads(token, max_age=DEMO_HORAS * 3600)
    except BadSignature:        # incluye la firma caducada
        return None
    if not isinstance(marca, str) or not _igual(marca, _marca_demo()):
        return None
    return {"id": "demo", "email": _cfg()["DEMO_EMAIL"], "nombre": "Usuario Demo", "foto": None, "rol": "admin", "demo": True}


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
            "WHERE s.token_hash = %s AND s.vence > %s AND u.estado = 'activo' "
            "AND (u.rol = 'admin' OR 1 = %s OR EXISTS (SELECT 1 FROM correos_autorizados c WHERE c.email = u.email))",
            (_huella(token), ahora(), 1 if _cfg()["REGISTRO_ABIERTO"] else 0))     # si lo sacan de la lista, pierde el acceso de inmediato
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
    # /publicador es una demo con tus datos reales: desde esa pagina solo se lee. Escrituras (y los /conectar, que son
    # navegaciones GET que guardan una cuenta) se rechazan aqui tambien, no solo en el navegador.
    ref = urlparse(request.headers.get("Referer") or "")
    # Normalmente el publicador vive en /publicador; con RAIZ_ES_PUBLICADOR (temporal) vive en "/" y el candado sigue esa pagina.
    desde_publicador = ref.path == "/" if config.ruta_publicador(_cfg()) == "/" else ref.path.startswith("/publicador")
    if (ref.netloc == request.host and desde_publicador and not ruta.startswith("/api/tiktok/oauth/")
            and (request.method not in ("GET", "HEAD", "OPTIONS") or "/conectar" in ruta)):
        return jsonify({"error": "Modo demo: esta pagina no guarda nada."}), 403
    if ruta in PUBLICAS:
        return None
    if not current_user():
        return jsonify({"error": "No has iniciado sesion."}), 401
    return None


# --------------------------------------------------------------------------- cuentas
def _tiene_acceso(db, cfg, email, rol=None):
    """Administradores y correos de la lista de acceso (o registro abierto, solo pruebas)."""
    return bool(cfg["REGISTRO_ABIERTO"] or rol == "admin" or email in cfg["ADMIN_EMAILS"]
                or db.uno("SELECT email FROM correos_autorizados WHERE email = %s", (email,)))


MAX_SOLICITUDES = 200


def _anotar_solicitud(db, email, nombre):
    """Deja a la vista del administrador que este correo (verificado por Google) pidio entrar."""
    t = ahora()
    try:
        if db.run("UPDATE solicitudes_acceso SET nombre = %s, ultimo = %s WHERE email = %s RETURNING email", (nombre, t, email)):
            return
        if db.uno("SELECT COUNT(*) AS n FROM solicitudes_acceso")["n"] >= MAX_SOLICITUDES:
            return
        db.run("INSERT INTO solicitudes_acceso (email, nombre, creado, ultimo) VALUES (%s, %s, %s, %s)", (email, nombre, t, t))
    except Exception:  # noqa: BLE001  (dos intentos a la vez: ya quedo anotado)
        pass


def _usuario_para(info, email):
    """(usuario, None) si puede entrar; (None, motivo) si no."""
    cfg, db = _cfg(), _db()
    admins = cfg["ADMIN_EMAILS"]
    nombre = info.get("name") or email.split("@")[0]
    u = db.uno("SELECT * FROM usuarios WHERE google_sub = %s", (info["sub"],))
    if u is None:
        if db.uno("SELECT id FROM usuarios WHERE email = %s", (email,)):
            return None, "cuenta_duplicada"
        total = db.uno("SELECT COUNT(*) AS n FROM usuarios")["n"]
        primero = not admins and total == 0          # la primera cuenta de una instalacion nueva es la del administrador
        if not (primero or _tiene_acceso(db, cfg, email)):
            _anotar_solicitud(db, email, nombre)
            return None, "sin_acceso"
        rol = "admin" if (email in admins or primero) else "miembro"
        try:
            db.run("INSERT INTO usuarios (id, google_sub, email, nombre, foto, rol, estado, creado, ultimo_acceso) "
                   "VALUES (%s, %s, %s, %s, %s, %s, 'activo', %s, %s)",
                   (nuevo_id(), info["sub"], email, nombre, info.get("picture"),
                    rol, ahora(), ahora()))
        except Exception:  # noqa: BLE001  (dos entradas a la vez: la otra ya la creo)
            pass
        u = db.uno("SELECT * FROM usuarios WHERE google_sub = %s", (info["sub"],))
        return (u, None) if u else (None, "google_fallo")
    if u["estado"] != "activo":
        return None, "bloqueado"
    if not _tiene_acceso(db, cfg, email, u["rol"]):
        _anotar_solicitud(db, email, nombre)
        return None, "sin_acceso"
    rol = "admin" if (email in admins or u["rol"] == "admin") else u["rol"]
    db.run("UPDATE usuarios SET nombre = %s, foto = %s, rol = %s, ultimo_acceso = %s WHERE id = %s",
           (info.get("name") or u["nombre"], info.get("picture") or u["foto"], rol, ahora(), u["id"]))
    return db.uno("SELECT * FROM usuarios WHERE id = %s", (u["id"],)), None


def _desde_publicador():
    return request.cookies.get(COOKIE_OAUTH, "").endswith(".p")


def _base():
    """A donde regresar tras Google: solo '/' o '/publicador' (lista cerrada; nunca una URL que mande el cliente)."""
    cfg = _cfg()
    return config.ruta_publicador(cfg) if _desde_publicador() else config.ruta_principal(cfg)


def _volver(codigo, correo=None):
    resp = redirect(_base() + "?error=" + codigo + (("&correo=" + quote(correo)) if correo else ""))
    resp.delete_cookie(COOKIE_OAUTH, path="/api/auth")
    return resp


@bp.get("/api/config")
def configuracion():
    cfg = _cfg()
    faltan = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET") if not cfg[k]]
    return jsonify({"google_listo": config.google_listo(cfg), "faltan": faltan,
                    "registro_abierto": cfg["REGISTRO_ABIERTO"], "contacto_acceso": cfg.get("CONTACTO_ACCESO") or "",
                    "demo_login": demo_activo(), "redirect_uri": redirect_uri()})


@bp.get("/api/auth/google/start")
def google_start():
    cfg = _cfg()
    if not config.google_listo(cfg):
        return redirect(config.ruta_principal(cfg) + "?error=google_no_configurado")
    nonce = secrets.token_urlsafe(16)
    if request.args.get("volver") in ("/publicador", "publicador"):
        nonce += ".p"  # solo este valor de la lista cerrada; el callback regresa a la pagina del publicador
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
        return _volver(motivo, email if motivo == "sin_acceso" else None)
    resp = redirect(_base() + "?entrado=1" if _desde_publicador() else _base())
    resp.set_cookie(COOKIE_SESION, _crear_sesion(usuario["id"]), max_age=_cfg()["SESION_DIAS"] * 86400, httponly=True,
                    secure=request.is_secure, samesite="Lax", path="/")
    resp.delete_cookie(COOKIE_OAUTH, path="/api/auth")
    return resp


@bp.get("/api/auth/me")
def yo():
    u = current_user()
    if u:
        return jsonify({"usuario": publico(u)})
    return jsonify({"usuario": usuario_demo()})     # None si no hay sesion ni cuenta de prueba vigente


@bp.post("/api/auth/demo")
def entrar_demo():
    """Entrada con correo y contrasena de la cuenta de prueba (DEMO_EMAIL / DEMO_PASSWORD). Solo da la sesion de demo, ver arriba."""
    if not demo_activo():
        return jsonify({"error": "La entrada con correo no esta disponible."}), 404
    cfg = _cfg()
    ip = request.remote_addr or "?"
    t = time.time()
    fallos = [x for x in _FALLOS_DEMO.get(ip, []) if t - x < VENTANA_DEMO]
    if len(fallos) >= MAX_FALLOS_DEMO:
        _FALLOS_DEMO[ip] = fallos
        return jsonify({"error": "Demasiados intentos. Vuelve a probar en unos minutos."}), 429
    datos = request.get_json(silent=True) or {}
    email = str(datos.get("email") or "").strip().lower()[:200]
    clave = str(datos.get("clave") or "")[:200]
    ok_correo = _igual(email, cfg["DEMO_EMAIL"])        # se comprueban las dos siempre, para no delatar cual fallo
    ok_clave = _igual(clave, cfg["DEMO_PASSWORD"])
    if not (ok_correo and ok_clave):
        fallos.append(t)
        _FALLOS_DEMO[ip] = fallos
        if len(_FALLOS_DEMO) > 1000:                    # que el registro de intentos no crezca sin limite
            for k in [k for k, v in _FALLOS_DEMO.items() if not v or t - v[-1] >= VENTANA_DEMO]:
                _FALLOS_DEMO.pop(k, None)
        return jsonify({"error": "Correo o contrasena incorrectos."}), 401
    _FALLOS_DEMO.pop(ip, None)
    resp = jsonify({"ok": True})
    resp.set_cookie(COOKIE_DEMO, _firmador_demo().dumps(_marca_demo()), max_age=DEMO_HORAS * 3600, httponly=True,
                    secure=request.is_secure, samesite="Lax", path="/")
    return resp


@bp.post("/api/auth/logout")
def salir():
    token = request.cookies.get(COOKIE_SESION)
    if token:
        _db().run("DELETE FROM sesiones WHERE token_hash = %s", (_huella(token),))
    resp = jsonify({"ok": True})
    resp.delete_cookie(COOKIE_SESION, path="/")
    resp.delete_cookie(COOKIE_DEMO, path="/")
    return resp
