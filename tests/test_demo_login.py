"""Pruebas de la cuenta de prueba (correo y contrasena en Railway) para quien revisa la app: sin Google, solo datos de ejemplo."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import auth  # noqa: E402
from test_auth import ORIGEN, PruebasAuth, info  # noqa: E402

DEMO = {"DEMO_LOGIN_ACTIVO": True, "DEMO_EMAIL": "revisor@dedika.com", "DEMO_PASSWORD": "Clave-de-prueba-123"}
BUENA = {"email": "revisor@dedika.com", "clave": "Clave-de-prueba-123"}


class PruebasDemoLogin(unittest.TestCase):
    cliente, crear, crear_misma_db, entrar = (PruebasAuth.cliente, PruebasAuth.crear, PruebasAuth.crear_misma_db, PruebasAuth.entrar)
    assertIn = unittest.TestCase.assertIn

    def setUp(self):
        auth._FALLOS_DEMO.clear()      # el registro de intentos es del proceso: que una prueba no afecte a otra

    def entrar_demo(self, c, datos=None):
        return c.post("/api/auth/demo", json=BUENA if datos is None else datos, headers=ORIGEN)

    def test_sin_las_variables_la_entrada_con_correo_no_existe(self):
        c = self.crear()
        self.assertFalse(c.get("/api/config").get_json()["demo_login"])
        self.assertEqual(self.entrar_demo(c).status_code, 404)
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])
        solo_uno = self.crear(DEMO_EMAIL="revisor@dedika.com", DEMO_PASSWORD="")
        self.assertFalse(solo_uno.get("/api/config").get_json()["demo_login"])
        self.assertEqual(self.entrar_demo(solo_uno).status_code, 404)

    def test_con_las_variables_pero_sin_el_interruptor_queda_oculta(self):
        c = self.crear(DEMO_EMAIL=DEMO["DEMO_EMAIL"], DEMO_PASSWORD=DEMO["DEMO_PASSWORD"])
        self.assertFalse(c.get("/api/config").get_json()["demo_login"])
        self.assertEqual(self.entrar_demo(c).status_code, 404)

    def test_con_las_variables_la_configuracion_lo_avisa(self):
        self.assertTrue(self.crear(**DEMO).get("/api/config").get_json()["demo_login"])

    def test_credenciales_incorrectas_no_dan_sesion(self):
        c = self.crear(**DEMO)
        for malo in ({"email": "revisor@dedika.com", "clave": "otra"}, {"email": "otro@dedika.com", "clave": BUENA["clave"]},
                     {}, {"email": "", "clave": ""}, {"email": "revisor@dedika.com"}, {"email": ["x"], "clave": {"a": 1}}):
            r = self.entrar_demo(c, malo)
            self.assertEqual(r.status_code, 401, malo)
            self.assertNotIn("dk_demo", r.headers.get("Set-Cookie", ""))
            auth._FALLOS_DEMO.clear()
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_entrar_da_el_usuario_demo_y_no_toca_la_base(self):
        c = self.crear(**DEMO)
        self.assertEqual(self.entrar_demo(c, {"email": " REVISOR@Dedika.com ", "clave": BUENA["clave"]}).status_code, 200)
        u = c.get("/api/auth/me").get_json()["usuario"]
        self.assertEqual((u["demo"], u["email"], u["id"]), (True, "revisor@dedika.com", "demo"))
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM usuarios")["n"], 0)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM sesiones")["n"], 0)

    def test_la_sesion_demo_no_abre_ninguna_ruta_real_de_la_api(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        for ruta in ("/api/grupos", "/api/ajustes", "/api/acceso", "/api/gemini/conversaciones"):
            self.assertEqual(c.get(ruta).status_code, 401, ruta)
        self.assertEqual(c.post("/api/grupos", json={"nombre": "x"}, headers=ORIGEN).status_code, 401)

    def test_la_contrasena_no_se_acepta_por_get_ni_con_otro_origen(self):
        c = self.crear(**DEMO)
        self.assertIn(c.get("/api/auth/demo").status_code, (404, 405))     # solo existe como POST
        self.assertEqual(c.post("/api/auth/demo", json=BUENA, headers={"Origin": "http://otro.com"}).status_code, 403)
        self.assertEqual(c.post("/api/auth/demo", json=BUENA).status_code, 403)

    def test_cerrar_sesion_la_borra(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        self.assertIsNotNone(c.get("/api/auth/me").get_json()["usuario"])
        c.post("/api/auth/logout", headers=ORIGEN)
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_si_cambias_la_contrasena_en_railway_la_sesion_abierta_deja_de_valer(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        c.application.config["DK"]["DEMO_PASSWORD"] = "otra-clave-nueva"
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_si_quitas_las_variables_la_sesion_abierta_deja_de_valer(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        c.application.config["DK"]["DEMO_EMAIL"] = ""
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_una_cookie_falsa_o_de_otro_tipo_no_sirve(self):
        c = self.crear(**DEMO)
        c.set_cookie("dk_demo", "inventada")
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])
        otro = auth.URLSafeTimedSerializer("k" * 32, salt="google-login").dumps("demo")   # firmada, pero con otro uso
        c.set_cookie("dk_demo", otro)
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_la_sesion_demo_caduca(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        antes, auth.DEMO_HORAS = auth.DEMO_HORAS, -1
        try:
            self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])
        finally:
            auth.DEMO_HORAS = antes

    def test_tras_cinco_fallos_se_bloquea_aunque_la_clave_sea_buena(self):
        c = self.crear(**DEMO)
        for _ in range(auth.MAX_FALLOS_DEMO):
            self.assertEqual(self.entrar_demo(c, {"email": "revisor@dedika.com", "clave": "mal"}).status_code, 401)
        self.assertEqual(self.entrar_demo(c).status_code, 429)
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_un_acierto_limpia_los_fallos(self):
        c = self.crear(**DEMO)
        for _ in range(auth.MAX_FALLOS_DEMO - 1):
            self.entrar_demo(c, {"email": "revisor@dedika.com", "clave": "mal"})
        self.assertEqual(self.entrar_demo(c).status_code, 200)
        for _ in range(auth.MAX_FALLOS_DEMO - 1):
            self.assertEqual(self.entrar_demo(c, {"email": "revisor@dedika.com", "clave": "mal"}).status_code, 401)

    def test_google_sigue_funcionando_y_manda_sobre_la_demo(self):
        c = self.crear(**DEMO)
        self.entrar_demo(c)
        self.entrar(c, info("g1", "ana@gmail.com", name="Ana"))
        u = c.get("/api/auth/me").get_json()["usuario"]
        self.assertEqual(u["email"], "ana@gmail.com")
        self.assertNotIn("demo", u)
        self.assertEqual(c.get("/api/grupos").status_code, 200)


if __name__ == "__main__":
    unittest.main()
