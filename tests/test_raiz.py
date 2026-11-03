"""TEMPORAL (demo de TikTok): con RAIZ_ES_PUBLICADOR la pagina del publicador se sirve en "/" y la app principal en
"/publicador". Sin la variable (por defecto) todo queda como siempre.
Correr:  python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, create_app  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
META = b'name="dk-raiz" content="publicador"'
INFO = {"sub": "g1", "email": "a@b.co", "name": "Persona", "picture": "https://lh3.googleusercontent.com/x", "email_verified": True}


class PruebasRaiz(unittest.TestCase):
    def cliente(self, **extra):
        db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        cfg = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
               "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
        cfg.update(extra)
        return create_app(cfg, db=db).test_client()

    def entrar(self, c, volver=None):
        r = c.get("/api/auth/google/start", query_string={"volver": volver} if volver else None)
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=INFO):
            return c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})

    # --- que pagina se sirve
    def test_apagada_por_defecto_no_cambia_nada(self):
        c = self.cliente()
        for ruta in ("/", "/publicador"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 200, ruta)
            self.assertNotIn(META, r.data, ruta)

    def test_encendida_avisa_a_la_pagina_sin_redirigir(self):
        c = self.cliente(RAIZ_ES_PUBLICADOR=True)
        for ruta in ("/", "/publicador"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 200, ruta)   # la barra de direcciones no cambia
            self.assertIn(META, r.data, ruta)
            self.assertEqual(r.headers["Cache-Control"], "no-cache")

    def test_otras_paginas_no_se_tocan(self):
        c = self.cliente(RAIZ_ES_PUBLICADOR=True)
        for ruta in ("/terms", "/privacy", "/terminos", "/privacidad"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 200, ruta)
            self.assertNotIn(META, r.data, ruta)

    # --- candado de solo lectura: sigue a la pagina del publicador
    def test_candado_normal_en_publicador(self):
        c = self.cliente()
        self.assertEqual(c.post("/api/grupos", headers={**ORIGEN, "Referer": "http://localhost/publicador"}).status_code, 403)
        self.assertEqual(c.post("/api/grupos", headers={**ORIGEN, "Referer": "http://localhost/"}).status_code, 401)

    def test_candado_intercambiado_en_la_raiz(self):
        c = self.cliente(RAIZ_ES_PUBLICADOR=True)
        self.assertEqual(c.post("/api/grupos", headers={**ORIGEN, "Referer": "http://localhost/"}).status_code, 403)
        self.assertEqual(c.post("/api/grupos", headers={**ORIGEN, "Referer": "http://localhost/publicador"}).status_code, 401)

    # --- regreso tras Google
    def test_regreso_normal(self):
        self.assertEqual(self.entrar(self.cliente(), "publicador").headers["Location"], "/publicador?entrado=1")
        self.assertEqual(self.entrar(self.cliente(), "/publicador").headers["Location"], "/publicador?entrado=1")
        self.assertEqual(self.entrar(self.cliente()).headers["Location"], "/cuenta")

    def test_regreso_intercambiado(self):
        self.assertEqual(self.entrar(self.cliente(RAIZ_ES_PUBLICADOR=True), "publicador").headers["Location"], "/?entrado=1")
        self.assertEqual(self.entrar(self.cliente(RAIZ_ES_PUBLICADOR=True)).headers["Location"], "/publicador")

    def test_destino_raro_no_se_acepta(self):
        r = self.entrar(self.cliente(), "https://malo.example/")
        self.assertEqual(r.headers["Location"], "/cuenta")


if __name__ == "__main__":
    unittest.main()
