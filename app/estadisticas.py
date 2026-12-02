"""Estadisticas: seguidores, alcance, crecimiento, mejor video y lanzamientos de cada grupo de la persona. Solo lee.

De donde sale cada dato. Lo que una red no responde queda en None y la pantalla lo muestra como "—" (nunca como un 0 inventado):
- Facebook: seguidores (followers_count) y alcance del dia (page_total_media_view_unique, "espectadores unicos"; Meta retiro las
  metricas de alcance anteriores en 2025-2026). El alcance necesita el permiso read_insights en el token de la pagina.
- YouTube: suscriptores y el video con mas vistas de los ultimos 50, con el permiso youtube.readonly que ya se pide al conectar.
  Con ese permiso YouTube no entrega el alcance diario: queda en "—".
- TikTok: BulkPublish (/api/analytics/account y /api/analytics/engagement) con la key de la cuenta. BulkPublish guarda 0 cuando
  la red no reporta una metrica, asi que un 0 de TikTok se trata como "sin dato".
- Crecimiento: una foto por dia y red (tabla estadisticas_dias) que se guarda al leer. BulkPublish rellena hasta 30 dias atras.
- Mejor video a la fecha: se guarda el mejor que se haya visto (estadisticas_mejor) y solo lo reemplaza uno con mas vistas.
- Proximo programado y ultimo programado (el mas lejano del calendario: hasta que dia tiene programada la pagina), de lo
  programado desde la app (las mismas tablas que usa el calendario).
Cada persona solo ve sus propios grupos.
LAS REDES SE LEEN UNA SOLA VEZ AL DIA por cuenta: un hilo en segundo plano (iniciar) lo hace despues de las 3 a.m. hora local, y al
abrir la pantalla solo se lee una cuenta que nunca se habia leido (recien conectada). Abrir la pantalla, recargarla o abrirla
muchas veces NO llama a las redes: solo muestra lo guardado. Si una lectura falla, no se reintenta hasta el dia siguiente.
"""
import threading
import time
from datetime import timedelta

import requests
from flask import Blueprint, current_app, jsonify

from . import calendario, cifrado, facebook, tiktok, youtube
from . import tiktok_publicar as tp
from .auth import current_user

bp = Blueprint("estadisticas", __name__)

DIAS = 90
HORA_LECTURA = 3   # a partir de esta hora local el hilo hace la lectura del dia

TABLAS = (
    """CREATE TABLE IF NOT EXISTS estadisticas_dias (
        grupo_id TEXT NOT NULL, red TEXT NOT NULL, dia TEXT NOT NULL, seguidores INTEGER, alcance INTEGER,
        PRIMARY KEY (grupo_id, red, dia))""",
    """CREATE TABLE IF NOT EXISTS estadisticas_lecturas (
        grupo_id TEXT NOT NULL, red TEXT NOT NULL, hecha TEXT NOT NULL, aviso TEXT, PRIMARY KEY (grupo_id, red))""",
    """CREATE TABLE IF NOT EXISTS estadisticas_mejor (
        grupo_id TEXT PRIMARY KEY, red TEXT NOT NULL, titulo TEXT NOT NULL, vistas INTEGER NOT NULL,
        me_gusta INTEGER, compartidos INTEGER, cuando TEXT)""",
)
SUFIJO = {"historia": " (historia)", "imagen": " (imagen)"}


def _db():
    return current_app.config["DB"]


def _cfg():
    return current_app.config["DK"]


def _entero(v):
    """Un numero entero no negativo, o None si no es un numero."""
    try:
        if v is None or isinstance(v, bool):
            return None
        n = int(float(v))
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


def _lectura(aviso=None):
    return {"seguidores": None, "alcance": None, "mejor": None, "historial": [], "aviso": aviso}


# --------------------------------------------------------------------------- lectores (se sustituyen en las pruebas)
def _leer_facebook(token, pagina_id):
    out = _lectura()
    ok, j, _ = facebook._leer(token, "/" + pagina_id, fields="followers_count,fan_count")
    if ok:
        out["seguidores"] = _entero(j.get("followers_count") if j.get("followers_count") is not None else j.get("fan_count"))
    ok, j, permiso = facebook._leer(token, "/%s/insights" % pagina_id, metric="page_total_media_view_unique", period="day")
    if ok:
        datos = j.get("data")
        fila = datos[0] if isinstance(datos, list) and datos and isinstance(datos[0], dict) else {}
        for v in reversed(fila.get("values") or []):
            n = _entero(v.get("value")) if isinstance(v, dict) else None
            if n is not None:
                out["alcance"] = n
                break
    elif permiso:
        out["aviso"] = "Al token de la página de Facebook le falta el permiso para ver estadísticas (read_insights)."
    if out["seguidores"] is None and out["alcance"] is None and not out["aviso"]:
        out["aviso"] = "Facebook no respondió ahora."
    return out


def _leer_youtube(cuenta):
    out = _lectura()
    try:
        cab = {"Authorization": "Bearer " + youtube._token(cuenta)}
        r = youtube._http("GET", youtube.API + "/channels", headers=cab, params={"part": "statistics,contentDetails", "mine": "true"})
        if r.status_code != 200:
            raise youtube._traducir(r)
        items = (r.json() or {}).get("items") or [{}]
        est = items[0].get("statistics") or {}
        if not est.get("hiddenSubscriberCount"):
            out["seguidores"] = _entero(est.get("subscriberCount"))
        lista = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        if lista:
            r = youtube._http("GET", youtube.API + "/playlistItems", headers=cab,
                              params={"part": "contentDetails", "playlistId": lista, "maxResults": "50"})
            ids = [((i.get("contentDetails") or {}).get("videoId")) for i in ((r.json() or {}).get("items") or [])] if r.status_code == 200 else []
            ids = [i for i in ids if i]
            if ids:
                r = youtube._http("GET", youtube.API + "/videos", headers=cab, params={"part": "snippet,statistics", "id": ",".join(ids)})
                videos = (r.json() or {}).get("items") or [] if r.status_code == 200 else []
                mejores = [(_entero((v.get("statistics") or {}).get("viewCount")), v) for v in videos]
                mejores = [(n, v) for n, v in mejores if n]
                if mejores:
                    n, v = max(mejores, key=lambda t: t[0])
                    out["mejor"] = {"titulo": str((v.get("snippet") or {}).get("title") or "Video de YouTube")[:140], "vistas": n,
                                    "me_gusta": _entero((v.get("statistics") or {}).get("likeCount")), "compartidos": None,
                                    "cuando": (v.get("snippet") or {}).get("publishedAt")}
    except youtube.YoutubeError as e:
        out["aviso"] = "YouTube: " + e.mensaje
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        out["aviso"] = "YouTube no respondió ahora."
    return out


def _buscar_filas(nodo, salida):
    """Junta las filas diarias de BulkPublish (las que traen followers y una fecha) sin depender del nombre exacto de la lista."""
    if isinstance(nodo, dict):
        if "followers" in nodo and any(k in nodo for k in ("date", "day", "snapshotDate", "capturedAt", "fetchedAt")):
            salida.append(nodo)
        else:
            for v in nodo.values():
                _buscar_filas(v, salida)
    elif isinstance(nodo, list):
        for v in nodo:
            _buscar_filas(v, salida)
    return salida


def _leer_tiktok(key, canal_id, hoy):
    out = _lectura()
    cab = {"Authorization": "Bearer " + key}
    desde = (hoy - timedelta(days=29)).isoformat()
    try:
        r = tiktok._http("GET", tiktok.BASE + "/api/analytics/account", headers=cab,
                         params={"channelIds": canal_id, "from": desde, "to": hoy.isoformat()})
        if r.status_code in (401, 403):
            out["aviso"] = "BulkPublish no aceptó la key de TikTok. Vuelve a pegarla."
            return out
        if r.status_code == 200:
            for f in _buscar_filas(r.json(), []):
                dia = str(next((f[k] for k in ("date", "day", "snapshotDate", "capturedAt", "fetchedAt") if f.get(k)), ""))[:10]
                seg, alc = _entero(f.get("followers")) or None, _entero(f.get("reach")) or None  # 0 = la red no lo reporta
                if len(dia) == 10 and (seg is not None or alc is not None):
                    out["historial"].append({"dia": dia, "seguidores": seg, "alcance": alc})
            out["historial"].sort(key=lambda f: f["dia"])
            if out["historial"]:
                ult = out["historial"][-1]
                out["seguidores"], out["alcance"] = ult["seguidores"], ult["alcance"]
        r = tiktok._http("GET", tiktok.BASE + "/api/analytics/engagement", headers=cab,
                         params={"from": desde, "to": hoy.isoformat(), "channelIds": canal_id, "top": "1", "topBy": "videoViews"})
        top = (r.json() or {}).get("topPosts") if r.status_code == 200 else None
        for p in top if isinstance(top, list) else []:
            n = _entero(p.get("videoViews")) if isinstance(p, dict) else None
            if n:
                titulo = next((str(p[k]) for k in ("title", "caption", "content", "text", "description") if p.get(k)), "Video de TikTok")
                cuando = next((p[k] for k in ("publishedAt", "scheduledAt", "date") if p.get(k)), None)
                out["mejor"] = {"titulo": " ".join(titulo.split())[:140], "vistas": n, "me_gusta": _entero(p.get("likes")) or None,
                                "compartidos": _entero(p.get("shares")) or None, "cuando": cuando}
                break
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        out["aviso"] = "BulkPublish no respondió ahora."
    if out["seguidores"] is None and out["alcance"] is None and not out["aviso"]:
        out["aviso"] = "TikTok todavía no reporta seguidores ni alcance en BulkPublish."
    return out


# --------------------------------------------------------------------------- guardado y armado
def _guardar_dia(db, gid, red, dia, seguidores, alcance):
    if seguidores is None and alcance is None:
        return
    db.run("INSERT INTO estadisticas_dias (grupo_id, red, dia, seguidores, alcance) VALUES (%s, %s, %s, %s, %s) "
           "ON CONFLICT (grupo_id, red, dia) DO UPDATE SET seguidores = COALESCE(excluded.seguidores, estadisticas_dias.seguidores), "
           "alcance = COALESCE(excluded.alcance, estadisticas_dias.alcance)", (gid, red, dia, seguidores, alcance))


def _serie(db, gid, redes, hoy):
    """Seguidores por dia sumando las redes conectadas. Un dia sin dato de una red repite el ultimo que se tenia; la serie empieza
    cuando todas las redes ya tienen su primer dato (asi la suma no da saltos falsos)."""
    filas = db.run("SELECT red, dia, seguidores FROM estadisticas_dias WHERE grupo_id = %s AND dia >= %s AND seguidores IS NOT NULL ORDER BY dia",
                   (gid, (hoy - timedelta(days=DIAS)).isoformat()))
    por_red = {}
    for f in filas:
        if f["red"] in redes:
            por_red.setdefault(f["red"], {})[f["dia"]] = f["seguidores"]
    ultimo, serie = {}, []
    for dia in sorted({d for m in por_red.values() for d in m}):
        for red, m in por_red.items():
            if dia in m:
                ultimo[red] = m[dia]
        if len(ultimo) == len(por_red):
            serie.append({"dia": dia, "seguidores": sum(ultimo.values())})
    return serie


def _mejor(db, gid, candidatos):
    """El mejor video visto hasta hoy: solo lo reemplaza uno con mas vistas."""
    guardado = db.uno("SELECT * FROM estadisticas_mejor WHERE grupo_id = %s", (gid,))
    top = max(candidatos, key=lambda c: c["vistas"], default=None)
    if top and (not guardado or top["vistas"] > guardado["vistas"]):
        db.run("DELETE FROM estadisticas_mejor WHERE grupo_id = %s", (gid,))
        db.run("INSERT INTO estadisticas_mejor (grupo_id, red, titulo, vistas, me_gusta, compartidos, cuando) VALUES (%s, %s, %s, %s, %s, %s, %s)",
               (gid, top["red"], top["titulo"], top["vistas"], top["me_gusta"], top["compartidos"], top["cuando"]))
        return top
    if guardado:
        return {k: guardado[k] for k in ("titulo", "red", "vistas", "me_gusta", "compartidos", "cuando")}
    return None


def _lanzamientos(db, gid, ahora_iso):
    """(proxima, ultima): lo programado que sigue y lo programado MAS LEJANO (hasta que dia tiene videos la pagina), entre TikTok,
    YouTube y Facebook (videos, historias e imagenes). Solo cuenta lo que esta por salir; si no hay nada programado, ambas son None."""
    proxima = ultima = None
    consulta = ("SELECT archivo, programada_para FROM %s WHERE grupo_id = %%s AND estado IN ('programado', 'subiendo', 'publicando') "
                "AND programada_para >= %%s ORDER BY programada_para %s LIMIT 1")
    for red, tabla, tipo in calendario.FUENTES:
        p = db.uno(consulta % (tabla, ""), (gid, ahora_iso))
        u = db.uno(consulta % (tabla, "DESC"), (gid, ahora_iso))
        for f, es_proxima in ((p, True), (u, False)):
            if not f:
                continue
            fila = {"titulo": calendario._titulo(f["archivo"]) + SUFIJO.get(tipo, ""), "red": red, "cuando": f["programada_para"]}
            if es_proxima and (not proxima or fila["cuando"] < proxima["cuando"]):
                proxima = fila
            if not es_proxima and (not ultima or fila["cuando"] > ultima["cuando"]):
                ultima = fila
    return proxima, ultima




# --------------------------------------------------------------------------- lectura diaria (una sola vez al dia por cuenta)
NOMBRE_RED = {"facebook": "Facebook", "tiktok": "TikTok", "youtube": "YouTube"}


def _tablas(db):
    for t in TABLAS:
        db.run(t)


def _tareas(db, cfg, gid, hoy):
    """Las cuentas conectadas de un grupo: lista de (red, estado, funcion). La funcion es None si no se puede leer."""
    tareas = []
    fb = db.uno("SELECT pagina_id, token_enc, estado FROM facebook_cuentas WHERE grupo_id = %s", (gid,))
    yt = db.uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (gid,))
    tt = db.uno("SELECT * FROM tiktok_cuentas WHERE grupo_id = %s", (gid,))
    if fb:
        token = cifrado.descifrar(cfg, fb["token_enc"])
        tareas.append(("facebook", fb["estado"], (lambda t=token, p=fb["pagina_id"]: _leer_facebook(t, p)) if token else None))
    if tt:
        key = cifrado.descifrar(cfg, tt["key_enc"])
        tareas.append(("tiktok", tt["estado"], (lambda k=key, c=tt["canal_id"]: _leer_tiktok(k, c, hoy)) if key else None))
    if yt:
        tareas.append(("youtube", yt["estado"], lambda c=yt: _leer_youtube(c)))
    return tareas


def _reclamar(db, gid, red, hoy, solo_nunca):
    """Marca la cuenta como leida hoy. True solo para quien la reclama primero (sirve entre hilos y entre procesos)."""
    dia = hoy.isoformat()
    if solo_nunca:
        sql = ("INSERT INTO estadisticas_lecturas (grupo_id, red, hecha) VALUES (%s, %s, %s) "
               "ON CONFLICT (grupo_id, red) DO NOTHING RETURNING grupo_id")
    else:
        sql = ("INSERT INTO estadisticas_lecturas (grupo_id, red, hecha) VALUES (%s, %s, %s) "
               "ON CONFLICT (grupo_id, red) DO UPDATE SET hecha = excluded.hecha, aviso = NULL "
               "WHERE estadisticas_lecturas.hecha < excluded.hecha RETURNING grupo_id")
    return bool(db.run(sql, (gid, red, dia)))


def _leer_cuenta(app, gid, red, leer, hoy, solo_nunca):
    """Lee UNA cuenta si le toca (una vez al dia). Una lectura fallida no se reintenta hasta el dia siguiente."""
    db = app.config["DB"]
    if not _reclamar(db, gid, red, hoy, solo_nunca):
        return False
    try:
        with app.app_context():
            v = leer()
    except Exception as exc:  # noqa: BLE001 - una cuenta con error no debe frenar a las demas
        print("[estadisticas] %s %s: %s" % (gid, red, exc))
        v = _lectura("%s no respondió ahora." % NOMBRE_RED[red])
    for f in v["historial"]:
        _guardar_dia(db, gid, red, f["dia"], f["seguidores"], f["alcance"])
    _guardar_dia(db, gid, red, hoy.isoformat(), v["seguidores"], v["alcance"])
    if v["mejor"]:
        _mejor(db, gid, [dict(v["mejor"], red=red)])
    if v["aviso"]:
        db.run("UPDATE estadisticas_lecturas SET aviso = %s WHERE grupo_id = %s AND red = %s", (v["aviso"], gid, red))
    return True


def tick(app):
    """La lectura del dia: despues de HORA_LECTURA (hora local) lee cada cuenta conectada que aun no se haya leido hoy."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora = tp._now(cfg)
    if ahora.hour < HORA_LECTURA:
        return 0
    _tablas(db)
    hoy, leidas = ahora.date(), 0
    for g in db.run("SELECT id FROM grupos"):
        for red, estado, leer in _tareas(db, cfg, g["id"], hoy):
            if leer and estado == "conectado" and _leer_cuenta(app, g["id"], red, leer, hoy, solo_nunca=False):
                leidas += 1
    return leidas


def iniciar(app):
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[estadisticas] error: %s" % exc)
            time.sleep(1800)  # revisa cada 30 min si ya toca; solo llama a las redes una vez al dia por cuenta
    threading.Thread(target=bucle, daemon=True).start()


# --------------------------------------------------------------------------- pantalla (solo muestra lo guardado)
def _ultimo(db, gid, red, columna, desde=None):
    sql = "SELECT %s AS v FROM estadisticas_dias WHERE grupo_id = %%s AND red = %%s AND %s IS NOT NULL" % (columna, columna)
    params = [gid, red]
    if desde:
        sql += " AND dia >= %s"
        params.append(desde)
    f = db.uno(sql + " ORDER BY dia DESC LIMIT 1", params)
    return f["v"] if f else None


def datos_grupo(app, db, cfg, gid, nombre, hoy, ahora_iso, avisos, leer_nuevas=True):
    """Las estadisticas de UN grupo, tal como las muestra la pantalla; los avisos se agregan a la lista `avisos`.
    Con leer_nuevas=False NUNCA llama a las redes (solo lo ya guardado): lo usa la API de agentes."""
    redes = []
    for red, estado, leer_red in _tareas(db, cfg, gid, hoy):
        if leer_nuevas and leer_red and estado == "conectado":
            _leer_cuenta(app, gid, red, leer_red, hoy, solo_nunca=True)  # solo si nunca se habia leido (recien conectada)
        seg = _ultimo(db, gid, red, "seguidores")
        alc = _ultimo(db, gid, red, "alcance", (hoy - timedelta(days=2)).isoformat())
        marca = db.uno("SELECT aviso FROM estadisticas_lecturas WHERE grupo_id = %s AND red = %s", (gid, red))
        if estado != "conectado":
            avisos.append("%s: hay que reconectar %s." % (nombre, NOMBRE_RED[red]))
        elif marca and marca["aviso"]:
            avisos.append("%s: %s" % (nombre, marca["aviso"][0].upper() + marca["aviso"][1:]))
        redes.append({"red": red, "seguidores": seg, "alcance": alc,
                      "estado": "reconectar" if estado != "conectado" else ("ok" if seg is not None or alc is not None else "sin_dato")})
    proxima, ultima = _lanzamientos(db, gid, ahora_iso)
    return {"grupo_id": gid, "redes": redes, "serie": _serie(db, gid, {r["red"] for r in redes}, hoy),
            "proxima": proxima, "ultima": ultima, "mejor": _mejor(db, gid, [])}


@bp.get("/api/estadisticas")
def leer():
    db, cfg = _db(), _cfg()
    _tablas(db)
    app = current_app._get_current_object()
    ahora = tp._now(cfg)
    hoy, ahora_iso = ahora.date(), tp._iso(ahora)
    grupos = db.run("SELECT id, nombre FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (current_user()["id"],))
    avisos = []
    salida = [datos_grupo(app, db, cfg, g["id"], g["nombre"], hoy, ahora_iso, avisos) for g in grupos]
    return jsonify({"grupos": salida, "avisos": avisos})
