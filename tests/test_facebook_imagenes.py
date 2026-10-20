"""Pruebas de las imagenes de Facebook (carpeta IMAGENES) propuestas por Gemini. Base temporal; Drive y Facebook simulados."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import requests
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import drive, facebook_imagenes as fbi, facebook_publicar as fbp, planes  # noqa: E402
from app.db import Database  # noqa: E402
from test_facebook_publicar import PAGINA, PruebasFacebookPublicar  # noqa: E402
from test_tiktok_publicar import DIA1, DIA2, ORIGEN, DriveFalso, Resp  # noqa: E402


def imagen_bytes(tam=(800, 600), formato="PNG", ruido=False):
    """Una imagen de verdad. Con ruido pesa lo bastante para que Drive no la tome por un archivo vacio."""
    b = io.BytesIO()
    im_ = Image.frombytes("RGB", tam, os.urandom(tam[0] * tam[1] * 3)) if ruido else Image.new("RGB", tam, (10, 120, 200))
    im_.save(b, formato)
    return b.getvalue()


class FotosFalso:
    """Graph de mentira para fotos de pagina: guarda lo que se sube."""

    def __init__(self):
        self.llamadas, self.modo, self.subido, self.mensaje = [], "ok", None, None

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url))
        if url == "%s/%s/photos" % (fbp.GRAPH, PAGINA):
            assert kw["data"]["published"] == "true" and "source" in kw["files"]
            if self.modo == "corte_final":
                raise requests.ConnectionError("sin red")
            self.mensaje = kw["data"]["message"]
            self.subido = kw["files"]["source"][1].read()
            return Resp(200, {"id": "foto1", "post_id": "%s_9" % PAGINA})
        raise AssertionError("ruta de Facebook no simulada: %s %s" % (metodo, url))


def imagen(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_IMAGEN>\n" + json.dumps(items) + "\n</SUPER_IMAGEN>"


def im(archivo=None, cuando=DIA1, grupo="Uno", mode="later", texto="Un texto"):
    return {"grupo": grupo, "archivo": archivo, "mode": mode, "scheduled_at": None if mode == "now" else cuando, "description": texto}


def sincrono(app, iid):
    fbi._publicar(app, iid)


class PruebasFacebookImagenes(unittest.TestCase):
    cliente = PruebasFacebookPublicar.cliente
    listo = PruebasFacebookPublicar.listo
    decir = PruebasFacebookPublicar.decir

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.g = DriveFalso(), FotosFalso()
        png = imagen_bytes()
        self.drive.archivos.update({
            "IMGS": {"name": "IMAGENES", "parents": ["ROOT"], "mimeType": drive.CARPETA},
            "BANCO": {"name": "BANCO DE HISTORIAS", "parents": ["ROOT"], "mimeType": drive.CARPETA},
            "I10": {"name": "foto 10.png", "parents": ["IMGS"], "mimeType": "image/png", "size": str(len(png)), "contenido": png},
            "I2": {"name": "Foto 2.PNG", "parents": ["IMGS"], "mimeType": "image/png", "size": str(len(png)), "contenido": png},
            "N1": {"name": "notas.txt", "parents": ["IMGS"], "mimeType": "text/plain", "size": "10"},
        })
        for objetivo, valor in ((drive, self.drive), (fbp, self.g)):
            p = mock.patch.object(objetivo, "_http", valor)
            p.start()
            self.addCleanup(p.stop)

    def confirmar(self, c, pid, **cuerpo):
        with mock.patch.object(fbi, "_lanzar", side_effect=sincrono):
            return c.post(f"/api/gema/planes/{pid}/confirmar", json=cuerpo, headers=ORIGEN)

    def filas(self):
        return self.db.run("SELECT * FROM facebook_imagenes ORDER BY programada_para, id")

    def proponer(self, c, conv, items):
        return self.decir(c, conv, imagen(items))["plan"]

    # ------------------------------------------------------------------ la carpeta
    def test_la_carpeta_lista_solo_imagenes(self):
        c, gid, conv = self.listo()
        with self.app.app_context():
            fotos, creada, error = fbi.carpeta(self.app, gid)
        self.assertEqual((creada, error), (False, None))
        self.assertEqual([f["nombre"] for f in fotos], ["foto 10.png", "Foto 2.PNG"])

    def test_sin_carpeta_se_repone_sola_y_queda_vacia(self):
        c, gid, conv = self.listo()
        del self.drive.archivos["IMGS"]
        creada_con = {}

        def crear(metodo, url, **kw):
            if metodo == "POST" and url == drive.API + "/files":
                creada_con.update(kw["json"])
                self.drive.archivos["NUEVA"] = {"name": kw["json"]["name"], "parents": kw["json"]["parents"], "mimeType": drive.CARPETA}
                return Resp(200, {"id": "NUEVA"})
            return self.drive(metodo, url, **kw)
        with mock.patch.object(drive, "_http", crear):
            m = self.decir(c, conv, imagen([im()]))
        self.assertEqual(creada_con.get("name"), "IMAGENES")
        self.assertIsNone(m.get("plan"))
        self.assertIn("vacía", m["texto"])

    # ------------------------------------------------------------------ proponer: nada se ejecuta
    def test_propuesta_toma_la_siguiente_libre_en_orden_natural_y_no_publica_nada(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [im(), im(cuando=DIA2)])
        self.assertEqual((p["tipo"], [x["tipo"] for x in p["pasos"]], [x["archivo"] for x in p["pasos"]]),
                         ("publicar", ["imagen", "imagen"], ["Foto 2.PNG", "foto 10.png"]))     # 2 antes que 10
        self.assertEqual(self.filas(), [])
        self.assertEqual(self.g.llamadas, [])

    def test_nombre_pedido_sin_extension_y_nombre_que_no_existe(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, imagen([im("foto 2"), im("inventada.jpg", cuando=DIA2)]))
        self.assertEqual([x["archivo"] for x in m["plan"]["pasos"]], ["Foto 2.PNG"])
        self.assertIn("inventada.jpg", m["texto"])

    def test_sin_facebook_hora_pasada_o_texto_largo_se_descarta(self):
        c, gid, conv = self.listo(pagina=False)
        m = self.decir(c, conv, imagen([im()]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("Facebook conectado", m["texto"])
        c, gid, conv = self.listo(nombre="Dos")
        m = self.decir(c, conv, imagen([im(grupo="Dos", cuando="2000-01-01T10:00:00")]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("ya pasó", m["texto"])
        m = self.decir(c, conv, imagen([im(grupo="Dos", texto="x" * (fbp.DESC_MAX + 1))]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("pasa de", m["texto"])

    # ------------------------------------------------------------------ confirmar y publicar
    def test_confirmar_programa_sin_publicar_y_la_imagen_sigue_en_imagenes(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [im("foto 2")])
        r = self.confirmar(c, p["id"])
        self.assertEqual(r.get_json()["plan"]["pasos"][0]["estado"], "ok")
        (f,) = self.filas()
        self.assertEqual((f["estado"], f["archivo"], f["descripcion"]), ("programado", "Foto 2.PNG", "Un texto"))
        self.assertEqual(self.g.llamadas, [])                                   # Facebook no sabe nada todavia
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["IMGS"])

    def test_publicar_ahora_sube_la_foto_y_la_mueve_a_ya_publicados(self):
        c, gid, conv = self.listo()
        p = self.proponer(c, conv, [im("foto 2", mode="now", texto="Hola mundo")])
        self.confirmar(c, p["id"])
        (f,) = self.filas()
        self.assertEqual((f["estado"], f["post_id"]), ("publicado", "%s_9" % PAGINA))
        self.assertIn("YA PUBLICADOS", f["mensaje"])
        self.assertEqual(self.g.mensaje, "Hola mundo")
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["PUB"])         # pasa a YA PUBLICADOS en cuanto sale en Facebook
        self.assertEqual(self.db.run("SELECT * FROM video_publicado"), [])      # no es un video: no usa esa cuenta
        with self.app.app_context():
            fotos, _c, _e = fbi.carpeta(self.app, gid)
        self.assertEqual([x["nombre"] for x in fotos], ["foto 10.png"])         # ya no esta en IMAGENES

    def test_una_imagen_muy_grande_se_ajusta_antes_de_subirla(self):
        c, gid, conv = self.listo()
        grande = imagen_bytes((4000, 3000))
        self.drive.archivos["I2"].update(contenido=grande, size=str(len(grande)))
        self.confirmar(c, self.proponer(c, conv, [im("foto 2", mode="now")])["id"])
        (f,) = self.filas()
        self.assertEqual(f["estado"], "publicado")
        self.assertIn("reducida a 2048", f["mensaje"])
        subida = Image.open(io.BytesIO(self.g.subido))
        self.assertEqual((subida.format, max(subida.size)), ("JPEG", 2048))
        self.assertEqual(self.drive.archivos["I2"]["contenido"], grande)        # la original no se toca

    def test_una_imagen_demasiado_chica_falla_sin_subir_nada(self):
        c, gid, conv = self.listo()
        chica = imagen_bytes((100, 100), ruido=True)
        self.drive.archivos["I2"].update(contenido=chica, size=str(len(chica)))
        self.confirmar(c, self.proponer(c, conv, [im("foto 2", mode="now")])["id"])
        (f,) = self.filas()
        self.assertEqual(f["estado"], "fallido")
        self.assertIn("muy pequeña", f["mensaje"])
        self.assertEqual(self.g.llamadas, [])
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["IMGS"])        # sigue en IMAGENES

    def test_un_corte_queda_sin_confirmar_no_se_mueve_y_no_se_reintenta_sola(self):
        c, gid, conv = self.listo()
        self.g.modo = "corte_final"
        self.confirmar(c, self.proponer(c, conv, [im("foto 2", mode="now")])["id"])
        (f,) = self.filas()
        self.assertEqual(f["estado"], "sin_confirmar")
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["IMGS"])
        self.assertEqual(fbi.en_uso(self.db, gid), {"I2"})                      # sigue ocupando la imagen
        n = len(self.g.llamadas)
        fbi.tick(self.app)
        self.assertEqual(len(self.g.llamadas), n)

    def test_si_drive_no_deja_mover_sigue_publicado_y_el_reloj_lo_reintenta(self):
        c, gid, conv = self.listo()
        with mock.patch.object(fbi, "mover_a_publicados", return_value="error"):
            self.confirmar(c, self.proponer(c, conv, [im("foto 2", mode="now")])["id"])
        (f,) = self.filas()
        self.assertEqual(f["estado"], "publicado")
        self.assertIn("No pude moverla", f["mensaje"])
        fbi.tick(self.app)
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["PUB"])
        self.assertIn("Pasó a YA PUBLICADOS", self.filas()[0]["mensaje"])

    def test_el_reloj_publica_la_programada_a_su_hora(self):
        c, gid, conv = self.listo()
        hora = "2000-01-01T00:00:00Z"
        ahora_local = fbi.tp._iso(fbi.tp._now(self.app.config["DK"]))
        self.db.run("INSERT INTO facebook_imagenes (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, creada, actualizada) "
                    "VALUES ('i1', %s, 'I2', 'Foto 2.PNG', 'Texto', %s, 'programado', %s, %s)", (gid, ahora_local, hora, hora))
        with mock.patch.object(fbi, "_lanzar", side_effect=sincrono):
            fbi.tick(self.app)
        self.assertEqual(self.filas()[0]["estado"], "publicado")
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["PUB"])

    # ------------------------------------------------------------------ repetir, vencidas y cancelar
    def test_una_imagen_programada_no_se_repite_hasta_cancelarla(self):
        c, gid, conv = self.listo()
        self.confirmar(c, self.proponer(c, conv, [im("foto 2")])["id"])
        m = self.decir(c, conv, imagen([im("foto 2", cuando=DIA2)]))
        self.assertIsNone(m.get("plan"))
        self.assertIn("ya salió o ya está programada", m["texto"])
        self.assertEqual(self.proponer(c, conv, [im()])["pasos"][0]["archivo"], "foto 10.png")   # la siguiente libre salta la ocupada

    def test_vencida_vive_en_la_base_y_se_cancela_con_gemini(self):
        c, gid, conv = self.listo()
        hora = "2000-01-01T00:00:00Z"
        self.db.run("INSERT INTO facebook_imagenes (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, creada, actualizada) "
                    "VALUES ('i1', %s, 'I2', 'Foto 2.PNG', '', '2000-01-01T10:00:00', 'programado', %s, %s)", (gid, hora, hora))
        fbi.tick(self.app)
        self.assertEqual(self.filas()[0]["estado"], "vencido")
        self.assertEqual(self.g.llamadas, [])
        uid = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (gid,))["usuario_id"]
        with self.app.app_context():
            cola = planes.texto_cola(self.app, uid)
        self.assertIn("Imagen VENCIDO", cola)
        self.assertIn("2 imagen(es) en la carpeta, 1 libre(s)", cola)
        m = self.decir(c, conv, "Cancelo.\n\n<SUPER_CANCEL>\n" + json.dumps({"grupo": None, "redes": [], "imagenes": True}) + "\n</SUPER_CANCEL>")
        paso = m["plan"]["pasos"][0]
        self.assertEqual((m["plan"]["tipo"], paso["tipo"], paso["archivo"]), ("cancelar", "imagen", "Foto 2.PNG"))
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual(self.filas()[0]["estado"], "cancelado")
        self.assertEqual(fbi.en_uso(self.db, gid), set())
        self.assertEqual(self.drive.archivos["I2"]["parents"], ["IMGS"])        # cancelar no la mueve

    def test_cancelar_solo_imagenes_no_toca_los_reels(self):
        c, gid, conv = self.listo()
        hora = "2000-01-01T00:00:00Z"
        self.db.run("INSERT INTO facebook_posts (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, creada, actualizada) "
                    "VALUES ('r1', %s, 'V1', 'video 1.mp4', '', '2099-01-01T10:00:00', 'programado', %s, %s)", (gid, hora, hora))
        m = self.decir(c, conv, "Nada.\n\n<SUPER_CANCEL>\n" + json.dumps({"grupo": None, "redes": [], "imagenes": True}) + "\n</SUPER_CANCEL>")
        self.assertIsNone(m.get("plan"))
        self.assertEqual(self.db.uno("SELECT estado FROM facebook_posts WHERE id = 'r1'")["estado"], "programado")

    def test_el_calendario_muestra_las_imagenes_marcadas(self):
        c, gid, conv = self.listo()
        self.confirmar(c, self.proponer(c, conv, [im("foto 2")])["id"])
        j = c.get("/api/calendario?desde=%s&hasta=%s" % (DIA1[:10], DIA1[:10])).get_json()
        (x,) = [p for p in j["publicaciones"] if p.get("imagen")]
        self.assertEqual((x["red"], x["historia"], x["estado"]), ("facebook", False, "programada"))


if __name__ == "__main__":
    unittest.main()
