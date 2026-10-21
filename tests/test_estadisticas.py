"""Pruebas de Estadisticas: las redes se leen UNA sola vez al dia por cuenta; la pantalla solo muestra lo guardado."""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_facebook_publicar as tfp  # noqa: E402
from app import estadisticas as est  # noqa: E402
from app import tiktok_publicar as tp  # noqa: E402
from app.db import Database  # noqa: E402

DIA1 = datetime(2099, 3, 10, 12, 0)
DIA1_MADRUGADA = datetime(2099, 3, 10, 1, 0)
DIA2 = datetime(2099, 3, 11, 4, 0)


def lectura(seg=100, alc=50, mejor=None, aviso=None):
    v = est._lectura(aviso)
    v.update(seguidores=seg, alcance=alc, mejor=mejor)
    return v


def al(momento):
    return mock.patch.object(tp, "_now", return_value=momento)


class PruebasEstadisticas(unittest.TestCase):
    cliente = tfp.PruebasFacebookPublicar.cliente

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def listo(self, estado="conectado"):
        c = self.cliente()
        gid = c.post("/api/grupos", json={"nombre": "Uno", "redes": ["facebook"]}, headers=tfp.ORIGEN).get_json()["grupo"]["id"]
        self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, nombre_fb, token_enc, ultimos4, estado, conectado, verificado) "
                    "VALUES (%s, %s, 'Pagina Uno', 'Pagina Uno', %s, 'ab12', %s, %s, %s)",
                    (gid, tfp.PAGINA, tfp.cifrado.cifrar(tfp.CFG, "token-pagina-ab12"), estado, tfp.ahora(), tfp.ahora()))
        return c, gid

    def estadisticas(self, c):
        return c.get("/api/estadisticas").get_json()

    def test_abrir_la_pantalla_muchas_veces_lee_las_redes_una_sola_vez(self):
        c, _ = self.listo()
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura()) as f:
            for _ in range(5):
                j = self.estadisticas(c)
        self.assertEqual(f.call_count, 1)
        red = j["grupos"][0]["redes"][0]
        self.assertEqual((red["red"], red["seguidores"], red["alcance"], red["estado"]), ("facebook", 100, 50, "ok"))

    def test_la_lectura_diaria_no_corre_de_madrugada_y_solo_una_vez_al_dia(self):
        c, _ = self.listo()
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura()):
            self.estadisticas(c)  # primera lectura (cuenta nunca leida)
        with mock.patch.object(est, "_leer_facebook", return_value=lectura(seg=120)) as f:
            with al(DIA1):
                self.assertEqual(est.tick(self.app), 0)  # ya se leyo hoy
            with al(datetime(2099, 3, 11, 1, 0)):
                self.assertEqual(est.tick(self.app), 0)  # es de madrugada, aun no toca
            self.assertEqual(f.call_count, 0)
            with al(DIA2):
                self.assertEqual(est.tick(self.app), 1)  # dia nuevo, despues de las 3
                self.assertEqual(est.tick(self.app), 0)  # y no repite ese mismo dia
            self.assertEqual(f.call_count, 1)
        with al(DIA2):
            self.assertEqual(self.estadisticas(c)["grupos"][0]["redes"][0]["seguidores"], 120)

    def test_una_lectura_fallida_no_se_reintenta_hasta_el_dia_siguiente(self):
        c, _ = self.listo()
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura(None, None, aviso="Facebook no respondió ahora.")) as f:
            j = self.estadisticas(c)
            self.estadisticas(c)
            est.tick(self.app)
        self.assertEqual(f.call_count, 1)
        self.assertEqual(j["grupos"][0]["redes"][0]["estado"], "sin_dato")
        self.assertTrue(any("no respondió" in a for a in j["avisos"]))

    def test_cuenta_que_hay_que_reconectar_no_se_lee(self):
        c, _ = self.listo(estado="reautorizar")
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura()) as f:
            j = self.estadisticas(c)
            est.tick(self.app)
        self.assertEqual(f.call_count, 0)
        self.assertEqual(j["grupos"][0]["redes"][0]["estado"], "reconectar")

    def test_el_mejor_video_solo_lo_reemplaza_uno_con_mas_vistas(self):
        c, _ = self.listo()
        mejor = lambda t, n: {"titulo": t, "vistas": n, "me_gusta": None, "compartidos": None, "cuando": None}  # noqa: E731
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura(mejor=mejor("Uno", 500))):
            self.assertEqual(self.estadisticas(c)["grupos"][0]["mejor"]["titulo"], "Uno")
        with al(DIA2), mock.patch.object(est, "_leer_facebook", return_value=lectura(mejor=mejor("Dos", 300))):
            est.tick(self.app)
            self.assertEqual(self.estadisticas(c)["grupos"][0]["mejor"]["titulo"], "Uno")
        with al(datetime(2099, 3, 12, 5, 0)), mock.patch.object(est, "_leer_facebook", return_value=lectura(mejor=mejor("Tres", 900))):
            est.tick(self.app)
            self.assertEqual(self.estadisticas(c)["grupos"][0]["mejor"]["titulo"], "Tres")

    def test_ultimo_es_el_video_programado_mas_lejano_y_no_el_ultimo_publicado(self):
        c, gid = self.listo()
        h = "2099-03-01T00:00:00"
        for pid, cuando, estado in (("f0", "2099-03-09T10:00:00", "publicado"), ("f1", "2099-03-12T10:00:00", "programado"),
                                    ("f2", "2099-03-15T18:30:00", "programado"), ("f3", "2099-03-14T09:00:00", "programado"),
                                    ("f4", "2099-03-20T09:00:00", "vencido"), ("f5", "2099-03-22T09:00:00", "cancelado")):
            self.db.run("INSERT INTO facebook_posts (id, grupo_id, archivo_id, archivo, programada_para, estado, creada, actualizada) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", (pid, gid, "A-" + pid, "video_" + pid + ".mp4", cuando, estado, h, h))
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura()):
            g = self.estadisticas(c)["grupos"][0]
        self.assertEqual(g["proxima"]["cuando"], "2099-03-12T10:00:00")
        self.assertEqual((g["ultima"]["cuando"], g["ultima"]["titulo"]), ("2099-03-15T18:30:00", "video f2"))

    def test_sin_nada_programado_no_hay_proxima_ni_ultima(self):
        c, _ = self.listo()
        with al(DIA1), mock.patch.object(est, "_leer_facebook", return_value=lectura()):
            g = self.estadisticas(c)["grupos"][0]
        self.assertEqual((g["proxima"], g["ultima"]), (None, None))


if __name__ == "__main__":
    unittest.main()
