"""Pruebas de Facebook por grupo: validaciones, token cifrado, aislamiento entre usuarios y lectura de Facebook (simulada)."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, cifrado, contexto, create_app, facebook  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30,
       "FACEBOOK_APP_ID": "fb_app_123", "FACEBOOK_APP_SECRET": "fb_sec_456", "FACEBOOK_OAUTH_GLOBAL": True}
TOKEN = "EAAB" + "x" * 60 + "TOKEN-SECRETO-1234"
PAGINA = "104729385610234"
BUENO = {"ok": True, "nombre_fb": "Cine Express Oficial"}
TOKEN_MALO = {"ok": False, "red": False, "token_malo": True, "error": "Facebook no aceptó el token."}
SIN_RED = {"ok": False, "red": True, "token_malo": False, "error": "No pude comunicarme con Facebook."}
LECTURAS_OK = [{"clave": "pagina", "nombre": "Leer la página", "ok": True, "detalle": None},
               {"clave": "publicaciones", "nombre": "Leer publicaciones", "ok": True, "detalle": None},
               {"clave": "estadisticas", "nombre": "Ver estadísticas", "ok": True, "detalle": None}]
EXPLORA = {"lecturas": LECTURAS_OK, "instagram": {"estado": "ninguno", "id": None, "usuario": None}}  # pagina sin Instagram


class Resp:
    def __init__(self, status=200, datos=None):
        self.status_code, self._datos = status, datos

    def json(self):
        if self._datos is None:
            raise ValueError("sin json")
        return self._datos


class PruebasFacebook(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        p = mock.patch.object(facebook, "_explorar", return_value=EXPLORA)  # nada sale a Internet; las lecturas reales se prueban abajo
        p.start()
        self.addCleanup(p.stop)

    def cliente(self, sub="s1", email="ana@gmail.com"):
        c = create_app(dict(CFG), db=self.db).test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Cine Express", redes=("facebook",)):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]

    def conectar(self, c, gid, resultado=BUENO, **cambios):
        cuerpo = {"nombre": "Cine Express", "pagina_id": PAGINA, "token": TOKEN}
        cuerpo.update(cambios)
        with mock.patch.object(facebook, "_verificar", return_value=resultado):
            return c.put(f"/api/facebook/cuentas/{gid}", json=cuerpo, headers=ORIGEN)

    def filas(self):
        return self.db.run("SELECT * FROM facebook_cuentas")

    # ------------------------------------------------------------------ conectar
    def test_una_pagina_tampoco_sirve_a_dos_usuarios(self):
        c = self.cliente()
        self.assertEqual(self.conectar(c, self.grupo(c)["id"]).status_code, 200)
        c2 = self.cliente(sub="s2", email="bea@gmail.com")
        g2 = self.grupo(c2, "Otro")["id"]
        r = self.conectar(c2, g2)
        self.assertEqual(r.status_code, 409)
        self.assertIn("enlazada a otro usuario", r.get_json()["error"])
        self.assertEqual(len(self.filas()), 1)

    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/facebook/cuentas").status_code, 401)
        self.assertEqual(c.put("/api/facebook/cuentas/x", json={}, headers=ORIGEN).status_code, 401)

    def test_conecta_cifra_el_token_y_no_lo_devuelve(self):
        c = self.cliente()
        g = self.grupo(c)
        r = self.conectar(c, g["id"])
        self.assertEqual(r.status_code, 200)
        cuenta = r.get_json()["cuenta"]
        self.assertEqual((cuenta["conectado"], cuenta["nombre"], cuenta["pagina_id"], cuenta["nombre_fb"], cuenta["estado"]),
                         (True, "Cine Express", PAGINA, "Cine Express Oficial", "conectado"))
        self.assertEqual(cuenta["token_ultimos4"], TOKEN[-4:])
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        self.assertNotIn(TOKEN, c.get("/api/facebook/cuentas").get_data(as_text=True))
        fila = self.filas()[0]
        self.assertNotEqual(fila["token_enc"], TOKEN)
        self.assertNotIn(TOKEN, fila["token_enc"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["token_enc"]), TOKEN)  # se puede descifrar con la llave de la app

    def test_lista_todos_los_grupos(self):
        c = self.cliente()
        a, b = self.grupo(c, "A"), self.grupo(c, "B")
        self.conectar(c, a["id"])
        cuentas = {x["grupo_id"]: x for x in c.get("/api/facebook/cuentas").get_json()["cuentas"]}
        self.assertTrue(cuentas[a["id"]]["conectado"])
        self.assertEqual(cuentas[b["id"]], {"grupo_id": b["id"], "conectado": False})

    def test_validaciones_de_los_tres_datos(self):
        c = self.cliente()
        g = self.grupo(c)
        for cambio in ({"nombre": "   "}, {"pagina_id": "abc123"}, {"pagina_id": "123"}, {"token": "corto"},
                       {"token": "con espacios " + "x" * 30}, {"token": "x" * 1001}):
            self.assertEqual(self.conectar(c, g["id"], **cambio).status_code, 400, cambio)
        self.assertEqual(self.filas(), [])

    def test_el_grupo_debe_usar_facebook(self):
        c = self.cliente()
        g = self.grupo(c, "Solo TikTok", ["tiktok"])
        self.assertEqual(self.conectar(c, g["id"]).status_code, 409)

    def test_si_facebook_rechaza_el_token_no_se_guarda(self):
        c = self.cliente()
        g = self.grupo(c)
        r = self.conectar(c, g["id"], TOKEN_MALO)
        self.assertEqual(r.status_code, 400)
        self.assertIn("no aceptó", r.get_json()["error"])
        self.assertEqual(self.filas(), [])

    def test_sin_respuesta_de_facebook_es_502_y_no_se_guarda(self):
        c = self.cliente()
        g = self.grupo(c)
        self.assertEqual(self.conectar(c, g["id"], SIN_RED).status_code, 502)
        self.assertEqual(self.filas(), [])

    def test_misma_pagina_en_dos_grupos_se_rechaza_pero_se_puede_cambiar_la_del_mismo_grupo(self):
        c = self.cliente()
        a, b = self.grupo(c, "A"), self.grupo(c, "B")
        self.assertEqual(self.conectar(c, a["id"]).status_code, 200)
        self.assertEqual(self.conectar(c, b["id"]).status_code, 409)
        self.assertEqual(self.conectar(c, a["id"], nombre="Nuevo nombre").status_code, 200)  # reemplaza, no duplica
        self.assertEqual(len(self.filas()), 1)
        self.assertEqual(self.filas()[0]["nombre"], "Nuevo nombre")

    # ------------------------------------------------------------------ aislamiento
    def test_otro_usuario_no_ve_ni_toca_mis_paginas(self):
        ana = self.cliente("s1", "ana@gmail.com")
        beto = self.cliente("s2", "beto@gmail.com")
        g = self.grupo(ana)
        self.conectar(ana, g["id"])
        self.assertEqual(beto.get("/api/facebook/cuentas").get_json()["cuentas"], [])
        self.assertEqual(self.conectar(beto, g["id"]).status_code, 404)
        with mock.patch.object(facebook, "_verificar", return_value=BUENO):
            self.assertEqual(beto.post(f"/api/facebook/cuentas/{g['id']}/probar", headers=ORIGEN).status_code, 404)
        self.assertEqual(beto.delete(f"/api/facebook/cuentas/{g['id']}", headers=ORIGEN).status_code, 404)
        self.assertEqual(len(self.filas()), 1)  # sigue intacta

    # ------------------------------------------------------------------ probar y desconectar
    def test_probar_bien_mal_y_sin_red(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        url = f"/api/facebook/cuentas/{g['id']}/probar"
        with mock.patch.object(facebook, "_verificar", return_value=SIN_RED):
            self.assertEqual(c.post(url, headers=ORIGEN).status_code, 502)
        self.assertEqual(self.filas()[0]["estado"], "conectado")  # sin respuesta: no se cambia el estado
        with mock.patch.object(facebook, "_verificar", return_value=TOKEN_MALO):
            r = c.post(url, headers=ORIGEN)
        self.assertEqual((r.status_code, r.get_json()["reautorizar"]), (409, True))
        self.assertEqual(self.filas()[0]["estado"], "reautorizar")
        with mock.patch.object(facebook, "_verificar", return_value=BUENO):  # el usuario arregla el token en Facebook
            r = c.post(url, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.filas()[0]["estado"], "conectado")

    def test_probar_sin_conexion(self):
        c = self.cliente()
        g = self.grupo(c)
        self.assertEqual(c.post(f"/api/facebook/cuentas/{g['id']}/probar", headers=ORIGEN).status_code, 409)

    def test_desconectar_borra_el_token(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        r = c.delete(f"/api/facebook/cuentas/{g['id']}", headers=ORIGEN)
        self.assertEqual(r.get_json()["cuenta"], {"grupo_id": g["id"], "conectado": False})
        self.assertEqual(self.filas(), [])

    def test_si_se_borra_el_grupo_se_borra_su_pagina(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        self.db.run("PRAGMA foreign_keys = ON")
        self.db.run("DELETE FROM grupos WHERE id = %s", (g["id"],))
        self.assertEqual(self.filas(), [])

    # ------------------------------------------------------------------ lo que ve Gemini
    def test_gemini_ve_la_pagina_pero_nunca_el_token(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        uid = self.db.uno("SELECT id FROM usuarios")["id"]
        texto = contexto.texto_para(self.db, uid)
        self.assertIn("Facebook: CONECTADA (cuenta: página «Cine Express», ID %s)" % PAGINA, texto)
        for secreto in (TOKEN, TOKEN[-4:], self.filas()[0]["token_enc"]):
            self.assertNotIn(secreto, texto)
            self.assertNotIn(secreto, c.get("/api/contexto").get_data(as_text=True))

    def test_gemini_ve_cuando_hay_que_reautorizar(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        with mock.patch.object(facebook, "_verificar", return_value=TOKEN_MALO):
            c.post(f"/api/facebook/cuentas/{g['id']}/probar", headers=ORIGEN)
        uid = self.db.uno("SELECT id FROM usuarios")["id"]
        self.assertIn("Facebook: conectada pero HAY QUE VOLVER A AUTORIZAR", contexto.texto_para(self.db, uid))

    # ------------------------------------------------------------------ lectura real de Facebook (requests simulado)
    def verificar(self, respuesta=None, error=None, pagina=PAGINA):
        with mock.patch.object(facebook.requests, "get", side_effect=error, return_value=respuesta) as llamada:
            return facebook._verificar(TOKEN, pagina), llamada

    def test_verificar_token_de_la_pagina(self):
        v, llamada = self.verificar(Resp(200, {"id": PAGINA, "name": "Cine Express Oficial"}))
        self.assertEqual(v, {"ok": True, "nombre_fb": "Cine Express Oficial"})
        self.assertTrue(llamada.call_args[0][0].endswith("/me"))

    def test_verificar_token_de_otra_cosa(self):
        v, _ = self.verificar(Resp(200, {"id": "999999999", "name": "Una persona"}))  # token de usuario u otra pagina
        self.assertFalse(v["ok"])
        self.assertTrue(v["token_malo"])
        self.assertIn("PÁGINA", v["error"])

    def test_verificar_errores_de_facebook(self):
        v, _ = self.verificar(Resp(400, {"error": {"code": 190, "message": "Error validating access token"}}))
        self.assertEqual((v["ok"], v["token_malo"], v["red"]), (False, True, False))
        v, _ = self.verificar(Resp(403, {"error": {"code": 200}}))
        self.assertTrue(v["token_malo"])
        self.assertIn("permisos", v["error"])
        v, _ = self.verificar(Resp(400, {"error": {"code": 4}}))  # limite de llamadas: no es culpa del token
        self.assertEqual((v["token_malo"], v["red"]), (False, True))
        v, _ = self.verificar(Resp(500, None))
        self.assertEqual((v["token_malo"], v["red"]), (False, True))

    def test_verificar_sin_conexion_y_sin_filtrar_el_token(self):
        v, _ = self.verificar(error=facebook.requests.ConnectionError("fallo con " + TOKEN))
        self.assertEqual((v["ok"], v["red"]), (False, True))
        self.assertNotIn(TOKEN, v["error"])


    # ------------------------------------------------------------------ lecturas extra e Instagram (requests simulado)
    def graph(self, rutas):
        """requests.get simulado. rutas = [(sufijo de la URL, texto que debe ir en `fields` o "", Resp)]. Lo demas: error 100."""
        def get(url, params=None, timeout=None):
            for sufijo, campo, resp in rutas:
                if url.endswith(sufijo) and campo in (params or {}).get("fields", ""):
                    return resp
            return Resp(400, {"error": {"code": 100}})
        return mock.patch.object(facebook.requests, "get", side_effect=get)

    IG = "17841400008460056"

    def rutas(self, posts=None, stats=None, ig_en_pagina=None, perfil_ig=None):
        ok = Resp(200, {"data": []})
        return [("/posts", "id", posts or ok), ("/" + PAGINA, "fan_count", stats or Resp(200, {"fan_count": 5})),
                ("/" + PAGINA, "instagram_business_account", ig_en_pagina or Resp(200, {"id": PAGINA})),
                ("/" + self.IG, "username", perfil_ig or Resp(200, {"id": self.IG, "username": "cine_express"}))]

    def test_explorar_ve_instagram_vinculado(self):
        con_ig = Resp(200, {"id": PAGINA, "instagram_business_account": {"id": self.IG, "username": "cine_express"}})
        with self.graph(self.rutas(ig_en_pagina=con_ig)):
            e = REAL_EXPLORAR(TOKEN, PAGINA)
        self.assertEqual([(x["clave"], x["ok"]) for x in e["lecturas"]],
                         [("pagina", True), ("publicaciones", True), ("estadisticas", True)])
        self.assertEqual(e["instagram"], {"estado": "vinculado", "id": self.IG, "usuario": "cine_express"})

    def test_explorar_pagina_sin_instagram(self):
        with self.graph(self.rutas()):
            self.assertEqual(REAL_EXPLORAR(TOKEN, PAGINA)["instagram"]["estado"], "ninguno")

    def test_explorar_avisa_cual_lectura_falla_sin_bloquear(self):
        sin_permiso = Resp(403, {"error": {"code": 10}})
        with self.graph(self.rutas(posts=sin_permiso, stats=Resp(500, None))):
            e = REAL_EXPLORAR(TOKEN, PAGINA)
        porclave = {x["clave"]: x for x in e["lecturas"]}
        self.assertFalse(porclave["publicaciones"]["ok"])
        self.assertIn("permiso", porclave["publicaciones"]["detalle"])
        self.assertFalse(porclave["estadisticas"]["ok"])
        self.assertIn("no respondió", porclave["estadisticas"]["detalle"])
        self.assertTrue(porclave["pagina"]["ok"])

    def test_instagram_vinculado_pero_el_token_no_lo_puede_leer(self):
        con_ig = Resp(200, {"id": PAGINA, "instagram_business_account": {"id": self.IG, "username": "cine_express"}})
        with self.graph(self.rutas(ig_en_pagina=con_ig, perfil_ig=Resp(400, {"error": {"code": 10}}))):
            d = facebook._buscar_instagram(TOKEN, PAGINA)
        self.assertEqual(d, {"estado": "sin_permiso", "id": self.IG, "usuario": "cine_express"})

    def test_instagram_sin_permiso_para_ni_siquiera_mirarlo(self):
        with self.graph(self.rutas(ig_en_pagina=Resp(400, {"error": {"code": 200}}))):
            d = facebook._buscar_instagram(TOKEN, PAGINA)
        self.assertEqual((d["estado"], d["id"]), ("sin_permiso", None))

    def test_instagram_sin_respuesta_de_facebook(self):
        with mock.patch.object(facebook.requests, "get", side_effect=facebook.requests.ConnectionError("fallo con " + TOKEN)):
            d = facebook._buscar_instagram(TOKEN, PAGINA)
        self.assertEqual(d["estado"], "no_leido")

    def test_conectar_devuelve_cada_lectura_y_el_instagram_detectado(self):
        c = self.cliente()
        g = self.grupo(c)
        con_ig = {"lecturas": LECTURAS_OK[:2] + [dict(LECTURAS_OK[2], ok=False, detalle="Al token le falta un permiso para esto.")],
                  "instagram": {"estado": "vinculado", "id": self.IG, "usuario": "cine_express"}}
        with mock.patch.object(facebook, "_explorar", return_value=con_ig):
            r = self.conectar(c, g["id"])
        j = r.get_json()
        self.assertEqual(r.status_code, 200)  # una lectura que falla no bloquea Facebook
        self.assertEqual(j["cuenta"]["estado"], "conectado")
        self.assertFalse(j["lecturas"][2]["ok"])
        self.assertEqual(j["instagram"], {"estado": "vinculado", "usuario": "cine_express", "agregado": False})  # solo se detecta
        self.assertEqual(self.db.run("SELECT * FROM instagram_cuentas"), [])
        self.assertNotIn(TOKEN, r.get_data(as_text=True))

    def test_probar_tambien_devuelve_lecturas(self):
        c = self.cliente()
        g = self.grupo(c)
        self.conectar(c, g["id"])
        with mock.patch.object(facebook, "_verificar", return_value=BUENO):
            j = c.post(f"/api/facebook/cuentas/{g['id']}/probar", headers=ORIGEN).get_json()
        self.assertEqual([x["clave"] for x in j["lecturas"]], ["pagina", "publicaciones", "estadisticas"])
        self.assertEqual(j["instagram"]["estado"], "ninguno")

    # ------------------------------------------------------------------ OAuth
    def test_oauth_inicio_redirige_a_facebook(self):
        c = self.cliente()
        g = self.grupo(c)
        r = c.get(f"/api/facebook/conectar/{g['id']}")
        self.assertEqual(r.status_code, 302)
        loc = r.headers["Location"]
        self.assertTrue(loc.startswith(facebook.OAUTH_DIALOG))
        q = parse_qs(urlparse(loc).query)
        self.assertEqual(q["client_id"], ["fb_app_123"])
        self.assertIn("response_type", q)
        self.assertIn(facebook.COOKIE, r.headers.get("Set-Cookie", ""))

    def test_oauth_inicio_sin_facebook_en_redes(self):
        c = self.cliente()
        g = self.grupo(c, redes=("youtube",))
        r = c.get(f"/api/facebook/conectar/{g['id']}")
        self.assertEqual(r.status_code, 302)
        self.assertIn("facebook=error&motivo=sin_facebook", r.headers["Location"])

    def test_oauth_callback_cancelado(self):
        c = self.cliente()
        r = c.get("/api/facebook/oauth/callback?error=access_denied")
        self.assertEqual(r.status_code, 302)
        self.assertIn("facebook=error&motivo=cancelado", r.headers["Location"])

    def test_oauth_callback_una_pagina_conecta_directo(self):
        c = self.cliente()
        g = self.grupo(c)
        ini = c.get(f"/api/facebook/conectar/{g['id']}")
        state = parse_qs(urlparse(ini.headers["Location"]).query)["state"][0]
        paginas = [{"id": PAGINA, "name": "Cine Express", "access_token": TOKEN}]
        with mock.patch.object(facebook, "_canjear", return_value="TOKEN_USUARIO_LARGO"), \
             mock.patch.object(facebook, "_permisos", return_value=set(facebook.SCOPES_BASICOS)), \
             mock.patch.object(facebook, "_paginas", return_value=paginas), \
             mock.patch.object(facebook, "_verificar", return_value=BUENO):
            r = c.get(f"/api/facebook/oauth/callback?code=CODE123&state={state}")
        self.assertEqual(r.status_code, 302)
        self.assertIn(f"facebook=ok&grupo={g['id']}", r.headers["Location"])
        filas = self.filas()
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["pagina_id"], PAGINA)
        self.assertEqual(filas[0]["ultimos4"], TOKEN[-4:])

    def test_oauth_callback_varias_paginas_pide_elegir(self):
        c = self.cliente()
        g = self.grupo(c)
        ini = c.get(f"/api/facebook/conectar/{g['id']}")
        state = parse_qs(urlparse(ini.headers["Location"]).query)["state"][0]
        paginas = [
            {"id": "111", "name": "Página Uno", "access_token": TOKEN},
            {"id": "222", "name": "Página Dos", "access_token": "TOKEN_DOS_5678"},
        ]
        with mock.patch.object(facebook, "_canjear", return_value="TOKEN_USUARIO_LARGO"), \
             mock.patch.object(facebook, "_permisos", return_value=set(facebook.SCOPES_BASICOS)), \
             mock.patch.object(facebook, "_paginas", return_value=paginas):
            r = c.get(f"/api/facebook/oauth/callback?code=CODE123&state={state}")
        self.assertEqual(r.status_code, 302)
        self.assertIn(f"facebook=elegir&grupo={g['id']}", r.headers["Location"])
        self.assertIn(facebook.COOKIE_USUARIO, "\n".join(r.headers.get_all("Set-Cookie")))

        # Listar las opciones
        with mock.patch.object(facebook, "_paginas", return_value=paginas):
            opc = c.get(f"/api/facebook/oauth/paginas/{g['id']}")
            self.assertEqual(opc.status_code, 200)
            self.assertEqual(len(opc.get_json()["paginas"]), 2)

            # Elegir la segunda
            with mock.patch.object(facebook, "_verificar", return_value={"ok": True, "nombre_fb": "Página Dos"}):
                post_r = c.post(f"/api/facebook/oauth/elegir/{g['id']}", json={"pagina_id": "222"}, headers=ORIGEN)
                self.assertEqual(post_r.status_code, 200)
                self.assertEqual(post_r.get_json()["cuenta"]["pagina_id"], "222")
                self.assertEqual(post_r.get_json()["cuenta"]["conectado"], True)
        self.assertEqual(len(self.filas()), 1)
        self.assertEqual(self.filas()[0]["pagina_id"], "222")


REAL_EXPLORAR = facebook._explorar  # la funcion de verdad, antes de que cada prueba la sustituya


if __name__ == "__main__":
    unittest.main()
