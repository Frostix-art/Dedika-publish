"""Prueba real del candado (Etapa 1) contra un Postgres.

USO (usa una base de PRUEBA, no la de produccion; el candado no escribe tablas):
    set DATABASE_URL=postgresql://usuario:clave@host:puerto/base
    python prueba_candado_pg.py [segundos_de_espera]      (por defecto 60)

Comprueba:
  1. Este proceso (A) obtiene el candado y is_holder() pasa a True.
  2. Tras la espera, un SEGUNDO proceso (B) NO lo obtiene (el candado persiste).
  3. Al cerrar la conexion de A, B si lo obtiene (reintento / redeploy).
"""
import os
import subprocess
import sys
import time

if not os.environ.get("DATABASE_URL"):
    sys.exit("Falta DATABASE_URL (Postgres de prueba).")

import process_lock  # noqa: E402

espera = int(sys.argv[1]) if len(sys.argv) > 1 else 60
ok = True


def check(nombre, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + nombre)
    ok = ok and bool(cond)


CHILD = ("import process_lock; c = process_lock._try_acquire(); "
         "print('B_OBTUVO' if c else 'B_NO_OBTUVO')")


def correr_b():
    r = subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True,
                       timeout=60, cwd=os.path.dirname(os.path.abspath(__file__)))
    return (r.stdout + r.stderr).strip()


process_lock.start()
t0 = time.time()
while not process_lock.is_holder() and time.time() - t0 < 30:
    time.sleep(0.5)
check("A obtiene el candado", process_lock.is_holder())

print(f"Esperando {espera}s con el candado tomado...")
time.sleep(espera)
check("A sigue teniendo el candado tras la espera", process_lock.is_holder())
salida = correr_b()
print("B dijo:", salida)
check("B NO obtiene el candado mientras A vive", "B_NO_OBTUVO" in salida)

process_lock._release()  # simula que A muere / se cierra su conexion
time.sleep(2)
salida = correr_b()
print("B dijo:", salida)
check("B obtiene el candado cuando A lo suelta", "B_OBTUVO" in salida)

print("\nRESULTADO:", "TODO OK" if ok else "HAY FALLOS")
sys.exit(0 if ok else 1)
