"""Instagram: cuelga de la pagina de Facebook de cada grupo. No tiene token propio: usa el de la pagina (cifrado en facebook_cuentas).

Como funciona:
- El usuario no "elige" Instagram al crear un grupo. Al conectar o probar Facebook, la app busca el Instagram vinculado a esa
  pagina (facebook._buscar_instagram) y le pregunta si quiere agregarlo.
- Aqui solo se guarda el ID y el usuario de Instagram. Ningun secreto nuevo.
- Una cuenta de Instagram solo puede estar en un grupo del mismo usuario.
- Si se desconecta la pagina de Facebook (o se cambia por otra), el Instagram se va con ella (facebook.quitar_instagram).
- La lectura se comprueba; el permiso de PUBLICAR no se puede comprobar sin publicar algo, asi que queda "sin comprobar" hasta el primer post real.
- Gemini lee el estado por el registro de contexto.py (sin ver ningun token).
"""
from flask import Blueprint, current_app, jsonify

from . import cifrado, contexto, facebook, grupos
from .auth import current_user
from .db import ahora

bp = Blueprint("instagram", __name__)

ESTADO_BUENO = "conectado"


def _db():
    return current_app.config["DB"]


def _error(mensaje, estado, **extra):
    return jsonify({"error": mensaje, **extra}), estado


def _publica(f, grupo_id):
    if not f:
        return {"grupo_id": grupo_id, "conectado": False}
    return {"grupo_id": grupo_id, "conectado": True, "usuario": f["usuario"], "ig_id": f["ig_id"], "estado": f["estado"],
            "conectado_en": f["conectado"], "verificado": f["verificado"]}


def _grupo_mio(grupo_id):
    return _db().uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"]))


def _token_de_la_pagina(db, grupo_id):
    """Devuelve (fila_facebook, token, None) o (None, None, respuesta_de_error). El token nunca sale de aqui hacia el navegador."""
    f = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not f:
        return None, None, _error("Primero conecta Facebook en este grupo: Instagram usa el token de la página.", 409)
    token = cifrado.descifrar(current_app.config["DK"], f["token_enc"])
    if not token:
        return None, None, _error("No pude leer el token de la página. Pégalo de nuevo en Facebook.", 409, reautorizar=True)
    return f, token, None


def guardar(db, grupo_id, usuario_id, d):
    """Agrega al grupo el Instagram detectado. Devuelve None si quedo, o por que no se puede (una cuenta, un solo grupo)."""
    if db.uno("SELECT x.grupo_id FROM instagram_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.ig_id = %s AND x.grupo_id <> %s AND g.usuario_id <> %s", (d["id"], grupo_id, usuario_id)):
        return "Esta cuenta ya está enlazada a otro usuario."
    if db.uno("SELECT x.grupo_id FROM instagram_cuentas x JOIN grupos g ON g.id = x.grupo_id "
              "WHERE x.ig_id = %s AND x.grupo_id <> %s", (d["id"], grupo_id)):
        return "Ese Instagram ya está en otro grupo. Una cuenta de Instagram solo puede estar en un grupo."
    hora = ahora()
    db.run("DELETE FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,))
    db.run("INSERT INTO instagram_cuentas (grupo_id, ig_id, usuario, estado, conectado, verificado) VALUES (%s, %s, %s, %s, %s, %s)",
           (grupo_id, d["id"], d["usuario"] or "", ESTADO_BUENO, hora, hora))
    grupos.poner_instagram(db, grupo_id, True)
    return None


@bp.get("/api/instagram/cuentas")
def cuentas():
    u = current_user()
    mios = _db().run("SELECT id FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (u["id"],))
    filas = {f["grupo_id"]: f for f in _db().run(
        "SELECT x.* FROM instagram_cuentas x JOIN grupos g ON g.id = x.grupo_id WHERE g.usuario_id = %s", (u["id"],))}
    return jsonify({"cuentas": [_publica(filas.get(g["id"]), g["id"]) for g in mios]})


@bp.post("/api/instagram/cuentas/<grupo_id>/detectar")
def detectar(grupo_id):
    """Vuelve a buscar el Instagram vinculado a la pagina del grupo (por ejemplo, despues de cambiar de idea)."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    f, token, error = _token_de_la_pagina(db, grupo_id)
    if error:
        return error
    deteccion = facebook._buscar_instagram(token, f["pagina_id"])
    return jsonify({"instagram": facebook.instagram_publico(db, grupo_id, deteccion)})


@bp.put("/api/instagram/cuentas/<grupo_id>")
def agregar(grupo_id):
    """Agrega al grupo el Instagram vinculado a su pagina de Facebook. Solo si se puede leer con el token de la pagina."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    db = _db()
    f, token, error = _token_de_la_pagina(db, grupo_id)
    if error:
        return error
    d = facebook._buscar_instagram(token, f["pagina_id"])
    if d["estado"] == "ninguno":
        return _error("Esta página de Facebook no tiene un Instagram vinculado.", 409)
    if d["estado"] == "sin_permiso":
        return _error("El token de la página no tiene permiso para usar Instagram. Genera uno con instagram_basic e "
                      "instagram_content_publish, cámbialo en Facebook y vuelve a intentarlo.", 409)
    if d["estado"] != "vinculado":
        return _error("Facebook no pudo responder ahora. Inténtalo de nuevo en un momento.", 502)
    problema = guardar(db, grupo_id, current_user()["id"], d)
    if problema:
        return _error(problema, 409)
    return jsonify({"cuenta": _publica(db.uno("SELECT * FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,)), grupo_id)})


@bp.delete("/api/instagram/cuentas/<grupo_id>")
def quitar(grupo_id):
    """Quita Instagram del grupo. No toca nada en Instagram ni en Facebook; la pagina sigue conectada."""
    if not _grupo_mio(grupo_id):
        return _error("Ese grupo no existe.", 404)
    facebook.quitar_instagram(_db(), grupo_id)
    return jsonify({"cuenta": {"grupo_id": grupo_id, "conectado": False}})


@contexto.proveedor("instagram")
def _estado_para_gemini(db, grupo):
    """Lo que Gemini sabe de Instagram en un grupo: si esta agregado y el usuario. Nunca ningun token."""
    f = db.uno("SELECT usuario, estado FROM instagram_cuentas WHERE grupo_id = %s", (grupo["id"],))
    if not f:
        return {"estado": contexto.SIN_CONECTAR, "cuenta": None}
    return {"estado": contexto.REAUTORIZAR if f["estado"] == "reautorizar" else contexto.CONECTADA,
            "cuenta": "@" + f["usuario"] if f["usuario"] else None}
