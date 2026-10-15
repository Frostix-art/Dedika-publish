"""Estadisticas GLOBALES: une Facebook, YouTube y TikTok por pagina.

Solo lee lo que ya esta guardado en eter.db (las fotos diarias que guardan cada red); no llama a ninguna API.
Las paginas son las del registro de F:\\ETER PUBLISARE (Asi Se Hace, Cine Express, La Receta del Dia); las de
biblioteca propia (Eter) quedan fuera, igual que en el Analisis y el Comparador de Facebook.

Cada red mide distinto, asi que NO se suman entre si:
  Facebook: alcance/vistas de sus videos y vistas de la pagina (Meta); YouTube: vistas; TikTok: vistas.
"""
import json
from datetime import datetime, timedelta
import reloj

from flask import Blueprint, jsonify, request

import registro_videos as reg

bp = Blueprint("global_stats", __name__)
_ctx = {}
NETS = ("facebook", "youtube", "tiktok")


def init(app, get_db, load_accounts):
    _ctx.update(get_db=get_db, load_accounts=load_accounts)
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS global_evaluation (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "created_at TEXT, data_as_of TEXT, payload TEXT)")
    conn.commit()
    conn.close()
    app.register_blueprint(bp)


def _paginas():
    return [(k, v) for k, v in reg.cargar_paginas().items() if v.get("biblioteca") != "propia"]


def _match(name, clave, cp):
    s = reg.slug(name or "")
    if not s:
        return False
    for n in (clave, cp.get("nombre", "")):
        sn = reg.slug(n)
        if sn and (sn in s or s in sn):
            return True
    return False


def _n(v):
    return v if isinstance(v, (int, float)) else 0


def _base(cp, net):
    """Estado inicial de una red para una pagina."""
    return {"status": "ok" if cp.get(net) == "activa" else "pendiente", "followers": None, "followers_gain": None,
            "views_total": None, "views_period": None, "interactions_total": None, "videos": 0,
            "last_day": None, "snapshots": 0, "series": []}


def _gain(series, key="followers"):
    vals = [p[key] for p in series if p.get(key) is not None]
    return (vals[-1] - vals[0]) if len(vals) >= 2 else None


# ---------------------------------------------------------------- facebook
def _facebook(conn, clave, cp, since, out_videos):
    r = _base(cp, "facebook")
    acc = next((a for a in _ctx["load_accounts"]() if _match(a["name"], clave, cp)), None)
    if not acc:
        r["status"] = "sin_cuenta"
        return r
    pid = acc["id"]
    rows = [dict(x) for x in conn.execute(
        "SELECT day, followers, reach, views, engagements, updated_at FROM page_stats_daily "
        "WHERE page_id=? AND day>=? ORDER BY day", (pid, since)).fetchall()]
    last = conn.execute("SELECT followers, updated_at, day FROM page_stats_daily WHERE page_id=? ORDER BY day DESC LIMIT 1",
                        (pid,)).fetchone()
    r["series"] = [{"day": x["day"], "followers": x["followers"]} for x in rows]
    r["snapshots"] = len(rows)
    r["followers_gain"] = _gain(r["series"])
    if last:
        r["followers"] = last["followers"]
        r["last_day"] = last["updated_at"] or last["day"]
    if rows:
        r["views_period"] = sum(_n(x["views"]) for x in rows)
        r["reach_period"] = sum(_n(x["reach"]) for x in rows)
        r["engagements_period"] = sum(_n(x["engagements"]) for x in rows)
    pubs = [dict(x) for x in conn.execute(
        "SELECT id, description, thumbnail_path, published_at, fb_post_id, content_type, metrics_reach, metrics_plays, "
        "metrics_reactions, metrics_comments, metrics_shares FROM publications "
        "WHERE page_id=? AND status='published' AND fb_post_id IS NOT NULL AND content_type NOT LIKE 'historia%'",
        (pid,)).fetchall()]
    r["videos"] = len(pubs)
    vt = it = 0
    for p in pubs:
        views = p["metrics_plays"] if p["metrics_plays"] is not None else p["metrics_reach"]
        inter = _n(p["metrics_reactions"]) + _n(p["metrics_comments"]) + _n(p["metrics_shares"])
        vt += _n(views)
        it += inter
        out_videos.append({"network": "facebook", "clave": clave, "page": cp.get("nombre", clave),
                           "title": (p["description"] or "(sin descripción)")[:110], "published_at": p["published_at"],
                           "views": views, "interactions": inter, "thumb": p["thumbnail_path"], "thumb_fb": True,
                           "url": "https://www.facebook.com/%s" % p["fb_post_id"]})
    r["views_total"] = vt if pubs else None
    r["interactions_total"] = it if pubs else None
    return r


# ---------------------------------------------------------------- youtube
def _youtube(conn, clave, cp, since, out_videos):
    r = _base(cp, "youtube")
    ch = next((c for c in conn.execute("SELECT channel_id, title FROM youtube_channels").fetchall()
               if _match(c["title"], clave, cp)), None)
    if not ch:
        r["status"] = "sin_cuenta"
        return r
    cid = ch["channel_id"]
    r["canal"] = ch["title"]
    rows = [dict(x) for x in conn.execute(
        "SELECT day, subscribers, views, video_count, hidden_subs FROM youtube_channel_stats "
        "WHERE channel_id=? AND day>=? ORDER BY day", (cid, since)).fetchall()]
    last = conn.execute("SELECT * FROM youtube_channel_stats WHERE channel_id=? ORDER BY day DESC LIMIT 1", (cid,)).fetchone()
    r["series"] = [{"day": x["day"], "followers": x["subscribers"]} for x in rows]
    r["snapshots"] = len(rows)
    r["followers_gain"] = _gain(r["series"])
    if last:
        r["followers"] = last["subscribers"]
        r["last_day"] = last["day"]
        r["views_total"] = last["views"]
        r["videos"] = last["video_count"] or 0
        r["hidden_subs"] = bool(last["hidden_subs"])
    views = [x["views"] for x in rows if x["views"] is not None]
    if len(views) >= 2:
        r["views_period"] = views[-1] - views[0]
    vday = conn.execute("SELECT MAX(day) d FROM youtube_video_stats WHERE channel_id=?", (cid,)).fetchone()["d"]
    if vday:
        vids = [dict(x) for x in conn.execute(
            "SELECT video_id, title, published_at, thumbnail, privacy, views, likes, comments "
            "FROM youtube_video_stats WHERE channel_id=? AND day=?", (cid, vday)).fetchall()]
        r["interactions_total"] = sum(_n(v["likes"]) + _n(v["comments"]) for v in vids)
        r["videos_listed"] = len(vids)
        for v in vids:
            out_videos.append({"network": "youtube", "clave": clave, "page": cp.get("nombre", clave),
                               "title": v["title"], "published_at": v["published_at"], "views": v["views"],
                               "interactions": _n(v["likes"]) + _n(v["comments"]), "thumb": v["thumbnail"],
                               "thumb_fb": False, "privacy": v["privacy"],
                               "url": "https://www.youtube.com/watch?v=%s" % v["video_id"]})
    return r


# ---------------------------------------------------------------- tiktok
def _tiktok(conn, clave, cp, since, out_videos):
    r = _base(cp, "tiktok")
    acc = next((a for a in conn.execute("SELECT open_id, display_name FROM tiktok_accounts").fetchall()
                if _match(a["display_name"], clave, cp)), None)
    if not acc:
        r["status"] = "sin_cuenta"
        return r
    oid = acc["open_id"]
    rows = [dict(x) for x in conn.execute(
        "SELECT day, follower_count, likes_count, video_count FROM tiktok_stats WHERE open_id=? AND day>=? ORDER BY day",
        (oid, since)).fetchall()]
    last = conn.execute("SELECT * FROM tiktok_stats WHERE open_id=? ORDER BY day DESC LIMIT 1", (oid,)).fetchone()
    r["series"] = [{"day": x["day"], "followers": x["follower_count"]} for x in rows]
    r["snapshots"] = len(rows)
    r["followers_gain"] = _gain(r["series"])
    if last:
        r["followers"] = last["follower_count"]
        r["last_day"] = last["day"]
        r["videos"] = last["video_count"] or 0
        r["likes_total"] = last["likes_count"]
    totals = conn.execute(
        "SELECT day, SUM(view_count) v FROM tiktok_video_stats WHERE open_id=? AND day>=? GROUP BY day ORDER BY day",
        (oid, since)).fetchall()
    if len(totals) >= 2:
        r["views_period"] = _n(totals[-1]["v"]) - _n(totals[0]["v"])
    vday = conn.execute("SELECT MAX(day) d FROM tiktok_video_stats WHERE open_id=?", (oid,)).fetchone()["d"]
    if vday:
        vids = [dict(x) for x in conn.execute(
            "SELECT video_id, title, create_time, cover_url, share_url, view_count, like_count, comment_count, share_count "
            "FROM tiktok_video_stats WHERE open_id=? AND day=?", (oid, vday)).fetchall()]
        r["views_total"] = sum(_n(v["view_count"]) for v in vids)
        r["interactions_total"] = sum(_n(v["like_count"]) + _n(v["comment_count"]) + _n(v["share_count"]) for v in vids)
        r["videos_listed"] = len(vids)
        for v in vids:
            pub = datetime.fromtimestamp(v["create_time"]).isoformat(timespec="minutes") if v["create_time"] else None
            out_videos.append({"network": "tiktok", "clave": clave, "page": cp.get("nombre", clave),
                               "title": v["title"] or "(sin título)", "published_at": pub, "views": v["view_count"],
                               "interactions": _n(v["like_count"]) + _n(v["comment_count"]) + _n(v["share_count"]),
                               "thumb": v["cover_url"], "thumb_fb": False, "url": v["share_url"]})
    return r


# ---------------------------------------------------------------- endpoints
@bp.get("/api/global/overview")
def global_overview():
    try:
        days = max(1, min(365, int(request.args.get("days", 30))))
    except ValueError:
        days = 30
    since = (reloj.ahora_local() - timedelta(days=days)).strftime("%Y-%m-%d")
    conn = _ctx["get_db"]()
    pages, videos = [], []
    for clave, cp in _paginas():
        nets = {"facebook": _facebook(conn, clave, cp, since, videos),
                "youtube": _youtube(conn, clave, cp, since, videos),
                "tiktok": _tiktok(conn, clave, cp, since, videos)}
        pages.append({"clave": clave, "nombre": cp.get("nombre", clave), "networks": nets})
    conn.close()

    totals = {}
    for net in NETS:
        t = {"followers": 0, "followers_gain": 0, "views_total": 0, "views_period": 0, "interactions_total": 0,
             "videos": 0, "last_day": None, "pages_with_data": 0, "pages_pending": 0}
        for p in pages:
            n = p["networks"][net]
            if n["status"] != "ok":
                t["pages_pending"] += 1
                continue
            if n["last_day"]:
                t["pages_with_data"] += 1
                t["last_day"] = max(t["last_day"] or "", str(n["last_day"]))
            for k in ("followers", "followers_gain", "views_total", "views_period", "interactions_total", "videos"):
                t[k] += _n(n[k])
        totals[net] = t
    videos.sort(key=lambda v: _n(v["views"]), reverse=True)
    return jsonify({"days": days, "since": since, "pages": pages, "totals": totals, "videos": videos[:300],
                    "videos_count": len(videos),
                    "note": "Éter K-Pop Mexicano queda fuera (se administra aparte)."})


@bp.get("/api/global/evaluation")
def global_evaluation():
    conn = _ctx["get_db"]()
    r = conn.execute("SELECT * FROM global_evaluation ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    if not r:
        return jsonify({"empty": True})
    try:
        payload = json.loads(r["payload"])
    except Exception:  # noqa: BLE001
        payload = {}
    return jsonify({"empty": False, "created_at": r["created_at"], "data_as_of": r["data_as_of"], "payload": payload})


@bp.get("/api/global/calendar")
def global_calendar():
    """Todas las publicaciones y programaciones de las tres redes, leidas del registro de F:\\ETER PUBLISARE."""
    events, pages = [], []
    for clave, cp in _paginas():
        nombre = cp.get("nombre", clave)
        pend = {n: 0 for n in NETS}
        sin_cuenta = {n: cp.get(n) != "activa" for n in NETS}
        total = 0
        for d in reg.listar(clave):
            if not d.get("en_disco", True):
                continue
            total += 1
            for net in NETS:
                b = d.get(net) or {}
                est = b.get("estado", "pendiente")
                if est in ("pendiente", "fallido"):
                    pend[net] += 1
                fecha = str(b.get("fecha") or "")
                if est in ("publicado", "programado", "manual") and len(fecha) >= 10:
                    url = None
                    if net == "youtube" and b.get("video_id"):
                        url = "https://www.youtube.com/watch?v=" + str(b["video_id"])
                    elif net == "facebook" and b.get("post_id"):
                        url = "https://www.facebook.com/" + str(b["post_id"])
                    events.append({"dia": fecha[:10], "hora": fecha[11:16] if len(fecha) >= 16 else None,
                                   "red": net, "estado": est, "clave": clave, "pagina": nombre,
                                   "archivo": d.get("archivo"), "titulo": d.get("titulo") or d.get("archivo"),
                                   "url": url})
        pages.append({"clave": clave, "nombre": nombre, "videos": total, "pendientes": pend, "sin_cuenta": sin_cuenta})
    cola = {}
    try:
        conn = _ctx["get_db"]()
        for r in conn.execute("SELECT id, due, payload FROM super_yt_queue WHERE status='programado'").fetchall():
            p = json.loads(r["payload"])
            cola[(p.get("clave"), p.get("archivo"))] = (r["id"], r["due"])
        conn.close()
    except Exception:  # noqa: BLE001
        pass
    for e in events:
        k = cola.get((e["clave"], e["archivo"]))
        if e["red"] == "youtube" and e["estado"] == "programado" and k:
            e["cola_id"], e["dia"], e["hora"] = k[0], k[1][:10], k[1][11:16]
    events.sort(key=lambda e: (e["dia"], e["hora"] or "99:99"))
    return jsonify({"events": events, "pages": pages})