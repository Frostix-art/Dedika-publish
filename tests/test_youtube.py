"""Pruebas de YouTube por grupo. Base temporal y Google simulado: no toca ningun canal real."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, cifrado, contexto, create_app, youtube  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
SC = youtube.SCOPES
CANAL = {"canal_id": "UC111", "titulo": "Cine Express", "usuario": "@cineexpress"}


class Resp:
    def __init__(self, estado=200, datos=None):
        self.status_code, self._d = estado, datos
        self.text = json.dumps(datos) if datos is not None else ""
        self.content = self.text.encode()

    def json(self):
        return self._d


class Google:
    """YouTube de mentira: renueva tokens, revoca y devuelve el canal."""

    def __init__(self):
        self.revocado, self.revocados, self.canal_items = False, [], [{"id": "UC111", "snippet": {"title": "Cine Express", "customUrl": "@cineexpress"}}]

    def __call__(self, metodo, url, **kw):
        if url == youtube.TOKEN_URL:
            if self.revocado:
                return Resp(400, {"error": "invalid_grant"})
            return Resp(200, {"access_token": "AT", "expires_in": 3600})
        if url == youtube.REVOKE_URL:
            self.revocados.append(kw["data"]["token"])
            return Resp(200, {})
        if (kw.get("headers") or {}).get("Authorization") != "Bearer AT":
            return Resp(401, {"error": {"errors": [{"reason": "authError"}]}})
        if url == youtube.API + "/channels":
            return Resp(200, {"items": self.canal_items})
        raise AssertionError(f"ruta no simulada: {metodo} {url}")


class PruebasYoutube(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.g = Google()
        youtube._tokens.clear()
        p = mock.patch.object(youtube, "_http", self.g)
        p.start()
        self.addCleanup(p.stop)

    def cliente(self, sub="s1", email="ana@gmail.com", cfg=None):
        c = create_app(dict(cfg or CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Uno"):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": ["youtube"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def conectar(self, c, gid, canal=CANAL, scope=SC, refresh="RT-secreto"):
        r = c.get(f"/api/youtube/conectar/{gid}")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        tok = {"access_token": "AT", "refresh_token": refresh, "scope": scope}
        with mock.patch.object(youtube, "_canjear", return_value=tok), \
             mock.patch.object(youtube, "_leer_canal", return_value=canal):
            return c.get("/api/youtube/oauth/callback", query_string={"code": "c", "state": state})

    def listo(self, **kw):
        c = self.cliente(**kw)
        gid = self.grupo(c)
        self.conectar(c, gid)
        return c, gid

    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/youtube/cuentas").status_code, 401)

    def test_sin_youtube_al_inicio(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(c.get("/api/youtube/cuentas").get_json()["cuentas"], [{"conectado": False, "grupo_id": gid}])

    def test_la_url_pide_los_permisos_y_acceso_offline(self):
        c = self.cliente()
        gid = self.grupo(c)
        q = parse_qs(urlparse(c.get(f"/api/youtube/conectar/{gid}").headers["Location"]).query)
        self.assertEqual(q["scope"][0], SC)
        self.assertEqual(q["access_type"][0], "offline")
        self.assertTrue(q["redirect_uri"][0].endswith("/api/youtube/oauth/callback"))
        self.assertEqual(q["client_id"][0], "cid")

    def test_usa_el_cliente_propio_de_youtube_si_esta_puesto(self):
        c = self.cliente(cfg=dict(CFG, YOUTUBE_CLIENT_ID="yt-id", YOUTUBE_CLIENT_SECRET="yt-sec"))
        gid = self.grupo(c)
        q = parse_qs(urlparse(c.get(f"/api/youtube/conectar/{gid}").headers["Location"]).query)
        self.assertEqual(q["client_id"][0], "yt-id")

    def test_conectar_guarda_cifrado_y_no_devuelve_secretos(self):
        c = self.cliente()
        gid = self.grupo(c)
        r = self.conectar(c, gid)
        self.assertTrue(r.headers["Location"].startswith("/cuenta?youtube=ok&grupo=" + gid))
        fila = self.db.uno("SELECT * FROM youtube_cuentas")
        self.assertEqual((fila["canal_id"], fila["titulo"]), ("UC111", "Cine Express"))
        self.assertNotIn("RT-secreto", fila["refresh_enc"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["refresh_enc"]), "RT-secreto")
        txt = c.get("/api/youtube/cuentas").get_data(as_text=True)
        self.assertNotIn("RT-secreto", txt)
        self.assertNotIn("refresh_enc", txt)
        self.assertEqual(c.get("/api/youtube/cuentas").get_json()["cuentas"][0]["titulo"], "Cine Express")

    def test_reconectar_no_duplica(self):
        c, gid = self.listo()
        self.conectar(c, gid)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_cuentas")["n"], 1)

    def test_estado_falso_o_cancelado(self):
        c = self.cliente()
        self.grupo(c)
        self.assertIn("estado_invalido", c.get("/api/youtube/oauth/callback", query_string={"code": "c", "state": "falso"}).headers["Location"])
        self.assertIn("cancelado", c.get("/api/youtube/oauth/callback", query_string={"error": "access_denied"}).headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas"))

    def test_sin_permisos_o_sin_offline(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertIn("faltan_permisos", self.conectar(c, gid, scope=youtube.SCOPE_LEER).headers["Location"])
        self.assertIn("sin_permiso_offline", self.conectar(c, gid, refresh=None).headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas"))

    def test_un_canal_no_sirve_a_dos_grupos(self):
        c, _ = self.listo()
        g2 = self.grupo(c, "Dos")
        self.assertIn("canal_repetido", self.conectar(c, g2).headers["Location"])
        otro = dict(CANAL, canal_id="UC222", titulo="Otro")
        self.assertTrue(self.conectar(c, g2, canal=otro).headers["Location"].startswith("/cuenta?youtube=ok"))

    def test_un_canal_tampoco_sirve_a_dos_usuarios(self):
        self.listo()
        c2 = self.cliente(sub="s2", email="bea@gmail.com")
        g2 = self.grupo(c2, "Otro")
        self.assertIn("canal_otro_usuario", self.conectar(c2, g2).headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas WHERE grupo_id = %s", (g2,)))

    def test_cuenta_sin_canal(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.g.canal_items = []
        r = c.get(f"/api/youtube/conectar/{gid}")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        with mock.patch.object(youtube, "_canjear", return_value={"access_token": "AT", "refresh_token": "R", "scope": SC}):
            r = c.get("/api/youtube/oauth/callback", query_string={"code": "c", "state": state})
        self.assertIn("sin_canal", r.headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas"))

    def test_no_se_conecta_el_grupo_de_otro(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        gid = self.grupo(a)
        self.assertIn("grupo_no_existe", b.get(f"/api/youtube/conectar/{gid}").headers["Location"])
        self.assertEqual(b.get(f"/api/youtube/cuentas/{gid}/estado").status_code, 404)

    def test_desconectar_revoca(self):
        c, gid = self.listo()
        r = c.delete(f"/api/youtube/cuentas/{gid}", headers=ORIGEN)
        self.assertFalse(r.get_json()["cuenta"]["conectado"])
        self.assertEqual(self.g.revocados, ["RT-secreto"])
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas"))
        self.assertEqual(c.get(f"/api/youtube/cuentas/{gid}/estado").status_code, 409)

    def test_probar_ok_y_reautorizar(self):
        c, gid = self.listo()
        r = c.get(f"/api/youtube/cuentas/{gid}/estado")
        self.assertEqual((r.status_code, r.get_json()["estado"]), (200, "conectado"))
        youtube._tokens.clear()
        self.g.revocado = True
        r = c.get(f"/api/youtube/cuentas/{gid}/estado")
        self.assertEqual(r.get_json()["estado"], "reautorizar")
        self.assertEqual(self.db.uno("SELECT estado FROM youtube_cuentas")["estado"], "reautorizar")

    def test_probar_detecta_otro_canal(self):
        c, gid = self.listo()
        self.g.canal_items = [{"id": "UC999", "snippet": {"title": "Otro"}}]
        self.assertEqual(c.get(f"/api/youtube/cuentas/{gid}/estado").get_json()["estado"], "reautorizar")

    def test_si_el_grupo_deja_de_usar_youtube_se_olvida_el_canal(self):
        c, gid = self.listo()
        c.patch(f"/api/grupos/{gid}", json={"redes": ["facebook"]}, headers=ORIGEN)
        self.assertIsNone(self.db.uno("SELECT * FROM youtube_cuentas"))

    def test_gemini_ve_youtube_como_conectable_sin_tokens(self):
        c, gid = self.listo()
        ctx = contexto.construir(self.db, self.db.uno("SELECT id FROM usuarios")["id"])
        red = next(r for r in ctx["grupos"][0]["redes"] if r["red"] == "youtube")
        self.assertEqual((red["estado"], red["cuenta"], red["conectable"]), ("conectada", "Cine Express", True))
        self.assertNotIn("RT-secreto", contexto.texto_para(self.db, self.db.uno("SELECT id FROM usuarios")["id"]))


if __name__ == "__main__":
    unittest.main()
