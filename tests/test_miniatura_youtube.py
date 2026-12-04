"""Miniatura propia en YouTube (imagen de Drive). Drive y YouTube simulados; no tocan nada real."""
import unittest
from unittest import mock

from test_youtube_publicar import PruebasYouTubePublicar as Base, yt, drive, tp, Resp


class PruebasMiniatura(unittest.TestCase):
    def poner(self, meta, estado=200, procesado=("succeeded",)):
        llamadas, procesado = [], list(procesado)

        def youtube_falso(metodo, url, **kw):
            llamadas.append((url, kw))
            if url == yt.VIDEOS_URL:
                return Resp(200, {"items": [{"processingDetails": {"processingStatus": procesado.pop(0) if len(procesado) > 1 else procesado[0]}}]})
            return Resp(estado, {})

        app = mock.MagicMock()
        with mock.patch.object(tp, "_cuenta_drive", return_value={}), mock.patch.object(drive, "_api", return_value=meta), \
             mock.patch.object(drive, "_http", return_value=mock.Mock(status_code=200, content=b"imagen")), \
             mock.patch.object(drive, "_token", return_value="d"), mock.patch.object(yt, "_http", youtube_falso), \
             mock.patch.object(yt, "PROCESO_ESPERA_SEG", 0), mock.patch.object(yt, "PROCESO_VECES", 3):
            return yt._poner_miniatura(app, {"grupo_id": "g"}, "tok", "vid1", "IMG1"), llamadas

    def test_sube_la_imagen(self):
        nota, llamadas = self.poner({"mimeType": "image/png", "size": "100"})
        self.assertEqual(nota, " Miniatura enviada a YouTube.")
        url, kw = llamadas[-1]
        self.assertEqual(url, yt.THUMB_URL)
        self.assertEqual(kw["params"]["videoId"], "vid1")
        self.assertEqual(kw["data"], b"imagen")
        self.assertEqual(kw["headers"]["Content-Type"], "image/png")

    def test_rechaza_lo_que_no_sirve_sin_llamar_a_youtube(self):
        for meta in ({"mimeType": "video/mp4", "size": "10"}, {"mimeType": "image/jpeg", "size": str(3 * 1024 * 1024)}):
            nota, llamadas = self.poner(meta)
            self.assertIn("NO se puso", nota)
            self.assertEqual(llamadas, [])

    def test_espera_a_que_termine_de_procesar(self):
        meta = {"mimeType": "image/png", "size": "10"}
        _, llamadas = self.poner(meta, procesado=("processing", "succeeded"))
        self.assertEqual([u for u, _k in llamadas], [yt.VIDEOS_URL, yt.VIDEOS_URL, yt.THUMB_URL])
        nota, llamadas = self.poner(meta, procesado=("processing",))
        self.assertIn("NO se puso", nota)
        self.assertNotIn(yt.THUMB_URL, [u for u, _k in llamadas])

    def test_canal_sin_permiso_solo_avisa(self):
        nota, _ = self.poner({"mimeType": "image/jpeg", "size": "10"}, estado=403)
        self.assertIn("verifica el canal", nota)


class PruebasGuardaMiniatura(unittest.TestCase):
    def test_programar_guarda_y_publicar_la_usa(self):
        b = Base("setUp")
        b.setUp()
        self.addCleanup(b.doCleanups)
        _c, gid, _conv = b.listo()
        with mock.patch.object(yt, "_lanzar", side_effect=lambda a, p: yt._publicar(a, p)), \
             mock.patch.object(yt, "_poner_miniatura", return_value=" Miniatura enviada a YouTube.") as poner, \
             mock.patch.object(tp, "_bajar") as bajar, mock.patch.object(yt, "_subir", return_value={"id": "yt1"}), \
             mock.patch.object(yt.publicados, "intentar_mover", return_value=("movido", [])), \
             mock.patch.object(yt.publicados, "frase", return_value=""):
            bajar.return_value = ("v.mp4", "v.mp4")
            pid, error = yt.programar(b.app, gid, "ARCH", "v.mp4", miniatura_id="IMG1")
        self.assertIsNone(error)
        fila = b.db.uno("SELECT * FROM youtube_posts WHERE id = %s", (pid,))
        self.assertEqual(fila["miniatura_id"], "IMG1")
        self.assertIn("Miniatura enviada", fila["mensaje"])
        self.assertEqual(poner.call_args[0][3:], ("yt1", "IMG1"))


if __name__ == "__main__":
    unittest.main()
