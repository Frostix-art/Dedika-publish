"""Gemini: conversaciones con historial. Usa la API key de Gemini del propio usuario (guardada cifrada).

El modelo es fijo: el mas economico (Gemini 3.1 Flash-Lite), el que tiene cupo gratis diario. No se puede cambiar.
"""
import json

import requests
from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, request

from . import ajustes, contexto, gema, planes
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("gemini", __name__)

MODELO = "gemini-3.1-flash-lite"
URL = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % MODELO
TITULO_NUEVA = "Nueva conversación"
MAX_TEXTO = 4000
MAX_CONVERSACIONES = 200
MAX_MENSAJES = 400
HISTORIAL_ENVIADO = 30  # mensajes recientes que se mandan a Gemini como contexto

# Las instrucciones de Gema (identidad, reglas, guía de textos, tonos...) viven en gema.py. Aquí solo van los endpoints.
# Se vuelven a exponer estos nombres porque las pruebas y otros módulos los consultan desde aquí.
TONOS, TONO_DEFECTO = gema.TONOS, gema.TONO_DEFECTO
MAX_NOMBRE_PERSONA, MAX_INSTRUCCIONES = gema.MAX_NOMBRE_PERSONA, gema.MAX_INSTRUCCIONES
MAX_NOTAS, MAX_NOTA = gema.MAX_NOTAS, gema.MAX_NOTA
persona_texto = gema.persona_texto

# Contexto de Gema: como trata a esta persona. Se guarda por usuario en `preferencias` (sin tabla nueva) y se agrega al prompt.
CLAVE_CONTEXTO = "gema_contexto"


def _db():
    return current_app.config["DB"]


def _limpia(valor, multilinea=False):
    """Texto sin caracteres de control. En una sola línea todo se junta con espacios; en varias se conservan los saltos."""
    t = str(valor or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    if not multilinea:
        t = t.replace("\n", " ")
    t = "".join(ch for ch in t if ch.isprintable() or (multilinea and ch == "\n"))
    return " ".join(t.split()) if not multilinea else "\n".join(l.rstrip() for l in t.split("\n")).strip()


def contexto_guardado(db, usuario_id):
    """Lo que la persona configuró para Gema; si no hay nada (o está dañado), los valores por defecto."""
    base = {"nombre": "", "tono": TONO_DEFECTO, "instrucciones": ""}
    f = db.uno("SELECT valor FROM preferencias WHERE usuario_id = %s AND clave = %s", (usuario_id, CLAVE_CONTEXTO))
    if not f:
        return base
    try:
        d = json.loads(f["valor"])
    except ValueError:
        return base
    if not isinstance(d, dict):
        return base
    return {"nombre": _limpia(d.get("nombre"))[:MAX_NOMBRE_PERSONA],
            "tono": d.get("tono") if d.get("tono") in TONOS else TONO_DEFECTO,
            "instrucciones": _limpia(d.get("instrucciones"), True)[:MAX_INSTRUCCIONES]}


def _mia(conv_id):
    return _db().uno("SELECT * FROM conversaciones WHERE id = %s AND usuario_id = %s", (conv_id, current_user()["id"]))


def _conv(f):
    return {"id": f["id"], "titulo": f["titulo"], "actualizada": f["actualizada"]}


def _msg(f, plan=None):
    m = {"id": f["id"], "rol": f["rol"], "texto": f["texto"], "creado": f["creado"]}
    if plan:  # tarjeta de una propuesta de Gema (publicar, cancelar, marcar) ligada a este mensaje
        m["plan"] = plan
    return m


def _marca():
    """Hora con microsegundos: los dos mensajes de un turno (y turnos seguidos) quedan siempre en orden."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _titulo(texto):
    t = " ".join(texto.split())
    return (t[:40].rstrip() + "…") if len(t) > 40 else t


def _llamar_gemini(clave, historial, estado="", persona="", memoria=""):
    """(texto, None) si responde; (None, problema) si no. `historial` = [{"rol", "texto"}]; `estado` = cuentas del usuario;
    `persona` = su Contexto (tono, nombre, instrucciones); `memoria` = sus reglas permanentes. El prompt lo arma gema.sistema.
    Se sustituye en las pruebas."""
    cuerpo = {
        "systemInstruction": {"parts": [{"text": gema.sistema(estado, persona, memoria)}]},
        "contents": [{"role": "model" if m["rol"] == "model" else "user", "parts": [{"text": m["texto"]}]} for m in historial],
    }
    try:
        r = requests.post(URL, headers={"x-goog-api-key": clave, "Content-Type": "application/json"}, json=cuerpo, timeout=90)
    except requests.RequestException:
        return None, "No pude comunicarme con Gemini. Inténtalo de nuevo en un momento."
    if r.status_code in (400, 401, 403):
        return None, "Gemini no aceptó tu API key. Revísala en Configuración general."
    if r.status_code == 429:
        return None, "Se acabó el cupo de Gemini por ahora (límite por minuto o por día). Espera un poco e inténtalo de nuevo."
    if r.status_code != 200:
        return None, "Gemini no pudo responder ahora. Inténtalo de nuevo en un momento."
    try:
        partes = r.json()["candidates"][0]["content"]["parts"]
        texto = "".join(p.get("text", "") for p in partes).strip()
    except (KeyError, IndexError, TypeError, ValueError):
        texto = ""
    if not texto:
        return None, "Gemini no devolvió respuesta (puede haberla bloqueado). Prueba con otra pregunta."
    return texto, None


@bp.get("/api/gemini/estado")
def estado():
    return jsonify({"modelo": MODELO, "configurada": ajustes.estado_gemini(current_user()["id"])["configurada"]})


@bp.get("/api/gemini/contexto")
def leer_contexto():
    return jsonify({"contexto": contexto_guardado(_db(), current_user()["id"])})


@bp.put("/api/gemini/contexto")
def guardar_contexto():
    """Guarda cómo debe ser Gema con esta persona. Se rechaza (no se recorta en silencio) lo que pase de los límites."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify({"error": "Datos inválidos."}), 400
    crudos = {k: d.get(k, "") for k in ("nombre", "tono", "instrucciones")}
    if any(not isinstance(v, str) for v in crudos.values()):
        return jsonify({"error": "Datos inválidos."}), 400
    nombre, instrucciones = _limpia(crudos["nombre"]), _limpia(crudos["instrucciones"], True)
    tono = crudos["tono"] or TONO_DEFECTO
    if tono not in TONOS:
        return jsonify({"error": "Ese tono no existe."}), 400
    if len(nombre) > MAX_NOMBRE_PERSONA:
        return jsonify({"error": f"El nombre es muy largo (máximo {MAX_NOMBRE_PERSONA} caracteres)."}), 400
    if len(instrucciones) > MAX_INSTRUCCIONES:
        return jsonify({"error": f"Las instrucciones son muy largas (máximo {MAX_INSTRUCCIONES} caracteres)."}), 400
    u, db = current_user(), _db()
    db.run("DELETE FROM preferencias WHERE usuario_id = %s AND clave = %s", (u["id"], CLAVE_CONTEXTO))
    if nombre or instrucciones or tono != TONO_DEFECTO:  # todo por defecto = no se guarda nada
        db.run("INSERT INTO preferencias (usuario_id, clave, valor) VALUES (%s, %s, %s)",
               (u["id"], CLAVE_CONTEXTO, json.dumps({"nombre": nombre, "tono": tono, "instrucciones": instrucciones}, ensure_ascii=False)))
    return jsonify({"contexto": contexto_guardado(db, u["id"])})


@bp.delete("/api/gemini/contexto")
def restablecer_contexto():
    u = current_user()
    _db().run("DELETE FROM preferencias WHERE usuario_id = %s AND clave = %s", (u["id"], CLAVE_CONTEXTO))
    return jsonify({"contexto": contexto_guardado(_db(), u["id"])})


# ------------------------------------------------------------------ memoria permanente (reglas que Gema recuerda siempre)
def _notas(db, usuario_id):
    return db.run("SELECT id, texto, creada FROM gema_notas WHERE usuario_id = %s ORDER BY creada, id", (usuario_id,))


def _agregar_nota(db, usuario_id, texto):
    """(nota, None, None) si se guardó; (None, motivo, estado_http) si no. Una sola línea; nada se recorta en silencio."""
    t = _limpia(texto)
    if not t:
        return None, "La regla está vacía.", 400
    if len(t) > MAX_NOTA:
        return None, f"Esa regla es muy larga (máximo {MAX_NOTA} caracteres). Hazla más corta y vuelve a pedirmela.", 400
    actuales = _notas(db, usuario_id)
    if any(n["texto"].lower() == t.lower() for n in actuales):
        return None, "Ya tenía anotada esa regla.", 409
    if len(actuales) >= MAX_NOTAS:
        return None, f"Mi memoria permanente ya está llena ({MAX_NOTAS} reglas). Borra alguna en Configuración > Memoria.", 409
    n = {"id": nuevo_id(), "texto": t, "creada": ahora()}
    db.run("INSERT INTO gema_notas (id, usuario_id, texto, creada) VALUES (%s, %s, %s, %s)", (n["id"], usuario_id, t, n["creada"]))
    return n, None, None


def _nota_publica(f):
    return {"id": f["id"], "texto": f["texto"], "creada": f["creada"]}


@bp.get("/api/gemini/notas")
def listar_notas():
    return jsonify({"notas": [_nota_publica(f) for f in _notas(_db(), current_user()["id"])], "max": MAX_NOTAS, "max_texto": MAX_NOTA})


@bp.post("/api/gemini/notas")
def crear_nota():
    d = request.get_json(silent=True)
    texto = d.get("texto") if isinstance(d, dict) else None
    if not isinstance(texto, str):
        return jsonify({"error": "Datos inválidos."}), 400
    n, error, estado_http = _agregar_nota(_db(), current_user()["id"], texto)
    if error:
        return jsonify({"error": error}), estado_http
    return jsonify({"nota": _nota_publica(n)}), 201


@bp.delete("/api/gemini/notas/<nota_id>")
def borrar_nota(nota_id):
    u, db = current_user(), _db()
    if not db.uno("SELECT id FROM gema_notas WHERE id = %s AND usuario_id = %s", (nota_id, u["id"])):
        return jsonify({"error": "Esa regla no existe."}), 404
    db.run("DELETE FROM gema_notas WHERE id = %s AND usuario_id = %s", (nota_id, u["id"]))
    return jsonify({"ok": True})


@bp.get("/api/gemini/conversaciones")
def listar():
    filas = _db().run("SELECT * FROM conversaciones WHERE usuario_id = %s ORDER BY actualizada DESC, id", (current_user()["id"],))
    return jsonify({"conversaciones": [_conv(f) for f in filas]})


@bp.post("/api/gemini/conversaciones")
def crear():
    u = current_user()
    db = _db()
    if db.uno("SELECT COUNT(*) AS n FROM conversaciones WHERE usuario_id = %s", (u["id"],))["n"] >= MAX_CONVERSACIONES:
        return jsonify({"error": f"Llegaste al máximo de {MAX_CONVERSACIONES} conversaciones. Borra alguna antigua."}), 400
    f = {"id": nuevo_id(), "titulo": TITULO_NUEVA, "actualizada": ahora()}
    db.run("INSERT INTO conversaciones (id, usuario_id, titulo, creada, actualizada) VALUES (%s, %s, %s, %s, %s)",
           (f["id"], u["id"], f["titulo"], f["actualizada"], f["actualizada"]))
    return jsonify({"conversacion": _conv(f)}), 201


@bp.get("/api/gemini/conversaciones/<conv_id>")
def leer(conv_id):
    c = _mia(conv_id)
    if not c:
        return jsonify({"error": "Esa conversación no existe."}), 404
    filas = _db().run("SELECT * FROM mensajes WHERE conversacion_id = %s ORDER BY creado, rol DESC", (c["id"],))
    tarjetas = planes.de_conversacion(_db(), c["id"], current_user()["id"])
    return jsonify({"conversacion": _conv(c), "mensajes": [_msg(f, tarjetas.get(f["id"])) for f in filas]})


@bp.delete("/api/gemini/conversaciones/<conv_id>")
def borrar(conv_id):
    c = _mia(conv_id)
    if not c:
        return jsonify({"error": "Esa conversación no existe."}), 404
    db = _db()
    planes.borrar_de_conversacion(db, c["id"])
    db.run("DELETE FROM mensajes WHERE conversacion_id = %s", (c["id"],))
    db.run("DELETE FROM conversaciones WHERE id = %s", (c["id"],))
    return jsonify({"ok": True})


@bp.post("/api/gemini/conversaciones/<conv_id>/mensajes")
def enviar(conv_id):
    u = current_user()
    c = _mia(conv_id)
    if not c:
        return jsonify({"error": "Esa conversación no existe."}), 404
    cuerpo = request.get_json(silent=True)
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    texto = str(cuerpo.get("texto") or "").strip()
    zona = cuerpo.get("zona")  # zona horaria del navegador (p. ej. America/Mexico_City); si no es válida, se usa UTC
    if not texto:
        return jsonify({"error": "Escribe algo para enviar."}), 400
    if len(texto) > MAX_TEXTO:
        return jsonify({"error": f"El mensaje es muy largo (máximo {MAX_TEXTO} caracteres)."}), 400
    clave = ajustes.clave_de(u["id"], ajustes.GEMINI)
    if not clave:
        return jsonify({"error": "Primero agrega tu API key de Gemini.", "codigo": "sin_clave"}), 409
    db = _db()
    previos = db.run("SELECT rol, texto FROM mensajes WHERE conversacion_id = %s ORDER BY creado, rol DESC", (c["id"],))
    if len(previos) >= MAX_MENSAJES:
        return jsonify({"error": "Esta conversación ya es muy larga. Empieza una nueva."}), 400

    regla = gema.nota_de(texto)
    plan = None
    if regla:  # «recuerda que…»: se guarda la regla en la memoria permanente, sin gastar una llamada a Gemini
        n, motivo, _ = _agregar_nota(db, u["id"], regla)
        respuesta = (f"Guardé esta regla en mi memoria permanente:\n\n> «{n['texto']}»\n\nLa tendré en cuenta en todo lo que hagamos. "
                     "Puedes verla o borrarla en Configuración > Memoria.") if n else motivo
    else:
        historial = [{"rol": m["rol"], "texto": m["texto"]} for m in previos][-HISTORIAL_ENVIADO:]
        historial.append({"rol": "user", "texto": texto})
        try:
            estado = contexto.texto_para(db, u["id"], zona)  # cuentas y hora de la persona, leídas en este momento
        except Exception:  # noqa: BLE001  (si no se puede leer, Gemini igual responde; el prompt le dice que no ve nada)
            estado = ""
        if estado:
            try:  # los videos de cada grupo (para que Gemini nombre videos reales al proponer publicar, cancelar o marcar)
                cola = planes.texto_cola(current_app._get_current_object(), u["id"], zona)
            except Exception:  # noqa: BLE001  (si Drive no responde, el chat sigue: solo no ve los videos)
                cola = ""
            if cola:
                estado = estado + "\n" + cola
        try:
            persona = persona_texto(contexto_guardado(db, u["id"]))
        except Exception:  # noqa: BLE001  (si no se puede leer, Gemini igual responde sin personalizar)
            persona = ""
        try:
            memoria = gema.memoria_texto([n["texto"] for n in _notas(db, u["id"])])
        except Exception:  # noqa: BLE001
            memoria = ""
        respuesta, problema = _llamar_gemini(clave, historial, estado, persona, memoria)
        if problema:  # no se guarda nada: el usuario puede reintentar el mismo mensaje
            return jsonify({"error": problema}), 502
        # Si Gemini propuso publicar, cancelar o marcar, el servidor valida la propuesta y arma la tarjeta; nada se ejecuta aún.
        respuesta, plan = planes.interpretar(current_app._get_current_object(), u["id"], respuesta, zona)

    hora = ahora()
    mio = {"id": nuevo_id(), "rol": "user", "texto": texto, "creado": _marca()}
    suyo = {"id": nuevo_id(), "rol": "model", "texto": respuesta, "creado": _marca()}
    for m in (mio, suyo):
        db.run("INSERT INTO mensajes (id, conversacion_id, rol, texto, creado) VALUES (%s, %s, %s, %s, %s)",
               (m["id"], c["id"], m["rol"], m["texto"], m["creado"]))
    tarjeta = planes.guardar(db, u["id"], c["id"], suyo["id"], plan) if plan else None
    titulo = _titulo(texto) if not previos else c["titulo"]
    db.run("UPDATE conversaciones SET titulo = %s, actualizada = %s WHERE id = %s", (titulo, hora, c["id"]))
    return jsonify({"conversacion": _conv(dict(c, titulo=titulo, actualizada=hora)), "mensajes": [_msg(mio), _msg(suyo, tarjeta)]})
