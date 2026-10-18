"""Pestaña "Páginas": cada página de Facebook (la que tiene token) es la principal y lleva enlazadas
su cuenta de YouTube y su cuenta de TikTok. El enlace se guarda en reg_paginas
(youtube_channel_id / tiktok_open_id) y se hace solo al conectar desde la tarjeta de la página."""
import time

from flask import Blueprint, jsonify, request

import drive_paginas
import registro_videos as reg
import youtube_publisher as yt

bp = Blueprint("paginas", __name__)
_ctx = {}


def init(app, get_db, load_accounts):
    _ctx.update(get_db=get_db, load_accounts=load_accounts)
    app.register_blueprint(bp)
    app.register_blueprint(drive_paginas.bp)  # /api/drive/*: Drive propio por pagina (OAuth)


def _tiktok_accounts():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT open_id, display_name, avatar_url, refresh_expires_at FROM tiktok_accounts ORDER BY added_at").fetchall()
    conn.close()
    now = time.time()
    return [{"open_id": r["open_id"], "nombre": r["display_name"], "avatar": r["avatar_url"],
             "necesita_reconectar": (r["refresh_expires_at"] or 0) < now} for r in rows]


def _bp_cuentas():
    """Cuentas de TikTok conectadas por API key (BulkPublish). Vacio si el modulo aun no existe."""
    try:
        import tiktok_bulkpublish as tb
        conn = _ctx["get_db"]()
        try:
            rows = conn.execute("SELECT id, clave, nombre, usuario FROM tiktok_bp_cuentas WHERE activa=1 ORDER BY id").fetchall()
        finally:
            conn.close()
        return [{"id": r["id"], "clave": r["clave"] or "", "nombre": r["nombre"] or r["usuario"] or "TikTok",
                 "libre_hoy": tb.estado_dia(r["id"])["libre"]} for r in rows]
    except Exception:  # noqa: BLE001
        return []


def _canal_json(ch):
    return {"id": ch["channel_id"], "nombre": ch["title"], "avatar": ch.get("thumbnail"),
            "seguidores": ch.get("subscribers"), "necesita_reconectar": not ch.get("refresh_token")}


def _coincide(nombre_cuenta, clave, cp):
    s = reg.slug(nombre_cuenta or "")
    for n in (clave, cp.get("nombre", "")):
        sn = reg.slug(n)
        if sn and s and (sn in s or s in sn):
            return True
    return False


@bp.get("/api/paginas")
def paginas_listar():
    accounts = [a for a in _ctx["load_accounts"]() if a.get("token")]
    cfg = reg.cargar_paginas()
    canales = {c["channel_id"]: c for c in yt._channels()}
    cuentas_tt = {c["open_id"]: c for c in _tiktok_accounts()}
    usados_yt, usados_tt = set(), set()
    bps = _bp_cuentas()
    paginas = []
    for a in accounts:
        clave = reg._clave_pagina(reg.RAIZ, a["name"])
        cp = cfg.get(clave, {}) if clave else {}
        # YouTube: primero el enlace guardado; si no hay, un canal con el mismo nombre (sugerido)
        ch, sug_yt = canales.get(cp.get("youtube_channel_id")), False
        if not ch and clave:
            ch = next((c for c in canales.values() if c["channel_id"] not in usados_yt and _coincide(c["title"], clave, cp)), None)
            sug_yt = bool(ch)
        tt, sug_tt = cuentas_tt.get(cp.get("tiktok_open_id")), False
        bp_cta = next((b for b in bps if clave and b["clave"] == clave), None)
        if bp_cta:
            # TikTok por API key: manda sobre la cuenta del sistema anterior (token)
            tt = {"open_id": "bp:%d" % bp_cta["id"], "nombre": bp_cta["nombre"], "avatar": None,
                  "necesita_reconectar": False, "bp": True, "libre_hoy": bp_cta["libre_hoy"]}
        else:
            if not tt and clave:
                tt = next((c for c in cuentas_tt.values() if c["open_id"] not in usados_tt and _coincide(c["nombre"], clave, cp)), None)
                sug_tt = bool(tt)
            if tt:
                tt = dict(tt, legacy=True)
        if ch:
            usados_yt.add(ch["channel_id"])
        if tt and not tt.get("bp"):
            usados_tt.add(tt["open_id"])
        paginas.append({
            "clave": clave, "nombre": a["name"], "page_id": a["id"],
            "facebook": {"conectado": True},
            "drive": drive_paginas.estado_pagina(clave),
            "youtube": {"canal": _canal_json(ch) if ch else None, "sugerido": sug_yt},
            "tiktok": {"cuenta": tt, "sugerido": sug_tt}})
    libres = {"youtube": [_canal_json(c) for k, c in canales.items() if k not in usados_yt],
              "tiktok": [{"open_id": "bp:%d" % b["id"], "nombre": b["nombre"]} for b in bps if not b["clave"]]}
    return jsonify({"pages": paginas, "libres": libres})


@bp.post("/api/paginas/tiktok/borrar-credenciales")
def paginas_tiktok_borrar():
    """Borra las credenciales de TikTok de una pagina: la cuenta del sistema anterior (tokens) o la de API key."""
    d = request.get_json(force=True, silent=True) or {}
    clave, ident = str(d.get("clave") or ""), str(d.get("id") or "")
    if not ident:
        return jsonify({"ok": False, "message": "Falta la cuenta."}), 400
    conn = _ctx["get_db"]()
    try:
        if ident.startswith("bp:"):
            cid = int(ident[3:])
            conn.execute("UPDATE tiktok_bp_posts SET estado='cancelado', mensaje='Se borraron las credenciales.' "
                         "WHERE cuenta_id=? AND estado IN ('programado','vencido')", (cid,))
            conn.execute("UPDATE tiktok_bp_cuentas SET activa=0, api_key=NULL, clave=NULL WHERE id=?", (cid,))
        else:
            conn.execute("DELETE FROM tiktok_accounts WHERE open_id=?", (ident,))
        conn.commit()
    finally:
        conn.close()
    if not ident.startswith("bp:"):  # ninguna pagina debe seguir apuntando a los tokens borrados
        for k, v in reg.cargar_paginas().items():
            if v.get("tiktok_open_id") == ident:
                reg.enlazar_pagina(k, "tiktok_open_id", None)
    return jsonify({"ok": True})


@bp.post("/api/paginas/enlace")
def paginas_enlazar():
    """Enlaza (o desenlaza con id vacio) una cuenta ya conectada a una pagina."""
    d = request.get_json(force=True, silent=True) or {}
    clave, red, ident = d.get("clave"), d.get("red"), (d.get("id") or None)
    campo = {"youtube": "youtube_channel_id", "tiktok": "tiktok_open_id"}.get(red)
    if not clave or not campo:
        return jsonify({"ok": False, "message": "Faltan datos."}), 400
    if not reg.enlazar_pagina(clave, campo, ident):
        return jsonify({"ok": False, "message": "Esa pagina no existe en el registro."}), 404
    return jsonify({"ok": True})
