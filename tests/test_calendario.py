"""Pruebas del calendario: junta TikTok, YouTube, Reels e historias de Facebook, solo del usuario, con resumen y proximas."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_facebook_publicar as tfp  # noqa: E402
from app.db import Database, ahora  # noqa: E402
from test_tiktok_publicar import ORIGEN  # noqa: E402

RANGO = {"desde": "2099-01-01", "hasta": "2099-01-31"}


class PruebasCalendario(unittest.TestCase):
    cliente = tfp.PruebasFacebookPublicar.cliente

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def grupo(self, c, nombre="Uno"):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": ["facebook", "youtube", "tiktok"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def tiktok(self, gid, pid, cuando, estado, archivo="video_uno.mp4"):
        h = ahora()
        self.db.run("INSERT INTO tiktok_posts (id, grupo_id, archivo_id, archivo, caption, privacy, programada_para, dia, estado, creada, actualizada) "
                    "VALUES (%s, %s, %s, %s, '', 'PUBLIC_TO_EVERYONE', %s, %s, %s, %s, %s)", (pid, gid, "A-" + archivo, archivo, cuando, cuando[:10], estado, h, h))

    def youtube(self, gid, pid, cuando, estado, archivo="video_uno.mp4"):
        h = ahora()
        self.db.run("INSERT INTO youtube_posts (id, grupo_id, archivo_id, archivo, titulo, privacidad, programada_para, estado, creada, actualizada) "
                    "VALUES (%s, %s, %s, %s, 'T', 'public', %s, %s, %s, %s)", (pid, gid, "A-" + archivo, archivo, cuando, estado, h, h))

    def facebook(self, gid, pid, cuando, estado, archivo="video_uno.mp4"):
        h = ahora()
        self.db.run("INSERT INTO facebook_posts (id, grupo_id, archivo_id, archivo, programada_para, estado, creada, actualizada) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", (pid, gid, "A-" + archivo, archivo, cuando, estado, h, h))

    def historia(self, gid, pid, cuando, estado, archivo="clip.mp4"):
        h = ahora()
        self.db.run("INSERT INTO facebook_historias (id, grupo_id, archivo_id, archivo, tipo, programada_para, estado, creada, actualizada) "
                    "VALUES (%s, %s, %s, %s, 'video', %s, %s, %s, %s)", (pid, gid, "H-" + archivo, archivo, cuando, estado, h, h))

    def test_rango_invalido(self):
        c = self.cliente()
        for q in ({}, {"desde": "x", "hasta": "2099-01-31"}, {"desde": "2099-02-01", "hasta": "2099-01-01"}, {"desde": "2099-01-01", "hasta": "2099-06-01"}):
            self.assertEqual(c.get("/api/calendario", query_string=q).status_code, 400)

    def test_junta_las_redes_y_ordena(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.tiktok(gid, "t1", "2099-01-05T10:00:00", "programado", "Ideas_de_video.mp4")
        self.youtube(gid, "y1", "2099-01-05T10:00:00", "publicado", "Ideas_de_video.mp4")
        self.facebook(gid, "f1", "2099-01-04T09:00:00", "vencido")
        self.historia(gid, "h1", "2099-01-06T08:00:00", "subiendo")
        j = c.get("/api/calendario", query_string=RANGO).get_json()
        self.assertEqual([p["id"] for p in j["publicaciones"]], ["f1", "t1", "y1", "h1"])
        por_id = {p["id"]: p for p in j["publicaciones"]}
        self.assertEqual(por_id["t1"]["titulo"], "Ideas de video")
        self.assertEqual((por_id["t1"]["red"], por_id["t1"]["estado"], por_id["t1"]["historia"]), ("tiktok", "programada", False))
        self.assertEqual(por_id["y1"]["estado"], "publicada")
        self.assertEqual(por_id["f1"]["estado"], "problema")
        self.assertEqual((por_id["h1"]["red"], por_id["h1"]["estado"], por_id["h1"]["historia"]), ("facebook", "programada", True))

    def test_cancelado_y_fuera_de_rango_no_salen(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.tiktok(gid, "t1", "2099-01-05T10:00:00", "cancelado")
        self.tiktok(gid, "t2", "2099-02-05T10:00:00", "programado")
        self.tiktok(gid, "t3", "2098-12-31T23:59:59", "programado")
        self.tiktok(gid, "t4", "2099-01-31T23:59:59", "programado")  # el ultimo dia entra completo
        j = c.get("/api/calendario", query_string=RANGO).get_json()
        self.assertEqual([p["id"] for p in j["publicaciones"]], ["t4"])

    def test_resumen_cuenta_todo_y_proximas_solo_lo_que_viene(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.tiktok(gid, "t1", "2000-01-01T10:00:00", "programado")   # ya paso: cuenta como programada pero no es "proxima"
        self.tiktok(gid, "t2", "2099-03-01T10:00:00", "programado")
        self.youtube(gid, "y1", "2099-02-01T10:00:00", "subiendo")
        self.facebook(gid, "f1", "2020-01-01T10:00:00", "publicado")
        self.facebook(gid, "f2", "2020-01-02T10:00:00", "publicado")
        self.historia(gid, "h1", "2020-01-03T10:00:00", "fallido")
        self.historia(gid, "h2", "2020-01-04T10:00:00", "cancelado")
        j = c.get("/api/calendario", query_string=RANGO).get_json()
        self.assertEqual(j["resumen"], {"programadas": 3, "publicadas": 2, "problemas": 1})
        self.assertEqual([p["id"] for p in j["proximas"]], ["y1", "t2"])

    def test_cada_usuario_ve_lo_suyo(self):
        a = self.cliente()
        gid = self.grupo(a)
        self.tiktok(gid, "t1", "2099-01-05T10:00:00", "programado")
        b = self.cliente(sub="s2", email="bea@gmail.com")
        j = b.get("/api/calendario", query_string=RANGO).get_json()
        self.assertEqual((j["publicaciones"], j["proximas"], j["resumen"]), ([], [], {"programadas": 0, "publicadas": 0, "problemas": 0}))
        self.assertEqual(len(a.get("/api/calendario", query_string=RANGO).get_json()["publicaciones"]), 1)


if __name__ == "__main__":
    unittest.main()
