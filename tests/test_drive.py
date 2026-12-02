"""Pruebas de Drive por grupo. Base temporal y Google simulado: no toca ningun Drive real."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, cifrado, create_app, drive  # noqa: E402
from app.db import Database  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30}
SC = "openid email https://www.googleapis.com/auth/drive"
CARPETA = drive.CARPETA


class Resp:
    def __init__(self, estado=200, datos=None, cab=None):
        self.status_code, self._d, self.headers = estado, datos, cab or {}
        self.text = json.dumps(datos) if datos is not None else ""
        self.content = self.text.encode()

    def json(self):
        return self._d


class Medios:
    """Respuesta en streaming de un video de mentira (soporta Range: bytes=a-b)."""

    def __init__(self, datos, rango=None):
        self.cerrado, self.headers = False, {"Content-Type": "video/mp4"}
        m = re.match(r"bytes=(\d+)-(\d*)$", rango or "")
        if m:
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else len(datos) - 1
            self.status_code, self.cuerpo = 206, datos[a:b + 1]
            self.headers["Content-Range"] = f"bytes {a}-{b}/{len(datos)}"
        else:
            self.status_code, self.cuerpo = 200, datos
        self.headers["Content-Length"] = str(len(self.cuerpo))

    def iter_content(self, paso):
        for i in range(0, len(self.cuerpo), paso):
            yield self.cuerpo[i:i + paso]

    def close(self):
        self.cerrado = True


class Google:
    """Un Drive de mentira: arbol de archivos en memoria y las rutas que usa la app."""

    def __init__(self):
        self.files, self.n, self.revocado = {}, 0, False
        self.contenido, self.pedidos_media = bytes(range(256)) * 8, []
        self.files["root"] = {"id": "root", "name": "Mi unidad", "mimeType": CARPETA, "parents": [], "trashed": False}
        self.revocados, self.sesiones = [], []

    def nuevo(self, nombre, padre, carpeta=False, size=None):
        self.n += 1
        fid = f"id{self.n:04d}"
        self.files[fid] = {"id": fid, "name": nombre, "mimeType": CARPETA if carpeta else "video/mp4", "parents": [padre],
                           "modifiedTime": "2026-10-01T00:00:00Z", "webViewLink": "https://drive.google.com/x/" + fid,
                           "trashed": False, **({"size": str(size)} if size is not None else {})}
        return fid

    def por_nombre(self, nombre):
        return next(f["id"] for f in self.files.values() if f["name"] == nombre and not f["trashed"])

    def __call__(self, metodo, url, **kw):
        if url == drive.TOKEN_URL:
            if self.revocado:
                return Resp(400, {"error": "invalid_grant"})
            return Resp(200, {"access_token": "AT", "expires_in": 3600})
        if url == drive.REVOKE_URL:
            self.revocados.append(kw["data"]["token"])
            return Resp(200, {})
        if (kw.get("headers") or {}).get("Authorization") != "Bearer AT":
            return Resp(401, {"error": {"errors": [{"reason": "authError"}]}})
        if url == drive.SUBIDA:
            self.sesiones.append((kw["headers"], kw["json"]))
            return Resp(200, {}, {"Location": "https://www.googleapis.com/upload/drive/v3/files?upload_id=abc"})
        ruta = url[len(drive.API):]
        if ruta == "/about":
            return Resp(200, {"storageQuota": {"limit": str(15 * 1024 ** 3), "usage": str(3 * 1024 ** 3)}})
        if ruta == "/files" and metodo == "GET":
            q = kw["params"]["q"]
            padre = re.search(r"'([^']+)' in parents", q).group(1)
            nombre = re.search(r"name = '([^']+)'", q)
            hallados = [f for f in self.files.values() if padre in f["parents"] and not f["trashed"]
                        and (not nombre or f["name"] == nombre.group(1))]
            return Resp(200, {"files": hallados})
        if ruta == "/files" and metodo == "POST":
            j = kw["json"]
            fid = self.nuevo(j["name"], j["parents"][0], carpeta=j.get("mimeType") == CARPETA)
            return Resp(200, self.files[fid])
        fid = ruta.split("/files/")[1]
        f = self.files.get(fid)
        if not f:
            return Resp(404, {"error": {"errors": [{"reason": "notFound"}]}})
        if metodo == "GET":
            if (kw.get("params") or {}).get("alt") == "media":
                self.pedidos_media.append(kw["headers"].get("Range"))
                return Medios(self.contenido, kw["headers"].get("Range"))
            return Resp(200, f)
        if metodo == "PATCH":
            f.update({"name": kw["json"]["name"]} if "name" in kw["json"] else {"trashed": kw["json"]["trashed"]})
            return Resp(200, f)
        if metodo == "DELETE":
            del self.files[fid]
            return Resp(204)
        raise AssertionError(f"ruta no simulada: {metodo} {url}")


class PruebasDrive(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.g = Google()
        drive._tokens.clear()
        drive._vistos.clear()
        p = mock.patch.object(drive, "_http", self.g)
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

    def grupo(self, c, nombre="Uno"):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": ["facebook"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def conectar(self, c, gid, email="lito@gmail.com", scope=SC, refresh="RT-secreto"):
        r = c.get(f"/api/drive/conectar/{gid}")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        tok = {"access_token": "AT", "refresh_token": refresh, "scope": scope, "id_token": "t"}
        with mock.patch.object(drive, "_canjear", return_value=tok), \
             mock.patch.object(auth, "_verificar_id_token", return_value={"email": email}):
            return c.get("/api/drive/oauth/callback", query_string={"code": "c", "state": state})

    def listo(self, **kw):
        """Cliente con un grupo y su Drive ya conectado."""
        c = self.cliente(**kw)
        gid = self.grupo(c)
        self.conectar(c, gid)
        return c, gid

    # ------------------------------------------------------------------ conectar
    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/drive/cuentas").status_code, 401)
        self.assertEqual(c.get("/api/drive/cuentas/x/carpeta").status_code, 401)

    def test_sin_drive_al_inicio(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertEqual(c.get("/api/drive/cuentas").get_json()["cuentas"], [{"conectado": False, "grupo_id": gid}])

    def test_conectar_guarda_cifrado_y_crea_carpetas(self):
        c = self.cliente()
        gid = self.grupo(c)
        r = self.conectar(c, gid)
        self.assertTrue(r.headers["Location"].startswith("/cuenta?drive=ok&grupo=" + gid))
        fila = self.db.uno("SELECT * FROM drive_cuentas")
        self.assertEqual(fila["email"], "lito@gmail.com")
        self.assertNotIn("RT-secreto", fila["refresh_enc"])
        self.assertEqual(cifrado.descifrar(dict(CFG), fila["refresh_enc"]), "RT-secreto")
        raiz, pub = self.g.por_nombre("DEDIKA APP"), self.g.por_nombre("YA PUBLICADOS")
        self.assertEqual((fila["root_id"], fila["publicados_id"]), (raiz, pub))
        self.assertEqual(self.g.files[pub]["parents"], [raiz])
        banco = self.g.por_nombre("BANCO DE HISTORIAS")      # nace sola con el Drive, dentro de DEDIKA APP
        self.assertEqual(self.g.files[banco]["parents"], [raiz])
        cuenta = c.get("/api/drive/cuentas").get_json()["cuentas"][0]
        self.assertTrue(cuenta["conectado"])
        self.assertEqual((cuenta["email"], cuenta["estado"]), ("lito@gmail.com", "conectado"))
        self.assertNotIn("RT-secreto", c.get("/api/drive/cuentas").get_data(as_text=True))

    def test_reconectar_reutiliza_las_carpetas(self):
        c, gid = self.listo()
        self.conectar(c, gid)
        self.assertEqual(len([f for f in self.g.files.values() if f["name"] == "DEDIKA APP"]), 1)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM drive_cuentas")["n"], 1)

    def test_estado_falso_o_cancelado(self):
        c = self.cliente()
        self.grupo(c)
        self.assertIn("estado_invalido", c.get("/api/drive/oauth/callback", query_string={"code": "c", "state": "falso"}).headers["Location"])
        self.assertIn("cancelado", c.get("/api/drive/oauth/callback", query_string={"error": "access_denied"}).headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM drive_cuentas"))

    def test_sin_permiso_de_drive_o_sin_offline(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.assertIn("faltan_permisos", self.conectar(c, gid, scope="openid email").headers["Location"])
        self.assertIn("sin_permiso_offline", self.conectar(c, gid, refresh=None).headers["Location"])
        self.assertIsNone(self.db.uno("SELECT * FROM drive_cuentas"))

    def test_una_cuenta_de_google_si_sirve_a_dos_grupos_con_carpetas_distintas(self):
        c, g1 = self.listo()
        g2 = self.grupo(c, "Dos")
        g3 = self.grupo(c, "Tres")
        self.assertTrue(self.conectar(c, g2).headers["Location"].startswith("/cuenta?drive=ok"))   # el mismo Google: ahora se permite
        self.assertTrue(self.conectar(c, g3).headers["Location"].startswith("/cuenta?drive=ok"))
        raiz = {g: self.db.uno("SELECT root_id FROM drive_cuentas WHERE grupo_id = %s", (g,))["root_id"] for g in (g1, g2, g3)}
        self.assertEqual([self.g.files[raiz[g]]["name"] for g in (g1, g2, g3)], ["DEDIKA APP", "DEDIKA APP-2", "DEDIKA APP-3"])
        self.assertEqual(len(set(raiz.values())), 3)
        # reconectar el grupo 2 conserva su carpeta; y si se libera el -2, el siguiente grupo la ocupa
        self.assertTrue(self.conectar(c, g2).headers["Location"].startswith("/cuenta?drive=ok"))
        self.assertEqual(self.db.uno("SELECT root_id FROM drive_cuentas WHERE grupo_id = %s", (g2,))["root_id"], raiz[g2])
        c.delete(f"/api/drive/cuentas/{g2}", headers=ORIGEN)
        g4 = self.grupo(c, "Cuatro")
        self.assertTrue(self.conectar(c, g4).headers["Location"].startswith("/cuenta?drive=ok"))
        self.assertEqual(self.db.uno("SELECT root_id FROM drive_cuentas WHERE grupo_id = %s", (g4,))["root_id"], raiz[g2])

    def test_no_se_conecta_el_grupo_de_otro(self):
        a = self.cliente("s1", "ana@gmail.com")
        b = self.cliente("s2", "beto@gmail.com")
        gid = self.grupo(a)
        self.assertIn("grupo_no_existe", b.get(f"/api/drive/conectar/{gid}").headers["Location"])
        self.assertEqual(b.get(f"/api/drive/cuentas/{gid}/carpeta").status_code, 404)

    def test_desconectar_revoca_y_no_borra_en_drive(self):
        c, gid = self.listo()
        r = c.delete(f"/api/drive/cuentas/{gid}", headers=ORIGEN)
        self.assertFalse(r.get_json()["cuenta"]["conectado"])
        self.assertEqual(self.g.revocados, ["RT-secreto"])
        self.assertIsNone(self.db.uno("SELECT * FROM drive_cuentas"))
        self.assertTrue(self.g.por_nombre("DEDIKA APP"))  # los archivos siguen en Drive
        self.assertEqual(c.get(f"/api/drive/cuentas/{gid}/carpeta").status_code, 409)

    # ------------------------------------------------------------------ explorar
    def test_estado_da_espacio(self):
        c, gid = self.listo()
        j = c.get(f"/api/drive/cuentas/{gid}/estado").get_json()
        self.assertEqual((j["estado"], j["usado"], j["limite"]), ("conectado", 3 * 1024 ** 3, 15 * 1024 ** 3))

    def test_lista_carpetas_archivos_y_ruta(self):
        c, gid = self.listo()
        raiz = self.g.por_nombre("DEDIKA APP")
        sub = self.g.nuevo("ASI SE HACE", raiz, carpeta=True)
        self.g.nuevo("Asi se hace Sal.mp4", sub, size=113)
        j = c.get(f"/api/drive/cuentas/{gid}/carpeta").get_json()
        self.assertEqual([x["nombre"] for x in j["ruta"]], ["DEDIKA APP"])
        self.assertEqual(sorted(x["nombre"] for x in j["carpetas"]), ["ASI SE HACE", "BANCO DE HISTORIAS", "IMAGENES", "YA PUBLICADOS"])
        self.assertEqual({x["nombre"]: x["archivos"] for x in j["carpetas"]},      # cuantos archivos tiene cada carpeta dentro
                         {"ASI SE HACE": 1, "BANCO DE HISTORIAS": 0, "IMAGENES": 0, "YA PUBLICADOS": 0})
        j = c.get(f"/api/drive/cuentas/{gid}/carpeta", query_string={"id": sub}).get_json()
        self.assertEqual([x["nombre"] for x in j["ruta"]], ["DEDIKA APP", "ASI SE HACE"])
        self.assertEqual([(a["nombre"], a["tamano"]) for a in j["archivos"]], [("Asi se hace Sal.mp4", 113)])

    def test_no_sale_de_dedika_app(self):
        c, gid = self.listo()
        fuera = self.g.nuevo("Fotos personales", "root", carpeta=True)
        self.assertEqual(c.get(f"/api/drive/cuentas/{gid}/carpeta", query_string={"id": fuera}).status_code, 403)
        self.assertEqual(c.get(f"/api/drive/cuentas/{gid}/carpeta", query_string={"id": "../x"}).status_code, 400)
        self.assertEqual(c.post(f"/api/drive/cuentas/{gid}/carpetas", json={"padre": fuera, "nombre": "X"}, headers=ORIGEN).status_code, 403)

    def test_nueva_carpeta(self):
        c, gid = self.listo()
        r = c.post(f"/api/drive/cuentas/{gid}/carpetas", json={"nombre": "  CINE   EXPRESS "}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["carpeta"]["nombre"], "CINE EXPRESS")
        self.assertEqual(self.g.files[r.get_json()["carpeta"]["id"]]["parents"], [self.g.por_nombre("DEDIKA APP")])
        self.assertEqual(c.post(f"/api/drive/cuentas/{gid}/carpetas", json={"nombre": "  "}, headers=ORIGEN).status_code, 400)

    # ------------------------------------------------------------------ vista previa
    def test_vista_previa_reenvia_tramos_sin_guardar(self):
        c, gid = self.listo()
        vid = self.g.nuevo("clip.mp4", self.g.por_nombre("DEDIKA APP"), size=len(self.g.contenido))
        url = f"/api/drive/cuentas/{gid}/archivos/{vid}/vista"
        r = c.get(url)
        self.assertEqual((r.status_code, r.data, r.headers["Accept-Ranges"]), (200, self.g.contenido, "bytes"))
        self.assertTrue(r.headers["Cache-Control"].startswith("private"))
        r = c.get(url, headers={"Range": "bytes=10-19"})
        self.assertEqual((r.status_code, r.data), (206, self.g.contenido[10:20]))
        self.assertEqual(r.headers["Content-Range"], f"bytes 10-19/{len(self.g.contenido)}")
        self.assertEqual(self.g.pedidos_media, [None, "bytes=10-19"])

    def test_vista_previa_solo_videos_dentro_de_dedika_app_y_del_usuario(self):
        c, gid = self.listo()
        raiz = self.g.por_nombre("DEDIKA APP")
        carpeta = self.g.nuevo("CINE", raiz, carpeta=True)
        fuera = self.g.nuevo("privado.mp4", "root")
        foto = self.g.nuevo("foto.jpg", raiz)
        self.g.files[foto]["mimeType"] = "image/jpeg"
        base = f"/api/drive/cuentas/{gid}/archivos/"
        self.assertEqual(c.get(base + carpeta + "/vista").status_code, 415)
        self.assertEqual(c.get(base + foto + "/vista").status_code, 415)
        self.assertEqual(c.get(base + fuera + "/vista").status_code, 403)
        self.assertEqual(c.get(base + "../x/vista").status_code, 404)
        self.assertEqual(self.g.pedidos_media, [])
        otro = self.cliente(sub="s2", email="otro@gmail.com")   # el Drive de otro usuario no se ve
        vid = self.g.nuevo("clip.mp4", raiz)
        self.assertEqual(otro.get(base + vid + "/vista").status_code, 404)
        self.assertEqual(self.cliente(sub="s3", email="x@gmail.com").get("/api/drive/cuentas/nada/archivos/a/vista").status_code, 404)

    def test_vista_previa_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.get("/api/drive/cuentas/1/archivos/a/vista").status_code, 401)

    # ------------------------------------------------------------------ subir
    def test_subida_abre_sesion_en_la_cuenta_del_grupo(self):
        c, gid = self.listo()
        sub = self.g.nuevo("ASI SE HACE", self.g.por_nombre("DEDIKA APP"), carpeta=True)
        r = c.post(f"/api/drive/cuentas/{gid}/subidas", json={"padre": sub, "nombre": "a.mp4", "tipo": "video/mp4", "tamano": 5000}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertIn("upload_id=abc", r.get_json()["url"])
        cab, cuerpo = self.g.sesiones[0]
        self.assertEqual(cuerpo, {"name": "a.mp4", "parents": [sub]})
        self.assertEqual((cab["X-Upload-Content-Length"], cab["Origin"]), ("5000", "http://localhost"))

    def test_subida_rechaza_vacio_enorme_y_fuera(self):
        c, gid = self.listo()
        pedir = lambda **d: c.post(f"/api/drive/cuentas/{gid}/subidas", json=d, headers=ORIGEN).status_code  # noqa: E731
        self.assertEqual(pedir(nombre="a.mp4", tamano=0), 400)
        self.assertEqual(pedir(nombre="a.mp4", tamano="9"), 400)
        self.assertEqual(pedir(nombre="a.mp4", tamano=11 * 1024 ** 3), 400)
        self.assertEqual(pedir(nombre="a.mp4", tamano=10, padre=self.g.nuevo("Fuera", "root", carpeta=True)), 403)
        self.assertEqual(self.g.sesiones, [])

    # ------------------------------------------------------------------ renombrar y eliminar
    def test_renombrar_y_papelera(self):
        c, gid = self.listo()
        raiz = self.g.por_nombre("DEDIKA APP")
        f = self.g.nuevo("viejo.mp4", raiz, size=10)
        r = c.patch(f"/api/drive/cuentas/{gid}/archivos/{f}", json={"nombre": "nuevo.mp4"}, headers=ORIGEN)
        self.assertEqual(r.get_json()["archivo"]["nombre"], "nuevo.mp4")
        self.assertEqual(c.delete(f"/api/drive/cuentas/{gid}/archivos/{f}", headers=ORIGEN).status_code, 200)
        self.assertTrue(self.g.files[f]["trashed"])  # a la papelera, recuperable

    def test_no_se_toca_la_estructura(self):
        c, gid = self.listo()
        for nombre in ("DEDIKA APP", "YA PUBLICADOS"):
            fid = self.g.por_nombre(nombre)
            self.assertEqual(c.patch(f"/api/drive/cuentas/{gid}/archivos/{fid}", json={"nombre": "x"}, headers=ORIGEN).status_code, 400)
            self.assertEqual(c.delete(f"/api/drive/cuentas/{gid}/archivos/{fid}", headers=ORIGEN).status_code, 400)

    def test_borrado_definitivo_solo_en_ya_publicados(self):
        c, gid = self.listo()
        raiz, pub = self.g.por_nombre("DEDIKA APP"), self.g.por_nombre("YA PUBLICADOS")
        normal, publicado = self.g.nuevo("a.mp4", raiz, size=1), self.g.nuevo("b.mp4", pub, size=1)
        self.assertEqual(c.delete(f"/api/drive/cuentas/{gid}/archivos/{normal}?definitivo=1", headers=ORIGEN).status_code, 400)
        self.assertIn(normal, self.g.files)
        self.assertEqual(c.delete(f"/api/drive/cuentas/{gid}/archivos/{publicado}?definitivo=1", headers=ORIGEN).status_code, 200)
        self.assertNotIn(publicado, self.g.files)

    # ------------------------------------------------------------------ almacenamiento
    def test_almacenamiento_suma_ya_publicados(self):
        c, gid = self.listo()
        pub = self.g.por_nombre("YA PUBLICADOS")
        sub = self.g.nuevo("Mayo", pub, carpeta=True)
        self.g.nuevo("a.mp4", pub, size=100)
        self.g.nuevo("b.mp4", sub, size=250)
        j = c.get(f"/api/drive/cuentas/{gid}/almacenamiento").get_json()
        self.assertEqual((j["total"], len(j["archivos"]), j["parcial"]), (350, 2, False))
        self.assertEqual(sorted(a["ruta"] for a in j["archivos"]), ["", "Mayo"])
        self.assertEqual(j["limite"], 15 * 1024 ** 3)

    def test_vaciar_borra_por_lotes_solo_ya_publicados(self):
        c, gid = self.listo()
        raiz, pub = self.g.por_nombre("DEDIKA APP"), self.g.por_nombre("YA PUBLICADOS")
        queda = self.g.nuevo("cola.mp4", raiz, size=1)
        for i in range(drive.LOTE_VACIAR + 5):
            self.g.nuevo(f"v{i}.mp4", pub, size=1)
        r1 = c.post(f"/api/drive/cuentas/{gid}/almacenamiento/vaciar", headers=ORIGEN).get_json()
        self.assertEqual((r1["borrados"], r1["quedan"]), (drive.LOTE_VACIAR, True))
        r2 = c.post(f"/api/drive/cuentas/{gid}/almacenamiento/vaciar", headers=ORIGEN).get_json()
        self.assertEqual((r2["borrados"], r2["quedan"]), (5, False))
        self.assertIn(queda, self.g.files)
        self.assertIn(pub, self.g.files)

    # ------------------------------------------------------------------ permiso perdido
    def test_permiso_revocado_pide_reautorizar(self):
        c, gid = self.listo()
        self.g.revocado = True
        drive._tokens.clear()
        drive._vistos.clear()
        j = c.get(f"/api/drive/cuentas/{gid}/estado").get_json()
        self.assertEqual(j["estado"], "reautorizar")
        self.assertEqual(self.db.uno("SELECT estado FROM drive_cuentas")["estado"], "reautorizar")
        r = c.get(f"/api/drive/cuentas/{gid}/carpeta")
        self.assertEqual((r.status_code, r.get_json()["reautorizar"]), (401, True))
        self.g.revocado = False  # reautorizar: se vuelve a conectar y todo sigue
        self.conectar(c, gid)
        self.assertEqual(c.get("/api/drive/cuentas").get_json()["cuentas"][0]["estado"], "conectado")


if __name__ == "__main__":
    unittest.main()
