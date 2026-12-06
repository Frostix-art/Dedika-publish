"""TikTok oficial (Login Kit + Content Posting API / Direct Post): una cuenta de TikTok por grupo de la app real (/cuenta).

Reglas de seguridad de este modulo:
- La cuenta de cada grupo vive en Postgres (tabla tiktok_oficial_cuentas), con access y refresh token CIFRADOS, y solo se entrega al
  usuario dueño del grupo. Al desconectar, la fila se borra y el token se revoca en TikTok.
- Credenciales: si estan TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET (produccion) se usan esas; si no, las de Sandbox
  (TIKTOK_SANDBOX_CLIENT_KEY / TIKTOK_SANDBOX_CLIENT_SECRET), que solo funcionan con cuentas de prueba. Si no hay ninguna, responde "no configurado".
- Publica con Direct Post (scope video.publish). Antes de publicar se consultan las opciones del creador (creator_info) y se respetan.
- Los tokens nunca salen del servidor.
- Rutas: /api/tiktok/cuenta/{iniciar,estado,desconectar,creador,subir,subir-drive}. Todas piden sesion de la app.
  /api/tiktok/oauth/callback es el Redirect URI guardado en el portal de TikTok (no se puede renombrar sin cambiarlo alla).
- cuenta_de_grupo() y publicar_video() no necesitan una peticion: tambien las usa el reloj de Muse Publish (app/muse_publish.py).
"""
import secrets
import tempfile
import time
from urllib.parse import urlencode

import requests
from flask import Blueprint, current_app, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import cifrado, config
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("tiktok_oficial", __name__)

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
CALLBACK = "/api/tiktok/oauth/callback"
SCOPES = "user.info.basic,video.publish"
COOKIE_ESTADO = "dk_tt_estado"
MAX_BYTES = 50 * 1024 * 1024          # tope del video subido desde el navegador (va en memoria); desde Drive el tope es VIDEO_MAX_MB
CHUNK = 10 * 1024 * 1024              # TikTok: partes de 5 a 64 MB (la ultima puede ser mayor)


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
    """Regresa a la app real (/cuenta) con el resultado del login en la URL (?tiktok=ok o el motivo del fallo)."""
    resp = redirect((destino or config.ruta_principal(current_app.config["DK"])) + "?tiktok=" + (motivo or "ok"))
    resp.delete_cookie(COOKIE_ESTADO, path="/api/tiktok/oauth")
    return resp


def _db():
    return current_app.config["DB"]


def _guardar(s):
    """Crea o actualiza la cuenta de TikTok de un grupo en Postgres con los tokens cifrados."""
    cfg = _cfg()
    access_enc, refresh_enc = cifrado.cifrar(cfg, s["access"]), cifrado.cifrar(cfg, s.get("refresh") or "")
    _db().run(
        "INSERT INTO tiktok_oficial_cuentas (grupo_id, usuario_id, open_id, nombre, avatar, access_enc, refresh_enc, vence, conectado) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (grupo_id) DO UPDATE SET usuario_id = excluded.usuario_id, open_id = excluded.open_id, nombre = excluded.nombre, "
        "avatar = excluded.avatar, access_enc = excluded.access_enc, refresh_enc = excluded.refresh_enc, vence = excluded.vence, "
        "conectado = excluded.conectado",
        (s["grupo_id"], s["usuario_id"], s.get("open_id"), s.get("nombre"), s.get("avatar"), access_enc, refresh_enc,
         str(s["vence"]), s.get("conectado") or ahora()))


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
    destino = config.ruta_principal(_cfg())
    if request.args.get("error") or not request.args.get("code"):
        return _volver("cancelado", destino)
    if d is None or not grupo_id or not secrets.compare_digest(str(d.get("n")), request.cookies.get(COOKIE_ESTADO, "")):
        return _volver("estado_invalido", destino)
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
    if cuenta["open_id"] and _db().uno("SELECT 1 AS hay FROM tiktok_oficial_cuentas WHERE open_id = %s AND grupo_id <> %s AND usuario_id <> %s",
                                       (cuenta["open_id"], grupo_id, d["u"])):
        return _volver("cuenta_otro_usuario", destino)   # la cuenta ya es de OTRO usuario
    if cuenta["open_id"] and _db().uno("SELECT 1 AS hay FROM tiktok_oficial_cuentas WHERE open_id = %s AND grupo_id <> %s",
                                       (cuenta["open_id"], grupo_id)):
        return _volver("cuenta_repetida", destino)   # una misma cuenta de TikTok solo puede estar en un grupo
    _guardar(dict(cuenta, grupo_id=grupo_id, usuario_id=d["u"]))
    return _volver("ok", destino)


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
    _db().run("DELETE FROM tiktok_oficial_posts WHERE grupo_id = %s", (grupo_id,))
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
            return True, "Publicado en TikTok."
        if estado == "FAILED":
            return False, "TikTok no pudo publicar el video (%s)." % (d.get("fail_reason") or "sin detalle")
        time.sleep(2.5)
    return True, "Video enviado. TikTok lo esta procesando y aparecera en tu perfil en unos minutos."


def consultar_estado(s, publish_id):
    """Una consulta del estado de una publicacion (data de status/fetch). Lanza TikTokError si TikTok no contesta bien."""
    try:
        r = _http("POST", API + "/post/publish/status/fetch/", timeout=15,
                  headers={"Authorization": "Bearer " + _token(s), "Content-Type": "application/json; charset=UTF-8"},
                  json={"publish_id": publish_id})
        j = r.json() if r.content else {}
    except RuntimeError as e:
        raise TikTokError(str(e), 401, reautorizar=True)
    except (requests.RequestException, ValueError):
        raise TikTokError("No pude comunicarme con TikTok. Intentalo de nuevo.", 502)
    if r.status_code != 200 or not j.get("data"):
        raise TikTokError(_error_tiktok(r, "TikTok no entrego el estado de la publicacion."), 502)
    return j["data"]


# --------------------------------------------------------------------------- registro de lo publicado
# Anotar nunca debe romper una publicacion que ya salio: por eso cada escritura traga sus errores.
def _registrar(s, publish_id):
    from . import tiktok_publicar as tp     # perezoso: tiktok_publicar importa este modulo
    try:
        _db().run("INSERT INTO tiktok_oficial_posts (id, grupo_id, open_id, publish_id, programada_para, estado, creada) "
                  "VALUES (%s, %s, %s, %s, %s, 'procesando', %s)",
                  (nuevo_id(), s["grupo_id"], s.get("open_id") or "", publish_id, tp._iso(tp._now(_cfg())), ahora()))
    except Exception as exc:
        print("[tiktok-oauth] no pude anotar la publicacion:", exc, flush=True)


def guardar_estado(publish_id, estado=None, mensaje=None, video_id=None, archivo_id=None, archivo=None):
    """Completa lo anotado de una publicacion (solo los datos que se pasen)."""
    campos = {k: v for k, v in (("estado", estado), ("mensaje", mensaje), ("video_id", video_id),
                                ("archivo_id", archivo_id), ("archivo", archivo)) if v is not None}
    if not publish_id or not campos:
        return
    try:
        _db().run("UPDATE tiktok_oficial_posts SET %s WHERE publish_id = %%s" % ", ".join("%s = %%s" % k for k in campos),
                  tuple(campos.values()) + (publish_id,))
    except Exception as exc:
        print("[tiktok-oauth] no pude actualizar la publicacion:", exc, flush=True)


def id_propio(publish_id):
    """Id propio (el de nuestra tabla) de una publicacion anotada; None si no esta anotada. Es el que recibe el agente."""
    if not publish_id:
        return None
    try:
        f = _db().uno("SELECT id FROM tiktok_oficial_posts WHERE publish_id = %s", (publish_id,))
    except Exception as exc:
        print("[tiktok-oauth] no pude leer el id propio:", exc, flush=True)
        return None
    return f["id"] if f else None


def revisar_pendientes(app, dias=3, tope=50, incluir_viejas=True):
    """Reloj: pregunta a TikTok por lo anotado como 'procesando' (de los ultimos dias) y guarda el estado SOLO cuando TikTok avisa
    que ya salio (PUBLISH_COMPLETE, con el id del video si lo da) o que fallo. Mientras siga en proceso no se toca nada.
    Las de mas de 1 hora solo se revisan si incluir_viejas (el reloj lo activa cada ~16 min) para gastar menos llamadas."""
    from datetime import datetime, timedelta, timezone
    formato = "%Y-%m-%dT%H:%M:%SZ"
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).strftime(formato)
    reciente = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime(formato)
    with app.app_context():
        db = app.config["DB"]
        sql = "SELECT * FROM tiktok_oficial_posts WHERE estado = 'procesando' AND creada >= %s"
        parametros = [desde]
        if not incluir_viejas:
            sql += " AND creada >= %s"
            parametros.append(reciente)
        for fila in db.run(sql + " ORDER BY creada LIMIT %s", tuple(parametros) + (tope,)):
            try:
                dueno = db.uno("SELECT usuario_id FROM tiktok_oficial_cuentas WHERE grupo_id = %s AND open_id = %s",
                               (fila["grupo_id"], fila["open_id"]))
                cuenta = cuenta_de_grupo(fila["grupo_id"], dueno["usuario_id"]) if dueno else None
                if not cuenta:
                    continue
                d = consultar_estado(cuenta, fila["publish_id"])
                real = {"PUBLISH_COMPLETE": "publicado", "FAILED": "fallido"}.get(str(d.get("status") or ""))
                if not real:
                    continue
                ids = d.get("publicaly_available_post_id") or d.get("publicly_available_post_id") or []      # TikTok lo escribe asi
                guardar_estado(fila["publish_id"], real,
                               "Publicado en TikTok." if real == "publicado" else "TikTok no pudo publicar el video (%s)." % (d.get("fail_reason") or "sin detalle"),
                               video_id=str(ids[0]) if ids else None)
            except Exception as exc:  # noqa: BLE001
                print("[tiktok-oauth] no pude revisar %s: %s" % (fila.get("publish_id"), exc), flush=True)


def iniciar(app):
    """Arranca el reloj en un hilo: cada 2 minutos las publicaciones de la ultima hora y cada ~16 minutos las mas viejas
    (hasta 3 dias). Solo lo llama create_app en produccion."""
    import threading

    def bucle():
        vuelta = 0
        while True:
            try:
                revisar_pendientes(app, incluir_viejas=(vuelta % 8 == 0))
            except Exception as exc:  # noqa: BLE001
                print("[tiktok-oauth] error del reloj de estado:", exc, flush=True)
            vuelta += 1
            time.sleep(120)
    threading.Thread(target=bucle, daemon=True).start()


@bp.get("/api/tiktok/cuenta/creador")
def creador():
    """Opciones que TikTok permite a esta cuenta (privacidad, comentarios, duo, stitch, duracion): la pantalla Publicar las respeta."""
    s = _cuenta_grupo(request.args.get("grupo", ""))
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
@bp.post("/api/tiktok/cuenta/subir")
def subir():
    """Publica un video elegido en el equipo de la persona (hasta 50 MB; los mas grandes van por Drive)."""
    s = _cuenta_grupo(request.form.get("grupo_id", ""))
    if not s:
        return jsonify({"error": "Primero conecta tu cuenta de TikTok."}), 401
    f = request.files.get("video")
    if not f:
        return jsonify({"error": "Elige un video."}), 400
    datos = f.read(MAX_BYTES + 1)
    if not datos:
        return jsonify({"error": "El archivo esta vacio."}), 400
    if len(datos) > MAX_BYTES:
        return jsonify({"error": "Desde el equipo el video puede pesar hasta 50 MB. Para uno mas grande, subelo a tu Drive."}), 413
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
    if info.get("publish_id"):
        _registrar(s, info["publish_id"])
    ok, mensaje = _esperar_resultado(s, info.get("publish_id"))
    estado = "fallido" if not ok else ("publicado" if mensaje == "Publicado en TikTok." else "procesando")
    guardar_estado(info.get("publish_id"), estado, mensaje)
    if not ok:
        raise TikTokError(mensaje, 502)
    return info.get("publish_id"), mensaje


def _enviar(s, total, leer, mime, ajustes, archivo_id=None, archivo=None):
    """Publica el video en TikTok (Direct Post) y responde a la pagina Publicar."""
    try:
        publish_id, mensaje = publicar_video(s, total, leer, mime, ajustes)
    except TikTokError as e:
        return jsonify({"error": str(e)}), e.estado
    guardar_estado(publish_id, archivo_id=archivo_id, archivo=archivo)
    return jsonify({"ok": True, "publish_id": publish_id, "mensaje": mensaje})


@bp.post("/api/tiktok/cuenta/subir-drive")
def subir_drive():
    """Baja un video del Drive del grupo (grupo propio, con la cuenta de TikTok de ese grupo) y lo publica en TikTok."""
    from . import tiktok_publicar as tp
    j = request.get_json(silent=True) or {}
    grupo_id, archivo_id = str(j.get("grupo_id") or ""), str(j.get("archivo_id") or "")
    s = _cuenta_grupo(grupo_id)
    if not s:
        return jsonify({"error": "Primero conecta tu cuenta de TikTok."}), 401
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
            return _enviar(s, ruta.stat().st_size, leer, mime, ajustes, archivo_id, _nombre)
