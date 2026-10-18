"""Facebook: la pagina de cada grupo. Se conecta con 3 datos: nombre de la pagina, ID de la pagina y token de la pagina.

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

import requests
from flask import Blueprint, current_app, jsonify, request

from . import cifrado, contexto, grupos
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
    mios = _db().run("SELECT id FROM grupos WHERE usuario_id = %s ORDER BY creado, id", (u["id"],))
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
    otro = _db().uno("SELECT x.grupo_id FROM facebook_cuentas x JOIN grupos g ON g.id = x.grupo_id "
                     "WHERE g.usuario_id = %s AND x.pagina_id = %s AND x.grupo_id <> %s", (current_user()["id"], pagina_id, grupo_id))
    if otro:
        return _error("Esa página ya está conectada a otro de tus grupos. Cada grupo necesita su propia página.", 409)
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
