"""Pruebas del inicio de sesion con Google. Base temporal y Google simulado: no toca nada real.
Correr:  python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, create_app  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}


def info(sub, email, name="Persona", verificado=True):
    return {"sub": sub, "email": email, "name": name, "picture": "https://lh3.googleusercontent.com/x", "email_verified": verificado}


class PruebasAuth(unittest.TestCase):
    def cliente(self, db, **extra):
        cfg = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
               "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
        cfg.update(extra)
        return create_app(cfg, db=db).test_client()

    def crear(self, **extra):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        return self.cliente(self.db, **extra)

    def crear_misma_db(self, **extra):
        return self.cliente(self.db, **extra)

    def entrar(self, c, datos):
        """Hace el viaje completo: start -> (Google) -> callback. Devuelve la respuesta del callback."""
        r = c.get("/api/auth/google/start")
        self.assertEqual(r.status_code, 302)
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            return c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})

    def test_start_apunta_a_google_y_pide_lo_minimo(self):
        c = self.crear()
        r = c.get("/api/auth/google/start")
        url = urlparse(r.headers["Location"])
        q = parse_qs(url.query)
        self.assertEqual(url.netloc, "accounts.google.com")
        self.assertEqual(q["scope"], ["openid email profile"])
        self.assertEqual(q["redirect_uri"], ["http://localhost/api/auth/google/callback"])
        self.assertIn("dk_oauth=", r.headers.get("Set-Cookie", ""))

    def test_sin_credenciales_de_google_avisa(self):
        c = self.crear(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
        self.assertIn("error=google_no_configurado", c.get("/api/auth/google/start").headers["Location"])
        j = c.get("/api/config").get_json()
        self.assertFalse(j["google_listo"])
        self.assertEqual(j["faltan"], ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"])

    def _viaje(self, c, volver, datos, **extra_callback):
        r = c.get("/api/auth/google/start", query_string={"volver": volver} if volver else {})
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            return c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state, **extra_callback})

    def test_login_siempre_regresa_a_la_app_aunque_pidan_otra_ruta(self):
        c = self.crear()
        r = self._viaje(c, "/publicador", info("s1", "ana@gmail.com"))      # la demo ya no existe: ese valor no cambia nada
        self.assertEqual(r.headers["Location"], "/cuenta")
        self.assertEqual(c.get("/api/auth/me").get_json()["usuario"]["email"], "ana@gmail.com")

    def test_el_destino_nunca_lo_manda_el_cliente(self):
        self.crear()
        for malo in ("https://malo.example/", "//malo.example", "/otra-ruta", "/publicador/../x"):
            self.assertEqual(self._viaje(self.crear_misma_db(), malo, info("s9", "x@gmail.com")).headers["Location"], "/cuenta")

    def test_error_regresa_a_la_app(self):
        c = self.crear(REGISTRO_ABIERTO=False, ADMIN_EMAILS={"jefe@gmail.com"})
        r = self._viaje(c, "/publicador", info("s2", "otro@gmail.com"))
        self.assertTrue(r.headers["Location"].startswith("/cuenta?error=sin_acceso"))

    def test_registro_abierto_crea_miembros_nuevos(self):
        c = self.crear(REGISTRO_ABIERTO=True, ADMIN_EMAILS={"jefe@gmail.com"})
        self.entrar(c, info("s3", "creador@gmail.com", "Creador"))
        self.assertEqual(c.get("/api/auth/me").get_json()["usuario"]["rol"], "miembro")

    def test_primera_entrada_crea_cuenta_admin_y_sesion(self):
        c = self.crear()
        r = self.entrar(c, info("s1", "Ana@Gmail.com", "Ana"))
        self.assertEqual(r.headers["Location"], "/cuenta")
        self.assertIn("HttpOnly", r.headers.get_all("Set-Cookie")[0] + r.headers.get_all("Set-Cookie")[-1])
        me = c.get("/api/auth/me").get_json()["usuario"]
        self.assertEqual((me["email"], me["rol"], me["nombre"]), ("ana@gmail.com", "admin", "Ana"))

    def test_segundo_usuario_es_miembro_y_la_sesion_se_guarda_con_huella(self):
        c = self.crear()
        self.entrar(c, info("s1", "ana@gmail.com"))
        c2 = self.crear_misma_db()
        self.entrar(c2, info("s2", "beto@gmail.com", "Beto"))
        self.assertEqual(c2.get("/api/auth/me").get_json()["usuario"]["rol"], "miembro")
        for fila in self.db.run("SELECT token_hash FROM sesiones"):
            self.assertEqual(len(fila["token_hash"]), 64)  # SHA-256, nunca el token

    def test_admin_emails_manda_sobre_el_orden(self):
        c = self.crear(ADMIN_EMAILS={"jefe@gmail.com"})
        self.entrar(c, info("s1", "otro@gmail.com"))  # el primero en entrar NO es admin si hay lista
        self.assertEqual(c.get("/api/auth/me").get_json()["usuario"]["rol"], "miembro")
        c2 = self.crear_misma_db(ADMIN_EMAILS={"jefe@gmail.com"})
        self.entrar(c2, info("s2", "jefe@gmail.com"))
        self.assertEqual(c2.get("/api/auth/me").get_json()["usuario"]["rol"], "admin")

    def test_registro_cerrado_solo_deja_a_los_admins(self):
        c = self.crear(REGISTRO_ABIERTO=False, ADMIN_EMAILS={"jefe@gmail.com"})
        r = self.entrar(c, info("s1", "intruso@gmail.com", name="Intruso"))
        self.assertIn("error=sin_acceso", r.headers["Location"])
        self.assertIn("correo=intruso%40gmail.com", r.headers["Location"])
        self.assertEqual(self.db.run("SELECT email, nombre FROM solicitudes_acceso"), [{"email": "intruso@gmail.com", "nombre": "Intruso"}])
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])
        self.assertEqual(self.entrar(c, info("s2", "jefe@gmail.com")).headers["Location"], "/cuenta")

    def test_correo_no_verificado_y_bloqueado(self):
        c = self.crear()
        self.assertIn("correo_no_verificado", self.entrar(c, info("s1", "a@gmail.com", verificado=False)).headers["Location"])
        self.entrar(c, info("s2", "b@gmail.com"))
        self.db.run("UPDATE usuarios SET estado = 'bloqueado' WHERE email = %s", ("b@gmail.com",))
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])  # bloqueado: la sesion deja de valer
        self.assertIn("error=bloqueado", self.entrar(c, info("s2", "b@gmail.com")).headers["Location"])

    def test_state_falso_o_ajeno_se_rechaza(self):
        c = self.crear()
        self.assertIn("estado_invalido", c.get("/api/auth/google/callback", query_string={"code": "x", "state": "basura"}).headers["Location"])
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        otro = self.crear_misma_db()  # otro navegador, sin la cookie de este inicio
        self.assertIn("estado_invalido", otro.get("/api/auth/google/callback", query_string={"code": "x", "state": state}).headers["Location"])

    def test_google_que_falla_no_deja_pasar(self):
        c = self.crear()
        state = parse_qs(urlparse(c.get("/api/auth/google/start").headers["Location"]).query)["state"][0]
        with mock.patch.object(auth, "_intercambiar_codigo", side_effect=RuntimeError("no")):
            r = c.get("/api/auth/google/callback", query_string={"code": "x", "state": state})
        self.assertIn("google_fallo", r.headers["Location"])

    def test_api_exige_sesion_y_salir_la_cierra(self):
        c = self.crear()
        self.assertEqual(c.get("/api/lo-que-sea").status_code, 401)
        self.entrar(c, info("s1", "a@gmail.com"))
        self.assertEqual(c.get("/api/lo-que-sea").status_code, 404)  # con sesion: la ruta no existe, ya no es 401
        self.assertEqual(c.post("/api/auth/logout").status_code, 403)  # sin Origin de la misma pagina
        self.assertEqual(c.post("/api/auth/logout", headers=ORIGEN).status_code, 200)
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])
        self.assertEqual(self.db.run("SELECT COUNT(*) AS n FROM sesiones")[0]["n"], 0)

    def test_origen_ajeno_no_puede_escribir(self):
        c = self.crear()
        self.assertEqual(c.post("/api/auth/logout", headers={"Origin": "https://malo.com"}).status_code, 403)

    def test_sesion_vencida_no_vale(self):
        c = self.crear()
        self.entrar(c, info("s1", "a@gmail.com"))
        self.db.run("UPDATE sesiones SET vence = '2000-01-01T00:00:00Z'")
        self.assertIsNone(c.get("/api/auth/me").get_json()["usuario"])

    def test_arranque_sin_variables_falla_claro(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "", "SECRET_KEY": ""}):
            with self.assertRaises(RuntimeError) as cm:
                create_app()
        self.assertIn("DATABASE_URL", str(cm.exception))
        self.assertIn("SECRET_KEY", str(cm.exception))

    def test_healthz_y_ruta_desconocida_de_api(self):
        c = self.crear()
        self.assertEqual(c.get("/healthz").get_json(), {"ok": True})
        self.assertIn("frame-ancestors 'none'", c.get("/healthz").headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()

