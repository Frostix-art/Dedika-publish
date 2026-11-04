"""Pruebas de los planes de Gema (publicar, cancelar, marcar). Base temporal, Drive, BulkPublish y Gemini simulados."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import ajustes, auth, cifrado, create_app, drive, gemini, planes, tiktok, tiktok_publicar as tp  # noqa: E402
from app.db import Database, ahora, nuevo_id  # noqa: E402
from test_tiktok_publicar import BulkFalso, CFG, DIA1, DIA2, DriveFalso, KEY, ORIGEN, canales  # noqa: E402

CLAVE_GEMINI = "AIzaSyEJEMPLO-clave-de-prueba-1234"


def plan(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_PLAN>\n" + json.dumps(items) + "\n</SUPER_PLAN>"


def tt(archivo, cuando=DIA1, caption="hola", grupo="Uno", **extra):
    return {"grupo": grupo, "archivo": archivo, "redes": ["tiktok"],
            "tiktok": {"mode": "later", "scheduled_at": cuando, "caption": caption, **extra}}


class PruebasPlanes(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        self.drive, self.bp = DriveFalso(), BulkFalso()
        for objetivo, valor in ((drive, self.drive), (tp, self.bp), (tiktok, canales)):
            p = mock.patch.object(objetivo, "_http", valor)
            p.start()
            self.addCleanup(p.stop)
        for nombre in ("ESPERA_SEG", "REINTENTO_SEG"):
            p = mock.patch.object(tp, nombre, 0)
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
        with mock.patch.object(ajustes, "_probar_clave_gemini", return_value=None):
            c.put("/api/ajustes/gemini", json={"clave": CLAVE_GEMINI}, headers=ORIGEN)
        return c

    def listo(self, redes=("tiktok",), nombre="Uno", **kw):
        """Cliente con un grupo que ya tiene TikTok y Drive conectados, y una conversación abierta."""
        c = self.cliente(**kw)
        gid = c.post("/api/grupos", json={"nombre": nombre, "redes": list(redes)}, headers=ORIGEN).get_json()["grupo"]["id"]
        c.put(f"/api/tiktok/cuentas/{gid}", json={"api_key": KEY}, headers=ORIGEN)
        self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                    "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        conv = c.post("/api/gemini/conversaciones", headers=ORIGEN).get_json()["conversacion"]["id"]
        return c, gid, conv

    def decir(self, c, conv, respuesta_gemini, zona=None, texto="hazlo"):
        """Manda un mensaje con Gemini simulado y devuelve el mensaje de Gema (con su tarjeta, si la hubo)."""
        with mock.patch.object(gemini, "_llamar_gemini", return_value=(respuesta_gemini, None)) as ll:
            r = c.post(f"/api/gemini/conversaciones/{conv}/mensajes", json={"texto": texto, "zona": zona}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.llamada = ll
        return r.get_json()["mensajes"][1]

    def confirmar(self, c, pid, **cuerpo):
        return c.post(f"/api/gema/planes/{pid}/confirmar", json=cuerpo, headers=ORIGEN)

    def posts(self):
        return self.db.run("SELECT * FROM tiktok_posts ORDER BY programada_para")

    # ------------------------------------------------------------------ lo que ve Gemini
    def test_gemini_ve_la_cola_de_videos(self):
        c, gid, conv = self.listo()
        self.decir(c, conv, "Hola")
        estado = self.llamada.call_args[0][2]
        self.assertIn("COLA DE VIDEOS DE «Uno»", estado)
        self.assertIn("video 1.mp4", estado)
        self.assertIn("video 2.mp4", estado)
        self.assertNotIn("notas.txt", estado)       # solo videos
        self.assertNotIn("viejo.mp4", estado)       # lo que esta en YA PUBLICADOS no se ofrece
        self.assertIn("falta en TikTok", estado)

    def test_la_cola_marca_lo_programado_y_lo_publicado(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.confirmar(c, t["plan"]["id"])
        self.db.run("INSERT INTO video_publicado (grupo_id, archivo_id, red, publicado) VALUES (%s, 'V2', 'tiktok', %s)", (gid, ahora()))
        self.decir(c, conv, "ok")
        estado = self.llamada.call_args[0][2]
        self.assertIn("PROGRAMADO en TikTok para 2099-01-01 10:00", estado)
        self.assertIn("ya salió en TikTok", estado)

    def test_si_drive_falla_el_chat_sigue(self):
        c, gid, conv = self.listo()
        with mock.patch.object(drive, "_hijos", side_effect=drive.DriveError("sin permiso", 403)):
            m = self.decir(c, conv, "Hola")
        self.assertEqual(m["texto"], "Hola")
        self.assertIn("No pude leer la carpeta", self.llamada.call_args[0][2])

    # ------------------------------------------------------------------ proponer: nada se ejecuta
    def test_propuesta_valida_arma_tarjeta_y_no_programa_nada(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4", caption="Mira esto")]))
        self.assertEqual(m["texto"], "Listo, te dejo la propuesta.")       # el bloque no se le muestra a la persona
        p = m["plan"]
        self.assertEqual((p["tipo"], p["estado"]), ("publicar", "pendiente"))
        self.assertEqual(len(p["pasos"]), 1)
        paso = p["pasos"][0]
        self.assertEqual((paso["red"], paso["archivo"], paso["texto"], paso["estado"]), ("tiktok", "video 1.mp4", "Mira esto", "pendiente"))
        self.assertEqual(self.posts(), [])                                  # Gema propone; no pasa nada hasta confirmar

    def test_el_nombre_del_video_y_del_grupo_no_distinguen_mayusculas_ni_extension(self):
        c, gid, conv = self.listo(nombre="Cine Éxpress")
        m = self.decir(c, conv, plan([tt("VIDEO 1", grupo="cine express")]))
        self.assertEqual(m["plan"]["pasos"][0]["archivo"], "video 1.mp4")

    def test_con_un_solo_grupo_no_hace_falta_decir_cual(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4", grupo="")]))
        self.assertEqual(m["plan"]["pasos"][0]["grupo_id"], gid)

    def test_lo_invalido_se_descarta_y_se_avisa(self):
        c, gid, conv = self.listo()
        casos = {
            "video que no existe": ([tt("fantasma.mp4")], "no está en DEDIKA APP"),
            "ya en YA PUBLICADOS": ([tt("viejo.mp4")], "no está en DEDIKA APP"),
            "grupo desconocido": ([tt("video 1.mp4", grupo="Otro")], "no encontré el grupo"),
            "hora pasada": ([tt("video 1.mp4", cuando="2000-01-01T10:00:00")], "ya pasó"),
            "sin hora": ([tt("video 1.mp4", cuando=None)], "falta la hora"),
            "hora rara": ([tt("video 1.mp4", cuando="mañana")], "la hora no es válida"),
            "texto largo": ([tt("video 1.mp4", caption="x" * 2201)], "pasa de 2200"),
            "sin redes": ([{"grupo": "Uno", "archivo": "video 1.mp4", "redes": []}], "no trae redes"),
        }
        for nombre, (items, esperado) in casos.items():
            with self.subTest(nombre):
                m = self.decir(c, conv, plan(items))
                self.assertNotIn("plan", m)
                self.assertIn("No incluí", m["texto"])
                self.assertIn(esperado, m["texto"])

    def test_facebook_y_youtube_sin_conectar_no_se_proponen(self):
        c, gid, conv = self.listo(redes=("tiktok", "facebook", "youtube"))
        m = self.decir(c, conv, plan([{"grupo": "Uno", "archivo": "video 1.mp4", "redes": ["facebook", "youtube", "tiktok"],
                                        "tiktok": {"mode": "later", "scheduled_at": DIA1, "caption": "a"}}]))
        self.assertEqual([p["red"] for p in m["plan"]["pasos"]], ["tiktok"])
        self.assertIn("el grupo no tiene Facebook conectado", m["texto"])
        self.assertIn("el grupo no tiene YouTube conectado", m["texto"])

    def test_sin_tiktok_conectado_no_se_propone(self):
        c, gid, conv = self.listo()
        c.delete(f"/api/tiktok/cuentas/{gid}", headers=ORIGEN)
        m = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.assertNotIn("plan", m)
        self.assertIn("no tiene TikTok conectado", m["texto"])

    def test_una_publicacion_por_dia_tambien_dentro_del_mismo_plan(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4", DIA1), tt("video 2.mp4", DIA2)]))
        self.assertEqual(len(m["plan"]["pasos"]), 1)
        self.assertIn("solo una por día", m["texto"])
        m = self.decir(c, conv, plan([tt("video 1.mp4", "2099-01-01T10:00:00"), tt("video 2.mp4", "2099-01-02T10:00:00")]))
        self.assertEqual(len(m["plan"]["pasos"]), 2)

    def test_reintentar_se_salta_el_limite_del_dia(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4", DIA1)]))
        self.confirmar(c, t["plan"]["id"])
        m = self.decir(c, conv, plan([tt("video 2.mp4", DIA2)]))
        self.assertNotIn("plan", m)
        m = self.decir(c, conv, plan([tt("video 2.mp4", DIA2, reintentar=True)]))
        self.assertTrue(m["plan"]["pasos"][0]["forzar"])

    def test_lo_valido_se_conserva_aunque_otro_elemento_falle(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4"), tt("fantasma.mp4", "2099-01-02T10:00:00")]))
        self.assertEqual([p["archivo"] for p in m["plan"]["pasos"]], ["video 1.mp4"])
        self.assertIn("fantasma.mp4", m["texto"])

    def test_bloque_roto_no_prepara_nada(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, "Va.\n<SUPER_PLAN>{esto no es json</SUPER_PLAN>")
        self.assertNotIn("plan", m)
        self.assertNotIn("SUPER_PLAN", m["texto"])
        self.assertIn("No entendí la propuesta", m["texto"])

    def test_mas_de_30_elementos_se_rechazan_enteros(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4")] * 31))
        self.assertNotIn("plan", m)
        self.assertIn("máximo es 30", m["texto"])

    def test_si_vienen_varios_bloques_gana_el_plan(self):
        c, gid, conv = self.listo()
        texto = plan([tt("video 1.mp4")]) + '\n<SUPER_CANCEL>{"grupo": null}</SUPER_CANCEL>'
        m = self.decir(c, conv, texto)
        self.assertEqual(m["plan"]["tipo"], "publicar")
        self.assertNotIn("SUPER_", m["texto"])

    def test_la_hora_se_interpreta_en_la_zona_de_la_persona(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([tt("video 1.mp4", "2099-01-01T10:00:00")]), zona="Asia/Tokyo")
        paso = m["plan"]["pasos"][0]
        self.assertTrue(paso["cuando"].endswith("+09:00"), paso["cuando"])
        self.confirmar(c, m["plan"]["id"])
        esperado = datetime(2099, 1, 1, 10, tzinfo=ZoneInfo("Asia/Tokyo")).astimezone(ZoneInfo("America/Ciudad_Juarez")).replace(tzinfo=None)
        self.assertEqual(self.posts()[0]["programada_para"], tp._iso(esperado))

    # ------------------------------------------------------------------ confirmar
    def test_confirmar_programa_con_la_funcion_real_de_tiktok(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4", caption="Mira esto")]))
        r = self.confirmar(c, t["plan"]["id"])
        self.assertEqual(r.status_code, 200)
        p = r.get_json()["plan"]
        self.assertEqual((p["estado"], p["pasos"][0]["estado"]), ("terminado", "ok"))
        fila = self.posts()[0]
        self.assertEqual((fila["archivo_id"], fila["caption"], fila["estado"], fila["programada_para"]),
                         ("V1", "Mira esto", "programado", "2099-01-01T10:00:00"))
        self.assertEqual(self.bp.llamadas, [])      # programar es local: nada sale hacia BulkPublish hasta su hora
        self.assertEqual(self.drive.descargas, [])

    def test_no_se_puede_confirmar_dos_veces(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.assertEqual(self.confirmar(c, t["plan"]["id"]).status_code, 200)
        self.assertEqual(self.confirmar(c, t["plan"]["id"]).status_code, 409)
        self.assertEqual(len(self.posts()), 1)

    def test_publicar_ya_lanza_la_publicacion(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([{"grupo": "Uno", "archivo": "video 1.mp4", "redes": ["tiktok"],
                                        "tiktok": {"mode": "now", "scheduled_at": None, "caption": "ya"}}]))
        with mock.patch.object(tp, "_lanzar") as lanzar:
            self.confirmar(c, m["plan"]["id"])
        lanzar.assert_called_once()
        self.assertEqual(self.posts()[0]["estado"], "subiendo")

    def test_la_tarjeta_muestra_el_estado_real_y_no_solo_que_se_envio(self):
        c, gid, conv = self.listo()
        m = self.decir(c, conv, plan([{"grupo": "Uno", "archivo": "video 1.mp4", "redes": ["tiktok"],
                                        "tiktok": {"mode": "now", "scheduled_at": None, "caption": "ya"}}]))
        with mock.patch.object(tp, "_lanzar"):
            paso = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]["pasos"][0]
        self.assertEqual((paso["estado"], paso["post_id"]), ("ok", self.posts()[0]["id"]))   # ok = el servidor lo recibió
        self.assertEqual(paso["vivo"]["estado"], "subiendo")                                  # pero todavía no salió
        # TikTok falla en segundo plano: la tarjeta lo dice al consultarla (antes se quedaba con la palomita verde)
        self.db.run("UPDATE tiktok_posts SET estado = 'fallido', mensaje = %s WHERE id = %s", ("TikTok no aceptó el video.", paso["post_id"]))
        vivo = c.get(f"/api/gema/planes/{m['plan']['id']}", headers=ORIGEN).get_json()["plan"]["pasos"][0]["vivo"]
        self.assertEqual((vivo["estado"], vivo["mensaje"]), ("fallido", "TikTok no aceptó el video."))
        # al reabrir la conversación también se pinta el estado real
        msgs = c.get(f"/api/gemini/conversaciones/{conv}", headers=ORIGEN).get_json()["mensajes"]
        tarjeta = next(x["plan"] for x in msgs if x.get("plan"))
        self.assertEqual(tarjeta["pasos"][0]["vivo"]["estado"], "fallido")
        self.assertEqual(c.get("/api/gema/planes/no-existe", headers=ORIGEN).status_code, 404)

    def test_una_programada_aparece_como_programada_y_no_como_publicada(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        paso = self.confirmar(c, t["plan"]["id"]).get_json()["plan"]["pasos"][0]
        self.assertEqual(paso["vivo"]["estado"], "programado")

    def test_la_persona_corrige_texto_y_hora_en_la_tarjeta(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4", caption="original")]))
        r = self.confirmar(c, t["plan"]["id"], ediciones={"p1": {"texto": "corregido", "cuando": "2099-03-04T09:15"}})
        self.assertEqual(r.status_code, 200)
        fila = self.posts()[0]
        self.assertEqual((fila["caption"], fila["programada_para"]), ("corregido", "2099-03-04T09:15:00"))

    def test_una_correccion_invalida_no_ejecuta_nada(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        for ed in ({"texto": "x" * 2201}, {"cuando": "ayer"}):
            self.assertEqual(self.confirmar(c, t["plan"]["id"], ediciones={"p1": ed}).status_code, 400)
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.confirmar(c, t["plan"]["id"]).status_code, 200)       # sigue pendiente y se puede confirmar

    def test_un_paso_que_falla_se_reintenta_solo(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4", "2099-01-01T10:00:00"), tt("video 2.mp4", "2099-01-02T10:00:00")]))
        # entre proponer y confirmar, otra cosa ocupa el 2 de enero de esa cuenta
        self.db.run("INSERT INTO tiktok_posts (id, grupo_id, archivo_id, archivo, caption, privacy, programada_para, dia, estado, creada, "
                    "actualizada) VALUES (%s, %s, 'OTRO', 'otro.mp4', '', %s, '2099-01-02T08:00:00', '2099-01-02', 'programado', %s, %s)",
                    ("ocupa", gid, tp.PRIVACIES[0], ahora(), ahora()))
        p = self.confirmar(c, t["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["estado"], "parcial")
        self.assertEqual([s["estado"] for s in p["pasos"]], ["ok", "error"])
        self.assertIn("solo se permite una por día", p["pasos"][1]["mensaje"])
        self.db.run("DELETE FROM tiktok_posts WHERE id = 'ocupa'")
        p = self.confirmar(c, t["plan"]["id"], pasos=["p2"]).get_json()["plan"]
        self.assertEqual((p["estado"], [s["estado"] for s in p["pasos"]]), ("terminado", ["ok", "ok"]))
        self.assertEqual(len(self.posts()), 2)                                      # el paso 1 no se repitió

    def test_descartar(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        r = c.post(f"/api/gema/planes/{t['plan']['id']}/descartar", headers=ORIGEN)
        self.assertEqual(r.get_json()["plan"]["estado"], "descartado")
        self.assertEqual(self.confirmar(c, t["plan"]["id"]).status_code, 409)
        self.assertEqual(self.posts(), [])

    def test_una_propuesta_vieja_caduca(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.db.run("UPDATE gema_planes SET creado = '2020-01-01T00:00:00Z' WHERE id = %s", (t["plan"]["id"],))
        self.assertEqual(self.confirmar(c, t["plan"]["id"]).status_code, 409)
        self.assertEqual(c.get(f"/api/gemini/conversaciones/{conv}").get_json()["mensajes"][-1]["plan"]["estado"], "caducado")
        self.assertEqual(self.posts(), [])

    def test_la_tarjeta_vuelve_al_reabrir_la_conversacion(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.confirmar(c, t["plan"]["id"])
        msgs = c.get(f"/api/gemini/conversaciones/{conv}").get_json()["mensajes"]
        self.assertNotIn("plan", msgs[0])
        self.assertEqual(msgs[1]["plan"]["estado"], "terminado")
        c.delete(f"/api/gemini/conversaciones/{conv}", headers=ORIGEN)
        self.assertEqual(self.db.run("SELECT id FROM gema_planes"), [])

    def test_nadie_ajeno_toca_la_propuesta(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        otro = self.cliente(sub="s2", email="beto@gmail.com")
        self.assertEqual(self.confirmar(otro, t["plan"]["id"]).status_code, 404)
        self.assertEqual(otro.post(f"/api/gema/planes/{t['plan']['id']}/descartar", headers=ORIGEN).status_code, 404)
        self.assertEqual(self.posts(), [])

    def test_exige_sesion(self):
        c = create_app(dict(CFG), db=self.db).test_client()
        self.assertEqual(c.post("/api/gema/planes/x/confirmar", json={}, headers=ORIGEN).status_code, 401)

    # ------------------------------------------------------------------ cancelar
    def programadas(self, c, conv):
        t = self.decir(c, conv, plan([tt("video 1.mp4", "2099-01-01T10:00:00"), tt("video 2.mp4", "2099-01-05T10:00:00")]))
        self.confirmar(c, t["plan"]["id"])

    def cancelar(self, c, conv, filtro):
        return self.decir(c, conv, "Va.\n<SUPER_CANCEL>" + json.dumps(filtro) + "</SUPER_CANCEL>")

    def test_cancelar_por_fechas(self):
        c, gid, conv = self.listo()
        self.programadas(c, conv)
        m = self.cancelar(c, conv, {"grupo": "Uno", "desde": "2099-01-04", "hasta": "2099-01-06"})
        self.assertEqual([(p["archivo"], p["cuando"]) for p in m["plan"]["pasos"]], [("video 2.mp4", "2099-01-05T10:00")])
        self.assertEqual({p["estado"] for p in self.posts()}, {"programado"})        # propone, no cancela
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["estado"], "terminado")
        self.assertEqual({f["archivo_id"]: f["estado"] for f in self.posts()}, {"V1": "programado", "V2": "cancelado"})

    def test_cancelar_todo_y_por_archivo(self):
        c, gid, conv = self.listo()
        self.programadas(c, conv)
        m = self.cancelar(c, conv, {"grupo": None, "desde": None, "hasta": None, "archivos": ["video 1"]})
        self.assertEqual([p["archivo"] for p in m["plan"]["pasos"]], ["video 1.mp4"])
        m = self.cancelar(c, conv, {"grupo": None})
        self.assertEqual(len(m["plan"]["pasos"]), 2)

    def test_cancelar_sin_coincidencias_o_con_datos_malos(self):
        c, gid, conv = self.listo()
        self.programadas(c, conv)
        m = self.cancelar(c, conv, {"grupo": "Uno", "desde": "2098-01-01", "hasta": "2098-12-31"})
        self.assertNotIn("plan", m)
        self.assertIn("No cancelé nada", m["texto"])
        self.assertIn("no es válida", self.cancelar(c, conv, {"desde": "pronto"})["texto"])
        self.assertIn("no encontré el grupo", self.cancelar(c, conv, {"grupo": "Otro"})["texto"])
        self.assertIn("solo puedo cancelar programadas de TikTok, YouTube y Facebook", self.cancelar(c, conv, {"redes": ["instagram"]})["texto"])

    def test_cancelar_no_toca_lo_que_ya_se_esta_publicando(self):
        c, gid, conv = self.listo()
        self.programadas(c, conv)
        m = self.cancelar(c, conv, {"grupo": "Uno"})
        self.db.run("UPDATE tiktok_posts SET estado = 'publicando' WHERE archivo_id = 'V1'")      # arranco entre proponer y confirmar
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["estado"], "parcial")
        self.assertEqual([s["estado"] for s in p["pasos"]], ["error", "ok"])
        self.assertEqual({f["archivo_id"]: f["estado"] for f in self.posts()}, {"V1": "publicando", "V2": "cancelado"})

    # ------------------------------------------------------------------ marcar como ya publicado
    def marcar(self, c, conv, datos):
        return self.decir(c, conv, "Va.\n<SUPER_MARK>" + json.dumps(datos) + "</SUPER_MARK>")

    def test_marcar_mueve_el_video_cuando_salio_en_todas_sus_redes(self):
        c, gid, conv = self.listo()
        m = self.marcar(c, conv, {"grupo": "Uno", "red": "tiktok", "archivos": ["video 1.mp4"]})
        self.assertEqual(m["plan"]["tipo"], "marcar")
        self.assertEqual(self.db.run("SELECT * FROM video_publicado"), [])           # propone, no marca
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertIn("pasó a YA PUBLICADOS", p["pasos"][0]["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])
        self.assertEqual([(f["archivo_id"], f["red"]) for f in self.db.run("SELECT * FROM video_publicado")], [("V1", "tiktok")])

    def test_marcar_con_otra_red_pendiente_lo_deja_en_dedika_app(self):
        c, gid, conv = self.listo(redes=("tiktok", "youtube"))
        m = self.marcar(c, conv, {"grupo": "Uno", "red": "tiktok", "archivos": ["video 1.mp4"]})
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertIn("hasta salir también en YouTube", p["pasos"][0]["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_marcar_todos_los_pendientes(self):
        c, gid, conv = self.listo()
        self.db.run("INSERT INTO video_publicado (grupo_id, archivo_id, red, publicado) VALUES (%s, 'V1', 'tiktok', %s)", (gid, ahora()))
        m = self.marcar(c, conv, {"grupo": "Uno", "red": "tiktok", "archivos": [], "todos_pendientes": True})
        self.assertEqual([p["archivo"] for p in m["plan"]["pasos"]], ["video 2.mp4"])

    def test_marcar_rechaza_lo_que_no_corresponde(self):
        c, gid, conv = self.listo()
        self.assertIn("en qué red", self.marcar(c, conv, {"grupo": "Uno", "archivos": ["video 1.mp4"]})["texto"])
        self.assertIn("no usa Facebook", self.marcar(c, conv, {"grupo": "Uno", "red": "facebook", "archivos": ["video 1.mp4"]})["texto"])
        m = self.marcar(c, conv, {"grupo": "Uno", "red": "tiktok", "archivos": ["fantasma.mp4"]})
        self.assertNotIn("plan", m)
        self.assertIn("fantasma.mp4", m["texto"])
        self.db.run("INSERT INTO video_publicado (grupo_id, archivo_id, red, publicado) VALUES (%s, 'V1', 'tiktok', %s)", (gid, ahora()))
        self.assertIn("ya estaba marcado", self.marcar(c, conv, {"grupo": "Uno", "red": "tiktok", "archivos": ["video 1.mp4"]})["texto"])

    # ------------------------------------------------------------------ mover archivos entre carpetas de Drive
    def mover(self, c, conv, datos):
        return self.decir(c, conv, "Va.\n<SUPER_MOVER>" + json.dumps(datos) + "</SUPER_MOVER>")

    def con_subcarpeta(self):
        """Agrega «Temporada 1» dentro de DEDIKA APP (con un archivo) y «Viejos» dentro de YA PUBLICADOS."""
        self.drive.archivos["T1"] = {"name": "Temporada 1", "parents": ["ROOT"], "mimeType": drive.CARPETA}
        self.drive.archivos["VIEJOS"] = {"name": "Viejos", "parents": ["PUB"], "mimeType": drive.CARPETA}

    def test_mover_propone_y_solo_mueve_al_confirmar(self):
        c, gid, conv = self.listo()
        m = self.mover(c, conv, [{"grupo": "Uno", "origen": "DEDIKA APP", "destino": "YA PUBLICADOS", "archivos": ["video 1.mp4"]}])
        self.assertEqual((m["plan"]["tipo"], m["plan"]["estado"]), ("mover", "pendiente"))
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])            # propone, no mueve
        self.assertEqual((m["plan"]["pasos"][0]["origen"], m["plan"]["pasos"][0]["destino"]), ("DEDIKA APP", "YA PUBLICADOS"))
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["pasos"][0]["estado"], "ok")
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])
        self.assertEqual(self.drive.archivos["V2"]["parents"], ["ROOT"])            # los demas no se tocan

    def test_mover_todos_deja_las_subcarpetas_y_acepta_rutas(self):
        c, gid, conv = self.listo()
        self.con_subcarpeta()
        m = self.mover(c, conv, {"grupo": "Uno", "origen": "", "destino": "YA PUBLICADOS/Viejos", "todos": True, "archivos": []})
        self.assertEqual(sorted(p["archivo"] for p in m["plan"]["pasos"]), ["notas.txt", "video 1.mp4", "video 2.mp4"])
        self.confirmar(c, m["plan"]["id"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["VIEJOS"])
        self.assertEqual(self.drive.archivos["T1"]["parents"], ["ROOT"])            # la subcarpeta solo se mueve si se nombra

    def test_mover_rechaza_lo_que_no_corresponde(self):
        c, gid, conv = self.listo()
        base = {"grupo": "Uno", "origen": "DEDIKA APP", "destino": "YA PUBLICADOS", "archivos": ["video 1.mp4"]}
        self.assertIn("falta decir a qué carpeta", self.mover(c, conv, {**base, "destino": ""})["texto"])
        self.assertIn("no encontré la carpeta «Fantasma»", self.mover(c, conv, {**base, "destino": "Fantasma"})["texto"])
        self.assertIn("la misma carpeta", self.mover(c, conv, {**base, "destino": "DEDIKA APP"})["texto"])
        m = self.mover(c, conv, {**base, "archivos": ["fantasma.mp4"]})
        self.assertNotIn("plan", m)
        self.assertIn("fantasma.mp4", m["texto"])
        m = self.mover(c, conv, {**base, "archivos": ["YA PUBLICADOS"]})            # la estructura de la app no se mueve
        self.assertNotIn("plan", m)
        self.assertIn("estructura de la app", m["texto"])
        self.assertEqual(self.drive.archivos["PUB"]["parents"], ["ROOT"])

    def test_mover_no_toca_lo_que_tiene_una_publicacion_programada(self):
        c, gid, conv = self.listo()
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.confirmar(c, t["plan"]["id"])
        m = self.mover(c, conv, {"grupo": "Uno", "origen": "DEDIKA APP", "destino": "YA PUBLICADOS", "archivos": ["video 1.mp4"]})
        self.assertNotIn("plan", m)
        self.assertIn("cancélala primero", m["texto"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_mover_con_nombre_repetido_pide_reemplazar_y_manda_el_viejo_a_la_papelera(self):
        c, gid, conv = self.listo()
        self.drive.archivos["VIEJO"]["name"] = "video 1.mp4"                        # ya hay uno igual en YA PUBLICADOS
        base = {"grupo": "Uno", "origen": "DEDIKA APP", "destino": "YA PUBLICADOS", "archivos": ["video 1.mp4"]}
        m = self.mover(c, conv, base)
        self.assertNotIn("plan", m)
        self.assertIn("reemplazar", m["texto"])
        papelera = []
        real = self.drive

        def espia(metodo, url, **kw):
            if metodo == "PATCH" and (kw.get("json") or {}).get("trashed"):
                papelera.append(url.rsplit("/", 1)[1])
            return real(metodo, url, **kw)
        with mock.patch.object(drive, "_http", espia):
            m = self.mover(c, conv, {**base, "reemplazar": True})
            self.assertEqual(m["plan"]["pasos"][0]["reemplaza"], "video 1.mp4")
            p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["pasos"][0]["estado"], "ok")
        self.assertIn("papelera", p["pasos"][0]["mensaje"])
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["PUB"])
        self.assertEqual(papelera, ["VIEJO"])

    def test_mover_una_carpeta_dentro_de_si_misma_no_se_puede(self):
        c, gid, conv = self.listo()
        self.con_subcarpeta()
        m = self.mover(c, conv, {"grupo": "Uno", "origen": "DEDIKA APP", "destino": "Temporada 1", "archivos": ["Temporada 1"]})
        self.assertNotIn("plan", m)
        self.assertIn("sí misma", m["texto"])

    def test_un_programado_entre_proponer_y_confirmar_frena_el_movimiento(self):
        c, gid, conv = self.listo()
        m = self.mover(c, conv, {"grupo": "Uno", "origen": "DEDIKA APP", "destino": "YA PUBLICADOS", "archivos": ["video 1.mp4"]})
        t = self.decir(c, conv, plan([tt("video 1.mp4")]))
        self.confirmar(c, t["plan"]["id"])                                          # se programa DESPUES de proponer el movimiento
        p = self.confirmar(c, m["plan"]["id"]).get_json()["plan"]
        self.assertEqual(p["pasos"][0]["estado"], "error")
        self.assertEqual(self.drive.archivos["V1"]["parents"], ["ROOT"])

    def test_gemini_ve_las_carpetas_para_poder_mover(self):
        c, gid, conv = self.listo()
        self.con_subcarpeta()
        self.decir(c, conv, "Hola")
        estado = self.llamada.call_args[0][2]
        self.assertIn("Carpetas dentro de DEDIKA APP: YA PUBLICADOS, Temporada 1", estado)
        self.assertIn("subcarpetas Viejos", estado)

    # ------------------------------------------------------------------ varios grupos
    def test_un_grupo_ajeno_no_se_puede_nombrar(self):
        c, gid, conv = self.listo()
        otro, gid2, _ = self.listo(nombre="Dos", sub="s2", email="beto@gmail.com")
        m = self.decir(c, conv, plan([tt("video 1.mp4", grupo="Dos")]))
        self.assertNotIn("plan", m)
        self.assertIn("no encontré el grupo", m["texto"])

    def test_con_varios_grupos_hay_que_decir_cual(self):
        c, gid, conv = self.listo()
        c.post("/api/grupos", json={"nombre": "Dos", "redes": ["tiktok"]}, headers=ORIGEN)
        m = self.decir(c, conv, plan([tt("video 1.mp4", grupo="")]))
        self.assertNotIn("plan", m)
        self.assertIn("falta decir de qué grupo", m["texto"])


if __name__ == "__main__":
    unittest.main()
