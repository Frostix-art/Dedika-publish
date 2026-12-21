"""Cobro de Agentes (app/agentes_pago.py): $199 MXN por hasta 3 agentes, +$100 por agente extra, mismo codigo del 100% que Organizaciones,
sin borrar los agentes de quien ya los tiene. Base temporal; Stripe se simula (no toca ninguna red)."""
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
from app import agentes as ag, agentes_pago as pago, auth, create_app, organizaciones_pago as op  # noqa: E402
from app.db import Database  # noqa: E402
from test_tiktok_publicar import CFG, ORIGEN  # noqa: E402

SECRETO = "whsec_prueba"


def firmar(cuerpo, secreto=SECRETO):
    t = int(time.time())
    return "t=%d,v1=%s" % (t, hmac.new(secreto.encode(), ("%d." % t).encode() + cuerpo, hashlib.sha256).hexdigest())


class PruebasPagoAgentes(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        ag._FALLOS.clear()
        ag._USOS.clear()
        op._INTENTOS.clear()
        self.cliente("s0", "root@gmail.com")             # la primera cuenta es la del administrador: las demas son miembros

    def cliente(self, sub="s1", email="ana@gmail.com", cobro=True):
        cfg = dict(CFG, AGENTES_SOLO_ADMIN=False, AGENTES_COBRO=cobro, STRIPE_SECRET_KEY="sk_test_x", STRIPE_WEBHOOK_SECRET=SECRETO,
                   ORG_CODIGOS=["GRATIS-FRAN"], APP_URL="https://dedika.example")
        self.app = create_app(cfg, db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Uno"):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": ["youtube"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def crear(self, c, n=1):
        r = c.post("/api/agentes", json={"nombre": "Bot %d" % n, "grupos": [self.grupo(c, "G%d" % n)], "permisos": ["leer"]}, headers=ORIGEN)
        return r, (r.get_json() or {})

    def llamar(self, llave):
        return self.app.test_client().get("/api/agente/v1/yo", headers={"Authorization": "Bearer " + llave})

    def plan(self, c):
        return c.get("/api/agentes").get_json()["plan"]

    def comprar(self, c, **cuerpo):
        return c.post("/api/agentes/plan/comprar", json=cuerpo, headers=ORIGEN)

    def uid(self, email="ana@gmail.com"):
        return self.db.uno("SELECT id FROM usuarios WHERE email = %s", (email,))["id"]

    def aviso_stripe(self, evento):
        crudo = json.dumps(evento).encode()
        return self.app.test_client().post("/api/pagos/webhook", data=crudo, headers={"Stripe-Signature": firmar(crudo)}, content_type="application/json")

    # ------------------------------------------------------------------ sin plan
    def test_sin_plan_no_se_pueden_crear_agentes_y_se_ve_la_compra(self):
        c = self.cliente()
        j = c.get("/api/agentes").get_json()
        self.assertEqual(j["plan"]["estado"], "sin_plan")
        self.assertFalse(j["plan"]["exento"])
        self.assertEqual((j["precios"]["base"], j["precios"]["extra"], j["precios"]["agentes_base"]), (199, 100, 3))
        r, j = self.crear(c)
        self.assertEqual(r.status_code, 402)
        self.assertTrue(j["plan_requerido"])
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_llaves")["n"], 0)

    def test_el_administrador_no_paga(self):
        c = self.cliente("s0", "root@gmail.com")
        self.assertTrue(self.plan(c)["exento"])
        self.assertEqual(self.crear(c)[0].status_code, 201)

    def test_con_el_cobro_apagado_todos_usan_agentes(self):
        c = self.cliente(cobro=False)
        self.assertTrue(self.plan(c)["exento"])
        self.assertEqual(self.crear(c)[0].status_code, 201)

    def test_los_agentes_de_antes_se_conservan_pero_no_sirven_sin_plan(self):
        c = self.cliente(cobro=False)
        llaves = [self.crear(c, n)[1]["llave"] for n in range(5)]
        self.assertEqual(self.llamar(llaves[0]).status_code, 200)
        c = self.cliente()                                                       # se enciende el cobro: mismos datos
        self.assertEqual(len(c.get("/api/agentes").get_json()["agentes"]), 5)    # nada se borro
        r = self.llamar(llaves[0])
        self.assertEqual(r.status_code, 402)
        self.assertIn("plan de Agentes", r.get_json()["error"])
        self.assertEqual(self.plan(c)["minimo_extra"], 2)                        # 5 agentes = 3 incluidos + 2 extra
        self.assertEqual(self.comprar(c, extra=1, codigo="GRATIS-FRAN").status_code, 400)
        self.assertEqual(self.comprar(c, extra=2, codigo="GRATIS-FRAN").status_code, 200)
        self.assertEqual(self.llamar(llaves[0]).status_code, 200)                # al activar vuelven a servir
        self.assertEqual(self.plan(c)["capacidad"], 5)

    # ------------------------------------------------------------------ codigo
    def test_un_codigo_usado_por_una_cuenta_no_le_sirve_a_otra(self):
        self.assertEqual(self.comprar(self.cliente(), codigo="GRATIS-FRAN").status_code, 200)
        otro = self.cliente("s2", "b@gmail.com")
        self.assertEqual(self.comprar(otro, codigo="gratis-fran").status_code, 400)
        self.assertNotEqual(self.plan(otro)["estado"], "activo")

    def test_codigo_activa_el_plan_con_3_agentes(self):
        c = self.cliente()
        self.assertEqual(self.comprar(c, codigo="NO-VALE").status_code, 400)
        self.assertEqual(self.plan(c)["estado"], "sin_plan")
        r = self.comprar(c, codigo="gratis-fran")                                # sin distinguir mayusculas
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["activado"])
        p = self.plan(c)
        self.assertEqual((p["estado"], p["origen"], p["capacidad"], p["precio_mensual"]), ("activo", "codigo", 3, 0))
        for n in range(3):
            self.assertEqual(self.crear(c, n)[0].status_code, 201)
        r, _ = self.crear(c, 9)
        self.assertEqual(r.status_code, 400)                                     # el cuarto no cabe
        self.assertEqual(self.comprar(c, codigo="GRATIS-FRAN").status_code, 400)  # ya esta activo

    def test_cambiar_agentes_extra(self):
        c = self.cliente()
        self.comprar(c, codigo="GRATIS-FRAN")
        self.assertEqual(c.post("/api/agentes/plan/cambiar", json={"extra": 2}, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.plan(c)["capacidad"], 5)
        for n in range(5):
            self.assertEqual(self.crear(c, n)[0].status_code, 201)
        r = c.post("/api/agentes/plan/cambiar", json={"extra": 1}, headers=ORIGEN)
        self.assertEqual(r.status_code, 400)                                     # no se puede bajar de lo que ya tiene
        self.assertEqual(c.post("/api/agentes/plan/cambiar", json={"extra": 99}, headers=ORIGEN).status_code, 400)

    # ------------------------------------------------------------------ Stripe
    def test_comprar_abre_stripe_con_los_precios_correctos(self):
        c = self.cliente()
        with mock.patch.object(op, "_stripe", return_value={"url": "https://stripe.example/pago"}) as st:
            r = self.comprar(c, extra=2)
        self.assertEqual(r.get_json()["url"], "https://stripe.example/pago")
        _, ruta, datos = st.call_args[0]
        self.assertEqual(ruta, "checkout/sessions")
        self.assertEqual(datos["line_items[0][price_data][unit_amount]"], 19900)
        self.assertEqual(datos["line_items[1][price_data][unit_amount]"], 10000)
        self.assertEqual(datos["line_items[1][quantity]"], 2)
        self.assertEqual(datos["line_items[0][price_data][currency]"], "mxn")
        self.assertEqual(datos["metadata[tipo]"], "agentes")
        self.assertEqual(datos["metadata[usuario_id]"], self.uid())
        self.assertEqual(datos["customer_email"], "ana@gmail.com")
        self.assertEqual(self.plan(c)["estado"], "sin_plan")                     # solo el aviso de Stripe lo activa

    def test_el_aviso_de_pago_activa_y_el_de_cancelacion_lo_vence_sin_borrar(self):
        c = self.cliente()
        llave = None
        uid = self.uid()
        r = self.aviso_stripe({"type": "checkout.session.completed", "data": {"object": {
            "mode": "subscription", "payment_status": "paid", "client_reference_id": "agentes:" + uid, "customer": "cus_1",
            "subscription": "sub_1", "metadata": {"tipo": "agentes", "usuario_id": uid, "extra": "1"}}}})
        self.assertEqual(r.status_code, 200)
        p = self.plan(c)
        self.assertEqual((p["estado"], p["origen"], p["capacidad"], p["precio_mensual"], p["administrable"]), ("activo", "stripe", 4, 299, True))
        llave = self.crear(c)[1]["llave"]
        self.aviso_stripe({"type": "customer.subscription.deleted", "data": {"object": {
            "id": "sub_1", "status": "canceled", "customer": "cus_1", "metadata": {"tipo": "agentes", "usuario_id": uid, "extra": "1"}}}})
        self.assertEqual(self.plan(c)["estado"], "vencido")
        self.assertEqual(len(c.get("/api/agentes").get_json()["agentes"]), 1)    # el agente sigue ahi
        self.assertEqual(self.llamar(llave).status_code, 402)

    def test_un_aviso_de_organizaciones_no_toca_el_plan_de_agentes(self):
        c = self.cliente()
        self.comprar(c, codigo="GRATIS-FRAN")
        self.aviso_stripe({"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_otra", "status": "canceled", "metadata": {}}}})
        self.assertEqual(self.plan(c)["estado"], "activo")

    # ------------------------------------------------------------------ cancelar
    def test_cancelar_con_codigo_termina_al_momento_y_aparece_en_planes(self):
        c = self.cliente()
        self.comprar(c, codigo="GRATIS-FRAN")
        lista = c.get("/api/organizaciones/planes").get_json()["planes"]
        self.assertIn(("agentes", "plan"), [(p["tipo"], p["id"]) for p in lista])
        r = c.post("/api/organizaciones/cancelar", json={"tipo": "agentes", "id": "plan", "motivo": "caro"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.plan(c)["estado"], "vencido")
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM org_cancelaciones WHERE tipo = 'agentes'")["n"], 1)
        self.assertEqual(self.comprar(c, codigo="GRATIS-FRAN").status_code, 200)  # puede volver a activarlo

    def test_cancelar_con_stripe_sigue_activo_hasta_fin_de_periodo(self):
        c = self.cliente()
        uid = self.uid()
        self.db.run("INSERT INTO agentes_planes (usuario_id, plan_estado, plan_origen, extra, stripe_cliente, stripe_suscripcion, creada) "
                    "VALUES (%s, 'activo', 'stripe', 0, 'cus_1', 'sub_1', '2026-12-20')", (uid,))
        with mock.patch.object(op, "_stripe", return_value={"current_period_end": 1798000000}) as st:
            r = c.post("/api/organizaciones/cancelar", json={"tipo": "agentes", "id": "plan", "motivo": "caro"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(st.call_args[0][1], "subscriptions/sub_1")
        p = self.plan(c)
        self.assertEqual(p["estado"], "activo")
        self.assertTrue(p["cancela_en"])


if __name__ == "__main__":
    unittest.main()
