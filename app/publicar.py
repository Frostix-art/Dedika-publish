"""Pantalla Publicar de /cuenta: publicar o programar un video de Drive en Facebook y YouTube, y ver el estado de TikTok.

- Facebook y YouTube usan los publicadores de siempre (facebook_publicar / youtube_publicar): guardan la publicacion en Postgres
  y el reloj de cada uno la envia a su hora. Aqui solo se arma la peticion de la pantalla.
- TikTok se publica por su propia ruta oficial (/api/tiktok/cuenta/subir-drive, con las reglas de Direct Post).
  Programar en TikTok para usuarios todavia no existe: la pantalla lo dice claro y solo ofrece "ahora".
- El video tiene que estar dentro de DEDIKA APP (Drive del grupo) y el grupo tiene que ser del usuario.
"""
from flask import Blueprint, current_app, jsonify, request

from . import drive, facebook_publicar as fbp, tiktok_oficial as tto, youtube_publicar as ytp
from .auth import current_user

bp = Blueprint("publicar", __name__)

REDES = {"facebook": ("facebook_cuentas", "facebook_posts"), "youtube": ("youtube_cuentas", "youtube_posts")}


@bp.errorhandler(drive.DriveError)
def _error_drive(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


def _error(mensaje, estado):
    return jsonify({"error": mensaje}), estado


def _grupo(grupo_id):
    """El grupo si es del usuario con sesion; si no, None."""
    return current_app.config["DB"].uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"]))


def _conectada(db, tabla, grupo_id):
    f = db.uno("SELECT estado FROM %s WHERE grupo_id = %%s" % tabla, (grupo_id,))
    return bool(f) and f["estado"] == "conectado"


@bp.get("/api/publicar/grupos/<grupo_id>/redes")
def redes(grupo_id):
    """Que redes tiene conectadas el grupo (para mostrar solo esas en la pantalla Publicar)."""
    db = current_app.config["DB"]
    if not _grupo(grupo_id):
        return _error("Ese grupo no existe.", 404)
    tt = tto.cuenta_de_grupo(grupo_id, current_user()["id"])
    return jsonify({
        "drive": bool(db.uno("SELECT 1 AS hay FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))),
        "facebook": _conectada(db, "facebook_cuentas", grupo_id),
        "youtube": _conectada(db, "youtube_cuentas", grupo_id),
        "tiktok": bool(tt and tt.get("conectado")),
        "tiktok_programar": False,
    })


@bp.post("/api/publicar/grupos/<grupo_id>/videos/<archivo_id>")
def publicar(grupo_id, archivo_id):
    """Publica ya (sin `cuando`) o programa (con `cuando`, ISO) el video en Facebook y/o YouTube.
    Cuerpo: {cuando?, facebook?: {descripcion}, youtube?: {titulo, descripcion, tags, privacidad, miniatura_id}}.
    Responde una entrada por red pedida: {ok, id, mensaje} o {ok: false, error}. Una red que falla no frena a la otra."""
    app, db = current_app._get_current_object(), current_app.config["DB"]
    if not _grupo(grupo_id):
        return _error("Ese grupo no existe.", 404)
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return _error("Este grupo todavia no tiene Drive conectado.", 409)
    cadena = drive._cadena(c, archivo_id)       # falla si el archivo no esta dentro de DEDIKA APP de este grupo
    archivo = (cadena[-1].get("nombre") if cadena else "") or "video"
    j = request.get_json(silent=True) or {}
    pedidas = [r for r in ("facebook", "youtube") if isinstance(j.get(r), dict)]
    if not pedidas:
        return _error("Elige al menos una red.", 400)
    cuando = str(j.get("cuando") or "").strip() or None
    resultado = {}
    for red in pedidas:
        datos = j[red]
        if red == "facebook":
            pid, error = fbp.programar(app, grupo_id, archivo_id, archivo, str(datos.get("descripcion") or ""), cuando=cuando)
        else:
            tags = datos.get("tags") or []
            if isinstance(tags, str):
                tags = [t for t in tags.replace("\n", ",").split(",")]
            miniatura = str(datos.get("miniatura_id") or "").strip() or None
            if miniatura:
                try:
                    drive._cadena(c, miniatura)      # la imagen tambien tiene que estar dentro de DEDIKA APP
                except drive.DriveError as e:
                    resultado[red] = {"ok": False, "error": "Miniatura: " + e.mensaje}
                    continue
            pid, error = ytp.programar(app, grupo_id, archivo_id, archivo, str(datos.get("titulo") or ""), str(datos.get("descripcion") or ""),
                                       tags, datos.get("privacidad"), cuando=cuando, miniatura_id=miniatura)
        if error:
            resultado[red] = {"ok": False, "error": error}
        else:
            resultado[red] = {"ok": True, "id": pid, "mensaje": "Programando. Revisa el estado abajo." if cuando else "Enviando ahora. Revisa el estado abajo."}
    return jsonify({"archivo": archivo, "resultado": resultado})


@bp.get("/api/publicar/grupos/<grupo_id>/estado")
def estado(grupo_id):
    """Ultimas publicaciones de Facebook y YouTube de este grupo (programadas, en curso, publicadas o con error)."""
    db = current_app.config["DB"]
    if not _grupo(grupo_id):
        return _error("Ese grupo no existe.", 404)
    salida = []
    for red, (_cuentas, posts) in REDES.items():
        extra = ", titulo" if red == "youtube" else ""
        for f in db.run("SELECT id, archivo, programada_para, estado, mensaje, video_id%s FROM %s WHERE grupo_id = %%s ORDER BY creada DESC LIMIT 15" % (extra, posts), (grupo_id,)):
            salida.append({"red": red, "id": f["id"], "archivo": f["archivo"], "titulo": f.get("titulo"), "programada_para": f["programada_para"],
                           "estado": f["estado"], "mensaje": f["mensaje"],
                           "cancelable": f["estado"] in ("programado", "vencido") and not f["video_id"]})
    salida.sort(key=lambda x: x["programada_para"] or "", reverse=True)
    return jsonify({"publicaciones": salida[:30]})


@bp.delete("/api/publicar/grupos/<grupo_id>/<red>/<post_id>")
def cancelar(grupo_id, red, post_id):
    """Cancela una publicacion programada (o vencida) de Facebook o YouTube."""
    app = current_app._get_current_object()
    if red not in REDES:
        return _error("Esa red no se puede cancelar desde aqui.", 400)
    if not _grupo(grupo_id):
        return _error("Ese grupo no existe.", 404)
    modulo = fbp if red == "facebook" else ytp
    if not modulo.cancelar(app, post_id, grupo_id):
        return _error("No se pudo cancelar. Solo las programadas que aun no salen; las que ya estan en Facebook o YouTube se cancelan alli.", 409)
    return jsonify({"ok": True})
