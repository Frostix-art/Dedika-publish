"""Registro unificado de videos (Eter Publisher).

Estructura en F:\\ETER PUBLISARE (se puede cambiar con la variable ETER_VIDEOS_RAIZ):

  paginas.json                         <- paginas y estado de la cuenta en cada red
  VIDEOS DATA BASE\\<PAGINA>\\video.mp4  <- los videos (NUNCA se mueven)
  DATA BASE INFO VIDEO\\<PAGINA>\\<titulo>__<id>.json  <- un JSON por video

El ID es una huella del contenido del archivo (tamano + 3 bloques de 1 MB), asi
que renombrar el video no pierde el historial. Cada JSON lleva un bloque por red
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
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

RAIZ = Path(os.environ.get("ETER_VIDEOS_RAIZ", r"F:\ETER PUBLISARE"))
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
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:60] or "video"


def huella(ruta):
    size = os.path.getsize(ruta)
    h = hashlib.sha1(str(size).encode())
    with open(ruta, "rb") as f:
        for pos in (0, max(size // 2 - 524288, 0), max(size - 1048576, 0)):
            f.seek(pos)
            h.update(f.read(1048576))
    return h.hexdigest()[:16]


def _leer(ruta):
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)


def _guardar(ruta, datos):
    ruta = Path(ruta)
    tmp = ruta.with_name("." + ruta.name + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, ruta)


def cargar_paginas(raiz=RAIZ):
    """Lee paginas.json (lo crea la primera vez y agrega las paginas iniciales que falten)."""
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


def asegurar_estructura(raiz=RAIZ):
    """Crea las carpetas de cada pagina (videos e info). Una pagina nueva en paginas.json
    obtiene sus carpetas aqui, sin tocar codigo."""
    raiz = Path(raiz)
    cfg = cargar_paginas(raiz)
    for clave in cfg:
        (raiz / VIDEOS / clave).mkdir(parents=True, exist_ok=True)
        (raiz / INFO / clave).mkdir(parents=True, exist_ok=True)
    return cfg


def _indice(info_dir):
    """{id: ruta del json} de una carpeta info."""
    out = {}
    for p in Path(info_dir).glob("*__*.json"):
        out[p.stem.rsplit("__", 1)[1]] = p
    return out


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


def escanear(raiz=RAIZ):
    """Crea el JSON de cada video nuevo, sigue renombrados y ajusta 'sin_cuenta'/'pendiente'
    segun paginas.json. Devuelve {'nuevos': n, 'actualizados': n}."""
    raiz = Path(raiz)
    resumen = {"nuevos": 0, "actualizados": 0}
    with _lock:
        cfg = asegurar_estructura(raiz)
        for clave, cp in cfg.items():
            vdir, idir = raiz / VIDEOS / clave, raiz / INFO / clave
            indice = _indice(idir)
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
                destino = idir / f"{slug(f.stem)}__{vid}.json"
                if vid not in indice:
                    _guardar(destino, _nuevo(clave, cp, f))
                    indice[vid] = destino
                    resumen["nuevos"] += 1
                    continue
                p = indice[vid]
                d = _leer(p)
                if d.get("archivo") != f.name or not d.get("en_disco", True):
                    d.update({"archivo": f.name, "titulo": f.stem, "en_disco": True})
                    _guardar(destino, d)
                    if p != destino:
                        p.unlink()
                        indice[vid] = destino
                    resumen["actualizados"] += 1
            for vid, p in indice.items():
                d = _leer(p)
                cambio = False
                if vid not in vistos and d.get("en_disco", True):
                    d["en_disco"] = False
                    cambio = True
                for red in REDES:
                    bloque = d.setdefault(red, {"estado": "pendiente"})
                    activa = cp.get(red) == "activa"
                    if bloque.get("estado") == "sin_cuenta" and activa:
                        bloque["estado"] = "pendiente"
                        cambio = True
                    elif bloque.get("estado") == "pendiente" and not activa:
                        bloque["estado"] = "sin_cuenta"
                        cambio = True
                if cambio:
                    _guardar(p, d)
                    resumen["actualizados"] += 1
    return resumen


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
    Localiza el JSON por id (vid) o por nombre de archivo. Devuelve la ruta o None.
    Ej.: marcar('Así Se Hace', 'facebook', 'publicado', archivo='Asi se hace Sofa.mp4',
                fecha='2026-10-11T15:00', post_id='123')"""
    if red not in REDES or estado not in ESTADOS:
        raise ValueError(f"red/estado invalido: {red}/{estado}")
    raiz = Path(raiz)
    with _lock:
        clave = _clave_pagina(raiz, pagina)
        if not clave:
            return None
        idir = raiz / INFO / clave
        ruta = None
        if vid:
            ruta = _indice(idir).get(vid)
        elif archivo:
            for p in idir.glob("*__*.json"):
                if _leer(p).get("archivo") == archivo:
                    ruta = p
                    break
        if ruta is None:
            return None
        d = _leer(ruta)
        bloque = d.setdefault(red, {})
        hist = bloque.get("historial", [])
        hist.append({"estado": estado, "fecha": fecha or _ahora(), "registrado": _ahora()})
        bloque.update({"estado": estado, "fecha": fecha or _ahora(), "historial": hist})
        if estado in ("pendiente", "sin_cuenta"):
            bloque.pop("fecha", None)  # sin publicacion no hay fecha que mostrar
        bloque.update(extra)
        _guardar(ruta, d)
        return ruta


def marcar_si_cambia(pagina, red, estado, archivo=None, vid=None, fecha=None, raiz=RAIZ, **extra):
    """Como marcar(), pero solo escribe si el estado/fecha cambio (no llena el historial).
    Devuelve la ruta si escribio, None si no hubo cambio o no encontro el video."""
    raiz = Path(raiz)
    with _lock:
        clave = _clave_pagina(raiz, pagina)
        if not clave:
            return None
        for p in (raiz / INFO / clave).glob("*__*.json"):
            d = _leer(p)
            if (vid and p.stem.endswith("__" + vid)) or (archivo and d.get("archivo") == archivo):
                b = d.get(red) or {}
                igual = (b.get("estado") == estado and (fecha is None or b.get("fecha") == fecha)
                         and all(b.get(k) == v for k, v in extra.items()))
                if igual:
                    return None
                return marcar(clave, red, estado, archivo=d.get("archivo"), fecha=fecha, raiz=raiz, **extra)
    return None


def promover_vencidos(red="youtube", raiz=RAIZ):
    """Pasa de programado a publicado lo que ya llego a su hora (YouTube lo publica solo con publishAt).
    Devuelve cuantos cambio."""
    raiz = Path(raiz)
    ahora = datetime.now().strftime("%Y-%m-%dT%H:%M")
    n = 0
    with _lock:
        for clave in cargar_paginas(raiz):
            for p in (raiz / INFO / clave).glob("*__*.json"):
                d = _leer(p)
                b = d.get(red) or {}
                fecha = str(b.get("fecha") or "")
                if b.get("estado") == "programado" and fecha and fecha[:16] <= ahora:
                    marcar(clave, red, "publicado", archivo=d.get("archivo"), fecha=fecha, raiz=raiz)
                    n += 1
    return n


def resumen(raiz=RAIZ):
    """{pagina: {red: {estado: cantidad}}}"""
    raiz = Path(raiz)
    out = {}
    for clave in cargar_paginas(raiz):
        por_red = {r: {} for r in REDES}
        for p in (raiz / INFO / clave).glob("*__*.json"):
            d = _leer(p)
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
