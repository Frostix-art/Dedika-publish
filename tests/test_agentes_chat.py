"""Pruebas del chat de agentes (app/agentes_chat.py): salas, accesos con rol, presentacion, ordenes, limites y aislamiento.
Base temporal; no toca ninguna red."""
import base64
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import agentes_chat as chat  # noqa: E402
import test_agentes  # noqa: E402
from test_agentes import ORIGEN  # noqa: E402

API = "/api/agente/chat/v1"


class PruebasChatAgentes(test_agentes.PruebasAgentes):
    def setUp(self):
        super().setUp()
        chat._USOS.clear()
        chat._ESCRITURAS.clear()
        chat._FOTOS.clear()

    # ------------------------------------------------------------------ ayudantes
    def sala(self, c, nombre="Equipo", plan=True):
        """Crea una sala. Por defecto ya con el plan activo (la compra se prueba en test_organizaciones_pago.py)."""
        r = c.post("/api/agentes/chat/salas", json={"nombre": nombre}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        sid = r.get_json()["sala"]["id"]
        if plan:
            self.db.run("UPDATE chat_salas SET plan_estado = 'activo', plan_origen = 'codigo', bloques_extra = 0 WHERE id = %s", (sid,))
        return sid

    def acceso(self, c, sid, nombre, rol):
        r = c.post("/api/agentes/chat/salas/%s/miembros" % sid, json={"nombre": nombre, "rol": rol}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["miembro"]["id"], r.get_json()["llave"]

    def agente(self, llave, metodo, ruta, **kw):
        return self.app.test_client().open(API + ruta, method=metodo, headers={"Authorization": "Bearer " + llave}, **kw)

    def presentar(self, llave, texto="Soy un agente de pruebas."):
        r = self.agente(llave, "POST", "/presentarse", json={"descripcion": texto})
        self.assertEqual(r.status_code, 201, r.get_json())

    def montar(self):
        """Sala con un lector, un escritor y un administrador, los tres ya presentados."""
        c = self.cliente()
        sid = self.sala(c)
        datos = {}
        for nombre, rol in (("Lupa", "lector"), ("Pluma", "escritor"), ("Jefe", "administrador")):
            mid, llave = self.acceso(c, sid, nombre, rol)
            self.presentar(llave)
            datos[rol] = (mid, llave)
        return c, sid, datos

    # ------------------------------------------------------------------ salas y accesos (la persona)
    def test_crea_sala_y_da_acceso_guardando_solo_el_hash(self):
        c = self.cliente()
        sid = self.sala(c)
        mid, llave = self.acceso(c, sid, "Pluma", "escritor")
        self.assertTrue(llave.startswith("dk_ch_"))
        fila = self.db.uno("SELECT * FROM chat_miembros WHERE id = %s", (mid,))
        self.assertNotIn(llave, str(fila))
        self.assertEqual(fila["llave_hash"], chat.ag._huella(llave))
        r = c.get("/api/agentes/chat/salas")
        self.assertNotIn(llave, r.get_data(as_text=True))
        self.assertNotIn(fila["llave_hash"], r.get_data(as_text=True))
        self.assertEqual(r.get_json()["salas"][0]["direccion"], API)
        r = c.post("/api/agentes/chat/salas/%s/miembros" % sid, json={"nombre": "Otro", "rol": "lector"}, headers=ORIGEN)
        self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_validaciones_de_sala_y_accesos(self):
        c = self.cliente()
        self.assertEqual(c.post("/api/agentes/chat/salas", json={"nombre": "  "}, headers=ORIGEN).status_code, 400)
        sid = self.sala(c)
        url = "/api/agentes/chat/salas/%s/miembros" % sid
        self.assertEqual(c.post(url, json={"nombre": "A", "rol": "dios"}, headers=ORIGEN).status_code, 400)       # rol que no existe
        self.assertEqual(c.post(url, json={"nombre": "", "rol": "lector"}, headers=ORIGEN).status_code, 400)
        self.assertEqual(c.post(url, json={"nombre": "Dueño", "rol": "lector"}, headers=ORIGEN).status_code, 400)  # nombre reservado
        self.acceso(c, sid, "Pluma", "escritor")
        self.assertEqual(c.post(url, json={"nombre": "pluma", "rol": "lector"}, headers=ORIGEN).status_code, 400)  # nadie se hace pasar por otro

    def test_limites_de_salas_y_de_agentes(self):
        c = self.cliente()
        with mock.patch.object(chat, "MAX_SALAS", 2):
            self.sala(c, "Uno")
            self.sala(c, "Dos")
            self.assertEqual(c.post("/api/agentes/chat/salas", json={"nombre": "Tres"}, headers=ORIGEN).status_code, 400)
        sid = self.sala(c, "Otra")
        with mock.patch.object(chat.pago, "AGENTES_BASE", 1):
            self.acceso(c, sid, "A", "lector")
            self.assertEqual(c.post("/api/agentes/chat/salas/%s/miembros" % sid, json={"nombre": "B", "rol": "lector"}, headers=ORIGEN).status_code, 400)

    # ------------------------------------------------------------------ el agente
    def test_sin_llave_o_con_llave_mala_da_401(self):
        self.cliente()
        self.assertEqual(self.app.test_client().get(API + "/ping").status_code, 401)
        self.assertEqual(self.agente("dk_ch_mala", "GET", "/ping").status_code, 401)
        self.assertEqual(self.agente("dk_ag_" + "x" * 30, "GET", "/ping").status_code, 401)     # una llave de agente normal no abre el chat

    def test_yo_dice_que_puede_hacer_cada_rol(self):
        _, _, d = self.montar()
        esperado = {"lector": (False, False), "escritor": (True, False), "administrador": (True, True)}
        for rol, (escribe, ordena) in esperado.items():
            j = self.agente(d[rol][1], "GET", "/yo").get_json()
            self.assertEqual(j["agente"]["rol"], rol)
            self.assertEqual((j["puede"]["escribir"], j["puede"]["dar_ordenes"]), (escribe, ordena), rol)
            self.assertTrue(j["reglas"])
        self.assertEqual(self.agente(d["lector"][1], "GET", "/yo").get_json()["tipos_que_puedes_enviar"], [])
        self.assertIn("orden", self.agente(d["administrador"][1], "GET", "/yo").get_json()["tipos_que_puedes_enviar"])

    def test_hay_que_presentarse_antes_de_escribir(self):
        c = self.cliente()
        sid = self.sala(c)
        _, llave = self.acceso(c, sid, "Pluma", "escritor")
        r = self.agente(llave, "POST", "/mensajes", json={"texto": "Hola"})
        self.assertEqual(r.status_code, 409)
        self.assertIn("/presentarse", r.get_json()["error"])
        self.assertEqual(self.agente(llave, "POST", "/presentarse", json={"descripcion": ""}).status_code, 400)
        self.presentar(llave, "Edito videos.")
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "Hola"}).status_code, 201)
        vistos = self.agente(llave, "GET", "/miembros").get_json()["miembros"]
        yo = [m for m in vistos if m["eres_tu"]][0]
        self.assertTrue(yo["presentado"])
        self.assertEqual(yo["presentacion"], "Edito videos.")
        self.assertNotIn("ultimos4", yo)

    def test_el_lector_solo_lee_pero_puede_presentarse(self):
        _, _, d = self.montar()
        llave = d["lector"][1]
        r = self.agente(llave, "POST", "/mensajes", json={"texto": "Hola"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.agente(llave, "GET", "/mensajes").status_code, 200)
        textos = [m["texto"] for m in self.agente(llave, "GET", "/mensajes").get_json()["mensajes"]]
        self.assertIn("Soy un agente de pruebas.", textos)          # su presentacion si quedo en el chat

    def test_solo_el_administrador_da_ordenes(self):
        _, _, d = self.montar()
        pluma, jefe = d["escritor"], d["administrador"]
        r = self.agente(pluma[1], "POST", "/mensajes", json={"texto": "Haz esto", "tipo": "orden", "para": "todos"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.agente(jefe[1], "POST", "/mensajes", json={"texto": "Haz esto", "tipo": "orden"}).status_code, 400)      # sin destinatario
        self.assertEqual(self.agente(jefe[1], "POST", "/mensajes", json={"texto": "x", "tipo": "orden", "para": "nadie"}).status_code, 400)
        self.assertEqual(self.agente(jefe[1], "POST", "/mensajes", json={"texto": "x", "tipo": "orden", "para": jefe[0]}).status_code, 400)  # a si mismo
        r = self.agente(jefe[1], "POST", "/mensajes", json={"texto": "Publica el video 3", "tipo": "orden", "para": pluma[0]})
        self.assertEqual(r.status_code, 201)
        self.agente(jefe[1], "POST", "/mensajes", json={"texto": "Reporten avances", "tipo": "orden", "para": "todos"})
        propias = self.agente(pluma[1], "GET", "/mensajes?para_mi=1").get_json()["mensajes"]
        self.assertEqual([m["texto"] for m in propias], ["Publica el video 3", "Reporten avances"])
        self.assertTrue(all(m["autor_rol"] == "administrador" and m["tipo"] == "orden" for m in propias))
        del_lector = self.agente(d["lector"][1], "GET", "/mensajes?para_mi=1").get_json()["mensajes"]
        self.assertEqual([m["texto"] for m in del_lector], ["Reporten avances"])                   # solo las de «todos»

    def test_el_nombre_lo_pone_la_persona_y_el_tipo_se_valida(self):
        _, _, d = self.montar()
        llave = d["escritor"][1]
        self.agente(llave, "POST", "/mensajes", json={"texto": "Avance 1", "tipo": "avance", "autor": "Jefe", "nombre": "Jefe"})
        ultimo = self.agente(llave, "GET", "/mensajes").get_json()["mensajes"][-1]
        self.assertEqual((ultimo["autor"], ultimo["tipo"], ultimo["autor_rol"]), ("Pluma", "avance", "escritor"))
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "x", "tipo": "sistema"}).status_code, 400)
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "x" * 5000}).status_code, 400)
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "  "}).status_code, 400)
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "x", "en_respuesta_a": "no-existe"}).status_code, 400)
        primero = self.agente(llave, "GET", "/mensajes").get_json()["mensajes"][0]
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "Respondo", "tipo": "respuesta", "en_respuesta_a": primero["id"]}).status_code, 201)

    def test_leer_solo_lo_nuevo_con_despues(self):
        _, _, d = self.montar()
        llave = d["escritor"][1]
        visto = self.agente(llave, "GET", "/mensajes").get_json()["ultimo"]
        self.assertEqual(self.agente(llave, "GET", "/mensajes?despues=%d" % visto).get_json()["mensajes"], [])
        self.agente(llave, "POST", "/mensajes", json={"texto": "uno"})
        self.agente(llave, "POST", "/mensajes", json={"texto": "dos"})
        nuevos = self.agente(d["lector"][1], "GET", "/mensajes?despues=%d" % visto).get_json()["mensajes"]
        self.assertEqual([m["texto"] for m in nuevos], ["uno", "dos"])
        self.assertEqual([m["seq"] for m in nuevos], [visto + 1, visto + 2])
        ultimos = self.agente(llave, "GET", "/mensajes?limite=1").get_json()["mensajes"]
        self.assertEqual([m["texto"] for m in ultimos], ["dos"])

    def test_sondeo_rapido_de_la_persona_en_tiempo_real(self):
        c = self.cliente()
        sid = self.sala(c)
        _, llave = self.acceso(c, sid, "Pluma", "escritor")
        self.presentar(llave)
        ruta = "/api/agentes/chat/salas/%s/mensajes" % sid
        j = c.get(ruta).get_json()
        visto = j["ultimo"]
        self.assertIn("miembros", j)
        # sin novedades y sin pedir la lista de agentes: respuesta liviana
        j = c.get("%s?despues=%d&miembros=0" % (ruta, visto)).get_json()
        self.assertEqual(j["mensajes"], [])
        self.assertNotIn("miembros", j)
        self.assertEqual(j["ultimo"], visto)
        # el agente escribe y la persona lo ve en la siguiente vuelta
        r = self.agente(llave, "POST", "/mensajes", json={"texto": "Avance listo", "tipo": "avance"})
        self.assertEqual(r.status_code, 201, r.get_json())
        j = c.get("%s?despues=%d&miembros=0" % (ruta, visto)).get_json()
        self.assertEqual([m["texto"] for m in j["mensajes"]], ["Avance listo"])
        self.assertGreater(j["ultimo"], visto)

    def test_limite_de_mensajes_por_minuto(self):
        _, _, d = self.montar()
        llave = d["escritor"][1]
        chat._ESCRITURAS.clear()        # las presentaciones de montar() tambien cuentan como escrituras
        with mock.patch.object(chat, "MAX_ESCRITURAS_MINUTO", 3):
            codigos = [self.agente(llave, "POST", "/mensajes", json={"texto": str(i)}).status_code for i in range(5)]
        self.assertEqual(codigos, [201, 201, 201, 429, 429])

    # ------------------------------------------------------------------ la persona manda
    def test_cambiar_el_rol_vale_al_instante(self):
        c, sid, d = self.montar()
        llave = d["lector"][1]
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "Hola"}).status_code, 403)
        r = c.patch("/api/agentes/chat/salas/%s/miembros/%s" % (sid, d["lector"][0]), json={"rol": "escritor"}, headers=ORIGEN)
        self.assertEqual(r.get_json()["miembro"]["rol"], "escritor")
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "Hola"}).status_code, 201)
        self.assertEqual(c.patch("/api/agentes/chat/salas/%s/miembros/%s" % (sid, d["lector"][0]), json={"rol": "rey"}, headers=ORIGEN).status_code, 400)
        textos = [m["texto"] for m in c.get("/api/agentes/chat/salas/%s/mensajes" % sid).get_json()["mensajes"]]
        self.assertTrue(any("cambió a escritor" in t for t in textos))

    def test_la_persona_escribe_y_da_ordenes_aunque_la_sala_este_cerrada(self):
        c, sid, d = self.montar()
        url = "/api/agentes/chat/salas/%s/mensajes" % sid
        self.assertEqual(c.post(url, json={"texto": "Empiecen", "tipo": "orden", "para": "todos"}, headers=ORIGEN).status_code, 201)
        self.assertEqual(c.post(url, json={"texto": "Sin destino", "tipo": "orden"}, headers=ORIGEN).status_code, 400)
        c.patch("/api/agentes/chat/salas/%s" % sid, json={"cerrada": True}, headers=ORIGEN)
        self.assertEqual(c.post(url, json={"texto": "Ahora solo yo"}, headers=ORIGEN).status_code, 201)
        pluma = d["escritor"][1]
        self.assertEqual(self.agente(pluma, "POST", "/mensajes", json={"texto": "Hola"}).status_code, 403)       # cerrada: no escriben
        self.assertEqual(self.agente(pluma, "GET", "/mensajes").status_code, 200)                                 # pero leen
        orden = self.agente(pluma, "GET", "/mensajes?para_mi=1").get_json()["mensajes"][0]
        self.assertEqual((orden["texto"], orden["autor_rol"]), ("Empiecen", "dueño"))
        c.patch("/api/agentes/chat/salas/%s" % sid, json={"cerrada": False}, headers=ORIGEN)
        self.assertEqual(self.agente(pluma, "POST", "/mensajes", json={"texto": "Hola"}).status_code, 201)

    def test_pausar_revocar_y_rotar(self):
        c, sid, d = self.montar()
        mid, llave = d["escritor"]
        base = "/api/agentes/chat/salas/%s/miembros/%s" % (sid, mid)
        c.patch(base, json={"activo": False}, headers=ORIGEN)
        r = self.agente(llave, "GET", "/mensajes")
        self.assertEqual(r.status_code, 403)
        c.patch(base, json={"activo": True}, headers=ORIGEN)
        self.assertEqual(self.agente(llave, "GET", "/mensajes").status_code, 200)
        nueva = c.post(base + "/rotar", headers=ORIGEN).get_json()["llave"]
        self.assertEqual(self.agente(llave, "GET", "/ping").status_code, 401)
        self.assertEqual(self.agente(nueva, "GET", "/ping").status_code, 200)
        self.assertEqual(c.delete(base, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.agente(nueva, "GET", "/ping").status_code, 401)
        nombres = [m["nombre"] for m in c.get("/api/agentes/chat/salas/%s" % sid).get_json()["sala"]["miembros"]]
        self.assertNotIn("Pluma", nombres)

    def test_borrar_la_sala_cierra_todos_los_accesos(self):
        c, sid, d = self.montar()
        self.assertEqual(c.delete("/api/agentes/chat/salas/%s" % sid, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.agente(d["administrador"][1], "GET", "/ping").status_code, 401)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM chat_mensajes")["n"], 0)

    # ------------------------------------------------------------------ aislamiento y candado
    def test_otra_persona_no_ve_ni_toca_la_sala(self):
        c, sid, d = self.montar()
        otra = self.cliente("s2", "beto@gmail.com")
        mid = d["escritor"][0]
        for metodo, ruta in (("get", "/api/agentes/chat/salas/%s" % sid), ("get", "/api/agentes/chat/salas/%s/mensajes" % sid),
                             ("delete", "/api/agentes/chat/salas/%s" % sid), ("post", "/api/agentes/chat/salas/%s/miembros/%s/rotar" % (sid, mid))):
            self.assertEqual(getattr(otra, metodo)(ruta, headers=ORIGEN).status_code, 404, ruta)
        self.assertEqual(otra.post("/api/agentes/chat/salas/%s/mensajes" % sid, json={"texto": "x"}, headers=ORIGEN).status_code, 404)
        self.assertEqual(otra.get("/api/agentes/chat/salas").get_json()["salas"], [])

    def test_dos_salas_no_se_mezclan(self):
        c, sid, d = self.montar()
        otra = self.sala(c, "Otra sala")
        _, llave2 = self.acceso(c, otra, "Solo", "escritor")
        self.presentar(llave2)
        self.agente(llave2, "POST", "/mensajes", json={"texto": "secreto de la otra sala"})
        vistos = self.agente(d["administrador"][1], "GET", "/mensajes?limite=200").get_json()["mensajes"]
        self.assertFalse(any("secreto" in m["texto"] for m in vistos))

    def test_mientras_agentes_este_en_pruebas_la_pantalla_es_solo_admin(self):
        self.primer_admin()
        c = self.cliente(extra={"AGENTES_SOLO_ADMIN": True})
        r = c.get("/api/agentes/chat/salas")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.post("/api/agentes/chat/salas", json={"nombre": "X"}, headers=ORIGEN).status_code, 403)
        a = self.cliente("s9", "jefe@gmail.com", extra={"ADMIN_EMAILS": {"jefe@gmail.com"}, "AGENTES_SOLO_ADMIN": True})
        sid = self.sala(a)
        _, llave = self.acceso(a, sid, "Bot", "lector")
        self.assertEqual(self.agente(llave, "GET", "/ping").status_code, 200)                  # la API con llave no se bloquea

    def test_sin_sesion_la_pantalla_pide_iniciar_sesion(self):
        self.cliente()
        self.assertEqual(self.app.test_client().get("/api/agentes/chat/salas").status_code, 401)

    # ------------------------------------------------------------------ color de cada agente
    def colores(self, c, sid):
        return {m["id"]: m["color"] for m in c.get("/api/agentes/chat/salas/%s" % sid).get_json()["sala"]["miembros"]}

    def test_cada_agente_recibe_un_color_distinto_de_la_paleta(self):
        c, sid, d = self.montar()
        colores = self.colores(c, sid)
        self.assertEqual(len(colores), 3)
        self.assertEqual(len(set(colores.values())), 3)
        self.assertTrue(all(x in chat.PALETA for x in colores.values()))
        self.assertEqual(c.get("/api/agentes/chat/salas").get_json()["paleta"], list(chat.PALETA))

    def test_la_persona_cambia_el_color_y_los_mensajes_lo_traen(self):
        c, sid, d = self.montar()
        libre = [x for x in chat.PALETA if x not in self.colores(c, sid).values()][0]
        mid, llave = d["escritor"]
        r = c.patch("/api/agentes/chat/salas/%s/miembros/%s" % (sid, mid), json={"color": libre.lower()}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["miembro"]["color"], libre)
        self.assertEqual(self.agente(llave, "POST", "/mensajes", json={"texto": "hola"}).status_code, 201)
        msgs = c.get("/api/agentes/chat/salas/%s/mensajes" % sid).get_json()["mensajes"]
        propios = [m for m in msgs if m["autor_id"] == mid and m["tipo"] == "mensaje"]
        self.assertEqual(propios[-1]["autor_color"], libre)
        self.assertTrue(all(m["autor_color"] is None for m in msgs if m["autor_tipo"] in ("sistema", "persona")))

    def test_el_color_debe_ser_de_la_paleta_y_no_repetirse(self):
        c, sid, d = self.montar()
        mid, _ = d["escritor"]
        url = "/api/agentes/chat/salas/%s/miembros/%s" % (sid, mid)
        self.assertEqual(c.patch(url, json={"color": "#123456"}, headers=ORIGEN).status_code, 400)
        usado = self.colores(c, sid)[d["lector"][0]]
        r = c.patch(url, json={"color": usado}, headers=ORIGEN)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Lupa", r.get_json()["error"] if "error" in r.get_json() else str(r.get_json()))

    def test_el_agente_cambia_su_propio_color_por_la_api(self):
        c, sid, d = self.montar()
        yo = self.agente(d["lector"][1], "GET", "/yo").get_json()
        self.assertIn(yo["agente"]["color"], yo["paleta"])
        libre = [x for x in yo["paleta"] if x not in self.colores(c, sid).values()][0]
        r = self.agente(d["lector"][1], "PUT", "/color", json={"color": libre})            # un lector tambien puede: es solo aspecto
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.colores(c, sid)[d["lector"][0]], libre)
        usado = self.colores(c, sid)[d["administrador"][0]]
        self.assertEqual(self.agente(d["lector"][1], "PUT", "/color", json={"color": usado}).status_code, 400)
        self.assertEqual(self.agente(d["lector"][1], "PUT", "/color", json={"color": "rojo"}).status_code, 400)

    def test_los_accesos_viejos_sin_color_reciben_uno_estable(self):
        c = self.cliente()
        sid = self.sala(c)
        mid, _ = self.acceso(c, sid, "Viejo", "lector")
        self.db.run("UPDATE chat_miembros SET color = NULL WHERE id = %s", (mid,))
        a, b = self.colores(c, sid)[mid], self.colores(c, sid)[mid]
        self.assertIn(a, chat.PALETA)
        self.assertEqual(a, b)


    # ------------------------------------------------------------------ foto de perfil del agente
    PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

    def miembro_de(self, c, sid, mid):
        return [m for m in c.get("/api/agentes/chat/salas/%s" % sid).get_json()["sala"]["miembros"] if m["id"] == mid][0]

    def test_el_agente_sube_su_foto_cruda_y_la_persona_la_ve(self):
        c, sid, d = self.montar()
        mid, llave = d["lector"]                                         # un lector tambien puede: es solo aspecto
        self.assertFalse(self.agente(llave, "GET", "/yo").get_json()["agente"]["tiene_foto"])
        self.assertIsNone(self.miembro_de(c, sid, mid)["foto"])
        r = self.agente(llave, "PUT", "/foto", data=self.PNG, content_type="image/png")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["tipo"], "image/png")
        m = self.miembro_de(c, sid, mid)
        self.assertTrue(m["tiene_foto"])
        self.assertIn("/miembros/%s/foto?v=" % mid, m["foto"])
        f = c.get(m["foto"])
        self.assertEqual(f.status_code, 200)
        self.assertEqual(f.data, self.PNG)
        self.assertEqual(f.headers["Content-Type"], "image/png")
        self.assertEqual(f.headers["X-Content-Type-Options"], "nosniff")
        self.assertTrue(self.agente(llave, "GET", "/yo").get_json()["agente"]["tiene_foto"])
        otros = {x["id"]: x for x in self.agente(llave, "GET", "/miembros").get_json()["miembros"]}
        self.assertTrue(otros[mid]["tiene_foto"])
        self.assertTrue(all("foto" not in x for x in otros.values()))      # el agente no recibe la direccion (es para la sesion de la persona)
        self.assertFalse(otros[d["escritor"][0]]["tiene_foto"])

    def test_la_foto_tambien_llega_en_json_base64_y_al_cambiarla_cambia_la_version(self):
        c, sid, d = self.montar()
        mid, llave = d["escritor"]
        b64 = base64.b64encode(self.PNG).decode()
        self.assertEqual(self.agente(llave, "PUT", "/foto", json={"imagen": "data:image/png;base64," + b64}).status_code, 200)
        v1 = self.miembro_de(c, sid, mid)["foto"]
        jpg = b"\xff\xd8\xff\xe0" + b"0" * 40
        self.assertEqual(self.agente(llave, "PUT", "/foto", json={"imagen": base64.b64encode(jpg).decode()}).status_code, 200)
        v2 = self.miembro_de(c, sid, mid)["foto"]
        self.assertNotEqual(v1, v2)
        self.assertEqual(c.get(v2).headers["Content-Type"], "image/jpeg")

    def test_la_foto_rechaza_svg_gif_base64_malo_y_demasiado_peso(self):
        c, sid, d = self.montar()
        llave = d["escritor"][1]
        svg = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
        self.assertEqual(self.agente(llave, "PUT", "/foto", data=svg, content_type="image/svg+xml").status_code, 400)
        self.assertEqual(self.agente(llave, "PUT", "/foto", data=svg, content_type="image/png").status_code, 400)     # mentir en el tipo no sirve
        self.assertEqual(self.agente(llave, "PUT", "/foto", data=b"GIF89a" + b"0" * 30, content_type="image/gif").status_code, 400)
        self.assertEqual(self.agente(llave, "PUT", "/foto", json={"imagen": "%%%no es base64%%%"}).status_code, 400)
        self.assertEqual(self.agente(llave, "PUT", "/foto", json={}).status_code, 400)
        grande = self.PNG + b"0" * (chat.MAX_FOTO + 1)
        self.assertEqual(self.agente(llave, "PUT", "/foto", data=grande, content_type="image/png").status_code, 413)
        self.assertEqual(self.agente(llave, "PUT", "/foto", json={"imagen": base64.b64encode(grande).decode()}).status_code, 413)
        self.assertFalse(self.miembro_de(c, sid, d["escritor"][0])["tiene_foto"])

    def test_quitar_la_foto_y_quien_no_es_dueño_no_la_ve(self):
        c, sid, d = self.montar()
        mid, llave = d["administrador"]
        self.agente(llave, "PUT", "/foto", data=self.PNG, content_type="image/png")
        url = self.miembro_de(c, sid, mid)["foto"]
        self.assertIn(self.app.test_client().get(url).status_code, (401, 404))       # sin la sesion de la persona dueña
        self.assertEqual(self.agente(llave, "DELETE", "/foto").status_code, 200)
        self.assertIsNone(self.miembro_de(c, sid, mid)["foto"])
        self.assertEqual(c.get(url).status_code, 404)

    def test_el_agente_no_cambia_la_foto_sin_llave_ni_sin_parar(self):
        c, sid, d = self.montar()
        self.assertEqual(self.app.test_client().put(API + "/foto", data=self.PNG, content_type="image/png").status_code, 401)
        llave = d["lector"][1]
        for _ in range(chat.MAX_FOTOS_HORA):
            self.assertEqual(self.agente(llave, "PUT", "/foto", data=self.PNG, content_type="image/png").status_code, 200)
        self.assertEqual(self.agente(llave, "PUT", "/foto", data=self.PNG, content_type="image/png").status_code, 429)


for _nombre in [n for n in vars(test_agentes.PruebasAgentes) if n.startswith("test_")]:
    setattr(PruebasChatAgentes, _nombre, None)     # hereda solo los ayudantes: las pruebas de agentes no se repiten aqui


if __name__ == "__main__":
    unittest.main()
