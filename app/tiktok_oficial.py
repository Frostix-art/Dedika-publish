"""TikTok oficial (Login Kit + Content Posting API) para la pagina /publicador (demo de revision de TikTok).

Reglas de seguridad de este modulo:
- Las sesiones viven en Postgres (tabla tiktok_oficial_sesiones), con access y refresh token CIFRADOS, para que sobrevivan a los
  despliegues de Railway. La fila se ubica por la huella (sha256) de una cookie aleatoria; todavia NO se liga a un usuario ni a un grupo.
  Al desconectar, la fila se borra y el token se revoca en TikTok.
- Credenciales: si estan TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET (produccion) se usan esas; si no, las de Sandbox
  (TIKTOK_SANDBOX_CLIENT_KEY / TIKTOK_SANDBOX_CLIENT_SECRET), que solo funcionan con cuentas de prueba. Si no hay ninguna, responde "no configurado".
- Publica con Direct Post (scope video.publish). Mientras la app no pase la auditoria de TikTok, TikTok fuerza el modo privado
  (SELF_ONLY) y la cuenta debe estar en privado; antes de publicar se consultan las opciones del creador (creator_info).
- El navegador solo recibe una cookie aleatoria; los tokens nunca salen del servidor.
- Rutas: /api/tiktok/oauth/{iniciar,callback,estado,subir,desconectar}. El callback es el Redirect URI guardado en el portal.
- cuenta_de_grupo() y publicar_video() no necesitan una peticion: tambien las usa el reloj de Muse Publish (app/muse_publish.py).
"""
import hashlib
import secrets
import tempfile
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests
from flask import Blueprint, current_app, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import cifrado, config
from .auth import current_user
from .db import ahora

bp = Blueprint("tiktok_oficial", __name__)

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
CALLBACK = "/api/tiktok/oauth/callback"
SCOPES = "user.info.basic,video.publish"
COOKIE_ESTADO = "dk_tt_estado"
COOKIE_SESION = "dk_tt_sesion"
MAX_BYTES = 50 * 1024 * 1024          # el demo no necesita mas (limite del video de revision)
CHUNK = 10 * 1024 * 1024              # TikTok: partes de 5 a 64 MB (la ultima puede ser mayor)
SESION_SEG = 6 * 3600                 # vida de la cookie y de la fila en Postgres (igual que antes)


class TikTokError(Exception):
    """Fallo al publicar en TikTok. estado = codigo HTTP que usan las rutas; reautorizar = hay que volver a conectar la cuenta."""
    def __init__(self, mensaje, estado=502, reautorizar=False):
        super().__init__(mensaje)
        self.estado = estado
        self.reautorizar = reautorizar


def _cfg():
    return current_app.config["DK"]


def _cliente():
    """Credenciales de produccion si estan las dos; si no, las de Sandbox."""
    c = _cfg()
    if c.get("TIKTOK_CLIENT_KEY") and c.get("TIKTOK_CLIENT_SECRET"):
        return c["TIKTOK_CLIENT_KEY"], c["TIKTOK_CLIENT_SECRET"]
    return c.get("TIKTOK_SANDBOX_CLIENT_KEY") or "", c.get("TIKTOK_SANDBOX_CLIENT_SECRET") or ""


def _http(metodo, url, **kw):
    """Todas las llamadas a TikTok pasan por aqui (se sustituye en las pruebas)."""
    kw.setdefault("timeout", 30)
    return requests.request(metodo, url, **kw)


def _redirect_uri():
    base = _cfg()["APP_URL"] or request.host_url.rstrip("/")
    return base + CALLBACK


def _firmador():
    return URLSafeTimedSerializer(_cfg()["SECRET_KEY"], salt="tiktok-oficial-sandbox")


def _volver(motivo=None, destino=None):
    """Regresa a la pagina que inicio el login: el publicador (demo) o, con destino, la app real (/cuenta)."""
    resp = redirect((destino or config.ruta_publicador(current_app.config["DK"])) + "?tiktok=" + (motivo or "ok"))
    resp.delete_cookie(COOKIE_ESTADO, path="/api/tiktok/oauth")
    return resp


def _db():
    return current_app.config["DB"]


def _huella(sid):
    return hashlib.sha256(sid.encode()).hexdigest()


def _limpiar():
    """Borra las sesiones vencidas (y con ellas sus tokens)."""
    corte = (datetime.now(timezone.utc) - timedelta(seconds=SESION_SEG)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _db().run("DELETE FROM tiktok_oficial_sesiones WHERE creada < %s", (corte,))


def _guardar(s):
    """Crea o actualiza la sesion (o la cuenta del grupo, si trae grupo_id) en Postgres con los tokens cifrados."""
    cfg = _cfg()
    access_enc, refresh_enc = cifrado.cifrar(cfg, s["access"]), cifrado.cifrar(cfg, s.get("refresh") or "")
    if s.get("grupo_id"):
        _db().run(
            "INSERT INTO tiktok_oficial_cuentas (grupo_id, usuario_id, open_id, nombre, avatar, access_enc, refresh_enc, vence, conectado) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (grupo_id) DO UPDATE SET usuario_id = excluded.usuario_id, open_id = excluded.open_id, nombre = excluded.nombre, "
            "avatar = excluded.avatar, access_enc = excluded.access_enc, refresh_enc = excluded.refresh_enc, vence = excluded.vence, "
            "conectado = excluded.conectado",
            (s["grupo_id"], s["usuario_id"], s.get("open_id"), s.get("nombre"), s.get("avatar"), access_enc, refresh_enc,
             str(s["vence"]), s.get("conectado") or ahora()))
        return
    _db().run(
        "INSERT INTO tiktok_oficial_sesiones (sid_hash, open_id, nombre, avatar, access_enc, refresh_enc, vence, creada) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (sid_hash) DO UPDATE SET open_id = excluded.open_id, nombre = excluded.nombre, avatar = excluded.avatar, "
        "access_enc = excluded.access_enc, refresh_enc = excluded.refresh_enc, vence = excluded.vence",
        (s["huella"], s.get("open_id"), s.get("nombre"), s.get("avatar"), access_enc, refresh_enc, str(s["vence"]),
         s.get("creada") or ahora()))


def cuenta_de_grupo(grupo_id, usuario_id):
    """Cuenta oficial de TikTok de un grupo de ese usuario (o None). No necesita peticion: tambien la usa el reloj de Muse.
    Los tokens se descifran aqui y no salen del servidor."""
    if not usuario_id or not grupo_id:
        return None
    f = _db().uno("SELECT * FROM tiktok_oficial_cuentas WHERE grupo_id = %s AND usuario_id = %s", (grupo_id, usuario_id))
    if not f:
        return None
    cfg = _cfg()
    access, refresh = cifrado.descifrar(cfg, f["access_enc"]), cifrado.descifrar(cfg, f["refresh_enc"])
    if access is None:        # llave de cifrado cambiada: hay que reconectar
        return None
    return {"grupo_id": f["grupo_id"], "usuario_id": f["usuario_id"], "open_id": f["open_id"], "nombre": f["nombre"],
            "avatar": f["avatar"], "access": access, "refresh": refresh or "", "vence": float(f["vence"]),
            "conectado": f["conectado"]}


def _cuenta_grupo(grupo_id):
    """Cuenta oficial de TikTok de un grupo del usuario con sesion abierta (o None)."""
    u = current_user()
    return cuenta_de_grupo(grupo_id, u["id"]) if u else None


def _sesion():
    """Sesion de TikTok de este navegador (o None). Los tokens se descifran aqui y nunca salen del servidor."""
    sid = request.cookies.get(COOKIE_SESION, "")
    if not sid:
        return None
    corte = (datetime.now(timezone.utc) - timedelta(seconds=SESION_SEG)).strftime("%Y-%m-%dT%H:%M:%SZ")
    f = _db().uno("SELECT * FROM tiktok_oficial_sesiones WHERE sid_hash = %s AND creada >= %s", (_huella(sid), corte))
    if not f:
        return None
    cfg = _cfg()
    access, refresh = cifrado.descifrar(cfg, f["access_enc"]), cifrado.descifrar(cfg, f["refresh_enc"])
    if access is None:        # llave de cifrado cambiada: la sesion ya no sirve, hay que reconectar
        return None
    return {"huella": f["sid_hash"], "open_id": f["open_id"], "nombre": f["nombre"], "avatar": f["avatar"],
            "access": access, "refresh": refresh or "", "vence": float(f["vence"]), "creada": f["creada"]}


def _token(s):
    """Access token vigente (renueva con el refresh token si hace falta y guarda el nuevo en Postgres)."""
    if s["vence"] > time.time() + 60:
        return s["access"]
    cid, secreto = _cliente()
    r = _http("POST", API + "/oauth/token/", data={"client_key": cid, "client_secret": secreto,
                                                    "grant_type": "refresh_token", "refresh_token": s["refresh"]},
              headers={"Content-Type": "application/x-www-form-urlencoded"})
    j = r.json() if r.content else {}
    if r.status_code != 200 or not j.get("access_token"):
        raise RuntimeError("TikTok no renovo el acceso. Vuelve a conectar la cuenta.")
    s.update(access=j["access_token"], vence=time.time() + int(j.get("expires_in", 86400)),
             refresh=j.get("refresh_token") or s["refresh"])
    _guardar(s)
    return s["access"]


def _error_tiktok(r, defecto):
    try:
        e = (r.json() or {}).get("error") or {}
        if e.get("code") and e["code"] != "ok":
            return "TikTok: %s (%s)" % (e.get("message") or defecto, e["code"])
    except ValueError:
        pass
    return defecto


# --------------------------------------------------------------------------- login
def _ir_a_tiktok(datos_estado):
    """Redirige a la pantalla de permisos de TikTok. datos_estado va FIRMADO en el parametro state; su nonce tambien va en una cookie."""
    cid, _secreto = _cliente()
    url = AUTH_URL + "?" + urlencode({"client_key": cid, "scope": SCOPES, "response_type": "code",
                                      "redirect_uri": _redirect_uri(), "state": _firmador().dumps(datos_estado),
                                      "disable_auto_auth": 1})
    resp = redirect(url)
    resp.set_cookie(COOKIE_ESTADO, datos_estado["n"], max_age=600, httponly=True, secure=request.is_secure,
                    samesite="Lax", path="/api/tiktok/oauth")
    return resp


@bp.get("/api/tiktok/oauth/iniciar")
def iniciar():
    cid, secreto = _cliente()
    if not (cid and secreto):
        return _volver("no_configurado")
    return _ir_a_tiktok({"n": secrets.token_urlsafe(16)})


@bp.get("/api/tiktok/cuenta/iniciar")
def cuenta_iniciar():
    """Login Kit de la app real (/cuenta): conecta TikTok a UN grupo del usuario con sesion. Usa el mismo Redirect URI del portal;
    el state firmado lleva el usuario y el grupo."""
    destino = config.ruta_principal(_cfg())
    cid, secreto = _cliente()
    if not (cid and secreto):
        return _volver("no_configurado", destino)
    u = current_user()
    grupo_id = request.args.get("grupo", "")
    if not u or not grupo_id or not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"])):
        return _volver("grupo_invalido", destino)
    return _ir_a_tiktok({"n": secrets.token_urlsafe(16), "g": grupo_id, "u": u["id"]})


def _leer_estado():
    try:
        return _firmador().loads(request.args.get("state", ""), max_age=600)
    except BadSignature:
        return None


@bp.get(CALLBACK)
def retorno():
    d = _leer_estado()
    grupo_id = (d or {}).get("g")
    destino = config.ruta_principal(_cfg()) if grupo_id else None      # con grupo: vuelve a la app real; sin grupo: al publicador (demo)
    if request.args.get("error") or not request.args.get("code"):
        return _volver("cancelado", destino)
    if d is None or not secrets.compare_digest(str(d.get("n")), request.cookies.get(COOKIE_ESTADO, "")):
        return _volver("estado_invalido", destino)
    if grupo_id:
        # El grupo debe seguir siendo del usuario que inicio el login y esa misma persona debe tener la sesion abierta.
        u = current_user()
        if (not u or u["id"] != d.get("u")
                or not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"]))):
            return _volver("sesion_invalida", destino)
    cid, secreto = _cliente()
    try:
        r = _http("POST", API + "/oauth/token/", data={
            "client_key": cid, "client_secret": secreto, "code": request.args["code"],
            "grant_type": "authorization_code", "redirect_uri": _redirect_uri()},
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        tok = r.json() if r.content else {}
        if r.status_code != 200 or not tok.get("access_token"):
            print("[tiktok-oauth] token rechazado:", str(tok)[:200], flush=True)
            return _volver("tiktok_fallo", destino)
        if "video.publish" not in (tok.get("scope") or ""):
            return _volver("faltan_permisos", destino)
        u = _http("GET", API + "/user/info/", params={"fields": "open_id,display_name,avatar_url"},
                  headers={"Authorization": "Bearer " + tok["access_token"]})
        datos = (((u.json() or {}).get("data") or {}).get("user") or {}) if u.status_code == 200 else {}
    except (requests.RequestException, ValueError) as exc:
        print("[tiktok-oauth] fallo al conectar:", exc, flush=True)
        return _volver("tiktok_fallo", destino)
    cuenta = {"open_id": tok.get("open_id") or datos.get("open_id"),
              "nombre": datos.get("display_name") or "Cuenta de TikTok", "avatar": datos.get("avatar_url"),
              "access": tok["access_token"], "vence": time.time() + int(tok.get("expires_in", 86400)),
              "refresh": tok.get("refresh_token") or ""}
    if grupo_id:
        _guardar(dict(cuenta, grupo_id=grupo_id, usuario_id=d["u"]))
        return _volver("ok", destino)
    _limpiar()
    sid = secrets.token_urlsafe(24)
    _guardar(dict(cuenta, huella=_huella(sid)))
    resp = _volver()
    resp.set_cookie(COOKIE_SESION, sid, max_age=SESION_SEG, httponly=True, secure=request.is_secure,
                    samesite="Lax", path="/api/tiktok/oauth")
    return resp


@bp.get("/api/tiktok/oauth/estado")
def estado():
    cid, secreto = _cliente()
    s = _sesion()
    return jsonify({"configurado": bool(cid and secreto), "conectado": bool(s),
                    "nombre": s["nombre"] if s else None, "avatar": s["avatar"] if s else None})


@bp.post("/api/tiktok/oauth/desconectar")
def desconectar():
    """Borra la sesion (tokens incluidos) de Postgres y revoca el acceso en TikTok. Es lo que prometimos en el formulario del audit."""
    s = _sesion()
    sid = request.cookies.get(COOKIE_SESION, "")
    if sid:
        _db().run("DELETE FROM tiktok_oficial_sesiones WHERE sid_hash = %s", (_huella(sid),))
    if s:
        cid, secreto = _cliente()
        try:
            _http("POST", API + "/oauth/revoke/", data={"client_key": cid, "client_secret": secreto, "token": s["access"]}, timeout=10)
        except requests.RequestException:
            pass
    resp = jsonify({"conectado": False})
    resp.delete_cookie(COOKIE_SESION, path="/api/tiktok/oauth")
    return resp


@bp.get("/api/tiktok/cuenta/estado")
def cuenta_estado():
    """Estado de TikTok oficial en un grupo del usuario: solo nombre y foto, nunca tokens."""
    cid, secreto = _cliente()
    s = _cuenta_grupo(request.args.get("grupo", ""))
    return jsonify({"configurado": bool(cid and secreto), "conectado": bool(s),
                    "nombre": s["nombre"] if s else None, "avatar": s["avatar"] if s else None})


@bp.post("/api/tiktok/cuenta/desconectar")
def cuenta_desconectar():
    """Desconecta TikTok de un grupo: borra la fila (tokens incluidos) de Postgres y revoca el acceso en TikTok.
    Cumple lo escrito en el formulario del audit: los datos se borran cuando el creador desconecta su cuenta."""
    u = current_user()
    grupo_id = str((request.get_json(silent=True) or {}).get("grupo_id") or "")
    if not u or not grupo_id or not _db().uno("SELECT id FROM grupos WHERE id = %s AND usuario_id = %s", (grupo_id, u["id"])):
        return jsonify({"error": "Ese grupo no existe."}), 404
    s = _cuenta_grupo(grupo_id)
    _db().run("DELETE FROM tiktok_oficial_cuentas WHERE grupo_id = %s AND usuario_id = %s", (grupo_id, u["id"]))
    if s:
        cid, secreto = _cliente()
        try:
            _http("POST", API + "/oauth/revoke/", data={"client_key": cid, "client_secret": secreto, "token": s["access"]}, timeout=10)
        except requests.RequestException:
            pass
    return jsonify({"conectado": False})


# --------------------------------------------------------------------------- publicar (Direct Post)
PRIVACIDAD = {"publico": "PUBLIC_TO_EVERYONE", "amigos": "MUTUAL_FOLLOW_FRIENDS", "privado": "SELF_ONLY"}
PRIVACIDAD_INV = {v: k for k, v in PRIVACIDAD.items()}


def _b(v):
    return v is True or str(v).strip().lower() in ("1", "true", "si")


def _ajustes(d):
    """Arma post_info (Direct Post) con lo que la persona eligio en la pantalla Publicar."""
    privacidad = PRIVACIDAD.get(str(d.get("privacidad") or ""))
    if not privacidad:
        raise ValueError("Elige quien puede ver el video.")
    try:
        portada_ms = max(0, int(float(d.get("portada_seg") or 0) * 1000))
    except ValueError:
        portada_ms = 0
    info = {"title": str(d.get("descripcion") or "")[:2200], "privacy_level": privacidad,
            "disable_comment": not _b(d.get("comentarios")),
            "disable_duet": not _b(d.get("duo")),
            "disable_stitch": not _b(d.get("stitch")),
            "video_cover_timestamp_ms": portada_ms}
    if _b(d.get("comercial")):
        info["brand_organic_toggle"] = _b(d.get("marca_propia"))
        info["brand_content_toggle"] = _b(d.get("marca_tercero"))
    return info


def _creador(s):
    """Datos del creador que TikTok exige consultar antes de publicar (opciones de privacidad, permisos)."""
    r = _http("POST", API + "/post/publish/creator_info/query/",
              headers={"Authorization": "Bearer " + _token(s), "Content-Type": "application/json; charset=UTF-8"})
    j = r.json() if r.content else {}
    if r.status_code != 200 or not j.get("data"):
        print("[tiktok-oauth] creator_info fallo:", r.status_code, str(j)[:300], flush=True)
        raise ValueError(_error_tiktok(r, "TikTok no entrego los datos de la cuenta."))
    return j["data"]


def _esperar_resultado(s, publish_id):
    """Pregunta a TikTok como va la publicacion (hasta ~20 s). Devuelve (ok, mensaje)."""
    estado = ""
    for _ in range(8):
        try:
            r = _http("POST", API + "/post/publish/status/fetch/", timeout=15,
                      headers={"Authorization": "Bearer " + _token(s), "Content-Type": "application/json; charset=UTF-8"},
                      json={"publish_id": publish_id})
            d = ((r.json() or {}).get("data") or {}) if r.status_code == 200 else {}
        except (requests.RequestException, ValueError, RuntimeError):
            d = {}
        estado = d.get("status") or estado
        if estado == "PUBLISH_COMPLETE":
            return True, "Publicado en TikTok. Mientras la app no pase la auditoria de TikTok, el video queda en modo privado: solo tu lo ves."
        if estado == "FAILED":
            return False, "TikTok no pudo publicar el video (%s)." % (d.get("fail_reason") or "sin detalle")
        time.sleep(2.5)
    return True, "Video enviado. TikTok lo esta procesando y aparecera en tu perfil en unos minutos."


@bp.get("/api/tiktok/oauth/creador")
def creador():
    s = _sesion()
    if not s:
        return jsonify({"error": "Primero conecta tu cuenta de TikTok."}), 401
    try:
        d = _creador(s)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 401
    except ValueError as e:
        return jsonify({"error": str(e)}), 502
    except requests.RequestException:
        return jsonify({"error": "No pude comunicarme con TikTok. Intentalo de nuevo."}), 502
    return jsonify({"usuario": d.get("creator_nickname") or d.get("creator_username") or s["nombre"],
                    "privacidad": [PRIVACIDAD_INV[o] for o in (d.get("privacy_level_options") or []) if o in PRIVACIDAD_INV],
                    "comentarios_bloqueados": bool(d.get("comment_disabled")), "duo_bloqueado": bool(d.get("duet_disabled")),
                    "stitch_bloqueado": bool(d.get("stitch_disabled")), "max_seg": d.get("max_video_post_duration_sec")})


# --------------------------------------------------------------------------- publicar video
@bp.post("/api/tiktok/oauth/subir")
def subir():
    s = _sesion()
    if not s:
        return jsonify({"error": "Primero conecta tu cuenta de TikTok."}), 401
    f = request.files.get("video")
    if not f:
        return jsonify({"error": "Elige un video."}), 400
    datos = f.read(MAX_BYTES + 1)
    if not datos:
        return jsonify({"error": "El archivo esta vacio."}), 400
    if len(datos) > MAX_BYTES:
        return jsonify({"error": "En esta demo el video puede pesar hasta 50 MB."}), 413
    mime = f.mimetype if (f.mimetype or "").startswith("video/") else "video/mp4"
    try:
        ajustes = _ajustes(request.form)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return _enviar(s, len(datos), lambda a, b: datos[a:b], mime, ajustes)


def publicar_video(s, total, leer, mime, ajustes, duracion_seg=None):
    """Publica el video en TikTok (Direct Post). leer(ini, fin) devuelve esos bytes del video.
    Devuelve (publish_id, mensaje); si algo falla lanza TikTokError (estado = codigo HTTP que usan las rutas).
    La usan la pantalla Publicar (por _enviar) y el reloj de Muse."""
    partes = max(1, total // CHUNK)          # la ultima parte absorbe el resto, como pide TikTok
    tam_parte = total if partes == 1 else CHUNK
    try:
        # TikTok exige consultar al creador antes de publicar y respetar lo que devuelve (privacidad, comentarios, duo, stitch, duracion).
        try:
            creador = _creador(s)
        except ValueError as e:
            raise TikTokError(str(e), 502)
        opciones = creador.get("privacy_level_options") or []
        if opciones and ajustes["privacy_level"] not in opciones:
            raise TikTokError("TikTok no permite esa opcion de privacidad para esta cuenta. Elige otra.", 400)
        try:
            maximo = int(creador.get("max_video_post_duration_sec") or 0)
        except (TypeError, ValueError):
            maximo = 0
        if duracion_seg and maximo and duracion_seg > maximo:
            raise TikTokError("El video dura %d s y esta cuenta de TikTok permite hasta %d s." % (round(duracion_seg), maximo), 400)
        ajustes = dict(ajustes)
        for bloqueado, campo in (("comment_disabled", "disable_comment"), ("duet_disabled", "disable_duet"), ("stitch_disabled", "disable_stitch")):
            if creador.get(bloqueado):
                ajustes[campo] = True
        r = _http("POST", API + "/post/publish/video/init/",
                  headers={"Authorization": "Bearer " + _token(s), "Content-Type": "application/json; charset=UTF-8"},
                  json={"post_info": ajustes,
                        "source_info": {"source": "FILE_UPLOAD", "video_size": total,
                                        "chunk_size": tam_parte, "total_chunk_count": partes}})
        j = r.json() if r.content else {}
        info = j.get("data") or {}
        if r.status_code != 200 or not info.get("upload_url"):
            print("[tiktok-oauth] init fallo:", r.status_code, str(j)[:300], flush=True)
            raise TikTokError(_error_tiktok(r, "TikTok no acepto iniciar la subida."), 502)
        for i in range(partes):
            ini = i * tam_parte
            fin = total if i == partes - 1 else ini + tam_parte
            p = _http("PUT", info["upload_url"], data=leer(ini, fin), timeout=120,
                      headers={"Content-Type": mime, "Content-Length": str(fin - ini),
                               "Content-Range": "bytes %d-%d/%d" % (ini, fin - 1, total)})
            if p.status_code not in (200, 201, 206):
                print("[tiktok-oauth] parte %d fallo: %s %s" % (i, p.status_code, p.text[:200]), flush=True)
                raise TikTokError("TikTok no recibio el video (parte %d)." % (i + 1), 502)
    except RuntimeError as e:
        raise TikTokError(str(e), 401, reautorizar=True)
    except (requests.RequestException, ValueError):
        raise TikTokError("No pude comunicarme con TikTok. Intentalo de nuevo.", 502)
    ok, mensaje = _esperar_resultado(s, info.get("publish_id"))
    if not ok:
        raise TikTokError(mensaje, 502)
    return info.get("publish_id"), mensaje


def _enviar(s, total, leer, mime, ajustes):
    """Publica el video en TikTok (Direct Post) y responde a la pagina Publicar."""
    try:
        publish_id, mensaje = publicar_video(s, total, leer, mime, ajustes)
    except TikTokError as e:
        return jsonify({"error": str(e)}), e.estado
    return jsonify({"ok": True, "publish_id": publish_id, "mensaje": mensaje})


@bp.post("/api/tiktok/oauth/subir-drive")
def subir_drive():
    """Baja un video del Drive del grupo (solo con sesion real y grupo propio) y lo sube a TikTok como borrador."""
    s = _sesion()
    if not s:
        return jsonify({"error": "Primero conecta tu cuenta de TikTok."}), 401
    from . import tiktok_publicar as tp
    j = request.get_json(silent=True) or {}
    grupo_id, archivo_id = str(j.get("grupo_id") or ""), str(j.get("archivo_id") or "")
    if not (grupo_id and archivo_id) or not tp._grupo_mio(grupo_id):
        return jsonify({"error": "No encontre ese video en tu Drive."}), 404
    try:
        ajustes = _ajustes(j)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    with tempfile.TemporaryDirectory() as tmp:
        try:
            ruta, _nombre = tp._bajar(current_app, grupo_id, archivo_id, tmp)
        except tp.BPError as e:
            return jsonify({"error": str(e)}), 400
        mime = "video/quicktime" if ruta.suffix.lower() == ".mov" else "video/mp4"
        with open(ruta, "rb") as fh:
            def leer(ini, fin):
                fh.seek(ini)
                return fh.read(fin - ini)
            return _enviar(s, ruta.stat().st_size, leer, mime, ajustes)
