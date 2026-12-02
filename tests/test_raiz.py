"""Rutas de la pagina: "/" es la presentacion publica, "/cuenta" la app real y "/publicador" (la demo de revision, retirada) redirige a "/".
Correr:  python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}


class PruebasRaiz(unittest.TestCase):
    def cliente(self):
        db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        cfg = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
               "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
        return create_app(cfg, db=db).test_client()

    def test_la_presentacion_y_la_app_se_sirven(self):
        c = self.cliente()
        for ruta in ("/", "/inicio", "/cuenta"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 200, ruta)
            self.assertEqual(r.headers["Cache-Control"], "no-cache", ruta)

    def test_la_demo_retirada_redirige_a_la_presentacion(self):
        c = self.cliente()
        for ruta in ("/publicador", "/publicador/", "/publicador/algo"):
            r = c.get(ruta)
            self.assertEqual(r.status_code, 301, ruta)
            self.assertEqual(r.headers["Location"], "/", ruta)

    def test_el_servidor_ya_no_tiene_modo_demo_de_solo_lectura(self):
        # Antes, una escritura que venia de /publicador se rechazaba con 403. Ya no existe esa pagina: manda la regla normal (sin sesion, 401).
        c = self.cliente()
        r = c.post("/api/grupos", headers={**ORIGEN, "Referer": "http://localhost/publicador"})
        self.assertEqual(r.status_code, 401)

    def test_otras_paginas_publicas_no_se_tocan(self):
        c = self.cliente()
        for ruta in ("/terminos", "/privacidad"):
            self.assertEqual(c.get(ruta).status_code, 200, ruta)

    def test_archivo_de_verificacion_de_google_search_console(self):
        c = self.cliente()
        r = c.get("/google0ea7ac26f072c5da.html")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_data(as_text=True).strip(), "google-site-verification: google0ea7ac26f072c5da.html")
        self.assertEqual(c.get("/googleinexistente.html").status_code, 404)


if __name__ == "__main__":
    unittest.main()
