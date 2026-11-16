"""Pruebas de TikTok oficial (Sandbox, solo /publicador). TikTok simulado: no toca ninguna cuenta real."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, tiktok_oficial as tt  # noqa: E402
from app.db import Database  # noqa: E402
import io  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "APP_URL": "https://dedika-app.up.railway.app", "ADMIN_EMAILS": set(),
       "REGISTRO_ABIERTO": False, "SESION_DIAS": 30, "TIKTOK_SANDBOX_CLIENT_KEY": "sbkey", "TIKTOK_SANDBOX_CLIENT_SECRET": "sbsec"}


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
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.t = TikTok()
        p = mock.patch.object(tt, "_http", self.t)
        p.start()
        self.addCleanup(p.stop)
        p2 = mock.patch.object(tt.time, "sleep")   # la consulta de estado no debe esperar de verdad
        p2.start()
        self.addCleanup(p2.stop)

    def cliente(self, cfg=None):
        return create_app(dict(cfg or CFG), db=self.db).test_client()

    def conectar(self, c):
        r = c.get("/api/tiktok/oauth/iniciar")
        q = parse_qs(urlparse(r.headers["Location"]).query)
        self.assertEqual(q["client_key"], ["sbkey"])
        self.assertEqual(q["redirect_uri"], ["https://dedika-app.up.railway.app/api/tiktok/oauth/callback"])
        self.assertEqual(q["scope"], ["user.info.basic,video.publish"])
        self.assertEqual(q["disable_auto_auth"], ["1"])
        return c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})

    def test_sin_credenciales_no_configurado(self):
        c = self.cliente(dict(CFG, TIKTOK_SANDBOX_CLIENT_KEY="", TIKTOK_SANDBOX_CLIENT_SECRET=""))
        self.assertIn("tiktok=no_configurado", c.get("/api/tiktok/oauth/iniciar").headers["Location"])
        self.assertFalse(c.get("/api/tiktok/oauth/estado").get_json()["configurado"])

    def test_login_y_estado(self):
        c = self.cliente()
        r = self.conectar(c)
        self.assertEqual(r.headers["Location"], "/publicador?tiktok=ok")
        e = c.get("/api/tiktok/oauth/estado").get_json()
        self.assertTrue(e["conectado"])
        self.assertEqual(e["nombre"], "Cuenta Prueba")
        self.assertNotIn("AT", json.dumps(e))  # los tokens nunca salen del servidor

    def test_state_invalido_o_robado(self):
        c = self.cliente()
        r = c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": "falso"})
        self.assertIn("estado_invalido", r.headers["Location"])
        self.assertFalse(c.get("/api/tiktok/oauth/estado").get_json()["conectado"])
        # state valido pero desde otro navegador (sin la cookie del nonce)
        q = parse_qs(urlparse(self.cliente().get("/api/tiktok/oauth/iniciar").headers["Location"]).query)
        r = self.cliente().get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})
        self.assertIn("estado_invalido", r.headers["Location"])

    def test_subir_requiere_login(self):
        r = self.cliente().post("/api/tiktok/oauth/subir", data={"video": (io.BytesIO(b"x"), "v.mp4")}, headers=ORIGEN)
        self.assertEqual(r.status_code, 401)

    def test_publicar_directo(self):
        c = self.cliente()
        self.conectar(c)
        datos = dict(VIDEO(1000), descripcion="Hola #tiktok", privacidad="privado", comentarios="true", duo="false", stitch="false",
                     comercial="false", portada_seg="2")
        r = c.post("/api/tiktok/oauth/subir", data=datos, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["publish_id"], "p1")
        self.assertIn("Publicado", r.get_json()["mensaje"])
        init = [k for m, u, k in self.t.llamadas if u.endswith("/publish/video/init/")][0]
        self.assertEqual(init["json"]["source_info"], {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1})
        self.assertEqual(init["json"]["post_info"], {"title": "Hola #tiktok", "privacy_level": "SELF_ONLY", "disable_comment": False,
                                                     "disable_duet": True, "disable_stitch": True, "video_cover_timestamp_ms": 2000})
        put = [k for m, u, k in self.t.llamadas if m == "PUT"][0]
        self.assertEqual(put["headers"]["Content-Range"], "bytes 0-999/1000")
        self.assertFalse(any("/inbox/" in u for m, u, k in self.t.llamadas))  # ya no es borrador
        # TikTok exige consultar al creador antes de publicar
        urls = [u for m, u, k in self.t.llamadas]
        self.assertLess(urls.index(tt.API + "/post/publish/creator_info/query/"), urls.index(tt.API + "/post/publish/video/init/"))

    def test_contenido_comercial(self):
        c = self.cliente()
        self.conectar(c)
        c.post("/api/tiktok/oauth/subir", data=dict(VIDEO(10), privacidad="privado", comercial="true", marca_propia="true", marca_tercero="false"),
               headers=ORIGEN)
        info = [k for m, u, k in self.t.llamadas if u.endswith("/publish/video/init/")][0]["json"]["post_info"]
        self.assertEqual((info["brand_organic_toggle"], info["brand_content_toggle"]), (True, False))

    def test_publicar_exige_privacidad(self):
        c = self.cliente()
        self.conectar(c)
        r = c.post("/api/tiktok/oauth/subir", data=VIDEO(10), headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_privacidad_que_tiktok_no_permite(self):
        c = self.cliente()
        self.conectar(c)
        self.t.opciones = ["SELF_ONLY"]
        r = c.post("/api/tiktok/oauth/subir", data=dict(VIDEO(10), privacidad="publico"), headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any("/video/init/" in u for m, u, k in self.t.llamadas))

    def test_tiktok_falla_al_publicar(self):
        c = self.cliente()
        self.conectar(c)
        self.t.estado = "FAILED"
        r = c.post("/api/tiktok/oauth/subir", data=dict(VIDEO(10), privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertIn("file_format_check_failed", r.get_json()["error"])

    def test_datos_del_creador(self):
        c = self.cliente()
        self.assertEqual(c.get("/api/tiktok/oauth/creador").status_code, 401)
        self.conectar(c)
        j = c.get("/api/tiktok/oauth/creador").get_json()
        self.assertEqual(j["privacidad"], ["privado", "amigos"])
        self.assertTrue(j["duo_bloqueado"])

    def test_subir_varias_partes(self):
        c = self.cliente()
        self.conectar(c)
        total = tt.CHUNK * 2 + 123
        with mock.patch.object(tt, "MAX_BYTES", total + 1):
            r = c.post("/api/tiktok/oauth/subir", data=dict(VIDEO(total), privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        puts = [k["headers"]["Content-Range"] for m, u, k in self.t.llamadas if m == "PUT"]
        self.assertEqual(puts[0], "bytes 0-%d/%d" % (tt.CHUNK - 1, total))
        self.assertEqual(len(puts), 2)               # 2 partes: la ultima absorbe el resto
        self.assertTrue(puts[-1].endswith("-%d/%d" % (total - 1, total)))

    def test_error_de_tiktok_se_explica(self):
        c = self.cliente()
        self.conectar(c)
        self.t.init_ok = False
        r = c.post("/api/tiktok/oauth/subir", data=dict(VIDEO(10), privacidad="privado"), headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertIn("scope_not_authorized", r.get_json()["error"])

    def test_desconectar(self):
        c = self.cliente()
        self.conectar(c)
        c.post("/api/tiktok/oauth/desconectar", headers=ORIGEN)
        self.assertFalse(c.get("/api/tiktok/oauth/estado").get_json()["conectado"])
        self.assertEqual(self.db.run("SELECT * FROM tiktok_oficial_sesiones"), [])   # los datos se borran al desconectar
        self.assertTrue(any(u == tt.API + "/oauth/revoke/" for m, u, k in self.t.llamadas))

    def test_la_sesion_sobrevive_a_un_reinicio(self):
        c = self.cliente()
        self.conectar(c)
        # "Redeploy": una app nueva sobre la misma base de datos. El navegador conserva su cookie.
        c2 = self.cliente()
        c2.set_cookie(tt.COOKIE_SESION, c.get_cookie(tt.COOKIE_SESION, path="/api/tiktok/oauth").value, path="/api/tiktok/oauth")
        e = c2.get("/api/tiktok/oauth/estado").get_json()
        self.assertTrue(e["conectado"])
        self.assertEqual(e["nombre"], "Cuenta Prueba")

    def test_tokens_cifrados_y_cookie_no_guardada(self):
        c = self.cliente()
        self.conectar(c)
        cookie = c.get_cookie(tt.COOKIE_SESION, path="/api/tiktok/oauth").value
        filas = self.db.run("SELECT * FROM tiktok_oficial_sesiones")
        self.assertEqual(len(filas), 1)
        volcado = json.dumps(filas[0])
        for secreto in ("AT", "RT", cookie):      # ni los tokens ni la cookie aparecen en claro
            self.assertNotIn('"%s"' % secreto, volcado)
            self.assertNotEqual(filas[0]["access_enc"], secreto)
        self.assertNotEqual(filas[0]["sid_hash"], cookie)

    def test_renovar_token_se_guarda(self):
        c = self.cliente()
        self.conectar(c)
        self.db.run("UPDATE tiktok_oficial_sesiones SET vence = %s", (str(0.0),))     # access token vencido
        self.assertEqual(c.get("/api/tiktok/oauth/creador").status_code, 200)         # renueva con el refresh token
        self.assertTrue(any(k.get("data", {}).get("grant_type") == "refresh_token" for m, u, k in self.t.llamadas))
        self.assertGreater(float(self.db.run("SELECT vence FROM tiktok_oficial_sesiones")[0]["vence"]), 1e9)

    def test_sesion_vencida_se_ignora(self):
        c = self.cliente()
        self.conectar(c)
        self.db.run("UPDATE tiktok_oficial_sesiones SET creada = %s", ("2000-01-01T00:00:00Z",))
        self.assertFalse(c.get("/api/tiktok/oauth/estado").get_json()["conectado"])

    def test_usa_credenciales_de_produccion_si_estan(self):
        c = self.cliente(dict(CFG, TIKTOK_CLIENT_KEY="prodkey", TIKTOK_CLIENT_SECRET="prodsec"))
        q = parse_qs(urlparse(c.get("/api/tiktok/oauth/iniciar").headers["Location"]).query)
        self.assertEqual(q["client_key"], ["prodkey"])
        c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})
        tok = [k for m, u, k in self.t.llamadas if u == tt.API + "/oauth/token/"][0]
        self.assertEqual((tok["data"]["client_key"], tok["data"]["client_secret"]), ("prodkey", "prodsec"))

    def test_produccion_incompleta_cae_a_sandbox(self):
        c = self.cliente(dict(CFG, TIKTOK_CLIENT_KEY="prodkey", TIKTOK_CLIENT_SECRET=""))
        q = parse_qs(urlparse(c.get("/api/tiktok/oauth/iniciar").headers["Location"]).query)
        self.assertEqual(q["client_key"], ["sbkey"])


if __name__ == "__main__":
    unittest.main()


class PruebasTikTokPorGrupo(unittest.TestCase):
    """TikTok oficial ligado a un grupo de la app real (/cuenta): solo el dueno lo conecta, ve y desconecta."""
    CFG_APP = dict(CFG, GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="sec", REGISTRO_ABIERTO=True)

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.t = TikTok()
        for p in (mock.patch.object(tt, "_http", self.t), mock.patch.object(tt.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def usuario(self, sub="s1", email="ana@gmail.com"):
        from urllib.parse import parse_qs as pq
        from app import auth
        c = create_app(dict(self.CFG_APP), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = pq(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c):
        return c.post("/api/grupos", json={"nombre": "Cine Express", "redes": ["tiktok"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def conectar_grupo(self, c, gid):
        r = c.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid})
        q = parse_qs(urlparse(r.headers["Location"]).query)
        return c.get("/api/tiktok/oauth/callback", query_string={"code": "c", "state": q["state"][0]})

    def test_conecta_y_guarda_cifrado_por_grupo(self):
        c = self.usuario()
        gid = self.grupo(c)
        r = self.conectar_grupo(c, gid)
        self.assertIn("/cuenta?tiktok=ok", r.headers["Location"])
        fila = self.db.uno("SELECT * FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,))
        self.assertTrue(fila)
        self.assertNotIn("AT", [fila["access_enc"]])
        self.assertNotIn("RT", [fila["refresh_enc"]])
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_oficial_sesiones"))   # no crea sesion de navegador
        e = c.get("/api/tiktok/cuenta/estado", query_string={"grupo": gid}).get_json()
        self.assertTrue(e["conectado"])
        self.assertEqual(e["nombre"], "Cuenta Prueba")
        self.assertNotIn("access", json.dumps(e))

    def test_otro_usuario_no_puede_conectar_ni_ver(self):
        c1 = self.usuario()
        gid = self.grupo(c1)
        c2 = self.usuario("s2", "beto@gmail.com")
        r = c2.get("/api/tiktok/cuenta/iniciar", query_string={"grupo": gid})
        self.assertIn("tiktok=grupo_invalido", r.headers["Location"])
        self.conectar_grupo(c1, gid)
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
        c = self.usuario()
        gid = self.grupo(c)
        self.conectar_grupo(c, gid)
        r = c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": gid}, headers=ORIGEN)
        self.assertEqual(r.get_json(), {"conectado": False})
        self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))
        self.assertTrue(any(u == tt.API + "/oauth/revoke/" for _m, u, _k in self.t.llamadas))

    def test_quitar_tiktok_del_grupo_borra_los_tokens(self):
        c = self.usuario()
        gid = self.grupo(c)
        self.conectar_grupo(c, gid)
        r = c.patch(f"/api/grupos/{gid}", json={"nombre": "Cine Express", "redes": ["facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,)))

    def test_sin_sesion_no_hay_acceso(self):
        c = create_app(dict(self.CFG_APP), db=self.db).test_client()
        self.assertEqual(c.get("/api/tiktok/cuenta/estado", query_string={"grupo": "x"}).status_code, 401)
        self.assertEqual(c.post("/api/tiktok/cuenta/desconectar", json={"grupo_id": "x"}, headers=ORIGEN).status_code, 401)
