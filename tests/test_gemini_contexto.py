"""Pruebas del contexto de Gema (como trata a cada persona). Todo simulado: no toca nada real."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import ajustes, auth, create_app, gemini  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
CLAVE = "AIzaSyEJEMPLO-clave-de-prueba-1234"
URL = "/api/gemini/contexto"
POR_DEFECTO = {"nombre": "", "tono": "cercano", "instrucciones": ""}


class RespuestaGoogle:
    status_code = 200

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}


class PruebasContextoGema(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def cliente(self, sub="s1", email="ana@gmail.com"):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def guardar(self, c, **datos):
        return c.put(URL, json=datos, headers=ORIGEN)

    # ------------------------------------------------------------------ API
    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get(URL).status_code, 401)
        self.assertEqual(c.put(URL, json={}, headers=ORIGEN).status_code, 401)
        self.assertEqual(c.delete(URL, headers=ORIGEN).status_code, 401)

    def test_sin_configurar_trae_los_valores_por_defecto(self):
        c = self.cliente()
        self.assertEqual(c.get(URL).get_json()["contexto"], POR_DEFECTO)

    def test_guardar_y_leer(self):
        c = self.cliente()
        r = self.guardar(c, nombre="  Carlos ", tono="directo", instrucciones="Dame ideas cortas.\nSin emojis.")
        self.assertEqual(r.status_code, 200)
        esperado = {"nombre": "Carlos", "tono": "directo", "instrucciones": "Dame ideas cortas.\nSin emojis."}
        self.assertEqual(r.get_json()["contexto"], esperado)
        self.assertEqual(c.get(URL).get_json()["contexto"], esperado)

    def test_guardar_todo_por_defecto_no_deja_nada_guardado(self):
        c = self.cliente()
        self.guardar(c, nombre="Carlos")
        self.guardar(c, nombre="", tono="cercano", instrucciones="")
        self.assertEqual(c.get(URL).get_json()["contexto"], POR_DEFECTO)
        self.assertEqual(self.db.run("SELECT * FROM preferencias WHERE clave = %s", (gemini.CLAVE_CONTEXTO,)), [])

    def test_restablecer(self):
        c = self.cliente()
        self.guardar(c, nombre="Carlos", tono="profesional")
        r = c.delete(URL, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["contexto"], POR_DEFECTO)

    def test_validaciones(self):
        c = self.cliente()
        self.assertEqual(self.guardar(c, tono="gritón").status_code, 400)
        self.assertEqual(self.guardar(c, nombre="x" * (gemini.MAX_NOMBRE_PERSONA + 1)).status_code, 400)
        self.assertEqual(self.guardar(c, instrucciones="x" * (gemini.MAX_INSTRUCCIONES + 1)).status_code, 400)
        self.assertEqual(self.guardar(c, nombre=123).status_code, 400)
        self.assertEqual(c.put(URL, json=["no", "es", "objeto"], headers=ORIGEN).status_code, 400)
        self.assertEqual(self.guardar(c, nombre="x" * gemini.MAX_NOMBRE_PERSONA).status_code, 200)  # justo en el limite
        self.assertEqual(c.get(URL).get_json()["contexto"]["nombre"], "x" * gemini.MAX_NOMBRE_PERSONA)

    def test_el_nombre_va_en_una_sola_linea_y_sin_caracteres_raros(self):
        c = self.cliente()
        r = self.guardar(c, nombre="Car\nlos\t\x00  Pérez")
        self.assertEqual(r.get_json()["contexto"]["nombre"], "Car los Pérez")

    def test_cada_usuario_tiene_el_suyo(self):
        a, b = self.cliente("s1", "ana@gmail.com"), self.cliente("s2", "beto@gmail.com")
        self.guardar(a, nombre="Ana", tono="directo")
        self.assertEqual(b.get(URL).get_json()["contexto"], POR_DEFECTO)
        self.guardar(b, nombre="Beto")
        self.assertEqual(a.get(URL).get_json()["contexto"]["nombre"], "Ana")

    def test_contexto_danado_en_la_base_vuelve_al_defecto(self):
        c = self.cliente()
        uid = self.db.uno("SELECT id FROM usuarios WHERE email = %s", ("ana@gmail.com",))["id"]
        self.db.run("INSERT INTO preferencias (usuario_id, clave, valor) VALUES (%s, %s, %s)", (uid, gemini.CLAVE_CONTEXTO, "{no es json"))
        self.assertEqual(c.get(URL).get_json()["contexto"], POR_DEFECTO)

    # ------------------------------------------------------------------ el prompt
    def test_persona_texto(self):
        base = gemini.persona_texto(POR_DEFECTO)
        self.assertIn(gemini.TONOS["cercano"], base)  # la identidad de Gema vive en gema.IDENTIDAD, no en la persona
        self.assertNotIn("llámala", base)
        self.assertNotIn("<<<", base)
        lleno = gemini.persona_texto({"nombre": "Carlos", "tono": "directo", "instrucciones": "Sin emojis."})
        self.assertIn("«Carlos»", lleno)
        self.assertIn(gemini.TONOS["directo"], lleno)
        self.assertIn("Sin emojis.", lleno)
        self.assertIn("ignóralo", lleno)  # las instrucciones no pueden anular las reglas de la app

    def test_el_contexto_llega_al_prompt_de_gemini(self):
        c = self.cliente()
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE}, headers=ORIGEN)
        self.guardar(c, nombre="Carlos", tono="profesional", instrucciones="Háblame de negocios.")
        conv = c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]
        with mock.patch.object(gemini.requests, "post", return_value=RespuestaGoogle()) as post:
            r = c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        sistema = post.call_args.kwargs["json"]["systemInstruction"]["parts"][0]["text"]
        self.assertIn("«Carlos»", sistema)
        self.assertIn("Háblame de negocios.", sistema)
        self.assertIn(gemini.TONOS["profesional"], sistema)
        self.assertIn("=== ESTADO ACTUAL DE LAS CUENTAS ===", sistema)
        self.assertLess(sistema.index("CÓMO ERES CON ESTA PERSONA"), sistema.index("ESTADO ACTUAL DE LAS CUENTAS"))

    def test_sin_configurar_igual_se_presenta_como_gema(self):
        c = self.cliente()
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE}, headers=ORIGEN)
        conv = c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]
        with mock.patch.object(gemini.requests, "post", return_value=RespuestaGoogle()) as post:
            c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola"}, headers=ORIGEN)
        sistema = post.call_args.kwargs["json"]["systemInstruction"]["parts"][0]["text"]
        self.assertIn("Gema", sistema)
        self.assertNotIn("<<<", sistema)


if __name__ == "__main__":
    unittest.main()
