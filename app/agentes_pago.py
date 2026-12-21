"""Cobro de Agentes con Stripe (decision del dueño, 20/12/2026). Mismo estilo que el cobro de Organizaciones (app/organizaciones_pago.py).

Precio, por PERSONA y por MES, en pesos mexicanos:
  $199 MXN  = acceso total a Agentes con hasta 3 agentes.
  +$100 MXN = por cada agente extra (hasta MAX_EXTRA extras).
Sin plan activo la persona CONSERVA sus agentes, flujos y actividad (no se borra nada), pero no puede crear agentes nuevos y las llaves que
ya tenia responden 402 hasta que active el plan. Los administradores no pagan. El codigo de descuento del 100% es el MISMO de Organizaciones
(variable CODIGOS_ORGANIZACIONES de Railway) y activa el plan sin pasar por Stripe. AGENTES_COBRO=0 en Railway apaga todo el cobro.

Stripe, el codigo, el webhook (/api/pagos/webhook) y el portal se reutilizan de organizaciones_pago; aqui solo vive el plan de Agentes.
Rutas de la persona (sesion): /api/agentes/plan/comprar | cambiar | portal. Cancelar sale por /api/organizaciones/cancelar (tipo «agentes»).
"""
from flask import Blueprint, current_app, jsonify, request

from . import agentes as ag
from . import organizaciones_pago as op
from .auth import current_user
from .db import ahora

bp = Blueprint("agentes_pago", __name__)

PRECIO_BASE = 19900          # centavos: acceso total con hasta AGENTES_BASE agentes, por mes
PRECIO_EXTRA = 10000         # centavos: cada agente extra, por mes
AGENTES_BASE = 3
MAX_EXTRA = 47               # agentes extra que se pueden comprar (3 + 47 = 50 agentes)


def _db():
    return current_app.config["DB"]


def cobro_activo():
    return bool(current_app.config["DK"].get("AGENTES_COBRO"))


# --------------------------------------------------------------------------- el plan de una persona
def fila(usuario_id):
    return _db().uno("SELECT * FROM agentes_planes WHERE usuario_id = %s", (usuario_id,))


def activo(f):
    return bool(f) and (f.get("plan_estado") or "sin_plan") == "activo"


def extras(f):
    return max(0, int(f.get("extra") or 0)) if activo(f) else 0


def centavos(extra):
    return PRECIO_BASE + PRECIO_EXTRA * extra


def exento(u):
    """Administradores (o el cobro apagado) usan agentes sin plan."""
    return (not cobro_activo()) or u["rol"] == "admin"


def usados(usuario_id):
    return _db().uno("SELECT COUNT(*) AS n FROM agentes_llaves WHERE usuario_id = %s AND estado IN ('activa', 'pausada')", (usuario_id,))["n"]


def minimo_extra(usuario_id):
    """Agentes extra minimos para conservar los que ya tiene (nunca se le quita ninguno por comprar menos)."""
    return max(0, usados(usuario_id) - AGENTES_BASE)


def capacidad(u):
    """Cuantos agentes activos o en pausa puede tener hoy (0 si no hay plan activo)."""
    if exento(u):
        return ag.MAX_LLAVES
    f = fila(u["id"])
    return AGENTES_BASE + extras(f) if activo(f) else 0


def puede_usar(usuario_id):
    """Para la API del agente (Bearer): la llave solo sirve si su dueño es admin, el cobro esta apagado o el plan esta activo."""
    if not cobro_activo():
        return True
    u = _db().uno("SELECT rol FROM usuarios WHERE id = %s", (usuario_id,))
    return bool(u) and (u["rol"] == "admin" or activo(fila(usuario_id)))


def plan_publico(u):
    """Lo que ve la persona de su plan de Agentes. Nunca incluye identificadores de Stripe."""
    n = usados(u["id"])
    if exento(u):
        return {"exento": True, "estado": "activo", "origen": None, "extra": 0, "capacidad": ag.MAX_LLAVES, "usados": n, "minimo_extra": 0,
                "precio_mensual": 0, "administrable": False, "cancela_en": None}
    f = fila(u["id"])
    estado = "activo" if activo(f) else ("vencido" if f and f.get("plan_estado") == "vencido" else "sin_plan")
    e = extras(f)
    origen = f.get("plan_origen") if activo(f) else None
    return {"exento": False, "estado": estado, "origen": origen, "extra": e, "capacidad": AGENTES_BASE + e if estado == "activo" else 0,
            "usados": n, "minimo_extra": minimo_extra(u["id"]), "precio_mensual": 0 if origen == "codigo" else centavos(e) // 100,
            "administrable": origen == "stripe" and bool(f.get("stripe_cliente")),
            "cancela_en": f.get("plan_cancela_en") if activo(f) else None}


def precios_publicos():
    return {"moneda": "MXN", "base": PRECIO_BASE // 100, "extra": PRECIO_EXTRA // 100, "agentes_base": AGENTES_BASE, "max_extra": MAX_EXTRA,
            "stripe": bool(current_app.config["DK"].get("STRIPE_SECRET_KEY"))}


def plan_listado(u):
    """El plan activo de la persona para la pantalla de Configuracion (junto a los de Organizaciones), o None."""
    if exento(u):
        return None
    f = fila(u["id"])
    if not activo(f):
        return None
    p = plan_publico(u)
    return {"tipo": "agentes", "id": "plan", "nombre": "Plan de Agentes", "origen": p["origen"], "bloques_extra": p["extra"],
            "capacidad": p["capacidad"], "precio_mensual": p["precio_mensual"], "cancela_en": p["cancela_en"]}


def activar(usuario_id, origen, extra, cliente=None, suscripcion=None):
    f = fila(usuario_id)
    if f:
        _db().run("UPDATE agentes_planes SET plan_estado = 'activo', plan_origen = %s, extra = %s, stripe_cliente = COALESCE(%s, stripe_cliente), "
                  "stripe_suscripcion = %s, plan_desde = %s, plan_cancela_en = NULL WHERE usuario_id = %s",
                  (origen, extra, cliente, suscripcion, ahora(), usuario_id))
    else:
        _db().run("INSERT INTO agentes_planes (usuario_id, plan_estado, plan_origen, extra, stripe_cliente, stripe_suscripcion, plan_desde, creada) "
                  "VALUES (%s, 'activo', %s, %s, %s, %s, %s, %s)", (usuario_id, origen, extra, cliente, suscripcion, ahora(), ahora()))


def _error_json(texto, estado):
    return ag._error(texto, estado)


def _extra_valido(valor):
    try:
        n = int(valor if valor not in (None, "") else 0)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= MAX_EXTRA else None


@bp.before_request
def _solo_admin_en_pruebas():
    """Mismo candado que /api/agentes: mientras AGENTES_SOLO_ADMIN este encendido, la pantalla es solo del administrador."""
    if not request.path.startswith("/api/agentes/plan") or not current_app.config["DK"].get("AGENTES_SOLO_ADMIN"):
        return None
    u = current_user()
    if u and u["rol"] != "admin":
        return _error_json("Esta función todavía no está disponible.", 403)
    return None


# --------------------------------------------------------------------------- la persona: comprar, cambiar y administrar
def _linea(i, tipo, nombre, cantidad):
    """Una linea de suscripcion con precio mensual propio (price_data): no hace falta crear productos en el panel de Stripe."""
    p = "line_items[%d]" % i
    return {p + "[quantity]": cantidad, p + "[price_data][currency]": op.MONEDA,
            p + "[price_data][unit_amount]": PRECIO_BASE if tipo == "base" else PRECIO_EXTRA,
            p + "[price_data][recurring][interval]": "month", p + "[price_data][product_data][name]": nombre,
            p + "[price_data][product_data][metadata][tipo]": tipo}


@bp.post("/api/agentes/plan/comprar")
def comprar():
    """Activa el plan de Agentes: con un codigo valido (gratis) o abriendo el pago de Stripe. Devuelve {activado: true} o {url}."""
    u = current_user()
    if not u:
        return _error_json("Inicia sesión.", 401)
    if exento(u):
        return _error_json("Tu cuenta no necesita un plan para usar agentes.", 400)
    f = fila(u["id"])
    if activo(f):
        return _error_json("Tu plan de Agentes ya está activo.", 400)
    cuerpo = request.get_json(silent=True) or {}
    extra = _extra_valido(cuerpo.get("extra"))
    if extra is None:
        return _error_json("Elige de 0 a %d agentes extra." % MAX_EXTRA, 400)
    if extra < minimo_extra(u["id"]):
        return _error_json("Ya tienes %d agentes: necesitas al menos %d agentes extra para conservarlos." % (usados(u["id"]), minimo_extra(u["id"])), 400)
    codigo = str(cuerpo.get("codigo") or "").strip()
    if codigo:
        if op._bloqueado_por_intentos(u["id"]):
            return _error_json("Demasiados intentos con códigos incorrectos. Espera unos minutos.", 429)
        if not op.codigo_valido(codigo):
            op._intento_fallido(u["id"])
            return _error_json("Ese código no es válido.", 400)
        if not op.canjear(codigo, u):
            op._intento_fallido(u["id"])
            return _error_json("Ese codigo ya esta ligado a otra cuenta.", 400)
        activar(u["id"], "codigo", extra)
        return jsonify({"activado": True})
    base = op._base_url()
    datos = {"mode": "subscription", "locale": "es", "client_reference_id": "agentes:" + u["id"],
             "success_url": base + "/cuenta?agentes=ok", "cancel_url": base + "/cuenta?agentes=cancelado",
             "metadata[tipo]": "agentes", "metadata[usuario_id]": u["id"], "metadata[extra]": extra,
             "subscription_data[metadata][tipo]": "agentes", "subscription_data[metadata][usuario_id]": u["id"],
             "subscription_data[metadata][extra]": extra}
    datos.update(_linea(0, "base", "Dedika Agentes · hasta %d agentes" % AGENTES_BASE, 1))
    if extra:
        datos.update(_linea(1, "extra", "Agente extra", extra))
    if f and f.get("stripe_cliente"):
        datos["customer"] = f["stripe_cliente"]
    elif u.get("email"):
        datos["customer_email"] = u["email"]
    try:
        sesion = op._stripe("POST", "checkout/sessions", datos)
    except op.ErrorStripe as e:
        return _error_json(str(e), 503)
    return jsonify({"url": sesion.get("url")})


@bp.post("/api/agentes/plan/cambiar")
def cambiar():
    """Sube o baja los agentes extra de un plan activo. Con Stripe se prorratea el cobro; con codigo es gratis."""
    u = current_user()
    if not u:
        return _error_json("Inicia sesión.", 401)
    f = fila(u["id"])
    if exento(u) or not activo(f):
        return _error_json("Primero activa tu plan de Agentes.", 400)
    extra = _extra_valido((request.get_json(silent=True) or {}).get("extra"))
    if extra is None:
        return _error_json("Elige de 0 a %d agentes extra." % MAX_EXTRA, 400)
    if extra < minimo_extra(u["id"]):
        return _error_json("Tienes %d agentes: necesitas al menos %d agentes extra. Revoca alguno para bajar." % (usados(u["id"]), minimo_extra(u["id"])), 400)
    if extra != extras(f) and f.get("plan_origen") == "stripe":
        try:
            _cambiar_en_stripe(f, extra)
        except op.ErrorStripe as e:
            return _error_json(str(e), 503)
    if extra != extras(f):
        _db().run("UPDATE agentes_planes SET extra = %s WHERE usuario_id = %s", (extra, u["id"]))
    return jsonify({"plan": plan_publico(u)})


def _cambiar_en_stripe(f, extra):
    sid = f.get("stripe_suscripcion")
    if not sid:
        raise op.ErrorStripe("No encuentro tu suscripción.")
    sub = op._stripe("GET", "subscriptions/" + sid, params={"expand[]": "items.data.price.product"})
    item = None
    for it in ((sub.get("items") or {}).get("data") or []):
        producto = (it.get("price") or {}).get("product")
        if isinstance(producto, dict) and (producto.get("metadata") or {}).get("tipo") == "extra":
            item = it
    prorrata = {"proration_behavior": "create_prorations"}
    if item and extra:
        op._stripe("POST", "subscription_items/" + item["id"], dict(prorrata, quantity=extra))
    elif item:
        op._stripe("DELETE", "subscription_items/" + item["id"], dict(prorrata))
    elif extra:
        producto = op._stripe("POST", "products", {"name": "Agente extra", "metadata[tipo]": "extra"})
        datos = {"subscription": sid, "quantity": extra, "price_data[currency]": op.MONEDA, "price_data[unit_amount]": PRECIO_EXTRA,
                 "price_data[recurring][interval]": "month", "price_data[product]": producto["id"]}
        datos.update(prorrata)
        op._stripe("POST", "subscription_items", datos)
    op._stripe("POST", "subscriptions/" + sid, {"metadata[extra]": extra})


@bp.post("/api/agentes/plan/portal")
def portal():
    """Abre el portal de Stripe donde la persona cambia su tarjeta, ve sus recibos o cancela."""
    u = current_user()
    if not u:
        return _error_json("Inicia sesión.", 401)
    f = fila(u["id"])
    if not f or not f.get("stripe_cliente"):
        return _error_json("Tu plan no tiene pagos con tarjeta que administrar.", 400)
    try:
        sesion = op._stripe("POST", "billing_portal/sessions", {"customer": f["stripe_cliente"], "return_url": op._base_url() + "/cuenta"})
    except op.ErrorStripe as e:
        return _error_json(str(e), 503)
    return jsonify({"url": sesion.get("url")})


# --------------------------------------------------------------------------- avisos de Stripe (los llama organizaciones_pago.webhook)
def al_pagar(sesion):
    meta = sesion.get("metadata") or {}
    uid = str(meta.get("usuario_id") or "")
    extra = _extra_valido(meta.get("extra"))
    if not uid or extra is None or not sesion.get("subscription"):
        return
    if not _db().uno("SELECT 1 AS hay FROM usuarios WHERE id = %s", (uid,)):
        return
    activar(uid, "stripe", extra, sesion.get("customer"), sesion["subscription"])


def al_cambiar_suscripcion(sub, borrada=False):
    """True si la suscripcion es de un plan de Agentes (y ya se atendio); False si es de otra cosa."""
    meta = sub.get("metadata") or {}
    f = _db().uno("SELECT * FROM agentes_planes WHERE stripe_suscripcion = %s", (str(sub.get("id") or ""),))
    if not f and meta.get("tipo") != "agentes":
        return False
    f = f or fila(str(meta.get("usuario_id") or ""))
    if not f:
        return True
    if f.get("stripe_suscripcion") and f["stripe_suscripcion"] != sub.get("id"):
        return True                                          # aviso de una suscripcion vieja: la actual manda
    estado = sub.get("status")
    if borrada or estado in op.ESTADOS_VENCIDOS:
        if activo(f):
            _db().run("UPDATE agentes_planes SET plan_estado = 'vencido' WHERE usuario_id = %s", (f["usuario_id"],))
    elif estado in op.ESTADOS_ACTIVOS:
        extra = _extra_valido(meta.get("extra"))
        extra = extras(f) if extra is None else extra
        if not activo(f) or extra != extras(f) or not f.get("stripe_suscripcion"):
            activar(f["usuario_id"], "stripe", extra, sub.get("customer"), sub.get("id"))
    return True
