"""Grupos de cuentas: cada usuario crea grupos (con nombre) y elige que redes tendra.

Por ahora un grupo solo se crea y se configura; conectar las cuentas reales de cada red viene en los siguientes pasos.
Drive es parte de todo grupo: se agrega siempre, no es opcional.
"""
import json

from flask import Blueprint, current_app, jsonify, request

from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("grupos", __name__)

REDES = ("facebook", "tiktok", "youtube")  # las que el usuario elige
INSTAGRAM = "instagram"                    # no se elige: cuelga de la pagina de Facebook y lo agrega la app al detectarlo
ORDEN = REDES + (INSTAGRAM,)
SIEMPRE = "drive"                          # se activa solo
NOMBRE_POR_DEFECTO = "Mi grupo"
MAX_NOMBRE = 60
MAX_GRUPOS = 30


def _db():
    return current_app.config["DB"]


def _publico(f):
    return {"id": f["id"], "nombre": f["nombre"], "redes": json.loads(f["redes"]), "creado": f["creado"]}


def _limpiar_nombre(valor):
    return " ".join(str(valor or "").split())[:MAX_NOMBRE]


def _limpiar_redes(pedidas, con_instagram=False):
    """Lista de redes validas en orden fijo y con Drive al final; None si algo no cuadra.
    Instagram no se pide: si el grupo ya lo tenia, se conserva mientras siga usando Facebook."""
    if not isinstance(pedidas, list) or any(r not in REDES for r in pedidas):
        return None
    redes = [r for r in REDES if r in pedidas]
    if not redes:
        return None
    if con_instagram and "facebook" in redes:
        redes.append(INSTAGRAM)
    return redes + [SIEMPRE]


def poner_instagram(db, grupo_id, si):
    """Agrega o quita Instagram de las redes de un grupo (lo usa la conexion de Instagram, no el usuario)."""
    f = db.uno("SELECT redes FROM grupos WHERE id = %s", (grupo_id,))
    if not f:
        return
    actuales = set(json.loads(f["redes"])) - {INSTAGRAM, SIEMPRE}
    if si:
        actuales.add(INSTAGRAM)
    db.run("UPDATE grupos SET redes = %s WHERE id = %s", (json.dumps([r for r in ORDEN if r in actuales] + [SIEMPRE]), grupo_id))


def _nombre_repetido(usuario_id, nombre, excepto_id=None):
    filas = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND LOWER(nombre) = %s", (usuario_id, nombre.lower()))
    return any(f["id"] != excepto_id for f in filas)


@bp.get("/api/grupos")
def listar():
    filas = _db().run("SELECT * FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (current_user()["id"],))
    return jsonify({"grupos": [_publico(f) for f in filas]})


@bp.post("/api/grupos")
def crear():
    u = current_user()
    datos = request.get_json(silent=True) or {}
    nombre = _limpiar_nombre(datos.get("nombre")) or NOMBRE_POR_DEFECTO
    redes = _limpiar_redes(datos.get("redes"))
    if redes is None:
        return jsonify({"error": "Elige al menos una cuenta (y solo redes que existan)."}), 400
    db = _db()
    if db.uno("SELECT COUNT(*) AS n FROM grupos WHERE usuario_id = %s AND interno = 0", (u["id"],))["n"] >= MAX_GRUPOS:
        return jsonify({"error": f"Llegaste al máximo de {MAX_GRUPOS} grupos."}), 400
    if _nombre_repetido(u["id"], nombre):
        return jsonify({"error": "Ya tienes un grupo con ese nombre."}), 409
    fila = {"id": nuevo_id(), "nombre": nombre, "redes": json.dumps(redes), "creado": ahora()}
    db.run("INSERT INTO grupos (id, usuario_id, nombre, redes, creado) VALUES (%s, %s, %s, %s, %s)",
           (fila["id"], u["id"], fila["nombre"], fila["redes"], fila["creado"]))
    return jsonify({"grupo": _publico(fila)}), 201


@bp.patch("/api/grupos/<grupo_id>")
def cambiar(grupo_id):
    """Configuracion de un grupo: cambiar su nombre y/o sus redes (Drive sigue siempre)."""
    u = current_user()
    db = _db()
    f = db.uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"]))
    if not f:
        return jsonify({"error": "Ese grupo no existe."}), 404
    datos = request.get_json(silent=True) or {}
    nombre, redes = f["nombre"], f["redes"]
    if "nombre" in datos:
        nombre = _limpiar_nombre(datos["nombre"]) or NOMBRE_POR_DEFECTO
        if _nombre_repetido(u["id"], nombre, excepto_id=f["id"]):
            return jsonify({"error": "Ya tienes un grupo con ese nombre."}), 409
    if "redes" in datos:
        tenia_instagram = INSTAGRAM in json.loads(f["redes"])
        limpias = _limpiar_redes(datos["redes"], tenia_instagram)
        if limpias is None:
            return jsonify({"error": "Deja al menos una cuenta (y solo redes que existan)."}), 400
        redes = json.dumps(limpias)
        if tenia_instagram and INSTAGRAM not in limpias:  # sin Facebook, Instagram no tiene de donde colgar
            db.run("DELETE FROM instagram_cuentas WHERE grupo_id = %s", (f["id"],))
        if "youtube" in json.loads(f["redes"]) and "youtube" not in limpias:  # el grupo ya no usa YouTube: se olvida su canal
            db.run("DELETE FROM youtube_cuentas WHERE grupo_id = %s", (f["id"],))
        if "tiktok" in json.loads(f["redes"]) and "tiktok" not in limpias:  # el grupo ya no usa TikTok: se olvida su cuenta (key y foto)
            db.run("DELETE FROM tiktok_cuentas WHERE grupo_id = %s", (f["id"],))
            db.run("DELETE FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (f["id"],))   # tokens oficiales: se borran con la red
    db.run("UPDATE grupos SET nombre = %s, redes = %s WHERE id = %s", (nombre, redes, f["id"]))
    return jsonify({"grupo": _publico(dict(f, nombre=nombre, redes=redes))})
