"""Estado real por video, lista de videos de la red y registro de TikTok oficial (app/agentes_videos.py). Todas las redes simuladas."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_agentes import PruebasPublicacionesAgente as Base   # tambien pone la raiz del proyecto en sys.path
from app import facebook, tiktok_oficial as tto, youtube  # noqa: E402
from app.db import ahora  # noqa: E402


class R:
    def __init__(self, datos, codigo=200):
        self.datos, self.status_code, self.content, self.text = datos, codigo, b"x", str(datos)

    def json(self):
        return self.datos


class PruebasVideosAgente(Base):
    def ver(self, llave, ruta):
        return self.app.test_client().get(ruta, headers={"Authorization": "Bearer " + llave})

    def fila(self, gid, tabla, pid, video_id, estado="publicado"):
        extra = ", titulo, privacidad" if tabla == "youtube_posts" else ""
        vals = ("T", "public") if tabla == "youtube_posts" else ()
        self.db.run("INSERT INTO %s (id, grupo_id, archivo_id, archivo, programada_para, estado, video_id, creada, actualizada%s) "
                    "VALUES (%s)" % (tabla, extra, ", ".join(["%s"] * (9 + len(vals)))),
                    (pid, gid, "V1", "video 1.mp4", "2026-12-01T10:00", estado, video_id, ahora(), ahora()) + vals)

    def estado(self, gid, red, pid):
        return "/api/agente/v1/grupos/%s/publicaciones/%s/%s/estado" % (gid, red, pid)

    def test_lista_con_video_id_filtro_y_paginas(self):
        c, gid, llave = self.agente()
        self.fila(gid, "youtube_posts", "y1", "YT1")
        self.fila(gid, "facebook_posts", "f1", "FB1")
        j = self.ver(llave, self.RUTA % gid + "?limite=1").get_json()
        self.assertEqual((len(j["publicaciones"]), j["siguiente"]), (1, 1))
        j = self.ver(llave, self.RUTA % gid + "?red=youtube").get_json()
        self.assertEqual([(x["video_id"], x["archivo_id"]) for x in j["publicaciones"]], [("YT1", "V1")])
        self.assertIsNone(j["siguiente"])
        for mala in ("?red=x", "?limite=0", "?limite=500", "?desde=-1", "?desde=a"):
            self.assertEqual(self.ver(llave, self.RUTA % gid + mala).status_code, 400, mala)

    def test_estado_en_youtube(self):
        c, gid, llave = self.agente()
        self.fila(gid, "youtube_posts", "y1", "YT1")
        self.fila(gid, "youtube_posts", "y2", None, "programado")
        item = {"id": "YT1", "status": {"uploadStatus": "processed", "privacyStatus": "private", "publishAt": "2030-01-01T00:00:00Z"},
                "snippet": {"title": "T"}, "statistics": {"viewCount": "7"}}
        with mock.patch.object(youtube, "_token", return_value="at"), mock.patch.object(youtube, "_http", return_value=R({"items": [item]})):
            j = self.ver(llave, self.estado(gid, "youtube", "y1")).get_json()
            self.assertEqual((j["estado_app"], j["estado_real"], j["en_red"]["vistas"]), ("publicado", "programado", 7))
            self.assertEqual(self.ver(llave, self.estado(gid, "youtube", "y2")).get_json()["estado_real"], "sin_subir")
        with mock.patch.object(youtube, "_token", return_value="at"), mock.patch.object(youtube, "_http", return_value=R({"items": []})):
            self.assertEqual(self.ver(llave, self.estado(gid, "youtube", "y1")).get_json()["estado_real"], "no_existe")
        self.assertEqual(self.ver(llave, self.estado(gid, "youtube", "nada")).status_code, 404)
        self.assertEqual(self.ver(llave, self.estado(gid, "otra", "y1")).status_code, 400)

    def test_estado_en_facebook_y_token_caducado(self):
        c, gid, llave = self.agente()
        self.fila(gid, "facebook_posts", "f1", "FB1")
        bien = R({"status": {"video_status": "ready", "publishing_phase": {"publish_status": "published"}}, "published": True,
                  "permalink_url": "/reel/FB1/"})
        with mock.patch.object(facebook, "_http", return_value=bien):
            j = self.ver(llave, self.estado(gid, "facebook", "f1")).get_json()
        self.assertEqual((j["estado_real"], j["en_red"]["url"]), ("publicado", "https://www.facebook.com/reel/FB1/"))
        with mock.patch.object(facebook, "_http", return_value=R({"error": {"code": 100, "error_subcode": 33}}, 400)):
            self.assertEqual(self.ver(llave, self.estado(gid, "facebook", "f1")).get_json()["estado_real"], "no_existe")
        with mock.patch.object(facebook, "_http", return_value=R({"error": {"code": 190}}, 400)):
            r = self.ver(llave, self.estado(gid, "facebook", "f1"))
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("tok", str(r.get_json()).replace("token", ""))

    def test_listar_la_red_pide_publicar_en_ella(self):
        c, gid, llave = self.agente()
        base = "/api/agente/v1/grupos/%s/videos/" % gid
        self.assertEqual(self.ver(llave, base + "facebook").status_code, 403)
        self.assertEqual(self.ver(llave, base + "tiktok").status_code, 400)
        self.assertEqual(self.ver(llave, base + "youtube?cursor=a%20b").status_code, 400)
        respuestas = [R({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]}),
                      R({"items": [{"contentDetails": {"videoId": "A"}}], "nextPageToken": "SIG"}),
                      R({"items": [{"id": "A", "status": {"uploadStatus": "processed", "privacyStatus": "public"}, "snippet": {"title": "Uno"}}]})]
        with mock.patch.object(youtube, "_token", return_value="at"), mock.patch.object(youtube, "_http", side_effect=respuestas):
            j = self.ver(llave, base + "youtube").get_json()
        self.assertEqual((j["siguiente"], j["videos"][0]["video_id"], j["videos"][0]["estado_real"]), ("SIG", "A", "publicado"))

    def test_tiktok_se_anota_se_consulta_y_se_borra_al_desconectar(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True)

        def tt(metodo, url, **kw):
            if "creator_info" in url:
                return R({"data": {"privacy_level_options": ["SELF_ONLY"]}})
            if "video/init" in url:
                return R({"data": {"publish_id": "PUB1", "upload_url": "https://subida"}})
            if "status/fetch" in url:
                return R({"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [123]}})
            return R({}, 201)

        import pathlib, tempfile
        from app import tiktok_publicar as tpub
        ruta = pathlib.Path(tempfile.mkdtemp()) / "video 1.mp4"
        ruta.write_bytes(b"x" * 2048)
        with mock.patch.object(tpub, "_bajar", return_value=(ruta, "video 1.mp4")), mock.patch.object(tto, "_http", side_effect=tt):
            r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "hola"}})
            self.assertEqual(r.status_code, 201, r.get_json())
            x = self.ver(llave, self.RUTA % gid + "?red=tiktok").get_json()["publicaciones"][0]
            self.assertEqual((x["publish_id"], x["archivo_id"], x["archivo"], x["estado"]), ("PUB1", "V1", "video 1.mp4", "publicado"))
            j = self.ver(llave, self.estado(gid, "tiktok", x["id"])).get_json()
            self.assertEqual((j["estado_real"], j["en_red"]["video_id"]), ("publicado", "123"))
        with mock.patch.object(tto, "_http", return_value=R({})):
            c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": gid}, headers={"Origin": __import__("test_agentes").ORIGEN["Origin"]})
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM tiktok_oficial_posts")["n"], 0)


for nombre in dir(Base):          # las pruebas de la base ya corren en test_agentes: aqui no se repiten
    if nombre.startswith("test_") and nombre not in PruebasVideosAgente.__dict__:
        setattr(PruebasVideosAgente, nombre, None)
del Base

if __name__ == "__main__":
    unittest.main()
