"""Une los datos de D:\\tiktok-publisher con el registro JSON de F:\\ETER PUBLISARE.
Uso:  python migrar_tiktok_a_json.py          (solo muestra que haria)
      python migrar_tiktok_a_json.py aplicar  (escribe el estado de TikTok en los JSON)
"""
import os
import sqlite3
import sys

sys.path.insert(0, r"D:\eter-music-publisher")
import registro_videos as rv

DB = r"D:\tiktok-publisher\datos\tiktok_publisher.db"
aplicar = len(sys.argv) > 1 and sys.argv[1] == "aplicar"
hoy = rv._ahora()[:10]

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
rv.escanear()
for p in c.execute("SELECT * FROM perfiles ORDER BY id").fetchall():
    clave = rv._clave_pagina(rv.RAIZ, p["nombre"])
    print(f"\n== {p['nombre']}  ->  {clave}")
    if not clave:
        print("   SIN pagina equivalente en F: (se omite)")
        continue
    indice = rv._indice(rv.RAIZ / rv.INFO / clave)
    pub = pend = sin = falta = 0
    for a in c.execute("SELECT * FROM archivos WHERE perfil_id=?", (p["id"],)).fetchall():
        if not os.path.isfile(a["ruta"]):
            falta += 1
            print("   [no existe en disco]", a["estado"], a["ruta"])
            continue
        vid = rv.huella(a["ruta"])
        if vid not in indice:
            sin += 1
            print("   [no esta en F:]", a["estado"], a["fecha_publicacion"], a["nombre"])
            continue
        if a["estado"] == "publicado":
            fecha = a["fecha_publicacion"] or hoy
            estado = "programado" if fecha > hoy else "publicado"
            pub += 1
            if aplicar:
                rv.marcar(clave, "tiktok", estado, vid=vid, fecha=fecha, via="manual (tiktok-publisher)")
        else:
            pend += 1
    print(f"   publicados/programados: {pub} | pendientes: {pend} | sin equivalente en F: {sin} | archivo faltante: {falta}")
print("\n" + ("APLICADO" if aplicar else "Simulacion: no se escribio nada."))
