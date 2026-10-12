"""Revisa (y con 'borrar' elimina) las carpetas viejas de videos duplicados.
Una carpeta solo se borra si TODOS sus archivos son videos que ya estan en F:\\ETER PUBLISARE."""
import os
import shutil
import sys

sys.path.insert(0, r"D:\eter-music-publisher")
import registro_videos as rv

BORRAR = len(sys.argv) > 1 and sys.argv[1] == "borrar"
CARPETAS = [
    r"C:\Users\la_co\Desktop\REALS CANCIONES\asi se hace",
    r"C:\Users\la_co\Desktop\REALS CANCIONES\cine express",
    r"C:\Users\la_co\Desktop\REALS CANCIONES\cocina con claude",
    r"F:\videos asi se hace",
    r"F:\La Receta Del Dia",
    r"F:\cine express",
]
conocidos = set()
for clave in rv.cargar_paginas():
    conocidos |= set(rv._indice(rv.RAIZ / rv.INFO / clave))

for carpeta in CARPETAS:
    print("\n==", carpeta)
    if not os.path.isdir(carpeta):
        print("   no existe")
        continue
    ok = True
    n = 0
    for raiz, dirs, archivos in os.walk(carpeta):
        for f in archivos:
            ruta = os.path.join(raiz, f)
            n += 1
            if os.path.splitext(f)[1].lower() in rv.EXTS:
                try:
                    if rv.huella(ruta) in conocidos:
                        continue
                except OSError:
                    pass
                print("   NO esta en F:", ruta)
            else:
                print("   archivo que no es video:", ruta)
            ok = False
    print(f"   {n} archivo(s); todo duplicado en F: {ok}")
    if BORRAR and ok:
        shutil.rmtree(carpeta)
        print("   BORRADA")
