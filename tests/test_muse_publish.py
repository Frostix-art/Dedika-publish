"""Pruebas de Muse Publish (solo administradores). Base SQLite temporal; Drive, YouTube, Facebook y Gemini simulados (no tocan nada real)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import ajustes, auth, cifrado, create_app, drive, facebook_publicar as fbp, muse_publish as mp, publicados, tiktok_publicar as tp, youtube, youtube_publicar as ytp  # noqa: E402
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
        self.gemini_resp = (TEXTOS, None)
        self.yt_llamadas, self.fb_reels, self.fb_videos = [], [], []
        self.yt_falla = self.fb_reel_falla = self.fb_video_falla = None
        self.hora = TARDE_2PM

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
            mock.patch.object(drive, "_buscar_o_crear", lambda token, nombre, padre: "REELS" if nombre == mp.NOMBRE_CARPETA_REELS else "MUSE"),
            mock.patch.object(mp, "_gemini_json", lambda clave, prompt: self.gemini_resp),
            mock.patch.object(ytp, "_subir", yt_subir),
            mock.patch.object(youtube, "_token", lambda c: "tok"),
            mock.patch.object(fbp, "_reel", reel),
            mock.patch.object(mp, "_video_pagina", video_pagina),
            mock.patch.object(tp, "_bajar", bajar),
            mock.patch.object(publicados, "intentar_mover", lambda app, g, a: ("faltan", [])),
            mock.patch.object(tp, "_now", lambda cfg: self.hora),
            mock.patch.object(mp, "_lanzar", lambda app, vid, redes=None: mp._procesar(app, vid, tuple(redes) if redes else None)),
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


if __name__ == "__main__":
    unittest.main()
