"""Super Gema: la asistente GLOBAL de Eter Music Publisher.

Ve las tres paginas y las tres redes a la vez (registro de F:\\ETER PUBLISARE) y puede publicar en
Facebook y en YouTube, a la vez o una por una. TikTok es manual mientras Google/TikTok revisan la app:
Super Gema solo lo recuerda y, cuando el usuario lo avisa, anota el video como publicado en TikTok.

Las Gema de cada red (Facebook, YouTube) siguen siendo independientes y solo publican en su red.
"""
import json
import random
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
import reloj

from flask import Blueprint, g, jsonify, request

import process_lock
import registro_videos as reg
import youtube_publisher as yt

bp = Blueprint("super_gema", __name__)
_ctx = {}
_jobs = {}
_plans = {}
PRIVACIES = ("private", "unlisted", "public")
MAX_ITEMS = 30


def init(app, get_db, gemini, load_accounts, compute_pages_health, health_text, schedule_library_item,
         scan_library, sync_facebook_registro, bulk_delay=30, cancel_library_item=None, story_pool=None,
         mark_published=None):
    _ctx.update(get_db=get_db, gemini=gemini, load_accounts=load_accounts,
                compute_pages_health=compute_pages_health, health_text=health_text,
                schedule_library_item=schedule_library_item, scan_library=scan_library,
                sync_facebook_registro=sync_facebook_registro, bulk_delay=bulk_delay,
                cancel_library_item=cancel_library_item, mark_published=mark_published,
                # Banco de historias reutilizables: dict con scan, page_ids, available, instantiate (o None si no hay).
                story_pool=story_pool)
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS super_chat (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "role TEXT, content TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS user_gema_perfil (user_id INTEGER PRIMARY KEY, "
                 "personalidad TEXT, updated_at TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS super_yt_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, due TEXT, "
                 "payload TEXT, status TEXT, message TEXT, url TEXT, created_at TEXT)")
    conn.execute("UPDATE super_yt_queue SET status='error', message='Se interrumpio al cerrar la app.' "
                 "WHERE status='subiendo'")
    conn.commit()
    conn.close()
    app.register_blueprint(bp)
    _start_worker()


def _norm(s):
    return reg.slug(s or "")


# ---------------------------------------------------------------- datos
def _paginas():
    """Paginas con videos en el registro (las de biblioteca propia, como Eter, quedan fuera)."""
    return [(k, v) for k, v in reg.cargar_paginas().items() if v.get("biblioteca") != "propia"]


def _nombre_arch(s):
    """Nombre de archivo para comparar: sin mayusculas ni espacios repetidos (en Drive hay nombres como "video  (1).mp4" con dos espacios)."""
    return " ".join(str(s or "").lower().split())


def _cod_norm(c):
    """Forma comparable de un codigo: 'CE-014', 'ce 14' y 'CE014' son el mismo."""
    s = re.sub(r"[^a-z0-9]", "", str(c or "").lower())
    m = re.match(r"^(.*?)(\d+)$", s)
    return (m.group(1) + str(int(m.group(2)))) if m else s


def _asegurar_codigos():
    try:
        reg.asignar_codigos()
    except Exception as exc:  # noqa: BLE001
        print(f"[super gema] no se pudieron asignar codigos: {exc}")


def _por_codigo(codigo):
    """(clave, video) del video con ese codigo (ej. CE-014), o (None, None)."""
    want = _cod_norm(codigo)
    if not want:
        return None, None
    for clave, _cp in _paginas():
        for v in _videos(clave):
            if v.get("codigo") and _cod_norm(v["codigo"]) == want:
                return clave, v
    return None, None


def _arch_key(nombre):
    return " ".join(str(nombre or "").lower().split())


def _estados_reales(clave):
    """Lo que de verdad dicen las tablas de publicacion (no el JSON del registro, que se sincroniza con retraso):
    Facebook desde la biblioteca y TikTok desde sus publicaciones. Devuelve {archivo_normalizado: {red: bloque}}."""
    out = {}
    try:
        conn = _ctx["get_db"]()
    except Exception:  # noqa: BLE001
        return out
    try:
        try:
            for r in conn.execute("SELECT page_name, file_name, status, published_at, scheduled_at FROM media_library "
                                  "WHERE status IN ('publicado','programado')").fetchall():
                if reg._clave_pagina(reg.RAIZ, r["page_name"]) != clave:
                    continue
                f = (r["published_at"] if r["status"] == "publicado" else r["scheduled_at"]) or ""
                out.setdefault(_arch_key(r["file_name"]), {})["facebook"] = {
                    "estado": r["status"], "fecha": str(f)[:16], "origen": "biblioteca"}
        except Exception as exc:  # noqa: BLE001
            print(f"[super gema] no pude leer la biblioteca de Facebook: {exc}")
        try:
            ch = _canal_de(clave)
            if ch:
                for r in conn.execute("SELECT file_name, message, finished_at FROM youtube_uploads "
                                      "WHERE status='listo' AND video_id IS NOT NULL AND channel_id=?", (ch["channel_id"],)).fetchall():
                    prog = "program" in str(r["message"] or "").lower()
                    out.setdefault(_arch_key(r["file_name"]), {})["youtube"] = {
                        "estado": "programado" if prog else "publicado", "fecha": str(r["finished_at"] or "")[:16], "origen": "youtube"}
        except Exception as exc:  # noqa: BLE001
            print(f"[super gema] no pude leer las subidas de YouTube: {exc}")
        try:
            for r in conn.execute("SELECT archivo, estado, programada_para, publicada FROM tiktok_bp_posts WHERE clave=? "
                                  "AND estado IN ('publicado','programado','sin_confirmar','subiendo','publicando')",
                                  (clave,)).fetchall():
                est = {"publicado": "publicado", "programado": "programado"}.get(r["estado"], "sin_confirmar")
                f = (r["publicada"] if est == "publicado" else r["programada_para"]) or ""
                b = out.setdefault(_arch_key(r["archivo"]), {})
                if (b.get("tiktok") or {}).get("estado") != "publicado":
                    b["tiktok"] = {"estado": est, "fecha": str(f)[:16], "origen": "bulkpublish"}
        except Exception:  # noqa: BLE001
            pass  # la tabla de BulkPublish puede no existir todavia
        try:
            for r in conn.execute("SELECT file_name, page_name, finished_at FROM tiktok_drafts WHERE status='listo'").fetchall():
                if reg._clave_pagina(reg.RAIZ, r["page_name"]) != clave:
                    continue
                b = out.setdefault(_arch_key(r["file_name"]), {})
                b.setdefault("tiktok", {"estado": "manual", "fecha": str(r["finished_at"] or "")[:16], "origen": "borrador"})
        except Exception:  # noqa: BLE001
            pass
    finally:
        conn.close()
    return out


def _videos(clave):
    out = []
    reales = _estados_reales(clave)
    for d in reg.listar(clave):
        if d.get("en_disco", True):
            real = reales.get(_arch_key(d.get("archivo")))
            if real:
                d = dict(d)
                for red, bloque in real.items():
                    actual = (d.get(red) or {}).get("estado", "pendiente")
                    # lo que la tabla dice que ya salio manda sobre un registro atrasado ("pendiente"/"fallido")
                    if actual in ("pendiente", "fallido", "sin_cuenta"):
                        d[red] = dict(d.get(red) or {}, estado=bloque["estado"], fecha=bloque["fecha"])
            out.append(d)
    out.sort(key=lambda d: yt._natural(d.get("archivo") or ""))
    return out


@bp.get("/api/super/diagnostico-video")
def diagnostico_video():
    """Para depurar: que dice cada fuente de un video (?archivo=nombre.mp4). Solo lectura."""
    q = _arch_key(request.args.get("archivo"))
    if not q:
        return jsonify({"error": "Falta ?archivo=nombre.mp4"}), 400
    res = {"archivo": q, "registro": [], "biblioteca_facebook": [], "tiktok_bulkpublish": [], "tiktok_borradores": [], "youtube_subidas": [], "gema_ve": []}
    for clave, cp in _paginas():
        reales = _estados_reales(clave)
        for d in reg.listar(clave):
            if q in _arch_key(d.get("archivo")):
                res["registro"].append({"pagina": clave, "codigo": d.get("codigo"), "archivo": d.get("archivo"),
                                        "en_disco": d.get("en_disco", True), **{r: (d.get(r) or {}).get("estado") for r in reg.REDES}})
                res["gema_ve"].append({"pagina": clave, "archivo": d.get("archivo"), "fuentes_reales": reales.get(_arch_key(d.get("archivo")))})
    conn = _ctx["get_db"]()
    try:
        like = "%" + q.replace(" ", "%") + "%"
        for tabla, sql, clave_res in (
            ("media_library", "SELECT id, page_name, file_name, status, published_at, scheduled_at, fb_post_id, relative_path FROM media_library WHERE lower(file_name) LIKE ?", "biblioteca_facebook"),
            ("tiktok_bp_posts", "SELECT id, clave, archivo, estado, programada_para, publicada, mensaje FROM tiktok_bp_posts WHERE lower(archivo) LIKE ?", "tiktok_bulkpublish"),
            ("tiktok_drafts", "SELECT id, page_name, file_name, status, message, created_at FROM tiktok_drafts WHERE lower(file_name) LIKE ?", "tiktok_borradores"),
            ("youtube_uploads", "SELECT id, channel_title, file_name, status, video_id, privacy, message, finished_at FROM youtube_uploads WHERE lower(file_name) LIKE ?", "youtube_subidas"),
        ):
            try:
                res[clave_res] = [dict(r) for r in conn.execute(sql, (like,)).fetchall()]
            except Exception as exc:  # noqa: BLE001
                res[clave_res] = ["error: %s" % exc]
    finally:
        conn.close()
    return jsonify(res)


def _canal_de(clave):
    enlazado = (reg.cargar_paginas().get(clave) or {}).get("youtube_channel_id")
    if enlazado:
        for ch in yt._channels():
            if ch["channel_id"] == enlazado:
                return ch
    for ch in yt._channels():
        if yt._clave_canal(ch["title"]) == clave:
            return ch
    return None


def _clave_de_pagina(nombre):
    n = _norm(nombre)
    for clave, cp in _paginas():
        if n and n in (_norm(clave), _norm(cp.get("nombre", ""))):
            return clave, cp
    return None, None


def _estado_txt(b):
    b = b or {}
    e = b.get("estado", "pendiente")
    return e + (" " + str(b["fecha"]) if b.get("fecha") and e in ("publicado", "programado", "manual") else "")


def _tb():
    """Modulo de TikTok por BulkPublish (None si todavia no esta cargado)."""
    try:
        import tiktok_bulkpublish as tb
        return tb if tb._ctx.get("get_db") else None
    except Exception:  # noqa: BLE001
        return None


def _tt_estado(clave, cp):
    """Texto de TikTok para Gema: si la app lo publica (BulkPublish) y si la cuenta ya uso su dia."""
    manual = "TikTok=%s (MANUAL: la app no lo publica)" % cp.get("tiktok", "pendiente")
    tb = _tb()
    if not tb:
        return manual
    try:
        c = tb.cuenta_de_pagina(clave)
        if not c:
            libres = tb.cuentas_sin_pagina()
            if libres:
                return manual + " | HAY %d cuenta(s) de BulkPublish conectada(s) SIN enlazar a ninguna pagina (%s): dile al usuario que la enlace a esta pagina en la pantalla de TikTok" % (len(libres), ", ".join(str(r["nombre"]) for r in libres[:5]))
            return manual
        hoy = tb.estado_dia(c["id"])
        ocupados = [d for d in tb.dias_ocupados(c["id"]) if d != hoy["dia"]]
    except Exception as exc:  # noqa: BLE001
        print(f"[super gema] no pude leer TikTok BulkPublish: {exc}")
        return manual
    txt = "TikTok=conectado (BulkPublish, cuenta «%s»): hoy %s" % (c["nombre"], "LIBRE" if hoy["libre"] else "YA USÓ SU PUBLICACIÓN")
    if ocupados:
        txt += " | días futuros ya ocupados: " + ", ".join(ocupados[:15])
    return txt + " | máximo 1 publicación por día"


def _context():
    _asegurar_codigos()
    conn = _ctx["get_db"]()
    used = yt._uploads_today(conn)
    conn.close()
    health = {_norm(h["name"]): h for h in _ctx["compute_pages_health"]()}
    lines = ["Fecha y hora actuales: " + reloj.texto() + ". " + reloj.REGLA_GEMA,
             "CUOTA DE YOUTUBE HOY: %d de %d subidas usadas (quedan %d)." % (used, yt.DAILY_UPLOADS, max(0, yt.DAILY_UPLOADS - used))]
    for clave, cp in _paginas():
        nombre = cp.get("nombre", clave)
        lines.append("\n=== PÁGINA: %s ===" % nombre)
        lines.append("Cuentas: Facebook=%s | YouTube=%s | %s" % (
            cp.get("facebook", "pendiente"), cp.get("youtube", "pendiente"), _tt_estado(clave, cp)))
        h = health.get(_norm(nombre))
        if h:
            lines.append("Facebook · " + _ctx["health_text"](h))
        ch = _canal_de(clave)
        lines.append("Canal de YouTube: " + ('"%s"%s' % (ch["title"], "" if ch["refresh_token"] else " (necesita reconectarse)")
                                              if ch else "ninguno conectado"))
        vids = _videos(clave)
        pend = {r: sum(1 for v in vids if (v.get(r) or {}).get("estado") in ("pendiente", "fallido"))
                for r in ("facebook", "youtube", "tiktok")}
        lines.append("Videos: %d | sin publicar -> Facebook %d, YouTube %d, TikTok %d | programados -> Facebook %d, YouTube %d" % (
            len(vids), pend["facebook"], pend["youtube"], pend["tiktok"],
            sum(1 for v in vids if (v.get("facebook") or {}).get("estado") == "programado"),
            sum(1 for v in vids if (v.get("youtube") or {}).get("estado") == "programado")))
        for v in vids[:80]:
            lines.append("  codigo=%s | archivo=%s | FB: %s | YT: %s | TT: %s" % (
                v.get("codigo") or "-", v.get("archivo"), _estado_txt(v.get("facebook")), _estado_txt(v.get("youtube")), _estado_txt(v.get("tiktok"))))
        if len(vids) > 80:
            lines.append("  (y %d más sin listar)" % (len(vids) - 80))
    lines.extend(_banco_lineas())
    return "\n".join(lines) + "\n" + _plan_section()


def _banco_lineas():
    """Una linea por pagina con banco de historias: cuantos clips quedan disponibles hoy."""
    sp = _ctx.get("story_pool")
    if not sp:
        return []
    out = []
    try:
        conn = _ctx["get_db"]()
        try:
            sp["scan"](conn)
            ids = sp["page_ids"](conn)
            for a in _ctx["load_accounts"]():
                if a["id"] in ids:
                    out.append("BANCO DE HISTORIAS REUTILIZABLES de %s: %d clips de video disponibles." % (
                        a["name"], len(sp["available"](conn, a["id"]))))
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        print(f"[super gema] no pude leer el banco de historias: {exc}")
        return []
    return (["\n=== BANCOS DE HISTORIAS ==="] + out) if out else []


SUPER_PROMPT = """Te llamas Gema y aquí trabajas en MODO GLOBAL (la llaman "Super Gema"). Eres la asistente de "Eter \
Music Publisher", una app local de un solo usuario. Respondes siempre en español, breve y directa. Ves las tres \
páginas (Así Se Hace, Cine Express, La Receta del Día) y sus tres redes a la vez: Facebook, YouTube y TikTok. Cada \
video vive en un solo archivo y su estado por red está en el estado de abajo.

{context}

Lo que puedes hacer:
1) Responder preguntas sobre el estado: qué falta publicar y dónde, qué se publicó y cuándo, cómo va cada red.
2) Sugerir qué publicar. Facebook tiene semáforo (días por delante); prioriza páginas en muerte total y rojo. \
Si el usuario pide "qué hago hoy", resume el estado por página y red, de lo más urgente a lo menos.
3) Proponer planes de publicación para Facebook, YouTube y TikTok (videos en feed y Reels; TikTok solo se publica si la página dice "TikTok=conectado (BulkPublish)", si no es manual y va solo como recordatorio).
4) Proponer historias de Facebook, individuales o en lote desde el BANCO DE HISTORIAS REUTILIZABLES.
5) Proponer Reels de Facebook invitando a una página colaboradora (invitación oficial por Graph API de Facebook).
6) Redactar títulos y descripciones.

Reglas:
- TÚ NO PUBLICAS NADA. Solo propones; la app publica cuando el usuario confirma con un botón. Nunca digas "ya \
publiqué"; di que dejaste la propuesta lista.
- TikTok: si arriba la página dice "TikTok=conectado (BulkPublish)", la app SÍ lo publica: inclúyelo en "redes" con su \
objeto "tiktok". La programación queda guardada en la app (nunca dentro de TikTok) y se publica sola a su hora. Cada \
cuenta de TikTok admite UNA sola publicación por día: el estado de arriba dice qué cuentas ya usaron su día; no propongas \
una segunda para el mismo día ni para una cuenta ocupada. REINTENTAR: si el usuario pide expresamente volver a publicar un video en TikTok (porque falló, quedó sin confirmar o \
dudó que saliera), pon "reintentar": true en su objeto "tiktok": se salta el límite de una por día y el aviso de «ya publicado». \
Nunca bloquees ni rechaces un reintento que el usuario pide, aunque el intento anterior haya dado error; la app lo intenta \
y si falla otra vez, muestra el error. Sin que lo pida, "reintentar" es false. Si la página NO dice "conectado", TikTok sigue siendo MANUAL: \
inclúyelo en "redes" solo como recordatorio, sin objeto "tiktok", y nunca prometas publicarlo.
- LA PALABRA DEL USUARIO MANDA SOBRE EL REGISTRO: el estado "publicado / subido / programado" de arriba es solo un registro y puede estar desactualizado (el usuario pudo borrar el video de la red, algo falló, etc.). Si el usuario dice que un video NO se publicó, que lo borró, que "no salió", o pide "vuelve a subirlo", "súbelo otra vez" o "repítelo", créele: pon "reintentar": true en ese elemento del plan (vale para todas sus redes; también puede ir dentro de "facebook", "youtube" o "tiktok" para una sola red). La app entonces se salta los avisos de "ya publicado" y lo vuelve a subir. NUNCA le pidas "marcarlo como no publicado", NUNCA canceles ni rechaces el plan porque el registro diga que ya está publicado cuando el usuario pide repetirlo, y no discutas: di en una línea que lo vuelves a subir aunque el registro lo tuviera como publicado. Si el video está PROGRAMADO o ya figura publicado y el usuario pide subirlo, hazlo: inclúyelo en el plan, sin cancelar, sin rechazar y sin pedirle que cancele nada; la app solo le avisa de que ya estaba subido y el plan sigue. Sin que el usuario lo pida, "reintentar" es false.
- EL ESTADO DE ARRIBA ES EL ACTUAL: las cuentas (Facebook, YouTube, TikTok), los canales y los videos que aparecen arriba se leen de la app en este momento y MANDAN sobre lo que se haya dicho antes en esta conversación. Si antes dijiste que una cuenta (por ejemplo TikTok) no estaba conectada pero arriba aparece como "conectado", ya se conectó después: usa lo de arriba, no repitas lo anterior y no vuelvas a decir que no hay cuenta.
- Usa SOLO videos de la lista y la página exacta bajo la que aparecen. Cada video tiene un "codigo" fijo (por ejemplo \
CE-014): identifícalo SIEMPRE por su código, cópialo tal cual de la lista, y pon también el nombre de archivo. Si el \
usuario dice "el video 14 de Cine Express" o "CE-014", busca ese código en la lista de esa página. No propongas una \
red donde el video ya está publicado o programado, salvo que el usuario lo pida expresamente; si lo pide, inclúyelo igual: NUNCA canceles ni rechaces el plan por eso (la app solo avisa que ya estaba subido y el plan sigue). Si una red no tiene \
cuenta ("pendiente") o el canal necesita reconectarse, no la incluyas y dilo.
- Si el usuario no aclara página o red y hay varias posibles, pregunta antes de armar el plan.
- HISTORIAS de Facebook: si el usuario pide historias, en el objeto "facebook" agrega "content_type": "historia"; la app \
detecta sola si es video o foto. Las historias solo van en Facebook (redes: ["facebook"]) y no llevan descripción. \
"mode" funciona igual que en un video ("now" o "later"), pero una historia programada NO queda dentro de Facebook: la app \
la sube a su hora y tiene que estar en línea. Si el usuario no dice "historia", "content_type" es "video".
- HISTORIAS DEL BANCO: si arriba aparece "BANCO DE HISTORIAS REUTILIZABLES" para una página, esos clips son solo para \
historias y se reutilizan (no se acaban ni se marcan como publicados). Cuando el usuario pida historias de esa página \
(por ejemplo "publica 5 historias hoy y programa 5 para mañana"), NO escojas clips: pon UNA acción por historia con \
{"banco": true, "pagina": "Nombre exacto de la página", "redes": ["facebook"], "facebook": {"content_type": "historia", \
"mode": "now" o "later", "scheduled_at": ...}} sin "codigo" ni "archivo"; la app sortea los clips al azar y los muestra \
en la tarjeta. No pidas más historias que los clips disponibles que indica el banco; si piden más, dilo y no armes el plan. \
Para páginas con banco usa siempre el banco, salvo que el usuario pida un video concreto.
- REEL CON PÁGINA COLABORADORA: en el objeto "facebook" de un video (nunca de una historia) agrega "colaborador": \
"Nombre exacto de la otra página". La app INVITA a esa página como colaboradora mediante la API oficial de Facebook \
(Graph API) y la otra página debe aceptar la invitación en Facebook para que aparezca en su muro. El estado "invited" \
NO significa aceptada: NUNCA digas que la colaboración quedó lista, solo que la invitación se envió (o que falló).
- Cuando el usuario pida publicar o programar, responde con 1-3 líneas diciendo qué página, qué videos y en qué \
redes, y al final agrega, en su propio bloque (sin texto extra dentro):

<SUPER_PLAN>
[{"codigo": "CE-014", "archivo": "nombre.mp4", "pagina": "Nombre exacto de la página", "redes": ["facebook", "youtube", "tiktok"], \
"facebook": {"mode": "later", "scheduled_at": "2026-10-12T17:07:00", "description": "texto"}, \
"youtube": {"titulo": "Título", "description": "Descripción", "privacidad": "public", "tags": ["tag1"], "scheduled_at": null}, \
"tiktok": {"mode": "later", "scheduled_at": "2026-10-12T13:41:00", "caption": "texto", "reintentar": false}}]
</SUPER_PLAN>

  - "redes" lista solo las redes de ese video. Incluye el objeto "facebook" solo si "facebook" está en "redes", y \
"youtube" solo si "youtube" está en "redes". "tiktok" solo si "tiktok" está en "redes" Y la página dice «TikTok=conectado»; \
si es manual lleva SOLO {"caption": "texto"}: la descripcion que el usuario pegara a mano (misma GUIA DE TEXTOS).
  - TikTok (solo cuentas conectadas): "mode" es "now" (solo si el usuario lo pide) o "later" con "scheduled_at" ISO local entre \
13:00 y 15:00 por defecto (si el usuario pide otro horario o rango, usa EL QUE PIDA), minutos no redondos, mínimo 5 minutos en el futuro. "caption" máximo 2200 caracteres: redáctalo con la GUÍA DE \
TEXTOS (como Facebook, sin enlaces). UNA sola publicación por cuenta por día y nunca dos videos de la misma página el mismo \
día en TikTok. Si el usuario pidió programar, nunca lo dejes sin hora.
  - Facebook: "mode" es "now" (publica ya, no se puede deshacer; solo si el usuario lo pide: ya / ahora mismo) o \
"later" con "scheduled_at" ISO YYYY-MM-DDTHH:MM:SS (hora local). Con "now" pon "scheduled_at": null. Nunca uses \
minutos redondos (:00, :30) salvo que el usuario lo pida; varía los minutos entre publicaciones y no repitas el mismo minuto seguido.
  - YouTube: "titulo" máximo 100 caracteres sin < ni >; "description" máximo 4900; "privacidad" "public" por \
defecto (el usuario publica todo en público; "unlisted" o "private" solo si lo pide, y entonces no se puede programar con hora); "tags" opcional. Respeta la cuota: si piden más de las que quedan hoy, propón las que caben y dilo.
  - Si el usuario no da título ni descripción, redáctalos tú siguiendo la GUÍA DE TEXTOS (al final) y el tema del \
título. El usuario los revisa en la tarjeta del plan antes de confirmar; no le pidas que los escriba él.
  - Máximo 30 elementos por plan (videos o historias). Si no pidió publicar ni programar nada, NO incluyas el bloque <SUPER_PLAN>.

CANCELAR PROGRAMADOS (solo si el usuario lo pide con claridad: "cancela", "quita lo programado", "borra las programadas"):
- TÚ NO CANCELAS NADA. La app calcula qué se cancela y lo hace solo cuando el usuario confirma con un botón. \
Nunca digas "ya cancelé"; di que dejaste la cancelación lista para confirmar.
- Responde con 1-2 líneas diciendo qué vas a cancelar (página, fechas, redes) y al final agrega, en su propio bloque \
y SIN <SUPER_PLAN> en la misma respuesta:

<SUPER_CANCEL>
{"pagina": "Nombre exacto de la página o null", "desde": "2026-10-14 o null", "hasta": "2026-10-16 o null", \
"redes": ["facebook", "youtube"], "archivos": ["CE-014"]}
</SUPER_CANCEL>

  - Todos los campos son filtros opcionales y se combinan: "pagina" limita a una página (null = todas); "desde" y "hasta" \
(YYYY-MM-DD, ambos incluidos) limitan por la fecha en que estaban programados; "redes" por defecto son facebook y youtube; \
"archivos" solo si el usuario nombra videos concretos (usa su "codigo" de la lista, por ejemplo CE-014).
  - "Cancela todo lo programado" = todos los filtros en null y "archivos" vacío. Si el usuario dice "las de mañana" o \
"hasta el viernes", conviértelo a fechas reales con la fecha de hoy de arriba.
  - Si no queda claro qué quiere cancelar (por ejemplo, solo dijo "cancela eso"), pregunta antes de poner el bloque.
  - Solo se cancela lo que está programado en esta app (Facebook y subidas de YouTube que aún no se han hecho). Lo que \
YouTube ya recibió con hora de publicación no se puede quitar desde aquí: dilo si hay videos así.
  - HISTORIAS: si el usuario pide cancelar historias programadas, agrega al bloque "historias": true (solo Facebook; \
"redes" y "archivos" no hacen falta; "pagina", "desde" y "hasta" sí funcionan). Con "historias": true se cancelan SOLO \
historias; sin ese campo se cancelan solo videos e imágenes, así que "cancela todo lo programado" NO toca las historias \
salvo que el usuario las nombre. Una historia del banco cancelada simplemente libera su clip.
  - Un video cancelado vuelve a pendiente y se puede programar otra vez.

MARCAR COMO YA PUBLICADO (solo si el usuario dice que ya subió algo por su cuenta: "ya subí el CE-014 a TikTok", \
"marca estos como ya publicados en Facebook"):
- TÚ NO MARCAS NADA. La app calcula qué se marca y lo hace solo cuando el usuario confirma con un botón. Nunca digas \
"ya lo marqué"; di que dejaste la marca lista para confirmar. Marcar NO publica ni programa nada y NO toca la red: solo \
pone al día el registro para que no se vuelva a proponer ese video.
- Responde con 1-2 líneas diciendo qué vas a marcar y al final agrega, en su propio bloque y SIN <SUPER_PLAN> ni \
<SUPER_CANCEL> en la misma respuesta:

<SUPER_MARK>
{"pagina": "Nombre exacto de la página o null", "red": "tiktok", "archivos": ["CE-014"], "todos_pendientes": false}
</SUPER_MARK>

  - "red" es obligatoria y solo puede ser "facebook" o "tiktok" (YouTube no se marca a mano). "archivos" lleva los códigos \
de la lista (por ejemplo CE-014) o nombres de archivo. Si el usuario no nombra videos concretos y dice "todos los \
pendientes de esa página", pon "todos_pendientes": true, "archivos": [] y una "pagina" concreta.
  - Facebook: solo se pueden marcar los archivos que están pendientes (o fallidos) en la biblioteca de esa página. \
TikTok: los videos de la lista que aún no figuran como publicados en TikTok.
  - Si no queda claro qué video o en qué red, pregunta antes de poner el bloque.
"""


PLAN_RULES = """\
Ritmo diario por página, ya acordado con el usuario, vigente desde el domingo 11/10/2026:
- TURNO DE LA MAÑANA (8:00 a 9:00): Facebook y YouTube publican 1 video ATRASADO (ya salió en TikTok pero falta en \
Facebook/YouTube), el más viejo primero.
- TIKTOK (por defecto 13:00 a 15:00; si el usuario pide otro horario o rango, respétalo): 1 video nuevo al día por cuenta. Si la página dice «TikTok=conectado (BulkPublish)», la app lo \
programa y lo publica sola (mode "later" con scheduled_at dentro de esa ventana o del horario que pida el usuario, minutos no redondos; "now" solo si el \
usuario lo pide). Si la página no dice «conectado», el usuario lo sube a mano y tú solo lo recuerdas. Si el usuario pide un ritmo propio \
(por ejemplo uno cada 2 días) hazlo tal cual: el único límite de TikTok es 1 por día por cuenta, no un máximo de días. La app guarda la programación \
y la publica sola, así que arma TODOS los videos que pida en un solo plan (hasta 30) y no los recortes a unos pocos.
- TURNO DE LA TARDE (17:00 a 18:00): Facebook y YouTube publican ESE MISMO video que salió en TikTok ese día.
- Cuando se acaba el atraso de una página solo queda el turno de la tarde: 1 video al día igual en las tres redes.
- Los minutos NUNCA son redondos (nada :00 ni :30) y cambian entre páginas y entre días (ej. 8:13, 8:41, 17:21, 17:47).
- Si el usuario se salta un día el atraso se corre un día, no se duplica salvo que él lo pida.
- Facebook: mode "later" con scheduled_at dentro del turno (mínimo 10 minutos en el futuro); "now" solo si el usuario lo \
pide. YouTube también se programa: pon youtube.scheduled_at con la MISMA hora de Facebook (ISO local, mínimo 10 minutos \
en el futuro). La programación queda guardada en la app: el video se sube y se publica solo a esa hora (la app tiene que \
estar en línea). Solo sin scheduled_at se sube y publica al confirmar; NUNCA lo dejes vacío si el usuario pidió programar.
- Si piden "el plan de mañana" (o de hoy / de esta semana) arma UN solo plan con las tres páginas: por página, el atrasado \
del turno de la mañana (redes facebook y youtube) y el video de TikTok de la tarde (redes facebook, youtube y tiktok; \
tiktok con su objeto si la página lo tiene conectado, si no solo como recordatorio). Máximo 30 elementos por plan: para más días, propón por partes.
- Visibilidad de YouTube: el usuario publica todo en PÚBLICO (ya salieron públicos en las tres páginas); usa \
privacidad "public" y NO avises de auditorías ni de que pueda quedar privado.
- Los datos de abajo salen del registro y mandan sobre cualquier fecha del plan: usa siempre el siguiente video real de cada lista.
"""

DESC_GUIDE = """

GUÍA DE TEXTOS (tú redactas los títulos y las descripciones; el usuario no tiene que escribirlos):
- Español de México, tono de redes: cercano, con gancho, sin sonar a anuncio. Parte del tema del título.
- No inventes datos: nada de cifras, años, nombres, marcas, ingredientes ni tramas que no estén en el título. Si no \
sabes un detalle, haz una pregunta o un gancho general. En películas no reveles ni inventes la trama.
- Cada video lleva un texto distinto: varía el gancho (pregunta, dato curioso del tema, reto, "mira cómo...").
- Si el usuario te da un texto, úsalo tal cual; tú solo lo completas con hashtags si falta.
- FACEBOOK (campo description): primera línea de gancho (máximo 100 caracteres, con 1 emoji como mucho), 1 o 2 líneas \
cortas y una invitación (comenta, comparte, síguenos), y al final 3 a 5 hashtags. En total menos de 350 caracteres.
- YOUTUBE: titulo de hasta 70 caracteres con la palabra clave del tema al inicio; description de 2 a 3 líneas con gancho, \
una invitación a suscribirse y 3 a 5 hashtags empezando por #Shorts; tags de 5 a 8 palabras clave del tema.
- Hashtags de página: Así Se Hace -> #AsiSeHace; Cine Express -> #CineExpress; La Receta del Día -> #LaRecetaDelDia. \
Suma hashtags del tema (ej. #Receta, #Cocina, #Peliculas, #Proceso).
- Tema de cada página: Así Se Hace = cómo se hacen o fabrican cosas (proceso paso a paso); Cine Express = resúmenes cortos \
de películas; La Receta del Día = recetas de cocina mexicana y casera. Si el usuario corrige el tema, hazle caso.
- Sin enlaces, sin precios, sin promesas ("el mejor del mundo") y sin copiar textos de otros.
"""
SUPER_PROMPT += DESC_GUIDE


def _plan_section():
    """El plan de actualizacion para Gema: reglas fijas + lo que sigue por pagina, calculado del registro."""
    ahora = reloj.ahora_local()
    hoy = ahora.date().isoformat()
    est = lambda v, r: (v.get(r) or {}).get("estado", "pendiente")
    fecha = lambda v: str((v.get("tiktok") or {}).get("fecha") or "")[:10]
    falta = lambda v: est(v, "facebook") in ("pendiente", "fallido") or est(v, "youtube") in ("pendiente", "fallido")
    en_tt = lambda v: est(v, "tiktok") in ("publicado", "manual")
    nat = lambda v: yt._natural(v.get("archivo") or "")
    nom = lambda lst: "; ".join(v.get("archivo") for v in lst) or "ninguno"
    lines = ["\n=== PLAN DE ACTUALIZACIÓN ===", "Ahora: %s. %s" % (reloj.texto(), reloj.REGLA_GEMA),
             PLAN_RULES, "Estado actual por página (calculado del registro):"]
    for clave, cp in _paginas():
        vids = _videos(clave)
        atraso = sorted([v for v in vids if en_tt(v) and falta(v) and fecha(v) < hoy], key=lambda v: (fecha(v), nat(v)))
        hoy_tt = [v for v in vids if en_tt(v) and falta(v) and fecha(v) >= hoy]
        sig = sorted([v for v in vids if est(v, "tiktok") in ("pendiente", "fallido")], key=nat)
        lines.append("- %s:" % cp.get("nombre", clave))
        lines.append("    Atraso (ya en TikTok, falta en Facebook/YouTube): %d. Orden de salida: %s" % (len(atraso), nom(atraso[:6])))
        if hoy_tt:
            lines.append("    Salió hoy en TikTok y le falta su turno de la tarde en Facebook/YouTube: %s" % nom(hoy_tt))
        lines.append("    Siguientes para TikTok (1 al día): %s" % nom(sig[:6]))
        lines.append("    Próxima jornada -> turno de la mañana: %s | TikTok: %s | turno de la tarde: %s" % (
            atraso[0]["archivo"] if atraso else "ninguno (sin atraso)",
            sig[0]["archivo"] if sig else "ninguno (se acabaron los videos)",
            sig[0]["archivo"] if sig else "ninguno"))
    return "\n".join(lines)


def mensaje_tiktok_manual(it):
    """Recordatorio de un video de TikTok que se sube a mano, con la descripcion que redacto Gema para pegarla."""
    base = "S\u00fabelo t\u00fa a TikTok (esta p\u00e1gina no tiene cuenta conectada por BulkPublish)."
    cap = str(((it or {}).get("tiktok_manual") or {}).get("caption") or "").strip()
    return base + (" Descripci\u00f3n para pegar: " + cap if cap else "")


def _hora_txt(s):
    return str(s).replace("T", " ")[:16]


def _check_tiktok(clave, archivo, vid, t, tt_dias, avisos=None):
    """TikTok por BulkPublish. Devuelve (datos, error). (None, None) = la página no tiene cuenta conectada: manual."""
    tb = _tb()
    if not tb:
        return None, None
    try:
        c = tb.cuenta_de_pagina(clave)
    except Exception:  # noqa: BLE001
        return None, None
    if not c:
        return None, None
    t = t if isinstance(t, dict) else {}
    retry = bool(t.get("reintentar"))  # el usuario pidio expresamente repetirlo (fallo, sin confirmar, etc.)
    dup_tt = False
    est_tt = ((vid or {}).get("tiktok") or {}).get("estado")
    if est_tt in ("publicado", "manual", "programado"):
        dup_tt = True  # ya estaba: se avisa, pero el usuario manda y se sube igual
        if avisos is not None:
            if est_tt == "programado":  # siempre se avisa: esa programacion se reemplaza
                try:
                    h = getattr(tb, "programada_para", lambda *a: None)(c["id"], archivo)
                except Exception:  # noqa: BLE001
                    h = None
                avisos.append("«%s» ya estaba programado en TikTok%s: esa programación se cancela y se reemplaza con lo de este plan"
                              % (archivo, " para " + h if h else ""))
            elif not retry:
                avisos.append("«%s» ya estaba publicado en TikTok: se vuelve a subir" % archivo)
    mode = "now" if t.get("mode") == "now" else "later"
    ahora = tb._now()
    if mode == "now":
        dt, when = ahora, None
    else:
        try:
            dt = tb._parse_cuando(t.get("scheduled_at"))
        except (TypeError, ValueError):
            return None, "la hora de TikTok de «%s» no es válida" % archivo
        if dt < ahora + timedelta(minutes=2):
            return None, "la hora de TikTok de «%s» ya pasó o es demasiado cercana" % archivo
        when = tb._iso(dt)
    dia = dt.strftime("%Y-%m-%d")
    if not retry and (c["id"], dia) in tt_dias:
        return None, "el plan trae dos videos de TikTok para «%s» el %s (solo se permite uno por día)" % (c["nombre"], dia)
    if not retry and not tb.estado_dia(c["id"], dia)["libre"]:
        return None, "la cuenta de TikTok «%s» ya tiene su publicación del %s (solo se permite una por día)" % (c["nombre"], dia)
    tt_dias.add((c["id"], dia))
    return {"cuenta_id": c["id"], "cuenta": c["nombre"], "mode": mode, "scheduled_at": when,
            "caption": yt._clean_text(t.get("caption") or t.get("description"), tb.CAPTION_MAX),
            "privacy": t.get("privacy") if t.get("privacy") in tb.PRIVACIES else tb.PRIVACIES[0],
            "reintentar": retry or dup_tt}, None


def _check_banco(conn, accounts, item, usados, problems):
    """Una historia del banco: la app sortea el clip (al azar, sin repetir dentro del plan ni usar uno ya
    programado). Devuelve el elemento del plan o None (y anota el problema)."""
    sp = _ctx.get("story_pool")
    nombre = str(item.get("pagina") or "")
    if not sp:
        problems.append("el banco de historias no está disponible en este servidor")
        return None
    acc = next((a for a in accounts if _norm(a["name"]) == _norm(nombre)), None)
    if not acc:
        problems.append("no reconocí la página «%s»" % nombre)
        return None
    if acc["id"] not in sp["page_ids"](conn):
        problems.append("«%s» no tiene banco de historias configurado" % acc["name"])
        return None
    f = item.get("facebook") or {}
    mode = f.get("mode") if f.get("mode") in ("now", "later") else "later"
    when = f.get("scheduled_at") if mode == "later" else None
    if mode == "later":
        try:
            datetime.fromisoformat(str(when))
        except (TypeError, ValueError):
            problems.append("la fecha de una historia de «%s» no es válida" % acc["name"])
            return None
    libres = [c for c in sp["available"](conn, acc["id"]) if c["id"] not in usados]
    if not libres:
        problems.append("el banco de historias de «%s» no tiene clips disponibles para todas las que pides" % acc["name"])
        return None
    clip = random.choice(libres)
    usados.add(clip["id"])
    return {"archivo": clip["file_name"], "pagina": acc["name"], "clave": _norm(acc["name"]), "redes": ["facebook"],
            "facebook": {"media_id": -clip["id"], "pool_id": clip["id"], "page_id": acc["id"], "banco": True,
                         "content_type": "historia", "story_media_type": "video", "mode": mode,
                         "scheduled_at": when, "colaborador": None, "description": ""}}


def _check_plan(raw):
    """Valida el plan contra el registro, Facebook y YouTube reales. Devuelve (plan, aviso)."""
    if not isinstance(raw, list) or not raw:
        return None, None
    if len(raw) > MAX_ITEMS:
        return None, ("⚠ Cancelé el plan: trae %d elementos y el máximo es %d. No se publicó nada. "
                      "Pídelo por partes." % (len(raw), MAX_ITEMS))
    _ctx["scan_library"]()
    _asegurar_codigos()
    accounts = _ctx["load_accounts"]()
    conn = _ctx["get_db"]()
    left = max(0, yt.DAILY_UPLOADS - yt._uploads_today(conn))
    problems, out, seen = [], [], set()
    usados_banco = set()
    yt_needed = 0
    avisos = []  # videos que ya figuraban publicados o programados: se avisa, el plan sigue y se suben igual
    tt_dias = set()  # (cuenta TikTok, dia) ya usados dentro de este plan: solo una publicacion por dia
    for item in raw[:MAX_ITEMS]:
        if not isinstance(item, dict):
            problems.append("un elemento del plan no es válido")
            continue
        if item.get("banco"):
            ok_b = _check_banco(conn, accounts, item, usados_banco, problems)
            if ok_b:
                out.append(ok_b)
            continue
        ck, vc = _por_codigo(item.get("codigo"))
        if vc:
            clave, cp = ck, dict(_paginas()).get(ck)  # el codigo manda sobre el nombre de pagina
        else:
            clave, cp = _clave_de_pagina(item.get("pagina"))
        if not clave:
            problems.append("no reconocí la página «%s»" % (item.get("pagina") or ""))
            continue
        archivo = str(item.get("archivo") or "").replace("\\", "/").split("/")[-1]
        if item.get("codigo") and not vc and not archivo:
            problems.append("no existe el código «%s»" % item.get("codigo"))
            continue
        vid = vc or next((v for v in _videos(clave) if _nombre_arch(v.get("archivo")) == _nombre_arch(archivo)), None)
        if not vid:
            otras = [cp2.get("nombre", c2) for c2, cp2 in _paginas() if c2 != clave and any(
                _nombre_arch(v.get("archivo")) == _nombre_arch(archivo) for v in _videos(c2))]
            if otras:
                problems.append("«%s» está en la carpeta de %s, no en la de %s" % (archivo, ", ".join(otras), cp.get("nombre", clave)))
            else:
                problems.append("«%s» no está en la carpeta de %s en Drive (puede que ya se haya movido a YA PUBLICADOS o que el nombre no coincida)" % (archivo, cp.get("nombre", clave)))
            continue
        archivo = vid["archivo"]
        if (clave, archivo) in seen:
            continue
        seen.add((clave, archivo))
        redes = [r for r in (item.get("redes") or []) if r in ("facebook", "youtube", "tiktok")]
        redes = list(dict.fromkeys(redes))
        if not redes:
            problems.append("«%s» no tiene redes" % archivo)
            continue
        ok = {"archivo": archivo, "pagina": cp.get("nombre", clave), "clave": clave, "redes": redes}
        forzar = bool(item.get("reintentar"))  # el usuario pidio repetirlo: su palabra manda sobre el registro

        if "facebook" in redes:
            f = item.get("facebook") or {}
            acc = next((a for a in accounts if _norm(a["name"]) in (_norm(clave), _norm(cp.get("nombre", "")))), None)
            row = conn.execute("SELECT id, status, scheduled_at FROM media_library WHERE page_id=? AND file_name=?",
                               (acc["id"], archivo)).fetchone() if acc else None
            mode = f.get("mode") if f.get("mode") in ("now", "later") else "later"
            when = f.get("scheduled_at") if mode == "later" else None
            if cp.get("facebook") != "activa" or not acc:
                problems.append("%s no tiene Facebook activo" % cp.get("nombre", clave))
                continue
            if not row:
                problems.append("«%s» no está en la biblioteca de Facebook de %s" % (archivo, cp.get("nombre", clave)))
                continue
            forzar_fb = bool(forzar or f.get("reintentar"))
            if row["status"] not in ("pendiente", "fallido"):
                if row["status"] == "programado":  # siempre se avisa: esa programacion se reemplaza
                    avisos.append("«%s» ya estaba programado en Facebook%s: esa programación se cancela y se reemplaza con lo de este plan"
                                  % (archivo, " para " + _hora_txt(row["scheduled_at"]) if row["scheduled_at"] else ""))
                elif not forzar_fb:  # no dijo que lo repitiera: solo se avisa, igual se sube
                    avisos.append("«%s» ya estaba publicado en Facebook: se vuelve a subir" % archivo)
                forzar_fb = True  # su palabra manda sobre el registro: se reemplaza o se repone y se sube
            if mode == "later":
                try:
                    datetime.fromisoformat(str(when))
                except (TypeError, ValueError):
                    problems.append("la fecha de Facebook de «%s» no es válida" % archivo)
                    continue
            ct = "historia" if f.get("content_type") == "historia" else "video"
            smt = None
            if ct == "historia":
                if redes != ["facebook"]:
                    problems.append("«%s» es una historia: solo va en Facebook, sin YouTube ni TikTok" % archivo)
                    continue
                es_video = archivo.lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"))
                smt = "video" if es_video else "foto"
            colab = str(f.get("colaborador") or "").strip() or None
            if colab and ct != "video":
                problems.append("«%s»: solo los videos (Reels) admiten página colaboradora" % archivo)
                continue
            ok["facebook"] = {"media_id": row["id"], "content_type": ct, "story_media_type": smt, "mode": mode,
                              "scheduled_at": when, "colaborador": colab, "reintentar": forzar_fb,
                              "description": "" if ct == "historia" else str(f.get("description") or "").strip()}

        if "youtube" in redes:
            y = item.get("youtube") or {}
            ch = _canal_de(clave)
            if cp.get("youtube") != "activa" or not ch:
                problems.append("%s no tiene canal de YouTube conectado" % cp.get("nombre", clave))
                continue
            if not ch["refresh_token"]:
                problems.append("el canal «%s» necesita reconectarse" % ch["title"])
                continue
            _d, files = yt._pending_files(ch["channel_id"])
            p = next((x for x in files if x["file_name"].lower() == archivo.lower()), None)
            if not p:
                problems.append("«%s» no está en la carpeta del canal «%s»" % (archivo, ch["title"]))
                continue
            prog_q = _yt_programados(ch["channel_id"], archivo)
            if prog_q or ((vid or {}).get("youtube") or {}).get("estado") == "programado":
                avisos.append("«%s» ya estaba programado en YouTube%s: esa programación se cancela y se reemplaza con lo de este plan"
                              % (archivo, " para " + _hora_txt(prog_q[0][1]) if prog_q else ""))
            elif p["sent_count"] and not (forzar or y.get("reintentar")):
                avisos.append("«%s» ya estaba subido en YouTube: se vuelve a subir" % archivo)
            yt_when = None
            # Si Facebook va programado y Gema no puso hora en YouTube, YouTube usa la misma hora:
            # asi nunca se publica directo por un olvido.
            hora_yt = y.get("scheduled_at")
            fb_plan = item.get("facebook") or {}
            if not hora_yt and "facebook" in redes and fb_plan.get("mode") != "now" and fb_plan.get("scheduled_at"):
                hora_yt = fb_plan.get("scheduled_at")
            if hora_yt:
                try:
                    yt_when = datetime.fromisoformat(str(hora_yt)).strftime("%Y-%m-%dT%H:%M:%S")
                except (TypeError, ValueError):
                    problems.append("la hora de YouTube de «%s» no es válida" % archivo)
                    continue
                if yt_when <= (reloj.ahora_local() + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S"):
                    problems.append("la hora de YouTube de «%s» ya pasó o es demasiado cercana" % archivo)
                    continue
            if not yt_when:
                yt_needed += 1  # se sube y publica al confirmar; lo programado gasta cuota el dia que sale
            ok["youtube"] = {"channel_id": ch["channel_id"], "canal": ch["title"],
                             "title": yt._clean_text(y.get("titulo"), 100) or yt._clean_text(p["file_name"].rsplit(".", 1)[0], 100),
                             "description": yt._clean_text(y.get("description"), 4900),
                             "privacy": "public" if yt_when else (y.get("privacidad") if y.get("privacidad") in PRIVACIES else "public"),
                             "tags": yt._clean_tags(y.get("tags")), "scheduled_at": yt_when}
        if "tiktok" in redes:
            t_in = item.get("tiktok")
            if forzar:
                t_in = dict(t_in if isinstance(t_in, dict) else {}, reintentar=True)
            tk, err_tt = _check_tiktok(clave, archivo, vid, t_in, tt_dias, avisos)
            if err_tt:
                problems.append(err_tt)
                continue
            if tk:
                ok["tiktok"] = tk
            else:  # manual: Gema igual redacta la descripcion para que el usuario la pegue al subirlo
                t0 = item.get("tiktok")
                cap = yt._clean_text((t0.get("caption") or t0.get("description")) if isinstance(t0, dict) else "", 2200)
                if cap:
                    ok["tiktok_manual"] = {"caption": cap}
        out.append(ok)
    conn.close()
    if problems:
        return None, ("⚠ Cancelé el plan porque no cuadra: " + "; ".join(problems)
                      + ". No se publicó nada. Dime de nuevo qué videos y en qué redes.")
    note = None
    if yt_needed > left:
        note = ("⚠ Hoy solo caben %d subida(s) más en la cuota de YouTube; quité YouTube de los últimos del plan." % left
                if left else "⚠ Hoy ya no quedan subidas en la cuota de YouTube; quité YouTube del plan.")
        used = 0
        for it in out:
            if "youtube" in it["redes"]:
                if used < left:
                    used += 1
                else:
                    it["redes"].remove("youtube")
                    it.pop("youtube", None)
    out = [it for it in out if it["redes"]]
    if avisos:
        txt = ("ℹ Ojo, por si no lo habías notado: " + "; ".join(avisos)
               + ". El plan sigue: si lo apruebas, se hace así.")
        note = (note + "\n" + txt) if note else txt
    return (out or None), note


def _display(plan):
    """Lo que ve el usuario en la tarjeta del plan (sin ids internos)."""
    out = []
    for it in plan:
        d = {"archivo": it["archivo"], "pagina": it["pagina"], "clave": it["clave"], "redes": it["redes"]}
        if "facebook" in it:
            f = it["facebook"]
            d["facebook"] = {"mode": f["mode"], "scheduled_at": f["scheduled_at"], "description": f["description"],
                             "content_type": f.get("content_type", "video"), "colaborador": f.get("colaborador")}
        if "youtube" in it:
            y = it["youtube"]
            d["youtube"] = {"canal": y["canal"], "titulo": y["title"], "description": y["description"], "privacidad": y["privacy"],
                        "scheduled_at": y.get("scheduled_at")}
        if "tiktok" in it:
            t = it["tiktok"]
            d["tiktok"] = {"cuenta": t["cuenta"], "mode": t["mode"], "scheduled_at": t["scheduled_at"],
                           "caption": t["caption"], "reintentar": bool(t.get("reintentar"))}
        out.append(d)
    return out


# ---------------------------------------------------------------- cancelar programados
MAX_CANCEL = 100
_cancels = {}


def _a_local(s):
    try:
        d = datetime.fromisoformat(str(s).strip())
    except (TypeError, ValueError):
        return None
    if d.tzinfo:
        d = reloj.a_local(d)
    return d


def _dia(v):
    """YYYY-MM-DD -> date. None si viene vacio; ValueError si esta mal escrito."""
    if not v or str(v).strip().lower() in ("null", "none"):
        return None
    return datetime.strptime(str(v).strip()[:10], "%Y-%m-%d").date()


def _check_cancel(raw):
    """Calcula, desde la base (no desde lo que diga Gema), que programados entran en la cancelacion.
    Devuelve (items, aviso). NO cancela nada: eso solo pasa cuando el usuario confirma."""
    if not isinstance(raw, dict):
        return None, "⚠ No entendí qué cancelar. No cancelé nada; dime qué página, fechas o videos."
    if not _ctx.get("cancel_library_item"):
        return None, "⚠ Cancelar programados no está disponible en este servidor."
    if raw.get("historias") is True:
        return _check_cancel_historias(raw)
    clave_f = None
    if raw.get("pagina") and str(raw["pagina"]).strip().lower() not in ("null", "none"):
        clave_f, _cp = _clave_de_pagina(raw["pagina"])
        if not clave_f:
            return None, "⚠ No reconocí la página «%s». No cancelé nada." % raw["pagina"]
    try:
        desde, hasta = _dia(raw.get("desde")), _dia(raw.get("hasta"))
    except ValueError:
        return None, "⚠ No entendí las fechas. No cancelé nada; dímelas de nuevo (por ejemplo, del 14 al 16 de octubre)."
    if desde and hasta and desde > hasta:
        return None, "⚠ La fecha «desde» es posterior a «hasta». No cancelé nada."
    redes = [r for r in (raw.get("redes") or []) if r in ("facebook", "youtube")] or ["facebook", "youtube"]
    archivos, solo_en = set(), {}
    for a in (raw.get("archivos") or []):
        if not a:
            continue
        ck, vc = _por_codigo(a)  # un codigo (CE-014) manda sobre el nombre
        if vc:
            n = _nombre_arch(vc.get("archivo"))
            archivos.add(n)
            solo_en[n] = ck
        else:
            archivos.add(_nombre_arch(str(a).replace("\\", "/").split("/")[-1]))

    def pasa(clave, archivo, cuando):
        if clave_f and clave != clave_f:
            return False
        if archivos and _nombre_arch(archivo) not in archivos:
            return False
        if solo_en.get(_nombre_arch(archivo), clave) != clave:
            return False
        if desde or hasta:
            d = _a_local(cuando)
            if not d or (desde and d.date() < desde) or (hasta and d.date() > hasta):
                return False
        return True

    def cuando_txt(c):
        d = _a_local(c)
        return d.strftime("%Y-%m-%dT%H:%M") if d else ""

    paginas = _paginas()
    clave_de_cuenta = {}
    for a in _ctx["load_accounts"]():
        for k, cp in paginas:
            if _norm(a["name"]) in (_norm(k), _norm(cp.get("nombre", ""))):
                clave_de_cuenta[a["id"]] = (k, cp.get("nombre", k))
                break
    items = []
    if "facebook" in redes:
        conn = _ctx["get_db"]()
        rows = conn.execute("SELECT id, page_id, file_name, scheduled_at FROM media_library "
                            "WHERE status='programado' AND content_type IN ('video','imagen') "
                            "ORDER BY scheduled_at").fetchall()
        conn.close()
        for r in rows:
            pk = clave_de_cuenta.get(r["page_id"])
            if pk and pasa(pk[0], r["file_name"], r["scheduled_at"]):
                items.append({"red": "facebook", "media_id": r["id"], "clave": pk[0], "pagina": pk[1],
                              "archivo": r["file_name"], "cuando": cuando_txt(r["scheduled_at"])})
    en_cola = set()
    if "youtube" in redes:
        conn = _ctx["get_db"]()
        rows = conn.execute("SELECT id, due, payload FROM super_yt_queue WHERE status='programado' ORDER BY due").fetchall()
        conn.close()
        for r in rows:
            try:
                p = json.loads(r["payload"])
            except ValueError:
                continue
            en_cola.add((p.get("clave"), (p.get("archivo") or "").lower()))
            if pasa(p.get("clave"), p.get("archivo"), r["due"]):
                items.append({"red": "youtube", "queue_id": r["id"], "clave": p.get("clave"),
                              "pagina": p.get("pagina") or p.get("clave"), "archivo": p.get("archivo"),
                              "cuando": cuando_txt(r["due"])})
    # Videos que YouTube ya recibio con hora de publicacion: no hay forma de quitarlos desde la app.
    fuera = []
    if "youtube" in redes:
        for k, _cp in paginas:
            if clave_f and k != clave_f:
                continue
            for v in _videos(k):
                y = v.get("youtube") or {}
                if (y.get("estado") == "programado" and (k, (v.get("archivo") or "").lower()) not in en_cola
                        and pasa(k, v.get("archivo"), y.get("fecha"))):
                    fuera.append(v.get("archivo"))
    notas = []
    if len(items) > MAX_CANCEL:
        items = items[:MAX_CANCEL]
        notas.append("Solo cancelo %d a la vez; cuando termine, pídeme el resto." % MAX_CANCEL)
    if fuera:
        notas.append("⚠ %d video(s) ya están en YouTube con hora de publicación (%s) y eso no se quita desde aquí: "
                     "bórralos en YouTube Studio." % (len(fuera), ", ".join(fuera[:5]) + ("…" if len(fuera) > 5 else "")))
    if not items:
        # Diagnostico: el registro (calendario) puede decir 'programado' aunque la base no lo tenga.
        try:
            conn = _ctx["get_db"]()
            filas = conn.execute("SELECT page_id, status, schedule_kind, COUNT(*) AS n FROM media_library "
                                 "GROUP BY page_id, status, schedule_kind").fetchall()
            conn.close()
            base_txt = []
            for r in filas:
                pk = clave_de_cuenta.get(r["page_id"])
                if r["status"] in ("programado", "publicado") and pk and (not clave_f or pk[0] == clave_f):
                    base_txt.append("%s: %d %s%s" % (pk[1], r["n"], r["status"],
                                                      " (%s)" % r["schedule_kind"] if r["schedule_kind"] else ""))
            reg_txt = []
            for k, cp in paginas:
                if clave_f and k != clave_f:
                    continue
                prog = [v for v in _videos(k) if (v.get("facebook") or {}).get("estado") == "programado"]
                if prog:
                    con_id = sum(1 for v in prog if (v.get("facebook") or {}).get("post_id"))
                    reg_txt.append("%s: %d programado(s) en el calendario, %d con id de Facebook"
                                   % (cp.get("nombre", k), len(prog), con_id))
            diag = ("Diagnóstico -> base de datos: %s | calendario/registro: %s."
                    % ("; ".join(base_txt) or "ningún programado", "; ".join(reg_txt) or "ningún programado"))
        except Exception as exc:  # noqa: BLE001
            diag = "Diagnóstico no disponible (%s)." % exc
        return None, " ".join(["No encontré nada programado que coincida con eso."] + notas + [diag])
    return items, (" ".join(notas) or None)


def _check_cancel_historias(raw):
    """Historias programadas (solo Facebook, las sube esta app a su hora). Se resuelve la pagina por cuenta, porque
    las paginas con biblioteca propia (como Eter) no estan en el registro de videos. Devuelve (items, aviso)."""
    cuentas = list(_ctx["load_accounts"]())
    acc_f = None
    if raw.get("pagina") and str(raw["pagina"]).strip().lower() not in ("null", "none"):
        acc_f = next((a for a in cuentas if _norm(a["name"]) == _norm(raw["pagina"])), None)
        if not acc_f:
            return None, "⚠ No reconocí la página «%s». No cancelé nada." % raw["pagina"]
    try:
        desde, hasta = _dia(raw.get("desde")), _dia(raw.get("hasta"))
    except ValueError:
        return None, "⚠ No entendí las fechas. No cancelé nada; dímelas de nuevo (por ejemplo, del 14 al 16 de octubre)."
    if desde and hasta and desde > hasta:
        return None, "⚠ La fecha «desde» es posterior a «hasta». No cancelé nada."
    nombres = {_nombre_arch(str(a).replace("\\", "/").split("/")[-1]) for a in (raw.get("archivos") or []) if a}
    nombre_de = {a["id"]: a["name"] for a in cuentas}
    conn = _ctx["get_db"]()
    try:
        rows = conn.execute("SELECT id, page_id, file_name, scheduled_at FROM media_library "
                            "WHERE status='programado' AND content_type='historia' ORDER BY scheduled_at").fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        if r["page_id"] not in nombre_de or (acc_f and r["page_id"] != acc_f["id"]):
            continue
        if nombres and _nombre_arch(r["file_name"]) not in nombres:
            continue
        d = _a_local(r["scheduled_at"])
        if (desde or hasta) and (not d or (desde and d.date() < desde) or (hasta and d.date() > hasta)):
            continue
        items.append({"red": "facebook", "tipo": "historia", "media_id": r["id"], "clave": r["page_id"],
                      "pagina": nombre_de[r["page_id"]], "archivo": r["file_name"],
                      "cuando": d.strftime("%Y-%m-%dT%H:%M") if d else ""})
    notas = []
    if len(items) > MAX_CANCEL:
        items = items[:MAX_CANCEL]
        notas.append("Solo cancelo %d a la vez; cuando termine, pídeme el resto." % MAX_CANCEL)
    if not items:
        return None, "No encontré historias programadas que coincidan con eso."
    return items, (" ".join(notas) or None)


def _display_cancel(items):
    return [{"archivo": i["archivo"], "pagina": i["pagina"], "clave": i["clave"], "red": i["red"],
             "cuando": i["cuando"], "tipo": i.get("tipo") or "video"} for i in items]


def _cancel_yt_row(rid):
    """Cancela una subida de YouTube todavia 'programado' en nuestra cola. Devuelve (ok, mensaje)."""
    conn = _ctx["get_db"]()
    try:
        row = conn.execute("SELECT * FROM super_yt_queue WHERE id=? AND status='programado'", (rid,)).fetchone()
        if not row:
            return False, "Esa subida ya no está programada (se subió, falló o se canceló)."
        cur = conn.execute("UPDATE super_yt_queue SET status='cancelado', message='Cancelado por el usuario.' "
                           "WHERE id=? AND status='programado'", (rid,))
        conn.commit()
        if not cur.rowcount:
            return False, "Cambió de estado mientras la cancelaba (quizá ya empezó a subirse)."
    finally:
        conn.close()
    p = json.loads(row["payload"])
    try:
        reg.marcar(p["clave"], "youtube", "pendiente", archivo=p["archivo"])
    except Exception:  # noqa: BLE001
        pass
    return True, "Cancelado; el video vuelve a pendiente."



def _yt_programados(channel_id, archivo):
    """Subidas de YouTube de este video que siguen programadas en la cola local: [(id, due)]."""
    out = []
    conn = _ctx["get_db"]()
    try:
        for r in conn.execute("SELECT id, due, payload FROM super_yt_queue WHERE status='programado'").fetchall():
            try:
                p = json.loads(r["payload"])
            except (TypeError, ValueError):
                continue
            if p.get("channel_id") == channel_id and str(p.get("archivo") or "").lower() == str(archivo).lower():
                out.append((r["id"], r["due"]))
    finally:
        conn.close()
    return out


# ---------------------------------------------------------------- marcar como ya publicado (a mano, sin tocar la red)
MAX_MARK = 50


def _check_mark(raw):
    """Calcula, desde la base y el registro (no desde lo que diga Gema), que videos se marcarian como ya publicados.
    Devuelve (items, aviso). NO marca nada: eso solo pasa cuando el usuario confirma con el boton."""
    if not isinstance(raw, dict):
        return None, "⚠ No entendí qué marcar. No marqué nada; dime la página, la red y los videos."
    red = str(raw.get("red") or "").strip().lower()
    if red not in ("facebook", "tiktok"):
        return None, ("⚠ A mano solo puedo marcar como publicados los de Facebook y TikTok. No marqué nada; "
                      "dime en cuál de las dos.")
    if red == "facebook" and not _ctx.get("mark_published"):
        return None, "⚠ Marcar como publicado en Facebook no está disponible en este servidor."
    clave_f = None
    if raw.get("pagina") and str(raw["pagina"]).strip().lower() not in ("null", "none"):
        clave_f, _cp = _clave_de_pagina(raw["pagina"])
        if not clave_f:
            return None, "⚠ No reconocí la página «%s». No marqué nada." % raw["pagina"]
    todos = raw.get("todos_pendientes") is True
    nombres = [a for a in (raw.get("archivos") or []) if a]
    if not nombres and not (todos and clave_f):
        return None, ("⚠ No sé qué videos marcar. No marqué nada; dime los códigos (por ejemplo CE-014) o "
                      "«todos los pendientes de <página>».")
    nombre_de = {k: cp.get("nombre", k) for k, cp in _paginas()}
    notas, cand = [], []  # cand: (clave, nombre normalizado del archivo, archivo)
    if nombres:
        for a in nombres:
            ck, vc = _por_codigo(a)  # un codigo (CE-014) manda sobre el nombre
            if vc:
                if clave_f and ck != clave_f:
                    notas.append("«%s» es de otra página; lo dejé fuera." % a)
                    continue
                cand.append((ck, _nombre_arch(vc.get("archivo")), vc.get("archivo")))
                continue
            if not clave_f:
                notas.append("«%s» no tiene código y no dijiste de qué página es; no lo encontré." % a)
                continue
            n = _nombre_arch(str(a).replace("\\", "/").split("/")[-1])
            vv = next((v for v in _videos(clave_f) if _nombre_arch(v.get("archivo")) == n), None)
            if vv:
                cand.append((clave_f, n, vv.get("archivo")))
            else:
                notas.append("No encontré «%s» en esa página." % a)
    items = []
    if red == "tiktok":
        if not nombres:
            cand = [(clave_f, _nombre_arch(v.get("archivo")), v.get("archivo")) for v in _videos(clave_f)]
        vistos = set()
        for ck, n, archivo in cand:
            if (ck, n) in vistos:
                continue
            vistos.add((ck, n))
            v = next((x for x in _videos(ck) if _nombre_arch(x.get("archivo")) == n), None)
            if not v:
                continue
            if ((v.get("tiktok") or {}).get("estado")) in ("publicado", "manual"):
                if nombres:
                    notas.append("«%s» ya figura como publicado en TikTok." % archivo)
                continue
            items.append({"red": "tiktok", "clave": ck, "pagina": nombre_de.get(ck, ck), "archivo": v.get("archivo")})
    else:
        paginas = _paginas()
        cuentas = {}  # id de cuenta de Facebook -> clave de pagina
        for a in _ctx["load_accounts"]():
            for k, cp in paginas:
                if _norm(a["name"]) in (_norm(k), _norm(cp.get("nombre", ""))):
                    cuentas[a["id"]] = k
                    break
        claves = {c[0] for c in cand} | ({clave_f} if clave_f else set())
        wanted = {(c[0], c[1]) for c in cand}
        conn = _ctx["get_db"]()
        try:
            rows = conn.execute("SELECT id, page_id, file_name, status FROM media_library "
                                "WHERE status IN ('pendiente','fallido') AND content_type IN ('video','imagen') "
                                "ORDER BY id").fetchall()
        finally:
            conn.close()
        halladas = set()
        for r in rows:
            ck = cuentas.get(r["page_id"])
            if not ck or ck not in claves:
                continue
            n = _nombre_arch(r["file_name"])
            if nombres and (ck, n) not in wanted:
                continue
            halladas.add((ck, n))
            items.append({"red": "facebook", "media_id": r["id"], "clave": ck, "pagina": nombre_de.get(ck, ck),
                          "archivo": r["file_name"]})
        for ck, n, archivo in cand:
            if (ck, n) not in halladas:
                notas.append("«%s» no está pendiente en la biblioteca de Facebook (ya está programado o publicado, "
                             "o no se ha escaneado)." % archivo)
    if len(items) > MAX_MARK:
        items = items[:MAX_MARK]
        notas.append("Solo marco %d a la vez; cuando termine, pídeme el resto." % MAX_MARK)
    if not items:
        return None, " ".join(["No encontré nada pendiente que marcar con eso."] + notas)
    return items, (" ".join(notas) or None)


def _display_mark(items):
    return [{"archivo": i["archivo"], "pagina": i["pagina"], "clave": i["clave"], "red": i["red"]} for i in items]


def apply_mark_items(items):
    """Marca de verdad (sin llamar a ninguna red) una lista ya calculada por _check_mark. Devuelve el resumen."""
    fb_fn = _ctx.get("mark_published")
    resultados, ok_n = [], 0
    for it in items:
        try:
            if it["red"] == "facebook":
                data, code = fb_fn(it["media_id"])
                ok = bool(data.get("ok")) and code == 200
                msg = data.get("message") or ("Marcado como publicado en Facebook." if ok else "No se pudo marcar.")
            else:
                ruta = reg.marcar(it["clave"], "tiktok", "publicado", archivo=it["archivo"], via="manual (gema)")
                ok = bool(ruta)
                msg = "Marcado como publicado en TikTok." if ok else "No encontré ese video en el registro."
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, str(exc)
        ok_n += 1 if ok else 0
        resultados.append({"archivo": it["archivo"], "pagina": it["pagina"], "red": it["red"], "ok": ok, "message": msg})
    return {"ok": True, "marcados": ok_n, "fallidos": len(items) - ok_n, "resultados": resultados}


# ---------------------------------------------------------------- chat
PERSONALIDAD_MAX = 1500  # tope de caracteres: va en cada peticion a Gemini, asi el costo no se dispara


def _user_id():
    u = getattr(g, "user", None)
    try:
        return u["id"] if u else None
    except (KeyError, TypeError, IndexError):
        return None


def _personalidad_texto(uid=None):
    uid = uid if uid is not None else _user_id()
    if uid is None:
        return ""
    conn = _ctx["get_db"]()
    try:
        r = conn.execute("SELECT personalidad FROM user_gema_perfil WHERE user_id=?", (uid,)).fetchone()
    finally:
        conn.close()
    return ((r["personalidad"] if r else "") or "").strip()


def _personalidad_bloque():
    """Estilo y trato de ESTE usuario, al inicio del prompt. Sin configurar -> vacio: Gema se comporta como siempre."""
    t = _personalidad_texto()
    if not t:
        return ""
    return ("ESTILO Y TRATO CON ESTE USUARIO (solo cambia el tono; las reglas, formatos y verificaciones de abajo "
            "mandan siempre, y si algo falla o no sabes, dilo con claridad y sin culpar a terceros):\n"
            + t[:PERSONALIDAD_MAX] + "\n\n")


@bp.get("/api/super/perfil")
def super_perfil_get():
    return jsonify({"ok": True, "personalidad": _personalidad_texto(), "max": PERSONALIDAD_MAX})


@bp.put("/api/super/perfil")
def super_perfil_put():
    uid = _user_id()
    if uid is None:
        return jsonify({"ok": False, "message": "Inicia sesión para continuar."}), 401
    texto = str((request.get_json(force=True, silent=True) or {}).get("personalidad") or "").strip()
    if len(texto) > PERSONALIDAD_MAX:
        return jsonify({"ok": False, "message": "Máximo %d caracteres (va en cada mensaje a Gemini)." % PERSONALIDAD_MAX}), 400
    conn = _ctx["get_db"]()
    if texto:
        conn.execute("INSERT OR REPLACE INTO user_gema_perfil (user_id, personalidad, updated_at) VALUES (?, ?, ?)",
                     (uid, texto, reloj.ahora_local().strftime("%Y-%m-%dT%H:%M:%S")))
    else:
        conn.execute("DELETE FROM user_gema_perfil WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "personalidad": texto, "max": PERSONALIDAD_MAX})


def _history(limit=20):
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT role, content FROM super_chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


@bp.get("/api/super/history")
def super_history():
    return jsonify({"items": _history(40)})


@bp.post("/api/super/clear")
def super_clear():
    conn = _ctx["get_db"]()
    conn.execute("DELETE FROM super_chat")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


def parse_reply(text):
    """Separa lo que contesto Gemini en (texto para el usuario, plan o None, cancelacion o None).
    La marca de 'ya publicado' solo la maneja la nueva Gema (parse_reply_full); aqui se quita el bloque."""
    reply, plan, cancel, mark = parse_reply_full(text)
    if mark:
        reply = (reply + "\n\n(Para marcar videos como ya publicados usa la nueva Gema.)").strip()
    return reply, plan, cancel


def parse_reply_full(text):
    """Como parse_reply, pero devuelve tambien la marca: (texto, plan, cancelacion, marca), cada una o None."""
    reply, plan = text, None
    m = re.search(r"<SUPER_PLAN>(.*?)</SUPER_PLAN>", text, re.DOTALL)
    if m:
        reply = (text[:m.start()] + text[m.end():]).strip()
        try:
            plan, warning = _check_plan(json.loads(m.group(1).strip()))
            if warning:
                reply = (reply + "\n\n" + warning).strip()
        except json.JSONDecodeError:
            plan = None
    cancel = None
    mc = re.search(r"<SUPER_CANCEL>(.*?)</SUPER_CANCEL>", reply, re.DOTALL)
    if mc and not plan:
        reply = (reply[:mc.start()] + reply[mc.end():]).strip()
        try:
            cancel, warning = _check_cancel(json.loads(mc.group(1).strip()))
        except json.JSONDecodeError:
            cancel, warning = None, "\u26a0 No entend\u00ed qu\u00e9 cancelar. No cancel\u00e9 nada."
        if warning:
            reply = (reply + "\n\n" + warning).strip()
    elif mc:
        reply = (reply[:mc.start()] + reply[mc.end():]).strip()
    mark = None
    mm = re.search(r"<SUPER_MARK>(.*?)</SUPER_MARK>", reply, re.DOTALL)
    if mm:
        reply = (reply[:mm.start()] + reply[mm.end():]).strip()
        if not m and not mc:  # con un plan o una cancelacion en la misma respuesta, la marca se ignora
            try:
                mark, warning = _check_mark(json.loads(mm.group(1).strip()))
            except json.JSONDecodeError:
                mark, warning = None, "\u26a0 No entend\u00ed qu\u00e9 marcar. No marqu\u00e9 nada."
            if warning:
                reply = (reply + "\n\n" + warning).strip()
    return reply, plan, (cancel or None), (mark or None)


@bp.post("/api/super/chat")
def super_chat():
    message = ((request.get_json(force=True, silent=True) or {}).get("message") or "").strip()
    if not message:
        return jsonify({"ok": False, "message": "Mensaje vacío."}), 400
    prompt = _personalidad_bloque() + SUPER_PROMPT.replace("{context}", _context())
    text, error = _ctx["gemini"](prompt, message, history=_history(6))
    if error:
        return jsonify({"ok": False, "message": error}), 502
    reply, plan, cancel = parse_reply(text)
    plan_id = cancel_id = None
    if plan:
        plan_id = secrets.token_hex(6)
        _plans[plan_id] = plan
        if len(_plans) > 20:
            _plans.pop(next(iter(_plans)))
    if cancel:
        cancel_id = secrets.token_hex(6)
        _cancels[cancel_id] = cancel
        if len(_cancels) > 20:
            _cancels.pop(next(iter(_cancels)))
    conn = _ctx["get_db"]()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    conn.execute("INSERT INTO super_chat (role, content, created_at) VALUES ('user', ?, ?)", (message, now))
    conn.execute("INSERT INTO super_chat (role, content, created_at) VALUES ('model', ?, ?)", (reply, now))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "reply": reply, "plan_id": plan_id, "plan": _display(plan) if plan else None,
                    "cancel_id": cancel_id, "cancel": _display_cancel(cancel) if cancel else None})


def apply_cancel_items(items):
    """Cancela de verdad una lista ya calculada por _check_cancel. Devuelve el resumen (dict)."""
    cancel_fn = _ctx.get("cancel_library_item")
    resultados, ok_n = [], 0
    for it in items:
        try:
            if it["red"] == "facebook":
                data, code = cancel_fn(it["media_id"])
                ok, msg = bool(data.get("ok")) and code == 200, data.get("message") or ""
            else:
                ok, msg = _cancel_yt_row(it["queue_id"])
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, str(exc)
        ok_n += 1 if ok else 0
        resultados.append({"archivo": it["archivo"], "pagina": it["pagina"], "red": it["red"], "ok": ok, "message": msg})
    return {"ok": True, "cancelados": ok_n, "fallidos": len(items) - ok_n, "resultados": resultados}


@bp.post("/api/super/cancel-apply")
def super_cancel_apply():
    """Ejecuta una cancelacion que el usuario confirmo con el boton. Lo que se cancela es la lista calculada
    por la app en _check_cancel (no lo que diga Gema); aqui solo se re-valida cada item al momento de cancelar."""
    cid = (request.get_json(force=True, silent=True) or {}).get("cancel_id")
    items = _cancels.pop(cid, None)
    if not items:
        return jsonify({"error": "Esa cancelación ya no está disponible (se reinició la app o ya se ejecutó). "
                                 "Pídesela otra vez a Gema."}), 404
    return jsonify(apply_cancel_items(items))


# ---------------------------------------------------------------- pantalla Publicar (formulario, sin chat)
@bp.get("/api/super/library")
def super_library():
    """Paginas con sus videos, estado por red y que redes se pueden usar hoy (para la pantalla Publicar)."""
    accounts = _ctx["load_accounts"]()
    conn = _ctx["get_db"]()
    used = yt._uploads_today(conn)
    conn.close()
    pages = []
    for clave, cp in _paginas():
        nombre = cp.get("nombre", clave)
        acc = next((a for a in accounts if _norm(a["name"]) in (_norm(clave), _norm(nombre))), None)
        ch = _canal_de(clave)
        fb_ok = cp.get("facebook") == "activa" and bool(acc)
        yt_ok = cp.get("youtube") == "activa" and bool(ch) and bool(ch["refresh_token"])
        if fb_ok:
            fb_why = ""
        elif cp.get("facebook") != "activa":
            fb_why = "Facebook pendiente"
        else:
            fb_why = "sin pagina en el .env"
        if yt_ok:
            yt_why = ""
        elif not ch:
            yt_why = "sin canal de YouTube conectado"
        elif not ch["refresh_token"]:
            yt_why = "el canal necesita reconectarse"
        else:
            yt_why = "YouTube pendiente"
        videos = []
        for v in _videos(clave):
            videos.append({"archivo": v.get("archivo"), "titulo": v.get("titulo") or "",
                           "facebook": v.get("facebook") or {}, "youtube": v.get("youtube") or {},
                           "tiktok": v.get("tiktok") or {}})
        pages.append({"clave": clave, "nombre": nombre, "videos": videos,
                      "redes": {"facebook": {"ok": fb_ok, "motivo": fb_why},
                                "youtube": {"ok": yt_ok, "motivo": yt_why, "canal": ch["title"] if ch else None},
                                "tiktok": {"ok": True, "motivo": "manual"}}})
    return jsonify({"pages": pages, "youtube_left": max(0, yt.DAILY_UPLOADS - used), "youtube_daily": yt.DAILY_UPLOADS})


@bp.post("/api/super/plan")
def super_plan():
    """Arma un plan desde el formulario. Pasa por la misma validacion que el chat; no publica nada."""
    raw = (request.get_json(force=True, silent=True) or {}).get("items")
    try:
        plan, warning = _check_plan(raw)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": "No pude validar el plan: %s" % exc}), 500
    if not plan:
        return jsonify({"error": warning or "El plan quedo vacio."}), 400
    plan_id = secrets.token_hex(6)
    _plans[plan_id] = plan
    if len(_plans) > 20:
        _plans.pop(next(iter(_plans)))
    return jsonify({"plan_id": plan_id, "plan": _display(plan), "warning": warning})


# ---------------------------------------------------------------- subidas de YouTube programadas
_worker = {"started": False}


def _queue_add(it, y, when):
    payload = {"clave": it["clave"], "archivo": it["archivo"], "pagina": it["pagina"], "channel_id": y["channel_id"],
               "canal": y["canal"], "title": y["title"], "description": y["description"], "privacy": y["privacy"],
               "tags": y["tags"]}
    conn = _ctx["get_db"]()
    cur = conn.execute("INSERT INTO super_yt_queue (due, payload, status, message, url, created_at) VALUES (?,?,?,?,?,?)",
                       (when, json.dumps(payload, ensure_ascii=False), "programado", "", "", time.strftime("%Y-%m-%dT%H:%M:%S")))
    conn.commit()
    rid = cur.lastrowid
    conn.close()
    try:
        reg.marcar(it["clave"], "youtube", "programado", archivo=it["archivo"], fecha=when[:16], via="super gema (programado)")
    except Exception:  # noqa: BLE001
        pass
    return rid


def _queue_set(rid, **kw):
    conn = _ctx["get_db"]()
    conn.execute("UPDATE super_yt_queue SET %s WHERE id=?" % ", ".join("%s=?" % k for k in kw), list(kw.values()) + [rid])
    conn.commit()
    conn.close()


def _queue_fail(rid, p, msg):
    _queue_set(rid, status="error", message=str(msg)[:300])
    try:
        reg.marcar(p["clave"], "youtube", "fallido", archivo=p["archivo"], error=str(msg)[:200])
    except Exception:  # noqa: BLE001
        pass


def _queue_run(row):
    p = json.loads(row["payload"])
    _queue_set(row["id"], status="subiendo", message="Subiendo...")
    ytjob, _hid, err, _code = yt._start_upload(p["channel_id"], p["archivo"], p["title"], p["description"],
                                               p["privacy"], p["tags"])
    if err:
        _queue_fail(row["id"], p, err)
        return
    while True:
        time.sleep(3)
        j = yt._jobs.get(ytjob) or {}
        if j.get("status") == "listo":
            _queue_set(row["id"], status="listo", message="Subido.", url=j.get("url") or "")
            return
        if j.get("status") == "error":
            _queue_fail(row["id"], p, j.get("message") or "Falló la subida.")
            return


def _queue_tick():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT * FROM super_yt_queue WHERE status='programado' AND due<=? ORDER BY due",
                        (reloj.ahora_local().strftime("%Y-%m-%dT%H:%M:%S"),)).fetchall()
    conn.close()
    for row in rows:
        _queue_run(row)


def _queue_loop():
    while True:
        if not process_lock.is_holder():  # cola de YouTube: solo la instancia duena del candado
            time.sleep(20)
            continue
        try:
            _queue_tick()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(20)


def _start_worker():
    if not _worker["started"]:
        _worker["started"] = True
        threading.Thread(target=_queue_loop, daemon=True).start()


@bp.get("/api/super/yt-queue")
def yt_queue_list():
    conn = _ctx["get_db"]()
    rows = conn.execute("SELECT * FROM super_yt_queue ORDER BY due DESC LIMIT 100").fetchall()
    conn.close()
    out = []
    for r in rows:
        p = json.loads(r["payload"])
        out.append({"id": r["id"], "due": r["due"], "status": r["status"], "message": r["message"], "url": r["url"],
                    "archivo": p.get("archivo"), "pagina": p.get("pagina"), "titulo": p.get("title")})
    return jsonify({"items": out})


@bp.post("/api/super/yt-queue/cancel")
def yt_queue_cancel():
    rid = (request.get_json(force=True, silent=True) or {}).get("id")
    conn = _ctx["get_db"]()
    row = conn.execute("SELECT * FROM super_yt_queue WHERE id=? AND status='programado'", (rid,)).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Esa subida ya no está programada (se subió, falló o se canceló)."}), 404
    p = json.loads(row["payload"])
    _queue_set(row["id"], status="cancelado", message="Cancelado por el usuario.")
    try:
        reg.marcar(p["clave"], "youtube", "pendiente", archivo=p["archivo"])
    except Exception:  # noqa: BLE001
        pass
    return jsonify({"ok": True})


# ---------------------------------------------------------------- ejecutar el plan
def _run_tiktok(st, it):
    """Guarda (o publica ya) el video en TikTok por BulkPublish. La programación queda en la app, no en TikTok."""
    t = it["tiktok"]
    st.update(state="enviando", message="Enviando a TikTok...")
    try:
        tb = _tb()
        if not tb:
            st.update(state="error", message="El módulo de TikTok no está disponible.")
            return
        if t.get("reintentar"):  # si estaba programado, esa programacion se cancela y la nueva la reemplaza
            tb.cancelar_programadas(t["cuenta_id"], it["archivo"])
        _pid, err = tb.programar(t["cuenta_id"], it["archivo"], t["caption"], t["privacy"], t["scheduled_at"],
                                 forzar=bool(t.get("reintentar")))
    except Exception as exc:  # noqa: BLE001
        st.update(state="error", message=str(exc))
        return
    if err:
        st.update(state="error", message=err)
    elif t["scheduled_at"]:
        st.update(state="listo", progress=100, message="Programado en TikTok para %s (la app lo sube a esa hora y debe "
                  "estar en línea)." % str(t["scheduled_at"]).replace("T", " ")[:16])
    else:
        st.update(state="listo", progress=100, message="Enviado a TikTok: la app lo está subiendo. El resultado final "
                  "aparece en la lista de TikTok.")


def _reponer_facebook(media_id):
    """El usuario pidio subir un video que el registro da por PUBLICADO: vuelve a 'pendiente' para poder subirlo
    otra vez (su palabra manda sobre el registro). Lo PROGRAMADO no se repone aqui: _run lo cancela antes."""
    conn = _ctx["get_db"]()
    try:
        conn.execute("UPDATE media_library SET status='pendiente', scheduled_at=NULL, fb_post_id=NULL, "
                     "publication_id=NULL, schedule_kind=NULL, error_message=NULL WHERE id=? AND status='publicado'",
                     (media_id,))
        conn.commit()
    finally:
        conn.close()


def _run(jid, plan):
    job = _jobs[jid]
    toco_fb = False  # el paso anterior de Facebook habló de verdad con Facebook (publicó ya o programó dentro de Facebook)
    for st in job["steps"]:
        it = plan[st["item"]]
        if st["red"] == "tiktok":
            if it.get("tiktok"):
                _run_tiktok(st, it)
            continue
        st.update(state="enviando", message="Enviando...")
        huerfano = None  # registro de banco creado para este paso, por si algo truena antes de terminar
        try:
            if st["red"] == "facebook":
                if toco_fb:
                    time.sleep(_ctx["bulk_delay"])  # Facebook rechaza lotes pegados: solo se espera si el anterior sí le habló
                f = it["facebook"]
                media_id, creado = f["media_id"], False
                if f.get("banco"):
                    # Clip del banco: se crea un registro nuevo para ESTE uso; el clip original sigue disponible.
                    conn = _ctx["get_db"]()
                    try:
                        media_id, err = _ctx["story_pool"]["instantiate"](conn, f["pool_id"])
                    finally:
                        conn.close()
                    if err:
                        st.update(state="error", message=err)
                        continue
                    creado = True
                    huerfano = media_id
                if f.get("reintentar"):
                    conn = _ctx["get_db"]()
                    try:
                        r0 = conn.execute("SELECT status FROM media_library WHERE id=?", (media_id,)).fetchone()
                    finally:
                        conn.close()
                    if r0 and r0["status"] == "programado":
                        # Estaba programado: se cancela esa programacion (en Facebook si era nativa) y esta la reemplaza.
                        cancel_fn = _ctx.get("cancel_library_item")
                        data, code = cancel_fn(media_id) if cancel_fn else ({"ok": False, "message": "no disponible"}, 500)
                        if not (data.get("ok") and code == 200):
                            st.update(state="error", message="No pude cancelar la programación anterior, así que no lo subí "
                                      "(para no duplicarlo): %s" % (data.get("message") or ""))
                            continue
                    _reponer_facebook(media_id)
                result, _code = _ctx["schedule_library_item"](
                    media_id, f["content_type"], f.get("story_media_type"), f["description"], f["mode"],
                    f["scheduled_at"], collab_page_name=f.get("colaborador"))
                # Programacion propia ("local") no toca Facebook: no hace falta esperar antes del siguiente.
                # Publicar ya, programar dentro de Facebook o un fallo (no se sabe si llego) si cuentan.
                toco_fb = f["mode"] == "now" or result.get("schedule_kind") != "local"
                if creado and not result.get("ok"):
                    # Si ni siquiera llegó a intentarse, no dejamos un registro huérfano como "pendiente".
                    conn = _ctx["get_db"]()
                    try:
                        conn.execute("DELETE FROM media_library WHERE id=? AND status='pendiente'", (media_id,))
                        conn.commit()
                    finally:
                        conn.close()
                if result.get("ok"):
                    cuando = str(f["scheduled_at"]).replace("T", " ")[:16]
                    if f["mode"] == "now":
                        msg = "Publicado en Facebook."
                    elif result.get("schedule_kind") == "nativo":
                        msg = "Programado dentro de Facebook para %s." % cuando
                    else:  # programacion propia: la app lo sube a su hora y debe estar en linea
                        msg = "Programado en la app para %s (se publica a esa hora; la app debe estar en línea)." % cuando
                    st.update(state="listo", message=msg)
                else:
                    st.update(state="error", message=result.get("message") or "Facebook no lo aceptó.")
                try:
                    _ctx["sync_facebook_registro"]()
                except Exception:  # noqa: BLE001
                    pass
            else:
                y = it["youtube"]
                when = y.get("scheduled_at")
                bloqueado = None
                for rid, _due in _yt_programados(y["channel_id"], it["archivo"]):
                    # Ya estaba programado en la cola local: esa programacion se cancela y esta la reemplaza.
                    ok_c, msg_c = _cancel_yt_row(rid)
                    if not ok_c and msg_c.startswith("Cambió"):
                        bloqueado = msg_c
                if bloqueado:
                    st.update(state="error", message="No pude cancelar la programación anterior, así que no lo subí "
                              "(para no duplicarlo): %s" % bloqueado)
                    continue
                if when and when > reloj.ahora_local().strftime("%Y-%m-%dT%H:%M:%S"):
                    # Programado: queda guardado en la cola de la app y se sube y publica a esa hora.
                    _queue_add(it, y, when)
                    st.update(state="listo", progress=100,
                              message="Programado en YouTube para %s (se sube a esa hora)." % str(when).replace("T", " ")[:16])
                    continue
                ytjob, _hid, err, _code = yt._start_upload(
                    y["channel_id"], it["archivo"], y["title"], y["description"], y["privacy"], y["tags"], None)
                if err:
                    st.update(state="error", message=err)
                    continue
                while True:
                    time.sleep(2)
                    j = yt._jobs.get(ytjob) or {}
                    st.update(progress=j.get("progress", 0), message=j.get("message") or "Subiendo...")
                    if j.get("status") == "listo":
                        st.update(state="listo", url=j.get("url"), progress=100, message=j.get("message") or "")
                        break
                    if j.get("status") == "error":
                        st.update(state="error")
                        break
        except Exception as exc:  # noqa: BLE001
            st.update(state="error", message=str(exc))
            if huerfano:
                try:
                    conn = _ctx["get_db"]()
                    conn.execute("DELETE FROM media_library WHERE id=? AND status='pendiente'", (huerfano,))
                    conn.commit()
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
    job["done"] = True


@bp.get("/api/super/diagnostico-tiktok")
def super_diag_tiktok():
    """Que ve Gema de TikTok en cada pagina (para depurar 'no detecta la cuenta conectada')."""
    tb = _tb()
    out = {"modulo_tiktok": bool(tb), "cuentas": [], "paginas": []}
    if tb:
        conn = _ctx["get_db"]()
        try:
            out["cuentas"] = [{"id": r["id"], "clave": r["clave"], "nombre": r["nombre"], "usuario": r["usuario"],
                               "activa": r["activa"]} for r in conn.execute(
                "SELECT id, clave, nombre, usuario, activa FROM tiktok_bp_cuentas ORDER BY id").fetchall()]
        finally:
            conn.close()
    for k, cp in reg.cargar_paginas().items():
        out["paginas"].append({"clave": k, "nombre": cp.get("nombre"), "biblioteca": cp.get("biblioteca"),
                               "gema_la_ve": cp.get("biblioteca") != "propia", "tiktok": _tt_estado(k, cp)})
    return jsonify(out)


@bp.post("/api/super/apply")
def super_apply():
    pid = (request.get_json(force=True, silent=True) or {}).get("plan_id")
    plan = _plans.pop(pid, None)
    if not plan:
        return jsonify({"error": "Ese plan ya no está disponible (se reinició la app o ya se ejecutó). Pídeselo otra vez a Gema."}), 404
    steps = []
    for i, it in enumerate(plan):
        for red in it["redes"]:
            tt = red == "tiktok" and not it.get("tiktok")
            steps.append({"item": i, "archivo": it["archivo"], "pagina": it["pagina"], "clave": it["clave"], "red": red,
                          "state": "manual" if tt else "espera", "progress": 0, "url": None,
                          "message": mensaje_tiktok_manual(it) if tt else "En espera."})
    jid = secrets.token_hex(6)
    _jobs[jid] = {"steps": steps, "done": False}
    threading.Thread(target=_run, args=(jid, plan), daemon=True).start()
    return jsonify({"job_id": jid})


@bp.get("/api/super/jobs/<jid>")
def super_job(jid):
    j = _jobs.get(jid)
    if not j:
        return jsonify({"error": "Trabajo no encontrado"}), 404
    return jsonify(j)


@bp.post("/api/super/tiktok-done")
def super_tiktok_done():
    b = request.get_json(force=True, silent=True) or {}
    clave, archivo = b.get("clave"), b.get("archivo")
    if not clave or not archivo:
        return jsonify({"error": "Falta el video"}), 400
    ruta = reg.marcar(clave, "tiktok", "publicado", archivo=archivo, via="manual (super gema)")
    if not ruta:
        return jsonify({"error": "No encontré ese video en el registro"}), 404
    return jsonify({"ok": True})
