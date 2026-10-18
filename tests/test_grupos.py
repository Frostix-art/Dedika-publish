"""Pruebas de los grupos de cuentas. Base temporal y Google simulado: no toca nada real.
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


class PruebasGrupos(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def cliente(self, sub, email):
        cfg = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
               "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
        c = create_app(cfg, db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def crear(self, c, **cuerpo):
        return c.post("/api/grupos", json=cuerpo, headers=ORIGEN)

    def test_exige_sesion(self):
        c = create_app({"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b", "APP_URL": "",
                        "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}, db=self.db).test_client()
        self.assertEqual(c.get("/api/grupos").status_code, 401)
        self.assertEqual(self.crear(c, nombre="a", redes=["facebook"]).status_code, 401)

    def test_crea_con_nombre_y_drive_siempre(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(c.get("/api/grupos").get_json()["grupos"], [])
        r = self.crear(c, nombre="  Cine   Express ", redes=["youtube", "facebook", "facebook"])
        self.assertEqual(r.status_code, 201)
        g = r.get_json()["grupo"]
        self.assertEqual(g["nombre"], "Cine Express")
        self.assertEqual(g["redes"], ["facebook", "youtube", "drive"])
        self.assertEqual(c.get("/api/grupos").get_json()["grupos"][0]["id"], g["id"])

    def test_sin_nombre_usa_mi_grupo(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(self.crear(c, nombre="   ", redes=["tiktok"]).get_json()["grupo"]["nombre"], "Mi grupo")

    def test_drive_no_se_puede_quitar_ni_elegir_redes_falsas(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(self.crear(c, nombre="a", redes=[]).status_code, 400)
        self.assertEqual(self.crear(c, nombre="a", redes=["drive"]).status_code, 400)
        self.assertEqual(self.crear(c, nombre="a", redes=["facebook", "myspace"]).status_code, 400)
        self.assertEqual(self.crear(c, nombre="a").status_code, 400)

    def test_nombre_repetido_y_limite_de_largo(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(self.crear(c, nombre="Uno", redes=["facebook"]).status_code, 201)
        self.assertEqual(self.crear(c, nombre="uno", redes=["tiktok"]).status_code, 409)
        largo = self.crear(c, nombre="x" * 200, redes=["tiktok"]).get_json()["grupo"]["nombre"]
        self.assertEqual(len(largo), 60)

    def test_cada_usuario_ve_solo_sus_grupos(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        self.crear(a, nombre="De Ana", redes=["facebook"])
        self.assertEqual(b.get("/api/grupos").get_json()["grupos"], [])
        self.assertEqual(self.crear(b, nombre="De Ana", redes=["facebook"]).status_code, 201)

    def test_rechaza_escrituras_de_otro_origen(self):
        c = self.cliente("s1", "ana@gmail.com")
        r = c.post("/api/grupos", json={"nombre": "a", "redes": ["facebook"]}, headers={"Origin": "https://malo.com"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
