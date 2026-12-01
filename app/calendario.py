"""Calendario: todo lo programado y publicado desde la app, de todos los grupos de la persona, en un solo lugar.

Solo lee (TikTok, YouTube, Reels, historias e imagenes de Facebook). La programacion en si se hace en cada red o con Gema.
Estados que se muestran: programada (programado, subiendo, publicando), publicada y con problema (fallido, vencido,
sin_confirmar). Lo cancelado no aparece. Las horas son las locales de las programaciones (APP_TZ).
"""
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request

from . import muse_publish as mp, tiktok_publicar as tp
from .auth import current_user

bp = Blueprint("calendario", __name__)

MAX_DIAS = 62      # un mes con sus dias de relleno; evita pedir rangos enormes
MAX_PROXIMAS = 8

# red -> (tabla, columna del texto), en el orden en que se mezclan
FUENTES = (
    ("tiktok", "tiktok_posts", False),
    ("youtube", "youtube_posts", False),
    ("facebook", "facebook_posts", False),
    ("facebook", "facebook_historias", "historia"),
    ("facebook", "facebook_imagenes", "imagen"),
)
PROGRAMADA = ("programado", "subiendo", "publicando")
PUBLICADA = ("publicado",)
PROBLEMA = ("fallido", "vencido", "sin_confirmar")


def _db():
    return current_app.config["DB"]


def _estado(valor):
    if valor in PROGRAMADA:
        return "programada"
    if valor in PUBLICADA:
        return "publicada"
    if valor in PROBLEMA:
        return "problema"
    return None


def _titulo(archivo):
    """Nombre del video sin extension ni guiones bajos."""
    nombre = str(archivo or "").rsplit(".", 1)[0] if "." in str(archivo or "") else str(archivo or "")
    return " ".join(nombre.replace("_", " ").split()) or "Sin t\u00edtulo"


def _fila(red, tipo, f):
    estado = _estado(f["estado"])
    if estado is None:
        return None
    return {"id": f["id"], "grupo_id": f["grupo_id"], "red": red, "historia": tipo == "historia", "imagen": tipo == "imagen", "archivo_id": f["archivo_id"],
            "titulo": _titulo(f["archivo"]), "cuando": f["programada_para"], "estado": estado}


def _hora_local(cfg, utc_txt):
    """'2026-11-30T17:04:00Z' (UTC) -> hora local ISO sin zona (APP_TZ)."""
    try:
        dt = datetime.strptime(str(utc_txt), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    tz = tp._tz(cfg)
    return tp._iso((dt.astimezone(tz) if tz else dt.astimezone()).replace(tzinfo=None))


def _filas_muse(db, cfg, uid):
    """Muse Publish: cada red de cada video (YouTube, Facebook y TikTok) como una fila del calendario, programada o ya publicada.
    La hora es la de salida programada; si salio de inmediato, la de su ultima actualizacion.
    TikTok tambien queda programado a esa hora (lo envia Muse); ya publicado o con problema, su hora es la de su ultima actualizacion."""
    filas = []
    for v in db.run("SELECT id, grupo_id, archivo_id, archivo, titulo_yt, sale_para, actualizado, yt_estado, fb_estado, tt_estado FROM muse_videos WHERE usuario_id = %s", (uid,)):
        cuando = v["sale_para"] or _hora_local(cfg, v["actualizado"])
        if not cuando:
            continue
        for red, col in (("youtube", "yt_estado"), ("facebook", "fb_estado"), ("tiktok", "tt_estado")):
            estado = _estado(v[col])
            if estado is None:
                continue
            filas.append({"id": "%s-%s" % (v["id"], red[:2]), "grupo_id": v["grupo_id"], "red": red, "historia": False, "imagen": False, "archivo_id": v["archivo_id"],
                          "titulo": v["titulo_yt"] or _titulo(v["archivo"]),
                          "cuando": (_hora_local(cfg, v["actualizado"]) or cuando) if (red == "tiktok" and v[col] != "programado") else cuando, "estado": estado})
    return filas


def _fecha(valor):
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        return None


@bp.get("/api/calendario")
def leer():
    uid = current_user()["id"]
    desde, hasta = _fecha(request.args.get("desde")), _fecha(request.args.get("hasta"))
    if not desde or not hasta or hasta < desde or (hasta - desde).days > MAX_DIAS:
        return jsonify({"error": "Pide un rango de fechas v\u00e1lido (desde y hasta, AAAA-MM-DD)."}), 400
    ini = desde.isoformat() + "T00:00:00"
    fin = (hasta + timedelta(days=1)).isoformat() + "T00:00:00"
    db = _db()
    cfg = current_app.config["DK"]
    mp.promover_vencidos(db, cfg, uid)       # lo programado cuya hora ya paso cuenta como publicado
    propios = "grupo_id IN (SELECT id FROM grupos WHERE usuario_id = %s)"
    cols = "id, grupo_id, archivo_id, archivo, programada_para, estado"

    publicaciones, resumen, futuras = [], {"programadas": 0, "publicadas": 0, "problemas": 0}, []
    ahora = tp._iso(tp._now(current_app.config["DK"]))
    for red, tabla, tipo in FUENTES:
        for f in db.run("SELECT %s FROM %s WHERE %s AND programada_para >= %%s AND programada_para < %%s ORDER BY programada_para" % (cols, tabla, propios),
                        (uid, ini, fin)):
            fila = _fila(red, tipo, f)
            if fila:
                publicaciones.append(fila)
        for f in db.run("SELECT estado, COUNT(*) AS n FROM %s WHERE %s GROUP BY estado" % (tabla, propios), (uid,)):
            e = _estado(f["estado"])
            if e:
                resumen[{"programada": "programadas", "publicada": "publicadas", "problema": "problemas"}[e]] += f["n"]
        for f in db.run("SELECT %s FROM %s WHERE %s AND estado IN ('programado', 'subiendo', 'publicando') AND programada_para >= %%s "
                        "ORDER BY programada_para LIMIT %d" % (cols, tabla, propios, MAX_PROXIMAS), (uid, ahora)):
            futuras.append(_fila(red, tipo, f))
    for fila in _filas_muse(db, cfg, uid):
        resumen[{"programada": "programadas", "publicada": "publicadas", "problema": "problemas"}[fila["estado"]]] += 1
        if ini <= fila["cuando"] < fin:
            publicaciones.append(fila)
        if fila["estado"] == "programada" and fila["cuando"] >= ahora:
            futuras.append(fila)
    muse = db.uno("SELECT grupo_id FROM muse_config WHERE usuario_id = %s", (uid,))
    grupos_extra = [{"id": muse["grupo_id"], "nombre": "Muse Publish"}] if muse else []     # su grupo es interno (no sale en Mis grupos)
    publicaciones.sort(key=lambda p: (p["cuando"], p["grupo_id"], p["red"]))
    futuras.sort(key=lambda p: (p["cuando"], p["grupo_id"], p["red"]))
    return jsonify({"publicaciones": publicaciones, "resumen": resumen, "proximas": futuras[:MAX_PROXIMAS], "grupos_extra": grupos_extra})
