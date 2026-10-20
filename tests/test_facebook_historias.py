"""Pruebas de las historias de Facebook (BANCO DE HISTORIAS) propuestas por Gemini. Base temporal; Drive y Facebook simulados."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import drive, facebook_historias as fbh, facebook_publicar as fbp, planes  # noqa: E402
from app.db import Database  # noqa: E402
from test_facebook_publicar import PAGINA, SUBIDA, PruebasFacebookPublicar  # noqa: E402
from test_tiktok_publicar import DIA1, DIA2, ORIGEN, VIDEO, DriveFalso, Resp  # noqa: E402


class HistoriasFalso:
    """Graph de mentira para historias: foto (subir sin publicar + publicar) y video (sesion, bytes, cierre)."""

    def __init__(self):
        self.llamadas, self.modo, self.subido = [], "ok", None

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url))
        base = "%s/%s/" % (fbp.GRAPH, PAGINA)
        if url == base + "photos":
            assert kw["data"]["published"] == "false" and "source" in kw["files"]
            return Resp(200, {"id": "foto1"})
        if url == base + "photo_stories":
            if self.modo == "corte_final":
                raise requests.ConnectionError("sin red")
            return Resp(200, {"success": True, "post_id": "hist-foto"})
        if url == base + "video_stories":
            if kw["data"]["upload_phase"] == "start":
                return Resp(200, {"video_id": "vs1", "upload_url": SUBIDA})
            if self.modo == "corte_final":
                raise requests.ConnectionError("sin red")
            return Resp(200, {"success": True, "post_id": "hist-video"})
        if url == SUBIDA:
            self.subido = kw["data"].read()
            return Resp(200, {"success": True})
        raise AssertionError("ruta de Facebook no simulada: %s %s" % (metodo, url))


def historia(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_HISTORIA>\n" + json.dumps(items) + "\n</SUPER_HISTORIA>"


def hi(archivo=None, cuando=DIA1, grupo="Uno", mode="later"):
    return {"grupo": grupo, "archivo": archivo, "mode": mode, "scheduled_at": None if mode == "now" else cuando}


def sincrono(app, hid):
    fbh._publicar(app, hid)


class PruebasFacebookHistorias(unittest.TestCase):
    cliente = PruebasFacebookPublicar.cliente
    listo = PruebasFacebookPublicar.listo
    decir = PruebasFacebookPublicar.decir

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.g = DriveFalso(), HistoriasFalso()
        grande = {"size": str(len(VIDEO)), "contenido": VIDEO}
        self.drive.archivos.update({
            "BANCO": {"name": "BANCO DE HISTORIAS", "parents": ["ROOT"], "mimeType": drive.CARPETA},
            "IMGS": {"name": "IMAGENES", "parents": ["ROOT"], "mimeType": drive.CARPETA},
            "H1": {"name": "clip 1.mp4", "parents": ["BANCO"], "mimeType": "video/mp4", **grande},
            "F1": {"name": "foto 1.jpg", "parents": ["BANCO"], "mimeType": "image/jpeg", **grande},
            "N1": {"name": "notas.txt", "parents": ["BANCO"], "mimeType": "text/plain", "size": "10"},
        })
        for objetivo, valor in ((drive, self.drive), (fbp, self.g)):
            p = mock.patch.object(objetivo, "_http", valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(fbh, "sortear", side_effect=lambda libres, n=1: libres[:n])   # el "azar" es el primero
        p.start()
        self.addCleanup(p.stop)

    def confirmar(self, c, pid, **cuerpo):
        with mock.patch.object(fbh, "_lanzar", side_effect=sincrono):
            return c.post(f"/api/gema/planes/{pid}/confirmar", json=cuerpo, headers=ORIGEN)

    def filas(self):
        return self.db.run("SELECT * FROM facebook_historias ORDER BY programada_para, id")

    def proponer(self, c, conv, items):
        return self.decir(c, conv, historia(items))["plan"]

    # ------------------------------------------------------------------ el banco
    def test_el_banco_lista_solo_videos_y_fotos(self):
        c, gid, conv = self.listo()
        with self.app.app_context():
            clips, creada, error = fbh.banco(self.app, gid)
        self.assertEqual((creada, error), (False, None))
        self.assertEqual([(k["nombre"], k["tipo"]) for k in clips], [("clip 1.mp4", "video"), ("foto 1.jpg", "foto")])

    def test_sin_carpeta_banco_no_se_prepara_nada(self):
        c, gid, conv = self.listo()
        del self.drive.archivos["BANCO"]
        m = self.decir(c, conv, historia([hi()]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("BANCO DE HISTORIAS", m["texto"])
        self.assertEqual(self.filas(), [])

    # ------------------------------------------------------------------ proponer: nada se ejecuta
    def test_propuesta_sortea_clip_libre_y_no_publica_nada(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [hi()])
        paso = p["pasos"][0]
        self.assertEqual((p["tipo"], paso["tipo"], paso["red"], paso["archivo"], paso["clip_tipo"]),
                         ("publicar", "historia", "facebook", "clip 1.mp4", "video"))
        self.assertEqual(self.filas(), [])
        self.assertEqual(self.g.llamadas, [])

    def test_dos_historias_en_el_mismo_plan_no_repiten_clip(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [hi(cuando=DIA1), hi(cuando=DIA2)])
        self.assertEqual([x["archivo"] for x in p["pasos"]], ["clip 1.mp4", "foto 1.jpg"])

    def test_clip_pedido_por_nombre_y_nombre_que_no_existe(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, historia([hi("foto 1.jpg"), hi("inventado.mp4", cuando=DIA2)]))
        self.assertEqual([x["archivo"] for x in m["plan"]["pasos"]], ["foto 1.jpg"])
        self.assertIn("inventado.mp4", m["texto"])

    def test_sin_facebook_o_con_hora_pasada_se_descarta(self):
        c, gid, conv = self.listo(pagina=False)
        m = self.decir(c, conv, historia([hi()]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("Facebook conectado", m["texto"])
        c, gid, conv = self.listo(nombre="Dos")
        m = self.decir(c, conv, historia([hi(grupo="Dos", cuando="2000-01-01T10:00:00")]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("ya pasó", m["texto"])

    # ------------------------------------------------------------------ confirmar
    def test_confirmar_programa_sin_publicar_y_el_reloj_la_sube(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [hi()])
        r = self.confirmar(c, p["id"])
        self.assertEqual(r.get_json()["plan"]["pasos"][0]["estado"], "ok")
        (h,) = self.filas()
        self.assertEqual((h["estado"], h["archivo"], h["tipo"]), ("programado", "clip 1.mp4", "video"))
        self.assertEqual(self.g.llamadas, [])          # programada en la app: Facebook no sabe nada todavia

    def test_historia_de_video_ahora_el_clip_se_queda_en_el_banco(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [hi(mode="now")])
        self.confirmar(c, p["id"])
        (h,) = self.filas()
        self.assertEqual((h["estado"], h["post_id"]), ("publicado", "hist-video"))
        self.assertEqual(self.g.subido, VIDEO)
        self.assertEqual(self.drive.archivos["H1"]["parents"], ["BANCO"])      # no se movio
        self.assertEqual(self.db.run("SELECT * FROM video_publicado"), [])     # no cuenta como publicado
        self.assertEqual(fbh.en_uso(self.db, gid), set())                      # y queda libre otra vez

    def test_historia_de_foto(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [hi("foto 1.jpg", mode="now")])
        self.confirmar(c, p["id"])
        (h,) = self.filas()
        self.assertEqual((h["estado"], h["post_id"], h["tipo"]), ("publicado", "hist-foto", "foto"))
        self.assertEqual([u.rsplit("/", 1)[1] for _, u in self.g.llamadas], ["photos", "photo_stories"])

    def test_un_corte_al_publicar_queda_sin_confirmar_y_no_se_reintenta_sola(self):
        c, gid, conv = self.listo()
        self.g.modo = "corte_final"
        p = self.proponer(c, conv, [hi(mode="now")])
        self.confirmar(c, p["id"])
        (h,) = self.filas()
        self.assertEqual(h["estado"], "sin_confirmar")
        self.assertEqual(fbh.en_uso(self.db, gid), {"H1"})      # sigue ocupando el clip
        n = len(self.g.llamadas)
        fbh.tick(self.app)
        self.assertEqual(len(self.g.llamadas), n)

    def test_un_clip_con_historia_activa_no_se_repite_hasta_cancelarla(self):
        c, gid, conv = self.listo()
        self.confirmar(c, self.proponer(c, conv, [hi("clip 1.mp4")])["id"])
        m = self.decir(c, conv, historia([hi("clip 1.mp4", cuando=DIA2)]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("ya tiene una historia", m["texto"])
        self.assertEqual(self.proponer(c, conv, [hi()])["pasos"][0]["archivo"], "foto 1.jpg")   # el sorteo salta el ocupado

    # ------------------------------------------------------------------ vencidas y cancelar
    def test_vencida_vive_en_la_base_y_se_cancela_con_gemini(self):
        c, gid, conv = self.listo()
        hora = "2000-01-01T00:00:00Z"
        self.db.run("INSERT INTO facebook_historias (id, grupo_id, archivo_id, archivo, tipo, programada_para, estado, creada, actualizada) "
                    "VALUES ('h1', %s, 'H1', 'clip 1.mp4', 'video', '2000-01-01T10:00:00', 'programado', %s, %s)", (gid, hora, hora))
        fbh.tick(self.app)
        self.assertEqual(self.filas()[0]["estado"], "vencido")
        self.assertEqual(self.g.llamadas, [])
        uid = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (gid,))["usuario_id"]
        with self.app.app_context():
            cola = planes.texto_cola(self.app, uid)
        self.assertIn("VENCIDO", cola)
        self.assertIn("1 libre(s)", cola)         # el clip vencido sigue ocupado: solo queda la foto
        m = self.decir(c, conv, "Cancelo las vencidas.\n\n<SUPER_CANCEL>\n" + json.dumps({"grupo": None, "redes": [], "historias": True})
                       + "\n</SUPER_CANCEL>")
        paso = m["plan"]["pasos"][0]
        self.assertEqual((m["plan"]["tipo"], paso["tipo"], paso["archivo"]), ("cancelar", "historia", "clip 1.mp4"))
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual(self.filas()[0]["estado"], "cancelado")
        self.assertEqual(fbh.en_uso(self.db, gid), set())

    def test_cancelar_solo_historias_no_toca_los_reels(self):
        c, gid, conv = self.listo()
        hora = "2000-01-01T00:00:00Z"
        self.db.run("INSERT INTO facebook_posts (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, creada, actualizada) "
                    "VALUES ('r1', %s, 'V1', 'video 1.mp4', '', '2099-01-01T10:00:00', 'programado', %s, %s)", (gid, hora, hora))
        m = self.decir(c, conv, "Nada que cancelar.\n\n<SUPER_CANCEL>\n" + json.dumps({"grupo": None, "redes": [], "historias": True})
                       + "\n</SUPER_CANCEL>")
        self.assertIsNone(m.get("plan"))
        self.assertEqual(self.db.uno("SELECT estado FROM facebook_posts WHERE id = 'r1'")["estado"], "programado")


if __name__ == "__main__":
    unittest.main()
