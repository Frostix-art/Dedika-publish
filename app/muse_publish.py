"""Muse Publish (solo administradores): vigila tres carpetas de Drive; el video largo sale en YouTube, su version vertical en Facebook y TikTok, y los reels cortos en Facebook (Reel), YouTube (Short) y TikTok.

Flujo (cada 10 minutos):
1. Lista las tres carpetas del Drive conectado. Cada video nuevo se registra UNA sola vez (muse_videos, UNIQUE por archivo):
   - MUSE PUBLISH: video largo horizontal (tipo 'largo') -> solo YouTube.
   - MUSE PUBLISH VERTICAL: el mismo video largo en version vertical (tipo 'vertical') -> Facebook y TikTok, con la misma regla de las 5 am del largo. No va a YouTube (ahi sale el horizontal): esa red queda 'omitido' y cuenta como hecha.
   - MUSE REELS: noticias cortas verticales, una por video (tipo 'reel') -> Facebook (como Reel) y YouTube (como Short). Salen en 5 horarios fijos al dia (6, 10, 13, 17 y 20 h): cada reel toma la primera hora libre y se programa dentro de YouTube y Facebook.
   El video largo no va a Facebook: esa red queda 'omitido' y cuenta como hecha para pasar a YA PUBLICADOS.
2. Gemini recibe el titulo del video (el nombre del archivo) y escribe el titulo/descripcion/etiquetas de YouTube y la descripcion
   de Facebook. Si Gemini falla, se publica igual con el titulo del archivo (lo importante es que se suba).
3. Hora de salida del video largo (APP_TZ, Ciudad Juarez): si el video se procesa antes de las 5:00 am, sale a las 5:00; si es despues, sale ya.
   La programacion es NATIVA: el video se sube en ese momento y queda programado dentro de YouTube (publishAt) y de Facebook
   (scheduled_publish_time). Asi sale a su hora aunque esta app este apagada. Siempre publico.
   Facebook exige que la hora quede al menos 10 min en el futuro cuando TERMINA la subida; si la subida se alargo y ya no alcanza,
   se mueve a "ahora + 11 min" (nunca antes de las 5:00). Si las 5:00 ya pasaron, sale ya.
   (Los demas publicadores de la app programan en local a proposito; Muse es la excepcion pedida y no cambia a los demas.)
4. YouTube: video normal (un horizontal de varios minutos es un video largo, no hace falta nada mas).
   Facebook: Reel si dura 90 s o menos (limite de Meta: 3 a 90 s); si dura mas, video normal de pagina (/videos, subida por partes).
   Si Meta rechaza el Reel (resolucion, formato), se sube como video normal de pagina.
5. Cuando sale en todas sus redes, el video pasa a YA PUBLICADOS (publicados.py).
6. Lo 'programado' cuya hora ya paso pasa a 'publicado' (promover_vencidos: lo hace el reloj y tambien cada vez que se lee Muse o el Calendario).
   Un video que ya salio en todas sus redes se oculta de la lista de Muse; lo programado y lo que necesita revision se queda visible.
   Programados y publicados se consultan juntos en el Calendario (calendario.py).

Reglas del proyecto que se conservan: nunca se reintenta solo (un reintento podria duplicar el video); si no se sabe si la red lo
recibio queda 'sin_confirmar'; un video se procesa de uno en uno.
TikTok (Direct Post oficial, cuenta conectada al grupo de Muse) entra en los reels y en el largo vertical. La API de TikTok no programa, asi que Muse lo hace
por su cuenta: el reel queda 'programado' en TikTok con la misma hora que YouTube y Facebook (6, 10, 13, 17, 20 h) y un reloj de 1 minuto
(publicar_tiktok_vencidos) lo baja de Drive y lo publica cuando llega su hora, con la privacidad de muse_config.tt_privacidad (arranca en
'privado' para las pruebas). Mientras TikTok este pendiente el archivo NO se mueve; pasa a YA PUBLICADOS cuando TikTok lo publica.
Si TikTok falla, el reel queda 'parcial' y se reintenta a mano con su boton (sale ya); la hora de YouTube y Facebook no se toca.
Cada administrador tiene su propio grupo interno (grupos.interno = 1, oculto en las listas) con sus cuentas de Drive, Facebook y YouTube.
"""
import json
import re
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

import requests
from flask import Blueprint, current_app, jsonify, request

from . import ajustes, cifrado, drive, facebook_publicar as fbp, gemini, publicados, tiktok_oficial as tto, tiktok_publicar as tp, youtube, youtube_publicar as ytp
from .auth import admin_requerido, current_user
from .db import ahora, nuevo_id

bp = Blueprint("muse", __name__)

NOMBRE_GRUPO = "MUSE PUBLISH"
NOMBRE_CARPETA = "MUSE PUBLISH"                 # video largo horizontal -> YouTube
NOMBRE_CARPETA_REELS = "MUSE REELS"             # reels cortos verticales, una noticia por video -> Facebook
NOMBRE_CARPETA_VERTICAL = "MUSE PUBLISH VERTICAL"   # el mismo video largo, en version vertical -> Facebook y TikTok (regla de las 5 am)
REDES_DE = {"largo": ("yt",), "reel": ("fb", "yt", "tt"), "vertical": ("fb", "tt")}  # redes de cada tipo: largo -> YouTube; reel -> Facebook (Reel), YouTube (Short) y TikTok; vertical -> Facebook y TikTok
REDES_GRUPO = ["facebook", "youtube", "drive"]      # TikTok oficial no usa grupos.redes: su cuenta vive en tiktok_oficial_cuentas
PRIVACIDADES_TT = ("privado", "amigos", "publico")  # valores de muse_config.tt_privacidad (mismos nombres que tiktok_oficial.PRIVACIDAD)
TEXTO_PRIVACIDAD_TT = {"privado": "solo tú lo ves", "amigos": "solo amigos", "publico": "público"}
HORAS_REELS = (6, 10, 13, 17, 20)   # horarios fijos de los reels/shorts (hora local de APP_TZ)
MARGEN_REEL_MIN = 15             # un horario solo se usa si faltan al menos 15 min (da tiempo de subir y de programar)
HORA_APERTURA = 5                # antes de las 5:00 am (hora local) el video espera hasta las 5:00
MARGEN_MIN = 11                  # Facebook exige al menos 10 min hacia el futuro al programar
REVISION_SEG = 600               # cada 10 minutos
EDAD_MIN_SEG = 180               # no se toma un archivo modificado hace menos de 3 min (puede estar subiendose a Drive)
INTERRUMPIDO_MIN = 60            # un video 'procesando' sin avance por tanto tiempo se da por interrumpido
EXT_VIDEO = (".mp4", ".mov", ".m4v", ".webm")
REEL_MAX_SEG = 90                # limite de Meta para Reels (3 a 90 s)
GRAPH_VIDEO = "https://graph-video.facebook.com/v26.0"
REINTENTOS_TROZO = 4
ESPERA_TROZO = 3                 # segundos entre reintentos de un trozo (las pruebas lo ponen en 0)
MAX_VIDEOS_VISTOS = 40
BUENOS = ("publicado", "programado")
_COLA = threading.Semaphore(1)   # un video a la vez: cuida el ancho de banda y el disco
_claim = threading.Lock()


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _solo_admin(vista):
    """Solo administradores con sesion real (la cuenta demo nunca entra)."""
    @wraps(vista)
    def interna(*a, **k):
        u = current_user()
        if u and u.get("demo"):
            return jsonify({"error": "Solo para administradores."}), 403
        return vista(*a, **k)
    return admin_requerido(interna)


@bp.errorhandler(drive.DriveError)
def _error_drive(e):
    return jsonify({"error": e.mensaje, "reautorizar": e.reautorizar}), e.estado


# ---------------------------------------------------------------- hora de salida (regla de las 5 am)
def calcular_salida(cfg, ahora_local=None):
    """Hora local (sin zona) a la que debe salir un video procesado ahora, o None si sale ya.
    Antes de las 5:00 am: las 5:00 (pero nunca a menos de MARGEN_MIN minutos, porque Facebook no programa mas cerca).
    A las 5:00 o despues: None (publicar en el momento)."""
    ahora_local = ahora_local or tp._now(cfg)
    if ahora_local.hour >= HORA_APERTURA:
        return None
    apertura = ahora_local.replace(hour=HORA_APERTURA, minute=0, second=0, microsecond=0)
    return max(apertura, ahora_local + timedelta(minutes=MARGEN_MIN))


def calcular_salida_reel(cfg, ocupados, ahora_local=None):
    """Primer horario libre de HORAS_REELS (hoy y, si no queda ninguno, los dias siguientes). ocupados = set de datetimes locales ya usados."""
    ahora_local = ahora_local or tp._now(cfg)
    limite = ahora_local + timedelta(minutes=MARGEN_REEL_MIN)
    t = None
    for dia in range(14):
        base = (ahora_local + timedelta(days=dia)).replace(hour=0, minute=0, second=0, microsecond=0)
        for h in HORAS_REELS:
            t = base.replace(hour=h)
            if t >= limite and t not in ocupados:
                return t
    return t


def _horas_ocupadas(db, cfg, excluir_id):
    """Horarios que otros reels ya tienen programados o publicados."""
    ocupados = set()
    filas = db.run("SELECT sale_para FROM muse_videos WHERE tipo = 'reel' AND id <> %s AND sale_para IS NOT NULL AND "
                   "(yt_estado IN ('programado', 'publicado', 'subiendo', 'sin_confirmar') OR fb_estado IN ('programado', 'publicado', 'subiendo', 'sin_confirmar') "
                   "OR tt_estado IN ('programado', 'publicado', 'subiendo', 'sin_confirmar'))",
                   (excluir_id,))
    for f in filas:
        try:
            ocupados.add(tp._parse_cuando(cfg, f["sale_para"]))
        except ValueError:
            continue
    return ocupados


def _salida_reel(db, cfg, v):
    """Hora de un reel. En un reintento conserva la que ya tenia si aun queda margen, para que Facebook y YouTube coincidan."""
    ahora_local = tp._now(cfg)
    if v["sale_para"]:
        try:
            t = tp._parse_cuando(cfg, v["sale_para"])
            if t >= ahora_local + timedelta(minutes=MARGEN_REEL_MIN):
                return t
        except ValueError:
            pass
    return calcular_salida_reel(cfg, _horas_ocupadas(db, cfg, v["id"]), ahora_local)


def _a_utc(cfg, local):
    tz = tp._tz(cfg)
    aware = local.replace(tzinfo=tz) if tz else local.astimezone()
    return aware.astimezone(timezone.utc)


def _txt_local(cfg, utc_dt):
    tz = tp._tz(cfg)
    return (utc_dt.astimezone(tz) if tz else utc_dt.astimezone()).strftime("%d/%m %H:%M")


def _salida_youtube(salida_utc):
    """Hora de publishAt para YouTube, o None (publico ya) si la hora ya paso o esta por pasar."""
    return salida_utc if salida_utc and salida_utc.timestamp() > time.time() + 60 else None


def _salida_facebook(salida_utc):
    """UNIX para scheduled_publish_time, o None (publicar ya) si la hora ya paso. Meta exige >= 10 min en el futuro: se mueve a ahora + 11 min."""
    if not salida_utc:
        return None
    t, ahora_ = salida_utc.timestamp(), time.time()
    if t <= ahora_:
        return None
    return int(max(t, ahora_ + MARGEN_MIN * 60))


# ---------------------------------------------------------------- Gemini
def _titulo_base(archivo):
    """'mi_video-final.mp4' -> 'mi video final'."""
    t = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", str(archivo or ""))
    t = re.sub(r"[_\-]+", " ", t)
    return " ".join(t.split())[:200] or "Video"


def _gemini_json(clave, prompt):
    """(texto, None) o (None, problema). Se sustituye en las pruebas."""
    cuerpo = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8}}
    try:
        r = requests.post(gemini.URL, headers={"x-goog-api-key": clave, "Content-Type": "application/json"}, json=cuerpo, timeout=60)
    except requests.RequestException:
        return None, "No pude comunicarme con Gemini."
    if r.status_code in (400, 401, 403):
        return None, "Gemini no aceptó la API key."
    if r.status_code == 429:
        return None, "Se acabó el cupo de Gemini por ahora."
    if r.status_code != 200:
        return None, "Gemini no pudo responder (HTTP %s)." % r.status_code
    try:
        texto = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
    except (KeyError, IndexError, TypeError, ValueError):
        texto = ""
    return (texto, None) if texto else (None, "Gemini no devolvió respuesta.")


def _leer_json(texto):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (texto or "").strip())
    try:
        d = json.loads(t)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _prompt(titulo, persona):
    extra = ""
    if persona.get("nombre"):
        extra += "\nCanal o marca: %s." % persona["nombre"]
    if persona.get("instrucciones"):
        extra += "\nInstrucciones del dueño (síguelas): %s" % persona["instrucciones"]
    return (
        "Eres el editor de redes sociales de un canal de video. Con SOLO el título de un video, escribe su ficha de publicación en "
        "español natural. No inventes datos concretos (fechas, cifras, nombres) que el título no sugiera.\n"
        "Título del video: \"%s\"%s\n\n"
        "Responde ÚNICAMENTE un objeto JSON con estas claves:\n"
        "- \"yt_titulo\": título para YouTube, atractivo y honesto, máximo 90 caracteres, sin comillas.\n"
        "- \"yt_descripcion\": descripción para YouTube en 2 o 3 párrafos cortos y, al final, de 3 a 5 hashtags. Máximo 1500 caracteres.\n"
        "- \"yt_tags\": lista de 5 a 10 etiquetas cortas.\n"
        "- \"fb_descripcion\": texto para Facebook de 2 o 3 líneas y de 3 a 5 hashtags. Máximo 800 caracteres." % (titulo, extra))


def _prompt_reel(titulo, persona):
    extra = ""
    if persona.get("nombre"):
        extra += "\nCanal o marca: %s." % persona["nombre"]
    if persona.get("instrucciones"):
        extra += "\nInstrucciones del dueño (síguelas): %s" % persona["instrucciones"]
    return (
        "Eres el editor de redes sociales de un canal de video. Con SOLO el título de una noticia, escribe el texto de su reel vertical "
        "de Facebook y de YouTube Shorts en español natural. No inventes datos concretos (fechas, cifras, nombres) que el título no sugiera.\n"
        "Título de la noticia: \"%s\"%s\n\n"
        "Responde ÚNICAMENTE un objeto JSON con estas claves:\n"
        "- \"titulo\": titular corto y atractivo para el reel, máximo 90 caracteres, sin comillas.\n"
        "- \"fb_descripcion\": texto de 1 a 3 líneas que NO repita el titular y de 3 a 5 hashtags. Máximo 600 caracteres." % (titulo, extra))


def generar_textos(db, usuario_id, archivo, tipo="largo"):
    """Textos de publicacion. Devuelve (dict, con_gemini, nota). Si Gemini no esta o falla, usa el titulo del archivo."""
    base = _titulo_base(archivo)
    plano = {"yt_titulo": base[:ytp.TITULO_MAX], "yt_descripcion": base, "yt_tags": [], "fb_descripcion": base}
    clave = ajustes.clave_de(usuario_id, ajustes.GEMINI)
    if not clave:
        return plano, False, "Sin API key de Gemini: se usó el título del archivo."
    persona = gemini.contexto_guardado(db, usuario_id)
    reel = tipo == "reel"
    texto, problema = _gemini_json(clave, (_prompt_reel if reel else _prompt)(base, persona))
    d = _leer_json(texto) if texto else None
    if not d:
        return plano, False, "%s Se usó el título del archivo." % (problema or "Gemini no devolvió un JSON válido.")
    if reel:        # un reel solo lleva titular y texto de Facebook
        titulo = ytp.limpiar(d.get("titulo") or d.get("yt_titulo"), ytp.TITULO_MAX) or plano["yt_titulo"]
        fb = fbp.limpiar(d.get("fb_descripcion")) or plano["fb_descripcion"]
        return {"yt_titulo": titulo, "yt_descripcion": fb, "yt_tags": [], "fb_descripcion": fb}, True, ""
    titulo = ytp.limpiar(d.get("yt_titulo"), ytp.TITULO_MAX) or plano["yt_titulo"]
    desc = ytp.limpiar(d.get("yt_descripcion"), ytp.DESC_MAX) or plano["yt_descripcion"]
    fb = fbp.limpiar(d.get("fb_descripcion")) or ytp.limpiar(d.get("yt_descripcion"), 800) or plano["fb_descripcion"]
    return {"yt_titulo": titulo, "yt_descripcion": desc, "yt_tags": ytp.limpiar_tags(d.get("yt_tags")), "fb_descripcion": fb}, True, ""


# ---------------------------------------------------------------- estado de cada video
def _set(db, vid_id, **kw):
    kw["actualizado"] = ahora()
    db.run("UPDATE muse_videos SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [vid_id])


def _tomar(db, vid_id, desde):
    """Marca el video como 'procesando'. Atomico: aunque dos hilos lo intenten, solo uno lo consigue."""
    marcas = ",".join(["%s"] * len(desde))
    filas = db.run("UPDATE muse_videos SET estado = 'procesando', mensaje = %%s, actualizado = %%s WHERE id = %%s AND estado IN (%s) RETURNING id" % marcas,
                   ["Preparando...", ahora(), vid_id, *desde])
    return bool(filas)


def _cerrar(db, vid_id):
    """Estado general del video segun el de sus redes."""
    v = db.uno("SELECT yt_estado, fb_estado, tt_estado FROM muse_videos WHERE id = %s", (vid_id,))
    redes = [v["yt_estado"], v["fb_estado"], v["tt_estado"]]
    activas = [e for e in redes if e != "omitido"]
    if activas and all(e in BUENOS for e in activas):
        estado = "listo"
    elif any(e in BUENOS for e in redes):
        estado = "parcial"
    elif not activas:
        estado = "omitido"
    else:
        estado = "fallido"
    msg = {"listo": "Listo en todas sus redes.", "parcial": "Salió en una red; la otra necesita revisión.",
           "fallido": "No se pudo publicar. Revisa el detalle de cada red.", "omitido": "No se publicó."}[estado]
    _set(db, vid_id, estado=estado, mensaje=msg)


# ---------------------------------------------------------------- programado -> publicado
GRACIA_PUBLICAR_MIN = {"yt": 2, "fb": MARGEN_MIN + 1}      # holgura tras la hora programada (Facebook puede correrla hasta ~11 min)
NOMBRE_RED = {"yt": "YouTube", "fb": "Facebook"}


def promover_vencidos(db, cfg, usuario_id=None):
    """Lo 'programado' cuya hora ya paso pasa a 'publicado': la red lo publica sola a esa hora (programacion nativa).
    No toca 'actualizado' (la cuota diaria de YouTube se cuenta con esa fecha). Devuelve cuantas redes cambio."""
    sql = "SELECT id, sale_para, yt_estado, fb_estado FROM muse_videos WHERE sale_para IS NOT NULL AND (yt_estado = 'programado' OR fb_estado = 'programado')"
    params = []
    if usuario_id:
        sql += " AND usuario_id = %s"
        params.append(usuario_id)
    ahora_local = tp._now(cfg)
    cambiadas = 0
    for f in db.run(sql, params):
        try:
            t = tp._parse_cuando(cfg, f["sale_para"])
        except ValueError:
            continue
        for pref in ("yt", "fb"):
            if f[pref + "_estado"] != "programado" or ahora_local < t + timedelta(minutes=GRACIA_PUBLICAR_MIN[pref]):
                continue
            msg = "Publicado en %s a la hora programada (%s)." % (NOMBRE_RED[pref], t.strftime("%d/%m %H:%M"))
            hechas = db.run("UPDATE muse_videos SET %s_estado = 'publicado', %s_mensaje = %%s WHERE id = %%s AND %s_estado = 'programado' RETURNING id" % (pref, pref, pref),
                            (msg, f["id"]))
            cambiadas += len(hechas)
    return cambiadas


# ---------------------------------------------------------------- YouTube
def _subidas_muse_hoy(db):
    hoy = ytp._dia_pacifico(datetime.now(timezone.utc))
    desde = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    n = 0
    for f in db.run("SELECT actualizado FROM muse_videos WHERE yt_estado IN ('publicado', 'programado', 'subiendo', 'sin_confirmar') AND actualizado >= %s", (desde,)):
        try:
            if ytp._dia_pacifico(datetime.strptime(f["actualizado"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)) == hoy:
                n += 1
        except ValueError:
            continue
    return n


def _publicar_youtube(app, v, ruta, salida_utc):
    db, cfg = app.config["DB"], app.config["DK"]
    vid_id = v["id"]
    c = db.uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (v["grupo_id"],))
    if not c:
        _set(db, vid_id, yt_estado="omitido", yt_mensaje="YouTube no está conectado.")
        return
    usadas = ytp.subidas_hoy(db) + _subidas_muse_hoy(db) - 1       # esta misma ya cuenta como 'subiendo'
    if usadas >= ytp.cuota_max(cfg):
        _set(db, vid_id, yt_estado="fallido", yt_mensaje="Ya se subieron %d videos hoy: es el máximo de la cuota diaria de YouTube. Se reinicia a medianoche (hora del Pacífico)." % usadas)
        return
    cuando = _salida_youtube(salida_utc)
    titulo_yt, desc_yt = v["titulo_yt"], v["descripcion_yt"] or ""
    if v["tipo"] == "reel" and "#shorts" not in ("%s %s" % (titulo_yt, desc_yt)).lower():     # el reel vertical sale como Short
        desc_yt = (desc_yt + "\n\n#Shorts").strip()
    p = {"titulo": titulo_yt, "descripcion": desc_yt, "tags": v["tags_yt"] or "", "privacidad": "public",
         "publish_at": cuando.strftime("%Y-%m-%dT%H:%M:%SZ") if cuando else None}
    try:
        token = youtube._token(c)
        r = ytp._subir(token, ruta, p)
        yid = (r or {}).get("id")
        if not yid:
            raise ytp.YTError("YouTube no devolvió el id del video.", ambiguo=True)
        publicados.marcar(db, v["grupo_id"], v["archivo_id"], "youtube")
        if cuando:
            _set(db, vid_id, yt_estado="programado", yt_video_id=yid, yt_url="https://youtu.be/%s" % yid,
                 yt_mensaje="Subido y programado en YouTube para el %s (hora local)." % _txt_local(cfg, cuando))
        else:
            _set(db, vid_id, yt_estado="publicado", yt_video_id=yid, yt_url="https://youtu.be/%s" % yid, yt_mensaje="Publicado en YouTube.")
    except ytp.YTError as exc:
        if exc.ambiguo:
            _set(db, vid_id, yt_estado="sin_confirmar", yt_mensaje="Se cortó al terminar de subir: revisa YouTube antes de reintentar (podría haberse subido).")
        else:
            _set(db, vid_id, yt_estado="fallido", yt_mensaje=str(exc)[:300])
    except youtube.YoutubeError as exc:
        _set(db, vid_id, yt_estado="fallido", yt_mensaje=exc.mensaje[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, vid_id, yt_estado="fallido", yt_mensaje=("Error: %s" % exc)[:300])


# ---------------------------------------------------------------- Facebook
def _texto_facebook(titulo, descripcion):
    """Facebook muestra un solo campo de texto: el titulo arriba y la descripcion debajo (sin repetir el titulo)."""
    titulo, desc = (titulo or "").strip(), (descripcion or "").strip()
    if not desc or desc == titulo:
        return titulo
    if desc.startswith(titulo):
        return desc
    return (titulo + "\n\n" + desc)[:2000]


def _video_pagina(pagina_id, token, ruta, titulo, descripcion, programar_unix=None):
    """Video normal de pagina (para los de mas de 90 s): subida por partes en graph-video, start -> transfer -> finish."""
    url = "%s/%s/videos" % (GRAPH_VIDEO, pagina_id)
    size = Path(ruta).stat().st_size
    ini = fbp._graph_post(url, {"upload_phase": "start", "file_size": size, "access_token": token}, 60, "inicio")
    sesion, vid = ini.get("upload_session_id"), ini.get("video_id")
    if not sesion or not vid:
        raise fbp.FBError("Facebook no abrió la sesión de subida del video.")
    desde, hasta = int(ini.get("start_offset") or 0), int(ini.get("end_offset") or 0)
    with open(ruta, "rb") as fh:
        while desde < hasta:
            fh.seek(desde)
            trozo = fh.read(hasta - desde)
            ultimo = "No se pudo subir una parte del video a Facebook."
            for _intento in range(REINTENTOS_TROZO + 1):
                try:
                    j = fbp._graph_post(url, {"upload_phase": "transfer", "start_offset": str(desde), "upload_session_id": sesion,
                                              "access_token": token}, 900, "inicio",
                                        files={"video_file_chunk": ("parte.mp4", trozo, "application/octet-stream")})
                    desde, hasta = int(j["start_offset"]), int(j["end_offset"])
                    break
                except (fbp.FBError, KeyError, ValueError, TypeError) as exc:
                    ultimo = str(exc)
                    if isinstance(exc, fbp.FBError) and exc.reautorizar:
                        raise
                    time.sleep(ESPERA_TROZO)
            else:
                raise fbp.FBError(ultimo)         # no se llego a 'finish': no salio nada
    datos = {"upload_phase": "finish", "upload_session_id": sesion, "access_token": token, "description": descripcion}
    if programar_unix:
        datos.update({"published": "false", "scheduled_publish_time": int(programar_unix)})
    else:
        datos["published"] = "true"
    fin = fbp._graph_post(url, datos, 300, "final")
    if not fin.get("success", True):
        raise fbp.FBError("Facebook no confirmó la publicación del video.", ambiguo=True)
    return vid


def _publicar_facebook(app, v, ruta, salida_utc):
    db, cfg = app.config["DB"], app.config["DK"]
    vid_id = v["id"]
    c = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (v["grupo_id"],))
    if not c:
        _set(db, vid_id, fb_estado="omitido", fb_mensaje="Facebook no está conectado.")
        return
    token = cifrado.descifrar(cfg, c["token_enc"])
    if not token:
        db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (v["grupo_id"],))
        _set(db, vid_id, fb_estado="fallido", fb_mensaje="Hay que volver a conectar la página de Facebook.")
        return
    unix = _salida_facebook(salida_utc)            # se calcula AHORA (ya termino la descarga/subida a YouTube): Meta exige >= 10 min
    dur = v["duracion_seg"]
    formato = "reel" if dur and dur <= REEL_MAX_SEG else "video"
    titulo_fb = v["titulo_yt"] or _titulo_base(v["archivo"])
    desc = _texto_facebook(titulo_fb, v["descripcion_fb"])     # Facebook muestra un solo campo: titulo y descripcion juntos
    try:
        fid = None
        if formato == "reel":
            try:
                fid = fbp._reel(c["pagina_id"], token, ruta, desc, programar_unix=unix)
            except fbp.FBError as exc:
                if exc.ambiguo or exc.reautorizar:
                    raise
                formato = "video"      # Meta no acepto el Reel (resolucion, formato...): se sube como video normal de pagina
        if fid is None:
            fid = _video_pagina(c["pagina_id"], token, ruta, titulo_fb, desc, programar_unix=unix)
        url = ("https://www.facebook.com/reel/%s" % fid) if formato == "reel" else ("https://www.facebook.com/watch/?v=%s" % fid)
        publicados.marcar(db, v["grupo_id"], v["archivo_id"], "facebook")
        nombre = "Reel" if formato == "reel" else "video de página"
        if unix:
            _set(db, vid_id, fb_estado="programado", fb_video_id=fid, fb_url=url, fb_formato=formato,
                 fb_mensaje="Subido y programado en Facebook como %s para el %s (hora local)." % (nombre, _txt_local(cfg, datetime.fromtimestamp(unix, timezone.utc))))
        else:
            _set(db, vid_id, fb_estado="publicado", fb_video_id=fid, fb_url=url, fb_formato=formato, fb_mensaje="Publicado en Facebook como %s." % nombre)
    except fbp.FBError as exc:
        if exc.reautorizar:
            db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (v["grupo_id"],))
        if exc.ambiguo:
            _set(db, vid_id, fb_estado="sin_confirmar", fb_formato=formato,
                 fb_mensaje="Se cortó al publicar: revisa Facebook antes de reintentar (podría haberse publicado).")
        else:
            _set(db, vid_id, fb_estado="fallido", fb_formato=formato, fb_mensaje=str(exc)[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, vid_id, fb_estado="fallido", fb_mensaje=("Error: %s" % exc)[:300])


# ---------------------------------------------------------------- TikTok (Direct Post oficial: reels y largo vertical)
def _programar_tiktok(app, v, salida_utc):
    """TikTok no programa por su API: Muse guarda el reel como 'programado' y lo envia el mismo a su hora
    (publicar_tiktok_vencidos, cada minuto). Hasta entonces el archivo se queda en su carpeta de Drive."""
    db, cfg = app.config["DB"], app.config["DK"]
    if not tto.cuenta_de_grupo(v["grupo_id"], v["usuario_id"]):
        _set(db, v["id"], tt_estado="omitido", tt_mensaje="TikTok no está conectado.")
        return
    _set(db, v["id"], tt_estado="programado", tt_mensaje="Programado: Muse lo enviará a TikTok el %s." % _txt_local(cfg, salida_utc))


def _publicar_tiktok(app, v, ruta):
    """Publica YA el reel en la cuenta de TikTok conectada al grupo de Muse, con la privacidad que el administrador dejo
    elegida (arranca en 'privado'). Lo llama publicar_tiktok_vencidos cuando llega la hora del reel, o un reintento. Nunca se reintenta solo."""
    db = app.config["DB"]
    vid_id = v["id"]
    cuenta = tto.cuenta_de_grupo(v["grupo_id"], v["usuario_id"])
    if not cuenta:
        _set(db, vid_id, tt_estado="omitido", tt_mensaje="TikTok no está conectado.")
        return
    m = db.uno("SELECT tt_privacidad FROM muse_config WHERE usuario_id = %s", (v["usuario_id"],))
    privacidad = (m or {}).get("tt_privacidad") or "privado"
    if privacidad not in PRIVACIDADES_TT:
        privacidad = "privado"
    titulo = _texto_facebook(v["titulo_yt"] or _titulo_base(v["archivo"]), v["descripcion_fb"])     # titular + texto + hashtags
    try:
        ajustes = tto._ajustes({"privacidad": privacidad, "descripcion": titulo, "comentarios": True, "duo": True, "stitch": True})
        total = Path(ruta).stat().st_size
        mime = {".mov": "video/quicktime", ".webm": "video/webm"}.get(Path(ruta).suffix.lower(), "video/mp4")
        with open(ruta, "rb") as fh:
            def leer(ini, fin):
                fh.seek(ini)
                return fh.read(fin - ini)
            publish_id, _mensaje = tto.publicar_video(cuenta, total, leer, mime, ajustes, duracion_seg=v["duracion_seg"])
        _set(db, vid_id, tt_estado="publicado", tt_publish_id=publish_id,
             tt_mensaje="Enviado a TikTok (%s). TikTok puede tardar unos minutos en procesarlo." % TEXTO_PRIVACIDAD_TT[privacidad])
        publicados.marcar(db, v["grupo_id"], v["archivo_id"], "tiktok")
    except tto.TikTokError as exc:
        msg = "Hay que volver a conectar TikTok: pulsa Reconectar." if exc.reautorizar else str(exc)
        if exc.estado == 400 and "privacidad" in msg:
            msg += " Cámbiala en «Quién ve los videos en TikTok»."
        _set(db, vid_id, tt_estado="fallido", tt_mensaje=msg[:300])
    except Exception as exc:  # noqa: BLE001
        _set(db, vid_id, tt_estado="fallido", tt_mensaje=("Error: %s" % exc)[:300])


def _enviar_tiktok_programado(app, vid_id):
    """Llego la hora de un reel con TikTok 'programado': baja el video de Drive, lo publica y, si todo salio, lo manda a YA PUBLICADOS."""
    db = app.config["DB"]
    with app.app_context():
        v = db.uno("SELECT * FROM muse_videos WHERE id = %s", (vid_id,))
        if not v:
            return
        # Pudo esperar turno en la cola: solo se envia si sigue 'subiendo'. Si ya se marco 'sin_confirmar', enviarlo podria duplicar un reintento.
        if not db.run("UPDATE muse_videos SET actualizado = %s WHERE id = %s AND tt_estado = 'subiendo' RETURNING id", (ahora(), vid_id)):
            return
        tmp = None
        try:
            tmp = tempfile.mkdtemp(prefix="dk_muse_")
            try:
                ruta, _n = tp._bajar(app, v["grupo_id"], v["archivo_id"], tmp)
            except (tp.BPError, drive.DriveError) as exc:
                texto = str(exc) if isinstance(exc, tp.BPError) else exc.mensaje
                _set(db, vid_id, tt_estado="fallido", tt_mensaje=texto[:300])
                return
            _publicar_tiktok(app, v, ruta)
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
            _cerrar(db, vid_id)
            if (db.uno("SELECT tt_estado FROM muse_videos WHERE id = %s", (vid_id,)) or {}).get("tt_estado") in ("publicado", "omitido"):
                try:
                    publicados.intentar_mover(app, v["grupo_id"], v["archivo_id"])      # ya salio en TikTok: a YA PUBLICADOS
                except Exception as exc:  # noqa: BLE001
                    print("[muse] no pude mover a YA PUBLICADOS: %s" % exc)


def _hilo_tiktok(app, vid_id):
    with _COLA:
        try:
            _enviar_tiktok_programado(app, vid_id)
        except Exception as exc:  # noqa: BLE001
            print("[muse] error enviando a TikTok %s: %s" % (vid_id, exc))
            try:
                _set(app.config["DB"], vid_id, tt_estado="fallido", tt_mensaje=("Error: %s" % exc)[:300])
                _cerrar(app.config["DB"], vid_id)
            except Exception:  # noqa: BLE001
                pass


def _lanzar_tiktok(app, vid_id):
    threading.Thread(target=_hilo_tiktok, args=(app, vid_id), daemon=True).start()


def publicar_tiktok_vencidos(app):
    """Reels con TikTok 'programado' cuya hora ya llego: los envia a TikTok (uno a la vez, en segundo plano). Devuelve cuantos lanzo.
    Se toma cada reel de forma atomica ('programado' -> 'subiendo'), asi dos vueltas del reloj nunca lo publican dos veces.
    Un envio que quedo 'subiendo' sin avance (la app se reinicio) pasa a 'sin_confirmar': nunca se reintenta solo."""
    db, cfg = app.config["DB"], app.config["DK"]
    corte = (datetime.now(timezone.utc) - timedelta(minutes=INTERRUMPIDO_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in db.run("SELECT id FROM muse_videos WHERE tt_estado = 'subiendo' AND estado <> 'procesando' AND actualizado < %s", (corte,)):
        db.run("UPDATE muse_videos SET tt_estado = 'sin_confirmar', tt_mensaje = %s WHERE id = %s AND tt_estado = 'subiendo'",
               ("Se interrumpió al enviar. Revisa TikTok antes de reintentar (podría haberse publicado).", r["id"]))
        _cerrar(db, r["id"])
    ahora_local = tp._now(cfg)
    lanzados = 0
    for f in db.run("SELECT id, sale_para FROM muse_videos WHERE tt_estado = 'programado' AND sale_para IS NOT NULL ORDER BY sale_para"):
        try:
            t = tp._parse_cuando(cfg, f["sale_para"])
        except ValueError:
            continue
        if ahora_local < t:
            continue
        tomado = db.run("UPDATE muse_videos SET tt_estado = 'subiendo', tt_mensaje = %s, actualizado = %s WHERE id = %s AND tt_estado = 'programado' RETURNING id",
                        ("Enviando a TikTok...", ahora(), f["id"]))
        if tomado:
            _lanzar_tiktok(app, f["id"])
            lanzados += 1
    return lanzados


# ---------------------------------------------------------------- un video, de punta a punta
def _procesar(app, vid_id, redes=None):
    """Textos (Gemini) -> hora de salida -> baja el video UNA vez -> lo sube a cada red pedida. Ya viene 'procesando' (_tomar)."""
    db, cfg = app.config["DB"], app.config["DK"]
    with app.app_context():
        v = db.uno("SELECT * FROM muse_videos WHERE id = %s", (vid_id,))
        if not v:
            return
        permitidas = REDES_DE.get(v["tipo"], REDES_DE["largo"])          # a cada video solo le toca una red
        redes = [r for r in (redes or permitidas) if r in permitidas]
        # la red que no le toca cuenta como hecha: asi el video pasa a YA PUBLICADOS en cuanto sale en la suya
        if v["tipo"] == "largo":
            publicados.marcar(db, v["grupo_id"], v["archivo_id"], "facebook")
        elif v["tipo"] == "vertical":               # el vertical no va a YouTube (ahi sale su version horizontal)
            publicados.marcar(db, v["grupo_id"], v["archivo_id"], "youtube")
        if not redes:
            _cerrar(db, vid_id)
            return
        # la regla de las 5 am se aplica cada vez que se procesa (tambien en un reintento); los reels ademas se separan entre si
        if list(redes) == ["tt"]:
            salida, cambios = None, {}      # reintento solo de TikTok: YouTube y Facebook ya estan programados a su hora, no se toca
        else:
            salida = _salida_reel(db, cfg, v) if v["tipo"] == "reel" else calcular_salida(cfg)      # reels: primer horario libre; largos: regla de las 5 am
            cambios = {"sale_para": tp._iso(salida) if salida else None}
            if not salida and v["tt_estado"] == "programado":
                cambios = {}                # un reintento sin hora no debe borrar la hora a la que TikTok sigue esperando
        if not v["titulo_yt"]:                                    # primera vez: textos. En un reintento se conservan.
            textos, con_gemini, nota = generar_textos(db, v["usuario_id"], v["archivo"], v["tipo"])
            cambios.update(titulo_yt=textos["yt_titulo"], descripcion_yt=textos["yt_descripcion"], tags_yt=",".join(textos["yt_tags"]),
                           descripcion_fb=textos["fb_descripcion"], con_gemini=1 if con_gemini else 0, mensaje=nota or "Textos listos.")
        _set(db, vid_id, **cambios)
        v = db.uno("SELECT * FROM muse_videos WHERE id = %s", (vid_id,))
        salida_utc = _a_utc(cfg, salida) if salida else None
        marcas = {"yt": "yt_estado", "fb": "fb_estado", "tt": "tt_estado"}
        for r in redes:
            _set(db, vid_id, **{marcas[r]: "subiendo"})
        tmp = None
        try:
            tmp = tempfile.mkdtemp(prefix="dk_muse_")
            try:
                ruta, _n = tp._bajar(app, v["grupo_id"], v["archivo_id"], tmp)
            except (tp.BPError, drive.DriveError) as exc:
                texto = str(exc) if isinstance(exc, tp.BPError) else exc.mensaje
                for r in redes:
                    _set(db, vid_id, **{marcas[r]: "fallido", r + "_mensaje": texto[:300]})
                return
            if "yt" in redes:
                _publicar_youtube(app, v, ruta, salida_utc)
            if "fb" in redes:
                _publicar_facebook(app, v, ruta, salida_utc)
            if "tt" in redes:
                if salida_utc and salida_utc.timestamp() > time.time() + 60:
                    _programar_tiktok(app, v, salida_utc)       # sale a su hora, lo envia Muse (publicar_tiktok_vencidos)
                else:
                    _publicar_tiktok(app, v, ruta)              # reintento o sin hora futura: sale ya
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
            _cerrar(db, vid_id)
            # el archivo se queda en su carpeta mientras TikTok este programado, subiendo o fallido: pasa a YA PUBLICADOS cuando TikTok sale
            if (db.uno("SELECT tt_estado FROM muse_videos WHERE id = %s", (vid_id,)) or {}).get("tt_estado") in ("publicado", "omitido"):
                try:
                    publicados.intentar_mover(app, v["grupo_id"], v["archivo_id"])
                except Exception as exc:  # noqa: BLE001
                    print("[muse] no pude mover a YA PUBLICADOS: %s" % exc)


def _hilo(app, vid_id, redes):
    with _COLA:
        try:
            _procesar(app, vid_id, redes)
        except Exception as exc:  # noqa: BLE001
            print("[muse] error en %s: %s" % (vid_id, exc))
            try:
                _set(app.config["DB"], vid_id, estado="fallido", mensaje=("Error: %s" % exc)[:300])
            except Exception:  # noqa: BLE001
                pass


def _lanzar(app, vid_id, redes=None):
    threading.Thread(target=_hilo, args=(app, vid_id, tuple(redes) if redes else None), daemon=True).start()


# ---------------------------------------------------------------- vigilar la carpeta
def _es_video(f):
    nombre = (f.get("name") or "").lower()
    return f.get("mimeType") != drive.CARPETA and (str(f.get("mimeType") or "").startswith("video/") or nombre.endswith(EXT_VIDEO))


def _duracion(f):
    try:
        return round(int((f.get("videoMediaMetadata") or {}).get("durationMillis")) / 1000, 1)
    except (TypeError, ValueError):
        return None


def _quieto(f):
    """True si el archivo ya lleva un rato sin cambiar (no se esta subiendo todavia a Drive)."""
    try:
        mod = datetime.strptime(f["modifiedTime"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except (KeyError, ValueError, TypeError):
        return True
    return (datetime.now(timezone.utc) - mod).total_seconds() >= EDAD_MIN_SEG


def _registrar(db, m, f, tipo="largo", omitido=False):
    """Inserta el video si es nuevo. Devuelve su id, o None si ya estaba. tipo: 'largo' (YouTube), 'reel' (Facebook, YouTube y TikTok) o 'vertical' (Facebook y TikTok)."""
    ahora_ = ahora()
    vid_id = nuevo_id()
    estado = "omitido" if omitido else "detectado"
    de_este_tipo = REDES_DE.get(tipo, REDES_DE["largo"])

    def estado_red(r):          # cada tipo solo sale en sus redes; en las demas queda 'omitido'
        return "pendiente" if (r in de_este_tipo and not omitido) else "omitido"
    yt, fb, tt = estado_red("yt"), estado_red("fb"), estado_red("tt")
    yt_msg = "El vertical va a Facebook y TikTok; en YouTube sale su version horizontal." if tipo == "vertical" else None
    fb_msg = "El video largo va solo a YouTube." if tipo == "largo" else None
    tt_msg = fb_msg
    filas = db.run(
        "INSERT INTO muse_videos (id, usuario_id, grupo_id, archivo_id, archivo, tamano, duracion_seg, tipo, estado, mensaje, yt_estado, yt_mensaje, "
        "fb_estado, fb_mensaje, tt_estado, tt_mensaje, detectado, actualizado) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (grupo_id, archivo_id) DO NOTHING RETURNING id",
        (vid_id, m["usuario_id"], m["grupo_id"], f["id"], f.get("name") or "video", int(f["size"]) if f.get("size") else None, _duracion(f), tipo, estado,
         "Ya estaba en la carpeta al activar Muse: no se publica sola. Usa «Publicar» si la quieres." if omitido else "Detectado en la carpeta.",
         yt, yt_msg, fb, fb_msg, tt, tt_msg, ahora_, ahora_))
    return vid_id if filas else None


def _videos_de_la_carpeta(m, tipo="largo"):
    """Videos de una de las tres carpetas: 'largo' (MUSE PUBLISH), 'reel' (MUSE REELS) o 'vertical' (MUSE PUBLISH VERTICAL)."""
    c = _db().uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    carpeta = {"reel": m["carpeta_reels_id"], "vertical": m["carpeta_vertical_id"]}.get(tipo, m["carpeta_id"])
    if not c or not carpeta:
        return []
    return [f for f in drive._hijos(c, carpeta) if _es_video(f)]


def revisar(app, usuario_id):
    """Una revision de las dos carpetas de este administrador. Devuelve cuantos videos nuevos encontro."""
    db = app.config["DB"]
    nuevos = 0
    with app.app_context():
        m = db.uno("SELECT * FROM muse_config WHERE usuario_id = %s", (usuario_id,))
        if not m or not m["activo"]:
            return 0
        try:
            if not m["carpeta_reels_id"] or not m["carpeta_vertical_id"]:
                # Muse ya estaba encendido cuando se agrego una carpeta: se crea y lo que ya tenga dentro queda 'omitido' (no se publica solo)
                _asegurar_carpeta(m)
                m = db.uno("SELECT * FROM muse_config WHERE usuario_id = %s", (usuario_id,))
            for tipo in ("largo", "reel", "vertical"):
                for f in _videos_de_la_carpeta(m, tipo):
                    if not (f.get("size") and int(f["size"]) > 0) or not _quieto(f):
                        continue
                    if _registrar(db, m, f, tipo):
                        nuevos += 1
            db.run("UPDATE muse_config SET ultima_revision = %s, ultimo_error = NULL WHERE usuario_id = %s", (ahora(), usuario_id))
        except drive.DriveError as exc:
            db.run("UPDATE muse_config SET ultima_revision = %s, ultimo_error = %s WHERE usuario_id = %s", (ahora(), exc.mensaje[:300], usuario_id))
        _lanzar_pendientes(app, usuario_id)
    return nuevos


def _lanzar_pendientes(app, usuario_id):
    """Pone en marcha los 'detectado' (tambien los que quedaron esperando cuando la app se reinicio)."""
    db = app.config["DB"]
    for r in db.run("SELECT id FROM muse_videos WHERE usuario_id = %s AND estado = 'detectado' ORDER BY detectado", (usuario_id,)):
        if _tomar(db, r["id"], ("detectado",)):
            _lanzar(app, r["id"])


def _recuperar_interrumpidos(app):
    """Un video 'procesando' sin avance (la app se reinicio a medias): lo que estaba subiendo queda 'sin_confirmar'. Nunca se reintenta solo."""
    db = app.config["DB"]
    corte = (datetime.now(timezone.utc) - timedelta(minutes=INTERRUMPIDO_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in db.run("SELECT id FROM muse_videos WHERE estado = 'procesando' AND actualizado < %s", (corte,)):
        for pref, nombre in (("yt", "YouTube"), ("fb", "Facebook"), ("tt", "TikTok")):
            db.run("UPDATE muse_videos SET %s_estado = 'sin_confirmar', %s_mensaje = %%s WHERE id = %%s AND %s_estado = 'subiendo'" % (pref, pref, pref),
                   ("Se interrumpió al subir. Revisa %s antes de reintentar (podría haberse publicado)." % nombre, r["id"]))
        _cerrar(db, r["id"])


def tick(app):
    """Una vuelta del reloj: revisa la carpeta de cada administrador con Muse activo."""
    db = app.config["DB"]
    _recuperar_interrumpidos(app)
    try:
        promover_vencidos(db, app.config["DK"])
    except Exception as exc:  # noqa: BLE001
        print("[muse] no pude pasar lo programado a publicado: %s" % exc)
    try:
        publicar_tiktok_vencidos(app)
    except Exception as exc:  # noqa: BLE001
        print("[muse] no pude enviar lo programado a TikTok: %s" % exc)
    for m in db.run("SELECT usuario_id FROM muse_config WHERE activo = 1"):
        try:
            revisar(app, m["usuario_id"])
        except Exception as exc:  # noqa: BLE001
            print("[muse] error revisando %s: %s" % (m["usuario_id"], exc))


def iniciar(app):
    """Arranca el reloj (cada 10 minutos) en un hilo. Solo lo llama create_app en produccion (las pruebas llaman a tick() a mano)."""
    def bucle():
        time.sleep(30)
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[muse] error: %s" % exc)
            time.sleep(REVISION_SEG)
    threading.Thread(target=bucle, daemon=True).start()

    def bucle_tiktok():                      # TikTok no programa: Muse lo envia a su hora, por eso este reloj corre cada minuto
        time.sleep(45)
        while True:
            try:
                publicar_tiktok_vencidos(app)
            except Exception as exc:  # noqa: BLE001
                print("[muse] error enviando a TikTok: %s" % exc)
            time.sleep(60)
    threading.Thread(target=bucle_tiktok, daemon=True).start()


# ---------------------------------------------------------------- rutas (solo admin)
def _config(usuario_id):
    return _db().uno("SELECT * FROM muse_config WHERE usuario_id = %s", (usuario_id,))


def _video_publico(v):
    return {"id": v["id"], "archivo": v["archivo"], "estado": v["estado"], "mensaje": v["mensaje"], "duracion_seg": v["duracion_seg"],
            "tamano": v["tamano"], "tipo": v["tipo"], "titulo": v["titulo_yt"], "con_gemini": bool(v["con_gemini"]), "sale_para": v["sale_para"],
            "detectado": v["detectado"],
            "youtube": {"estado": v["yt_estado"], "mensaje": v["yt_mensaje"], "url": v["yt_url"]},
            "facebook": {"estado": v["fb_estado"], "mensaje": v["fb_mensaje"], "url": v["fb_url"], "formato": v["fb_formato"]},
            "tiktok": {"estado": v["tt_estado"], "mensaje": v["tt_mensaje"], "url": None}}


def _estado(usuario_id):
    db = _db()
    m = _config(usuario_id)
    if not m:
        return {"preparado": False, "gemini": ajustes.estado_gemini(usuario_id)}
    d = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    y = db.uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    f = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    t = db.uno("SELECT nombre FROM tiktok_oficial_cuentas WHERE grupo_id = %s AND usuario_id = %s", (m["grupo_id"], usuario_id))
    promover_vencidos(db, _cfg(), usuario_id)
    # Un video que ya salio en todas sus redes (nada programado) se oculta: queda en el Calendario. Lo programado y lo que pide revision se queda.
    ya_salio = "estado = 'listo' AND yt_estado <> 'programado' AND fb_estado <> 'programado' AND tt_estado <> 'programado'"
    videos = db.run("SELECT * FROM muse_videos WHERE usuario_id = %s AND NOT (" + ya_salio + ") ORDER BY detectado DESC, id LIMIT %s", (usuario_id, MAX_VIDEOS_VISTOS))
    ya = db.uno("SELECT COUNT(*) AS n FROM muse_videos WHERE usuario_id = %s AND " + ya_salio, (usuario_id,))["n"]
    return {
        "preparado": True, "grupo_id": m["grupo_id"], "activo": bool(m["activo"]), "ya_publicados": ya, "ultima_revision": m["ultima_revision"], "ultimo_error": m["ultimo_error"],
        "carpeta": {"id": m["carpeta_id"], "nombre": NOMBRE_CARPETA, "enlace": "https://drive.google.com/drive/folders/%s" % m["carpeta_id"]} if m["carpeta_id"] else None,
        "carpeta_reels": {"id": m["carpeta_reels_id"], "nombre": NOMBRE_CARPETA_REELS, "enlace": "https://drive.google.com/drive/folders/%s" % m["carpeta_reels_id"]} if m["carpeta_reels_id"] else None,
        "carpeta_vertical": {"id": m["carpeta_vertical_id"], "nombre": NOMBRE_CARPETA_VERTICAL, "enlace": "https://drive.google.com/drive/folders/%s" % m["carpeta_vertical_id"]} if m["carpeta_vertical_id"] else None,
        "cuentas": {
            "drive": {"conectado": bool(d), "email": d["email"] if d else None, "estado": d["estado"] if d else None},
            "youtube": {"conectado": bool(y), "nombre": y["titulo"] if y else None, "estado": y["estado"] if y else None},
            "facebook": {"conectado": bool(f), "nombre": f["nombre"] if f else None, "estado": f["estado"] if f else None},
            "tiktok": {"conectado": bool(t), "nombre": t["nombre"] if t else None, "estado": "conectado" if t else None},
        },
        "gemini": ajustes.estado_gemini(usuario_id),
        "tiktok": {"privacidad": m["tt_privacidad"] or "privado", "configurado": all(tto._cliente())},
        "reglas": {"cada_min": REVISION_SEG // 60, "hora_apertura": HORA_APERTURA, "horas_reels": list(HORAS_REELS), "zona": _cfg().get("APP_TZ") or "America/Ciudad_Juarez"},
        "videos": [_video_publico(v) for v in videos],
    }


def _asegurar_carpeta(m):
    """Crea (o encuentra) MUSE PUBLISH (video largo), MUSE REELS (reels cortos) y MUSE PUBLISH VERTICAL (el largo en vertical) dentro de DEDIKA APP
    si el Drive ya esta conectado. Devuelve el id de MUSE PUBLISH, o None si falta. Si una carpeta es nueva para Muse, lo que ya tenga dentro queda 'omitido' (no se publica solo)."""
    c = _db().uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    cid = m["carpeta_id"]
    if not c:
        return cid
    if not cid:
        cid = drive._buscar_o_crear(drive._token(c), NOMBRE_CARPETA, c["root_id"])
        _db().run("UPDATE muse_config SET carpeta_id = %s WHERE usuario_id = %s", (cid, m["usuario_id"]))
    if not m["carpeta_reels_id"]:
        rid = drive._buscar_o_crear(drive._token(c), NOMBRE_CARPETA_REELS, c["root_id"])
        _db().run("UPDATE muse_config SET carpeta_reels_id = %s WHERE usuario_id = %s", (rid, m["usuario_id"]))
        for f in drive._hijos(c, rid):
            if _es_video(f):
                _registrar(_db(), m, f, "reel", omitido=True)
    if not m["carpeta_vertical_id"]:
        vid = drive._buscar_o_crear(drive._token(c), NOMBRE_CARPETA_VERTICAL, c["root_id"])
        _db().run("UPDATE muse_config SET carpeta_vertical_id = %s WHERE usuario_id = %s", (vid, m["usuario_id"]))
        for f in drive._hijos(c, vid):
            if _es_video(f):
                _registrar(_db(), m, f, "vertical", omitido=True)
    return cid


@bp.get("/api/muse")
@_solo_admin
def ver():
    return jsonify(_estado(current_user()["id"]))


@bp.post("/api/muse/preparar")
@_solo_admin
def preparar():
    """Crea (una sola vez) el grupo interno de este administrador y, si Drive ya esta conectado, la carpeta. Se puede repetir sin problema."""
    u = current_user()
    db = _db()
    with _claim:
        m = _config(u["id"])
        if not m:
            gid, hora = nuevo_id(), ahora()
            db.run("INSERT INTO grupos (id, usuario_id, nombre, redes, creado, interno) VALUES (%s, %s, %s, %s, %s, 1)",
                   (gid, u["id"], NOMBRE_GRUPO, json.dumps(REDES_GRUPO), hora))
            db.run("INSERT INTO muse_config (usuario_id, grupo_id, activo, creado) VALUES (%s, %s, 0, %s)", (u["id"], gid, hora))
            m = _config(u["id"])
    _asegurar_carpeta(m)
    return jsonify(_estado(u["id"]))


@bp.post("/api/muse/activar")
@_solo_admin
def activar():
    u = current_user()
    db = _db()
    m = _config(u["id"])
    if not m:
        return jsonify({"error": "Primero prepara Muse Publish."}), 409
    if not (request.get_json(silent=True) or {}).get("activo"):
        db.run("UPDATE muse_config SET activo = 0 WHERE usuario_id = %s", (u["id"],))
        return jsonify(_estado(u["id"]))
    d = db.uno("SELECT 1 AS hay FROM drive_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    y = db.uno("SELECT 1 AS hay FROM youtube_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    f = db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (m["grupo_id"],))
    if not d:
        return jsonify({"error": "Conecta primero Google Drive."}), 409
    if not (y or f):
        return jsonify({"error": "Conecta al menos YouTube o Facebook."}), 409
    if not ajustes.estado_gemini(u["id"])["configurada"]:
        return jsonify({"error": "Configura tu API key de Gemini en Configuración general: con ella se escriben los títulos y las descripciones."}), 409
    if not _asegurar_carpeta(m):
        return jsonify({"error": "No pude crear la carpeta en Drive."}), 502
    m = _config(u["id"])
    if not m["ultima_revision"]:        # primera vez: lo que ya hay en la carpeta no se publica de golpe
        for fl in _videos_de_la_carpeta(m):
            _registrar(db, m, fl, "largo", omitido=True)
    db.run("UPDATE muse_config SET activo = 1, ultima_revision = COALESCE(ultima_revision, %s), ultimo_error = NULL WHERE usuario_id = %s", (ahora(), u["id"]))
    return jsonify(_estado(u["id"]))


@bp.post("/api/muse/revisar")
@_solo_admin
def revisar_ahora():
    u = current_user()
    m = _config(u["id"])
    if not m or not m["activo"]:
        return jsonify({"error": "Muse Publish está apagado. Enciéndelo para revisar la carpeta."}), 409
    revisar(current_app._get_current_object(), u["id"])
    return jsonify(_estado(u["id"]))


@bp.post("/api/muse/videos/<vid_id>/publicar")
@_solo_admin
def publicar_o_reintentar(vid_id):
    """Publica un video omitido o reintenta la red que fallo. Una red 'sin_confirmar' solo se reintenta con forzar (podria haberse publicado)."""
    u = current_user()
    db = _db()
    v = db.uno("SELECT * FROM muse_videos WHERE id = %s AND usuario_id = %s", (vid_id, u["id"]))
    if not v:
        return jsonify({"error": "Ese video no existe."}), 404
    datos = request.get_json(silent=True) or {}
    forzar = bool(datos.get("forzar"))
    pedidas = [r for r in (datos.get("redes") or ["youtube", "facebook", "tiktok"]) if r in ("youtube", "facebook", "tiktok")]
    permitidos = ("fallido", "omitido", "pendiente") + (("sin_confirmar",) if forzar else ())
    redes = []
    for nombre, pref in (("youtube", "yt"), ("facebook", "fb"), ("tiktok", "tt")):
        if nombre in pedidas and pref in REDES_DE.get(v["tipo"], REDES_DE["largo"]) and v[pref + "_estado"] in permitidos:
            redes.append(pref)
    if not redes:
        return jsonify({"error": "No hay nada que reintentar en este video (o hay que confirmar primero en Facebook/YouTube/TikTok que no salió)."}), 409
    if not _tomar(db, vid_id, ("listo", "parcial", "fallido", "omitido")):
        return jsonify({"error": "Este video se está procesando ahora."}), 409
    _lanzar(current_app._get_current_object(), vid_id, redes)
    return jsonify(_estado(u["id"]))


@bp.post("/api/muse/tiktok/privacidad")
@_solo_admin
def tiktok_privacidad():
    """Quien puede ver los reels que Muse publica en TikTok. Arranca en 'privado' (pruebas); 'publico' solo funciona si TikTok lo permite a la cuenta."""
    u = current_user()
    if not _config(u["id"]):
        return jsonify({"error": "Primero prepara Muse Publish."}), 409
    p = str((request.get_json(silent=True) or {}).get("privacidad") or "")
    if p not in PRIVACIDADES_TT:
        return jsonify({"error": "Elige quién puede ver los reels: solo yo, amigos o público."}), 400
    _db().run("UPDATE muse_config SET tt_privacidad = %s WHERE usuario_id = %s", (p, u["id"]))
    return jsonify(_estado(u["id"]))
