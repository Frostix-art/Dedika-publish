"""Ajustes de la cuenta (por usuario): API key de Gemini y de ElevenLabs (voz), las dos opcionales.

Cada clave se valida con su servicio, se guarda cifrada en Postgres y nunca se devuelve completa:
solo se informa si esta configurada y sus ultimos 4 caracteres.
La voz (ElevenLabs) ademas se puede activar o desactivar sin borrar la clave.
"""
import requests
from flask import Blueprint, current_app, jsonify, request

from . import cifrado
from .auth import current_user
from .db import ahora

bp = Blueprint("ajustes", __name__)

GEMINI = "gemini"
ELEVENLABS = "elevenlabs"
CLAVE_VOZ_ACTIVA = "voz_activa"
CLAVE_TEMA = "tema"
CLAVE_BIENVENIDA = "bienvenida_vista"
URL_MODELOS = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
URL_ELEVENLABS = "https://api.elevenlabs.io/v1/models"


def _db():
    return current_app.config["DB"]


def _estado(usuario_id, servicio):
    f = _db().uno("SELECT ultimos4 FROM claves WHERE usuario_id = %s AND servicio = %s", (usuario_id, servicio))
    return {"configurada": bool(f), "ultimos4": f["ultimos4"] if f else None}


def estado_gemini(usuario_id):
    return _estado(usuario_id, GEMINI)


def voz_activa(usuario_id):
    """La voz esta encendida salvo que el usuario la apague."""
    f = _db().uno("SELECT valor FROM preferencias WHERE usuario_id = %s AND clave = %s", (usuario_id, CLAVE_VOZ_ACTIVA))
    return not f or f["valor"] != "0"


def tema_de(usuario_id):
    """'oscuro' o 'claro'; claro si la persona nunca eligio."""
    f = _db().uno("SELECT valor FROM preferencias WHERE usuario_id = %s AND clave = %s", (usuario_id, CLAVE_TEMA))
    return "oscuro" if f and f["valor"] == "oscuro" else "claro"


def estado_elevenlabs(usuario_id):
    e = _estado(usuario_id, ELEVENLABS)
    e["activa"] = voz_activa(usuario_id)
    return e


def clave_de(usuario_id, servicio):
    """La clave descifrada del usuario, o None si no la tiene (o ya no se puede descifrar)."""
    f = _db().uno("SELECT valor_enc FROM claves WHERE usuario_id = %s AND servicio = %s", (usuario_id, servicio))
    return cifrado.descifrar(current_app.config["DK"], f["valor_enc"]) if f else None


def _guardar(usuario_id, servicio, clave):
    enc = cifrado.cifrar(current_app.config["DK"], clave)
    db = _db()
    db.run("DELETE FROM claves WHERE usuario_id = %s AND servicio = %s", (usuario_id, servicio))
    db.run("INSERT INTO claves (usuario_id, servicio, valor_enc, ultimos4, actualizado) VALUES (%s, %s, %s, %s, %s)",
           (usuario_id, servicio, enc, clave[-4:], ahora()))


def _clave_enviada():
    """La clave del cuerpo, limpia; None si no sirve (vacia, larga o con espacios)."""
    clave = str((request.get_json(silent=True) or {}).get("clave") or "").strip()
    if not clave or len(clave) > 200 or any(c.isspace() for c in clave):
        return None
    return clave


def _probar_clave_gemini(clave):
    """None si Google acepta la clave; si no, el texto del problema. Se sustituye en las pruebas."""
    try:
        r = requests.get(URL_MODELOS, headers={"x-goog-api-key": clave}, timeout=15)
    except requests.RequestException:
        return "No pude comunicarme con Google para comprobar la clave. Inténtalo de nuevo en un momento."
    if r.status_code == 200:
        return None
    if r.status_code in (400, 401, 403):
        return "Google no aceptó esa API key. Revisa que esté completa y activa."
    return "Google no pudo comprobar la clave ahora. Inténtalo de nuevo en un momento."


def _probar_clave_elevenlabs(clave):
    """None si ElevenLabs acepta la clave; si no, el texto del problema. Se sustituye en las pruebas."""
    try:
        r = requests.get(URL_ELEVENLABS, headers={"xi-api-key": clave}, timeout=15)
    except requests.RequestException:
        return "No pude comunicarme con ElevenLabs para comprobar la clave. Inténtalo de nuevo en un momento."
    if r.status_code == 200:
        return None
    if r.status_code == 401:
        try:
            detalle = r.json().get("detail") or {}
            estado = detalle.get("status") if isinstance(detalle, dict) else ""
        except ValueError:
            estado = ""
        if estado == "missing_permissions":
            return None  # clave restringida (por ejemplo solo voz): es valida aunque no pueda listar modelos
        return "ElevenLabs no aceptó esa API key. Revisa que esté completa y activa."
    return "ElevenLabs no pudo comprobar la clave ahora. Inténtalo de nuevo en un momento."


def bienvenida_vista(usuario_id):
    """True si la persona ya vio la pantalla de bienvenida (solo se muestra una vez por cuenta)."""
    f = _db().uno("SELECT valor FROM preferencias WHERE usuario_id = %s AND clave = %s", (usuario_id, CLAVE_BIENVENIDA))
    return bool(f) and f["valor"] == "1"


@bp.get("/api/ajustes")
def leer():
    uid = current_user()["id"]
    return jsonify({"gemini": estado_gemini(uid), "elevenlabs": estado_elevenlabs(uid), "tema": tema_de(uid),
                    "bienvenida_vista": bienvenida_vista(uid)})


@bp.put("/api/ajustes/bienvenida")
def marcar_bienvenida():
    """Guarda que la persona ya vio la bienvenida: no vuelve a salir en esta cuenta."""
    u = current_user()
    db = _db()
    db.run("DELETE FROM preferencias WHERE usuario_id = %s AND clave = %s", (u["id"], CLAVE_BIENVENIDA))
    db.run("INSERT INTO preferencias (usuario_id, clave, valor) VALUES (%s, %s, %s)", (u["id"], CLAVE_BIENVENIDA, "1"))
    return jsonify({"bienvenida_vista": True})


@bp.put("/api/ajustes/gemini")
def guardar_gemini():
    u = current_user()
    clave = _clave_enviada()
    if not clave:
        return jsonify({"error": "Pega tu API key de Gemini, sin espacios."}), 400
    problema = _probar_clave_gemini(clave)
    if problema:
        return jsonify({"error": problema}), 400
    _guardar(u["id"], GEMINI, clave)
    return jsonify({"gemini": estado_gemini(u["id"])})


@bp.delete("/api/ajustes/gemini")
def quitar_gemini():
    u = current_user()
    _db().run("DELETE FROM claves WHERE usuario_id = %s AND servicio = %s", (u["id"], GEMINI))
    return jsonify({"gemini": estado_gemini(u["id"])})


@bp.put("/api/ajustes/elevenlabs")
def guardar_elevenlabs():
    u = current_user()
    clave = _clave_enviada()
    if not clave:
        return jsonify({"error": "Pega tu API key de ElevenLabs, sin espacios."}), 400
    problema = _probar_clave_elevenlabs(clave)
    if problema:
        return jsonify({"error": problema}), 400
    _guardar(u["id"], ELEVENLABS, clave)
    return jsonify({"elevenlabs": estado_elevenlabs(u["id"])})


@bp.delete("/api/ajustes/elevenlabs")
def quitar_elevenlabs():
    u = current_user()
    _db().run("DELETE FROM claves WHERE usuario_id = %s AND servicio = %s", (u["id"], ELEVENLABS))
    return jsonify({"elevenlabs": estado_elevenlabs(u["id"])})


@bp.put("/api/ajustes/voz")
def cambiar_voz():
    """Enciende o apaga la voz sin tocar la clave guardada."""
    u = current_user()
    activa = (request.get_json(silent=True) or {}).get("activa")
    if not isinstance(activa, bool):
        return jsonify({"error": "Indica si la voz queda activa o no."}), 400
    db = _db()
    db.run("DELETE FROM preferencias WHERE usuario_id = %s AND clave = %s", (u["id"], CLAVE_VOZ_ACTIVA))
    db.run("INSERT INTO preferencias (usuario_id, clave, valor) VALUES (%s, %s, %s)",
           (u["id"], CLAVE_VOZ_ACTIVA, "1" if activa else "0"))
    return jsonify({"elevenlabs": estado_elevenlabs(u["id"])})


@bp.put("/api/ajustes/tema")
def cambiar_tema():
    """Guarda si la persona prefiere la app clara u oscura."""
    u = current_user()
    tema = (request.get_json(silent=True) or {}).get("tema")
    if tema not in ("claro", "oscuro"):
        return jsonify({"error": "El tema es claro u oscuro."}), 400
    db = _db()
    db.run("DELETE FROM preferencias WHERE usuario_id = %s AND clave = %s", (u["id"], CLAVE_TEMA))
    db.run("INSERT INTO preferencias (usuario_id, clave, valor) VALUES (%s, %s, %s)", (u["id"], CLAVE_TEMA, tema))
    return jsonify({"tema": tema})