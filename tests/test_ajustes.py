"""Pruebas de los ajustes de la cuenta (API key de Gemini) y de la configuracion de un grupo.
Base temporal, Google y Gemini simulados: no toca nada real.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import ajustes, auth, cifrado, create_app  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
CLAVE = "AIzaSyEJEMPLO-clave-de-prueba-1234"


class PruebasAjustes(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def cliente(self, sub, email):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def poner(self, c, clave=CLAVE, acepta=True):
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None if acepta else "Google no aceptó esa API key."):
            return c.put("/api/ajustes/gemini", json={"clave": clave}, headers=ORIGEN)

    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/ajustes").status_code, 401)
        self.assertEqual(c.put("/api/ajustes/gemini", json={"clave": "x"}, headers=ORIGEN).status_code, 401)

    def test_sin_clave_al_inicio(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(c.get("/api/ajustes").get_json()["gemini"], {"configurada": False, "ultimos4": None})

    def test_guarda_cifrada_y_nunca_la_devuelve(self):
        c = self.cliente("s1", "ana@gmail.com")
        r = self.poner(c)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["gemini"], {"configurada": True, "ultimos4": CLAVE[-4:]})
        self.assertNotIn(CLAVE, r.get_data(as_text=True))
        self.assertNotIn(CLAVE, c.get("/api/ajustes").get_data(as_text=True))
        fila = self.db.uno("SELECT * FROM claves")
        self.assertNotIn(CLAVE, fila["valor_enc"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["valor_enc"]), CLAVE)

    def test_clave_rechazada_por_google_no_se_guarda(self):
        c = self.cliente("s1", "ana@gmail.com")
        r = self.poner(c, acepta=False)
        self.assertEqual(r.status_code, 400)
        self.assertIsNone(self.db.uno("SELECT * FROM claves"))

    def test_clave_vacia_o_con_espacios(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.assertEqual(self.poner(c, clave="   ").status_code, 400)
        self.assertEqual(self.poner(c, clave="abc def").status_code, 400)

    def test_cambiar_y_quitar(self):
        c = self.cliente("s1", "ana@gmail.com")
        self.poner(c)
        self.poner(c, clave="OTRA-clave-9999")
        self.assertEqual(c.get("/api/ajustes").get_json()["gemini"]["ultimos4"], "9999")
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM claves")["n"], 1)
        r = c.delete("/api/ajustes/gemini", headers=ORIGEN)
        self.assertEqual(r.get_json()["gemini"], {"configurada": False, "ultimos4": None})

    def test_cada_usuario_tiene_la_suya(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        self.poner(a)
        self.assertFalse(b.get("/api/ajustes").get_json()["gemini"]["configurada"])

    def test_cambiar_grupo_nombre_y_redes(self):
        c = self.cliente("s1", "ana@gmail.com")
        g = c.post("/api/grupos", json={"nombre": "Uno", "redes": ["facebook"]}, headers=ORIGEN).get_json()["grupo"]
        c.post("/api/grupos", json={"nombre": "Dos", "redes": ["tiktok"]}, headers=ORIGEN)
        r = c.patch(f"/api/grupos/{g['id']}", json={"nombre": "Uno nuevo", "redes": ["youtube", "facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["grupo"]["nombre"], "Uno nuevo")
        self.assertEqual(r.get_json()["grupo"]["redes"], ["facebook", "youtube", "drive"])
        self.assertEqual(c.patch(f"/api/grupos/{g['id']}", json={"nombre": "dos"}, headers=ORIGEN).status_code, 409)
        self.assertEqual(c.patch(f"/api/grupos/{g['id']}", json={"nombre": "Uno nuevo"}, headers=ORIGEN).status_code, 200)
        self.assertEqual(c.patch(f"/api/grupos/{g['id']}", json={"redes": []}, headers=ORIGEN).status_code, 400)
        self.assertEqual(c.patch(f"/api/grupos/{g['id']}", json={"redes": ["drive"]}, headers=ORIGEN).status_code, 400)

    def test_no_se_toca_el_grupo_de_otro(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        g = a.post("/api/grupos", json={"nombre": "Uno", "redes": ["facebook"]}, headers=ORIGEN).get_json()["grupo"]
        self.assertEqual(b.patch(f"/api/grupos/{g['id']}", json={"nombre": "Robado"}, headers=ORIGEN).status_code, 404)


if __name__ == "__main__":
    unittest.main()
