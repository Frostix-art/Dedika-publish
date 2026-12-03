import os
import sys
import unittest
from datetime import timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

import test_agentes as ta  # noqa: E402
from app import facebook_publicar as fbp, tiktok_publicar as tp, youtube_publicar as ytp  # noqa: E402


class PruebasProgramarNativo(ta.PruebasPublicacionesAgente):
    def programada(self, red, privacidad="public"):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"), facebook=True, privacidad=privacidad)
        cuando = tp._iso(tp._now(self.app.config["DK"]) + timedelta(days=2))
        r = self.publicar(llave, gid, {"archivo_id": "V1", red: {"descripcion": "d"}, "cuando": cuando})
        self.assertEqual(r.status_code, 201, r.get_json())
        return gid, r.get_json()["resultado"][red]["id"]

    def test_programar_sube_de_inmediato(self):
        for red, modulo in (("facebook", fbp), ("youtube", ytp)):
            self.programada(red)
            modulo._lanzar.assert_called_once()

    def test_youtube_no_publico_se_queda_en_la_app(self):
        self.programada("youtube", privacidad="unlisted")
        ytp._lanzar.assert_not_called()

    def test_lo_ya_subido_no_se_vuelve_a_subir_ni_se_cancela_en_youtube(self):
        gid, pid = self.programada("youtube")
        self.db.run("UPDATE youtube_posts SET estado = 'programado', video_id = 'YT1' WHERE id = %s", (pid,))
        ytp._lanzar.reset_mock()
        self.assertFalse(ytp.cancelar(self.app, pid, gid))
        with mock.patch.object(tp, "_now", return_value=tp._now(self.app.config["DK"]) + timedelta(days=2, minutes=1)):
            ytp.tick(self.app)
        ytp._lanzar.assert_not_called()
        self.assertEqual(self.db.uno("SELECT estado FROM youtube_posts WHERE id = %s", (pid,))["estado"], "publicado")

    def test_subida_programada_queda_en_youtube_con_publish_at(self):
        gid, pid = self.programada("youtube")
        carpeta = __import__("tempfile").mkdtemp()
        ruta = __import__("pathlib").Path(carpeta) / "v.mp4"
        ruta.write_bytes(b"x" * 2048)
        with mock.patch.object(tp, "_bajar", return_value=(ruta, "v.mp4")), mock.patch.object(ytp.youtube, "_token", return_value="t"), \
             mock.patch.object(ytp, "_subir", return_value={"id": "YT1"}) as subir:
            ytp._publicar(self.app, pid)
        self.assertTrue(subir.call_args[0][2]["publish_at"].endswith("Z"))
        fila = self.db.uno("SELECT estado, video_id FROM youtube_posts WHERE id = %s", (pid,))
        self.assertEqual((fila["estado"], fila["video_id"]), ("programado", "YT1"))


for _n in [n for n in dir(ta.PruebasAgentes) + dir(ta.PruebasPublicacionesAgente) if n.startswith("test_")]:
    if _n not in PruebasProgramarNativo.__dict__:
        setattr(PruebasProgramarNativo, _n, None)

if __name__ == "__main__":
    unittest.main()
