"""Publicar y programar en YouTube por grupo. Portado de youtube_publisher.py de la app anterior.

Reglas del proyecto (las mismas de TikTok, salvo el limite por dia):
- La programacion SIEMPRE es local: se guarda en Postgres y el video NO sale de Drive hasta su hora. A la hora se baja de Drive y se
  sube a YouTube como un video normal. Nunca se usa publishAt de YouTube.
- YouTube no tiene "una por dia" por cuenta: solo la cuota diaria del PROYECTO (YOUTUBE_CUOTA_DIA, 100 por defecto; el dia se
  cuenta en hora del Pacifico, que es cuando YouTube la reinicia).
- Si la app estaba apagada a la hora (mas alla de la tolerancia) NO se publica sola: queda 'vencido'.
- Nunca se reintenta solo: un reintento podria duplicar el video. Si no sabemos si YouTube lo recibio, queda 'sin_confirmar'.
- El video pasa de DEDIKA APP a YA PUBLICADOS solo cuando salio en TODAS las redes de video de su grupo (ver publicados.py).
- Desconectar YouTube NO cancela nada: lo programado sigue en la base y, si a su hora no hay canal, queda 'vencido'.

La subida es reanudable por partes de 8 MB (como la app anterior), con el permiso guardado cifrado en youtube_cuentas.
No hay pantalla: la maneja Gema desde planes.py.
"""
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import drive, publicados, tiktok_publicar as tp, youtube
from .db import ahora, nuevo_id

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
MINIATURA_MAX = 2 * 1024 * 1024           # tope de YouTube para miniaturas
MINIATURA_TIPOS = ("image/jpeg", "image/png")
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
PROCESO_ESPERA_SEG = 15                   # cada cuanto se pregunta si YouTube ya proceso el video
PROCESO_VECES = 80                        # 80 x 15 s = 20 minutos como mucho
CHUNK = 8 * 1024 * 1024                  # multiplo de 256 KB, como pide la subida reanudable
MIMES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
PRIVACIDADES = ("public", "unlisted", "private")
TITULO_MAX, DESC_MAX = 100, 4900
OCUPAN = ("programado", "subiendo", "publicado", "sin_confirmar")
HUERFANA_MIN = 20       # una publicacion 'subiendo' sin avance por tanto tiempo se da por interrumpida
REINTENTO_SEG = 1       # base de la espera entre reintentos de un trozo (las pruebas lo ponen en 0)
CUOTA_DIA = 100
_claim = threading.Lock()


class YTError(RuntimeError):
    def __init__(self, msg, ambiguo=False):
        super().__init__(msg)
        self.ambiguo = ambiguo   # True si el video pudo haber llegado a YouTube: NO dar por fallido ni reintentar solo


def _http(metodo, url, **kw):
    """Todas las llamadas de subida a YouTube pasan por aqui (se sustituye en las pruebas)."""
    return requests.request(metodo, url, **kw)


# ---------------------------------------------------------------- textos y cuota
def limpiar(s, limite):
    """YouTube no admite < ni > en titulo ni descripcion."""
    return (s or "").replace("<", "").replace(">", "").strip()[:limite]


def limpiar_tags(tags):
    salida, total = [], 0
    for t in (tags if isinstance(tags, list) else [])[:15]:
        t = limpiar(str(t).replace(",", " "), 60)
        if t and total + len(t) <= 400:
            salida.append(t)
            total += len(t)
    return salida


def _dia_pacifico(dt_utc):
    try:
        from zoneinfo import ZoneInfo
        return dt_utc.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return (dt_utc - timedelta(hours=8)).strftime("%Y-%m-%d")


def cuota_max(cfg):
    try:
        return max(1, int(cfg.get("YOUTUBE_CUOTA_DIA") or CUOTA_DIA))
    except (TypeError, ValueError):
        return CUOTA_DIA


def subidas_hoy(db):
    """Subidas del proyecto en el dia del Pacifico de hoy (publicadas, en curso o sin confirmar)."""
    hoy = _dia_pacifico(datetime.now(timezone.utc))
    desde = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    n = 0
    for f in db.run("SELECT actualizada FROM youtube_posts WHERE (estado IN ('publicado', 'subiendo', 'sin_confirmar') OR (estado = 'programado' AND video_id IS NOT NULL)) AND actualizada >= %s", (desde,)):
        try:
            if _dia_pacifico(datetime.strptime(f["actualizada"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)) == hoy:
                n += 1
        except ValueError:
            continue
    return n


def estado_cuota(app):
    """Para Gema: {'usadas': n, 'max': n}."""
    return {"usadas": subidas_hoy(app.config["DB"]), "max": cuota_max(app.config["DK"])}


# ---------------------------------------------------------------- estado de cada publicacion
def _set(db, post_id, **kw):
    kw["actualizada"] = ahora()
    db.run("UPDATE youtube_posts SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [post_id])


def _tomar(db, post_id):
    """Marca la publicacion como 'subiendo'. Atomico en la base: aunque dos procesos lo intenten, solo uno lo consigue."""
    filas = db.run("UPDATE youtube_posts SET estado = 'subiendo', mensaje = %s, actualizada = %s WHERE id = %s "
                   "AND estado IN ('programado', 'vencido', 'fallido') AND (estado <> 'programado' OR video_id IS NULL) RETURNING id", ("Subiendo a YouTube...", ahora(), post_id))
    return bool(filas)


# ---------------------------------------------------------------- subida reanudable
def _estado_subida(loc, size):
    """Pregunta a YouTube cuantos bytes lleva recibidos. Devuelve ('done', json) o ('partial', offset)."""
    r = _http("PUT", loc, headers={"Content-Length": "0", "Content-Range": "bytes */%d" % size}, timeout=60)
    if r.status_code in (200, 201):
        try:
            return "done", r.json()
        except ValueError:
            return "done", {}
    if r.status_code == 308:
        rng = r.headers.get("Range")
        return "partial", (int(rng.split("-")[1]) + 1 if rng and "-" in rng else 0)
    raise YTError(youtube._traducir(r).mensaje)


def _subir(token, ruta, p):
    """Sube el video a YouTube y devuelve el JSON del video creado. Un corte al terminar de subir es ambiguo (pudo llegar)."""
    size = ruta.stat().st_size
    mime = MIMES.get(ruta.suffix.lower(), "video/mp4")
    tags = [t for t in (p["tags"] or "").split(",") if t]
    cuerpo = {"snippet": {"title": p["titulo"], "description": p["descripcion"] or "", "tags": tags, "categoryId": "22"},
              "status": {"privacyStatus": p["privacidad"], "selfDeclaredMadeForKids": False}}
    if p.get("publish_at"):   # programacion NATIVA en YouTube (solo la usa Muse Publish): privado hasta esa hora UTC (RFC 3339), luego publico
        cuerpo["status"]["privacyStatus"] = "private"
        cuerpo["status"]["publishAt"] = p["publish_at"]
    try:
        r = _http("POST", UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=cuerpo, timeout=60,
                  headers={"Authorization": "Bearer " + token, "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": mime})
    except requests.RequestException:
        raise YTError("No pude hablar con YouTube para empezar la subida. No salió nada: puedes volver a intentarlo.")
    if r.status_code != 200 or not r.headers.get("Location"):
        raise YTError(youtube._traducir(r).mensaje)
    loc = r.headers["Location"]
    enviado, intentos, resultado = 0, 0, None
    with open(ruta, "rb") as f:
        while resultado is None:
            f.seek(enviado)
            datos = f.read(CHUNK)
            fin = enviado + len(datos) - 1
            ultimo = fin + 1 >= size
            try:
                pr = _http("PUT", loc, data=datos, timeout=900, headers={
                    "Content-Length": str(len(datos)), "Content-Type": mime, "Content-Range": "bytes %d-%d/%d" % (enviado, fin, size)})
                estado = pr.status_code
            except requests.RequestException:
                pr, estado = None, 599
            if estado in (200, 201):
                try:
                    resultado = pr.json()
                except ValueError:
                    raise YTError("YouTube recibió el video pero no devolvió su id.", ambiguo=True)
            elif estado == 308:
                rng = pr.headers.get("Range")
                enviado = int(rng.split("-")[1]) + 1 if rng and "-" in rng else 0
                intentos = 0
            elif estado >= 500:
                intentos += 1
                if intentos > 6:
                    raise YTError("YouTube no respondió después de varios intentos (HTTP %s)." % estado, ambiguo=ultimo)
                time.sleep(min(30, 2 ** intentos) * REINTENTO_SEG / 2)
                try:
                    clase, valor = _estado_subida(loc, size)
                except requests.RequestException:
                    continue
                if clase == "done":
                    resultado = valor
                else:
                    enviado = valor
            else:
                raise YTError(youtube._traducir(pr).mensaje)
    return resultado


def _esperar_procesado(token, video_id):
    """True cuando YouTube termino de procesar. En los Shorts, una miniatura puesta antes se acepta pero NO se aplica."""
    for _ in range(PROCESO_VECES):
        try:
            r = _http("GET", VIDEOS_URL, params={"part": "processingDetails", "id": video_id},
                      headers={"Authorization": "Bearer " + token}, timeout=30)
            items = r.json().get("items") if r.status_code == 200 else None
            estado = ((items[0].get("processingDetails") or {}).get("processingStatus")) if items else None
        except (requests.RequestException, ValueError):
            estado = None
        if estado == "succeeded":
            return True
        if estado in ("failed", "terminated"):
            return False
        time.sleep(PROCESO_ESPERA_SEG)
    return False


def _poner_miniatura(app, c, token, video_id, miniatura_id):
    """Pone la imagen de Drive como miniatura. Devuelve la nota para la persona. Nunca lanza: el video ya esta en YouTube."""
    fallo = " La miniatura NO se puso: "
    try:
        with app.app_context():
            dc = tp._cuenta_drive(app.config["DB"], c["grupo_id"])
            meta = drive._api(dc, "GET", "/files/" + drive._id(miniatura_id), params={"fields": "mimeType,size,trashed"})
            tipo = meta.get("mimeType")
            if meta.get("trashed") or tipo not in MINIATURA_TIPOS:
                return fallo + "tiene que ser una imagen JPG o PNG del Drive."
            if int(meta.get("size") or 0) > MINIATURA_MAX:
                return fallo + "la imagen pesa mas de 2 MB."
            r = drive._http("GET", drive.API + "/files/" + drive._id(miniatura_id), params={"alt": "media"},
                            headers={"Authorization": "Bearer " + drive._token(dc)}, timeout=(15, 120))
        if r.status_code >= 400:
            return fallo + "no pude bajar la imagen de Drive."
        if not _esperar_procesado(token, video_id):
            return fallo + "YouTube no termino de procesar el video a tiempo; ponla en YouTube Studio."
        y = _http("POST", THUMB_URL, params={"videoId": video_id, "uploadType": "media"}, data=r.content, timeout=120,
                  headers={"Authorization": "Bearer " + token, "Content-Type": tipo})
        if y.status_code == 403:
            return fallo + "YouTube no lo permite en este canal (verifica el canal en YouTube Studio)."
        if y.status_code >= 400:
            return fallo + youtube._traducir(y).mensaje
        return " Miniatura enviada a YouTube."
    except Exception as exc:  # noqa: BLE001
        return fallo + str(getattr(exc, "mensaje", exc))[:120]


def _nativa(cfg, programada_para, privacidad):
    """publishAt (UTC) para programar en el propio YouTube, o None. YouTube solo programa videos que van a quedar publicos."""
    dt = tp._parse_cuando(cfg, programada_para)
    if privacidad != "public" or dt - tp._now(cfg) < timedelta(minutes=2):
        return None
    tz = tp._tz(cfg)
    return (dt.replace(tzinfo=tz) if tz else dt.astimezone()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _publicar(app, post_id):
    """Baja el video de Drive y lo sube a YouTube. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    p = db.uno("SELECT * FROM youtube_posts WHERE id = %s", (post_id,))
    if not p:
        return
    c = db.uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    if not c:
        _set(db, post_id, estado="vencido",
             mensaje="YouTube no estaba conectado a su hora. Conéctalo y vuelve a publicarlo: el plan sigue aquí.")
        return
    usadas = subidas_hoy(db) - 1       # esta misma ya cuenta como 'subiendo'
    if usadas >= cuota_max(cfg):
        _set(db, post_id, estado="fallido",
             mensaje="Ya se subieron %d videos hoy, el máximo de la cuota diaria de YouTube. Se reinicia a medianoche, hora del Pacífico." % usadas)
        return
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="dk_yt_")
        with app.app_context():
            ruta, _nombre = tp._bajar(app, p["grupo_id"], p["archivo_id"], tmp)
            token = youtube._token(c)
        publish_at = _nativa(cfg, p["programada_para"], p["privacidad"])
        r = _subir(token, ruta, dict(p, publish_at=publish_at))
        vid = (r or {}).get("id")
        if not vid:
            raise YTError("YouTube no devolvió el id del video.", ambiguo=True)
        real = ((r or {}).get("status") or {}).get("privacyStatus") or p["privacidad"]
        if not publish_at:      # lo programado se marca y se mueve cuando sale (lo hace el reloj)
            publicados.marcar(db, p["grupo_id"], p["archivo_id"], "youtube")
            estado, pendientes = publicados.intentar_mover(app, p["grupo_id"], p["archivo_id"])
        nota = "" if real == p["privacidad"] else " YouTube lo dejó «%s» aunque pediste «%s»." % (real, p["privacidad"])
        if publish_at:
            _set(db, post_id, estado="programado", video_id=vid, url="https://youtu.be/%s" % vid,
                 mensaje="Programado en YouTube para %s (se cambia o cancela en YouTube Studio)." % p["programada_para"].replace("T", " ")[:16]
                )
        else:
            _set(db, post_id, estado="publicado", video_id=vid, url="https://youtu.be/%s" % vid, publicada=ahora(),
                 mensaje="Publicado en YouTube." + nota + " " + publicados.frase(estado, pendientes))
        if p.get("miniatura_id"):      # el video ya quedo guardado: esperar el procesado no lo pone en riesgo
            base = db.uno("SELECT mensaje FROM youtube_posts WHERE id = %s", (post_id,))["mensaje"].strip()
            _set(db, post_id, mensaje=base + " Esperando que YouTube procese el video para poner la miniatura.")
            mini = _poner_miniatura(app, c, token, vid, p["miniatura_id"])
            _set(db, post_id, mensaje=base + mini)
    except YTError as exc:
        if exc.ambiguo:
            _set(db, post_id, estado="sin_confirmar",
                 mensaje="Se cortó al terminar de subir: revisa YouTube antes de reintentar (podría haberse subido).")
        else:
            _set(db, post_id, estado="fallido", mensaje=str(exc)[:300])
    except tp.BPError as exc:            # la descarga de Drive reutiliza el error de TikTok
        _set(db, post_id, estado="fallido", mensaje=str(exc)[:300])
    except youtube.YoutubeError as exc:
        _set(db, post_id, estado="fallido", mensaje=exc.mensaje[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, post_id, estado="fallido", mensaje=("Error: %s" % exc)[:300])
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _lanzar(app, post_id):
    threading.Thread(target=_publicar, args=(app, post_id), daemon=True).start()


# ---------------------------------------------------------------- programar / cancelar
def programar(app, grupo_id, archivo_id, archivo, titulo="", descripcion="", tags=None, privacidad=None, cuando=None, forzar=False, miniatura_id=None):
    """Guarda una publicacion LOCAL. cuando=None -> se publica ya. Devuelve (id, error).
    forzar=True (la persona pidio reintentar): se salta el aviso de video repetido."""
    db, cfg = app.config["DB"], app.config["DK"]
    privacidad = privacidad if privacidad in PRIVACIDADES else PRIVACIDADES[0]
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
    titulo = limpiar(titulo, TITULO_MAX) or limpiar(Path(archivo).stem, TITULO_MAX) or "Video"
    with _claim:
        if not db.uno("SELECT 1 AS hay FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,)):
            return None, "Este grupo no tiene YouTube conectado."
        marcas = ",".join(["%s"] * len(OCUPAN))
        if not forzar and db.uno("SELECT id FROM youtube_posts WHERE grupo_id = %%s AND archivo_id = %%s AND estado IN (%s)" % marcas,
                                 [grupo_id, archivo_id, *OCUPAN]):
            return None, "«%s» ya salió o ya está programado en este canal de YouTube." % archivo
        pid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO youtube_posts (id, grupo_id, archivo_id, archivo, titulo, descripcion, tags, privacidad, programada_para, "
               "estado, mensaje, creada, actualizada) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               (pid, grupo_id, archivo_id, archivo, titulo, limpiar(descripcion, DESC_MAX), ",".join(limpiar_tags(tags)), privacidad,
                tp._iso(dt), "programado", "Programado en la app para %s." % tp._iso(dt).replace("T", " ")[:16], hora, hora))
        if miniatura_id:
            db.run("UPDATE youtube_posts SET miniatura_id = %s WHERE id = %s", (miniatura_id, pid))
    if (not cuando or _nativa(cfg, tp._iso(dt), privacidad)) and _tomar(db, pid):
        _lanzar(app, pid)
    return pid, None


def cancelar(app, post_id, grupo_id):
    """Solo las programadas o vencidas. Devuelve True si cancelo."""
    filas = app.config["DB"].run(
        "UPDATE youtube_posts SET estado = 'cancelado', mensaje = %s, actualizada = %s WHERE id = %s AND grupo_id = %s "
        "AND estado IN ('programado', 'vencido') AND video_id IS NULL RETURNING id", ("Cancelado por el usuario.", ahora(), post_id, grupo_id))
    return bool(filas)


# ---------------------------------------------------------------- reloj de las programadas
def tick(app):
    """Una vuelta del reloj: dispara las que ya toca, marca las vencidas y da por interrumpidas las que quedaron a medias."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    limite = tp._iso(ahora_local - timedelta(minutes=tp._tolerancia(cfg)))
    debidas = db.run("SELECT id FROM youtube_posts WHERE estado = 'programado' AND video_id IS NULL AND programada_para <= %s AND programada_para >= %s "
                     "ORDER BY programada_para", (tp._iso(ahora_local), limite))
    for f in db.run("UPDATE youtube_posts SET estado = 'publicado', publicada = %s, mensaje = %s WHERE estado = 'programado' "
                    "AND video_id IS NOT NULL AND programada_para <= %s RETURNING grupo_id, archivo_id",
                    (ahora(), "Publicado en YouTube a la hora programada.", tp._iso(ahora_local))):
        publicados.marcar(db, f["grupo_id"], f["archivo_id"], "youtube")
        publicados.intentar_mover(app, f["grupo_id"], f["archivo_id"])
    db.run("UPDATE youtube_posts SET estado = 'vencido', mensaje = %s, actualizada = %s WHERE estado = 'programado' AND video_id IS NULL AND programada_para < %s",
           ("No salió a su hora (la app estaba apagada). Publícala ahora o cancélala.", ahora(), limite))
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE youtube_posts SET estado = 'sin_confirmar', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' AND actualizada < %s",
           ("Se interrumpió al subir. Revisa YouTube antes de reintentar (podría haberse subido).", ahora(), corte))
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
                print("[youtube publicar] error: %s" % exc)
            time.sleep(30)
    threading.Thread(target=bucle, daemon=True).start()
