"""Pruebas de los recordatorios que maneja Gemini y se ven en la campanita. Base temporal; sin red."""
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import drive, planes, recordatorios, tiktok_publicar as tp  # noqa: E402
from app.db import Database  # noqa: E402
from test_facebook_publicar import PruebasFacebookPublicar  # noqa: E402
from test_tiktok_publicar import ORIGEN, DriveFalso  # noqa: E402


def recordar(items, intro="Listo, te dejo la propuesta."):
    return intro + "\n\n<SUPER_RECORDATORIO>\n" + json.dumps(items) + "\n</SUPER_RECORDATORIO>"


def rec(texto="Se acaban los videos de la página X", evento="2099-11-07", avisar=None):
    return {"texto": texto, "evento": evento, "avisar": avisar}


class PruebasRecordatorios(unittest.TestCase):
    cliente = PruebasFacebookPublicar.cliente
    listo = PruebasFacebookPublicar.listo
    decir = PruebasFacebookPublicar.decir

    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))

    def proponer(self, c, conv, items):
        return self.decir(c, conv, recordar(items))

    def confirmar(self, c, plan):
        return c.post(f"/api/gema/planes/{plan['id']}/confirmar", json={}, headers=ORIGEN).get_json()["plan"]

    def lista(self, c):
        return c.get("/api/recordatorios").get_json()

    def uid(self):
        return self.db.uno("SELECT id FROM usuarios")["id"]

    def meter(self, uid, texto, avisar, estado="pendiente", evento=None):
        rid = "r%d" % (len(self.db.run("SELECT id FROM recordatorios")) + 1)
        self.db.run("INSERT INTO recordatorios (id, usuario_id, texto, evento_para, avisar_para, estado, creado) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (rid, uid, texto, evento, avisar, estado, "2026-01-01T00:00:00Z"))
        return rid

    # ------------------------------------------------------------------ proponer: sin decir cuándo, un día antes
    def test_sin_decir_cuando_avisa_un_dia_antes_a_las_9_y_no_guarda_nada(self):
        c, gid, conv = self.listo()
        m = self.proponer(c, conv, [rec()])
        paso = m["plan"]["pasos"][0]
        self.assertEqual((m["plan"]["tipo"], paso["accion"], paso["cuando"], paso["evento"], paso["por_defecto"]),
                         ("recordar", "recordar", "2099-11-06T09:00:00", "2099-11-07", True))
        self.assertNotIn("usuario_id", paso)                      # la tarjeta no muestra datos internos
        self.assertEqual(self.db.run("SELECT * FROM recordatorios"), [])

    def test_evento_con_hora_avisa_un_dia_antes_a_la_misma_hora(self):
        c, gid, conv = self.listo()
        paso = self.proponer(c, conv, [rec(evento="2099-11-07T18:30:00")])["plan"]["pasos"][0]
        self.assertEqual(paso["cuando"], "2099-11-06T18:30:00")

    def test_fecha_pedida_sin_hora_avisa_ese_dia_a_las_9_y_sin_evento(self):
        c, gid, conv = self.listo()
        paso = self.proponer(c, conv, [rec(evento=None, avisar="2099-11-04")])["plan"]["pasos"][0]
        self.assertEqual((paso["cuando"], paso["evento"], paso["por_defecto"]), ("2099-11-04T09:00:00", None, False))

    def test_aviso_que_dijo_la_persona_manda_sobre_el_de_un_dia_antes(self):
        c, gid, conv = self.listo()
        paso = self.proponer(c, conv, [rec(avisar="2099-11-04T15:20:00")])["plan"]["pasos"][0]
        self.assertEqual((paso["cuando"], paso["por_defecto"]), ("2099-11-04T15:20:00", False))

    def test_se_descarta_lo_que_no_se_puede_avisar(self):
        c, gid, conv = self.listo()
        hoy = tp._now(self.app.config["DK"]).strftime("%Y-%m-%d")
        m = self.proponer(c, conv, [rec(evento=hoy)])                          # el aviso de un día antes ya pasó
        self.assertIsNone(m.get("plan"))
        self.assertIn("un día antes ya pasó", m["texto"])
        m = self.proponer(c, conv, [rec(evento=None, avisar=None)])
        self.assertIsNone(m.get("plan"))
        self.assertIn("falta la fecha del evento", m["texto"])
        m = self.proponer(c, conv, [rec(avisar="2000-01-01T10:00:00")])
        self.assertIsNone(m.get("plan"))
        self.assertIn("ya pasó", m["texto"])
        m = self.proponer(c, conv, [rec(texto="")])
        self.assertIsNone(m.get("plan"))
        self.assertEqual(self.db.run("SELECT * FROM recordatorios"), [])

    # ------------------------------------------------------------------ confirmar y la campanita
    def test_confirmar_guarda_y_no_sale_en_la_campanita_hasta_su_hora(self):
        c, gid, conv = self.listo()
        plan = self.confirmar(c, self.proponer(c, conv, [rec()])["plan"])
        self.assertEqual((plan["estado"], plan["pasos"][0]["estado"]), ("terminado", "ok"))
        j = self.lista(c)
        self.assertEqual((j["sin_leer"], j["avisos"]), (0, []))          # los que van a vencer no se muestran
        self.assertNotIn("proximos", j)
        (r,) = self.db.run("SELECT * FROM recordatorios")
        self.assertEqual((r["texto"], r["evento_para"], r["estado"]), ("Se acaban los videos de la página X", "2099-11-07", "pendiente"))
        self.assertEqual(r["avisar_para"][:16], "2099-11-06T09:00")

    def test_confirmar_dos_veces_el_mismo_recordatorio_no_se_duplica(self):
        c, gid, conv = self.listo()
        self.confirmar(c, self.proponer(c, conv, [rec()])["plan"])
        plan = self.confirmar(c, self.proponer(c, conv, [rec()])["plan"])
        self.assertIn("Ya lo tenías", plan["pasos"][0]["mensaje"])
        self.assertEqual(len(self.db.run("SELECT * FROM recordatorios")), 1)

    def test_a_su_hora_es_un_aviso_sin_leer_y_se_marca_leido(self):
        c, gid, conv = self.listo()
        rid = self.meter(self.uid(), "Llamar", "2000-01-01T10:00:00", evento="2000-01-02")
        j = self.lista(c)
        self.assertEqual((j["sin_leer"], [a["id"] for a in j["avisos"]]), (1, [rid]))
        self.assertEqual(c.post("/api/recordatorios/leidos", json={"ids": [rid]}, headers=ORIGEN).status_code, 200)
        j = self.lista(c)
        self.assertEqual((j["sin_leer"], j["avisos"]), (0, []))           # leído = ya no se muestra
        self.assertEqual(c.post(f"/api/recordatorios/{rid}/leido", json={}, headers=ORIGEN).status_code, 404)

    def test_archivar_lo_deja_debajo_y_se_borra_del_archivo(self):
        c, gid, conv = self.listo()
        a, b = self.meter(self.uid(), "Uno", "2000-01-01T10:00:00"), self.meter(self.uid(), "Dos", "2000-01-01T11:00:00")
        futuro = self.meter(self.uid(), "Tres", "2099-01-01T11:00:00")
        self.assertEqual(c.post(f"/api/recordatorios/{futuro}/archivar", json={}, headers=ORIGEN).status_code, 404)   # aún no llegó
        self.assertEqual(c.post(f"/api/recordatorios/{a}/archivar", json={}, headers=ORIGEN).status_code, 200)
        j = self.lista(c)
        self.assertEqual((j["sin_leer"], sorted((x["id"], x["estado"]) for x in j["avisos"])), (1, sorted([(a, "archivado"), (b, "pendiente")])))
        c.post("/api/recordatorios/leidos", json={"ids": [b]}, headers=ORIGEN)             # al cerrar la campanita
        for _ in range(2):                                                                  # el archivado vuelve cada vez que se abre
            j = self.lista(c)
            self.assertEqual((j["sin_leer"], [(x["id"], x["estado"]) for x in j["avisos"]]), (0, [(a, "archivado")]))
        self.assertEqual(c.delete(f"/api/recordatorios/{a}", headers=ORIGEN).status_code, 200)
        self.assertEqual(self.lista(c)["avisos"], [])
        self.assertEqual(c.delete(f"/api/recordatorios/{a}", headers=ORIGEN).status_code, 404)
        self.assertEqual(self.db.uno("SELECT estado FROM recordatorios WHERE id = %s", (futuro,))["estado"], "pendiente")

    def test_cada_persona_ve_solo_los_suyos(self):
        c, gid, conv = self.listo()
        self.db.run("INSERT INTO usuarios (id, google_sub, email, nombre, creado) VALUES ('otro', 'sub2', 'o@x.com', 'Otro', '2026-01-01T00:00:00Z')")
        ajeno = self.meter("otro", "Ajeno", "2000-01-01T10:00:00")
        self.assertEqual(self.lista(c)["avisos"], [])
        self.assertEqual(c.post(f"/api/recordatorios/{ajeno}/leido", json={}, headers=ORIGEN).status_code, 404)
        self.assertEqual(c.delete(f"/api/recordatorios/{ajeno}", headers=ORIGEN).status_code, 404)
        self.assertEqual(self.db.uno("SELECT estado FROM recordatorios WHERE id = %s", (ajeno,))["estado"], "pendiente")

    def test_sin_sesion_no_hay_campanita(self):
        c, gid, conv = self.listo()
        self.assertIn(self.app.test_client().get("/api/recordatorios").status_code, (401, 403))

    # ------------------------------------------------------------------ lo que ve Gemini
    def test_gemini_ve_los_recordatorios_pendientes(self):
        c, gid, conv = self.listo(pagina=False)
        self.meter(self.uid(), "Renovar dominio", "2099-03-01T09:00:00", evento="2099-03-02")
        self.meter(self.uid(), "Ya leído", "2000-01-01T09:00:00", estado="leido")
        with mock.patch.object(drive, "_http", DriveFalso()), self.app.app_context():
            cola = planes.texto_cola(self.app, self.uid())
        self.assertIn("RECORDATORIOS", cola)
        self.assertIn("Renovar dominio", cola)
        self.assertNotIn("Ya leído", cola)
        self.assertIn("2099-03-02", cola)

    def test_zona_del_navegador_convierte_la_hora_guardada(self):
        c, gid, conv = self.listo()
        self.meter(self.uid(), "Zona", "2099-06-01T12:00:00")
        mx = recordatorios.a_zona(self.app.config["DK"], recordatorios.gema.zona_de("America/Mexico_City"), "2099-06-01T12:00:00")
        self.assertRegex(mx, r"^2099-06-01T\d\d:00$")
        self.assertEqual(recordatorios.a_zona(self.app.config["DK"], None, "2099-06-01"), "2099-06-01")      # una fecha sola no se mueve


if __name__ == "__main__":
    unittest.main()
