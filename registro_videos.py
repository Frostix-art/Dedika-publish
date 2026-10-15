"""Registro unificado de videos (Eter Publisher).

Dos modos de almacenamiento, con la MISMA interfaz:

  ARCHIVOS (por defecto, tu PC): F:\\ETER PUBLISARE (cambia con ETER_VIDEOS_RAIZ)
      paginas.json                              <- paginas y estado de la cuenta en cada red
      VIDEOS DATA BASE\\<PAGINA>\\video.mp4       <- los videos (NUNCA se mueven)
      DATA BASE INFO VIDEO\\<PAGINA>\\<titulo>__<id>.json  <- un JSON por video

  BASE DE DATOS (Railway): se activa con DATABASE_URL o REGISTRO_BACKEND=db.
      Tablas reg_paginas y reg_videos. Los videos viven en Google Drive y se bajan
      a una carpeta temporal (RAIZ/VIDEOS DATA BASE/<PAGINA>) solo mientras hacen falta
      (ver drive_sync.py).

El ID es una huella del contenido del archivo (tamano + 3 bloques de 1 MB), asi
que renombrar el video no pierde el historial. Cada registro lleva un bloque por red
(facebook / youtube / tiktok) con su estado: pendiente | programado | publicado |
manual | fallido | sin_cuenta (la pagina aun no tiene cuenta activa en esa red).

Uso:  python registro_videos.py            (escanea una vez y crea lo que falte)
      python registro_videos.py estado     (resumen por pagina y red)
Desde el servidor:  registro_videos.bucle()  en un hilo, y  registro_videos.marcar(...)
cada vez que se publique o programe algo.
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import unicodedata
from datetime import datetime
import reloj
from pathlib import Path

# En la nube no existe F:\ : la raiz es solo una carpeta temporal (el registro vive en la base).
RAIZ = Path(os.environ.get("ETER_VIDEOS_RAIZ")
            or (os.path.join(tempfile.gettempdir(), "dedika-registro")
                if os.environ.get("DATABASE_URL", "").strip() else r"F:\ETER PUBLISARE"))
VIDEOS = "VIDEOS DATA BASE"
INFO = "DATA BASE INFO VIDEO"
EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
REDES = ("facebook", "youtube", "tiktok")
ESTADOS = {"pendiente", "programado", "publicado", "manual", "fallido", "sin_cuenta"}
_lock = threading.RLock()

# Se usa solo la primera vez para crear paginas.json; despues manda ese archivo.
# "activa" = la pagina ya tiene cuenta conectada en esa red; "pendiente" = falta la cuenta.
PAGINAS_INICIALES = {
    "ASI SE HACE": {"nombre": "Así Se Hace", "facebook": "activa", "youtube": "pendiente", "tiktok": "activa"},
    "CINE EXPRESS": {"nombre": "Cine Express", "facebook": "activa", "youtube": "pendiente", "tiktok": "activa"},
    "LA RECETA DEL DIA": {"nombre": "La Receta del Día", "facebook": "activa", "youtube": "pendiente", "tiktok": "activa"},
    "ETER KPOP MEXICANO": {"nombre": "ÉTER: K-Pop Mexicano", "facebook": "activa", "youtube": "pendiente", "tiktok": "pendiente"},
}


def _ahora():
    return reloj.ahora_local().strftime("%Y-%m-%dT%H:%M")


def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:60] or "video"


def huella_desde(size, leer):
    """Huella a partir del tamano y una funcion leer(pos, n) -> bytes.
    Sirve igual para un archivo en disco que para lecturas por rango en Drive."""
    h = hashlib.sha1(str(size).encode())
    for pos in (0, max(size // 2 - 524288, 0), max(size - 1048576, 0)):
        h.update(leer(pos, 1048576))
    return h.hexdigest()[:16]


def huella(ruta):
    size = os.path.getsize(ruta)
    with open(ruta, "rb") as f:
        def leer(pos, n):
            f.seek(pos)
            return f.read(n)
        return huella_desde(size, leer)


def _leer(ruta):
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)


def _guardar(ruta, datos):
    ruta = Path(ruta)
    tmp = ruta.with_name("." + ruta.name + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ruta)


# ---------------------------------------------------------------------------
# Almacenamiento: archivos JSON (PC) o base de datos (Railway)
# ---------------------------------------------------------------------------
def modo_db():
    return bool(os.environ.get("DATABASE_URL", "").strip()) or os.environ.get("REGISTRO_BACKEND", "").lower() == "db"


_tablas_ok = set()


def _conn():
    """Conexion a la base (misma capa db.py que usa el servidor). Crea las tablas si faltan."""
    import db as dbmod
    ruta = os.environ.get("DATABASE_PATH") or str(Path(__file__).resolve().parent / "eter.db")
    conn = dbmod.connect(ruta)
    clave = (os.environ.get("DATABASE_URL") or ruta)
    if clave not in _tablas_ok:
        conn.execute("CREATE TABLE IF NOT EXISTS reg_paginas (clave TEXT PRIMARY KEY, data TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS reg_videos (clave TEXT NOT NULL, vid TEXT NOT NULL, "
                     "data TEXT NOT NULL, PRIMARY KEY (clave, vid))")
        conn.commit()
        _tablas_ok.add(clave)
    return conn


def _items(clave, raiz=RAIZ):
    """[(vid, datos, ref)] de todos los videos de una pagina. ref = ruta del JSON (archivos) o None (base)."""
    out = []
    if modo_db():
        conn = _conn()
        try:
            for r in conn.execute("SELECT vid, data FROM reg_videos WHERE clave = ?", (clave,)).fetchall():
                out.append((r["vid"], json.loads(r["data"]), None))
        finally:
            conn.close()
        return out
    for p in (Path(raiz) / INFO / clave).glob("*__*.json"):
        try:
            out.append((p.stem.rsplit("__", 1)[1], _leer(p), p))
        except (OSError, ValueError):
            continue
    return out


def _poner(clave, vid, datos, ref=None, raiz=RAIZ):
    """Guarda (crea o reemplaza) el registro de un video."""
    if modo_db():
        conn = _conn()
        try:
            conn.execute("INSERT OR REPLACE INTO reg_videos (clave, vid, data) VALUES (?, ?, ?)",
                         (clave, vid, json.dumps(datos, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
        return None
    destino = Path(raiz) / INFO / clave / f"{slug(Path(datos.get('archivo', 'video')).stem)}__{vid}.json"
    _guardar(destino, datos)
    if ref is not None and Path(ref) != destino and Path(ref).exists():
        Path(ref).unlink()
    return destino


def listar(clave, raiz=RAIZ):
    """Lista de dicts (uno por video) de una pagina, cada uno con su 'id'. Funciona en ambos modos."""
    out = []
    for vid, d, _ref in _items(clave, raiz):
        d = dict(d)
        d.setdefault("id", vid)
        out.append(d)
    return out


def cargar_paginas(raiz=RAIZ):
    """Lee la configuracion de paginas (paginas.json o tabla reg_paginas) y agrega las iniciales que falten."""
    if modo_db():
        conn = _conn()
        try:
            cfg = {r["clave"]: json.loads(r["data"]) for r in conn.execute("SELECT clave, data FROM reg_paginas").fetchall()}
            cambio = False
            for clave, valores in PAGINAS_INICIALES.items():
                if clave not in cfg:
                    cfg[clave] = dict(valores)
                    conn.execute("INSERT OR REPLACE INTO reg_paginas (clave, data) VALUES (?, ?)",
                                 (clave, json.dumps(valores, ensure_ascii=False)))
                    cambio = True
            if cambio:
                conn.commit()
        finally:
            conn.close()
        return cfg
    raiz = Path(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    ruta = raiz / "paginas.json"
    cfg = _leer(ruta) if ruta.exists() else {}
    cambio = not ruta.exists()
    for clave, valores in PAGINAS_INICIALES.items():
        if clave not in cfg:
            cfg[clave] = dict(valores)
            cambio = True
    if cambio:
        _guardar(ruta, cfg)
    return cfg


def guardar_paginas(cfg, raiz=RAIZ):
    """Guarda la configuracion completa de paginas (usado por la migracion)."""
    if modo_db():
        conn = _conn()
        try:
            for clave, valores in cfg.items():
                conn.execute("INSERT OR REPLACE INTO reg_paginas (clave, data) VALUES (?, ?)",
                             (clave, json.dumps(valores, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
    else:
        _guardar(Path(raiz) / "paginas.json", cfg)


def enlazar_pagina(clave, campo, valor):
    """Guarda en la pagina el enlace a su cuenta de otra red.
    campo: 'youtube_channel_id' o 'tiktok_open_id'. valor=None lo quita."""
    if campo not in ("youtube_channel_id", "tiktok_open_id"):
        raise ValueError("campo no valido")
    with _lock:
        cfg = cargar_paginas()
        if clave not in cfg:
            return False
        # Una cuenta solo puede estar enlazada a una pagina.
        if valor:
            for k, v in cfg.items():
                if k != clave and v.get(campo) == valor:
                    v.pop(campo, None)
        if valor:
            cfg[clave][campo] = valor
            cfg[clave]["youtube" if campo.startswith("youtube") else "tiktok"] = "activa"
        else:
            cfg[clave].pop(campo, None)
            cfg[clave]["youtube" if campo.startswith("youtube") else "tiktok"] = "pendiente"
        guardar_paginas(cfg)
        return True


def reparar_paginas():
    """Quita de la base las paginas con el nombre roto ("AsÃ­ Se Hace"): sus videos pasan a la
    pagina buena (o la pagina se renombra si no existe una buena). Solo en modo base de datos."""
    if not modo_db():
        return []
    from textfix import arreglar
    hechas = []
    with _lock:
        conn = _conn()
        try:
            cfg = {r["clave"]: json.loads(r["data"]) for r in conn.execute("SELECT clave, data FROM reg_paginas").fetchall()}
            for clave in list(cfg):
                v = cfg[clave]
                buena = arreglar(clave)
                nombre_bueno = arreglar(v.get("nombre", ""))
                if buena == clave and nombre_bueno == v.get("nombre", ""):
                    continue
                gemela = None
                for k, kv in cfg.items():
                    if k != clave and arreglar(k) == k and slug(kv.get("nombre", k)) in (slug(nombre_bueno), slug(buena)):
                        gemela = k
                        break
                if gemela is None and buena not in cfg:
                    v["nombre"] = nombre_bueno
                    conn.execute("INSERT OR REPLACE INTO reg_paginas (clave, data) VALUES (?, ?)",
                                 (buena, json.dumps(v, ensure_ascii=False)))
                    destino = buena
                else:
                    destino = gemela or buena
                    for campo in ("youtube_channel_id", "tiktok_open_id"):  # no perder enlaces ya hechos
                        if v.get(campo) and not cfg[destino].get(campo):
                            cfg[destino][campo] = v[campo]
                            conn.execute("INSERT OR REPLACE INTO reg_paginas (clave, data) VALUES (?, ?)",
                                         (destino, json.dumps(cfg[destino], ensure_ascii=False)))
                conn.execute("UPDATE reg_videos SET clave = ? WHERE clave = ? AND vid NOT IN "
                             "(SELECT vid FROM reg_videos WHERE clave = ?)", (destino, clave, destino))
                conn.execute("DELETE FROM reg_videos WHERE clave = ?", (clave,))
                conn.execute("DELETE FROM reg_paginas WHERE clave = ?", (clave,))
                hechas.append((clave, destino))
            conn.commit()
        finally:
            conn.close()
    return hechas


def asegurar_estructura(raiz=RAIZ):
    """Crea las carpetas de cada pagina. En modo archivos: videos e info; en modo base de datos
    solo la carpeta temporal de videos (el registro vive en la base)."""
    raiz = Path(raiz)
    cfg = cargar_paginas(raiz)
    for clave in cfg:
        (raiz / VIDEOS / clave).mkdir(parents=True, exist_ok=True)
        if not modo_db():
            (raiz / INFO / clave).mkdir(parents=True, exist_ok=True)
    return cfg


def _nuevo(clave, cfg_pagina, ruta):
    d = {
        "id": huella(ruta),
        "titulo": ruta.stem,
        "archivo": ruta.name,
        "pagina": cfg_pagina.get("nombre", clave),
        "agregado": _ahora(),
        "en_disco": True,
    }
    for red in REDES:
        d[red] = {"estado": "pendiente" if cfg_pagina.get(red) == "activa" else "sin_cuenta"}
    return d


def registro_nuevo(clave, cfg_pagina, archivo, vid):
    """Registro vacio para un video que aun no esta en disco (lo usa la sincronizacion con Drive)."""
    d = {
        "id": vid,
        "titulo": Path(archivo).stem,
        "archivo": archivo,
        "pagina": cfg_pagina.get("nombre", clave),
        "agregado": _ahora(),
        "en_disco": True,
    }
    for red in REDES:
        d[red] = {"estado": "pendiente" if cfg_pagina.get(red) == "activa" else "sin_cuenta"}
    return d


def ajustar_cuentas(d, cfg_pagina):
    """Pasa 'pendiente' <-> 'sin_cuenta' segun las cuentas activas de la pagina. True si cambio algo."""
    cambio = False
    for red in REDES:
        bloque = d.setdefault(red, {"estado": "pendiente"})
        activa = cfg_pagina.get(red) == "activa"
        if bloque.get("estado") == "sin_cuenta" and activa:
            bloque["estado"] = "pendiente"
            cambio = True
        elif bloque.get("estado") == "pendiente" and not activa:
            bloque["estado"] = "sin_cuenta"
            cambio = True
    return cambio


def _natural_key(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", (s or "").lower())]


def _prefijo_de(nombre, usados):
    """Iniciales del nombre de la pagina (Cine Express -> CE). Si ya las usa otra pagina, agrega un numero."""
    ascii_ = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode()
    palabras = [p for p in re.split(r"[^A-Za-z0-9]+", ascii_) if p]
    base = "".join(p[0] for p in palabras).upper()[:4] or "VID"
    pref, n = base, 2
    while pref in usados:
        pref = f"{base}{n}"
        n += 1
    return pref


def asignar_codigos(raiz=RAIZ):
    """Da un codigo fijo (ej. CE-014) a cada video que aun no lo tiene. El codigo no cambia aunque se renombre
    el archivo y nunca se reutiliza: el contador de cada pagina solo sube. La primera vez se numera en orden
    natural por nombre; los videos que lleguen despues, por fecha de alta. Devuelve cuantos codigos asigno."""
    asignados = 0
    with _lock:
        cfg = cargar_paginas(raiz)
        cambio_cfg = False
        usados = {cp["prefijo_codigo"] for cp in cfg.values() if cp.get("prefijo_codigo")}
        for clave, cp in cfg.items():
            if not cp.get("prefijo_codigo"):
                cp["prefijo_codigo"] = _prefijo_de(cp.get("nombre", clave), usados)
                usados.add(cp["prefijo_codigo"])
                cambio_cfg = True
            items = _items(clave, raiz)
            sin = [t for t in items if not t[1].get("codigo")]
            if not sin:
                continue
            ultimo = int(cp.get("ultimo_codigo") or 0)
            for _v, d, _r in items:  # por si el contador se perdio: nunca bajar del mayor ya usado
                m = re.search(r"(\d+)$", str(d.get("codigo") or ""))
                if m:
                    ultimo = max(ultimo, int(m.group(1)))
            if ultimo == 0 and len(sin) == len(items):
                sin.sort(key=lambda t: _natural_key(t[1].get("archivo")))
            else:
                sin.sort(key=lambda t: (str(t[1].get("agregado") or ""), _natural_key(t[1].get("archivo"))))
            for v, d, ref in sin:
                ultimo += 1
                d["codigo"] = f"{cp['prefijo_codigo']}-{ultimo:03d}"
                _poner(clave, v, d, ref, raiz)
                asignados += 1
            cp["ultimo_codigo"] = ultimo
            cambio_cfg = True
        if cambio_cfg:
            guardar_paginas(cfg, raiz)
    return asignados


def escanear(raiz=RAIZ):
    """Modo archivos: crea el JSON de cada video nuevo, sigue renombrados y ajusta 'sin_cuenta'/'pendiente'.
    Modo base de datos: sincroniza con Drive (drive_sync). Devuelve {'nuevos': n, 'actualizados': n}."""
    if modo_db():
        import drive_sync
        return drive_sync.sincronizar()
    raiz = Path(raiz)
    resumen_ = {"nuevos": 0, "actualizados": 0}
    with _lock:
        cfg = asegurar_estructura(raiz)
        for clave, cp in cfg.items():
            vdir, idir = raiz / VIDEOS / clave, raiz / INFO / clave
            indice = {v: (d, ref) for v, d, ref in _items(clave, raiz)}
            vistos = set()
            for f in sorted(vdir.iterdir()):
                if not f.is_file() or f.suffix.lower() not in EXTS:
                    continue
                if time.time() - f.stat().st_mtime < 10:
                    continue  # todavia se esta copiando
                try:
                    vid = huella(f)
                except OSError:
                    continue
                vistos.add(vid)
                if vid not in indice:
                    nuevo = _nuevo(clave, cp, f)
                    ref = _poner(clave, vid, nuevo, None, raiz)
                    indice[vid] = (nuevo, ref)
                    resumen_["nuevos"] += 1
                    continue
                d, ref = indice[vid]
                if d.get("archivo") != f.name or not d.get("en_disco", True):
                    d.update({"archivo": f.name, "titulo": f.stem, "en_disco": True})
                    ref = _poner(clave, vid, d, ref, raiz)
                    indice[vid] = (d, ref)
                    resumen_["actualizados"] += 1
            for vid, (d, ref) in list(indice.items()):
                cambio = False
                if vid not in vistos and d.get("en_disco", True):
                    d["en_disco"] = False
                    cambio = True
                if ajustar_cuentas(d, cp):
                    cambio = True
                if cambio:
                    _poner(clave, vid, d, ref, raiz)
                    resumen_["actualizados"] += 1
    return resumen_


def _clave_pagina(raiz, pagina):
    """Acepta el nombre de carpeta ('ASI SE HACE') o el nombre de la pagina ('Así Se Hace')."""
    cfg = cargar_paginas(raiz)
    if pagina in cfg:
        return pagina
    s = slug(pagina)
    for clave, cp in cfg.items():
        if slug(clave) == s or slug(cp.get("nombre", "")) == s:
            return clave
    return None


def marcar(pagina, red, estado, archivo=None, vid=None, fecha=None, raiz=RAIZ, **extra):
    """Registra que un video se publico/programo/fallo en una red.
    Localiza el registro por id (vid) o por nombre de archivo. Devuelve la ruta (o 'db:pagina/id') o None.
    Ej.: marcar('Así Se Hace', 'facebook', 'publicado', archivo='Asi se hace Sofa.mp4',
                fecha='2026-10-11T15:00', post_id='123')"""
    if red not in REDES or estado not in ESTADOS:
        raise ValueError(f"red/estado invalido: {red}/{estado}")
    raiz = Path(raiz)
    with _lock:
        clave = _clave_pagina(raiz, pagina)
        if not clave:
            return None
        hallado = None
        for v, d, ref in _items(clave, raiz):
            if (vid and v == vid) or (not vid and archivo and d.get("archivo") == archivo):
                hallado = (v, d, ref)
                break
        if hallado is None:
            return None
        v, d, ref = hallado
        bloque = d.setdefault(red, {})
        hist = bloque.get("historial", [])
        hist.append({"estado": estado, "fecha": fecha or _ahora(), "registrado": _ahora()})
        bloque.update({"estado": estado, "fecha": fecha or _ahora(), "historial": hist})
        if estado in ("pendiente", "sin_cuenta"):
            bloque.pop("fecha", None)  # sin publicacion no hay fecha que mostrar
        bloque.update(extra)
        return _poner(clave, v, d, ref, raiz) or f"db:{clave}/{v}"


def marcar_si_cambia(pagina, red, estado, archivo=None, vid=None, fecha=None, raiz=RAIZ, **extra):
    """Como marcar(), pero solo escribe si el estado/fecha cambio (no llena el historial).
    Devuelve la ruta si escribio, None si no hubo cambio o no encontro el video."""
    raiz = Path(raiz)
    with _lock:
        clave = _clave_pagina(raiz, pagina)
        if not clave:
            return None
        for v, d, _ref in _items(clave, raiz):
            if (vid and v == vid) or (archivo and d.get("archivo") == archivo):
                b = d.get(red) or {}
                igual = (b.get("estado") == estado and (fecha is None or b.get("fecha") == fecha)
                         and all(b.get(k) == val for k, val in extra.items()))
                if igual:
                    return None
                return marcar(clave, red, estado, archivo=d.get("archivo"), fecha=fecha, raiz=raiz, **extra)
    return None


def promover_vencidos(red="youtube", raiz=RAIZ):
    """Pasa de programado a publicado lo que ya llego a su hora (YouTube lo publica solo con publishAt).
    Devuelve cuantos cambio."""
    raiz = Path(raiz)
    ahora = reloj.ahora_local().strftime("%Y-%m-%dT%H:%M")
    n = 0
    with _lock:
        for clave in cargar_paginas(raiz):
            for v, d, _ref in _items(clave, raiz):
                b = d.get(red) or {}
                fecha = str(b.get("fecha") or "")
                if b.get("estado") == "programado" and fecha and fecha[:16] <= ahora:
                    marcar(clave, red, "publicado", vid=v, fecha=fecha, raiz=raiz)
                    n += 1
    return n


def resumen(raiz=RAIZ):
    """{pagina: {red: {estado: cantidad}}}"""
    raiz = Path(raiz)
    out = {}
    for clave in cargar_paginas(raiz):
        por_red = {r: {} for r in REDES}
        for _v, d, _ref in _items(clave, raiz):
            for r in REDES:
                e = d.get(r, {}).get("estado", "pendiente")
                por_red[r][e] = por_red[r].get(e, 0) + 1
        out[clave] = por_red
    return out


def bucle(raiz=RAIZ, cada=300):
    """Hilo de fondo: escanea al arrancar y luego cada `cada` segundos."""
    while True:
        try:
            r = escanear(raiz)
            promover_vencidos("youtube", raiz)
            if r["nuevos"] or r["actualizados"]:
                print(f"[registro videos] {r['nuevos']} nuevo(s), {r['actualizados']} actualizado(s)")
        except Exception as exc:
            print(f"[registro videos] error: {exc}")
        time.sleep(cada)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "estado":
        print(json.dumps(resumen(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(escanear(), ensure_ascii=False))
