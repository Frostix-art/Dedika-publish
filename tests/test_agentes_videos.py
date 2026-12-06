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
            res = r.get_json()["resultado"]["tiktok"]          # el agente recibe el id propio y, aparte, el publish_id de TikTok
            self.assertEqual((res["id"], res["publish_id"]), (x["id"], "PUB1"))
            self.assertEqual((x["publish_id"], x["archivo_id"], x["archivo"], x["estado"]), ("PUB1", "V1", "video 1.mp4", "publicado"))
            j = self.ver(llave, self.estado(gid, "tiktok", x["id"])).get_json()
            self.assertEqual((j["estado_real"], j["en_red"]["video_id"]), ("publicado", "123"))
            # el publish_id que recibe el agente al publicar tambien sirve, este anotado o no
            self.assertEqual(self.ver(llave, self.estado(gid, "tiktok", "PUB1")).get_json()["estado_real"], "publicado")
            viejo = self.ver(llave, self.estado(gid, "tiktok", "v_pub_file~v2-1.123"))
            self.assertEqual((viejo.status_code, viejo.get_json()["estado_real"], viejo.get_json()["estado_app"]), (200, "publicado", None))
            self.assertEqual(self.ver(llave, self.estado(gid, "tiktok", "cualquiera")).status_code, 404)
        with mock.patch.object(tto, "_http", return_value=R({})):
            c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": gid}, headers={"Origin": __import__("test_agentes").ORIGEN["Origin"]})
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM tiktok_oficial_posts")["n"], 0)

    def test_el_reloj_guarda_el_estado_solo_cuando_tiktok_avisa(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True)
        open_id = self.db.uno("SELECT open_id FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,))["open_id"]
        for fid, pid in (("a", "P1"), ("b", "P2"), ("c", "P3")):
            self.db.run("INSERT INTO tiktok_oficial_posts (id, grupo_id, open_id, publish_id, programada_para, estado, creada) "
                        "VALUES (%s, %s, %s, %s, %s, 'procesando', %s)", (fid, gid, open_id, pid, "2026-12-05T10:00", ahora()))
        respuestas = {"P1": {"status": "PROCESSING_DOWNLOAD"},
                      "P2": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [777]},
                      "P3": {"status": "FAILED", "fail_reason": "motivo"}}
        preguntados = []

        def tt(metodo, url, **kw):
            preguntados.append(kw["json"]["publish_id"])
            return R({"data": respuestas[kw["json"]["publish_id"]]})
        with mock.patch.object(tto, "_http", side_effect=tt):
            tto.revisar_pendientes(self.app)
            tto.revisar_pendientes(self.app)
        estados = {f["publish_id"]: (f["estado"], f["video_id"]) for f in self.db.run("SELECT * FROM tiktok_oficial_posts")}
        self.assertEqual(estados, {"P1": ("procesando", None), "P2": ("publicado", "777"), "P3": ("fallido", None)})
        self.assertEqual(sorted(preguntados), ["P1", "P1", "P2", "P3"])     # lo ya resuelto no se vuelve a preguntar

    def test_el_reloj_pregunta_menos_por_las_viejas(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True)
        open_id = self.db.uno("SELECT open_id FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,))["open_id"]
        from datetime import datetime, timedelta, timezone
        vieja = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for fid, pid, creada in (("n", "NUEVA", ahora()), ("v", "VIEJA", vieja)):
            self.db.run("INSERT INTO tiktok_oficial_posts (id, grupo_id, open_id, publish_id, programada_para, estado, creada) "
                        "VALUES (%s, %s, %s, %s, %s, 'procesando', %s)", (fid, gid, open_id, pid, "2026-12-05T10:00", creada))
        preguntados = []

        def tt(metodo, url, **kw):
            preguntados.append(kw["json"]["publish_id"])
            return R({"data": {"status": "PROCESSING_UPLOAD"}})
        with mock.patch.object(tto, "_http", side_effect=tt):
            tto.revisar_pendientes(self.app, incluir_viejas=False)
            self.assertEqual(preguntados, ["NUEVA"])
            tto.revisar_pendientes(self.app, incluir_viejas=True)
        self.assertEqual(sorted(preguntados), ["NUEVA", "NUEVA", "VIEJA"])


for nombre in dir(Base):          # las pruebas de la base ya corren en test_agentes: aqui no se repiten
    if nombre.startswith("test_") and nombre not in PruebasVideosAgente.__dict__:
        setattr(PruebasVideosAgente, nombre, None)
del Base

if __name__ == "__main__":
    unittest.main()
