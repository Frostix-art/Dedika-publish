# REGLAS DEL REPO — Dedika Studio Publisher (leer SIEMPRE antes de tocar nada)

Este repo NO es solo una interfaz. Tiene backend en Python (server.py, super_gema.py, gema_nueva.py,
db.py, auth.py, etc.) ya en produccion en Railway, mas el frontend (src/, package.json, vite.config.js
en la raiz) que se compila a static_dist/.

## Prohibido
1. Borrar, mover o renombrar archivos .py, requirements.txt, Procfile, railway.json o static_dist/.
   Si crees que algo sobra, pregunta primero.
2. Reestructurar carpetas. El frontend vive donde esta hoy; edita solo lo necesario.
3. git init, reemplazar el historial o trabajar fuera de una copia clonada del repo. Parte de `git pull origin main`.
4. Escribir usuarios, contrasenas, tokens o claves en el codigo o la interfaz. Las cuentas viven en la base de datos (tabla users).
5. Activar datos simulados. mockService.js solo se usa con VITE_USE_MOCK=true; por defecto va apagado.
6. Hacer commit o push sin que el usuario lo confirme.

## Valores por defecto
- Modelo de Gemini: gemini-3.1-flash-lite (se cambia solo con la variable GEMINI_MODEL).
- Modo simulacion DRY_RUN: apagado por defecto.

## Antes de decir "termine", ejecutar y mostrar la salida de
    git status --short            (ninguna linea que empiece con D en archivos .py)
    python -m py_compile server.py super_gema.py gema_nueva.py
    npm run build                 (sin errores; regenera static_dist/)
    powershell -File verificar.ps1 -Modo commit

El repo trae hooks (.githooks/) que corren verificar.ps1 en cada commit y push y bloquean si falta
backend, hay archivos borrados, no compila o hay claves escritas. No los saltes con --no-verify
salvo que el usuario lo pida.
