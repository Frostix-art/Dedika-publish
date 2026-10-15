"""Candado de proceso unico (Etapa 1).

Solo UNA instancia de la app debe ejecutar los programadores de fondo (historias
programadas, cola de YouTube, registro...). Durante un redeploy de Railway la instancia
vieja y la nueva conviven unos segundos: sin candado, ambas publicarian.

Como funciona:
- Una conexion DEDICADA a Postgres (fuera del pool) toma pg_try_advisory_lock y la mantiene
  abierta mientras viva el proceso. El candado de sesion se libera solo si esa conexion cae.
- Un hilo la vigila cada WATCH_SECONDS. Si cae, is_holder() pasa a False al instante y se
  reintenta recuperar el candado cada RETRY_SECONDS.
- El servidor web NUNCA espera este candado: los bucles de fondo arrancan siempre, pero
  cada vuelta empieza con "if not process_lock.is_holder(): ..." y no hacen nada hasta
  tenerlo.
- Con SQLite (uso local) is_holder() es siempre True: hay una sola instancia.
"""
import threading
import time

import db as dbmod

LOCK_ID = 882910
RETRY_SECONDS = 30
WATCH_SECONDS = 10

_state = {"holder": False, "conn": None}
_started = False
_start_guard = threading.Lock()


def is_holder():
    """True si ESTE proceso tiene hoy el derecho de ejecutar los programadores de fondo."""
    if not dbmod.IS_PG:
        return True
    return _state["holder"]


def _log(msg):
    print(f"[lock] {msg}", flush=True)


def _try_acquire():
    """Devuelve una conexion dedicada que tiene el candado, o None si otra instancia lo tiene."""
    import psycopg
    conn = psycopg.connect(
        dbmod.DATABASE_URL, autocommit=True, connect_timeout=10,
        keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3,
    )
    try:
        row = conn.execute("SELECT pg_try_advisory_lock(%s::bigint)", (LOCK_ID,)).fetchone()
        if row and row[0]:
            return conn
    except Exception:
        conn.close()
        raise
    conn.close()
    return None


def _release():
    conn = _state["conn"]
    _state["holder"] = False
    _state["conn"] = None
    if conn is not None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _call_safely(fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        _log(f"error en on_acquire (se sigue): {exc}")


def _run(on_acquire):
    while True:
        try:
            conn = _try_acquire()
        except Exception as exc:  # noqa: BLE001
            _log(f"no se pudo consultar el candado: {exc}")
            conn = None
        if conn is None:
            time.sleep(RETRY_SECONDS)
            continue
        _state["conn"] = conn
        _log("candado obtenido")
        if on_acquire:
            _call_safely(on_acquire)  # antes de activar los bucles (ej. migracion de tokens)
        _state["holder"] = True
        while True:  # vigilancia: si la conexion cae, el candado ya no es nuestro
            time.sleep(WATCH_SECONDS)
            try:
                conn.execute("SELECT 1")
            except Exception as exc:  # noqa: BLE001
                _log(f"candado perdido: {exc}")
                break
        _release()


def start(on_acquire=None):
    """Arranca el hilo del candado (idempotente). No bloquea: el servidor web sigue de largo.
    on_acquire (opcional) se ejecuta UNA vez cada vez que este proceso obtiene el candado,
    justo ANTES de que is_holder() pase a True."""
    global _started
    with _start_guard:
        if _started:
            return
        _started = True
    if not dbmod.IS_PG:
        if on_acquire:
            threading.Thread(target=_call_safely, args=(on_acquire,), daemon=True).start()
        return
    threading.Thread(target=_run, args=(on_acquire,), daemon=True, name="process-lock").start()
