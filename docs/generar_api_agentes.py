"""Genera docs/API_AGENTES.md desde app/agentes_api.json (la unica fuente de la documentacion de la API de agentes).
Uso:  python docs/generar_api_agentes.py"""
import json
import os

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def generar():
    with open(os.path.join(RAIZ, "app", "agentes_api.json"), encoding="utf-8") as f:
        c = json.load(f)
    por_id = {e["id"]: e for e in c["endpoints"]}
    o = ["# %s (%s)" % (c["titulo"], c["version"]), "",
         "> Generado desde `app/agentes_api.json` con `python docs/generar_api_agentes.py`. No lo edites a mano: cambia el JSON y vuelve a generarlo.",
         "> La misma documentación está en la pestaña **Documentación** de la pantalla Agentes y, en JSON, en `GET /api/agente/v1/docs`.", "",
         c["resumen"], "", "**Dirección base:** `%s`" % c["base"], "", "## Cómo empezar", ""]
    o += [("- " + p) for p in c["empezar"]]
    o += ["", "Probar la conexión:", "", "```", c["ejemplo_curl"], "```", "", "## Autenticación", "", "```", c["autenticacion"]["encabezado"], "```", ""]
    o += [("- " + n) for n in c["autenticacion"]["notas"]]
    o += ["", "## Resumen de rutas", "", "| Método | Ruta | Permiso | Para qué |", "|---|---|---|---|"]
    for e in c["endpoints"]:
        o.append("| %s | `%s` | %s | %s |" % (e["metodo"], e["ruta"], ("`%s`" % e["permiso"]) if e["permiso"] else ("—" if e["llave"] else "sin llave"), e["titulo"]))
    grupos = [("Conexión", ["indice", "ping", "docs", "yo"]), ("Publicaciones", ["publicaciones", "publicacion_estado", "videos_red", "publicaciones_crear", "publicaciones_mover", "estadisticas_grupo"]),
              ("Conectar cuentas y skills", ["skills_listar", "skills_leer", "facebook_app_ver", "facebook_app_guardar", "facebook_pagina_ver", "facebook_pagina_conectar"]),
              ("Flujos", ["flujos_listar", "flujos_crear", "flujos_cambiar", "flujos_pausar", "flujos_activar", "flujos_borrar"])]
    for titulo, ids in grupos:
        o += ["", "## " + titulo]
        for i in ids:
            e = por_id[i]
            o += ["", "### %s `%s`" % (e["metodo"], e["ruta"]), "", "**%s.** %s" % (e["titulo"], e["para"]), "",
                  "- Llave: %s" % ("sí" if e["llave"] else "no") + (" · Permiso: `%s`" % e["permiso"] if e["permiso"] else "")]
            if e.get("cuerpo"):
                o += ["", "Cuerpo (JSON):", ""] + ["- `%s`: %s" % (k, v) for k, v in e["cuerpo"].items()]
            if e.get("ejemplo"):
                o += ["", "Ejemplo:", "", "```json", e["ejemplo"], "```"]
            if e.get("respuesta"):
                o += ["", "Responde:", "", "```", e["respuesta"], "```"]
            if e.get("notas"):
                o += [""] + [("- " + n) for n in e["notas"]]
    o += ["", "## Errores", "", c["formato_error"], ""] + ["- **%s**: %s" % (x["codigo"], x["texto"]) for x in c["errores"]]
    o += ["", "## Límites", ""] + [("- " + x) for x in c["limites"]]
    o += ["", "## Próximamente", "", "Estas acciones todavía no existen en la API:", ""]
    o += ["- `%s`: %s" % (x["permiso"], x["texto"]) for x in c["proximamente"]]
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    destino = os.path.join(RAIZ, "docs", "API_AGENTES.md")
    with open(destino, "w", encoding="utf-8", newline="\n") as f:
        f.write(generar())
    print("escrito", destino)
