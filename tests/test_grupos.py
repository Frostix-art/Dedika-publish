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

    def borrar(self, c, gid, nombre):
        return c.delete(f"/api/grupos/{gid}", json={"confirmar_nombre": nombre}, headers=ORIGEN)

    def sembrar_tiktok(self, gid):
        self.db.run("INSERT INTO tiktok_cuentas (grupo_id, canal_id, usuario, key_enc, key_hash, ultimos4, conectado) "
                    "VALUES (%s, 'c', 'u', 'k', 'h', '1234', 'hoy')", (gid,))

    def test_eliminar_exige_el_nombre_exacto(self):
        c = self.cliente("s1", "ana@gmail.com")
        g = self.crear(c, nombre="Cine", redes=["tiktok"]).get_json()["grupo"]
        self.assertEqual(self.borrar(c, g["id"], "otro").status_code, 400)
        self.assertEqual(c.delete(f"/api/grupos/{g['id']}", headers=ORIGEN).status_code, 400)
        self.assertEqual(len(c.get("/api/grupos").get_json()["grupos"]), 1)

    def test_eliminar_borra_el_grupo_y_todas_sus_conexiones(self):
        c = self.cliente("s1", "ana@gmail.com")
        g = self.crear(c, nombre="Cine", redes=["tiktok"]).get_json()["grupo"]
        otro = self.crear(c, nombre="Otro", redes=["tiktok"]).get_json()["grupo"]
        self.sembrar_tiktok(g["id"])
        self.sembrar_tiktok(otro["id"])
        r = self.borrar(c, g["id"], "Cine")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["eliminado"], g["id"])
        self.assertEqual([x["id"] for x in c.get("/api/grupos").get_json()["grupos"]], [otro["id"]])
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM tiktok_cuentas WHERE grupo_id = %s", (g["id"],))["n"], 0)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM tiktok_cuentas WHERE grupo_id = %s", (otro["id"],))["n"], 1)

    def test_no_se_elimina_el_grupo_de_otro_usuario_ni_uno_inexistente(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        g = self.crear(a, nombre="De Ana", redes=["tiktok"]).get_json()["grupo"]
        self.assertEqual(self.borrar(b, g["id"], "De Ana").status_code, 404)
        self.assertEqual(self.borrar(a, "no-existe", "x").status_code, 404)
        self.assertEqual(len(a.get("/api/grupos").get_json()["grupos"]), 1)

    def test_no_se_elimina_mientras_publica(self):
        c = self.cliente("s1", "ana@gmail.com")
        g = self.crear(c, nombre="Cine", redes=["youtube"]).get_json()["grupo"]
        self.db.run("INSERT INTO youtube_posts (id, grupo_id, archivo_id, archivo, titulo, privacidad, programada_para, estado, creada, actualizada) "
                    "VALUES ('p1', %s, 'a', 'a.mp4', 't', 'private', '2026-12-01 10:00', 'subiendo', 'hoy', 'hoy')", (g["id"],))
        self.assertEqual(self.borrar(c, g["id"], "Cine").status_code, 409)
        self.assertEqual(len(c.get("/api/grupos").get_json()["grupos"]), 1)

    def test_rechaza_escrituras_de_otro_origen(self):
        c = self.cliente("s1", "ana@gmail.com")
        r = c.post("/api/grupos", json={"nombre": "a", "redes": ["facebook"]}, headers={"Origin": "https://malo.com"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
