"""Lista de acceso: solo la maneja el administrador (desde Configuracion).

- correos_autorizados: los correos que pueden entrar ademas de los administradores.
- solicitudes_acceso: quien intento entrar sin estar en la lista (correo ya verificado por Google). El administrador la aprueba
  (pasa a la lista) o la ignora.
Si se quita un correo de la lista, esa persona pierde el acceso de inmediato (auth.current_user lo comprueba en cada llamada).
"""
import re

from flask import Blueprint, current_app, jsonify, request

from .auth import current_user
from .db import ahora

bp = Blueprint("acceso", __name__)

CORREO = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,}$")
MAX_CORREOS = 500


def _db():
    return current_app.config["DB"]


def _solo_admin():
    u = current_user()
    return u if u and u["rol"] == "admin" else None


def _no():
    return jsonify({"error": "Solo el administrador puede manejar la lista de acceso."}), 403


def _estado():
    db = _db()
    return {"correos": [{"email": f["email"], "creado": f["creado"]} for f in db.run("SELECT email, creado FROM correos_autorizados ORDER BY creado, email")],
            "solicitudes": [{"email": f["email"], "nombre": f["nombre"], "ultimo": f["ultimo"]}
                            for f in db.run("SELECT email, nombre, ultimo FROM solicitudes_acceso ORDER BY ultimo DESC")]}


@bp.get("/api/acceso")
def ver():
    return jsonify(_estado()) if _solo_admin() else _no()


@bp.post("/api/acceso/correos")
def agregar():
    admin = _solo_admin()
    if not admin:
        return _no()
    email = str((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    if not CORREO.match(email):
        return jsonify({"error": "Escribe un correo válido (por ejemplo nombre@gmail.com)."}), 400
    db = _db()
    if db.uno("SELECT COUNT(*) AS n FROM correos_autorizados")["n"] >= MAX_CORREOS and not db.uno("SELECT email FROM correos_autorizados WHERE email = %s", (email,)):
        return jsonify({"error": "La lista llegó a su límite (%d correos)." % MAX_CORREOS}), 400
    db.run("INSERT INTO correos_autorizados (email, agregado_por, creado) VALUES (%s, %s, %s) ON CONFLICT (email) DO NOTHING", (email, admin["email"], ahora()))
    db.run("DELETE FROM solicitudes_acceso WHERE email = %s", (email,))
    return jsonify(_estado())


@bp.delete("/api/acceso/correos/<path:email>")
def quitar(email):
    if not _solo_admin():
        return _no()
    _db().run("DELETE FROM correos_autorizados WHERE email = %s", (email.strip().lower(),))
    return jsonify(_estado())


@bp.delete("/api/acceso/solicitudes/<path:email>")
def ignorar(email):
    if not _solo_admin():
        return _no()
    _db().run("DELETE FROM solicitudes_acceso WHERE email = %s", (email.strip().lower(),))
    return jsonify(_estado())
