"""Apunta los perfiles de D:\\tiktok-publisher a las carpetas de F:\\ETER PUBLISARE
(entradas = salidas = carpeta de videos de la pagina; los videos ya no se mueven)."""
import os
import sqlite3
import sys

sys.path.insert(0, r"D:\eter-music-publisher")
import registro_videos as rv

c = sqlite3.connect(r"D:\tiktok-publisher\datos\tiktok_publisher.db")
c.row_factory = sqlite3.Row
for p in c.execute("SELECT * FROM perfiles").fetchall():
    clave = rv._clave_pagina(rv.RAIZ, p["nombre"])
    if not clave:
        print("sin equivalente:", p["nombre"])
        continue
    vdir = rv.RAIZ / rv.VIDEOS / clave
    indice = rv._indice(rv.RAIZ / rv.INFO / clave)
    nombres = {vid: rv._leer(j)["archivo"] for vid, j in indice.items()}
    movidos = 0
    for a in c.execute("SELECT * FROM archivos WHERE perfil_id=?", (p["id"],)).fetchall():
        if not os.path.isfile(a["ruta"]):
            print("   no existe:", a["ruta"])
            continue
        nombre = nombres.get(rv.huella(a["ruta"]))
        if not nombre:
            print("   sin JSON:", a["ruta"])
            continue
        nueva = os.path.normpath(str(vdir / nombre))
        if nueva.lower() != a["ruta"].lower():
            c.execute("UPDATE archivos SET ruta=?, nombre=? WHERE id=?", (nueva, nombre, a["id"]))
            movidos += 1
    c.execute("UPDATE perfiles SET carpeta_entradas=?, carpeta_salidas=? WHERE id=?",
              (str(vdir), str(vdir), p["id"]))
    print(f"{p['nombre']}: carpeta -> {vdir} | rutas actualizadas: {movidos}")
c.commit()
