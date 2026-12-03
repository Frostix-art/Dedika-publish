"""Publicar y programar Reels en Facebook por grupo. Portado de server.py (publish_feed_reel) de D:\\dedika-studio-publisher.

Reglas del proyecto (las mismas de TikTok y YouTube):
- La programacion SIEMPRE es local: se guarda en Postgres y el video NO sale de Drive hasta su hora. A la hora se baja de Drive y se
  publica como Reel (flujo video_reels de Meta: start, subida a rupload.facebook.com, finish). Nunca se usa scheduled_publish_time.
- Si la app estaba apagada a la hora (mas alla de la tolerancia) NO se publica sola: queda 'vencido'.
- Nunca se reintenta solo: un reintento podria duplicar el Reel. Si no sabemos si Facebook lo publico, queda 'sin_confirmar'.
- El video pasa de DEDIKA APP a YA PUBLICADOS solo cuando salio en TODAS las redes de video de su grupo (ver publicados.py).
- Desconectar Facebook NO cancela nada: lo programado sigue en la base y, si a su hora no hay pagina, queda 'vencido'.

El token de la pagina vive cifrado en facebook_cuentas.token_enc. No hay pantalla: la maneja Gema desde planes.py.
"""
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import cifrado, publicados, tiktok_publicar as tp
from .db import ahora, nuevo_id

GRAPH = "https://graph.facebook.com/v26.0"
DESC_MAX = 2200
OCUPAN = ("programado", "subiendo", "publicado", "sin_confirmar")
HUERFANA_MIN = 20       # una publicacion 'subiendo' sin avance por tanto tiempo se da por interrumpida
REANUDAR_MAX = 5        # veces que se reanuda una subida cortada
REANUDAR_ESPERA = 5     # segundos entre reanudaciones (las pruebas lo ponen en 0)
_claim = threading.Lock()


class FBError(RuntimeError):
    def __init__(self, msg, ambiguo=False, reautorizar=False):
        super().__init__(msg)
        self.ambiguo = ambiguo          # True si el Reel pudo haber salido: NO dar por fallido ni reintentar solo
        self.reautorizar = reautorizar  # el token de la pagina ya no sirve


def _http(metodo, url, **kw):
    """Todas las llamadas a Facebook pasan por aqui (se sustituye en las pruebas)."""
    return requests.request(metodo, url, **kw)


def limpiar(s, limite=DESC_MAX):
    return (s or "").strip()[:limite]


# ---------------------------------------------------------------- estado de cada publicacion
def _set(db, post_id, **kw):
    kw["actualizada"] = ahora()
    db.run("UPDATE facebook_posts SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [post_id])


def _tomar(db, post_id):
    """Marca la publicacion como 'subiendo'. Atomico en la base: aunque dos procesos lo intenten, solo uno lo consigue."""
    filas = db.run("UPDATE facebook_posts SET estado = 'subiendo', mensaje = %s, actualizada = %s WHERE id = %s "
                   "AND estado IN ('programado', 'vencido', 'fallido') AND (estado <> 'programado' OR video_id IS NULL) RETURNING id", ("Subiendo a Facebook...", ahora(), post_id))
    return bool(filas)


# ---------------------------------------------------------------- flujo del Reel
def _traducir(r):
    """Mensaje claro de un error de Graph. Devuelve (texto, token_invalido)."""
    try:
        e = (r.json() or {}).get("error") or {}
    except ValueError:
        e = {}
    msg = e.get("message") or ("HTTP %s: %s" % (r.status_code, (r.text or "").strip().replace("\n", " ")[:150]))
    return "Facebook: " + msg, e.get("code") == 190


def _graph_post(url, data, timeout, fase, files=None):
    """POST a Graph. `fase` = 'inicio' | 'final'. Devuelve el JSON o lanza FBError.
    Un corte de red en 'final' es ambiguo (pudo publicarse); en 'inicio' no salio nada."""
    try:
        r = _http("POST", url, data=data, timeout=timeout, **({"files": files} if files else {}))
    except requests.RequestException:
        if fase == "final":
            raise FBError("Se cortó al publicar el Reel.", ambiguo=True)
        raise FBError("No pude hablar con Facebook. No salió nada: puedes volver a intentarlo.")
    try:
        j = r.json()
    except ValueError:
        if fase == "final":
            raise FBError("Facebook respondió algo ilegible al publicar (HTTP %s)." % r.status_code, ambiguo=True)
        raise FBError("Facebook respondió algo ilegible (HTTP %s)." % r.status_code)
    if r.status_code >= 400 or (isinstance(j, dict) and j.get("error")):
        texto, invalido = _traducir(r)
        if fase == "final" and r.status_code >= 500:
            raise FBError(texto, ambiguo=True)
        raise FBError(texto, reautorizar=invalido)
    return j


def _bytes_recibidos(video_id, token, default=0):
    """Cuantos bytes ya recibio Facebook (para reanudar una subida cortada). Si no se sabe, `default`."""
    try:
        r = _http("GET", "%s/%s" % (GRAPH, video_id), params={"fields": "status", "access_token": token}, timeout=30)
        fase = ((r.json() or {}).get("status") or {}).get("uploading_phase") or {}
        return int(fase.get("bytes_transfered") or default)
    except Exception:  # noqa: BLE001
        return default


def _subir(upload_url, token, video_id, ruta):
    """Sube el archivo original en streaming y reanuda desde el ultimo byte confirmado si se corta."""
    size = Path(ruta).stat().st_size
    offset, ultimo = 0, "No se pudo subir el video."
    for _ in range(REANUDAR_MAX + 1):
        try:
            with open(ruta, "rb") as fh:
                fh.seek(offset)
                r = _http("POST", upload_url, data=fh, timeout=(30, 1800), headers={
                    "Authorization": "OAuth " + token, "offset": str(offset), "file_size": str(size),
                    "Content-Type": "application/octet-stream"})
            try:
                cuerpo = r.json()
            except ValueError:
                cuerpo = None
            if cuerpo and cuerpo.get("success"):
                return
            ultimo = "Facebook no confirmó la subida del Reel (HTTP %s)." % r.status_code
        except requests.RequestException as exc:
            ultimo = "Error de red subiendo el video: %s" % exc
        offset = _bytes_recibidos(video_id, token, default=offset)
        time.sleep(REANUDAR_ESPERA)
    raise FBError(ultimo)    # no se llego a 'finish': no salio nada


def _reel(pagina_id, token, ruta, descripcion, programar_unix=None):
    """start -> subida -> finish. Devuelve el video_id del Reel publicado.
    programar_unix (solo Muse Publish): el Reel queda PROGRAMADO en Facebook para esa hora (UNIX); Meta pide entre 10 min y 29 dias."""
    ini = _graph_post("%s/%s/video_reels" % (GRAPH, pagina_id), {"upload_phase": "start", "access_token": token}, 60, "inicio")
    vid, url = ini.get("video_id"), ini.get("upload_url")
    if not vid or not url:
        raise FBError("Facebook no devolvió el id ni la dirección de subida del Reel.")
    _subir(url, token, vid, ruta)
    datos = {"upload_phase": "finish", "video_id": vid, "description": descripcion, "video_state": "PUBLISHED", "access_token": token}
    if programar_unix:
        datos.update({"video_state": "SCHEDULED", "scheduled_publish_time": int(programar_unix)})
    fin = _graph_post("%s/%s/video_reels" % (GRAPH, pagina_id), datos, 120, "final")
    if not fin.get("success", True):
        raise FBError("Facebook no confirmó la publicación del Reel.", ambiguo=True)
    return vid


def _nativa(cfg, programada_para):
    """UNIX para programar en el propio Facebook, o None. Meta pide entre 10 minutos y 29 dias."""
    dt = tp._parse_cuando(cfg, programada_para)
    falta = dt - tp._now(cfg)
    if not timedelta(minutes=11) <= falta <= timedelta(days=29):
        return None
    tz = tp._tz(cfg)
    return int((dt.replace(tzinfo=tz) if tz else dt.astimezone()).timestamp())


def _publicar(app, post_id):
    """Baja el video de Drive y lo publica como Reel. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    p = db.uno("SELECT * FROM facebook_posts WHERE id = %s", (post_id,))
    if not p:
        return
    c = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    if not c:
        _set(db, post_id, estado="vencido",
             mensaje="Facebook no estaba conectado a su hora. Conéctalo y vuelve a publicarlo: el plan sigue aquí.")
        return
    token = cifrado.descifrar(cfg, c["token_enc"])
    if not token:
        db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        _set(db, post_id, estado="fallido", mensaje="Hay que volver a conectar la página de Facebook de este grupo.")
        return
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="dk_fb_")
        with app.app_context():
            ruta, _nombre = tp._bajar(app, p["grupo_id"], p["archivo_id"], tmp)
        unix = _nativa(cfg, p["programada_para"])
        vid = _reel(c["pagina_id"], token, ruta, p["descripcion"] or "", programar_unix=unix)
        if not unix:      # lo programado se marca y se mueve cuando sale (lo hace el reloj)
            publicados.marcar(db, p["grupo_id"], p["archivo_id"], "facebook")
            estado, pendientes = publicados.intentar_mover(app, p["grupo_id"], p["archivo_id"])
        if unix:
            _set(db, post_id, estado="programado", video_id=vid, url="https://www.facebook.com/reel/%s" % vid,
                 mensaje="Programado en Facebook para %s (se cambia o cancela en Facebook). " % p["programada_para"].replace("T", " ")[:16])
        else:
            _set(db, post_id, estado="publicado", video_id=vid, url="https://www.facebook.com/reel/%s" % vid, publicada=ahora(),
                 mensaje="Publicado en Facebook como Reel. " + publicados.frase(estado, pendientes))
    except FBError as exc:
        if exc.reautorizar:
            db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        if exc.ambiguo:
            _set(db, post_id, estado="sin_confirmar",
                 mensaje="Se cortó al publicar: revisa Facebook antes de reintentar (podría haberse publicado).")
        else:
            _set(db, post_id, estado="fallido", mensaje=str(exc)[:300])
    except tp.BPError as exc:            # la descarga de Drive reutiliza el error de TikTok
        _set(db, post_id, estado="fallido", mensaje=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, post_id, estado="fallido", mensaje=("Error: %s" % exc)[:300])
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _lanzar(app, post_id):
    threading.Thread(target=_publicar, args=(app, post_id), daemon=True).start()


# ---------------------------------------------------------------- programar / cancelar
def programar(app, grupo_id, archivo_id, archivo, descripcion="", cuando=None, forzar=False):
    """Guarda una publicacion LOCAL. cuando=None -> se publica ya. Devuelve (id, error)."""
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
        marcas = ",".join(["%s"] * len(OCUPAN))
        if not forzar and db.uno("SELECT id FROM facebook_posts WHERE grupo_id = %%s AND archivo_id = %%s AND estado IN (%s)" % marcas,
                                 [grupo_id, archivo_id, *OCUPAN]):
            return None, "«%s» ya salió o ya está programado en esta página de Facebook." % archivo
        pid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO facebook_posts (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, mensaje, creada, actualizada) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               (pid, grupo_id, archivo_id, archivo, limpiar(descripcion), tp._iso(dt), "programado",
                "Programado en la app para %s." % tp._iso(dt).replace("T", " ")[:16], hora, hora))
    if (not cuando or _nativa(cfg, tp._iso(dt))) and _tomar(db, pid):
        _lanzar(app, pid)
    return pid, None


def cancelar(app, post_id, grupo_id):
    """Solo las programadas o vencidas que siguen en la app. Lo ya programado en Facebook se cancela en Facebook. Devuelve True si cancelo."""
    filas = app.config["DB"].run(
        "UPDATE facebook_posts SET estado = 'cancelado', mensaje = %s, actualizada = %s WHERE id = %s AND grupo_id = %s "
        "AND estado IN ('programado', 'vencido') AND video_id IS NULL RETURNING id", ("Cancelado por el usuario.", ahora(), post_id, grupo_id))
    return bool(filas)


# ---------------------------------------------------------------- reloj de las programadas
def tick(app):
    """Una vuelta del reloj: dispara las que ya toca, marca las vencidas y da por interrumpidas las que quedaron a medias."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    limite = tp._iso(ahora_local - timedelta(minutes=tp._tolerancia(cfg)))
    debidas = db.run("SELECT id FROM facebook_posts WHERE estado = 'programado' AND video_id IS NULL AND programada_para <= %s AND programada_para >= %s "
                     "ORDER BY programada_para", (tp._iso(ahora_local), limite))
    for f in db.run("UPDATE facebook_posts SET estado = 'publicado', publicada = %s, mensaje = %s WHERE estado = 'programado' "
                    "AND video_id IS NOT NULL AND programada_para <= %s RETURNING grupo_id, archivo_id",
                    (ahora(), "Publicado en Facebook a la hora programada.", tp._iso(ahora_local))):
        publicados.marcar(db, f["grupo_id"], f["archivo_id"], "facebook")
        publicados.intentar_mover(app, f["grupo_id"], f["archivo_id"])
    db.run("UPDATE facebook_posts SET estado = 'vencido', mensaje = %s, actualizada = %s WHERE estado = 'programado' AND video_id IS NULL AND programada_para < %s",
           ("No salió a su hora (la app estaba apagada). Publícala ahora o cancélala.", ahora(), limite))
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE facebook_posts SET estado = 'sin_confirmar', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' AND actualizada < %s",
           ("Se interrumpió al subir. Revisa Facebook antes de reintentar (podría haberse publicado).", ahora(), corte))
    for r in debidas:
        if _tomar(db, r["id"]):
            _lanzar(app, r["id"])


def iniciar(app):
    """Arranca el reloj en un hilo. Solo lo llama create_app en produccion (las pruebas llaman a tick() a mano)."""
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[facebook publicar] error: %s" % exc)
            time.sleep(30)
    threading.Thread(target=bucle, daemon=True).start()
