"""Revisar videos desde la API de agentes (permiso `leer`): el estado REAL de cada publicacion preguntando a la red, y la lista de lo que hay
en el canal de YouTube o la pagina de Facebook. Solo lectura: no cambia ni la red ni lo guardado de Facebook y YouTube.

Usa los permisos que las cuentas ya dieron (youtube.readonly, token de la pagina, video.publish de TikTok oficial). Ningun token sale en respuestas.
Listar todo el canal o la pagina pide ademas publicar_<red>: la llave solo mira las redes en las que la persona la dejo actuar.
"""
import re

import requests
from flask import current_app, g, jsonify, request

from . import cifrado, facebook, tiktok_oficial as tto, youtube
from .agentes import NOMBRES_RED, REDES_PUBLICAR, _db, _error, agente_requerido, bp

CURSOR = re.compile(r"^[A-Za-z0-9_=\-]{1,500}$")
PUBLISH_ID = re.compile(r"^[vp]_(pub|inbox)[A-Za-z0-9_~.\-]{1,120}$")      # forma del publish_id de TikTok
FB_URL = "https://www.facebook.com"
FB_CAMPOS = "status,published,scheduled_publish_time,permalink_url,created_time,description"


class _Fallo(Exception):
    def __init__(self, mensaje, estado=502):
        super().__init__(mensaje)
        self.mensaje, self.estado = mensaje, estado


def _numero(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- YouTube
def _yt_pedir(grupo_id, recurso, params):
    c = _db().uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        raise _Fallo("Este grupo no tiene YouTube conectado.", 409)
    try:
        token = youtube._token(c)
        r = youtube._http("GET", youtube.API + "/" + recurso, headers={"Authorization": "Bearer " + token}, params=params)
        if r.status_code >= 400:
            raise youtube._traducir(r)
        return r.json() or {}
    except youtube.YoutubeError as e:
        raise _Fallo(e.mensaje, e.estado)
    except (requests.RequestException, ValueError):
        raise _Fallo("No pude comunicarme con YouTube. Intentalo de nuevo.")


def _yt_video(v):
    """Un item de videos.list en la forma de esta API."""
    st, sn, es = v.get("status") or {}, v.get("snippet") or {}, v.get("statistics") or {}
    proceso = (v.get("processingDetails") or {}).get("processingStatus")
    subida = st.get("uploadStatus")
    if subida == "deleted":
        real = "no_existe"
    elif subida in ("failed", "rejected") or proceso in ("failed", "terminated"):
        real = "fallido"
    elif subida == "uploaded" or proceso == "processing":
        real = "procesando"
    elif st.get("publishAt") and st.get("privacyStatus") == "private":
        real = "programado"
    elif subida == "processed" or st.get("privacyStatus"):
        real = "publicado"
    else:
        real = "desconocido"
    return {"video_id": v.get("id"), "url": "https://youtu.be/%s" % v.get("id"), "estado_real": real, "titulo": sn.get("title"),
            "privacidad": st.get("privacyStatus"), "programado_para": st.get("publishAt"), "publicado_el": sn.get("publishedAt"),
            "motivo": st.get("failureReason") or st.get("rejectionReason"), "vistas": _numero(es.get("viewCount")),
            "me_gusta": _numero(es.get("likeCount")), "comentarios": _numero(es.get("commentCount")),
            "detalle": {"subida": subida, "procesamiento": proceso}}


def _yt_estado(grupo_id, video_id):
    j = _yt_pedir(grupo_id, "videos", {"part": "snippet,status,statistics,processingDetails", "id": video_id})
    items = j.get("items") or []
    if not items:
        return {"video_id": video_id, "estado_real": "no_existe"}
    return _yt_video(items[0])


def _yt_lista(grupo_id, cursor):
    j = _yt_pedir(grupo_id, "channels", {"part": "contentDetails", "mine": "true"})
    items = j.get("items") or []
    subidas = (((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")) if items else None
    if not subidas:
        return [], None
    params = {"part": "contentDetails", "playlistId": subidas, "maxResults": 50}
    if cursor:
        params["pageToken"] = cursor
    j = _yt_pedir(grupo_id, "playlistItems", params)
    ids = [x for x in ((i.get("contentDetails") or {}).get("videoId") for i in j.get("items") or []) if x]
    if not ids:
        return [], j.get("nextPageToken")
    v = _yt_pedir(grupo_id, "videos", {"part": "snippet,status,statistics", "id": ",".join(ids)})
    return [_yt_video(x) for x in v.get("items") or []], j.get("nextPageToken")


# --------------------------------------------------------------------------- Facebook
def _fb_cuenta(grupo_id):
    c = _db().uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        raise _Fallo("Este grupo no tiene Facebook conectado.", 409)
    token = cifrado.descifrar(current_app.config["DK"], c["token_enc"])
    if not token:
        raise _Fallo("Hay que volver a conectar la pagina de Facebook.", 401)
    return c["pagina_id"], token


def _fb_pedir(ruta, token, params):
    """(json, None) o (None, error de Graph). El token va en los parametros y nunca se registra."""
    try:
        r = facebook._http("GET", "%s/%s" % (facebook.GRAPH, ruta), params=dict(params, access_token=token), timeout=30)
        j = r.json() or {}
    except (requests.RequestException, ValueError):
        raise _Fallo("No pude comunicarme con Facebook. Intentalo de nuevo.")
    if r.status_code >= 400 or j.get("error"):
        e = j.get("error") or {}
        if e.get("code") == 190:
            raise _Fallo("El token de la pagina de Facebook ya no sirve: hay que volver a conectarla.", 401)
        return None, e
    return j, None


def _fb_video(v):
    st = v.get("status") or {}
    general = st.get("video_status")
    fases = [(st.get(f) or {}) for f in ("uploading_phase", "processing_phase", "publishing_phase")]
    publicacion = fases[2].get("publish_status")
    if general in ("error", "upload_failed", "expired") or any(f.get("status") == "error" for f in fases):
        real = "fallido"
    elif publicacion == "scheduled" or (v.get("published") is False and v.get("scheduled_publish_time")):
        real = "programado"
    elif general in ("processing", "uploading", "upload_complete"):
        real = "procesando"
    elif v.get("published") is True or publicacion == "published":
        real = "publicado"
    else:
        real = "desconocido"
    url = v.get("permalink_url") or ""
    if url.startswith("/"):
        url = FB_URL + url
    return {"video_id": v.get("id"), "url": url or None, "estado_real": real, "descripcion": v.get("description"),
            "creado_el": v.get("created_time"), "programado_para": v.get("scheduled_publish_time"),
            "detalle": {"video": general, "publicacion": publicacion}}


def _fb_estado(grupo_id, video_id):
    _pagina, token = _fb_cuenta(grupo_id)
    j, error = _fb_pedir(video_id, token, {"fields": FB_CAMPOS})
    if error and "nonexisting field" in str(error.get("message") or ""):
        j, error = _fb_pedir(video_id, token, {"fields": "status"})
    if error:
        if error.get("code") == 100 and error.get("error_subcode") == 33:
            return {"video_id": video_id, "estado_real": "no_existe"}
        raise _Fallo("Facebook no dejo consultar ese video (codigo %s)." % error.get("code"))
    return _fb_video(dict(j, id=video_id))


def _fb_lista(grupo_id, tipo, cursor):
    pagina, token = _fb_cuenta(grupo_id)
    params = {"fields": "id," + FB_CAMPOS, "limit": 25}
    if cursor:
        params["after"] = cursor
    j, error = _fb_pedir("%s/%s" % (pagina, "video_reels" if tipo == "reels" else "videos"), token, params)
    if error:
        raise _Fallo("Facebook no dejo listar los videos de la pagina (codigo %s)." % error.get("code"))
    paginado = j.get("paging") or {}
    sigue = (paginado.get("cursors") or {}).get("after") if paginado.get("next") else None
    return [_fb_video(v) for v in j.get("data") or []], sigue


# --------------------------------------------------------------------------- TikTok (solo lo publicado desde Dedika)
def _tt_estado(grupo_id, usuario_id, fila):
    cuenta = tto.cuenta_de_grupo(grupo_id, usuario_id)
    if not cuenta:
        raise _Fallo("Este grupo no tiene TikTok conectado.", 409)
    if fila["open_id"] != cuenta["open_id"]:
        raise _Fallo("Esa publicacion se hizo con otra cuenta de TikTok.", 409)
    try:
        d = tto.consultar_estado(cuenta, fila["publish_id"])
    except tto.TikTokError as e:
        raise _Fallo(str(e), e.estado)
    estado = str(d.get("status") or "")
    real = {"PUBLISH_COMPLETE": "publicado", "FAILED": "fallido"}.get(estado, "procesando" if estado.startswith("PROCESSING") else "desconocido")
    ids = d.get("publicaly_available_post_id") or d.get("publicly_available_post_id") or []      # TikTok lo escribe asi
    video_id = str(ids[0]) if ids else fila["video_id"]
    tto.guardar_estado(fila["publish_id"], {"publicado": "publicado", "fallido": "fallido"}.get(real), video_id=video_id)
    return {"publish_id": fila["publish_id"], "video_id": video_id, "url": None, "estado_real": real, "motivo": d.get("fail_reason"),
            "detalle": {"tiktok": estado or None},
            "nota": None if video_id else "TikTok solo entrega el id del video si es publico y ya paso su revision."}


# --------------------------------------------------------------------------- rutas
@bp.get("/api/agente/v1/grupos/<grupo_id>/publicaciones/<red>/<post_id>/estado")
@agente_requerido("leer")
def publicacion_estado(grupo_id, red, post_id):
    """Estado de UNA publicacion hecha desde Dedika: lo que anoto la app y lo que dice la red ahora."""
    tabla = {"facebook": "facebook_posts", "youtube": "youtube_posts", "tiktok": "tiktok_oficial_posts", "instagram": "instagram_posts"}.get(red)
    if not tabla:
        return _error("La red debe ser facebook, youtube, tiktok o instagram.", 400)
    fila = _db().uno("SELECT * FROM %s WHERE id = %%s AND grupo_id = %%s" % tabla, (post_id, grupo_id))
    if not fila and red == "tiktok":
        # Al publicar, el agente recibe el publish_id: tambien vale. Si no esta anotado (se publico antes de que existiera el registro),
        # se le pregunta a TikTok con la cuenta de ESTE grupo; TikTok solo contesta por publicaciones de esa cuenta.
        fila = _db().uno("SELECT * FROM tiktok_oficial_posts WHERE publish_id = %s AND grupo_id = %s", (post_id, grupo_id))
        if not fila and PUBLISH_ID.match(post_id):
            cuenta = tto.cuenta_de_grupo(grupo_id, g.agente["usuario_id"])
            if not cuenta:
                return _error("Este grupo no tiene TikTok conectado.", 409)
            fila = {"archivo": "", "archivo_id": "", "estado": None, "mensaje": None, "publish_id": post_id,
                    "open_id": cuenta["open_id"], "video_id": None}
    if not fila:
        return _error("No existe esa publicacion en este grupo.", 404)
    base = {"red": red, "id": post_id, "archivo": fila["archivo"], "archivo_id": fila["archivo_id"],
            "estado_app": fila["estado"], "mensaje_app": fila["mensaje"]}
    try:
        if red == "tiktok":
            en_red = _tt_estado(grupo_id, g.agente["usuario_id"], fila)
        elif red == "instagram":
            # Instagram solo sale ya: lo que anoto la app (publicado / fallido / sin_confirmar) es lo que sabemos; el enlace viene en `url`.
            en_red = {"video_id": fila["video_id"], "url": fila["url"], "estado_real": fila["estado"] if fila["video_id"] else "sin_subir",
                      "nota": "Instagram no tiene consulta de estado aparte: este es el resultado que anoto Dedika al publicar."}
        elif not fila["video_id"]:
            return jsonify(dict(base, estado_real="sin_subir", en_red=None,
                                nota="Todavia no hay un video en %s para esta publicacion." % NOMBRES_RED[red]))
        else:
            en_red = (_yt_estado if red == "youtube" else _fb_estado)(grupo_id, fila["video_id"])
    except _Fallo as e:
        return _error(e.mensaje, e.estado)
    return jsonify(dict(base, estado_real=en_red["estado_real"], en_red=en_red))


@bp.get("/api/agente/v1/grupos/<grupo_id>/videos/<red>")
@agente_requerido("leer")
def videos_de_la_red(grupo_id, red):
    """Videos que hay en el canal o la pagina, salieran o no de Dedika. Por paginas: ?cursor= con el `siguiente` anterior."""
    if red == "tiktok":
        return _error("Todavia no se puede listar TikTok: falta el permiso video.list. Usa GET .../publicaciones?red=tiktok.", 400)
    if red not in ("facebook", "youtube"):
        return _error("La red debe ser facebook o youtube.", 400)
    llave = g.agente
    if REDES_PUBLICAR[red] not in llave["permisos"] or red not in llave["config"]:
        return _error("Esta llave no puede ver todo %s (le falta el permiso %s)." % (NOMBRES_RED[red], REDES_PUBLICAR[red]), 403)
    cursor = (request.args.get("cursor") or "").strip() or None
    if cursor and not CURSOR.match(cursor):
        return _error("`cursor` no es valido: usa el `siguiente` de la respuesta anterior.", 400)
    tipo = request.args.get("tipo") or "reels"
    if red == "facebook" and tipo not in ("reels", "videos"):
        return _error("`tipo` debe ser reels o videos.", 400)
    try:
        lista, sigue = _yt_lista(grupo_id, cursor) if red == "youtube" else _fb_lista(grupo_id, tipo, cursor)
    except _Fallo as e:
        return _error(e.mensaje, e.estado)
    return jsonify({"red": red, "videos": lista, "siguiente": sigue})
