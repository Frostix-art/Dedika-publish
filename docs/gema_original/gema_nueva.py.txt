# -*- coding: utf-8 -*-
"""Nueva Gema (ventana tipo Gemini), Centro de Salud y trabajos en segundo plano.

Se apoya en super_gema.py (mismo cerebro, mismas reglas de plan y de cancelacion) pero guarda todo en la base:
conversaciones, notas permanentes, planes pendientes de confirmar y trabajos con sus pasos. Asi sobrevive a
reinicios de Railway. El MODO SIMULACION (DRY_RUN) esta APAGADO por defecto: confirmar un plan o una cancelacion actua de verdad.
Si el usuario lo enciende, confirmar solo valida y simula, sin tocar ninguna red.
"""
import json
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

import super_gema as sg

bp = Blueprint("gema_nueva", __name__)
_ctx = {}
_cache = {"tokens": (0.0, None), "refrescando": False}

SALUDO = ("Hola, soy **Gema**. Tengo presentes tus reglas de publicación y el estado de tus páginas. "
          "¿Qué planeamos hoy?")
PREFIJOS_NOTA = ("recuerda que ", "aprende que ", "siempre debes ")
ESTADO_SG = {"espera": "pending", "enviando": "publishing", "listo": "completed", "error": "error",
             "manual": "completed", "unconfirmed": "unconfirmed"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _db():
    return _ctx["get_db"]()


def init(app, get_db, gemini, load_accounts):
    _ctx.update(app=app, get_db=get_db, gemini=gemini, load_accounts=load_accounts)
    conn = get_db()
    ddl = [
        "CREATE TABLE IF NOT EXISTS gema_conversations (id TEXT PRIMARY KEY, title TEXT, created_at TEXT, updated_at TEXT)",
        "CREATE TABLE IF NOT EXISTS gema_messages (seq INTEGER PRIMARY KEY AUTOINCREMENT, mid TEXT, conv_id TEXT, "
        "role TEXT, text TEXT, extra TEXT, created_at TEXT)",
        "CREATE TABLE IF NOT EXISTS gema_notes (id TEXT PRIMARY KEY, text TEXT, created_at TEXT)",
        "CREATE TABLE IF NOT EXISTS gema_plans (plan_id TEXT PRIMARY KEY, kind TEXT, payload TEXT, "
        "created_at TEXT, used INTEGER DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS app_settings (k TEXT PRIMARY KEY, v TEXT)",
        "CREATE TABLE IF NOT EXISTS app_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, level TEXT, "
        "source TEXT, message TEXT)",
        "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, title TEXT, type TEXT, status TEXT, dry_run INTEGER, "
        "created_at TEXT, updated_at TEXT, plan_id TEXT)",
        "CREATE TABLE IF NOT EXISTS job_steps (seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, step_id TEXT, "
        "video_title TEXT, red TEXT, pagina TEXT, status TEXT, message TEXT, attempts INTEGER, error TEXT, item INTEGER)",
    ]
    for q in ddl:
        conn.execute(q)
    # Lo que quedo a medias al cerrar la app no se puede dar por bueno: se marca para que el usuario lo revise.
    aviso = "Se interrumpió al reiniciar la app. No sé si salió: revisa en la red antes de reintentar."
    conn.execute("UPDATE job_steps SET status='unconfirmed', message=?, error=NULL WHERE status IN "
                 "('pending','validating','publishing') AND job_id IN (SELECT id FROM jobs WHERE status='running')",
                 (aviso,))
    conn.execute("UPDATE jobs SET status='warning', updated_at=? WHERE status='running'", (_now(),))
    conn.commit()
    conn.close()
    app.register_blueprint(bp)


# ---------------------------------------------------------------- ajustes y eventos
def _setting(k, default=None):
    conn = _db()
    try:
        r = conn.execute("SELECT v FROM app_settings WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default
    finally:
        conn.close()


def _set_setting(k, v):
    conn = _db()
    conn.execute("INSERT OR REPLACE INTO app_settings (k, v) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()


def dry_run():
    """Modo simulacion: APAGADO por defecto (la app publica de verdad); solo se enciende si el usuario lo pide."""
    return _setting("dry_run", "0") == "1"


def _event(level, source, message):
    conn = _db()
    conn.execute("INSERT INTO app_events (ts, level, source, message) VALUES (?, ?, ?, ?)",
                 (_now(), level, source, message))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- conversaciones
def _msg_out(conn, r):
    extra = json.loads(r["extra"]) if r["extra"] else {}
    texto = r["text"]
    for clave in ("plan", "cancel", "mark"):
        card = extra.get(clave)
        if card:
            pid = card.get("plan_id") or card.get("cancel_id") or card.get("mark_id")
            usado = conn.execute("SELECT used FROM gema_plans WHERE plan_id=?", (pid,)).fetchone()
            if not usado or usado["used"]:  # ya se ejecuto (o ya no existe): no se vuelve a ofrecer el boton
                extra.pop(clave)
                texto += "\n\n_(Esta propuesta ya se ejecutó o ya no está disponible. Mira «Trabajos» para ver el resultado.)_"
    out = {"id": r["mid"], "role": r["role"], "text": texto, "created_at": r["created_at"]}
    out.update(extra)
    return out


def _conv_out(conn, c):
    rows = conn.execute("SELECT * FROM gema_messages WHERE conv_id=? ORDER BY seq", (c["id"],)).fetchall()
    return {"id": c["id"], "title": c["title"], "created_at": c["created_at"], "updated_at": c["updated_at"],
            "messages": [_msg_out(conn, r) for r in rows]}


def _add_msg(conn, cid, role, text, extra=None):
    mid = "m_" + secrets.token_hex(6)
    now = _now()
    conn.execute("INSERT INTO gema_messages (mid, conv_id, role, text, extra, created_at) VALUES (?,?,?,?,?,?)",
                 (mid, cid, role, text, json.dumps(extra, ensure_ascii=False) if extra else None, now))
    conn.execute("UPDATE gema_conversations SET updated_at=? WHERE id=?", (now, cid))
    return mid


@bp.get("/api/gema/conversations")
def conv_list():
    conn = _db()
    try:
        rows = conn.execute("SELECT * FROM gema_conversations ORDER BY updated_at DESC").fetchall()
        out = []
        for c in rows:
            n = conn.execute("SELECT COUNT(*) AS n FROM gema_messages WHERE conv_id=?", (c["id"],)).fetchone()["n"]
            out.append({"id": c["id"], "title": c["title"], "created_at": c["created_at"],
                        "updated_at": c["updated_at"], "message_count": n})
        return jsonify({"conversations": out, "current_id": out[0]["id"] if out else None})
    finally:
        conn.close()


@bp.post("/api/gema/conversations")
def conv_create():
    title = ((request.get_json(force=True, silent=True) or {}).get("title") or "Nueva conversación").strip()[:80]
    cid = "conv_" + secrets.token_hex(6)
    now = _now()
    conn = _db()
    try:
        conn.execute("INSERT INTO gema_conversations (id, title, created_at, updated_at) VALUES (?,?,?,?)",
                     (cid, title, now, now))
        _add_msg(conn, cid, "assistant", SALUDO)
        conn.commit()
        c = conn.execute("SELECT * FROM gema_conversations WHERE id=?", (cid,)).fetchone()
        return jsonify(_conv_out(conn, c))
    finally:
        conn.close()


@bp.get("/api/gema/conversations/<cid>")
def conv_get(cid):
    conn = _db()
    try:
        c = conn.execute("SELECT * FROM gema_conversations WHERE id=?", (cid,)).fetchone()
        if not c:
            return jsonify({"error": "Conversación no encontrada"}), 404
        return jsonify(_conv_out(conn, c))
    finally:
        conn.close()


@bp.delete("/api/gema/conversations/<cid>")
def conv_delete(cid):
    conn = _db()
    conn.execute("DELETE FROM gema_messages WHERE conv_id=?", (cid,))
    conn.execute("DELETE FROM gema_conversations WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@bp.post("/api/gema/conversations/<cid>/rename")
def conv_rename(cid):
    title = ((request.get_json(force=True, silent=True) or {}).get("title") or "").strip()[:80]
    if not title:
        return jsonify({"error": "El título no puede estar vacío."}), 400
    conn = _db()
    conn.execute("UPDATE gema_conversations SET title=? WHERE id=?", (title, cid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "title": title})


# ---------------------------------------------------------------- notas permanentes
def _notas():
    conn = _db()
    try:
        return [{"id": r["id"], "text": r["text"], "created_at": r["created_at"]}
                for r in conn.execute("SELECT * FROM gema_notes ORDER BY created_at DESC, id").fetchall()]
    finally:
        conn.close()


def _guardar_nota(texto):
    nota = {"id": "n_" + secrets.token_hex(5), "text": texto.strip()[:600], "created_at": _now()[:10]}
    conn = _db()
    conn.execute("INSERT INTO gema_notes (id, text, created_at) VALUES (?,?,?)",
                 (nota["id"], nota["text"], nota["created_at"]))
    conn.commit()
    conn.close()
    return nota


@bp.get("/api/gema/notes")
def notes_list():
    return jsonify(_notas())


@bp.post("/api/gema/notes")
def notes_create():
    texto = ((request.get_json(force=True, silent=True) or {}).get("text") or "").strip()
    if not texto:
        return jsonify({"error": "La nota está vacía."}), 400
    return jsonify(_guardar_nota(texto))


@bp.delete("/api/gema/notes/<nid>")
def notes_delete(nid):
    conn = _db()
    conn.execute("DELETE FROM gema_notes WHERE id=?", (nid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------------------------------------------------------------- planes y cancelaciones (formato de la tarjeta)
def _plan_a_pasos(plan):
    """Una tarjeta por red: cada video del plan de super_gema se abre en un paso por red."""
    pasos, mapa, n = [], {}, 0
    for i, it in enumerate(plan):
        for red in it["redes"]:
            n += 1
            sid = "st_%d" % n
            mapa[sid] = [i, red]
            st = {"id": sid, "red": red, "pagina": it["pagina"], "archivo": it["archivo"], "title": it["archivo"]}
            if red == "facebook":
                f = it["facebook"]
                st.update(description=f["description"], content_type=f.get("content_type"), mode=f["mode"],
                          scheduled_at=f["scheduled_at"] if f["mode"] != "now" else None,
                          collab_page_name=f.get("colaborador"), story_media_type=f.get("story_media_type"),
                          banco=bool(f.get("banco")))
            elif red == "youtube":
                y = it["youtube"]
                st.update(title=y["title"], description=y["description"], tags=y.get("tags"),
                          privacy=y["privacy"], scheduled_at=y.get("scheduled_at"))
            elif it.get("tiktok"):
                t = it["tiktok"]
                st.update(description=t["caption"], mode=t["mode"],
                          scheduled_at=t["scheduled_at"] if t["mode"] != "now" else None, tiktok_cuenta=t["cuenta"])
            else:
                st.update(manual_reminder=True)
                cap = (it.get("tiktok_manual") or {}).get("caption")
                if cap:
                    st.update(description=cap)
            pasos.append(st)
    return pasos, mapa


def _guardar_plan(pid, kind, payload):
    conn = _db()
    conn.execute("INSERT OR REPLACE INTO gema_plans (plan_id, kind, payload, created_at, used) VALUES (?,?,?,?,0)",
                 (pid, kind, json.dumps(payload, ensure_ascii=False, default=str), _now()))
    conn.commit()
    conn.close()


def _reclamar(pid, kind):
    """Toma el plan una sola vez (no se puede ejecutar dos veces). Devuelve su contenido o None."""
    conn = _db()
    try:
        row = conn.execute("SELECT payload FROM gema_plans WHERE plan_id=? AND kind=?", (pid, kind)).fetchone()
        if not row:
            return None
        cur = conn.execute("UPDATE gema_plans SET used=1 WHERE plan_id=? AND used=0", (pid,))
        conn.commit()
        return json.loads(row["payload"]) if cur.rowcount else None
    finally:
        conn.close()


def _liberar(pid):
    conn = _db()
    conn.execute("UPDATE gema_plans SET used=0 WHERE plan_id=?", (pid,))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- chat
def _historial(conn, cid, limite=6):
    rows = conn.execute("SELECT role, text FROM gema_messages WHERE conv_id=? ORDER BY seq DESC LIMIT ?",
                        (cid, limite)).fetchall()
    return [{"role": "user" if r["role"] == "user" else "model", "content": r["text"]} for r in reversed(rows)]


@bp.post("/api/gema/conversations/<cid>/message")
def conv_message(cid):
    texto = ((request.get_json(force=True, silent=True) or {}).get("message") or "").strip()
    if not texto:
        return jsonify({"error": "Mensaje vacío."}), 400
    conn = _db()
    try:
        c = conn.execute("SELECT * FROM gema_conversations WHERE id=?", (cid,)).fetchone()
        if not c:
            return jsonify({"error": "Conversación no encontrada"}), 404
        historial = _historial(conn, cid)
        _add_msg(conn, cid, "user", texto)
        total = conn.execute("SELECT COUNT(*) AS n FROM gema_messages WHERE conv_id=?", (cid,)).fetchone()["n"]
        if total == 2:  # saludo + primer mensaje: el titulo sale de lo que pidio
            conn.execute("UPDATE gema_conversations SET title=? WHERE id=?",
                         (texto[:36] + ("…" if len(texto) > 36 else ""), cid))
        conn.commit()

        extra, nota = {}, None
        bajo = texto.lower()
        if bajo.startswith(PREFIJOS_NOTA):
            limpio = texto
            for p in PREFIJOS_NOTA:
                if bajo.startswith(p):
                    limpio = texto[len(p):]
                    break
            nota = _guardar_nota(limpio)
            extra["note_learned"] = nota
            respuesta = ("Guardé esta regla en mi memoria permanente:\n\n> «%s»\n\n"
                         "La tendré en cuenta en todos los planes y sugerencias." % nota["text"])
        else:
            notas = _notas()
            bloque = ""
            if notas:
                bloque = "\n\nREGLAS PERMANENTES DEL USUARIO (cúmplelas siempre, salvo que pida lo contrario):\n" + \
                         "\n".join("- " + n["text"] for n in notas)
            prompt = sg._personalidad_bloque() + sg.SUPER_PROMPT.replace("{context}", sg._context() + bloque)
            salida, error = _ctx["gemini"](prompt, texto, history=historial)
            if error:
                return jsonify({"error": error}), 502
            respuesta, plan, cancel, mark = sg.parse_reply_full(salida)
            if plan:
                pid = "plan_" + secrets.token_hex(6)
                pasos, mapa = _plan_a_pasos(plan)
                _guardar_plan(pid, "plan", {"plan": plan, "map": mapa})
                extra["plan"] = {"plan_id": pid, "dry_run": dry_run(), "steps": pasos,
                                 "summary": "%d elemento(s) en %d publicación(es)" % (len(plan), len(pasos))}
            if cancel:
                cid_c = "canc_" + secrets.token_hex(6)
                _guardar_plan(cid_c, "cancel", {"items": cancel})
                extra["cancel"] = {
                    "cancel_id": cid_c,
                    "summary": "%d publicación(es) programada(s) que se quitarían del calendario" % len(cancel),
                    "items": [{"id": "canc_%d" % (k + 1), "title": it["archivo"], "red": it["red"] + (" · historia" if it.get("tipo") == "historia" else ""),
                               "pagina": it["pagina"], "scheduled_at": it["cuando"]} for k, it in enumerate(cancel)]}
            if mark:
                mid_m = "mark_" + secrets.token_hex(6)
                _guardar_plan(mid_m, "mark", {"items": mark})
                extra["mark"] = {
                    "mark_id": mid_m,
                    "summary": "%d video(s) que se marcarían como ya publicados (no se publica nada)" % len(mark),
                    "items": [{"id": "mark_%d" % (k + 1), "title": it["archivo"], "red": it["red"],
                               "pagina": it["pagina"]} for k, it in enumerate(mark)]}
        mid = _add_msg(conn, cid, "assistant", respuesta, extra or None)
        conn.commit()
        fila = conn.execute("SELECT * FROM gema_messages WHERE mid=?", (mid,)).fetchone()
        titulo = conn.execute("SELECT title FROM gema_conversations WHERE id=?", (cid,)).fetchone()["title"]
        return jsonify({"conversation_id": cid, "title": titulo, "message": _msg_out(conn, fila)})
    finally:
        conn.close()


# ---------------------------------------------------------------- trabajos (jobs) y sus pasos
def _job_out(conn, j):
    pasos = conn.execute("SELECT * FROM job_steps WHERE job_id=? ORDER BY seq", (j["id"],)).fetchall()
    return {"id": j["id"], "plan_id": j["plan_id"], "title": j["title"], "type": j["type"], "status": j["status"],
            "dry_run": bool(j["dry_run"]), "created_at": j["created_at"], "updated_at": j["updated_at"],
            "steps": [{"id": p["step_id"], "video_title": p["video_title"], "red": p["red"], "pagina": p["pagina"],
                       "status": p["status"], "message": p["message"], "attempts": p["attempts"],
                       "error": p["error"]} for p in pasos]}


@bp.get("/api/jobs")
def jobs_list():
    conn = _db()
    try:
        rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
        return jsonify([_job_out(conn, j) for j in rows])
    finally:
        conn.close()


@bp.get("/api/jobs/<jid>")
def jobs_get(jid):
    conn = _db()
    try:
        j = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not j:
            return jsonify({"error": "Trabajo no encontrado"}), 404
        return jsonify(_job_out(conn, j))
    finally:
        conn.close()


def _set_step(jid, step_id, **kw):
    cols = ", ".join("%s=?" % k for k in kw)  # las claves son fijas del codigo, nunca del usuario
    conn = _db()
    conn.execute("UPDATE job_steps SET %s WHERE job_id=? AND step_id=?" % cols, (*kw.values(), jid, step_id))
    conn.execute("UPDATE jobs SET updated_at=? WHERE id=?", (_now(), jid))
    conn.commit()
    conn.close()


def _cerrar_job(jid):
    """Calcula el estado del trabajo segun sus pasos y deja constancia en el registro."""
    conn = _db()
    try:
        est = [r["status"] for r in conn.execute("SELECT status FROM job_steps WHERE job_id=?", (jid,)).fetchall()]
        j = conn.execute("SELECT title, dry_run FROM jobs WHERE id=?", (jid,)).fetchone()
        if any(s in ("pending", "validating", "publishing") for s in est):
            nuevo = "running"
        elif any(s in ("error", "unconfirmed") for s in est):
            nuevo = "failed" if all(s == "error" for s in est) else "warning"
        else:
            nuevo = "completed"
        conn.execute("UPDATE jobs SET status=?, updated_at=? WHERE id=?", (nuevo, _now(), jid))
        conn.commit()
    finally:
        conn.close()
    if nuevo != "running":
        modo = " [simulación]" if j and j["dry_run"] else ""
        _event("info" if nuevo == "completed" else "warning", "Trabajos",
               "«%s»%s terminó como %s." % (j["title"] if j else jid, modo, nuevo))


def _validar(it, red):
    """Revision que si es real incluso en simulacion: que el video siga disponible."""
    if red == "facebook":
        f = it["facebook"]
        if f.get("banco"):
            sp = sg._ctx.get("story_pool")
            conn = _db()
            try:
                libres = {c["id"] for c in sp["available"](conn, f["page_id"])} if sp else set()
            finally:
                conn.close()
            if f["pool_id"] not in libres:
                return "Ese clip del banco ya no está disponible (se movió o ya está programado)."
            return None
        conn = _db()
        try:
            r = conn.execute("SELECT status FROM media_library WHERE id=?", (f["media_id"],)).fetchone()
        finally:
            conn.close()
        if not r or (r["status"] not in ("pendiente", "fallido") and not (f.get("reintentar") and r["status"] in ("publicado", "programado"))):
            return "Ese video ya no está pendiente en la biblioteca (¿ya se programó o publicó?)."
    if red == "tiktok" and it.get("tiktok"):
        t = it["tiktok"]
        tb = sg._tb()
        if not tb:
            return "El módulo de TikTok no está disponible."
        dia = str(t["scheduled_at"] or tb._iso(tb._now()))[:10]
        if not t.get("reintentar") and not tb.estado_dia(t["cuenta_id"], dia)["libre"]:
            return "La cuenta de TikTok «%s» ya tiene su publicación del %s (solo se permite una por día)." % (t["cuenta"], dia)
    return None


def _simular(jid, plan, filas):
    for r in filas:
        sid, red = r["step_id"], r["red"]
        if red == "tiktok" and not plan[r["item"]].get("tiktok"):
            _set_step(jid, sid, status="completed", error=None,
                      message="Recordatorio: este video lo subes tú a mano a TikTok.")
            continue
        _set_step(jid, sid, status="validating", message="Validando el video y el plan…")
        time.sleep(0.7)
        problema = _validar(plan[r["item"]], red)
        if problema:
            _set_step(jid, sid, status="error", message=problema, error=problema)
            continue
        _set_step(jid, sid, status="publishing", message="Simulando la llamada a %s (DRY_RUN)…" % red)
        time.sleep(0.7)
        _set_step(jid, sid, status="completed", error=None,
                  message="Validado [simulación DRY_RUN]. No se publicó nada en las redes.")


def _ejecutar_real(jid, plan, filas):
    """Usa el mismo motor probado de super_gema (_run) y copia su avance a la base paso a paso."""
    pasos = []
    for r in filas:
        it = plan[r["item"]]
        tt = r["red"] == "tiktok" and not it.get("tiktok")
        pasos.append({"item": r["item"], "archivo": it["archivo"], "pagina": it["pagina"], "clave": it["clave"],
                      "red": r["red"], "state": "manual" if tt else "espera", "progress": 0, "url": None,
                      "message": sg.mensaje_tiktok_manual(it) if tt else "En espera."})
    sjid = secrets.token_hex(6)
    sg._jobs[sjid] = {"steps": pasos, "done": False}
    hilo = threading.Thread(target=sg._run, args=(sjid, plan), daemon=True)
    hilo.start()
    ultimo = [None] * len(pasos)
    try:
        while True:
            vivo = hilo.is_alive()
            for k, st in enumerate(pasos):
                estado = ESTADO_SG.get(st["state"], "pending")
                if not vivo and estado in ("pending", "publishing") and st["state"] != "manual":
                    st["state"] = "unconfirmed"
                    st["message"] = "Se perdió el seguimiento antes de terminar. No sé si salió: revisa en la red antes de reintentar."
                    estado = "unconfirmed"
                nuevo = (estado, st.get("message") or "")
                if nuevo != ultimo[k]:
                    ultimo[k] = nuevo
                    _set_step(jid, filas[k]["step_id"], status=estado, error=nuevo[1] if estado == "error" else None,
                              message=nuevo[1] or ("En cola de ejecución" if estado == "pending" else ""))
            if not vivo:
                break
            time.sleep(1)
    finally:
        sg._jobs.pop(sjid, None)


def _estado_paso(jid, step_id):
    conn = _db()
    try:
        r = conn.execute("SELECT status FROM job_steps WHERE job_id=? AND step_id=?", (jid, step_id)).fetchone()
        return r["status"] if r else None
    finally:
        conn.close()


def _correr(jid, plan, filas, simulacion):
    try:
        (_simular if simulacion else _ejecutar_real)(jid, plan, filas)
    except Exception as exc:  # noqa: BLE001
        for r in filas:
            if _estado_paso(jid, r["step_id"]) in ("completed", "error", "unconfirmed"):
                continue  # lo ya resuelto no se pisa con un fallo del seguimiento
            _set_step(jid, r["step_id"], status="unconfirmed", error=None,
                      message="Se perdió el seguimiento (%s). No sé si salió: revisa en la red antes de reintentar." % exc)
    _cerrar_job(jid)


def _aplicar_ediciones(plan, mapa, pasos_ui):
    """Pasa a los items internos lo que el usuario editó en la tarjeta (solo textos). Devuelve un error o None."""
    for st in pasos_ui or []:
        ref = mapa.get(st.get("id"))
        if not ref:
            continue
        it = plan[ref[0]]
        desc, titulo = st.get("description"), st.get("title")
        if ref[1] == "facebook" and isinstance(desc, str):
            it["facebook"]["description"] = desc.strip()
        elif ref[1] == "youtube":
            if isinstance(titulo, str) and titulo.strip():
                if len(titulo.strip()) > 100:
                    return "El título de YouTube no puede pasar de 100 caracteres."
                it["youtube"]["title"] = titulo.strip()
            if isinstance(desc, str):
                if len(desc) > 5000:
                    return "La descripción de YouTube no puede pasar de 5000 caracteres."
                it["youtube"]["description"] = desc.strip()
        elif ref[1] == "tiktok" and isinstance(desc, str):
            if len(desc) > 2200:
                return "La descripci\u00f3n de TikTok no puede pasar de 2200 caracteres."
            if it.get("tiktok"):
                it["tiktok"]["caption"] = desc.strip()
            else:
                it["tiktok_manual"] = {"caption": desc.strip()}
    return None


@bp.post("/api/gema/apply-plan")
def apply_plan():
    cuerpo = (request.get_json(force=True, silent=True) or {}).get("plan") or {}
    pid = cuerpo.get("plan_id")
    guardado = _reclamar(pid, "plan") if pid else None
    if not guardado:
        return jsonify({"error": "Ese plan ya no está disponible (ya se ejecutó o se perdió). "
                                 "Pídeselo otra vez a Gema."}), 404
    plan, mapa = guardado["plan"], guardado["map"]
    error = _aplicar_ediciones(plan, mapa, cuerpo.get("steps"))
    if error:
        _liberar(pid)
        return jsonify({"error": error}), 400
    simulacion = dry_run()
    jid = "job_" + secrets.token_hex(6)
    now = _now()
    conn = _db()
    try:
        conn.execute("INSERT INTO jobs (id, title, type, status, dry_run, created_at, updated_at, plan_id) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (jid, cuerpo.get("summary") or "Ejecución de plan", "plan_apply", "running",
                      1 if simulacion else 0, now, now, pid))
        n = 0
        for sid in sorted(mapa, key=lambda s: int(s.split("_")[1])):
            i, red = mapa[sid]
            n += 1
            it = plan[i]
            titulo = (it["youtube"]["title"] if red == "youtube" else it["archivo"])
            conn.execute("INSERT INTO job_steps (job_id, step_id, video_title, red, pagina, status, message, "
                         "attempts, error, item) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (jid, "step_%d" % n, titulo, red, it["pagina"], "pending", "En cola de ejecución", 1, None, i))
        # El plan (ya con las ediciones) queda guardado para poder reintentar un paso suelto.
        conn.execute("UPDATE gema_plans SET payload=? WHERE plan_id=?",
                     (json.dumps({"plan": plan, "map": mapa}, ensure_ascii=False, default=str), pid))
        conn.commit()
        filas = conn.execute("SELECT * FROM job_steps WHERE job_id=? ORDER BY seq", (jid,)).fetchall()
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        _liberar(pid)
        return jsonify({"error": "No pude crear el trabajo: %s" % exc}), 500
    finally:
        conn.close()
    _event("info", "Trabajos", "Se inició «%s»%s." % (cuerpo.get("summary") or jid, " en modo simulación" if simulacion else ""))
    threading.Thread(target=_correr, args=(jid, plan, filas, simulacion), daemon=True).start()
    return jsonify({"ok": True, "job_id": jid,
                    "message": "Trabajo iniciado en modo simulación (DRY_RUN)." if simulacion
                    else "Trabajo iniciado en segundo plano."})


@bp.post("/api/jobs/<jid>/retry-step")
def retry_step(jid):
    sid = (request.get_json(force=True, silent=True) or {}).get("step_id")
    conn = _db()
    try:
        j = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        fila = conn.execute("SELECT * FROM job_steps WHERE job_id=? AND step_id=?", (jid, sid)).fetchone()
        if not j or not fila:
            return jsonify({"error": "Ese paso no existe."}), 404
        if fila["status"] not in ("error", "unconfirmed"):
            return jsonify({"error": "Solo se pueden reintentar los pasos con error o sin confirmar."}), 409
        guardado = conn.execute("SELECT payload FROM gema_plans WHERE plan_id=?", (j["plan_id"],)).fetchone()
        if not guardado:
            return jsonify({"error": "No encontré el plan original de este trabajo."}), 404
        plan = json.loads(guardado["payload"])["plan"]
        simulacion = dry_run()
        conn.execute("UPDATE job_steps SET status='pending', message='Reintentando…', error=NULL, attempts=? "
                     "WHERE job_id=? AND step_id=?", ((fila["attempts"] or 1) + 1, jid, sid))
        conn.execute("UPDATE jobs SET status='running', updated_at=?, dry_run=? WHERE id=?",
                     (_now(), 1 if simulacion else 0, jid))
        conn.commit()
        filas = [conn.execute("SELECT * FROM job_steps WHERE job_id=? AND step_id=?", (jid, sid)).fetchone()]
    finally:
        conn.close()
    threading.Thread(target=_correr, args=(jid, plan, filas, simulacion), daemon=True).start()
    conn = _db()
    try:
        return jsonify({"ok": True, "job": _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())})
    finally:
        conn.close()


@bp.post("/api/gema/apply-cancel")
def apply_cancel():
    cid = (request.get_json(force=True, silent=True) or {}).get("cancel_id")
    guardado = _reclamar(cid, "cancel") if cid else None
    if not guardado:
        return jsonify({"error": "Esa cancelación ya no está disponible (ya se ejecutó o se perdió). "
                                 "Pídesela otra vez a Gema."}), 404
    items = guardado["items"]
    if dry_run():
        _event("info", "Cancelaciones", "Cancelación de %d publicación(es) simulada (no se tocó nada)." % len(items))
        return jsonify({"ok": True, "simulacion": True, "cancelados": 0, "fallidos": 0,
                        "message": "[Simulación DRY_RUN] No se canceló nada. Apaga el modo simulación en Salud "
                                   "para cancelar de verdad."})
    res = sg.apply_cancel_items(items)
    _event("info" if not res["fallidos"] else "warning", "Cancelaciones",
           "Se cancelaron %d y fallaron %d." % (res["cancelados"], res["fallidos"]))
    res["message"] = "Se cancelaron %d publicación(es)%s." % (
        res["cancelados"], (" y %d no se pudieron cancelar" % res["fallidos"]) if res["fallidos"] else "")
    return jsonify(res)


@bp.post("/api/gema/apply-mark")
def apply_mark():
    """Ejecuta una marca de 'ya publicado' que el usuario confirmo con el boton. No publica ni llama a ninguna red:
    solo pone al dia el registro (TikTok) o la biblioteca (Facebook). Lo que se marca es la lista que calculo la app."""
    mid = (request.get_json(force=True, silent=True) or {}).get("mark_id")
    guardado = _reclamar(mid, "mark") if mid else None
    if not guardado:
        return jsonify({"error": "Esa marca ya no está disponible (ya se ejecutó o se perdió). "
                                 "Pídesela otra vez a Gema."}), 404
    items = guardado["items"]
    if dry_run():
        _event("info", "Marcas", "Marca de %d video(s) como publicados simulada (no se tocó nada)." % len(items))
        return jsonify({"ok": True, "simulacion": True, "marcados": 0, "fallidos": 0,
                        "message": "[Simulación DRY_RUN] No se marcó nada. Apaga el modo simulación en Salud "
                                   "para marcar de verdad."})
    res = sg.apply_mark_items(items)
    _event("info" if not res["fallidos"] else "warning", "Marcas",
           "Se marcaron %d video(s) como publicados y fallaron %d." % (res["marcados"], res["fallidos"]))
    res["message"] = "Se marcaron %d video(s) como ya publicados%s." % (
        res["marcados"], (" y %d no se pudieron marcar" % res["fallidos"]) if res["fallidos"] else "")
    return jsonify(res)


# ---------------------------------------------------------------- salud del sistema
def _refrescar_tokens():
    try:
        app = _ctx["app"]
        with app.test_request_context():
            datos = app.view_functions["api_tokens_status"]().get_json()
        lista = [{"index": e["index"] + 1, "name": e["name"], "ok": bool(e["ok"]), "error": e.get("error"),
                  "expires_in": "Activo" if e["ok"] else (e.get("error") or "Sin token")} for e in datos]
        _cache["tokens"] = (time.time(), lista)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _cache["refrescando"] = False


def _tokens():
    ts, datos = _cache["tokens"]
    if time.time() - ts > 300 and not _cache["refrescando"]:
        _cache["refrescando"] = True
        threading.Thread(target=_refrescar_tokens, daemon=True).start()
    return datos


def _reset_youtube():
    try:
        from zoneinfo import ZoneInfo
        ahora = datetime.now(ZoneInfo("America/Los_Angeles"))
    except Exception:  # noqa: BLE001
        ahora = datetime.now(timezone(timedelta(hours=-7)))
    sig = (ahora + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    s = int((sig - ahora).total_seconds())
    return "%dh %dm" % (s // 3600, s % 3600 // 60)


def _drive():
    try:
        import drive_storage as ds
        if not ds.configured():
            return {"connected": False, "folder": "Sin configurar", "cache_files": 0, "cache_size_mb": 0,
                    "status": "Sin configurar"}
        archivos = [p for p in ds.cache_dir().rglob("*") if p.is_file()]
        mb = round(sum(p.stat().st_size for p in archivos) / 1048576, 1)
        return {"connected": True, "folder": "Google Drive", "cache_files": len(archivos), "cache_size_mb": mb,
                "status": "Conectado"}
    except Exception as exc:  # noqa: BLE001
        return {"connected": False, "folder": "No disponible", "cache_files": 0, "cache_size_mb": 0,
                "status": "Error: %s" % exc}


def _youtube():
    usados, canales = 0, 0
    try:
        usados = sg.yt._uploads_today() * 1600  # cada subida cuesta 1600 unidades de cuota
    except Exception:  # noqa: BLE001
        pass
    try:
        for clave, _cp in sg._paginas():
            ch = sg._canal_de(clave)
            canales += 1 if ch and ch["refresh_token"] else 0
    except Exception:  # noqa: BLE001
        pass
    return {"connected_channels": canales, "quota_used": usados, "quota_total": 10000,
            "quota_percent": round(usados * 100 / 10000), "reset_in": _reset_youtube()}


def _coherencia():
    """Busca contradicciones entre la biblioteca, las publicaciones y la cola de YouTube."""
    problemas, revisadas = [], ["media_library", "publications", "super_yt_queue"]
    conn = _db()
    try:
        consultas = [
            ("SELECT file_name, page_name FROM media_library WHERE status='programado' "
             "AND (scheduled_at IS NULL OR scheduled_at='')", "está programado pero sin fecha"),
            ("SELECT file_name, page_name FROM media_library WHERE status='programado' AND schedule_kind='nativo' "
             "AND (fb_post_id IS NULL OR fb_post_id='')", "figura programado en Facebook pero sin su id de Facebook"),
            ("SELECT m.file_name AS file_name, m.page_name AS page_name FROM media_library m "
             "JOIN publications p ON p.id = m.publication_id WHERE m.status='programado' AND p.status <> 'scheduled'",
             "está programado en la biblioteca pero su publicación ya no lo está"),
        ]
        for sql, motivo in consultas:
            try:
                for r in conn.execute(sql).fetchall():
                    problemas.append("«%s» (%s) %s." % (r["file_name"], r["page_name"], motivo))
            except Exception as exc:  # noqa: BLE001
                problemas.append("No pude revisar una tabla: %s" % exc)
        try:
            limite = (sg.reloj.ahora_local() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S")
            for r in conn.execute("SELECT id FROM super_yt_queue WHERE status='programado' AND due < ?",
                                  (limite,)).fetchall():
                problemas.append("Una subida de YouTube (cola #%s) lleva más de 2 h vencida sin subirse." % r["id"])
        except Exception as exc:  # noqa: BLE001
            problemas.append("No pude revisar la cola de YouTube: %s" % exc)
    finally:
        conn.close()
    res = {"last_check": _now(), "status": "Sin discrepancias" if not problemas else "%d discrepancia(s)" % len(problemas),
           "checked_tables": revisadas, "conflicts": len(problemas), "details": problemas[:20]}
    _set_setting("coherence_last", json.dumps(res, ensure_ascii=False))
    return res


@bp.get("/api/salud")
def salud():
    tokens = _tokens()
    conn = _db()
    try:
        jobs = [r["status"] for r in conn.execute("SELECT status FROM jobs").fetchall()]
        eventos = [{"id": "evt_%s" % r["seq"], "timestamp": r["ts"], "level": r["level"], "source": r["source"],
                    "message": r["message"]}
                   for r in conn.execute("SELECT * FROM app_events ORDER BY seq DESC LIMIT 30").fetchall()]
    finally:
        conn.close()
    coh = _setting("coherence_last")
    return jsonify({
        "dry_run": dry_run(),
        "status": "verificando" if tokens is None else ("ok" if all(t["ok"] for t in tokens) else "alerta"),
        "tokens": tokens or [],
        "drive": _drive(),
        "youtube": _youtube(),
        "jobs_summary": {"total": len(jobs), "running": jobs.count("running"), "completed": jobs.count("completed"),
                         "failed": jobs.count("failed") + jobs.count("warning")},
        "recent_events": eventos,
        "coherence": json.loads(coh) if coh else {"last_check": None, "status": "Sin verificar",
                                                  "checked_tables": [], "conflicts": 0},
    })


@bp.post("/api/salud/toggle-dry-run")
def salud_toggle():
    nuevo = not dry_run()
    _set_setting("dry_run", "1" if nuevo else "0")
    _event("info" if nuevo else "warning", "Configuración",
           "Modo simulación ACTIVADO. Confirmar planes y cancelaciones no tocará las redes." if nuevo else
           "Modo simulación DESACTIVADO. Al confirmar, la app publicará y cancelará en las redes reales.")
    return jsonify({"dry_run": nuevo})


@bp.post("/api/salud/run-coherence-check")
def salud_coherencia():
    res = _coherencia()
    _event("info" if not res["conflicts"] else "warning", "Verificador de Coherencia",
           "Verificación manual: " + res["status"] + ".")
    return jsonify({"ok": True, "message": "Verificación completada: %s." % res["status"], **res})
