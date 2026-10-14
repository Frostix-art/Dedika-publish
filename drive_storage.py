"""Almacenamiento de videos en Google Drive (cuenta de servicio).

Estructura esperada en Drive:  <RAIZ>/<NOMBRE DE LA PAGINA>/<videos...>
La carpeta raiz se identifica por nombre (DRIVE_ROOT_NAME, por defecto
"DEDIKA APP") o por id (DRIVE_ROOT_ID).

Credenciales (nunca en el repo), en este orden:
  1. GOOGLE_SERVICE_ACCOUNT_JSON  -> contenido del JSON (Railway)
  2. GOOGLE_SERVICE_ACCOUNT_FILE  -> ruta al archivo JSON (tu PC)
"""
import json
import os
import re
import threading
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER_MIME = "application/vnd.google-apps.folder"
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

_lock = threading.Lock()
_service = None


def _raw_json():
    """JSON de la cuenta de servicio desde variables: texto plano o en base64 (mas facil de pegar en Railway)."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if raw:
        return raw
    b64 = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_B64")
    if b64:
        import base64
        return base64.b64decode(b64.strip()).decode("utf-8")
    return None


def _credentials():
    from google.oauth2 import service_account
    raw = _raw_json()
    if raw:
        return service_account.Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)
    path = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE")
    if path and Path(path).is_file():
        return service_account.Credentials.from_service_account_file(path, scopes=SCOPES)
    raise RuntimeError("Falta GOOGLE_SERVICE_ACCOUNT_JSON_B64, GOOGLE_SERVICE_ACCOUNT_JSON o GOOGLE_SERVICE_ACCOUNT_FILE")


def configured():
    return bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON") or os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_B64")
                or os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE"))


def service():
    global _service
    with _lock:
        if _service is None:
            from googleapiclient.discovery import build
            _service = build("drive", "v3", credentials=_credentials(), cache_discovery=False)
        return _service


def _q(s):
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _list(query, fields="files(id,name,mimeType,size,md5Checksum,modifiedTime,videoMediaMetadata)"):
    out, token = [], None
    while True:
        r = service().files().list(
            q=query, pageSize=200, pageToken=token, supportsAllDrives=True,
            includeItemsFromAllDrives=True, fields=f"nextPageToken,{fields}",
        ).execute()
        out += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            return out


def root_id():
    rid = os.environ.get("DRIVE_ROOT_ID")
    if rid:
        return rid
    name = os.environ.get("DRIVE_ROOT_NAME", "DEDIKA APP")
    hits = _list(f"name = '{_q(name)}' and mimeType = '{FOLDER_MIME}' and trashed = false")
    if not hits:
        raise RuntimeError(f"La carpeta raiz '{name}' no esta compartida con la cuenta de servicio")
    return hits[0]["id"]


def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def folder_name_for(nombre):
    """Nombre de carpeta para una pagina nueva: MAYUSCULAS sin acentos (como las existentes)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]+", " ", s)).strip().upper() or "PAGINA"


_crear_lock = threading.Lock()


def _carpetas_hijas(padre):
    return _list(f"'{padre}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                 "files(id,name,createdTime)")


def _mas_antigua(carpetas):
    return min(carpetas, key=lambda f: (f.get("createdTime") or "", f["id"])) if carpetas else None


def _buscar_carpeta(padre, nombre):
    """La carpeta MAS ANTIGUA de `padre` cuyo nombre coincide (sin importar mayusculas, acentos o signos).
    Si hay duplicados siempre devuelve la misma, para que todas las instancias coincidan."""
    want = _norm(nombre)
    return _mas_antigua([f for f in _carpetas_hijas(padre) if _norm(f["name"]) == want])


def _asegurar_carpeta(padre, nombre):
    """(id, creada). Crea la carpeta solo si no existe. Si otra instancia la crea al mismo tiempo
    (Drive tarda unos segundos en mostrar lo recien creado), se queda la mas antigua y la propia va a la papelera."""
    with _crear_lock:
        hit = _buscar_carpeta(padre, nombre)
        if hit:
            return hit["id"], False
        f = service().files().create(
            body={"name": nombre, "mimeType": FOLDER_MIME, "parents": [padre]},
            supportsAllDrives=True, fields="id,createdTime",
        ).execute()
        import time as _t
        _t.sleep(float(os.environ.get("DRIVE_RECHEQUEO_SEG", "2")))
        ganadora = _buscar_carpeta(padre, nombre)
        if ganadora and ganadora["id"] != f["id"]:
            try:
                service().files().update(fileId=f["id"], body={"trashed": True}, supportsAllDrives=True, fields="id").execute()
            except Exception as exc:  # noqa: BLE001
                print(f"[drive] no se pudo quitar la carpeta duplicada {nombre}: {exc}")
            return ganadora["id"], False
        return f["id"], True


def ensure_page_folder(nombre):
    """Devuelve (id, creada). Si la carpeta de la pagina no existe la crea dentro de la raiz."""
    fid = page_folder_id(nombre)
    if fid:
        return fid, False
    return _asegurar_carpeta(root_id(), folder_name_for(nombre))


def page_folder_id(page_name):
    """Id de la subcarpeta de Drive cuyo nombre coincide con el de la pagina
    (sin importar mayusculas, acentos de espacios o signos). Con duplicados, la mas antigua."""
    hit = _buscar_carpeta(root_id(), page_name)
    return hit["id"] if hit else None


def list_videos(folder_id):
    """Videos directos de una carpeta (sin subcarpetas)."""
    files = _list(f"'{folder_id}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false")
    return [f for f in files if Path(f["name"]).suffix.lower() in VIDEO_EXTS]


# Banco de historias reutilizables: subcarpeta <RAIZ>/<PAGINA>/BANCO DE HISTORIAS.
# La crea la app sola al aparecer una pagina (igual que la carpeta de la pagina).
STORY_NAME = os.environ.get("DRIVE_STORY_NAME", "BANCO DE HISTORIAS")


def story_folder_id(page_name):
    """Id de la subcarpeta del banco de historias de una pagina, o None si no existe."""
    pid = page_folder_id(page_name)
    return story_folder_in(pid) if pid else None


def story_folder_in(page_folder):
    hit = _buscar_carpeta(page_folder, STORY_NAME)
    return hit["id"] if hit else None


def ensure_story_folder(page_folder):
    """Devuelve (id, creada). Crea BANCO DE HISTORIAS dentro de la carpeta de la pagina si falta."""
    return _asegurar_carpeta(page_folder, STORY_NAME)


def download(file_id, dest, chunk=8 * 1024 * 1024):
    """Descarga en streaming a `dest` (escribe a .part y renombra al final).
    Drive a veces corta la conexion a mitad de un trozo (IncompleteRead, reset, SSL): cada trozo se
    reintenta solo, sin volver a empezar el archivo. Si no se logra, se borra el .part y se avisa."""
    import http.client
    import ssl
    import time
    import httplib2
    from googleapiclient.http import MediaIoBaseDownload
    transitorios = (http.client.HTTPException, OSError, ssl.SSLError, httplib2.HttpLib2Error)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = service().files().get_media(fileId=file_id, supportsAllDrives=True)
    try:
        with open(part, "wb") as fh:
            dl = MediaIoBaseDownload(fh, req, chunksize=chunk)
            done = False
            while not done:
                for intento in range(6):
                    try:
                        _, done = dl.next_chunk(num_retries=3)
                        break
                    except transitorios as exc:
                        if intento == 5:
                            raise RuntimeError("Drive cortó la descarga de «%s» varias veces seguidas (%s). "
                                               "Reintenta en un momento." % (dest.name, type(exc).__name__)) from exc
                        time.sleep(2 * (intento + 1))
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    os.replace(part, dest)
    return dest


def cache_dir():
    """Carpeta de copias temporales de videos de Drive (solo mientras se publican)."""
    return Path(os.environ.get("MEDIA_CACHE_DIR") or (Path(__file__).resolve().parent / "media" / "cache"))


def cached_path(file_id, name):
    """Donde quedaria la copia local de un archivo de Drive (puede no existir todavia)."""
    return cache_dir() / f"{file_id}{Path(name or '').suffix}"


def ensure_local(file_id, name):
    """Ruta local del archivo de Drive, descargandolo (original, sin recomprimir) si aun no esta."""
    dest = cached_path(file_id, name)
    if not dest.is_file():
        download(file_id, dest)
    dest.touch()
    return dest


def trash(file_id):
    """Manda el archivo a la papelera de Drive (recuperable ~30 dias).
    Devuelve (True, None) o (False, mensaje)."""
    try:
        service().files().update(fileId=file_id, body={"trashed": True}, supportsAllDrives=True).execute()
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def can_trash(file_id):
    """Comprueba sin modificar nada si la cuenta puede mandar el archivo a la papelera."""
    f = service().files().get(fileId=file_id, supportsAllDrives=True, fields="capabilities(canTrash,canDelete)").execute()
    return bool(f.get("capabilities", {}).get("canTrash"))


# ---------------------------------------------------------------------------
# Carpeta "YA PUBLICADOS": los videos terminados se mueven aqui (el rol Editor
# no puede mandarlos a la papelera). El usuario los borra desde Drive.
# ---------------------------------------------------------------------------
PUBLISHED_NAME = os.environ.get("DRIVE_PUBLISHED_NAME", "YA PUBLICADOS")


def published_folder_id(create=True):
    """Id de <RAIZ>/YA PUBLICADOS. Si no existe y create=True intenta crearla
    (queda a nombre de la cuenta de servicio; lo ideal es crearla tu en Drive)."""
    rid = root_id()
    hit = _buscar_carpeta(rid, PUBLISHED_NAME)
    if hit:
        return hit["id"]
    if not create:
        return None
    return _asegurar_carpeta(rid, PUBLISHED_NAME)[0]


def folder_url(folder_id):
    return f"https://drive.google.com/drive/folders/{folder_id}"


def move_to_published(file_id):
    """Mueve el archivo de su carpeta de pagina a YA PUBLICADOS.
    Devuelve (True, None) o (False, mensaje)."""
    try:
        dest = published_folder_id(create=True)
        cur = service().files().get(fileId=file_id, supportsAllDrives=True, fields="parents").execute()
        remove = ",".join(p for p in cur.get("parents", []) if p != dest)
        service().files().update(
            fileId=file_id, addParents=dest, removeParents=remove or None,
            supportsAllDrives=True, fields="id,parents",
        ).execute()
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def published_stats():
    """Lee YA PUBLICADOS: cuantos archivos hay y cuanto ocupan.
    Devuelve dict con found, url, count, bytes."""
    fid = published_folder_id(create=False)
    if not fid:
        return {"found": False, "url": folder_url(root_id()), "count": 0, "bytes": 0}
    files = _list(f"'{fid}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false", "files(id,size)")
    return {
        "found": True, "url": folder_url(fid), "count": len(files),
        "bytes": sum(int(f.get("size") or 0) for f in files),
    }
