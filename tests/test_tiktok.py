"""Pruebas de TikTok por grupo. Base temporal y BulkPublish simulado: no toca ninguna cuenta real."""
import base64
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, cifrado, contexto, create_app, tiktok  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
KEY = "bp_clave-secreta-de-prueba-1234"
KEY2 = "bp_otra-clave-de-prueba-9876"


def foto(tipo="png", relleno=40):
    firmas = {"png": ("image/png", b"\x89PNG\r\n\x1a\n"), "jpeg": ("image/jpeg", b"\xff\xd8\xff\xe0"),
              "webp": ("image/webp", b"RIFF\x00\x00\x00\x00WEBP")}
    mime, cab = firmas[tipo]
    return f"data:{mime};base64," + base64.b64encode(cab + b"x" * relleno).decode()


class Resp:
    def __init__(self, estado=200, datos=None):
        self.status_code, self._d = estado, datos

    def json(self):
        if self._d is None:
            raise ValueError("sin json")
        return self._d


class BulkPublish:
    """BulkPublish de mentira: cada key tiene sus canales; una key desconocida da 401."""

    def __init__(self):
        self.cuentas = {KEY: [{"id": 11, "platform": "tiktok", "username": "cine_express"}],
                        KEY2: [{"id": 22, "platform": "tiktok", "username": "la_receta"}]}
        self.red_caida, self.llamadas = False, []

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url))
        if self.red_caida:
            raise requests.ConnectionError("sin red")
        if url != tiktok.BASE + "/api/channels":
            raise AssertionError(f"ruta no simulada: {metodo} {url}")
        key = (kw.get("headers") or {}).get("Authorization", "").replace("Bearer ", "")
        if key not in self.cuentas:
            return Resp(401, {"error": {"code": "UNAUTHORIZED"}})
        return Resp(200, {"channels": self.cuentas[key]})


class PruebasTiktok(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.bp = BulkPublish()
        p = mock.patch.object(tiktok, "_http", self.bp)
        p.start()
        self.addCleanup(p.stop)

    def cliente(self, sub="s1", email="multicu3ntas1@gmail.com"):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Uno", redes=("tiktok",)):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]

    def conectar(self, c, gid, key=KEY):
        return c.put(f"/api/tiktok/cuentas/{gid}", json={"api_key": key}, headers=ORIGEN)

    def listo(self, **kw):
        c = self.cliente(**kw)
        gid = self.grupo(c)
        self.conectar(c, gid)
        return c, gid

    def poner_foto(self, c, gid, valor):
        return c.put(f"/api/tiktok/cuentas/{gid}/foto", json={"foto": valor}, headers=ORIGEN)

    # ------------------------------------------------------------------ conectar
    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/tiktok/cuentas").status_code, 401)

    def test_sin_tiktok_al_inicio(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(c.get("/api/tiktok/cuentas").get_json()["cuentas"], [{"conectado": False, "grupo_id": gid}])

    def test_cuenta_oficial_aparece_conectada_sin_tokens(self):
        # Conectada con el inicio de sesion oficial de TikTok (tiktok_oficial.py): la lista la muestra y manda sobre la key vieja.
        c = self.cliente()
        gid = self.grupo(c)
        uid = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (gid,))["usuario_id"]
        self.db.run("INSERT INTO tiktok_oficial_cuentas (grupo_id, usuario_id, open_id, nombre, avatar, access_enc, refresh_enc, vence, conectado) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)", (gid, uid, "o1", "Charlas", "https://x/a.jpg", "AAA", "BBB", "9999999999", "2026-12-02"))
        r = c.get("/api/tiktok/cuentas")
        cuenta = r.get_json()["cuentas"][0]
        self.assertEqual((cuenta["conectado"], cuenta["usuario"], cuenta["estado"], cuenta["oficial"], cuenta["foto"]), (True, "Charlas", "conectado", True, "https://x/a.jpg"))
        for secreto in ("AAA", "BBB", "access", "refresh"):
            self.assertNotIn(secreto, r.get_data(as_text=True))

    def test_cuenta_oficial_no_se_repite_en_dos_grupos(self):
        # La misma cuenta de TikTok (open_id) solo puede estar en un grupo de la persona; reconectar el mismo grupo si vale.
        from app import tiktok_oficial as tto

        class R:
            def __init__(s, d):
                s.status_code, s.content, s._d = 200, b"x", d

            def json(s):
                return s._d

        def falso_tiktok(metodo, url, **kw):
            if metodo == "POST":
                return R({"access_token": "AT", "refresh_token": "RT", "expires_in": 3600, "scope": "user.info.basic,video.publish", "open_id": "abc"})
            return R({"data": {"user": {"open_id": "abc", "display_name": "Charlas", "avatar_url": None}}})
        c = self.cliente()
        g1, g2 = self.grupo(c, "Uno"), self.grupo(c, "Dos")
        uid = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (g1,))["usuario_id"]

        def conectar(gid):
            with c.application.app_context():
                estado = tto._firmador().dumps({"n": "n1", "g": gid, "u": uid})
            c.set_cookie(tto.COOKIE_ESTADO, "n1")
            return c.get(tto.CALLBACK, query_string={"code": "x", "state": estado}).headers["Location"]
        with mock.patch.object(tto, "_http", falso_tiktok):
            self.assertIn("tiktok=ok", conectar(g1))
            self.assertIn("cuenta_repetida", conectar(g2))
            self.assertIsNone(self.db.uno("SELECT 1 AS x FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (g2,)))
            self.assertIn("tiktok=ok", conectar(g1))                                  # reconectar el mismo grupo no es repetir

    def test_conectar_guarda_cifrado_y_no_devuelve_la_key(self):
        c = self.cliente()
        gid = self.grupo(c)
        r = self.conectar(c, gid)
        self.assertEqual(r.status_code, 200)
        cuenta = r.get_json()["cuenta"]
        self.assertEqual((cuenta["usuario"], cuenta["key_ultimos4"], cuenta["estado"]), ("cine_express", KEY[-4:], "conectado"))
        self.assertIsNone(cuenta["foto"])
        fila = self.db.uno("SELECT * FROM tiktok_cuentas")
        self.assertNotIn(KEY, fila["key_enc"])
        self.assertNotIn(KEY, fila["key_hash"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["key_enc"]), KEY)
        for texto in (r.get_data(as_text=True), c.get("/api/tiktok/cuentas").get_data(as_text=True)):
            self.assertNotIn(KEY, texto)
            self.assertNotIn("key_enc", texto)
            self.assertNotIn("key_hash", texto)

    def test_solo_multicu3ntas1_puede_conectar_tiktok(self):
        otra = self.cliente(sub="s9", email="otra@gmail.com")
        gid = self.grupo(otra)
        r = self.conectar(otra, gid)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.db.run("SELECT * FROM tiktok_cuentas"), [])
        permitida = self.cliente(sub="s8", email="Multicu3ntas1@Gmail.com")   # sin importar mayusculas
        self.assertEqual(self.conectar(permitida, self.grupo(permitida)).status_code, 200)

    def test_key_incorrecta_no_se_guarda(self):
        c = self.cliente()
        gid = self.grupo(c)
        r = self.conectar(c, gid, key="bp_esta-key-no-existe-0000")
        self.assertEqual(r.status_code, 400)
        self.assertIn("no aceptó", r.get_json()["error"])
        self.assertNotIn("0000", r.get_json()["error"])
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_cuentas"))

    def test_key_mal_escrita(self):
        c = self.cliente()
        gid = self.grupo(c)
        for malo in ("", "corta", KEY + " con espacio"):
            self.assertEqual(self.conectar(c, gid, key=malo).status_code, 400)
        self.assertEqual(self.bp.llamadas, [])  # ni siquiera se le pregunta a BulkPublish

    def test_key_sin_cuenta_de_tiktok(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.bp.cuentas[KEY] = [{"id": 5, "platform": "instagram", "username": "x"}]
        r = self.conectar(c, gid)
        self.assertEqual(r.status_code, 400)
        self.assertIn("ninguna cuenta de TikTok", r.get_json()["error"])
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_cuentas"))

    def test_varias_cuentas_toma_la_primera_y_avisa(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.bp.cuentas[KEY] = [{"id": 11, "platform": "tiktok", "username": "uno"}, {"id": 12, "platform": "tiktok", "username": "dos"}]
        j = self.conectar(c, gid).get_json()
        self.assertEqual(j["cuenta"]["usuario"], "uno")
        self.assertIn("2 cuentas", j["aviso"])

    def test_sin_red_no_se_guarda(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.bp.red_caida = True
        r = self.conectar(c, gid)
        self.assertEqual(r.status_code, 502)
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_cuentas"))

    def test_el_grupo_debe_usar_tiktok(self):
        c = self.cliente()
        gid = self.grupo(c, redes=("facebook",))
        self.assertEqual(self.conectar(c, gid).status_code, 409)

    def test_una_key_o_una_cuenta_no_sirve_a_dos_grupos(self):
        c, _ = self.listo()
        g2 = self.grupo(c, "Dos")
        r = self.conectar(c, g2)
        self.assertEqual(r.status_code, 409)
        self.assertIn("otro grupo", r.get_json()["error"])
        self.bp.cuentas[KEY2] = [{"id": 11, "platform": "tiktok", "username": "cine_express"}]  # otra key, misma cuenta
        self.assertEqual(self.conectar(c, g2, key=KEY2).status_code, 409)
        self.bp.cuentas[KEY2] = [{"id": 22, "platform": "tiktok", "username": "la_receta"}]
        self.assertEqual(self.conectar(c, g2, key=KEY2).status_code, 200)

    def test_reconectar_no_duplica(self):
        c, gid = self.listo()
        self.conectar(c, gid)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM tiktok_cuentas")["n"], 1)

    def test_no_se_toca_el_grupo_de_otro(self):
        a = self.cliente("s1", "multicu3ntas1@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        gid = self.grupo(a)
        self.assertEqual(self.conectar(b, gid).status_code, 403)   # beto no tiene permiso para conectar TikTok
        self.assertEqual(b.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN).status_code, 404)
        self.assertEqual(self.poner_foto(b, gid, foto()).status_code, 404)
        self.assertEqual(b.delete(f"/api/tiktok/cuentas/{gid}", headers=ORIGEN).status_code, 404)
        self.assertNotIn(gid, b.get("/api/tiktok/cuentas").get_data(as_text=True))

    # ------------------------------------------------------------------ probar / desconectar
    def test_probar_ok(self):
        c, gid = self.listo()
        r = c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN)
        self.assertEqual((r.status_code, r.get_json()["cuenta"]["estado"]), (200, "conectado"))

    def test_probar_con_key_revocada_pide_reautorizar(self):
        c, gid = self.listo()
        del self.bp.cuentas[KEY]
        r = c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN)
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.get_json()["reautorizar"])
        self.assertEqual(self.db.uno("SELECT estado FROM tiktok_cuentas")["estado"], "reautorizar")

    def test_probar_con_la_cuenta_ya_desconectada_en_bulkpublish(self):
        c, gid = self.listo()
        self.bp.cuentas[KEY] = [{"id": 99, "platform": "tiktok", "username": "otra"}]
        self.assertEqual(c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN).status_code, 409)
        self.assertEqual(self.db.uno("SELECT estado FROM tiktok_cuentas")["estado"], "reautorizar")

    def test_probar_sin_red_no_cambia_el_estado(self):
        c, gid = self.listo()
        self.bp.red_caida = True
        self.assertEqual(c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN).status_code, 502)
        self.assertEqual(self.db.uno("SELECT estado FROM tiktok_cuentas")["estado"], "conectado")

    def test_probar_vuelve_a_conectado_y_actualiza_el_nombre(self):
        c, gid = self.listo()
        self.db.run("UPDATE tiktok_cuentas SET estado = 'reautorizar'")
        self.bp.cuentas[KEY] = [{"id": 11, "platform": "tiktok", "username": "cine_express_oficial"}]
        j = c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN).get_json()["cuenta"]
        self.assertEqual((j["estado"], j["usuario"]), ("conectado", "cine_express_oficial"))

    def test_probar_sin_conectar(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(c.post(f"/api/tiktok/cuentas/{gid}/probar", headers=ORIGEN).status_code, 409)

    def test_desconectar_borra_key_y_foto(self):
        c, gid = self.listo()
        self.poner_foto(c, gid, foto())
        r = c.delete(f"/api/tiktok/cuentas/{gid}", headers=ORIGEN)
        self.assertFalse(r.get_json()["cuenta"]["conectado"])
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_cuentas"))

    def test_si_el_grupo_deja_de_usar_tiktok_se_olvida_la_cuenta(self):
        c, gid = self.listo()
        c.patch(f"/api/grupos/{gid}", json={"redes": ["facebook"]}, headers=ORIGEN)
        self.assertIsNone(self.db.uno("SELECT * FROM tiktok_cuentas"))

    # ------------------------------------------------------------------ foto de perfil
    def test_poner_y_quitar_foto(self):
        c, gid = self.listo()
        for tipo in ("png", "jpeg", "webp"):
            f = foto(tipo)
            r = self.poner_foto(c, gid, f)
            self.assertEqual(r.status_code, 200, tipo)
            self.assertEqual(r.get_json()["cuenta"]["foto"], f)
        self.assertEqual(c.get("/api/tiktok/cuentas").get_json()["cuentas"][0]["foto"], foto("webp"))
        r = c.delete(f"/api/tiktok/cuentas/{gid}/foto", headers=ORIGEN)
        self.assertIsNone(r.get_json()["cuenta"]["foto"])
        self.assertIsNone(self.db.uno("SELECT foto FROM tiktok_cuentas")["foto"])

    def test_foto_rechaza_lo_que_no_es_imagen(self):
        c, gid = self.listo()
        malas = [None, 123, "", "hola", "http://x.com/a.png", "data:text/html;base64," + base64.b64encode(b"<script>").decode(),
                 "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode(), "data:image/png;base64,@@@@",
                 "data:image/png;base64," + base64.b64encode(b"esto no es un png").decode(),   # firma falsa
                 "data:image/jpeg;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nxxxx").decode()]  # dice jpeg y es png
        for m in malas:
            self.assertEqual(self.poner_foto(c, gid, m).status_code, 400, repr(m)[:60])
        self.assertIsNone(self.db.uno("SELECT foto FROM tiktok_cuentas")["foto"])

    def test_foto_muy_pesada(self):
        c, gid = self.listo()
        r = self.poner_foto(c, gid, foto(relleno=tiktok.MAX_FOTO + 10))
        self.assertEqual(r.status_code, 400)
        self.assertIn("pesada", r.get_json()["error"])

    def test_foto_necesita_cuenta_conectada(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(self.poner_foto(c, gid, foto()).status_code, 409)
        self.assertEqual(c.delete(f"/api/tiktok/cuentas/{gid}/foto", headers=ORIGEN).status_code, 409)

    def test_misma_cuenta_conserva_la_foto_y_otra_cuenta_la_quita(self):
        c, gid = self.listo()
        self.poner_foto(c, gid, foto())
        self.conectar(c, gid)  # vuelve a pegar la misma key
        self.assertEqual(self.db.uno("SELECT foto FROM tiktok_cuentas")["foto"], foto())
        self.conectar(c, gid, key=KEY2)  # cambia a otra cuenta de TikTok
        self.assertIsNone(self.db.uno("SELECT foto FROM tiktok_cuentas")["foto"])

    # ------------------------------------------------------------------ Gemini
    def test_gemini_ve_tiktok_como_conectable_sin_key_ni_foto(self):
        c, gid = self.listo()
        self.poner_foto(c, gid, foto())
        uid = self.db.uno("SELECT id FROM usuarios")["id"]
        red = next(r for r in contexto.construir(self.db, uid)["grupos"][0]["redes"] if r["red"] == "tiktok")
        self.assertEqual((red["estado"], red["cuenta"], red["conectable"]), ("conectada", "cine_express", True))
        texto = contexto.texto_para(self.db, uid)
        self.assertNotIn(KEY, texto)
        self.assertNotIn("base64", texto)
        self.db.run("UPDATE tiktok_cuentas SET estado = 'reautorizar'")
        red = next(r for r in contexto.construir(self.db, uid)["grupos"][0]["redes"] if r["red"] == "tiktok")
        self.assertEqual(red["estado"], "reautorizar")

    # ------------------------------------------------------------------ borrar medios de BulkPublish
    def con_medios(self, n=3):
        fake = MediosBP(n)
        p = mock.patch.object(tiktok, "_http", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake

    def borrar(self, c, gid):
        return c.post(f"/api/tiktok/cuentas/{gid}/borrar-medios", headers=ORIGEN)

    def test_borrar_medios_vacia_la_biblioteca(self):
        c, gid = self.listo()
        fake = self.con_medios(3)
        r = self.borrar(c, gid)
        self.assertEqual((r.status_code, r.get_json()), (200, {"borrados": 3, "quedan": 0}))
        self.assertEqual(fake.medios, [])

    def test_borrar_medios_sin_nada_guardado(self):
        c, gid = self.listo()
        self.con_medios(0)
        self.assertEqual(self.borrar(c, gid).get_json(), {"borrados": 0, "quedan": 0})

    def test_borrar_medios_respeta_el_tope_por_pulsacion(self):
        c, gid = self.listo()
        fake = self.con_medios(5)
        with mock.patch.object(tiktok, "MEDIOS_POR_CLICK", 2):
            self.assertEqual(self.borrar(c, gid).get_json(), {"borrados": 2, "quedan": 3})
        self.assertEqual(len(fake.medios), 3)

    def test_borrar_medios_se_niega_si_hay_un_video_publicandose(self):
        c, gid = self.listo()
        fake = self.con_medios(2)
        self.db.run("INSERT INTO tiktok_posts (id, grupo_id, archivo_id, archivo, caption, privacy, programada_para, dia, estado, "
                    "mensaje, creada, actualizada) VALUES ('p1', %s, 'a', 'a.mp4', '', 'SELF_ONLY', '2026-10-19T10:00:00', "
                    "'2026-10-19', 'publicando', '', 'x', 'x')", (gid,))
        r = self.borrar(c, gid)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(fake.medios), 2)

    def test_borrar_medios_explica_si_bulkpublish_rechaza(self):
        c, gid = self.listo()
        fake = self.con_medios(2)
        fake.fallar_borrado = 403
        r = self.borrar(c, gid)
        self.assertEqual(r.status_code, 502)
        self.assertIn("no puede borrar medios", r.get_json()["error"])
        self.assertNotIn(KEY, r.get_data(as_text=True))

    def test_borrar_medios_sin_cuenta_o_grupo_ajeno(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(self.borrar(c, gid).status_code, 409)   # TikTok sin conectar
        otro = self.cliente(sub="s2", email="beto@gmail.com")
        self.assertEqual(self.borrar(otro, gid).status_code, 404)   # grupo de otra persona


class MediosBP(BulkPublish):
    """BulkPublish con Media Library: lista paginada (GET /api/media) y borrado por id (DELETE /api/media/{id})."""

    def __init__(self, n=3):
        super().__init__()
        self.medios = list(range(101, 101 + n))
        self.fallar_borrado = None

    def __call__(self, metodo, url, **kw):
        if metodo == "GET" and url == tiktok.BASE + "/api/media":
            self.llamadas.append((metodo, url))
            lote = self.medios[: kw["params"]["limit"]]
            return Resp(200, {"files": [{"id": i} for i in lote], "page": 1, "limit": kw["params"]["limit"], "total": len(self.medios)})
        if metodo == "DELETE" and url.startswith(tiktok.BASE + "/api/media/"):
            self.llamadas.append((metodo, url))
            if self.fallar_borrado:
                return Resp(self.fallar_borrado, {"error": {"code": "FORBIDDEN"}})
            self.medios.remove(int(url.rsplit("/", 1)[1]))
            return Resp(200, {"success": True})
        return super().__call__(metodo, url, **kw)


if __name__ == "__main__":
    unittest.main()
