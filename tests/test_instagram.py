"""Pruebas de Instagram por grupo: cuelga de la pagina de Facebook, usa su token, solo se agrega si se detecta y se puede leer."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, contexto, create_app, facebook  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
TOKEN = "EAAB" + "x" * 60 + "TOKEN-SECRETO-1234"
PAGINA = "104729385610234"
OTRA_PAGINA = "204729385610999"
IG = "17841400008460056"
BUENO = {"ok": True, "nombre_fb": "Cine Express Oficial"}
VINCULADO = {"estado": "vinculado", "id": IG, "usuario": "cine_express"}
NINGUNO = {"estado": "ninguno", "id": None, "usuario": None}
SIN_PERMISO = {"estado": "sin_permiso", "id": IG, "usuario": "cine_express"}
NO_LEIDO = {"estado": "no_leido", "id": None, "usuario": None}


def explora(instagram):
    return {"lecturas": [{"clave": "pagina", "nombre": "Leer la página", "ok": True, "detalle": None}], "instagram": instagram}


class PruebasInstagram(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        p = mock.patch.object(facebook, "_explorar", return_value=explora(VINCULADO))
        p.start()
        self.addCleanup(p.stop)

    def cliente(self, sub="s1", email="ana@gmail.com"):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Cine Express", redes=("facebook",)):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]

    def facebook(self, c, gid, pagina=PAGINA):
        with mock.patch.object(facebook, "_verificar", return_value=BUENO):
            return c.put(f"/api/facebook/cuentas/{gid}", json={"nombre": "Cine Express", "pagina_id": pagina, "token": TOKEN}, headers=ORIGEN)

    def agregar(self, c, gid, deteccion=VINCULADO):
        with mock.patch.object(facebook, "_buscar_instagram", return_value=deteccion):
            return c.put(f"/api/instagram/cuentas/{gid}", headers=ORIGEN)

    def redes(self, gid):
        return json.loads(self.db.uno("SELECT redes FROM grupos WHERE id = %s", (gid,))["redes"])

    def filas(self):
        return self.db.run("SELECT * FROM instagram_cuentas")

    def listo(self, c, nombre="Cine Express"):
        """Grupo con Facebook conectado e Instagram ya agregado."""
        g = self.grupo(c, nombre)
        self.facebook(c, g["id"])
        self.assertEqual(self.agregar(c, g["id"]).status_code, 200)
        return g

    # ------------------------------------------------------------------ ya no se elige
    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/instagram/cuentas").status_code, 401)
        self.assertEqual(c.put("/api/instagram/cuentas/x", headers=ORIGEN).status_code, 401)

    def test_instagram_no_se_elige_ni_al_crear_ni_al_configurar(self):
        c = self.cliente()
        self.assertEqual(c.post("/api/grupos", json={"nombre": "A", "redes": ["facebook", "instagram"]}, headers=ORIGEN).status_code, 400)
        g = self.grupo(c)
        self.assertEqual(c.patch(f"/api/grupos/{g['id']}", json={"redes": ["facebook", "instagram"]}, headers=ORIGEN).status_code, 400)
        self.assertEqual(self.redes(g["id"]), ["facebook", "drive"])

    # ------------------------------------------------------------------ agregar
    def test_necesita_facebook_conectado(self):
        c = self.cliente()
        g = self.grupo(c)
        r = self.agregar(c, g["id"])
        self.assertEqual(r.status_code, 409)
        self.assertIn("Facebook", r.get_json()["error"])
        self.assertEqual(self.filas(), [])

    def test_agrega_guarda_solo_id_y_usuario_y_lo_suma_a_las_redes_del_grupo(self):
        c = self.cliente()
        g = self.grupo(c)
        self.facebook(c, g["id"])
        r = self.agregar(c, g["id"])
        self.assertEqual(r.status_code, 200)
        cuenta = r.get_json()["cuenta"]
        self.assertEqual((cuenta["conectado"], cuenta["usuario"], cuenta["ig_id"], cuenta["estado"]), (True, "cine_express", IG, "conectado"))
        self.assertEqual(self.redes(g["id"]), ["facebook", "instagram", "drive"])
        self.assertNotIn("token", self.filas()[0])  # no tiene token propio: usa el de la pagina
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        lista = c.get("/api/instagram/cuentas").get_json()["cuentas"]
        self.assertEqual([(x["grupo_id"], x["conectado"]) for x in lista], [(g["id"], True)])
        self.assertEqual(c.get("/api/grupos").get_json()["grupos"][0]["redes"], ["facebook", "instagram", "drive"])

    def test_no_agrega_si_no_hay_instagram_vinculado(self):
        c = self.cliente()
        g = self.grupo(c)
        self.facebook(c, g["id"])
        r = self.agregar(c, g["id"], NINGUNO)
        self.assertEqual(r.status_code, 409)
        self.assertIn("no tiene un Instagram vinculado", r.get_json()["error"])
        self.assertEqual((self.filas(), self.redes(g["id"])), ([], ["facebook", "drive"]))

    def test_no_agrega_si_el_token_no_tiene_permiso_de_instagram(self):
        c = self.cliente()
        g = self.grupo(c)
        self.facebook(c, g["id"])
        r = self.agregar(c, g["id"], SIN_PERMISO)
        self.assertEqual(r.status_code, 409)
        self.assertIn("instagram_basic", r.get_json()["error"])
        self.assertEqual(self.filas(), [])

    def test_sin_respuesta_de_facebook_es_502(self):
        c = self.cliente()
        g = self.grupo(c)
        self.facebook(c, g["id"])
        self.assertEqual(self.agregar(c, g["id"], NO_LEIDO).status_code, 502)
        self.assertEqual(self.filas(), [])

    def test_una_cuenta_de_instagram_solo_en_un_grupo(self):
        c = self.cliente()
        a = self.listo(c, "A")
        b = self.grupo(c, "B")
        self.facebook(c, b["id"], OTRA_PAGINA)
        r = self.agregar(c, b["id"])  # la misma cuenta de Instagram
        self.assertEqual(r.status_code, 409)
        self.assertIn("solo puede estar en un grupo", r.get_json()["error"])
        self.assertEqual([f["grupo_id"] for f in self.filas()], [a["id"]])
        self.assertEqual(self.agregar(c, a["id"]).status_code, 200)  # volver a agregarlo en el mismo grupo no duplica
        self.assertEqual(len(self.filas()), 1)

    # ------------------------------------------------------------------ detectar de nuevo
    def test_detectar_dice_si_ya_esta_agregado(self):
        c = self.cliente()
        g = self.grupo(c)
        self.facebook(c, g["id"])
        with mock.patch.object(facebook, "_buscar_instagram", return_value=VINCULADO):
            antes = c.post(f"/api/instagram/cuentas/{g['id']}/detectar", headers=ORIGEN).get_json()["instagram"]
        self.assertEqual(antes, {"estado": "vinculado", "usuario": "cine_express", "agregado": False})
        self.agregar(c, g["id"])
        with mock.patch.object(facebook, "_buscar_instagram", return_value=VINCULADO):
            despues = c.post(f"/api/instagram/cuentas/{g['id']}/detectar", headers=ORIGEN).get_json()["instagram"]
        self.assertTrue(despues["agregado"])

    def test_detectar_sin_facebook(self):
        c = self.cliente()
        g = self.grupo(c)
        self.assertEqual(c.post(f"/api/instagram/cuentas/{g['id']}/detectar", headers=ORIGEN).status_code, 409)

    # ------------------------------------------------------------------ quitar y cuelga de Facebook
    def test_quitar_instagram_deja_facebook_conectado(self):
        c = self.cliente()
        g = self.listo(c)
        r = c.delete(f"/api/instagram/cuentas/{g['id']}", headers=ORIGEN)
        self.assertEqual(r.get_json()["cuenta"], {"grupo_id": g["id"], "conectado": False})
        self.assertEqual((self.filas(), self.redes(g["id"])), ([], ["facebook", "drive"]))
        self.assertEqual(len(self.db.run("SELECT * FROM facebook_cuentas")), 1)

    def test_desconectar_facebook_se_lleva_a_instagram(self):
        c = self.cliente()
        g = self.listo(c)
        c.delete(f"/api/facebook/cuentas/{g['id']}", headers=ORIGEN)
        self.assertEqual((self.filas(), self.redes(g["id"])), ([], ["facebook", "drive"]))

    def test_cambiar_de_pagina_suelta_el_instagram_pero_la_misma_pagina_lo_conserva(self):
        c = self.cliente()
        g = self.listo(c)
        self.assertEqual(self.facebook(c, g["id"]).status_code, 200)  # mismos datos otra vez (por ejemplo, token nuevo)
        self.assertEqual(len(self.filas()), 1)
        self.assertEqual(self.facebook(c, g["id"], OTRA_PAGINA).status_code, 200)  # otra pagina: el Instagram era de la anterior
        self.assertEqual((self.filas(), self.redes(g["id"])), ([], ["facebook", "drive"]))

    def test_configurar_el_grupo_conserva_instagram_mientras_siga_facebook(self):
        c = self.cliente()
        g = self.listo(c)
        r = c.patch(f"/api/grupos/{g['id']}", json={"redes": ["facebook", "tiktok"]}, headers=ORIGEN)
        self.assertEqual(r.get_json()["grupo"]["redes"], ["facebook", "tiktok", "instagram", "drive"])
        self.assertEqual(len(self.filas()), 1)
        r = c.patch(f"/api/grupos/{g['id']}", json={"redes": ["tiktok"]}, headers=ORIGEN)  # sin Facebook, Instagram no tiene de donde colgar
        self.assertEqual(r.get_json()["grupo"]["redes"], ["tiktok", "drive"])
        self.assertEqual(self.filas(), [])

    def test_si_se_borra_el_grupo_se_borra_su_instagram(self):
        c = self.cliente()
        g = self.listo(c)
        self.db.run("PRAGMA foreign_keys = ON")
        self.db.run("DELETE FROM grupos WHERE id = %s", (g["id"],))
        self.assertEqual(self.filas(), [])

    # ------------------------------------------------------------------ aislamiento
    def test_otro_usuario_no_ve_ni_toca_mi_instagram(self):
        ana = self.cliente("s1", "ana@gmail.com")
        beto = self.cliente("s2", "beto@gmail.com")
        g = self.listo(ana)
        self.assertEqual(beto.get("/api/instagram/cuentas").get_json()["cuentas"], [])
        with mock.patch.object(facebook, "_buscar_instagram", return_value=VINCULADO):
            self.assertEqual(beto.put(f"/api/instagram/cuentas/{g['id']}", headers=ORIGEN).status_code, 404)
            self.assertEqual(beto.post(f"/api/instagram/cuentas/{g['id']}/detectar", headers=ORIGEN).status_code, 404)
        self.assertEqual(beto.delete(f"/api/instagram/cuentas/{g['id']}", headers=ORIGEN).status_code, 404)
        self.assertEqual(len(self.filas()), 1)

    # ------------------------------------------------------------------ "Probar" de Facebook revisa tambien Instagram
    def probar(self, c, gid, instagram):
        with mock.patch.object(facebook, "_verificar", return_value=BUENO), \
             mock.patch.object(facebook, "_explorar", return_value=explora(instagram)):
            return c.post(f"/api/facebook/cuentas/{gid}/probar", headers=ORIGEN)

    def test_probar_revisa_instagram_y_marca_el_estado(self):
        c = self.cliente()
        g = self.listo(c)
        r = self.probar(c, g["id"], SIN_PERMISO)  # al token le quitaron el permiso de Instagram
        self.assertEqual(r.status_code, 200)  # Facebook sigue bien
        self.assertEqual(self.filas()[0]["estado"], "reautorizar")
        self.assertEqual(r.get_json()["instagram"]["estado"], "sin_permiso")
        self.probar(c, g["id"], NO_LEIDO)  # sin respuesta de Facebook: no se cambia nada
        self.assertEqual(self.filas()[0]["estado"], "reautorizar")
        self.probar(c, g["id"], VINCULADO)  # ya lo arreglo
        self.assertEqual(self.filas()[0]["estado"], "conectado")
        self.probar(c, g["id"], NINGUNO)  # lo desvincularon en Facebook
        self.assertEqual(self.filas()[0]["estado"], "reautorizar")

    # ------------------------------------------------------------------ lo que ve Gemini
    def texto(self):
        return contexto.texto_para(self.db, self.db.uno("SELECT id FROM usuarios")["id"])

    def test_gemini_ve_instagram_pero_nunca_el_token(self):
        c = self.cliente()
        self.listo(c)
        texto = self.texto()
        self.assertIn("Instagram: CONECTADA (cuenta: @cine_express)", texto)
        for secreto in (TOKEN, TOKEN[-4:], self.db.uno("SELECT token_enc FROM facebook_cuentas")["token_enc"]):
            self.assertNotIn(secreto, texto)
            self.assertNotIn(secreto, c.get("/api/contexto").get_data(as_text=True))

    def test_gemini_ve_cuando_instagram_necesita_arreglo_y_cuando_no_esta_agregado(self):
        c = self.cliente()
        g = self.listo(c)
        self.probar(c, g["id"], SIN_PERMISO)
        self.assertIn("Instagram: conectada pero HAY QUE VOLVER A AUTORIZAR (cuenta: @cine_express)", self.texto())
        c.delete(f"/api/instagram/cuentas/{g['id']}", headers=ORIGEN)
        self.assertIn("Instagram: no agregado en este grupo", self.texto())

    # ------------------------------------------------------------------ grupos que ya tenian Instagram "elegido"
    def test_al_arrancar_se_quita_el_instagram_elegido_que_no_tiene_cuenta(self):
        c = self.cliente()
        uid = self.db.uno("SELECT id FROM usuarios")["id"]
        self.db.run("INSERT INTO grupos (id, usuario_id, nombre, redes, creado) VALUES (%s, %s, %s, %s, %s)",
                    ("viejo", uid, "Viejo", json.dumps(["facebook", "instagram", "drive"]), "2026-01-01T00:00:00Z"))
        real = self.grupo(c, "Real")
        self.facebook(c, real["id"])
        self.agregar(c, real["id"])
        self.db.crear_esquema()  # lo que pasa en cada arranque
        self.assertEqual(self.redes("viejo"), ["facebook", "drive"])
        self.assertEqual(self.redes(real["id"]), ["facebook", "instagram", "drive"])  # el que si tiene cuenta se respeta
        self.db.crear_esquema()  # repetirlo no cambia nada
        self.assertEqual(self.redes("viejo"), ["facebook", "drive"])


if __name__ == "__main__":
    unittest.main()
