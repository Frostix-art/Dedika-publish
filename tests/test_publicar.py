"""Pruebas de la ruta de la pantalla Publicar (app/publicar.py): redes conectadas, programar en Facebook y YouTube, estado y cancelar.
Base temporal; Drive simulado. Programar a futuro solo guarda en la base (no llama a ninguna red)."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import auth, cifrado, create_app, drive, facebook_publicar as fbp, youtube_publicar as ytp  # noqa: E402
from app.db import Database, ahora  # noqa: E402
from test_tiktok_publicar import CFG, DIA1, DIA2, DriveFalso, ORIGEN  # noqa: E402


class PruebasPublicar(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive = DriveFalso()
        p = mock.patch.object(drive, "_http", self.drive)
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
        return c

    def grupo(self, c, nombre="Uno", drive_ok=True, fb=True, yt=True):
        gid = c.post("/api/grupos", json={"nombre": nombre, "redes": ["facebook", "youtube"]}, headers=ORIGEN).get_json()["grupo"]["id"]
        if drive_ok:
            self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                        "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        if fb:
            self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, token_enc, ultimos4, estado, conectado) "
                        "VALUES (%s, 'P1', 'Pagina Uno', %s, '1234', 'conectado', %s)", (gid, cifrado.cifrar(CFG, "tok"), ahora()))
        if yt:
            self.db.run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, refresh_enc, estado, conectado, verificado) "
                        "VALUES (%s, 'UC1', 'Canal Uno', '@uno', %s, 'conectado', %s, %s)", (gid, cifrado.cifrar(CFG, "r"), ahora(), ahora()))
        return gid

    def url(self, gid, archivo="V1"):
        return f"/api/publicar/grupos/{gid}/videos/{archivo}"

    # ------------------------------------------------------------------ redes
    def test_redes_muestra_solo_lo_conectado(self):
        c = self.cliente()
        gid = self.grupo(c, yt=False)
        j = c.get(f"/api/publicar/grupos/{gid}/redes").get_json()
        self.assertEqual((j["drive"], j["facebook"], j["youtube"], j["tiktok"], j["tiktok_programar"]), (True, True, False, False, False))

    def test_grupo_ajeno_no_existe(self):
        gid = self.grupo(self.cliente("s1", "ana@gmail.com"))
        otro = self.cliente("s2", "beto@gmail.com")
        self.assertEqual(otro.get(f"/api/publicar/grupos/{gid}/redes").status_code, 404)
        self.assertEqual(otro.post(self.url(gid), json={"facebook": {}}, headers=ORIGEN).status_code, 404)
        self.assertEqual(otro.get(f"/api/publicar/grupos/{gid}/estado").status_code, 404)

    # ------------------------------------------------------------------ programar
    def test_programa_en_facebook_y_youtube(self):
        c = self.cliente()
        gid = self.grupo(c)
        r = c.post(self.url(gid), headers=ORIGEN, json={
            "cuando": DIA1, "facebook": {"descripcion": "hola fb"},
            "youtube": {"titulo": "Mi video", "descripcion": "hola yt", "tags": "a, b", "privacidad": "public"}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        j = r.get_json()
        self.assertEqual(j["archivo"], "video 1.mp4")
        self.assertTrue(j["resultado"]["facebook"]["ok"] and j["resultado"]["youtube"]["ok"])
        fb = self.db.uno("SELECT * FROM facebook_posts WHERE grupo_id = %s", (gid,))
        yt = self.db.uno("SELECT * FROM youtube_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((fb["estado"], fb["descripcion"], fb["archivo"]), ("programado", "hola fb", "video 1.mp4"))
        self.assertEqual((yt["estado"], yt["titulo"], yt["tags"], yt["programada_para"]), ("programado", "Mi video", "a,b", DIA1))

    def test_solo_las_redes_pedidas(self):
        c = self.cliente()
        gid = self.grupo(c)
        c.post(self.url(gid), json={"cuando": DIA1, "youtube": {"titulo": "T"}}, headers=ORIGEN)
        self.assertEqual(self.db.run("SELECT id FROM facebook_posts"), [])
        self.assertEqual(len(self.db.run("SELECT id FROM youtube_posts")), 1)

    def test_sin_redes_o_sin_drive_o_archivo_fuera(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(c.post(self.url(gid), json={}, headers=ORIGEN).status_code, 400)
        self.assertEqual(c.post(self.url(gid, "AJENO"), json={"facebook": {}, "cuando": DIA1}, headers=ORIGEN).status_code, 403)
        sin = self.grupo(c, nombre="Dos", drive_ok=False)
        self.assertEqual(c.post(self.url(sin), json={"facebook": {}}, headers=ORIGEN).status_code, 409)

    def test_red_sin_conectar_falla_sola_y_la_otra_sigue(self):
        c = self.cliente()
        gid = self.grupo(c, yt=False)
        j = c.post(self.url(gid), json={"cuando": DIA1, "facebook": {"descripcion": "x"}, "youtube": {"titulo": "T"}}, headers=ORIGEN).get_json()
        self.assertTrue(j["resultado"]["facebook"]["ok"])
        self.assertFalse(j["resultado"]["youtube"]["ok"])
        self.assertIn("YouTube", j["resultado"]["youtube"]["error"])

    def test_hora_pasada_se_rechaza(self):
        c = self.cliente()
        gid = self.grupo(c)
        j = c.post(self.url(gid), json={"cuando": "2000-01-01T10:00:00", "facebook": {}}, headers=ORIGEN).get_json()
        self.assertFalse(j["resultado"]["facebook"]["ok"])
        self.assertEqual(self.db.run("SELECT id FROM facebook_posts"), [])

    def test_ahora_lanza_el_publicador(self):
        c = self.cliente()
        gid = self.grupo(c)
        with mock.patch.object(fbp, "_lanzar") as lf, mock.patch.object(ytp, "_lanzar") as ly:
            j = c.post(self.url(gid), json={"facebook": {"descripcion": "x"}, "youtube": {"titulo": "T"}}, headers=ORIGEN).get_json()
        self.assertTrue(j["resultado"]["facebook"]["ok"] and j["resultado"]["youtube"]["ok"])
        lf.assert_called_once()
        ly.assert_called_once()

    # ------------------------------------------------------------------ estado y cancelar
    def test_estado_lista_y_cancelar(self):
        c = self.cliente()
        gid = self.grupo(c)
        c.post(self.url(gid), json={"cuando": DIA1, "facebook": {"descripcion": "x"}}, headers=ORIGEN)
        c.post(self.url(gid, "V2"), json={"cuando": DIA2, "youtube": {"titulo": "T2"}}, headers=ORIGEN)
        lista = c.get(f"/api/publicar/grupos/{gid}/estado").get_json()["publicaciones"]
        self.assertEqual([(p["red"], p["archivo"], p["cancelable"]) for p in lista], [("youtube", "video 2.mp4", True), ("facebook", "video 1.mp4", True)])
        fb = next(p for p in lista if p["red"] == "facebook")
        self.assertEqual(c.delete(f"/api/publicar/grupos/{gid}/facebook/{fb['id']}", headers=ORIGEN).status_code, 200)
        self.assertEqual(self.db.uno("SELECT estado FROM facebook_posts WHERE id = %s", (fb["id"],))["estado"], "cancelado")
        # ya cancelada: no se puede cancelar otra vez; y otra red no existe
        self.assertEqual(c.delete(f"/api/publicar/grupos/{gid}/facebook/{fb['id']}", headers=ORIGEN).status_code, 409)
        self.assertEqual(c.delete(f"/api/publicar/grupos/{gid}/tiktok/x", headers=ORIGEN).status_code, 400)

    def test_no_se_cancela_lo_de_otro_usuario(self):
        c = self.cliente("s1", "ana@gmail.com")
        gid = self.grupo(c)
        c.post(self.url(gid), json={"cuando": DIA1, "facebook": {}}, headers=ORIGEN)
        pid = self.db.uno("SELECT id FROM facebook_posts")["id"]
        otro = self.cliente("s2", "beto@gmail.com")
        self.assertEqual(otro.delete(f"/api/publicar/grupos/{gid}/facebook/{pid}", headers=ORIGEN).status_code, 404)
        self.assertEqual(self.db.uno("SELECT estado FROM facebook_posts WHERE id = %s", (pid,))["estado"], "programado")


if __name__ == "__main__":
    unittest.main()
