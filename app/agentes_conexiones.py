"""Lo que un agente puede dejar CONECTADO (permiso `conectar`) y las skills que le ensenan a hacerlo. Rutas en /api/agente/v1.

- App de Meta propia de la persona (/facebook/app): el agente registra el ID y el secreto; desde entonces «Conectar con Facebook» usa esa app
  (ver facebook._app). El secreto se guarda CIFRADO y ninguna ruta lo devuelve.
- Pagina de Facebook de un grupo (/grupos/{id}/facebook): el agente entrega el token de la pagina. Pasa por las MISMAS comprobaciones que la
  pantalla (facebook._guardar_oauth): token de esa pagina y una pagina en un solo grupo.

Reglas: el agente nunca REEMPLAZA algo ya conectado (otra app u otra pagina): eso lo quita la persona desde la app. Ningun secreto ni token
sale en respuestas, errores ni registro de actividad.
"""
import os
import re

import requests
from flask import current_app, g, jsonify

from . import cifrado, facebook, instagram
from .agentes import _db, _error, agente_requerido, bp
from .db import ahora

APP_ID = re.compile(r"^\d{5,25}$")
SECRETO = re.compile(r"^\S{16,128}$")
PERMISOS_META = tuple(facebook.SCOPES.split(",")) + ("instagram_manage_insights",)
CARPETA_SKILLS = os.path.join(os.path.dirname(__file__), "skills")
SKILLS = {"conectar-facebook": {"titulo": "Conectar las paginas de Facebook de la persona con su propia app de Meta", "permiso": "conectar"}}


def _cfg():
    return current_app.config["DK"]


def _cuerpo():
    from flask import request
    j = request.get_json(silent=True)
    return j if isinstance(j, dict) else {}


def _graph(ruta, params):
    """(estado HTTP, json) de una lectura a Graph, o (None, {}) si no hubo respuesta. Se sustituye en las pruebas.
    Nunca lanza ni registra nada: los parametros llevan secretos."""
    try:
        r = requests.get(facebook.GRAPH + ruta, params=params, timeout=20)
        j = r.json()
    except (requests.RequestException, ValueError):
        return None, {}
    return r.status_code, j if isinstance(j, dict) else {}


def _datos_para_meta():
    """Lo que hay que escribir en developers.facebook.com para que la app de la persona funcione con Dedika."""
    from flask import request
    base = (_cfg()["APP_URL"] or request.host_url.rstrip("/"))
    return {"dominio": base.split("//", 1)[-1].split("/")[0],
            "redirect_uri": facebook._redirect_uri(),
            "privacidad_url": base + "/privacidad-apps-propias",
            "terminos_url": base + "/terminos",
            "borrado_datos_url": base + "/privacidad-apps-propias",
            "permisos": list(PERMISOS_META)}


@bp.get("/api/agente/v1/facebook/app")
@agente_requerido("conectar")
def facebook_app_ver():
    f = _db().uno("SELECT app_id, nombre FROM facebook_apps WHERE usuario_id = %s", (g.agente["usuario_id"],))
    return jsonify({"registrada": bool(f), "app_id": f["app_id"] if f else None, "nombre": f["nombre"] if f else None,
                    "datos_para_meta": _datos_para_meta()})


@bp.put("/api/agente/v1/facebook/app")
@agente_requerido("conectar")
def facebook_app_guardar():
    """Cuerpo: {app_id, app_secret, reemplazar?}. Comprueba el par con Facebook antes de guardarlo.
    Si ya hay otra app registrada, solo se cambia con reemplazar=true (el agente lo confirma antes con la persona)."""
    llave, db, d = g.agente, _db(), _cuerpo()
    app_id, secreto = str(d.get("app_id") or "").strip(), str(d.get("app_secret") or "").strip()
    if not APP_ID.match(app_id):
        return _error("app_id son solo numeros (el identificador de la app de Meta).", 400)
    if not SECRETO.match(secreto):
        return _error("app_secret va completo y sin espacios (la clave secreta de la app).", 400)
    previa = db.uno("SELECT app_id FROM facebook_apps WHERE usuario_id = %s", (llave["usuario_id"],))
    reemplaza = bool(previa and previa["app_id"] != app_id)
    if reemplaza and d.get("reemplazar") is not True:
        return _error("La persona ya tiene registrada otra app de Meta (%s). Para cambiarla, confirma con ella y vuelve a llamar con \"reemplazar\": true." % previa["app_id"], 409)
    estado, j = _graph("/" + app_id, {"fields": "id,name", "access_token": app_id + "|" + secreto})
    if estado is None or estado >= 500 or estado == 429:
        return _error("Facebook no respondio ahora. Intentalo en un momento.", 502)
    if estado != 200 or str(j.get("id")) != app_id:
        return _error("Facebook no acepto ese app_id con ese app_secret. Revisa que sean de la misma app.", 400)
    nombre = " ".join(str(j.get("name") or "").split())[:80]
    db.run("DELETE FROM facebook_apps WHERE usuario_id = %s", (llave["usuario_id"],))
    db.run("INSERT INTO facebook_apps (usuario_id, app_id, secreto_enc, nombre, creada) VALUES (%s, %s, %s, %s, %s)",
           (llave["usuario_id"], app_id, cifrado.cifrar(_cfg(), secreto), nombre, ahora()))
    out = {"registrada": True, "app_id": app_id, "nombre": nombre, "datos_para_meta": _datos_para_meta()}
    if reemplaza:
        # Los tokens de las paginas ya conectadas se sacaron con la app anterior: siguen valiendo mientras esa app exista.
        n = db.uno("SELECT COUNT(*) AS n FROM facebook_cuentas fc JOIN grupos gr ON gr.id = fc.grupo_id WHERE gr.usuario_id = %s", (llave["usuario_id"],))
        out.update({"reemplazada": True, "app_anterior": previa["app_id"], "paginas_conectadas": int(n["n"]) if n else 0,
                    "aviso": "Las paginas ya conectadas siguen con el token de la app anterior; si esa app se borra o se desactiva dejaran de publicar y habra que reconectarlas con la app nueva."})
    return jsonify(out)


def _vencimiento(usuario_id, token):
    """("no_vence" | "sin_comprobar", None) o (None, mensaje). Solo se puede comprobar si el token es de la app registrada."""
    propia = facebook.app_propia(usuario_id)
    if not propia:
        return "sin_comprobar", None
    app_id, secreto = propia
    estado, j = _graph("/debug_token", {"input_token": token, "access_token": app_id + "|" + secreto})
    info = j.get("data") if estado == 200 else None
    if not isinstance(info, dict) or str(info.get("app_id")) != app_id:
        return "sin_comprobar", None
    if not info.get("is_valid"):
        return None, "Facebook dice que ese token ya no es valido. Genera uno nuevo."
    if info.get("type") != "PAGE":
        return None, "Ese token no es de PAGINA. Usa el que devuelve /me/accounts para esa pagina."
    if info.get("expires_at") != 0:
        return None, "Ese token vence. Cambia primero el token de usuario por uno de larga duracion y vuelve a pedir el de la pagina."
    faltan = [p for p in facebook.SCOPES_BASICOS if p not in (info.get("scopes") or [])]
    if faltan:
        return None, "Al token le faltan permisos: " + ", ".join(faltan) + "."
    return "no_vence", None


@bp.get("/api/agente/v1/grupos/<grupo_id>/facebook")
@agente_requerido("conectar")
def facebook_pagina_ver(grupo_id):
    f = _db().uno("SELECT pagina_id, nombre, estado FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    ig = _db().uno("SELECT usuario FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,))
    return jsonify({"conectado": bool(f), "pagina_id": f["pagina_id"] if f else None, "nombre": f["nombre"] if f else None,
                    "estado": f["estado"] if f else None, "instagram": ig["usuario"] if ig else None})


@bp.post("/api/agente/v1/grupos/<grupo_id>/facebook")
@agente_requerido("conectar")
def facebook_pagina_conectar(grupo_id):
    """Cuerpo: {pagina_id, token, nombre?, instagram?}. `instagram` true agrega tambien el Instagram vinculado a la pagina."""
    llave, db, d = g.agente, _db(), _cuerpo()
    grupo = db.uno("SELECT redes FROM grupos WHERE id = %s", (grupo_id,))
    if "facebook" not in (grupo["redes"] or ""):
        return _error("Ese grupo no usa Facebook: la persona debe activarlo en la configuracion del grupo.", 409)
    pagina_id, token = str(d.get("pagina_id") or "").strip(), str(d.get("token") or "").strip()
    if not facebook.ID_PAGINA.match(pagina_id):
        return _error("pagina_id son solo numeros (entre 5 y 25 digitos).", 400)
    if not facebook.TOKEN_MIN <= len(token) <= facebook.TOKEN_MAX or any(c.isspace() for c in token):
        return _error("token es el token de la pagina completo, sin espacios.", 400)
    previa = db.uno("SELECT pagina_id FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    if previa and previa["pagina_id"] != pagina_id:
        return _error("Este grupo ya tiene otra pagina conectada. Solo la persona puede desconectarla desde la app.", 409)
    vence, error = _vencimiento(llave["usuario_id"], token)
    if error:
        return _error(error, 400)
    pagina = {"id": pagina_id, "name": str(d.get("nombre") or ""), "access_token": token}
    motivo = facebook._guardar_oauth(grupo_id, llave["usuario_id"], pagina)
    if motivo == "token_malo":
        return _error("Facebook no acepto el token para esa pagina. Revisa que sea el token de ESA pagina y con sus permisos.", 400)
    if motivo:
        return _error(facebook.MOTIVOS[motivo], 502 if motivo == "facebook_fallo" else 409)
    deteccion = facebook._buscar_instagram(token, pagina_id)
    ig = {"estado": deteccion["estado"], "usuario": deteccion.get("usuario"), "agregado": False, "aviso": None}
    if d.get("instagram") is True and deteccion["estado"] == "vinculado":
        problema = instagram.guardar(db, grupo_id, llave["usuario_id"], deteccion)
        ig["agregado"], ig["aviso"] = problema is None, problema
    else:
        ig["agregado"] = bool(db.uno("SELECT 1 AS hay FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,)))
    fila = db.uno("SELECT pagina_id, nombre FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    return jsonify({"conectado": True, "pagina_id": fila["pagina_id"], "nombre": fila["nombre"], "vencimiento": vence, "instagram": ig})


@bp.get("/api/agente/v1/skills")
@agente_requerido()
def skills_listar():
    return jsonify({"skills": [{"id": k, "titulo": v["titulo"], "permiso": v["permiso"],
                                "puedes_usarla": v["permiso"] in g.agente["permisos"]} for k, v in SKILLS.items()]})


@bp.get("/api/agente/v1/skills/<skill_id>")
@agente_requerido()
def skills_leer(skill_id):
    if skill_id not in SKILLS:
        return _error("Esa skill no existe.", 404)
    with open(os.path.join(CARPETA_SKILLS, skill_id + ".md"), encoding="utf-8") as f:
        texto = f.read()
    return jsonify({"id": skill_id, "titulo": SKILLS[skill_id]["titulo"], "permiso": SKILLS[skill_id]["permiso"], "texto": texto})
