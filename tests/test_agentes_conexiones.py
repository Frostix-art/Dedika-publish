"""Pruebas del permiso `conectar` (app/agentes_conexiones.py): app de Meta propia, conexion de la pagina y skills.
Base temporal; Facebook va simulado."""
import os
import sys
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import agentes_conexiones as con, facebook  # noqa: E402
from test_agentes import PruebasAgentes, ORIGEN  # noqa: E402
import test_agentes  # noqa: E402

APP, SECRETO = "123456789012345", "abcdef0123456789abcdef0123456789"
PAGINA, TOKEN = "104729385610234", "EAAB" + "x" * 60 + "SECRETO-PAGINA"
ADMIN = {"ADMIN_EMAILS": {"ana@gmail.com"}, "FACEBOOK_APP_ID": "999999", "FACEBOOK_APP_SECRET": "sec-dedika"}
SIN_IG = {"estado": "ninguno", "id": None, "usuario": None}
CON_IG = {"estado": "vinculado", "id": "178414", "usuario": "cine"}
BUENO = {"ok": True, "nombre_fb": "Cine Express"}


def token_bueno(**cambios):
    return {"data": dict({"app_id": APP, "is_valid": True, "type": "PAGE", "expires_at": 0, "scopes": list(facebook.SCOPES_BASICOS)}, **cambios)}


class PruebasConectar(PruebasAgentes):
    def preparar(self, permisos=("conectar",), redes=("facebook",)):
        c = self.cliente(extra=ADMIN)
        gid = c.post("/api/grupos", json={"nombre": "Cine", "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]
        r, j = self.crear(c, [gid], permisos=permisos)
        self.assertEqual(r.status_code, 201, j)
        return c, gid, j["llave"]

    def pedir(self, llave, metodo, ruta, **kw):
        return self.app.test_client().open("/api/agente/v1" + ruta, method=metodo, headers={"Authorization": "Bearer " + llave}, **kw)

    def registrar(self, llave, app_id=APP, estado=200):
        with mock.patch.object(con, "_graph", return_value=(estado, {"id": app_id, "name": "Mi app"})):
            return self.pedir(llave, "PUT", "/facebook/app", json={"app_id": app_id, "app_secret": SECRETO})

    def conectar(self, llave, gid, info=None, ig=SIN_IG, **cambios):
        cuerpo = dict({"pagina_id": PAGINA, "token": TOKEN}, **cambios)
        with mock.patch.object(con, "_graph", return_value=(200, info or token_bueno())), \
             mock.patch.object(facebook, "_verificar", return_value=BUENO), \
             mock.patch.object(facebook, "_buscar_instagram", return_value=ig):
            return self.pedir(llave, "POST", "/grupos/%s/facebook" % gid, json=cuerpo)

    def test_conectar_esta_abierto_a_cuentas_normales(self):
        self.primer_admin()     # la primera cuenta de una base nueva es admin: ana debe ser miembro
        c = self.cliente()
        self.assertIn("conectar", [p["id"] for p in c.get("/api/agentes").get_json()["permisos"]])
        r, _ = self.crear(c, [self.grupo(c)], permisos=("conectar",))
        self.assertEqual(r.status_code, 201, r.get_json())

    def test_sin_el_permiso_da_403(self):
        _, gid, llave = self.preparar(permisos=("leer",))
        for metodo, ruta in (("GET", "/facebook/app"), ("PUT", "/facebook/app"), ("GET", "/grupos/%s/facebook" % gid), ("POST", "/grupos/%s/facebook" % gid)):
            self.assertEqual(self.pedir(llave, metodo, ruta, json={}).status_code, 403, ruta)

    def test_registra_la_app_cifrada_y_no_devuelve_el_secreto(self):
        c, _, llave = self.preparar()
        r = self.registrar(llave)
        self.assertEqual(r.status_code, 200, r.get_json())
        fila = self.db.uno("SELECT * FROM facebook_apps")
        self.assertNotIn(SECRETO, fila["secreto_enc"])
        for resp in (r, self.pedir(llave, "GET", "/facebook/app"), c.get("/api/facebook/app"), c.get("/api/agentes/actividad")):
            self.assertNotIn(SECRETO, resp.get_data(as_text=True))
        datos = r.get_json()["datos_para_meta"]
        self.assertTrue(datos["redirect_uri"].endswith(facebook.CALLBACK))
        self.assertIn("instagram_manage_insights", datos["permisos"])

    def test_secreto_malo_u_otra_app_no_se_guardan(self):
        _, _, llave = self.preparar()
        self.assertEqual(self.registrar(llave, estado=400).status_code, 400)
        self.assertIsNone(self.db.uno("SELECT * FROM facebook_apps"))
        self.assertEqual(self.registrar(llave).status_code, 200)
        self.assertEqual(self.registrar(llave, app_id="555555555555").status_code, 409)
        self.assertEqual(self.db.uno("SELECT app_id FROM facebook_apps")["app_id"], APP)

    def test_se_puede_reemplazar_la_app_solo_con_reemplazar_true(self):
        _, gid, llave = self.preparar()
        self.assertEqual(self.registrar(llave).status_code, 200)
        nueva = "555555555555"
        with mock.patch.object(con, "_graph", return_value=(200, {"id": nueva, "name": "Nueva"})):
            sin = self.pedir(llave, "PUT", "/facebook/app", json={"app_id": nueva, "app_secret": SECRETO})
            self.assertEqual(sin.status_code, 409)
            self.assertEqual(self.db.uno("SELECT app_id FROM facebook_apps")["app_id"], APP)
            con_flag = self.pedir(llave, "PUT", "/facebook/app", json={"app_id": nueva, "app_secret": SECRETO, "reemplazar": True})
        self.assertEqual(con_flag.status_code, 200, con_flag.get_json())
        j = con_flag.get_json()
        self.assertTrue(j["reemplazada"])
        self.assertEqual((j["app_anterior"], j["app_id"], j["paginas_conectadas"]), (APP, nueva, 0))
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM facebook_apps")["n"], 1)
        self.assertEqual(self.db.uno("SELECT app_id FROM facebook_apps")["app_id"], nueva)
        self.assertNotIn(SECRETO, con_flag.get_data(as_text=True))

    def test_el_oauth_usa_la_app_propia_y_al_quitarla_ya_no_hay_oauth(self):
        c, gid, llave = self.preparar()

        def cliente_id():
            r = c.get("/api/facebook/conectar/" + gid)
            return parse_qs(urlparse(r.headers["Location"]).query)["client_id"][0]

        self.assertIsNone(c.application.config["DK"].get("FACEBOOK_OAUTH_GLOBAL") or None)   # sin app propia ni interruptor global: no hay OAuth
        self.assertNotIn("dialog/oauth", c.get("/api/facebook/conectar/" + gid).headers.get("Location", ""))
        self.registrar(llave)
        self.assertEqual(cliente_id(), APP)
        self.assertEqual(c.delete("/api/facebook/app", headers=ORIGEN).status_code, 200)
        self.assertNotIn("dialog/oauth", c.get("/api/facebook/conectar/" + gid).headers.get("Location", ""))

    def test_conecta_la_pagina_y_el_instagram(self):
        _, gid, llave = self.preparar()
        self.registrar(llave)
        r = self.conectar(llave, gid, ig=CON_IG, instagram=True)
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertEqual((j["vencimiento"], j["instagram"]["agregado"]), ("no_vence", True))
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        fila = self.db.uno("SELECT * FROM facebook_cuentas")
        self.assertNotIn(TOKEN, fila["token_enc"])
        self.assertTrue(self.pedir(llave, "GET", "/grupos/%s/facebook" % gid).get_json()["conectado"])

    def test_sin_app_registrada_conecta_pero_avisa(self):
        _, gid, llave = self.preparar()
        self.assertEqual(self.conectar(llave, gid).get_json()["vencimiento"], "sin_comprobar")

    def test_rechaza_token_que_vence_de_usuario_o_sin_permisos(self):
        _, gid, llave = self.preparar()
        self.registrar(llave)
        for cambios in ({"expires_at": 1999999999}, {"type": "USER"}, {"scopes": []}, {"is_valid": False}):
            self.assertEqual(self.conectar(llave, gid, info=token_bueno(**cambios)).status_code, 400, cambios)
        self.assertIsNone(self.db.uno("SELECT * FROM facebook_cuentas"))

    def test_no_reemplaza_otra_pagina(self):
        _, gid, llave = self.preparar()
        self.assertEqual(self.conectar(llave, gid).status_code, 200)
        self.assertEqual(self.conectar(llave, gid, pagina_id="222222222222").status_code, 409)
        self.assertEqual(self.db.uno("SELECT pagina_id FROM facebook_cuentas")["pagina_id"], PAGINA)

    def test_una_pagina_de_otro_usuario_no_se_conecta(self):
        _, gid, llave = self.preparar()
        self.assertEqual(self.conectar(llave, gid).status_code, 200)
        otro = self.cliente("s2", "beto@gmail.com", extra={"ADMIN_EMAILS": {"ana@gmail.com", "beto@gmail.com"}})
        gid2 = otro.post("/api/grupos", json={"nombre": "Otro", "redes": ["facebook"]}, headers=ORIGEN).get_json()["grupo"]["id"]
        _, j = self.crear(otro, [gid2], permisos=("conectar",))
        self.assertEqual(self.conectar(j["llave"], gid2).status_code, 409)

    def test_grupo_sin_facebook(self):
        _, gid, llave = self.preparar(redes=("youtube",))
        self.assertEqual(self.conectar(llave, gid).status_code, 409)

    def test_skills(self):
        _, _, llave = self.preparar()
        lista = self.pedir(llave, "GET", "/skills").get_json()["skills"]
        self.assertTrue(lista[0]["puedes_usarla"])
        texto = self.pedir(llave, "GET", "/skills/conectar-facebook").get_json()["texto"]
        self.assertIn("/facebook/app", texto)
        self.assertNotIn("Muse", texto)
        self.assertEqual(self.pedir(llave, "GET", "/skills/otra").status_code, 404)
        yo = self.pedir(llave, "GET", "/yo").get_json()["puede_hacer"]
        self.assertTrue(any("skills/conectar-facebook" in a["ruta"] for p in yo for a in p["acciones"]))

    def test_pagina_de_privacidad(self):
        self.cliente()
        r = self.app.test_client().get("/privacidad-apps-propias")
        self.assertEqual(r.status_code, 200)
        self.assertIn("borrar", r.get_data(as_text=True))


# Solo las pruebas de conexion: las de PruebasAgentes ya corren en test_agentes.py.
for _nombre in [n for n in dir(test_agentes.PruebasAgentes) if n.startswith("test_")]:
    if _nombre not in PruebasConectar.__dict__:
        setattr(PruebasConectar, _nombre, None)
del PruebasAgentes

if __name__ == "__main__":
    unittest.main()
