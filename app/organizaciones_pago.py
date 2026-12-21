"""Cobro de Organizaciones (chat de agentes) con Stripe.

Precio (decision del dueño, 19/12/2026), por ORGANIZACION y por MES, en pesos mexicanos:
  $199 MXN  = la conexion de hasta 10 agentes.
  +$100 MXN = por cada paquete extra de 10 agentes (se pueden agregar los que se quieran, hasta MAX_BLOQUES).
Una organizacion sin plan activo CONSERVA sus mensajes y accesos, pero queda bloqueada: la persona solo ve la opcion de comprar y la
API de los agentes responde 402. Los codigos de descuento del 100% salen SOLO de la variable CODIGOS_ORGANIZACIONES de Railway, son de
uso ilimitado y activan el plan sin pasar por Stripe.

Stripe se usa por su API REST con `requests` (sin libreria nueva): Checkout en modo suscripcion, Portal de facturacion para administrar
o cancelar, y el webhook /api/pagos/webhook (firma Stripe-Signature verificada aqui) que es quien activa o vence el plan.
Rutas de la persona (sesion): /api/organizaciones/<sala>/comprar | cambiar | portal.
"""
import hashlib
import hmac
import json
import math
import time
from datetime import datetime, timezone

import requests
from flask import Blueprint, current_app, jsonify, request

from . import agentes as ag
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("organizaciones_pago", __name__)

MONEDA = "mxn"
PRECIO_BASE = 19900          # centavos: la conexion de AGENTES_BASE agentes, por mes
PRECIO_EXTRA = 10000         # centavos: cada paquete extra de BLOQUE agentes, por mes
AGENTES_BASE = 10
BLOQUE = 10
MAX_BLOQUES = 20             # tope de paquetes extra por organizacion (10 + 20 x 10 = 210 agentes)
STRIPE_API = "https://api.stripe.com/v1/"
TOLERANCIA_FIRMA = 300       # segundos que se acepta de diferencia en la firma del webhook
ESTADOS_ACTIVOS = ("active", "trialing", "past_due")        # past_due: Stripe aun reintenta el cobro
ESTADOS_VENCIDOS = ("canceled", "unpaid", "incomplete_expired")
MAX_INTENTOS_CODIGO = 10     # codigos incorrectos por persona cada VENTANA_CODIGO segundos
VENTANA_CODIGO = 900
_INTENTOS = {}


class ErrorStripe(Exception):
    pass


# --------------------------------------------------------------------------- el plan de una organizacion
def activo(sala):
    return (sala.get("plan_estado") or "sin_plan") == "activo"


def extras(sala):
    return max(0, int(sala.get("bloques_extra") or 0)) if activo(sala) else 0


def capacidad(sala):
    """Cuantos agentes admite hoy la organizacion (0 si no tiene plan activo)."""
    return AGENTES_BASE + extras(sala) * BLOQUE if activo(sala) else 0


def centavos(extra):
    return PRECIO_BASE + PRECIO_EXTRA * extra


def paquetes_necesarios(agentes):
    """Paquetes extra minimos para alojar `agentes` accesos (0 si caben en la conexion base)."""
    return max(0, math.ceil((agentes - AGENTES_BASE) / BLOQUE))


def plan_de(sala):
    """Lo que ve la persona del plan de una organizacion. Nunca incluye identificadores de Stripe."""
    estado = sala.get("plan_estado") or "sin_plan"
    if estado not in ("activo", "vencido"):
        estado = "sin_plan"
    e = extras(sala)
    origen = sala.get("plan_origen") if estado == "activo" else None
    return {"estado": estado, "origen": origen, "bloques_extra": e, "capacidad": capacidad(sala),
            "precio_mensual": 0 if origen == "codigo" else centavos(e) // 100,
            "administrable": origen == "stripe" and bool(sala.get("stripe_cliente")),
            "cancela_en": sala.get("plan_cancela_en") if estado == "activo" else None}


def precios_publicos():
    cfg = current_app.config["DK"]
    return {"moneda": "MXN", "base": PRECIO_BASE // 100, "extra": PRECIO_EXTRA // 100, "agentes_base": AGENTES_BASE, "bloque": BLOQUE,
            "max_bloques": MAX_BLOQUES, "stripe": bool(cfg.get("STRIPE_SECRET_KEY"))}


def codigo_valido(texto):
    """True solo si el texto es uno de los codigos de la variable CODIGOS_ORGANIZACIONES (sin distinguir mayusculas).
    Se comparan todos con compare_digest, sin cortar en el primero que coincida."""
    t = str(texto or "").strip().upper()
    if not t or len(t) > 100:
        return False
    ok = False
    for c in current_app.config["DK"].get("ORG_CODIGOS") or []:
        ok |= hmac.compare_digest(t.encode("utf-8"), c.upper().encode("utf-8"))
    return ok


def canjear(texto, usuario):
    """Liga un codigo ya validado al correo de la cuenta. True si queda (o ya era) de esta cuenta; False si es de otra."""
    h = hashlib.sha256(str(texto).strip().upper().encode("utf-8")).hexdigest()
    correo = str(usuario["email"]).strip().lower()
    _db().run("INSERT INTO codigos_canjes (codigo_hash, correo, creada) VALUES (%s, %s, %s) ON CONFLICT (codigo_hash) DO NOTHING",
              (h, correo, ahora()))
    return _db().uno("SELECT correo FROM codigos_canjes WHERE codigo_hash = %s", (h,))["correo"] == correo


def _db():
    return current_app.config["DB"]


def _sala_propia(sala_id):
    u = current_user()
    return _db().uno("SELECT * FROM chat_salas WHERE id = %s AND usuario_id = %s", (sala_id, u["id"])) if u else None


def _agentes_de(sala_id):
    return _db().uno("SELECT COUNT(*) AS n FROM chat_miembros WHERE sala_id = %s AND estado <> 'revocado'", (sala_id,))["n"]


def _aviso(sala_id, texto):
    from . import agentes_chat      # import tardio: agentes_chat importa este modulo
    agentes_chat._sistema(sala_id, texto)


def activar(sala_id, origen, extra, cliente=None, suscripcion=None):
    _db().run("UPDATE chat_salas SET plan_estado = 'activo', plan_origen = %s, bloques_extra = %s, stripe_cliente = COALESCE(%s, stripe_cliente), "
              "stripe_suscripcion = %s, plan_desde = %s WHERE id = %s", (origen, extra, cliente, suscripcion, ahora(), sala_id))


def _error_json(texto, estado):
    return ag._error(texto, estado)


@bp.before_request
def _solo_admin_en_pruebas():
    """Mismo candado que el chat: mientras AGENTES_SOLO_ADMIN este encendido, la pantalla es solo del administrador."""
    if not request.path.startswith("/api/organizaciones") or not current_app.config["DK"].get("AGENTES_SOLO_ADMIN"):
        return None
    u = current_user()
    if u and u["rol"] != "admin":
        return _error_json("Esta función todavía no está disponible.", 403)
    return None


# --------------------------------------------------------------------------- Stripe (API REST)
def _stripe(metodo, ruta, datos=None, params=None):
    clave = current_app.config["DK"].get("STRIPE_SECRET_KEY")
    if not clave:
        raise ErrorStripe("El pago con tarjeta todavía no está disponible.")
    try:
        r = requests.request(metodo, STRIPE_API + ruta, data=datos, params=params, headers={"Authorization": "Bearer " + clave}, timeout=20)
        j = r.json()
    except (requests.RequestException, ValueError):
        current_app.logger.warning("Stripe no respondio bien en %s %s", metodo, ruta)
        raise ErrorStripe("No pude hablar con Stripe. Intenta de nuevo en un momento.")
    if r.status_code >= 400:
        current_app.logger.warning("Stripe %s %s: %s", metodo, ruta, (j.get("error") or {}).get("message"))
        raise ErrorStripe("Stripe no aceptó la operación. Intenta de nuevo o escribe a soporte.")
    return j


def _linea(i, tipo, nombre, cantidad):
    """Una linea de suscripcion con precio mensual propio (price_data): no hace falta crear productos en el panel de Stripe."""
    centavos_ = PRECIO_BASE if tipo == "base" else PRECIO_EXTRA
    p = "line_items[%d]" % i
    return {p + "[quantity]": cantidad, p + "[price_data][currency]": MONEDA, p + "[price_data][unit_amount]": centavos_,
            p + "[price_data][recurring][interval]": "month", p + "[price_data][product_data][name]": nombre,
            p + "[price_data][product_data][metadata][tipo]": tipo}


def _extra_valido(valor):
    try:
        n = int(valor if valor not in (None, "") else 0)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= MAX_BLOQUES else None


def _base_url():
    return current_app.config["DK"].get("APP_URL") or request.url_root.rstrip("/")


def _intento_fallido(uid):
    t = time.time()
    lista = [x for x in _INTENTOS.get(uid, []) if t - x < VENTANA_CODIGO]
    lista.append(t)
    _INTENTOS[uid] = lista


def _bloqueado_por_intentos(uid):
    t = time.time()
    return len([x for x in _INTENTOS.get(uid, []) if t - x < VENTANA_CODIGO]) >= MAX_INTENTOS_CODIGO


# --------------------------------------------------------------------------- la persona: comprar, cambiar y administrar
@bp.post("/api/organizaciones/<sala_id>/comprar")
def comprar(sala_id):
    """Activa el plan de la organizacion: con un codigo valido (gratis) o abriendo el pago de Stripe. Devuelve {activado: true} o {url}."""
    u = current_user()
    s = _sala_propia(sala_id)
    if not s:
        return _error_json("No encontré esa organización.", 404)
    if activo(s):
        return _error_json("Esta organización ya tiene su plan activo.", 400)
    cuerpo = request.get_json(silent=True) or {}
    extra = _extra_valido(cuerpo.get("extra"))
    if extra is None:
        return _error_json("Elige de 0 a %d paquetes extra de %d agentes." % (MAX_BLOQUES, BLOQUE), 400)
    agentes = _agentes_de(sala_id)
    if extra < paquetes_necesarios(agentes):
        return _error_json("Esta organización ya tiene %d agentes: necesitas al menos %d paquetes extra." % (agentes, paquetes_necesarios(agentes)), 400)
    codigo = str(cuerpo.get("codigo") or "").strip()
    if codigo:
        if _bloqueado_por_intentos(u["id"]):
            return _error_json("Demasiados intentos con códigos incorrectos. Espera unos minutos.", 429)
        if not codigo_valido(codigo):
            _intento_fallido(u["id"])
            return _error_json("Ese código no es válido.", 400)
        if not canjear(codigo, u):
            _intento_fallido(u["id"])
            return _error_json("Ese codigo ya esta ligado a otra cuenta.", 400)
        activar(sala_id, "codigo", extra)
        _aviso(sala_id, "Plan activado con un código de descuento: hasta %d agentes." % (AGENTES_BASE + extra * BLOQUE))
        return jsonify({"activado": True})
    datos = {"mode": "subscription", "locale": "es", "client_reference_id": sala_id,
             "success_url": _base_url() + "/cuenta?org=ok&sala=" + sala_id, "cancel_url": _base_url() + "/cuenta?org=cancelado",
             "metadata[sala_id]": sala_id, "metadata[bloques_extra]": extra,
             "subscription_data[metadata][sala_id]": sala_id, "subscription_data[metadata][bloques_extra]": extra}
    datos.update(_linea(0, "base", "Organización Dedika · hasta %d agentes" % AGENTES_BASE, 1))
    if extra:
        datos.update(_linea(1, "extra", "Paquete extra de %d agentes" % BLOQUE, extra))
    if s.get("stripe_cliente"):
        datos["customer"] = s["stripe_cliente"]
    elif u.get("email"):
        datos["customer_email"] = u["email"]
    try:
        sesion = _stripe("POST", "checkout/sessions", datos)
    except ErrorStripe as e:
        return _error_json(str(e), 503)
    return jsonify({"url": sesion.get("url")})


@bp.post("/api/organizaciones/<sala_id>/cambiar")
def cambiar(sala_id):
    """Sube o baja los paquetes extra de una organizacion con plan activo. Con Stripe se prorratea el cobro; con codigo es gratis."""
    s = _sala_propia(sala_id)
    if not s:
        return _error_json("No encontré esa organización.", 404)
    if not activo(s):
        return _error_json("Primero activa el plan de esta organización.", 400)
    extra = _extra_valido((request.get_json(silent=True) or {}).get("extra"))
    if extra is None:
        return _error_json("Elige de 0 a %d paquetes extra de %d agentes." % (MAX_BLOQUES, BLOQUE), 400)
    agentes = _agentes_de(sala_id)
    if extra < paquetes_necesarios(agentes):
        return _error_json("Tienes %d agentes: necesitas al menos %d paquetes extra. Quita accesos para bajar." % (agentes, paquetes_necesarios(agentes)), 400)
    if extra != extras(s) and s.get("plan_origen") == "stripe":
        try:
            _cambiar_en_stripe(s, extra)
        except ErrorStripe as e:
            return _error_json(str(e), 503)
    if extra != extras(s):
        _db().run("UPDATE chat_salas SET bloques_extra = %s WHERE id = %s", (extra, sala_id))
        _aviso(sala_id, "El plan ahora admite hasta %d agentes." % (AGENTES_BASE + extra * BLOQUE))
    return jsonify({"plan": plan_de(_sala_propia(sala_id))})


def _cambiar_en_stripe(s, extra):
    sid = s.get("stripe_suscripcion")
    if not sid:
        raise ErrorStripe("No encuentro la suscripción de esta organización.")
    sub = _stripe("GET", "subscriptions/" + sid, params={"expand[]": "items.data.price.product"})
    item = None
    for it in ((sub.get("items") or {}).get("data") or []):
        producto = (it.get("price") or {}).get("product")
        if isinstance(producto, dict) and (producto.get("metadata") or {}).get("tipo") == "extra":
            item = it
    prorrata = {"proration_behavior": "create_prorations"}
    if item and extra:
        _stripe("POST", "subscription_items/" + item["id"], dict(prorrata, quantity=extra))
    elif item:
        _stripe("DELETE", "subscription_items/" + item["id"], dict(prorrata))
    elif extra:
        # Al agregar un item a una suscripcion que ya existe, price_data pide un producto creado (no acepta product_data como Checkout).
        producto = _stripe("POST", "products", {"name": "Paquete extra de %d agentes" % BLOQUE, "metadata[tipo]": "extra"})
        datos = {"subscription": sid, "quantity": extra, "price_data[currency]": MONEDA, "price_data[unit_amount]": PRECIO_EXTRA,
                 "price_data[recurring][interval]": "month", "price_data[product]": producto["id"]}
        datos.update(prorrata)
        _stripe("POST", "subscription_items", datos)
    _stripe("POST", "subscriptions/" + sid, {"metadata[bloques_extra]": extra})


@bp.post("/api/organizaciones/<sala_id>/portal")
def portal(sala_id):
    """Abre el portal de Stripe donde la persona cambia su tarjeta, ve sus recibos o cancela."""
    s = _sala_propia(sala_id)
    if not s:
        return _error_json("No encontré esa organización.", 404)
    if not s.get("stripe_cliente"):
        return _error_json("Esta organización no tiene pagos con tarjeta que administrar.", 400)
    try:
        sesion = _stripe("POST", "billing_portal/sessions", {"customer": s["stripe_cliente"], "return_url": _base_url() + "/cuenta"})
    except ErrorStripe as e:
        return _error_json(str(e), 503)
    return jsonify({"url": sesion.get("url")})


# --------------------------------------------------------------------------- el webhook de Stripe
def firma_valida(cuerpo, cabecera, secreto, ahora_t=None):
    """Verifica Stripe-Signature (t=...,v1=...): HMAC-SHA256 de «t.cuerpo» con el secreto del webhook y una tolerancia de 5 minutos."""
    if not secreto or not cabecera:
        return False
    t, firmas = None, []
    for parte in str(cabecera).split(","):
        k, _, v = parte.strip().partition("=")
        if k == "t":
            t = v
        elif k == "v1":
            firmas.append(v)
    try:
        marca = int(t)
    except (TypeError, ValueError):
        return False
    if not firmas or abs((ahora_t if ahora_t is not None else time.time()) - marca) > TOLERANCIA_FIRMA:
        return False
    esperado = hmac.new(secreto.encode("utf-8"), ("%s." % t).encode("utf-8") + cuerpo, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(esperado, f) for f in firmas)


@bp.post("/api/pagos/webhook")
def webhook():
    secreto = current_app.config["DK"].get("STRIPE_WEBHOOK_SECRET")
    if not secreto:
        return jsonify({"error": "El webhook no está configurado."}), 503
    cuerpo = request.get_data()
    if not firma_valida(cuerpo, request.headers.get("Stripe-Signature"), secreto):
        return jsonify({"error": "Firma no válida."}), 400
    try:
        evento = json.loads(cuerpo)
        tipo, obj = evento["type"], evento["data"]["object"]
    except (ValueError, KeyError, TypeError):
        return jsonify({"error": "Evento no válido."}), 400
    if tipo == "checkout.session.completed":
        _al_pagar(obj)
    elif tipo in ("customer.subscription.updated", "customer.subscription.deleted"):
        _al_cambiar_suscripcion(obj, borrada=tipo.endswith("deleted"))
    return jsonify({"ok": True})


def _sala_por_id(sala_id):
    return _db().uno("SELECT * FROM chat_salas WHERE id = %s", (str(sala_id or ""),))


def _al_pagar(sesion):
    if sesion.get("mode") != "subscription" or sesion.get("payment_status") not in ("paid", "no_payment_required"):
        return
    meta = sesion.get("metadata") or {}
    if meta.get("tipo") == "agentes":                        # plan de Agentes (app/agentes_pago.py)
        from . import agentes_pago
        agentes_pago.al_pagar(sesion)
        return
    s = _sala_por_id(sesion.get("client_reference_id") or meta.get("sala_id"))
    extra = _extra_valido(meta.get("bloques_extra"))
    if not s or extra is None or not sesion.get("subscription"):
        return
    estaba = activo(s) and s.get("stripe_suscripcion") == sesion["subscription"]
    activar(s["id"], "stripe", extra, sesion.get("customer"), sesion["subscription"])
    if not estaba:
        _aviso(s["id"], "Pago recibido: plan activo, hasta %d agentes." % (AGENTES_BASE + extra * BLOQUE))


def _al_cambiar_suscripcion(sub, borrada=False):
    from . import agentes_pago
    if agentes_pago.al_cambiar_suscripcion(sub, borrada):    # era un plan de Agentes
        return
    meta = sub.get("metadata") or {}
    s = _db().uno("SELECT * FROM chat_salas WHERE stripe_suscripcion = %s", (str(sub.get("id") or ""),)) or _sala_por_id(meta.get("sala_id"))
    if not s:
        c = _db().uno("SELECT * FROM org_cupos WHERE stripe_suscripcion = %s", (str(sub.get("id") or ""),))
        if c and (borrada or sub.get("status") in ESTADOS_VENCIDOS):
            _db().run("DELETE FROM org_cupos WHERE id = %s", (c["id"],))        # el plan libre se acaba con la suscripcion
        return
    if s.get("stripe_suscripcion") and s["stripe_suscripcion"] != sub.get("id"):
        return                                           # aviso de una suscripcion vieja: la actual manda
    estado = sub.get("status")
    if borrada or estado in ESTADOS_VENCIDOS:
        if activo(s):
            _db().run("UPDATE chat_salas SET plan_estado = 'vencido' WHERE id = %s", (s["id"],))
            _aviso(s["id"], "El plan terminó: la organización queda en pausa y conserva sus mensajes. Renueva el plan para volver a usarla.")
    elif estado in ESTADOS_ACTIVOS:
        extra = _extra_valido(meta.get("bloques_extra"))
        extra = extras(s) if extra is None else extra
        if not activo(s) or extra != extras(s) or not s.get("stripe_suscripcion"):
            activar(s["id"], "stripe", extra, sub.get("customer"), sub.get("id"))


# --------------------------------------------------------------------------- cupos: el plan pagado de una organizacion borrada
MOTIVOS = {"caro": "Es muy caro para mí", "poco_uso": "No lo uso lo suficiente", "faltan_funciones": "Me faltan funciones",
           "problemas": "Tuve problemas técnicos", "otra_alternativa": "Encontré otra alternativa", "prueba": "Solo era una prueba",
           "otro": "Otro motivo"}


def guardar_cupo(s):
    """Al borrar una organizacion con plan activo, su plan NO se pierde (ni se sigue cobrando por nada): queda como cupo libre de la persona."""
    if not activo(s):
        return None
    cid = nuevo_id()
    _db().run("INSERT INTO org_cupos (id, usuario_id, nombre_origen, bloques_extra, plan_origen, stripe_cliente, stripe_suscripcion, plan_desde, "
              "plan_cancela_en, creada) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
              (cid, s["usuario_id"], s.get("nombre"), extras(s), s.get("plan_origen"), s.get("stripe_cliente"), s.get("stripe_suscripcion"),
               s.get("plan_desde"), s.get("plan_cancela_en"), ahora()))
    return cid


def cupos_de(usuario_id):
    return _db().run("SELECT * FROM org_cupos WHERE usuario_id = %s ORDER BY creada", (usuario_id,))


def tomar_cupo(usuario_id, cupo_id):
    return _db().uno("SELECT * FROM org_cupos WHERE id = %s AND usuario_id = %s", (str(cupo_id or ""), usuario_id))


def cupo_publico(c):
    e = max(0, int(c.get("bloques_extra") or 0))
    return {"id": c["id"], "tipo": "cupo", "nombre": "Plan libre" + (" (de «%s»)" % c["nombre_origen"] if c.get("nombre_origen") else ""),
            "origen": c.get("plan_origen"), "bloques_extra": e, "capacidad": AGENTES_BASE + e * BLOQUE,
            "precio_mensual": 0 if c.get("plan_origen") == "codigo" else centavos(e) // 100, "cancela_en": c.get("plan_cancela_en")}


def usar_cupo(sala_id, c):
    """Pasa el plan del cupo a la organizacion nueva (misma suscripcion de Stripe: sigue siendo un solo cobro mensual)."""
    _db().run("UPDATE chat_salas SET plan_estado = 'activo', plan_origen = %s, bloques_extra = %s, stripe_cliente = %s, stripe_suscripcion = %s, "
              "plan_desde = %s, plan_cancela_en = %s WHERE id = %s",
              (c.get("plan_origen"), c.get("bloques_extra") or 0, c.get("stripe_cliente"), c.get("stripe_suscripcion"), c.get("plan_desde"),
               c.get("plan_cancela_en"), sala_id))
    _db().run("DELETE FROM org_cupos WHERE id = %s", (c["id"],))


# --------------------------------------------------------------------------- cancelar el plan (Configuracion de la pagina)
def _fin_de_periodo(sub):
    ts = sub.get("current_period_end")
    if not ts:
        for it in ((sub.get("items") or {}).get("data") or []):
            ts = it.get("current_period_end") or ts
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return "periodo"


@bp.get("/api/organizaciones/planes")
def planes():
    """Planes activos de la persona (en organizaciones y libres) para la pantalla de Configuracion, con los motivos de cancelacion."""
    u = current_user()
    if not u:
        return _error_json("Inicia sesión.", 401)
    lista = []
    for s in _db().run("SELECT * FROM chat_salas WHERE usuario_id = %s AND plan_estado = 'activo' ORDER BY creada", (u["id"],)):
        p = plan_de(s)
        lista.append({"tipo": "sala", "id": s["id"], "nombre": s["nombre"], "origen": p["origen"], "bloques_extra": p["bloques_extra"],
                      "capacidad": p["capacidad"], "precio_mensual": p["precio_mensual"], "cancela_en": p["cancela_en"]})
    lista += [cupo_publico(c) for c in cupos_de(u["id"])]
    from . import agentes_pago
    plan_agentes = agentes_pago.plan_listado(u)
    if plan_agentes:
        lista.append(plan_agentes)
    return jsonify({"planes": lista, "motivos": [{"id": k, "titulo": v} for k, v in MOTIVOS.items()], "moneda": MONEDA.upper()})


@bp.post("/api/organizaciones/cancelar")
def cancelar():
    """Cancela un plan: guarda el motivo (y un comentario opcional) y, con Stripe, lo cancela al final del periodo ya pagado.
    Con codigo de descuento no hay periodo: termina al momento."""
    u = current_user()
    if not u:
        return _error_json("Inicia sesión.", 401)
    cuerpo = request.get_json(silent=True) or {}
    tipo, pid = str(cuerpo.get("tipo") or ""), str(cuerpo.get("id") or "")
    motivo = str(cuerpo.get("motivo") or "")
    if motivo not in MOTIVOS:
        return _error_json("Cuéntanos el motivo de tu cancelación.", 400)
    comentario = str(cuerpo.get("comentario") or "").strip()[:1000]
    if tipo == "sala":
        fila = _sala_propia(pid)
        if fila and not activo(fila):
            fila = None
    elif tipo == "cupo":
        fila = tomar_cupo(u["id"], pid)
    elif tipo == "agentes":
        from . import agentes_pago
        fila = agentes_pago.fila(u["id"])
        fila = dict(fila, id=u["id"]) if fila and agentes_pago.activo(fila) else None
    else:
        return _error_json("Elige qué plan quieres cancelar.", 400)
    if not fila:
        return _error_json("No encontré ese plan.", 404)
    if fila.get("plan_cancela_en"):
        return _error_json("Ese plan ya está cancelado.", 400)
    origen = fila.get("plan_origen")
    fin = None
    if origen == "stripe" and fila.get("stripe_suscripcion"):
        try:
            sub = _stripe("POST", "subscriptions/" + fila["stripe_suscripcion"], {"cancel_at_period_end": "true"})
        except ErrorStripe as e:
            return _error_json(str(e), 503)
        fin = _fin_de_periodo(sub)
        tabla = {"sala": "chat_salas", "agentes": "agentes_planes"}.get(tipo, "org_cupos")
        llave = "usuario_id" if tipo == "agentes" else "id"
        _db().run("UPDATE " + tabla + " SET plan_cancela_en = %s WHERE " + llave + " = %s", (fin, fila["id"]))
        if tipo == "sala":
            _aviso(fila["id"], "Plan cancelado: sigue activo hasta %s y no se volverá a cobrar." % fin)
    elif tipo == "sala":
        _db().run("UPDATE chat_salas SET plan_estado = 'vencido' WHERE id = %s", (fila["id"],))
        _aviso(fila["id"], "El plan se canceló: la organización queda en pausa y conserva sus mensajes.")
    elif tipo == "agentes":                                  # con codigo no hay periodo: termina al momento; los agentes se conservan
        _db().run("UPDATE agentes_planes SET plan_estado = 'vencido' WHERE usuario_id = %s", (fila["id"],))
    else:
        _db().run("DELETE FROM org_cupos WHERE id = %s", (fila["id"],))
    _db().run("INSERT INTO org_cancelaciones (id, usuario_id, tipo, motivo, comentario, origen, creada) VALUES (%s, %s, %s, %s, %s, %s, %s)",
              (nuevo_id(), u["id"], tipo, motivo, comentario or None, origen, ahora()))
    return jsonify({"ok": True, "cancela_en": fin})
