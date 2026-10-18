"""Cifrado de tokens OAuth en la base (Etapa 2).

- Formato: "enc:v1:" + token Fernet. Un valor sin ese prefijo se considera texto plano
  (datos viejos), asi que la app lee bien tanto lo viejo como lo nuevo.
- Sin ENCRYPTION_KEY en el entorno: no se cifra nada (modo texto plano, como hasta hoy).
- Con ENCRYPTION_KEY: todo token que se GUARDA se cifra (ver youtube_publisher y
  tiktok_publisher) y toda lectura lo descifra, tambien dentro de los hilos de fondo,
  porque todos pasan por las mismas funciones _valid_token.
- Un valor cifrado que no se puede descifrar (falta la clave o es otra) lanza
  TokenCryptoError: NUNCA se devuelve el texto cifrado como si fuera un token.
- migrate_tokens_once() cifra los tokens que ya estan guardados en texto plano, una sola
  vez (marca en la tabla migration_status). Es idempotente: si falla a medias no marca
  nada y se reintenta completo. No borra columnas.
- rollback_tokens() deshace la migracion (ver ENCRYPTION_BACKUP.md).
"""
import os
import time

PREFIX = "enc:v1:"
MIGRATION_TASK = "crypto_tokens_v1"
# (tabla, columna llave, columnas con token)
TARGETS = [
    ("youtube_channels", "channel_id", ("access_token", "refresh_token")),
    ("tiktok_accounts", "open_id", ("access_token", "refresh_token")),
    ("paginas_drive", "clave", ("refresh_token",)),
]


class TokenCryptoError(RuntimeError):
    pass


_cache = {"key": None, "fernet": None}


def _key():
    return (os.environ.get("ENCRYPTION_KEY") or "").strip()


def enabled():
    return bool(_key())


def _fernet():
    key = _key()
    if not key:
        return None
    if _cache["key"] == key:
        return _cache["fernet"]
    from cryptography.fernet import Fernet
    try:
        f = Fernet(key.encode())
    except Exception as exc:  # noqa: BLE001
        raise TokenCryptoError(
            "ENCRYPTION_KEY no es una clave Fernet valida (genera una con "
            "Fernet.generate_key(); ver ENCRYPTION_BACKUP.md)") from exc
    _cache["key"], _cache["fernet"] = key, f
    return f


def check_config():
    """Texto para el log de arranque; no lanza."""
    if not enabled():
        return "ENCRYPTION_KEY no definida: los tokens se guardan en texto plano."
    try:
        _fernet()
        return "ENCRYPTION_KEY valida: los tokens nuevos se guardan cifrados."
    except TokenCryptoError as exc:
        return f"ERROR: {exc}"


def encrypt(value):
    """Cifra un token para guardarlo. None/'' y valores ya cifrados pasan igual."""
    if not value or str(value).startswith(PREFIX):
        return value
    f = _fernet()
    if f is None:
        return value
    return PREFIX + f.encrypt(str(value).encode()).decode()


def decrypt(value):
    """Descifra un token leido de la base. Los valores sin prefijo (texto plano) pasan igual."""
    if not value or not str(value).startswith(PREFIX):
        return value
    f = _fernet()
    if f is None:
        raise TokenCryptoError("Hay tokens cifrados pero falta ENCRYPTION_KEY en el entorno.")
    from cryptography.fernet import InvalidToken
    try:
        return f.decrypt(str(value)[len(PREFIX):].encode()).decode()
    except InvalidToken as exc:
        raise TokenCryptoError("ENCRYPTION_KEY incorrecta: no descifra los tokens guardados.") from exc


# ----------------------------------------------------------------------------- migracion
def _iso_now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _ensure_status_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS migration_status "
                 "(task TEXT PRIMARY KEY, completed_at TEXT, detail TEXT)")
    conn.commit()


def _convert_all(conn, convert):
    """Aplica convert(valor)->nuevo a cada columna de token. Un UPDATE condicional (solo si el
    valor sigue igual) evita pisar un token que la app refresque a mitad de la migracion."""
    total = 0
    for table, pk, cols in TARGETS:
        try:
            rows = conn.execute(f"SELECT {pk}, {', '.join(cols)} FROM {table}").fetchall()
        except Exception:  # noqa: BLE001 - la tabla aun no existe: nada que migrar
            conn.rollback()
            continue
        for row in rows:
            for col in cols:
                old = row[col]
                new = convert(old)
                if old and new != old:
                    conn.execute(f"UPDATE {table} SET {col}=? WHERE {pk}=? AND {col}=?",
                                 (new, row[pk], old))
                    total += 1
        conn.commit()  # por tabla: es idempotente, si algo falla despues se reintenta completo
    return total


def migrate_tokens_once(get_db):
    """Cifra los tokens existentes. Devuelve un texto de estado (para el log)."""
    if not enabled():
        return "migracion omitida: falta ENCRYPTION_KEY (no se marca como hecha)"
    _fernet()  # falla ya si la clave es invalida
    conn = get_db()
    try:
        _ensure_status_table(conn)
        if conn.execute("SELECT 1 FROM migration_status WHERE task=?", (MIGRATION_TASK,)).fetchone():
            return "migracion de tokens: ya estaba hecha"
        total = _convert_all(conn, encrypt)
        conn.execute("INSERT INTO migration_status (task, completed_at, detail) VALUES (?,?,?)",
                     (MIGRATION_TASK, _iso_now(), f"{total} valores cifrados"))
        conn.commit()  # la marca se escribe SOLO si todo lo anterior termino bien
        return f"migracion de tokens: {total} valores cifrados"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rollback_tokens(get_db):
    """REVERSA: devuelve los tokens a texto plano y borra la marca para poder migrar de nuevo.
    Requiere la misma ENCRYPTION_KEY con la que se cifraron."""
    if not enabled():
        raise TokenCryptoError("Para revertir se necesita la ENCRYPTION_KEY con la que se cifro.")
    conn = get_db()
    try:
        _ensure_status_table(conn)
        total = _convert_all(conn, decrypt)
        conn.execute("DELETE FROM migration_status WHERE task=?", (MIGRATION_TASK,))
        conn.commit()
        return f"reversa: {total} valores devueltos a texto plano"
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    # python crypto_tokens.py migrate | rollback   (usa la base que indique el entorno)
    import sys
    import server  # solo para reutilizar get_db(); importarlo NO arranca los bucles de fondo
    accion = sys.argv[1] if len(sys.argv) > 1 else ""
    if accion == "migrate":
        print(migrate_tokens_once(server.get_db))
    elif accion == "rollback":
        print(rollback_tokens(server.get_db))
    else:
        print("uso: python crypto_tokens.py migrate | rollback")
