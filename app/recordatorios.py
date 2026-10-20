"""Recordatorios de la persona, que maneja Gemini y se ven en la campanita de arriba.

Cómo funciona:
- Gemini crea el recordatorio (texto, fecha del evento y, si la persona lo dijo, cuándo avisar) y se guarda al instante, sin tarjeta
  de aprobación (planes.py lo prepara y llama a `guardar`). También puede borrarlos (`borrar`), uno por texto o todos.
- Cada recordatorio tiene UNA hora de aviso (`avisar_para`, hora de la app, igual que las programaciones). Si la persona dijo
  «recuérdamelo el 4 de noviembre», esa es la hora de aviso. Si solo dio la fecha del evento y no dijo cuándo avisar, el aviso
  es un día antes (a la misma hora del evento, o a las 9:00 si el evento solo tiene fecha). Eso lo decide planes.py.
- No hay reloj aparte: llegada su hora, el recordatorio pasa a ser un aviso. La campanita consulta cada poco y lo muestra
  como no leído; así aparece apenas la persona abre la página o la tiene abierta a esa hora.
- Estados: pendiente (esperando su hora o ya avisado sin leer) | leido (ya visto: desaparece de la campanita) | archivado (la persona
  lo guardó: sigue debajo hasta que lo borre) | cancelado (borrado).
"""
import unicodedata
from datetime import datetime, timedelta

from flask import Blueprint, current_app, jsonify, request

from . import gema, tiktok_publicar as tp
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("recordatorios", __name__)

HORA_AVISO = 9           # si solo hay fecha (sin hora), el aviso sale a las 9:00 de la persona
ANTES = timedelta(days=1)
MAX_TEXTO = 300
MAX_AVISOS = 30          # avisos ya vencidos que muestra la campanita (no leídos primero)
MAX_ARCHIVADOS = 50      # avisos guardados que siguen debajo en la campanita


def _db():
    return current_app.config["DB"]


def a_zona(cfg, tz, valor):
    """Hora guardada (hora de la app, sin zona) -> 'YYYY-MM-DDTHH:MM' en la zona de la persona. Una fecha sola se deja igual."""
    v = str(valor or "")
    if len(v) <= 10:
        return v or None
    try:
        base = tp._tz(cfg)
        dt = datetime.fromisoformat(v)
        if base is not None and tz is not None:
            dt = dt.replace(tzinfo=base).astimezone(tz)
        return dt.strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return v[:16]


def guardar(app, usuario_id, texto, evento, avisar_iso):
    """Guarda un recordatorio. `evento` es 'YYYY-MM-DD', un ISO con hora o None; `avisar_iso` es un ISO (con o sin zona).
    Devuelve (id, ya_existia). Si ya hay uno igual (mismo texto y misma hora) no se duplica."""
    db, cfg = app.config["DB"], app.config["DK"]
    aviso = tp._iso(tp._parse_cuando(cfg, avisar_iso))
    ev = evento if (not evento or len(str(evento)) == 10) else tp._iso(tp._parse_cuando(cfg, evento))
    igual = db.uno("SELECT id FROM recordatorios WHERE usuario_id = %s AND texto = %s AND avisar_para = %s AND estado <> 'cancelado'",
                   (usuario_id, texto, aviso))
    if igual:
        return igual["id"], True
    rid, hora = nuevo_id(), ahora()
    db.run("INSERT INTO recordatorios (id, usuario_id, texto, evento_para, avisar_para, estado, creado) VALUES (%s, %s, %s, %s, %s, %s, %s)",
           (rid, usuario_id, texto, ev, aviso, "pendiente", hora))
    return rid, False


def _norm(s):
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(t.split())


def borrar(app, usuario_id, todos=False, textos=None):
    """Borra recordatorios de esta persona (pendientes, ya avisados sin leer y archivados). `todos` borra todos; `textos` borra los que
    contengan alguno de esos textos (sin importar mayúsculas ni acentos). Devuelve los textos borrados."""
    db = app.config["DB"]
    claves = [k for k in (_norm(t) for t in (textos or []) if isinstance(t, str)) if k]
    if not todos and not claves:
        return []
    filas = db.run("SELECT id, texto FROM recordatorios WHERE usuario_id = %s AND estado IN ('pendiente', 'archivado')", (usuario_id,))
    borrados = []
    for f in filas:
        if todos or any(k in _norm(f["texto"]) for k in claves):
            db.run("UPDATE recordatorios SET estado = 'cancelado' WHERE id = %s AND usuario_id = %s", (f["id"], usuario_id))
            borrados.append(f["texto"])
    return borrados


def _publico(cfg, tz, f):
    return {"id": f["id"], "texto": f["texto"], "evento": a_zona(cfg, tz, f["evento_para"]), "avisar": a_zona(cfg, tz, f["avisar_para"]),
            "estado": f["estado"]}


def _ahora(cfg):
    return tp._iso(tp._now(cfg))


def lineas_estado(app, usuario_id, zona=None, tope=60):
    """Texto para el estado que lee Gemini: los recordatorios que la persona tiene pendientes (para no duplicarlos)."""
    db, cfg = app.config["DB"], app.config["DK"]
    tz = gema.zona_de(zona)
    filas = db.run("SELECT * FROM recordatorios WHERE usuario_id = %s AND estado = 'pendiente' ORDER BY avisar_para LIMIT " + str(tope),
                   (usuario_id,))
    if not filas:
        return ["\n=== RECORDATORIOS ===", "La persona no tiene recordatorios pendientes."]
    out = ["\n=== RECORDATORIOS (los avisos salen en la campanita de la app a su hora) ==="]
    for f in filas:
        ev = a_zona(cfg, tz, f["evento_para"])
        out.append("- «%s»: avisa el %s%s" % (" ".join(f["texto"].split())[:80], a_zona(cfg, tz, f["avisar_para"]).replace("T", " "),
                                              (", evento el " + ev.replace("T", " ")) if ev else ""))
    return out


# ---------------------------------------------------------------- la campanita
@bp.get("/api/recordatorios")
def listar():
    """Avisos ya vencidos (no leídos primero) y próximos, de esta persona. `zona` = zona horaria del navegador."""
    db, cfg = _db(), current_app.config["DK"]
    uid, tz, ya = current_user()["id"], gema.zona_de(request.args.get("zona")), _ahora(cfg)
    sin_leer = db.run("SELECT * FROM recordatorios WHERE usuario_id = %s AND estado = 'pendiente' AND avisar_para <= %s "
                      "ORDER BY avisar_para DESC LIMIT " + str(MAX_AVISOS), (uid, ya))
    archivados = db.run("SELECT * FROM recordatorios WHERE usuario_id = %s AND estado = 'archivado' ORDER BY leido DESC LIMIT " + str(MAX_ARCHIVADOS), (uid,))
    return jsonify({"sin_leer": len(sin_leer), "avisos": [_publico(cfg, tz, f) for f in sin_leer + archivados]})


@bp.post("/api/recordatorios/leidos")
def todos_leidos():
    """Marca como leídos (y por tanto ya no se ven) los avisos que la persona acaba de ver. `ids` = los que tenía a la vista;
    sin `ids`, todos los que ya llegaron."""
    db, cfg = _db(), current_app.config["DK"]
    ids = (request.get_json(silent=True) or {}).get("ids")
    if isinstance(ids, list):
        for rid in ids[:MAX_AVISOS]:
            db.run("UPDATE recordatorios SET estado = 'leido', leido = %s WHERE id = %s AND usuario_id = %s AND estado = 'pendiente' AND avisar_para <= %s",
                   (ahora(), str(rid), current_user()["id"], _ahora(cfg)))
    else:
        db.run("UPDATE recordatorios SET estado = 'leido', leido = %s WHERE usuario_id = %s AND estado = 'pendiente' AND avisar_para <= %s",
               (ahora(), current_user()["id"], _ahora(cfg)))
    return jsonify({"ok": True})


@bp.post("/api/recordatorios/<rid>/archivar")
def archivar(rid):
    """Guarda el aviso: se queda debajo cada vez que se abre la campanita, hasta que la persona lo borre del archivo."""
    hecho = _db().run("UPDATE recordatorios SET estado = 'archivado', leido = %s WHERE id = %s AND usuario_id = %s "
                      "AND estado IN ('pendiente', 'leido') AND avisar_para <= %s RETURNING id",
                      (ahora(), rid, current_user()["id"], _ahora(current_app.config["DK"])))
    if not hecho:
        return jsonify({"error": "Ese aviso ya no se puede archivar."}), 404
    return jsonify({"ok": True})


@bp.post("/api/recordatorios/<rid>/leido")
def leido(rid):
    hecho = _db().run("UPDATE recordatorios SET estado = 'leido', leido = %s WHERE id = %s AND usuario_id = %s AND estado = 'pendiente' "
                      "RETURNING id", (ahora(), rid, current_user()["id"]))
    if not hecho:
        return jsonify({"error": "Ese recordatorio ya no está pendiente."}), 404
    return jsonify({"ok": True})


@bp.delete("/api/recordatorios/<rid>")
def quitar(rid):
    hecho = _db().run("UPDATE recordatorios SET estado = 'cancelado' WHERE id = %s AND usuario_id = %s AND estado <> 'cancelado' RETURNING id",
                      (rid, current_user()["id"]))
    if not hecho:
        return jsonify({"error": "Ese recordatorio no existe."}), 404
    return jsonify({"ok": True})
