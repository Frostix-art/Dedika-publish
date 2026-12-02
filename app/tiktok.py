"""TikTok por grupo: se conecta pegando la API key de BulkPublish (una key = una cuenta de TikTok), sin login ni redireccion.

Como funciona (portado de la app anterior, tiktok_bulkpublish.py):
- Antes de guardar nada, la app le pregunta a BulkPublish (GET /api/channels) que cuentas de TikTok tiene esa key.
  Si la key no sirve o no tiene TikTok conectado, no se guarda y se explica por que.
- La key se guarda CIFRADA en Postgres. Nunca vuelve al navegador: solo se informa que existe y sus ultimos 4 caracteres.
  Para no repetir la misma key en dos grupos se guarda tambien una huella (HMAC), que no permite recuperar la key.
- Una cuenta de TikTok por grupo. Cada usuario solo ve y toca lo de sus propios grupos.
- FOTO DE PERFIL: BulkPublish solo dice quien es la cuenta (id, plataforma y nombre), no entrega su foto. Por eso la foto
  es opcional y la pone la persona: el navegador la recorta y reduce, y aqui se guarda ya pequena en Postgres.
- Este modulo solo CONECTA y comprueba la cuenta. Subir y programar videos se construye aparte.
"""
import base64
import binascii
import hashlib
import hmac
import json
import re

import requests
from flask import Blueprint, current_app, jsonify, request

from . import cifrado
from .auth import current_user
from .db import ahora

bp = Blueprint("tiktok", __name__)

BASE = "https://app.bulkpublish.com"
KEY_MIN, KEY_MAX = 16, 300
MAX_NOMBRE = 80
MAX_FOTO = 150_000  # bytes de la imagen ya decodificada (el navegador la deja en unos 20 a 60 KB)
FOTO_RE = re.compile(r"^data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+={0,2})$")
ESTADO_BUENO = "conectado"
ESTADO_REAUTORIZAR = "reautorizar"
# Mientras TikTok no autorice la app, solo esta cuenta puede conectar TikTok (API key de BulkPublish).
CORREO_TIKTOK = "multicu3ntas1@gmail.com"


def puede_conectar_tiktok(usuario):
    return str((usuario or {}).get("email") or "").strip().lower() == CORREO_TIKTOK


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _error(mensaje, estado, **extra):
    return jsonify({"error": mensaje, **extra}), estado


def _http(metodo, url, **kw):
    """Todas las llamadas a BulkPublish pasan por aqui (se sustituye en las pruebas)."""
    kw.setdefault("timeout", 20)
    return requests.request(metodo, url, **kw)


def _publica(f, grupo_id):
    if not f:
        return {"grupo_id": grupo_id, "conectado": False}
    return {"grupo_id": grupo_id, "conectado": True, "usuario": f["usuario"], "canal_id": f["canal_id"], "key_ultimos4": f["ultimos4"],
            "foto": f["foto"], "estado": f["estado"], "conectado_en": f["conectado"], "verificado": f["verificado"]}


def _grupo_mio(grupo_id):
    return _db().uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"]))


def _huella(key):
    return hmac.new(_cfg()["SECRET_KEY"].encode(), key.encode(), hashlib.sha256).hexdigest()


def _nombre_de(canal):
    for campo in ("username", "name", "displayName", "accountName"):
        if canal.get(campo):
            return str(canal[campo]).strip()[:MAX_NOMBRE]
    return ""


def _consultar(key):
    """Pregunta a BulkPublish que cuentas de TikTok tiene la key. Devuelve {"ok": True, "canales": [{"id", "usuario"}]}
    o {"ok": False, "motivo": "key" | "sin_tiktok" | "red", "error"}. Nunca incluye la key en los mensajes."""
    try:
        r = _http("GET", BASE + "/api/channels", headers={"Authorization": "Bearer " + key})
    except requests.RequestException:
        return {"ok": False, "motivo": "red", "error": "No pude comunicarme con BulkPublish. Inténtalo de nuevo en un momento."}
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 200:
        chs = j if isinstance(j, list) else ((j.get("channels") or j.get("data") or []) if isinstance(j, dict) else [])
        tt = [c for c in chs if isinstance(c, dict) and str(c.get("platform", "")).lower() == "tiktok" and c.get("id") is not None]
        if not tt:
            return {"ok": False, "motivo": "sin_tiktok",
                    "error": "Esa key no tiene ninguna cuenta de TikTok conectada en BulkPublish. Conecta la cuenta allá y vuelve a intentarlo."}
        return {"ok": True, "canales": [{"id": str(c["id"]), "usuario": _nombre_de(c)} for c in tt]}
    if r.status_code in (401, 403):
        return {"ok": False, "motivo": "key",
                "error": "BulkPublish no aceptó la API key: es incorrecta, está incompleta o fue revocada. Copia una nueva y pégala completa."}
    if r.status_code == 429:
        return {"ok": False, "motivo": "red", "error": "BulkPublish pide esperar un poco. Inténtalo en unos minutos."}
    return {"ok": False, "motivo": "red", "error": "BulkPublish no pudo responder ahora. Inténtalo de nuevo en un momento."}


def _validar_foto(valor):
    """Devuelve (data_url_limpio, None) o (None, mensaje). Solo JPG, PNG o WebP pequeños y reales (se revisa la firma del archivo)."""
    if not isinstance(valor, str) or len(valor) > MAX_FOTO * 4 // 3 + 64:
        return None, "La imagen es demasiado pesada. Elige una más pequeña."
    m = FOTO_RE.match(valor)
    if not m:
        return None, "Eso no es una imagen válida. Usa un JPG, PNG o WebP."
    try:
        crudo = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        return None, "La imagen está dañada. Elige otra."
    if len(crudo) > MAX_FOTO:
        return None, "La imagen es demasiado pesada. Elige una más pequeña."
    firma = {"image/jpeg": crudo.startswith(b"\xff\xd8\xff"), "image/png": crudo.startswith(b"\x89PNG\r\n\x1a\n"),
             "image/webp": crudo[:4] == b"RIFF" and crudo[8:12] == b"WEBP"}[m.group(1)]
    if not firma:
        return None, "El archivo no es la imagen que dice ser. Elige otra."
    return valor, None


@bp.get("/api/tiktok/cuentas")
def cuentas():
    u = current_user()
    mios = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (u["id"],))
    filas = {f["grupo_id"]: f for f in _db().run(
        "SELECT x.* FROM tiktok_cuentas x JOIN grupos g ON g.id = x.grupo_id WHERE g.usuario_id = %s", (u["id"],))}
    # Cuentas conectadas con el inicio de sesion OFICIAL de TikTok (tiktok_oficial.py): mandan sobre las de la key vieja.
    oficiales = {f["grupo_id"]: f for f in _db().run(
        "SELECT grupo_id, nombre, avatar, conectado FROM tiktok_oficial_cuentas WHERE usuario_id = %s", (u["id"],))}
    salida = []
    for g in mios:
        o = oficiales.get(g["id"])
        if o:
            salida.append({"grupo_id": g["id"], "conectado": True, "usuario": o["nombre"] or "Cuenta de TikTok", "canal_id": None,
                           "key_ultimos4": None, "foto": o["avatar"], "estado": "conectado", "conectado_en": o["conectado"],
                           "verificado": True, "oficial": True})
        else:
            salida.append(_publica(filas.get(g["id"]), g["id"]))
    return jsonify({"cuentas": salida})


@bp.put("/api/tiktok/cuentas/<grupo_id>")
def conectar(grupo_id):
    """Conecta (o cambia) la cuenta de TikTok del grupo con su API key de BulkPublish. Comprueba y solo entonces guarda."""
    if not puede_conectar_tiktok(current_user()):
        return _error("Publicar en TikTok estará disponible pronto. Todavía no puedes conectar una cuenta de TikTok.", 403)
    g = _grupo_mio(grupo_id)
    if not g:
        return _error("Ese grupo no existe.", 404)
    if "tiktok" not in json.loads(g["redes"]):
        return _error("Este grupo no usa TikTok. Actívalo en la configuración del grupo.", 409)
    key = str((request.get_json(silent=True) or {}).get("api_key") or "").strip()
    if len(key) < KEY_MIN or len(key) > KEY_MAX or any(c.isspace() for c in key):
        return _error("Pega la API key de BulkPublish completa, sin espacios.", 400)
    db, uid = _db(), current_user()["id"]
    if db.uno("SELECT x.grupo_id FROM tiktok_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.key_hash = %s AND x.grupo_id <> %s AND g.usuario_id <> %s", (_huella(key), grupo_id, uid)):
        return _error("Esta cuenta ya está enlazada a otro usuario.", 409)
    if db.uno("SELECT x.grupo_id FROM tiktok_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.key_hash = %s AND x.grupo_id <> %s", (_huella(key), grupo_id)):
        return _error("Esa API key ya está conectada a otro grupo. Cada grupo necesita la key de su propia cuenta.", 409)
    r = _consultar(key)
    if not r["ok"]:
        return _error(r["error"], 502 if r["motivo"] == "red" else 400)
    canal = r["canales"][0]
    if not str(canal["id"]).strip().isdigit():   # BulkPublish exige channelId numerico al publicar: no se guarda uno que no lo sea
        return _error("BulkPublish no devolvió un ID de canal numérico para esa cuenta de TikTok. No se guardó nada.", 502)
    if db.uno("SELECT x.grupo_id FROM tiktok_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.canal_id = %s AND x.grupo_id <> %s AND g.usuario_id <> %s", (canal["id"], grupo_id, uid)):
        return _error("Esta cuenta ya está enlazada a otro usuario.", 409)
    if db.uno("SELECT x.grupo_id FROM tiktok_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.canal_id = %s AND x.grupo_id <> %s", (canal["id"], grupo_id)):
        return _error("Esa cuenta de TikTok ya está conectada a otro grupo.", 409)
    previa = db.uno("SELECT canal_id, foto FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,))
    foto = previa["foto"] if previa and previa["canal_id"] == canal["id"] else None  # misma cuenta: conserva su foto
    hora = ahora()
    db.run("DELETE FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,))
    db.run("INSERT INTO tiktok_cuentas (grupo_id, canal_id, usuario, key_enc, key_hash, ultimos4, foto, estado, conectado, verificado) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
           (grupo_id, canal["id"], canal["usuario"], cifrado.cifrar(_cfg(), key), _huella(key), key[-4:], foto, ESTADO_BUENO, hora, hora))
    aviso = None
    if len(r["canales"]) > 1:
        aviso = f"Esa key tiene {len(r['canales'])} cuentas de TikTok; se conectó la primera. Usa una key con una sola cuenta por grupo."
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id), "aviso": aviso})


@bp.post("/api/tiktok/cuentas/<grupo_id>/probar")
def probar(grupo_id):
    """Vuelve a preguntar a BulkPublish si la key guardada sigue sirviendo y si la cuenta sigue conectada allá."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    f = db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not f:
        return _error("Este grupo todavía no tiene TikTok conectado.", 409)
    key = cifrado.descifrar(_cfg(), f["key_enc"])
    if not key:
        db.run("UPDATE tiktok_cuentas SET estado = %s WHERE grupo_id = %s", (ESTADO_REAUTORIZAR, grupo_id))
        return _error("No pude leer la API key guardada. Pégala de nuevo.", 409, reautorizar=True)
    r = _consultar(key)
    if not r["ok"] and r["motivo"] == "red":
        return _error(r["error"], 502)  # sin respuesta de BulkPublish: no se cambia el estado guardado
    mia = next((c for c in r["canales"] if c["id"] == f["canal_id"]), None) if r["ok"] else None
    if not mia:
        db.run("UPDATE tiktok_cuentas SET estado = %s WHERE grupo_id = %s", (ESTADO_REAUTORIZAR, grupo_id))
        motivo = r["error"] if not r["ok"] else "Esa cuenta de TikTok ya no aparece con esta key en BulkPublish. Vuelve a pegar la key."
        return _error(motivo, 409, reautorizar=True, cuenta=_publica(db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id))
    db.run("UPDATE tiktok_cuentas SET estado = %s, usuario = %s, verificado = %s WHERE grupo_id = %s",
           (ESTADO_BUENO, mia["usuario"] or f["usuario"], ahora(), grupo_id))
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id)})


@bp.delete("/api/tiktok/cuentas/<grupo_id>")
def desconectar(grupo_id):
    """Quita la conexion y borra la key guardada (y la foto). No toca nada en TikTok ni en BulkPublish."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    _db().run("DELETE FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,))
    return jsonify({"cuenta": {"grupo_id": grupo_id, "conectado": False}})


MEDIOS_POR_CLICK = 40   # cada pulsacion borra hasta 40; si quedan, se vuelve a pulsar (peticiones cortas y sin pasar el limite de BulkPublish)


def _motivo_medios(r):
    if r.status_code in (401, 403):
        return "BulkPublish no aceptó la API key o esa key no puede borrar medios (usa una de propietario o administrador)."
    if r.status_code == 429:
        return "BulkPublish pide esperar un poco (límite de peticiones). Inténtalo en unos minutos."
    return "BulkPublish no pudo responder ahora. Inténtalo de nuevo en un momento."


@bp.post("/api/tiktok/cuentas/<grupo_id>/borrar-medios")
def borrar_medios(grupo_id):
    """Borra los videos guardados en la Media Library de BulkPublish de esta cuenta, para liberar espacio del plan.
    No toca TikTok ni las publicaciones ya hechas. Se niega si hay un video subiendose o publicandose (fallaria al publicar)."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    f = db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not f:
        return _error("Este grupo todavía no tiene TikTok conectado.", 409)
    if db.uno("SELECT id FROM tiktok_posts WHERE grupo_id = %s AND estado IN ('subiendo', 'publicando')", (grupo_id,)):
        return _error("Hay un video publicándose ahora. Espera a que termine para borrar los medios.", 409)
    key = cifrado.descifrar(_cfg(), f["key_enc"])
    if not key:
        return _error("No pude leer la API key guardada. Pégala de nuevo.", 409, reautorizar=True)
    cab = {"Authorization": "Bearer " + key}
    borrados, total, desde_lista = 0, 0, 0
    try:
        while borrados < MEDIOS_POR_CLICK:
            r = _http("GET", BASE + "/api/media", headers=cab, params={"page": 1, "limit": 50})
            if r.status_code != 200:
                return _error(_motivo_medios(r) + (" Se borraron %d antes del corte." % borrados if borrados else ""), 502, borrados=borrados)
            try:
                j = r.json()
            except ValueError:
                j = {}
            archivos = [a for a in ((j.get("files") if isinstance(j, dict) else None) or []) if isinstance(a, dict)]
            if not archivos:
                total, desde_lista = 0, 0
                break
            total, desde_lista, antes = int(j.get("total") or len(archivos)), 0, borrados
            for a in archivos:
                if borrados >= MEDIOS_POR_CLICK:
                    break
                if not str(a.get("id", "")).strip().isdigit():
                    continue
                d = _http("DELETE", BASE + "/api/media/%s" % a["id"], headers=cab)
                if d.status_code != 200:
                    return _error(_motivo_medios(d) + (" Se borraron %d antes del corte." % borrados if borrados else ""), 502, borrados=borrados)
                borrados += 1
                desde_lista += 1
            if borrados == antes:   # la lista no trajo nada borrable: no dar vueltas
                return _error("No pude leer la lista de medios de BulkPublish.", 502, borrados=borrados)
    except requests.RequestException:
        return _error("No pude comunicarme con BulkPublish. Inténtalo de nuevo en un momento." +
                      (" Se borraron %d antes del corte." % borrados if borrados else ""), 502, borrados=borrados)
    return jsonify({"borrados": borrados, "quedan": max(0, total - desde_lista)})


@bp.put("/api/tiktok/cuentas/<grupo_id>/foto")
def poner_foto(grupo_id):
    """La foto de perfil la pone la persona (BulkPublish no la entrega). Llega ya recortada y pequeña desde el navegador."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    if not db.uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)):
        return _error("Conecta primero la cuenta de TikTok de este grupo.", 409)
    foto, error = _validar_foto((request.get_json(silent=True) or {}).get("foto"))
    if error:
        return _error(error, 400)
    db.run("UPDATE tiktok_cuentas SET foto = %s WHERE grupo_id = %s", (foto, grupo_id))
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id)})


@bp.delete("/api/tiktok/cuentas/<grupo_id>/foto")
def quitar_foto(grupo_id):
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    if not db.uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)):
        return _error("Este grupo todavía no tiene TikTok conectado.", 409)
    db.run("UPDATE tiktok_cuentas SET foto = NULL WHERE grupo_id = %s", (grupo_id,))
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id)})
