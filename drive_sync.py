"""Sincroniza el registro de videos (base de datos) con las carpetas de Drive.

Solo se leen los videos que estan AHORA en Drive: <RAIZ>/<PAGINA>/<video>.
Lo que tengas en tu PC no se importa; lo que subas a Drive aparece solo.

- sincronizar(): registra los videos nuevos como pendientes en cada red con cuenta,
  sigue renombrados y marca fuera de la cola (en_disco=False) lo que ya no esta en la carpeta.
- limpiar_terminados(): mueve a YA PUBLICADOS el video que ya salio en todas sus redes.
  No borra nada: el borrado lo haces tu desde Drive (Configuracion > Cache).
"""
import os
import time
from datetime import datetime, timezone

import drive_storage
import registro_videos as rv

# Redes que deben estar terminadas para mover un video. Por defecto, las que tengan
# cuenta activa en la pagina. Para ignorar alguna: DRIVE_REDES_IGNORAR=tiktok
_IGNORAR = {r.strip().lower() for r in os.environ.get("DRIVE_REDES_IGNORAR", "").split(",") if r.strip()}
_TERMINADO = {"publicado", "manual"}
# Un archivo que Drive modifico hace menos de esto aun se esta subiendo.
_ESPERA_SEG = int(os.environ.get("DRIVE_ESPERA_SUBIDA", "20"))


def _edad_seg(modified_time):
    try:
        t = datetime.fromisoformat(str(modified_time).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - t).total_seconds()
    except (TypeError, ValueError):
        return 9999


def _carpeta_de(clave, cp):
    for nombre in (clave, cp.get("nombre")):
        if nombre:
            fid = drive_storage.page_folder_id(nombre)
            if fid:
                return fid
    return None


# El servidor pone aqui su load_accounts() (las paginas PAGE_n_* de las variables de entorno).
proveedor_cuentas = None
bloqueados = None  # () -> set de drive_id con programacion propia pendiente
_ultimo_aseguro = 0.0


def asegurar_paginas(forzar=False):
    """Al aparecer una pagina nueva (PAGE_n_*) la registra y crea su carpeta en Drive.
    Tambien crea la carpeta de cualquier pagina registrada que no la tenga.
    Limitada a una vez por minuto salvo forzar=True. Devuelve lo que creo."""
    global _ultimo_aseguro
    res = {"paginas_nuevas": [], "carpetas_creadas": []}
    if not drive_storage.configured():
        return res
    if not forzar and time.time() - _ultimo_aseguro < 60:
        return res
    _ultimo_aseguro = time.time()
    with rv._lock:
        if proveedor_cuentas:
            for a in proveedor_cuentas():
                nombre = (a.get("name") or "").strip()
                if not nombre or not a.get("id") or rv._clave_pagina(rv.RAIZ, nombre):
                    continue
                clave = drive_storage.folder_name_for(nombre)
                rv.guardar_paginas({clave: {"nombre": nombre, "facebook": "activa",
                                            "youtube": "pendiente", "tiktok": "pendiente"}})
                res["paginas_nuevas"].append(clave)
        for clave, cp in rv.cargar_paginas().items():
            fid = _carpeta_de(clave, cp)
            if not fid:
                fid, _ = drive_storage.ensure_page_folder(clave)
                res["carpetas_creadas"].append(clave)
            _sid, creada = drive_storage.ensure_story_folder(fid)
            if creada:
                res["carpetas_creadas"].append(f"{clave}/{drive_storage.STORY_NAME}")
    if res["paginas_nuevas"] or res["carpetas_creadas"]:
        print(f"[drive] paginas nuevas: {res['paginas_nuevas']}; carpetas creadas: {res['carpetas_creadas']}")
    return res


def sincronizar():
    """Devuelve {'nuevos': n, 'actualizados': n, 'sin_carpeta': [...]}."""
    res = {"nuevos": 0, "actualizados": 0, "sin_carpeta": []}
    if not drive_storage.configured():
        return res
    asegurar_paginas(forzar=True)
    with rv._lock:
        cfg = rv.cargar_paginas()
        for clave, cp in cfg.items():
            fid = _carpeta_de(clave, cp)
            if not fid:
                res["sin_carpeta"].append(clave)
                continue
            indice = {v: (d, ref) for v, d, ref in rv._items(clave)}
            en_drive = set()
            for f in drive_storage.list_videos(fid):
                if not f.get("size") or _edad_seg(f.get("modifiedTime")) < _ESPERA_SEG:
                    continue  # todavia se esta subiendo
                vid = f["id"]
                en_drive.add(vid)
                meta = {"drive_id": vid, "drive_size": int(f["size"]), "drive_md5": f.get("md5Checksum")}
                if vid not in indice:
                    d = rv.registro_nuevo(clave, cp, f["name"], vid)
                    d.update(meta)
                    rv._poner(clave, vid, d)
                    indice[vid] = (d, None)
                    res["nuevos"] += 1
                    continue
                d, _ref = indice[vid]
                if d.get("archivo") != f["name"] or not d.get("en_disco", True):
                    d.update({"archivo": f["name"], "titulo": os.path.splitext(f["name"])[0], "en_disco": True, **meta})
                    rv._poner(clave, vid, d)
                    res["actualizados"] += 1
            for vid, (d, _ref) in indice.items():
                cambio = False
                if vid not in en_drive and d.get("en_disco", True):
                    d["en_disco"] = False
                    cambio = True
                if rv.ajustar_cuentas(d, cp):
                    cambio = True
                if cambio:
                    rv._poner(clave, vid, d)
                    res["actualizados"] += 1
        rv.asignar_codigos()  # codigo fijo (CE-014) para cada video nuevo; sirve para enlazar a Gema
    return res


def _terminado(d, cp):
    """True si todas las redes con cuenta (y no ignoradas) ya salieron."""
    pendientes = 0
    for red in rv.REDES:
        if red in _IGNORAR or cp.get(red) != "activa":
            continue
        pendientes += 1
        if (d.get(red) or {}).get("estado") not in _TERMINADO:
            return False
    return pendientes > 0


def limpiar_terminados():
    """Mueve a YA PUBLICADOS los videos terminados. Devuelve cuantos movio."""
    if not drive_storage.configured():
        return 0
    movidos = 0
    try:
        bloq = bloqueados() if bloqueados else set()
    except Exception as exc:  # noqa: BLE001
        print(f"[drive] no se pudo leer lo programado; no se mueve nada esta vuelta: {exc}")
        return 0
    with rv._lock:
        for clave, cp in rv.cargar_paginas().items():
            for vid, d, _ref in rv._items(clave):
                if not d.get("en_disco", True) or not d.get("drive_id") or not _terminado(d, cp):
                    continue
                if d.get("drive_id") in bloq:
                    continue  # programado en nuestro sistema: solo se mueve cuando de verdad se publique
                ok, error = drive_storage.move_to_published(d["drive_id"])
                if ok:
                    d["en_disco"] = False
                    d["movido_a_publicados"] = rv._ahora()
                    rv._poner(clave, vid, d)
                    movidos += 1
                else:
                    d["error_mover"] = (error or "")[:200]
                    rv._poner(clave, vid, d)
                    print(f"[drive] no se pudo mover {d.get('archivo')}: {error}")
    return movidos


def bucle(cada=300):
    while True:
        try:
            r = sincronizar()
            m = limpiar_terminados()
            if r["nuevos"] or r["actualizados"] or m:
                print(f"[drive] {r['nuevos']} nuevo(s), {r['actualizados']} actualizado(s), {m} movido(s) a YA PUBLICADOS")
        except Exception as exc:  # noqa: BLE001
            print(f"[drive] error: {exc}")
        time.sleep(cada)
