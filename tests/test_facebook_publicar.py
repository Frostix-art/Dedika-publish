"""Pruebas de publicar Reels en Facebook con los planes de Gema. Base temporal; Drive y Facebook simulados (no tocan nada real)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import ajustes, auth, cifrado, create_app, drive, facebook_publicar as fbp, gemini  # noqa: E402
from app.db import Database, ahora  # noqa: E402
from test_tiktok_publicar import CFG, DIA1, DriveFalso, ORIGEN, Resp, VIDEO  # noqa: E402

CLAVE_GEMINI = "AIzaSyEJEMPLO-clave-de-prueba-1234"
SUBIDA = "https://up.test/fb1"
PAGINA = "PAG1"


class FacebookFalso:
    """Graph de mentira: abre la sesion del Reel, recibe el binario y confirma la publicacion."""

    def __init__(self):
        self.llamadas, self.recibido, self.token, self.descripcion = [], b"", None, None
        self.modo = "ok"

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url))
        if url == "%s/%s/video_reels" % (fbp.GRAPH, PAGINA):
            d = kw["data"]
            if d["upload_phase"] == "start":
                self.token = d["access_token"]
                if self.modo == "token_invalido":
                    return Resp(400, {"error": {"message": "Error validating access token", "code": 190}})
                if self.modo == "sin_red_inicio":
                    raise requests.ConnectionError("sin red")
                return Resp(200, {"video_id": "reel1", "upload_url": SUBIDA})
            self.descripcion = d["description"]
            if self.modo == "corte_final":
                raise requests.ConnectionError("sin red")
            return Resp(200, {"success": True})
        if url == SUBIDA:
            self.recibido = kw["data"].read()
            return Resp(200, {"success": True})
        raise AssertionError("ruta de Facebook no simulada: %s %s" % (metodo, url))


def plan(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_PLAN>\n" + json.dumps(items) + "\n</SUPER_PLAN>"


def fi(archivo, cuando=DIA1, grupo="Uno", mode="later", **extra):
    return {"grupo": grupo, "archivo": archivo, "redes": ["facebook"],
            "facebook": {"mode": mode, "scheduled_at": None if mode == "now" else cuando, "description": "texto del reel", **extra}}


def sincrono(app, pid):
    fbp._publicar(app, pid)


class PruebasFacebookPublicar(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.g = DriveFalso(), FacebookFalso()
        for objetivo, valor in ((drive, self.drive), (fbp, self.g)):
            p = mock.patch.object(objetivo, "_http", valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(fbp, "REANUDAR_ESPERA", 0)
        p.start()
        self.addCleanup(p.stop)

    def cliente(self, sub="s1", email="ana@gmail.com"):
        self.app = create_app(dict(CFG), db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE_GEMINI}, headers=ORIGEN)
        return c

    def listo(self, redes=("facebook",), nombre="Uno", pagina=True, estado="conectado"):
        """Cliente con un grupo que ya tiene Drive (y Facebook si pagina=True) conectados, y una conversación abierta."""
        c = self.cliente()
        gid = c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]
        self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                    "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        if pagina:
            self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, nombre_fb, token_enc, ultimos4, estado, conectado, verificado) "
                        "VALUES (%s, %s, 'Pagina Uno', 'Pagina Uno', %s, 'ab12', %s, %s, %s)",
                        (gid, PAGINA, cifrado.cifrar(CFG, "token-pagina-ab12"), estado, ahora(), ahora()))
        conv = c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]["id"]
        return c, gid, conv

    def decir(self, c, conv, respuesta, texto="hazlo"):
        with mock.patch.object(gemini, "_llamar_gemini", return_value=(respuesta, None)) as ll:
            r = c.post(f"/api/gemini/conversaciones/{conv}/mensajes", json={"texto": texto}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.llamada = ll
        return r.get_json()["mensajes"][1]

    def confirmar(self, c, pid, **cuerpo):
        with mock.patch.object(fbp, "_lanzar", side_effect=sincrono):
            return c.post(f"/api/gema/planes/{pid}/confirmar", json=cuerpo, headers=ORIGEN)

    def posts(self):
        return self.db.run("SELECT * FROM facebook_posts ORDER BY programada_para, id")

    # ------------------------------------------------------------------ proponer: nada se ejecuta
    def test_propuesta_arma_tarjeta_y_no_publica_nada(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([fi("video 1.mp4")]))
        paso = m["plan"]["pasos"][0]
        self.assertEqual((paso["red"], paso["archivo"], paso["texto"]), ("facebook", "video 1.mp4", "texto del reel"))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.g.llamadas, [])
        self.assertEqual(self.drive.descargas, [])

    def test_se_rechaza_lo_que_no_corresponde(self):
        c, gid, conv = self.listo()
        casos = {
            "texto largo": (fi("video 1.mp4", description="x" * 2201), "pasa de 2200"),
            "sin hora": (fi("video 1.mp4", cuando=None), "falta la hora"),
            "hora pasada": (fi("video 1.mp4", cuando="2000-01-01T10:00:00"), "ya pas"),
        }
        for nombre, (item, esperado) in casos.items():
            with self.subTest(nombre):
                m = self.decir(c, conv, plan([item]))
                self.assertNotIn("plan", m)
                self.assertIn(esperado, m["texto"])

    def test_sin_pagina_o_por_reautorizar_no_se_propone(self):
        c, gid, conv = self.listo(pagina=False)
        m = self.decir(c, conv, plan([fi("video 1.mp4")]))
        self.assertNotIn("plan", m)
        self.assertIn("no tiene Facebook conectado", m["texto"])
        self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, nombre_fb, token_enc, ultimos4, estado, conectado, verificado) "
                    "VALUES (%s, %s, 'P', 'P', %s, 'ab12', 'reautorizar', %s, %s)", (gid, PAGINA, cifrado.cifrar(CFG, "t"), ahora(), ahora()))
        m = self.decir(c, conv, plan([fi("video 1.mp4")]))
        self.assertNotIn("plan", m)
        self.assertIn("volver a conectarse", m["texto"])

    # ------------------------------------------------------------------ programar y cancelar
    def test_programar_solo_guarda_y_no_toca_drive_ni_facebook(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([fi("video 1.mp4")]))
        r = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(r["estado"], "terminado")
        (p,) = self.posts()
        self.assertEqual((p["estado"], p["descripcion"]), ("programado", "texto del reel"))
        self.assertEqual(self.g.llamadas, [])
        self.assertEqual(self.drive.descargas, [])

    def test_cancelar_una_programada(self):
        c, gid, conv = self.listo()
        self.confirmar(c, self.decir(c, conv, plan([fi("video 1.mp4")]))["plan"]["id"])
        m = self.decir(c, conv, "Va.\n\n<SUPER_CANCEL>\n" + json.dumps({"grupo": "Uno", "redes": ["facebook"]}) + "\n</SUPER_CANCEL>")
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual([p["estado"] for p in self.posts()], ["cancelado"])

    # ------------------------------------------------------------------ publicar ahora (Reel)
    def test_publicar_ahora_sube_el_original_y_marca_el_video(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([fi("video 1.mp4", mode="now")]))
        self.confirmar(c, m["plan"]["id"])
        (p,) = self.posts()
        self.assertEqual((p["estado"], p["video_id"], p["url"]), ("publicado", "reel1", "https://www.facebook.com/reel/reel1"))
        self.assertEqual(self.g.recibido, VIDEO)
        self.assertEqual(self.g.token, "token-pagina-ab12")
        self.assertEqual(self.g.descripcion, "texto del reel")
        marcado = self.db.uno("SELECT 1 AS hay FROM video_publicado WHERE grupo_id = %s AND red = 'facebook'", (gid,))
        self.assertTrue(marcado)

    def test_token_invalido_deja_fallido_y_pide_reconectar(self):
        c, gid, conv = self.listo()
        self.g.modo = "token_invalido"
        self.confirmar(c, self.decir(c, conv, plan([fi("video 1.mp4", mode="now")]))["plan"]["id"])
        (p,) = self.posts()
        self.assertEqual(p["estado"], "fallido")
        self.assertEqual(self.db.uno("SELECT estado FROM facebook_cuentas WHERE grupo_id = %s", (gid,))["estado"], "reautorizar")
        self.assertIsNone(self.db.uno("SELECT 1 AS hay FROM video_publicado WHERE grupo_id = %s", (gid,)))

    def test_sin_red_al_empezar_no_sale_nada_y_queda_fallido(self):
        c, gid, conv = self.listo()
        self.g.modo = "sin_red_inicio"
        self.confirmar(c, self.decir(c, conv, plan([fi("video 1.mp4", mode="now")]))["plan"]["id"])
        (p,) = self.posts()
        self.assertEqual(p["estado"], "fallido")
        self.assertIn("No salió nada", p["mensaje"])

    def test_corte_al_publicar_queda_sin_confirmar_y_no_se_reintenta(self):
        c, gid, conv = self.listo()
        self.g.modo = "corte_final"
        self.confirmar(c, self.decir(c, conv, plan([fi("video 1.mp4", mode="now")]))["plan"]["id"])
        (p,) = self.posts()
        self.assertEqual(p["estado"], "sin_confirmar")
        self.assertIsNone(self.db.uno("SELECT 1 AS hay FROM video_publicado WHERE grupo_id = %s", (gid,)))
        otra = self.decir(c, conv, plan([fi("video 1.mp4", mode="now")]))
        self.assertNotIn("plan", otra)      # un video sin confirmar cuenta como ocupado: no se duplica


if __name__ == "__main__":
    unittest.main()
