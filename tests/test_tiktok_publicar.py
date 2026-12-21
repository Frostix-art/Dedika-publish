"""Pruebas de publicar y programar en TikTok. Base temporal, Drive y BulkPublish simulados: no toca ninguna cuenta real."""
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import auth, cifrado, create_app, drive, tiktok, tiktok_publicar as tp  # noqa: E402
from app.db import Database, ahora, nuevo_id  # noqa: E402

ORIGEN = {"Origin": "http://localhost"}
CFG = {"SECRET_KEY": "k" * 32, "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "sec", "APP_URL": "",
       "ADMIN_EMAILS": set(), "REGISTRO_ABIERTO": True, "SESION_DIAS": 30,
       "AGENTES_COBRO": False}      # las pruebas de siempre no pagan; tests/test_agentes_pago.py lo enciende
KEY = "bp_clave-secreta-de-prueba-1234"
VIDEO = b"\x00\x01" * 1500            # 3000 bytes: pasa el minimo de 1 KB
DIA1, DIA2 = "2099-01-01T10:00:00", "2099-01-01T11:00:00"


class Resp:
    def __init__(self, estado=200, datos=None, contenido=None, headers=None):
        self.status_code, self._d, self.headers = estado, datos, headers or {}
        self.content = contenido if contenido is not None else b"{}"
        self.text = ""

    def json(self):
        if self._d is None:
            raise ValueError("sin json")
        return self._d

    def iter_content(self, n):
        yield self.content


class DriveFalso:
    """Drive de mentira: DEDIKA APP (ROOT) con YA PUBLICADOS (PUB) dentro, y archivos con padres."""

    def __init__(self):
        self.archivos = {
            "ROOT": {"name": "DEDIKA APP", "parents": [], "mimeType": drive.CARPETA},
            "PUB": {"name": "YA PUBLICADOS", "parents": ["ROOT"], "mimeType": drive.CARPETA},
            "V1": {"name": "video 1.mp4", "parents": ["ROOT"], "mimeType": "video/mp4", "size": str(len(VIDEO)), "contenido": VIDEO},
            "V2": {"name": "video 2.mp4", "parents": ["ROOT"], "mimeType": "video/mp4", "size": str(len(VIDEO)), "contenido": VIDEO},
            "NOTA": {"name": "notas.txt", "parents": ["ROOT"], "mimeType": "text/plain", "size": "10"},
            "VIEJO": {"name": "viejo.mp4", "parents": ["PUB"], "mimeType": "video/mp4", "size": str(len(VIDEO)), "contenido": VIDEO},
            "AJENO": {"name": "ajeno.mp4", "parents": ["OTRA"], "mimeType": "video/mp4", "size": str(len(VIDEO)), "contenido": VIDEO},
            "OTRA": {"name": "otra carpeta", "parents": [], "mimeType": drive.CARPETA},
        }
        self.descargas = []

    def __call__(self, metodo, url, **kw):
        p = kw.get("params") or {}
        if url == drive.TOKEN_URL:
            return Resp(200, {"access_token": "acc", "expires_in": 3600})
        if url == drive.API + "/files" and metodo == "GET":
            padre = p["q"].split("'")[1]
            hijos = [dict(id=i, **{k: v for k, v in f.items() if k != "contenido"}) for i, f in self.archivos.items()
                     if padre in f["parents"]]
            return Resp(200, {"files": hijos})
        if url.startswith(drive.API + "/files/"):
            fid = url.rsplit("/", 1)[1]
            f = self.archivos.get(fid)
            if not f:
                return Resp(404, {})
            if metodo == "PATCH":
                if "addParents" in p:
                    f["parents"] = [x for x in f["parents"] if x not in p.get("removeParents", "").split(",")] + [p["addParents"]]
                return Resp(200, {"id": fid})
            if p.get("alt") == "media":
                self.descargas.append(fid)
                return Resp(200, contenido=f["contenido"])
            return Resp(200, {"id": fid, "name": f["name"], "parents": f["parents"], "size": f.get("size"),
                              "trashed": f.get("trashed", False)})
        raise AssertionError(f"ruta de Drive no simulada: {metodo} {url}")


class BulkFalso:
    """BulkPublish de mentira: guarda lo que se sube y contesta como la API real."""

    def __init__(self):
        self.llamadas, self.subidos, self.estado_final, self.falla = [], [], "published", None
        self.partes, self.completo, self.abortado, self.falla_parte = [], None, False, False

    def __call__(self, metodo, url, **kw):
        ruta = url.replace(tp.BASE, "")
        self.llamadas.append((metodo, ruta))
        if self.falla and self.falla == ruta:
            raise requests.ConnectionError("sin red")
        if metodo == "PUT":                      # parte de una subida grande, directo al almacenamiento (sin credenciales)
            assert "Authorization" not in (kw.get("headers") or {})
            if self.falla_parte:
                return Resp(500, {})
            self.partes.append(kw["data"])
            return Resp(200, {}, headers={"ETag": '"e%d"' % len(self.partes)})
        if ruta == "/api/media/multipart/create":
            self.creado = kw["json"]
            return Resp(200, {"r2Key": "k", "uploadId": "u", "partSize": 1000,
                              "partUrls": ["https://r2.test/parte/%d" % i for i in range(1, 4)]})
        if ruta == "/api/media/multipart/complete":
            self.completo = kw["json"]
            return Resp(200, {"file": {"id": "m9"}})
        if ruta == "/api/media/multipart/abort":
            self.abortado = True
            return Resp(200, {})
        if ruta == "/api/media":
            self.subidos.append(kw["files"]["file"][1].read())
            return Resp(200, {"file": {"id": "m1"}})
        if ruta == "/api/posts" and metodo == "POST":
            self.cuerpo = kw["json"]
            return Resp(200, {"id": "p1"})
        if ruta == "/api/posts/p1/publish":
            return Resp(200, {})
        if ruta == "/api/posts/p1":
            return Resp(200, {"post": {"postPlatforms": [{"status": self.estado_final, "platformUrl": "https://tiktok.com/@x/1",
                                                          "errorMessage": "TikTok dijo que no"}]}})
        raise AssertionError(f"ruta de BulkPublish no simulada: {metodo} {ruta}")


def canales(metodo, url, **kw):
    return Resp(200, {"channels": [{"id": 11, "platform": "tiktok", "username": "cine_express"}]})


class PruebasPublicar(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.bp = DriveFalso(), BulkFalso()
        self.inline = []
        for objetivo, falso in ((drive, "_http"), (tp, "_http"), (tiktok, "_http")):
            valor = {drive: self.drive, tp: self.bp, tiktok: canales}[objetivo]
            p = mock.patch.object(objetivo, falso, valor)
            p.start()
            self.addCleanup(p.stop)
        for nombre, valor in (("ESPERA_SEG", 0), ("REINTENTO_SEG", 0)):
            p = mock.patch.object(tp, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(tiktok, "puede_conectar_tiktok", lambda u: True)   # la restriccion de correo se prueba en test_tiktok.py
        p.start()
        self.addCleanup(p.stop)
        tp._visto.clear()

    def cliente(self, sub="s1", email="ana@gmail.com"):
        self.app = create_app(dict(CFG), db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def listo(self, redes=("tiktok",), **kw):
        """Cliente con un grupo que ya tiene TikTok y Drive conectados."""
        c = self.cliente(**kw)
        gid = c.post("/api/grupos", json={"nombre": "Uno", "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]
        c.put(f"/api/tiktok/cuentas/{gid}", json={"api_key": KEY}, headers=ORIGEN)
        self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                    "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        return c, gid

    def url(self, gid, resto=""):
        return f"/api/tiktok/cuentas/{gid}/{resto}".rstrip("/")

    def programar(self, c, gid, archivo="V1", cuando=DIA1, **extra):
        return c.post(self.url(gid, "publicaciones"), json={"archivo_id": archivo, "cuando": cuando, **extra}, headers=ORIGEN)

    def meter(self, gid, estado, minutos, archivo="V1", bp_id=None, actualizada=None):
        """Inserta una publicacion directo en la base; minutos es el desfase respecto a ahora (hora local)."""
        pid = nuevo_id()
        cuando = tp._now(self.app.config["DK"]) + timedelta(minutes=minutos)
        self.db.run("INSERT INTO tiktok_posts (id, grupo_id, archivo_id, archivo, caption, privacy, programada_para, dia, estado, "
                    "bp_post_id, creada, actualizada) VALUES (%s,%s,%s,%s,'hola',%s,%s,%s,%s,%s,%s,%s)",
                    (pid, gid, archivo, self.drive.archivos[archivo]["name"], tp.PRIVACIES[0], tp._iso(cuando),
                     cuando.strftime("%Y-%m-%d"), estado, bp_id, ahora(), actualizada or ahora()))
        return pid

    def estado(self, pid):
        return self.db.uno("SELECT * FROM tiktok_posts WHERE id = %s", (pid,))

    # ------------------------------------------------------------------ cola
    def test_cola_solo_muestra_videos_sueltos(self):
        c, gid = self.listo()
        j = c.get(self.url(gid, "cola")).get_json()
        self.assertEqual({v["nombre"] for v in j["videos"]}, {"video 1.mp4", "video 2.mp4"})   # ni notas.txt ni YA PUBLICADOS
        self.assertTrue(j["hoy"]["libre"])

    def test_sin_tiktok_o_ajeno_no_se_puede(self):
        c, gid = self.listo()
        otro = self.cliente(sub="s2", email="beto@gmail.com")
        self.assertEqual(otro.get(self.url(gid, "cola")).status_code, 404)
        self.assertEqual(self.programar(otro, gid).status_code, 404)
        c2 = self.cliente(sub="s3", email="cami@gmail.com")
        g2 = c2.post("/api/grupos", json={"nombre": "Sin", "redes": ["tiktok"]}, headers=ORIGEN).get_json()["grupo"]["id"]
        self.assertEqual(c2.get(self.url(g2, "cola")).status_code, 409)

    # ------------------------------------------------------------------ programar (todo local hasta la hora)
    def test_programar_no_toca_drive_ni_bulkpublish(self):
        c, gid = self.listo()
        self.drive.descargas.clear()
        r = self.programar(c, gid)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["publicacion"]["estado"], "programado")
        self.assertEqual(self.bp.llamadas, [])             # nada salio hacia BulkPublish
        self.assertEqual(self.drive.descargas, [])         # el video no se bajo de Drive
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_programar_valida(self):
        c, gid = self.listo()
        self.assertEqual(self.programar(c, gid, cuando="mañana").status_code, 400)
        pasado = tp._iso(tp._now(self.app.config["DK"]) + timedelta(minutes=1))
        self.assertEqual(self.programar(c, gid, cuando=pasado).status_code, 400)
        self.assertEqual(self.programar(c, gid, archivo="NOTA").status_code, 400)     # no es video
        self.assertEqual(self.programar(c, gid, archivo="VIEJO").status_code, 409)    # ya esta en YA PUBLICADOS
        self.assertEqual(self.programar(c, gid, archivo="AJENO").status_code, 403)    # fuera de DEDIKA APP

    def test_una_por_dia_y_no_repetir_video(self):
        c, gid = self.listo()
        self.assertEqual(self.programar(c, gid, "V1", DIA1).status_code, 201)
        self.assertEqual(self.programar(c, gid, "V2", DIA2).status_code, 409)         # mismo dia
        self.assertEqual(self.programar(c, gid, "V1", "2099-01-02T10:00:00").status_code, 409)   # mismo video
        self.assertEqual(self.programar(c, gid, "V2", "2099-01-02T10:00:00").status_code, 201)
        self.assertEqual(self.programar(c, gid, "V2", DIA2, forzar=True).status_code, 201)       # reintento pedido a mano

    def test_cancelar_libera_el_dia(self):
        c, gid = self.listo()
        pid = self.programar(c, gid).get_json()["publicacion"]["id"]
        self.assertEqual(c.post(self.url(gid, f"publicaciones/{pid}/cancelar"), headers=ORIGEN).status_code, 200)
        self.assertEqual(self.estado(pid)["estado"], "cancelado")
        self.assertEqual(c.post(self.url(gid, f"publicaciones/{pid}/cancelar"), headers=ORIGEN).status_code, 404)
        self.assertEqual(self.programar(c, gid, "V2", DIA2).status_code, 201)

    def test_desconectar_o_cambiar_la_key_no_cancela_nada(self):
        c, gid = self.listo()
        pid = self.programar(c, gid).get_json()["publicacion"]["id"]
        r = c.put(f"/api/tiktok/cuentas/{gid}", json={"api_key": "bp_otra-key-de-prueba-0000"}, headers=ORIGEN)   # cambiar la key
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.estado(pid)["estado"], "programado")
        c.delete(f"/api/tiktok/cuentas/{gid}", headers=ORIGEN)                                                    # desconectar
        self.assertEqual(self.estado(pid)["estado"], "programado")

    def test_sin_cuenta_a_la_hora_queda_vencido_y_se_publica_al_reconectar(self):
        c, gid = self.listo()
        pid = self.meter(gid, "programado", -5)
        c.delete(f"/api/tiktok/cuentas/{gid}", headers=ORIGEN)
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            tp.tick(self.app)
        p = self.estado(pid)
        self.assertEqual(p["estado"], "vencido")                 # no se perdio ni se cancelo
        self.assertIn("conéctalo", p["mensaje"].lower())
        self.assertEqual(self.bp.llamadas, [])
        c.put(f"/api/tiktok/cuentas/{gid}", json={"api_key": KEY}, headers=ORIGEN)
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            self.assertEqual(c.post(self.url(gid, f"publicaciones/{pid}/publicar"), headers=ORIGEN).status_code, 200)
        self.assertEqual(self.estado(pid)["estado"], "publicado")
    # ------------------------------------------------------------------ publicar
    def test_publicar_ahora_completo_y_mueve_a_ya_publicados(self):
        c, gid = self.listo()
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            r = c.post(self.url(gid, "publicaciones"), json={"archivo_id": "V1", "caption": "mi video", "privacy": "SELF_ONLY"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((p["estado"], p["url"]), ("publicado", "https://tiktok.com/@x/1"))
        self.assertEqual(self.bp.subidos, [VIDEO])                                   # llego el video de Drive, completo
        self.assertEqual(self.bp.cuerpo["content"], "mi video")
        self.assertEqual(self.bp.cuerpo["channels"], [{"channelId": 11, "platform": "tiktok"}])
        self.assertEqual(self.bp.cuerpo["platformSpecific"]["tiktok"]["privacyLevel"], "SELF_ONLY")
        self.assertEqual(self.bp.cuerpo["status"], "draft")                          # nunca status=scheduled de BulkPublish
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])
        self.assertFalse(c.get(self.url(gid, "cola")).get_json()["hoy"]["libre"])    # hoy ya salio su publicacion

    def test_falla_de_tiktok_queda_fallido_y_no_se_mueve(self):
        c, gid = self.listo()
        self.bp.estado_final = "failed"
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((p["estado"], p["mensaje"]), ("fallido", "TikTok dijo que no"))
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_corte_antes_de_publicar_queda_fallido_y_se_puede_reintentar(self):
        c, gid = self.listo()
        self.bp.falla = "/api/media"
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual(p["estado"], "fallido")                  # nada salio a TikTok: se puede volver a intentar
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
            self.assertFalse(lanzar.called)                       # pero nunca solo
        self.bp.falla = None
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            self.assertEqual(c.post(self.url(gid, f"publicaciones/{p['id']}/publicar"), headers=ORIGEN).status_code, 200)
        self.assertEqual(self.estado(p["id"])["estado"], "publicado")

    def test_corte_al_publicar_no_duplica_ni_resube(self):
        c, gid = self.listo()
        self.bp.falla = "/api/posts/p1/publish"
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((p["estado"], p["bp_post_id"]), ("publicando", "p1"))     # con post creado: solo se vuelve a consultar
        self.bp.estado_final = "processing"
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
        self.assertFalse(lanzar.called)
        self.assertEqual(sum(1 for m, r in self.bp.llamadas if r == "/api/media"), 1)
        self.assertEqual(self.estado(p["id"])["estado"], "publicando")
    def test_publicar_ahora_una_vencida(self):
        c, gid = self.listo()
        self.app.config["DK"]
        pid = self.meter(gid, "vencido", -120)
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            r = c.post(self.url(gid, f"publicaciones/{pid}/publicar"), headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.estado(pid)["estado"], "publicado")

    def test_publicar_ahora_avisa_si_el_dia_esta_usado_y_se_puede_forzar_sin_tocar_otros_planes(self):
        c, gid = self.listo()
        usada = self.meter(gid, "publicado", 0, archivo="V2")
        otro_plan = self.meter(gid, "programado", 60 * 24 + 30, archivo="VIEJO")
        pid = self.meter(gid, "vencido", -120)
        r = c.post(self.url(gid, f"publicaciones/{pid}/publicar"), headers=ORIGEN)
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.get_json()["puede_forzar"])
        self.assertEqual(self.estado(pid)["estado"], "vencido")
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            r = c.post(self.url(gid, f"publicaciones/{pid}/publicar"), json={"forzar": True}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.estado(pid)["estado"], "publicado")
        self.assertEqual(self.estado(usada)["estado"], "publicado")           # nada de lo demas se toca
        self.assertEqual(self.estado(otro_plan)["estado"], "programado")
    # ------------------------------------------------------------------ el reloj
    def test_tick_dispara_la_que_ya_toca(self):
        c, gid = self.listo()
        pid = self.meter(gid, "programado", -5)
        futura = self.meter(gid, "programado", 90, archivo="V2")
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
        lanzar.assert_called_once_with(self.app, pid)
        self.assertEqual(self.estado(pid)["estado"], "subiendo")
        self.assertEqual(self.estado(futura)["estado"], "programado")

    def test_tick_no_dispara_dos_veces(self):
        c, gid = self.listo()
        self.meter(gid, "programado", -5)
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
            tp.tick(self.app)
        self.assertEqual(lanzar.call_count, 1)

    def test_tick_marca_vencida_la_que_paso_la_tolerancia_y_no_sale_sola(self):
        c, gid = self.listo()
        pid = self.meter(gid, "programado", -(tp._tolerancia(self.app.config["DK"]) + 60))
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
        self.assertFalse(lanzar.called)
        self.assertEqual(self.estado(pid)["estado"], "vencido")
        self.assertEqual(self.bp.llamadas, [])

    def test_tick_no_reintenta_fallidas(self):
        c, gid = self.listo()
        pid = self.meter(gid, "fallido", -5)
        with mock.patch.object(tp, "_lanzar") as lanzar:
            tp.tick(self.app)
        self.assertFalse(lanzar.called)
        self.assertEqual(self.estado(pid)["estado"], "fallido")

    def test_tick_retoma_una_que_quedo_publicando(self):
        c, gid = self.listo()
        pid = self.meter(gid, "publicando", -5, bp_id="p1")
        tp.tick(self.app)
        self.assertEqual(self.estado(pid)["estado"], "publicado")
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])

    def test_tick_da_por_interrumpida_la_subida_vieja(self):
        c, gid = self.listo()
        vieja = "2000-01-01T00:00:00Z"
        sin_post = self.meter(gid, "subiendo", -5, archivo="V1", actualizada=vieja)
        con_post = self.meter(gid, "subiendo", -5, archivo="V2", bp_id="p1", actualizada=vieja)
        tp.tick(self.app)
        self.assertEqual(self.estado(sin_post)["estado"], "fallido")
        self.assertEqual(self.estado(con_post)["estado"], "publicado")   # tenia post: se volvio a consultar

    # ------------------------------------------------------------------ videos grandes: por partes
    def grande(self):
        """Hace que VIDEO (3000 bytes) cuente como 'grande': mas de 2000 bytes se sube en partes de 1000."""
        for nombre, valor in (("MAX_UPLOAD", 2000), ("PARTE", 1000)):
            p = mock.patch.object(tp, nombre, valor)
            p.start()
            self.addCleanup(p.stop)

    def test_video_grande_se_sube_por_partes(self):
        self.grande()
        c, gid = self.listo()
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual(p["estado"], "publicado")
        self.assertEqual(b"".join(self.bp.partes), VIDEO)                                   # llegaron las 3 partes, completas y en orden
        self.assertEqual(len(self.bp.partes), 3)
        self.assertEqual(self.bp.creado, {"contentType": "video/mp4", "sizeBytes": len(VIDEO)})
        self.assertEqual(self.bp.completo["parts"], [{"partNumber": i, "etag": '"e%d"' % i} for i in (1, 2, 3)])
        self.assertEqual(self.bp.cuerpo["mediaFiles"], ["m9"])
        self.assertIs(self.bp.cuerpo["deleteMediaAfterPublish"], True)   # BulkPublish borra el video al publicar
        self.assertNotIn(("POST", "/api/media"), self.bp.llamadas)                           # no uso la subida simple

    def test_falla_una_parte_se_cancela_la_subida_y_el_plan_no_se_pierde(self):
        self.grande()
        c, gid = self.listo()
        self.bp.falla_parte = True
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual(p["estado"], "fallido")
        self.assertTrue(self.bp.abortado)
        self.assertNotIn(("POST", "/api/posts"), self.bp.llamadas)                           # nunca se creo el post
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])
        self.bp.falla_parte = False
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
            self.assertEqual(c.post(self.url(gid, f"publicaciones/{p['id']}/publicar"), headers=ORIGEN).status_code, 200)
        self.assertEqual(self.estado(p["id"])["estado"], "publicado")

    def test_video_mas_pesado_que_el_maximo_no_cancela_el_plan(self):
        c, gid = self.listo()
        with mock.patch.object(tp, "_max_bytes", return_value=2000):                        # VIDEO pesa 3000
            r = self.programar(c, gid)
            self.assertEqual(r.status_code, 201)
            self.assertIn("máximo", r.get_json()["aviso"])                                  # se avisa, pero el plan queda guardado
            pid = r.get_json()["publicacion"]["id"]
            with mock.patch.object(tp, "_lanzar", side_effect=lambda app, i: tp._publicar(app, i)):
                c.post(self.url(gid, f"publicaciones/{pid}/publicar"), headers=ORIGEN)
        p = self.estado(pid)
        self.assertEqual(p["estado"], "fallido")                                            # nunca 'cancelado'
        self.assertIn("máximo", p["mensaje"])
        self.assertEqual(self.bp.llamadas, [])

    # ------------------------------------------------------------------ las 3 fases: facebook, youtube y tiktok
    def test_no_se_mueve_hasta_salir_en_todas_las_redes_del_grupo(self):
        c, gid = self.listo(redes=("tiktok", "youtube", "facebook"))
        with mock.patch.object(tp, "_lanzar", side_effect=lambda app, pid: tp._publicar(app, pid)):
            self.programar(c, gid, cuando=None)
        p = self.db.uno("SELECT * FROM tiktok_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual(p["estado"], "publicado")                                          # en TikTok ya salio...
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])                    # ...pero se queda donde esta
        self.assertIn("Facebook", p["mensaje"])
        self.assertIn("YouTube", p["mensaje"])
        video = next(v for v in c.get(self.url(gid, "cola")).get_json()["videos"] if v["id"] == "V1")
        self.assertEqual((video["redes_publicadas"], video["redes_faltan"]), (["tiktok"], ["facebook", "youtube"]))
        r = c.put(f"/api/grupos/{gid}/videos/V1/redes/youtube", headers=ORIGEN).get_json()
        self.assertEqual((r["estado"], r["faltan"]), ("faltan", ["facebook"]))
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])
        r = c.put(f"/api/grupos/{gid}/videos/V1/redes/facebook", headers=ORIGEN).get_json()
        self.assertEqual((r["estado"], r["faltan"]), ("movido", []))
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])

    def test_marcar_a_mano_valida_y_se_puede_desmarcar(self):
        c, gid = self.listo(redes=("tiktok", "youtube"))
        self.assertEqual(c.put(f"/api/grupos/{gid}/videos/V1/redes/facebook", headers=ORIGEN).status_code, 400)   # el grupo no usa facebook
        self.assertEqual(c.put(f"/api/grupos/{gid}/videos/AJENO/redes/youtube", headers=ORIGEN).status_code, 403)  # fuera de DEDIKA APP
        self.assertEqual(self.cliente(sub="s2", email="beto@gmail.com").put(f"/api/grupos/{gid}/videos/V1/redes/youtube", headers=ORIGEN).status_code, 404)
        c.put(f"/api/grupos/{gid}/videos/V1/redes/youtube", headers=ORIGEN)
        j = c.delete(f"/api/grupos/{gid}/videos/V1/redes/youtube", headers=ORIGEN).get_json()
        self.assertEqual(j["publicadas"], [])
        self.assertEqual(c.get(f"/api/grupos/{gid}/videos/V1/redes").get_json()["faltan"], ["youtube", "tiktok"])


if __name__ == "__main__":
    unittest.main()
