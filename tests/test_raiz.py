"""TEMPORAL (demo de TikTok): la raiz "/" lleva a /publicador mientras RAIZ_A_PUBLICADOR este activa.
Correr:  python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app  # noqa: E402
from app.db import Database  # noqa: E402


class PruebasRaiz(unittest.TestCase):
    def cliente(self, **extra):
        db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        cfg = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
               "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
        cfg.update(extra)
        return create_app(cfg, db=db).test_client()

    def test_raiz_lleva_a_publicador_si_esta_activa(self):
        r = self.cliente(RAIZ_A_PUBLICADOR=True).get("/")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "/publicador")

    def test_raiz_sirve_la_principal_si_esta_apagada(self):
        r = self.cliente(RAIZ_A_PUBLICADOR=False).get("/")
        self.assertNotEqual(r.status_code, 302)

    def test_otras_rutas_no_se_redirigen(self):
        c = self.cliente(RAIZ_A_PUBLICADOR=True)
        for ruta in ("/publicador", "/terms", "/privacy", "/terminos", "/privacidad"):
            self.assertNotEqual(c.get(ruta).status_code, 302, ruta)


if __name__ == "__main__":
    unittest.main()
