"""Pestaña "Páginas": cada página de Facebook (la que tiene token) es la principal y lleva enlazadas
su cuenta de YouTube y su cuenta de TikTok. El enlace se guarda en reg_paginas
(youtube_channel_id / tiktok_open_id) y se hace solo al conectar desde la tarjeta de la página."""
import time

from flask import Blueprint, jsonify, request

import registro_videos as reg
import youtube_publisher as yt

bp = Blueprint("paginas", __name__)
_ctx = {}


def init(app, get_db, load_accounts):
    _ctx.update(get_db=get_db, load_accounts=load_accounts)
    app.register_blueprint(bp)


def _tiktok_accounts():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT open_id, display_name, avatar_url, refresh_expires_at FROM tiktok_accounts ORDER BY added_at").fetchall()
    conn.close()
    now = time.time()
    return [{"open_id": r["open_id"], "nombre": r["display_name"], "avatar": r["avatar_url"],
             "necesita_reconectar": (r["refresh_expires_at"] or 0) < now} for r in rows]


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
        if not tt and clave:
            tt = next((c for c in cuentas_tt.values() if c["open_id"] not in usados_tt and _coincide(c["nombre"], clave, cp)), None)
            sug_tt = bool(tt)
        if ch:
            usados_yt.add(ch["channel_id"])
        if tt:
            usados_tt.add(tt["open_id"])
        paginas.append({
            "clave": clave, "nombre": a["name"], "page_id": a["id"],
            "facebook": {"conectado": True},
            "youtube": {"canal": _canal_json(ch) if ch else None, "sugerido": sug_yt},
            "tiktok": {"cuenta": tt, "sugerido": sug_tt}})
    libres = {"youtube": [_canal_json(c) for k, c in canales.items() if k not in usados_yt],
              "tiktok": [c for k, c in cuentas_tt.items() if k not in usados_tt]}
    return jsonify({"pages": paginas, "libres": libres})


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
