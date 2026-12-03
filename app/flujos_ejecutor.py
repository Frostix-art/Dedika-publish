"""Ejecutor diario de los flujos de los agentes.

Cada minuto mira los flujos activos. Si hoy es un dia activo y ya llego uno de sus horarios, toma UN video de la carpeta, escribe la
descripcion con Gemini y lo publica en las redes del flujo, con las reglas de la llave (privacidad y tope diario).
- Cada (flujo, dia, horario) se reclama una sola vez en `flujos_corridas`: nunca se repite ni se reintenta solo.
- Si la app estaba apagada y el horario paso hace mas de la tolerancia, ese horario se salta.
- Sin video disponible, se salta. Un video que ya salio (o ya esta programado) en el grupo no se vuelve a tomar.
- Si Gemini no responde, sale con el nombre del archivo."""
import json
import random
import threading
import time
from datetime import timedelta
from pathlib import Path

from . import agentes, ajustes, drive, facebook_publicar as fbp, gemini_dedika, publicados, tiktok_publicar as tp, youtube_publicar as ytp
from .db import ahora
from .muse_publish import _quieto

GRACIA_MIN = 15      # cuanto despues de su hora todavia se ejecuta un horario


def _es_video(f):
    nombre = (f.get("name") or "").lower()
    return f.get("mimeType") != drive.CARPETA and (str(f.get("mimeType") or "").startswith("video/")
                                                   or nombre.endswith((".mp4", ".mov", ".m4v", ".webm")))


def _llave(db, llave_id):
    """La llave del flujo, solo si sigue sirviendo (mismas condiciones que al llamar la API)."""
    from flask import current_app
    f = db.uno("SELECT l.* FROM agentes_llaves l JOIN usuarios u ON u.id = l.usuario_id "
               "WHERE l.id = %s AND l.estado = 'activa' AND (l.vence IS NULL OR l.vence > %s) AND u.estado = 'activo' "
               "AND (u.rol = 'admin' OR 1 = %s OR EXISTS (SELECT 1 FROM correos_autorizados c WHERE c.email = u.email))",
               (llave_id, ahora(), 1 if current_app.config["DK"]["REGISTRO_ABIERTO"] else 0))
    if not f:
        return None
    return dict(f, grupos=json.loads(f["grupos"]), permisos=json.loads(f["permisos"]), config=json.loads(f.get("config") or "{}"))


def _ya_usado(db, grupo_id, archivo_id):
    for tabla in ("facebook_posts", "youtube_posts"):
        if db.uno("SELECT 1 AS hay FROM %s WHERE grupo_id = %%s AND archivo_id = %%s AND estado <> 'cancelado'" % tabla, (grupo_id, archivo_id)):
            return True
    if publicados.publicadas(db, grupo_id, archivo_id):
        return True
    return bool(db.uno("SELECT 1 AS hay FROM flujos_corridas WHERE grupo_id = %s AND archivo_id = %s", (grupo_id, archivo_id)))


def _elegir(videos, toma):
    if toma == "aleatorio":
        return random.choice(videos)
    if toma == "nombre":
        return min(videos, key=lambda f: (f.get("name") or "").lower())
    fecha = lambda f: f.get("createdTime") or f.get("modifiedTime") or ""
    return max(videos, key=fecha) if toma == "reciente" else min(videos, key=fecha)


def _descripcion(usuario_id, nombre, estilo, red):
    base = Path(nombre).stem
    pedido = dict(estilo, extra=("%s Es para %s." % (estilo.get("extra") or "", agentes.NOMBRES_RED[red])).strip()) if red else estilo
    try:
        if estilo.get("fuente") == "propia":
            clave = ajustes.clave_de(usuario_id, ajustes.GEMINI)
            texto = gemini_dedika._llamar(clave, gemini_dedika.armar_prompt(nombre, pedido))[0] if clave else None
        else:
            texto = gemini_dedika.generar(usuario_id, nombre, pedido)[0]
    except Exception as exc:  # noqa: BLE001
        print("[flujos] Gemini fallo: %s" % type(exc).__name__)
        texto = None
    return texto or base


def _publicar(app, flujo, datos, llave):
    """Una corrida ya reclamada. Devuelve (estado, mensaje, archivo_id)."""
    db, cfg = app.config["DB"], app.config["DK"]
    grupo_id = datos["carpeta"]["grupo_id"]
    if "flujos" not in llave["permisos"] or not agentes._grupo_permitido(llave, grupo_id):
        return "saltado", "El agente ya no tiene permiso de flujos o acceso a ese grupo.", None
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return "error", "El grupo no tiene Drive conectado.", None
    carpeta = datos["carpeta"]["id"]
    if carpeta != c["root_id"]:
        drive._cadena(c, carpeta)      # falla si la carpeta no esta dentro de DEDIKA APP
    videos = [f for f in drive._hijos(c, carpeta) if _es_video(f) and _quieto(f) and not _ya_usado(db, grupo_id, f["id"])]
    if carpeta == c["publicados_id"] or not videos:
        return "saltado", "No habia videos nuevos en la carpeta.", None
    video = _elegir(videos, datos.get("toma", "antiguo"))
    archivo_id, nombre = video["id"], video.get("name") or "video"
    comun = None
    hechas, fallos = [], []
    for red in datos["redes"]:
        reglas = llave["config"].get(red)
        if agentes.REDES_PUBLICAR[red] not in llave["permisos"] or not reglas:
            fallos.append("%s: la llave ya no puede publicar ahi" % agentes.NOMBRES_RED[red])
            continue
        usadas = agentes._tiktok_hoy(grupo_id) if red == "tiktok" else agentes._publicadas_hoy(red, grupo_id)
        if usadas >= reglas["max_por_dia"]:
            fallos.append("%s: tope diario alcanzado" % agentes.NOMBRES_RED[red])
            continue
        if datos.get("adaptar", True):
            texto = _descripcion(llave["usuario_id"], nombre, datos["estilo"], red)
        else:
            comun = comun or _descripcion(llave["usuario_id"], nombre, datos["estilo"], None)
            texto = comun
        if red == "tiktok":
            r = agentes._publicar_tiktok(llave, grupo_id, archivo_id, {"descripcion": texto}, reglas)
            error = None if r["ok"] else r["error"]
            if not error:
                publicados.marcar(db, grupo_id, archivo_id, "tiktok")
                publicados.intentar_mover(app, grupo_id, archivo_id)
        elif red == "facebook":
            error = fbp.programar(app, grupo_id, archivo_id, nombre, texto)[1]
        else:
            error = ytp.programar(app, grupo_id, archivo_id, nombre, "", texto, [], reglas.get("privacidad"))[1]
        if error:
            fallos.append("%s: %s" % (agentes.NOMBRES_RED[red], error))
        else:
            hechas.append(agentes.NOMBRES_RED[red])
    mensaje = "; ".join((["Enviado a " + ", ".join(hechas)] if hechas else []) + fallos)
    return ("ok" if hechas else "error"), mensaje, archivo_id if hechas else None


def _debidos(datos, ahora_local):
    """Horarios de hoy que ya llegaron y siguen dentro de la tolerancia."""
    if agentes.DIAS_FLUJO[ahora_local.weekday()] not in datos.get("dias", agentes.DIAS_FLUJO):
        return []
    salida = []
    for h in datos.get("horarios", []):
        momento = ahora_local.replace(hour=int(h[:2]), minute=int(h[3:]), second=0, microsecond=0)
        if momento <= ahora_local <= momento + timedelta(minutes=GRACIA_MIN):
            salida.append((h, momento))
    return salida


def tick(app):
    """Una vuelta del reloj."""
    with app.app_context():
        db, cfg = app.config["DB"], app.config["DK"]
        ahora_local = tp._now(cfg)
        for flujo in db.run("SELECT * FROM agentes_flujos WHERE activo = 1 ORDER BY creado, id"):
            try:
                datos = json.loads(flujo["datos"])
                debidos = _debidos(datos, ahora_local)
                llave = _llave(db, flujo["llave_id"]) if debidos else None
                if not llave:
                    continue
                for hora, momento in debidos:
                    # un flujo creado o cambiado despues de esa hora no dispara ese horario de hoy
                    if tp._parse_cuando(cfg, flujo["actualizado"].replace("Z", "+00:00")) > momento + timedelta(seconds=59):
                        continue
                    dia = tp._iso(ahora_local)[:10]
                    if not db.run("INSERT INTO flujos_corridas (flujo_id, dia, hora, grupo_id, estado, creado) VALUES (%s, %s, %s, %s, 'en_curso', %s) "
                                  "ON CONFLICT (flujo_id, dia, hora) DO NOTHING RETURNING flujo_id",
                                  (flujo["id"], dia, hora, datos["carpeta"]["grupo_id"], ahora())):
                        continue
                    try:
                        estado, mensaje, archivo_id = _publicar(app, flujo, datos, llave)
                    except drive.DriveError as exc:
                        estado, mensaje, archivo_id = "error", exc.mensaje, None
                    except Exception as exc:  # noqa: BLE001
                        estado, mensaje, archivo_id = "error", "Fallo interno (%s)." % type(exc).__name__, None
                    db.run("UPDATE flujos_corridas SET estado = %s, mensaje = %s, archivo_id = %s WHERE flujo_id = %s AND dia = %s AND hora = %s",
                           (estado, mensaje[:300], archivo_id, flujo["id"], dia, hora))
                    agentes._anotar(llave, datos["carpeta"]["grupo_id"], "flujo %s %s" % (flujo["nombre"], hora),
                                    "error" if estado == "error" else "ok", mensaje)
            except Exception as exc:  # noqa: BLE001
                print("[flujos] error en el flujo %s: %s" % (flujo["id"], exc))


def iniciar(app):
    """Arranca el reloj (cada minuto) en un hilo. Solo lo llama create_app en produccion."""
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[flujos] error: %s" % exc)
            time.sleep(60)
    threading.Thread(target=bucle, daemon=True).start()
