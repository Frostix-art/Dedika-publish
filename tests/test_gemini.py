"""Pruebas de Gemini (conversaciones), ElevenLabs (clave y voz activa) y voz. Todo simulado: no toca nada real."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import ajustes, auth, cifrado, create_app, gemini, voz  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
CLAVE = "AIzaSyEJEMPLO-clave-de-prueba-1234"
CLAVE_EL = "sk_ejemplo_elevenlabs_5678"


class Respuesta:
    def __init__(self, status=200, contenido=b"", json_=None):
        self.status_code, self.content, self._json = status, contenido, json_
        self.ok = status < 400
        self.text = ""

    def json(self):
        return self._json


class PruebasGemini(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def cliente(self, sub="s1", email="ana@gmail.com"):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def con_gemini(self, c):
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE}, headers=ORIGEN)

    def con_voz(self, c):
        with mock.patch.object(ajustes, "_probar_clave_elevenlabs", return_value=None):
            return c.put("/api/ajustes/elevenlabs", json={"clave": CLAVE_EL}, headers=ORIGEN)

    def nueva(self, c):
        return c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]

    # ------------------------------------------------------------------ conversaciones
    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/gemini/conversaciones").status_code, 401)
        self.assertEqual(c.post("/api/voz/tts", json={"texto": "hola"}, headers=ORIGEN).status_code, 401)

    def test_modelo_fijo_y_estado(self):
        c = self.cliente()
        self.assertEqual(gemini.MODELO, "gemini-3.1-flash-lite")
        self.assertEqual(c.get("/api/gemini/estado").get_json(), {"modelo": gemini.MODELO, "configurada": False})
        self.con_gemini(c)
        self.assertTrue(c.get("/api/gemini/estado").get_json()["configurada"])

    def test_sin_clave_no_responde(self):
        c = self.cliente()
        conv = self.nueva(c)
        r = c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "hola"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["codigo"], "sin_clave")

    def test_conversar_guarda_historial_y_titulo(self):
        c = self.cliente()
        self.con_gemini(c)
        conv = self.nueva(c)
        with mock.patch.object(gemini, "_llamar_gemini", return_value=("Hola, ¿en qué te ayudo?", None)) as llamada:
            r = c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "Hola Gemini"}, headers=ORIGEN)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(llamada.call_args[0][0], CLAVE)  # usa la clave del usuario, descifrada
            self.assertEqual([m["rol"] for m in r.get_json()["mensajes"]], ["user", "model"])
            c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "Gracias"}, headers=ORIGEN)
            historial = llamada.call_args[0][1]
            self.assertEqual([m["texto"] for m in historial], ["Hola Gemini", "Hola, ¿en qué te ayudo?", "Gracias"])
        lista = c.get("/api/gemini/conversaciones").get_json()["conversaciones"]
        self.assertEqual(lista[0]["titulo"], "Hola Gemini")  # el titulo sale del primer mensaje y no cambia
        leida = c.get(f"/api/gemini/conversaciones/{conv['id']}").get_json()
        self.assertEqual([m["rol"] for m in leida["mensajes"]], ["user", "model", "user", "model"])

    def test_si_gemini_falla_no_se_guarda_nada(self):
        c = self.cliente()
        self.con_gemini(c)
        conv = self.nueva(c)
        with mock.patch.object(gemini, "_llamar_gemini", return_value=(None, "Se acabó el cupo de Gemini")):
            r = c.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "hola"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertEqual(c.get(f"/api/gemini/conversaciones/{conv['id']}").get_json()["mensajes"], [])

    def test_mensaje_vacio_o_enorme(self):
        c = self.cliente()
        self.con_gemini(c)
        conv = self.nueva(c)
        url = f"/api/gemini/conversaciones/{conv['id']}/mensajes"
        self.assertEqual(c.post(url, json={"texto": "   "}, headers=ORIGEN).status_code, 400)
        self.assertEqual(c.post(url, json={"texto": "a" * (gemini.MAX_TEXTO + 1)}, headers=ORIGEN).status_code, 400)

    def test_borrar_y_aislamiento_entre_usuarios(self):
        a, b = self.cliente("s1", "ana@gmail.com"), self.cliente("s2", "beto@gmail.com")
        self.con_gemini(a)
        conv = self.nueva(a)
        with mock.patch.object(gemini, "_llamar_gemini", return_value=("ok", None)):
            a.post(f"/api/gemini/conversaciones/{conv['id']}/mensajes", json={"texto": "hola"}, headers=ORIGEN)
        self.assertEqual(b.get(f"/api/gemini/conversaciones/{conv['id']}").status_code, 404)
        self.assertEqual(b.delete(f"/api/gemini/conversaciones/{conv['id']}", headers=ORIGEN).status_code, 404)
        self.assertEqual(b.get("/api/gemini/conversaciones").get_json()["conversaciones"], [])
        self.assertEqual(a.delete(f"/api/gemini/conversaciones/{conv['id']}", headers=ORIGEN).status_code, 200)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM mensajes")["n"], 0)

    # ------------------------------------------------------------------ ElevenLabs y voz activa
    def test_elevenlabs_se_guarda_cifrada_y_no_se_devuelve(self):
        c = self.cliente()
        r = self.con_voz(c)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["elevenlabs"], {"configurada": True, "ultimos4": CLAVE_EL[-4:], "activa": True})
        self.assertNotIn(CLAVE_EL, r.get_data(as_text=True))
        fila = self.db.uno("SELECT * FROM claves WHERE servicio = 'elevenlabs'")
        self.assertNotIn(CLAVE_EL, fila["valor_enc"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["valor_enc"]), CLAVE_EL)

    def test_elevenlabs_rechazada_no_se_guarda(self):
        c = self.cliente()
        with mock.patch.object(ajustes, "_probar_clave_elevenlabs", return_value="ElevenLabs no aceptó esa API key."):
            r = c.put("/api/ajustes/elevenlabs", json={"clave": CLAVE_EL}, headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertIsNone(self.db.uno("SELECT * FROM claves"))

    def test_ajustes_trae_las_dos_claves(self):
        c = self.cliente()
        j = c.get("/api/ajustes").get_json()
        self.assertEqual(j["gemini"], {"configurada": False, "ultimos4": None})
        self.assertEqual(j["elevenlabs"], {"configurada": False, "ultimos4": None, "activa": True})

    def test_activar_y_desactivar_voz(self):
        c = self.cliente()
        self.con_voz(c)
        self.assertTrue(c.get("/api/voz/estado").get_json()["disponible"])
        r = c.put("/api/ajustes/voz", json={"activa": False}, headers=ORIGEN)
        self.assertFalse(r.get_json()["elevenlabs"]["activa"])
        self.assertTrue(r.get_json()["elevenlabs"]["configurada"])  # la clave sigue guardada
        self.assertFalse(c.get("/api/voz/estado").get_json()["disponible"])
        c.put("/api/ajustes/voz", json={"activa": True}, headers=ORIGEN)
        self.assertTrue(c.get("/api/voz/estado").get_json()["disponible"])
        self.assertEqual(c.put("/api/ajustes/voz", json={"activa": "si"}, headers=ORIGEN).status_code, 400)

    def test_quitar_elevenlabs(self):
        c = self.cliente()
        self.con_voz(c)
        r = c.delete("/api/ajustes/elevenlabs", headers=ORIGEN)
        self.assertFalse(r.get_json()["elevenlabs"]["configurada"])
        self.assertFalse(c.get("/api/voz/estado").get_json()["disponible"])

    def test_voz_no_disponible_sin_clave_o_apagada(self):
        c = self.cliente()
        self.assertEqual(c.post("/api/voz/tts", json={"texto": "hola"}, headers=ORIGEN).status_code, 409)
        self.con_voz(c)
        c.put("/api/ajustes/voz", json={"activa": False}, headers=ORIGEN)
        self.assertEqual(c.post("/api/voz/tts", json={"texto": "hola"}, headers=ORIGEN).status_code, 409)

    def test_tts_usa_la_clave_del_usuario(self):
        c = self.cliente()
        self.con_voz(c)
        with mock.patch.object(voz.requests, "post", return_value=Respuesta(200, b"MP3")) as post:
            r = c.post("/api/voz/tts", json={"texto": "**Hola** [enlace](http://x.com) mundo"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, b"MP3")
        self.assertEqual(post.call_args.kwargs["headers"]["xi-api-key"], CLAVE_EL)
        self.assertEqual(post.call_args.kwargs["json"]["text"], "Hola enlace mundo")

    def test_tts_error_de_elevenlabs(self):
        c = self.cliente()
        self.con_voz(c)
        with mock.patch.object(voz.requests, "post", return_value=Respuesta(401, json_={"detail": {"message": "mala"}})):
            r = c.post("/api/voz/tts", json={"texto": "hola"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 502)
        self.assertIn("rechazó", r.get_json()["error"])

    def test_stt_transcribe(self):
        c = self.cliente()
        self.con_voz(c)
        with mock.patch.object(voz.requests, "post", return_value=Respuesta(200, json_={"text": " hola mundo "})):
            r = c.post("/api/voz/stt", data={"audio": (__import__("io").BytesIO(b"abc"), "voz.webm")},
                       headers=ORIGEN, content_type="multipart/form-data")
        self.assertEqual(r.get_json(), {"texto": "hola mundo"})


if __name__ == "__main__":
    unittest.main()
