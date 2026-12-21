"""Pruebas del cobro de Organizaciones (app/organizaciones_pago.py): plan por organizacion, codigos de descuento, Checkout de Stripe,
webhook firmado, cambio de paquetes y bloqueo sin plan. Base temporal; Stripe se simula (no toca ninguna red)."""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import agentes as ag, auth, create_app, organizaciones_pago as pago  # noqa: E402
from app.db import Database, ahora, nuevo_id  # noqa: E402
from test_tiktok_publicar import CFG, ORIGEN  # noqa: E402

API = "/api/agente/chat/v1"
SECRETO = "whsec_prueba"


class Resp:
    def __init__(self, datos, codigo=200):
        self._d, self.status_code = datos, codigo

    def json(self):
        return self._d


def firmar(cuerpo, secreto=SECRETO, t=None):
    t = int(time.time()) if t is None else t
    return "t=%d,v1=%s" % (t, hmac.new(secreto.encode(), ("%d." % t).encode() + cuerpo, hashlib.sha256).hexdigest())


class PruebasPagoOrganizaciones(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        ag._FALLOS.clear()
        ag._USOS.clear()
        pago._INTENTOS.clear()

    def cliente(self, sub="s1", email="ana@gmail.com", **extra):
        cfg = dict(CFG, AGENTES_SOLO_ADMIN=False, STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET=SECRETO, ORG_CODIGOS=["GRATIS-FRAN", "otro-codigo"],
                   APP_URL="https://dedika.example")
        cfg.update(extra)
        self.app = create_app(cfg, db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    # ------------------------------------------------------------------ ayudantes
    def sala(self, c, nombre="Equipo"):
        r = c.post("/api/agentes/chat/salas", json={"nombre": nombre}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["sala"]["id"]

    def fila(self, sid):
        return self.db.uno("SELECT * FROM chat_salas WHERE id = %s", (sid,))

    def poner_plan(self, sid, extra=0, origen="codigo", cliente=None, suscripcion=None):
        self.db.run("UPDATE chat_salas SET plan_estado = 'activo', plan_origen = %s, bloques_extra = %s, stripe_cliente = %s, stripe_suscripcion = %s WHERE id = %s",
                    (origen, extra, cliente, suscripcion, sid))

    def acceso(self, c, sid, nombre, rol="lector"):
        return c.post("/api/agentes/chat/salas/%s/miembros" % sid, json={"nombre": nombre, "rol": rol}, headers=ORIGEN)

    def comprar(self, c, sid, **cuerpo):
        return c.post("/api/organizaciones/%s/comprar" % sid, json=cuerpo, headers=ORIGEN)

    def aviso_stripe(self, cuerpo_json, secreto=SECRETO, t=None, firma=True):
        """POST al webhook como lo haria Stripe: cliente nuevo, sin cookie y sin Origin."""
        crudo = json.dumps(cuerpo_json).encode()
        cab = {"Stripe-Signature": firmar(crudo, secreto, t)} if firma else {}
        return self.app.test_client().post("/api/pagos/webhook", data=crudo, headers=cab, content_type="application/json")

    def evento_pago(self, sid, extra=0, sub="sub_1", cliente="cus_1", pagado="paid"):
        return {"type": "checkout.session.completed", "data": {"object": {
            "mode": "subscription", "payment_status": pagado, "client_reference_id": sid, "customer": cliente, "subscription": sub,
            "metadata": {"sala_id": sid, "bloques_extra": str(extra)}}}}

    def agente_con_llave(self, sid, llave="dk_ch_" + "a" * 40):
        self.db.run("INSERT INTO chat_miembros (id, sala_id, nombre, rol, llave_hash, ultimos4, estado, creada) VALUES (%s, %s, 'Pluma', 'escritor', %s, %s, 'activo', %s)",
                    (nuevo_id(), sid, ag._huella(llave), llave[-4:], ahora()))
        return llave

    # ------------------------------------------------------------------ plan y precios
    def test_sala_nueva_queda_oculta_hasta_pagar_o_usar_codigo(self):
        """El cobro va ANTES de crear: la sala nace 'pendiente' (no se lista ni cuenta en el limite) y aparece al activarse el plan."""
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(self.fila(sid)["plan_estado"], "pendiente")
        self.assertEqual(c.get("/api/agentes/chat/salas").get_json()["salas"], [])
        self.assertEqual(self.acceso(c, sid, "Pluma", "escritor").status_code, 402)
        r = self.comprar(c, sid, extra=0, codigo="no-existe")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(c.get("/api/agentes/chat/salas").get_json()["salas"], [])
        r = self.comprar(c, sid, extra=0, codigo="GRATIS-FRAN")
        self.assertTrue(r.get_json()["activado"])
        salas = c.get("/api/agentes/chat/salas").get_json()["salas"]
        self.assertEqual([x["id"] for x in salas], [sid])
        self.assertEqual(salas[0]["plan"]["estado"], "activo")

    def test_salas_pendientes_no_cuentan_para_el_limite_y_las_viejas_se_borran(self):
        c = self.cliente()
        for i in range(8):
            self.sala(c, "P%d" % i)                       # 8 pendientes: mas que el limite, pero ninguna cuenta
        viejo = self.sala(c, "Vieja")
        self.db.run("UPDATE chat_salas SET creada = '2020-01-01T00:00:00Z' WHERE id = %s", (viejo,))
        c.get("/api/agentes/chat/salas")
        self.assertIsNone(self.fila(viejo))

    def test_sala_sin_plan_de_antes_sigue_visible_con_los_precios(self):
        c = self.cliente()
        sid = self.sala(c)
        self.db.run("UPDATE chat_salas SET plan_estado = 'sin_plan' WHERE id = %s", (sid,))      # como quedan las de antes del cobro
        j = c.get("/api/agentes/chat/salas").get_json()
        self.assertEqual(j["salas"][0]["plan"], {"estado": "sin_plan", "origen": None, "bloques_extra": 0, "capacidad": 0, "precio_mensual": 199, "administrable": False, "cancela_en": None})
        self.assertEqual(j["precios"], {"moneda": "MXN", "base": 199, "extra": 100, "agentes_base": 10, "bloque": 10, "max_bloques": 20, "stripe": True})
        self.assertNotIn("stripe_cliente", json.dumps(j))

    def test_precio_mensual_199_mas_100_por_cada_10_extra(self):
        self.assertEqual([pago.centavos(e) // 100 for e in (0, 1, 2, 5)], [199, 299, 399, 699])
        self.assertEqual([pago.paquetes_necesarios(n) for n in (0, 10, 11, 20, 21)], [0, 0, 1, 1, 2])

    def test_organizacion_existente_conserva_sus_datos_y_solo_pide_comprar(self):
        """Una sala creada antes del cobro (sin plan) no pierde mensajes ni accesos: se ve, pero esta bloqueada."""
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid)
        self.assertEqual(self.acceso(c, sid, "Pluma", "escritor").status_code, 201)
        c.post("/api/agentes/chat/salas/%s/mensajes" % sid, json={"texto": "hola"}, headers=ORIGEN)
        self.db.run("UPDATE chat_salas SET plan_estado = 'sin_plan', plan_origen = NULL WHERE id = %s", (sid,))      # como quedan las de antes
        vistos = c.get("/api/agentes/chat/salas/%s/mensajes" % sid)
        self.assertEqual(vistos.status_code, 200)
        self.assertTrue(any(m["texto"] == "hola" for m in vistos.get_json()["mensajes"]))
        self.assertEqual(len(c.get("/api/agentes/chat/salas").get_json()["salas"][0]["miembros"]), 1)

    def test_sin_plan_no_se_da_acceso_ni_se_escribe(self):
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(self.acceso(c, sid, "Pluma").status_code, 402)
        self.assertEqual(c.post("/api/agentes/chat/salas/%s/mensajes" % sid, json={"texto": "hola"}, headers=ORIGEN).status_code, 402)

    def test_la_api_del_agente_da_402_sin_plan_y_funciona_con_plan(self):
        c = self.cliente()
        sid = self.sala(c)
        llave = self.agente_con_llave(sid)
        r = self.app.test_client().get(API + "/ping", headers={"Authorization": "Bearer " + llave})
        self.assertEqual(r.status_code, 402)
        self.poner_plan(sid)
        r = self.app.test_client().get(API + "/ping", headers={"Authorization": "Bearer " + llave})
        self.assertEqual(r.status_code, 200)

    def test_capacidad_de_10_y_cada_paquete_suma_10(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid)
        for i in range(10):
            self.assertEqual(self.acceso(c, sid, "Agente %d" % i).status_code, 201)
        self.assertEqual(self.acceso(c, sid, "Agente 11").status_code, 400)
        r = c.post("/api/organizaciones/%s/cambiar" % sid, json={"extra": 1}, headers=ORIGEN)         # con codigo es gratis
        self.assertEqual(r.get_json()["plan"]["capacidad"], 20)
        self.assertEqual(self.acceso(c, sid, "Agente 11").status_code, 201)
        r = c.post("/api/organizaciones/%s/cambiar" % sid, json={"extra": 0}, headers=ORIGEN)         # ya hay 11: no se puede bajar a 10
        self.assertEqual(r.status_code, 400)

    # ------------------------------------------------------------------ codigos de descuento
    def test_codigo_valido_activa_gratis_sin_limite_de_usos(self):
        c = self.cliente()
        uno, dos = self.sala(c, "Uno"), self.sala(c, "Dos")
        for sid, codigo in ((uno, "GRATIS-FRAN"), (dos, " gratis-fran ")):       # mismo codigo dos veces y sin distinguir mayusculas
            r = self.comprar(c, sid, extra=2, codigo=codigo)
            self.assertEqual(r.status_code, 200, r.get_json())
            self.assertTrue(r.get_json()["activado"])
        plan = c.get("/api/agentes/chat/salas").get_json()["salas"][0]["plan"]
        self.assertEqual((plan["estado"], plan["origen"], plan["capacidad"], plan["precio_mensual"]), ("activo", "codigo", 30, 0))

    def test_cada_codigo_queda_ligado_a_una_sola_cuenta(self):
        c = self.cliente()
        self.assertEqual(self.comprar(c, self.sala(c), extra=0, codigo="GRATIS-FRAN").status_code, 200)
        otro = self.cliente(sub="s2", email="b@gmail.com")
        sid = self.sala(otro, "Ajena")
        r = self.comprar(otro, sid, extra=0, codigo=" gratis-fran ")
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertFalse(pago.activo(self.fila(sid)))
        self.assertEqual(self.comprar(otro, sid, extra=0, codigo="otro-codigo").status_code, 200)

    def test_solo_valen_los_codigos_de_la_variable(self):
        c = self.cliente()
        sid = self.sala(c)
        for malo in ("OTRO", "gratis", "GRATIS-FRANX", "' OR 1=1 --"):
            self.assertEqual(self.comprar(c, sid, extra=0, codigo=malo).status_code, 400, malo)
        self.assertFalse(pago.activo(self.fila(sid)))
        sin_codigos = self.cliente(ORG_CODIGOS=[])
        self.assertEqual(self.comprar(sin_codigos, sid, extra=0, codigo="GRATIS-FRAN").status_code, 400)

    def test_demasiados_codigos_incorrectos_se_frenan(self):
        c = self.cliente()
        sid = self.sala(c)
        for _ in range(pago.MAX_INTENTOS_CODIGO):
            self.assertEqual(self.comprar(c, sid, extra=0, codigo="MAL").status_code, 400)
        self.assertEqual(self.comprar(c, sid, extra=0, codigo="GRATIS-FRAN").status_code, 429)

    # ------------------------------------------------------------------ Stripe: Checkout
    def test_comprar_abre_checkout_con_los_precios_en_pesos(self):
        c = self.cliente()
        sid = self.sala(c)
        with mock.patch.object(pago.requests, "request", return_value=Resp({"url": "https://checkout.stripe.com/c/pay/abc"})) as pet:
            r = self.comprar(c, sid, extra=3)
        self.assertEqual(r.get_json(), {"url": "https://checkout.stripe.com/c/pay/abc"})
        args, kw = pet.call_args
        self.assertEqual(args, ("POST", "https://api.stripe.com/v1/checkout/sessions"))
        self.assertEqual(kw["headers"]["Authorization"], "Bearer sk_test_x")
        d = kw["data"]
        self.assertEqual(d["mode"], "subscription")
        self.assertEqual((d["line_items[0][price_data][currency]"], d["line_items[0][price_data][unit_amount]"], d["line_items[0][quantity]"]), ("mxn", 19900, 1))
        self.assertEqual((d["line_items[1][price_data][unit_amount]"], d["line_items[1][quantity]"]), (10000, 3))
        self.assertEqual(d["line_items[1][price_data][recurring][interval]"], "month")
        self.assertEqual((d["client_reference_id"], d["metadata[sala_id]"], d["metadata[bloques_extra]"]), (sid, sid, 3))
        self.assertEqual(d["subscription_data[metadata][bloques_extra]"], 3)
        self.assertEqual(d["customer_email"], "ana@gmail.com")
        self.assertTrue(d["success_url"].startswith("https://dedika.example/cuenta?org=ok"))
        self.assertFalse(pago.activo(self.fila(sid)))          # solo el webhook activa el plan, nunca el regreso del navegador

    def test_sin_extras_el_checkout_lleva_una_sola_linea(self):
        c = self.cliente()
        sid = self.sala(c)
        with mock.patch.object(pago.requests, "request", return_value=Resp({"url": "u"})) as pet:
            self.comprar(c, sid, extra=0)
        self.assertNotIn("line_items[1][quantity]", pet.call_args[1]["data"])

    def test_sin_llave_de_stripe_no_hay_pago_pero_el_codigo_sigue_sirviendo(self):
        c = self.cliente(STRIPE_SECRET_KEY="")
        sid = self.sala(c)
        self.assertEqual(self.comprar(c, sid, extra=0).status_code, 503)
        self.assertFalse(c.get("/api/agentes/chat/salas").get_json()["precios"]["stripe"])
        self.assertEqual(self.comprar(c, sid, extra=0, codigo="GRATIS-FRAN").status_code, 200)

    def test_validaciones_al_comprar(self):
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(self.comprar(c, sid, extra=-1).status_code, 400)
        self.assertEqual(self.comprar(c, sid, extra=pago.MAX_BLOQUES + 1).status_code, 400)
        self.assertEqual(self.comprar(c, sid, extra="x").status_code, 400)
        self.assertEqual(c.post("/api/organizaciones/noexiste/comprar", json={"extra": 0}, headers=ORIGEN).status_code, 404)
        self.poner_plan(sid)
        self.assertEqual(self.comprar(c, sid, extra=0).status_code, 400)          # ya tiene plan
        otra = self.sala(c, "Con 12")
        self.poner_plan(otra)
        for i in range(12):
            self.db.run("INSERT INTO chat_miembros (id, sala_id, nombre, rol, llave_hash, ultimos4, estado, creada) VALUES (%s, %s, %s, 'lector', %s, 'xxxx', 'activo', %s)",
                        (nuevo_id(), otra, "A%d" % i, nuevo_id(), ahora()))
        self.db.run("UPDATE chat_salas SET plan_estado = 'vencido' WHERE id = %s", (otra,))
        self.assertEqual(self.comprar(c, otra, extra=0).status_code, 400)          # 12 agentes no caben en 10
        with mock.patch.object(pago.requests, "request", return_value=Resp({"url": "u"})):
            self.assertEqual(self.comprar(c, otra, extra=1).status_code, 200)

    def test_una_sala_ajena_no_se_puede_comprar(self):
        c = self.cliente()
        sid = self.sala(c)
        otro = self.cliente(sub="s2", email="b@gmail.com")
        r = otro.post("/api/organizaciones/%s/comprar" % sid, json={"extra": 0, "codigo": "GRATIS-FRAN"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(pago.activo(self.fila(sid)))

    # ------------------------------------------------------------------ Stripe: webhook
    def test_webhook_activa_el_plan_con_los_extras_pagados(self):
        c = self.cliente()
        sid = self.sala(c)
        r = self.aviso_stripe(self.evento_pago(sid, extra=2))
        self.assertEqual(r.status_code, 200, r.get_json())
        f = self.fila(sid)
        self.assertEqual((f["plan_estado"], f["plan_origen"], f["bloques_extra"], f["stripe_cliente"], f["stripe_suscripcion"]), ("activo", "stripe", 2, "cus_1", "sub_1"))
        plan = c.get("/api/agentes/chat/salas").get_json()["salas"][0]["plan"]
        self.assertEqual((plan["capacidad"], plan["precio_mensual"], plan["administrable"]), (30, 399, True))
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid, extra=2)).status_code, 200)          # repetido: sin efecto raro
        self.assertEqual(self.fila(sid)["bloques_extra"], 2)

    def test_webhook_rechaza_firma_mala_vieja_o_ausente(self):
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid), secreto="whsec_otro").status_code, 400)
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid), t=int(time.time()) - 3600).status_code, 400)
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid), firma=False).status_code, 400)
        self.assertFalse(pago.activo(self.fila(sid)))
        sin_secreto = self.cliente(STRIPE_WEBHOOK_SECRET="")
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid)).status_code, 503)
        self.assertIsNotNone(sin_secreto)

    def test_webhook_ignora_pagos_sin_pagar_o_de_salas_que_no_existen(self):
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid, pagado="unpaid")).status_code, 200)
        self.assertEqual(self.aviso_stripe(self.evento_pago("no-existe")).status_code, 200)
        self.assertEqual(self.aviso_stripe(self.evento_pago(sid, extra=999)).status_code, 200)
        self.assertFalse(pago.activo(self.fila(sid)))

    def test_cuando_la_suscripcion_termina_la_sala_queda_en_pausa_sin_perder_datos(self):
        c = self.cliente()
        sid = self.sala(c)
        self.aviso_stripe(self.evento_pago(sid, extra=1))
        self.acceso(c, sid, "Pluma", "escritor")
        llave = self.agente_con_llave(sid)
        antes = self.db.uno("SELECT COUNT(*) AS n FROM chat_mensajes WHERE sala_id = %s", (sid,))["n"]
        r = self.aviso_stripe({"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_1", "status": "canceled", "metadata": {"sala_id": sid}}}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.fila(sid)["plan_estado"], "vencido")
        self.assertEqual(c.get("/api/agentes/chat/salas").get_json()["salas"][0]["plan"]["estado"], "vencido")
        self.assertEqual(len(c.get("/api/agentes/chat/salas").get_json()["salas"][0]["miembros"]), 2)
        self.assertGreaterEqual(self.db.uno("SELECT COUNT(*) AS n FROM chat_mensajes WHERE sala_id = %s", (sid,))["n"], antes)
        self.assertEqual(self.app.test_client().get(API + "/ping", headers={"Authorization": "Bearer " + llave}).status_code, 402)
        self.assertEqual(self.comprar(c, sid, extra=1, codigo="GRATIS-FRAN").status_code, 200)          # y se puede renovar

    def test_aviso_de_una_suscripcion_vieja_no_apaga_la_nueva(self):
        c = self.cliente()
        sid = self.sala(c)
        self.aviso_stripe(self.evento_pago(sid, sub="sub_nueva"))
        self.aviso_stripe({"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_vieja", "status": "canceled", "metadata": {"sala_id": sid}}}})
        self.assertEqual(self.fila(sid)["plan_estado"], "activo")

    def test_webhook_actualiza_los_extras_cuando_cambia_la_suscripcion(self):
        c = self.cliente()
        sid = self.sala(c)
        self.aviso_stripe(self.evento_pago(sid, extra=0))
        self.aviso_stripe({"type": "customer.subscription.updated", "data": {"object": {"id": "sub_1", "status": "active", "customer": "cus_1", "metadata": {"sala_id": sid, "bloques_extra": "4"}}}})
        self.assertEqual(self.fila(sid)["bloques_extra"], 4)
        self.aviso_stripe({"type": "customer.subscription.updated", "data": {"object": {"id": "sub_1", "status": "unpaid", "metadata": {"sala_id": sid}}}})
        self.assertEqual(self.fila(sid)["plan_estado"], "vencido")

    def test_el_webhook_no_pide_sesion_ni_origen_pero_el_resto_si(self):
        self.cliente()
        anonimo = self.app.test_client()
        self.assertEqual(anonimo.post("/api/pagos/webhook", data=b"{}", content_type="application/json").status_code, 400)       # llega a la firma
        self.assertEqual(anonimo.post("/api/organizaciones/x/comprar", json={"extra": 0}).status_code, 403)                     # sin Origin
        self.assertEqual(anonimo.post("/api/organizaciones/x/comprar", json={"extra": 0}, headers=ORIGEN).status_code, 401)     # sin sesion

    def test_firma_valida_acepta_varias_firmas_y_rechaza_basura(self):
        cuerpo = b'{"a":1}'
        buena = firmar(cuerpo, "s", t=1000)
        self.assertTrue(pago.firma_valida(cuerpo, buena, "s", ahora_t=1100))
        self.assertTrue(pago.firma_valida(cuerpo, buena + ",v1=00ff", "s", ahora_t=1100))
        self.assertFalse(pago.firma_valida(cuerpo, buena, "s", ahora_t=1000 + pago.TOLERANCIA_FIRMA + 1))
        self.assertFalse(pago.firma_valida(cuerpo + b" ", buena, "s", ahora_t=1100))
        for malo in (None, "", "t=abc,v1=00", "v1=00", "t=1000"):
            self.assertFalse(pago.firma_valida(cuerpo, malo, "s", ahora_t=1100))
        self.assertFalse(pago.firma_valida(cuerpo, buena, "", ahora_t=1100))

    # ------------------------------------------------------------------ Stripe: cambiar paquetes y portal
    def test_cambiar_paquetes_con_stripe_actualiza_la_cantidad_y_prorratea(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, extra=1, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        sub = {"items": {"data": [{"id": "si_base", "price": {"product": {"metadata": {"tipo": "base"}}}},
                                  {"id": "si_extra", "price": {"product": {"metadata": {"tipo": "extra"}}}}]}}
        with mock.patch.object(pago.requests, "request", side_effect=[Resp(sub), Resp({}), Resp({})]) as pet:
            r = c.post("/api/organizaciones/%s/cambiar" % sid, json={"extra": 3}, headers=ORIGEN)
        self.assertEqual(r.get_json()["plan"]["capacidad"], 40)
        llamadas = [(a[0][0], a[0][1].replace(pago.STRIPE_API, ""), a[1].get("data")) for a in pet.call_args_list]
        self.assertEqual(llamadas[0][:2], ("GET", "subscriptions/sub_1"))
        self.assertEqual(llamadas[1], ("POST", "subscription_items/si_extra", {"proration_behavior": "create_prorations", "quantity": 3}))
        self.assertEqual(llamadas[2], ("POST", "subscriptions/sub_1", {"metadata[bloques_extra]": 3}))
        self.assertEqual(self.fila(sid)["bloques_extra"], 3)

    def test_agregar_el_primer_paquete_crea_producto_y_item(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, extra=0, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        sub = {"items": {"data": [{"id": "si_base", "price": {"product": {"metadata": {"tipo": "base"}}}}]}}
        with mock.patch.object(pago.requests, "request", side_effect=[Resp(sub), Resp({"id": "prod_x"}), Resp({}), Resp({})]) as pet:
            c.post("/api/organizaciones/%s/cambiar" % sid, json={"extra": 1}, headers=ORIGEN)
        rutas = [a[0][1].replace(pago.STRIPE_API, "") for a in pet.call_args_list]
        self.assertEqual(rutas, ["subscriptions/sub_1", "products", "subscription_items", "subscriptions/sub_1"])
        item = pet.call_args_list[2][1]["data"]
        self.assertEqual((item["price_data[product]"], item["price_data[unit_amount]"], item["quantity"]), ("prod_x", 10000, 1))
        self.assertEqual(self.fila(sid)["bloques_extra"], 1)

    def test_si_stripe_falla_el_plan_no_cambia(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, extra=1, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        with mock.patch.object(pago.requests, "request", return_value=Resp({"error": {"message": "boom secreto"}}, 402)):
            r = c.post("/api/organizaciones/%s/cambiar" % sid, json={"extra": 2}, headers=ORIGEN)
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("boom", r.get_data(as_text=True))          # el detalle de Stripe no llega a la pantalla
        self.assertEqual(self.fila(sid)["bloques_extra"], 1)

    def test_portal_solo_con_pagos_de_stripe(self):
        c = self.cliente()
        sid = self.sala(c)
        self.assertEqual(c.post("/api/organizaciones/%s/portal" % sid, headers=ORIGEN).status_code, 400)
        self.poner_plan(sid, extra=0, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        with mock.patch.object(pago.requests, "request", return_value=Resp({"url": "https://billing.stripe.com/p/x"})) as pet:
            r = c.post("/api/organizaciones/%s/portal" % sid, headers=ORIGEN)
        self.assertEqual(r.get_json(), {"url": "https://billing.stripe.com/p/x"})
        self.assertEqual(pet.call_args[1]["data"], {"customer": "cus_1", "return_url": "https://dedika.example/cuenta"})

    def test_candado_de_solo_admin_tambien_cubre_los_pagos(self):
        self.cliente(sub="s0", email="primero@gmail.com")          # la primera cuenta que entra es la administradora
        c = self.cliente(AGENTES_SOLO_ADMIN=True)
        self.assertEqual(c.post("/api/organizaciones/x/comprar", json={"extra": 0}, headers=ORIGEN).status_code, 403)

    # ------------------------------------------------------------------ cupos, cancelar y nombre (plan pagado como cupo)
    def cupos(self):
        return self.db.run("SELECT * FROM org_cupos")

    def test_borrar_organizacion_con_plan_deja_un_cupo(self):
        c = self.cliente()
        sid = self.sala(c, "Equipo viejo")
        self.poner_plan(sid, extra=1, origen="codigo")
        self.assertEqual(c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN).status_code, 200)
        cupos = self.cupos()
        self.assertEqual(len(cupos), 1)
        self.assertEqual((cupos[0]["bloques_extra"], cupos[0]["nombre_origen"], cupos[0]["plan_origen"]), (1, "Equipo viejo", "codigo"))

    def test_borrar_sin_plan_no_deja_cupo(self):
        c = self.cliente()
        sid = self.sala(c)
        c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN)
        self.assertEqual(self.cupos(), [])

    def test_usar_el_cupo_en_una_organizacion_nueva(self):
        c = self.cliente()
        sid = self.sala(c, "Uno")
        self.poner_plan(sid, extra=2, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN)
        cupo = self.cupos()[0]
        r = c.post("/api/agentes/chat/salas", json={"nombre": "Dos", "cupo": cupo["id"]}, headers=ORIGEN)
        self.assertIn(r.status_code, (200, 201), r.get_json())
        nueva = self.db.uno("SELECT * FROM chat_salas WHERE nombre = %s", ("Dos",))
        self.assertEqual((nueva["plan_estado"], nueva["bloques_extra"], nueva["stripe_suscripcion"]), ("activo", 2, "sub_1"))
        self.assertEqual(self.cupos(), [])                             # el cupo se gasta: la misma suscripcion, un solo cobro

    def test_cupo_ajeno_no_se_puede_usar(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="codigo")
        c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN)
        cupo = self.cupos()[0]
        otro = self.cliente(sub="s2", email="beto@gmail.com")
        r = otro.post("/api/agentes/chat/salas", json={"nombre": "Robo", "cupo": cupo["id"]}, headers=ORIGEN)
        self.assertGreaterEqual(r.status_code, 400)
        self.assertEqual(len(self.cupos()), 1)

    def test_planes_lista_organizaciones_cupos_y_motivos(self):
        c = self.cliente()
        sid = self.sala(c, "Activa")
        self.poner_plan(sid, extra=1, origen="codigo")
        otra = self.sala(c, "Se va")
        self.poner_plan(otra, origen="codigo")
        c.delete("/api/agentes/chat/salas/%s" % otra, headers=ORIGEN)
        j = c.get("/api/organizaciones/planes").get_json()
        self.assertEqual(sorted(p["tipo"] for p in j["planes"]), ["cupo", "sala"])
        self.assertIn("caro", [m["id"] for m in j["motivos"]])

    def test_cancelar_pide_motivo_valido(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="codigo")
        for motivo in (None, "", "inventado"):
            r = c.post("/api/organizaciones/cancelar", json={"tipo": "sala", "id": sid, "motivo": motivo}, headers=ORIGEN)
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fila(sid)["plan_estado"], "activo")

    def test_cancelar_plan_con_codigo_termina_al_momento_y_guarda_la_encuesta(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="codigo")
        r = c.post("/api/organizaciones/cancelar", json={"tipo": "sala", "id": sid, "motivo": "caro", "comentario": "  muy caro  "}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.fila(sid)["plan_estado"], "vencido")
        enc = self.db.run("SELECT * FROM org_cancelaciones")
        self.assertEqual([(e["motivo"], e["comentario"], e["tipo"]) for e in enc], [("caro", "muy caro", "sala")])

    def test_cancelar_con_stripe_sigue_activo_hasta_el_fin_del_periodo(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="stripe", cliente="cus_1", suscripcion="sub_1")
        with mock.patch.object(pago.requests, "request", return_value=Resp({"current_period_end": 1798000000})) as pet:
            r = c.post("/api/organizaciones/cancelar", json={"tipo": "sala", "id": sid, "motivo": "poco_uso"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(pet.call_args[1]["data"], {"cancel_at_period_end": "true"})
        f = self.fila(sid)
        self.assertEqual(f["plan_estado"], "activo")                    # ya pagado: sigue hasta el fin del periodo
        self.assertTrue(f["plan_cancela_en"])
        self.assertEqual(r.get_json()["cancela_en"], f["plan_cancela_en"])
        r2 = c.post("/api/organizaciones/cancelar", json={"tipo": "sala", "id": sid, "motivo": "caro"}, headers=ORIGEN)
        self.assertEqual(r2.status_code, 400)                           # ya estaba cancelado

    def test_cancelar_un_cupo_con_codigo_lo_borra(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="codigo")
        c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN)
        cupo = self.cupos()[0]
        r = c.post("/api/organizaciones/cancelar", json={"tipo": "cupo", "id": cupo["id"], "motivo": "prueba"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.cupos(), [])

    def test_no_se_cancela_el_plan_de_otra_persona(self):
        c = self.cliente()
        sid = self.sala(c)
        self.poner_plan(sid, origen="codigo")
        otro = self.cliente(sub="s2", email="beto@gmail.com")
        r = otro.post("/api/organizaciones/cancelar", json={"tipo": "sala", "id": sid, "motivo": "caro"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.fila(sid)["plan_estado"], "activo")

    def test_cambiar_el_nombre_de_la_organizacion(self):
        c = self.cliente()
        sid = self.sala(c, "Viejo")
        r = c.patch("/api/agentes/chat/salas/%s" % sid, json={"nombre": "  Nuevo nombre "}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.fila(sid)["nombre"], "Nuevo nombre")
        self.assertEqual(c.patch("/api/agentes/chat/salas/%s" % sid, json={"nombre": "  "}, headers=ORIGEN).status_code, 400)


if __name__ == "__main__":
    unittest.main()
