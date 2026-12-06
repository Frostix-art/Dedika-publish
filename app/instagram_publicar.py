"""Publicar Reels en Instagram por grupo (solo AL MOMENTO) para la API de agentes.

Reglas del proyecto (las mismas de Facebook, YouTube y TikTok):
- Instagram cuelga de la pagina de Facebook del grupo: usa el token de la pagina (facebook_cuentas.token_enc) y el ig_id de
  instagram_cuentas. No hay token propio.
- El video se baja de Drive (DEDIKA APP del grupo) y se sube con la subida resumible de Instagram (contenedor REELS, rupload,
  espera a FINISHED y media_publish). Nunca se usa una URL publica del video.
- Nunca se reintenta solo: un reintento podria duplicar el Reel. Si no sabemos si Instagram lo publico, queda 'sin_confirmar'.
- Programar en Instagram todavia no existe: solo sale ya.
- Instagram NO cuenta para mover el video a YA PUBLICADOS (publicados.py solo mira Facebook, YouTube y TikTok).
"""
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import cifrado, tiktok_publicar as tp
from .db import ahora, nuevo_id

GRAPH = "https://graph.facebook.com/v26.0"
DESC_MAX = 2200
OCUPAN = ("subiendo", "publicado", "sin_confirmar")
HUERFANA_MIN = 20        # una publicacion 'subiendo' sin avance por tanto tiempo se da por interrumpida
REANUDAR_MAX = 5
REANUDAR_ESPERA = 5      # segundos entre reanudaciones de la subida (las pruebas lo ponen en 0)
ESPERA_MAX = 600         # segundos esperando a que Instagram procese el video
ESPERA_PASO = 5          # segundos entre consultas del procesamiento (las pruebas lo ponen en 0)
_claim = threading.Lock()


class IGError(RuntimeError):
    def __init__(self, msg, ambiguo=False, reautorizar=False):
        super().__init__(msg)
        self.ambiguo = ambiguo          # True si el Reel pudo haber salido: NO dar por fallido ni reintentar solo
        self.reautorizar = reautorizar  # el token de la pagina ya no sirve


def _http(metodo, url, **kw):
    """Todas las llamadas a Instagram pasan por aqui (se sustituye en las pruebas)."""
    return requests.request(metodo, url, **kw)


def limpiar(s, limite=DESC_MAX):
    return (s or "").strip()[:limite]


def _set(db, post_id, **kw):
    kw["actualizada"] = ahora()
    db.run("UPDATE instagram_posts SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [post_id])


def _traducir(r):
    """Mensaje claro de un error de Graph. Devuelve (texto, token_invalido)."""
    try:
        e = (r.json() or {}).get("error") or {}
    except ValueError:
        e = {}
    msg = e.get("error_user_msg") or e.get("message") or ("HTTP %s: %s" % (r.status_code, (r.text or "").strip().replace("\n", " ")[:150]))
    return "Instagram: " + msg, e.get("code") == 190


def _graph(metodo, url, fase, **kw):
    """Llamada a Graph. `fase` = 'inicio' | 'final'. Devuelve el JSON o lanza IGError.
    Un corte de red en 'final' es ambiguo (pudo publicarse); en 'inicio' no salio nada."""
    try:
        r = _http(metodo, url, timeout=kw.pop("timeout", 60), **kw)
    except requests.RequestException:
        if fase == "final":
            raise IGError("Se cortó al publicar el Reel.", ambiguo=True)
        raise IGError("No pude hablar con Instagram. No salió nada: puedes volver a intentarlo.")
    try:
        j = r.json()
    except ValueError:
        if fase == "final":
            raise IGError("Instagram respondió algo ilegible al publicar (HTTP %s)." % r.status_code, ambiguo=True)
        raise IGError("Instagram respondió algo ilegible (HTTP %s)." % r.status_code)
    if r.status_code >= 400 or (isinstance(j, dict) and j.get("error")):
        texto, invalido = _traducir(r)
        if fase == "final" and r.status_code >= 500:
            raise IGError(texto, ambiguo=True)
        raise IGError(texto, reautorizar=invalido)
    return j


def _subir(uri, token, ruta):
    """Sube el archivo en streaming a la direccion de subida de Instagram; si se corta, reintenta desde el principio (Instagram
    no informa los bytes recibidos). No salio nada hasta media_publish, asi que repetir la subida no duplica nada."""
    size = Path(ruta).stat().st_size
    ultimo = "No se pudo subir el video."
    for _ in range(REANUDAR_MAX + 1):
        try:
            with open(ruta, "rb") as fh:
                r = _http("POST", uri, data=fh, timeout=(30, 1800), headers={
                    "Authorization": "OAuth " + token, "offset": "0", "file_size": str(size), "Content-Type": "application/octet-stream"})
            try:
                cuerpo = r.json()
            except ValueError:
                cuerpo = None
            if cuerpo and cuerpo.get("success"):
                return
            ultimo = "Instagram no confirmó la subida del Reel (HTTP %s)." % r.status_code
        except requests.RequestException as exc:
            ultimo = "Error de red subiendo el video: %s" % exc
        time.sleep(REANUDAR_ESPERA)
    raise IGError(ultimo)


def _esperar(contenedor, token):
    """Espera a que Instagram termine de procesar el video (status_code FINISHED)."""
    limite = time.time() + ESPERA_MAX
    while True:
        j = _graph("GET", "%s/%s" % (GRAPH, contenedor), "inicio", params={"fields": "status_code,status", "access_token": token}, timeout=30)
        codigo = j.get("status_code")
        if codigo == "FINISHED":
            return
        if codigo in ("ERROR", "EXPIRED"):
            raise IGError("Instagram no pudo procesar el video (%s). %s" % (codigo, j.get("status") or ""))
        if time.time() > limite:
            raise IGError("Instagram tardó demasiado en procesar el video. No salió nada: puedes volver a intentarlo.")
        time.sleep(ESPERA_PASO)


def _reel(ig_id, token, ruta, descripcion):
    """contenedor -> subida -> espera -> media_publish. Devuelve (media_id, enlace)."""
    ini = _graph("POST", "%s/%s/media" % (GRAPH, ig_id), "inicio", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": descripcion, "share_to_feed": "true", "access_token": token})
    contenedor, uri = ini.get("id"), ini.get("uri")
    if not contenedor or not uri:
        raise IGError("Instagram no devolvió el id ni la dirección de subida del Reel.")
    _subir(uri, token, ruta)
    _esperar(contenedor, token)
    fin = _graph("POST", "%s/%s/media_publish" % (GRAPH, ig_id), "final", data={"creation_id": contenedor, "access_token": token}, timeout=120)
    media = fin.get("id")
    if not media:
        raise IGError("Instagram no confirmó la publicación del Reel.", ambiguo=True)
    enlace = None
    try:        # el enlace es un extra: si falla, el Reel ya salio
        enlace = (_http("GET", "%s/%s" % (GRAPH, media), params={"fields": "permalink", "access_token": token}, timeout=30).json() or {}).get("permalink")
    except Exception:  # noqa: BLE001
        enlace = None
    return str(media), enlace


def _publicar(app, post_id):
    """Baja el video de Drive y lo publica como Reel. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    p = db.uno("SELECT * FROM instagram_posts WHERE id = %s", (post_id,))
    if not p:
        return
    ig = db.uno("SELECT * FROM instagram_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    fb = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    if not ig or not fb:
        _set(db, post_id, estado="fallido", mensaje="Instagram no estaba conectado en este grupo. Conéctalo y vuelve a publicar.")
        return
    token = cifrado.descifrar(cfg, fb["token_enc"])
    if not token:
        db.run("UPDATE instagram_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        _set(db, post_id, estado="fallido", mensaje="Hay que volver a conectar la página de Facebook de este grupo.")
        return
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="dk_ig_")
        with app.app_context():
            ruta, _nombre = tp._bajar(app, p["grupo_id"], p["archivo_id"], tmp)
        media, enlace = _reel(ig["ig_id"], token, ruta, p["descripcion"] or "")
        _set(db, post_id, estado="publicado", video_id=media, url=enlace, mensaje="Publicado en Instagram como Reel.")
    except IGError as exc:
        if exc.reautorizar:
            db.run("UPDATE instagram_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        if exc.ambiguo:
            _set(db, post_id, estado="sin_confirmar",
                 mensaje="Se cortó al publicar: revisa Instagram antes de reintentar (podría haberse publicado).")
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


def programar(app, grupo_id, archivo_id, archivo, descripcion="", lanzar=True):
    """Guarda la publicacion y la envia YA (Instagram no se programa todavia). Devuelve (id, error)."""
    db, cfg = app.config["DB"], app.config["DK"]
    with _claim:
        if not db.uno("SELECT 1 AS hay FROM instagram_cuentas WHERE grupo_id = %s", (grupo_id,)):
            return None, "Este grupo no tiene Instagram conectado."
        marcas = ",".join(["%s"] * len(OCUPAN))
        if db.uno("SELECT id FROM instagram_posts WHERE grupo_id = %%s AND archivo_id = %%s AND estado IN (%s)" % marcas, [grupo_id, archivo_id, *OCUPAN]):
            return None, "«%s» ya salió o se está enviando a este Instagram." % archivo
        pid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO instagram_posts (id, grupo_id, ig_id, archivo_id, archivo, descripcion, programada_para, estado, mensaje, creada, actualizada) "
               "VALUES (%s, %s, (SELECT ig_id FROM instagram_cuentas WHERE grupo_id = %s), %s, %s, %s, %s, %s, %s, %s, %s)",
               (pid, grupo_id, grupo_id, archivo_id, archivo, limpiar(descripcion), tp._iso(tp._now(cfg)), "subiendo", "Subiendo a Instagram...", hora, hora))
    if lanzar:
        _lanzar(app, pid)
    return pid, None


def tick(app):
    """Da por interrumpidas las publicaciones que quedaron 'subiendo' demasiado tiempo (nunca se reintentan solas)."""
    db = app.config["DB"]
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE instagram_posts SET estado = 'sin_confirmar', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' AND actualizada < %s",
           ("Se interrumpió al subir. Revisa Instagram antes de reintentar (podría haberse publicado).", ahora(), corte))


def iniciar(app):
    """Arranca el reloj en un hilo. Solo lo llama create_app en produccion (las pruebas llaman a tick() a mano)."""
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[instagram publicar] error: %s" % exc)
            time.sleep(60)
    threading.Thread(target=bucle, daemon=True).start()
