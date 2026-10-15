"""TikTok manual: lista, por pagina, los videos que faltan por subir a TikTok y permite marcarlos.

TikTok aun no permite publicar por API, asi que los videos se suben a mano. Esta pantalla:
- lee los videos de la carpeta de cada pagina (los que ya registro drive_sync / el escaneo),
- muestra los que TikTok aun no tiene (pendiente o fallido),
- al pulsar "Marcar publicado" anota tiktok=publicado en el registro (igual que el "Ya lo subi" de Super Gema).
Cuando Facebook, YouTube y TikTok quedan publicados, drive_sync mueve el video a YA PUBLICADOS.
No descarga ni toca archivos.
"""
from flask import Blueprint, jsonify, request

import registro_videos as rv

bp = Blueprint("tiktok_manual", __name__)

TERMINADO = {"publicado", "manual"}


def _estado(d, red):
    return (d.get(red) or {}).get("estado", "pendiente")


def _video(clave, nombre, d):
    item = {"id": d.get("id"), "clave": clave, "pagina": nombre,
            "titulo": d.get("titulo") or d.get("archivo"), "archivo": d.get("archivo"),
            "agregado": d.get("agregado"), "size": d.get("drive_size")}
    for red in rv.REDES:
        b = d.get(red) or {}
        item[red] = {"estado": b.get("estado", "pendiente"), "fecha": b.get("fecha")}
    return item


@bp.get("/api/tiktok/manual")
def tiktok_manual_lista():
    paginas = []
    total_pendientes = 0
    for clave, cp in rv.cargar_paginas().items():
        nombre = cp.get("nombre", clave)
        activa = cp.get("tiktok") == "activa"
        pendientes, subidos = [], []
        if activa:
            for d in rv.listar(clave):
                if not d.get("en_disco", True):
                    continue
                v = _video(clave, nombre, d)
                (subidos if _estado(d, "tiktok") in TERMINADO else pendientes).append(v)
        pendientes.sort(key=lambda v: str(v.get("agregado") or ""))
        subidos.sort(key=lambda v: str(v["tiktok"].get("fecha") or ""), reverse=True)
        total_pendientes += len(pendientes)
        paginas.append({"clave": clave, "nombre": nombre, "tiktok_activa": activa,
                        "pendientes": pendientes, "subidos": subidos})
    return jsonify({"paginas": paginas, "total_pendientes": total_pendientes})


@bp.post("/api/tiktok/manual/marcar")
def tiktok_manual_marcar():
    b = request.get_json(force=True, silent=True) or {}
    clave, vid, estado = b.get("clave"), b.get("vid"), b.get("estado")
    if not clave or not vid or estado not in ("publicado", "pendiente"):
        return jsonify({"error": "Falta el video o el estado."}), 400
    ruta = rv.marcar(clave, "tiktok", estado, vid=vid, via="manual (pantalla TikTok)")
    if not ruta:
        return jsonify({"error": "No encontré ese video en el registro."}), 404
    movido = 0
    if estado == "publicado" and rv.modo_db():
        try:  # si ya salio en las 3 redes, pasa a YA PUBLICADOS de inmediato
            import drive_sync
            movido = drive_sync.limpiar_terminados()
        except Exception as exc:  # noqa: BLE001
            print(f"[tiktok manual] no se pudo limpiar: {exc}")
    return jsonify({"ok": True, "movido_a_publicados": movido})


@bp.post("/api/tiktok/manual/sync")
def tiktok_manual_sync():
    """Vuelve a leer las carpetas (Drive en la nube, carpetas locales en la PC)."""
    if rv.modo_db():
        import drive_sync
        return jsonify({"ok": True, **drive_sync.sincronizar()})
    return jsonify({"ok": True, **rv.escanear()})


def init(app):
    app.register_blueprint(bp)
