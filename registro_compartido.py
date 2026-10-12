"""Registro compartido entre PCs (Eter Music Publisher).

Cada PC conserva su PROPIA base eter.db (nunca se sincroniza el .db vivo, para no
corromperlo). Lo que viaja por Syncthing son archivos JSON en la carpeta
`registro_compartido/`: cada PC escribe SOLO el suyo (<pc>.json) y lee los de las
demas, asi que nunca hay conflictos de escritura.

El registro comparte DATOS (que se publico, metricas, comentarios, estadisticas de
paginas, planes de seguimiento, historial, evaluaciones), no los videos. Cada fila
de la biblioteca recuerda en que PC esta su archivo (`owner_pc`); si el archivo no
esta en esta PC, la app lo muestra como "en la PC de X" y NO como faltante.
"""
import getpass
import hashlib
import json
import os
import re
import socket
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

INTERVALO_SEGUNDOS = 45
_RANGO_ESTADO = {"pendiente": 0, "fallido": 1, "programado": 2, "publicado": 3}
_lock = threading.Lock()


def pc_id():
    """Identidad de esta PC/usuario de Windows. Se puede forzar con ETER_PC_ID."""
    crudo = os.environ.get("ETER_PC_ID") or f"{getpass.getuser()}@{socket.gethostname()}"
    return re.sub(r"[^A-Za-z0-9_.@-]", "_", crudo).lower()


def _conectar(db_path):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _columnas(conn, tabla):
    return [r["name"] for r in conn.execute(f'PRAGMA table_info("{tabla}")')]


def _existe(conn, tabla):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone())


def migrar(db_path, owner=None):
    """Agrega las columnas/tablas que necesita el registro. Las filas que ya
    existian antes de la migracion se marcan como de ESTA PC (solo la primera vez)."""
    owner = owner or pc_id()
    conn = _conectar(db_path)
    try:
        for tabla in ("media_library", "publications"):
            if not _existe(conn, tabla):
                continue
            if "owner_pc" not in _columnas(conn, tabla):
                conn.execute(f'ALTER TABLE "{tabla}" ADD COLUMN owner_pc TEXT')
                conn.execute(f'UPDATE "{tabla}" SET owner_pc = ? WHERE owner_pc IS NULL', (owner,))
        conn.execute("""CREATE TABLE IF NOT EXISTS registro_borrados (
            sync_key TEXT PRIMARY KEY, deleted_at TEXT, pc TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS registro_importado (
            pc TEXT PRIMARY KEY, huella TEXT, importado_at TEXT)""")
        conn.commit()
    finally:
        conn.close()


def owner_por_defecto():
    return pc_id()


def clave_media(fila):
    return f"media:{fila['file_hash']}|{fila['page_id']}"


def clave_pub(fila):
    if fila["fb_post_id"]:
        return f"pub:{fila['fb_post_id']}"
    return f"pub:{fila['page_id']}|{fila['created_at']}"


def registrar_borrado_media(conn, entry):
    """Llamar ANTES de borrar una fila de media_library para que el borrado viaje."""
    conn.execute(
        "INSERT OR REPLACE INTO registro_borrados (sync_key, deleted_at, pc) VALUES (?, ?, ?)",
        (clave_media(entry), datetime.now(timezone.utc).isoformat(), pc_id()),
    )


# ----------------------------------------------------------------- exportar
def _filas(conn, tabla, excluir=("id",)):
    if not _existe(conn, tabla):
        return []
    cols = [c for c in _columnas(conn, tabla) if c not in excluir]
    return [dict(zip(cols, [r[c] for c in cols])) for r in conn.execute(f'SELECT {",".join(chr(34)+c+chr(34) for c in cols)} FROM "{tabla}"')]


def exportar(db_path, carpeta, owner=None):
    owner = owner or pc_id()
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    conn = _conectar(db_path)
    try:
        pubs_por_id = {}
        publications = []
        for r in conn.execute("SELECT * FROM publications"):
            d = dict(r)
            pubs_por_id[d["id"]] = clave_pub(d)
            d.pop("id")
            d["pub_key"] = clave_pub(r)
            publications.append(d)

        media = []
        for r in conn.execute("SELECT * FROM media_library"):
            d = dict(r)
            d.pop("id")
            d["pub_key"] = pubs_por_id.get(d.pop("publication_id", None))
            media.append(d)

        historial = []
        if _existe(conn, "post_metrics_history"):
            for r in conn.execute("SELECT * FROM post_metrics_history"):
                d = dict(r)
                d.pop("id")
                k = pubs_por_id.get(d.pop("publication_id", None))
                if k:
                    d["pub_key"] = k
                    historial.append(d)

        comentarios = []
        if _existe(conn, "post_comments"):
            for r in conn.execute("SELECT * FROM post_comments"):
                d = dict(r)
                k = pubs_por_id.get(d.pop("publication_id", None))
                if k:
                    d["pub_key"] = k
                    comentarios.append(d)

        evaluacion = []
        if _existe(conn, "claude_evaluation"):
            evaluacion = [dict(r) for r in conn.execute(
                "SELECT created_at, data_as_of, payload FROM claude_evaluation ORDER BY id DESC LIMIT 1")]

        datos = {
            "pc": owner,
            "version": 1,
            "media_library": media,
            "publications": publications,
            "post_metrics_history": historial,
            "post_comments": comentarios,
            "page_stats_daily": _filas(conn, "page_stats_daily"),
            "page_compare_meta": _filas(conn, "page_compare_meta"),
            "pages_seen": _filas(conn, "pages_seen"),
            "tracking_plans": _filas(conn, "tracking_plans"),
            "claude_evaluation": evaluacion,
            "borrados": [dict(r) for r in conn.execute("SELECT * FROM registro_borrados")],
        }
    finally:
        conn.close()

    texto = json.dumps(datos, ensure_ascii=False, sort_keys=True)
    destino = carpeta / f"{owner}.json"
    huella = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    try:
        if destino.exists() and hashlib.sha256(destino.read_bytes()).hexdigest() == huella:
            return False  # sin cambios: no tocamos el archivo (evita trafico en Syncthing)
    except OSError:
        pass
    tmp = carpeta / f".{owner}.json.tmp"
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, destino)
    return True


# ----------------------------------------------------------------- importar
def _insertar(conn, tabla, fila, ignorar=False):
    cols = [c for c in fila.keys() if c in _columnas(conn, tabla)]
    sql = f'INSERT {"OR IGNORE " if ignorar else ""}INTO "{tabla}" ({",".join(chr(34)+c+chr(34) for c in cols)}) VALUES ({",".join("?" for _ in cols)})'
    return conn.execute(sql, [fila[c] for c in cols])


def _actualizar(conn, tabla, campos, donde_col, donde_val):
    cols = [c for c in campos if c in _columnas(conn, tabla)]
    if not cols:
        return
    conn.execute(
        f'UPDATE "{tabla}" SET {",".join(chr(34)+c+chr(34)+"=?" for c in cols)} WHERE "{donde_col}"=?',
        [campos[c] for c in cols] + [donde_val],
    )


def _mapa_pub(conn):
    return {clave_pub(r): r["id"] for r in conn.execute("SELECT id, fb_post_id, page_id, created_at FROM publications")}


def _importar_uno(conn, datos, yo):
    remoto = datos.get("pc")
    cambios = 0

    # --- publicaciones (clave: fb_post_id)
    locales = {clave_pub(r): dict(r) for r in conn.execute("SELECT * FROM publications")}
    for p in datos.get("publications", []):
        k = p.pop("pub_key", None) or clave_pub(p)
        if k not in locales:
            p.pop("id", None)
            p.setdefault("owner_pc", remoto)
            _insertar(conn, "publications", p)
            cambios += 1
            continue
        loc = locales[k]
        nuevos = {}
        if (p.get("metrics_updated_at") or "") > (loc.get("metrics_updated_at") or ""):
            for c in p:
                if c.startswith("metrics_") or c in ("thumbnail_path",):
                    nuevos[c] = p[c]
        if p.get("status") == "eliminada" and loc.get("status") != "eliminada":
            nuevos["status"] = "eliminada"
        if loc.get("status") == "scheduled" and p.get("status") == "published":
            nuevos["status"] = "published"
            nuevos["published_at"] = p.get("published_at")
        if not loc.get("collab_status") and p.get("collab_status"):
            for c in ("collab_page_id", "collab_page_name", "collab_status", "collab_link",
                      "collab_error", "collab_accepted_at"):
                if c in p:
                    nuevos[c] = p[c]
        if nuevos:
            _actualizar(conn, "publications", nuevos, "id", loc["id"])
            cambios += 1
    mapa = _mapa_pub(conn)

    # --- borrados de la biblioteca
    for b in datos.get("borrados", []):
        k = b["sync_key"]
        conn.execute("INSERT OR IGNORE INTO registro_borrados (sync_key, deleted_at, pc) VALUES (?,?,?)",
                     (k, b.get("deleted_at"), b.get("pc")))
    borrados = {r["sync_key"]: r["deleted_at"] for r in conn.execute("SELECT * FROM registro_borrados")}

    # --- biblioteca (clave: huella + pagina)
    locales_m = {clave_media(r): dict(r) for r in conn.execute("SELECT * FROM media_library")}
    for m in datos.get("media_library", []):
        k = clave_media(m)
        pub_key = m.pop("pub_key", None)
        pub_id = mapa.get(pub_key) if pub_key else None
        if k in borrados and (borrados[k] or "") > (m.get("added_at") or ""):
            continue
        if k not in locales_m:
            m["publication_id"] = pub_id
            m.setdefault("owner_pc", remoto)
            if not m.get("owner_pc"):
                m["owner_pc"] = remoto
            _insertar(conn, "media_library", m, ignorar=True)
            cambios += 1
            continue
        loc = locales_m[k]
        rr = _RANGO_ESTADO.get(m.get("status"), 0)
        rl = _RANGO_ESTADO.get(loc.get("status"), 0)
        campos = {}
        if rr > rl:
            for c in ("status", "content_type", "story_media_type", "description", "scheduled_at",
                      "schedule_kind", "published_at", "fb_post_id", "error_message",
                      "collab_page_id", "collab_page_name"):
                if c in m:
                    campos[c] = m[c]
        elif rr == rl and (m.get("owner_pc") == remoto) and remoto != yo and loc.get("owner_pc") == remoto:
            for c in ("description", "scheduled_at", "content_type", "story_media_type",
                      "collab_page_id", "collab_page_name", "error_message"):
                if c in m and m[c] != loc.get(c):
                    campos[c] = m[c]
        if pub_id and not loc.get("publication_id"):
            campos["publication_id"] = pub_id
        if campos:
            _actualizar(conn, "media_library", campos, "id", loc["id"])
            cambios += 1

    # aplicar borrados a lo local
    for r in conn.execute("SELECT id, file_hash, page_id, added_at FROM media_library").fetchall():
        k = f"media:{r['file_hash']}|{r['page_id']}"
        if k in borrados and (borrados[k] or "") > (r["added_at"] or ""):
            conn.execute("DELETE FROM media_library WHERE id=?", (r["id"],))
            cambios += 1

    # --- historial de metricas
    if _existe(conn, "post_metrics_history"):
        for h in datos.get("post_metrics_history", []):
            pid = mapa.get(h.pop("pub_key", None))
            if not pid:
                continue
            ya = conn.execute("SELECT 1 FROM post_metrics_history WHERE publication_id=? AND taken_at=?",
                              (pid, h.get("taken_at"))).fetchone()
            if not ya:
                h["publication_id"] = pid
                _insertar(conn, "post_metrics_history", h)
                cambios += 1

    # --- comentarios
    if _existe(conn, "post_comments"):
        for c in datos.get("post_comments", []):
            pid = mapa.get(c.pop("pub_key", None))
            if not pid:
                continue
            c["publication_id"] = pid
            if _insertar(conn, "post_comments", c, ignorar=True).rowcount:
                cambios += 1

    # --- estadisticas diarias por pagina
    if _existe(conn, "page_stats_daily"):
        for s in datos.get("page_stats_daily", []):
            loc = conn.execute("SELECT updated_at FROM page_stats_daily WHERE page_id=? AND day=?",
                               (s["page_id"], s["day"])).fetchone()
            if loc is None:
                _insertar(conn, "page_stats_daily", s)
                cambios += 1
            elif (s.get("updated_at") or "") > (loc["updated_at"] or ""):
                conn.execute("DELETE FROM page_stats_daily WHERE page_id=? AND day=?", (s["page_id"], s["day"]))
                _insertar(conn, "page_stats_daily", s)
                cambios += 1

    # --- datos de comparador
    if _existe(conn, "page_compare_meta"):
        for s in datos.get("page_compare_meta", []):
            loc = conn.execute("SELECT refreshed_at FROM page_compare_meta WHERE page_id=?", (s["page_id"],)).fetchone()
            if loc is None:
                _insertar(conn, "page_compare_meta", s)
                cambios += 1
            elif (s.get("refreshed_at") or "") > (loc["refreshed_at"] or ""):
                conn.execute("DELETE FROM page_compare_meta WHERE page_id=?", (s["page_id"],))
                _insertar(conn, "page_compare_meta", s)
                cambios += 1

    # --- paginas vistas (gana la fecha mas antigua)
    if _existe(conn, "pages_seen"):
        for s in datos.get("pages_seen", []):
            loc = conn.execute("SELECT first_seen FROM pages_seen WHERE page_id=?", (s["page_id"],)).fetchone()
            if loc is None:
                _insertar(conn, "pages_seen", s)
                cambios += 1
            elif s.get("first_seen") and s["first_seen"] < (loc["first_seen"] or "9999"):
                conn.execute("UPDATE pages_seen SET first_seen=? WHERE page_id=?", (s["first_seen"], s["page_id"]))
                cambios += 1

    # --- planes de seguimiento
    if _existe(conn, "tracking_plans"):
        for t in datos.get("tracking_plans", []):
            ya = conn.execute("SELECT 1 FROM tracking_plans WHERE page_id=? AND start_date=?",
                              (t["page_id"], t["start_date"])).fetchone()
            if not ya:
                _insertar(conn, "tracking_plans", t)
                cambios += 1

    # --- ultima evaluacion de Claude
    if _existe(conn, "claude_evaluation"):
        for e in datos.get("claude_evaluation", []):
            ult = conn.execute("SELECT MAX(created_at) AS m FROM claude_evaluation").fetchone()["m"]
            if (e.get("created_at") or "") > (ult or ""):
                _insertar(conn, "claude_evaluation", e)
                cambios += 1
    return cambios


def importar(db_path, carpeta, yo=None):
    """Mezcla los registros de las OTRAS PCs en esta base. Devuelve filas cambiadas."""
    yo = yo or pc_id()
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return 0
    total = 0
    conn = _conectar(db_path)
    try:
        for archivo in sorted(carpeta.glob("*.json")):
            if archivo.stem == yo:
                continue
            try:
                crudo = archivo.read_bytes()
                huella = hashlib.sha256(crudo).hexdigest()
                datos = json.loads(crudo.decode("utf-8"))
            except (OSError, ValueError):
                continue  # archivo a medio copiar: se reintenta en la siguiente vuelta
            ya = conn.execute("SELECT huella FROM registro_importado WHERE pc=?", (archivo.stem,)).fetchone()
            if ya and ya["huella"] == huella:
                continue
            try:
                total += _importar_uno(conn, datos, yo)
                conn.execute("INSERT OR REPLACE INTO registro_importado (pc, huella, importado_at) VALUES (?,?,?)",
                             (archivo.stem, huella, datetime.now(timezone.utc).isoformat()))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()
    return total


def sincronizar(db_path, carpeta, yo=None):
    with _lock:
        yo = yo or pc_id()
        migrar(db_path, yo)
        n = importar(db_path, carpeta, yo)
        exportar(db_path, carpeta, yo)
        return n


def bucle(db_path, carpeta):
    """Hilo de fondo: importa lo de las otras PCs y publica lo de esta, cada 45 s."""
    while True:
        try:
            n = sincronizar(db_path, carpeta)
            if n:
                print(f"[registro compartido] {n} cambio(s) traido(s) de la otra PC")
        except Exception as exc:
            print(f"[registro compartido] error: {exc}")
        time.sleep(INTERVALO_SEGUNDOS)
