"""Almacenamiento de videos en Google Drive.

Hay dos origenes, y cada pagina usa solo uno:

1. Carpeta general (por defecto): cuenta de servicio + carpeta raiz.
   Estructura:  <RAIZ>/<NOMBRE DE LA PAGINA>/<videos...>
   La raiz se identifica por nombre (DRIVE_ROOT_NAME, por defecto "DEDIKA APP") o por id (DRIVE_ROOT_ID).
   Credenciales (nunca en el repo), en este orden:
     a. GOOGLE_SERVICE_ACCOUNT_JSON  -> contenido del JSON (Railway)
     b. GOOGLE_SERVICE_ACCOUNT_FILE  -> ruta al archivo JSON (tu PC)

2. Drive propio de la pagina (OAuth, ver drive_paginas.py): la pagina se autoriza una vez y la app
   actua como esa cuenta de Google, asi que el espacio cuenta contra ella. Estructura dentro de SU Drive:
   <CARPETA DE LA PAGINA>/<videos...>, /YA PUBLICADOS y /BANCO DE HISTORIAS.

"cuenta" en este modulo es None (cuenta de servicio) o la clave de la pagina que tiene Drive propio.
Las funciones que solo reciben un file_id o un folder_id (ensure_local, move_to_published, list_videos...)
averiguan solas la cuenta: la recuerdan al listar y, si no la saben, la prueban una vez.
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
_servicios = {}       # cuenta (None = cuenta de servicio) -> cliente de Drive
_AUTO = object()      # "averigua la cuenta tu": se resuelve por el archivo o la carpeta
_mapa_archivo = {}    # file_id -> cuenta
_mapa_carpeta = {}    # folder_id -> cuenta


def _dp():
    """drive_paginas se importa al usarlo (el la importa a ella: evita el ciclo)."""
    import drive_paginas
    return drive_paginas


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


def sa_configured():
    """True si hay cuenta de servicio (carpeta general)."""
    return bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON") or os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_B64")
                or os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE"))


def cuentas_conectadas():
    """Claves de las paginas con Drive propio (lista vacia si no hay o si la base falla)."""
    try:
        return list(_dp().cuentas())
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] no se pudo leer los Drives por pagina: {exc}")
        return []


def configured():
    return sa_configured() or bool(cuentas_conectadas())


def service(cuenta=None):
    with _lock:
        svc = _servicios.get(cuenta)
        if svc is None:
            from googleapiclient.discovery import build
            creds = _credentials() if cuenta is None else _dp().credenciales(cuenta)
            svc = build("drive", "v3", credentials=creds, cache_discovery=False)
            _servicios[cuenta] = svc
        return svc


def olvidar_cuenta(cuenta):
    """Descarta el cliente y lo aprendido de una cuenta (al reautorizar o desconectar)."""
    with _lock:
        _servicios.pop(cuenta, None)
    for mapa in (_mapa_archivo, _mapa_carpeta):
        for k in [k for k, v in list(mapa.items()) if v == cuenta]:
            mapa.pop(k, None)


def _q(s):
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _list(query, fields="files(id,name,mimeType,size,md5Checksum,modifiedTime,videoMediaMetadata)", cuenta=None):
    out, token = [], None
    while True:
        r = service(cuenta).files().list(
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


# --------------------------------------------------------------------------- que cuenta ve cada cosa
def _cuenta_carpeta(folder_id):
    """Cuenta dueña de una carpeta: la aprendida, o la de la carpeta conectada de alguna pagina; si no, None."""
    if folder_id in _mapa_carpeta:
        return _mapa_carpeta[folder_id]
    cuenta = None
    for c in cuentas_conectadas():
        try:
            if _dp().carpeta(c) == folder_id:
                cuenta = c
                break
        except Exception:  # noqa: BLE001
            continue
    _mapa_carpeta[folder_id] = cuenta
    return cuenta


def _cuenta_archivo(file_id):
    """Cuenta que ve este archivo. La recuerda; si no la sabe, prueba la cuenta de servicio y cada Drive de pagina."""
    if file_id in _mapa_archivo:
        return _mapa_archivo[file_id]
    candidatas = ([None] if sa_configured() else []) + cuentas_conectadas()
    for c in candidatas:
        try:
            service(c).files().get(fileId=file_id, supportsAllDrives=True, fields="id").execute()
        except Exception:  # noqa: BLE001
            continue
        _mapa_archivo[file_id] = c
        return c
    return None  # ninguna lo ve: la llamada siguiente falla con su error normal


# --------------------------------------------------------------------------- carpetas
def _carpetas_hijas(padre, cuenta=None):
    return _list(f"'{padre}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                 "files(id,name,createdTime)", cuenta=cuenta)


def _mas_antigua(carpetas):
    return min(carpetas, key=lambda f: (f.get("createdTime") or "", f["id"])) if carpetas else None


def _buscar_carpeta(padre, nombre, cuenta=None):
    """La carpeta MAS ANTIGUA de `padre` cuyo nombre coincide (sin importar mayusculas, acentos o signos).
    Si hay duplicados siempre devuelve la misma, para que todas las instancias coincidan."""
    want = _norm(nombre)
    return _mas_antigua([f for f in _carpetas_hijas(padre, cuenta) if _norm(f["name"]) == want])


def _asegurar_carpeta(padre, nombre, cuenta=None):
    """(id, creada). Crea la carpeta solo si no existe. Si otra instancia la crea al mismo tiempo
    (Drive tarda unos segundos en mostrar lo recien creado), se queda la mas antigua y la propia va a la papelera."""
    with _crear_lock:
        hit = _buscar_carpeta(padre, nombre, cuenta)
        if hit:
            return hit["id"], False
        f = service(cuenta).files().create(
            body={"name": nombre, "mimeType": FOLDER_MIME, "parents": [padre]},
            supportsAllDrives=True, fields="id,createdTime",
        ).execute()
        import time as _t
        _t.sleep(float(os.environ.get("DRIVE_RECHEQUEO_SEG", "2")))
        ganadora = _buscar_carpeta(padre, nombre, cuenta)
        if ganadora and ganadora["id"] != f["id"]:
            try:
                service(cuenta).files().update(fileId=f["id"], body={"trashed": True}, supportsAllDrives=True, fields="id").execute()
            except Exception as exc:  # noqa: BLE001
                print(f"[drive] no se pudo quitar la carpeta duplicada {nombre}: {exc}")
            return ganadora["id"], False
        return f["id"], True


def ensure_page_folder(nombre):
    """Devuelve (id, creada). Si la carpeta de la pagina no existe la crea dentro de la raiz (carpeta general)."""
    fid = page_folder_id(nombre)
    if fid:
        return fid, False
    return _asegurar_carpeta(root_id(), folder_name_for(nombre))


def asegurar_carpeta_cuenta(nombre, cuenta):
    """Devuelve (id, creada): la carpeta de la pagina en el Drive de SU cuenta (dentro de Mi unidad)."""
    fid, creada = _asegurar_carpeta("root", nombre, cuenta)
    _mapa_carpeta[fid] = cuenta
    return fid, creada


def page_folder_id(page_name):
    """Id de la subcarpeta de Drive cuyo nombre coincide con el de la pagina
    (sin importar mayusculas, acentos de espacios o signos). Con duplicados, la mas antigua.
    Es la de la carpeta general; las paginas con Drive propio usan su carpeta conectada."""
    hit = _buscar_carpeta(root_id(), page_name)
    return hit["id"] if hit else None


def list_videos(folder_id, cuenta=_AUTO):
    """Videos directos de una carpeta (sin subcarpetas)."""
    if cuenta is _AUTO:
        cuenta = _cuenta_carpeta(folder_id)
    files = _list(f"'{folder_id}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false", cuenta=cuenta)
    vids = [f for f in files if Path(f["name"]).suffix.lower() in VIDEO_EXTS]
    for f in vids:
        _mapa_archivo[f["id"]] = cuenta
    return vids


# Banco de historias reutilizables: subcarpeta <PAGINA>/BANCO DE HISTORIAS.
# La crea la app sola al aparecer una pagina (igual que la carpeta de la pagina).
STORY_NAME = os.environ.get("DRIVE_STORY_NAME", "BANCO DE HISTORIAS")


def story_folder_id(page_name):
    """Id de la subcarpeta del banco de historias de una pagina, o None si no existe.
    Si la pagina tiene Drive propio la busca ahi; si no, en la carpeta general."""
    cuenta = _dp().cuenta_de_pagina(page_name)
    if cuenta:
        pid = _dp().carpeta(cuenta)
        return story_folder_in(pid, cuenta) if pid else None
    pid = page_folder_id(page_name)
    return story_folder_in(pid, None) if pid else None


def story_folder_in(page_folder, cuenta=_AUTO):
    if cuenta is _AUTO:
        cuenta = _cuenta_carpeta(page_folder)
    hit = _buscar_carpeta(page_folder, STORY_NAME, cuenta)
    if hit:
        _mapa_carpeta[hit["id"]] = cuenta
    return hit["id"] if hit else None


def ensure_story_folder(page_folder, cuenta=_AUTO):
    """Devuelve (id, creada). Crea BANCO DE HISTORIAS dentro de la carpeta de la pagina si falta."""
    if cuenta is _AUTO:
        cuenta = _cuenta_carpeta(page_folder)
    fid, creada = _asegurar_carpeta(page_folder, STORY_NAME, cuenta)
    _mapa_carpeta[fid] = cuenta
    return fid, creada


# --------------------------------------------------------------------------- descarga
def download(file_id, dest, chunk=8 * 1024 * 1024, cuenta=_AUTO):
    """Descarga en streaming a `dest` (escribe a .part y renombra al final).
    Drive a veces corta la conexion a mitad de un trozo (IncompleteRead, reset, SSL): cada trozo se
    reintenta solo, sin volver a empezar el archivo. Si no se logra, se borra el .part y se avisa."""
    import http.client
    import ssl
    import time
    import httplib2
    from googleapiclient.http import MediaIoBaseDownload
    transitorios = (http.client.HTTPException, OSError, ssl.SSLError, httplib2.HttpLib2Error)
    if cuenta is _AUTO:
        cuenta = _cuenta_archivo(file_id)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = service(cuenta).files().get_media(fileId=file_id, supportsAllDrives=True)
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


def ensure_local(file_id, name, cuenta=_AUTO):
    """Ruta local del archivo de Drive, descargandolo (original, sin recomprimir) si aun no esta."""
    dest = cached_path(file_id, name)
    if not dest.is_file():
        download(file_id, dest, cuenta=cuenta)
    dest.touch()
    return dest


def trash(file_id, cuenta=_AUTO):
    """Manda el archivo a la papelera de Drive (recuperable ~30 dias).
    Devuelve (True, None) o (False, mensaje)."""
    try:
        if cuenta is _AUTO:
            cuenta = _cuenta_archivo(file_id)
        service(cuenta).files().update(fileId=file_id, body={"trashed": True}, supportsAllDrives=True).execute()
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def can_trash(file_id, cuenta=_AUTO):
    """Comprueba sin modificar nada si la cuenta puede mandar el archivo a la papelera."""
    if cuenta is _AUTO:
        cuenta = _cuenta_archivo(file_id)
    f = service(cuenta).files().get(fileId=file_id, supportsAllDrives=True, fields="capabilities(canTrash,canDelete)").execute()
    return bool(f.get("capabilities", {}).get("canTrash"))


# ---------------------------------------------------------------------------
# Carpeta "YA PUBLICADOS": los videos terminados se mueven aqui (con la cuenta de servicio el rol Editor
# no puede mandarlos a la papelera). El usuario los borra desde Drive.
# Carpeta general: <RAIZ>/YA PUBLICADOS. Drive propio: <CARPETA DE LA PAGINA>/YA PUBLICADOS.
# ---------------------------------------------------------------------------
PUBLISHED_NAME = os.environ.get("DRIVE_PUBLISHED_NAME", "YA PUBLICADOS")


def published_folder_id(create=True, cuenta=None):
    """Id de YA PUBLICADOS. Si no existe y create=True intenta crearla
    (en la carpeta general queda a nombre de la cuenta de servicio; lo ideal es crearla tu en Drive)."""
    padre = root_id() if cuenta is None else _dp().carpeta(cuenta)
    if not padre:
        return None
    hit = _buscar_carpeta(padre, PUBLISHED_NAME, cuenta)
    if hit:
        _mapa_carpeta[hit["id"]] = cuenta
        return hit["id"]
    if not create:
        return None
    fid = _asegurar_carpeta(padre, PUBLISHED_NAME, cuenta)[0]
    _mapa_carpeta[fid] = cuenta
    return fid


def folder_url(folder_id):
    return f"https://drive.google.com/drive/folders/{folder_id}"


def move_to_published(file_id, cuenta=_AUTO):
    """Mueve el archivo de su carpeta de pagina a YA PUBLICADOS (del mismo Drive que el archivo).
    Devuelve (True, None) o (False, mensaje)."""
    try:
        if cuenta is _AUTO:
            cuenta = _cuenta_archivo(file_id)
        dest = published_folder_id(create=True, cuenta=cuenta)
        svc = service(cuenta)
        cur = svc.files().get(fileId=file_id, supportsAllDrives=True, fields="parents").execute()
        remove = ",".join(p for p in cur.get("parents", []) if p != dest)
        svc.files().update(
            fileId=file_id, addParents=dest, removeParents=remove or None,
            supportsAllDrives=True, fields="id,parents",
        ).execute()
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _contar(fid, cuenta):
    files = _list(f"'{fid}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false", "files(id,size)", cuenta=cuenta)
    return len(files), sum(int(f.get("size") or 0) for f in files)


def published_stats():
    """Lee YA PUBLICADOS: cuantos archivos hay y cuanto ocupan.
    count / bytes / url / found son los de la carpeta general (como siempre). Ademas devuelve
    `paginas` (una fila por pagina con Drive propio) y `total_count` / `total_bytes` con todo sumado."""
    try:
        fid = published_folder_id(create=False)
        if not fid:
            base = {"found": False, "url": folder_url(root_id()), "count": 0, "bytes": 0}
        else:
            n, b = _contar(fid, None)
            base = {"found": True, "url": folder_url(fid), "count": n, "bytes": b}
    except Exception:  # noqa: BLE001
        if sa_configured():
            raise
        base = {"found": False, "url": None, "count": 0, "bytes": 0}  # solo hay Drives por pagina
    paginas = []
    for c in cuentas_conectadas():
        info = _dp().info_cuenta(c)
        fila = {"clave": c, "nombre": info.get("nombre") or c, "found": False, "count": 0, "bytes": 0,
                "url": info.get("carpeta_url")}
        try:
            pid = published_folder_id(create=False, cuenta=c)
            if pid:
                n, b = _contar(pid, c)
                fila.update(found=True, count=n, bytes=b, url=folder_url(pid))
        except Exception as exc:  # noqa: BLE001
            fila["error"] = str(exc)[:200]
        paginas.append(fila)
    base["paginas"] = paginas
    base["total_count"] = base["count"] + sum(p["count"] for p in paginas)
    base["total_bytes"] = base["bytes"] + sum(p["bytes"] for p in paginas)
    return base
