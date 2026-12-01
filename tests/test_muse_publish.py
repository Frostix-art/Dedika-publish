"""Pruebas de Muse Publish (solo administradores). Base SQLite temporal; Drive, YouTube, Facebook y Gemini simulados (no tocan nada real)."""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import ajustes, auth, cifrado, create_app, drive, facebook_publicar as fbp, muse_publish as mp, publicados, tiktok_oficial as tto, tiktok_publicar as tp, youtube, youtube_publicar as ytp  # noqa: E402
from app.db import Database, ahora  # noqa: E402
from test_tiktok_publicar import CFG, DriveFalso, ORIGEN, VIDEO  # noqa: E402

CLAVE_GEMINI = "AIzaSyEJEMPLO-clave-de-prueba-1234"
MANANA_3AM = datetime(2099, 1, 1, 3, 0)       # antes de las 5:00 (futuro lejano: asi las horas programadas nunca "ya pasaron")
TARDE_2PM = datetime(2099, 1, 1, 14, 0)
TEXTOS_REEL = json.dumps({"titulo": "Titular del reel", "fb_descripcion": "Texto del reel #mx"})
TEXTOS = json.dumps({"yt_titulo": "Titulo de Gemini", "yt_descripcion": "Descripcion larga #bts", "yt_tags": ["bts", "kpop"],
                     "fb_descripcion": "Texto para Facebook #bts"})


class PruebasMuse(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive = DriveFalso()
        self.drive.archivos["MUSE"] = {"name": "MUSE PUBLISH", "parents": ["ROOT"], "mimeType": drive.CARPETA}
        self.drive.archivos["REELS"] = {"name": "MUSE REELS", "parents": ["ROOT"], "mimeType": drive.CARPETA}
        self.drive.archivos["VERT"] = {"name": "MUSE PUBLISH VERTICAL", "parents": ["ROOT"], "mimeType": drive.CARPETA}
        self.gemini_resp = (TEXTOS, None)
        self.yt_llamadas, self.fb_reels, self.fb_videos = [], [], []
        self.yt_falla = self.fb_reel_falla = self.fb_video_falla = None
        self.hora = TARDE_2PM
        self.movidos = []                      # archivos que Muse mando a YA PUBLICADOS

        def yt_subir(token, ruta, p):
            self.yt_llamadas.append(dict(p))
            if self.yt_falla:
                raise self.yt_falla
            return {"id": "yt%d" % len(self.yt_llamadas)}

        def reel(pagina, token, ruta, desc, programar_unix=None):
            self.fb_reels.append({"desc": desc, "unix": programar_unix})
            if self.fb_reel_falla:
                raise self.fb_reel_falla
            return "reel%d" % len(self.fb_reels)

        def video_pagina(pagina, token, ruta, titulo, desc, programar_unix=None):
            self.fb_videos.append({"titulo": titulo, "desc": desc, "unix": programar_unix})
            if self.fb_video_falla:
                raise self.fb_video_falla
            return "vid%d" % len(self.fb_videos)

        def bajar(app, gid, aid, tmp):
            ruta = Path(tmp) / "video.mp4"
            ruta.write_bytes(VIDEO)
            return ruta, "video.mp4"

        parches = [
            mock.patch.object(drive, "_http", self.drive),
            mock.patch.object(drive, "_buscar_o_crear", lambda token, nombre, padre: {mp.NOMBRE_CARPETA_REELS: "REELS", mp.NOMBRE_CARPETA_VERTICAL: "VERT"}.get(nombre, "MUSE")),
            mock.patch.object(mp, "_gemini_json", lambda clave, prompt: self.gemini_resp),
            mock.patch.object(ytp, "_subir", yt_subir),
            mock.patch.object(youtube, "_token", lambda c: "tok"),
            mock.patch.object(fbp, "_reel", reel),
            mock.patch.object(mp, "_video_pagina", video_pagina),
            mock.patch.object(tp, "_bajar", bajar),
            mock.patch.object(publicados, "intentar_mover", lambda app, g, a: (self.movidos.append(a), ("faltan", []))[1]),
            mock.patch.object(tp, "_now", lambda cfg: self.hora),
            mock.patch.object(mp, "_lanzar", lambda app, vid, redes=None: mp._procesar(app, vid, tuple(redes) if redes else None)),
            mock.patch.object(mp, "_lanzar_tiktok", lambda app, vid: mp._hilo_tiktok(app, vid)),
            mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None),
        ]
        for p in parches:
            p.start()
            self.addCleanup(p.stop)
        self.app = create_app(dict(CFG), db=self.db)

    # ------------------------------------------------------------ ayudas
    def entrar(self, sub, email, gemini=True):
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        if gemini:
            c.put("/api/ajustes/gemini", json={"clave": CLAVE_GEMINI}, headers=ORIGEN)
        return c

    def admin(self, **kw):
        return self.entrar("s1", "admin@gmail.com", **kw)       # el primer usuario es administrador

    def conectar(self, gid, drive_=True, yt=True, fb=True):
        if drive_:
            self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                        "VALUES (%s, 'a@b.c', %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, cifrado.cifrar(CFG, "rt"), ahora()))
        if yt:
            self.db.run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, refresh_enc, estado, conectado, verificado) "
                        "VALUES (%s, 'UC1', 'Canal Muse', '@m', %s, 'conectado', %s, %s)", (gid, cifrado.cifrar(CFG, "r"), ahora(), ahora()))
        if fb:
            self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, token_enc, ultimos4, estado, conectado) "
                        "VALUES (%s, 'PG1', 'Pagina Muse', %s, '1234', 'conectado', %s)", (gid, cifrado.cifrar(CFG, "tok-fb"), ahora()))

    def video(self, fid, nombre, seg=None, edad=None, carpeta="MUSE"):
        """carpeta: "MUSE" (video largo -> YouTube) o "REELS" (reels cortos -> Facebook)."""
        f = {"name": nombre, "parents": [carpeta], "mimeType": "video/mp4", "size": str(len(VIDEO)), "contenido": VIDEO}
        if seg:
            f["videoMediaMetadata"] = {"durationMillis": str(int(seg * 1000))}
        self.drive.archivos[fid] = f

    def listo(self, **kw):
        """Administrador con Muse preparado, cuentas conectadas y encendido (la carpeta ya esta vacia)."""
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid, **kw)
        r = c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c, gid

    def fila(self, archivo_id):
        return self.db.uno("SELECT * FROM muse_videos WHERE archivo_id = %s", (archivo_id,))

    # ------------------------------------------------------------ regla de las 5 am
    def test_calcular_salida_regla_de_las_5(self):
        cfg = self.app.config["DK"]
        self.assertEqual(mp.calcular_salida(cfg, datetime(2099, 1, 1, 3, 0)), datetime(2099, 1, 1, 5, 0))
        self.assertEqual(mp.calcular_salida(cfg, datetime(2099, 1, 1, 0, 0)), datetime(2099, 1, 1, 5, 0))
        self.assertEqual(mp.calcular_salida(cfg, datetime(2099, 1, 1, 4, 55)), datetime(2099, 1, 1, 5, 6))   # Facebook pide >= 10 min
        self.assertIsNone(mp.calcular_salida(cfg, datetime(2099, 1, 1, 5, 0)))
        self.assertIsNone(mp.calcular_salida(cfg, datetime(2099, 1, 1, 14, 30)))

    # ------------------------------------------------------------ solo administradores
    def test_solo_admin(self):
        self.admin()
        otro = self.entrar("s2", "otro@gmail.com")
        for metodo, ruta in (("get", "/api/muse"), ("post", "/api/muse/preparar"), ("post", "/api/muse/activar"), ("post", "/api/muse/revisar")):
            r = getattr(otro, metodo)(ruta, headers=ORIGEN)
            self.assertEqual(r.status_code, 403, ruta)
        anonimo = self.app.test_client()
        self.assertIn(anonimo.get("/api/muse").status_code, (401, 403))

    def test_preparar_crea_un_grupo_interno_oculto_y_se_puede_repetir(self):
        c = self.admin()
        self.assertFalse(c.get("/api/muse").get_json()["preparado"])
        g1 = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        g2 = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.assertEqual(g1, g2)
        self.assertEqual(self.db.uno("SELECT interno FROM grupos WHERE id = %s", (g1,))["interno"], 1)
        self.assertEqual(c.get("/api/grupos").get_json()["grupos"], [])          # no aparece entre los grupos normales

    def test_activar_exige_cuentas_y_gemini(self):
        c = self.admin(gemini=False)
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.assertEqual(c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN).status_code, 409)   # sin Drive
        self.conectar(gid, yt=False, fb=False)
        self.assertEqual(c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN).status_code, 409)   # sin YouTube ni Facebook
        self.conectar(gid, drive_=False, fb=False)
        self.assertEqual(c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN).status_code, 409)   # sin Gemini
        c.put("/api/ajustes/gemini", json={"clave": CLAVE_GEMINI}, headers=ORIGEN)
        r = c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["activo"])
        self.assertEqual(r.get_json()["carpeta"]["id"], "MUSE")
        self.assertEqual(r.get_json()["carpeta_reels"]["id"], "REELS")

    def test_lo_que_ya_estaba_en_la_carpeta_no_se_publica_solo(self):
        self.video("VIEJO1", "ya estaba.mp4")
        self.video("VIEJOR", "reel viejo.mp4", seg=30, carpeta="REELS")
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid)
        c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        mp.tick(self.app)
        self.assertEqual(self.fila("VIEJO1")["estado"], "omitido")
        self.assertEqual(self.fila("VIEJOR")["estado"], "omitido")
        self.assertEqual(self.yt_llamadas, [])
        self.assertEqual(self.fb_videos + self.fb_reels, [])

    # ------------------------------------------------------------ publicar
    def test_video_nuevo_de_dia_sale_ya_publico_y_una_sola_vez(self):
        c, gid = self.listo()
        self.video("N1", "BTS en Seul - concierto.mp4")
        mp.tick(self.app)
        mp.tick(self.app)
        mp.tick(self.app)                                                     # el reloj no lo repite nunca
        self.assertEqual(len(self.yt_llamadas), 1)
        p = self.yt_llamadas[0]
        self.assertEqual((p["titulo"], p["privacidad"], p["publish_at"]), ("Titulo de Gemini", "public", None))
        self.assertEqual(len(self.fb_videos) + len(self.fb_reels), 0)         # el video largo va solo a YouTube
        f = self.fila("N1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["con_gemini"]), ("listo", "publicado", "omitido", 1))
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM muse_videos")["n"], 1)
    def test_gemini_recibe_el_titulo_del_video(self):
        c, gid = self.listo()
        vistos = []
        self.gemini_resp = None
        with mock.patch.object(mp, "_gemini_json", lambda clave, prompt: (vistos.append(prompt) or (TEXTOS, None))):
            self.video("N1", "mi_video-final.mp4")
            mp.tick(self.app)
        self.assertIn("mi video final", vistos[0])

    def test_antes_de_las_5_se_programa_en_las_propias_redes(self):
        self.hora = MANANA_3AM
        c, gid = self.listo()
        self.video("N1", "madrugada.mp4")
        self.video("N2", "madrugada reel.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        horas = sorted(p["publish_at"][:13] for p in self.yt_llamadas)
        self.assertEqual(horas, ["2099-01-01T12", "2099-01-01T13"])                      # largo a las 5:00 (12 UTC); reel a las 6:00 (13 UTC), dentro de YouTube
        unix = self.fb_reels[0]["unix"]
        self.assertTrue(unix and unix > 4000000000)                                      # el reel queda programado dentro de Facebook, no local
        f, r = self.fila("N1"), self.fila("N2")
        self.assertEqual((f["yt_estado"], f["fb_estado"], f["estado"]), ("programado", "omitido", "listo"))
        self.assertEqual((r["yt_estado"], r["fb_estado"], r["estado"]), ("programado", "programado", "listo"))
    def test_facebook_reel_si_dura_90_s_o_menos_y_video_si_dura_mas(self):
        c, gid = self.listo()
        self.video("CORTO", "corto.mp4", seg=45, carpeta="REELS")
        self.video("LARGO", "largo.mp4", seg=330, carpeta="REELS")
        mp.tick(self.app)
        self.assertEqual(self.fila("CORTO")["fb_formato"], "reel")
        self.assertEqual(self.fila("LARGO")["fb_formato"], "video")
        self.assertEqual((len(self.fb_reels), len(self.fb_videos)), (1, 1))

    def test_si_meta_rechaza_el_reel_se_sube_como_video_de_pagina(self):
        self.fb_reel_falla = fbp.FBError("formato no valido")
        c, gid = self.listo()
        self.video("CORTO", "corto.mp4", seg=45, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("CORTO")
        self.assertEqual((f["fb_estado"], f["fb_formato"]), ("programado", "video"))
        self.assertEqual(len(self.fb_videos), 1)

    def test_si_gemini_falla_se_publica_con_el_titulo_del_archivo(self):
        self.gemini_resp = (None, "Se acabó el cupo de Gemini por ahora.")
        c, gid = self.listo()
        self.video("N1", "dato curioso.mp4")
        mp.tick(self.app)
        f = self.fila("N1")
        self.assertEqual((f["estado"], f["con_gemini"], f["titulo_yt"]), ("listo", 0, "dato curioso"))
        self.assertEqual(self.yt_llamadas[0]["titulo"], "dato curioso")

    # ------------------------------------------------------------ fallos: nunca se reintenta solo
    def test_si_youtube_falla_no_se_reintenta_solo_y_el_reintento_manual_funciona(self):
        self.yt_falla = ytp.YTError("YouTube dijo que no")
        c, gid = self.listo()
        self.video("N1", "a.mp4")
        mp.tick(self.app)
        mp.tick(self.app)
        f = self.fila("N1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"]), ("fallido", "fallido", "omitido"))
        self.assertEqual(len(self.yt_llamadas), 1)                            # no se reintento solo
        self.yt_falla = None
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={"redes": ["youtube", "facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("N1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"]), ("listo", "publicado", "omitido"))
        self.assertEqual(len(self.yt_llamadas), 2)
        self.assertEqual(self.fb_videos + self.fb_reels, [])                  # a Facebook nunca se le mando el video largo
    def test_corte_ambiguo_queda_sin_confirmar_y_pide_confirmar_para_reintentar(self):
        self.yt_falla = ytp.YTError("se cortó", ambiguo=True)
        c, gid = self.listo()
        self.video("N1", "a.mp4")
        mp.tick(self.app)
        f = self.fila("N1")
        self.assertEqual(f["yt_estado"], "sin_confirmar")
        self.yt_falla = None
        url = "/api/muse/videos/%s/publicar" % f["id"]
        self.assertEqual(c.post(url, json={"redes": ["youtube"]}, headers=ORIGEN).status_code, 409)
        self.assertEqual(c.post(url, json={"redes": ["youtube"], "forzar": True}, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.fila("N1")["yt_estado"], "publicado")

    def test_video_omitido_se_publica_si_el_admin_lo_pide(self):
        self.video("VIEJO1", "ya estaba.mp4")
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid)
        c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        f = self.fila("VIEJO1")
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.fila("VIEJO1")["estado"], "listo")

    def test_los_flujos_de_conexion_aceptan_el_grupo_interno(self):
        """Muse conecta sus cuentas con los mismos flujos de siempre: ninguno debe rechazar el grupo interno (oculto en las listas)."""
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        for red in ("drive", "youtube", "facebook"):
            r = c.get("/api/%s/conectar/%s" % (red, gid))
            destino = r.headers.get("Location", "")
            self.assertEqual(r.status_code, 302, red)
            self.assertNotIn("grupo_no_existe", destino, red)
            self.assertNotIn("sin_facebook", destino, red)
        # un grupo ajeno si se rechaza
        otro = self.entrar("s2", "otro@gmail.com")
        self.assertIn("grupo_no_existe", otro.get("/api/drive/conectar/%s" % gid).headers.get("Location", ""))

    def test_apagado_no_revisa_ni_publica(self):
        c, gid = self.listo()
        c.post("/api/muse/activar", json={"activo": False}, headers=ORIGEN)
        self.video("N1", "a.mp4")
        mp.tick(self.app)
        self.assertIsNone(self.fila("N1"))
        self.assertEqual(c.post("/api/muse/revisar", headers=ORIGEN).status_code, 409)

    def test_interrumpido_queda_sin_confirmar(self):
        c, gid = self.listo()
        self.video("N1", "a.mp4")
        mp.tick(self.app)
        f = self.fila("N1")
        self.db.run("UPDATE muse_videos SET estado = 'procesando', yt_estado = 'subiendo', fb_estado = 'publicado', actualizado = '2000-01-01T00:00:00Z' WHERE id = %s", (f["id"],))
        mp.tick(self.app)
        f = self.fila("N1")
        self.assertEqual((f["yt_estado"], f["estado"]), ("sin_confirmar", "parcial"))
        self.assertEqual(len(self.yt_llamadas), 1)                            # no se volvio a subir solo

    # ------------------------------------------------------------ dos carpetas: largo -> YouTube, reels -> Facebook
    def test_el_largo_va_a_youtube_y_el_reel_a_facebook_y_a_youtube_como_short(self):
        c, gid = self.listo()
        self.video("LARGO", "noticiero completo.mp4", seg=330)
        self.video("REEL1", "noticia tijuana.mp4", seg=40, carpeta="REELS")
        with mock.patch.object(mp, "_gemini_json", lambda clave, prompt: (TEXTOS_REEL if "reel vertical" in prompt else TEXTOS, None)):
            mp.tick(self.app)
            mp.tick(self.app)                                                 # el reloj no repite nada
        largo, reel = self.fila("LARGO"), self.fila("REEL1")
        self.assertEqual((largo["tipo"], largo["estado"], largo["yt_estado"], largo["fb_estado"]), ("largo", "listo", "publicado", "omitido"))
        self.assertEqual((reel["tipo"], reel["estado"], reel["yt_estado"], reel["fb_estado"], reel["fb_formato"]),
                         ("reel", "listo", "programado", "programado", "reel"))
        self.assertEqual(len(self.yt_llamadas), 2)
        por_titulo = {p["titulo"]: p for p in self.yt_llamadas}
        self.assertIn("Titulo de Gemini", por_titulo)
        short = por_titulo["Titular del reel"]
        self.assertTrue(short["publish_at"])                                   # el Short queda programado (14:00 -> el horario de las 17:00)
        self.assertIn("#Shorts", short["descripcion"])
        self.assertNotIn("#Shorts", por_titulo["Titulo de Gemini"]["descripcion"])
        self.assertEqual((len(self.fb_reels), len(self.fb_videos)), (1, 0))
        self.assertEqual(self.fb_reels[0]["desc"], "Titular del reel\n\nTexto del reel #mx")      # titulo y descripcion en un solo campo
        self.assertEqual(reel["titulo_yt"], "Titular del reel")
        # la red que no le toca cuenta como hecha: asi pasan a YA PUBLICADOS en cuanto salen en la suya
        self.assertEqual(sorted(publicados.publicadas(self.db, gid, "LARGO")), ["facebook", "youtube"])
        self.assertEqual(sorted(publicados.publicadas(self.db, gid, "REEL1")), ["facebook", "youtube"])
        estado = c.get("/api/muse").get_json()
        self.assertEqual([v["tipo"] for v in estado["videos"]], ["reel"])      # el largo ya salio: se oculta; lo programado se queda
        self.assertEqual(estado["ya_publicados"], 1)

    def test_lo_programado_pasa_a_publicado_al_llegar_su_hora_y_queda_en_el_calendario(self):
        self.hora = MANANA_3AM
        c, gid = self.listo()
        self.video("N1", "largo.mp4")
        self.video("N2", "reel.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        estado = c.get("/api/muse").get_json()
        self.assertEqual((len(estado["videos"]), estado["ya_publicados"]), (2, 0))
        self.hora = datetime(2099, 1, 1, 5, 30)                  # ya paso la hora del largo (5:00), no la del reel (6:00)
        estado = c.get("/api/muse").get_json()
        self.assertEqual(([v["tipo"] for v in estado["videos"]], estado["ya_publicados"]), (["reel"], 1))
        self.hora = TARDE_2PM
        mp.tick(self.app)
        estado = c.get("/api/muse").get_json()
        self.assertEqual((estado["videos"], estado["ya_publicados"]), ([], 2))
        cal = c.get("/api/calendario?desde=2099-01-01&hasta=2099-01-02").get_json()
        self.assertEqual([p["estado"] for p in cal["publicaciones"]], ["publicada"] * 3)
        self.assertEqual(cal["grupos_extra"], [{"id": gid, "nombre": "Muse Publish"}])
        self.assertEqual(len(self.yt_llamadas), 2)               # pasar a publicado no vuelve a subir nada

    def test_calcular_salida_reel_primer_horario_libre(self):
        cfg = self.app.config["DK"]

        def d(h, mi=0, dia=1):
            return datetime(2099, 1, dia, h, mi)
        self.assertEqual(mp.calcular_salida_reel(cfg, set(), d(3)), d(6))
        self.assertEqual(mp.calcular_salida_reel(cfg, {d(6)}, d(3)), d(10))
        self.assertEqual(mp.calcular_salida_reel(cfg, {d(6), d(13)}, d(3)), d(10))              # hueco libre: se usa
        self.assertEqual(mp.calcular_salida_reel(cfg, set(), d(5, 50)), d(10))                  # faltan menos de 15 min para las 6
        self.assertEqual(mp.calcular_salida_reel(cfg, set(), d(14, 0)), d(17))
        self.assertEqual(mp.calcular_salida_reel(cfg, set(), d(20, 30)), d(6, dia=2))           # hoy ya no queda: manana a las 6
        todos = {d(h) for h in mp.HORAS_REELS}
        self.assertEqual(mp.calcular_salida_reel(cfg, todos, d(3)), d(6, dia=2))                # los 5 de hoy ocupados

    def test_los_reels_ocupan_los_horarios_en_orden_y_el_sexto_pasa_a_manana(self):
        self.hora = MANANA_3AM
        c, gid = self.listo()
        for i in range(6):
            self.video("R%d" % i, "noticia %d.mp4" % i, seg=30, carpeta="REELS")
        mp.tick(self.app)
        unix = sorted(r["unix"] for r in self.fb_reels)
        self.assertEqual(len(unix), 6)
        self.assertEqual([b - a for a, b in zip(unix, unix[1:])], [14400, 10800, 14400, 10800, 36000])    # 6, 10, 13, 17, 20 y 6 del dia siguiente
        self.assertEqual(len({p["publish_at"] for p in self.yt_llamadas}), 6)                           # YouTube: seis horas distintas
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM muse_videos WHERE fb_estado = 'programado' AND yt_estado = 'programado'")["n"], 6)
        self.assertEqual(sorted(publicados.publicadas(self.db, gid, "R0")), ["facebook", "youtube"])    # ya pueden pasar a YA PUBLICADOS

    def test_un_reintento_conserva_el_horario_del_reel(self):
        self.fb_reel_falla = fbp.FBError("Meta dijo que no")
        self.fb_video_falla = fbp.FBError("Meta dijo que no")
        c, gid = self.listo()
        self.video("R1", "noticia.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("R1")
        hora0 = f["sale_para"]
        self.assertTrue(hora0)
        self.fb_reel_falla = self.fb_video_falla = None
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={"redes": ["facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.fila("R1")["sale_para"], hora0)

    def test_la_carpeta_de_reels_nueva_no_publica_sola_lo_que_ya_tenia(self):
        c, gid = self.listo()
        self.db.run("UPDATE muse_config SET carpeta_reels_id = NULL")             # Muse ya estaba encendido cuando se agrego MUSE REELS
        self.video("VIEJO", "reel de prueba.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        self.assertEqual(self.fila("VIEJO")["estado"], "omitido")
        self.assertEqual(self.fb_reels + self.fb_videos, [])
        self.video("NUEVO", "reel nuevo.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        self.assertEqual(self.fila("NUEVO")["fb_estado"], "programado")
        self.assertEqual(len(self.fb_reels), 1)
        self.assertEqual(c.get("/api/muse").get_json()["carpeta_reels"]["id"], "REELS")

    def test_un_reel_que_falla_se_reintenta_solo_en_facebook(self):
        self.fb_reel_falla = fbp.FBError("Meta dijo que no")
        self.fb_video_falla = fbp.FBError("Meta dijo que no")
        c, gid = self.listo()
        self.video("R1", "noticia.mp4", seg=30, carpeta="REELS")
        mp.tick(self.app)
        mp.tick(self.app)
        f = self.fila("R1")
        self.assertEqual((f["yt_estado"], f["fb_estado"]), ("programado", "fallido"))        # el Short quedo programado aunque Facebook fallo
        self.fb_reel_falla = self.fb_video_falla = None
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={"redes": ["youtube", "facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"]), ("listo", "programado", "programado"))
        self.assertEqual(len(self.yt_llamadas), 1)                                # YouTube no se repite

    def test_reel_omitido_se_publica_solo_en_facebook_si_el_admin_lo_pide(self):
        self.video("VR", "reel viejo.mp4", seg=30, carpeta="REELS")
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid)
        c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        f = self.fila("VR")
        self.assertEqual(f["estado"], "omitido")
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("VR")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"]), ("listo", "programado", "programado"))
        self.assertEqual(len(self.yt_llamadas), 1)                                # YouTube no se repite

    # ------------------------------------------------------------ TikTok (Direct Post oficial, solo reels)
    def conectar_tiktok(self, gid):
        """Cuenta oficial de TikTok ya conectada al grupo de Muse (tokens cifrados, como los deja el Login Kit)."""
        uid = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (gid,))["usuario_id"]
        self.db.run("INSERT INTO tiktok_oficial_cuentas (grupo_id, usuario_id, open_id, nombre, avatar, access_enc, refresh_enc, vence, conectado) "
                    "VALUES (%s, %s, 'oid1', 'Cuenta TT', NULL, %s, %s, %s, %s)",
                    (gid, uid, cifrado.cifrar(CFG, "acc"), cifrado.cifrar(CFG, "ref"), str(time.time() + 86400), ahora()))

    def tiktok_falso(self):
        """Sustituye la publicacion real en TikTok: anota lo que se enviaria. self.tt_falla (una excepcion) hace que falle."""
        self.tt_llamadas, self.tt_falla = [], None

        def publicar(s, total, leer, mime, ajustes, duracion_seg=None):
            self.tt_llamadas.append({"ajustes": ajustes, "total": total, "mime": mime, "duracion": duracion_seg, "cuenta": s["nombre"], "bytes": leer(0, total)})
            if self.tt_falla:
                raise self.tt_falla
            return "pub%d" % len(self.tt_llamadas), "ok"
        p = mock.patch.object(tto, "publicar_video", publicar)
        p.start()
        self.addCleanup(p.stop)

    def llega_la_hora(self, archivo_id):
        """Adelanta el reloj (simulado) a un minuto despues de la hora que Muse le dio al reel y pasa el reloj de TikTok. Devuelve cuantos envio."""
        t = tp._parse_cuando(self.app.config["DK"], self.fila(archivo_id)["sale_para"])
        self.hora = t + timedelta(minutes=1)
        return mp.publicar_tiktok_vencidos(self.app)

    def test_el_reel_queda_programado_en_tiktok_y_sale_a_su_hora(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        mp.tick(self.app)                                                      # el reloj no lo repite
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"]), ("listo", "programado", "programado", "programado"))
        self.assertIn("Programado", f["tt_mensaje"])
        self.assertEqual(self.tt_llamadas, [])                                 # todavia no es su hora: nada sale a TikTok
        self.assertNotIn("R1", self.movidos)                                   # el archivo sigue en su carpeta hasta que TikTok salga
        self.assertEqual(mp.publicar_tiktok_vencidos(self.app), 0)             # a las 14:00 aun faltan horas para el horario de las 17
        self.assertEqual(c.get("/api/muse").get_json()["videos"][0]["tiktok"]["estado"], "programado")
        self.assertEqual(self.llega_la_hora("R1"), 1)
        self.assertEqual(mp.publicar_tiktok_vencidos(self.app), 0)             # el reloj no lo vuelve a enviar
        self.assertEqual(len(self.tt_llamadas), 1)
        t = self.tt_llamadas[0]
        self.assertEqual(t["ajustes"]["privacy_level"], "SELF_ONLY")           # arranca en privado: son pruebas
        self.assertEqual(t["ajustes"]["title"], "Titulo de Gemini\n\nTexto para Facebook #bts")
        self.assertFalse(t["ajustes"]["disable_comment"])
        self.assertEqual((t["bytes"], t["duracion"], t["cuenta"]), (VIDEO, 40.0, "Cuenta TT"))
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["tt_estado"], f["tt_publish_id"]), ("listo", "publicado", "pub1"))
        self.assertIn("solo tú lo ves", f["tt_mensaje"])
        self.assertEqual(self.movidos, ["R1"])                                 # ya salio en TikTok: ahora si pasa a YA PUBLICADOS
        self.assertEqual(c.get("/api/muse").get_json()["videos"][0]["tiktok"]["estado"], "publicado")

    def test_tiktok_aparece_en_el_calendario_con_su_propia_hora(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        cal = c.get("/api/calendario?desde=2099-01-01&hasta=2099-01-02").get_json()
        self.assertEqual(cal["resumen"], {"programadas": 3, "publicadas": 0, "problemas": 0})       # las tres redes programadas a la misma hora
        self.assertEqual(sorted(p["red"] for p in cal["publicaciones"]), ["facebook", "tiktok", "youtube"])

    def test_el_video_largo_no_va_a_tiktok(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("L1", "noticiero completo.mp4", seg=330)
        mp.tick(self.app)
        self.assertEqual(self.tt_llamadas, [])
        self.assertEqual((self.fila("L1")["estado"], self.fila("L1")["tt_estado"]), ("listo", "omitido"))

    def test_sin_tiktok_conectado_el_reel_sale_igual_en_las_otras_dos_redes(self):
        c, gid = self.listo()
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"]), ("listo", "programado", "programado", "omitido"))
        self.assertIn("no está conectado", f["tt_mensaje"])
        self.assertEqual(self.tt_llamadas, [])

    def test_si_tiktok_falla_el_reel_queda_parcial_y_el_reintento_solo_toca_tiktok(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.tt_falla = tto.TikTokError("TikTok dijo que no", 502)
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        self.assertEqual(self.llega_la_hora("R1"), 1)
        self.assertEqual(mp.publicar_tiktok_vencidos(self.app), 0)
        mp.tick(self.app)
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"]), ("parcial", "programado", "programado", "fallido"))
        self.assertEqual(len(self.tt_llamadas), 1)                             # no se reintento solo
        self.assertEqual(self.movidos, [])                                     # fallo en TikTok: el archivo NO pasa a YA PUBLICADOS
        self.assertEqual(len(c.get("/api/muse").get_json()["videos"]), 1)      # sigue visible: pide revision
        hora0 = f["sale_para"]
        self.tt_falla = None
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={"redes": ["tiktok"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("R1")
        self.assertEqual((f["estado"], f["tt_estado"]), ("listo", "publicado"))
        self.assertEqual((len(self.yt_llamadas), len(self.fb_reels), len(self.tt_llamadas)), (1, 1, 2))     # YouTube y Facebook no se repiten
        self.assertEqual(f["sale_para"], hora0)                                # la hora de las otras dos redes no se toca
        self.assertEqual(self.movidos, ["R1"])                                 # con el reintento ya salio: pasa a YA PUBLICADOS

    def test_la_privacidad_de_tiktok_se_guarda_y_se_usa(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.assertEqual(c.get("/api/muse").get_json()["tiktok"]["privacidad"], "privado")
        self.assertEqual(c.post("/api/muse/tiktok/privacidad", json={"privacidad": "cualquiera"}, headers=ORIGEN).status_code, 400)
        r = c.post("/api/muse/tiktok/privacidad", json={"privacidad": "publico"}, headers=ORIGEN)
        self.assertEqual((r.status_code, r.get_json()["tiktok"]["privacidad"]), (200, "publico"))
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        self.llega_la_hora("R1")
        self.assertEqual(self.tt_llamadas[0]["ajustes"]["privacy_level"], "PUBLIC_TO_EVERYONE")
        self.assertIn("público", self.fila("R1")["tt_mensaje"])

    def test_la_privacidad_de_tiktok_es_solo_para_administradores(self):
        self.admin()
        otro = self.entrar("s2", "otro@gmail.com")
        self.assertEqual(otro.post("/api/muse/tiktok/privacidad", json={"privacidad": "publico"}, headers=ORIGEN).status_code, 403)

    def test_estado_muestra_la_cuenta_de_tiktok(self):
        c, gid = self.listo()
        e = c.get("/api/muse").get_json()
        self.assertEqual(e["cuentas"]["tiktok"], {"conectado": False, "nombre": None, "estado": None})
        self.assertIn("configurado", e["tiktok"])
        self.conectar_tiktok(gid)
        e = c.get("/api/muse").get_json()
        self.assertEqual(e["cuentas"]["tiktok"], {"conectado": True, "nombre": "Cuenta TT", "estado": "conectado"})
        self.assertNotIn("acc", json.dumps(e))                                # nunca salen los tokens

    def test_tiktok_pide_reconectar_si_el_acceso_ya_no_sirve(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.tt_falla = tto.TikTokError("TikTok no renovo el acceso. Vuelve a conectar la cuenta.", 401, reautorizar=True)
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        self.llega_la_hora("R1")
        f = self.fila("R1")
        self.assertEqual(f["tt_estado"], "fallido")
        self.assertIn("volver a conectar", f["tt_mensaje"])

    def test_privacidad_no_permitida_por_tiktok_dice_donde_cambiarla(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.tt_falla = tto.TikTokError("TikTok no permite esa opcion de privacidad para esta cuenta. Elige otra.", 400)
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        self.llega_la_hora("R1")
        self.assertIn("Quién ve los videos en TikTok", self.fila("R1")["tt_mensaje"])

    def test_si_se_desconecta_tiktok_antes_de_su_hora_queda_omitido_y_pasa_a_ya_publicados(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        self.db.run("DELETE FROM tiktok_oficial_cuentas WHERE grupo_id = %s", (gid,))
        self.llega_la_hora("R1")
        f = self.fila("R1")
        self.assertEqual(f["tt_estado"], "omitido")
        self.assertEqual(self.tt_llamadas, [])
        self.assertEqual(self.movidos, ["R1"])

    def test_tiktok_interrumpido_queda_sin_confirmar(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("R1")
        self.db.run("UPDATE muse_videos SET estado = 'procesando', tt_estado = 'subiendo', actualizado = '2000-01-01T00:00:00Z' WHERE id = %s", (f["id"],))
        mp.tick(self.app)
        f = self.fila("R1")
        self.assertEqual((f["tt_estado"], f["estado"]), ("sin_confirmar", "parcial"))
        self.assertEqual(len(self.tt_llamadas), 0)                             # no se subio solo

    def test_envio_a_tiktok_interrumpido_queda_sin_confirmar_y_no_se_repite(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("R1")
        self.db.run("UPDATE muse_videos SET tt_estado = 'subiendo', actualizado = '2000-01-01T00:00:00Z' WHERE id = %s", (f["id"],))   # la app se reinicio a medio envio
        self.llega_la_hora("R1")
        f = self.fila("R1")
        self.assertEqual((f["tt_estado"], f["estado"]), ("sin_confirmar", "parcial"))
        self.assertIn("Revisa TikTok", f["tt_mensaje"])
        self.assertEqual(self.tt_llamadas, [])
        self.assertEqual(self.movidos, [])

    def test_un_envio_que_espero_en_la_cola_y_quedo_sin_confirmar_ya_no_se_manda(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("R1", "noticia.mp4", seg=40, carpeta="REELS")
        mp.tick(self.app)
        f = self.fila("R1")
        self.db.run("UPDATE muse_videos SET tt_estado = 'sin_confirmar' WHERE id = %s", (f["id"],))
        mp._enviar_tiktok_programado(self.app, f["id"])                        # el hilo por fin toma su turno
        self.assertEqual(self.fila("R1")["tt_estado"], "sin_confirmar")
        self.assertEqual((self.tt_llamadas, self.movidos), ([], []))

    def test_reel_omitido_se_publica_en_las_tres_redes_si_el_admin_lo_pide(self):
        self.video("VR", "reel viejo.mp4", seg=30, carpeta="REELS")
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid)
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN)
        f = self.fila("VR")
        self.assertEqual((f["estado"], f["tt_estado"]), ("omitido", "omitido"))
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("VR")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"]), ("listo", "programado", "programado", "programado"))
        self.assertEqual(self.llega_la_hora("VR"), 1)
        self.assertEqual(self.fila("VR")["tt_estado"], "publicado")

    # ------------------------------------------------------------ MUSE PUBLISH VERTICAL (el largo en vertical -> Facebook y TikTok)
    def test_el_vertical_antes_de_las_5_queda_programado_en_facebook_y_tiktok_y_no_va_a_youtube(self):
        self.hora = MANANA_3AM
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("V1", "noticiero vertical.mp4", seg=330, carpeta="VERT")
        mp.tick(self.app)
        f = self.fila("V1")
        self.assertEqual((f["tipo"], f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"]), ("vertical", "listo", "omitido", "programado", "programado"))
        self.assertEqual(f["sale_para"], tp._iso(datetime(2099, 1, 1, 5, 0)))
        self.assertEqual(self.yt_llamadas, [])                                 # en YouTube sale su version horizontal
        self.assertEqual(len(self.fb_videos), 1)                               # 330 s: video normal de pagina, programado en Facebook
        self.assertIsNotNone(self.fb_videos[0]["unix"])
        self.assertEqual(self.tt_llamadas, [])                                 # TikTok espera sus 5:00
        self.assertEqual(self.movidos, [])                                     # y el archivo no se mueve hasta que TikTok salga
        self.assertEqual(self.llega_la_hora("V1"), 1)
        self.assertEqual(len(self.tt_llamadas), 1)
        self.assertEqual(self.tt_llamadas[0]["ajustes"]["title"], "Titulo de Gemini\n\nTexto para Facebook #bts")
        self.assertEqual(self.fila("V1")["tt_estado"], "publicado")
        self.assertEqual(self.movidos, ["V1"])

    def test_el_vertical_que_llega_despues_de_las_5_sale_ya_en_facebook_y_tiktok(self):
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.video("V1", "noticiero vertical.mp4", seg=330, carpeta="VERT")
        mp.tick(self.app)
        f = self.fila("V1")
        self.assertEqual((f["estado"], f["yt_estado"], f["fb_estado"], f["tt_estado"], f["sale_para"]), ("listo", "omitido", "publicado", "publicado", None))
        self.assertIsNone(self.fb_videos[0]["unix"])
        self.assertEqual((len(self.tt_llamadas), len(self.yt_llamadas)), (1, 0))
        self.assertEqual(self.movidos, ["V1"])

    def test_el_vertical_sin_tiktok_conectado_sale_en_facebook_y_pasa_a_ya_publicados(self):
        c, gid = self.listo()
        self.tiktok_falso()
        self.video("V1", "noticiero vertical.mp4", seg=330, carpeta="VERT")
        mp.tick(self.app)
        f = self.fila("V1")
        self.assertEqual((f["estado"], f["fb_estado"], f["tt_estado"]), ("listo", "publicado", "omitido"))
        self.assertEqual((self.tt_llamadas, self.movidos), ([], ["V1"]))

    def test_la_carpeta_vertical_se_crea_y_lo_que_ya_tiene_queda_omitido(self):
        self.video("VV", "vertical viejo.mp4", seg=300, carpeta="VERT")
        c = self.admin()
        gid = c.post("/api/muse/preparar", headers=ORIGEN).get_json()["grupo_id"]
        self.conectar(gid)
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        e = c.post("/api/muse/activar", json={"activo": True}, headers=ORIGEN).get_json()
        self.assertEqual(e["carpeta_vertical"]["nombre"], "MUSE PUBLISH VERTICAL")
        f = self.fila("VV")
        self.assertEqual((f["tipo"], f["estado"], f["fb_estado"], f["tt_estado"]), ("vertical", "omitido", "omitido", "omitido"))
        mp.tick(self.app)
        self.assertEqual((self.fb_videos, self.tt_llamadas), ([], []))         # lo que ya estaba no se publica solo

    def test_reintento_de_facebook_del_vertical_no_borra_la_hora_de_tiktok(self):
        self.hora = MANANA_3AM
        c, gid = self.listo()
        self.conectar_tiktok(gid)
        self.tiktok_falso()
        self.fb_video_falla = fbp.FBError("Facebook dijo que no")
        self.video("V1", "noticiero vertical.mp4", seg=330, carpeta="VERT")
        mp.tick(self.app)
        f = self.fila("V1")
        self.assertEqual((f["fb_estado"], f["tt_estado"]), ("fallido", "programado"))
        hora5 = f["sale_para"]
        self.fb_video_falla = None
        self.hora = TARDE_2PM                                                  # el reintento llega despues de las 5: Facebook saldria ya
        r = c.post("/api/muse/videos/%s/publicar" % f["id"], json={"redes": ["facebook"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        f = self.fila("V1")
        self.assertEqual((f["fb_estado"], f["tt_estado"], f["sale_para"]), ("publicado", "programado", hora5))
        self.assertEqual(self.llega_la_hora("V1"), 1)                          # TikTok sigue enviandose a su hora
        self.assertEqual(self.fila("V1")["tt_estado"], "publicado")


if __name__ == "__main__":
    unittest.main()
