"""Pruebas de TikTok oficial (Login Kit + Direct Post) ligado a un grupo de la app real (/cuenta).
TikTok simulado: no toca ninguna cuenta real."""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, create_app, tiktok_oficial as tt, tiktok_publicar as tp  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "APP_URL": "https://dedika-app.up.railway.app", "ADMIN_EMAILS": set(),
       "REGISTRO_ABIERTO": True, "SESION_DIAS": 30, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec",
       "TIKTOK_SANDBOX_CLIENT_KEY": "sbkey", "TIKTOK_SANDBOX_CLIENT_SECRET": "sbsec"}


class Resp:
    def __init__(self, estado=200, datos=None):
        self.status_code, self._d = estado, datos
        self.text = json.dumps(datos) if datos is not None else ""
        self.content = self.text.encode()

    def json(self):
        return self._d


def VIDEO(n):
    """Datos de formulario con un video de n bytes."""
    return {"video": (io.BytesIO(b"0" * n), "v.mp4")}


class TikTok:
    def __init__(self):
        self.llamadas, self.init_ok = [], True
        self.opciones = ["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS"]
        self.estado = "PUBLISH_COMPLETE"

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw))
        if url == tt.API + "/oauth/token/":
            return Resp(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 86400, "open_id": "o1",
                              "scope": "user.info.basic,video.publish"})
        if url == tt.API + "/user/info/":
            return Resp(200, {"data": {"user": {"open_id": "o1", "display_name": "Cuenta Prueba", "avatar_url": None}}})
        if url == tt.API + "/post/publish/creator_info/query/":
            return Resp(200, {"data": {"creator_nickname": "Cuenta Prueba", "privacy_level_options": self.opciones,
                                       "comment_disabled": False, "duet_disabled": True, "stitch_disabled": False,
                                       "max_video_post_duration_sec": 300}, "error": {"code": "ok"}})
        if url == tt.API + "/post/publish/video/init/":
            if not self.init_ok:
                return Resp(403, {"error": {"code": "scope_not_authorized", "message": "no"}})
            return Resp(200, {"data": {"publish_id": "p1", "upload_url": "https://upload.example/x"}, "error": {"code": "ok"}})
        if url == tt.API + "/post/publish/status/fetch/":
            return Resp(200, {"data": {"status": self.estado, "fail_reason": "file_format_check_failed"}, "error": {"code": "ok"}})
        if url == "https://upload.example/x":
            return Resp(201, {})
        if url == tt.API + "/oauth/revoke/":
            return Resp(200, {})
        raise AssertionError(f"ruta no simulada: {metodo} {url}")


class PruebasTikTokOficial(unittest.TestCase):
    """Cada grupo de la app real tiene su propia cuenta de TikTok: solo el dueno la conecta, ve, usa y desconecta."""

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.t = TikTok()
        for p in (mock.patch.object(tt, "_http", self.t), mock.patch.object(tt.time, "sleep")):   # la consulta de estado no espera de verdad
            p.start()
            self.addCleanup(p.stop)

    def usuario(self, sub="s1", email="ana@gmail.com", cfg=None):
        c = create_app(dict(cfg or CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c):
        return c.post("/api/grupos", json={"nombre": "Cine Express", "redes": ["tiktok"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def conectar(self, c, gid):
        r = c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid})
        q = parse_qs(urlparse(r.headers["Location"]).query)
        self.assertEqual(q["client_key"], ["sbkey"])
        self.assertEqual(q["redirect_uri"], ["https://dedika-app.up.railway.app/api/tiktok/oauth/callback"])
        self.assertEqual(q["scope"], ["user.info.basic,video.publish"])
        self.assertEqual(q["disable_auto_auth"], ["1"])
        return c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})

    def listo(self):
        """Usuario con un grupo y su TikTok ya conectado."""
        c = self.usuario()
        gid = self.grupo(c)
        self.conectar(c, gid)
        return c, gid

    # --- conectar y estado
    def test_sin_credenciales_no_configurado(self):
        c = self.usuario(cfg=dict(CFG, TIKTOK_SANDBOX_CLIENT_KEY="", TIKTOK_SANDBOX_CLIENT_SECRET=""))
        gid = self.grupo(c)
        self.assertIn("tiktok=no_configurado", c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid}).headers["Location"])
        self.assertFalse(c.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()["configurado"])

    def test_conecta_y_guarda_cifrado_por_grupo(self):
        c = self.usuario()
        gid = self.grupo(c)
        r = self.conectar(c, gid)
        self.assertEqual(r.headers["Location"], "/cuenta?tiktok=ok")
        fila = self.db.uno("SELECT * FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,))
        self.assertTrue(fila)
        self.assertNotIn("AT", [fila["access_enc"]])      # los tokens se guardan cifrados
        self.assertNotIn("RT", [fila["refresh_enc"]])
        e = c.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()
        self.assertTrue(e["conectado"])
        self.assertEqual(e["nombre"], "Cuenta Prueba")
        self.assertNotIn("AT", json.dumps(e))             # los tokens nunca salen del servidor

    def test_state_invalido_o_robado(self):
        c = self.usuario()
        gid = self.grupo(c)
        r = c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": "falso"})
        self.assertIn("estado_invalido", r.headers["Location"])
        self.assertFalse(c.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()["conectado"])
        # state valido pero desde otro navegador (sin la cookie del nonce)
        q = parse_qs(urlparse(c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid}).headers["Location"]).query)
        r = create_app(dict(CFG), db=self.db).test_client().get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})
        self.assertIn("estado_invalido", r.headers["Location"])

    def test_otro_usuario_no_puede_conectar_ni_ver(self):
        c1 = self.usuario()
        gid = self.grupo(c1)
        c2 = self.usuario("s2", "beto@gmail.com")
        r = c2.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid})
        self.assertIn("tiktok=grupo_invalido", r.headers["Location"])
        self.conectar(c1, gid)
        self.assertFalse(c2.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()["conectado"])
        r = c2.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": gid}, headers=ORIGEN)
        self.assertEqual(r.status_code, 404)
        self.assertTrue(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))

    def test_callback_con_otra_sesion_se_rechaza(self):
        c1 = self.usuario()
        gid = self.grupo(c1)
        q = parse_qs(urlparse(c1.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid}).headers["Location"]).query)
        c2 = self.usuario("s2", "beto@gmail.com")
        c2.set_cookie("dk_tt_estado", c1.get_cookie("dk_tt_estado", path="/api/tiktok/oauth").value, path="/api/tiktok/oauth")
        r = c2.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})
        self.assertIn("tiktok=sesion_invalida", r.headers["Location"])
        self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))

    def test_desconectar_borra_la_fila_y_revoca(self):
        c, gid = self.listo()
        r = c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": gid}, headers=ORIGEN)
        self.assertEqual(r.get_json(), {"conectado": False})
        self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))   # los datos se borran al desconectar
        self.assertTrue(any(u == tt.API + "/oauth/revoke/" for _m, u, _k in self.t.llamadas))

    def test_quitar_tiktok_del_grupo_borra_los_tokens(self):
        c, gid = self.listo()
        r = c.patch(f"/api/grupos/{gid}", json={"nombre": "Cine Express", "redes": ["facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))

    def test_sin_sesion_no_hay_acceso(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        for ruta in ("/api/tiktok/cuenta/estado", "/api/tiktok/cuenta/iniciar", "/api/tiktok/cuenta/creador"):
            self.assertEqual(c.get(ruta, query_string={"grupo": "x"}).status_code, 401, ruta)
        self.assertEqual(c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": "x"}, headers=ORIGEN).status_code, 401)
        self.assertEqual(c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id="x"), headers=ORIGEN).status_code, 401)
        self.assertEqual(c.post("/api/tiktok/cuenta/subir-drive", json={"grupo_id": "x", "archivo_id": "a"}, headers=ORIGEN).status_code, 401)

    def test_ya_no_existen_las_rutas_de_la_demo(self):
        sin_sesion = create_app(dict(CFG), db=self.db).test_client()
        con_sesion = self.usuario()
        for ruta in ("iniciar", "estado", "creador"):
            self.assertEqual(sin_sesion.get("/api/tiktok/oauth/" + ruta).status_code, 401, ruta)     # ya no son publicas
            self.assertEqual(con_sesion.get("/api/tiktok/oauth/" + ruta).status_code, 404, ruta)     # y con sesion tampoco existen
        for ruta in ("subir", "subir-drive", "desconectar"):
            self.assertIn(con_sesion.post("/api/tiktok/oauth/" + ruta, headers=ORIGEN).status_code, (404, 405), ruta)

    # --- publicar (Direct Post)
    def test_subir_requiere_la_cuenta_de_ese_grupo(self):
        c1, gid1 = self.listo()
        otro = c1.post("/api/grupos", json={"nombre": "Sin TikTok", "redes": ["facebook"]}, headers=ORIGEN).get_json()["grupo"]["id"]
        r = c1.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=otro, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 401)      # el grupo existe, pero no tiene TikTok conectado
        # y el grupo de otra persona tampoco se puede usar aunque tenga TikTok conectado
        c2 = self.usuario("s2", "beto@gmail.com")
        r = c2.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid1, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 401)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_publicar_directo(self):
        c, gid = self.listo()
        datos = dict(VIDEO(1000), grupo_id=gid, descripcion="Hola #tiktok", privacidad="privado", comentarios="true", duo="false",
                     stitch="false", comercial="false", portada_seg="2")
        r = c.post("/api/tiktok/cuenta/subir", data=datos, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["publish_id"], "p1")
        self.assertEqual(r.get_json()["mensaje"], "Publicado en TikTok.")
        init = [k for m, u, k in self.t.llamadas if u.endswith("/publish/video/init/")][0]
        self.assertEqual(init["json"]["source_info"], {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1})
        self.assertEqual(init["json"]["post_info"], {"title": "Hola #tiktok", "privacy_level": "SELF_ONLY", "disable_comment": False,
                                                     "disable_duet": True, "disable_stitch": True, "video_cover_timestamp_ms": 2000})
        put = [k for m, u, k in self.t.llamadas if m == "PUT"][0]
        self.assertEqual(put["headers"]["Content-Range"], "bytes 0-999/1000")
        self.assertFalse(any("/inbox/" in u for m, u, k in self.t.llamadas))  # publicacion directa, no borrador
        # TikTok exige consultar al creador antes de publicar
        urls = [u for m, u, k in self.t.llamadas]
        self.assertLess(urls.index(tt.API + "/post/publish/creator_info/query/"), urls.index(tt.API + "/post/publish/video/init/"))

    def test_contenido_comercial(self):
        c, gid = self.listo()
        c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid, privacidad="privado", comercial="true",
                                                     marca_propia="true", marca_tercero="false"), headers=ORIGEN)
        info = [k for m, u, k in self.t.llamadas if u.endswith("/publish/video/init/")][0]["json"]["post_info"]
        self.assertEqual((info["brand_organic_toggle"], info["brand_content_toggle"]), (True, False))

    def test_publicar_exige_privacidad(self):
        c, gid = self.listo()
        r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid), headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_privacidad_que_tiktok_no_permite(self):
        c, gid = self.listo()
        self.t.opciones = ["SELF_ONLY"]
        r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid, privacidad="publico"), headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_tiktok_falla_al_publicar(self):
        c, gid = self.listo()
        self.t.estado = "FAILED"
        r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertIn("file_format_check_failed", r.get_json()["error"])

    def test_error_de_tiktok_se_explica(self):
        c, gid = self.listo()
        self.t.init_ok = False
        r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(10), grupo_id=gid, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertIn("scope_not_authorized", r.get_json()["error"])

    def test_video_demasiado_grande_desde_el_equipo(self):
        c, gid = self.listo()
        with mock.patch.object(tt, "MAX_BYTES", 100):
            r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(101), grupo_id=gid, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 413)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_subir_varias_partes(self):
        c, gid = self.listo()
        total = tt.CHUNK * 2 + 123
        with mock.patch.object(tt, "MAX_BYTES", total + 1):
            r = c.post("/api/tiktok/cuenta/subir", data=dict(VIDEO(total), grupo_id=gid, privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        puts = [k["headers"]["Content-Range"] for m, u, k in self.t.llamadas if m == "PUT"]
        self.assertEqual(puts[0], "bytes 0-%d/%d" % (tt.CHUNK - 1, total))
        self.assertEqual(len(puts), 2)               # 2 partes: la ultima absorbe el resto
        self.assertTrue(puts[-1].endswith("-%d/%d" % (total - 1, total)))

    def test_datos_del_creador(self):
        c = self.usuario()
        gid = self.grupo(c)
        self.assertEqual(c.get("/api/tiktok/cuenta/creador", query_string={"grupo": gid}).status_code, 401)   # sin TikTok conectado
        self.conectar(c, gid)
        j = c.get("/api/tiktok/cuenta/creador", query_string={"grupo": gid}).get_json()
        self.assertEqual(j["privacidad"], ["privado", "amigos"])
        self.assertTrue(j["duo_bloqueado"])

    def test_renovar_token_se_guarda(self):
        c, gid = self.listo()
        self.db.run("UPDATE tiktok_oficial_cuentas SET vence = %s", (str(0.0),))                              # access token vencido
        self.assertEqual(c.get("/api/tiktok/cuenta/creador", query_string={"grupo": gid}).status_code, 200)   # renueva con el refresh token
        self.assertTrue(any(k.get("data", {}).get("grant_type") == "refresh_token" for m, u, k in self.t.llamadas))
        self.assertGreater(float(self.db.run("SELECT vence FROM tiktok_oficial_cuentas")[0]["vence"]), 1e9)

    def test_la_cuenta_sobrevive_a_un_reinicio(self):
        c, gid = self.listo()
        c2 = create_app(dict(CFG), db=self.db).test_client()      # "Redeploy": app nueva sobre la misma base; la sesion de la persona sigue
        c2.set_cookie(auth.COOKIE_SESION, c.get_cookie(auth.COOKIE_SESION).value)
        e = c2.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()
        self.assertTrue(e["conectado"])
        self.assertEqual(e["nombre"], "Cuenta Prueba")

    # --- publicar desde el Drive del grupo
    def test_subir_desde_drive(self):
        c, gid = self.listo()

        def bajar(app, grupo_id, archivo_id, carpeta):
            ruta = Path(carpeta) / "video.mp4"
            ruta.write_bytes(b"0" * 500)
            return ruta, "v.mp4"
        with mock.patch.object(tp, "_bajar", bajar):
            r = c.post("/api/tiktok/cuenta/subir-drive", json={"grupo_id": gid, "archivo_id": "abc", "privacidad": "privado"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        init = [k for m, u, k in self.t.llamadas if u.endswith("/publish/video/init/")][0]
        self.assertEqual(init["json"]["source_info"]["video_size"], 500)

    def test_subir_desde_drive_con_error_de_drive(self):
        c, gid = self.listo()

        def bajar(app, grupo_id, archivo_id, carpeta):
            raise tp.BPError("El video ya no esta en Drive.")
        with mock.patch.object(tp, "_bajar", bajar):
            r = c.post("/api/tiktok/cuenta/subir-drive", json={"grupo_id": gid, "archivo_id": "abc", "privacidad": "privado"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Drive", r.get_json()["error"])
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    # --- credenciales
    def test_usa_credenciales_de_produccion_si_estan(self):
        c = self.usuario(cfg=dict(CFG, TIKTOK_CLIENT_KEY="prodkey", TIKTOK_CLIENT_SECRET="prodsec"))
        gid = self.grupo(c)
        q = parse_qs(urlparse(c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid}).headers["Location"]).query)
        self.assertEqual(q["client_key"], ["prodkey"])
        c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})
        tok = [k for m, u, k in self.t.llamadas if u == tt.API + "/oauth/token/"][0]
        self.assertEqual((tok["data"]["client_key"], tok["data"]["client_secret"]), ("prodkey", "prodsec"))

    def test_produccion_incompleta_cae_a_sandbox(self):
        c = self.usuario(cfg=dict(CFG, TIKTOK_CLIENT_KEY="prodkey", TIKTOK_CLIENT_SECRET=""))
        gid = self.grupo(c)
        q = parse_qs(urlparse(c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid}).headers["Location"]).query)
        self.assertEqual(q["client_key"], ["sbkey"])


if __name__ == "__main__":
    unittest.main()
