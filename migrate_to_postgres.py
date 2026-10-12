# -*- coding: utf-8 -*-
"""Copia eter.db (SQLite) a Postgres y verifica que todo coincida.

Uso:
    set DATABASE_URL=postgresql://usuario:clave@host:puerto/base
    python migrate_to_postgres.py [--sqlite eter.db] [--wipe]

- Crea las tablas a partir del esquema real de eter.db (mismas columnas y mismo orden).
- Copia por nombre de columna, reajusta los contadores de ID y compara fila por fila.
- Nunca modifica eter.db (se abre en solo lectura).
- Si el Postgres de destino ya tiene datos, se niega a seguir salvo que uses --wipe.
"""
import argparse
import os
import re
import sqlite3
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--sqlite", default="eter.db")
ap.add_argument("--wipe", action="store_true", help="vacia las tablas de destino antes de copiar")
args = ap.parse_args()

if not os.environ.get("DATABASE_URL"):
    sys.exit("Falta la variable DATABASE_URL.")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import psycopg  # noqa: E402

sq = sqlite3.connect("file:%s?mode=ro" % args.sqlite, uri=True)
sq.row_factory = sqlite3.Row
objs = sq.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL "
                  "AND name NOT LIKE 'sqlite_%' ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name").fetchall()
tables = [o["name"] for o in objs if o["type"] == "table"]
others = [o for o in objs if o["type"] not in ("table", "index")]
if others:
    print("AVISO: hay objetos que no se migran:", [(o["type"], o["name"]) for o in others])

# 1) esquema (a traves de la capa que traduce SQLite -> Postgres)
conn = db.connect(None)
for o in objs:
    if o["type"] == "table":
        sql = re.sub(r"^\s*CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?", "CREATE TABLE IF NOT EXISTS ", o["sql"], flags=re.I)
    elif o["type"] == "index":
        sql = re.sub(r"^\s*CREATE\s+(UNIQUE\s+)?INDEX\s+(IF\s+NOT\s+EXISTS\s+)?",
                     lambda m: "CREATE " + (m.group(1) or "") + "INDEX IF NOT EXISTS ", o["sql"], flags=re.I)
    else:
        continue
    conn.execute(sql)
conn.commit()
conn.close()
print("esquema creado: %d tablas" % len(tables))

# 2) datos (conexion directa, una transaccion por tabla)
pg = psycopg.connect(db.DATABASE_URL)
db._configure(pg)
pg.row_factory = psycopg.rows.tuple_row

if not args.wipe:
    llenas = [t for t in tables if pg.execute('SELECT EXISTS (SELECT 1 FROM "%s")' % t).fetchone()[0]]
    if llenas:
        sys.exit("El destino ya tiene datos en %s. Usa --wipe para vaciar y repetir la copia." % llenas)
elif tables:
    pg.execute("TRUNCATE " + ", ".join('"%s"' % t for t in tables) + " RESTART IDENTITY")
    pg.commit()

errores = []
for t in tables:
    cols = [r[1] for r in sq.execute('PRAGMA table_info("%s")' % t)]
    rows = [tuple(r) for r in sq.execute('SELECT %s FROM "%s"' % (", ".join('"%s"' % c for c in cols), t))]
    ins = 'INSERT INTO "%s" (%s) VALUES (%s)' % (t, ", ".join('"%s"' % c for c in cols), ", ".join(["%s"] * len(cols)))
    try:
        with pg.cursor() as cur:
            for row in rows:
                cur.execute(ins, row)
        pg.commit()
    except Exception as e:
        pg.rollback()
        errores.append((t, str(e).splitlines()[0]))
        print("  ERROR en %-24s %s" % (t, errores[-1][1]))
        continue
    print("  copiada %-24s %5d filas" % (t, len(rows)))

# 3) contadores de ID
for t in tables:
    if "id" not in [r[1] for r in sq.execute('PRAGMA table_info("%s")' % t)]:
        continue
    seq = pg.execute("SELECT pg_get_serial_sequence(%s, 'id')", ('"%s"' % t,)).fetchone()[0]
    if seq:
        pg.execute('SELECT setval(%%s, (SELECT COALESCE(MAX(id), 0) + 1 FROM "%s"), false)' % t, (seq,))
pg.commit()


# 4) verificacion fila por fila
def norm(v):
    if isinstance(v, float) and v == int(v):
        return int(v)
    return v


mal = 0
for t in tables:
    if any(e[0] == t for e in errores):
        continue
    cols = [r[1] for r in sq.execute('PRAGMA table_info("%s")' % t)]
    a = sorted(tuple(norm(v) for v in r) for r in sq.execute('SELECT %s FROM "%s"' % (", ".join('"%s"' % c for c in cols), t)))
    b = sorted(tuple(norm(v) for v in r) for r in pg.execute('SELECT %s FROM "%s"' % (", ".join('"%s"' % c for c in cols), t)))
    key = lambda r: tuple("" if v is None else str(v) for v in r)
    a.sort(key=key)
    b.sort(key=key)
    if a != b:
        mal += 1
        dif = [(x, y) for x, y in zip(a, b) if x != y][:2]
        print("  NO COINCIDE %-24s sqlite=%d postgres=%d ej=%s" % (t, len(a), len(b), str(dif)[:300]))
print("\nRESULTADO: %d tablas, %d con error de copia, %d que no coinciden." % (len(tables), len(errores), mal))
sys.exit(1 if (errores or mal) else 0)
