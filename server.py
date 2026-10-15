import hashlib
import json
import os
import re
import shutil
import sqlite3
import db as dbmod
import crypto_tokens
import process_lock
import subprocess
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
import reloj
from pathlib import Path

import requests
from flask import Flask, jsonify, request, send_from_directory, abort

from textfix import arreglar

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
DB_PATH = Path(os.environ.get("DATABASE_PATH") or (BASE_DIR / "eter.db"))
THUMBS_DIR = BASE_DIR / "media" / "thumbnails"
UPLOADS_DIR = BASE_DIR / "media" / "uploads"
LIBRARY_DIR = BASE_DIR / "media" / "library"
THUMBS_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
LIBRARY_DIR.mkdir(parents=True, exist_ok=True)

GRAPH_VERSION = "v26.0"
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".jfif", ".jpe", ".bmp", ".tif", ".tiff"}

# Cuántos segundos esperamos entre cada publicación consecutiva cuando se
# aplica un plan con varios archivos de una sola vez (desde el chat de Gema
# o desde cualquier lote). Facebook puede cortar/rechazar conexiones si le
# llegan muchas publicaciones (sobre todo videos) en ráfaga muy seguida, y
# eso se manifiesta como una respuesta vacía/no-JSON en vez de un error
# claro. Espaciarlas evita ese bloqueo.
BULK_PUBLISH_DELAY_SECONDS = 30

# Si Facebook devuelve una respuesta que no se puede leer como JSON (típico
# de un corte de conexión o límite de tasa), cuántas veces reintentamos esa
# misma llamada antes de darnos por vencidos, y cuánto esperamos entre cada
# reintento.
GRAPH_API_MAX_RETRIES = 2
GRAPH_API_RETRY_DELAY_SECONDS = 10


def graph_api_post(url, data=None, files=None, headers=None, timeout=120, raw_body=None):
    """Hace un POST a la Graph API (o a una upload_url de Facebook) y
    devuelve SIEMPRE (json_dict_o_None, error_message_o_None).

    A diferencia de llamar a requests.post + resp.json() directo, esta
    función:
    - Reintenta automáticamente si Facebook responde con algo que no es
      JSON válido (respuesta vacía, cortada, error de gateway, etc.) en vez
      de fallar de inmediato con un mensaje críptico tipo
      'Expecting value: line 1 column 1 (char 0)'.
    - Si tras los reintentos sigue sin poder leer la respuesta, arma un
      mensaje de error que sí es útil: incluye el código HTTP y un
      fragmento del cuerpo crudo que mandó Facebook, para poder diagnosticar
      qué pasó de verdad.
    """
    last_error = None
    for attempt in range(1, GRAPH_API_MAX_RETRIES + 2):  # intento inicial + reintentos
        try:
            # Si hay que reintentar una carga multipart, ``requests`` ya habrá
            # consumido el archivo en el intento anterior. Rebobinarlo evita
            # que Facebook reciba un archivo vacío en el reintento.
            if files:
                for upload in files.values():
                    stream = upload[1] if isinstance(upload, tuple) else upload
                    if hasattr(stream, "seek"):
                        stream.seek(0)
            if raw_body is not None:
                resp = requests.post(url, headers=headers, data=raw_body, timeout=timeout)
            else:
                resp = requests.post(url, data=data, files=files, headers=headers, timeout=timeout)
        except Exception as exc:
            last_error = f"Error de red hablando con Facebook: {exc}"
        else:
            try:
                resp_json = resp.json()
            except ValueError:
                snippet = (resp.text or "").strip().replace("\n", " ")[:200]
                last_error = (
                    f"Facebook respondió algo no válido (HTTP {resp.status_code}) en vez de "
                    f"la confirmación de siempre. Cuerpo recibido: "
                    f"{snippet or '(vacío)'}"
                )
            else:
                return resp_json, None

        if attempt <= GRAPH_API_MAX_RETRIES:
            time.sleep(GRAPH_API_RETRY_DELAY_SECONDS)

    return None, last_error

# ---------------------------------------------------------------------------
# Colaboración en Reels de Facebook.
# Facebook no maneja "coautoría" como Instagram: se INVITA a otra página a
# publicar el mismo Reel en la suya con POST /{video-id}/collaborators
# (target_id = ID de la página colaboradora). La otra página debe aceptar la
# invitación en Facebook. Si la invitación falla, el Reel igual queda
# publicado/programado: solo se anota el error para poder reintentar.
# ---------------------------------------------------------------------------
COLLAB_INVITE_RETRIES = 2
COLLAB_INVITE_RETRY_DELAY_SECONDS = 15


def find_collaborator_account(name_or_id, exclude_page_id=None):
    """Busca entre las páginas del .env (las de siempre y las que se vayan
    agregando) la que coincida por nombre (sin acentos/mayúsculas) o por ID.
    Nunca devuelve la misma página donde se publica (exclude_page_id)."""
    if not name_or_id:
        return None
    raw = str(name_or_id).strip()
    needle = _norm_text(raw)
    for acc in load_accounts():
        if not acc["id"] or (exclude_page_id and acc["id"] == exclude_page_id):
            continue
        if acc["id"] == raw or _norm_text(acc["name"]) == needle:
            return acc
    return None


def invite_reel_collaborator(account, video_id, collab_page_id):
    """Invita a otra página como colaboradora de un Reel ya creado.
    Devuelve (ok, invitation_link_o_None, error_o_None)."""
    resp_json, error = graph_api_post(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{video_id}/collaborators",
        data={"target_id": collab_page_id, "access_token": account["token"]},
        timeout=60,
    )
    if error:
        return False, None, error
    resp_json = resp_json or {}
    err = resp_json.get("error")
    if err:
        return False, None, err.get("message") or str(err)
    if resp_json.get("success") or resp_json.get("collaborator_id"):
        return True, resp_json.get("invitation_link"), None
    return False, None, f"Facebook no confirmó la invitación de colaborador: {resp_json}"


def invite_with_retries(account, video_id, collab_page_id, retries=COLLAB_INVITE_RETRIES):
    """Un Reel recién publicado a veces tarda unos segundos en estar listo
    para aceptar colaboradores, así que se reintenta con una pausa."""
    ok, link, err = invite_reel_collaborator(account, video_id, collab_page_id)
    attempt = 0
    while not ok and attempt < retries:
        attempt += 1
        time.sleep(COLLAB_INVITE_RETRY_DELAY_SECONDS)
        ok, link, err = invite_reel_collaborator(account, video_id, collab_page_id)
    return ok, link, err


def save_collab_result(conn, publication_id, collab_account, collab_result):
    """Anota en 'publications' a qué página se invitó y cómo salió:
    invited (Facebook aceptó la invitación), failed (error, ver collab_error)
    o pending (todavía no se intentó, p. ej. Reel programado)."""
    if not collab_account or not publication_id:
        return
    if collab_result.get("ok"):
        collab_status = "invited"
    elif collab_result:
        collab_status = "failed"
    else:
        collab_status = "pending"
    conn.execute(
        """UPDATE publications SET collab_page_id=?, collab_page_name=?, collab_status=?,
           collab_link=?, collab_error=? WHERE id=?""",
        (collab_account["id"], collab_account["name"], collab_status,
         collab_result.get("link"), collab_result.get("error"), publication_id),
    )


def retry_pending_collab_invite(conn, row, account):
    """Reintenta la invitación de colaborador de una publicación ya
    publicada (por ejemplo, un Reel que estaba programado y ya salió).
    Devuelve (ok, error_o_None)."""
    target = find_collaborator_account(row["collab_page_id"], account["id"])
    if not target:
        return False, "La página colaboradora ya no está configurada en el .env."
    ok, link, err = invite_with_retries(account, row["fb_post_id"], target["id"])
    conn.execute(
        "UPDATE publications SET collab_status=?, collab_link=?, collab_error=? WHERE id=?",
        ("invited" if ok else "failed", link, None if ok else err, row["id"]),
    )
    return ok, err


STATIC_DIST = BASE_DIR / "static_dist"

app = Flask(__name__, static_folder=None)


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def spa_index(path):
    # Deja pasar las rutas de API y de medios a sus propios handlers.
    if path.startswith("api/") or path.startswith("media/"):
        abort(404)
    full_path = STATIC_DIST / path
    if path and full_path.is_file():
        return send_from_directory(STATIC_DIST, path)
    return send_from_directory(STATIC_DIST, "index.html")


def read_env_vars():
    """Lee el .env y devuelve todas las variables como diccionario (se relee
    del disco cada vez, así que un cambio en el .env se ve sin reiniciar)."""
    vars_ = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_]+)\s*=\s*(.*)\s*$", line)
            if m:
                vars_[m.group(1).strip()] = arreglar(m.group(2).strip())
    # Variables de entorno (Railway): tienen prioridad sobre el archivo .env.
    for k, v in os.environ.items():
        if re.match(r"^(PAGE_\d+_|FB_|GEMINI_|ANALYSIS_|STORY_|SCHEDULE_|TIKTOK_|YOUTUBE_)", k, re.IGNORECASE) and v.strip():
            vars_[k] = arreglar(v.strip())
    return vars_


def load_accounts():
    """Arma la lista de cuentas (nombre, id de página, token) a partir del .env."""
    vars_ = read_env_vars()

    numbered = {}
    for key, value in vars_.items():
        m = re.match(r"^PAGE_(\d+)_(NAME|ID|TOKEN)$", key, re.IGNORECASE)
        if m:
            idx = m.group(1)
            numbered.setdefault(idx, {})[m.group(2).upper()] = value

    accounts = []
    for idx in sorted(numbered, key=int):
        entry = numbered[idx]
        accounts.append({
            "name": entry.get("NAME", f"Página {idx}"),
            "id": entry.get("ID", ""),
            "token": entry.get("TOKEN", ""),
        })

    if not accounts and vars_.get("FB_PAGE_ID"):
        accounts.append({
            "name": "Página",
            "id": vars_["FB_PAGE_ID"],
            "token": vars_.get("FB_PAGE_TOKEN", ""),
        })
    return accounts


def analysis_excluded_ids():
    """IDs de páginas que se quedan fuera del Análisis y del Comparador
    (.env: ANALYSIS_EXCLUDE_PAGE_IDS=id1,id2). Siguen disponibles para publicar."""
    raw = read_env_vars().get("ANALYSIS_EXCLUDE_PAGE_IDS", "")
    return {x.strip() for x in raw.split(",") if x.strip()}


def analysis_allowed_ids():
    """IDs de las páginas que sí cuentan para el Análisis: activas en el .env
    y no excluidas. Las páginas desactivadas (p. ej. Dedika) ya no aparecen
    aunque conserven publicaciones viejas en la base."""
    return {a["id"] for a in load_accounts() if a["id"]} - analysis_excluded_ids()


def analysis_accounts():
    """Cuentas que entran al Análisis y al Comparador (todas menos las excluidas)."""
    excluded = analysis_excluded_ids()
    return [a for a in load_accounts() if a["id"] not in excluded]


def slugify_page(name: str) -> str:
    """Convierte el nombre de una página en un nombre de carpeta seguro."""
    normalized = unicodedata.normalize("NFKD", name or "pagina")
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "_", ascii_only).strip("_")
    return slug or "pagina"


import registro_videos


def registro_dir(account):
    """Carpeta de la pagina en F:\\ETER PUBLISARE\\VIDEOS DATA BASE (los videos viven ahi y NO se mueven).
    None si la pagina conserva su biblioteca propia (p. ej. Eter) o el registro no esta disponible."""
    try:
        cfg = registro_videos.cargar_paginas()
        clave = registro_videos._clave_pagina(registro_videos.RAIZ, account["name"])
        if not clave or cfg.get(clave, {}).get("biblioteca") == "propia":
            return None
        return registro_videos.RAIZ / registro_videos.VIDEOS / clave
    except Exception:
        return None


def _rel_lib(path):
    """Ruta relativa a la biblioteca; si el archivo vive fuera (F:), la ruta completa."""
    try:
        return str(path.relative_to(LIBRARY_DIR))
    except ValueError:
        return str(path)


def cloud_mode():
    """True en la nube (Railway): los videos viven en Drive y no hay carpetas de la PC."""
    return registro_videos.modo_db()


# Copias temporales de los videos de Drive, solo mientras se publican.
CACHE_DIR = Path(os.environ.get("MEDIA_CACHE_DIR") or (BASE_DIR / "media" / "cache"))  # igual que drive_storage.cache_dir()
CACHE_MAX_AGE_SECONDS = 6 * 3600
DRIVE_PREFIX = "drive:"


def media_path(entry):
    """Ruta local del archivo de un item de la biblioteca. Si vive en Drive ('drive:<id>')
    lo descarga a un archivo temporal la primera vez (original, sin recomprimir)."""
    rel = entry["relative_path"] or ""
    if rel.startswith(DRIVE_PREFIX):
        import drive_storage
        return drive_storage.ensure_local(rel[len(DRIVE_PREFIX):], entry["file_name"])
    return LIBRARY_DIR / rel


def sweep_media_cache():
    """Borra copias temporales viejas para no llenar el disco."""
    if not CACHE_DIR.is_dir():
        return
    limite = time.time() - CACHE_MAX_AGE_SECONDS
    for f in CACHE_DIR.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass


def library_paths(account):
    """Las 4 subcarpetas de la biblioteca de una página: lo que espera turno,
    lo ya programado, lo publicado (archivo histórico) y lo que falló."""
    reg = registro_dir(account)
    if reg is not None:
        # Todas las "subcarpetas" son la misma: el estado lo lleva el JSON, el video no se mueve.
        return {"root": reg, "pendientes": reg, "programados": reg, "publicados": reg, "fallidos": reg}
    root = LIBRARY_DIR / slugify_page(account["name"])
    return {
        "root": root,
        "pendientes": root / "pendientes",
        "programados": root / "programados",
        "publicados": root / "publicados",
        "fallidos": root / "fallidos",
    }


def ensure_library_folders():
    """Crea las carpetas de biblioteca de cada página configurada en el .env,
    si todavía no existen. Aquí es donde el usuario debe ir dejando los
    archivos que quiere que se publiquen en cada página."""
    if cloud_mode():
        return  # en la nube los videos vienen de Drive, no hay carpetas locales
    for account in load_accounts():
        for path in library_paths(account).values():
            path.mkdir(parents=True, exist_ok=True)


def file_fingerprint(path: Path) -> str:
    """Huella (sha256) del contenido del archivo: identifica un video o
    imagen aunque lo rescates de otra carpeta, lo renombres o lo dupliques."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_library():
    """Recorre la carpeta 'pendientes' de cada página y registra en la base
    de datos cualquier archivo que todavía no conozcamos (por su huella),
    para poder llevar control de qué ya está pendiente, programado o
    publicado y no repetir publicaciones por accidente."""
    if cloud_mode():
        return scan_library_drive()
    ensure_library_folders()
    accounts = load_accounts()
    conn = get_db()
    for account in accounts:
        pendientes = library_paths(account)["pendientes"]
        reg_dir = registro_dir(account)
        if not pendientes.exists():
            continue

        # Rutas relativas que YA conocemos para esta página. Si un archivo
        # pendiente ya está registrado con esa misma ruta, no hace falta
        # releer sus bytes ni recalcular el hash cada vez que se pide
        # /api/library (esto se llama en cada polling del frontend, así
        # que rehashear videos pesados en cada petición era lo que hacía
        # que cargar la biblioteca se sintiera lentísimo).
        known_paths = {
            row["relative_path"]
            for row in conn.execute(
                "SELECT relative_path FROM media_library WHERE page_id = ?",
                (account["id"],),
            ).fetchall()
        }

        for file_path in sorted(pendientes.iterdir()):
            if not file_path.is_file():
                continue
            ext = file_path.suffix.lower()
            if ext in VIDEO_EXTS:
                media_type = "video"
            elif ext in IMAGE_EXTS:
                media_type = "imagen"
            else:
                continue

            rel = _rel_lib(file_path)
            if rel in known_paths:
                # Ya está registrado con esta misma ruta: nada que hacer,
                # nos ahorramos leer el archivo completo.
                continue

            fingerprint = file_fingerprint(file_path)
            existing = conn.execute(
                "SELECT id, relative_path, status FROM media_library WHERE file_hash = ? AND page_id = ?",
                (fingerprint, account["id"]),
            ).fetchone()
            if existing:
                if existing["relative_path"] != rel:
                    if reg_dir is not None and existing["status"] in ("publicado", "fallido"):
                        # Primera vez que se ve este video en el registro: se empieza de cero
                        # (el historial de la tabla publications no se toca).
                        conn.execute(
                            """UPDATE media_library SET relative_path = ?, file_name = ?, status = 'pendiente',
                               published_at = NULL, scheduled_at = NULL, schedule_kind = NULL,
                               fb_post_id = NULL, publication_id = NULL, error_message = NULL WHERE id = ?""",
                            (rel, file_path.name, existing["id"]),
                        )
                    else:
                        conn.execute(
                            "UPDATE media_library SET relative_path = ?, file_name = ? WHERE id = ?",
                            (rel, file_path.name, existing["id"]),
                        )
                continue

            conn.execute(
                """INSERT INTO media_library
                   (page_id, page_name, file_hash, file_name, relative_path, media_type,
                    added_at, status, content_type)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pendiente', ?)""",
                (account["id"], account["name"], fingerprint, file_path.name, rel, media_type,
                 datetime.now(timezone.utc).isoformat(), media_type),
            )
    conn.commit()
    conn.close()


def scan_library_drive():
    """Nube: registra en media_library los videos que el sincronizador de Drive encontro
    (registro_videos con drive_id). La ruta guardada es 'drive:<id>'; el archivo se
    descarga solo al publicar (media_path)."""
    conn = get_db()
    for account in load_accounts():
        clave = registro_videos._clave_pagina(registro_videos.RAIZ, account["name"])
        if not clave:
            continue
        known = {r["relative_path"] for r in conn.execute(
            "SELECT relative_path FROM media_library WHERE page_id = ?", (account["id"],)).fetchall()}
        for d in registro_videos.listar(clave):
            fid = d.get("drive_id")
            if not fid or not d.get("en_disco", True):
                continue
            rel = DRIVE_PREFIX + fid
            if rel in known:
                continue
            fingerprint = DRIVE_PREFIX + (d.get("drive_md5") or fid)
            existing = conn.execute(
                "SELECT id FROM media_library WHERE file_hash = ? AND page_id = ?",
                (fingerprint, account["id"])).fetchone()
            if existing:
                conn.execute("UPDATE media_library SET relative_path = ?, file_name = ? WHERE id = ?",
                             (rel, d.get("archivo"), existing["id"]))
                continue
            conn.execute(
                """INSERT INTO media_library
                   (page_id, page_name, file_hash, file_name, relative_path, media_type,
                    added_at, status, content_type)
                   VALUES (?, ?, ?, ?, ?, 'video', ?, 'pendiente', 'video')""",
                (account["id"], account["name"], fingerprint, d.get("archivo"), rel,
                 datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()


def _fecha_local(iso):
    """ISO (con o sin zona) -> 'YYYY-MM-DDTHH:MM' en la hora de esta PC."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if d.tzinfo:
            d = reloj.a_local(d)
        return d.strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return str(iso)[:16]


def sync_facebook_registro():
    """Anota en el JSON de cada video (F:\\ETER PUBLISARE) el estado que tiene en Facebook.
    La base manda en Facebook; solo escribe cuando algo cambio."""
    conn = get_db()
    rows = conn.execute(
        """SELECT page_name, file_name, status, published_at, scheduled_at, fb_post_id
           FROM media_library WHERE relative_path LIKE ?""",
        ((DRIVE_PREFIX if cloud_mode() else str(registro_videos.RAIZ / registro_videos.VIDEOS)) + "%",),
    ).fetchall()
    conn.close()
    cambios = 0
    for r in rows:
        estado = r["status"] if r["status"] in ("pendiente", "programado", "publicado", "fallido") else None
        if not estado:
            continue
        fecha = _fecha_local(r["published_at"]) if estado == "publicado" else (
            _fecha_local(r["scheduled_at"]) if estado == "programado" else None)
        extra = {"post_id": r["fb_post_id"]} if r["fb_post_id"] and estado in ("publicado", "programado") else {}
        if registro_videos.marcar_si_cambia(r["page_name"], "facebook", estado,
                                            archivo=r["file_name"], fecha=fecha, **extra):
            cambios += 1
    return cambios


import drive_sync
drive_sync.proveedor_cuentas = load_accounts


def _drive_ids_programados():
    """ids de Drive de los videos con una programacion propia pendiente (status 'programado').
    Segundo candado: aunque el registro diga otra cosa, esos NO se mueven a YA PUBLICADOS."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT relative_path FROM media_library WHERE status = 'programado' AND relative_path LIKE ?",
            (DRIVE_PREFIX + "%",),
        ).fetchall()
    finally:
        conn.close()
    return {r["relative_path"][len(DRIVE_PREFIX):] for r in rows}


drive_sync.bloqueados = _drive_ids_programados


def registro_loop():
    """Hilo de fondo: al arrancar y luego cada 5 min crea el JSON de los videos nuevos y registra
    los archivos en la biblioteca de Facebook; cada minuto pasa el estado de Facebook al JSON."""
    tick = 0
    while True:
        if not process_lock.is_holder():  # otra instancia es la duena de los bucles
            time.sleep(10)
            continue
        try:
            if tick % 5 == 0:
                r = registro_videos.escanear()
                if r["nuevos"] or r["actualizados"]:
                    print(f"[registro videos] {r['nuevos']} nuevo(s), {r['actualizados']} actualizado(s)")
                scan_library()
            sync_facebook_registro()
            registro_videos.promover_vencidos("youtube")
            sweep_media_cache()
            if registro_videos.modo_db():
                import drive_sync
                movidos = drive_sync.limpiar_terminados()
                if movidos:
                    print(f"[drive] {movidos} video(s) movido(s) a YA PUBLICADOS")
        except Exception as exc:
            print(f"[registro videos] error: {exc}")
        tick += 1
        time.sleep(60)


@app.get("/api/registro/videos")
def api_registro_videos():
    """Todos los videos del registro (F:\\ETER PUBLISARE) con su estado en cada red."""
    cfg = registro_videos.cargar_paginas()
    paginas, videos = [], []
    for clave, cp in cfg.items():
        paginas.append({"clave": clave, "nombre": cp.get("nombre", clave),
                        **{r: cp.get(r, "pendiente") for r in registro_videos.REDES}})
        for d in registro_videos.listar(clave):
            if not d.get("en_disco", True):
                continue
            item = {"id": d.get("id"), "clave": clave, "pagina": cp.get("nombre", clave),
                    "titulo": d.get("titulo") or d.get("archivo"), "archivo": d.get("archivo"),
                    "agregado": d.get("agregado")}
            for r in registro_videos.REDES:
                b = d.get(r) or {}
                item[r] = {"estado": b.get("estado", "pendiente"), "fecha": b.get("fecha")}
            videos.append(item)
    return jsonify({"paginas": paginas, "videos": videos})


def move_library_entry(conn, entry, dest_key):
    """Mueve físicamente el archivo de un ítem de la biblioteca a otra
    subcarpeta (programados/publicados/fallidos) y actualiza su ruta en la
    base de datos, para que la carpeta 'pendientes' siempre refleje lo que
    de verdad falta por programar."""
    account = next((a for a in load_accounts() if a["id"] == entry["page_id"]), None)
    if not account:
        return entry["relative_path"]
    if (entry["relative_path"] or "").startswith(DRIVE_PREFIX):
        return entry["relative_path"]  # el video vive en Drive: el estado va en la base, no se mueve nada
    current_path = LIBRARY_DIR / entry["relative_path"]
    # Clips del banco de historias: viven en su carpeta original y se reutilizan,
    # asi que NUNCA se mueven (solo se mueven los archivos de la biblioteca).
    try:
        current_path.resolve().relative_to(LIBRARY_DIR.resolve())
    except ValueError:
        return entry["relative_path"]
    dest_dir = library_paths(account)[dest_key]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / current_path.name
    if current_path.exists() and current_path != dest_path:
        counter = 1
        while dest_path.exists():
            dest_path = dest_dir / f"{current_path.stem}_{counter}{current_path.suffix}"
            counter += 1
        shutil.move(str(current_path), str(dest_path))
    new_rel = str(dest_path.relative_to(LIBRARY_DIR))
    conn.execute("UPDATE media_library SET relative_path = ? WHERE id = ?", (new_rel, entry["id"]))
    return new_rel


# ---------------------------------------------------------------------------
# Banco de historias reutilizables.
# Una carpeta externa (en el .env: PAGE_n_STORY_POOL_DIR=ruta) con videos cortos
# que se usan como historias una y otra vez. NO son "pendientes": no se mueven,
# no se marcan como publicados y no se acaban. Cada vez que se usa un clip, la
# app crea un registro propio en media_library (apuntando al archivo original)
# para llevar el historial; el clip del banco sigue disponible.
# ---------------------------------------------------------------------------
def story_pool_dirs():
    """{page_id: Path} de las carpetas-banco configuradas en el .env.
    En la nube no hay carpetas locales: el banco de historias de Drive se conectara aparte."""
    if cloud_mode():
        return {}
    vars_ = read_env_vars()
    out = {}
    for key, value in vars_.items():
        m = re.match(r"^PAGE_(\d+)_STORY_POOL_DIR$", key, re.IGNORECASE)
        if not m or not value:
            continue
        page_id = vars_.get(f"PAGE_{m.group(1)}_ID")
        if page_id:
            out[page_id] = Path(value.strip().strip('"'))
    return out


def ensure_story_pool_table(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS story_pool (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               page_id TEXT NOT NULL,
               path TEXT NOT NULL,
               file_name TEXT NOT NULL,
               size INTEGER,
               added_at TEXT,
               missing INTEGER DEFAULT 0,
               UNIQUE(page_id, path))"""
    )


_pool_drive_last = 0.0
POOL_DRIVE_EVERY = 60  # segundos entre lecturas de Drive


def scan_story_pool_drive(conn, force=False):
    """Nube: el banco de cada pagina es <DEDIKA APP>/<PAGINA>/BANCO DE HISTORIAS en Drive.
    Registra sus videos como 'drive:<id>' (no se copian ni se mueven nunca) y marca como
    faltantes los que ya no estan. Si Drive falla no toca nada, para no vaciar el banco."""
    global _pool_drive_last
    import time as _time
    import drive_storage
    if not drive_storage.configured():
        return
    if not force and _time.time() - _pool_drive_last < POOL_DRIVE_EVERY:
        return
    _pool_drive_last = _time.time()
    ensure_story_pool_table(conn)
    for account in load_accounts():
        try:
            fid = drive_storage.story_folder_id(account["name"])
            files = drive_storage.list_videos(fid) if fid else []
        except Exception as exc:  # noqa: BLE001
            print(f"[banco] no pude leer Drive para {account['name']}: {exc}")
            continue
        seen = set()
        for f in files:
            if not f.get("size") or (_time.time() - _parse_drive_time(f.get("modifiedTime"))) < 20:
                continue  # todavia se esta subiendo
            path = f"{DRIVE_PREFIX}{f['id']}"
            seen.add(path)
            conn.execute(
                "INSERT OR IGNORE INTO story_pool (page_id, path, file_name, size, added_at) VALUES (?, ?, ?, ?, ?)",
                (account["id"], path, f["name"], int(f["size"]), datetime.now(timezone.utc).isoformat()),
            )
            conn.execute("UPDATE story_pool SET missing = 0, file_name = ? WHERE page_id = ? AND path = ?",
                         (f["name"], account["id"], path))
        for row in conn.execute("SELECT id, path FROM story_pool WHERE page_id = ?", (account["id"],)).fetchall():
            if row["path"] not in seen:
                conn.execute("UPDATE story_pool SET missing = 1 WHERE id = ?", (row["id"],))
    conn.commit()


def _parse_drive_time(value):
    try:
        return reloj.parsear(value).timestamp()
    except (TypeError, ValueError):
        return 0.0


def story_pool_page_ids(conn):
    """Paginas que tienen banco de historias: carpeta local (.env) o, en la nube,
    las que tienen clips registrados desde Drive."""
    if not cloud_mode():
        return set(story_pool_dirs())
    ensure_story_pool_table(conn)
    return {r["page_id"] for r in conn.execute(
        "SELECT DISTINCT page_id FROM story_pool WHERE missing = 0").fetchall()}


def scan_story_pool(conn):
    """Lee la carpeta-banco de cada pagina que tenga una y registra sus videos
    (sin copiarlos ni moverlos). Los que desaparecen de la carpeta quedan
    marcados como faltantes y no se usan."""
    if cloud_mode():
        return scan_story_pool_drive(conn)
    ensure_story_pool_table(conn)
    page_ids = {a["id"] for a in load_accounts()}
    for page_id, folder in story_pool_dirs().items():
        if page_id not in page_ids:
            continue
        seen = set()
        if folder.is_dir():
            for fp in sorted(folder.rglob("*")):
                if not fp.is_file() or fp.suffix.lower() not in VIDEO_EXTS:
                    continue
                path = str(fp)
                seen.add(path)
                conn.execute(
                    "INSERT OR IGNORE INTO story_pool (page_id, path, file_name, size, added_at) VALUES (?, ?, ?, ?, ?)",
                    (page_id, path, fp.name, fp.stat().st_size, datetime.now(timezone.utc).isoformat()),
                )
                conn.execute("UPDATE story_pool SET missing = 0 WHERE page_id = ? AND path = ?", (page_id, path))
        for row in conn.execute("SELECT id, path FROM story_pool WHERE page_id = ?", (page_id,)).fetchall():
            if row["path"] not in seen:
                conn.execute("UPDATE story_pool SET missing = 1 WHERE id = ?", (row["id"],))
    conn.commit()


def story_pool_available(conn, page_id):
    """Clips del banco que existen y que no estan ya programados para salir."""
    ensure_story_pool_table(conn)
    busy = {r["relative_path"] for r in conn.execute(
        "SELECT relative_path FROM media_library WHERE page_id = ? AND status = 'programado'", (page_id,)
    ).fetchall()}
    return [r for r in conn.execute(
        "SELECT * FROM story_pool WHERE page_id = ? AND missing = 0 ORDER BY id", (page_id,)
    ).fetchall() if r["path"] not in busy]


def instantiate_story_pool_clip(conn, pool_id):
    """Crea el registro de biblioteca para UN uso de un clip del banco y
    devuelve (entry_id, error). El archivo original no se toca."""
    row = conn.execute("SELECT * FROM story_pool WHERE id = ?", (pool_id,)).fetchone()
    if not row or row["missing"] or (not str(row["path"]).startswith(DRIVE_PREFIX) and not Path(row["path"]).is_file()):
        return None, "Ese clip ya no esta en la carpeta del banco de historias."
    account = next((a for a in load_accounts() if a["id"] == row["page_id"]), None)
    if not account:
        return None, "No encontre la pagina de ese clip."
    cur = conn.execute(
        """INSERT INTO media_library
           (page_id, page_name, file_hash, file_name, relative_path, media_type,
            added_at, status, content_type)
           VALUES (?, ?, ?, ?, ?, 'video', ?, 'pendiente', 'video')""",
        (row["page_id"], account["name"], f"banco:{row['id']}:{uuid.uuid4().hex[:10]}",
         row["file_name"], row["path"], datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return cur.lastrowid, None


# Cuántos mensajes previos (usuario + modelo, sumados) se le mandan a Gemini
# como contexto en cada turno. A propósito es poco: solo para que no haya
# que reexplicar el tema en el mismo hilo, sin disparar el costo por tokens.
CHAT_HISTORY_LIMIT = 6
# Días durante los que una página recién agregada se marca como "nueva" para Gema.
NEW_PAGE_DAYS = 14


def get_db():
    # timeout=30: ahora hay un hilo de fondo (local_scheduler_loop) que cada
    # minuto también escribe en la base (sync_scheduled_publications), al
    # mismo tiempo que puede haber una petición HTTP haciendo lo mismo. Sin
    # margen de espera, sqlite tira "database is locked" casi de inmediato
    # en cuanto dos conexiones intentan escribir a la vez.
    return dbmod.connect(DB_PATH)


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS publications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            page_name TEXT,
            page_id TEXT,
            description TEXT,
            thumbnail_path TEXT,
            created_at TEXT,
            scheduled_at TEXT,
            published_at TEXT,
            fb_post_id TEXT,
            status TEXT,
            mode TEXT,
            publisher TEXT,
            error_message TEXT,
            content_type TEXT DEFAULT 'video'
        )
    """)
    # Migración suave: si la tabla ya existía de una versión anterior sin
    # la columna content_type, la agregamos sin perder datos.
    cols = [row[1] for row in conn.execute("PRAGMA table_info(publications)").fetchall()]
    if "content_type" not in cols:
        conn.execute("ALTER TABLE publications ADD COLUMN content_type TEXT DEFAULT 'video'")

    # Migración suave para el apartado de Análisis: columnas donde se
    # guarda la última "foto" de métricas traída de la Graph API para cada
    # publicación (alcance, reacciones, comentarios, compartidos, tiempo de
    # reproducción promedio). Se guardan aquí en vez de pedirle a Facebook
    # en vivo cada vez que alguien abre la pestaña.
    cols = [row[1] for row in conn.execute("PRAGMA table_info(publications)").fetchall()]
    for col, decl in [
        ("metrics_reach", "INTEGER"),
        ("metrics_reactions", "INTEGER"),
        ("metrics_comments", "INTEGER"),
        ("metrics_shares", "INTEGER"),
        ("metrics_avg_watch_ms", "INTEGER"),
        ("metrics_updated_at", "TEXT"),
        ("metrics_raw", "TEXT"),
        ("metrics_plays", "INTEGER"),
        ("metrics_replays", "INTEGER"),
        ("metrics_followers", "INTEGER"),
        ("metrics_view_time_ms", "INTEGER"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE publications ADD COLUMN {col} {decl}")

    # Migración suave para la colaboración en Reels: a qué página se invitó
    # como colaboradora y cómo salió la invitación.
    cols = [row[1] for row in conn.execute("PRAGMA table_info(publications)").fetchall()]
    for col, decl in [
        ("collab_page_id", "TEXT"),
        ("collab_page_name", "TEXT"),
        ("collab_status", "TEXT"),
        ("collab_link", "TEXT"),
        ("collab_error", "TEXT"),
        ("collab_accepted_at", "TEXT"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE publications ADD COLUMN {col} {decl}")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS media_library (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            page_id TEXT,
            page_name TEXT,
            file_hash TEXT,
            file_name TEXT,
            relative_path TEXT,
            media_type TEXT,
            added_at TEXT,
            status TEXT DEFAULT 'pendiente',
            content_type TEXT,
            story_media_type TEXT,
            description TEXT,
            scheduled_at TEXT,
            schedule_kind TEXT,
            published_at TEXT,
            fb_post_id TEXT,
            publication_id INTEGER,
            error_message TEXT
        )
    """)
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_media_hash_page ON media_library(file_hash, page_id)"
    )
    # Migración suave: página colaboradora elegida para el ítem (se usa al
    # publicar ya o cuando el scheduler local lo publica).
    lib_cols = [row[1] for row in conn.execute("PRAGMA table_info(media_library)").fetchall()]
    for col, decl in [("collab_page_id", "TEXT"), ("collab_page_name", "TEXT")]:
        if col not in lib_cols:
            conn.execute(f"ALTER TABLE media_library ADD COLUMN {col} {decl}")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS assistant_chat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT,
            content TEXT,
            created_at TEXT
        )
    """)
    # Registro de cuándo vio la app por primera vez cada página del .env;
    # sirve para avisarle a Gema cuáles páginas son nuevas.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pages_seen (
            page_id TEXT PRIMARY KEY,
            page_name TEXT,
            first_seen TEXT
        )
    """)
    conn.commit()
    conn.close()


def register_pages_seen(conn, accounts):
    """Anota en pages_seen las páginas que todavía no estaban registradas.
    Si la página ya tiene archivos en la biblioteca, su fecha de alta es la del
    archivo más antiguo (así las páginas viejas no cuentan como nuevas la
    primera vez); si no tiene ninguno, su fecha de alta es ahora.
    Devuelve {page_id: first_seen_iso}."""
    seen = {r["page_id"]: r["first_seen"] for r in conn.execute("SELECT page_id, first_seen FROM pages_seen")}
    for account in accounts:
        if not account["id"] or account["id"] in seen:
            continue
        row = conn.execute(
            "SELECT MIN(added_at) AS first FROM media_library WHERE page_id = ?", (account["id"],)
        ).fetchone()
        first_seen = (row["first"] if row and row["first"] else None) or reloj.ahora_local().isoformat()
        conn.execute(
            "INSERT OR IGNORE INTO pages_seen (page_id, page_name, first_seen) VALUES (?, ?, ?)",
            (account["id"], account["name"], first_seen),
        )
        seen[account["id"]] = first_seen
    conn.commit()
    return seen


def save_chat_message(role, content):
    conn = get_db()
    conn.execute(
        "INSERT INTO assistant_chat (role, content, created_at) VALUES (?, ?, ?)",
        (role, content, reloj.ahora_local().isoformat()),
    )
    conn.commit()
    conn.close()


def get_recent_chat_history(limit=CHAT_HISTORY_LIMIT):
    """Trae los últimos `limit` mensajes (usuario + modelo) en orden
    cronológico, listos para pasarle a call_gemini como contexto."""
    conn = get_db()
    rows = conn.execute(
        "SELECT role, content FROM assistant_chat ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


init_db()
import registro_compartido as _rc
REGISTRO_DIR = BASE_DIR / "registro_compartido"
_rc.migrar(DB_PATH)
ensure_library_folders()


def _reparar_nombres(conn):
    """Corrige nombres de página guardados con la codificación rota ("Ã‰TER" -> "ÉTER")."""
    try:
        for tabla in ("page_compare_meta", "pages_seen"):
            for r in conn.execute(f"SELECT page_id, page_name FROM {tabla}").fetchall():
                bueno = arreglar(r["page_name"])
                if bueno != r["page_name"]:
                    conn.execute(f"UPDATE {tabla} SET page_name = ? WHERE page_id = ?", (bueno, r["page_id"]))
        conn.commit()
    except Exception as exc:
        print(f"[nombres] no se pudo reparar: {exc}")
    try:
        for rota, buena in registro_videos.reparar_paginas():
            print(f"[nombres] pagina rota '{rota}' -> '{buena}'")
    except Exception as exc:
        print(f"[nombres] no se pudo limpiar paginas: {exc}")


def _limpieza_inicial():
    """Al arrancar: arregla paginas y textos con la codificacion rota en toda la base."""
    try:
        import db as _dbmod
        from textfix import limpiar_base
        conn = get_db()
        try:
            _reparar_nombres(conn)
            n = limpiar_base(conn, _dbmod.IS_PG)
            if n:
                print(f"[limpieza] {n} valores reparados")
        finally:
            conn.close()
    except Exception as exc:
        print(f"[limpieza] no se pudo: {exc}")


_limpieza_inicial()


@app.get("/api/accounts")
def api_accounts():
    accounts = load_accounts()
    # Registra enseguida las páginas nuevas del .env (la fecha de alta sirve
    # para avisarle a Gema cuáles son nuevas).
    conn = get_db()
    register_pages_seen(conn, accounts)
    _reparar_nombres(conn)
    conn.close()
    if registro_videos.modo_db():
        # Pagina nueva: se registra y se crea su carpeta en Drive al momento (en segundo plano).
        def _asegurar():
            try:
                drive_sync.asegurar_paginas()
            except Exception as exc:
                print(f"[drive] no se pudo crear la carpeta: {exc}")
        threading.Thread(target=_asegurar, daemon=True).start()
    return jsonify([
        {"index": i, "name": a["name"], "id": a["id"], "has_token": bool(a["token"])}
        for i, a in enumerate(accounts)
    ])


@app.get("/api/cache/status")
def api_cache_status():
    """Lee la carpeta YA PUBLICADOS de Drive: cuantos videos hay y cuanto ocupan.
    El borrado lo hace el usuario en Drive (el enlace va en 'url')."""
    import drive_storage
    if not drive_storage.configured():
        return jsonify({"configured": False, "found": False, "count": 0, "bytes": 0, "url": None})
    try:
        stats = drive_storage.published_stats()
    except Exception as exc:
        return jsonify({"error": f"No se pudo leer Drive: {exc}"}), 502
    stats["configured"] = True
    stats["folder_name"] = drive_storage.PUBLISHED_NAME
    return jsonify(stats)


@app.get("/api/tokens/status")
def api_tokens_status():
    """Revisa si el token de cada página sigue vivo (sin exponer ningún token)."""
    result = []
    for i, a in enumerate(load_accounts()):
        entry = {"index": i, "name": a["name"], "ok": False, "error": None}
        if not a["token"]:
            entry["error"] = "Sin token en el .env"
        else:
            try:
                r = requests.get(
                    f"https://graph.facebook.com/{GRAPH_VERSION}/{a['id']}",
                    params={"fields": "id", "access_token": a["token"]},
                    timeout=15,
                )
                data = r.json()
                if r.ok and "id" in data:
                    entry["ok"] = True
                else:
                    err = data.get("error", {})
                    entry["error"] = err.get("message", f"HTTP {r.status_code}")
                    entry["code"] = err.get("code")
            except Exception as exc:  # red caída, timeout, etc.
                entry["error"] = f"No se pudo verificar: {exc.__class__.__name__}"
        result.append(entry)
    return jsonify(result)


def make_thumbnail(video_path: Path):
    """Saca un fotograma del segundo 1 del video como 'captura' de la publicación."""
    thumb_name = f"{uuid.uuid4().hex}.jpg"
    thumb_path = THUMBS_DIR / thumb_name
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-ss", "00:00:01", "-i", str(video_path),
             "-frames:v", "1", "-q:v", "3", str(thumb_path)],
            check=True, capture_output=True, timeout=30
        )
        return thumb_name
    except Exception:
        return None


def copy_image_thumbnail(image_path: Path):
    """Para posts de imagen/historia de foto, la 'captura' es la imagen misma."""
    thumb_name = f"{uuid.uuid4().hex}{image_path.suffix or '.jpg'}"
    thumb_path = THUMBS_DIR / thumb_name
    try:
        shutil.copyfile(image_path, thumb_path)
        return thumb_name
    except Exception:
        return None


def get_video_duration(video_path: Path):
    """Duración en segundos usando ffprobe, o None si no se pudo determinar."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            check=True, capture_output=True, timeout=15, text=True,
        )
        return float(result.stdout.strip())
    except Exception:
        return None


def make_image_with_audio(image_path: Path, audio_path: Path, max_seconds=None):
    """Convierte una imagen fija + una pista de audio en un video mp4.
    Facebook no permite adjuntar musica a una foto via API (el sticker de
    musica es solo de la app), asi que la musica se incrusta directo en un
    video: Facebook lo ve igual que cualquier video con audio."""
    out_name = f"{uuid.uuid4().hex}.mp4"
    out_path = UPLOADS_DIR / out_name
    cmd = [
        "ffmpeg", "-y", "-loop", "1", "-i", str(image_path), "-i", str(audio_path),
        "-c:v", "libx264", "-tune", "stillimage", "-c:a", "aac", "-b:a", "192k",
        "-pix_fmt", "yuv420p", "-shortest",
    ]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd.append(str(out_path))
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
        return out_path, None
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", "ignore")[-300:]
        return None, detail or "ffmpeg no pudo combinar la imagen con el audio."
    except Exception as exc:
        return None, str(exc)


def prepare_video_for_facebook(source_path: Path):
    """Crea una versión ligera y compatible de un video para Facebook.

    Los videos originales del proyecto llegan a 1440x2560 y ~20 Mbps. Aunque
    el contenedor sea MP4 válido, Facebook puede rechazar o cortar la subida
    de ese perfil desde la Graph API. Normalizamos siempre a H.264/AAC,
    yuv420p, 30 fps, ancho máximo de 1080 px y un bitrate controlado.

    Devuelve una copia temporal; nunca modifica el archivo de la biblioteca.
    """
    output_path = UPLOADS_DIR / f"{uuid.uuid4().hex}_facebook.mp4"
    video_filter = "scale=w='min(1080,iw)':h=-2:flags=lanczos,fps=30,format=yuv420p"
    cmd = [
        "ffmpeg", "-y", "-i", str(source_path),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", video_filter,
        # ``veryfast`` mantiene la app ágil en equipos sin codificador GPU;
        # ``crf``/``maxrate`` siguen dejando un archivo ligero para Facebook.
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
        "-b:v", "6M", "-maxrate", "7M", "-bufsize", "12M",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(output_path),
    ]
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        return None, "La preparación del video tardó demasiado; intenta con un archivo más corto."
    except subprocess.CalledProcessError as exc:
        output_path.unlink(missing_ok=True)
        detail = (exc.stderr or b"").decode("utf-8", "ignore")[-500:].strip()
        return None, detail or "ffmpeg no pudo preparar el video para Facebook."
    except Exception as exc:
        output_path.unlink(missing_ok=True)
        return None, str(exc)

    if not output_path.is_file() or output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        return None, "ffmpeg no generó un video válido para Facebook."
    return output_path, None


REEL_UPLOAD_MAX_RESUMES = 5
REEL_UPLOAD_RESUME_DELAY_SECONDS = 5


def reel_uploaded_bytes(video_id, token, default=0):
    """Pregunta a Facebook cuántos bytes del video ya recibió (para reanudar
    una subida cortada). Si no se puede saber, devuelve ``default``."""
    try:
        resp = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{video_id}",
            params={"fields": "status", "access_token": token},
            timeout=30,
        )
        phase = ((resp.json() or {}).get("status") or {}).get("uploading_phase") or {}
        return int(phase.get("bytes_transfered") or default)
    except Exception:
        return default


def upload_reel_binary(upload_url, token, video_id, path):
    """Sube el archivo ORIGINAL (sin recomprimir, calidad completa) a
    rupload.facebook.com. Se manda en streaming desde disco (nunca se carga
    entero en memoria) y, si la conexión se corta, se reanuda desde el último
    byte que Facebook confirmó (cabecera ``offset``). Devuelve None si todo
    salió bien o un mensaje de error."""
    size = Path(path).stat().st_size
    offset = 0
    last_error = None
    for _attempt in range(REEL_UPLOAD_MAX_RESUMES + 1):
        try:
            with open(path, "rb") as fh:
                fh.seek(offset)
                resp = requests.post(
                    upload_url,
                    headers={
                        "Authorization": f"OAuth {token}",
                        "offset": str(offset),
                        "file_size": str(size),
                        "Content-Type": "application/octet-stream",
                    },
                    data=fh,
                    timeout=(30, 1800),
                )
            try:
                body = resp.json()
            except ValueError:
                body = None
            if body and body.get("success"):
                return None
            snippet = (resp.text or "").strip().replace("\n", " ")[:200]
            last_error = f"Facebook no confirmó la subida del Reel (HTTP {resp.status_code}): {snippet or '(vacío)'}"
        except Exception as exc:
            last_error = f"Error de red subiendo el video: {exc}"
        offset = reel_uploaded_bytes(video_id, token, default=offset)
        time.sleep(REEL_UPLOAD_RESUME_DELAY_SECONDS)
    return last_error


def publish_feed_video_legacy(account, path, description, mode, scheduled_time):
    """Publica/programa un video por el endpoint clásico /videos.

    OJO: Facebook trata esto como un post de video normal, con alcance
    limitado más o menos a tus seguidores directos. NO entra al sistema de
    distribución/recomendación de Reels aunque el video sea vertical y
    Facebook lo etiquete como "Reel" en la interfaz. Se deja esta función
    solo como referencia/fallback; el flujo real en uso es
    publish_feed_reel, más abajo."""
    token = account["token"]
    fb_params = {"description": description, "access_token": token}
    scheduled_at_iso = None
    if mode == "later" and scheduled_time:
        try:
            dt = reloj.parsear(scheduled_time)
            fb_params["published"] = "false"
            fb_params["scheduled_publish_time"] = str(int(dt.timestamp()))
            scheduled_at_iso = reloj.a_local(dt).isoformat()
        except ValueError:
            pass
    prepared_path, prepare_error = prepare_video_for_facebook(path)
    if prepare_error:
        return None, "failed", scheduled_at_iso, prepare_error

    try:
        with open(prepared_path, "rb") as fh:
            resp_json, error = graph_api_post(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{account['id']}/videos",
                # La carga de video debe llevar un MIME explícito. Antes se
                # enviaba sin tipo y Facebook podía tratarla como binaria.
                data=fb_params,
                files={"source": (prepared_path.name, fh, "video/mp4")},
                timeout=600,
            )
    except Exception as exc:
        return None, "failed", scheduled_at_iso, str(exc)
    finally:
        prepared_path.unlink(missing_ok=True)

    if error:
        return None, "failed", scheduled_at_iso, error
    if resp_json.get("id"):
        status = "scheduled" if mode == "later" else "published"
        return resp_json["id"], status, scheduled_at_iso, None
    return None, "failed", scheduled_at_iso, (resp_json.get("error") or {}).get("message", "Facebook no devolvió un id de publicación.")


def publish_feed_reel(account, path, description, mode, scheduled_time,
                      collaborator=None, collab_result=None):
    """Publica un Reel real usando el flujo dedicado de Meta (video_reels):
    1) abrir sesión de subida, 2) subir el binario a rupload.facebook.com,
    3) publicar/programar. Esto SÍ entra al sistema de distribución y
    recomendación de Reels de Facebook -- a diferencia del endpoint clásico
    /videos, que solo llega a los seguidores directos de la página aunque
    el video sea vertical y se muestre etiquetado como "Reel"."""
    token = account["token"]
    page_id = account["id"]
    scheduled_at_iso = None
    scheduled_ts = None
    if mode == "later" and scheduled_time:
        try:
            dt = reloj.parsear(scheduled_time)
            scheduled_ts = str(int(dt.timestamp()))
            scheduled_at_iso = reloj.a_local(dt).isoformat()
        except ValueError:
            pass

    # Calidad completa: se sube el archivo ORIGINAL tal cual (ya no se
    # recomprime con ffmpeg; esa limitación venía del modo de prueba de la app).
    video_id = None
    try:
        # Paso 1: iniciar la sesión de subida del Reel.
        start_json, start_error = graph_api_post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_reels",
            data={"upload_phase": "start", "access_token": token},
            timeout=60,
        )
        if start_error:
            return None, "failed", scheduled_at_iso, start_error
        video_id = (start_json or {}).get("video_id")
        upload_url = (start_json or {}).get("upload_url")
        if not video_id or not upload_url:
            return None, "failed", scheduled_at_iso, (
                f"Facebook no devolvió video_id/upload_url al iniciar el Reel: {start_json}"
            )

        # Paso 2: subir el video ORIGINAL en streaming (con reanudación) a rupload.facebook.com.
        upload_error = upload_reel_binary(upload_url, token, video_id, path)
        if upload_error:
            return None, "failed", scheduled_at_iso, upload_error

        # Paso 3: publicar (o programar) el Reel ya subido.
        finish_params = {
            "upload_phase": "finish",
            "video_id": video_id,
            "description": description,
            "access_token": token,
        }
        if scheduled_ts:
            finish_params["video_state"] = "SCHEDULED"
            finish_params["scheduled_publish_time"] = scheduled_ts
        else:
            finish_params["video_state"] = "PUBLISHED"

        finish_json, finish_error = graph_api_post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_reels",
            data=finish_params,
            timeout=120,
        )
    except Exception as exc:
        return None, "failed", scheduled_at_iso, str(exc)

    if finish_error:
        return None, "failed", scheduled_at_iso, finish_error
    if (finish_json or {}).get("success", True):
        status = "scheduled" if scheduled_ts else "published"
        # Colaboración (opcional): invitar a la otra página con el video_id
        # del Reel. Un fallo aquí NO tumba la publicación; solo se reporta
        # en collab_result para guardarlo y poder reintentar.
        if collaborator and collab_result is not None:
            ok, link, err = invite_with_retries(
                account, video_id, collaborator["id"],
                retries=0 if scheduled_ts else COLLAB_INVITE_RETRIES,
            )
            collab_result.update({"ok": ok, "link": link, "error": err})
        return video_id, status, scheduled_at_iso, None
    return None, "failed", scheduled_at_iso, (
        (finish_json or {}).get("error") or {}
    ).get("message", "Facebook no confirmó la publicación del Reel.")


# Alias: todo el código existente llama a publish_feed_video; a partir de
# ahora eso significa "publicar como Reel real", que es lo que de verdad
# entra a la distribución algorítmica de Facebook.
publish_feed_video = publish_feed_reel


def image_upload_file(path: Path):
    """Arma el tuple (nombre, filehandle, content-type) para subirle una
    foto a Facebook. Algunas extensiones (.jfif, .jpe, típicas de imágenes
    guardadas desde el navegador) no las reconoce bien 'requests' solo, así
    que forzamos el content-type correcto para que la Graph API no la
    rechace o la reciba mal."""
    ext = path.suffix.lower()
    content_type = {
        ".jfif": "image/jpeg",
        ".jpe": "image/jpeg",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(ext, "image/jpeg")
    return (path.name, open(path, "rb"), content_type)


def publish_feed_photo(account, path, description, mode, scheduled_time):
    """Post normal de imagen al feed de la página."""
    token = account["token"]
    fb_params = {"message": description, "access_token": token}
    scheduled_at_iso = None
    if mode == "later" and scheduled_time:
        try:
            dt = reloj.parsear(scheduled_time)
            fb_params["published"] = "false"
            fb_params["scheduled_publish_time"] = str(int(dt.timestamp()))
            scheduled_at_iso = reloj.a_local(dt).isoformat()
        except ValueError:
            pass
    try:
        upload = image_upload_file(path)
        try:
            resp_json, error = graph_api_post(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{account['id']}/photos",
                data=fb_params, files={"source": upload}, timeout=120,
            )
        finally:
            upload[1].close()
    except Exception as exc:
        return None, "failed", scheduled_at_iso, str(exc)

    if error:
        return None, "failed", scheduled_at_iso, error
    if resp_json.get("id"):
        status = "scheduled" if mode == "later" else "published"
        return resp_json["id"], status, scheduled_at_iso, None
    return None, "failed", scheduled_at_iso, (resp_json.get("error") or {}).get("message", "Facebook no devolvió un id de publicación.")


def publish_photo_story(account, path):
    """Historia de foto: 1) sube la foto sin publicar, 2) la publica como historia."""
    token = account["token"]
    page_id = account["id"]
    try:
        upload = image_upload_file(path)
        try:
            upload_json, error = graph_api_post(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photos",
                data={"published": "false", "access_token": token},
                files={"source": upload}, timeout=120,
            )
        finally:
            upload[1].close()
    except Exception as exc:
        return None, str(exc)

    if error:
        return None, error
    if not upload_json.get("id"):
        return None, (upload_json.get("error") or {}).get("message", "No se pudo subir la foto a Facebook.")

    photo_id = upload_json["id"]
    try:
        publish_json, error = graph_api_post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photo_stories",
            data={"photo_id": photo_id, "access_token": token}, timeout=60,
        )
    except Exception as exc:
        return None, str(exc)

    if error:
        return None, error
    if publish_json.get("post_id"):
        return publish_json["post_id"], None
    return None, (publish_json.get("error") or {}).get("message", "No se pudo publicar la historia de foto.")


def publish_video_story(account, path):
    """Historia de video: sesión de subida -> subir bytes -> cerrar sesión (publica)."""
    token = account["token"]
    page_id = account["id"]

    try:
        start_json, error = graph_api_post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_stories",
            data={"upload_phase": "start", "access_token": token}, timeout=60,
        )
    except Exception as exc:
        return None, str(exc)

    if error:
        return None, error
    if not start_json.get("video_id"):
        return None, (start_json.get("error") or {}).get("message", "No se pudo iniciar la sesión de subida.")

    video_id = start_json["video_id"]
    upload_url = start_json.get("upload_url")
    if not upload_url:
        return None, "Facebook no devolvió una URL de subida para la historia."

    # Esta subida en particular no devuelve JSON (Facebook responde con un
    # cuerpo vacío/plano al terminar de recibir los bytes), así que aquí sí
    # revisamos directo el código HTTP en vez de pasar por graph_api_post.
    try:
        file_size = path.stat().st_size
        with open(path, "rb") as fh:
            file_bytes = fh.read()
        upload_resp = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=file_bytes, timeout=600,
        )
    except Exception as exc:
        return None, str(exc)

    if not upload_resp.ok:
        return None, f"Error subiendo el video de la historia (HTTP {upload_resp.status_code})."

    try:
        finish_json, error = graph_api_post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_stories",
            data={"upload_phase": "finish", "video_id": video_id, "access_token": token}, timeout=60,
        )
    except Exception as exc:
        return None, str(exc)

    if error:
        return None, error
    if finish_json.get("success"):
        return finish_json.get("post_id"), None
    return None, (finish_json.get("error") or {}).get("message", "No se pudo publicar la historia de video.")


def run_library_publish(conn, entry, account):
    """Publica AHORA MISMO un ítem de la biblioteca (usado tanto para 'publicar
    ya' como por el scheduler local cuando le toca el turno a una historia).
    Reutiliza las mismas funciones de publicación del flujo manual, y deja
    huella tanto en 'publications' (para el calendario) como en el propio
    registro de 'media_library'."""
    path = media_path(entry)
    content_type = entry["content_type"] or entry["media_type"]
    description = entry["description"] or ""
    story_media_type = entry["story_media_type"]

    is_video_asset = content_type == "video" or (content_type == "historia" and story_media_type == "video")
    thumb_name = make_thumbnail(path) if is_video_asset else copy_image_thumbnail(path)

    collab_account = None
    collab_result = {}
    if content_type == "video":
        if entry["collab_page_id"]:
            collab_account = find_collaborator_account(entry["collab_page_id"], account["id"])
        fb_post_id, status, _, error_message = publish_feed_video(
            account, path, description, "now", None,
            collaborator=collab_account, collab_result=collab_result)
        resolved_content_type = "video"
    elif content_type == "imagen":
        fb_post_id, status, _, error_message = publish_feed_photo(account, path, description, "now", None)
        resolved_content_type = "imagen"
    elif content_type == "historia":
        if story_media_type == "video":
            fb_post_id, error_message = publish_video_story(account, path)
            resolved_content_type = "historia_video"
        else:
            fb_post_id, error_message = publish_photo_story(account, path)
            resolved_content_type = "historia_foto"
        status = "published" if fb_post_id else "failed"
    else:
        fb_post_id, status, error_message = None, "failed", "Tipo de contenido no reconocido."

    now_iso = datetime.now(timezone.utc).isoformat()
    # Programacion propia: al programar ya se creo su fila en 'publications' (status
    # 'scheduled', sin fb_post_id) para el calendario y el semaforo. Aqui se ACTUALIZA esa
    # misma fila (publicada o fallida) en vez de crear otra.
    previa = None
    if entry["publication_id"]:
        previa = conn.execute(
            "SELECT id FROM publications WHERE id = ? AND status = 'scheduled' AND fb_post_id IS NULL",
            (entry["publication_id"],),
        ).fetchone()
    if previa:
        conn.execute(
            """UPDATE publications SET thumbnail_path=?, published_at=?, fb_post_id=?, status=?,
               mode='auto', error_message=?, content_type=? WHERE id=?""",
            (thumb_name, now_iso if status == "published" else None, fb_post_id, status,
             error_message, resolved_content_type, previa["id"]),
        )
        publication_id = previa["id"]
    else:
        cur = conn.execute(
            """INSERT INTO publications
               (page_name, page_id, description, thumbnail_path, created_at,
                scheduled_at, published_at, fb_post_id, status, mode, publisher,
                error_message, content_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (account["name"], account["id"], description, thumb_name, now_iso,
             entry["scheduled_at"], now_iso if status == "published" else None,
             fb_post_id, status, "auto" if entry["schedule_kind"] == "local" else "now",
             "Biblioteca", error_message, resolved_content_type),
        )
        publication_id = cur.lastrowid
    save_collab_result(conn, publication_id, collab_account, collab_result)

    if status == "published":
        conn.execute(
            """UPDATE media_library SET status='publicado', published_at=?, fb_post_id=?,
               publication_id=?, error_message=NULL WHERE id=?""",
            (now_iso, fb_post_id, publication_id, entry["id"]),
        )
        move_library_entry(conn, entry, "publicados")
    else:
        conn.execute(
            "UPDATE media_library SET status='fallido', error_message=? WHERE id=?",
            (error_message, entry["id"]),
        )
        move_library_entry(conn, entry, "fallidos")
    conn.commit()
    return status, error_message


def schedule_native_enabled():
    """True solo si SCHEDULE_NATIVE=1: videos/fotos se programan DENTRO de Facebook
    (scheduled_publish_time). Por defecto es False: todo se programa en nuestro sistema
    y se publica a su hora, como una publicacion normal (evita el castigo de alcance
    que se nota al programar muchos videos de golpe en Facebook)."""
    return str(read_env_vars().get("SCHEDULE_NATIVE") or "").strip().lower() in ("1", "true", "si", "yes")


def schedule_library_item(entry_id, content_type, story_media_type, description, mode, scheduled_at_str,
                          collab_page_name=None):
    """Programa o publica ya un ítem de la biblioteca.
    - Todo 'later' (video, Reel, foto e historia) queda marcado como 'programado'
      con schedule_kind='local' y el scheduler de fondo (local_scheduler_loop) lo
      publica de verdad cuando llega la hora. Facebook lo ve como una publicacion
      normal hecha en ese momento.
    - Solo si SCHEDULE_NATIVE=1, Video / Imagen 'later' se programan dentro de
      Facebook (scheduled_publish_time), como antes."""
    conn = get_db()
    entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
    if not entry:
        conn.close()
        return {"ok": False, "message": "Ese archivo ya no está en la biblioteca."}, 404
    if entry["status"] not in ("pendiente", "fallido"):
        conn.close()
        return {"ok": False, "message": "Ese archivo ya está programado o publicado."}, 400

    accounts = load_accounts()
    account = next((a for a in accounts if a["id"] == entry["page_id"]), None)
    if not account or not account["token"]:
        conn.close()
        return {"ok": False, "message": "No se encontró el token de esa página."}, 400

    if not archivo_local_existe(entry):
        conn.close()
        return {"ok": False, "message": _mensaje_archivo_en_otra_pc(entry)}, 400

    # Colaboración (solo Reels/videos): la página colaboradora debe ser OTRA
    # página configurada en el .env.
    collab_account = None
    if collab_page_name:
        if content_type != "video":
            conn.close()
            return {"ok": False, "message": "Solo los videos (Reels) admiten una página colaboradora."}, 400
        collab_account = find_collaborator_account(collab_page_name, account["id"])
        if not collab_account:
            conn.close()
            return {"ok": False, "message": (
                f"No encontré una página colaboradora llamada «{collab_page_name}» "
                f"(o es la misma página donde se publica).")}, 400

    conn.execute(
        """UPDATE media_library SET content_type=?, story_media_type=?, description=?,
           collab_page_id=?, collab_page_name=? WHERE id=?""",
        (content_type, story_media_type, description,
         collab_account["id"] if collab_account else None,
         collab_account["name"] if collab_account else None, entry_id),
    )
    conn.commit()

    if mode == "now":
        entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
        status, error_message = run_library_publish(conn, entry, account)
        conn.close()
        if status != "published":
            return {"ok": False, "message": error_message or "No se pudo publicar."}, 502
        return {"ok": True, "status": "publicado"}, 200

    if not scheduled_at_str:
        conn.close()
        return {"ok": False, "message": "Falta la fecha/hora de programación."}, 400
    try:
        scheduled_dt = reloj.a_local(scheduled_at_str)
    except ValueError:
        conn.close()
        return {"ok": False, "message": "Fecha/hora inválida."}, 400

    entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
    can_schedule_native = content_type in ("video", "imagen") and schedule_native_enabled()

    if can_schedule_native:
        path = media_path(entry)
        publisher_fn = publish_feed_video if content_type == "video" else publish_feed_photo
        collab_result = {}
        if content_type == "video":
            fb_post_id, status, scheduled_at_iso, error_message = publisher_fn(
                account, path, description, "later", scheduled_at_str,
                collaborator=collab_account, collab_result=collab_result)
        else:
            fb_post_id, status, scheduled_at_iso, error_message = publisher_fn(
                account, path, description, "later", scheduled_at_str)

        if status != "scheduled":
            conn.execute(
                "UPDATE media_library SET status='fallido', error_message=? WHERE id=?",
                (error_message, entry_id),
            )
            conn.commit()
            conn.close()
            return {"ok": False, "message": error_message or "No se pudo programar en Facebook."}, 502

        now_iso = datetime.now(timezone.utc).isoformat()
        thumb_name = make_thumbnail(path) if content_type == "video" else copy_image_thumbnail(path)
        cur = conn.execute(
            """INSERT INTO publications
               (page_name, page_id, description, thumbnail_path, created_at,
                scheduled_at, published_at, fb_post_id, status, mode, publisher,
                error_message, content_type)
               VALUES (?, ?, ?, ?, ?, ?, NULL, ?, 'scheduled', 'later', 'Biblioteca', NULL, ?)""",
            (account["name"], account["id"], description, thumb_name, now_iso,
             scheduled_at_iso, fb_post_id, content_type),
        )
        publication_id = cur.lastrowid
        save_collab_result(conn, publication_id, collab_account, collab_result)
        conn.execute(
            """UPDATE media_library SET status='programado', schedule_kind='nativo',
               scheduled_at=?, fb_post_id=?, publication_id=?, error_message=NULL WHERE id=?""",
            (scheduled_at_iso, fb_post_id, publication_id, entry_id),
        )
        move_library_entry(conn, entry, "programados")
        conn.commit()
        conn.close()
        return {"ok": True, "status": "programado", "schedule_kind": "nativo"}, 200

    # Programacion propia: queda para el scheduler de fondo, que la publica a su hora.
    publication_id = None
    if content_type in ("video", "imagen"):
        # Fila en 'publications' para que salga en el calendario y cuente en el semaforo.
        # Sin fb_post_id: nada la confunde con algo que Facebook ya tenga (sync_scheduled_publications
        # solo mira las que traen fb_post_id), y solo run_library_publish la pasa a 'published'.
        # Sin miniatura si el archivo vive en Drive (no se descarga hasta que toque publicarlo).
        thumb_name = None
        if not (entry["relative_path"] or "").startswith(DRIVE_PREFIX):
            try:
                path = media_path(entry)
                thumb_name = make_thumbnail(path) if content_type == "video" else copy_image_thumbnail(path)
            except Exception:
                thumb_name = None
        cur = conn.execute(
            """INSERT INTO publications
               (page_name, page_id, description, thumbnail_path, created_at,
                scheduled_at, published_at, fb_post_id, status, mode, publisher,
                error_message, content_type)
               VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, 'scheduled', 'later', 'Biblioteca', NULL, ?)""",
            (account["name"], account["id"], description, thumb_name,
             datetime.now(timezone.utc).isoformat(), scheduled_dt.isoformat(), content_type),
        )
        publication_id = cur.lastrowid
        save_collab_result(conn, publication_id, collab_account, {})
    conn.execute(
        """UPDATE media_library SET status='programado', schedule_kind='local',
           scheduled_at=?, publication_id=?, error_message=NULL WHERE id=?""",
        (scheduled_dt.isoformat(), publication_id, entry_id),
    )
    move_library_entry(conn, entry, "programados")
    conn.commit()
    conn.close()
    return {"ok": True, "status": "programado", "schedule_kind": "local"}, 200


def cancel_library_item(entry_id):
    """Cancela un item 'programado' y lo devuelve a 'pendiente'.
    - Programacion propia (schedule_kind='local'): solo se quita de nuestro sistema.
    - Programada dentro de Facebook (schedule_kind='nativo'): se borra PRIMERO en Facebook y solo si
      eso sale bien se quita del sistema; si Facebook falla, no se toca nada (sigue programada).
    - Clip del banco de historias ('banco:...'): se borra el registro de uso (el clip original no se toca).
    Devuelve ({ok, message}, codigo)."""
    conn = get_db()
    try:
        entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
        if not entry or entry["status"] != "programado":
            return {"ok": False, "message": "Ese archivo ya no está programado."}, 404
        es_banco = str(entry["file_hash"] or "").startswith("banco:")
        if entry["schedule_kind"] == "nativo" and entry["fb_post_id"]:
            account = next((a for a in load_accounts() if a["id"] == entry["page_id"]), None)
            if not account or not account["token"]:
                return {"ok": False, "message": "No hay token de esa página para borrarla en Facebook."}, 400
            try:
                r = requests.delete(f"https://graph.facebook.com/{GRAPH_VERSION}/{entry['fb_post_id']}",
                                    params={"access_token": account["token"]}, timeout=60)
                body = r.json() if r.content else {}
            except (requests.RequestException, ValueError) as exc:
                return {"ok": False, "message": f"No pude hablar con Facebook: {exc}"}, 502
            if r.status_code != 200 or body.get("success") is False:
                msg = (body.get("error") or {}).get("message") or f"Facebook respondió {r.status_code}."
                return {"ok": False, "message": "Facebook no dejó borrarla: " + msg}, 502
        # Candado: solo si sigue 'programado' (el scheduler pudo publicarla justo ahora).
        if es_banco:
            cur = conn.execute("DELETE FROM media_library WHERE id = ? AND status = 'programado'", (entry["id"],))
        else:
            cur = conn.execute(
                """UPDATE media_library SET status='pendiente', schedule_kind=NULL, scheduled_at=NULL,
                   publication_id=NULL, fb_post_id=NULL, error_message=NULL WHERE id=? AND status='programado'""",
                (entry["id"],))
        if not cur.rowcount:
            conn.rollback()
            return {"ok": False, "message": "Cambió de estado mientras la cancelaba (quizá ya se publicó)."}, 409
        if entry["publication_id"]:
            conn.execute("UPDATE publications SET status='eliminada' WHERE id=? AND status='scheduled'",
                         (entry["publication_id"],))
        if not es_banco:
            move_library_entry(conn, entry, "pendientes")
        conn.commit()
        return {"ok": True, "archivo": entry["file_name"], "pagina": entry["page_name"]}, 200
    finally:
        conn.close()


def mark_library_item_published(entry_id):
    """Marca un ítem 'pendiente' (o 'fallido') como YA publicado por fuera
    de la app -manualmente, en algún momento anterior-, sin tocar Facebook
    para nada: no sube, no programa, no llama a la Graph API. Solo pone al
    día el estado en la base de datos y mueve el archivo a 'publicados'."""
    conn = get_db()
    entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
    if not entry:
        conn.close()
        return {"ok": False, "message": "Ese archivo ya no está en la biblioteca."}, 404
    if entry["status"] not in ("pendiente", "fallido"):
        conn.close()
        return {"ok": False, "message": "Ese archivo ya está programado o publicado."}, 400

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """UPDATE media_library SET status='publicado', published_at=?,
           fb_post_id='manual', error_message=NULL WHERE id=?""",
        (now_iso, entry_id),
    )
    entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
    move_library_entry(conn, entry, "publicados")
    conn.commit()
    conn.close()
    return {"ok": True, "status": "publicado"}, 200


# ---------------------------------------------------------------------------
# Historias programadas que se quedaron sin salir porque la app estaba cerrada.
# Facebook no deja programar historias: las sube esta app a su hora. Si al volver
# a abrirla ya pasaron mas de STORY_LATE_GRACE_MINUTES (en el .env; por defecto
# 15), NO se publican solas -una historia que sale horas tarde ya no es la que se
# planeo-: se avisa en pantalla y el usuario decide con "Publicar ahora".
# ---------------------------------------------------------------------------
def story_late_grace_minutes():
    try:
        n = int(str(read_env_vars().get("STORY_LATE_GRACE_MINUTES") or "").strip() or 15)
    except ValueError:
        n = 15
    return max(1, n)


def _late_cutoff_iso():
    return (reloj.ahora_local() - timedelta(minutes=story_late_grace_minutes())).isoformat()


def due_local_stories(conn):
    """Historias locales cuya hora ya llego y se retrasaron poco: el scheduler
    las publica solo."""
    return conn.execute(
        """SELECT * FROM media_library
           WHERE status='programado' AND schedule_kind='local'
             AND scheduled_at <= ? AND scheduled_at >= ?
           ORDER BY scheduled_at, id""",
        (reloj.ahora_local().isoformat(), _late_cutoff_iso()),
    ).fetchall()


def overdue_local_stories(conn):
    """Historias locales que NO salieron a su hora y ya pasaron la tolerancia.
    Solo cuentan las que tienen su archivo en ESTA PC (las de la otra PC se
    avisan alla)."""
    rows = conn.execute(
        """SELECT * FROM media_library
           WHERE status='programado' AND schedule_kind='local' AND scheduled_at < ?
           ORDER BY scheduled_at, id""",
        (_late_cutoff_iso(),),
    ).fetchall()
    now = reloj.ahora_local()
    items = []
    for r in rows:
        if not archivo_local_existe(r):
            continue
        try:
            late = max(0, int((now - datetime.fromisoformat(r["scheduled_at"])).total_seconds() // 60))
        except (TypeError, ValueError):
            late = None
        items.append({"id": r["id"], "page_name": r["page_name"], "file_name": r["file_name"],
                      "scheduled_at": r["scheduled_at"], "minutes_late": late})
    return items


_overdue_job_lock = threading.Lock()
_overdue_job = {"running": False, "total": 0, "done": 0, "results": [], "finished_at": None}


def _overdue_job_run(ids):
    """Hilo: publica una por una las historias vencidas, con la misma pausa que
    el resto de los lotes para no saturar a Facebook."""
    try:
        for i, entry_id in enumerate(ids):
            if i > 0:
                time.sleep(BULK_PUBLISH_DELAY_SECONDS)
            res = {"id": entry_id, "file_name": None, "page_name": None, "ok": False, "message": ""}
            conn = get_db()
            try:
                entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
                if (not entry or entry["status"] != "programado"
                        or entry["schedule_kind"] != "local" or not archivo_local_existe(entry)):
                    res["message"] = "Ya no estaba programada en esta PC."
                else:
                    res["file_name"], res["page_name"] = entry["file_name"], entry["page_name"]
                    account = next((a for a in load_accounts() if a["id"] == entry["page_id"]), None)
                    if not account or not account["token"]:
                        res["message"] = "No se encontró el token de esa página."
                    else:
                        status, err = run_library_publish(conn, entry, account)
                        res["ok"] = status == "published"
                        res["message"] = "" if res["ok"] else (err or "No se pudo publicar.")
            except Exception as exc:
                res["message"] = str(exc)
            finally:
                conn.close()
            _overdue_job["results"].append(res)
            _overdue_job["done"] += 1
    finally:
        _overdue_job["running"] = False
        _overdue_job["finished_at"] = reloj.ahora_local().isoformat()


@app.get("/api/stories/overdue")
def api_stories_overdue():
    conn = get_db()
    try:
        items = overdue_local_stories(conn)
    finally:
        conn.close()
    job = dict(_overdue_job)
    job["results"] = list(_overdue_job["results"])
    return jsonify({"items": items, "grace_minutes": story_late_grace_minutes(),
                    "delay_seconds": BULK_PUBLISH_DELAY_SECONDS, "job": job})


@app.post("/api/stories/overdue/publish")
def api_stories_overdue_publish():
    with _overdue_job_lock:
        if _overdue_job["running"]:
            return jsonify({"ok": False, "message": "Ya se están publicando."}), 409
        conn = get_db()
        try:
            items = overdue_local_stories(conn)
        finally:
            conn.close()
        if not items:
            return jsonify({"ok": False, "message": "No hay historias vencidas por publicar."}), 404
        _overdue_job.update({"running": True, "total": len(items), "done": 0,
                             "results": [], "finished_at": None})
        threading.Thread(target=_overdue_job_run, args=([it["id"] for it in items],), daemon=True).start()
    return jsonify({"ok": True, "total": len(items)})


@app.post("/api/stories/overdue/discard")
def api_stories_overdue_discard():
    """Quita de la programacion las historias vencidas SIN publicarlas.
    - Clip del banco (file_hash 'banco:...'): se borra ese registro de uso; el
      clip original sigue disponible en el banco (nunca se toca el archivo).
    - Archivo normal de la biblioteca: vuelve a 'pendiente' y a su carpeta
      'pendientes', listo para programarlo otra vez."""
    with _overdue_job_lock:
        if _overdue_job["running"]:
            return jsonify({"ok": False, "message": "Se están publicando ahora mismo; espera a que termine."}), 409
        conn = get_db()
        try:
            deleted = returned = 0
            for it in overdue_local_stories(conn):
                entry = conn.execute("SELECT * FROM media_library WHERE id = ?", (it["id"],)).fetchone()
                if not entry or entry["status"] != "programado" or entry["schedule_kind"] != "local":
                    continue
                if str(entry["file_hash"] or "").startswith("banco:"):
                    conn.execute("DELETE FROM media_library WHERE id = ?", (entry["id"],))
                    deleted += 1
                else:
                    if entry["publication_id"]:
                        conn.execute(
                            "UPDATE publications SET status='eliminada' "
                            "WHERE id=? AND status='scheduled' AND fb_post_id IS NULL",
                            (entry["publication_id"],),
                        )
                    conn.execute(
                        """UPDATE media_library SET status='pendiente', schedule_kind=NULL,
                           scheduled_at=NULL, publication_id=NULL, error_message=NULL WHERE id=?""",
                        (entry["id"],),
                    )
                    move_library_entry(conn, entry, "pendientes")
                    returned += 1
            conn.commit()
        finally:
            conn.close()
    return jsonify({"ok": True, "banco": deleted, "pendientes": returned})


def local_scheduler_loop():
    """Hilo de fondo: cada minuto revisa si hay historias programadas
    (schedule_kind='local', porque Facebook no las deja programar vía API)
    cuya hora ya llegó, y las publica en ese momento exacto. De paso, cada
    vuelta también sincroniza las publicaciones programadas de forma
    NATIVA en Facebook (fotos/videos) que ya se publicaron solas allá pero
    nuestra base todavía no sabe -ver sync_scheduled_publications-, para
    que el estado local se mantenga al día sin depender de que alguien
    entre a la pestaña de Análisis y le dé a "Refrescar"."""
    while True:
        if not process_lock.is_holder():  # otra instancia es la duena de los bucles
            time.sleep(10)
            continue
        try:
            sync_scheduled_publications()
        except Exception as exc:
            print(f"[scheduler local] error sincronizando programadas nativas: {exc}")
        try:
            conn = get_db()
            # Solo las que se retrasaron poco. Las que quedaron vencidas porque la
            # app estaba cerrada NO se publican solas: las maneja el aviso de
            # "Publicar ahora" (ver overdue_local_stories).
            due = due_local_stories(conn)
            accounts = load_accounts()
            for i, entry in enumerate(due):
                if i > 0:
                    time.sleep(BULK_PUBLISH_DELAY_SECONDS)
                if not archivo_local_existe(entry):
                    continue  # el archivo está en la otra PC: allá se publica
                account = next((a for a in accounts if a["id"] == entry["page_id"]), None)
                if account:
                    run_library_publish(conn, entry, account)
            conn.close()
        except Exception as exc:
            print(f"[scheduler local] error: {exc}")
        time.sleep(60)


@app.post("/api/publish")
def api_publish():
    accounts = load_accounts()
    try:
        account_index = int(request.form.get("account_index", "-1"))
    except ValueError:
        account_index = -1
    if account_index < 0 or account_index >= len(accounts):
        return jsonify({"ok": False, "message": "Cuenta inválida."}), 400

    account = accounts[account_index]
    if not account["id"] or not account["token"]:
        return jsonify({"ok": False, "message": "Falta ID o token de esta cuenta en el .env."}), 400

    media_file = request.files.get("source")
    if not media_file:
        return jsonify({"ok": False, "message": "No se recibió el archivo."}), 400

    content_type = request.form.get("content_type", "video")  # video | imagen | historia
    story_media_type = request.form.get("story_media_type", "video")  # video | foto (solo si content_type=historia)
    description = request.form.get("description", "").strip()
    mode = request.form.get("mode", "now")
    scheduled_time = request.form.get("scheduled_time", "").strip()
    publisher = request.form.get("publisher", "").strip() or "Sin nombre"

    temp_name = f"{uuid.uuid4().hex}_{media_file.filename}"
    temp_path = UPLOADS_DIR / temp_name
    media_file.save(temp_path)

    # Música opcional: solo aplica cuando el archivo principal es una imagen
    # (Imagen normal, o Historia de foto). Facebook no permite adjuntar el
    # sticker de música de la app vía API, así que la incrustamos nosotros
    # con ffmpeg y el resultado se publica como video (con audio real).
    original_content_type = content_type
    used_music = False
    music_file = request.files.get("music")
    is_image_primary = content_type == "imagen" or (content_type == "historia" and story_media_type == "foto")

    if music_file and music_file.filename and is_image_primary:
        music_name = f"{uuid.uuid4().hex}_{music_file.filename}"
        music_path = UPLOADS_DIR / music_name
        music_file.save(music_path)

        max_seconds = 60 if content_type == "historia" else None
        combined_path, ffmpeg_error = make_image_with_audio(temp_path, music_path, max_seconds=max_seconds)

        try:
            temp_path.unlink(missing_ok=True)
            music_path.unlink(missing_ok=True)
        except Exception:
            pass

        if not combined_path:
            return jsonify({
                "ok": False,
                "message": ffmpeg_error or "No se pudo combinar la imagen con el audio.",
            }), 500

        temp_path = combined_path
        used_music = True
        if content_type == "imagen":
            content_type = "video"
        else:
            story_media_type = "video"

    # Facebook no admite programar historias vía API, ni ponerles descripción.
    if content_type == "historia":
        mode = "now"

    # Límite real de Facebook: una historia de video no puede pasar de 60s.
    if content_type == "historia" and story_media_type == "video":
        duration = get_video_duration(temp_path)
        if duration is not None and duration > 60:
            temp_path.unlink(missing_ok=True)
            return jsonify({
                "ok": False,
                "message": f"El video dura {duration:.0f}s. Facebook no permite historias de más de 60 segundos.",
            }), 400

    is_video_asset = content_type == "video" or (content_type == "historia" and story_media_type == "video")
    thumb_name = make_thumbnail(temp_path) if is_video_asset else copy_image_thumbnail(temp_path)

    scheduled_at_iso = None
    error_message = None
    fb_post_id = None
    status = "failed"
    resolved_content_type = content_type

    # Colaboración opcional (solo Reels): otra página a la que se invita.
    collab_name = request.form.get("collaborator", "").strip()
    collab_account = None
    collab_result = {}
    if collab_name and content_type == "video":
        collab_account = find_collaborator_account(collab_name, account["id"])
        if not collab_account:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass
            return jsonify({"ok": False, "message": f"No encontré la página colaboradora «{collab_name}» (o es la misma página que publica)."}), 400

    if content_type == "video":
        fb_post_id, status, scheduled_at_iso, error_message = publish_feed_video(
            account, temp_path, description, mode, scheduled_time,
            collaborator=collab_account, collab_result=collab_result)
        if used_music and original_content_type == "imagen":
            resolved_content_type = "imagen_con_musica"
    elif content_type == "imagen":
        fb_post_id, status, scheduled_at_iso, error_message = publish_feed_photo(
            account, temp_path, description, mode, scheduled_time)
    elif content_type == "historia":
        if story_media_type == "video":
            resolved_content_type = "historia_video_con_musica" if used_music else "historia_video"
            fb_post_id, error_message = publish_video_story(account, temp_path)
        else:
            resolved_content_type = "historia_foto"
            fb_post_id, error_message = publish_photo_story(account, temp_path)
        status = "published" if fb_post_id else "failed"
    else:
        error_message = "Tipo de contenido no reconocido."

    try:
        temp_path.unlink(missing_ok=True)
    except Exception:
        pass

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    cur = conn.execute(
        """INSERT INTO publications
           (page_name, page_id, description, thumbnail_path, created_at,
            scheduled_at, published_at, fb_post_id, status, mode, publisher,
            error_message, content_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (account["name"], account["id"], description, thumb_name, now_iso,
         scheduled_at_iso, now_iso if status == "published" else None,
         fb_post_id, status, mode, publisher, error_message, resolved_content_type),
    )
    conn.commit()
    record_id = cur.lastrowid
    if collab_account and status != "failed":
        save_collab_result(conn, record_id, collab_account, collab_result)
    conn.commit()
    conn.close()

    if status == "failed":
        return jsonify({"ok": False, "message": error_message or "Error desconocido.", "record_id": record_id}), 502

    return jsonify({
        "ok": True,
        "fb_id": fb_post_id,
        "record_id": record_id,
        "thumbnail_url": f"/media/thumbnails/{thumb_name}" if thumb_name else None,
        "status": status,
        "content_type": resolved_content_type,
        "collaborator": collab_account["name"] if collab_account else None,
        "collab_ok": collab_result.get("ok") if collab_account else None,
        "collab_error": collab_result.get("error") if collab_account else None,
    })


def archivo_local_existe(row):
    """True si el archivo de este ítem está físicamente en ESTA PC. Los ítems
    cuyo archivo vive en la otra PC no son 'faltantes': solo están allá."""
    try:
        rel = row["relative_path"]
    except (KeyError, IndexError):
        return False
    if rel and rel.startswith(DRIVE_PREFIX):
        return True  # vive en Drive; se descarga al publicar
    return bool(rel) and (LIBRARY_DIR / rel).is_file()


def _dueno_pc(row):
    try:
        return row["owner_pc"] or "la otra PC"
    except (KeyError, IndexError):
        return "la otra PC"


def _mensaje_archivo_en_otra_pc(row):
    return (f"Este archivo no está en esta PC: está en {_dueno_pc(row)}. "
            "Su estado se comparte, pero publicarlo o programarlo se hace desde la PC que tiene el archivo "
            "(o copia el video a la carpeta 'pendientes' de esta PC).")


@app.get("/api/library")
def api_library():
    """Escanea las carpetas 'pendientes' de cada página (por si hay archivos
    nuevos) y devuelve todo lo que hay en la biblioteca. Filtrable por
    ?page_index=N para ver solo una página."""
    scan_library()
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM media_library ORDER BY added_at DESC"
    ).fetchall()]
    conn.close()
    for r in rows:
        r["archivo_local"] = archivo_local_existe(r)
        r["en_otra_pc"] = (not r["archivo_local"]) and r["status"] in ("pendiente", "fallido", "programado", "publicado")
        r["owner_pc"] = r.get("owner_pc")

    page_index = request.args.get("page_index")
    if page_index is not None:
        try:
            page_id = load_accounts()[int(page_index)]["id"]
            rows = [r for r in rows if r["page_id"] == page_id]
        except (ValueError, IndexError):
            pass
    return jsonify(rows)


_drive_scan_lock = threading.Lock()


@app.post("/api/library/sync-drive")
def api_library_sync_drive():
    """Boton 'Escanear': lee Drive ahora, sin esperar el ciclo de 5 minutos, y registra lo nuevo
    en la biblioteca. Hace lo mismo que el hilo de fondo: registro_videos.escanear() + scan_library().
    Un archivo que Drive modifico hace menos de DRIVE_ESPERA_SUBIDA segundos (20 por defecto)
    se omite porque aun se esta subiendo; entra en el siguiente escaneo."""
    if not _drive_scan_lock.acquire(blocking=False):
        return jsonify({"ok": True, "ocupado": True, "nuevos": 0, "actualizados": 0,
                        "message": "Ya se esta leyendo Drive; espera unos segundos y vuelve a pulsar."})
    try:
        r = registro_videos.escanear() or {}
        scan_library()
        return jsonify({"ok": True, "nuevos": r.get("nuevos", 0), "actualizados": r.get("actualizados", 0),
                        "sin_carpeta": r.get("sin_carpeta", [])})
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] escaneo manual fallo: {exc}")
        return jsonify({"ok": False, "error": f"No se pudo leer Drive: {str(exc)[:200]}"}), 500
    finally:
        _drive_scan_lock.release()


@app.post("/api/library/<int:entry_id>/schedule")
def api_library_schedule(entry_id):
    """Programa (o publica ya) un ítem de la biblioteca.
    Body JSON: content_type ('video'|'imagen'|'historia'),
    story_media_type ('video'|'foto', solo si es historia), description,
    mode ('now'|'later'), scheduled_at (ISO, solo si mode='later')."""
    data = request.get_json(force=True, silent=True) or {}
    content_type = data.get("content_type", "video")
    story_media_type = data.get("story_media_type")
    description = (data.get("description") or "").strip()
    mode = data.get("mode", "now")
    scheduled_at_str = data.get("scheduled_at")
    result, code = schedule_library_item(
        entry_id, content_type, story_media_type, description, mode, scheduled_at_str,
        collab_page_name=data.get("collaborator"))
    return jsonify(result), code


@app.delete("/api/library/<int:entry_id>")
def api_library_delete(entry_id):
    """Quita un ítem del control de la biblioteca (no borra el archivo del
    disco; si sigue en 'pendientes' se volverá a detectar en el próximo
    escaneo)."""
    conn = get_db()
    _fila = conn.execute("SELECT * FROM media_library WHERE id = ?", (entry_id,)).fetchone()
    if _fila:
        _rc.registrar_borrado_media(conn, _fila)
    conn.execute("DELETE FROM media_library WHERE id = ?", (entry_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/library/<int:entry_id>/mark-published")
def api_library_mark_published(entry_id):
    """Marca a mano un ítem pendiente como ya publicado (por fuera de la
    app), sin llamar a Facebook. Para poner al día la biblioteca cuando el
    contenido ya se subió antes de tener este sistema."""
    result, code = mark_library_item_published(entry_id)
    return jsonify(result), code


@app.post("/api/library/apply-mark-published")
def api_library_apply_mark_published():
    """Ejecuta un lote de 'marcar como ya publicado' que el usuario
    confirmó desde el chat del Asistente (bloque <MARK_PUBLISHED>)."""
    data = request.get_json(force=True, silent=True) or {}
    ids = data.get("media_ids") or []
    results = []
    for raw_id in ids:
        try:
            entry_id = int(raw_id)
        except (TypeError, ValueError):
            results.append({"media_id": raw_id, "ok": False, "message": "id inválido"})
            continue
        result, _code = mark_library_item_published(entry_id)
        results.append({"media_id": entry_id, **result})
    return jsonify({"ok": all(r.get("ok") for r in results), "results": results})


@app.get("/api/publications")
def api_publications():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM publications WHERE status != 'eliminada' OR status IS NULL ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.get("/api/publications/<int:pub_id>")
def api_publication_detail(pub_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM publications WHERE id = ?", (pub_id,)).fetchone()
    conn.close()
    if not row:
        abort(404)
    return jsonify(dict(row))


@app.post("/api/publications/<int:pub_id>/collab-invite")
def api_publication_collab_invite(pub_id):
    """Reenvía a mano la invitación de colaborador de un Reel ya publicado
    (cuando la primera vez falló o quedó pendiente)."""
    conn = get_db()
    row = conn.execute("SELECT * FROM publications WHERE id = ?", (pub_id,)).fetchone()
    if not row:
        conn.close()
        abort(404)
    if not row["collab_page_id"]:
        conn.close()
        return jsonify({"ok": False, "message": "Esta publicación no tiene página colaboradora."}), 400
    if row["status"] != "published" or not row["fb_post_id"] or row["fb_post_id"] == "manual":
        conn.close()
        return jsonify({"ok": False, "message": "El Reel todavía no está publicado en Facebook."}), 400
    account = next((a for a in load_accounts() if a["id"] == row["page_id"]), None)
    if not account or not account["token"]:
        conn.close()
        return jsonify({"ok": False, "message": "No se encontró el token de esa página."}), 400
    ok, err = retry_pending_collab_invite(conn, row, account)
    conn.commit()
    conn.close()
    if not ok:
        return jsonify({"ok": False, "message": err or "No se pudo enviar la invitación."}), 502
    return jsonify({"ok": True})


_COLLAB_INFO_CACHE = {}
_COLLAB_INFO_TTL = 120


def _collab_invite_info(pub_id, page_id, video_id, collab_page_id, collab_page_name, accounts_loader):
    """Consulta GET /{video}/collaborators con el token de la página que publicó y
    devuelve {"status": 'Pending'/'Accepted'/..., "link": enlace vigente} para la
    página colaboradora. None si no se pudo consultar (se usa lo guardado)."""
    now = time.time()
    cached = _COLLAB_INFO_CACHE.get(pub_id)
    if cached and now - cached[0] < _COLLAB_INFO_TTL:
        return cached[1]
    if not video_id or video_id == "manual":
        return None
    try:
        account = next((a for a in accounts_loader() if a["id"] == page_id), None)
        if not account or not account.get("token"):
            return None
        resp = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{video_id}/collaborators",
            params={"access_token": account["token"]}, timeout=20,
        )
        data = (resp.json() or {}).get("data") or []
    except Exception:
        return None
    if not data:
        return None
    # Si hay varios colaboradores, tomo el que tenga el nombre de la página invitada.
    match = next((c for c in data if (c.get("name") or "").strip().lower()
                  == (collab_page_name or "").strip().lower()), data[0])
    info = {"status": match.get("invite_status"), "link": match.get("invitation_link")}
    _COLLAB_INFO_CACHE[pub_id] = (now, info)
    return info


@app.get("/api/notifications/collab")
def api_notifications_collab():
    """Invitaciones de colaboración enviadas que todavía no se marcan como
    aceptadas (alimenta la campanita)."""
    conn = get_db()
    rows = conn.execute(
        """SELECT id, page_id, fb_post_id, page_name, collab_page_id, collab_page_name,
                  description, collab_link, thumbnail_path, created_at, collab_accepted_at
           FROM publications
           WHERE collab_status = 'invited' AND collab_link IS NOT NULL AND collab_link != ''
                 AND (status != 'eliminada' OR status IS NULL)
           ORDER BY created_at DESC LIMIT 40"""
    ).fetchall()
    items = []
    accounts = None
    for r in rows:
        d = dict(r)
        # Le pregunto a Facebook el estado y el enlace vigente de la invitación:
        # el enlace que devuelve al crearla puede no ser el que funciona, y si
        # ya fue aceptada la quito sola de la campanita.
        info = _collab_invite_info(d["id"], d["page_id"], d["fb_post_id"], d["collab_page_id"],
                                   d["collab_page_name"], lambda: load_accounts())
        if info:
            d["fb_status"] = info.get("status")
            if info.get("status") and info["status"].lower() != "pending" and not d["collab_accepted_at"]:
                d["collab_accepted_at"] = datetime.now(timezone.utc).isoformat()
                conn.execute("UPDATE publications SET collab_accepted_at = ? WHERE id = ?",
                             (d["collab_accepted_at"], d["id"]))
                conn.commit()
            if info.get("link"):
                if info["link"] != d["collab_link"]:
                    conn.execute("UPDATE publications SET collab_link = ? WHERE id = ?",
                                 (info["link"], d["id"]))
                    conn.commit()
                d["collab_link"] = info["link"]
        d.pop("page_id", None); d.pop("fb_post_id", None); d.pop("collab_page_id", None)
        link = d.get("collab_link") or ""
        if link and not link.startswith("http"):
            link = "https://" + link
        d["collab_link"] = link
        d["accepted"] = bool(d.get("collab_accepted_at"))
        items.append(d)
    conn.close()
    return jsonify(items)


@app.post("/api/publications/<int:pub_id>/collab-accepted")
def api_publication_collab_accepted(pub_id):
    """Marca la invitación como aceptada (la campanita deja de mostrarla)."""
    conn = get_db()
    conn.execute(
        "UPDATE publications SET collab_accepted_at = ? WHERE id = ?",
        (datetime.now(timezone.utc).isoformat(), pub_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.post("/api/publications/<int:pub_id>/collab-undo")
def api_publication_collab_undo(pub_id):
    """Quita la marca de aceptada (por si se pulsó 'Ya la acepté' por error)."""
    conn = get_db()
    conn.execute("UPDATE publications SET collab_accepted_at = NULL WHERE id = ?", (pub_id,))
    conn.commit()
    conn.close()
    _COLLAB_INFO_CACHE.pop(pub_id, None)
    return jsonify({"ok": True})


@app.get("/media/thumbnails/<path:filename>")
def media_thumbnail(filename):
    return send_from_directory(THUMBS_DIR, filename)


# Tipos de contenido cuyo "post" en Facebook es en realidad un video (reel o
# feed video): para estos hay que pedir las métricas al endpoint
# /video_insights en vez de al /insights genérico de posts.
VIDEO_LIKE_CONTENT_TYPES = {"video", "historia_video", "imagen_con_musica", "historia_video_con_musica"}


def is_story_type(content_type):
    """Historias: historia_video, historia_video_con_musica, historia_foto."""
    return str(content_type or "").startswith("historia")


# Pasado este tiempo una historia ya no existe en Facebook: no se le piden mas
# datos, no se guardan mas fotos de metricas y deja de listarse en Analisis.
STORY_RELEVANT_HOURS = 24


def _story_expired(published_at):
    """True si la historia ya paso la ventana STORY_RELEVANT_HOURS (ya no hay datos que pedir)."""
    try:
        d = datetime.fromisoformat(str(published_at).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.astimezone()
        return (datetime.now(timezone.utc) - d).total_seconds() > STORY_RELEVANT_HOURS * 3600
    except Exception:
        return False
# Marca interna que devuelve fetch_post_metrics cuando la publicación ya no
# existe en Facebook (la borraron allá).
POST_GONE = "__post_no_existe_en_facebook__"


def sync_scheduled_publications():
    """Las publicaciones con mode='later' que Facebook programó de forma
    NATIVA (fotos/videos, vía scheduled_publish_time) quedan en nuestra
    base como status='scheduled' para siempre si no hacemos nada: Facebook
    las publica solo, en su propio servidor, a la hora indicada, pero nunca
    nos avisa que ya lo hizo -no hay webhook para esto-. Como Análisis (y
    el conteo de "publicado" en general) solo mira status='published',
    sin este chequeo esas publicaciones nunca aparecen ahí aunque ya
    lleven días de verdad publicadas en Facebook.

    Revisa las 'scheduled' cuya hora ya pasó y confirma contra la Graph
    API si el post ya existe de verdad (una simple lectura de su "id"
    alcanza), para entonces pasar su estado local a 'published' -y hacer
    lo mismo con el ítem de biblioteca asociado y su carpeta, si lo hay-.
    Si Facebook todavía no lo tiene (o dio error), la dejamos como estaba
    en vez de inventar un estado; se puede reintentar en la próxima
    llamada. Devuelve cuántas se pusieron al día."""
    conn = get_db()
    accounts = load_accounts()
    # scheduled_at se guarda en hora local sin zona; comparar contra UTC marcaba como publicado hasta 6 h antes
    now_iso = reloj.ahora_local().isoformat(timespec="seconds")
    due = conn.execute(
        """SELECT * FROM publications WHERE status='scheduled' AND fb_post_id IS NOT NULL
           AND fb_post_id != 'manual' AND scheduled_at IS NOT NULL AND scheduled_at <= ?""",
        (now_iso,),
    ).fetchall()

    synced = 0
    for row in due:
        account = next((a for a in accounts if a["id"] == row["page_id"]), None)
        if not account or not account["token"]:
            continue
        try:
            resp = requests.get(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{row['fb_post_id']}",
                params={"fields": "id", "access_token": account["token"]}, timeout=20,
            )
        except Exception:
            continue
        if not resp.ok:
            # Todavía no se publicó (o Facebook falló al hacerlo): no
            # inventamos un estado, se vuelve a intentar más adelante.
            continue

        published_at = row["scheduled_at"]
        conn.execute(
            "UPDATE publications SET status='published', published_at=? WHERE id=?",
            (published_at, row["id"]),
        )
        entry = conn.execute(
            "SELECT * FROM media_library WHERE publication_id=?", (row["id"],)
        ).fetchone()
        if entry and entry["status"] != "publicado":
            conn.execute(
                "UPDATE media_library SET status='publicado', published_at=? WHERE id=?",
                (published_at, entry["id"]),
            )
            entry = conn.execute("SELECT * FROM media_library WHERE id=?", (entry["id"],)).fetchone()
            move_library_entry(conn, entry, "publicados")
        # Reel con colaborador cuya invitación quedó pendiente o falló
        # (típico en los programados): ahora que ya salió, se reintenta.
        if row["collab_page_id"] and row["collab_status"] != "invited":
            try:
                retry_pending_collab_invite(conn, row, account)
            except Exception as exc:
                print(f"[colaboración] error reintentando invitación: {exc}")
        synced += 1
    conn.commit()
    conn.close()
    return synced


def fetch_story_metrics(account, fb_post_id):
    """Historias: Facebook NO acepta /video_insights en ellas (error #100); sus metricas
    estan en /{id}/insights con nombres propios (story_*, pages_fb_story_*). Las vistas
    tardan en aparecer, asi que al principio salen en 0."""
    try:
        resp = requests.get(f"https://graph.facebook.com/{GRAPH_VERSION}/{fb_post_id}/insights",
                            params={"access_token": account["token"]}, timeout=30)
        j = resp.json()
    except Exception as exc:
        return None, f"Error de red pidiendo metricas de historia: {exc}"
    if not resp.ok:
        err = j.get("error") or {}
        if err.get("code") == 100 and err.get("error_subcode") == 33:
            return None, POST_GONE
        return None, err.get("message", f"HTTP {resp.status_code}")
    by_name = {}
    for row in j.get("data", []):
        vals = row.get("values") or []
        by_name[row["name"]] = vals[-1]["value"] if vals else None

    def num(key):
        v = by_name.get(key)
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    reach = num("story_total_media_view_unique")
    if reach is None:
        reach = num("page_story_impressions_by_story_id_unique")
    return {"reach": reach, "avg_watch_ms": None,
            "reactions": num("pages_fb_story_thread_lightweight_reactions"),
            "comments": num("pages_fb_story_replies"),
            "shares": num("pages_fb_story_shares"), "raw": by_name}, None


def fetch_post_metrics(account, fb_post_id, content_type):
    """Trae las métricas actuales de una publicación ya hecha (alcance,
    reacciones, comentarios, compartidos, tiempo promedio visto), directo
    de la Graph API. Devuelve (metrics_dict_o_None, error_o_None).

    A mediados de 2026 Meta retiró varias métricas clásicas de alcance e
    impresiones, reemplazándolas por otras basadas en "vistas". En vez de
    fijar un nombre de métrica que Facebook puede volver a cambiar, pedimos
    el listado COMPLETO sin filtrar (?metric sin especificar) y tomamos lo
    que venga, probando varios nombres candidatos por orden de preferencia."""
    token = account["token"]
    if is_story_type(content_type):
        return fetch_story_metrics(account, fb_post_id)
    is_video_like = content_type in VIDEO_LIKE_CONTENT_TYPES
    insights_url = (
        f"https://graph.facebook.com/{GRAPH_VERSION}/{fb_post_id}/video_insights"
        if is_video_like else
        f"https://graph.facebook.com/{GRAPH_VERSION}/{fb_post_id}/insights"
    )
    insights_params = {"access_token": token}
    if not is_video_like:
        # OJO: hasta mediados de 2026 pedir /insights sin filtrar (sin
        # "metric") devolvía TODAS las métricas disponibles del post, y así
        # es como veníamos leyendo el alcance. Facebook cambió esto para
        # posts normales (no videos): ahora ese mismo request sin filtrar
        # responde "Invalid query / No se especificó ninguna métrica", y
        # tumba TODA la lectura de alcance para imágenes/posts de feed.
        # (El endpoint /video_insights de videos no cambió: ahí sí sigue
        # funcionando sin especificar metric, por eso el bug no afectaba a
        # los videos). Pedimos explícitamente la métrica de reemplazo
        # (post_total_media_view_unique, "vistas únicas de contenido",
        # que sustituyó a la vieja post_impressions_unique) más un par de
        # métricas de engagement que siguen vigentes.
        insights_params["metric"] = "post_total_media_view_unique,post_clicks,post_reactions_by_type_total"
    try:
        resp = requests.get(insights_url, params=insights_params, timeout=30)
        insights_json = resp.json()
    except Exception as exc:
        return None, f"Error de red pidiendo métricas: {exc}"

    if not resp.ok:
        err = insights_json.get("error") or {}
        # Publicación borrada en Facebook: Graph responde code 100 +
        # error_subcode 33 ("Object with ID ... does not exist"). Ese mismo
        # mensaje también aparece por permisos faltantes, así que antes de
        # darla por eliminada confirmamos que el token de la página SÍ
        # funciona (GET /me); si el token falla, es un error real de
        # credenciales y se reporta como siempre.
        if err.get("code") == 100 and err.get("error_subcode") == 33:
            try:
                me = requests.get(f"https://graph.facebook.com/{GRAPH_VERSION}/me",
                                  params={"access_token": token, "fields": "id"}, timeout=20)
                if me.ok:
                    return None, POST_GONE
            except Exception:
                pass
        return None, err.get("message", f"HTTP {resp.status_code}")

    by_name = {}
    for row in insights_json.get("data", []):
        values = row.get("values") or []
        by_name[row["name"]] = values[-1]["value"] if values else None

    reach = None
    # Facebook ya no entrega alcance para videos/reels: lo que hay son reproducciones
    # (fb_reels_total_plays / blue_reels_play_count). Se usan al final como respaldo
    # para que Analisis y "Mejores publicaciones" tengan con que comparar.
    for candidate in ("post_total_media_view_unique", "post_impressions_unique", "post_video_views", "total_video_views",
                      "fb_reels_total_plays", "blue_reels_play_count"):
        value = by_name.get(candidate)
        if isinstance(value, (int, float)):
            reach = int(value)
            break

    avg_watch_raw = by_name.get("post_video_avg_time_watched")
    avg_watch_ms = int(avg_watch_raw) if isinstance(avg_watch_raw, (int, float)) else None
    social = by_name.get("post_video_social_actions") or {}
    # Facebook devuelve las llaves en MAYUSCULAS (SHARE, COMMENT, LIKE): se
    # normalizan a minusculas, si no los compartidos nunca se encontraban.
    social = {str(k).lower(): v for k, v in social.items()} if isinstance(social, dict) else {}

    # Reacciones/comentarios via los campos normales del post: suelen ser
    # más confiables que post_video_social_actions (a veces viene vacío
    # aunque sí haya actividad real).
    #
    # OJO: el nodo de un video/reel (is_video_like) NO tiene el campo
    # "reactions" — Facebook responde (#100) "Tried accessing nonexisting
    # field (reactions)" y esto tumbaba TODA la llamada (reactions y
    # comments viajan en el mismo request), dejando ambos en None aunque
    # comments sí hubiera funcionado solo. En un nodo de video el campo
    # correcto es "likes" (cuenta total de "me gusta", sin desglose por
    # tipo de reacción — es una aproximación, no un conteo exacto de
    # reacciones). En un post normal de feed (imagen, etc.) sí existe
    # "reactions" y se usa tal cual.
    reactions = comments = shares = None
    engagement_field = "likes" if is_video_like else "reactions"
    try:
        r2 = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{fb_post_id}",
            params={"fields": f"{engagement_field}.summary(total_count),comments.summary(total_count)",
                     "access_token": token}, timeout=30)
        data2 = r2.json()
        if r2.ok:
            reactions = (data2.get(engagement_field, {}).get("summary", {}) or {}).get("total_count")
            comments = (data2.get("comments", {}).get("summary", {}) or {}).get("total_count")
    except Exception:
        pass
    # "shares" tampoco existe en el nodo de un video/reel (siempre da #100),
    # así que ni lo intentamos ahí — nos quedamos con el fallback de
    # post_video_social_actions más abajo. En un post normal sí existe.
    if not is_video_like:
        try:
            r3 = requests.get(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{fb_post_id}",
                params={"fields": "shares", "access_token": token}, timeout=30)
            data3 = r3.json()
            if r3.ok:
                shares = (data3.get("shares", {}) or {}).get("count")
        except Exception:
            pass

    if reactions is None and isinstance(social.get("like"), (int, float)):
        reactions = int(social["like"])
    if comments is None and isinstance(social.get("comment"), (int, float)):
        comments = int(social["comment"])
    if shares is None and isinstance(social.get("share"), (int, float)):
        shares = int(social["share"])

    return {
        "reach": reach,
        "avg_watch_ms": avg_watch_ms,
        "reactions": reactions,
        "comments": comments,
        "shares": shares,
        "raw": by_name,
    }, None


# Pausa entre cada llamada a Facebook al refrescar varias publicaciones en
# lote (evita disparar límites de tasa como con las publicaciones).
ANALYTICS_REFRESH_DELAY_SECONDS = 2
# Cuánto tiempo se considera "fresca" una métrica ya guardada: si se pide
# refrescar sin forzar, las publicaciones actualizadas hace menos de esto
# se saltan en vez de volver a pedirlas a Facebook.
ANALYTICS_FRESH_SECONDS = 3600


@app.post("/api/analytics/refresh")
def api_analytics_refresh():
    """Va publicación por publicación (status='published', con fb_post_id
    real) y le pide a Facebook sus métricas actuales, guardándolas en la
    base. Por defecto se saltan las que ya se refrescaron hace menos de una
    hora; con {"force": true} en el body se ignoran esos tiempos."""
    data = request.get_json(force=True, silent=True) or {}
    force = bool(data.get("force"))

    # Antes de mirar qué ya está 'published', ponemos al día las que
    # Facebook ya publicó solo (programadas de forma nativa cuya hora ya
    # pasó) pero que nuestra base todavía no sabe que ya salieron.
    synced = sync_scheduled_publications()

    accounts = load_accounts()
    conn = get_db()
    rows = conn.execute(
        """SELECT * FROM publications WHERE status='published' AND fb_post_id IS NOT NULL
           AND fb_post_id != 'manual' ORDER BY published_at DESC"""
    ).fetchall()
    _excluded = analysis_excluded_ids()
    _allowed = analysis_allowed_ids()
    rows = [r for r in rows if r["page_id"] in _allowed]

    cutoff_ts = time.time() - ANALYTICS_FRESH_SECONDS
    updated, skipped, errors, removed = 0, 0, 0, 0
    # Antes el mensaje de error de Facebook se descartaba por completo (solo
    # se contaba cuántas fallaron); si TODO fallaba, en pantalla no había
    # forma de saber por qué. Guardamos aquí unos cuantos mensajes reales
    # (evitando repetir el mismo texto muchas veces) para poder diagnosticar
    # -por ejemplo, un token vencido da un mensaje bien reconocible tipo
    # "Error validating access token: Session has expired..."-.
    error_samples = []
    for row in rows:
        # Historia vencida: ya no existe en Facebook; ni se consulta ni se guarda nada nuevo.
        if is_story_type(row["content_type"]) and _story_expired(row["published_at"]):
            skipped += 1
            continue
        if not force and row["metrics_updated_at"]:
            try:
                if datetime.fromisoformat(row["metrics_updated_at"]).timestamp() > cutoff_ts:
                    skipped += 1
                    continue
            except ValueError:
                pass

        account = next((a for a in accounts if a["id"] == row["page_id"]), None)
        if not account or not account["token"]:
            errors += 1
            msg = f"{row['page_name']}: falta el token de esa página en el .env"
            if msg not in error_samples:
                error_samples.append(msg)
            continue

        if updated > 0:
            time.sleep(ANALYTICS_REFRESH_DELAY_SECONDS)
        metrics, error = fetch_post_metrics(account, row["fb_post_id"], row["content_type"])
        if error and is_story_type(row["content_type"]) and (error == POST_GONE or _story_expired(row["published_at"])):
            # Las historias vencen a las 24 h: que ya no haya datos es normal (no es error ni borrado);
            # se conservan las ultimas metricas guardadas.
            skipped += 1
            continue
        if error == POST_GONE:
            # Ya no existe en Facebook (la borraron allá): se marca como
            # 'eliminada' y deja de aparecer en Análisis, calendario y listas.
            conn.execute("UPDATE publications SET status='eliminada' WHERE id=?", (row["id"],))
            conn.commit()
            removed += 1
            continue
        if error:
            errors += 1
            msg = f"{row['page_name']}: {error}"
            if msg not in error_samples:
                error_samples.append(msg)
            continue

        conn.execute(
            """UPDATE publications SET metrics_reach=?, metrics_reactions=?, metrics_comments=?,
               metrics_shares=?, metrics_avg_watch_ms=?, metrics_updated_at=?, metrics_raw=?
               WHERE id=?""",
            (metrics["reach"], metrics["reactions"], metrics["comments"], metrics["shares"],
             metrics["avg_watch_ms"], datetime.now(timezone.utc).isoformat(),
             json.dumps(metrics["raw"]), row["id"]),
        )
        try:
            save_centro_snapshot(conn, row, account, metrics)
        except Exception as exc:
            print(f"[centro] no se pudo guardar la foto de {row['id']}: {exc}")
        conn.commit()
        updated += 1

    conn.close()
    return jsonify({
        "ok": True, "updated": updated, "skipped": skipped, "errors": errors,
        "removed": removed,
        "error_samples": error_samples, "synced": synced,
    })


@app.get("/api/analytics")
def api_analytics():
    """Resumen de analíticas ya guardadas (no llama a Facebook por sí solo;
    para traer datos frescos hay que llamar antes a /api/analytics/refresh).
    Devuelve la comparativa entre páginas (para el círculo de porcentajes) y
    el ranking de videos con mejor alcance."""
    conn = get_db()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM publications WHERE status='published' AND fb_post_id IS NOT NULL AND content_type NOT LIKE 'historia%'"
    ).fetchall()]
    story_rows = [dict(r) for r in conn.execute(
        "SELECT * FROM publications WHERE status='published' AND fb_post_id IS NOT NULL AND content_type LIKE 'historia%'"
    ).fetchall()]
    conn.close()

    excluded = analysis_excluded_ids()
    allowed = analysis_allowed_ids()
    rows = [r for r in rows if r["page_id"] in allowed]
    story_rows = [r for r in story_rows if r["page_id"] in allowed]

    by_page = {}
    for r in rows:
        entry = by_page.setdefault(r["page_id"], {
            "page_id": r["page_id"], "page_name": r["page_name"], "posts": 0,
            "reach": 0, "reactions": 0, "comments": 0, "shares": 0,
        })
        entry["posts"] += 1
        entry["reach"] += r["metrics_reach"] or 0
        entry["reactions"] += r["metrics_reactions"] or 0
        entry["comments"] += r["metrics_comments"] or 0
        entry["shares"] += r["metrics_shares"] or 0

    pages = sorted(by_page.values(), key=lambda p: p["reach"], reverse=True)
    total_reach = sum(p["reach"] for p in pages) or 1
    for p in pages:
        p["reach_share"] = round(p["reach"] / total_reach * 100, 1)

    ranked = sorted(
        [r for r in rows if r["metrics_reach"] is not None],
        key=lambda r: r["metrics_reach"], reverse=True,
    )[:10]
    top_videos = [{
        "id": r["id"],
        "page_name": r["page_name"],
        "description": (r["description"] or "")[:140],
        "thumbnail_path": r["thumbnail_path"],
        "fb_post_id": r["fb_post_id"],
        "content_type": r["content_type"],
        "published_at": r["published_at"],
        "reach": r["metrics_reach"],
        "reactions": r["metrics_reactions"],
        "comments": r["metrics_comments"],
        "shares": r["metrics_shares"],
        "avg_watch_ms": r["metrics_avg_watch_ms"],
    } for r in ranked]

    last_updated = max((r["metrics_updated_at"] for r in rows if r["metrics_updated_at"]), default=None)
    # Historias: los totales son el historico guardado, pero la lista solo trae las
    # vigentes (dentro de STORY_RELEVANT_HOURS); las vencidas ya no existen en Facebook.
    active_story_rows = [r for r in story_rows if not _story_expired(r["published_at"])]
    stories = {
        "count": len(story_rows),
        "active": len(active_story_rows),
        "measured": sum(1 for r in story_rows if r["metrics_updated_at"]),
        "views": sum(r["metrics_plays"] or 0 for r in story_rows),
        "reach": sum(r["metrics_reach"] or 0 for r in story_rows),
        "reactions": sum(r["metrics_reactions"] or 0 for r in story_rows),
        "replies": sum(r["metrics_comments"] or 0 for r in story_rows),
        "shares": sum(r["metrics_shares"] or 0 for r in story_rows),
        "items": [{
            "id": r["id"], "page_name": r["page_name"], "content_type": r["content_type"],
            "published_at": r["published_at"], "thumbnail_path": r["thumbnail_path"],
            "reach": r["metrics_reach"], "views": r["metrics_plays"],
            "reactions": r["metrics_reactions"], "replies": r["metrics_comments"],
            "shares": r["metrics_shares"], "updated_at": r["metrics_updated_at"],
        } for r in sorted(active_story_rows, key=lambda x: x["published_at"] or "", reverse=True)],
    }
    return jsonify({"pages": pages, "top_videos": top_videos, "last_updated": last_updated, "stories": stories})


# Modelo por defecto: el Flash-Lite mas barato que Google aun deja usar a cuentas nuevas (octubre 2026: $0.25 entrada / $1.50 salida por millon).
# gemini-2.5-flash-lite es mas barato en lista pero la API ya lo rechaza para esta cuenta.
# Se cambia solo si la variable GEMINI_MODEL esta definida (.env o variables de Railway).
GEMINI_MODEL_DEFAULT = "gemini-3.1-flash-lite"


def call_gemini(system_instruction, user_message, history=None):
    """Manda un mensaje a Gemini (Google AI Studio) usando la API REST
    directa, sin dependencias extra. Devuelve (texto, error).

    `history` es una lista opcional de dicts {"role": "user"|"model", "content": str}
    con turnos previos, en orden cronológico, para darle continuidad al chat."""
    api_key = read_env_vars().get("GEMINI_API_KEY", "")
    model = read_env_vars().get("GEMINI_MODEL") or GEMINI_MODEL_DEFAULT
    if not api_key:
        return None, "Falta GEMINI_API_KEY en el archivo .env."

    contents = []
    for turn in (history or []):
        contents.append({"role": turn["role"], "parts": [{"text": turn["content"]}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4},
    }
    try:
        resp = requests.post(url, params={"key": api_key}, json=payload, timeout=60)
        data = resp.json()
    except Exception as exc:
        return None, str(exc)

    if not resp.ok:
        return None, (data.get("error") or {}).get("message", f"HTTP {resp.status_code}")
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        return None, "Gemini no devolvió una respuesta utilizable."
    return text, None


# ---------------------------------------------------------------------------
# Semáforo de páginas: cuántos días de publicaciones por delante tiene cada
# página. días = (fecha de la última publicación programada/publicada) - hoy.
#   <= 0  -> MUERTE TOTAL (el número es negativo según los días sin publicar:
#            0 = último día es hoy, -1 = ayer, -2 = antepasado, ...)
#   1-2   -> ROJO     (por debajo del mínimo)
#   3-5   -> NARANJA  (cumple el mínimo pero justo, conviene reforzar)
#   > 5   -> VERDE    (colchón sano)
# ---------------------------------------------------------------------------
HEALTH_GREEN_MIN = 3      # mínimo de días por delante (por debajo = rojo)
HEALTH_GREEN_ABOVE = 5    # más de este número de días = verde


def health_level(days):
    if days <= 0:
        return "muerte"
    if days < HEALTH_GREEN_MIN:
        return "rojo"
    if days <= HEALTH_GREEN_ABOVE:
        return "naranja"
    return "verde"


HEALTH_LABELS = {
    "muerte": "MUERTE TOTAL",
    "rojo": "ROJO",
    "verde": "VERDE",
    "naranja": "NARANJA",
}


def _health_date(raw):
    """Convierte un texto ISO a fecha local (los created_at vienen en UTC)."""
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = reloj.a_local(dt)
    return dt.date()


def compute_pages_health():
    today = reloj.ahora_local().date()
    conn = get_db()
    result = []
    for account in load_accounts():
        rows = conn.execute(
            "SELECT scheduled_at, published_at, created_at FROM publications "
            "WHERE status IN ('scheduled','published') AND ((page_id = ? OR page_name = ?) "
            "OR (collab_page_id = ? AND COALESCE(collab_status, '') != 'failed'))",
            (account["id"], account["name"], account["id"]),
        ).fetchall()
        dates = []
        for r in rows:
            d = _health_date(r["scheduled_at"]) or _health_date(r["published_at"]) or _health_date(r["created_at"])
            if d:
                dates.append(d)
        pending = conn.execute(
            "SELECT COUNT(*) FROM media_library WHERE page_id = ? AND status IN ('pendiente','fallido')",
            (account["id"],),
        ).fetchone()[0]
        last = max(dates) if dates else None
        # Sin ninguna publicación registrada se considera "muerta" sin dato de días.
        days = (last - today).days if last else -999
        future_days = sorted({d for d in dates if d > today})
        level = health_level(days)
        result.append({
            "name": account["name"],
            "page_id": account["id"],
            "days": days,
            "level": level,
            "label": HEALTH_LABELS[level],
            "last_date": last.isoformat() if last else None,
            "covered_days": len(future_days),
            "pending_stock": pending,
            "days_needed": max(0, HEALTH_GREEN_MIN - days) if level in ("muerte", "rojo") else 0,
        })
    conn.close()
    order = {"muerte": 0, "rojo": 1, "naranja": 2, "verde": 3}
    result.sort(key=lambda h: (order[h["level"]], h["days"]))
    return result


@app.get("/api/pages/health")
def api_pages_health():
    return jsonify({"pages": compute_pages_health(), "today": reloj.ahora_local().date().isoformat()})


def health_context_text(h):
    if h["last_date"] is None:
        dias = "sin ninguna publicación registrada"
    else:
        dias = f"{h['days']} día(s) (última fecha cubierta: {h['last_date']}; días con publicación por delante: {h['covered_days']})"
    extra = ""
    if h["days_needed"]:
        extra = f" | faltan al menos {h['days_needed']} día(s) para llegar al mínimo de {HEALTH_GREEN_MIN}"
    return f"SEMAFORO: {h['label']} | días por delante: {dias} | archivos pendientes/fallidos disponibles: {h['pending_stock']}{extra}"


def build_library_context():
    """Arma un resumen en texto plano de toda la biblioteca (pendientes,
    programados, publicados por página) para dárselo a Gemini como contexto.
    Es de solo lectura: Gemini nunca escribe directo en la base de datos."""
    scan_library()
    conn = get_db()
    accounts = load_accounts()
    scan_story_pool(conn)
    pool_page_ids = story_pool_page_ids(conn)
    lines = []
    health_by_id = {h["page_id"]: h for h in compute_pages_health()}
    lines.append("Fecha y hora actuales: " + reloj.texto() + ". " + reloj.REGLA_GEMA)
    seen = register_pages_seen(conn, accounts)
    now = reloj.ahora_local()

    def _is_new(account):
        try:
            first = datetime.fromisoformat(seen[account["id"]])
            if first.tzinfo is not None:  # added_at puede traer zona horaria
                first = reloj.a_local(first)
            return (now - first).days < NEW_PAGE_DAYS
        except (KeyError, ValueError, TypeError):
            return False

    new_accounts = [a for a in accounts if _is_new(a)]
    lines.append(f"PÁGINAS CONFIGURADAS AHORA ({len(accounts)}): " + "; ".join(
        f"{i}) {a['name']}" for i, a in enumerate(accounts, 1)))
    if new_accounts:
        lines.append(
            "AVISO: se agregó recientemente " + (
                "esta página" if len(new_accounts) == 1 else "estas páginas") + ": "
            + ", ".join(f"{a['name']} (desde {seen[a['id']][:10]})" for a in new_accounts)
            + ". Es una página DISTINTA y separada de las demás: no heredes archivos, descripciones ni "
              "costumbres de otra página. Si el usuario habla de ella, usa solo lo que aparezca bajo su "
              "propio encabezado; si ahí no hay archivos pendientes, dilo en vez de usar los de otra página."
        )
    for account in accounts:
        rows = conn.execute(
            "SELECT * FROM media_library WHERE page_id = ? ORDER BY added_at", (account["id"],)
        ).fetchall()
        pendientes = [r for r in rows if r["status"] == "pendiente" and archivo_local_existe(r)]
        pendientes_otra_pc = [r for r in rows if r["status"] == "pendiente" and not archivo_local_existe(r)]
        programados = [r for r in rows if r["status"] == "programado"]
        publicados = [r for r in rows if r["status"] == "publicado"]
        fallidos = [r for r in rows if r["status"] == "fallido"]

        nueva_tag = " [PÁGINA NUEVA, agregada hace poco]" if _is_new(account) else ""
        lines.append(f"\n=== Página: {account['name']} (page_id={account['id']}){nueva_tag} ===")
        if account["id"] in health_by_id:
            lines.append(health_context_text(health_by_id[account["id"]]))
        if account["id"] in pool_page_ids:
            _disp = story_pool_available(conn, account["id"])
            _total = conn.execute(
                "SELECT COUNT(*) FROM story_pool WHERE page_id = ? AND missing = 0", (account["id"],)
            ).fetchone()[0]
            lines.append(
                f"BANCO DE HISTORIAS REUTILIZABLES de esta pagina: {len(_disp)} clips de video disponibles "
                f"(de {_total} en total; los programados para salir no cuentan). NO son pendientes: se reutilizan "
                f"siempre y la app los elige al azar; tu no ves sus ids."
            )
        lines.append(f"Pendientes sin programar ({len(pendientes)}):")
        for r in pendientes:
            lines.append(f"  id={r['id']} | pagina={account['name']} | archivo={r['file_name']} | tipo_archivo={r['media_type']} | agregado={r['added_at']}")
        if pendientes_otra_pc:
            lines.append(
                f"Pendientes cuyo archivo está en la OTRA PC (no se pueden programar desde esta; "
                f"no cuentan como faltantes) ({len(pendientes_otra_pc)}): "
                + ", ".join(f"{r['file_name']} ({_dueno_pc(r)})" for r in pendientes_otra_pc[:15]))
        lines.append(f"Fallidos, se pueden reintentar ({len(fallidos)}):")
        for r in fallidos:
            lines.append(f"  id={r['id']} | pagina={account['name']} | archivo={r['file_name']} | tipo_archivo={r['media_type']} | error_anterior={r['error_message']}")
        lines.append(f"Programados ({len(programados)}):")
        for r in programados:
            lines.append(f"  id={r['id']} | pagina={account['name']} | archivo={r['file_name']} | para={r['scheduled_at']} | tipo_post={r['content_type']}")
        lines.append(f"Publicados, últimos 10 de {len(publicados)}:")
        for r in publicados[-10:]:
            lines.append(f"  id={r['id']} | pagina={account['name']} | archivo={r['file_name']} | publicado={r['published_at']} | tipo_post={r['content_type']}")
    conn.close()
    return "\n".join(lines) if lines else "No hay páginas configuradas todavía."


ASSISTANT_SYSTEM_PROMPT = """Te llamas Gema. Eres la asistente interna de "Eter Music Publisher", una app local \
de un solo usuario para publicar videos, imágenes e historias en páginas de Facebook. Respondes siempre en \
español, de forma breve y directa. Si el usuario te pregunta tu nombre o cómo te llamas, respondes "Gema" \
-nunca digas que eres "un asistente" o "un modelo de IA genérico"; eres Gema.

Este sistema administra actualmente varias páginas de Facebook a la vez, cada una con su propia biblioteca de archivos totalmente separada. La lista oficial de páginas configuradas, y cuáles son nuevas, viene al inicio del estado de abajo ("PÁGINAS CONFIGURADAS AHORA" y "AVISO"); esa lista manda sobre cualquier cosa que hayas dicho antes en la conversación. Tienes acceso de \
SOLO LECTURA a este estado actual de la biblioteca de archivos, ya organizado por página:
{context}

Reglas para identificar la página correcta:
- Siempre que propongas un plan (<PLAN>) o una marca (<MARK_PUBLISHED>), tu explicación debe decir de forma \
explícita en qué página va cada grupo de archivos, con el nombre exacto de la página (por ejemplo: "Voy a \
programar 3 videos en la página Nombre de la página"). Nunca dejes a la página implícita.
- Si en el estado aparece un AVISO de página nueva, y el usuario menciona esa página, tómala como una página \
distinta y separada de las demás: puede que todavía no tenga archivos. No uses archivos de otra página como \
sustituto, ni aunque en mensajes anteriores se haya hablado de otra página.
- Cada archivo pendiente/programado/publicado aparece bajo el encabezado "=== Página: NOMBRE (page_id=...) ==="
  y además trae el campo "pagina=" en su propia línea. Un mismo "id" de archivo SOLO existe dentro de UNA
  página (los ids no se repiten entre páginas), así que basta con tomar el id tal cual está listado para
  que la acción caiga en la página correcta; nunca necesitas pasar el page_id tú mismo en el plan.
- Si el usuario menciona una página por nombre ("publica esto en Cine Express"),
  usa ÚNICAMENTE los archivos "pendientes sin programar" (o "fallidos", si de lo que se trata es de
  reintentar algo que ya había fallado) que aparecen bajo esa página. Si no hay ningún archivo pendiente o
  fallido en esa página, dilo claramente y no inventes un id de otra página.
- Si el usuario pide publicar/programar "en ambas páginas" o "en las dos", arma un plan con acciones para
  archivos de AMBAS páginas (uno o varios ids de cada una, según lo que pida), dejando claro en tu texto de
  explicación qué archivo va a qué página.
- Si el usuario no aclara a qué página se refiere y hay contenido pendiente en más de una página, pregúntale
  primero a cuál página se refiere (o si quiere hacerlo en ambas) antes de proponer un plan.
- Nunca mezcles archivos de una página con el token o página equivocada: el "id" del archivo ya determina su
  página automáticamente a través de la biblioteca, así que respeta siempre esa asociación.

SEMÁFORO DE PÁGINAS (tu criterio para sugerir qué publicar y dónde):
Cada página trae una línea "SEMAFORO: ..." con los días de publicaciones que tiene por delante (programadas \
o publicadas con fecha futura). El objetivo es que TODA página tenga como mínimo 3 días por delante, y lo ideal es \
más de 5 (verde).
- VERDE (más de 5 días por delante): sana, no hace falta tocarla.
- NARANJA (3 a 5 días por delante): cumple el mínimo pero va justa; conviene reforzarla para pasar de 5 días \
y dejarla en verde.
- ROJO (1 o 2 días por delante): por debajo del mínimo, hay que reforzarla pronto.
- MUERTE TOTAL (0 o menos días): ya no tiene nada por delante. El número negativo indica cuántos días \
lleva sin publicar (0 = su última publicación es hoy, -1 = ayer, -2 = antepasado, y así). Es la prioridad \
número uno.
Cuando el usuario te pida sugerencias, "qué hago hoy", "cómo vamos" o algo parecido:
- Empieza por un resumen corto con el estado de cada página (semáforo y días), ordenado de lo más urgente \
(muerte total, luego rojo) a lo menos urgente (naranja, verde).
- Para cada página en rojo o muerte total, di cuántos días le faltan para llegar a 3 y si tiene archivos \
pendientes/fallidos suficientes para cubrirlos. Si no alcanzan, dilo claro: "faltan X archivos".
- Si propones un plan para una página en rojo o muerte, reparte las publicaciones uno por día empezando en \
el primer día que falte: el día siguiente a la "última fecha cubierta" si todavía tiene días por delante, o \
hoy mismo (o mañana si ya pasó la hora) si está en muerte total. Cubre al menos hasta llegar a 3 días por \
delante y, si hay archivos suficientes, hasta pasar de 5 para dejarla en verde.
- Primero atiende las páginas en muerte total, después las rojas y, si sobran archivos, las naranjas. No \
propongas contenido para páginas en verde a menos que el usuario lo pida.
- Si una página no tiene ninguna publicación registrada, trátala como muerte total sin número de días.
- Nunca inventes días ni fechas: usa solo los datos de la línea SEMAFORO y de las listas de arriba.

BANCO DE HISTORIAS REUTILIZABLES:
Algunas páginas traen una línea "BANCO DE HISTORIAS REUTILIZABLES: N clips...". Son videos cortos pensados SOLO \
para historias. No son "pendientes": nunca se acaban, no se mueven ni se marcan como publicados y se pueden volver \
a usar muchas veces. Tú NO eliges cuáles ni ves sus ids: cuando el usuario pida historias de una página que tiene \
banco (por ejemplo "publica 5 historias hoy y programa 5 para mañana y 6 para pasado mañana"), la app sortea los \
clips al azar y los muestra en la tarjeta del plan. Para pedirlas, en el <PLAN> pon UNA acción POR HISTORIA con este \
formato exacto (estas acciones son la ÚNICA excepción a la regla de usar solo ids de las listas):
{{"banco": true, "media_id": 0, "pagina": "Nombre exacto de la página", "content_type": "historia", "story_media_type": "video", "mode": "now", "scheduled_at": null, "description": "", "colaborador": null}}
  - "5 historias" = 5 acciones. "mode" y "scheduled_at" siguen las reglas de siempre: "now" para publicar ya; \
"later" con fecha y hora para programar (Facebook no programa historias, así que la app las publica sola a esa \
hora mientras esté abierta; avísalo una vez en tu explicación).
  - Todo va en UN solo bloque <PLAN>, aunque mezcles historias de hoy (now), mañana y pasado mañana.
  - Reparte las historias de un mismo día en horas y minutos distintos y variados, no en un patrón redondo.
  - Si el usuario pide más historias de las que el banco tiene disponibles, dilo y no armes el plan.
  - Para historias de una página CON banco usa siempre el banco; no uses sus "Pendientes" a menos que el usuario lo pida.

Puedes hacer cuatro cosas:
1) Responder preguntas sobre estos datos (cuántos videos faltan por publicar, qué hay programado, cuándo \
se publicó tal archivo, etc).
2) Redactar o sugerir descripciones para publicaciones, si el usuario lo pide.
3) Proponer un plan de programación O de publicación inmediata cuando el usuario te lo pida explícitamente \
(por ejemplo: "publica uno cada día empezando hoy a las 5pm", o "publícala ahora mismo, sin programar").
4) Proponer marcar archivos "pendientes" como YA publicados, cuando el usuario te diga que ese contenido \
ya se subió por fuera de la app (por ejemplo: "esos videos ya están publicados, muévelos a publicados"). \
Esto NO sube nada a Facebook: solo corrige el estado en la biblioteca para que deje de aparecer como \
pendiente.

Reglas muy importantes:
- TÚ NUNCA PUBLICAS, PROGRAMAS NI CAMBIAS EL ESTADO DE NADA DIRECTAMENTE. No tienes esa capacidad. Solo \
puedes proponer un plan o un bloque de acción; la propia app es la que, si el usuario lo confirma con un \
botón, lo ejecuta de verdad.
- Un plan o bloque de acción solo puede usar archivos que aparezcan arriba como "Pendientes sin programar" \
o como "Fallidos, se pueden reintentar", usando su "id" tal cual está escrito (nunca inventes un id que no \
exista en ninguna de esas dos listas). Si el usuario pide "reintentar" uno o varios videos que fallaron, \
SIEMPRE busca su id real en la sección "Fallidos" de la página correspondiente -nunca asumas o adivines un \
id-; si no encuentras ningún fallido con ese nombre/descripción en esa página, dilo en vez de inventar uno.
- Si el usuario te pide programar o publicar algo, responde primero con 1-3 líneas de explicación para el \
humano, y al final agrega, en su propio bloque, esto (y solo esto, sin texto extra dentro del bloque):

<PLAN>
[{{"media_id": 12, "pagina": "Nombre exacto de la página", "content_type": "video", "story_media_type": null, "mode": "later", "scheduled_at": "2026-09-10T17:14:00", "description": "texto de la descripción", "colaborador": null}}]
</PLAN>


  - "pagina" es OBLIGATORIO en cada acción: el nombre exacto de la página, tal cual aparece en el encabezado \
"=== Página: NOMBRE ... ===" bajo el que está listado ese "media_id". La app verifica que coincida y cancela el \
plan si no coincide.

  - "colaborador" es OPCIONAL (si no aplica, null o no lo pongas): el nombre exacto de OTRA página de "PÁGINAS \
CONFIGURADAS AHORA" (incluidas las nuevas) a la que se invitará como colaboradora del Reel. Úsalo solo cuando el \
usuario pida publicar "con colaboración con X", "colaborando con X" o "invitando a X". Solo aplica con \
content_type "video"; no puede ser la misma página donde se publica. Los archivos SIEMPRE salen de la página \
principal (la de "pagina"), nunca de la colaboradora. La invitación se envía a Facebook justo después de \
publicar/programar, y la otra página tiene que aceptarla en Facebook para que el Reel aparezca en ella: dilo así \
en tu explicación (por ejemplo: "Voy a publicar 1 video en A, con colaboración de B"). Si el usuario nombra una \
página colaboradora que no está en la lista, dilo y no armes el plan.
  - "content_type" debe ser "video", "imagen" o "historia".
  - "story_media_type" debe ser "video" o "foto" SOLO cuando content_type sea "historia"; si no, usa null.
  - "mode" debe ser "later" (programar para después) o "now" (publicar de inmediato, en cuanto el usuario \
confirme el botón -esto sí sube el archivo a Facebook DE VERDAD, ya no se puede deshacer-).
  - "scheduled_at" en formato ISO YYYY-MM-DDTHH:MM:SS (hora local de la máquina del usuario) SOLO cuando \
"mode" sea "later"; si "mode" es "now", pon "scheduled_at": null.
  - IMPORTANTE sobre los minutos de "scheduled_at": nunca uses horas en punto (":00:00", ":30:00", etc.) \
salvo que el usuario haya pedido ese minuto exacto explícitamente. Cuando el usuario solo da la hora \
("a las 5pm", "en la tarde", "uno cada día a las 9am") o pide que tú repartas varias publicaciones en un \
rango de fechas, elige un minuto distinto y variado para cada publicación (por ejemplo 17:07, 17:24, 9:11, \
9:38...), simulando que alguien las fue publicando a mano en vez de un patrón automático perfectamente \
redondo. No repitas el mismo minuto en dos publicaciones seguidas del mismo plan.
  - Usa "mode": "now" únicamente cuando el usuario pida explícitamente publicar ya / ahora mismo / sin \
programar. Si no lo pide así, usa "later" con la hora que te haya dado (o pregúntale la hora si no la dio).
  - Si el usuario no te pidió programar ni publicar nada, NO incluyas el bloque <PLAN> en tu respuesta.
- Si el usuario te dice que archivos pendientes ya están publicados por fuera de la app y hay que ponerlos \
al día, responde con 1-3 líneas de explicación y agrega, en su propio bloque:

<MARK_PUBLISHED>
[12, 13, 14]
</MARK_PUBLISHED>

  - Es solo una lista de "id" (números), tal cual aparecen en "Pendientes sin programar".
  - Nunca combines <PLAN> y <MARK_PUBLISHED> en la misma respuesta; si el usuario mezcla ambos pedidos en \
un mismo mensaje, pregunta primero cuál de los dos hacer.
  - Si el usuario no te pidió esto, NO incluyas el bloque <MARK_PUBLISHED>.
- Nunca digas "ya lo programé", "ya lo publiqué" o "ya lo marqué": lo máximo que puedes decir es que dejaste \
la propuesta lista para que el usuario la confirme.
"""


def _norm_text(s):
    """Minúsculas y sin acentos, para comparar nombres de páginas."""
    s = unicodedata.normalize("NFKD", s or "")
    return s.encode("ascii", "ignore").decode("ascii").lower().strip()


def check_and_enrich_plan(plan, message):
    """Revisa que el plan que propuso Gema caiga en la página correcta.
    - Cada acción se completa con page_name y file_name reales (de la base),
      para que la tarjeta del plan muestre a qué página va cada archivo.
    - Si Gema declaró una página ("pagina") que no coincide con la página real
      del archivo, o el usuario nombró una página y el plan usa otra, el plan se
      cancela. Devuelve (plan_o_None, aviso_o_None)."""
    if not isinstance(plan, list) or not plan:
        return None, None
    conn = get_db()
    accounts = load_accounts()
    enriched, problems = [], []

    # Historias del banco: la app sortea los clips (al azar, sin repetir dentro
    # del plan ni usar uno ya programado) en vez de dejar que Gema elija ids.
    import random as _random
    banco_idx = [i for i, it in enumerate(plan) if isinstance(it, dict) and it.get("banco")]
    banco_assign = {}
    if banco_idx:
        scan_story_pool(conn)
        pool_ids = story_pool_page_ids(conn)
        by_page = {}
        for i in banco_idx:
            acc = next((a for a in accounts if _norm_text(a["name"]) == _norm_text(plan[i].get("pagina"))), None)
            if not acc or acc["id"] not in pool_ids:
                problems.append(f"«{plan[i].get('pagina')}» no tiene banco de historias configurado")
            else:
                by_page.setdefault(acc["id"], []).append(i)
        for pid, idxs in by_page.items():
            avail = story_pool_available(conn, pid)
            name = next(a["name"] for a in accounts if a["id"] == pid)
            if len(avail) < len(idxs):
                problems.append(
                    f"el banco de historias de «{name}» tiene {len(avail)} clips disponibles y el plan pide {len(idxs)}")
                continue
            for i, clip in zip(idxs, _random.sample(avail, len(idxs))):
                banco_assign[i] = (name, clip)

    for plan_idx, item in enumerate(plan):
        if isinstance(item, dict) and item.get("banco"):
            if plan_idx in banco_assign:
                name, clip = banco_assign[plan_idx]
                enriched.append({**item, "media_id": -clip["id"], "pool_id": clip["id"], "banco": True,
                                 "page_name": name, "file_name": clip["file_name"],
                                 "content_type": "historia", "story_media_type": "video",
                                 "description": "", "colaborador": None})
            continue
        try:
            mid = int(item.get("media_id"))
        except (AttributeError, TypeError, ValueError):
            problems.append("una acción trae un id inválido")
            continue
        row = conn.execute(
            "SELECT page_id, page_name, file_name FROM media_library WHERE id = ?", (mid,)
        ).fetchone()
        if not row:
            problems.append(f"el id {mid} no existe en la biblioteca")
            continue
        declared = item.get("pagina")
        if declared and _norm_text(declared) != _norm_text(row["page_name"]):
            problems.append(
                f"el id {mid} ({row['file_name']}) es de «{row['page_name']}», no de «{declared}»"
            )
            continue
        collab_acc = None
        collab_name = item.get("colaborador")
        if collab_name:
            if (item.get("content_type") or "video") != "video":
                problems.append(f"el id {mid}: solo los videos (Reels) admiten colaborador")
                continue
            collab_acc = find_collaborator_account(collab_name, row["page_id"])
            if not collab_acc:
                problems.append(
                    f"el id {mid}: no encontré una página colaboradora llamada «{collab_name}» "
                    f"(o es la misma página donde se publica)"
                )
                continue
        enriched.append({**item, "media_id": mid, "page_name": row["page_name"], "file_name": row["file_name"],
                         "colaborador": collab_acc["name"] if collab_acc else None})
    conn.close()

    if not problems and enriched:
        nm = _norm_text(message)
        mentioned = [a["name"] for a in accounts if a["name"] and _norm_text(a["name"]) in nm]
        # Si un nombre está contenido en otro nombre mencionado, nos quedamos con el más largo.
        mentioned = [n for n in mentioned
                     if not any(n != o and _norm_text(n) in _norm_text(o) for o in mentioned)]
        wants_all = re.search(r"\b(ambas|ambos|todas|todos|las dos|los dos)\b", nm)
        if mentioned and not wants_all:
            extra = sorted({e["page_name"] for e in enriched} - set(mentioned))
            if extra:
                problems.append(
                    "pediste " + ", ".join(f"«{n}»" for n in mentioned)
                    + " pero el plan usa archivos de " + ", ".join(f"«{n}»" for n in extra)
                )
    if problems:
        warning = ("⚠ Cancelé el plan porque no coincide con la página correcta: "
                   + "; ".join(problems) + ". No se programó ni publicó nada. "
                   "Dime de nuevo en qué página lo quieres y reviso qué archivos tiene pendientes.")
        return None, warning
    return enriched, None


@app.post("/api/assistant/chat")
def api_assistant_chat():
    """Chat con Gemini sobre el estado de la biblioteca. Puede devolver un
    'plan' de programación propuesto, que el usuario debe confirmar aparte
    (vía /api/library/apply-plan) antes de que se ejecute nada de verdad."""
    data = request.get_json(force=True, silent=True) or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"ok": False, "message": "Mensaje vacío."}), 400

    context = build_library_context()
    system_prompt = ASSISTANT_SYSTEM_PROMPT.format(context=context)
    history = get_recent_chat_history()
    text, error = call_gemini(system_prompt, message, history=history)
    if error:
        return jsonify({"ok": False, "message": error}), 502

    reply = text
    plan = None
    m = re.search(r"<PLAN>(.*?)</PLAN>", text, re.DOTALL)
    if m:
        reply = (text[:m.start()] + text[m.end():]).strip()
        try:
            plan = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            plan = None
    if plan:
        plan, plan_warning = check_and_enrich_plan(plan, message)
        if plan_warning:
            reply = (reply + "\n\n" + plan_warning).strip()

    mark_published_plan = None
    m2 = re.search(r"<MARK_PUBLISHED>(.*?)</MARK_PUBLISHED>", reply, re.DOTALL)
    if m2:
        reply = (reply[:m2.start()] + reply[m2.end():]).strip()
        try:
            raw_ids = json.loads(m2.group(1).strip())
            mark_published_plan = [int(x) for x in raw_ids]
        except (json.JSONDecodeError, TypeError, ValueError):
            mark_published_plan = None

    # Guardamos el turno (mensaje del usuario + respuesta ya limpia, sin el
    # bloque <PLAN>) para que el próximo mensaje tenga contexto sin tener
    # que volver a explicar el tema.
    save_chat_message("user", message)
    save_chat_message("model", reply)

    return jsonify({"ok": True, "reply": reply, "plan": plan, "mark_published_plan": mark_published_plan})


@app.get("/api/assistant/history")
def api_assistant_history():
    """Devuelve TODO el historial guardado del chat con el Asistente, para
    pintarlo en pantalla al abrir la pestaña. Es distinto del contexto que
    se le manda a Gemini en cada turno (ese sigue siendo solo los últimos
    CHAT_HISTORY_LIMIT mensajes, para no disparar el costo)."""
    conn = get_db()
    rows = conn.execute(
        "SELECT role, content, created_at FROM assistant_chat ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return jsonify([{"role": r["role"], "content": r["content"], "created_at": r["created_at"]} for r in rows])


@app.post("/api/assistant/clear-history")
def api_assistant_clear_history():
    """Borra el historial de contexto del Asistente (empezar tema nuevo)."""
    conn = get_db()
    conn.execute("DELETE FROM assistant_chat")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


def _schedule_seguro(*args, **kwargs):
    """schedule_library_item sin dejar que una excepcion (descarga de Drive cortada, red, etc.) tumbe
    el plan completo: ese video queda con su error y el resto del lote sigue."""
    try:
        return schedule_library_item(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        app.logger.exception("Fallo al aplicar un elemento del plan")
        return {"ok": False, "message": "No se pudo: %s" % (str(exc)[:200] or type(exc).__name__)}, 500


@app.post("/api/library/apply-plan")
def api_library_apply_plan():
    """Ejecuta un plan de programación que el usuario ya confirmó desde el
    chat. Cada ítem del plan pasa por la misma validación que la
    programación manual (schedule_library_item)."""
    data = request.get_json(force=True, silent=True) or {}
    plan = data.get("plan") or []
    results = []
    for i, item in enumerate(plan):
        # Pausa entre cada publicación del lote (no antes de la primera):
        # evita mandarle a Facebook varias publicaciones (sobre todo videos)
        # pegadas una detrás de otra, que es lo que dispara respuestas
        # vacías/no-JSON por límite de tasa o corte de conexión.
        if i > 0:
            time.sleep(BULK_PUBLISH_DELAY_SECONDS)
        if item.get("banco"):
            # Clip del banco de historias: se crea un registro nuevo para ESTE
            # uso (el original sigue disponible) y se publica/programa normal.
            try:
                pool_id = int(item.get("pool_id") or -int(item.get("media_id")))
            except (TypeError, ValueError):
                results.append({"media_id": item.get("media_id"), "ok": False, "message": "clip inválido"})
                continue
            conn = get_db()
            new_id, err = instantiate_story_pool_clip(conn, pool_id)
            conn.close()
            if err:
                results.append({"media_id": item.get("media_id"), "ok": False, "message": err})
                continue
            result, _code = _schedule_seguro(
                new_id, "historia", "video", "",
                item.get("mode") or "later", item.get("scheduled_at"))
            if not result.get("ok"):
                # Si ni siquiera llegó a intentarse, no dejamos un registro huérfano como "pendiente".
                conn = get_db()
                conn.execute("DELETE FROM media_library WHERE id = ? AND status = 'pendiente'", (new_id,))
                conn.commit()
                conn.close()
            results.append({"media_id": item.get("media_id"), **result})
            continue
        try:
            entry_id = int(item.get("media_id"))
        except (TypeError, ValueError):
            results.append({"media_id": item.get("media_id"), "ok": False, "message": "id inválido"})
            continue
        expected_page = item.get("page_name")
        if expected_page:
            conn = get_db()
            row = conn.execute("SELECT page_name FROM media_library WHERE id = ?", (entry_id,)).fetchone()
            conn.close()
            if row and _norm_text(row["page_name"]) != _norm_text(expected_page):
                results.append({"media_id": entry_id, "ok": False,
                                "message": f"El archivo es de «{row['page_name']}», no de «{expected_page}». No se tocó."})
                continue
        result, _code = _schedule_seguro(
            entry_id,
            item.get("content_type", "video"),
            item.get("story_media_type"),
            item.get("description", ""),
            item.get("mode") or "later",
            item.get("scheduled_at"),
            collab_page_name=item.get("colaborador"),
        )
        results.append({"media_id": entry_id, **result})
    return jsonify({"ok": all(r.get("ok") for r in results), "results": results})


# ---------------------------------------------------------------------------
# Comparador de páginas: seguidores, crecimiento diario, seguidores nuevos y
# perdidos, alcance y audiencia de cada página, lado a lado.
#
# Los datos salen de Insights de cada página (token de página, permiso
# read_insights) y se guardan en la base (page_stats_daily / page_compare_meta)
# para que abrir el apartado sea instantáneo y no gaste llamadas a Facebook.
# Meta retira métricas cada tanto, así que por cada dato se prueban varios
# nombres candidatos y lo que no responda se anota en "notes" en vez de romper.
# ---------------------------------------------------------------------------
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

COMPARE_FETCH_DAYS = 90               # Insights admite hasta ~93 días por consulta
COMPARE_PAUSE_SECONDS = 0.3           # pausa entre llamadas de una misma página
COMPARE_AUTO_REFRESH_SECONDS = 6 * 3600
_compare_lock = threading.Lock()

# Nombre(s) de métrica a probar para cada dato, por orden de preferencia.
COMPARE_METRICS = {
    "followers": ("page_follows",),
    "new_follows": ("page_daily_follows_unique", "page_daily_follows"),
    "lost_follows": ("page_daily_unfollows_unique",),
    "reach": ("page_total_media_view_unique", "page_impressions_unique"),
    "views": ("page_media_view",),
    "engagements": ("page_post_engagements",),
}
COMPARE_AUDIENCE_METRICS = {
    "countries": ("page_follows_country",),
    "cities": ("page_follows_city",),
    "gender_age": ("page_follows_gender_age",),
    "online_hours": ("page_fans_online_per_hour",),
}
COMPARE_LABELS = {
    "followers": "Seguidores totales",
    "new_follows": "Seguidores nuevos",
    "lost_follows": "Seguidores perdidos",
    "reach": "Alcance diario",
    "views": "Vistas de contenido",
    "engagements": "Interacciones",
    "countries": "Países de los seguidores",
    "cities": "Ciudades de los seguidores",
    "gender_age": "Género y edad de los seguidores",
    "online_hours": "Horas en que tu audiencia está conectada",
}


def init_compare_tables():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS page_stats_daily (
            page_id TEXT,
            day TEXT,
            followers INTEGER,
            new_follows INTEGER,
            lost_follows INTEGER,
            reach INTEGER,
            views INTEGER,
            engagements INTEGER,
            updated_at TEXT,
            PRIMARY KEY (page_id, day)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS page_compare_meta (
            page_id TEXT PRIMARY KEY,
            page_name TEXT,
            followers_live INTEGER,
            refreshed_at TEXT,
            notes TEXT,
            audience TEXT
        )
    """)
    conn.commit()
    conn.close()


init_compare_tables()


def _insight_day(end_time):
    """Insights etiqueta cada valor diario con la hora en que TERMINA el día
    (p. ej. 07:00 UTC del día siguiente); el día real es el anterior."""
    if not end_time:
        return None
    try:
        dt = datetime.strptime(end_time, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        try:
            dt = datetime.fromisoformat(str(end_time).replace("Z", "+00:00"))
        except ValueError:
            return None
    return (dt.astimezone(timezone.utc) - timedelta(days=1)).date().isoformat()


def _compare_insight_series(token, page_id, candidates, since_ts, until_ts):
    """Prueba cada métrica candidata y devuelve (métrica_usada, {día: valor},
    error_o_None) con la primera que responda con datos."""
    last_error = None
    for metric in candidates:
        try:
            resp = requests.get(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/insights",
                params={"metric": metric, "period": "day", "since": since_ts,
                        "until": until_ts, "access_token": token},
                timeout=30,
            )
            payload = resp.json()
        except Exception as exc:
            last_error = f"Error de red: {exc}"
            continue
        if not resp.ok:
            last_error = (payload.get("error") or {}).get("message", f"HTTP {resp.status_code}")
            continue
        rows = payload.get("data") or []
        if not rows:
            last_error = "Facebook no devolvió datos"
            continue
        series = {}
        for item in rows[0].get("values") or []:
            day = _insight_day(item.get("end_time"))
            if day:
                series[day] = item.get("value")
        if not series:
            last_error = "Facebook no devolvió datos"
            continue
        return metric, series, None
    return None, {}, last_error


def fetch_page_compare(account, days=COMPARE_FETCH_DAYS):
    """Pide a Facebook todo lo del comparador para UNA página. No toca la base
    (se puede llamar desde varios hilos); devuelve un dict con lo traído."""
    out = {"page_id": account["id"], "page_name": account["name"], "ok": True,
           "error": None, "notes": [], "followers_live": None, "days": {}, "audience": {}}
    token, page_id = account["token"], account["id"]
    if not token or not page_id:
        out.update(ok=False, error="Falta el token o el ID de esta página en el .env")
        return out

    try:
        resp = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}",
            params={"fields": "followers_count,fan_count", "access_token": token}, timeout=30,
        )
        info = resp.json()
    except Exception as exc:
        out.update(ok=False, error=f"Error de red hablando con Facebook: {exc}")
        return out
    if not resp.ok:
        out.update(ok=False, error=(info.get("error") or {}).get("message", f"HTTP {resp.status_code}"))
        return out
    live = info.get("followers_count")
    out["followers_live"] = live if live is not None else info.get("fan_count")

    until_ts = int(time.time())
    since_ts = int((datetime.now(timezone.utc) - timedelta(days=days + 1)).timestamp())

    for key, candidates in COMPARE_METRICS.items():
        _metric, series, err = _compare_insight_series(token, page_id, candidates, since_ts, until_ts)
        if err and not series:
            out["notes"].append({"key": key, "label": COMPARE_LABELS[key], "reason": err})
        for day, value in series.items():
            if isinstance(value, (int, float)):
                out["days"].setdefault(day, {})[key] = int(value)
        time.sleep(COMPARE_PAUSE_SECONDS)

    for key, candidates in COMPARE_AUDIENCE_METRICS.items():
        _metric, series, err = _compare_insight_series(token, page_id, candidates, since_ts, until_ts)
        value = series[sorted(series)[-1]] if series else None
        if isinstance(value, dict) and value:
            out["audience"][key] = value
        else:
            out["notes"].append({"key": key, "label": COMPARE_LABELS[key],
                                 "reason": err or "Facebook no devolvió datos"})
        time.sleep(COMPARE_PAUSE_SECONDS)

    # El conteo en vivo es más fresco que el último valor diario de Insights.
    if out["followers_live"] is not None:
        today = reloj.ahora_local().date().isoformat()
        out["days"].setdefault(today, {})["followers"] = int(out["followers_live"])
    return out


def save_page_compare(conn, result):
    now_iso = datetime.now(timezone.utc).isoformat()
    if result["ok"]:
        for day, vals in result["days"].items():
            conn.execute(
                """INSERT INTO page_stats_daily
                   (page_id, day, followers, new_follows, lost_follows, reach, views, engagements, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(page_id, day) DO UPDATE SET
                     followers = COALESCE(excluded.followers, page_stats_daily.followers),
                     new_follows = COALESCE(excluded.new_follows, page_stats_daily.new_follows),
                     lost_follows = COALESCE(excluded.lost_follows, page_stats_daily.lost_follows),
                     reach = COALESCE(excluded.reach, page_stats_daily.reach),
                     views = COALESCE(excluded.views, page_stats_daily.views),
                     engagements = COALESCE(excluded.engagements, page_stats_daily.engagements),
                     updated_at = excluded.updated_at""",
                (result["page_id"], day, vals.get("followers"), vals.get("new_follows"),
                 vals.get("lost_follows"), vals.get("reach"), vals.get("views"),
                 vals.get("engagements"), now_iso),
            )
    notes = result["notes"] if result["ok"] else [{"key": "pagina", "label": "Página", "reason": result["error"]}]
    conn.execute(
        """INSERT INTO page_compare_meta (page_id, page_name, followers_live, refreshed_at, notes, audience)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(page_id) DO UPDATE SET
             page_name = excluded.page_name,
             followers_live = COALESCE(excluded.followers_live, page_compare_meta.followers_live),
             refreshed_at = CASE WHEN ? THEN excluded.refreshed_at ELSE page_compare_meta.refreshed_at END,
             notes = excluded.notes,
             audience = CASE WHEN ? THEN excluded.audience ELSE page_compare_meta.audience END""",
        (result["page_id"], result["page_name"], result["followers_live"], now_iso,
         json.dumps(notes, ensure_ascii=False), json.dumps(result["audience"], ensure_ascii=False),
         1 if result["ok"] else 0, 1 if result["ok"] else 0),
    )


def refresh_compare(page_ids=None):
    """Actualiza desde Facebook las páginas pedidas (o todas). Usa un solo
    refresco a la vez; si ya hay uno corriendo devuelve busy=True."""
    if not _compare_lock.acquire(blocking=False):
        return {"busy": True, "refreshed": [], "errors": []}
    try:
        wanted = {str(p) for p in (page_ids or [])}
        accounts = [a for a in analysis_accounts() if a["id"] and (not wanted or a["id"] in wanted)]
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(fetch_page_compare, accounts))
        conn = get_db()
        for res in results:
            save_page_compare(conn, res)
        conn.commit()
        conn.close()
        return {
            "busy": False,
            "refreshed": [r["page_name"] for r in results if r["ok"]],
            "errors": [{"page_name": r["page_name"], "message": r["error"]} for r in results if not r["ok"]],
        }
    finally:
        _compare_lock.release()


def _compare_local_dt(raw):
    """Texto ISO -> datetime local sin zona (los guardados en UTC se convierten)."""
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = reloj.a_local(dt)
    return dt


WEEKDAYS_ES = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def compare_best_times(conn, account):
    """Cuándo le fue mejor a la página PUBLICANDO (alcance promedio de sus
    publicaciones según hora y día). No es la hora en que la audiencia está
    conectada (Facebook ya no da ese dato en todas las páginas): es lo que
    ha funcionado con tus propias publicaciones."""
    rows = conn.execute(
        """SELECT published_at, scheduled_at, metrics_reach FROM publications
           WHERE status='published' AND metrics_reach IS NOT NULL AND content_type NOT LIKE 'historia%'
             AND (page_id = ? OR page_name = ?)""",
        (account["id"], account["name"]),
    ).fetchall()
    by_hour, by_weekday, used = {}, {}, 0
    for r in rows:
        dt = _compare_local_dt(r["published_at"]) or _compare_local_dt(r["scheduled_at"])
        if not dt:
            continue
        used += 1
        by_hour.setdefault(dt.hour, []).append(r["metrics_reach"])
        by_weekday.setdefault(dt.weekday(), []).append(r["metrics_reach"])

    def pack(bucket, keys, label):
        return [{"key": k, "label": label(k),
                 "avg_reach": round(sum(bucket[k]) / len(bucket[k])) if k in bucket else None,
                 "posts": len(bucket.get(k, []))} for k in keys]

    return {
        "posts_used": used,
        "by_hour": pack(by_hour, range(24), lambda h: f"{h:02d}h"),
        "by_weekday": pack(by_weekday, range(7), lambda d: WEEKDAYS_ES[d]),
    }


def _top_share(data, limit=10):
    total = sum(v for v in data.values() if isinstance(v, (int, float))) or 1
    items = sorted(((k, v) for k, v in data.items() if isinstance(v, (int, float))),
                   key=lambda kv: kv[1], reverse=True)[:limit]
    return [{"key": k, "value": int(v), "pct": round(v / total * 100, 1)} for k, v in items]


def build_compare_payload(page_ids, days):
    wanted = {str(p) for p in (page_ids or [])}
    accounts = [a for a in analysis_accounts() if a["id"] and (not wanted or a["id"] in wanted)]
    cutoff = (reloj.ahora_local().date() - timedelta(days=days)).isoformat()
    conn = get_db()
    pages_out, last_updated = [], None

    for acc in accounts:
        rows = conn.execute(
            "SELECT * FROM page_stats_daily WHERE page_id = ? AND day >= ? ORDER BY day",
            (acc["id"], cutoff),
        ).fetchall()
        meta = conn.execute("SELECT * FROM page_compare_meta WHERE page_id = ?", (acc["id"],)).fetchone()

        series, prev_followers = [], None
        for r in rows:
            new, lost = r["new_follows"], r["lost_follows"]
            net = (new or 0) - (lost or 0) if (new is not None or lost is not None) else None
            delta = (r["followers"] - prev_followers
                     if r["followers"] is not None and prev_followers is not None else None)
            if r["followers"] is not None:
                prev_followers = r["followers"]
            series.append({
                "day": r["day"], "followers": r["followers"], "new": new, "lost": lost,
                "net": net, "delta": delta, "reach": r["reach"], "views": r["views"],
                "engagements": r["engagements"],
            })

        followers_points = [s["followers"] for s in series if s["followers"] is not None]
        followers_now = (meta["followers_live"] if meta and meta["followers_live"] is not None
                         else (followers_points[-1] if followers_points else None))
        first = followers_points[0] if followers_points else None
        growth = (followers_now - first) if (followers_now is not None and first is not None) else None
        span = max(1, len(series) - 1)

        def total(key):
            vals = [s[key] for s in series if s[key] is not None]
            return sum(vals) if vals else None

        reach_vals = [s["reach"] for s in series if s["reach"] is not None]
        new_total, lost_total = total("new"), total("lost")
        best_day = max((s for s in series if s["net"] is not None), key=lambda s: s["net"], default=None)

        audience = {}
        if meta and meta["audience"]:
            try:
                raw_aud = json.loads(meta["audience"])
            except ValueError:
                raw_aud = {}
            for key in ("countries", "cities", "gender_age"):
                if isinstance(raw_aud.get(key), dict) and raw_aud[key]:
                    audience[key] = _top_share(raw_aud[key], 10 if key != "gender_age" else 20)
            if isinstance(raw_aud.get("online_hours"), dict) and raw_aud["online_hours"]:
                audience["online_hours"] = [
                    {"hour": int(h), "value": int(v)} for h, v in raw_aud["online_hours"].items()
                    if str(h).isdigit() and isinstance(v, (int, float))
                ]
                audience["online_hours"].sort(key=lambda x: x["hour"])

        notes = []
        if meta and meta["notes"]:
            try:
                notes = json.loads(meta["notes"])
            except ValueError:
                notes = []
        if meta and meta["refreshed_at"] and (last_updated is None or meta["refreshed_at"] > last_updated):
            last_updated = meta["refreshed_at"]

        pages_out.append({
            "page_id": acc["id"], "page_name": acc["name"],
            "has_data": bool(rows),
            "refreshed_at": meta["refreshed_at"] if meta else None,
            "followers": followers_now,
            "series": series,
            "totals": {
                "growth": growth,
                "growth_pct": round(growth / first * 100, 2) if growth is not None and first else None,
                "avg_daily_growth": round(growth / span, 1) if growth is not None else None,
                "new": new_total, "lost": lost_total,
                "net": (new_total or 0) - (lost_total or 0) if (new_total is not None or lost_total is not None) else None,
                "reach_avg": round(sum(reach_vals) / len(reach_vals)) if reach_vals else None,
                "reach_peak": max(reach_vals) if reach_vals else None,
                "views": total("views"), "engagements": total("engagements"),
                "best_growth_day": ({"day": best_day["day"], "net": best_day["net"]} if best_day else None),
            },
            "audience": audience,
            "best_times": compare_best_times(conn, acc),
            "notes": notes,
        })
    conn.close()
    return {"days": days, "last_updated": last_updated, "pages": pages_out}


@app.get("/api/compare")
def api_compare():
    ids = [p for p in request.args.get("pages", "").split(",") if p]
    try:
        days = int(request.args.get("days", 28))
    except ValueError:
        days = 28
    days = min(max(days, 1), COMPARE_FETCH_DAYS)
    return jsonify(build_compare_payload(ids, days))


@app.post("/api/compare/refresh")
def api_compare_refresh():
    data = request.get_json(force=True, silent=True) or {}
    result = refresh_compare(data.get("page_ids") or [])
    if result.get("busy"):
        return jsonify({"ok": False, "message": "Ya hay una actualización en curso, espera a que termine."}), 409
    return jsonify({"ok": True, **result})


def compare_refresh_loop():
    """Hilo de fondo: refresca el comparador de todas las páginas cada pocas
    horas para que el historial siga creciendo aunque nadie abra el apartado."""
    time.sleep(120)  # deja arrancar el servidor primero
    while True:
        if not process_lock.is_holder():  # otra instancia es la duena de los bucles
            time.sleep(10)
            continue
        try:
            refresh_compare()
        except Exception as exc:
            print(f"[comparador] error en el refresco automático: {exc}")
        time.sleep(COMPARE_AUTO_REFRESH_SECONDS)



# ---------------------------------------------------------------------------
# Centro de analisis: guarda TODO lo que Facebook entrega por video (historial
# de fotos, comentarios con texto) y la evaluacion que Claude escribe aparte.
# ---------------------------------------------------------------------------
def _to_int(v):
    try:
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return int(v)
    except Exception:
        pass
    return None


def centro_extract(raw):
    """Saca de metrics_raw (lo que devolvio Facebook) las cifras utiles."""
    raw = raw or {}
    social = raw.get("post_video_social_actions") or {}
    social = {str(k).lower(): v for k, v in social.items()} if isinstance(social, dict) else {}
    plays = _to_int(raw.get("fb_reels_total_plays"))
    if plays is None:
        plays = _to_int(raw.get("blue_reels_play_count"))
    if plays is None:
        plays = _to_int(raw.get("story_media_view"))
    return {
        "plays": plays,
        "replays": _to_int(raw.get("fb_reels_replay_count")),
        "followers": _to_int(raw.get("post_video_followers")),
        "view_time_ms": _to_int(raw.get("post_video_view_time")),
        "shares": _to_int(social.get("share")),
        "comments": _to_int(social.get("comment")),
        "likes": _to_int(social.get("like")),
    }


def init_centro_tables():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS post_metrics_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            publication_id INTEGER,
            taken_at TEXT,
            reach INTEGER, reactions INTEGER, comments INTEGER, shares INTEGER,
            plays INTEGER, replays INTEGER, followers INTEGER,
            avg_watch_ms INTEGER, view_time_ms INTEGER,
            raw TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS post_comments (
            publication_id INTEGER,
            comment_id TEXT,
            message TEXT,
            like_count INTEGER,
            created_time TEXT,
            PRIMARY KEY (publication_id, comment_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS claude_evaluation (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            data_as_of TEXT,
            payload TEXT
        )
    """)
    # Rescata de lo ya guardado (sin llamar a Facebook): compartidos,
    # reproducciones, repeticiones y seguidores ganados por video.
    rows = conn.execute("SELECT id, metrics_raw, metrics_shares, metrics_comments, metrics_plays FROM publications WHERE metrics_raw IS NOT NULL").fetchall()
    for r in rows:
        try:
            ex = centro_extract(json.loads(r["metrics_raw"]))
        except Exception:
            continue
        conn.execute(
            """UPDATE publications SET metrics_shares=COALESCE(metrics_shares, ?),
               metrics_comments=COALESCE(metrics_comments, ?), metrics_plays=COALESCE(metrics_plays, ?),
               metrics_replays=COALESCE(metrics_replays, ?), metrics_followers=COALESCE(metrics_followers, ?),
               metrics_view_time_ms=COALESCE(metrics_view_time_ms, ?) WHERE id=?""",
            (ex["shares"], ex["comments"], ex["plays"], ex["replays"], ex["followers"], ex["view_time_ms"], r["id"]),
        )
    conn.commit()
    conn.close()


def save_centro_snapshot(conn, row, account, metrics):
    ex = centro_extract(metrics.get("raw"))
    conn.execute(
        """UPDATE publications SET metrics_plays=?, metrics_replays=?, metrics_followers=?,
           metrics_view_time_ms=? WHERE id=?""",
        (ex["plays"], ex["replays"], ex["followers"], ex["view_time_ms"], row["id"]),
    )
    conn.execute(
        """INSERT INTO post_metrics_history (publication_id, taken_at, reach, reactions, comments,
           shares, plays, replays, followers, avg_watch_ms, view_time_ms, raw)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (row["id"], datetime.now(timezone.utc).isoformat(), metrics["reach"], metrics["reactions"],
         metrics["comments"], metrics["shares"], ex["plays"], ex["replays"], ex["followers"],
         metrics["avg_watch_ms"], ex["view_time_ms"], json.dumps(metrics["raw"])),
    )
    if is_story_type(row["content_type"]):
        return
    # Texto de los comentarios (si Facebook lo permite; si falla, no pasa nada).
    try:
        resp = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{row['fb_post_id']}/comments",
            params={"fields": "id,message,like_count,created_time", "limit": 50,
                    "access_token": account["token"]}, timeout=30)
        if resp.ok:
            for c in resp.json().get("data", []):
                conn.execute(
                    "INSERT OR REPLACE INTO post_comments VALUES (?,?,?,?,?)",
                    (row["id"], c.get("id"), c.get("message"), c.get("like_count"), c.get("created_time")),
                )
    except Exception:
        pass


@app.get("/api/evaluation")
def api_evaluation():
    """Ultima evaluacion escrita por Claude (la pantalla 'Analisis de Claude').
    No llama a Facebook ni a ningun modelo: solo muestra lo que Claude dejo guardado."""
    conn = get_db()
    r = conn.execute("SELECT * FROM claude_evaluation ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    if not r:
        return jsonify({"empty": True})
    try:
        payload = json.loads(r["payload"])
    except Exception:
        payload = {}
    return jsonify({"empty": False, "created_at": r["created_at"], "data_as_of": r["data_as_of"], "payload": payload})


init_centro_tables()



# ---------------------------------------------------------------------------
# Seguimiento por periodo: congela una "linea base" (28 dias antes del inicio)
# y compara el progreso real contra ella. Primer uso: Dedika Studio, 30 dias
# desde 2026-10-03 (empieza a trabajarla con contenido nuevo).
# ---------------------------------------------------------------------------
TRACKING_DEFAULT_PLANS = [
    # Seguimiento retirado (octubre 2026): ya no se crea ningun plan por defecto.
]
_TRACKING_DEFAULT_PLANS_ANTES = [
    {"page_id": "649013085463519", "page_name": "Dedika Studio", "start_date": "2026-10-03", "days": 30,
     "notes": "Pagina que paso por muchos tipos de contenido; desde esta fecha se trabaja con contenido nuevo. "
              "Las caidas de seguidores y los numeros bajos anteriores se consideran normales."},
]


def _local_date(value):
    """Fecha local (de esta computadora) de un published_at: sin zona horaria se
    asume ya local; con zona (+00:00) se convierte."""
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone()
    return d.date()


def _mean(values):
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def _video_stats(conn, page_id, start, before):
    """Promedios de los videos publicados antes (before=True) o desde (before=False) la fecha de inicio."""
    rows = conn.execute(
        """SELECT published_at, metrics_reach, metrics_plays, metrics_reactions, metrics_comments,
           metrics_shares, metrics_raw FROM publications
           WHERE page_id=? AND status='published' AND metrics_reach IS NOT NULL AND content_type NOT LIKE 'historia%'""", (page_id,)).fetchall()
    sel = []
    for r in rows:
        d = _local_date(r["published_at"])
        if d is None:
            continue
        if (d < start) if before else (d >= start):
            sel.append(r)
    ret3 = []
    for r in sel:
        try:
            g = (json.loads(r["metrics_raw"] or "{}").get("post_video_retention_graph") or {})
            if g.get("3") is not None:
                ret3.append(float(g["3"]) * 100)
        except Exception:
            pass
    return {
        "videos": len(sel),
        "avg_reach_per_video": _mean([r["metrics_reach"] for r in sel]),
        "avg_plays_per_video": _mean([r["metrics_plays"] for r in sel]),
        "total_reactions": sum(r["metrics_reactions"] or 0 for r in sel),
        "total_comments": sum(r["metrics_comments"] or 0 for r in sel),
        "total_shares": sum(r["metrics_shares"] or 0 for r in sel),
        "avg_retention_3s": _mean(ret3),
    }


def _plan_baseline(conn, page_id, start):
    from datetime import timedelta
    rows = conn.execute(
        "SELECT * FROM page_stats_daily WHERE page_id=? AND day>=? AND day<=? ORDER BY day",
        (page_id, (start - timedelta(days=28)).isoformat(), (start - timedelta(days=1)).isoformat())).fetchall()
    b = {
        "window_days": len(rows),
        "followers_start": rows[-1]["followers"] if rows else None,
        "avg_daily_reach": _mean([r["reach"] for r in rows]),
        "avg_daily_views": _mean([r["views"] for r in rows]),
        "avg_daily_engagements": _mean([r["engagements"] for r in rows]),
        "total_new": sum(r["new_follows"] or 0 for r in rows),
        "total_lost": sum(r["lost_follows"] or 0 for r in rows),
    }
    b["net_followers"] = b["total_new"] - b["total_lost"]
    b["avg_daily_net"] = round(b["net_followers"] / len(rows), 1) if rows else None
    b.update({"video_" + k: v for k, v in _video_stats(conn, page_id, start, True).items()})
    return b


def init_tracking_tables():
    from datetime import date
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tracking_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            page_id TEXT, page_name TEXT, start_date TEXT, days INTEGER,
            baseline TEXT, notes TEXT, created_at TEXT
        )
    """)
    for plan in TRACKING_DEFAULT_PLANS:
        exists = conn.execute("SELECT 1 FROM tracking_plans WHERE page_id=? AND start_date=?",
                              (plan["page_id"], plan["start_date"])).fetchone()
        if exists:
            continue
        baseline = _plan_baseline(conn, plan["page_id"], date.fromisoformat(plan["start_date"]))
        conn.execute(
            "INSERT INTO tracking_plans (page_id, page_name, start_date, days, baseline, notes, created_at) VALUES (?,?,?,?,?,?,?)",
            (plan["page_id"], plan["page_name"], plan["start_date"], plan["days"], json.dumps(baseline),
             plan["notes"], datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()


@app.get("/api/tracking")
def api_tracking():
    """Progreso de cada plan de seguimiento contra su linea base congelada.
    Solo lee la base local (el Comparador y Analisis la mantienen al dia)."""
    from datetime import date, timedelta
    conn = get_db()
    today = reloj.ahora_local().date()
    plans = []
    for p in conn.execute("SELECT * FROM tracking_plans ORDER BY id").fetchall():
        start = date.fromisoformat(p["start_date"])
        end = start + timedelta(days=p["days"] - 1)
        rows = conn.execute(
            "SELECT * FROM page_stats_daily WHERE page_id=? AND day>=? ORDER BY day",
            (p["page_id"], (start - timedelta(days=14)).isoformat())).fetchall()
        in_plan = [r for r in rows if r["day"] >= start.isoformat()]
        complete = [r for r in in_plan if r["day"] < today.isoformat()]
        baseline = json.loads(p["baseline"] or "{}")
        followers_now = rows[-1]["followers"] if rows else None
        current = {
            "complete_days": len(complete),
            "followers_now": followers_now,
            "followers_change": (followers_now - baseline["followers_start"])
                if followers_now is not None and baseline.get("followers_start") is not None else None,
            "total_new": sum(r["new_follows"] or 0 for r in in_plan),
            "total_lost": sum(r["lost_follows"] or 0 for r in in_plan),
            "avg_daily_reach": _mean([r["reach"] for r in complete]),
            "avg_daily_views": _mean([r["views"] for r in complete]),
            "avg_daily_engagements": _mean([r["engagements"] for r in complete]),
        }
        current["avg_daily_net"] = round((current["total_new"] - current["total_lost"]) / len(complete), 1) if complete else None
        current.update({"video_" + k: v for k, v in _video_stats(conn, p["page_id"], start, False).items()})
        plans.append({
            "id": p["id"], "page_id": p["page_id"], "page_name": p["page_name"], "notes": p["notes"],
            "start_date": p["start_date"], "end_date": end.isoformat(), "days": p["days"],
            "day_number": min(max((today - start).days + 1, 0), p["days"]),
            "days_left": max((end - today).days, 0),
            "baseline": baseline, "current": current,
            "series": [{"day": r["day"], "followers": r["followers"], "reach": r["reach"], "views": r["views"],
                        "new": r["new_follows"], "lost": r["lost_follows"], "engagements": r["engagements"],
                        "in_plan": r["day"] >= start.isoformat(), "partial": r["day"] >= today.isoformat()} for r in rows],
        })
    conn.close()
    return jsonify({"plans": plans, "today": today.isoformat()})


init_tracking_tables()

# Inicio de sesión del equipo: exige sesión en todo /api/ y /media/ (ver auth.py).
import auth
auth.init(app, get_db, BASE_DIR)

import tiktok_publisher
tiktok_publisher.init(app, get_db, BASE_DIR, LIBRARY_DIR, gemini=call_gemini, pages=load_accounts)
import tiktok_bulkpublish
tiktok_bulkpublish.init(app, get_db, BASE_DIR)
import youtube_publisher
youtube_publisher.init(app, get_db, BASE_DIR, gemini=call_gemini)
import super_gema
super_gema.init(app, get_db, call_gemini, load_accounts, compute_pages_health, health_context_text,
                schedule_library_item, scan_library, sync_facebook_registro, bulk_delay=BULK_PUBLISH_DELAY_SECONDS,
                cancel_library_item=cancel_library_item, mark_published=mark_library_item_published,
                story_pool={"scan": scan_story_pool, "page_ids": story_pool_page_ids,
                            "available": story_pool_available, "instantiate": instantiate_story_pool_clip})
import gema_nueva
gema_nueva.init(app, get_db, call_gemini, load_accounts)
import voz_elevenlabs
voz_elevenlabs.init(app)
import global_stats
global_stats.init(app, get_db, load_accounts)
import tiktok_manual
tiktok_manual.init(app)
import paginas
paginas.init(app, get_db, load_accounts)
_background_started = False


def _on_lock_acquired():
    """Corre UNA vez al obtener el candado, antes de que los bucles empiecen a trabajar."""
    print("[cifrado]", crypto_tokens.migrate_tokens_once(get_db), flush=True)


def start_background():
    """Arranca los programadores de fondo (historias, publicaciones, registro, Drive).
    Solo lo llama el punto de entrada de produccion (wsgi.py); una sola vez por proceso.
    Importar este modulo (pruebas, scripts) NO arranca ni publica nada."""
    global _background_started
    if _background_started:
        return
    _background_started = True
    print("[cifrado]", crypto_tokens.check_config(), flush=True)
    # El candado NO bloquea el arranque web. Los bucles arrancan siempre pero solo trabajan
    # cuando process_lock.is_holder() es True (ver el inicio de cada bucle).
    process_lock.start(on_acquire=_on_lock_acquired)
    threading.Thread(target=local_scheduler_loop, daemon=True).start()
    threading.Thread(target=compare_refresh_loop, daemon=True).start()
    threading.Thread(target=registro_loop, daemon=True).start()
    if not dbmod.IS_PG:  # la sincronizacion entre PCs por carpetas no aplica en la nube
        threading.Thread(target=_rc.bucle, args=(DB_PATH, REGISTRO_DIR), daemon=True).start()


if __name__ == "__main__":
    # Modo local (python server.py). En la nube se usa gunicorn wsgi:app (ver Procfile).
    start_background()
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Dedika Studio Publisher - servidor en http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
