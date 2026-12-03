"""Pruebas de publicar en YouTube con los planes de Gema. Base temporal; Drive, YouTube y Gemini simulados (no tocan nada real)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import ajustes, auth, cifrado, create_app, drive, gemini, tiktok_publicar as tp, youtube, youtube_publicar as yt  # noqa: E402
from app.db import Database, ahora, nuevo_id  # noqa: E402
from test_tiktok_publicar import CFG, DIA1, DIA2, VIDEO, DriveFalso, ORIGEN, Resp  # noqa: E402

CLAVE_GEMINI = "AIzaSyEJEMPLO-clave-de-prueba-1234"
SESION = "https://up.test/sesion1"


class YouTubeFalso:
    """Google/YouTube de mentira: renueva el token, abre la subida reanudable y recibe los trozos."""

    def __init__(self):
        self.llamadas, self.cuerpo, self.auth, self.recibido = [], None, None, b""
        self.modo = "ok"
        self.final = {"id": "yt1", "status": {"privacyStatus": "public"}}

    def __call__(self, metodo, url, **kw):
        self.llamadas.append((metodo, url))
        h = kw.get("headers") or {}
        if url == youtube.TOKEN_URL:
            return Resp(200, {"access_token": "yt-acc", "expires_in": 3600})
        if url == yt.UPLOAD_URL:
            if self.modo == "sin_red_inicio":
                raise requests.ConnectionError("sin red")
            if self.modo == "cuota":
                return Resp(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}})
            self.cuerpo, self.auth = kw["json"], h.get("Authorization")
            return Resp(200, {}, headers={"Location": SESION})
        if url == SESION:
            rango = h["Content-Range"]
            if rango.startswith("bytes */"):         # "cuanto llevas recibido"
                if self.modo == "corte_final":
                    raise requests.ConnectionError("sin red")
                return Resp(308, {}, headers={"Range": "bytes=0-%d" % (len(self.recibido) - 1)} if self.recibido else {})
            a, resto = rango.replace("bytes ", "").split("-")
            b, total = (int(x) for x in resto.split("/"))
            if self.modo == "corte_final" and b + 1 == total:
                raise requests.ConnectionError("sin red")
            if int(a) == len(self.recibido):
                self.recibido += kw["data"]
            if b + 1 == total:
                return Resp(200, self.final)
            return Resp(308, {}, headers={"Range": "bytes=0-%d" % b})
        raise AssertionError("ruta de YouTube no simulada: %s %s" % (metodo, url))


def plan(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_PLAN>\n" + json.dumps(items) + "\n</SUPER_PLAN>"


def yi(archivo, cuando=DIA1, titulo="Mi título", grupo="Uno", mode="later", **extra):
    return {"grupo": grupo, "archivo": archivo, "redes": ["youtube"],
            "youtube": {"mode": mode, "scheduled_at": None if mode == "now" else cuando, "titulo": titulo, "description": "desc",
                        "privacidad": "public", "tags": ["a", "b"], **extra}}


def sincrono(app, pid):
    yt._publicar(app, pid)


class PruebasYouTubePublicar(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.g = DriveFalso(), YouTubeFalso()
        for objetivo, valor in ((drive, self.drive), (yt, self.g), (youtube, self.g)):
            p = mock.patch.object(objetivo, "_http", valor)
            p.start()
            self.addCleanup(p.stop)
        for objetivo, nombre, valor in ((yt, "REINTENTO_SEG", 0), (yt, "CHUNK", 1000)):
            p = mock.patch.object(objetivo, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        youtube._tokens.clear()

    def cliente(self, sub="s1", email="ana@gmail.com"):
        self.app = create_app(dict(CFG), db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE_GEMINI}, headers=ORIGEN)
        return c

    def listo(self, redes=("youtube",), nombre="Uno", canal=True, **kw):
        """Cliente con un grupo que ya tiene Drive (y YouTube si canal=True) conectados, y una conversación abierta."""
        c = self.cliente(**kw)
        gid = c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]
        self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                    "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        if canal:
            self.db.run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, refresh_enc, estado, conectado, verificado) "
                        "VALUES (%s, 'UC1', 'Canal Uno', '@uno', %s, 'conectado', %s, %s)",
                        (gid, cifrado.cifrar(CFG, "refresh-yt"), ahora(), ahora()))
        conv = c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]["id"]
        return c, gid, conv

    def decir(self, c, conv, respuesta, texto="hazlo"):
        with mock.patch.object(gemini, "_llamar_gemini", return_value=(respuesta, None)) as ll:
            r = c.post(f"/api/gemini/conversaciones/{conv}/mensajes", json={"texto": texto}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.llamada = ll
        return r.get_json()["mensajes"][1]

    def confirmar(self, c, pid, **cuerpo):
        with mock.patch.object(yt, "_lanzar", side_effect=sincrono):
            return c.post(f"/api/gema/planes/{pid}/confirmar", json=cuerpo, headers=ORIGEN)

    def cancelar(self, c, conv, filtro):
        return self.decir(c, conv, "Va.\n\n<SUPER_CANCEL>\n" + json.dumps(filtro) + "\n</SUPER_CANCEL>")

    def posts(self):
        return self.db.run("SELECT * FROM youtube_posts ORDER BY programada_para, id")

    def publicar_ahora(self, c, conv, archivo="video 1.mp4", **extra):
        m = self.decir(c, conv, plan([yi(archivo, mode="now", **extra)]))
        self.confirmar(c, m["plan"]["id"])
        return m

    def meter(self, gid, estado, minutos, archivo="V1", actualizada=None):
        """Inserta una publicación directo en la base; minutos es el desfase respecto a ahora (hora local)."""
        pid = nuevo_id()
        cuando = tp._now(self.app.config["DK"]) + timedelta(minutes=minutos)
        self.db.run("INSERT INTO youtube_posts (id, grupo_id, archivo_id, archivo, titulo, descripcion, tags, privacidad, programada_para, "
                    "estado, creada, actualizada) VALUES (%s,%s,%s,%s,'t','d','','public',%s,%s,%s,%s)",
                    (pid, gid, archivo, self.drive.archivos[archivo]["name"], tp._iso(cuando), estado, ahora(), actualizada or ahora()))
        return pid

    def estado(self, pid):
        return self.db.uno("SELECT * FROM youtube_posts WHERE id = %s", (pid,))

    # ------------------------------------------------------------------ proponer: nada se ejecuta
    def test_propuesta_de_youtube_arma_tarjeta_y_no_sube_nada(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4", titulo="Receta fácil")]))
        paso = m["plan"]["pasos"][0]
        self.assertEqual((paso["red"], paso["archivo"], paso["titulo"], paso["texto"], paso["privacy"]),
                         ("youtube", "video 1.mp4", "Receta fácil", "desc", "public"))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.g.llamadas, [])
        self.assertEqual(self.drive.descargas, [])

    def test_gemini_ve_youtube_la_cuota_y_lo_programado(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4")]))
        self.confirmar(c, m["plan"]["id"])
        self.decir(c, conv, "ok")
        estado = self.llamada.call_args[0][2]
        self.assertIn("PROGRAMADO en YouTube para 2099-01-01 10:00", estado)
        self.assertIn("YouTube de este grupo", estado)
        self.assertIn("1 de 100", estado)

    def test_se_rechaza_lo_que_no_corresponde(self):
        c, gid, conv = self.listo()
        casos = {
            "titulo largo": (yi("video 1.mp4", titulo="x" * 101), "el título pasa de 100"),
            "sin hora": (yi("video 1.mp4", cuando=None), "falta la hora"),
            "hora pasada": (yi("video 1.mp4", cuando="2000-01-01T10:00:00"), "ya pasó"),
        }
        for nombre, (item, esperado) in casos.items():
            with self.subTest(nombre):
                m = self.decir(c, conv, plan([item]))
                self.assertNotIn("plan", m)
                self.assertIn(esperado, m["texto"])

    def test_sin_canal_o_por_reautorizar_no_se_propone(self):
        c, gid, conv = self.listo(canal=False)
        m = self.decir(c, conv, plan([yi("video 1.mp4")]))
        self.assertNotIn("plan", m)
        self.assertIn("no tiene YouTube conectado", m["texto"])
        self.db.run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, refresh_enc, estado, conectado, verificado) "
                    "VALUES (%s, 'UC1', 'Canal', '@u', %s, 'reautorizar', %s, %s)", (gid, cifrado.cifrar(CFG, "r"), ahora(), ahora()))
        m = self.decir(c, conv, plan([yi("video 1.mp4")]))
        self.assertNotIn("plan", m)
        self.assertIn("volver a autorizarse", m["texto"])

    def test_youtube_no_tiene_limite_de_una_por_dia(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4", DIA1), yi("video 2.mp4", DIA1)]))
        self.assertEqual(len(m["plan"]["pasos"]), 2)
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual([p["estado"] for p in self.posts()], ["programado", "programado"])

    def test_no_repite_un_video_salvo_que_se_pida_reintentar(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4")]))
        self.confirmar(c, m["plan"]["id"])
        otra = self.decir(c, conv, plan([yi("video 1.mp4", DIA2)]))
        self.assertNotIn("plan", otra)
        self.assertIn("ya salió o ya está programado", otra["texto"])
        forzada = self.decir(c, conv, plan([yi("video 1.mp4", DIA2, reintentar=True)]))
        self.assertEqual(len(forzada["plan"]["pasos"]), 1)

    # ------------------------------------------------------------------ programar
    def test_programar_sube_ya_y_queda_programado_en_youtube(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4", titulo="Mi <título>")]))
        r = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(r["estado"], "terminado")
        p = self.posts()[0]
        self.assertEqual((p["estado"], p["titulo"], p["tags"], p["privacidad"]), ("programado", "Mi título", "a,b", "public"))
        self.assertEqual(self.drive.descargas, ["V1"])
        self.assertTrue(p["video_id"])

    def test_sin_titulo_se_usa_el_nombre_del_archivo(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4", titulo="")]))
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual(self.posts()[0]["titulo"], "video 1")

    def test_se_puede_corregir_el_titulo_en_la_tarjeta(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4")]))
        self.confirmar(c, m["plan"]["id"], ediciones={"p1": {"titulo": "Título nuevo"}})
        self.assertEqual(self.posts()[0]["titulo"], "Título nuevo")

    # ------------------------------------------------------------------ publicar
    def test_publicar_ahora_completo_y_mueve_a_ya_publicados(self):
        c, gid, conv = self.listo()
        self.publicar_ahora(c, conv, titulo="Receta fácil")
        p = self.posts()[0]
        self.assertEqual((p["estado"], p["url"], p["video_id"]), ("publicado", "https://youtu.be/yt1", "yt1"))
        self.assertEqual(self.g.recibido, VIDEO)                                   # llegó el video de Drive, completo y en trozos
        self.assertEqual(self.g.auth, "Bearer yt-acc")
        self.assertEqual(self.g.cuerpo["snippet"]["title"], "Receta fácil")
        self.assertEqual(self.g.cuerpo["snippet"]["tags"], ["a", "b"])
        self.assertEqual(self.g.cuerpo["status"], {"privacyStatus": "public", "selfDeclaredMadeForKids": False})   # sin publishAt
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])
        self.assertGreater(len([x for x in self.g.llamadas if x[1] == SESION]), 1)

    def test_no_se_mueve_hasta_salir_en_todas_las_redes_del_grupo(self):
        c, gid, conv = self.listo(redes=("tiktok", "youtube"))
        self.publicar_ahora(c, conv)
        p = self.posts()[0]
        self.assertEqual(p["estado"], "publicado")
        self.assertIn("hasta salir también en TikTok", p["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_si_youtube_cambia_la_privacidad_se_avisa(self):
        c, gid, conv = self.listo()
        self.g.final = {"id": "yt1", "status": {"privacyStatus": "private"}}
        self.publicar_ahora(c, conv)
        self.assertIn("lo dejó «private» aunque pediste «public»", self.posts()[0]["mensaje"])

    def test_falla_de_cuota_queda_fallido_y_no_se_mueve(self):
        c, gid, conv = self.listo()
        self.g.modo = "cuota"
        self.publicar_ahora(c, conv)
        p = self.posts()[0]
        self.assertEqual(p["estado"], "fallido")
        self.assertIn("límite diario de la cuota", p["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_corte_antes_de_empezar_queda_fallido_y_se_puede_reintentar(self):
        c, gid, conv = self.listo()
        self.g.modo = "sin_red_inicio"
        self.publicar_ahora(c, conv)
        p = self.posts()[0]
        self.assertEqual(p["estado"], "fallido")
        self.assertIn("No salió nada", p["mensaje"])
        self.g.modo = "ok"
        yt._publicar(self.app, p["id"]) if yt._tomar(self.db, p["id"]) else self.fail("no se pudo retomar")
        self.assertEqual(self.estado(p["id"])["estado"], "publicado")

    def test_corte_al_terminar_de_subir_queda_sin_confirmar_y_no_se_reintenta_solo(self):
        c, gid, conv = self.listo()
        self.g.modo = "corte_final"
        self.publicar_ahora(c, conv)
        p = self.posts()[0]
        self.assertEqual(p["estado"], "sin_confirmar")
        self.assertIn("revisa YouTube antes de reintentar", p["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])
        with mock.patch.object(yt, "_lanzar") as lanzar:
            yt.tick(self.app)
        lanzar.assert_not_called()
        self.assertEqual(self.estado(p["id"])["estado"], "sin_confirmar")

    def test_la_cuota_diaria_del_proyecto_frena_la_siguiente(self):
        c, gid, conv = self.listo()
        self.app.config["DK"]["YOUTUBE_CUOTA_DIA"] = 1
        self.publicar_ahora(c, conv, "video 1.mp4")
        self.publicar_ahora(c, conv, "video 2.mp4")
        estados = {p["archivo"]: p for p in self.posts()}
        self.assertEqual(estados["video 1.mp4"]["estado"], "publicado")
        self.assertEqual(estados["video 2.mp4"]["estado"], "fallido")
        self.assertIn("máximo de la cuota diaria", estados["video 2.mp4"]["mensaje"])

    # ------------------------------------------------------------------ reloj
    def test_tick_dispara_la_que_ya_toca_y_no_la_futura(self):
        c, gid, conv = self.listo()
        ya = self.meter(gid, "programado", -1, "V1")
        luego = self.meter(gid, "programado", 120, "V2")
        with mock.patch.object(yt, "_lanzar", side_effect=sincrono):
            yt.tick(self.app)
            yt.tick(self.app)                      # una segunda vuelta no la dispara otra vez
        self.assertEqual(self.estado(ya)["estado"], "publicado")
        self.assertEqual(self.estado(luego)["estado"], "programado")
        self.assertEqual(len([x for x in self.g.llamadas if x[1] == yt.UPLOAD_URL]), 1)

    def test_tick_marca_vencida_la_que_paso_la_tolerancia_y_no_sale_sola(self):
        c, gid, conv = self.listo()
        vieja = self.meter(gid, "programado", -300, "V1")
        with mock.patch.object(yt, "_lanzar") as lanzar:
            yt.tick(self.app)
        lanzar.assert_not_called()
        self.assertEqual(self.estado(vieja)["estado"], "vencido")

    def test_tick_no_reintenta_fallidas(self):
        c, gid, conv = self.listo()
        f = self.meter(gid, "fallido", -5, "V1")
        with mock.patch.object(yt, "_lanzar") as lanzar:
            yt.tick(self.app)
        lanzar.assert_not_called()
        self.assertEqual(self.estado(f)["estado"], "fallido")

    def test_tick_da_por_interrumpida_la_subida_vieja_sin_reintentar(self):
        c, gid, conv = self.listo()
        s = self.meter(gid, "subiendo", -5, "V1", actualizada="2000-01-01T00:00:00Z")
        with mock.patch.object(yt, "_lanzar") as lanzar:
            yt.tick(self.app)
        lanzar.assert_not_called()
        self.assertEqual(self.estado(s)["estado"], "sin_confirmar")

    def test_sin_canal_a_su_hora_queda_vencido_y_no_se_pierde(self):
        c, gid, conv = self.listo()
        pid = self.meter(gid, "programado", -1, "V1")
        self.db.run("DELETE FROM youtube_cuentas WHERE grupo_id = %s", (gid,))
        with mock.patch.object(yt, "_lanzar", side_effect=sincrono):
            yt.tick(self.app)
        p = self.estado(pid)
        self.assertEqual(p["estado"], "vencido")
        self.assertIn("el plan sigue aquí", p["mensaje"])
        self.assertEqual(self.drive.descargas, [])

    # ------------------------------------------------------------------ cancelar
    def test_lo_programado_en_youtube_no_se_cancela_desde_la_app(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([yi("video 1.mp4"), yi("video 2.mp4", DIA2)]))
        self.confirmar(c, m["plan"]["id"])
        k = self.cancelar(c, conv, {"grupo": "Uno", "redes": ["youtube"]})
        self.assertEqual([p["red"] for p in k["plan"]["pasos"]], ["youtube", "youtube"])
        self.assertEqual(self.confirmar(c, k["plan"]["id"]).get_json()["plan"]["estado"], "parcial")
        self.assertEqual([p["estado"] for p in self.posts()], ["programado", "programado"])

    def test_cancelar_no_toca_lo_que_ya_se_esta_subiendo(self):
        c, gid, conv = self.listo()
        a = self.meter(gid, "programado", 60, "V1")
        b = self.meter(gid, "programado", 120, "V2")
        k = self.cancelar(c, conv, {"grupo": "Uno"})
        self.db.run("UPDATE youtube_posts SET estado = 'subiendo' WHERE id = %s", (a,))     # arrancó entre proponer y confirmar
        p = self.confirmar(c, k["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["estado"], "parcial")
        self.assertEqual((self.estado(a)["estado"], self.estado(b)["estado"]), ("subiendo", "cancelado"))


if __name__ == "__main__":
    unittest.main()
