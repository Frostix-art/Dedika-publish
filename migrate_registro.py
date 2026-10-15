"""Importa el registro de videos de F:\\ETER PUBLISARE a la base de datos (SQLite o Postgres).

  - SOLO LEE la carpeta de origen; nunca escribe en ella.
  - El destino lo decide el entorno: DATABASE_URL (Postgres) o REGISTRO_BACKEND=db + DATABASE_PATH (SQLite).
  - Se niega a correr si el destino ya tiene registros (para no pisar estados mas nuevos),
    salvo que uses --force.

Uso:  python migrate_registro.py            (origen: F:\\ETER PUBLISARE o ETER_VIDEOS_RAIZ_ORIGEN)
      python migrate_registro.py --force
"""
import json
import os
import sys
from pathlib import Path

ORIGEN = Path(os.environ.get("ETER_VIDEOS_RAIZ_ORIGEN", r"F:\ETER PUBLISARE"))
INFO = "DATA BASE INFO VIDEO"

if not (os.environ.get("DATABASE_URL", "").strip() or os.environ.get("REGISTRO_BACKEND", "").lower() == "db"):
    os.environ["REGISTRO_BACKEND"] = "db"  # esta herramienta siempre escribe en la base

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registro_videos as rv  # noqa: E402


def leer_origen():
    ruta = ORIGEN / "paginas.json"
    if not ruta.exists():
        sys.exit(f"No encuentro {ruta}")
    paginas = json.loads(ruta.read_text(encoding="utf-8"))
    videos = {}
    for clave in paginas:
        carpeta = ORIGEN / INFO / clave
        lista = []
        if carpeta.exists():
            for p in sorted(carpeta.glob("*__*.json")):
                d = json.loads(p.read_text(encoding="utf-8"))
                lista.append((p.stem.rsplit("__", 1)[1], d))
        videos[clave] = lista
    return paginas, videos


def contar(res):
    return {c: {r: dict(sorted(e.items())) for r, e in redes.items()} for c, redes in res.items()}


def main():
    force = "--force" in sys.argv
    paginas, videos = leer_origen()
    total = sum(len(v) for v in videos.values())
    print(f"Origen (solo lectura): {ORIGEN}  ->  {len(paginas)} paginas, {total} videos")

    conn = rv._conn()
    existentes = conn.execute("SELECT COUNT(*) AS n FROM reg_videos").fetchone()["n"]
    conn.close()
    if existentes and not force:
        sys.exit(f"El destino ya tiene {existentes} registros. No se toca nada (usa --force si de verdad quieres reemplazar).")

    rv.guardar_paginas(paginas)
    for clave, lista in videos.items():
        for vid, d in lista:
            rv._poner(clave, vid, d)

    # Verificacion: lo leido de la base debe coincidir con el origen, video por video.
    errores = 0
    for clave, lista in videos.items():
        en_db = {d["id"]: d for d in rv.listar(clave)}
        if len(en_db) != len(lista):
            print(f"  DIFERENCIA en {clave}: origen {len(lista)} / base {len(en_db)}")
            errores += 1
        for vid, d in lista:
            if json.loads(json.dumps(en_db.get(vid, {}), ensure_ascii=False)) != {**d, **({"id": vid} if "id" not in d else {})}:
                print(f"  DIFERENCIA en {clave}/{vid}")
                errores += 1
    if rv.cargar_paginas().keys() < paginas.keys():
        print("  DIFERENCIA: faltan paginas")
        errores += 1

    for clave, lista in videos.items():
        print(f"  {clave}: {len(lista)} videos")
    print("Estados por pagina y red (desde la base):")
    print(json.dumps(contar(rv.resumen()), ensure_ascii=False, indent=1))
    print(f"\nRESULTADO: {'0 errores, 0 diferencias' if not errores else str(errores) + ' DIFERENCIA(S)'}")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
