"""Pruebas de la lista de acceso: solo el administrador la maneja; quien no esta en la lista queda como solicitud."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_auth import ORIGEN, PruebasAuth, info  # noqa: E402

ADMIN = {"ADMIN_EMAILS": {"jefe@gmail.com"}, "REGISTRO_ABIERTO": False}


class PruebasAcceso(unittest.TestCase):
    cliente, crear, crear_misma_db, entrar = (PruebasAuth.cliente, PruebasAuth.crear, PruebasAuth.crear_misma_db, PruebasAuth.entrar)
    assertIn = unittest.TestCase.assertIn

    def admin(self):
        c = self.crear(**ADMIN)
        self.entrar(c, info("a1", "jefe@gmail.com", name="Jefe"))
        return c

    def test_solo_el_administrador_ve_y_cambia_la_lista(self):
        admin = self.admin()
        self.assertEqual(admin.post("/api/acceso/correos", json={"email": "ana@gmail.com"}, headers=ORIGEN).status_code, 200)
        ana = self.crear_misma_db(**ADMIN)
        self.assertEqual(self.entrar(ana, info("s1", "ana@gmail.com")).headers["Location"], "/cuenta")  # ya esta en la lista
        self.assertEqual(ana.get("/api/auth/me").get_json()["usuario"]["rol"], "miembro")
        self.assertEqual(ana.get("/api/acceso").status_code, 403)
        self.assertEqual(ana.post("/api/acceso/correos", json={"email": "otro@gmail.com"}, headers=ORIGEN).status_code, 403)
        self.assertEqual(ana.delete("/api/acceso/correos/ana@gmail.com", headers=ORIGEN).status_code, 403)
        self.assertEqual(ana.delete("/api/acceso/solicitudes/x@gmail.com", headers=ORIGEN).status_code, 403)
        self.assertEqual([f["email"] for f in admin.get("/api/acceso").get_json()["correos"]], ["ana@gmail.com"])

    def test_quien_no_esta_queda_como_solicitud_y_al_aprobarlo_entra(self):
        admin = self.admin()
        nueva = self.crear_misma_db(**ADMIN)
        r = self.entrar(nueva, info("s2", "Nueva@Gmail.com", name="Nueva"))
        self.assertIn("error=sin_acceso", r.headers["Location"])
        sol = admin.get("/api/acceso").get_json()["solicitudes"]
        self.assertEqual([(f["email"], f["nombre"]) for f in sol], [("nueva@gmail.com", "Nueva")])
        j = admin.post("/api/acceso/correos", json={"email": " NUEVA@gmail.com "}, headers=ORIGEN).get_json()
        self.assertEqual((j["solicitudes"], [f["email"] for f in j["correos"]]), ([], ["nueva@gmail.com"]))
        self.assertEqual(self.entrar(nueva, info("s2", "nueva@gmail.com", name="Nueva")).headers["Location"], "/cuenta")

    def test_al_quitar_un_correo_pierde_el_acceso_de_inmediato(self):
        admin = self.admin()
        admin.post("/api/acceso/correos", json={"email": "ana@gmail.com"}, headers=ORIGEN)
        ana = self.crear_misma_db(**ADMIN)
        self.entrar(ana, info("s1", "ana@gmail.com"))
        self.assertIsNotNone(ana.get("/api/auth/me").get_json()["usuario"])
        admin.delete("/api/acceso/correos/ana@gmail.com", headers=ORIGEN)
        self.assertIsNone(ana.get("/api/auth/me").get_json()["usuario"])
        self.assertIn("error=sin_acceso", self.entrar(ana, info("s1", "ana@gmail.com")).headers["Location"])

    def test_correo_invalido_e_ignorar_solicitud(self):
        admin = self.admin()
        for malo in ("", "sin-arroba", "a@b", "a b@c.com"):
            self.assertEqual(admin.post("/api/acceso/correos", json={"email": malo}, headers=ORIGEN).status_code, 400, malo)
        self.entrar(self.crear_misma_db(**ADMIN), info("s3", "curioso@gmail.com"))
        j = admin.delete("/api/acceso/solicitudes/curioso@gmail.com", headers=ORIGEN).get_json()
        self.assertEqual(j["solicitudes"], [])

    def test_la_configuracion_publica_trae_el_contacto(self):
        c = self.crear(CONTACTO_ACCESO="WhatsApp 55 1234 5678", **ADMIN)
        self.assertEqual(c.get("/api/config").get_json()["contacto_acceso"], "WhatsApp 55 1234 5678")


if __name__ == "__main__":
    unittest.main()
