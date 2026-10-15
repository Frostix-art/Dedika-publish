"""TikTok por BulkPublish (reemplaza el login por redireccion).

Modelo: una API key de BulkPublish = una cuenta de TikTok = un channel. Se conecta pegando la key.
Reglas del proyecto:
- La programacion SIEMPRE es local: se guarda en la base y a la hora se jala el archivo, se sube y se
  publica como una publicacion normal. Nunca se usa status="scheduled" de BulkPublish.
- Maximo UNA publicacion por cuenta por dia (el dia se cuenta en hora de Juarez).
- Si la app estaba apagada a la hora (mas alla de la tolerancia) NO se publica sola: queda 'vencido'.
- Nunca se reintenta solo: un reintento podria duplicar el video en TikTok.
Las API keys se guardan con crypto_tokens (cifradas si hay ENCRYPTION_KEY).
"""
import hashlib
import mimetypes
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from flask import Blueprint, jsonify, request

import crypto_tokens
import process_lock
import registro_videos as reg

bp = Blueprint("tiktok_bp", __name__)
BASE = "https://app.bulkpublish.com"
MAX_UPLOAD = 100 * 1024 * 1024          # POST /api/media simple: hasta 100 MB
CAPTION_MAX = 2200
PRIVACIES = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
OCUPAN_DIA = ("programado", "subiendo", "publicando", "publicado", "sin_confirmar")
_ctx = {}
_claim = threading.Lock()   # evita que dos hilos tomen la misma publicacion o llenen el mismo dia


# ---------------------------------------------------------------- tiempo
def _tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(os.environ.get("APP_TZ") or "America/Ciudad_Juarez")
    except Exception:  # noqa: BLE001  (sin tzdata: se usa el reloj del servidor)
        return None


def _now():
    """Ahora, como fecha SIN zona, en hora de Juarez (o la del servidor si no hay tzdata)."""
    tz = _tz()
    return datetime.now(tz).replace(tzinfo=None) if tz else datetime.now()


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _parse_cuando(valor):
    """ISO local (sin zona = hora de Juarez) -> datetime sin zona. Con zona se convierte a Juarez."""
    dt = datetime.fromisoformat(str(valor))
    if dt.tzinfo is not None:
        tz = _tz()
        dt = dt.astimezone(tz).replace(tzinfo=None) if tz else dt.astimezone().replace(tzinfo=None)
    return dt


def late_grace_minutes():
    try:
        return max(1, int(os.environ.get("TIKTOK_LATE_GRACE_MINUTES") or 30))
    except ValueError:
        return 30


# ---------------------------------------------------------------- base de datos
def init(app, get_db, base_dir=None):
    _ctx.update(get_db=get_db, base_dir=Path(base_dir) if base_dir else Path(__file__).resolve().parent)
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS tiktok_bp_cuentas (
        id INTEGER PRIMARY KEY AUTOINCREMENT, clave TEXT, nombre TEXT, api_key TEXT, key_hash TEXT,
        channel_id INTEGER, usuario TEXT, activa INTEGER DEFAULT 1, creada TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS tiktok_bp_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, cuenta_id INTEGER, clave TEXT, archivo TEXT, caption TEXT,
        privacy TEXT, programada_para TEXT, dia TEXT, estado TEXT, mensaje TEXT, bp_post_id TEXT, url TEXT,
        creada TEXT, publicada TEXT)""")
    # Si la app se cerro a mitad de una subida: sin post en BulkPublish -> fallido; con post -> se vuelve a consultar.
    conn.execute("UPDATE tiktok_bp_posts SET estado='fallido', mensaje='Se interrumpio al cerrar la app.' "
                 "WHERE estado='subiendo' AND (bp_post_id IS NULL OR bp_post_id='')")
    conn.execute("UPDATE tiktok_bp_posts SET estado='publicando' WHERE estado='subiendo'")
    conn.commit()
    conn.close()
    app.register_blueprint(bp)
    threading.Thread(target=_loop, daemon=True).start()


def _cuenta(conn, cuenta_id):
    return conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE id=?", (cuenta_id,)).fetchone()


def cuenta_de_pagina(clave):
    """Cuenta activa de TikTok enlazada a una pagina del registro (o None)."""
    conn = _ctx["get_db"]()
    try:
        c = conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE clave=? AND activa=1 ORDER BY id LIMIT 1",
                         (clave,)).fetchone()
        if c:
            return c
        # Respaldo: la misma pagina puede estar registrada dos veces con claves distintas pero igual nombre;
        # la cuenta enlazada a esa gemela tambien es de esta pagina.
        paginas = reg.cargar_paginas()
        mio = reg.slug((paginas.get(clave) or {}).get("nombre", ""))
        if not mio or mio == "video":  # slug("") devuelve "video"
            return None
        for r in conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE activa=1 AND clave IS NOT NULL AND clave<>'' ORDER BY id").fetchall():
            if reg.slug((paginas.get(r["clave"]) or {}).get("nombre", "")) == mio:
                return r
        return None
    finally:
        conn.close()


def cuentas_sin_pagina():
    """Cuentas activas de BulkPublish conectadas pero sin pagina enlazada (Gema no puede publicar con ellas)."""
    conn = _ctx["get_db"]()
    try:
        return conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE activa=1 AND (clave IS NULL OR clave='') ORDER BY id").fetchall()
    finally:
        conn.close()


def _usadas_dia(conn, cuenta_id, dia, excluir=None):
    marcas = ",".join("?" * len(OCUPAN_DIA))
    sql = "SELECT id FROM tiktok_bp_posts WHERE cuenta_id=? AND dia=? AND estado IN (%s)" % marcas
    args = [cuenta_id, dia] + list(OCUPAN_DIA)
    return [r["id"] for r in conn.execute(sql, args).fetchall() if r["id"] != excluir]


def estado_dia(cuenta_id, dia=None):
    """Para Gema: {'libre': bool, 'dia': 'YYYY-MM-DD', 'usadas': n}."""
    dia = dia or _now().strftime("%Y-%m-%d")
    conn = _ctx["get_db"]()
    try:
        n = len(_usadas_dia(conn, cuenta_id, dia))
    finally:
        conn.close()
    return {"libre": n == 0, "dia": dia, "usadas": n}


def dias_ocupados(cuenta_id):
    """Para Gema: dias (YYYY-MM-DD, desde hoy) en que la cuenta ya tiene su publicacion del dia."""
    hoy = _now().strftime("%Y-%m-%d")
    marcas = ",".join("?" * len(OCUPAN_DIA))
    conn = _ctx["get_db"]()
    try:
        rows = conn.execute("SELECT DISTINCT dia FROM tiktok_bp_posts WHERE cuenta_id=? AND dia>=? AND estado IN (%s) "
                            "ORDER BY dia" % marcas, [cuenta_id, hoy] + list(OCUPAN_DIA)).fetchall()
    finally:
        conn.close()
    return [r["dia"] for r in rows]


# ---------------------------------------------------------------- BulkPublish
class BPError(RuntimeError):
    def __init__(self, msg, ambiguo=False):
        super().__init__(msg)
        self.ambiguo = ambiguo  # True si no sabemos si la peticion llego (corte de red): NO dar por fallido


def _explicar(status, code, msg):
    if status == 401:
        return "La API key no es valida o fue revocada en BulkPublish."
    if code == "CHANNEL_INACTIVE":
        return "La cuenta de TikTok esta desconectada en BulkPublish: reconectala alli."
    if code in ("PLATFORM_DISABLED", "FEATURE_DISABLED"):
        return "TikTok no esta disponible en el plan o esta en pausa en BulkPublish (%s)." % code
    if code == "APPROVAL_REQUIRED":
        return "Esa key es de un colaborador y no puede publicar directo: usa una key de owner o admin."
    if status == 422:
        return "BulkPublish rechazo la publicacion (cuota excedida o datos invalidos): %s" % (msg or code)
    if status == 429:
        return "BulkPublish pide esperar (limite de peticiones)."
    return "BulkPublish respondio %s: %s" % (status, msg or code or "sin detalle")


def _bp(key, metodo, ruta, **kw):
    kw.setdefault("timeout", 60)
    try:
        r = requests.request(metodo, BASE + ruta, headers={"Authorization": "Bearer " + key}, **kw)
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


def _canal_tiktok(key):
    j = _bp(key, "GET", "/api/channels")
    chs = j.get("channels") or j.get("data") or []
    tt = [c for c in chs if str(c.get("platform", "")).lower() == "tiktok"]
    if not tt:
        raise BPError("Esa key no tiene ninguna cuenta de TikTok conectada en BulkPublish.")
    c = tt[0]
    usuario = c.get("username") or c.get("name") or c.get("displayName") or c.get("accountName") or ""
    return c["id"], str(usuario), len(tt)


def _resolver_archivo(clave, archivo):
    """Ruta local del video: en la PC la carpeta de la pagina; en la nube se baja de Drive."""
    objetivo = " ".join(str(archivo or "").lower().split())
    nube = bool(os.environ.get("DATABASE_URL", "").strip())
    for d in reg.listar(clave):
        nombre = d.get("archivo") or ""
        if " ".join(nombre.lower().split()) != objetivo:
            continue
        local = Path(reg.RAIZ) / reg.VIDEOS / clave / nombre
        if not nube and local.is_file():
            return local
        if d.get("drive_id"):
            import drive_storage
            return Path(drive_storage.ensure_local(d["drive_id"], nombre))
        break
    raise BPError("No encontre el archivo «%s» en la pagina %s." % (archivo, clave))


def _set(post_id, **kw):
    conn = _ctx["get_db"]()
    try:
        conn.execute("UPDATE tiktok_bp_posts SET %s WHERE id=?" % ", ".join(k + "=?" for k in kw),
                     list(kw.values()) + [post_id])
        conn.commit()
    finally:
        conn.close()


def _registrar(clave, archivo, estado, **kw):
    try:
        reg.marcar(clave, "tiktok", estado, archivo=archivo, via="bulkpublish", **kw)
    except Exception:  # noqa: BLE001
        pass


def _consultar(key, bp_id):
    j = _bp(key, "GET", "/api/posts/%s" % bp_id)
    post = j.get("post") if isinstance(j.get("post"), dict) else j
    pps = post.get("postPlatforms") or []
    pp = pps[0] if pps else {}
    return (str(pp.get("status") or post.get("status") or "").lower(),
            pp.get("platformUrl") or "", pp.get("errorMessage") or "")


def _aplicar_resultado(p, estado_bp, url, error):
    """True si ya es definitivo. published / failed / unconfirmed son finales; lo demas sigue en curso."""
    if estado_bp == "published":
        _set(p["id"], estado="publicado", url=url, publicada=_iso(_now()), mensaje="Publicado en TikTok.")
        _registrar(p["clave"], p["archivo"], "publicado", fecha=_iso(_now())[:16])
        return True
    if estado_bp in ("failed", "error"):
        msg = error or "TikTok no acepto el video."
        _set(p["id"], estado="fallido", mensaje=msg[:300])
        _registrar(p["clave"], p["archivo"], "fallido", error=msg[:200])
        return True
    if estado_bp == "unconfirmed":
        _set(p["id"], estado="sin_confirmar",
             mensaje="BulkPublish no pudo confirmar si salio. Revisa TikTok antes de reintentar (podria duplicarse).")
        return True
    return False


def _publicar(post_id):
    """Sube el archivo, crea el post y lo publica. Corre en el hilo del bucle o en uno aparte."""
    conn = _ctx["get_db"]()
    try:
        p = conn.execute("SELECT * FROM tiktok_bp_posts WHERE id=?", (post_id,)).fetchone()
        c = _cuenta(conn, p["cuenta_id"]) if p else None
    finally:
        conn.close()
    if not p or not c:
        return
    bp_id = p["bp_post_id"]
    try:
        key = crypto_tokens.decrypt(c["api_key"])
        if not bp_id:
            ruta = _resolver_archivo(p["clave"], p["archivo"])
            tam = ruta.stat().st_size
            if tam < 1024:
                raise BPError("El archivo esta vacio o danado.")
            if tam > MAX_UPLOAD:
                raise BPError("El video pesa %d MB; la subida simple de BulkPublish llega a 100 MB." % (tam // 1048576))
            mime = mimetypes.guess_type(ruta.name)[0] or "video/mp4"
            with open(ruta, "rb") as f:
                media = _bp(key, "POST", "/api/media", files={"file": (ruta.name, f, mime)}, timeout=900)
            media_id = (media.get("file") or {}).get("id") or media.get("id")
            if not media_id:
                raise BPError("BulkPublish no devolvio el id del video subido.")
            cuerpo = {"content": (p["caption"] or "")[:CAPTION_MAX],
                      "channels": [{"channelId": c["channel_id"], "platform": "tiktok"}],
                      "mediaFiles": [media_id], "status": "draft",
                      "postTypeOverrides": {"tiktok": "video"},
                      "platformSpecific": {"tiktok": {"privacyLevel": p["privacy"] or PRIVACIES[0]}}}
            post = _bp(key, "POST", "/api/posts", json=cuerpo)
            bp_id = post.get("id") or (post.get("post") or {}).get("id")
            if not bp_id:
                raise BPError("BulkPublish no devolvio el id del post.")
            _set(post_id, bp_post_id=str(bp_id), estado="publicando", mensaje="Publicando en TikTok...")
            _bp(key, "POST", "/api/posts/%s/publish" % bp_id)
        for _ in range(18):  # hasta ~3 min; si sigue en curso lo retoma el bucle
            time.sleep(10)
            est, url, err = _consultar(key, bp_id)
            if _aplicar_resultado(p, est, url, err):
                return
    except BPError as exc:
        if exc.ambiguo and bp_id:
            _set(post_id, estado="publicando", mensaje="Sin respuesta de BulkPublish; se vuelve a consultar.")
        elif exc.ambiguo:
            _set(post_id, estado="sin_confirmar",
                 mensaje="Se corto la conexion al enviar: revisa TikTok antes de reintentar (podria haber salido).")
        else:
            _set(post_id, estado="fallido", mensaje=str(exc)[:300])
            _registrar(p["clave"], p["archivo"], "fallido", error=str(exc)[:200])
    except Exception as exc:  # noqa: BLE001
        _set(post_id, estado="fallido", mensaje=("Error: %s" % exc)[:300])
        _registrar(p["clave"], p["archivo"], "fallido", error=str(exc)[:200])


# ---------------------------------------------------------------- programar / bucle
def _tomar(post_id):
    """Marca la publicacion como 'subiendo' (una sola vez, aunque dos hilos lo intenten)."""
    with _claim:
        conn = _ctx["get_db"]()
        try:
            r = conn.execute("SELECT estado, bp_post_id FROM tiktok_bp_posts WHERE id=?", (post_id,)).fetchone()
            if not r or r["estado"] not in ("programado", "vencido", "fallido") or r["bp_post_id"]:
                return False
            conn.execute("UPDATE tiktok_bp_posts SET estado='subiendo', mensaje='Subiendo a BulkPublish...' WHERE id=?",
                         (post_id,))
            conn.commit()
            return True
        finally:
            conn.close()


def programar(cuenta_id, archivo, caption="", privacy=None, cuando=None, forzar=False):
    """Guarda una publicacion LOCAL. cuando=None -> se publica ya. Devuelve (id, error).
    forzar=True (el usuario pidio reintentar): se salta el limite de una por dia y el aviso de video repetido."""
    privacy = privacy if privacy in PRIVACIES else PRIVACIES[0]
    ahora = _now()
    if cuando:
        try:
            dt = _parse_cuando(cuando)
        except (TypeError, ValueError):
            return None, "La fecha de programacion no es valida."
        if dt < ahora + timedelta(minutes=2):
            return None, "La hora ya paso o esta a menos de 2 minutos."
    else:
        dt = ahora
    dia = dt.strftime("%Y-%m-%d")
    with _claim:
        conn = _ctx["get_db"]()
        try:
            c = _cuenta(conn, cuenta_id)
            if not c or not c["activa"]:
                return None, "Esa cuenta de TikTok no esta conectada."
            if not forzar and _usadas_dia(conn, cuenta_id, dia):
                return None, "La cuenta ya tiene una publicacion el %s (solo se permite una por dia)." % dia
            marcas = ",".join("?" * len(OCUPAN_DIA))
            if not forzar and conn.execute("SELECT id FROM tiktok_bp_posts WHERE cuenta_id=? AND archivo=? AND estado IN (%s)" % marcas,
                                           [cuenta_id, archivo] + list(OCUPAN_DIA)).fetchone():
                return None, "«%s» ya salio o ya esta programado en esa cuenta de TikTok." % archivo
            cur = conn.execute(
                "INSERT INTO tiktok_bp_posts (cuenta_id, clave, archivo, caption, privacy, programada_para, dia, estado, "
                "mensaje, creada) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (cuenta_id, c["clave"], archivo, (caption or "")[:CAPTION_MAX], privacy, _iso(dt), dia, "programado",
                 "Programado en la app para %s." % _iso(dt).replace("T", " ")[:16], _iso(ahora)))
            conn.commit()
            pid, clave = cur.lastrowid, c["clave"]
        finally:
            conn.close()
    if cuando:
        _registrar(clave, archivo, "programado", fecha=_iso(dt)[:16])
    elif _tomar(pid):
        threading.Thread(target=_publicar, args=(pid,), daemon=True).start()
    return pid, None


def programada_para(cuenta_id, archivo):
    """Hora (texto) de la publicacion que este video tiene programada en la cuenta, o None."""
    conn = _ctx["get_db"]()
    try:
        r = conn.execute("SELECT programada_para FROM tiktok_bp_posts WHERE cuenta_id=? AND archivo=? "
                         "AND estado IN ('programado','vencido') ORDER BY id DESC", (cuenta_id, archivo)).fetchone()
    finally:
        conn.close()
    return str(r["programada_para"]).replace("T", " ")[:16] if r and r["programada_para"] else None


def cancelar_programadas(cuenta_id, archivo):
    """El usuario volvio a pedir un video que ya estaba programado en esta cuenta: esa programacion se cancela
    para que la nueva la REEMPLACE (sin duplicar). Devuelve cuantas cancelo."""
    with _claim:
        conn = _ctx["get_db"]()
        try:
            filas = conn.execute("SELECT id, clave FROM tiktok_bp_posts WHERE cuenta_id=? AND archivo=? "
                                 "AND estado IN ('programado','vencido')", (cuenta_id, archivo)).fetchall()
            for r in filas:
                conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='Reemplazado por una nueva "
                             "publicacion.' WHERE id=?", (r["id"],))
            conn.commit()
        finally:
            conn.close()
    if filas:
        _registrar(filas[0]["clave"], archivo, "pendiente")
    return len(filas)


_visto = {}  # id -> (primera vez que se vio 'publicando', ultima consulta)


def _revisar(p):
    """Vuelve a preguntar a BulkPublish por una publicacion que quedo 'publicando'."""
    ahora = time.time()
    primera, ultima = _visto.get(p["id"], (ahora, 0))
    _visto[p["id"]] = (primera, ultima)
    if ahora - ultima < 120:
        return
    _visto[p["id"]] = (primera, ahora)
    conn = _ctx["get_db"]()
    try:
        c = _cuenta(conn, p["cuenta_id"])
    finally:
        conn.close()
    try:
        est, url, err = _consultar(crypto_tokens.decrypt(c["api_key"]), p["bp_post_id"])
        if _aplicar_resultado(p, est, url, err):
            _visto.pop(p["id"], None)
            return
    except Exception:  # noqa: BLE001
        pass
    if ahora - primera > 7200:
        _set(p["id"], estado="sin_confirmar", mensaje="Sin confirmacion de TikTok tras 2 horas. Revisalo en TikTok.")
        _visto.pop(p["id"], None)


def _tick():
    ahora = _now()
    limite = _iso(ahora - timedelta(minutes=late_grace_minutes()))
    conn = _ctx["get_db"]()
    try:
        debidas = conn.execute("SELECT id FROM tiktok_bp_posts WHERE estado='programado' AND programada_para<=? "
                               "AND programada_para>=? ORDER BY programada_para", (_iso(ahora), limite)).fetchall()
        vencidas = conn.execute("SELECT id FROM tiktok_bp_posts WHERE estado='programado' AND programada_para<?",
                                (limite,)).fetchall()
        en_curso = conn.execute("SELECT * FROM tiktok_bp_posts WHERE estado='publicando' AND bp_post_id IS NOT NULL "
                                "AND bp_post_id<>''").fetchall()
    finally:
        conn.close()
    for r in vencidas:
        _set(r["id"], estado="vencido",
             mensaje="No salio a su hora (la app estaba apagada). Publicala ahora o cancelala.")
    for r in debidas:
        if _tomar(r["id"]):
            threading.Thread(target=_publicar, args=(r["id"],), daemon=True).start()
    for p in en_curso:
        _revisar(p)


def _loop():
    while True:
        if not process_lock.is_holder():  # solo la instancia duena del candado publica
            time.sleep(20)
            continue
        try:
            _tick()
        except Exception as exc:  # noqa: BLE001
            print("[tiktok bulkpublish] error: %s" % exc)
        time.sleep(30)


# ---------------------------------------------------------------- rutas (todas exigen sesion: el before_request de auth.py ya cubre /api/)
def _cuenta_dict(r):
    e = estado_dia(r["id"])
    return {"id": r["id"], "clave": r["clave"], "nombre": r["nombre"], "usuario": r["usuario"],
            "channel_id": r["channel_id"], "activa": bool(r["activa"]), "hoy": e}


@bp.get("/api/tiktok-bp/cuentas")
def api_cuentas():
    conn = _ctx["get_db"]()
    try:
        rows = conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE activa=1 ORDER BY id").fetchall()
    finally:
        conn.close()
    return jsonify({"cuentas": [_cuenta_dict(r) for r in rows], "cifrado": crypto_tokens.enabled()})


@bp.post("/api/tiktok-bp/cuentas")
def api_cuenta_conectar():
    b = request.get_json(force=True, silent=True) or {}
    key = str(b.get("api_key") or "").strip()
    clave = str(b.get("clave") or "").strip() or None
    if not key:
        return jsonify({"error": "Pega la API key de BulkPublish."}), 400
    if clave and clave not in reg.cargar_paginas():
        return jsonify({"error": "Esa pagina no existe en el registro."}), 400
    try:
        channel_id, usuario, n = _canal_tiktok(key)
    except BPError as exc:
        return jsonify({"error": str(exc)}), 400
    huella = hashlib.sha256(key.encode()).hexdigest()[:16]
    avisos = []
    conn = _ctx["get_db"]()
    try:
        igual = conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE key_hash=? AND activa=1", (huella,)).fetchone()
        if igual:
            # Misma key ya conectada: si se pega en otra pagina, la cuenta SE MUEVE a esa pagina.
            if not clave or (igual["clave"] or "") == clave:
                return jsonify({"error": "Esa API key ya esta conectada" + (" a esta pagina." if clave else ".")}), 409
            otra = conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE clave=? AND activa=1 AND id<>?", (clave, igual["id"])).fetchone()
            if otra and not b.get("reemplazar"):
                return jsonify({"error": "Esa pagina ya tiene una cuenta de TikTok enlazada."}), 409
            if otra:
                conn.execute("UPDATE tiktok_bp_cuentas SET clave=NULL WHERE id=?", (otra["id"],))
                avisos.append("La cuenta anterior de esta pagina quedo sin enlazar.")
            canc = 0
            if igual["clave"]:  # sus programadas eran de videos de la pagina anterior
                canc = conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='La cuenta se movio a otra pagina.' "
                                    "WHERE cuenta_id=? AND estado IN ('programado','vencido')", (igual["id"],)).rowcount
            conn.execute("UPDATE tiktok_bp_cuentas SET clave=? WHERE id=?", (clave, igual["id"]))
            conn.commit()
            avisos.insert(0, "La cuenta %s se movio a esta pagina%s." % (
                igual["usuario"] or igual["nombre"], (" (estaba en " + igual["clave"] + ")") if igual["clave"] else ""))
            if canc:
                avisos.append("Se cancelaron %d programadas de la pagina anterior." % canc)
            cid, usuario, n = igual["id"], igual["usuario"] or igual["nombre"], 1
            conn.close()
            try:
                reg.enlazar_pagina(clave, "tiktok_open_id", None)
            except Exception:  # noqa: BLE001
                pass
            return jsonify({"ok": True, "id": cid, "usuario": usuario, "aviso": " ".join(avisos)})
        previa = conn.execute("SELECT * FROM tiktok_bp_cuentas WHERE clave=? AND activa=1", (clave,)).fetchone() if clave else None
        if previa and not b.get("reemplazar"):
            return jsonify({"error": "Esa pagina ya tiene una cuenta de TikTok enlazada."}), 409
        cifrada = crypto_tokens.encrypt(key)
        if previa and previa["channel_id"] == channel_id and (previa["usuario"] or "") == (usuario or ""):
            # Misma cuenta de TikTok con otra key: solo se cambia la key y se conserva todo lo programado.
            conn.execute("UPDATE tiktok_bp_cuentas SET api_key=?, key_hash=? WHERE id=?", (cifrada, huella, previa["id"]))
            cid = previa["id"]
            avisos.append("API key reemplazada; las publicaciones programadas se conservan.")
        else:
            if previa:
                canc = conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='Se cambio la cuenta de TikTok.' "
                                    "WHERE cuenta_id=? AND estado IN ('programado','vencido')", (previa["id"],)).rowcount
                conn.execute("UPDATE tiktok_bp_cuentas SET activa=0, api_key=NULL WHERE id=?", (previa["id"],))
                avisos.append("Cuenta reemplazada." + (" Se cancelaron %d programadas de la cuenta anterior." % canc if canc else ""))
            cur = conn.execute(
                "INSERT INTO tiktok_bp_cuentas (clave, nombre, api_key, key_hash, channel_id, usuario, activa, creada) "
                "VALUES (?,?,?,?,?,?,1,?)",
                (clave, str(b.get("nombre") or usuario or "TikTok")[:80], cifrada, huella,
                 channel_id, usuario, _iso(_now())))
            cid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    if clave:  # la cuenta del sistema anterior (token) deja de estar enlazada a esa pagina; la cuenta en si no se borra
        try:
            reg.enlazar_pagina(clave, "tiktok_open_id", None)
        except Exception:  # noqa: BLE001
            pass
    if n > 1:
        avisos.append("La key trae %d cuentas de TikTok; use la primera." % n)
    if clave and usuario:
        sa = reg.slug(usuario)
        sp = [reg.slug(clave), reg.slug(reg.cargar_paginas().get(clave, {}).get("nombre", ""))]
        if sa and not any(x and (x in sa or sa in x) for x in sp):
            avisos.append("Ojo: la cuenta %s no se parece al nombre de esta pagina. Si es de otra, pega la misma key en la caja correcta y se movera." % usuario)
    return jsonify({"ok": True, "id": cid, "usuario": usuario, "aviso": " ".join(avisos) or None})


@bp.post("/api/tiktok-bp/cuentas/<int:cid>/enlazar")
def api_cuenta_enlazar(cid):
    clave = str((request.get_json(force=True, silent=True) or {}).get("clave") or "").strip()
    if clave and clave not in reg.cargar_paginas():
        return jsonify({"error": "Esa pagina no existe en el registro."}), 400
    conn = _ctx["get_db"]()
    try:
        if not clave:  # clave vacia = desenlazar de la pagina (la cuenta y su key se conservan)
            conn.execute("UPDATE tiktok_bp_cuentas SET clave=NULL WHERE id=?", (cid,))
            conn.commit()
            return jsonify({"ok": True})
        if conn.execute("SELECT id FROM tiktok_bp_cuentas WHERE clave=? AND activa=1 AND id<>?", (clave, cid)).fetchone():
            return jsonify({"error": "Esa pagina ya tiene otra cuenta de TikTok enlazada."}), 409
        conn.execute("UPDATE tiktok_bp_cuentas SET clave=? WHERE id=?", (clave, cid))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@bp.delete("/api/tiktok-bp/cuentas/<int:cid>")
def api_cuenta_quitar(cid):
    conn = _ctx["get_db"]()
    try:
        conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='Se quito la cuenta.' "
                     "WHERE cuenta_id=? AND estado IN ('programado','vencido')", (cid,))
        conn.execute("UPDATE tiktok_bp_cuentas SET activa=0, api_key=NULL WHERE id=?", (cid,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@bp.get("/api/tiktok-bp/posts")
def api_posts():
    conn = _ctx["get_db"]()
    try:
        rows = conn.execute("SELECT * FROM tiktok_bp_posts ORDER BY programada_para DESC, id DESC LIMIT 200").fetchall()
    finally:
        conn.close()
    cols = ("id", "cuenta_id", "clave", "archivo", "caption", "privacy", "programada_para", "dia", "estado",
            "mensaje", "url", "publicada")
    return jsonify({"items": [{k: r[k] for k in cols} for r in rows], "grace_minutes": late_grace_minutes()})


@bp.post("/api/tiktok-bp/programar")
def api_programar():
    b = request.get_json(force=True, silent=True) or {}
    cuenta_id = b.get("cuenta_id")
    if not cuenta_id and b.get("clave"):
        c = cuenta_de_pagina(b["clave"])
        cuenta_id = c["id"] if c else None
    if not cuenta_id or not b.get("archivo"):
        return jsonify({"error": "Falta la cuenta y el video."}), 400
    pid, err = programar(int(cuenta_id), str(b["archivo"]), b.get("caption") or "", b.get("privacy"), b.get("cuando"),
                         forzar=bool(b.get("forzar")))
    if err:
        return jsonify({"error": err}), 400
    return jsonify({"ok": True, "id": pid})


@bp.post("/api/tiktok-bp/posts/<int:pid>/cancelar")
def api_cancelar(pid):
    with _claim:
        conn = _ctx["get_db"]()
        try:
            r = conn.execute("SELECT clave, archivo, estado FROM tiktok_bp_posts WHERE id=?", (pid,)).fetchone()
            if not r or r["estado"] not in ("programado", "vencido"):
                return jsonify({"error": "Solo se cancelan las programadas o vencidas."}), 404
            conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='Cancelado por el usuario.' WHERE id=?",
                         (pid,))
            conn.commit()
        finally:
            conn.close()
    _registrar(r["clave"], r["archivo"], "pendiente")
    return jsonify({"ok": True})


@bp.post("/api/tiktok-bp/posts/<int:pid>/publicar-ahora")
def api_publicar_ahora(pid):
    hoy = _now().strftime("%Y-%m-%d")
    with _claim:
        conn = _ctx["get_db"]()
        try:
            r = conn.execute("SELECT cuenta_id, estado, bp_post_id FROM tiktok_bp_posts WHERE id=?", (pid,)).fetchone()
            if not r or r["estado"] not in ("programado", "vencido", "fallido") or r["bp_post_id"]:
                return jsonify({"error": "Esa publicacion ya no se puede publicar desde aqui."}), 404
            if _usadas_dia(conn, r["cuenta_id"], hoy, excluir=pid):
                return jsonify({"error": "La cuenta ya tiene otra publicacion hoy (solo una por dia)."}), 409
            conn.execute("UPDATE tiktok_bp_posts SET dia=?, programada_para=? WHERE id=?", (hoy, _iso(_now()), pid))
            conn.commit()
        finally:
            conn.close()
    if _tomar(pid):
        threading.Thread(target=_publicar, args=(pid,), daemon=True).start()
    return jsonify({"ok": True})
