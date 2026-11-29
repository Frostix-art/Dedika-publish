"""Contexto de cuentas para Gemini: lo que la app sabe de cada usuario, leido SIEMPRE de la base de datos.

Gemini no adivina: en cada mensaje recibe un resumen de los grupos del usuario y del estado de cada red.
Reglas que no se rompen:
  - Solo datos del propio usuario: todo se filtra por usuario_id. Nada de otros usuarios.
  - Nunca claves, tokens ni textos cifrados. Solo "esta conectada o no" y el correo de la cuenta de Drive.
  - Cada red se lee por medio de un "proveedor": una funcion que dice su estado. Cuando se construya la conexion
    de Facebook, TikTok, YouTube o Instagram, basta registrar su proveedor aqui (@proveedor("facebook")) y Gemini
    la lee sola, sin tocar nada mas.
"""
import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify

from . import ajustes, gema
from .auth import current_user

bp = Blueprint("contexto", __name__)

NOMBRES = {"drive": "Google Drive", "facebook": "Facebook", "tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram"}
ORDEN = ("drive", "facebook", "tiktok", "youtube", "instagram")

CONECTADA = "conectada"
SIN_CONECTAR = "sin_conectar"
REAUTORIZAR = "reautorizar"      # la cuenta existe pero Google (o la red) pide autorizar de nuevo
NO_ELEGIDA = "no_elegida"        # el grupo no usa esta red
NO_LEIDA = "no_leida"            # no se pudo consultar ahora

PROVEEDORES = {}                 # red -> funcion(db, grupo) -> {"estado": ..., "cuenta": correo o nombre o None}


def proveedor(red):
    """Registra la funcion que lee el estado de una red en un grupo."""
    def registrar(f):
        PROVEEDORES[red] = f
        return f
    return registrar


@proveedor("drive")
def _drive(db, grupo):
    f = db.uno("SELECT email, estado FROM drive_cuentas WHERE grupo_id = %s", (grupo["id"],))
    if not f:
        return {"estado": SIN_CONECTAR, "cuenta": None}
    return {"estado": REAUTORIZAR if f["estado"] == "reautorizar" else CONECTADA, "cuenta": f["email"]}


@proveedor("youtube")
def _youtube(db, grupo):
    f = db.uno("SELECT titulo, estado FROM youtube_cuentas WHERE grupo_id = %s", (grupo["id"],))
    if not f:
        return {"estado": SIN_CONECTAR, "cuenta": None}
    return {"estado": REAUTORIZAR if f["estado"] == "reautorizar" else CONECTADA, "cuenta": f["titulo"]}


@proveedor("tiktok")
def _tiktok(db, grupo):
    f = db.uno("SELECT usuario, estado FROM tiktok_cuentas WHERE grupo_id = %s", (grupo["id"],))
    if not f:
        return {"estado": SIN_CONECTAR, "cuenta": None}
    return {"estado": REAUTORIZAR if f["estado"] == "reautorizar" else CONECTADA, "cuenta": f["usuario"] or None}


def _estado_red(db, grupo, elegidas, red):
    """Estado de una red en un grupo. `conectable` dice si la app ya sabe conectar esa red."""
    base = {"red": red, "nombre": NOMBRES[red], "elegida": red in elegidas, "conectable": red in PROVEEDORES}
    if not base["elegida"]:
        return dict(base, estado=NO_ELEGIDA, cuenta=None)
    leer = PROVEEDORES.get(red)
    if not leer:
        return dict(base, estado=SIN_CONECTAR, cuenta=None)
    try:
        r = leer(db, grupo)
    except Exception:  # noqa: BLE001  (un fallo al leer una red no debe tumbar el chat)
        return dict(base, estado=NO_LEIDA, cuenta=None)
    return dict(base, estado=r["estado"], cuenta=r.get("cuenta"))


def _tiene_clave(db, usuario_id, servicio):
    """Solo si existe; nunca se lee ni se descifra el valor."""
    return bool(db.uno("SELECT 1 AS hay FROM claves WHERE usuario_id = %s AND servicio = %s", (usuario_id, servicio)))


def _voz_activa(db, usuario_id):
    f = db.uno("SELECT valor FROM preferencias WHERE usuario_id = %s AND clave = %s", (usuario_id, ajustes.CLAVE_VOZ_ACTIVA))
    return not f or f["valor"] != "0"


def construir(db, usuario_id):
    """Estructura con todo lo que Gemini debe saber del usuario. Solo lectura, solo datos propios."""
    u = db.uno("SELECT nombre, email FROM usuarios WHERE id = %s", (usuario_id,)) or {}
    filas = db.run("SELECT id, nombre, redes FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (usuario_id,))
    grupos, alertas = [], []
    for g in filas:
        elegidas = set(json.loads(g["redes"]))
        redes = [_estado_red(db, g, elegidas, red) for red in ORDEN]
        grupos.append({"id": g["id"], "nombre": g["nombre"], "redes": redes})
        d = redes[0]
        if d["estado"] == SIN_CONECTAR:
            alertas.append(f"El grupo «{g['nombre']}» no tiene Drive conectado: sin Drive no puede usar archivos.")
        elif d["estado"] == REAUTORIZAR:
            alertas.append(f"El Drive del grupo «{g['nombre']}» necesita volver a autorizarse (Drive > Reautorizar).")
    resumen = {}
    for red in ORDEN:
        todas = [r for g in grupos for r in g["redes"] if r["red"] == red]
        resumen[red] = {
            "grupos_que_la_usan": sum(1 for r in todas if r["elegida"]),
            "conectadas": sum(1 for r in todas if r["estado"] == CONECTADA),
            "por_reautorizar": sum(1 for r in todas if r["estado"] == REAUTORIZAR),
        }
    return {
        "usuario": {"nombre": u.get("nombre") or "", "email": u.get("email") or ""},
        "gemini": {"configurada": _tiene_clave(db, usuario_id, ajustes.GEMINI)},
        "voz": {"configurada": _tiene_clave(db, usuario_id, ajustes.ELEVENLABS), "activa": _voz_activa(db, usuario_id)},
        "grupos": grupos,
        "alertas": alertas,
        "resumen": resumen,
    }


def _limpio(texto, largo=80):
    """Texto de una sola linea y corto: los nombres los escribe el usuario y van dentro del prompt."""
    return " ".join(str(texto or "").split())[:largo]


def _linea_red(r):
    n = r["nombre"]
    e = r["estado"]
    if e == NO_ELEGIDA:
        if r["red"] == "instagram":
            return f"- {n}: no agregado en este grupo (se agrega desde Facebook, si la página tiene un Instagram vinculado)."
        return f"- {n}: no elegida en este grupo."
    if e == CONECTADA:
        return f"- {n}: CONECTADA" + (f" (cuenta: {_limpio(r['cuenta'])})." if r["cuenta"] else ".")
    if e == REAUTORIZAR:
        return f"- {n}: conectada pero HAY QUE VOLVER A AUTORIZAR" + (f" (cuenta: {_limpio(r['cuenta'])})." if r["cuenta"] else ".")
    if e == NO_LEIDA:
        return f"- {n}: no pude leer su estado ahora."
    if r["conectable"]:
        return f"- {n}: elegida pero SIN CONECTAR."
    return f"- {n}: elegida, SIN CONECTAR todavía (la app aún no tiene la conexión de esta red; no digas que se puede conectar hoy)."


def a_texto(ctx, ahora=None, zona=None):
    """El contexto en texto plano para Gemini. `zona` = zona horaria de la persona (la del navegador); sin ella, la hora va en UTC."""
    ahora = ahora or datetime.now(timezone.utc)
    nombre = _limpio(ctx["usuario"]["nombre"]) or "(sin nombre)"
    lineas = [
        gema.texto_ahora(zona, ahora),
        f"Usuario: {nombre} ({_limpio(ctx['usuario']['email'])}).",
        "Un GRUPO junta las cuentas de un mismo proyecto: su Google Drive (obligatorio, siempre activo) y las redes que se eligieron.",
        "Redes que la app ya sabe conectar hoy: " + ", ".join(NOMBRES[r] for r in ORDEN if r in PROVEEDORES) + ". "
        "Las demás se pueden elegir en un grupo, pero su conexión todavía no existe.",
        "Instagram no se elige al crear el grupo: cuelga de la página de Facebook (usa su token) y se agrega desde la pantalla de Facebook "
        "cuando la página tiene un Instagram vinculado.",
    ]
    if not ctx["grupos"]:
        lineas.append("Todavía no hay ningún grupo creado.")
    for g in ctx["grupos"]:
        lineas.append(f"\n=== GRUPO: {_limpio(g['nombre'])} ===")
        lineas.extend(_linea_red(r) for r in g["redes"])
    if ctx["grupos"]:
        lineas.append("\nRESUMEN POR RED (en todos los grupos):")
        for red in ORDEN:
            s = ctx["resumen"][red]
            if red == "drive":
                lineas.append(f"- Google Drive: conectado en {s['conectadas']} de {len(ctx['grupos'])} grupo(s).")
            else:
                lineas.append(f"- {NOMBRES[red]}: la usan {s['grupos_que_la_usan']} grupo(s); conectada en {s['conectadas']}.")
    if ctx["alertas"]:
        lineas.append("\nALERTAS:")
        lineas.extend("- " + a for a in ctx["alertas"])
    voz = ctx["voz"]
    lineas.append("\nAJUSTES: Gemini activa. Voz (ElevenLabs): "
                  + ("configurada y " + ("activa." if voz["activa"] else "apagada.") if voz["configurada"] else "sin configurar."))
    return "\n".join(lineas)


def texto_para(db, usuario_id, zona=None):
    return a_texto(construir(db, usuario_id), zona=zona)


@bp.get("/api/contexto")
def ver():
    """El mismo estado que lee Gemini, en JSON, solo del usuario con sesion."""
    return jsonify({"contexto": construir(current_app.config["DB"], current_user()["id"])})
