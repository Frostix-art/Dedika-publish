"""Agentes de IA de cada persona: llaves de acceso a la API de Dedika.

Dos partes en este archivo:
- GESTION (/api/agentes...): la persona, con su sesion, crea, edita, rota y revoca llaves y ve la actividad.
- API DEL AGENTE (/api/agente/v1/...): el agente entra con `Authorization: Bearer <llave>`, sin cookie. Cada ruta declara el permiso que
  pide; la llave solo llega a los grupos que la persona marco. Todo lo que pasa queda en el registro de actividad.

Reglas de seguridad:
- La llave completa se muestra UNA vez (al crear o rotar). En la base solo se guarda su huella (sha256) y los ultimos 4 caracteres.
- Una llave nunca da mas que su dueno: si el usuario se bloquea o sale de la lista de acceso, la llave deja de servir al instante.
- Las llaves no sirven en las rutas normales de la app (esas piden cookie de sesion) ni la cookie sirve aqui.
- Un grupo que la llave no tiene, o que no existe, responde igual (403): no se puede averiguar que ids existen.
- Los limites de intentos y de uso por minuto viven en memoria de cada proceso: frenan abusos, no son una cuota exacta.
- El grupo interno de Muse Publish nunca se ofrece a una llave.
"""
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, make_response, request

from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("agentes", __name__)

PREFIJO_LLAVE = "dk_ag_"
MAX_LLAVES = 10               # llaves activas por persona
MAX_NOMBRE = 60
NOMBRE_POR_DEFECTO = "Mi agente"
MAX_DIAS_VIGENCIA = 365
DIAS_ACTIVIDAD = 90           # el registro mas viejo se borra al crear una llave
MAX_FALLOS_IP = 20            # llaves malas por IP dentro de la ventana
VENTANA_FALLOS = 900          # segundos
MAX_USOS_MINUTO = 120         # llamadas por llave y por minuto

# disponible=False: la llave ya puede llevar el permiso, pero la accion todavia no existe en la API (la pantalla lo avisa).
PERMISOS = {
    "leer": {"texto": "Ver sus grupos y las publicaciones programadas", "disponible": True},
    "crear": {"texto": "Crear publicaciones", "disponible": True},
    "programar": {"texto": "Programar publicaciones", "disponible": True},
    "mover": {"texto": "Mover publicaciones de fecha", "disponible": True},
    "estadisticas": {"texto": "Ver estadisticas", "disponible": True},
    "flujos": {"texto": "Crear, pausar y borrar flujos (lo que hace cada dia)", "disponible": True},
    "conectar": {"texto": "Conectar su app de Meta y sus paginas de Facebook", "disponible": True},
    "publicar_tiktok": {"texto": "Publicar en TikTok", "disponible": True},
    "publicar_youtube": {"texto": "Publicar en YouTube", "disponible": True},
    "publicar_facebook": {"texto": "Publicar en Facebook (modo desarrollador)", "disponible": True},
    "publicar_instagram": {"texto": "Publicar Reels en Instagram (solo al momento)", "disponible": True},
}
SOLO_ADMIN = set()   # permisos reservados a administradores: ninguno. publicar_facebook y conectar se abrieron a cualquier cuenta el 02/12 (paginas propias con su propio token / app de Meta propia)

# Configuracion por red (la fija la persona en el asistente; el servidor la valida y se la entrega al agente en /yo).
# Cada red que el agente puede publicar (permiso publicar_<red>) necesita su configuracion.
REDES_PUBLICAR = {"facebook": "publicar_facebook", "youtube": "publicar_youtube", "tiktok": "publicar_tiktok", "instagram": "publicar_instagram"}
NOMBRES_RED = {"facebook": "Facebook", "youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram"}
# Redes que los flujos diarios pueden usar (el ejecutor todavia no publica en Instagram).
REDES_FLUJO = ("facebook", "youtube", "tiktok")
# Tope de publicaciones por dia que puede fijar la persona a su agente (nunca mas que lo que permite cada red):
# Facebook = limite de la API de Reels (30 por 24 h); YouTube = cuota diaria del proyecto de Dedika; TikTok = tope tipico por cuenta (~15).
TOPE_RED = {"facebook": 30, "youtube": 100, "tiktok": 15, "instagram": 100}   # Instagram: la API deja 100 publicaciones por 24 h
# Topes por plan (todo esto sera de pago; la conexion con el cobro queda para despues): free 1, pro 3, max de 3 a 10.
TOPE_PLAN = {"free": 1, "pro": 3, "max": 10}
PLAN_ACTUAL = "max"    # TEMPORAL (demo): hasta que haya cobro, todos tienen el maximo de plan. Cambiar aqui al conectar los planes.
# Flujos que puede tener CADA agente segun el plan (TEMPORAL: el dueno debe confirmar los numeros): free 1, pro 3, max 10.
FLUJOS_PLAN = {"free": 1, "pro": 3, "max": 10}
MAX_HORARIOS_FLUJO = 6
MAX_NOMBRE_FLUJO = 40
TOPE_POR_DIA = {red: min(tope, TOPE_PLAN[PLAN_ACTUAL]) for red, tope in TOPE_RED.items()}
POR_DIA_DEFECTO = 3
PRIVACIDAD_YOUTUBE = ("private", "unlisted", "public")
PRIVACIDAD_TIKTOK = ("PUBLIC_TO_EVERYONE", "FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY")   # TikTok: sin valor por defecto

def _cargar_catalogo():
    """Catalogo de la API (rutas, permisos, cuerpos y errores): es la unica fuente de la pestana Documentacion, de docs/API_AGENTES.md y de GET /api/agente/v1/docs."""
    with open(os.path.join(os.path.dirname(__file__), "agentes_api.json"), encoding="utf-8") as f:
        return json.load(f)


CATALOGO_API = _cargar_catalogo()

_FALLOS = {}    # ip -> momentos (time.time) de sus llaves malas recientes
_USOS = {}      # llave_id -> momentos de sus llamadas del ultimo minuto


def _db():
    return current_app.config["DB"]


def _error(mensaje, estado, **extra):
    return jsonify(dict({"error": mensaje}, **extra)), estado


@bp.before_request
def _solo_admin_en_pruebas():
    """Agentes en pruebas (AGENTES_SOLO_ADMIN): ver, crear y cambiar agentes es solo de un administrador.
    La API con llave (/api/agente/v1) no se toca: solo existen llaves que creo un admin."""
    if not request.path.startswith("/api/agentes") or not current_app.config["DK"].get("AGENTES_SOLO_ADMIN"):
        return None
    u = current_user()
    if u and u["rol"] != "admin":
        return _error("Esta función todavía no está disponible.", 403)
    return None


def _huella(llave):
    return hashlib.sha256(llave.encode()).hexdigest()


def _nueva_llave():
    return PREFIJO_LLAVE + secrets.token_urlsafe(32)


def _publica(f):
    """Lo que ve la persona de una llave: nunca la llave ni su huella."""
    return {"id": f["id"], "nombre": f["nombre"], "ultimos4": f["ultimos4"], "grupos": json.loads(f["grupos"]),
            "permisos": json.loads(f["permisos"]), "config": json.loads(f.get("config") or "{}"), "estado": f["estado"],
            "creada": f["creada"], "vence": f["vence"],
            "ultimo_uso": f["ultimo_uso"], "revocada": f["revocada"]}


def _limpiar_nombre(valor):
    return " ".join(str(valor or "").split())[:MAX_NOMBRE]


def _limpiar_permisos(pedidos, usuario):
    """(lista, None) o (None, mensaje). Se guardan en el orden del catalogo, sin repetidos."""
    if not isinstance(pedidos, list) or not pedidos:
        return None, "Elige al menos un permiso."
    if any(p not in PERMISOS for p in pedidos):
        return None, "Alguno de los permisos no existe."
    if any(p in SOLO_ADMIN for p in pedidos) and usuario["rol"] != "admin":
        return None, "Ese permiso no esta disponible para tu cuenta."
    return [p for p in PERMISOS if p in pedidos], None


def _limpiar_grupos(usuario_id, pedidos, excepto_llave=None):
    """(lista, None) o (None, mensaje). Solo grupos propios y no internos, y un grupo solo puede tener UN agente activo."""
    if not isinstance(pedidos, list) or not pedidos:
        return None, "Elige al menos un grupo."
    ids = list(dict.fromkeys(str(x) for x in pedidos))
    propios = {f["id"]: f["nombre"] for f in _db().run("SELECT id, nombre FROM grupos WHERE usuario_id = %s AND interno = 0", (usuario_id,))}
    if any(i not in propios for i in ids):
        return None, "Alguno de los grupos no existe."
    corte = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")     # un agente vencido ya no ocupa su grupo
    for otra in _db().run("SELECT id, nombre, grupos FROM agentes_llaves WHERE usuario_id = %s AND estado IN ('activa', 'pausada') "
                          "AND (vence IS NULL OR vence > %s)", (usuario_id, corte)):
        if otra["id"] == excepto_llave:
            continue
        try:
            usados = set(json.loads(otra["grupos"]))
        except (TypeError, ValueError):
            continue
        choque = [i for i in ids if i in usados]
        if choque:
            return None, "El grupo «%s» ya tiene un agente («%s»). Cada grupo solo puede tener un agente: revoca ese acceso o elige otro grupo." % (
                propios[choque[0]], otra["nombre"])
    return ids, None


def _por_dia(red, valor):
    """(entero, None) o (None, mensaje). Vacio = el valor por defecto."""
    if valor in (None, ""):
        return POR_DIA_DEFECTO, None
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return None, "El maximo diario de %s debe ser un numero." % NOMBRES_RED[red]
    if isinstance(valor, bool) or not 1 <= n <= TOPE_POR_DIA[red]:
        return None, "El maximo diario de %s va de 1 a %d." % (NOMBRES_RED[red], TOPE_POR_DIA[red])
    return n, None


def _limpiar_config(pedida, permisos, anterior=None):
    """(dict, None) o (None, mensaje). Una entrada por cada red que el agente puede publicar; las de redes sin permiso se descartan.
    Si al editar no se manda la configuracion de una red que ya la tenia, se conserva la anterior.
    TikTok sigue las reglas de Direct Post: la persona elige la privacidad (sin valor por defecto), enciende ella misma comentarios,
    duo y stitch (apagados si no dice nada) y acepta el consentimiento; el servidor anota cuando. Cada publicacion del agente en TikTok
    queda pendiente de la aprobacion de la persona (aprobacion siempre verdadera: la persona ve y confirma antes de que salga)."""
    pedida = pedida if isinstance(pedida, dict) else {}
    anterior = anterior if isinstance(anterior, dict) else {}
    salida = {}
    for red, permiso in REDES_PUBLICAR.items():
        if permiso not in permisos:
            continue
        c = pedida.get(red)
        if c is None and isinstance(anterior.get(red), dict):
            salida[red] = anterior[red]
            continue
        if c is None and red == "instagram":
            c = {}      # Instagram no tiene reglas propias: basta el permiso (tope diario por defecto)
        if not isinstance(c, dict):
            return None, "Falta configurar %s." % NOMBRES_RED[red]
        por_dia, error = _por_dia(red, c.get("max_por_dia"))
        if error:
            return None, error
        item = {"max_por_dia": por_dia}
        if red == "youtube":
            privacidad = c.get("privacidad") or "private"
            if privacidad not in PRIVACIDAD_YOUTUBE:
                return None, "La privacidad de YouTube no es valida."
            item["privacidad"] = privacidad
        elif red == "tiktok":
            if c.get("privacidad") not in PRIVACIDAD_TIKTOK:
                return None, "Para TikTok elige quien puede ver sus videos."
            for campo in ("comentarios", "duo", "stitch"):
                valor = c.get(campo, False)
                if not isinstance(valor, bool):
                    return None, "Comentarios, duo y stitch de TikTok son si o no."
                item[campo] = valor
            if c.get("consentimiento") is not True:
                return None, "Para TikTok debes aceptar el aviso de consentimiento."
            item.update({"privacidad": c["privacidad"], "consentimiento": True, "consentimiento_en": ahora(), "aprobacion": True})
        salida[red] = item
    skills = pedida["skills"] if "skills" in pedida else anterior.get("skills")     # skills, plantillas y procesos que la persona le dio a leer (opcional)
    if skills is not None:
        if not isinstance(skills, list) or any(not isinstance(s, str) for s in skills):
            return None, "Las skills son una lista de nombres."
        skills = list(dict.fromkeys(s.strip()[:40] for s in skills if s.strip()))[:30]
        if skills:
            salida["skills"] = skills
    return salida, None


def _vence(dias):
    """(fecha ISO o None, None) o (None, mensaje). dias vacio = sin vencimiento."""
    if dias in (None, ""):
        return None, None
    try:
        n = int(dias)
    except (TypeError, ValueError):
        return None, "La vigencia debe ser un numero de dias."
    if not 1 <= n <= MAX_DIAS_VIGENCIA:
        return None, "La vigencia va de 1 a %d dias." % MAX_DIAS_VIGENCIA
    return (datetime.now(timezone.utc) + timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ"), None


def _anotar(llave, grupo_id, accion, resultado, detalle=""):
    """Deja una linea en el registro. Si falla no tumba la llamada (la accion ya pudo hacerse)."""
    try:
        _db().run("INSERT INTO agentes_actividad (id, llave_id, usuario_id, grupo_id, accion, resultado, detalle, creado) "
                  "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  (nuevo_id(), llave["id"], llave["usuario_id"], grupo_id, accion[:120], resultado, (detalle or "")[:200], ahora()))
    except Exception as exc:  # noqa: BLE001
        print("[agentes] no pude anotar la actividad: %s" % type(exc).__name__)


# --------------------------------------------------------------------------- gestion (con la sesion de la persona)
def _con_llave(resp):
    resp.headers["Cache-Control"] = "no-store"     # la llave completa no debe quedar en caches
    return resp


def _propia(llave_id):
    u = current_user()
    return _db().uno("SELECT * FROM agentes_llaves WHERE id = %s AND usuario_id = %s", (llave_id, u["id"]))


@bp.get("/api/agentes")
def listar():
    u = current_user()
    filas = _db().run("SELECT * FROM agentes_llaves WHERE usuario_id = %s ORDER BY creada DESC, id", (u["id"],))
    permisos = [{"id": k, "texto": v["texto"], "disponible": v["disponible"]} for k, v in PERMISOS.items()
                if k not in SOLO_ADMIN or u["rol"] == "admin"]
    from . import agentes_pago      # import tardio: agentes_pago importa este modulo
    return jsonify({"agentes": [_publica(f) for f in filas], "permisos": permisos, "max": MAX_LLAVES,
                    "plan": agentes_pago.plan_publico(u), "precios": agentes_pago.precios_publicos(),
                    "limites": {"max_por_dia": TOPE_POR_DIA, "por_dia_defecto": POR_DIA_DEFECTO, "dias_vigencia": MAX_DIAS_VIGENCIA}})


@bp.post("/api/agentes")
def crear():
    """Cuerpo: {nombre?, grupos: [ids], permisos: [...], config: {facebook?, youtube?, tiktok?}, dias?}. Responde la llave UNA sola vez.
    `config` lleva las reglas de cada red que el agente puede publicar (ver _limpiar_config)."""
    u, db = current_user(), _db()
    d = request.get_json(silent=True) or {}
    nombre = _limpiar_nombre(d.get("nombre")) or NOMBRE_POR_DEFECTO
    grupos, error = _limpiar_grupos(u["id"], d.get("grupos"))
    if error:
        return _error(error, 400)
    permisos, error = _limpiar_permisos(d.get("permisos"), u)
    if error:
        return _error(error, 400)
    config, error = _limpiar_config(d.get("config"), permisos)
    if error:
        return _error(error, 400)
    vence, error = _vence(d.get("dias"))
    if error:
        return _error(error, 400)
    from . import agentes_pago      # import tardio: agentes_pago importa este modulo
    limite = agentes_pago.capacidad(u)      # administradores: MAX_LLAVES; los demas, lo que cubre su plan (0 sin plan)
    if limite == 0:
        return _error("Para conectar agentes necesitas activar tu plan de Agentes. Tus agentes anteriores se conservan.", 402, plan_requerido=True)
    if db.uno("SELECT COUNT(*) AS n FROM agentes_llaves WHERE usuario_id = %s AND estado IN ('activa', 'pausada')", (u["id"],))["n"] >= limite:
        return _error("Llegaste al maximo de %d agentes de tu plan. Revoca alguno o agrega agentes extra al plan." % limite, 400)
    llave = _nueva_llave()
    fila = {"id": nuevo_id(), "nombre": nombre, "ultimos4": llave[-4:], "grupos": json.dumps(grupos), "permisos": json.dumps(permisos),
            "config": json.dumps(config), "estado": "activa", "creada": ahora(), "vence": vence, "ultimo_uso": None, "revocada": None}
    db.run("INSERT INTO agentes_llaves (id, usuario_id, nombre, llave_hash, ultimos4, grupos, permisos, config, estado, creada, vence) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'activa', %s, %s)",
           (fila["id"], u["id"], nombre, _huella(llave), fila["ultimos4"], fila["grupos"], fila["permisos"], fila["config"], fila["creada"], vence))
    corte = (datetime.now(timezone.utc) - timedelta(days=DIAS_ACTIVIDAD)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("DELETE FROM agentes_actividad WHERE creado < %s", (corte,))
    return _con_llave(make_response(jsonify({"agente": _publica(fila), "llave": llave}), 201))


@bp.patch("/api/agentes/<llave_id>")
def cambiar(llave_id):
    """Cambia nombre, grupos, permisos y/o configuracion por red de una llave activa. La llave en si no cambia."""
    u = current_user()
    f = _propia(llave_id)
    if not f:
        return _error("Ese agente no existe.", 404)
    if f["estado"] == "revocada":
        return _error("Ese agente ya esta revocado.", 409)
    d = request.get_json(silent=True) or {}
    estado = f["estado"]
    if "activo" in d:                  # pausar / reanudar: en pausa la llave no sirve, pero conserva sus grupos y su configuracion
        if not isinstance(d["activo"], bool):
            return _error("Activo es true o false.", 400)
        estado = "activa" if d["activo"] else "pausada"
    nombre, grupos, permisos = f["nombre"], f["grupos"], f["permisos"]
    if "nombre" in d:
        nombre = _limpiar_nombre(d["nombre"]) or NOMBRE_POR_DEFECTO
    if "grupos" in d:
        lista, error = _limpiar_grupos(u["id"], d["grupos"], excepto_llave=f["id"])
        if error:
            return _error(error, 400)
        grupos = json.dumps(lista)
    if "permisos" in d:
        lista, error = _limpiar_permisos(d["permisos"], u)
        if error:
            return _error(error, 400)
        permisos = json.dumps(lista)
    config = f["config"]
    if "permisos" in d or "config" in d:        # los permisos y la configuracion de cada red tienen que cuadrar siempre
        nueva, error = _limpiar_config(d.get("config"), json.loads(permisos), json.loads(f["config"] or "{}"))
        if error:
            return _error(error, 400)
        config = json.dumps(nueva)
    _db().run("UPDATE agentes_llaves SET nombre = %s, grupos = %s, permisos = %s, config = %s, estado = %s WHERE id = %s",
              (nombre, grupos, permisos, config, estado, f["id"]))
    return jsonify({"agente": _publica(dict(f, nombre=nombre, grupos=grupos, permisos=permisos, config=config, estado=estado))})


@bp.post("/api/agentes/<llave_id>/rotar")
def rotar(llave_id):
    """Llave nueva para el mismo agente: la anterior deja de servir al instante. Se muestra una sola vez."""
    f = _propia(llave_id)
    if not f:
        return _error("Ese agente no existe.", 404)
    if f["estado"] == "revocada":
        return _error("Ese agente ya esta revocado.", 409)
    llave = _nueva_llave()
    _db().run("UPDATE agentes_llaves SET llave_hash = %s, ultimos4 = %s WHERE id = %s", (_huella(llave), llave[-4:], f["id"]))
    _anotar(f, None, "rotar llave", "ok", "La persona genero una llave nueva.")
    return _con_llave(make_response(jsonify({"agente": _publica(dict(f, ultimos4=llave[-4:])), "llave": llave})))


@bp.delete("/api/agentes/<llave_id>")
def revocar(llave_id):
    """Revoca la llave (deja de servir al instante). El agente y su actividad se quedan a la vista."""
    f = _propia(llave_id)
    if not f:
        return _error("Ese agente no existe.", 404)
    if f["estado"] != "revocada":
        _db().run("UPDATE agentes_llaves SET estado = 'revocada', revocada = %s WHERE id = %s", (ahora(), f["id"]))
        _db().run("UPDATE agentes_flujos SET activo = 0, actualizado = %s WHERE llave_id = %s", (ahora(), f["id"]))   # sin agente no corre nada
        _anotar(f, None, "revocar llave", "ok", "La persona revoco la llave.")
    return jsonify({"revocado": f["id"]})


@bp.get("/api/agentes/actividad")
def actividad():
    """Ultimas acciones de los agentes de la persona. ?agente=<id> filtra por uno; ?limite=1..200 (50 por defecto)."""
    u = current_user()
    try:
        limite = max(1, min(200, int(request.args.get("limite", 50))))
    except ValueError:
        limite = 50
    sql, params = "SELECT a.*, l.nombre AS agente FROM agentes_actividad a JOIN agentes_llaves l ON l.id = a.llave_id WHERE a.usuario_id = %s", [u["id"]]
    if request.args.get("agente"):
        sql, params = sql + " AND a.llave_id = %s", params + [request.args["agente"]]
    filas = _db().run(sql + " ORDER BY a.creado DESC, a.id LIMIT %d" % limite, params)
    return jsonify({"actividad": [{"id": f["id"], "agente_id": f["llave_id"], "agente": f["agente"], "grupo_id": f["grupo_id"],
                                   "accion": f["accion"], "resultado": f["resultado"], "detalle": f["detalle"], "creado": f["creado"]}
                                  for f in filas]})


# --------------------------------------------------------------------------- API del agente (Bearer, sin cookie)
def _sin_autorizacion(mensaje, estado=401):
    resp = make_response(jsonify({"error": mensaje}), estado)
    if estado == 401:
        resp.headers["WWW-Authenticate"] = "Bearer"
    return resp


def _autenticar():
    """(llave, None) si el Bearer es valido; (None, respuesta) si no. La llave trae grupos y permisos ya como listas."""
    ip = request.remote_addr or "?"
    t = time.time()
    fallos = [x for x in _FALLOS.get(ip, []) if t - x < VENTANA_FALLOS]
    if len(fallos) >= MAX_FALLOS_IP:
        _FALLOS[ip] = fallos
        return None, _sin_autorizacion("Demasiados intentos con llaves incorrectas. Espera unos minutos.", 429)
    partes = (request.headers.get("Authorization") or "").split(None, 1)
    llave = partes[1].strip() if len(partes) == 2 and partes[0].lower() == "bearer" else ""
    f = None
    if llave.startswith(PREFIJO_LLAVE) and len(llave) <= 200:
        # Mismas condiciones que current_user(): si al dueno lo bloquean o lo sacan de la lista de acceso, su llave deja de servir.
        f = _db().uno(
            "SELECT l.* FROM agentes_llaves l JOIN usuarios u ON u.id = l.usuario_id "
            "WHERE l.llave_hash = %s AND l.estado = 'activa' AND (l.vence IS NULL OR l.vence > %s) AND u.estado = 'activo' "
            "AND (u.rol = 'admin' OR 1 = %s OR EXISTS (SELECT 1 FROM correos_autorizados c WHERE c.email = u.email))",
            (_huella(llave), ahora(), 1 if current_app.config["DK"]["REGISTRO_ABIERTO"] else 0))
    if not f:
        fallos.append(t)
        _FALLOS[ip] = fallos
        if len(_FALLOS) > 1000:                       # que el registro de intentos no crezca sin limite
            for k in [k for k, v in _FALLOS.items() if not v or t - v[-1] >= VENTANA_FALLOS]:
                _FALLOS.pop(k, None)
        return None, _sin_autorizacion("Llave incorrecta, vencida o revocada.")
    from . import agentes_pago      # import tardio: agentes_pago importa este modulo
    if not agentes_pago.puede_usar(f["usuario_id"]):       # sin plan de Agentes la llave se conserva, pero no sirve hasta activarlo
        return None, _sin_autorizacion("El plan de Agentes de esta cuenta no está activo. Actívalo en Dedika para volver a usar tus agentes.", 402)
    usos = [x for x in _USOS.get(f["id"], []) if t - x < 60]
    if len(usos) >= MAX_USOS_MINUTO:
        _USOS[f["id"]] = usos
        return None, _sin_autorizacion("Demasiadas llamadas por minuto. Espera un momento.", 429)
    usos.append(t)
    _USOS[f["id"]] = usos
    if len(_USOS) > 2000:
        for k in [k for k, v in _USOS.items() if not v or t - v[-1] >= 60]:
            _USOS.pop(k, None)
    _db().run("UPDATE agentes_llaves SET ultimo_uso = %s WHERE id = %s", (ahora(), f["id"]))
    return dict(f, grupos=json.loads(f["grupos"]), permisos=json.loads(f["permisos"]), config=json.loads(f.get("config") or "{}")), None


def _grupo_permitido(llave, grupo_id):
    """El grupo debe estar en la llave Y seguir siendo del dueno (si lo borro, la llave ya no llega)."""
    if grupo_id not in llave["grupos"]:
        return False
    return bool(_db().uno("SELECT 1 AS hay FROM grupos WHERE id = %s AND usuario_id = %s AND interno = 0", (grupo_id, llave["usuario_id"])))


def agente_requerido(permiso=None):
    """Para las rutas del agente. `permiso` = el que pide la ruta (None: basta con una llave valida). Si la ruta lleva <grupo_id>,
    tambien se comprueba que la llave tenga ese grupo. Anota en el registro lo que se hizo, se nego o fallo."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(*a, **k):
            llave, respuesta = _autenticar()
            if respuesta is not None:
                return respuesta
            grupo_id = k.get("grupo_id")
            accion = "%s %s" % (request.method, request.url_rule.rule if request.url_rule else request.path)
            if permiso and permiso not in llave["permisos"]:
                _anotar(llave, grupo_id, accion, "denegado", "Falta el permiso: " + permiso)
                return _error("Esta llave no tiene el permiso '%s'." % permiso, 403)
            if grupo_id is not None and not _grupo_permitido(llave, grupo_id):
                _anotar(llave, grupo_id, accion, "denegado", "Grupo no permitido para esta llave.")
                return _error("Esta llave no tiene acceso a ese grupo.", 403)
            g.agente = llave
            resp = make_response(vista(*a, **k))
            _anotar(llave, grupo_id, accion, "ok" if resp.status_code < 400 else "error", "" if resp.status_code < 400 else "HTTP %d" % resp.status_code)
            return resp
        return envoltura
    return decorador


PUBLICACIONES_RUTA = "/api/agente/v1/grupos/{grupo_id}/publicaciones"
FLUJOS_RUTA = "/api/agente/v1/flujos"
HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
ESTILO_DEFECTO = {"fuente": "dedika", "tono": "cercano", "idioma": "es", "longitud": "media", "hashtags": "pocos", "emojis": True, "extra": ""}
MAX_EXTRA_ESTILO = 300
DIAS_FLUJO = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")
TOMAS_FLUJO = ("antiguo", "reciente", "aleatorio", "nombre")   # que video toma: mas antiguo, mas reciente, al azar, por orden de nombre
MOVER_DEFECTO = {"activo": True}      # el nodo Mover siempre apunta a YA PUBLICADOS: no hay subcarpeta que elegir (decision del dueno, 02/12)


def _opciones_estilo():
    from . import gemini_dedika   # import perezoso: gemini_dedika importa este modulo
    return {"tono": list(gemini_dedika.TONOS), "idioma": list(gemini_dedika.IDIOMAS),
            "longitud": list(gemini_dedika.LONGITUDES), "hashtags": list(gemini_dedika.HASHTAGS)}


def _cupo_flujos(llave):
    n = _db().uno("SELECT COUNT(*) AS n FROM agentes_flujos WHERE llave_id = %s", (llave["id"],))["n"]
    tope = FLUJOS_PLAN[PLAN_ACTUAL]
    return {"plan": PLAN_ACTUAL, "max": tope, "creados": n, "restantes": max(0, tope - n)}


def _redes_del_agente(llave, flujo=False):
    return [r for r, p in REDES_PUBLICAR.items() if p in llave["permisos"] and (not flujo or r in REDES_FLUJO)]


def _que_puede_hacer(llave):
    """Lo PRIMERO que recibe el agente al conectarse: todo lo que puede hacer con esta llave, con la ruta de cada accion y sus limites.
    Es su guia (su 'skill' de arranque): lo que no aparezca aqui no esta permitido."""
    acciones = {
        "leer": [{"metodo": "GET", "ruta": PUBLICACIONES_RUTA, "para": "Ver las publicaciones de un grupo suyo, con id del video y enlace."},
                 {"metodo": "GET", "ruta": PUBLICACIONES_RUTA + "/{red}/{post_id}/estado", "para": "Revisar UNA publicacion preguntando a la red su estado real."},
                 {"metodo": "GET", "ruta": "/api/agente/v1/grupos/{grupo_id}/videos/{red}", "para": "Listar los videos del canal de YouTube o la pagina de Facebook (pide tambien publicar_<red>)."}],
        "crear": [{"metodo": "POST", "ruta": PUBLICACIONES_RUTA, "para": "Publicar YA un video de Drive del grupo en las redes que tu llave puede publicar (Facebook, YouTube, TikTok e Instagram)."}],
        "programar": [{"metodo": "POST", "ruta": PUBLICACIONES_RUTA, "para": "Lo mismo que crear, pero con `cuando` (hora futura): deja el video programado en vez de publicarlo ya."}],
        "mover": [{"metodo": "PATCH", "ruta": PUBLICACIONES_RUTA + "/{red}/{post_id}", "para": "Cambiar la fecha de una publicacion que sigue en la app. Lo ya programado en Facebook o YouTube se cambia alli. Cuerpo: {cuando}."}],
        "estadisticas": [{"metodo": "GET", "ruta": "/api/agente/v1/grupos/{grupo_id}/estadisticas", "para": "Ver las estadisticas de un grupo suyo: seguidores, alcance, crecimiento, mejor video y lanzamientos."}],
        "conectar": [
            {"metodo": "GET", "ruta": "/api/agente/v1/skills/conectar-facebook", "para": "LEE ESTO PRIMERO: los pasos y reglas para conectar Facebook."},
            {"metodo": "GET", "ruta": "/api/agente/v1/facebook/app", "para": "Ver si ya registro su app de Meta y los datos que hay que poner en Meta."},
            {"metodo": "PUT", "ruta": "/api/agente/v1/facebook/app", "para": "Registrar su app de Meta. Cuerpo: {app_id, app_secret}."},
            {"metodo": "GET", "ruta": "/api/agente/v1/grupos/{grupo_id}/facebook", "para": "Ver que pagina tiene conectada un grupo."},
            {"metodo": "POST", "ruta": "/api/agente/v1/grupos/{grupo_id}/facebook", "para": "Conectar la pagina. Cuerpo: {pagina_id, token, nombre?, instagram?}."},
        ],
        "flujos": [
            {"metodo": "GET", "ruta": FLUJOS_RUTA, "para": "Ver sus flujos y cuantos mas puede crear."},
            {"metodo": "POST", "ruta": FLUJOS_RUTA, "para": "Crear un flujo (solo si su plan todavia lo permite)."},
            {"metodo": "PATCH", "ruta": FLUJOS_RUTA + "/{flujo_id}", "para": "Cambiar nombre, horarios, carpeta, estilo o redes de un flujo."},
            {"metodo": "POST", "ruta": FLUJOS_RUTA + "/{flujo_id}/pausar", "para": "Pausar un flujo sin borrarlo."},
            {"metodo": "POST", "ruta": FLUJOS_RUTA + "/{flujo_id}/activar", "para": "Volver a activar un flujo pausado."},
            {"metodo": "DELETE", "ruta": FLUJOS_RUTA + "/{flujo_id}", "para": "Borrar un flujo para siempre."},
        ],
    }
    lista = []
    for p in llave["permisos"]:
        if p not in PERMISOS:
            continue
        item = {"id": p, "texto": PERMISOS[p]["texto"], "disponible": PERMISOS[p]["disponible"], "acciones": acciones.get(p, [])}
        if not PERMISOS[p]["disponible"]:
            item["nota"] = "Todavia no existe en la API: no intentes usarlo."
        if p in REDES_PUBLICAR.values() and PERMISOS[p]["disponible"]:
            item["nota"] = "Se usa con la accion de crear publicacion: sin este permiso no puedes publicar en esa red."
        if p == "crear":
            redes = [r for r in _redes_del_agente(llave) if r in ("facebook", "youtube", "tiktok", "instagram")]
            item["limites"] = {"redes": redes, "max_por_dia": {r: llave["config"].get(r, {}).get("max_por_dia") for r in redes},
                               "privacidad_youtube": llave["config"].get("youtube", {}).get("privacidad")}
            item["forma"] = {
                "archivo_id": "Id del video dentro de DEDIKA APP en el Drive del grupo (obligatorio).",
                "facebook": "Opcional: {descripcion}. Solo si tu llave puede publicar en Facebook.",
                "tiktok": "Opcional: {descripcion, portada_segundo (momento del video que sale de portada)}. Solo si tu llave puede publicar en TikTok. Privacidad, comentarios, duo y stitch los fijo la persona; sale YA (sin `cuando`).",
                "instagram": "Opcional: {descripcion}. Solo si tu llave puede publicar en Instagram. Sube un Reel y sale YA (sin `cuando`).",
                "youtube": "Opcional: {titulo, descripcion, tags, miniatura_id (id de una imagen JPG o PNG de hasta 2 MB dentro de DEDIKA APP)}. La privacidad la fija la persona, no tu agente.",
                "cuando": "Opcional: hora futura en ISO 8601 (ej. 2026-12-05T18:30; sin zona es la hora local de la app), a 2 minutos o mas. Pide el permiso programar.",
                "nota": "Manda al menos una red. Sale ya; con `cuando` queda programada (Facebook y YouTube; TikTok e Instagram solo salen ya).",
            }
            item["nota"] = "Una red que falla no frena a la otra. Respeta el tope diario por red que fijo la persona."
        if p == "programar":
            item["forma"] = {"cuando": "Hora futura en ISO 8601 (ej. 2026-12-05T18:30; sin zona es la hora local de la app), a 2 minutos o mas. Va en el mismo cuerpo que crear."}
            item["nota"] = "Necesitas tambien crear y el permiso de cada red. El tope diario (max_por_dia) cuenta por el dia de la hora programada."
        if p == "estadisticas":
            item["nota"] = "Solo lectura de lo que la app ya guardo: las redes se leen una vez al dia, no al llamar. Un valor null es que la red no lo entrego, no un cero."
        if p == "conectar":
            item["nota"] = "Antes de empezar lee la skill conectar-facebook. La persona inicia sesion y autoriza; nunca reemplazas una app o pagina ya conectada."
        if p == "mover":
            item["forma"] = {"red": "facebook o youtube (va en la ruta).", "post_id": "Id de la publicacion, de la respuesta al programar o de GET .../publicaciones (va en la ruta).",
                             "cuando": "Hora futura en ISO 8601, a 2 minutos o mas (va en el cuerpo)."}
            item["nota"] = "Lo ya programado en Facebook o YouTube se cambia alli (409). Solo mueve las que siguen en la app o vencidas, en redes que tu llave puede publicar. El tope diario cuenta por el dia nuevo."
        if p == "flujos":
            redes = _redes_del_agente(llave, flujo=True)
            op = _opciones_estilo()
            item["limites"] = dict(_cupo_flujos(llave), horarios_max=MAX_HORARIOS_FLUJO,
                                   max_por_dia={r: llave["config"].get(r, {}).get("max_por_dia") for r in redes})
            item["forma"] = {
                "nombre": "Texto de hasta %d letras; no puede repetirse en tu agente." % MAX_NOMBRE_FLUJO,
                "horarios": "Lista de 1 a %d horas 'HH:MM' (24 horas), sin repetir. Cada horario publica 1 video por red." % MAX_HORARIOS_FLUJO,
                "carpeta": {"grupo_id": "Uno de tus grupos.", "id": "Id de la carpeta de Drive de ese grupo.", "ruta": "Texto para mostrar, ej. 'DEDIKA APP / Videos'."},
                "estilo": dict(op, fuente=["dedika", "propia"], emojis="true o false", extra="Hasta %d letras (opcional)." % MAX_EXTRA_ESTILO),
                "redes": "Lista con las redes de %s." % (", ".join(redes) if redes else "(ninguna: esta llave no puede publicar en redes)"),
                "dias": "Opcional. Lista con al menos uno de: %s. Por defecto, todos." % ", ".join(DIAS_FLUJO),
                "toma": "Opcional. Que video toma de la carpeta: %s (mas antiguo, mas reciente, al azar, por orden de nombre). Por defecto, antiguo." % ", ".join(TOMAS_FLUJO),
                "adaptar": "Opcional, true o false. Con true se escribe una descripcion distinta por red (cuenta un uso del cupo de Gemini por red). Por defecto, true.",
                "mover": {"activo": "true (por defecto): al publicar, mover el video a YA PUBLICADOS (siempre esa carpeta; no se elige otra)."},
            }
            item["nota"] = "Los flujos se guardan, se pausan y se borran. Los activos se ejecutan solos a su hora (hora local de la app); sin video nuevo, ese horario se salta."
        lista.append(item)
    return lista


@bp.get("/api/agente/v1/yo")
@agente_requerido()
def yo():
    """Quien es este agente y, ante todo, TODO lo que puede hacer (`puede_hacer`): es lo primero que debe leer al conectarse."""
    llave = g.agente
    grupos = []
    for gid in llave["grupos"]:
        f = _db().uno("SELECT id, nombre, redes FROM grupos WHERE id = %s AND usuario_id = %s AND interno = 0", (gid, llave["usuario_id"]))
        if f:
            grupos.append({"id": f["id"], "nombre": f["nombre"], "redes": json.loads(f["redes"])})
    return jsonify({"empieza_aqui": "Esto es todo lo que puedes hacer con esta llave. Leelo primero: cada habilidad trae su ruta y sus limites. "
                                    "Lo que no aparezca en `puede_hacer` no esta permitido.",
                    "puede_hacer": _que_puede_hacer(llave),
                    "agente": {"id": llave["id"], "nombre": llave["nombre"], "vence": llave["vence"]},
                    "permisos": [{"id": p, "disponible": PERMISOS[p]["disponible"]} for p in llave["permisos"] if p in PERMISOS],
                    "reglas": llave["config"],      # lo que la persona fijo por red: el agente debe respetarlo en cada publicacion
                    "grupos": grupos})


@bp.get("/api/agente/v1")
@bp.get("/api/agente/v1/")
def indice():
    """Sin llave: solo dice por donde empezar (para quien prueba la direccion y solo ve 404 o 401)."""
    return jsonify({"api": "dedika-agentes", "version": "v1",
                    "empieza_aqui": ["GET /api/agente/v1/ping", "GET /api/agente/v1/yo", "GET /api/agente/v1/docs"],
                    "autenticacion": "Authorization: Bearer dk_ag_..."})


@bp.get("/api/agente/v1/ping")
@agente_requerido()
def ping():
    """Comprobacion en una llamada: si responde 200, la ruta y la llave funcionan."""
    return jsonify({"ok": True, "version": "v1", "agente": {"id": g.agente["id"], "nombre": g.agente["nombre"]}, "hora": ahora()})


@bp.get("/api/agente/v1/docs")
@agente_requerido()
def docs():
    """La documentacion de la API en JSON (el mismo catalogo de la pestana Documentacion)."""
    return jsonify(CATALOGO_API)


# --------------------------------------------------------------------------- flujos del agente (permiso "flujos")
def _limpiar_estilo(pedido, anterior, usuario_id):
    """(estilo, None) o (None, mensaje). Lo que no se manda se queda como estaba (o con el valor por defecto)."""
    if pedido is None:
        pedido = {}
    if not isinstance(pedido, dict):
        return None, "El estilo debe ser un objeto."
    est = dict(ESTILO_DEFECTO, **(anterior if isinstance(anterior, dict) else {}))
    op = _opciones_estilo()
    for campo in ("tono", "idioma", "longitud", "hashtags"):
        if campo in pedido:
            if pedido[campo] not in op[campo]:
                return None, "El %s del estilo no es valido. Opciones: %s." % (campo, ", ".join(op[campo]))
            est[campo] = pedido[campo]
    if "fuente" in pedido:
        if pedido["fuente"] not in ("dedika", "propia"):
            return None, "La fuente del estilo es 'dedika' o 'propia'."
        est["fuente"] = pedido["fuente"]
    if "emojis" in pedido:
        if not isinstance(pedido["emojis"], bool):
            return None, "Los emojis del estilo son true o false."
        est["emojis"] = pedido["emojis"]
    if "extra" in pedido:
        est["extra"] = " ".join(str(pedido["extra"] or "").split())[:MAX_EXTRA_ESTILO]
    if est["fuente"] == "propia" and not _db().uno("SELECT 1 AS hay FROM claves WHERE usuario_id = %s AND servicio = 'gemini'", (usuario_id,)):
        return None, "Para usar la API de Gemini propia, la persona debe conectarla primero en Ajustes."
    return est, None


def _limpiar_extras(d, previo, redes):
    """(extras, None) o (None, mensaje): dias activos, que video toma, adaptar por red y mover a publicados.
    Lo que no se manda se conserva (o toma su valor por defecto en un flujo nuevo). `redes` = las redes ya validadas del flujo."""
    dias = d["dias"] if "dias" in d else previo.get("dias", list(DIAS_FLUJO))
    if not isinstance(dias, list) or not dias or any(x not in DIAS_FLUJO for x in dias):
        return None, "Los dias son una lista con al menos uno de: %s." % ", ".join(DIAS_FLUJO)
    toma = d["toma"] if "toma" in d else previo.get("toma", "antiguo")
    if toma not in TOMAS_FLUJO:
        return None, "Que video toma: %s." % ", ".join(TOMAS_FLUJO)
    adaptar = d["adaptar"] if "adaptar" in d else previo.get("adaptar", True)
    if not isinstance(adaptar, bool):
        return None, "Adaptar por red es true o false."

    mov = {"activo": (previo.get("mover") or {}).get("activo", MOVER_DEFECTO["activo"])}    # solo se guarda activo: siempre va a YA PUBLICADOS
    pedido = d.get("mover")
    if pedido is not None:
        if not isinstance(pedido, dict):
            return None, "Mover debe ser un objeto {activo}."
        if "activo" in pedido:
            mov["activo"] = pedido["activo"]                  # un `nombre` que mande un cliente viejo se ignora
    if not isinstance(mov["activo"], bool):
        return None, "En mover, activo es true o false."
    return {"dias": [x for x in DIAS_FLUJO if x in dias], "toma": toma, "adaptar": adaptar, "mover": mov}, None


def _limpiar_flujo(llave, d, actual=None):
    """(nombre, datos, None) o (None, None, mensaje). Al editar, lo que no se manda se conserva. Las mismas reglas que la pantalla de flujos."""
    previo = json.loads(actual["datos"]) if actual else {}
    nombre = " ".join(str(d.get("nombre", actual["nombre"] if actual else "")).split())[:MAX_NOMBRE_FLUJO]
    if not nombre:
        return None, None, "Ponle un nombre al flujo."
    otros = _db().run("SELECT nombre FROM agentes_flujos WHERE llave_id = %s AND id <> %s", (llave["id"], actual["id"] if actual else ""))
    if nombre.lower() in {o["nombre"].lower() for o in otros}:
        return None, None, "Este agente ya tiene un flujo con ese nombre."
    horarios = d["horarios"] if "horarios" in d else previo.get("horarios")
    if not isinstance(horarios, list) or not 1 <= len(horarios) <= MAX_HORARIOS_FLUJO or any(not isinstance(h, str) or not HORA.match(h) for h in horarios):
        return None, None, "Los horarios son una lista de 1 a %d horas con formato HH:MM (24 horas)." % MAX_HORARIOS_FLUJO
    if len(set(horarios)) != len(horarios):
        return None, None, "Hay horarios repetidos."
    horarios = sorted(horarios)
    carpeta = d["carpeta"] if "carpeta" in d else previo.get("carpeta")
    if not isinstance(carpeta, dict) or not all(isinstance(carpeta.get(k), str) and carpeta[k].strip() for k in ("grupo_id", "id", "ruta")):
        return None, None, "Falta la carpeta de Drive: {grupo_id, id, ruta}."
    if not _grupo_permitido(llave, carpeta["grupo_id"]):
        return None, None, "Esta llave no tiene acceso a ese grupo."
    carpeta = {"grupo_id": carpeta["grupo_id"], "id": carpeta["id"].strip()[:200], "ruta": carpeta["ruta"].strip()[:300]}
    estilo, error = _limpiar_estilo(d.get("estilo"), previo.get("estilo"), llave["usuario_id"])
    if error:
        return None, None, error
    permitidas = _redes_del_agente(llave, flujo=True)
    redes = d["redes"] if "redes" in d else previo.get("redes")
    if not permitidas:
        return None, None, "Esta llave no puede publicar en ninguna red."
    if not isinstance(redes, list) or not redes or any(r not in permitidas for r in redes):
        return None, None, "Elige al menos una red de las que puedes publicar: %s." % ", ".join(permitidas)
    redes = [r for r in permitidas if r in redes]
    for r in redes:
        tope = llave["config"].get(r, {}).get("max_por_dia")
        if tope and len(horarios) > tope:
            return None, None, "Con %d horarios superas el maximo diario de %s (%d)." % (len(horarios), NOMBRES_RED[r], tope)
    extras, error = _limpiar_extras(d, previo, redes)
    if error:
        return None, None, error
    return nombre, dict({"horarios": horarios, "carpeta": carpeta, "estilo": estilo, "redes": redes}, **extras), None


def _flujo_publico(f):
    base = {"dias": list(DIAS_FLUJO), "toma": "antiguo", "adaptar": True, "mover": dict(MOVER_DEFECTO)}   # flujos hechos antes de estos nodos
    datos = json.loads(f["datos"])
    datos.pop("comentario", None)   # el primer comentario se quito del producto
    if isinstance(datos.get("mover"), dict):
        datos["mover"] = {"activo": datos["mover"].get("activo", True)}     # flujos guardados con nombre de subcarpeta: ya no existe
    return dict(base, **datos, id=f["id"], nombre=f["nombre"], activo=bool(f["activo"]), creado=f["creado"], actualizado=f["actualizado"])


def _flujo_propio(flujo_id):
    return _db().uno("SELECT * FROM agentes_flujos WHERE id = %s AND llave_id = %s", (flujo_id, g.agente["id"]))


@bp.get("/api/agente/v1/flujos")
@agente_requerido("flujos")
def flujos_listar():
    filas = _db().run("SELECT * FROM agentes_flujos WHERE llave_id = %s ORDER BY creado, id", (g.agente["id"],))
    return jsonify({"flujos": [_flujo_publico(f) for f in filas], "cupo": _cupo_flujos(g.agente)})


@bp.post("/api/agente/v1/flujos")
@agente_requerido("flujos")
def flujos_crear():
    llave = g.agente
    cupo = _cupo_flujos(llave)
    if cupo["restantes"] <= 0:
        return _error("Tu plan permite %d %s por agente y ya los tienes. Borra uno o sube de plan para crear otro." % (
            cupo["max"], "flujo" if cupo["max"] == 1 else "flujos"), 403, cupo=cupo)
    nombre, datos, error = _limpiar_flujo(llave, request.get_json(silent=True) or {})
    if error:
        return _error(error, 400)
    fila = {"id": nuevo_id(), "nombre": nombre, "datos": json.dumps(datos), "activo": 1, "creado": ahora(), "actualizado": ahora()}
    _db().run("INSERT INTO agentes_flujos (id, llave_id, usuario_id, nombre, datos, activo, creado, actualizado) VALUES (%s, %s, %s, %s, %s, 1, %s, %s)",
              (fila["id"], llave["id"], llave["usuario_id"], nombre, fila["datos"], fila["creado"], fila["actualizado"]))
    return jsonify({"flujo": _flujo_publico(fila), "cupo": _cupo_flujos(llave)}), 201


@bp.patch("/api/agente/v1/flujos/<flujo_id>")
@agente_requerido("flujos")
def flujos_cambiar(flujo_id):
    f = _flujo_propio(flujo_id)
    if not f:
        return _error("Ese flujo no existe.", 404)
    nombre, datos, error = _limpiar_flujo(g.agente, request.get_json(silent=True) or {}, actual=f)
    if error:
        return _error(error, 400)
    nuevo = dict(f, nombre=nombre, datos=json.dumps(datos), actualizado=ahora())
    _db().run("UPDATE agentes_flujos SET nombre = %s, datos = %s, actualizado = %s WHERE id = %s", (nombre, nuevo["datos"], nuevo["actualizado"], f["id"]))
    return jsonify({"flujo": _flujo_publico(nuevo), "cupo": _cupo_flujos(g.agente)})


def _poner_activo(flujo_id, activo):
    f = _flujo_propio(flujo_id)
    if not f:
        return _error("Ese flujo no existe.", 404)
    _db().run("UPDATE agentes_flujos SET activo = %s, actualizado = %s WHERE id = %s", (1 if activo else 0, ahora(), f["id"]))
    return jsonify({"flujo": _flujo_publico(dict(f, activo=1 if activo else 0)), "cupo": _cupo_flujos(g.agente)})


@bp.post("/api/agente/v1/flujos/<flujo_id>/pausar")
@agente_requerido("flujos")
def flujos_pausar(flujo_id):
    return _poner_activo(flujo_id, False)


@bp.post("/api/agente/v1/flujos/<flujo_id>/activar")
@agente_requerido("flujos")
def flujos_activar(flujo_id):
    return _poner_activo(flujo_id, True)


@bp.delete("/api/agente/v1/flujos/<flujo_id>")
@agente_requerido("flujos")
def flujos_borrar(flujo_id):
    f = _flujo_propio(flujo_id)
    if not f:
        return _error("Ese flujo no existe.", 404)
    _db().run("DELETE FROM agentes_flujos WHERE id = %s", (f["id"],))
    return jsonify({"borrado": f["id"], "cupo": _cupo_flujos(g.agente)})


# --------------------------------------------------------------------------- flujos desde la pantalla (sesion de la persona)
def _agente_de_sesion(llave_id):
    """None si el agente es de la persona y puede tener flujos (y deja `g.agente` listo, con listas); si no, la respuesta de error.
    Las rutas de abajo reutilizan las MISMAS funciones del agente por API: mismas reglas, mismo limite por plan, misma validacion."""
    f = _propia(llave_id)
    if not f:
        return _error("Ese agente no existe.", 404)
    if f["estado"] == "revocada":
        return _error("Ese agente ya esta revocado.", 409)
    permisos = json.loads(f["permisos"])
    if "flujos" not in permisos:
        return _error("Ese agente no tiene el permiso de flujos.", 403)
    g.agente = dict(f, grupos=json.loads(f["grupos"]), permisos=permisos, config=json.loads(f.get("config") or "{}"))
    return None


@bp.get("/api/agentes/<llave_id>/flujos")
def pantalla_flujos_listar(llave_id):
    return _agente_de_sesion(llave_id) or flujos_listar.__wrapped__()


@bp.post("/api/agentes/<llave_id>/flujos")
def pantalla_flujos_crear(llave_id):
    return _agente_de_sesion(llave_id) or flujos_crear.__wrapped__()


@bp.patch("/api/agentes/<llave_id>/flujos/<flujo_id>")
def pantalla_flujos_cambiar(llave_id, flujo_id):
    return _agente_de_sesion(llave_id) or flujos_cambiar.__wrapped__(flujo_id)


@bp.post("/api/agentes/<llave_id>/flujos/<flujo_id>/pausar")
def pantalla_flujos_pausar(llave_id, flujo_id):
    return _agente_de_sesion(llave_id) or flujos_pausar.__wrapped__(flujo_id)


@bp.post("/api/agentes/<llave_id>/flujos/<flujo_id>/activar")
def pantalla_flujos_activar(llave_id, flujo_id):
    return _agente_de_sesion(llave_id) or flujos_activar.__wrapped__(flujo_id)


@bp.delete("/api/agentes/<llave_id>/flujos/<flujo_id>")
def pantalla_flujos_borrar(llave_id, flujo_id):
    return _agente_de_sesion(llave_id) or flujos_borrar.__wrapped__(flujo_id)


@bp.get("/api/agente/v1/grupos/<grupo_id>/publicaciones")
@agente_requerido("leer")
def publicaciones(grupo_id):
    """Publicaciones del grupo en Facebook, YouTube, TikTok e Instagram (con id del video y enlace), de la mas reciente a la mas antigua.
    ?red= filtra una red; ?limite= (1 a 100, por defecto 30) y ?desde= pasan las paginas. Solo lectura."""
    red_pedida = request.args.get("red") or None
    if red_pedida and red_pedida not in REDES_PUBLICAR:
        return _error("`red` debe ser facebook, youtube, tiktok o instagram.", 400)
    try:
        limite, desde = int(request.args.get("limite") or 30), int(request.args.get("desde") or 0)
    except ValueError:
        return _error("`limite` y `desde` son numeros enteros.", 400)
    if not 1 <= limite <= 100 or not 0 <= desde <= 5000:
        return _error("`limite` va de 1 a 100 y `desde` de 0 a 5000.", 400)
    db, salida = _db(), []
    for red, tabla in (("facebook", "facebook_posts"), ("youtube", "youtube_posts"), ("tiktok", "tiktok_oficial_posts"), ("instagram", "instagram_posts")):
        if red_pedida and red != red_pedida:
            continue
        for f in db.run("SELECT * FROM %s WHERE grupo_id = %%s ORDER BY programada_para DESC, id LIMIT %d" % (tabla, desde + limite + 1), (grupo_id,)):
            salida.append({"red": red, "id": f["id"], "archivo": f["archivo"], "archivo_id": f["archivo_id"], "titulo": f.get("titulo"),
                           "programada_para": f["programada_para"], "estado": f["estado"], "mensaje": f["mensaje"],
                           "video_id": f["video_id"], "url": f.get("url"), "publish_id": f.get("publish_id")})
    salida.sort(key=lambda x: x["programada_para"] or "", reverse=True)
    return jsonify({"publicaciones": salida[desde:desde + limite], "siguiente": desde + limite if len(salida) > desde + limite else None})


def _publicadas_el_dia(red, grupo_id, dia, excepto=None):
    """Cuantas publicaciones de esa red caen en ese dia (AAAA-MM-DD, hora local de la app) en el grupo, sin contar las canceladas: cuenta para el
    tope diario de la llave. Usa programada_para (hora local ISO): una programada cuenta en el dia de su hora, y una que sale ya, en hoy."""
    tabla = {"facebook": "facebook_posts", "instagram": "instagram_posts"}.get(red, "youtube_posts")
    return _db().uno("SELECT COUNT(*) AS n FROM %s WHERE grupo_id = %%s AND programada_para LIKE %%s AND estado <> 'cancelado' AND id <> %%s" % tabla,
                     (grupo_id, dia + "%", excepto or ""))["n"]      # `excepto`: la que se esta moviendo no cuenta contra si misma


def _publicadas_hoy(red, grupo_id):
    from . import tiktok_publicar as tp
    return _publicadas_el_dia(red, grupo_id, tp._iso(tp._now(current_app.config["DK"]))[:10])


def _tiktok_hoy(grupo_id):
    """Cuantas veces se publico en TikTok desde llaves de este grupo hoy (hora local de la app). TikTok oficial no guarda publicaciones en una
    tabla: cada una queda anotada en agentes_actividad (accion tiktok.publicado), y de ahi sale el tope diario."""
    from . import tiktok_publicar as tp
    tz = tp._tz(current_app.config["DK"])
    local = datetime.now(tz) if tz else datetime.now().astimezone()
    inicio = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _db().uno("SELECT COUNT(*) AS n FROM agentes_actividad WHERE grupo_id = %s AND accion = 'tiktok.publicado' AND resultado = 'ok' "
                     "AND creado >= %s", (grupo_id, inicio))["n"]


def _portada_ms(datos):
    """Momento del video que TikTok usa de portada (su API no acepta una imagen aparte)."""
    try:
        return max(0, min(int(float(datos.get("portada_segundo") or 0) * 1000), 3600000))
    except (TypeError, ValueError, OverflowError):
        return 0


def _publicar_tiktok(llave, grupo_id, archivo_id, datos, reglas):
    """Publica YA un video de Drive en la cuenta OFICIAL de TikTok del grupo (Direct Post), con lo que la persona fijo al crear la llave:
    privacidad, comentarios, duo y stitch (el agente solo manda la descripcion). Devuelve el dict de resultado de esa red."""
    import tempfile
    from . import tiktok_oficial as tto, tiktok_publicar as tp
    cuenta = tto.cuenta_de_grupo(grupo_id, llave["usuario_id"])
    if not cuenta:
        return {"ok": False, "error": "Este grupo no tiene TikTok conectado: la persona debe conectarlo en la app (/cuenta)."}
    ajustes = {"title": str(datos.get("descripcion") or "")[:2200], "privacy_level": reglas["privacidad"],
               "disable_comment": not reglas.get("comentarios"), "disable_duet": not reglas.get("duo"),
               "disable_stitch": not reglas.get("stitch"), "video_cover_timestamp_ms": _portada_ms(datos)}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            ruta, _nombre = tp._bajar(current_app._get_current_object(), grupo_id, archivo_id, tmp)
        except tp.BPError as e:
            return {"ok": False, "error": str(e)}
        mime = "video/quicktime" if ruta.suffix.lower() == ".mov" else "video/mp4"
        with open(ruta, "rb") as fh:
            def leer(ini, fin):
                fh.seek(ini)
                return fh.read(fin - ini)
            try:
                publish_id, mensaje = tto.publicar_video(cuenta, ruta.stat().st_size, leer, mime, ajustes)
            except tto.TikTokError as e:
                return {"ok": False, "error": str(e)}
    tto.guardar_estado(publish_id, archivo_id=archivo_id, archivo=_nombre)
    _anotar(llave, grupo_id, "tiktok.publicado", "ok", archivo_id)
    return {"ok": True, "id": tto.id_propio(publish_id) or publish_id, "publish_id": publish_id, "mensaje": mensaje}


@bp.post("/api/agente/v1/grupos/<grupo_id>/publicaciones")
@agente_requerido("crear")
def publicaciones_crear(grupo_id):
    """Publica YA un video de Drive del grupo en Facebook y/o YouTube. Cuerpo: {archivo_id, facebook?: {descripcion}, youtube?: {titulo, descripcion, tags, miniatura_id}, tiktok?: {descripcion, portada_segundo}}.
    Cada red pide su permiso publicar_<red>; la privacidad de YouTube y el tope diario son los que fijo la persona en la llave.
    Con `cuando` (ISO 8601, hora futura) y el permiso programar, la deja programada en vez de publicarla ya.
    Una red que falla no frena a la otra. TikTok sale YA (no se programa todavia) por el sistema oficial, con la privacidad,
    comentarios, duo y stitch que la persona fijo al crear la llave (y el consentimiento que acepto entonces)."""
    from . import drive, facebook_publicar as fbp, instagram_publicar as igp, youtube_publicar as ytp   # import perezoso: esos modulos no deben cargar este
    llave, app, db = g.agente, current_app._get_current_object(), _db()
    j = request.get_json(silent=True) or {}
    archivo_id = str(j.get("archivo_id") or "").strip()
    if not archivo_id:
        return _error("Falta archivo_id: el id del video dentro de DEDIKA APP en el Drive del grupo.", 400)
    tp, cfg = fbp.tp, app.config["DK"]
    cuando, hora = str(j.get("cuando") or "").strip() or None, None
    if cuando:
        if "programar" not in llave["permisos"]:
            return _error("Esta llave no puede programar (le falta el permiso programar). Sin `cuando` la publicacion sale ya.", 403)
        try:
            hora = tp._parse_cuando(cfg, cuando)
        except (TypeError, ValueError):
            return _error("`cuando` no es una fecha valida. Usa ISO 8601, por ejemplo 2026-12-05T18:30 (sin zona es la hora local de la app).", 400)
        if hora < tp._now(cfg) + timedelta(minutes=2):
            return _error("`cuando` ya paso o esta a menos de 2 minutos: elige una hora futura.", 400)
    pedidas = [r for r in ("facebook", "youtube", "tiktok", "instagram") if isinstance(j.get(r), dict)]
    if not pedidas:
        return _error("Elige al menos una red: facebook, youtube, tiktok o instagram.", 400)
    if "tiktok" in pedidas and cuando:
        return _error("Programar en TikTok todavia no existe: publica ya (sin `cuando`).", 400)
    if "instagram" in pedidas and cuando:
        return _error("Programar en Instagram todavia no existe: publica ya (sin `cuando`).", 400)
    for red in pedidas:
        if REDES_PUBLICAR[red] not in llave["permisos"] or red not in llave["config"]:
            return _error("Esta llave no puede publicar en %s (le falta el permiso %s)." % (NOMBRES_RED[red], REDES_PUBLICAR[red]), 403)
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))
    if not c:
        return _error("Este grupo todavia no tiene Drive conectado.", 409)
    try:
        cadena = drive._cadena(c, archivo_id)      # falla si el archivo no esta dentro de DEDIKA APP de este grupo
    except drive.DriveError as e:
        return _error(e.mensaje, e.estado, reautorizar=bool(e.reautorizar))
    archivo = (cadena[-1].get("nombre") if cadena else "") or "video"
    resultado = {}
    for red in pedidas:
        datos, reglas = j[red], llave["config"][red]
        if red == "tiktok":
            usadas = _tiktok_hoy(grupo_id)
        else:
            usadas = _publicadas_el_dia(red, grupo_id, tp._iso(hora)[:10]) if hora else _publicadas_hoy(red, grupo_id)
        if usadas >= reglas["max_por_dia"]:
            resultado[red] = {"ok": False, "error": "Tope diario de %s alcanzado (%d por dia, lo fijo la persona)%s." % (
                NOMBRES_RED[red], reglas["max_por_dia"], " para ese dia" if hora else "")}
            continue
        if red == "tiktok":
            resultado[red] = _publicar_tiktok(llave, grupo_id, archivo_id, datos, reglas)
            continue
        if red == "facebook":
            pid, error = fbp.programar(app, grupo_id, archivo_id, archivo, str(datos.get("descripcion") or ""), cuando=cuando)
        elif red == "instagram":
            pid, error = igp.programar(app, grupo_id, archivo_id, archivo, str(datos.get("descripcion") or ""))
        else:
            tags = datos.get("tags") or []
            if isinstance(tags, str):
                tags = tags.replace("\n", ",").split(",")
            miniatura = str(datos.get("miniatura_id") or "").strip() or None
            if miniatura:
                try:
                    drive._cadena(c, miniatura)      # la imagen tambien tiene que estar dentro de DEDIKA APP
                except drive.DriveError as e:
                    resultado[red] = {"ok": False, "error": "miniatura_id: " + e.mensaje}
                    continue
            pid, error = ytp.programar(app, grupo_id, archivo_id, archivo, str(datos.get("titulo") or ""), str(datos.get("descripcion") or ""),
                                       tags, reglas.get("privacidad"), cuando=cuando, miniatura_id=miniatura)
        if error:
            resultado[red] = {"ok": False, "error": error}
        elif hora:
            resultado[red] = {"ok": True, "id": pid, "programada_para": tp._iso(hora),
                              "mensaje": "Programado para %s. Revisalo con GET .../publicaciones." % tp._iso(hora).replace("T", " ")[:16]}
        else:
            resultado[red] = {"ok": True, "id": pid, "mensaje": "Enviando ahora. Revisalo con GET .../publicaciones."}
    algo = any(r["ok"] for r in resultado.values())
    return make_response(jsonify({"archivo": archivo, "resultado": resultado}), 201 if algo else 409)


@bp.patch("/api/agente/v1/grupos/<grupo_id>/publicaciones/<red>/<post_id>")
@agente_requerido("mover")
def publicaciones_mover(grupo_id, red, post_id):
    """Cambia la fecha de una publicacion programada (o vencida) de Facebook o YouTube. Cuerpo: {cuando} (ISO 8601, hora futura).
    Hace falta el permiso mover y poder publicar en esa red; el tope diario cuenta por el dia nuevo. Solo las que aun no salen."""
    from . import tiktok_publicar as tp
    llave, app, db = g.agente, current_app._get_current_object(), _db()
    if red not in ("facebook", "youtube"):
        return _error("Solo se pueden mover publicaciones de facebook o youtube.", 400)
    if REDES_PUBLICAR[red] not in llave["permisos"] or red not in llave["config"]:
        return _error("Esta llave no puede tocar publicaciones de %s (le falta el permiso %s)." % (NOMBRES_RED[red], REDES_PUBLICAR[red]), 403)
    cfg = app.config["DK"]
    try:
        hora = tp._parse_cuando(cfg, str((request.get_json(silent=True) or {}).get("cuando") or ""))
    except (TypeError, ValueError):
        return _error("Falta `cuando` o no es una fecha valida. Usa ISO 8601, por ejemplo 2026-12-05T18:30 (sin zona es la hora local de la app).", 400)
    if hora < tp._now(cfg) + timedelta(minutes=2):
        return _error("`cuando` ya paso o esta a menos de 2 minutos: elige una hora futura.", 400)
    tabla = "facebook_posts" if red == "facebook" else "youtube_posts"
    fila = db.uno("SELECT id, estado FROM %s WHERE id = %%s AND grupo_id = %%s" % tabla, (post_id, grupo_id))
    if not fila:
        return _error("No existe esa publicacion en este grupo.", 404)
    if fila["estado"] not in ("programado", "vencido"):
        return _error("Solo se pueden mover las publicaciones programadas (o vencidas) que aun no salen.", 409)
    iso, tope = tp._iso(hora), llave["config"][red]["max_por_dia"]
    if _publicadas_el_dia(red, grupo_id, iso[:10], excepto=post_id) >= tope:
        return _error("Tope diario de %s alcanzado para ese dia (%d por dia, lo fijo la persona)." % (NOMBRES_RED[red], tope), 409)
    texto = iso.replace("T", " ")[:16]
    en_red = db.uno("SELECT * FROM %s WHERE id = %%s AND grupo_id = %%s AND estado = 'programado' AND video_id IS NOT NULL" % tabla, (post_id, grupo_id))
    if en_red:
        return _error("Ya esta programada en %s: cambiala o cancelala alli." % NOMBRES_RED[red], 409)
    filas = db.run("UPDATE %s SET programada_para = %%s, estado = 'programado', mensaje = %%s, actualizada = %%s "
                   "WHERE id = %%s AND grupo_id = %%s AND estado IN ('programado', 'vencido') RETURNING id" % tabla,
                   (iso, "Movido a %s por el agente." % texto, ahora(), post_id, grupo_id))
    if not filas:                    # salio o se cancelo justo ahora
        return _error("Esa publicacion ya no se puede mover: acaba de salir o se cancelo.", 409)
    return jsonify({"ok": True, "red": red, "id": post_id, "programada_para": iso, "mensaje": "Movida a %s." % texto})


@bp.get("/api/agente/v1/grupos/<grupo_id>/estadisticas")
@agente_requerido("estadisticas")
def estadisticas_grupo(grupo_id):
    """Las estadisticas de UN grupo de la llave (seguidores, alcance, crecimiento, mejor video y lanzamientos). Solo lectura de lo que la app
    ya guardo: nunca llama a las redes, que se leen una sola vez al dia."""
    from . import estadisticas, tiktok_publicar as tp
    app, db = current_app._get_current_object(), _db()
    cfg = app.config["DK"]
    grupo = db.uno("SELECT id, nombre FROM grupos WHERE id = %s", (grupo_id,))
    if not grupo:
        return _error("Ese grupo no existe.", 404)
    estadisticas._tablas(db)
    ahora, avisos = tp._now(cfg), []
    datos = estadisticas.datos_grupo(app, db, cfg, grupo_id, grupo["nombre"], ahora.date(), tp._iso(ahora), avisos, leer_nuevas=False)
    datos.pop("grupo_id")
    return jsonify(dict(datos, grupo={"id": grupo_id, "nombre": grupo["nombre"]}, avisos=avisos,
                        nota="Es lo que la app ya guardo: las redes se leen una vez al dia. Un dato null es que la red no lo entrego, no un cero."))


@bp.route("/api/agente/v1/<path:resto>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def ruta_desconocida(resto):
    """Las rutas conocidas se resuelven antes (Flask prefiere la mas especifica). Aqui cae lo demas: 404 con la pista."""
    return _error("Esa ruta no existe en la API de agentes.", 404,
                  empieza_aqui=["GET /api/agente/v1/ping", "GET /api/agente/v1/yo", "GET /api/agente/v1/docs"])
