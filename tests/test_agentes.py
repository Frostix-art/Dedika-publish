"""Pruebas de los agentes (app/agentes.py): crear, rotar y revocar llaves, Bearer, permisos, grupos y registro de actividad.
Base temporal; no toca ninguna red ni cuenta real."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import agentes, auth, cifrado, create_app, drive, facebook_publicar as fbp, instagram_publicar as igp, youtube_publicar as ytp  # noqa: E402
from app import tiktok_oficial as tto, tiktok_publicar as tpub  # noqa: E402
from app.db import Database, ahora  # noqa: E402
from test_tiktok_publicar import CFG, DriveFalso, ORIGEN  # noqa: E402


class PruebasAgentes(unittest.TestCase):
    def setUp(self):
        self.db = Database(sqlite_path=os.path.join(tempfile.mkdtemp(), "t.db"))
        agentes._FALLOS.clear()
        agentes._USOS.clear()

    def cliente(self, sub="s1", email="ana@gmail.com", extra=None):
        cfg = dict(CFG, AGENTES_SOLO_ADMIN=False)       # las pruebas de siempre son de un miembro normal; PruebasAgentesSoloAdmin lo enciende
        cfg.update(extra or {})
        self.app = create_app(cfg, db=self.db)
        c = self.app.test_client()
        r = c.get("/api/auth/google/start")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        datos = {"sub": sub, "email": email, "name": "X", "picture": None, "email_verified": True}
        with mock.patch.object(auth, "_intercambiar_codigo", return_value={"id_token": "t"}), \
             mock.patch.object(auth, "_verificar_id_token", return_value=datos):
            c.get("/api/auth/google/callback", query_string={"code": "abc", "state": state})
        return c

    def grupo(self, c, nombre="Uno"):
        return c.post("/api/grupos", json={"nombre": nombre, "redes": ["youtube"]}, headers=ORIGEN).get_json()["grupo"]["id"]

    def crear(self, c, grupos, permisos=("leer",), **extra):
        r = c.post("/api/agentes", json=dict({"nombre": "Bot", "grupos": grupos, "permisos": list(permisos)}, **extra), headers=ORIGEN)
        return r, (r.get_json() or {})

    def llamar(self, llave, ruta="/api/agente/v1/yo"):
        """Una llamada del agente: cliente nuevo, sin cookies, solo con Bearer."""
        cab = {"Authorization": "Bearer " + llave} if llave else {}
        return self.app.test_client().get(ruta, headers=cab)

    # ------------------------------------------------------------------ crear
    def test_crea_llave_y_solo_guarda_el_hash(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid])
        self.assertEqual(r.status_code, 201)
        llave = j["llave"]
        self.assertTrue(llave.startswith("dk_ag_"))
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        fila = self.db.uno("SELECT * FROM agentes_llaves")
        self.assertNotIn(llave, str(fila))
        self.assertEqual(fila["llave_hash"], agentes._huella(llave))
        self.assertEqual(fila["ultimos4"], llave[-4:])
        listado = c.get("/api/agentes").get_json()
        self.assertEqual(len(listado["agentes"]), 1)
        self.assertNotIn(llave, str(listado))
        self.assertNotIn(fila["llave_hash"], str(listado))

    def test_validaciones_al_crear(self):
        c = self.cliente()
        gid = self.grupo(c)
        otro = self.grupo(self.cliente("s2", "beto@gmail.com"), "Ajeno")
        self.assertEqual(self.crear(c, [])[0].status_code, 400)                      # sin grupos
        self.assertEqual(self.crear(c, [otro])[0].status_code, 400)                  # grupo de otra persona
        self.assertEqual(self.crear(c, ["no-existe"])[0].status_code, 400)
        self.assertEqual(self.crear(c, [gid], permisos=[])[0].status_code, 400)      # sin permisos
        self.assertEqual(self.crear(c, [gid], permisos=["borrar_todo"])[0].status_code, 400)
        self.assertEqual(self.crear(c, [gid], dias=0)[0].status_code, 400)
        self.assertEqual(self.crear(c, [gid], dias=9999)[0].status_code, 400)
        self.assertEqual(self.crear(c, [gid], dias="x")[0].status_code, 400)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_llaves")["n"], 0)

    def test_un_grupo_solo_puede_tener_un_agente(self):
        c = self.cliente()
        g1, g2 = self.grupo(c, "Uno"), self.grupo(c, "Dos")
        r1, j1 = self.crear(c, [g1])
        self.assertEqual(r1.status_code, 201)
        r, j = self.crear(c, [g1])                                                    # el mismo grupo otra vez
        self.assertEqual(r.status_code, 400)
        self.assertIn("solo puede tener un agente", j["error"])
        self.assertEqual(self.crear(c, [g1, g2])[0].status_code, 400)                 # tampoco si viene junto a otro grupo
        r2, j2 = self.crear(c, [g2])
        self.assertEqual(r2.status_code, 201)                                         # otro grupo, otro agente
        a1, a2 = j1["agente"]["id"], j2["agente"]["id"]
        self.assertEqual(c.patch("/api/agentes/" + a2, json={"grupos": [g1]}, headers=ORIGEN).status_code, 400)   # no le quita el grupo al otro
        self.assertEqual(c.patch("/api/agentes/" + a1, json={"grupos": [g1], "nombre": "Nuevo"}, headers=ORIGEN).status_code, 200)   # el suyo si
        self.assertEqual(c.delete("/api/agentes/" + a1, headers=ORIGEN).status_code, 200)    # al revocar, el grupo queda libre
        self.assertEqual(self.crear(c, [g1])[0].status_code, 201)

    def primer_admin(self):
        """En una base nueva la primera cuenta que entra es la del administrador: se crea una para que las demas sean miembros."""
        self.cliente("s0", "root@gmail.com")

    def test_facebook_abierto_a_cuentas_normales(self):
        self.primer_admin()
        c = self.cliente()
        gid = self.grupo(c)
        self.assertIn("publicar_facebook", [p["id"] for p in c.get("/api/agentes").get_json()["permisos"]])
        self.assertEqual(self.crear(c, [gid], permisos=["publicar_facebook"])[0].status_code, 400)       # falta su configuracion
        self.assertEqual(self.crear(c, [gid], permisos=["publicar_facebook"], config={"facebook": {"max_por_dia": 5}})[0].status_code, 201)
        a = self.cliente("s9", "jefe@gmail.com", extra={"ADMIN_EMAILS": {"jefe@gmail.com"}})
        self.assertEqual(self.crear(a, [self.grupo(a)], permisos=["publicar_facebook"])[0].status_code, 400)       # falta su configuracion
        self.assertEqual(self.crear(a, [self.grupo(a, "Otro")], permisos=["publicar_facebook"], config={"facebook": {"max_por_dia": 5}})[0].status_code, 201)

    def test_maximo_de_llaves_activas(self):
        c = self.cliente()
        g1, g2, g3 = self.grupo(c, "Uno"), self.grupo(c, "Dos"), self.grupo(c, "Tres")
        with mock.patch.object(agentes, "MAX_LLAVES", 2):
            self.assertEqual(self.crear(c, [g1])[0].status_code, 201)
            r2, j2 = self.crear(c, [g2])
            self.assertEqual(self.crear(c, [g3])[0].status_code, 400)
            c.delete("/api/agentes/" + j2["agente"]["id"], headers=ORIGEN)           # revocar libera un lugar
            self.assertEqual(self.crear(c, [g3])[0].status_code, 201)

    def test_sin_sesion_no_se_puede_gestionar(self):
        c = self.cliente()
        anonimo = self.app.test_client()
        self.assertEqual(anonimo.get("/api/agentes").status_code, 401)
        self.assertEqual(anonimo.post("/api/agentes", json={}, headers=ORIGEN).status_code, 401)

    def test_pausar_y_reanudar(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid])
        llave, aid = j["llave"], j["agente"]["id"]
        self.assertEqual(self.llamar(llave).status_code, 200)
        p = c.patch("/api/agentes/" + aid, json={"activo": False}, headers=ORIGEN)
        self.assertEqual((p.status_code, p.get_json()["agente"]["estado"]), (200, "pausada"))
        self.assertEqual(self.llamar(llave).status_code, 401)                                  # en pausa la llave no sirve
        self.assertEqual(self.crear(c, [gid])[0].status_code, 400)                             # pero su grupo sigue ocupado
        self.assertEqual(c.patch("/api/agentes/" + aid, json={"activo": "si"}, headers=ORIGEN).status_code, 400)
        p = c.patch("/api/agentes/" + aid, json={"activo": True}, headers=ORIGEN)
        self.assertEqual((p.status_code, p.get_json()["agente"]["estado"]), (200, "activa"))
        self.assertEqual(self.llamar(llave).status_code, 200)                                  # la misma llave vuelve a servir
        c.patch("/api/agentes/" + aid, json={"activo": False}, headers=ORIGEN)
        self.assertEqual(c.delete("/api/agentes/" + aid, headers=ORIGEN).status_code, 200)    # se puede revocar uno en pausa
        self.assertEqual(self.db.uno("SELECT estado FROM agentes_llaves WHERE id = %s", (aid,))["estado"], "revocada")
        self.assertEqual(c.patch("/api/agentes/" + aid, json={"activo": True}, headers=ORIGEN).status_code, 409)
        self.assertEqual(self.crear(c, [gid])[0].status_code, 201)                             # revocado = grupo libre

    def test_skills_se_guardan_en_la_config(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid], config={"skills": ["s1", "s2", "s1", "  "]})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(j["agente"]["config"]["skills"], ["s1", "s2"])                        # sin repetidos ni vacios
        aid = j["agente"]["id"]
        self.assertEqual(c.get("/api/agentes").get_json()["agentes"][0]["config"]["skills"], ["s1", "s2"])
        p = c.patch("/api/agentes/" + aid, json={"nombre": "Otro"}, headers=ORIGEN)            # editar otra cosa no las borra
        self.assertEqual(p.get_json()["agente"]["config"]["skills"], ["s1", "s2"])
        p = c.patch("/api/agentes/" + aid, json={"config": {"skills": ["s3"]}}, headers=ORIGEN)
        self.assertEqual(p.get_json()["agente"]["config"]["skills"], ["s3"])
        p = c.patch("/api/agentes/" + aid, json={"config": {"skills": []}}, headers=ORIGEN)
        self.assertNotIn("skills", p.get_json()["agente"]["config"])
        self.assertEqual(c.patch("/api/agentes/" + aid, json={"config": {"skills": "s1"}}, headers=ORIGEN).status_code, 400)

    def test_el_cuerpo_que_manda_la_pantalla_se_guarda(self):
        """Mismo cuerpo que arma src/pages/Agentes.jsx (permisos traducidos con A_SERVIDOR, reglas por red y skills)."""
        c = self.cliente()
        gid = self.grupo(c)
        cuerpo = {"nombre": "Mi agente de contenido", "grupos": [gid],
                  "permisos": ["leer", "estadisticas", "crear", "programar", "flujos", "publicar_youtube", "publicar_tiktok"],
                  "config": {"youtube": {"privacidad": "private", "max_por_dia": 3},
                             "tiktok": {"privacidad": "SELF_ONLY", "comentarios": False, "duo": False, "stitch": False,
                                        "consentimiento": True, "max_por_dia": 3, "aprobacion": True},
                             "skills": ["s1", "s3"]}}
        r = c.post("/api/agentes", json=cuerpo, headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        j = r.get_json()
        self.assertTrue(j["llave"].startswith("dk_ag_"))
        guardado = c.get("/api/agentes").get_json()["agentes"][0]                      # lo que la pantalla lee al recargar
        self.assertEqual((guardado["nombre"], guardado["estado"], guardado["grupos"]), ("Mi agente de contenido", "activa", [gid]))
        self.assertEqual(guardado["config"]["skills"], ["s1", "s3"])
        self.assertEqual(guardado["config"]["tiktok"]["privacidad"], "SELF_ONLY")
        self.assertEqual(guardado["config"]["youtube"]["max_por_dia"], 3)
        self.assertIn("publicar_tiktok", guardado["permisos"])

    # ------------------------------------------------------------------ Bearer
    def test_bearer_valido_ve_sus_grupos_y_permisos(self):
        c = self.cliente()
        gid = self.grupo(c)
        llave = self.crear(c, [gid])[1]["llave"]
        r = self.llamar(llave)
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j["agente"]["nombre"], "Bot")
        self.assertEqual([x["id"] for x in j["grupos"]], [gid])
        self.assertEqual(j["permisos"], [{"id": "leer", "disponible": True}])
        self.assertIsNotNone(self.db.uno("SELECT ultimo_uso FROM agentes_llaves")["ultimo_uso"])

    def test_sin_llave_o_llave_mala_da_401(self):
        c = self.cliente()
        self.crear(c, [self.grupo(c)])
        for llave in ("", "dk_ag_inventada", "otra-cosa"):
            r = self.llamar(llave)
            self.assertEqual(r.status_code, 401, llave)
            self.assertEqual(r.headers["WWW-Authenticate"], "Bearer")

    def test_la_cookie_no_sirve_en_la_api_del_agente_ni_la_llave_en_la_normal(self):
        c = self.cliente()
        gid = self.grupo(c)
        llave = self.crear(c, [gid])[1]["llave"]
        self.assertEqual(c.get("/api/agente/v1/yo").status_code, 401)                # tiene sesion, pero no llave
        r = self.app.test_client().get("/api/grupos", headers={"Authorization": "Bearer " + llave})
        self.assertEqual(r.status_code, 401)                                          # tiene llave, pero no sesion

    def test_llave_revocada_vencida_o_de_dueno_bloqueado_no_sirve(self):
        c = self.cliente()
        gid = self.grupo(c)
        revocada = self.crear(c, [gid])
        self.assertEqual(c.delete("/api/agentes/" + revocada[1]["agente"]["id"], headers=ORIGEN).status_code, 200)
        self.assertEqual(self.llamar(revocada[1]["llave"]).status_code, 401)
        vencida = self.crear(c, [gid], dias=5)[1]
        self.assertEqual(self.llamar(vencida["llave"]).status_code, 200)
        self.db.run("UPDATE agentes_llaves SET vence = '2000-01-01T00:00:00Z' WHERE id = %s", (vencida["agente"]["id"],))
        self.assertEqual(self.llamar(vencida["llave"]).status_code, 401)
        activa = self.crear(c, [gid])[1]["llave"]
        self.assertEqual(self.llamar(activa).status_code, 200)
        self.db.run("UPDATE usuarios SET estado = 'bloqueado'")
        self.assertEqual(self.llamar(activa).status_code, 401)

    def test_si_sacan_al_dueno_de_la_lista_su_llave_deja_de_servir(self):
        self.primer_admin()
        c = self.cliente()
        llave = self.crear(c, [self.grupo(c)])[1]["llave"]
        self.assertEqual(self.llamar(llave).status_code, 200)
        self.app = create_app(dict(CFG, REGISTRO_ABIERTO=False), db=self.db)         # ahora solo entra la lista de acceso
        self.assertEqual(self.llamar(llave).status_code, 401)

    def test_limite_de_llaves_malas_por_ip(self):
        c = self.cliente()
        llave = self.crear(c, [self.grupo(c)])[1]["llave"]
        with mock.patch.object(agentes, "MAX_FALLOS_IP", 3):
            for _ in range(3):
                self.assertEqual(self.llamar("dk_ag_mala").status_code, 401)
            self.assertEqual(self.llamar("dk_ag_mala").status_code, 429)
            self.assertEqual(self.llamar(llave).status_code, 429)                    # esa IP queda frenada un rato, incluso con llave buena

    def test_limite_de_uso_por_minuto(self):
        c = self.cliente()
        llave = self.crear(c, [self.grupo(c)])[1]["llave"]
        with mock.patch.object(agentes, "MAX_USOS_MINUTO", 2):
            self.assertEqual(self.llamar(llave).status_code, 200)
            self.assertEqual(self.llamar(llave).status_code, 200)
            self.assertEqual(self.llamar(llave).status_code, 429)

    # ------------------------------------------------------------------ permisos y grupos
    def test_sin_el_permiso_da_403_y_queda_registrado(self):
        c = self.cliente()
        gid = self.grupo(c)
        llave = self.crear(c, [gid], permisos=["estadisticas"])[1]["llave"]
        r = self.llamar(llave, "/api/agente/v1/grupos/%s/publicaciones" % gid)
        self.assertEqual(r.status_code, 403)
        a = self.db.uno("SELECT * FROM agentes_actividad")
        self.assertEqual((a["resultado"], a["grupo_id"]), ("denegado", gid))
        self.assertIn("leer", a["detalle"])

    def test_grupo_que_la_llave_no_tiene_ajeno_o_inexistente_da_el_mismo_403(self):
        c = self.cliente()
        con, sin = self.grupo(c, "Con"), self.grupo(c, "Sin")
        ajeno = self.grupo(self.cliente("s2", "beto@gmail.com"), "Ajeno")
        self.app = create_app(dict(CFG), db=self.db)
        llave = self.crear(self.cliente("s1", "ana@gmail.com"), [con])[1]["llave"]
        ruta = "/api/agente/v1/grupos/%s/publicaciones"
        self.assertEqual(self.llamar(llave, ruta % con).status_code, 200)
        respuestas = [self.llamar(llave, ruta % g) for g in (sin, ajeno, "no-existe")]
        self.assertEqual([r.status_code for r in respuestas], [403, 403, 403])
        self.assertEqual(len({r.get_data() for r in respuestas}), 1)                  # mismo cuerpo: no delata que ids existen

    def test_grupo_borrado_deja_de_ser_alcanzable(self):
        c = self.cliente()
        gid = self.grupo(c)
        llave = self.crear(c, [gid])[1]["llave"]
        c.delete("/api/grupos/" + gid, json={"confirmar_nombre": "Uno"}, headers=ORIGEN)
        self.assertEqual(self.llamar(llave, "/api/agente/v1/grupos/%s/publicaciones" % gid).status_code, 403)
        self.assertEqual(self.llamar(llave).get_json()["grupos"], [])

    def test_lista_publicaciones_del_grupo(self):
        c = self.cliente()
        gid = self.grupo(c)
        self.db.run("INSERT INTO youtube_posts (id, grupo_id, archivo_id, archivo, titulo, privacidad, programada_para, estado, creada, actualizada) "
                    "VALUES ('p1', %s, 'V1', 'video.mp4', 'Mi titulo', 'private', '2099-01-01T10:00:00', 'programado', 'x', 'x')", (gid,))
        llave = self.crear(c, [gid])[1]["llave"]
        j = self.llamar(llave, "/api/agente/v1/grupos/%s/publicaciones" % gid).get_json()
        self.assertEqual([(p["red"], p["titulo"], p["estado"]) for p in j["publicaciones"]], [("youtube", "Mi titulo", "programado")])

    # ------------------------------------------------------------------ editar, rotar, revocar
    def test_cambiar_nombre_grupos_y_permisos(self):
        c = self.cliente()
        g1, g2 = self.grupo(c, "Uno"), self.grupo(c, "Dos")
        llave = self.crear(c, [g1])[1]
        aid = llave["agente"]["id"]
        r = c.patch("/api/agentes/" + aid, json={"nombre": "Nuevo", "grupos": [g1, g2], "permisos": ["leer", "programar"]}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["agente"]["grupos"], [g1, g2])
        self.assertEqual(r.get_json()["agente"]["permisos"], ["leer", "programar"])
        self.assertEqual(self.llamar(llave["llave"], "/api/agente/v1/grupos/%s/publicaciones" % g2).status_code, 200)   # la misma llave ya llega a g2
        self.assertEqual(c.patch("/api/agentes/" + aid, json={"grupos": []}, headers=ORIGEN).status_code, 400)

    def test_rotar_invalida_la_llave_anterior(self):
        c = self.cliente()
        j = self.crear(c, [self.grupo(c)])[1]
        r = c.post("/api/agentes/%s/rotar" % j["agente"]["id"], headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        nueva = r.get_json()["llave"]
        self.assertNotEqual(nueva, j["llave"])
        self.assertEqual(self.llamar(j["llave"]).status_code, 401)
        self.assertEqual(self.llamar(nueva).status_code, 200)
        self.assertEqual(r.get_json()["agente"]["ultimos4"], nueva[-4:])

    def test_revocar_es_idempotente_y_no_se_edita_lo_revocado(self):
        c = self.cliente()
        aid = self.crear(c, [self.grupo(c)])[1]["agente"]["id"]
        self.assertEqual(c.delete("/api/agentes/" + aid, headers=ORIGEN).status_code, 200)
        self.assertEqual(c.delete("/api/agentes/" + aid, headers=ORIGEN).status_code, 200)
        self.assertEqual(c.patch("/api/agentes/" + aid, json={"nombre": "X"}, headers=ORIGEN).status_code, 409)
        self.assertEqual(c.post("/api/agentes/%s/rotar" % aid, headers=ORIGEN).status_code, 409)
        self.assertEqual(c.get("/api/agentes").get_json()["agentes"][0]["estado"], "revocada")

    def test_agente_ajeno_no_existe(self):
        aid = self.crear(self.cliente(), [self.grupo(self.cliente())])[1]["agente"]["id"]
        otro = self.cliente("s2", "beto@gmail.com")
        self.assertEqual(otro.patch("/api/agentes/" + aid, json={"nombre": "X"}, headers=ORIGEN).status_code, 404)
        self.assertEqual(otro.post("/api/agentes/%s/rotar" % aid, headers=ORIGEN).status_code, 404)
        self.assertEqual(otro.delete("/api/agentes/" + aid, headers=ORIGEN).status_code, 404)
        self.assertEqual(otro.get("/api/agentes").get_json()["agentes"], [])

    # ------------------------------------------------------------------ configuracion por red
    TT = {"privacidad": "SELF_ONLY", "consentimiento": True}

    def test_config_por_red_se_guarda_y_llega_al_agente(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid], permisos=["leer", "publicar_youtube", "publicar_tiktok"],
                          config={"youtube": {"privacidad": "unlisted", "max_por_dia": 2}, "tiktok": dict(self.TT, comentarios=True)})
        self.assertEqual(r.status_code, 201)
        cfg = j["agente"]["config"]
        self.assertEqual(cfg["youtube"], {"max_por_dia": 2, "privacidad": "unlisted"})
        tt = cfg["tiktok"]
        self.assertEqual((tt["privacidad"], tt["comentarios"], tt["duo"], tt["stitch"]), ("SELF_ONLY", True, False, False))   # lo no encendido queda apagado
        self.assertTrue(tt["consentimiento"] and tt["aprobacion"] and tt["consentimiento_en"])
        self.assertEqual(tt["max_por_dia"], agentes.POR_DIA_DEFECTO)
        reglas = self.llamar(j["llave"]).get_json()["reglas"]
        self.assertEqual(reglas, cfg)                                                  # el agente recibe exactamente lo que fijo la persona
        self.assertEqual(c.get("/api/agentes").get_json()["agentes"][0]["config"], cfg)

    def test_tiktok_exige_privacidad_elegida_y_consentimiento(self):
        c = self.cliente()
        gid = self.grupo(c)
        malos = [{}, {"consentimiento": True}, {"privacidad": "SELF_ONLY"}, {"privacidad": "SELF_ONLY", "consentimiento": "true"},
                 {"privacidad": "SELF_ONLY", "consentimiento": False}, {"privacidad": "TODOS", "consentimiento": True}, {"privacidad": "", "consentimiento": True}]
        for tt in malos:
            self.assertEqual(self.crear(c, [gid], permisos=["publicar_tiktok"], config={"tiktok": tt})[0].status_code, 400, tt)
        for campo in ("comentarios", "duo", "stitch"):                                  # solo si o no: nada de "yes" ni 1
            self.assertEqual(self.crear(c, [gid], permisos=["publicar_tiktok"], config={"tiktok": dict(self.TT, **{campo: "yes"})})[0].status_code, 400)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_llaves")["n"], 0)

    def test_falta_la_config_de_una_red_con_permiso(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid], permisos=["publicar_youtube"])
        self.assertEqual(r.status_code, 400)
        self.assertIn("YouTube", j["error"])
        self.assertEqual(self.crear(c, [gid], permisos=["publicar_youtube"], config={"tiktok": self.TT})[0].status_code, 400)

    def test_config_de_una_red_sin_permiso_se_descarta(self):
        c = self.cliente()
        r, j = self.crear(c, [self.grupo(c)], permisos=["leer"], config={"tiktok": self.TT, "youtube": {"privacidad": "public"}})
        self.assertEqual((r.status_code, j["agente"]["config"]), (201, {}))

    def test_maximo_por_dia_y_privacidad_de_youtube(self):
        self.primer_admin()
        a = self.cliente("s9", "jefe@gmail.com", extra={"ADMIN_EMAILS": {"jefe@gmail.com"}})
        n = [0]

        def con(red, **cfg):
            permiso = {"facebook": "publicar_facebook", "youtube": "publicar_youtube", "tiktok": "publicar_tiktok"}[red]
            extra = dict(self.TT) if red == "tiktok" else {}
            n[0] += 1
            return self.crear(a, [self.grupo(a, "G%d" % n[0])], permisos=[permiso], config={red: dict(extra, **cfg)})   # un agente por grupo
        for red, tope in (("facebook", 10), ("youtube", 10), ("tiktok", 10)):
            self.assertEqual(con(red, max_por_dia=tope)[0].status_code, 201, red)        # el tope exacto vale
            for malo in (0, tope + 1, -1, "x", True):
                self.assertEqual(con(red, max_por_dia=malo)[0].status_code, 400, (red, malo))
        self.assertEqual(con("facebook")[1]["agente"]["config"]["facebook"]["max_por_dia"], agentes.POR_DIA_DEFECTO)
        self.assertEqual(con("youtube")[1]["agente"]["config"]["youtube"]["privacidad"], "private")    # sin elegir: lo mas privado
        self.assertEqual(con("youtube", privacidad="secreto")[0].status_code, 400)

    def test_editar_permisos_conserva_o_exige_la_config(self):
        c = self.cliente()
        gid = self.grupo(c)
        j = self.crear(c, [gid], permisos=["publicar_youtube", "publicar_tiktok"], config={"youtube": {"max_por_dia": 1}, "tiktok": self.TT})[1]
        aid, antes = j["agente"]["id"], j["agente"]["config"]
        r = c.patch("/api/agentes/" + aid, json={"permisos": ["leer", "publicar_youtube", "publicar_tiktok"]}, headers=ORIGEN)   # sin mandar config
        self.assertEqual((r.status_code, r.get_json()["agente"]["config"]), (200, antes))
        r = c.patch("/api/agentes/" + aid, json={"config": {"youtube": {"max_por_dia": 7, "privacidad": "public"}}}, headers=ORIGEN)
        cfg = r.get_json()["agente"]["config"]
        self.assertEqual(cfg["youtube"]["max_por_dia"], 7)
        self.assertEqual(cfg["tiktok"], antes["tiktok"])                                  # TikTok no se toco: ni su consentimiento ni su fecha
        r = c.patch("/api/agentes/" + aid, json={"permisos": ["leer"]}, headers=ORIGEN)   # quitar los permisos quita su config
        self.assertEqual(r.get_json()["agente"]["config"], {})
        r = c.patch("/api/agentes/" + aid, json={"permisos": ["leer", "publicar_tiktok"]}, headers=ORIGEN)   # volver a darlo exige configurarlo de nuevo
        self.assertEqual(r.status_code, 400)
        r = c.patch("/api/agentes/" + aid, json={"permisos": ["leer", "publicar_tiktok"], "config": {"tiktok": self.TT}}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200)

    def test_listar_trae_los_limites_para_la_pantalla(self):
        c = self.cliente()
        j = c.get("/api/agentes").get_json()
        self.assertEqual(j["limites"]["max_por_dia"], {"facebook": 10, "youtube": 10, "tiktok": 10, "instagram": 10})
        self.assertEqual(j["limites"]["por_dia_defecto"], agentes.POR_DIA_DEFECTO)

    # ------------------------------------------------------------------ actividad
    def test_actividad_registra_y_no_filtra_la_llave(self):
        c = self.cliente()
        gid = self.grupo(c)
        j = self.crear(c, [gid])[1]
        self.llamar(j["llave"])
        self.llamar(j["llave"], "/api/agente/v1/grupos/%s/publicaciones" % gid)
        self.llamar("dk_ag_mala")                                                    # una llave mala no deja registro (no hay dueno)
        a = c.get("/api/agentes/actividad").get_json()["actividad"]
        self.assertEqual(len(a), 2)
        self.assertEqual({x["resultado"] for x in a}, {"ok"})
        self.assertEqual({x["agente"] for x in a}, {"Bot"})
        self.assertNotIn(j["llave"], str(a))
        self.assertEqual(len(c.get("/api/agentes/actividad?agente=" + j["agente"]["id"] + "&limite=1").get_json()["actividad"]), 1)
        self.assertEqual(c.get("/api/agentes/actividad?agente=otro").get_json()["actividad"], [])

    def test_actividad_es_solo_del_dueno(self):
        c = self.cliente()
        j = self.crear(c, [self.grupo(c)])[1]
        self.llamar(j["llave"])
        otro = self.cliente("s2", "beto@gmail.com")
        self.assertEqual(otro.get("/api/agentes/actividad").get_json()["actividad"], [])

    def test_rotar_y_revocar_quedan_en_la_actividad(self):
        c = self.cliente()
        aid = self.crear(c, [self.grupo(c)])[1]["agente"]["id"]
        c.post("/api/agentes/%s/rotar" % aid, headers=ORIGEN)
        c.delete("/api/agentes/" + aid, headers=ORIGEN)
        acciones = {x["accion"] for x in c.get("/api/agentes/actividad").get_json()["actividad"]}
        self.assertEqual(acciones, {"rotar llave", "revocar llave"})

    def test_borrar_el_usuario_borra_sus_llaves_y_actividad(self):
        c = self.cliente()
        j = self.crear(c, [self.grupo(c)])[1]
        self.llamar(j["llave"])
        self.db.run("PRAGMA foreign_keys = ON")
        self.db.run("DELETE FROM usuarios")
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_llaves")["n"], 0)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_actividad")["n"], 0)


class PruebasFlujosAgente(PruebasAgentes):
    """Flujos del agente por la API (/api/agente/v1/flujos) y el manifiesto `puede_hacer` de /yo. Hereda los ayudantes (sin repetir las pruebas)."""
    FLUJOS = "/api/agente/v1/flujos"

    def agente(self, sub="s1", email="ana@gmail.com", permisos=("leer", "flujos", "publicar_youtube"), nombre="Bot"):
        c = self.cliente(sub, email)
        gid = self.grupo(c, "G" + sub)
        r, j = c.post("/api/agentes", json={"nombre": nombre, "grupos": [gid], "permisos": list(permisos),
                                            "config": {"youtube": {"privacidad": "private", "max_por_dia": 2}}}, headers=ORIGEN), None
        self.assertEqual(r.status_code, 201, r.get_json())
        j = r.get_json()
        return c, gid, j["llave"], j["agente"]["id"]

    def api(self, llave, metodo, ruta, cuerpo=None):
        return self.app.test_client().open(ruta, method=metodo, headers={"Authorization": "Bearer " + llave}, json=cuerpo)

    def cuerpo(self, gid, **cambios):
        base = {"nombre": "Diario", "horarios": ["18:00", "09:00"], "carpeta": {"grupo_id": gid, "id": "carp1", "ruta": "DEDIKA APP / Videos"}, "redes": ["youtube"]}
        return dict(base, **cambios)

    def test_manifiesto_de_flujos_en_yo(self):
        c, gid, llave, _ = self.agente()
        j = self.llamar(llave).get_json()
        flujos = [p for p in j["puede_hacer"] if p["id"] == "flujos"][0]
        self.assertEqual(len(flujos["acciones"]), 6)
        self.assertEqual(flujos["limites"]["max"], agentes.FLUJOS_PLAN[agentes.PLAN_ACTUAL])
        self.assertEqual(flujos["limites"]["restantes"], flujos["limites"]["max"])
        self.assertEqual(flujos["limites"]["max_por_dia"], {"youtube": 2})
        self.assertEqual(flujos["limites"]["horarios_max"], agentes.MAX_HORARIOS_FLUJO)
        self.assertIn("youtube", flujos["forma"]["redes"])
        self.assertIn("tono", flujos["forma"]["estilo"])

    def test_sin_permiso_de_flujos_no_hay_flujos(self):
        c, gid, llave, _ = self.agente(permisos=("leer",))
        j = self.llamar(llave).get_json()
        self.assertNotIn("flujos", [p["id"] for p in j["puede_hacer"]])
        self.assertEqual(self.api(llave, "GET", self.FLUJOS).status_code, 403)
        self.assertEqual(self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid)).status_code, 403)
        self.assertEqual(self.api("dk_ag_inventada", "GET", self.FLUJOS).status_code, 401)

    def test_crear_listar_y_ordenar_horarios(self):
        c, gid, llave, _ = self.agente()
        r = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid))
        self.assertEqual(r.status_code, 201, r.get_json())
        f = r.get_json()["flujo"]
        self.assertEqual((f["nombre"], f["horarios"], f["redes"], f["activo"]), ("Diario", ["09:00", "18:00"], ["youtube"], True))
        self.assertEqual(f["estilo"]["fuente"], "dedika")                               # sin elegir: Gemini de Dedika
        self.assertEqual(r.get_json()["cupo"]["creados"], 1)
        lista = self.api(llave, "GET", self.FLUJOS).get_json()
        self.assertEqual([x["id"] for x in lista["flujos"]], [f["id"]])
        self.assertEqual(lista["cupo"]["restantes"], lista["cupo"]["max"] - 1)

    def test_validaciones_al_crear_un_flujo(self):
        c, gid, llave, _ = self.agente()
        otro = self.grupo(self.cliente("s2", "beto@gmail.com"), "Ajeno")
        malos = [
            self.cuerpo(gid, nombre="  "),
            self.cuerpo(gid, horarios=[]),
            self.cuerpo(gid, horarios=["25:00"]),
            self.cuerpo(gid, horarios=["9:00"]),
            self.cuerpo(gid, horarios="09:00"),
            self.cuerpo(gid, horarios=["09:00", "09:00"]),
            self.cuerpo(gid, horarios=["%02d:00" % h for h in range(agentes.MAX_HORARIOS_FLUJO + 1)]),
            self.cuerpo(gid, horarios=["08:00", "12:00", "18:00"]),                      # supera el maximo diario de YouTube (2)
            self.cuerpo(gid, carpeta={"grupo_id": gid}),
            self.cuerpo(gid, carpeta={"grupo_id": otro, "id": "x", "ruta": "Ajena"}),    # grupo de otra persona
            self.cuerpo(gid, redes=[]),
            self.cuerpo(gid, redes=["tiktok"]),                                          # red que la llave no puede publicar
            self.cuerpo(gid, estilo={"tono": "enojado"}),
            self.cuerpo(gid, estilo={"emojis": "si"}),
            self.cuerpo(gid, estilo={"fuente": "otra"}),
            self.cuerpo(gid, estilo={"fuente": "propia"}),                               # sin Gemini propio conectado
        ]
        for m in malos:
            self.assertEqual(self.api(llave, "POST", self.FLUJOS, m).status_code, 400, m)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_flujos")["n"], 0)

    def test_nombre_repetido_no_vale_aunque_cambien_las_mayusculas(self):
        c, gid, llave, _ = self.agente()
        self.assertEqual(self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, nombre="Otro")).status_code, 201)
        self.assertEqual(self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, nombre="OTRO")).status_code, 400)

    def test_limite_de_flujos_por_plan(self):
        c, gid, llave, _ = self.agente()
        with mock.patch.dict(agentes.FLUJOS_PLAN, {agentes.PLAN_ACTUAL: 1}):
            r1 = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, nombre="Uno"))
            self.assertEqual(r1.status_code, 201)
            r2 = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, nombre="Dos"))
            self.assertEqual(r2.status_code, 403)
            self.assertEqual(r2.get_json()["cupo"]["restantes"], 0)
            self.assertEqual(self.api(llave, "DELETE", self.FLUJOS + "/" + r1.get_json()["flujo"]["id"]).status_code, 200)
            self.assertEqual(self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, nombre="Dos")).status_code, 201)   # al borrar queda cupo

    def test_cambiar_conserva_lo_que_no_se_manda_y_pausar_activar(self):
        c, gid, llave, _ = self.agente()
        fid = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid)).get_json()["flujo"]["id"]
        r = self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"horarios": ["20:30"], "estilo": {"tono": "formal"}})
        self.assertEqual(r.status_code, 200, r.get_json())
        f = r.get_json()["flujo"]
        self.assertEqual((f["nombre"], f["horarios"], f["estilo"]["tono"], f["estilo"]["idioma"]), ("Diario", ["20:30"], "formal", "es"))
        self.assertEqual(f["carpeta"]["id"], "carp1")
        self.assertEqual(self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"horarios": ["08:00", "09:00", "10:00"]}).status_code, 400)
        self.assertEqual(self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"nombre": "Diario"}).status_code, 200)   # su propio nombre no cuenta como repetido
        self.assertFalse(self.api(llave, "POST", self.FLUJOS + "/" + fid + "/pausar").get_json()["flujo"]["activo"])
        self.assertEqual(self.db.uno("SELECT activo FROM agentes_flujos WHERE id = %s", (fid,))["activo"], 0)
        self.assertTrue(self.api(llave, "POST", self.FLUJOS + "/" + fid + "/activar").get_json()["flujo"]["activo"])

    def test_un_agente_no_ve_ni_toca_los_flujos_de_otro(self):
        c, gid, llave, _ = self.agente()
        c2, gid2, llave2, _ = self.agente("s2", "beto@gmail.com", nombre="Otro bot")
        fid = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid)).get_json()["flujo"]["id"]
        self.assertEqual(self.api(llave2, "GET", self.FLUJOS).get_json()["flujos"], [])
        for metodo, ruta in (("PATCH", ""), ("DELETE", ""), ("POST", "/pausar"), ("POST", "/activar")):
            self.assertEqual(self.api(llave2, metodo, self.FLUJOS + "/" + fid + ruta, {"nombre": "Robado"}).status_code, 404, (metodo, ruta))
        self.assertEqual(self.db.uno("SELECT nombre FROM agentes_flujos WHERE id = %s", (fid,))["nombre"], "Diario")

    def test_revocar_la_llave_pausa_sus_flujos(self):
        c, gid, llave, agente_id = self.agente()
        fid = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid)).get_json()["flujo"]["id"]
        self.assertEqual(c.delete("/api/agentes/" + agente_id, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.db.uno("SELECT activo FROM agentes_flujos WHERE id = %s", (fid,))["activo"], 0)
        self.assertEqual(self.api(llave, "GET", self.FLUJOS).status_code, 401)           # la llave revocada ya no entra


    def test_nodos_nuevos_por_defecto(self):
        c, gid, llave, _ = self.agente()
        f = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid)).get_json()["flujo"]
        self.assertEqual(f["dias"], list(agentes.DIAS_FLUJO))
        self.assertEqual((f["toma"], f["adaptar"]), ("antiguo", True))
        self.assertNotIn("comentario", f)                                   # el primer comentario ya no existe
        self.assertEqual(f["mover"], {"activo": True})                       # siempre a YA PUBLICADOS: no hay nombre de subcarpeta

    def test_crear_con_los_nodos_nuevos(self):
        c, gid, llave, _ = self.agente()
        r = self.api(llave, "POST", self.FLUJOS, self.cuerpo(
            gid, dias=["vie", "lun", "lun"], toma="aleatorio", adaptar=False,
            mover={"nombre": "Subidos"}))                       # un nombre que mande un cliente viejo se ignora
        self.assertEqual(r.status_code, 201, r.get_json())
        f = r.get_json()["flujo"]
        self.assertEqual((f["dias"], f["toma"], f["adaptar"]), (["lun", "vie"], "aleatorio", False))
        self.assertEqual(f["mover"], {"activo": True})

    def test_validaciones_de_los_nodos_nuevos(self):
        c, gid, llave, _ = self.agente()
        malos = [
            self.cuerpo(gid, dias=[]), self.cuerpo(gid, dias=["lunes"]), self.cuerpo(gid, dias="lun"),
            self.cuerpo(gid, toma="el mejor"), self.cuerpo(gid, adaptar="si"),
            self.cuerpo(gid, mover="Publicados"),
            self.cuerpo(gid, mover={"activo": "si"}),
        ]
        for m in malos:
            self.assertEqual(self.api(llave, "POST", self.FLUJOS, m).status_code, 400, m)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_flujos")["n"], 0)
        ok = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, mover={"activo": False}))
        self.assertEqual(ok.status_code, 201, ok.get_json())

    def test_cambiar_un_nodo_nuevo_conserva_los_demas(self):
        c, gid, llave, _ = self.agente()
        fid = self.api(llave, "POST", self.FLUJOS, self.cuerpo(gid, dias=["sab", "dom"], toma="nombre", mover={"activo": False})).get_json()["flujo"]["id"]
        r = self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"adaptar": False})
        self.assertEqual(r.status_code, 200, r.get_json())
        f = r.get_json()["flujo"]
        self.assertEqual((f["dias"], f["toma"], f["mover"]["activo"], f["adaptar"]), (["sab", "dom"], "nombre", False, False))
        r2 = self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"mover": {"activo": True}})
        self.assertEqual(r2.get_json()["flujo"]["mover"], {"activo": True})
        self.assertEqual(self.api(llave, "PATCH", self.FLUJOS + "/" + fid, {"mover": {"activo": "si"}}).status_code, 400)

    def test_flujo_hecho_antes_de_los_nodos_nuevos_recibe_valores_por_defecto(self):
        c, gid, llave, agente_id = self.agente()
        dueno = self.db.uno("SELECT usuario_id FROM agentes_llaves WHERE id = %s", (agente_id,))["usuario_id"]
        datos = '{"horarios": ["09:00"], "carpeta": {"grupo_id": "%s", "id": "x", "ruta": "R"}, "estilo": {}, "redes": ["youtube"], "comentario": {"activo": true, "texto": "x", "redes": ["youtube"]}}' % gid
        self.db.run("INSERT INTO agentes_flujos (id, llave_id, usuario_id, nombre, datos, activo, creado, actualizado) VALUES (%s, %s, %s, %s, %s, 1, %s, %s)",
                    ("viejo1", agente_id, dueno, "Viejo", datos, "2026-12-01T00:00:00", "2026-12-01T00:00:00"))
        f = self.api(llave, "GET", self.FLUJOS).get_json()["flujos"][0]
        self.assertEqual((f["dias"], f["toma"], f["adaptar"], f["mover"]), (list(agentes.DIAS_FLUJO), "antiguo", True, {"activo": True}))
        self.assertNotIn("comentario", f)                                                                         # un comentario guardado antes ya no se muestra
        self.assertEqual(self.api(llave, "PATCH", self.FLUJOS + "/viejo1", {"toma": "reciente"}).status_code, 200)   # y se puede editar

    def test_el_manifiesto_explica_los_nodos_nuevos(self):
        c, gid, llave, _ = self.agente()
        forma = [p for p in self.llamar(llave).get_json()["puede_hacer"] if p["id"] == "flujos"][0]["forma"]
        for clave in ("dias", "toma", "adaptar", "mover"):
            self.assertIn(clave, forma)
        self.assertNotIn("comentario", forma)


class PruebasFlujosPantalla(PruebasAgentes):
    """Flujos desde la pantalla (sesion de la persona, /api/agentes/<id>/flujos): mismas reglas que la API del agente."""

    def agente(self, sub="s1", email="ana@gmail.com", permisos=("leer", "flujos", "publicar_youtube")):
        c = self.cliente(sub, email)
        gid = self.grupo(c, "G" + sub)
        r = c.post("/api/agentes", json={"nombre": "Bot", "grupos": [gid], "permisos": list(permisos),
                                         "config": {"youtube": {"privacidad": "private", "max_por_dia": 2}}}, headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        j = r.get_json()
        return c, gid, j["llave"], j["agente"]["id"]

    def cuerpo(self, gid, **cambios):
        base = {"nombre": "Diario", "horarios": ["18:00", "09:00"], "carpeta": {"grupo_id": gid, "id": "carp1", "ruta": "DEDIKA APP / Videos"}, "redes": ["youtube"]}
        return dict(base, **cambios)

    def test_crear_listar_cambiar_pausar_y_borrar_desde_la_pantalla(self):
        c, gid, llave, aid = self.agente()
        ruta = "/api/agentes/" + aid + "/flujos"
        vacio = c.get(ruta).get_json()
        self.assertEqual(vacio["flujos"], [])
        self.assertEqual(vacio["cupo"]["creados"], 0)
        r = c.post(ruta, json=self.cuerpo(gid), headers=ORIGEN)
        self.assertEqual(r.status_code, 201, r.get_json())
        f = r.get_json()["flujo"]
        self.assertEqual((f["nombre"], f["horarios"], f["activo"]), ("Diario", ["09:00", "18:00"], True))
        self.assertEqual(r.get_json()["cupo"]["creados"], 1)
        r = c.patch(ruta + "/" + f["id"], json={"nombre": "Nuevo nombre"}, headers=ORIGEN)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["flujo"]["nombre"], "Nuevo nombre")
        self.assertEqual(r.get_json()["flujo"]["horarios"], ["09:00", "18:00"])        # lo que no se manda se conserva
        self.assertFalse(c.post(ruta + "/" + f["id"] + "/pausar", headers=ORIGEN).get_json()["flujo"]["activo"])
        self.assertTrue(c.post(ruta + "/" + f["id"] + "/activar", headers=ORIGEN).get_json()["flujo"]["activo"])
        # el agente ve por su API el MISMO flujo que se guardo en la pantalla
        por_api = self.app.test_client().get("/api/agente/v1/flujos", headers={"Authorization": "Bearer " + llave}).get_json()
        self.assertEqual([x["id"] for x in por_api["flujos"]], [f["id"]])
        r = c.delete(ruta + "/" + f["id"], headers=ORIGEN)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["cupo"]["creados"], 0)
        self.assertEqual(c.get(ruta).get_json()["flujos"], [])

    def test_las_validaciones_y_el_limite_del_plan_valen_igual(self):
        c, gid, llave, aid = self.agente()
        ruta = "/api/agentes/" + aid + "/flujos"
        self.assertEqual(c.post(ruta, json=self.cuerpo(gid, nombre="  "), headers=ORIGEN).status_code, 400)
        self.assertEqual(c.post(ruta, json=self.cuerpo(gid, horarios=["08:00", "12:00", "18:00"]), headers=ORIGEN).status_code, 400)   # supera el maximo diario de YouTube (2)
        self.assertEqual(c.post(ruta, json=self.cuerpo(gid, redes=["tiktok"]), headers=ORIGEN).status_code, 400)                        # red que la llave no puede publicar
        with mock.patch.dict(agentes.FLUJOS_PLAN, {agentes.PLAN_ACTUAL: 1}):
            self.assertEqual(c.post(ruta, json=self.cuerpo(gid), headers=ORIGEN).status_code, 201)
            r = c.post(ruta, json=self.cuerpo(gid, nombre="Otro"), headers=ORIGEN)
            self.assertEqual(r.status_code, 403, r.get_json())
            self.assertEqual(c.get(ruta).get_json()["cupo"]["restantes"], 0)

    def test_sin_permiso_ajeno_revocado_o_sin_sesion(self):
        c, gid, llave, aid = self.agente(permisos=("leer",))
        self.assertEqual(c.get("/api/agentes/" + aid + "/flujos").status_code, 403)                  # sin el permiso ?flujos?
        self.assertEqual(c.post("/api/agentes/" + aid + "/flujos", json=self.cuerpo(gid), headers=ORIGEN).status_code, 403)
        c2, gid2, _, aid2 = self.agente("s2", "beto@gmail.com")
        self.assertEqual(c.get("/api/agentes/" + aid2 + "/flujos").status_code, 404)                 # agente de otra persona
        self.assertEqual(c.get("/api/agentes/no-existe/flujos").status_code, 404)
        self.assertIn(self.app.test_client().get("/api/agentes/" + aid2 + "/flujos").status_code, (401, 403))   # sin sesion
        self.assertEqual(c2.delete("/api/agentes/" + aid2, headers=ORIGEN).status_code, 200)         # revocado
        self.assertEqual(c2.get("/api/agentes/" + aid2 + "/flujos").status_code, 409)

    def test_un_flujo_de_otro_agente_no_se_toca(self):
        c, gid, llave, aid = self.agente()
        c2, gid2, llave2, aid2 = self.agente("s2", "beto@gmail.com")
        fid = c.post("/api/agentes/" + aid + "/flujos", json=self.cuerpo(gid), headers=ORIGEN).get_json()["flujo"]["id"]
        for metodo, sufijo in (("patch", ""), ("delete", ""), ("post", "/pausar"), ("post", "/activar")):
            kw = {"json": {"nombre": "X"}} if metodo == "patch" else {}
            r = getattr(c2, metodo)("/api/agentes/" + aid2 + "/flujos/" + fid + sufijo, headers=ORIGEN, **kw)
            self.assertEqual(r.status_code, 404, (metodo, sufijo))
        self.assertEqual(len(c.get("/api/agentes/" + aid + "/flujos").get_json()["flujos"]), 1)


class PruebasApiAgenteDocs(PruebasAgentes):
    """Ping, indice, docs y 404 con pista de /api/agente/v1, y que la documentacion no se contradiga con las rutas reales."""

    def llave(self, permisos=("leer", "flujos")):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid], permisos=permisos)
        self.assertEqual(r.status_code, 201, j)
        return j["llave"]

    def test_ping_con_llave_valida(self):
        llave = self.llave()
        r = self.llamar(llave, "/api/agente/v1/ping")
        self.assertEqual(r.status_code, 200, r.get_json())
        j = r.get_json()
        self.assertTrue(j["ok"])
        self.assertEqual((j["version"], j["agente"]["nombre"]), ("v1", "Bot"))
        self.assertTrue(j["hora"])

    def test_ping_sin_llave_o_con_llave_mala_da_401_json(self):
        self.llave()
        for cab in ({}, {"Authorization": "Bearer dk_ag_inventada"}, {"Authorization": "Bearer otra_cosa"}):
            r = self.app.test_client().get("/api/agente/v1/ping", headers=cab)
            self.assertEqual(r.status_code, 401, cab)
            self.assertIn("error", r.get_json())
            self.assertEqual(r.headers.get("WWW-Authenticate"), "Bearer")

    def test_ping_con_el_agente_pausado_da_401(self):
        c = self.cliente()
        gid = self.grupo(c)
        r, j = self.crear(c, [gid])
        self.assertEqual(self.llamar(j["llave"], "/api/agente/v1/ping").status_code, 200)
        self.assertEqual(c.patch("/api/agentes/" + j["agente"]["id"], json={"activo": False}, headers=ORIGEN).status_code, 200)
        self.assertEqual(self.llamar(j["llave"], "/api/agente/v1/ping").status_code, 401)

    def test_indice_sin_llave_dice_donde_empezar(self):
        self.cliente()
        for ruta in ("/api/agente/v1", "/api/agente/v1/"):
            r = self.app.test_client().get(ruta)
            self.assertEqual(r.status_code, 200, ruta)
            self.assertIn("GET /api/agente/v1/ping", r.get_json()["empieza_aqui"])

    def test_docs_exige_llave_y_devuelve_el_catalogo(self):
        llave = self.llave()
        self.assertEqual(self.app.test_client().get("/api/agente/v1/docs").status_code, 401)
        j = self.llamar(llave, "/api/agente/v1/docs").get_json()
        self.assertEqual(j["version"], "v1")
        self.assertIn("ping", [e["id"] for e in j["endpoints"]])
        self.assertNotIn(llave, str(j))

    def test_ruta_desconocida_da_404_json_con_la_pista(self):
        self.llave()
        for ruta in ("/api/agente/v1/health", "/api/agente/v1/videos", "/api/agente/v1/grupos"):
            r = self.app.test_client().get(ruta, headers={"Authorization": "Bearer x"})
            self.assertEqual(r.status_code, 404, ruta)
            self.assertIn("GET /api/agente/v1/ping", r.get_json()["empieza_aqui"])

    def test_la_documentacion_coincide_con_las_rutas_reales(self):
        """Cada ruta marcada «disponible» existe con ese metodo, y toda ruta /api/agente/v1 del servidor esta documentada."""
        self.cliente()
        reales = set()
        for regla in self.app.url_map.iter_rules():
            if regla.rule.startswith("/api/agente/v1") and "<path:" not in regla.rule:
                for m in regla.methods - {"HEAD", "OPTIONS"}:
                    reales.add((m, regla.rule.rstrip("/") or "/"))
        documentadas = set()
        for e in agentes.CATALOGO_API["endpoints"]:
            ruta = e["ruta"].rstrip("/")
            for parte in ("{grupo_id}", "{flujo_id}", "{red}", "{post_id}", "{skill_id}"):
                ruta = ruta.replace(parte, "<" + parte[1:-1] + ">")
            documentadas.add((e["metodo"], ruta))
            self.assertEqual(e["estado"], "disponible", e["id"])
        self.assertEqual(documentadas - reales, set(), "documentadas pero no existen")
        self.assertEqual(reales - documentadas, set(), "existen pero no estan documentadas")

    def test_los_permisos_pendientes_estan_en_proximamente(self):
        pendientes = {p for p, v in agentes.PERMISOS.items() if not v["disponible"]}
        listados = {x["permiso"] for x in agentes.CATALOGO_API["proximamente"]}
        self.assertTrue(pendientes <= listados, pendientes - listados)

    def test_el_markdown_esta_al_dia_con_el_json(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs"))
        import generar_api_agentes
        ruta = os.path.join(generar_api_agentes.RAIZ, "docs", "API_AGENTES.md")
        with open(ruta, encoding="utf-8", newline="") as f:
            self.assertEqual(f.read().replace("\r\n", "\n"), generar_api_agentes.generar(), "Corre: python docs/generar_api_agentes.py")


class PruebasAgentesSoloAdmin(PruebasAgentes):
    """AGENTES_SOLO_ADMIN: mientras los agentes estan en pruebas, /api/agentes es solo del administrador."""

    def test_miembro_no_puede_ver_ni_crear(self):
        self.primer_admin()
        c = self.cliente(extra={"AGENTES_SOLO_ADMIN": True})
        gid = self.grupo(c)
        self.assertEqual(c.get("/api/agentes").status_code, 403)
        r, j = self.crear(c, [gid])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(j["error"], "Esta función todavía no está disponible.")
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_llaves")["n"], 0)

    def test_admin_si_puede(self):
        self.primer_admin()
        a = self.cliente("s9", "jefe@gmail.com", extra={"ADMIN_EMAILS": {"jefe@gmail.com"}, "AGENTES_SOLO_ADMIN": True})
        self.assertEqual(a.get("/api/agentes").status_code, 200)
        self.assertEqual(self.crear(a, [self.grupo(a)])[0].status_code, 201)

    def test_abierto_cuando_se_apaga(self):
        self.primer_admin()
        c = self.cliente(extra={"AGENTES_SOLO_ADMIN": False})
        self.assertEqual(c.get("/api/agentes").status_code, 200)
        self.assertEqual(self.crear(c, [self.grupo(c)])[0].status_code, 201)

    def test_la_api_con_llave_no_se_bloquea(self):
        self.primer_admin()
        a = self.cliente("s9", "jefe@gmail.com", extra={"ADMIN_EMAILS": {"jefe@gmail.com"}, "AGENTES_SOLO_ADMIN": True})
        llave = self.crear(a, [self.grupo(a)])[1]["llave"]
        self.assertEqual(self.llamar(llave).status_code, 200)

    def test_la_sesion_avisa_si_agentes_esta_abierto(self):
        """/api/auth/me trae agentes_abiertos para que la pantalla muestre Agentes a cualquier cuenta cuando el interruptor esta apagado."""
        self.primer_admin()
        cerrado = self.cliente(extra={"AGENTES_SOLO_ADMIN": True})
        self.assertFalse(cerrado.get("/api/auth/me").get_json()["usuario"]["agentes_abiertos"])
        abierto = self.cliente(extra={"AGENTES_SOLO_ADMIN": False})
        self.assertTrue(abierto.get("/api/auth/me").get_json()["usuario"]["agentes_abiertos"])


for _nombre in [n for n in vars(PruebasAgentes) if n.startswith("test_")]:
    setattr(PruebasFlujosAgente, _nombre, None)     # hereda solo los ayudantes: las pruebas de arriba no se repiten
    setattr(PruebasAgentesSoloAdmin, _nombre, None)


if __name__ == "__main__":
    unittest.main()


class PruebasEstadisticasAgente(PruebasAgentes):
    """GET /api/agente/v1/grupos/<id>/estadisticas: solo lectura de lo ya guardado, con el permiso estadisticas y sin llamar a las redes."""

    def agente(self, permisos=("leer", "estadisticas")):
        from datetime import datetime, timedelta
        from app import estadisticas
        c = self.cliente()
        self.n_est = getattr(self, "n_est", 0) + 1
        gid = self.grupo(c, "Grupo E%d" % self.n_est)         # un grupo nuevo por llamada (no se repite el nombre)
        self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, token_enc, ultimos4, estado, conectado) "
                    "VALUES (%s, 'P1', 'Pagina Uno', %s, '1234', 'conectado', %s)", (gid, cifrado.cifrar(CFG, "tok"), ahora()))
        estadisticas._tablas(self.db)
        hoy = datetime.now().date()
        for atras, seg, alc in ((2, 100, 40), (1, 110, 55)):
            self.db.run("INSERT INTO estadisticas_dias (grupo_id, red, dia, seguidores, alcance) VALUES (%s, 'facebook', %s, %s, %s)",
                        (gid, (hoy - timedelta(days=atras)).isoformat(), seg, alc))
        r, j = self.crear(c, [gid], permisos=list(permisos))
        self.assertEqual(r.status_code, 201, j)
        return c, gid, j["llave"]

    def test_devuelve_lo_guardado_sin_llamar_a_las_redes(self):
        from app import estadisticas
        c, gid, llave = self.agente()
        with mock.patch.object(estadisticas, "_leer_cuenta") as leer:
            r = self.llamar(llave, "/api/agente/v1/grupos/%s/estadisticas" % gid)
        self.assertEqual(r.status_code, 200, r.get_json())
        leer.assert_not_called()                      # la lectura a las redes es una vez al dia, no al llamar
        j = r.get_json()
        self.assertEqual(j["grupo"], {"id": gid, "nombre": "Grupo E1"})
        self.assertEqual([(x["red"], x["seguidores"], x["alcance"], x["estado"]) for x in j["redes"]], [("facebook", 110, 55, "ok")])
        self.assertEqual([p["seguidores"] for p in j["serie"]], [100, 110])
        self.assertNotIn("grupo_id", j)
        self.assertIn("avisos", j)

    def test_pide_su_permiso_y_el_grupo_debe_ser_de_la_llave(self):
        c, gid, llave = self.agente(permisos=("leer",))
        self.assertEqual(self.llamar(llave, "/api/agente/v1/grupos/%s/estadisticas" % gid).status_code, 403)
        c, gid, llave = self.agente()
        otro = self.grupo(c, "Otro")
        self.assertEqual(self.llamar(llave, "/api/agente/v1/grupos/%s/estadisticas" % otro).status_code, 403)
        self.assertEqual(self.llamar("dk_ag_inventada", "/api/agente/v1/grupos/%s/estadisticas" % gid).status_code, 401)

    def test_el_manifiesto_anuncia_estadisticas(self):
        c, gid, llave = self.agente()
        est = [p for p in self.llamar(llave).get_json()["puede_hacer"] if p["id"] == "estadisticas"][0]
        self.assertTrue(est["disponible"])
        self.assertEqual((est["acciones"][0]["metodo"], est["acciones"][0]["ruta"]), ("GET", "/api/agente/v1/grupos/{grupo_id}/estadisticas"))


class PruebasPublicacionesAgente(PruebasAgentes):
    """POST /api/agente/v1/grupos/<id>/publicaciones: publicar YA en Facebook y YouTube con los permisos, las reglas y el tope de la llave.
    Drive simulado; los publicadores no salen a ninguna red (se simula _lanzar, el que sube el video)."""
    RUTA = "/api/agente/v1/grupos/%s/publicaciones"

    def setUp(self):
        super().setUp()
        self.drive = DriveFalso()
        for parche in (mock.patch.object(drive, "_http", self.drive), mock.patch.object(fbp, "_lanzar"), mock.patch.object(ytp, "_lanzar"), mock.patch.object(igp, "_lanzar")):
            parche.start()
            self.addCleanup(parche.stop)

    def agente(self, permisos=("leer", "crear", "publicar_youtube"), facebook=False, yt=True, fb=True, max_dia=2, privacidad="unlisted", tiktok=False, tt_conectado=True, instagram=False, ig_conectado=True):
        """(cliente, grupo, llave) con Drive y las cuentas conectadas. `facebook=True` le da publicar_facebook (solo admin: se escribe directo en la base)."""
        c = self.cliente()
        self.n_agentes = getattr(self, "n_agentes", 0) + 1
        gid = self.grupo(c, "Grupo %d" % self.n_agentes)                 # un grupo nuevo por llamada (no se repite el nombre)
        self.db.run("INSERT INTO drive_cuentas (grupo_id, email, refresh_enc, estado, root_id, publicados_id, conectado) "
                    "VALUES (%s, %s, %s, 'conectado', 'ROOT', 'PUB', %s)", (gid, "a@b.c", cifrado.cifrar(CFG, "rt"), ahora()))
        if fb:
            self.db.run("INSERT INTO facebook_cuentas (grupo_id, pagina_id, nombre, token_enc, ultimos4, estado, conectado) "
                        "VALUES (%s, 'P1', 'Pagina Uno', %s, '1234', 'conectado', %s)", (gid, cifrado.cifrar(CFG, "tok"), ahora()))
        if yt:
            self.db.run("INSERT INTO youtube_cuentas (grupo_id, canal_id, titulo, usuario, refresh_enc, estado, conectado, verificado) "
                        "VALUES (%s, 'UC1', 'Canal Uno', '@uno', %s, 'conectado', %s, %s)", (gid, cifrado.cifrar(CFG, "r"), ahora(), ahora()))
        permisos, config = [p for p in permisos if p != "publicar_facebook"], {"youtube": {"privacidad": privacidad, "max_por_dia": max_dia}}
        if tiktok:
            permisos.append("publicar_tiktok")
            config["tiktok"] = dict(self.TT, comentarios=True, max_por_dia=max_dia)       # privacidad SELF_ONLY, comentarios si, duo y stitch no
            if tt_conectado:
                dueno = self.db.uno("SELECT usuario_id FROM grupos WHERE id = %s", (gid,))["usuario_id"]
                self.db.run("INSERT INTO tiktok_oficial_cuentas (grupo_id, usuario_id, open_id, nombre, avatar, access_enc, refresh_enc, vence, conectado) "
                            "VALUES (%s, %s, 'OP1', 'Tik Uno', '', %s, %s, %s, %s)",
                            (gid, dueno, cifrado.cifrar(CFG, "at"), cifrado.cifrar(CFG, "rt"), "9999999999", ahora()))
        if instagram:
            permisos.append("publicar_instagram")
            config["instagram"] = {"max_por_dia": max_dia}
            if ig_conectado:
                self.db.run("INSERT INTO instagram_cuentas (grupo_id, ig_id, usuario, estado, conectado, verificado) VALUES (%s, 'IG1', 'uno', 'conectado', %s, %s)",
                            (gid, ahora(), ahora()))
        r, j = self.crear(c, [gid], permisos=permisos, config=config)
        self.assertEqual(r.status_code, 201, j)
        if facebook:
            f = self.db.uno("SELECT permisos, config FROM agentes_llaves WHERE id = %s", (j["agente"]["id"],))
            perm, conf = agentes.json.loads(f["permisos"]), agentes.json.loads(f["config"])
            perm.append("publicar_facebook")
            conf["facebook"] = {"max_por_dia": max_dia}
            self.db.run("UPDATE agentes_llaves SET permisos = %s, config = %s WHERE id = %s",
                        (agentes.json.dumps(perm), agentes.json.dumps(conf), j["agente"]["id"]))
        return c, gid, j["llave"]

    def publicar(self, llave, gid, cuerpo):
        return self.app.test_client().post(self.RUTA % gid, json=cuerpo, headers={"Authorization": "Bearer " + llave})

    def test_publica_en_youtube_con_la_privacidad_de_la_llave(self):
        c, gid, llave = self.agente()
        r = self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "Hola", "descripcion": "d", "tags": ["a", "b"], "privacidad": "public"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        j = r.get_json()
        self.assertEqual(j["archivo"], "video 1.mp4")
        self.assertTrue(j["resultado"]["youtube"]["ok"])
        fila = self.db.uno("SELECT * FROM youtube_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((fila["titulo"], fila["privacidad"], fila["archivo_id"]), ("Hola", "unlisted", "V1"))    # manda la regla de la persona, no el agente
        ytp._lanzar.assert_called_once()
        fbp._lanzar.assert_not_called()

    def test_publica_en_las_dos_redes(self):
        c, gid, llave = self.agente(facebook=True)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}, "facebook": {"descripcion": "texto"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        res = r.get_json()["resultado"]
        self.assertTrue(res["youtube"]["ok"] and res["facebook"]["ok"])
        self.assertEqual(self.db.uno("SELECT descripcion FROM facebook_posts WHERE grupo_id = %s", (gid,))["descripcion"], "texto")
        fbp._lanzar.assert_called_once()
        ytp._lanzar.assert_called_once()

    def test_sin_el_permiso_crear_o_el_de_la_red_da_403(self):
        c, gid, llave = self.agente(permisos=("leer", "publicar_youtube"))
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {}}).status_code, 403)
        c, gid, llave = self.agente(permisos=("leer", "crear", "publicar_youtube"))
        r = self.publicar(llave, gid, {"archivo_id": "V1", "facebook": {"descripcion": "x"}})     # tiene crear, pero no publicar_facebook
        self.assertEqual(r.status_code, 403)
        self.assertIn("publicar_facebook", r.get_json()["error"])
        c, gid, llave = self.agente(permisos=("leer", "crear", "publicar_youtube"))
        self.assertEqual(self.publicar("dk_ag_inventada", gid, {"archivo_id": "V1", "youtube": {}}).status_code, 401)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_posts")["n"], 0)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM facebook_posts")["n"], 0)
        ytp._lanzar.assert_not_called()

    def test_grupo_que_no_es_de_la_llave_da_403(self):
        c, gid, llave = self.agente()
        otro = self.grupo(c, "Otro")
        self.assertEqual(self.publicar(llave, otro, {"archivo_id": "V1", "youtube": {}}).status_code, 403)

    def test_validaciones_del_cuerpo(self):
        c, gid, llave = self.agente()
        for cuerpo in ({}, {"archivo_id": "V1"}, {"youtube": {"titulo": "T"}}, {"archivo_id": "V1", "tiktok": "x"}):
            self.assertEqual(self.publicar(llave, gid, cuerpo).status_code, 400, cuerpo)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_posts")["n"], 0)

    def tiktok_falso(self, error=None):
        """Parchea la bajada del video de Drive y el envio a TikTok: devuelve el mock de publicar_video (sin salir a ninguna red)."""
        carpeta = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(carpeta, ignore_errors=True))
        ruta = __import__("pathlib").Path(carpeta) / "video 1.mp4"
        ruta.write_bytes(b"x" * 2048)
        envio = mock.Mock(side_effect=error) if error else mock.Mock(return_value=("PUB1", "Publicado en TikTok."))
        for parche in (mock.patch.object(tpub, "_bajar", return_value=(ruta, "video 1.mp4")), mock.patch.object(tto, "publicar_video", envio)):
            parche.start()
            self.addCleanup(parche.stop)
        return envio

    def test_publica_en_tiktok_con_las_reglas_de_la_llave(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True)
        envio = self.tiktok_falso()
        r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "hola", "privacidad": "PUBLIC_TO_EVERYONE", "duo": True}})
        self.assertEqual(r.status_code, 201, r.get_json())
        res = r.get_json()["resultado"]["tiktok"]
        self.assertEqual((res["ok"], res["id"]), (True, "PUB1"))
        envio.assert_called_once()
        ajustes = envio.call_args.args[4]
        self.assertEqual(ajustes["privacy_level"], "SELF_ONLY")                         # manda lo que fijo la persona, no el agente
        self.assertEqual((ajustes["disable_comment"], ajustes["disable_duet"], ajustes["disable_stitch"]), (False, True, True))
        self.assertEqual(ajustes["title"], "hola")
        ytp._lanzar.assert_not_called()
        fbp._lanzar.assert_not_called()

    def test_tiktok_y_youtube_a_la_vez_y_una_falla_sin_frenar_a_la_otra(self):
        c, gid, llave = self.agente(tiktok=True)
        self.tiktok_falso(error=tto.TikTokError("TikTok no acepto el video.", 502))
        r = self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}, "tiktok": {"descripcion": "x"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        res = r.get_json()["resultado"]
        self.assertTrue(res["youtube"]["ok"])
        self.assertFalse(res["tiktok"]["ok"])
        self.assertIn("no acepto", res["tiktok"]["error"])

    def test_tiktok_sin_permiso_o_sin_cuenta_conectada(self):
        c, gid, llave = self.agente()                                                       # la llave no tiene publicar_tiktok
        r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "x"}})
        self.assertEqual(r.status_code, 403)
        self.assertIn("publicar_tiktok", r.get_json()["error"])
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True, tt_conectado=False)
        envio = self.tiktok_falso()
        r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "x"}})
        self.assertEqual(r.status_code, 409)
        self.assertIn("TikTok conectado", r.get_json()["resultado"]["tiktok"]["error"])
        envio.assert_not_called()

    def test_tiktok_no_se_programa(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar"), tiktok=True)
        envio = self.tiktok_falso()
        r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "x"}, "cuando": self.futuro(2)})
        self.assertEqual(r.status_code, 400)
        envio.assert_not_called()

    def test_tope_diario_de_tiktok(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True, max_dia=1)
        envio = self.tiktok_falso()
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "a"}}).status_code, 201)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "b"}})
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tope diario", r.get_json()["resultado"]["tiktok"]["error"])
        self.assertEqual(envio.call_count, 1)

    def test_un_envio_fallido_de_tiktok_no_gasta_el_tope(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), tiktok=True, max_dia=1)
        self.tiktok_falso(error=tto.TikTokError("fallo", 502))
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "tiktok": {"descripcion": "a"}}).status_code, 409)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM agentes_actividad WHERE grupo_id = %s AND accion = 'tiktok.publicado'", (gid,))["n"], 0)

    def test_el_video_debe_estar_en_el_drive_del_grupo(self):
        c, gid, llave = self.agente()
        r = self.publicar(llave, gid, {"archivo_id": "AJENO", "youtube": {"titulo": "T"}})      # fuera de DEDIKA APP
        self.assertGreaterEqual(r.status_code, 400)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_posts")["n"], 0)
        c, gid, llave = self.agente()
        self.db.run("DELETE FROM drive_cuentas WHERE grupo_id = %s", (gid,))
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}}).status_code, 409)

    def test_tope_diario_de_la_llave(self):
        c, gid, llave = self.agente(max_dia=1)
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "Uno"}}).status_code, 201)
        r = self.publicar(llave, gid, {"archivo_id": "V2", "youtube": {"titulo": "Dos"}})
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tope diario", r.get_json()["resultado"]["youtube"]["error"])
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_posts")["n"], 1)
        self.db.run("UPDATE youtube_posts SET estado = 'cancelado'")        # una cancelada ya no ocupa el tope
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V2", "youtube": {"titulo": "Dos"}}).status_code, 201)

    def futuro(self, dias=3, hora="10:00"):
        from datetime import datetime, timedelta
        return (datetime.now() + timedelta(days=dias)).strftime("%Y-%m-%dT") + hora

    def test_programa_en_las_dos_redes_con_cuando(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"), facebook=True)
        cuando = self.futuro()
        r = self.publicar(llave, gid, {"archivo_id": "V1", "cuando": cuando, "youtube": {"titulo": "T"}, "facebook": {"descripcion": "x"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        res = r.get_json()["resultado"]
        self.assertTrue(res["youtube"]["ok"] and res["facebook"]["ok"])
        self.assertIn("Programado", res["youtube"]["mensaje"])
        for tabla in ("youtube_posts", "facebook_posts"):
            fila = self.db.uno("SELECT estado, programada_para FROM %s WHERE grupo_id = %%s" % tabla, (gid,))
            self.assertEqual((fila["estado"], fila["programada_para"][:16]), ("subiendo" if tabla == "facebook_posts" else "programado", cuando))
        ytp._lanzar.assert_not_called()       # YouTube no listado: se queda en la app
        fbp._lanzar.assert_called_once()

    def test_programar_pide_su_permiso_y_una_fecha_valida(self):
        c, gid, llave = self.agente()      # tiene crear, pero no programar
        r = self.publicar(llave, gid, {"archivo_id": "V1", "cuando": self.futuro(), "youtube": {"titulo": "T"}})
        self.assertEqual(r.status_code, 403)
        self.assertIn("programar", r.get_json()["error"])
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"))
        for cuando in ("manana por la tarde", "2020-01-01T10:00"):
            r = self.publicar(llave, gid, {"archivo_id": "V1", "cuando": cuando, "youtube": {"titulo": "T"}})
            self.assertEqual(r.status_code, 400, cuando)
        self.assertEqual(self.db.uno("SELECT COUNT(*) AS n FROM youtube_posts")["n"], 0)

    def test_el_tope_diario_cuenta_por_el_dia_programado(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"), max_dia=1)
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "cuando": self.futuro(3), "youtube": {"titulo": "Uno"}}).status_code, 201)
        r = self.publicar(llave, gid, {"archivo_id": "V2", "cuando": self.futuro(3, "18:00"), "youtube": {"titulo": "Dos"}})
        self.assertEqual(r.status_code, 409)            # mismo dia programado: tope
        self.assertIn("Tope diario", r.get_json()["resultado"]["youtube"]["error"])
        # lo programado para dentro de 3 dias no gasta el tope de hoy: esta sale ya
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V2", "youtube": {"titulo": "Hoy"}}).status_code, 201)

    def test_el_manifiesto_anuncia_programar(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"))
        j = self.llamar(llave).get_json()
        prog = [p for p in j["puede_hacer"] if p["id"] == "programar"][0]
        self.assertTrue(prog["disponible"])
        self.assertEqual(prog["acciones"][0]["ruta"], agentes.PUBLICACIONES_RUTA)
        self.assertIn("cuando", prog["forma"])

    def mover(self, llave, gid, red, pid, cuerpo):
        return self.app.test_client().patch(self.RUTA % gid + "/%s/%s" % (red, pid), json=cuerpo, headers={"Authorization": "Bearer " + llave})

    def programada(self, llave, gid, archivo="V1", cuando=None, red="youtube"):
        r = self.publicar(llave, gid, {"archivo_id": archivo, "cuando": cuando or self.futuro(3), red: {"titulo": "T", "descripcion": "x"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["resultado"][red]["id"]

    def test_mueve_una_programada_a_otra_fecha(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "mover", "publicar_youtube"))
        pid = self.programada(llave, gid)
        nueva = self.futuro(5, "09:30")
        r = self.mover(llave, gid, "youtube", pid, {"cuando": nueva})
        self.assertEqual(r.status_code, 200, r.get_json())
        fila = self.db.uno("SELECT estado, programada_para FROM youtube_posts WHERE id = %s", (pid,))
        self.assertEqual((fila["estado"], fila["programada_para"][:16]), ("programado", nueva))
        self.assertEqual(self.mover(llave, gid, "youtube", "NOEXISTE", {"cuando": nueva}).status_code, 404)
        ytp._lanzar.assert_not_called()

    def test_una_vencida_se_reprograma(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "mover", "publicar_youtube"))
        pid = self.programada(llave, gid)
        self.db.run("UPDATE youtube_posts SET estado = 'vencido' WHERE id = %s", (pid,))
        self.assertEqual(self.mover(llave, gid, "youtube", pid, {"cuando": self.futuro(4)}).status_code, 200)
        self.assertEqual(self.db.uno("SELECT estado FROM youtube_posts WHERE id = %s", (pid,))["estado"], "programado")

    def test_mover_pide_permiso_red_estado_y_fecha_valida(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "publicar_youtube"))        # sin mover
        pid = self.programada(llave, gid)
        self.assertEqual(self.mover(llave, gid, "youtube", pid, {"cuando": self.futuro(5)}).status_code, 403)
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "mover", "publicar_youtube"))
        pid = self.programada(llave, gid)
        self.assertEqual(self.mover(llave, gid, "facebook", pid, {"cuando": self.futuro(5)}).status_code, 403)     # no puede publicar en Facebook
        self.assertEqual(self.mover(llave, gid, "tiktok", pid, {"cuando": self.futuro(5)}).status_code, 400)
        for cuerpo in ({}, {"cuando": "manana"}, {"cuando": "2020-01-01T10:00"}):
            self.assertEqual(self.mover(llave, gid, "youtube", pid, cuerpo).status_code, 400, cuerpo)
        for estado in ("publicado", "subiendo", "cancelado"):
            self.db.run("UPDATE youtube_posts SET estado = %s WHERE id = %s", (estado, pid))
            self.assertEqual(self.mover(llave, gid, "youtube", pid, {"cuando": self.futuro(5)}).status_code, 409, estado)
        otro = self.grupo(c, "Otro")
        self.assertEqual(self.mover(llave, otro, "youtube", pid, {"cuando": self.futuro(5)}).status_code, 403)    # grupo que no es de la llave

    def test_mover_respeta_el_tope_diario_del_dia_nuevo(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar", "mover", "publicar_youtube"), max_dia=1)
        p1 = self.programada(llave, gid, "V1", self.futuro(3))
        p2 = self.programada(llave, gid, "V2", self.futuro(4))
        r = self.mover(llave, gid, "youtube", p2, {"cuando": self.futuro(3, "20:00")})            # ese dia ya esta lleno
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tope diario", r.get_json()["error"])
        self.assertEqual(self.mover(llave, gid, "youtube", p1, {"cuando": self.futuro(3, "20:00")}).status_code, 200)   # el mismo dia: no se cuenta a si misma

    def test_el_manifiesto_anuncia_mover(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "mover", "publicar_youtube"))
        mov = [p for p in self.llamar(llave).get_json()["puede_hacer"] if p["id"] == "mover"][0]
        self.assertTrue(mov["disponible"])
        self.assertEqual((mov["acciones"][0]["metodo"], mov["acciones"][0]["ruta"]), ("PATCH", agentes.PUBLICACIONES_RUTA + "/{red}/{post_id}"))
        self.assertIn("cuando", mov["forma"])

    def test_una_red_falla_y_la_otra_sigue(self):
        c, gid, llave = self.agente(facebook=True, yt=False)            # el grupo no tiene YouTube conectado
        r = self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}, "facebook": {"descripcion": "x"}})
        self.assertEqual(r.status_code, 201)
        res = r.get_json()["resultado"]
        self.assertFalse(res["youtube"]["ok"])
        self.assertTrue(res["facebook"]["ok"])
        c, gid, llave = self.agente(yt=False)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}})             # ninguna sale: 409
        self.assertEqual(r.status_code, 409)
        self.assertFalse(r.get_json()["resultado"]["youtube"]["ok"])

    def test_el_manifiesto_ya_lo_anuncia_y_el_registro_lo_anota(self):
        c, gid, llave = self.agente()
        j = self.llamar(llave).get_json()
        crear = [p for p in j["puede_hacer"] if p["id"] == "crear"][0]
        self.assertTrue(crear["disponible"])
        self.assertEqual(crear["acciones"][0]["ruta"], agentes.PUBLICACIONES_RUTA)
        self.assertEqual(crear["limites"]["redes"], ["youtube"])
        self.assertEqual(crear["limites"]["max_por_dia"], {"youtube": 2})
        self.assertEqual(crear["limites"]["privacidad_youtube"], "unlisted")
        self.assertIn("archivo_id", crear["forma"])
        yt = [p for p in j["puede_hacer"] if p["id"] == "publicar_youtube"][0]
        self.assertTrue(yt["disponible"])
        self.publicar(llave, gid, {"archivo_id": "V1", "youtube": {"titulo": "T"}})
        a = self.db.uno("SELECT * FROM agentes_actividad WHERE accion LIKE 'POST %publicaciones'")
        self.assertEqual(a["resultado"], "ok")

    # ------------------------------------------------------------------ Instagram (Reels, solo al momento)
    def test_instagram_sale_ya_con_su_permiso_y_se_lista(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), yt=False, instagram=True)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {"descripcion": "Hola IG"}})
        self.assertEqual(r.status_code, 201, r.get_json())
        res = r.get_json()["resultado"]["instagram"]
        self.assertTrue(res["ok"])
        fila = self.db.uno("SELECT * FROM instagram_posts WHERE grupo_id = %s", (gid,))
        self.assertEqual((fila["ig_id"], fila["archivo_id"], fila["descripcion"], fila["estado"]), ("IG1", "V1", "Hola IG", "subiendo"))
        self.assertEqual(res["id"], fila["id"])
        igp._lanzar.assert_called_once()
        lista = self.app.test_client().get(self.RUTA % gid + "?red=instagram", headers={"Authorization": "Bearer " + llave}).get_json()
        self.assertEqual([(p["red"], p["id"]) for p in lista["publicaciones"]], [("instagram", fila["id"])])

    def test_instagram_sin_permiso_sin_cuenta_con_cuando_o_repetido(self):
        c, gid, llave = self.agente()      # no tiene publicar_instagram
        r = self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {}})
        self.assertEqual(r.status_code, 403)
        self.assertIn("publicar_instagram", r.get_json()["error"])
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar"), yt=False, instagram=True, ig_conectado=False)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {}})       # sin Instagram agregado al grupo
        self.assertEqual(r.status_code, 409)
        self.assertIn("no tiene Instagram", r.get_json()["resultado"]["instagram"]["error"])
        c, gid, llave = self.agente(permisos=("leer", "crear", "programar"), yt=False, instagram=True)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "cuando": self.futuro(), "instagram": {}})     # programar no existe
        self.assertEqual(r.status_code, 400)
        self.assertIn("Instagram", r.get_json()["error"])
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {}}).status_code, 201)
        r = self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {}})       # el mismo video no se envia dos veces
        self.assertEqual(r.status_code, 409)
        self.assertIn("ya salió", r.get_json()["resultado"]["instagram"]["error"])

    def test_instagram_respeta_el_tope_diario(self):
        c, gid, llave = self.agente(permisos=("leer", "crear"), yt=False, instagram=True, max_dia=1)
        self.assertEqual(self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {}}).status_code, 201)
        r = self.publicar(llave, gid, {"archivo_id": "V2", "instagram": {}})
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tope diario", r.get_json()["resultado"]["instagram"]["error"])

    def test_instagram_no_entra_en_los_flujos_pero_si_en_el_manifiesto(self):
        c, gid, llave = self.agente(permisos=("leer", "crear", "flujos"), yt=False, instagram=True)
        j = self.llamar(llave).get_json()
        crear = [p for p in j["puede_hacer"] if p["id"] == "crear"][0]
        self.assertEqual(crear["limites"]["redes"], ["instagram"])
        self.assertIn("instagram", crear["forma"])
        self.assertEqual(agentes._redes_del_agente(g_llave := {"permisos": ["publicar_instagram", "publicar_youtube"]}, flujo=True), ["youtube"])

    def _falsa(self, secuencia):
        """Sustituye igp._http por respuestas en orden: cada una es (estado, json) o una excepcion."""
        class R:
            def __init__(self, estado, cuerpo):
                self.status_code, self._c, self.text = estado, cuerpo, str(cuerpo)

            def json(self):
                return self._c
        llamadas = []

        def http(metodo, url, **kw):
            llamadas.append((metodo, url))
            sig = secuencia.pop(0)
            if isinstance(sig, Exception):
                raise sig
            return R(*sig)
        return http, llamadas

    def _post_instagram(self, **kw):
        c, gid, llave = self.agente(permisos=("leer", "crear"), yt=False, instagram=True)
        self.publicar(llave, gid, {"archivo_id": "V1", "instagram": {"descripcion": "texto"}})
        return gid, self.db.uno("SELECT id FROM instagram_posts WHERE grupo_id = %s", (gid,))["id"]

    def _correr(self, post_id, secuencia):
        import tempfile as tf
        from pathlib import Path
        carpeta = tf.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, carpeta, True)
        video = Path(carpeta) / "v.mp4"
        video.write_bytes(b"0123456789")
        http, llamadas = self._falsa(secuencia)
        with mock.patch.object(igp.tp, "_bajar", return_value=(video, "v.mp4")), mock.patch.object(igp, "_http", http), \
                mock.patch.object(igp, "ESPERA_PASO", 0), mock.patch.object(igp, "REANUDAR_ESPERA", 0):
            igp._publicar(self.app, post_id)
        return llamadas

    def test_instagram_publica_el_reel_completo(self):
        gid, pid = self._post_instagram()
        llamadas = self._correr(pid, [
            (200, {"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/C1"}), (200, {"success": True}),
            (200, {"status_code": "IN_PROGRESS"}), (200, {"status_code": "FINISHED"}),
            (200, {"id": "M1"}), (200, {"permalink": "https://www.instagram.com/reel/abc/"})])
        fila = self.db.uno("SELECT * FROM instagram_posts WHERE id = %s", (pid,))
        self.assertEqual((fila["estado"], fila["video_id"], fila["url"]), ("publicado", "M1", "https://www.instagram.com/reel/abc/"))
        self.assertTrue(llamadas[0][1].endswith("/IG1/media"))
        self.assertTrue(any(u.endswith("/IG1/media_publish") for _m, u in llamadas))

    def test_instagram_un_corte_al_publicar_queda_sin_confirmar_y_el_token_malo_pide_reautorizar(self):
        import requests
        gid, pid = self._post_instagram()
        self._correr(pid, [(200, {"id": "C1", "uri": "https://r/C1"}), (200, {"success": True}), (200, {"status_code": "FINISHED"}),
                           requests.ConnectionError("corte")])
        self.assertEqual(self.db.uno("SELECT estado FROM instagram_posts WHERE id = %s", (pid,))["estado"], "sin_confirmar")
        gid, pid = self._post_instagram()
        self._correr(pid, [(400, {"error": {"message": "token vencido", "code": 190}})])
        self.assertEqual(self.db.uno("SELECT estado FROM instagram_posts WHERE id = %s", (pid,))["estado"], "fallido")
        self.assertEqual(self.db.uno("SELECT estado FROM instagram_cuentas WHERE grupo_id = %s", (gid,))["estado"], "reautorizar")

    def test_instagram_el_estado_y_las_interrumpidas(self):
        gid, pid = self._post_instagram()
        c, gid2, llave = self.agente(permisos=("leer", "crear"), yt=False, instagram=True)
        self.publicar(llave, gid2, {"archivo_id": "V1", "instagram": {}})
        pid2 = self.db.uno("SELECT id FROM instagram_posts WHERE grupo_id = %s", (gid2,))["id"]
        r = self.app.test_client().get(self.RUTA % gid2 + "/instagram/%s/estado" % pid2, headers={"Authorization": "Bearer " + llave})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["estado_real"], "sin_subir")
        self.db.run("UPDATE instagram_posts SET actualizada = '2000-01-01T00:00:00Z' WHERE id = %s", (pid2,))
        igp.tick(self.app)
        self.assertEqual(self.db.uno("SELECT estado FROM instagram_posts WHERE id = %s", (pid2,))["estado"], "sin_confirmar")
