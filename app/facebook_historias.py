"""Historias de Facebook por grupo. Portado de publish_photo_story / publish_video_story de D:\\dedika-studio-publisher.

Las historias solo salen de BANCO DE HISTORIAS (carpeta dentro de DEDIKA APP en el Drive del grupo) y solo van en Facebook, sin texto.
- Los clips del banco se REUTILIZAN: no se marcan como publicados ni se mueven. Un clip solo no se repite mientras tenga una historia
  activa (programada, subiendo, sin confirmar o vencida); al publicarse o cancelarse queda libre otra vez.
- La programacion es local, como el resto: la historia NO queda dentro de Facebook; la app la sube a su hora y debe estar en linea.
- Si la app estaba apagada a la hora, queda 'vencido' (vive en Postgres): se cancela para liberar el clip o se propone otra.
- Nunca se reintenta sola: si no sabemos si Facebook la publico, queda 'sin_confirmar'.
"""
import random
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import cifrado, drive, facebook_publicar as fbp, tiktok_publicar as tp
from .db import ahora, nuevo_id

BANCO = drive.BANCO_HISTORIAS      # se crea sola al conectar Drive (drive.py); aqui solo se reutiliza o se repone
EXT_FOTO = (".jpg", ".jpeg", ".png", ".webp")
MIMES_FOTO = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
OCUPAN = ("programado", "subiendo", "sin_confirmar", "vencido")
HUERFANA_MIN = 20
_claim = threading.Lock()


def _http(metodo, url, **kw):
    """Se apoya en facebook_publicar._http para que las pruebas simulen Facebook en un solo lugar."""
    return fbp._http(metodo, url, **kw)


# ---------------------------------------------------------------- el banco (carpeta de Drive)
def tipo_de(f):
    """'video', 'foto' o None segun el archivo de Drive."""
    nombre, mime = str(f.get("name") or "").lower(), str(f.get("mimeType") or "")
    if mime.startswith("video/") or nombre.endswith(tp.EXT_VIDEO):
        return "video"
    if mime.startswith("image/") or nombre.endswith(EXT_FOTO):
        return "foto"
    return None


def _cuenta(db, grupo_id):
    return db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))


def banco(app, grupo_id, crear=False):
    """(clips, creada, error). clips = [{id, nombre, tipo}] de la carpeta BANCO DE HISTORIAS; None si no existe y no se pidio crearla."""
    c = _cuenta(app.config["DB"], grupo_id)
    if not c:
        return None, False, "no tiene Drive conectado"
    try:
        hijos = drive._hijos(c, c["root_id"])
        carpeta = next((f for f in hijos if f.get("mimeType") == drive.CARPETA
                        and " ".join(str(f.get("name") or "").lower().split()) == BANCO.lower()), None)
        if not carpeta:
            if not crear:
                return None, False, None
            drive._buscar_o_crear(drive._token(c), BANCO, c["root_id"])
            return [], True, None
        clips = [{"id": f["id"], "nombre": f.get("name", ""), "tipo": tipo_de(f)} for f in drive._hijos(c, carpeta["id"])
                 if f.get("mimeType") != drive.CARPETA and tipo_de(f)]
        return sorted(clips, key=lambda x: x["nombre"].lower()), False, None
    except drive.DriveError as e:
        return None, False, "no pude leer su Drive (%s)" % e.mensaje


def en_uso(db, grupo_id):
    """Ids de clips con una historia activa (no se pueden repetir hasta que salgan o se cancelen)."""
    filas = db.run("SELECT archivo_id FROM facebook_historias WHERE grupo_id = %s AND estado IN (" + ",".join(["%s"] * len(OCUPAN)) + ")",
                   [grupo_id, *OCUPAN])
    return {f["archivo_id"] for f in filas}


def disponibles(db, grupo_id, clips):
    usados = en_uso(db, grupo_id)
    return [k for k in (clips or []) if k["id"] not in usados]


def sortear(libres, cantidad=1):
    return random.sample(libres, min(cantidad, len(libres)))


# ---------------------------------------------------------------- estado de cada historia
def _set(db, hid, **kw):
    kw["actualizada"] = ahora()
    db.run("UPDATE facebook_historias SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [hid])


def _tomar(db, hid):
    filas = db.run("UPDATE facebook_historias SET estado = 'subiendo', mensaje = %s, actualizada = %s WHERE id = %s "
                   "AND estado IN ('programado', 'vencido', 'fallido') RETURNING id", ("Subiendo la historia a Facebook...", ahora(), hid))
    return bool(filas)


# ---------------------------------------------------------------- flujo de la historia
def _foto(pagina_id, token, ruta):
    """Foto: 1) se sube sin publicar, 2) se publica como historia."""
    mime = MIMES_FOTO.get(Path(ruta).suffix.lower(), "image/jpeg")
    with open(ruta, "rb") as fh:
        sub = fbp._graph_post("%s/%s/photos" % (fbp.GRAPH, pagina_id), {"published": "false", "access_token": token}, 120, "inicio",
                              files={"source": (Path(ruta).name, fh, mime)})
    foto_id = sub.get("id")
    if not foto_id:
        raise fbp.FBError("Facebook no recibió la foto de la historia.")
    pub = fbp._graph_post("%s/%s/photo_stories" % (fbp.GRAPH, pagina_id), {"photo_id": foto_id, "access_token": token}, 60, "final")
    if not (pub.get("post_id") or pub.get("success")):
        raise fbp.FBError("Facebook no confirmó la historia de foto.", ambiguo=True)
    return pub.get("post_id") or foto_id


def _video(pagina_id, token, ruta):
    """Video: sesion de subida, bytes y cierre (el cierre publica)."""
    ini = fbp._graph_post("%s/%s/video_stories" % (fbp.GRAPH, pagina_id), {"upload_phase": "start", "access_token": token}, 60, "inicio")
    vid, url = ini.get("video_id"), ini.get("upload_url")
    if not vid or not url:
        raise fbp.FBError("Facebook no devolvió el id ni la dirección de subida de la historia.")
    try:      # esta subida no devuelve JSON: se mira directo el codigo HTTP
        with open(ruta, "rb") as fh:
            r = _http("POST", url, data=fh, timeout=(30, 600), headers={
                "Authorization": "OAuth " + token, "offset": "0", "file_size": str(Path(ruta).stat().st_size)})
    except requests.RequestException as exc:
        raise fbp.FBError("Error de red subiendo la historia: %s" % exc)
    if r.status_code >= 400:
        raise fbp.FBError("Error subiendo el video de la historia (HTTP %s)." % r.status_code)
    fin = fbp._graph_post("%s/%s/video_stories" % (fbp.GRAPH, pagina_id),
                          {"upload_phase": "finish", "video_id": vid, "access_token": token}, 60, "final")
    if not fin.get("success"):
        raise fbp.FBError("Facebook no confirmó la historia de video.", ambiguo=True)
    return fin.get("post_id") or vid


def _publicar(app, hid):
    """Baja el clip de Drive y lo publica como historia. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    h = db.uno("SELECT * FROM facebook_historias WHERE id = %s", (hid,))
    if not h:
        return
    c = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (h["grupo_id"],))
    if not c:
        _set(db, hid, estado="vencido", mensaje="Facebook no estaba conectado a su hora. Conéctalo y pídele a Gemini otra historia.")
        return
    token = cifrado.descifrar(cfg, c["token_enc"])
    if not token:
        db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (h["grupo_id"],))
        _set(db, hid, estado="fallido", mensaje="Hay que volver a conectar la página de Facebook de este grupo.")
        return
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="dk_fbh_")
        with app.app_context():
            ruta, _nombre = tp._bajar(app, h["grupo_id"], h["archivo_id"], tmp)
        post = (_video if h["tipo"] == "video" else _foto)(c["pagina_id"], token, ruta)
        _set(db, hid, estado="publicado", post_id=post, publicada=ahora(), mensaje="Historia publicada en Facebook. El clip sigue en el banco.")
    except fbp.FBError as exc:
        if exc.reautorizar:
            db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (h["grupo_id"],))
        if exc.ambiguo:
            _set(db, hid, estado="sin_confirmar", mensaje="Se cortó al publicar: revisa la página antes de repetirla (podría haber salido).")
        else:
            _set(db, hid, estado="fallido", mensaje=str(exc)[:300])
    except tp.BPError as exc:
        _set(db, hid, estado="fallido", mensaje=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, hid, estado="fallido", mensaje=("Error: %s" % exc)[:300])
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _lanzar(app, hid):
    threading.Thread(target=_publicar, args=(app, hid), daemon=True).start()


# ---------------------------------------------------------------- programar / cancelar
def programar(app, grupo_id, archivo_id, archivo, tipo, cuando=None):
    """Guarda una historia LOCAL. cuando=None -> sale ya. Devuelve (id, error)."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    if cuando:
        try:
            dt = tp._parse_cuando(cfg, cuando)
        except (TypeError, ValueError):
            return None, "La fecha de programación no es válida."
        if dt < ahora_local + timedelta(minutes=2):
            return None, "La hora ya pasó o está a menos de 2 minutos."
    else:
        dt = ahora_local
    with _claim:
        if not db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,)):
            return None, "Este grupo no tiene Facebook conectado."
        if archivo_id in en_uso(db, grupo_id):
            return None, "«%s» ya tiene una historia programada o en curso." % archivo
        hid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO facebook_historias (id, grupo_id, archivo_id, archivo, tipo, programada_para, estado, mensaje, creada, actualizada) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               (hid, grupo_id, archivo_id, archivo, "video" if tipo == "video" else "foto", tp._iso(dt), "programado",
                "Historia programada en la app para %s." % tp._iso(dt).replace("T", " ")[:16], hora, hora))
    if not cuando and _tomar(db, hid):
        _lanzar(app, hid)
    return hid, None


def cancelar(app, hid, grupo_id):
    """Solo las programadas o vencidas. Libera el clip. Devuelve True si cancelo."""
    filas = app.config["DB"].run(
        "UPDATE facebook_historias SET estado = 'cancelado', mensaje = %s, actualizada = %s WHERE id = %s AND grupo_id = %s "
        "AND estado IN ('programado', 'vencido') RETURNING id", ("Cancelada por el usuario.", ahora(), hid, grupo_id))
    return bool(filas)


# ---------------------------------------------------------------- reloj
def tick(app):
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    limite = tp._iso(ahora_local - timedelta(minutes=tp._tolerancia(cfg)))
    debidas = db.run("SELECT id FROM facebook_historias WHERE estado = 'programado' AND programada_para <= %s AND programada_para >= %s "
                     "ORDER BY programada_para", (tp._iso(ahora_local), limite))
    db.run("UPDATE facebook_historias SET estado = 'vencido', mensaje = %s, actualizada = %s WHERE estado = 'programado' AND programada_para < %s",
           ("No salió a su hora (la app estaba apagada). Cancélala para liberar el clip y pídele otra a Gemini.", ahora(), limite))
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE facebook_historias SET estado = 'sin_confirmar', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' AND actualizada < %s",
           ("Se interrumpió al subir. Revisa la página antes de repetirla (podría haber salido).", ahora(), corte))
    for r in debidas:
        if _tomar(db, r["id"]):
            _lanzar(app, r["id"])


def iniciar(app):
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[facebook historias] error: %s" % exc)
            time.sleep(30)
    threading.Thread(target=bucle, daemon=True).start()
