"""Repara texto UTF-8 que fue leido como Windows-1252 ("Así" -> "AsÃ­", "ÉTER" -> "Ã‰TER")."""
import re

_SOSPECHA = re.compile("[\u00c2\u00c3][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]|\u00c3(?![\u0080-\u00bf])|\u00e2[\u0080-\u00bf\u20ac]")


def arreglar(texto, heuristica=True):
    """Devuelve el texto corregido; si ya esta bien, lo devuelve igual."""
    if not isinstance(texto, str) or not _SOSPECHA.search(texto):
        return texto
    actual = texto
    for _ in range(3):  # puede estar roto varias veces seguidas
        try:
            nuevo = actual.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            if not heuristica:
                break
            # Caso tipico cuando se perdio el caracter invisible: "AsÃ Se" -> "Así Se"
            nuevo = re.sub("\u00c3(?![\u0080-\u00bf\u0152\u2018-\u203a\u20ac\u2122\u0160\u017d\u0178\u02c6\u02dc\u0192\u00a0-\u00bf])", "\u00ed", actual)
            if nuevo == actual:
                break
        if nuevo == actual:
            break
        actual = nuevo
        if not _SOSPECHA.search(actual):
            break
    return actual


_SALTAR = ("token", "secret", "password", "hash", "salt", "key")


def limpiar_base(conn, es_pg, log=print):
    """Recorre todas las tablas y repara el texto roto ("DÃa" -> "Día"). Sin heuristica: solo
    corrige cuando la reparacion es exacta, para no tocar texto bueno. Devuelve cuantos valores cambio."""
    if es_pg:
        tablas = [r[0] for r in conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema() "
            "AND table_type = 'BASE TABLE'").fetchall()]
    else:
        tablas = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                  if not r[0].startswith("sqlite_")]
    cambios = 0
    for t in tablas:
        try:
            cols = [r[1] for r in conn.execute('PRAGMA table_info("%s")' % t).fetchall()]
        except Exception:
            continue
        for c in cols:
            if any(s in c.lower() for s in _SALTAR):
                continue
            try:
                valores = [r[0] for r in conn.execute('SELECT DISTINCT "%s" FROM "%s"' % (c, t)).fetchall()]
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                continue
            for v in valores:
                if not isinstance(v, str) or not _SOSPECHA.search(v):
                    continue
                nuevo = arreglar(v, heuristica=False)
                if nuevo == v:
                    continue
                try:
                    conn.execute('UPDATE "%s" SET "%s" = ? WHERE "%s" = ?' % (t, c, c), (nuevo, v))
                    conn.commit()
                    cambios += 1
                    log("[limpieza] %s.%s: %r -> %r" % (t, c, v[:40], nuevo[:40]))
                except Exception as exc:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    log("[limpieza] no se pudo en %s.%s: %s" % (t, c, exc))
    return cambios
