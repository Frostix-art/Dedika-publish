"""Cuando un video pasa a YA PUBLICADOS.

Cada video lleva tres fases: Facebook, YouTube y TikTok. El video NO se mueve de DEDIKA APP a YA PUBLICADOS hasta que salio en
TODAS las redes de video que ese grupo usa. Mientras falte una, se queda donde esta (para que las demas redes lo sigan viendo).

- Las redes que cuentan son las del grupo (grupos.redes) que sean de video: facebook, youtube y tiktok.
  Un grupo que solo usa TikTok mueve el video apenas sale en TikTok.
- Cada publicador marca su red al terminar (marcar) y pide moverlo (intentar_mover). La persona tambien puede marcar o desmarcar
  una red a mano (por ejemplo si subio el video a YouTube por fuera de la app).
"""
import json

from flask import Blueprint, current_app, jsonify

from . import drive
from .auth import current_user
from .db import ahora

bp = Blueprint("publicados", __name__)

REDES_VIDEO = ("facebook", "youtube", "tiktok")
NOMBRES = {"facebook": "Facebook", "youtube": "YouTube", "tiktok": "TikTok"}


def requeridas(db, grupo_id):
    """Redes de video que este grupo usa, en orden fijo."""
    g = db.uno("SELECT redes FROM grupos WHERE id = %s", (grupo_id,))
    redes = json.loads(g["redes"]) if g else []
    return [r for r in REDES_VIDEO if r in redes]


def publicadas(db, grupo_id, archivo_id):
    filas = db.run("SELECT red FROM video_publicado WHERE grupo_id = %s AND archivo_id = %s", (grupo_id, archivo_id))
    return [f["red"] for f in filas]


def faltan(db, grupo_id, archivo_id):
    ya = publicadas(db, grupo_id, archivo_id)
    return [r for r in requeridas(db, grupo_id) if r not in ya]


def marcar(db, grupo_id, archivo_id, red):
    if not db.uno("SELECT 1 AS hay FROM video_publicado WHERE grupo_id = %s AND archivo_id = %s AND red = %s", (grupo_id, archivo_id, red)):
        db.run("INSERT INTO video_publicado (grupo_id, archivo_id, red, publicado) VALUES (%s, %s, %s, %s)",
               (grupo_id, archivo_id, red, ahora()))


def desmarcar(db, grupo_id, archivo_id, red):
    db.run("DELETE FROM video_publicado WHERE grupo_id = %s AND archivo_id = %s AND red = %s", (grupo_id, archivo_id, red))


def intentar_mover(app, grupo_id, archivo_id):
    """Mueve el video a YA PUBLICADOS si ya salio en todas sus redes. Devuelve (estado, faltan):
    'movido' (o ya estaba alli), 'faltan' (con la lista de redes que faltan) o 'error' (no se pudo mover en Drive)."""
    db = app.config["DB"]
    pendientes = faltan(db, grupo_id, archivo_id)
    if pendientes:
        return "faltan", pendientes
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return "error", []
    try:
        with app.app_context():     # el reloj corre sin peticion: Drive necesita el contexto para leer su configuracion
            f = drive._api(c, "GET", "/files/" + drive._id(archivo_id), params={"fields": "id,parents,trashed"})
            padres = f.get("parents") or []
            if c["publicados_id"] in padres:
                return "movido", []
            params = {"addParents": c["publicados_id"], "fields": "id"}
            if padres:
                params["removeParents"] = ",".join(padres)
            drive._api(c, "PATCH", "/files/" + drive._id(archivo_id), params=params)
            return "movido", []
    except drive.DriveError:
        return "error", []


def frase(estado, pendientes):
    """Texto corto para el mensaje de una publicacion."""
    if estado == "movido":
        return "Ya salió en todas sus redes y pasó a YA PUBLICADOS."
    if estado == "faltan":
        return "Se queda en DEDIKA APP hasta salir también en " + ", ".join(NOMBRES[r] for r in pendientes) + "."
    return "No pude moverlo a YA PUBLICADOS: muévelo a mano en Drive."


# ---------------------------------------------------------------- API (ver o marcar a mano en que redes salio un video)
@bp.errorhandler(drive.DriveError)
def _error_drive(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


def _error(mensaje, estado):
    return jsonify({"error": mensaje}), estado


def _datos(db, grupo_id, archivo_id):
    return {"requeridas": requeridas(db, grupo_id), "publicadas": publicadas(db, grupo_id, archivo_id),
            "faltan": faltan(db, grupo_id, archivo_id)}


def _comprobar(grupo_id, archivo_id):
    """Grupo mio con Drive, y archivo dentro de DEDIKA APP de ese grupo. Devuelve (db, error)."""
    db = current_app.config["DB"]
    if not db.uno("SELECT 1 AS hay FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"])):
        return None, _error("Ese grupo no existe.", 404)
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return None, _error("Este grupo todavía no tiene Drive conectado.", 409)
    drive._cadena(c, archivo_id)
    return db, None


@bp.get("/api/grupos/<grupo_id>/videos/<archivo_id>/redes")
def ver(grupo_id, archivo_id):
    db, err = _comprobar(grupo_id, archivo_id)
    return err or jsonify(_datos(db, grupo_id, archivo_id))


@bp.put("/api/grupos/<grupo_id>/videos/<archivo_id>/redes/<red>")
def marcar_a_mano(grupo_id, archivo_id, red):
    """La persona dice que el video ya salio en esa red. Si con eso salio en todas, se mueve a YA PUBLICADOS."""
    db, err = _comprobar(grupo_id, archivo_id)
    if err:
        return err
    if red not in requeridas(db, grupo_id):
        return _error("Este grupo no usa %s." % NOMBRES.get(red, red), 400)
    marcar(db, grupo_id, archivo_id, red)
    estado, pendientes = intentar_mover(current_app._get_current_object(), grupo_id, archivo_id)
    return jsonify({**_datos(db, grupo_id, archivo_id), "estado": estado, "mensaje": frase(estado, pendientes)})


@bp.delete("/api/grupos/<grupo_id>/videos/<archivo_id>/redes/<red>")
def desmarcar_a_mano(grupo_id, archivo_id, red):
    db, err = _comprobar(grupo_id, archivo_id)
    if err:
        return err
    desmarcar(db, grupo_id, archivo_id, red)
    return jsonify(_datos(db, grupo_id, archivo_id))
