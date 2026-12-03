import json
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

import test_agentes as ta  # noqa: E402
from app import flujos_ejecutor as fe, gemini_dedika, tiktok_publicar as tpub  # noqa: E402

HOY = datetime(2030, 1, 7, 9, 3)      # lunes


class PruebasEjecutor(ta.PruebasPublicacionesAgente):
    def preparar(self, **flujo):
        c, gid, llave = self.agente(permisos=("leer", "crear", "publicar_youtube", "flujos"), max_dia=5)
        cuerpo = dict({"nombre": "Diario", "horarios": ["09:00"], "carpeta": {"grupo_id": gid, "id": "ROOT", "ruta": "DEDIKA APP"},
                       "redes": ["youtube"], "toma": "nombre"}, **flujo)
        r = self.app.test_client().post("/api/agente/v1/flujos", json=cuerpo, headers={"Authorization": "Bearer " + llave})
        self.assertEqual(r.status_code, 201, r.get_json())
        return gid

    def vuelta(self, momento=HOY):
        with mock.patch.object(tpub, "_now", return_value=momento), \
             mock.patch.object(gemini_dedika, "generar", return_value=("Texto de Gemini", None, 200)):
            fe.tick(self.app)

    def posts(self):
        return self.db.run("SELECT * FROM youtube_posts ORDER BY creada")

    def test_publica_una_sola_vez_por_horario(self):
        self.preparar()
        self.vuelta()
        self.vuelta()
        self.assertEqual([(p["archivo_id"], p["descripcion"]) for p in self.posts()], [("V1", "Texto de Gemini")])

    def test_no_repite_video_y_salta_si_no_quedan(self):
        self.preparar()
        for dia in (7, 8, 9):
            self.vuelta(HOY.replace(day=dia))
        self.assertEqual(sorted(p["archivo_id"] for p in self.posts()), ["V1", "V2"])
        estados = [f["estado"] for f in self.db.run("SELECT estado FROM flujos_corridas ORDER BY dia")]
        self.assertEqual(estados, ["ok", "ok", "saltado"])

    def test_fuera_de_hora_dia_inactivo_o_pausado_no_hace_nada(self):
        self.preparar(dias=["mar"])
        self.vuelta()                                  # lunes
        self.vuelta(HOY.replace(day=8, hour=8))        # antes de hora
        self.vuelta(HOY.replace(day=8, hour=11))       # ya paso la tolerancia
        self.db.run("UPDATE agentes_flujos SET activo = 0")
        self.vuelta(HOY.replace(day=8))
        self.assertEqual(self.posts(), [])

    def test_llave_revocada_no_publica(self):
        self.preparar()
        self.db.run("UPDATE agentes_llaves SET estado = 'revocada'")
        self.vuelta()
        self.assertEqual(self.posts(), [])


# que no se repitan aqui las pruebas heredadas
for _n in [n for n in dir(ta.PruebasAgentes) + dir(ta.PruebasPublicacionesAgente) if n.startswith("test_")]:
    if _n not in PruebasEjecutor.__dict__:
        setattr(PruebasEjecutor, _n, None)

if __name__ == "__main__":
    unittest.main()
