"""Publicar y programar en TikTok por grupo (BulkPublish). Portado de tiktok_bulkpublish.py de la app anterior.

Reglas del proyecto (se conservan tal cual):
- La programacion SIEMPRE es local: se guarda en Postgres y el video NO sale de Drive hasta su hora. A la hora se baja de Drive,
  se sube a BulkPublish y se publica como una publicacion normal. Nunca se usa status="scheduled" de BulkPublish.
- Maximo UNA publicacion por cuenta por dia (el dia se cuenta en la hora local APP_TZ).
- Si la app estaba apagada a la hora (mas alla de la tolerancia) NO se publica sola: queda 'vencido'.
- Nunca se reintenta solo: un reintento podria duplicar el video en TikTok.
- El video pasa de DEDIKA APP a YA PUBLICADOS solo cuando salio en TODAS las redes de video de su grupo (ver publicados.py).
- Desconectar TikTok o cambiar su API key NO cancela nada: lo programado sigue en la base. Si a su hora no hay cuenta conectada,
  queda 'vencido' (no se pierde) y se publica con "publicar ahora" cuando haya cuenta.
- Hasta 100 MB se sube en una sola peticion; de ahi hasta VIDEO_MAX_MB (1 GB por defecto) se sube por partes de 10 MB.

Diferencias con la app anterior: la key sale de tiktok_cuentas (cifrada), el video se baja del Drive OAuth del grupo, y como la web
puede correr en varios procesos, tomar una publicacion es una operacion atomica en la base (no un candado en memoria).
La cola son los videos sueltos dentro de DEDIKA APP del grupo (opcion A).
"""
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from flask import Blueprint, current_app, jsonify, request

from . import cifrado, drive, publicados
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("tiktok_publicar", __name__)

BASE = "https://app.bulkpublish.com"
MAX_UPLOAD = 100 * 1024 * 1024          # POST /api/media simple: hasta 100 MB
PARTE = 10 * 1024 * 1024                # subida por partes: BulkPublish fija partes de 10 MB
MIMES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
CAPTION_MAX = 2200
PRIVACIES = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
OCUPAN_DIA = ("programado", "subiendo", "publicando", "publicado", "sin_confirmar")
EXT_VIDEO = (".mp4", ".mov", ".m4v", ".webm")
HUERFANA_MIN = 20       # una publicacion 'subiendo' sin avance por tanto tiempo se da por interrumpida
REINTENTO_SEG = 2       # entre reintentos de una parte que fallo (las pruebas lo ponen en 0)
ESPERA_SEG = 10         # entre consultas a BulkPublish mientras TikTok procesa (las pruebas lo ponen en 0)
CONSULTAS = 18          # ~3 minutos; si sigue en curso lo retoma el bucle
_claim = threading.Lock()   # evita que dos hilos de ESTE proceso llenen el mismo dia a la vez
_comprimir = threading.Lock()   # ffmpeg gasta mucha RAM: solo se reduce un video a la vez (los demas esperan su turno)
_visto = {}                 # post_id -> (primera vez que se vio 'publicando', ultima consulta)


# ---------------------------------------------------------------- tiempo (hora local de las programaciones)
def _tz(cfg):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(cfg.get("APP_TZ") or "America/Ciudad_Juarez")
    except Exception:  # noqa: BLE001  (sin tzdata: se usa el reloj del servidor)
        return None


def _now(cfg):
    """Ahora, como fecha SIN zona, en hora local APP_TZ (o la del servidor si no hay tzdata)."""
    tz = _tz(cfg)
    return datetime.now(tz).replace(tzinfo=None) if tz else datetime.now()


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _parse_cuando(cfg, valor):
    """ISO local (sin zona = hora local) -> datetime sin zona. Con zona se convierte a la hora local."""
    dt = datetime.fromisoformat(str(valor))
    if dt.tzinfo is not None:
        tz = _tz(cfg)
        dt = dt.astimezone(tz).replace(tzinfo=None) if tz else dt.astimezone().replace(tzinfo=None)
    return dt


def _max_bytes(cfg):
    try:
        return max(100, int(cfg.get("VIDEO_MAX_MB") or 1024)) * 1024 * 1024
    except (TypeError, ValueError):
        return 1024 * 1024 * 1024


def _tolerancia(cfg):
    try:
        return max(1, int(cfg.get("TIKTOK_TOLERANCIA_MIN") or 30))
    except (TypeError, ValueError):
        return 30


# ---------------------------------------------------------------- BulkPublish
class BPError(RuntimeError):
    def __init__(self, msg, ambiguo=False):
        super().__init__(msg)
        self.ambiguo = ambiguo  # True si no sabemos si la peticion llego (corte de red): NO dar por fallido


def _http(metodo, url, **kw):
    """Todas las llamadas a BulkPublish pasan por aqui (se sustituye en las pruebas)."""
    return requests.request(metodo, url, **kw)


def _explicar(status, code, msg):
    if status == 401:
        return "La API key no es válida o fue revocada en BulkPublish."
    if code == "CHANNEL_INACTIVE":
        return "La cuenta de TikTok está desconectada en BulkPublish: reconéctala allá."
    if code in ("PLATFORM_DISABLED", "FEATURE_DISABLED"):
        return "TikTok no está disponible en el plan o está en pausa en BulkPublish (%s)." % code
    if code == "APPROVAL_REQUIRED":
        return "Esa key es de un colaborador y no puede publicar directo: usa una key de owner o admin."
    if status == 422:
        return "BulkPublish rechazó la publicación (cuota excedida o datos inválidos): %s" % (msg or code)
    if status == 429:
        return "BulkPublish pide esperar (límite de peticiones)."
    return "BulkPublish respondió %s: %s" % (status, msg or code or "sin detalle")


def _bp(key, metodo, ruta, **kw):
    kw.setdefault("timeout", 60)
    try:
        r = _http(metodo, BASE + ruta, headers={"Authorization": "Bearer " + key}, **kw)
    except requests.RequestException as exc:
        raise BPError("No se pudo hablar con BulkPublish: %s" % exc, ambiguo=True)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code >= 400:
        err = j.get("error") if isinstance(j, dict) else None
        if isinstance(err, dict):
            raise BPError(_explicar(r.status_code, err.get("code") or "", err.get("message") or ""))
        raise BPError(_explicar(r.status_code, "", str((j or {}).get("message") or err or "")))
    return j if isinstance(j, dict) else {"data": j}


def _consultar(key, bp_id):
    j = _bp(key, "GET", "/api/posts/%s" % bp_id)
    post = j.get("post") if isinstance(j.get("post"), dict) else j
    pps = post.get("postPlatforms") or []
    pp = pps[0] if pps else {}
    return (str(pp.get("status") or post.get("status") or "").lower(),
            pp.get("platformUrl") or "", pp.get("errorMessage") or "")


# ---------------------------------------------------------------- Drive del grupo (sin sesion: lo usa el hilo que publica)
def _cuenta_drive(db, grupo_id):
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        raise BPError("Este grupo no tiene Drive conectado.")
    return c


def _bajar(app, grupo_id, archivo_id, carpeta_tmp):
    """Baja el video de Drive a una carpeta temporal. Devuelve (ruta, nombre). Se comprueba tamano antes de bajar."""
    c = _cuenta_drive(app.config["DB"], grupo_id)
    try:
        meta = drive._api(c, "GET", "/files/" + drive._id(archivo_id), params={"fields": "id,name,size,trashed"})
        if meta.get("trashed"):
            raise BPError("El video ya no está en Drive (está en la papelera).")
        tam = int(meta.get("size") or 0)
        if tam < 1024:
            raise BPError("El archivo está vacío o dañado.")
        if tam > _max_bytes(app.config["DK"]):
            raise BPError("El video pesa %d MB y el máximo es %d MB (VIDEO_MAX_MB). El plan sigue aquí: cambia el video o súbelo más ligero y vuelve a intentarlo." % (
                tam // 1048576, _max_bytes(app.config["DK"]) // 1048576))
        nombre = meta.get("name") or "video.mp4"
        ruta = Path(carpeta_tmp) / ("video" + (Path(nombre).suffix.lower() or ".mp4"))
        r = drive._http("GET", drive.API + "/files/" + drive._id(archivo_id), params={"alt": "media"},
                        headers={"Authorization": "Bearer " + drive._token(c)}, stream=True, timeout=(15, 120))
    except drive.DriveError as exc:
        raise BPError(exc.mensaje)
    except requests.RequestException:
        raise BPError("No pude bajar el video de Drive. Inténtalo de nuevo en un momento.")
    if r.status_code >= 400:
        raise BPError("No pude bajar el video de Drive (%s)." % r.status_code)
    try:
        with open(ruta, "wb") as f:
            for trozo in r.iter_content(1 << 20):
                f.write(trozo)
    except requests.RequestException:
        raise BPError("Se cortó la descarga del video desde Drive.")
    if ruta.stat().st_size != tam:
        raise BPError("El video se bajó incompleto de Drive.")
    return ruta, nombre


# ---------------------------------------------------------------- peso del video SOLO para TikTok
# El plan Free de BulkPublish guarda 100 MB en total y revisa el tamano del archivo ya en multipart/create: un video de 105 MB
# se rechaza (403) aunque no haya nada guardado. Por eso, si pesa mas que el tope, se sube a BulkPublish una COPIA recomprimida.
# El original en Drive no se toca: las demas redes (YouTube, etc.) siguen usando el archivo completo.
AUDIO_KBPS = 128
INTENTOS_COMPRIMIR = 3
COMPRIMIR_SEG = 900     # tiempo maximo de cada recompresion


def _tope_tiktok(cfg):
    """MB maximos de la copia que se sube a BulkPublish (TIKTOK_MAX_MB, por defecto 95). 0 = nunca recomprimir."""
    valor = str(cfg.get("TIKTOK_MAX_MB") if cfg.get("TIKTOK_MAX_MB") is not None else "").strip()
    try:
        return max(0, int(valor)) if valor else 95
    except ValueError:
        return 95


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg   # trae su propio ffmpeg: no hace falta instalarlo en el servidor
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def _duracion(ffmpeg, ruta):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(ruta)], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _kbps_video(duracion_seg, objetivo_bytes):
    """Bitrate de video (kbps) para que video + audio quepan en objetivo_bytes (con 5% de margen para el contenedor)."""
    return int(objetivo_bytes * 8 * 0.95 / duracion_seg / 1000 - AUDIO_KBPS)


def _ajustar_peso(app, ruta, nombre, post_id):
    """Si el video pesa mas que el tope de TikTok, devuelve (ruta, nombre) de una copia mas ligera; si no, los mismos."""
    db, cfg = app.config["DB"], app.config["DK"]
    tope = _tope_tiktok(cfg)
    objetivo = tope * 1048576
    antes = ruta.stat().st_size
    if not tope or antes <= objetivo:
        return ruta, nombre
    ff = _ffmpeg()
    if not ff:
        raise BPError("El video pesa %d MB y el tope para TikTok es %d MB, pero el servidor no tiene ffmpeg para reducirlo." % (
            antes // 1048576, tope))
    dur = _duracion(ff, ruta)
    if dur <= 0:
        raise BPError("No pude leer la duración del video para reducir su peso.")
    kbps = _kbps_video(dur, objetivo)
    if kbps < 400:
        raise BPError("El video dura %d min y no cabe en %d MB sin quedar con muy mala calidad. Divídelo o sube de plan en BulkPublish." % (
            round(dur / 60), tope))
    _set(db, post_id, mensaje="Reduciendo el peso del video para TikTok (%d MB)..." % (antes // 1048576))
    salida = ruta.with_name("tiktok.mp4")
    t0 = time.time()
    for _ in range(INTENTOS_COMPRIMIR):
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(ruta), "-map", "0:v:0", "-map", "0:a:0?",
               "-c:v", "libx264", "-preset", "superfast", "-threads", "4", "-vf", "scale='min(720,iw)':-2", "-b:v", "%dk" % kbps, "-maxrate", "%dk" % int(kbps * 1.2),
               "-bufsize", "%dk" % (kbps * 2), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "%dk" % AUDIO_KBPS,
               "-movflags", "+faststart", str(salida)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=COMPRIMIR_SEG)
        except subprocess.TimeoutExpired:
            raise BPError("Reducir el peso del video tardó demasiado. Puedes volver a intentarlo.")
        if r.returncode != 0 or not salida.exists():
            detalle = " ".join((r.stderr or "").strip().splitlines()[-3:])[:300]
            if r.returncode in (-9, 137):
                detalle = "el servidor se quedó sin memoria (código %s). %s" % (r.returncode, detalle)
            print("[tiktok] post %s: ffmpeg fallo (codigo %s): %s" % (post_id, r.returncode, (r.stderr or "")[-1500:]), flush=True)
            raise BPError("No pude reducir el peso del video (ffmpeg falló, código %s): %s" % (r.returncode, detalle or "sin detalle"))
        despues = salida.stat().st_size
        if despues <= objetivo:
            print("[tiktok] post %s: video reducido %d MB -> %d MB en %d s para BulkPublish" % (post_id, antes // 1048576, despues // 1048576, time.time() - t0), flush=True)
            return salida, Path(nombre).with_suffix(".mp4").name
        kbps = int(kbps * 0.85)   # quedo un poco grande: otra vuelta con menos bitrate
    raise BPError("No logré dejar el video bajo %d MB para TikTok." % tope)


# ---------------------------------------------------------------- estado de cada publicacion
def _canal_numerico(valor):
    """BulkPublish exige channelId NUMERICO (un entero). En la base va como texto, asi que se convierte aqui.
    Si no es un entero positivo se corta antes de bajar/subir nada, con un mensaje claro."""
    texto = str(valor if valor is not None else "").strip()
    if not texto.isdigit() or int(texto) <= 0:
        raise BPError("El ID del canal de TikTok guardado (%r) no es numerico. Vuelve a pegar la API key en la "
                      "configuracion de TikTok del grupo para que se guarde bien." % texto[:40])
    return int(texto)


def _set(db, post_id, **kw):
    if "estado" in kw:  # queda en los logs de Railway: que paso y por que, sin preguntarle a Gema
        try:
            print("[tiktok] post %s -> %s | %s" % (post_id, kw["estado"], str(kw.get("mensaje") or "")[:200]), flush=True)
        except Exception:  # noqa: BLE001  (un log nunca debe impedir guardar el estado)
            pass
    kw["actualizada"] = ahora()
    db.run("UPDATE tiktok_posts SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [post_id])


def _tomar(db, post_id):
    """Marca la publicacion como 'subiendo'. Atomico en la base: aunque dos procesos lo intenten, solo uno lo consigue."""
    filas = db.run("UPDATE tiktok_posts SET estado = 'subiendo', mensaje = %s, actualizada = %s WHERE id = %s "
                   "AND estado IN ('programado', 'vencido', 'fallido') AND (bp_post_id IS NULL OR bp_post_id = '') RETURNING id",
                   ("Subiendo a BulkPublish...", ahora(), post_id))
    return bool(filas)


def _usadas_dia(db, grupo_id, dia, excluir=None):
    marcas = ",".join(["%s"] * len(OCUPAN_DIA))
    filas = db.run("SELECT id FROM tiktok_posts WHERE grupo_id = %%s AND dia = %%s AND estado IN (%s)" % marcas,
                   [grupo_id, dia, *OCUPAN_DIA])
    return [f["id"] for f in filas if f["id"] != excluir]


def estado_dia(app, grupo_id, dia=None):
    """Para Gema y la pantalla: {'libre': bool, 'dia': 'YYYY-MM-DD', 'usadas': n}."""
    dia = dia or _now(app.config["DK"]).strftime("%Y-%m-%d")
    n = len(_usadas_dia(app.config["DB"], grupo_id, dia))
    return {"libre": n == 0, "dia": dia, "usadas": n}


def _aplicar_resultado(app, p, estado_bp, url, error):
    """True si ya es definitivo. published / failed / unconfirmed son finales; lo demas sigue en curso."""
    db, cfg = app.config["DB"], app.config["DK"]
    if estado_bp == "published":
        publicados.marcar(db, p["grupo_id"], p["archivo_id"], "tiktok")
        estado, pendientes = publicados.intentar_mover(app, p["grupo_id"], p["archivo_id"])
        _set(db, p["id"], estado="publicado", url=url, publicada=ahora(),
             mensaje="Publicado en TikTok. " + publicados.frase(estado, pendientes))
        return True
    if estado_bp in ("failed", "error"):
        _set(db, p["id"], estado="fallido", mensaje=(error or "TikTok no aceptó el video.")[:300])
        return True
    if estado_bp == "unconfirmed":
        _set(db, p["id"], estado="sin_confirmar",
             mensaje="BulkPublish no pudo confirmar si salió. Revisa TikTok antes de reintentar (podría duplicarse).")
        return True
    return False


def _publicar(app, post_id):
    """Baja el video de Drive, lo sube a BulkPublish, crea el post y lo publica. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    p = db.uno("SELECT * FROM tiktok_posts WHERE id = %s", (post_id,))
    c = db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (p["grupo_id"],)) if p else None
    if not p:
        return
    if not c:
        _set(db, post_id, estado="vencido",
             mensaje="TikTok no estaba conectado a su hora. Conéctalo y pulsa «publicar ahora»: el plan sigue aquí.")
        return
    bp_id, tmp, etapa = p["bp_post_id"], None, "media"   # etapa: solo un corte al publicar/consultar deja dudas de si salio
    try:
        key = cifrado.descifrar(cfg, c["key_enc"])
        if not key:
            raise BPError("No pude leer la API key guardada. Pégala de nuevo en la configuración de TikTok.")
        if not bp_id:
            try:   # solo informativo: deja en los logs el uso y el limite REALES del plan de BulkPublish
                print("[tiktok] post %s: cuota BulkPublish: %s" % (post_id, _bp(key, "GET", "/api/quotas/usage")), flush=True)
            except Exception as exc:  # noqa: BLE001
                print("[tiktok] post %s: no pude leer la cuota: %s" % (post_id, exc), flush=True)
            canal_id = _canal_numerico(c["canal_id"])   # antes de bajar nada: si esta mal, falla rapido y claro
            tmp = tempfile.mkdtemp(prefix="dk_tt_")
            with app.app_context():
                ruta, nombre = _bajar(app, p["grupo_id"], p["archivo_id"], tmp)
            if _tope_tiktok(cfg) and os.path.getsize(ruta) > _tope_tiktok(cfg) * 1048576:
                _set(db, post_id, mensaje="Esperando turno para reducir el peso del video (se hace de uno en uno)...")
            with _comprimir:   # un solo ffmpeg a la vez: varios juntos agotan la memoria del servidor
                ruta, nombre = _ajustar_peso(app, ruta, nombre, post_id)   # solo la copia para TikTok; el original en Drive no cambia
            media_id = _subir_media(key, ruta, nombre)
            etapa = "post"
            cuerpo = {"content": (p["caption"] or "")[:CAPTION_MAX],
                      "channels": [{"channelId": canal_id, "platform": "tiktok"}],
                      "mediaFiles": [media_id], "status": "draft",
                      "deleteMediaAfterPublish": True,   # BulkPublish borra el video al publicar: no llenar el limite del plan Free
                      "postTypeOverrides": {"tiktok": "video"},
                      "platformSpecific": {"tiktok": {"privacyLevel": p["privacy"] or PRIVACIES[0]}}}
            post = _bp(key, "POST", "/api/posts", json=cuerpo)
            bp_id = post.get("id") or (post.get("post") or {}).get("id")
            if not bp_id:
                raise BPError("BulkPublish no devolvió el id del post.")
            _set(db, post_id, bp_post_id=str(bp_id), estado="publicando", mensaje="Publicando en TikTok...")
            etapa = "publicar"
            _bp(key, "POST", "/api/posts/%s/publish" % bp_id)
        etapa = "publicar"
        for _ in range(CONSULTAS):
            time.sleep(ESPERA_SEG)
            est, url, err = _consultar(key, bp_id)
            if _aplicar_resultado(app, p, est, url, err):
                return
    except BPError as exc:
        if exc.ambiguo and bp_id and etapa == "publicar":
            _set(db, post_id, estado="publicando", mensaje="Sin respuesta de BulkPublish; se vuelve a consultar.")
        elif exc.ambiguo:
            _set(db, post_id, estado="fallido",
                 mensaje="Se cortó la conexión antes de publicar: no salió nada a TikTok. Puedes volver a intentarlo.")
        else:
            _set(db, post_id, estado="fallido", mensaje=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, post_id, estado="fallido", mensaje=("Error: %s" % exc)[:300])
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _subir_parte(url, trozo):
    """PUT de una parte de 10 MB a su URL firmada (sin credenciales de BulkPublish). Reintenta esa parte sola. Devuelve su ETag."""
    for intento in range(3):
        try:
            r = _http("PUT", url, data=trozo, timeout=300)
            etag = r.headers.get("ETag") or r.headers.get("etag")
            if r.status_code < 300 and etag:
                return etag
        except requests.RequestException:
            pass
        time.sleep(REINTENTO_SEG)
    raise BPError("No pude subir una parte del video a BulkPublish. Puedes volver a intentarlo.")


def _subir_media(key, ruta, nombre):
    """Sube el video a BulkPublish y devuelve su id. Hasta 100 MB en una peticion; mas, por partes de 10 MB."""
    tam = ruta.stat().st_size
    mime = MIMES.get(Path(nombre).suffix.lower()) or mimetypes.guess_type(nombre)[0] or "video/mp4"
    if tam <= MAX_UPLOAD:
        with open(ruta, "rb") as f:
            media = _bp(key, "POST", "/api/media", files={"file": (nombre, f, mime)}, timeout=900)
    else:
        ini = _bp(key, "POST", "/api/media/multipart/create", json={"contentType": mime, "sizeBytes": tam})
        r2, subida, urls = ini.get("r2Key"), ini.get("uploadId"), ini.get("partUrls") or []
        parte = int(ini.get("partSize") or PARTE)
        if not (r2 and subida and urls):
            raise BPError("BulkPublish no abrió la subida por partes.")
        try:
            partes = []
            with open(ruta, "rb") as f:
                for i, url in enumerate(urls):
                    partes.append({"partNumber": i + 1, "etag": _subir_parte(url, f.read(parte))})
            media = _bp(key, "POST", "/api/media/multipart/complete", timeout=300,
                        json={"r2Key": r2, "uploadId": subida, "parts": partes, "fileName": nombre, "mimeType": mime, "sizeBytes": tam})
        except BPError:
            try:    # libera lo ya subido en BulkPublish; si no se puede, ellos lo limpian solos
                _bp(key, "POST", "/api/media/multipart/abort", json={"r2Key": r2, "uploadId": subida}, timeout=30)
            except BPError:
                pass
            raise
    media_id = (media.get("file") or {}).get("id") or media.get("id")
    if not media_id:
        raise BPError("BulkPublish no devolvió el id del video subido.")
    return media_id


def _lanzar(app, post_id):
    threading.Thread(target=_publicar, args=(app, post_id), daemon=True).start()


# ---------------------------------------------------------------- programar / cancelar
def programar(app, grupo_id, archivo_id, archivo, caption="", privacy=None, cuando=None, forzar=False):
    """Guarda una publicacion LOCAL. cuando=None -> se publica ya. Devuelve (id, error).
    forzar=True (la persona pidio reintentar): se salta el limite de una por dia y el aviso de video repetido."""
    db, cfg = app.config["DB"], app.config["DK"]
    privacy = privacy if privacy in PRIVACIES else PRIVACIES[0]
    ahora_local = _now(cfg)
    if cuando:
        try:
            dt = _parse_cuando(cfg, cuando)
        except (TypeError, ValueError):
            return None, "La fecha de programación no es válida."
        if dt < ahora_local + timedelta(minutes=2):
            return None, "La hora ya pasó o está a menos de 2 minutos."
    else:
        dt = ahora_local
    dia = dt.strftime("%Y-%m-%d")
    with _claim:
        if not db.uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)):
            return None, "Este grupo no tiene TikTok conectado."
        if not forzar and _usadas_dia(db, grupo_id, dia):
            return None, "La cuenta ya tiene una publicación el %s (solo se permite una por día)." % dia
        marcas = ",".join(["%s"] * len(OCUPAN_DIA))
        if not forzar and db.uno("SELECT id FROM tiktok_posts WHERE grupo_id = %%s AND archivo_id = %%s AND estado IN (%s)" % marcas,
                                 [grupo_id, archivo_id, *OCUPAN_DIA]):
            return None, "«%s» ya salió o ya está programado en esta cuenta de TikTok." % archivo
        pid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO tiktok_posts (id, grupo_id, archivo_id, archivo, caption, privacy, programada_para, dia, estado, mensaje, "
               "creada, actualizada) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               (pid, grupo_id, archivo_id, archivo, (caption or "")[:CAPTION_MAX], privacy, _iso(dt), dia, "programado",
                "Programado en la app para %s." % _iso(dt).replace("T", " ")[:16], hora, hora))
    if not cuando and _tomar(db, pid):
        _lanzar(app, pid)
    return pid, None


def cancelar(app, post_id, grupo_id):
    """Solo las programadas o vencidas. Devuelve True si cancelo."""
    filas = app.config["DB"].run(
        "UPDATE tiktok_posts SET estado = 'cancelado', mensaje = %s, actualizada = %s WHERE id = %s AND grupo_id = %s "
        "AND estado IN ('programado', 'vencido') RETURNING id", ("Cancelado por el usuario.", ahora(), post_id, grupo_id))
    return bool(filas)


# ---------------------------------------------------------------- reloj de las programadas
def _revisar(app, p):
    """Vuelve a preguntar a BulkPublish por una publicacion que quedo 'publicando'."""
    db, cfg = app.config["DB"], app.config["DK"]
    t = time.time()
    primera, ultima = _visto.get(p["id"], (t, 0))
    _visto[p["id"]] = (primera, ultima)
    if t - ultima < 120:
        return
    _visto[p["id"]] = (primera, t)
    c = db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    try:
        if c:
            key = cifrado.descifrar(cfg, c["key_enc"])
            est, url, err = _consultar(key, p["bp_post_id"])
            if _aplicar_resultado(app, p, est, url, err):
                _visto.pop(p["id"], None)
                return
    except Exception:  # noqa: BLE001
        pass
    if t - primera > 7200:
        _set(db, p["id"], estado="sin_confirmar", mensaje="Sin confirmación de TikTok tras 2 horas. Revísalo en TikTok.")
        _visto.pop(p["id"], None)


def tick(app):
    """Una vuelta del reloj: dispara las que ya toca, marca las vencidas y retoma las que quedaron a medias."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = _now(cfg)
    limite = _iso(ahora_local - timedelta(minutes=_tolerancia(cfg)))
    debidas = db.run("SELECT id FROM tiktok_posts WHERE estado = 'programado' AND programada_para <= %s AND programada_para >= %s "
                     "ORDER BY programada_para", (_iso(ahora_local), limite))
    db.run("UPDATE tiktok_posts SET estado = 'vencido', mensaje = %s, actualizada = %s WHERE estado = 'programado' AND programada_para < %s",
           ("No salió a su hora (la app estaba apagada). Publícala ahora o cancélala.", ahora(), limite))
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE tiktok_posts SET estado = 'fallido', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' "
           "AND (bp_post_id IS NULL OR bp_post_id = '') AND actualizada < %s", ("Se interrumpió al subir.", ahora(), corte))
    db.run("UPDATE tiktok_posts SET estado = 'publicando', actualizada = %s WHERE estado = 'subiendo' "
           "AND bp_post_id IS NOT NULL AND bp_post_id <> '' AND actualizada < %s", (ahora(), corte))
    en_curso = db.run("SELECT * FROM tiktok_posts WHERE estado = 'publicando' AND bp_post_id IS NOT NULL AND bp_post_id <> ''")
    for r in debidas:
        if _tomar(db, r["id"]):
            _lanzar(app, r["id"])
    for p in en_curso:
        _revisar(app, p)


def iniciar(app):
    """Arranca el reloj en un hilo. Solo lo llama create_app en produccion (las pruebas llaman a tick() a mano)."""
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[tiktok publicar] error: %s" % exc)
            time.sleep(30)
    threading.Thread(target=bucle, daemon=True).start()


# ---------------------------------------------------------------- API
def _error(mensaje, estado, **extra):
    return jsonify({"error": mensaje, **extra}), estado


@bp.errorhandler(drive.DriveError)
def _error_drive(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


def _grupo_mio(grupo_id):
    return current_app.config["DB"].uno("SELECT * FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, current_user()["id"]))


def _es_video(f):
    return str(f.get("mimeType") or "").startswith("video/") or str(f.get("name") or "").lower().endswith(EXT_VIDEO)


COLUMNAS = ("id", "archivo_id", "archivo", "caption", "privacy", "programada_para", "dia", "estado", "mensaje", "url", "publicada")


def _publica(p):
    return {k: p[k] for k in COLUMNAS}


def _contexto(grupo_id):
    """Comprobaciones comunes: el grupo es mio y tiene TikTok. Devuelve (None, respuesta_de_error) o (app, None)."""
    app = current_app._get_current_object()
    if not _grupo_mio(grupo_id):
        return None, _error("Ese grupo no existe.", 404)
    if not app.config["DB"].uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (grupo_id,)):
        return None, _error("Este grupo todavía no tiene TikTok conectado.", 409)
    return app, None


@bp.get("/api/tiktok/cuentas/<grupo_id>/cola")
def cola(grupo_id):
    """Videos sueltos en DEDIKA APP (la cola), las publicaciones del grupo y si hoy ya tiene su publicacion del dia."""
    app, err = _contexto(grupo_id)
    if err:
        return err
    db, cfg = app.config["DB"], app.config["DK"]
    posts = db.run("SELECT * FROM tiktok_posts WHERE grupo_id = %s ORDER BY programada_para DESC, id DESC LIMIT 100", (grupo_id,))
    activas = {p["archivo_id"]: p for p in posts if p["estado"] in ("programado", "vencido")}
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    requeridas = publicados.requeridas(db, grupo_id)
    ya = {}
    for f in db.run("SELECT archivo_id, red FROM video_publicado WHERE grupo_id = %s", (grupo_id,)):
        ya.setdefault(f["archivo_id"], []).append(f["red"])
    videos = []
    if c:
        for f in drive._hijos(c, c["root_id"]):
            if f.get("mimeType") != drive.CARPETA and _es_video(f):
                e = drive._entrada(f)
                e["programada_para"] = activas[f["id"]]["programada_para"] if f["id"] in activas else None
                e["redes_publicadas"] = [r for r in requeridas if r in ya.get(f["id"], [])]
                e["redes_faltan"] = [r for r in requeridas if r not in ya.get(f["id"], [])]
                videos.append(e)
    return jsonify({"drive": bool(c), "videos": videos, "publicaciones": [_publica(p) for p in posts],
                    "hoy": estado_dia(app, grupo_id), "tolerancia_min": _tolerancia(cfg), "privacidades": list(PRIVACIES)})


@bp.post("/api/tiktok/cuentas/<grupo_id>/publicaciones")
def crear(grupo_id):
    """Publica ya (sin 'cuando') o programa (con 'cuando'). El video solo sale de Drive a la hora de publicar."""
    app, err = _contexto(grupo_id)
    if err:
        return err
    d = request.get_json(silent=True) or {}
    c = app.config["DB"].uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return _error("Este grupo todavía no tiene Drive conectado.", 409)
    ruta = drive._cadena(c, d.get("archivo_id"))     # tambien comprueba que el archivo este dentro de DEDIKA APP de este grupo
    if c["publicados_id"] in [x["id"] for x in ruta]:
        return _error("Ese video ya está en YA PUBLICADOS.", 409)
    archivo = ruta[-1]
    if not archivo["nombre"].lower().endswith(EXT_VIDEO):
        return _error("Eso no parece un video (MP4, MOV, M4V o WEBM).", 400)
    pid, error = programar(app, grupo_id, archivo["id"], archivo["nombre"], str(d.get("caption") or "").strip(),
                           d.get("privacy"), d.get("cuando") or None, forzar=bool(d.get("forzar")))
    if error:
        ocupado = "una por día" in error or "ya salió" in error
        return _error(error, 409 if ocupado else 400, puede_forzar=ocupado)
    p = app.config["DB"].uno("SELECT * FROM tiktok_posts WHERE id = %s", (pid,))
    aviso = None
    tam = int(drive._api(c, "GET", "/files/" + archivo["id"], params={"fields": "size"}).get("size") or 0)
    if tam > _max_bytes(app.config["DK"]):   # se programa igual: el plan no se pierde, pero avisamos que a su hora no pasara
        aviso = "Ese video pesa %d MB y el máximo es %d MB: a su hora no podrá subirse. El plan queda guardado." % (
            tam // 1048576, _max_bytes(app.config["DK"]) // 1048576)
    return jsonify({"publicacion": _publica(p), "aviso": aviso}), 201


@bp.post("/api/tiktok/cuentas/<grupo_id>/publicaciones/<post_id>/cancelar")
def cancelar_una(grupo_id, post_id):
    app, err = _contexto(grupo_id)
    if err:
        return err
    if not cancelar(app, post_id, grupo_id):
        return _error("Solo se cancelan las programadas o vencidas.", 404)
    return jsonify({"ok": True})


@bp.post("/api/tiktok/cuentas/<grupo_id>/publicaciones/<post_id>/publicar")
def publicar_ahora(grupo_id, post_id):
    """Publica YA una programada, vencida o fallida (sin reintentos automaticos: aqui la persona decide).
    Si hoy la cuenta ya tiene su publicacion del dia, avisa (409, puede_forzar); con {"forzar": true} se publica igual.
    En ningun caso se cancela, mueve ni toca ninguna otra publicacion programada."""
    app, err = _contexto(grupo_id)
    if err:
        return err
    db, cfg = app.config["DB"], app.config["DK"]
    hoy = _now(cfg).strftime("%Y-%m-%d")
    with _claim:
        r = db.uno("SELECT estado, bp_post_id FROM tiktok_posts WHERE id = %s AND grupo_id = %s", (post_id, grupo_id))
        if not r or r["estado"] not in ("programado", "vencido", "fallido") or r["bp_post_id"]:
            return _error("Esa publicación ya no se puede publicar desde aquí.", 404)
        forzar = bool((request.get_json(silent=True) or {}).get("forzar"))
        if not forzar and _usadas_dia(db, grupo_id, hoy, excluir=post_id):
            return _error("La cuenta ya tiene otra publicación hoy (solo una por día).", 409, puede_forzar=True)
        db.run("UPDATE tiktok_posts SET dia = %s, programada_para = %s, actualizada = %s WHERE id = %s",
               (hoy, _iso(_now(cfg)), ahora(), post_id))
    if _tomar(db, post_id):
        _lanzar(app, post_id)
    return jsonify({"publicacion": _publica(db.uno("SELECT * FROM tiktok_posts WHERE id = %s", (post_id,)))})
