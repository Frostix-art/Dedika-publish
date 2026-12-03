"""Facebook: la pagina de cada grupo. Se conecta de dos formas:
- RECOMENDADA: «Conectar con Facebook» (OAuth). La persona entra a Facebook, autoriza y la app recibe el token de la pagina
  sola (no se pega nada). Ver la seccion OAuth al final de este archivo.
- MANUAL (respaldo): nombre de la pagina, ID de la pagina y token de la pagina pegados a mano.

Como funciona:
- Antes de guardar nada, la app pregunta a Facebook (Graph API) quien es el dueno del token. Si el token no es de esa
  pagina (por ejemplo es el token de tu usuario, o de otra pagina) o ya no sirve, no se guarda y se explica por que.
- El token se guarda CIFRADO en Postgres. Nunca vuelve al navegador: solo se informa que existe y sus ultimos 4 caracteres.
- Una pagina por grupo. Cada usuario solo ve y toca lo de sus propios grupos.
- Gemini lee el estado de esta conexion por el registro de contexto.py (sin ver el token).
- Al conectar (y al probar) se hacen lecturas pequenas extra: publicaciones, estadisticas y buscar el Instagram vinculado a la
  pagina. Facebook se activa si lo basico responde; lo que no responda solo se avisa. Instagram lo agrega luego instagram.py.
"""
import json
import re
import secrets
import time
from urllib.parse import urlencode

import requests
from flask import Blueprint, current_app, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import cifrado, config, contexto, grupos
from .auth import current_user
from .db import ahora

bp = Blueprint("facebook", __name__)

GRAPH = "https://graph.facebook.com/v26.0"
MAX_NOMBRE = 80
ID_PAGINA = re.compile(r"^\d{5,25}$")
TOKEN_MIN, TOKEN_MAX = 20, 1000
ESTADO_BUENO = "conectado"
ESTADO_REAUTORIZAR = "reautorizar"


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _error(mensaje, estado, **extra):
    return jsonify({"error": mensaje, **extra}), estado


def _publica(f, grupo_id):
    if not f:
        return {"grupo_id": grupo_id, "conectado": False}
    return {"grupo_id": grupo_id, "conectado": True, "nombre": f["nombre"], "pagina_id": f["pagina_id"], "nombre_fb": f["nombre_fb"],
            "foto": "https://graph.facebook.com/%s/picture?type=large" % f["pagina_id"],  # la foto de una pagina es publica: no hace falta guardarla
            "token_ultimos4": f["ultimos4"], "estado": f["estado"], "conectado_en": f["conectado"], "verificado": f["verificado"]}


def _grupo_mio(grupo_id):
    return _db().uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"]))


def _verificar(token, pagina_id):
    """Pregunta a Facebook de quien es el token. Devuelve {"ok", "nombre_fb"} o {"ok": False, "error", "token_malo", "red"}.
    Se sustituye en las pruebas. Nunca incluye el token en los mensajes."""
    try:
        r = requests.get(GRAPH + "/me", params={"fields": "id,name", "access_token": token}, timeout=20)
    except requests.RequestException:
        return {"ok": False, "red": True, "token_malo": False,
                "error": "No pude comunicarme con Facebook. Inténtalo de nuevo en un momento."}
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200 and isinstance(j, dict) and j.get("id"):
        if str(j["id"]) != pagina_id:
            return {"ok": False, "red": False, "token_malo": True,
                    "error": "Ese token no pertenece a la página con ese ID. Usa el token de la PÁGINA (no el de tu usuario) "
                             "y revisa que el ID sea el de esa misma página."}
        return {"ok": True, "nombre_fb": str(j.get("name") or "")[:MAX_NOMBRE]}
    err = (j.get("error") or {}) if isinstance(j, dict) else {}
    codigo = err.get("code")
    if codigo == 190 or r.status_code == 401:
        return {"ok": False, "red": False, "token_malo": True,
                "error": "Facebook no aceptó el token: venció, se revocó o está incompleto. Genera uno nuevo y pégalo completo."}
    if codigo in (10, 200, 283):
        return {"ok": False, "red": False, "token_malo": True,
                "error": "El token no tiene permisos suficientes sobre la página. Al generarlo, marca los permisos de publicar y de ver la página."}
    if codigo == 4 or codigo == 17 or codigo == 32 or r.status_code == 429:
        return {"ok": False, "red": True, "token_malo": False,
                "error": "Facebook pide esperar un poco antes de volver a comprobar. Inténtalo en unos minutos."}
    return {"ok": False, "red": True, "token_malo": False, "error": "Facebook no pudo comprobar el token ahora. Inténtalo de nuevo en un momento."}


def _leer(token, ruta, **params):
    """Una lectura pequena a Graph. Devuelve (ok, datos, falta_permiso). Nunca lanza ni incluye el token en nada."""
    try:
        r = requests.get(GRAPH + ruta, params=dict(params, access_token=token), timeout=20)
    except requests.RequestException:
        return False, {}, False
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200 and isinstance(j, dict):
        return True, j, False
    err = (j.get("error") or {}) if isinstance(j, dict) else {}
    return False, {}, err.get("code") in (10, 200, 283) or r.status_code == 403


def _buscar_instagram(token, pagina_id):
    """Busca el Instagram vinculado a la pagina con el mismo token de la pagina. Devuelve {"estado", "id", "usuario"}:
    vinculado (y se puede leer) | sin_permiso (hay Instagram o no se pudo revisar por falta de permiso) | ninguno | no_leido."""
    ok, j, permiso = _leer(token, f"/{pagina_id}", fields="instagram_business_account{id,username}")
    if not ok:
        return {"estado": "sin_permiso" if permiso else "no_leido", "id": None, "usuario": None}
    ig = j.get("instagram_business_account")
    if not isinstance(ig, dict) or not ig.get("id"):
        return {"estado": "ninguno", "id": None, "usuario": None}
    ig_id, usuario = str(ig["id"]), str(ig.get("username") or "")[:MAX_NOMBRE]
    ok, perfil, permiso = _leer(token, f"/{ig_id}", fields="id,username")  # leerlo prueba que el token alcanza a Instagram
    if ok:
        return {"estado": "vinculado", "id": ig_id, "usuario": str(perfil.get("username") or usuario)[:MAX_NOMBRE]}
    return {"estado": "sin_permiso" if permiso else "no_leido", "id": ig_id, "usuario": usuario or None}


def _explorar(token, pagina_id):
    """Lecturas pequenas despues de comprobar el token: una por cosa, para decirle al usuario cual falla.
    Se sustituye en las pruebas. La lectura basica (la pagina) ya la hizo _verificar."""
    lecturas = [{"clave": "pagina", "nombre": "Leer la página", "ok": True, "detalle": None}]
    for clave, nombre, ruta, params in (
        ("publicaciones", "Leer publicaciones", f"/{pagina_id}/posts", {"fields": "id", "limit": "1"}),
        ("estadisticas", "Ver estadísticas", f"/{pagina_id}", {"fields": "fan_count,followers_count"}),
    ):
        ok, _, permiso = _leer(token, ruta, **params)
        detalle = None if ok else ("Al token le falta un permiso para esto." if permiso else "Facebook no respondió a esta lectura.")
        lecturas.append({"clave": clave, "nombre": nombre, "ok": ok, "detalle": detalle})
    return {"lecturas": lecturas, "instagram": _buscar_instagram(token, pagina_id)}


def quitar_instagram(db, grupo_id):
    """Instagram cuelga de la pagina: si la pagina se desconecta o cambia, su Instagram se va con ella."""
    db.run("DELETE FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,))
    grupos.poner_instagram(db, grupo_id, False)


def instagram_publico(db, grupo_id, deteccion):
    """Lo que ve el navegador de la busqueda de Instagram: estado, usuario y si ya esta agregado al grupo."""
    fila = db.uno("SELECT ig_id FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,))
    return {"estado": deteccion["estado"], "usuario": deteccion.get("usuario"),
            "agregado": bool(fila and deteccion.get("id") and fila["ig_id"] == deteccion["id"])}


def _limpiar_nombre(valor):
    return " ".join(str(valor or "").split())[:MAX_NOMBRE]


@bp.get("/api/facebook/cuentas")
def cuentas():
    u = current_user()
    mios = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (u["id"],))
    filas = {f["grupo_id"]: f for f in _db().run(
        "SELECT x.* FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id WHERE g.usuario_id = %s", (u["id"],))}
    return jsonify({"cuentas": [_publica(filas.get(g["id"]), g["id"]) for g in mios]})


@bp.put("/api/facebook/cuentas/<grupo_id>")
def conectar(grupo_id):
    """Conecta (o cambia) la pagina de Facebook del grupo. Comprueba con Facebook y solo entonces guarda."""
    g = _grupo_mio(grupo_id)
    if not g:
        return _error("Ese grupo no existe.", 404)
    if "facebook" not in json.loads(g["redes"]):
        return _error("Este grupo no usa Facebook. Actívalo en la configuración del grupo.", 409)
    datos = request.get_json(silent=True) or {}
    nombre = _limpiar_nombre(datos.get("nombre"))
    pagina_id = str(datos.get("pagina_id") or "").strip()
    token = str(datos.get("token") or "").strip()
    if not nombre:
        return _error("Escribe el nombre de la página.", 400)
    if not ID_PAGINA.match(pagina_id):
        return _error("El ID de la página son solo números (entre 5 y 25 dígitos).", 400)
    if len(token) < TOKEN_MIN or len(token) > TOKEN_MAX or any(c.isspace() for c in token):
        return _error("Pega el token de la página completo, sin espacios.", 400)
    if _db().uno("SELECT x.grupo_id FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id "
                 "WHERE x.pagina_id = %s AND x.grupo_id <> %s AND g.usuario_id <> %s", (pagina_id, grupo_id, current_user()["id"])):
        return _error("Esta cuenta ya está enlazada a otro usuario.", 409)   # la pagina ya es de OTRO usuario
    otro = _db().uno("SELECT x.grupo_id FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id "
                     "WHERE x.pagina_id = %s AND x.grupo_id <> %s", (pagina_id, grupo_id))
    if otro:
        return _error("Esa página ya está conectada a otro grupo. Cada grupo necesita su propia página.", 409)
    v = _verificar(token, pagina_id)
    if not v["ok"]:
        return _error(v["error"], 502 if v["red"] else 400)
    exploracion = _explorar(token, pagina_id)  # lo basico ya respondio: lo demas solo se avisa, no bloquea
    hora = ahora()
    db = _db()
    previa = db.uno("SELECT pagina_id FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    db.run("DELETE FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, nombre_fb, token_enc, ultimos4, estado, conectado, verificado) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
           (grupo_id, pagina_id, nombre, v["nombre_fb"], cifrado.cifrar(_cfg(), token), token[-4:], ESTADO_BUENO, hora, hora))
    if previa and previa["pagina_id"] != pagina_id:
        quitar_instagram(db, grupo_id)  # el Instagram colgaba de la pagina anterior
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id),
                    "lecturas": exploracion["lecturas"], "instagram": instagram_publico(db, grupo_id, exploracion["instagram"])})


@bp.post("/api/facebook/cuentas/<grupo_id>/probar")
def probar(grupo_id):
    """Vuelve a preguntar a Facebook si el token guardado sigue sirviendo."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    f = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not f:
        return _error("Este grupo todavía no tiene Facebook conectado.", 409)
    token = cifrado.descifrar(_cfg(), f["token_enc"])
    if not token:
        db.run("UPDATE facebook_cuentas SET estado = %s WHERE grupo_id = %s", (ESTADO_REAUTORIZAR, grupo_id))
        return _error("No pude leer el token guardado. Pégalo de nuevo.", 409, reautorizar=True)
    v = _verificar(token, f["pagina_id"])
    if v["ok"]:
        db.run("UPDATE facebook_cuentas SET estado = %s, verificado = %s, nombre_fb = %s WHERE grupo_id = %s",
               (ESTADO_BUENO, ahora(), v["nombre_fb"], grupo_id))
    elif v["token_malo"]:
        db.run("UPDATE facebook_cuentas SET estado = %s WHERE grupo_id = %s", (ESTADO_REAUTORIZAR, grupo_id))
    else:
        return _error(v["error"], 502)  # sin respuesta de Facebook: no se cambia el estado guardado
    actual = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not v["ok"]:
        return _error(v["error"], 409, reautorizar=True, cuenta=_publica(actual, grupo_id))
    exploracion = _explorar(token, f["pagina_id"])
    _revisar_instagram(db, grupo_id, exploracion["instagram"])
    return jsonify({"cuenta": _publica(actual, grupo_id), "lecturas": exploracion["lecturas"],
                    "instagram": instagram_publico(db, grupo_id, exploracion["instagram"])})


def _revisar_instagram(db, grupo_id, deteccion):
    """Si el grupo ya tiene Instagram agregado, "Probar" lo vuelve a revisar: ok si sigue vinculado y legible; si no, hay que
    arreglarlo. Cuando Facebook no responde no se cambia nada."""
    ig = db.uno("SELECT ig_id FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not ig or deteccion["estado"] == "no_leido":
        return
    if deteccion["estado"] == "vinculado" and deteccion["id"] == ig["ig_id"]:
        db.run("UPDATE instagram_cuentas SET estado = %s, verificado = %s, usuario = %s WHERE grupo_id = %s",
               (ESTADO_BUENO, ahora(), deteccion["usuario"] or "", grupo_id))
    else:
        db.run("UPDATE instagram_cuentas SET estado = %s WHERE grupo_id = %s", (ESTADO_REAUTORIZAR, grupo_id))


@bp.delete("/api/facebook/cuentas/<grupo_id>")
def desconectar(grupo_id):
    """Quita la conexion y borra el token guardado (y el Instagram que colgaba de ella). No toca nada en Facebook."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    _db().run("DELETE FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    quitar_instagram(_db(), grupo_id)
    return jsonify({"cuenta": {"grupo_id": grupo_id, "conectado": False}})


@contexto.proveedor("facebook")
def _estado_para_gemini(db, grupo):
    """Lo que Gemini sabe de Facebook en un grupo: si esta conectada y el nombre/ID de la pagina. Nunca el token."""
    f = db.uno("SELECT pagina_id, nombre, estado FROM facebook_cuentas WHERE grupo_id = %s", (grupo["id"],))
    if not f:
        return {"estado": contexto.SIN_CONECTAR, "cuenta": None}
    return {"estado": contexto.REAUTORIZAR if f["estado"] == ESTADO_REAUTORIZAR else contexto.CONECTADA,
            "cuenta": "página «%s», ID %s" % (f["nombre"], f["pagina_id"])}



# --------------------------------------------------------------------------- Conectar con Facebook (OAuth)
# Flujo: «Conectar con Facebook» -> Facebook (la persona elige que paginas autoriza) -> callback -> token de usuario de larga
# duracion (60 dias) -> /me/accounts devuelve el token de CADA pagina, y ese token de pagina NO vence mientras el permiso siga
# vigente. Solo ese token de pagina se guarda (cifrado, en la misma tabla de siempre): publicar, historias, estadisticas e
# Instagram siguen usandolo igual que con el token pegado a mano. El token de usuario nunca se guarda en la base: si hay que
# elegir entre varias paginas, vive 10 minutos CIFRADO en una cookie httponly y se borra al elegir.
OAUTH_DIALOG = "https://www.facebook.com/v26.0/dialog/oauth"
CALLBACK = "/api/facebook/oauth/callback"
SCOPES_BASICOS = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")
SCOPES = ",".join(SCOPES_BASICOS + ("read_insights", "instagram_basic", "instagram_content_publish"))
COOKIE = "dk_facebook"             # nonce del estado (anti-CSRF)
COOKIE_USUARIO = "dk_facebook_u"   # token de usuario cifrado, solo mientras se elige la pagina
ESPERA_ELEGIR = 600                # segundos

MOTIVOS = {
    "pagina_otro_usuario": "Esta cuenta ya está enlazada a otro usuario.",
    "pagina_repetida": "Esa página ya está conectada a otro grupo. Cada grupo necesita su propia página.",
    "token_malo": "Facebook no aceptó el permiso de esa página. Vuelve a pulsar «Conectar con Facebook» y deja marcada la página.",
    "facebook_fallo": "Facebook no respondió bien. Inténtalo de nuevo en un momento.",
}


def app_propia(usuario_id):
    """(app_id, secreto) de la app de Meta que la persona registro, o None."""
    f = _db().uno("SELECT app_id, secreto_enc FROM facebook_apps WHERE usuario_id = %s", (usuario_id,))
    secreto = cifrado.descifrar(_cfg(), f["secreto_enc"]) if f else None
    return (f["app_id"], secreto) if secreto else None


@bp.get("/api/facebook/app")
def app_ver():
    f = _db().uno("SELECT app_id, nombre, creada FROM facebook_apps WHERE usuario_id = %s", (current_user()["id"],))
    return jsonify({"app": {"app_id": f["app_id"], "nombre": f["nombre"], "creada": f["creada"]} if f else None})


@bp.delete("/api/facebook/app")
def app_quitar():
    """Borra la app propia (y su secreto). Las paginas ya conectadas siguen; «Conectar con Facebook» vuelve a usar la app de Dedika."""
    _db().run("DELETE FROM facebook_apps WHERE usuario_id = %s", (current_user()["id"],))
    return jsonify({"app": None})


def _app():
    """La app con la que se hace el login: la propia de la persona si registro una; si no, la de Dedika."""
    u = current_user()
    propia = app_propia(u["id"]) if u else None
    if propia:
        return propia
    c = _cfg()
    if not c.get("FACEBOOK_OAUTH_GLOBAL"):     # sin app propia no hay OAuth: se pega el token de la pagina
        return "", ""
    return c.get("FACEBOOK_APP_ID") or "", c.get("FACEBOOK_APP_SECRET") or ""


def _http(metodo, url, **kw):
    """Todas las llamadas del login a Facebook pasan por aqui (se sustituye en las pruebas)."""
    kw.setdefault("timeout", 30)
    return requests.request(metodo, url, **kw)


def _redirect_uri():
    return (_cfg()["APP_URL"] or request.host_url.rstrip("/")) + CALLBACK


def _firmador():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="facebook-oauth")


def _volver(motivo, grupo_id=None, estado="ok"):
    """Regresa a la app. /?facebook=ok|elegir&grupo=...  o  /?facebook=error&motivo=..."""
    base = config.ruta_principal(_cfg())
    destino = base + ("?facebook=error&motivo=" + motivo if motivo else "?facebook=%s&grupo=%s" % (estado, grupo_id or ""))
    resp = redirect(destino)
    resp.delete_cookie(COOKIE, path="/api/facebook")
    if estado != "elegir" or motivo:
        resp.delete_cookie(COOKIE_USUARIO, path="/api/facebook")
    return resp


def _canjear(code):
    """Cambia el codigo por un token de usuario de larga duracion. Se sustituye en las pruebas.
    Nunca pone tokens ni respuestas de Facebook en los mensajes de error."""
    cid, secreto = _app()
    r = _http("GET", GRAPH + "/oauth/access_token",
              params={"client_id": cid, "client_secret": secreto, "redirect_uri": _redirect_uri(), "code": code})
    corto = (r.json() or {}).get("access_token") if r.status_code == 200 else None
    if not corto:
        raise RuntimeError("Facebook rechazo el codigo")
    r = _http("GET", GRAPH + "/oauth/access_token",
              params={"grant_type": "fb_exchange_token", "client_id": cid, "client_secret": secreto, "fb_exchange_token": corto})
    largo = (r.json() or {}).get("access_token") if r.status_code == 200 else None
    if not largo:
        raise RuntimeError("Facebook no dio el token de larga duracion")
    return largo


def _permisos(token):
    """Permisos que la persona dejo concedidos (set), o None si no se pudo leer. Se sustituye en las pruebas."""
    ok, j, _ = _leer(token, "/me/permissions")
    if not ok:
        return None
    return {p.get("permission") for p in (j.get("data") or []) if isinstance(p, dict) and p.get("status") == "granted"}


def _paginas(token):
    """Paginas que la persona autorizo: [{"id", "name", "access_token", "foto"}], o None si Facebook no respondio.
    Se sustituye en las pruebas."""
    ok, j, _ = _leer(token, "/me/accounts", fields="id,name,access_token,picture.width(150).height(150)", limit="100")
    if not ok:
        return None
    res = []
    for p in (j.get("data") or []):
        if isinstance(p, dict) and p.get("id") and p.get("access_token"):
            pic = p.get("picture")
            url_foto = pic.get("data", {}).get("url") if isinstance(pic, dict) else None
            res.append({
                "id": str(p["id"]),
                "name": str(p.get("name") or "")[:MAX_NOMBRE],
                "access_token": p["access_token"],
                "foto": url_foto or ("https://graph.facebook.com/%s/picture?type=large" % p["id"]),
            })
    return res


def _guardar_oauth(grupo_id, usuario_id, pagina):
    """Comprueba la pagina con SU token y la guarda en el grupo. Devuelve None si quedo bien o un codigo de MOTIVOS."""
    db = _db()
    if db.uno("SELECT x.grupo_id FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.pagina_id = %s AND x.grupo_id <> %s AND g.usuario_id <> %s", (pagina["id"], grupo_id, usuario_id)):
        return "pagina_otro_usuario"
    otro = db.uno("SELECT x.grupo_id FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id "
                  "WHERE x.pagina_id = %s AND x.grupo_id <> %s", (pagina["id"], grupo_id))
    if otro:
        return "pagina_repetida"
    v = _verificar(pagina["access_token"], pagina["id"])
    if not v["ok"]:
        return "token_malo" if v["token_malo"] else "facebook_fallo"
    previa = db.uno("SELECT pagina_id, nombre FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    nombre = previa["nombre"] if previa and previa["pagina_id"] == pagina["id"] else (_limpiar_nombre(pagina["name"]) or v["nombre_fb"])
    hora = ahora()
    token = pagina["access_token"]
    db.run("DELETE FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, nombre_fb, token_enc, ultimos4, estado, conectado, verificado) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
           (grupo_id, pagina["id"], nombre, v["nombre_fb"], cifrado.cifrar(_cfg(), token), token[-4:], ESTADO_BUENO, hora, hora))
    if previa and previa["pagina_id"] != pagina["id"]:
        quitar_instagram(db, grupo_id)  # el Instagram colgaba de la pagina anterior
    return None


@bp.get("/api/facebook/conectar/<grupo_id>")
def oauth_inicio(grupo_id):
    """«Conectar con Facebook»: manda a la persona al dialogo de Facebook."""
    g = _grupo_mio(grupo_id)
    if not g:
        return _volver("grupo_no_existe")
    if "facebook" not in json.loads(g["redes"]):
        return _volver("sin_facebook")
    cid, secreto = _app()
    if not (cid and secreto):
        return _volver("facebook_no_configurado")
    nonce = secrets.token_urlsafe(16)
    estado = _firmador().dumps({"n": nonce, "g": grupo_id, "u": current_user()["id"]})
    url = OAUTH_DIALOG + "?" + urlencode({
        "client_id": cid, "redirect_uri": _redirect_uri(), "state": estado, "response_type": "code",
        "scope": SCOPES, "auth_type": "rerequest"})  # rerequest: si dijo que no a un permiso, lo vuelve a pedir
    resp = redirect(url)
    resp.set_cookie(COOKIE, nonce, max_age=600, httponly=True, secure=request.is_secure, samesite="Lax", path="/api/facebook")
    return resp


@bp.get(CALLBACK)
def oauth_retorno():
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
    if not _grupo_mio(grupo_id):
        return _volver("grupo_no_existe")
    try:
        token = _canjear(request.args["code"])
        permisos = _permisos(token)
        if permisos is not None and not set(SCOPES_BASICOS) <= permisos:
            return _volver("faltan_permisos")
        paginas = _paginas(token)
    except Exception as exc:  # noqa: BLE001
        print("[facebook] fallo al conectar: %s" % exc.__class__.__name__)  # solo la clase: un mensaje de requests puede traer el token en la URL
        return _volver("facebook_fallo")
    if paginas is None:
        return _volver("facebook_fallo")
    if not paginas:
        return _volver("sin_paginas")
    elegida = paginas[0] if len(paginas) == 1 else None
    if not elegida:  # si el grupo ya tenia una de estas paginas (reconectar), se queda con ella sin preguntar
        actual = _db().uno("SELECT pagina_id FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
        if actual:
            elegida = next((p for p in paginas if p["id"] == actual["pagina_id"]), None)
    if elegida:
        return _volver(_guardar_oauth(grupo_id, u["id"], elegida), grupo_id)
    resp = _volver(None, grupo_id, estado="elegir")  # varias paginas: la persona elige cual va en este grupo
    guardado = json.dumps({"u": u["id"], "g": grupo_id, "t": token, "e": int(time.time()) + ESPERA_ELEGIR})
    resp.set_cookie(COOKIE_USUARIO, cifrado.cifrar(_cfg(), guardado), max_age=ESPERA_ELEGIR, httponly=True,
                    secure=request.is_secure, samesite="Lax", path="/api/facebook")
    return resp


def _usuario_pendiente(grupo_id):
    """Token de usuario que dejo el callback en la cookie cifrada para elegir pagina, o None si falta, venció o es de otro."""
    crudo = request.cookies.get(COOKIE_USUARIO, "")
    claro = cifrado.descifrar(_cfg(), crudo) if crudo else None
    try:
        d = json.loads(claro) if claro else None
    except ValueError:
        return None
    u = current_user()
    if not isinstance(d, dict) or not u or d.get("u") != u["id"] or d.get("g") != grupo_id or int(d.get("e") or 0) < time.time():
        return None
    return d.get("t")


@bp.get("/api/facebook/oauth/paginas/<grupo_id>")
def oauth_paginas(grupo_id):
    """Las paginas entre las que se puede elegir (solo id, nombre e instagram vinculado; los tokens no salen del servidor)."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    token = _usuario_pendiente(grupo_id)
    if not token:
        return _error("La autorización venció. Vuelve a pulsar «Conectar con Facebook».", 409)
    paginas = _paginas(token)
    if paginas is None:
        return _error(MOTIVOS["facebook_fallo"], 502)
    res = []
    for p in paginas:
        tok = p.get("access_token") or ""
        ig = _buscar_instagram(tok, p["id"]) if tok else None
        usuario_ig = ig.get("usuario") if ig and ig.get("estado") == "vinculado" else None
        res.append({
            "id": p["id"],
            "nombre": p["name"],
            "instagram": usuario_ig,
            "foto": p.get("foto") or ("https://graph.facebook.com/%s/picture?type=large" % p["id"]),
        })
    return jsonify({"paginas": res})


@bp.post("/api/facebook/oauth/elegir/<grupo_id>")
def oauth_elegir(grupo_id):
    """Guarda la pagina elegida en el grupo."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    token = _usuario_pendiente(grupo_id)
    if not token:
        return _error("La autorización venció. Vuelve a pulsar «Conectar con Facebook».", 409)
    pagina_id = str((request.get_json(silent=True) or {}).get("pagina_id") or "").strip()
    paginas = _paginas(token)
    if paginas is None:
        return _error(MOTIVOS["facebook_fallo"], 502)
    elegida = next((p for p in paginas if p["id"] == pagina_id), None)
    if not elegida:
        return _error("Esa página no está entre las que autorizaste.", 400)
    motivo = _guardar_oauth(grupo_id, current_user()["id"], elegida)
    if motivo:
        return _error(MOTIVOS[motivo], 502 if motivo == "facebook_fallo" else 409)
    resp = jsonify({"cuenta": _publica(_db().uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id)})
    resp.delete_cookie(COOKIE_USUARIO, path="/api/facebook")
    return resp
