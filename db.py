# -*- coding: utf-8 -*-
"""Capa de base de datos de Dedika Studio Publisher.

- Sin DATABASE_URL: SQLite (eter.db), igual que siempre.
- Con DATABASE_URL (Railway): Postgres. El resto del codigo sigue escribiendo SQL "de SQLite"
  (placeholders ?, INSERT OR IGNORE/REPLACE, lastrowid, PRAGMA table_info...) y esta capa lo traduce.
"""
import os
import re
import sqlite3

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
IS_PG = bool(DATABASE_URL)

if IS_PG:
    import psycopg
    from psycopg.adapt import Dumper, Loader
    IntegrityError = psycopg.IntegrityError
    OperationalError = psycopg.OperationalError
    DatabaseError = psycopg.Error
else:
    psycopg = None
    IntegrityError = sqlite3.IntegrityError
    OperationalError = sqlite3.OperationalError
    DatabaseError = sqlite3.Error


def connect(sqlite_path):
    """Abre una conexion: SQLite (local) o Postgres (si hay DATABASE_URL)."""
    if not IS_PG:
        conn = sqlite3.connect(sqlite_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn
    return _PgConnection()


# ----------------------------------------------------------------------------- filas
class Row(tuple):
    """Fila que se lee como sqlite3.Row: por posicion (row[0]) o por nombre (row["col"])."""

    def __new__(cls, values, idx):
        r = super().__new__(cls, values)
        r._idx = idx
        return r

    def __getitem__(self, k):
        if isinstance(k, str):
            return tuple.__getitem__(self, self._idx[k.lower()])
        return tuple.__getitem__(self, k)

    def keys(self):
        return sorted(self._idx, key=self._idx.get)


if IS_PG:
    class _UnknownInt(Dumper):
        """Los enteros viajan sin tipo: Postgres los adapta a la columna (como SQLite)."""
        def dump(self, obj):
            return str(int(obj)).encode()

    class _NumLoader(Loader):
        """SUM/AVG devuelven numeric: se entregan como int o float (no Decimal)."""
        def load(self, data):
            t = bytes(data).decode()
            try:
                return float(t) if "." in t or "e" in t.lower() or "n" in t.lower() else int(t)
            except ValueError:
                return float("nan")

    def _row_factory(cursor):
        desc = cursor.description
        idx = {}
        if desc:
            for i, c in enumerate(desc):
                idx.setdefault(c.name.lower(), i)
        return lambda values: Row(values, idx)

    def _configure(conn):
        conn.adapters.register_dumper(int, _UnknownInt)
        conn.adapters.register_loader("numeric", _NumLoader)
        conn.row_factory = _row_factory

    _pool = None

    def _get_pool():
        global _pool
        if _pool is None:
            from psycopg_pool import ConnectionPool
            _pool = ConnectionPool(
                DATABASE_URL, min_size=1, max_size=int(os.environ.get("DB_POOL_MAX", "10")),
                kwargs={"autocommit": False}, configure=_configure, open=True,
                check=ConnectionPool.check_connection, timeout=30,
            )
            import atexit
            atexit.register(_pool.close)
            import atexit
            atexit.register(_pool.close)
        return _pool


# ----------------------------------------------------------------------------- traduccion SQL
def _split_literals(sql):
    """Parte el SQL en trozos (es_literal, texto): literales 'x', identificadores "x" y comentarios."""
    parts, buf, i, n = [], [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            if buf:
                parts.append((False, "".join(buf)))
                buf = []
            j = i + 1
            while j < n:
                if sql[j] == ch:
                    if j + 1 < n and sql[j + 1] == ch:
                        j += 2
                        continue
                    break
                j += 1
            parts.append((True, sql[i:j + 1]))
            i = j + 1
        elif ch == "-" and sql.startswith("--", i):
            if buf:
                parts.append((False, "".join(buf)))
                buf = []
            j = sql.find("\n", i)
            j = n if j < 0 else j
            parts.append((True, sql[i:j]))
            i = j
        else:
            buf.append(ch)
            i += 1
    if buf:
        parts.append((False, "".join(buf)))
    return parts


_DDL_FIXES = (
    (re.compile(r"\bINTEGER\s+PRIMARY\s+KEY(\s+AUTOINCREMENT)?", re.I), "BIGSERIAL PRIMARY KEY"),
    (re.compile(r"\b(INTEGER|INT)\b", re.I), "BIGINT"),
    (re.compile(r"\bREAL\b", re.I), "DOUBLE PRECISION"),
    (re.compile(r"\bBLOB\b", re.I), "BYTEA"),
    (re.compile(r"\bDATETIME\b", re.I), "TEXT"),
)


def _translate(sql, with_params):
    """SQL de SQLite -> SQL de Postgres (solo lo que hace falta)."""
    ddl = bool(re.match(r"\s*(CREATE\s+TABLE|ALTER\s+TABLE)", sql, re.I))
    out = []
    for is_lit, text in _split_literals(sql):
        if is_lit:
            out.append(text.replace("%", "%%") if with_params else text)
            continue
        if ddl:
            for rx, rep in _DDL_FIXES:
                text = rx.sub(rep, text)
        text = re.sub(r"\bLIKE\b", "ILIKE", text, flags=re.I)
        if with_params:
            text = text.replace("%", "%%").replace("?", "%s")
        out.append(text)
    res = "".join(out)
    # En SQLite LIKE no tiene caracter de escape; en Postgres es la barra invertida (rutas de Windows).
    res = re.sub(r"(ILIKE\s+(?:%s|'(?:[^']|'')*'))", r"\1 ESCAPE ''", res, flags=re.I)
    return res


class _Empty:
    """Cursor sin filas (para sentencias de SQLite que en Postgres no hacen nada)."""
    lastrowid = None
    rowcount = 0
    description = None

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def fetchmany(self, size=1):
        return []

    def __iter__(self):
        return iter(())


class _PgCursor:
    def __init__(self, cur, lastrowid=None):
        self._cur = cur
        self.lastrowid = lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount

    @property
    def description(self):
        return self._cur.description

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description else []

    def fetchmany(self, size=1):
        return self._cur.fetchmany(size) if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class _PgConnection:
    """Imita lo que el codigo usa de sqlite3.Connection: execute, commit, rollback, close."""

    _meta = {}  # tabla -> (columnas, clave unica); compartido entre conexiones

    def __init__(self):
        self._pool = _get_pool()
        self._conn = self._pool.getconn()
        self._closed = False

    # --- metadatos de tabla (para INSERT OR REPLACE y lastrowid)
    def _table_meta(self, table):
        table = table.lower()
        if table in _PgConnection._meta:
            return _PgConnection._meta[table]
        cols = [r[0] for r in self._conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = %s ORDER BY ordinal_position",
            (table,)).fetchall()]
        key = []
        if cols:
            rows = self._conn.execute(
                "SELECT a.attname, i.indexrelid FROM pg_index i "
                "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = to_regclass(%s) AND i.indisunique "
                "ORDER BY i.indisprimary DESC, i.indexrelid, array_position(i.indkey, a.attnum)",
                (table,)).fetchall()
            if rows:
                first = rows[0][1]
                key = [r[0] for r in rows if r[1] == first]
        meta = (cols, key)
        if cols:
            _PgConnection._meta[table] = meta
        return meta

    def _rewrite_insert(self, sql):
        """INSERT OR IGNORE/REPLACE -> ON CONFLICT. Devuelve (sql, tabla, quiere_returning)."""
        m = re.match(r"\s*INSERT\s+OR\s+(IGNORE|REPLACE)\s+INTO\s+", sql, re.I)
        mode = m.group(1).upper() if m else None
        if m:
            sql = "INSERT INTO " + sql[m.end():]
        t = re.match(r"\s*INSERT\s+INTO\s+\"?(\w+)\"?\s*(?:\(([^)]*)\))?", sql, re.I)
        if not t:
            return sql, None, False
        table = t.group(1)
        cols_all, key = self._table_meta(table)
        body = sql.rstrip().rstrip(";")
        if mode == "IGNORE":
            body += " ON CONFLICT DO NOTHING"
        elif mode == "REPLACE":
            listed = [c.strip().strip('"') for c in t.group(2).split(",")] if t.group(2) else cols_all
            sets = [f'"{c}" = EXCLUDED."{c}"' for c in listed if c.lower() not in [k.lower() for k in key]]
            if key and sets:
                body += " ON CONFLICT (" + ", ".join(f'"{k}"' for k in key) + ") DO UPDATE SET " + ", ".join(sets)
            else:
                body += " ON CONFLICT DO NOTHING"
        wants_id = (key == ["id"]) and "RETURNING" not in body.upper()
        if wants_id:
            body += " RETURNING id"
        return body, table, wants_id

    # --- API tipo sqlite3
    def execute(self, sql, params=None):
        if params is not None:
            params = tuple(int(p) if isinstance(p, bool) else p for p in params)
            if not params:
                params = None
        head = sql.lstrip()[:12].upper()

        if head.startswith("PRAGMA"):
            m = re.match(r"\s*PRAGMA\s+table_info\(\s*\"?(\w+)\"?\s*\)", sql, re.I)
            if not m:
                return _Empty()
            sql = ("SELECT (ordinal_position - 1)::int AS cid, column_name AS name, data_type AS type, "
                   "0 AS \"notnull\", NULL AS dflt_value, 0 AS pk FROM information_schema.columns "
                   "WHERE table_schema = current_schema() AND table_name = '%s' ORDER BY ordinal_position"
                   % m.group(1).lower())
            params, head = None, "SELECT"
        elif re.match(r"\s*BEGIN\b", sql, re.I):
            # BEGIN IMMEDIATE (alta del primer administrador): un bloqueo exclusivo hasta commit/rollback.
            sql, params, head = "SELECT pg_advisory_xact_lock(827364)", None, "SELECT"
        elif "sqlite_master" in sql:
            sql = ("SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() "
                   "AND table_name = ?")
            head = "SELECT"

        is_write = head.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "REPLACE"))
        wants_id = False
        if head.startswith("INSERT"):
            sql, _table, wants_id = self._rewrite_insert(sql)
        if head.startswith(("CREATE", "ALTER", "DROP")):
            _PgConnection._meta.clear()
        pg_sql = _translate(sql, params is not None)

        cur = self._conn.cursor()
        try:
            if is_write:
                self._conn.execute("SAVEPOINT dedika_sp")
            cur.execute(pg_sql, params)
            lastrowid = None
            if wants_id:
                row = cur.fetchone()
                lastrowid = row[0] if row else None
            if is_write:
                self._conn.execute("RELEASE SAVEPOINT dedika_sp")
        except Exception:
            try:
                if is_write:
                    self._conn.execute("ROLLBACK TO SAVEPOINT dedika_sp")
                    self._conn.execute("RELEASE SAVEPOINT dedika_sp")
                else:
                    self._conn.rollback()
            except Exception:
                pass
            raise
        return _PgCursor(cur, lastrowid)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._conn.rollback()  # lo no confirmado se descarta, como en SQLite
        finally:
            self._pool.putconn(self._conn)
