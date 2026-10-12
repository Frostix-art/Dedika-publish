# Dedika Studio Publisher en Railway

Solo los NOMBRES de las variables. Los valores van unicamente en el panel Variables de Railway, nunca en el repo.

## Servicios
1. Servicio web: este repo (Dedika-App/publisher). Arranca con `railway.json` (gunicorn, 1 worker).
2. Servicio Postgres: al agregarlo, referencia `DATABASE_URL` en el servicio web (`${{Postgres.DATABASE_URL}}`).

## Variables del servicio web

| Variable | Para que sirve |
|---|---|
| `DATABASE_URL` | Base de datos (Postgres de Railway). Activa el modo nube. |
| `SECRET_KEY` | Firma las sesiones. Cadena larga y aleatoria. |
| `SETUP_CODE` | Codigo para crear al primer administrador. |
| `RAILPACK_DEPLOY_APT_PACKAGES` | Poner `ffmpeg` (miniaturas, duracion, historias con musica). |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Contenido completo del JSON de la cuenta de servicio de Drive. |
| `DRIVE_ROOT_NAME` | Opcional. Carpeta raiz en Drive (por defecto `DEDIKA APP`). |
| `DRIVE_PUBLISHED_NAME` | Opcional. Carpeta de terminados (por defecto `YA PUBLICADOS`). |
| `DRIVE_REDES_IGNORAR` | Opcional. Redes que no cuentan para dar un video por terminado (ej. `tiktok`). |
| `PAGE_n_NAME`, `PAGE_n_ID`, `PAGE_n_TOKEN` | Una terna por pagina de Facebook (n = 1, 2, 3...). |
| `ANALYSIS_EXCLUDE_PAGE_IDS` | Opcional. IDs de paginas fuera del Analisis. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gema. |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REDIRECT_URI` | TikTok. El redirect debe ser la URL de Railway y estar registrado en TikTok. |
| `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REDIRECT_URI` | YouTube. El redirect debe ser la URL de Railway y estar registrado en Google Cloud. |

No llevan a Railway: `PAGE_n_STORY_POOL_DIR`, `TIKTOK_PENDING_DIR`, `DATABASE_PATH`, `ETER_VIDEOS_RAIZ` (rutas de la PC).

## Primer arranque
1. Abrir la URL de Railway, crear el administrador con `SETUP_CODE`.
2. Cargar los datos con `python migrate_to_postgres.py` apuntando a la DATABASE_URL publica (ver el script).
3. Subir un video a la carpeta de su pagina en Drive. En menos de 5 minutos aparece en la biblioteca.

## Importante
- Un solo programador activo: apagar los programadores del original en la PC antes de dejar corriendo la nube, o se duplican historias y publicaciones.
- Los videos se descargan de Drive a un archivo temporal solo al publicar, en calidad original.
- Lo terminado se mueve a `YA PUBLICADOS`; se borra desde Configuracion > Cache (abre Drive).
