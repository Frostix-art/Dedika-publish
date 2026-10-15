<!-- REGLAS_DEL_REPO -->
## Reglas del repo (obligatorias)
Lee `GEMINI.md` en esta carpeta: son las reglas del repo (no borrar backend, no reestructurar, sin claves en el codigo, no hacer push sin confirmar). Los hooks de `.githooks/` las hacen cumplir con `verificar.ps1`.

# Eter Publisher: notas para Claude

Proyecto en `D:\eter-music-publisher`. Publica en páginas de Facebook con la Graph API (app "publicador 2", ID 1529892042229369). Gema (Gemini) sugiere publicaciones según el semáforo de días cubiertos. El usuario habla español.

## Reglas de seguridad
- NUNCA escribas en archivos el App Secret, tokens de usuario ni tokens de página, salvo `PAGE_N_TOKEN` dentro del `.env`.
- El App Secret y el token de usuario se pasan solo como variables de entorno en la misma línea de PowerShell (`$env:...`) y se borran al terminar.
- Al leer el `.env`, no muestres los tokens en el chat (enmascáralos).
- No guardes el secreto en la memoria de Claude.

## Cómo sacar tokens de página PERMANENTES (Cine Express y las demás)
IMPORTANTE (octubre 2026): la app que se usa ahora es **"publicador 2"** (ID 1529892042229369). El token de usuario, el App ID y la clave secreta deben ser de ESA misma app; si no coinciden, el intercambio falla con `Error validating client secret`. Para saber de qué app es un token: `GET /app?access_token=<token de usuario>` devuelve su id y nombre.
Las páginas ya guardadas con tokens de la app anterior siguen funcionando; no hace falta regenerarlas.

Un token de página solo es permanente si sale de un token de usuario de LARGA duración. Si sale de uno corto, vence en ~1 hora. Por eso el orden es:

1. El usuario genera un token de usuario en el Explorador de la API de Graph (developers.facebook.com/tools/explorer), app "publicador 2", con los permisos: `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, `read_insights`, `pages_read_user_content`, `pages_manage_engagement`, `business_management`. Al autorizar debe marcar TODAS las páginas que quiera usar.
2. El usuario te pasa ese token (y el App Secret si no te lo ha pasado en la sesión; pídeselo). Opcional: verlo en developers.facebook.com/tools/debug/accesstoken.
3. Ejecuta `tools\get_page_token.py` con Desktop Commander:
   ```
   $env:FB_APP_ID='1529892042229369'; $env:FB_APP_SECRET='<secreto>'; $env:FB_USER_TOKEN='<token corto>'
   python D:\eter-music-publisher\tools\get_page_token.py --list
   python D:\eter-music-publisher\tools\get_page_token.py 1
   Remove-Item Env:FB_APP_SECRET; Remove-Item Env:FB_USER_TOKEN
   ```
   El script: cambia el token corto por uno largo (`fb_exchange_token`), pide `/me/accounts`, toma el token de la página cuyo ID esté en `PAGE_N_ID`, verifica con `debug_token` que `expires_at == 0` y solo entonces escribe `PAGE_N_TOKEN` en el `.env`. Si no es permanente, no guarda nada.
4. Para páginas nuevas: primero agrega `PAGE_N_NAME` y `PAGE_N_ID` al `.env` (el ID sale con `--list`), luego corre el script con ese N. Usa `--all` para refrescar todas.
5. El servidor lee el `.env` en cada petición; no hace falta reiniciar. Pide al usuario "Forzar todo" en Análisis para comprobar.
6. Recomienda al usuario regenerar el App Secret si quedó escrito en el chat (Configuración → Básica → Clave secreta → Restablecer). Los tokens de página ya guardados siguen funcionando.

## Problemas conocidos
- Página que no sale en `/me/accounts`: el usuario no es admin de la página, o no la marcó al generar el token, o está en un Business Manager y falta asignársela.
- Error `read_insights permission missing`: el token se generó sin ese permiso; repetir el proceso con él marcado.
- La métrica de prueba `page_impressions` ya no existe en Meta; un error "valid insights metric" no es de permisos.
- Si el token de usuario dice "caduca en una hora" en el depurador, es normal: es el corto. El token de página resultante del paso 3 es el que debe decir "Nunca".
- Borrar archivos locales no cancela publicaciones ya programadas en Facebook (se cancelan en Meta Business Suite).

## Proyecto en curso: app móvil de solo lectura
Lee `PLAN_APP_MOVIL.md` (en esta carpeta) antes de trabajar en la app móvil, el `datos.json` o el repo de datos. Ahí están las decisiones, las reglas de seguridad y las fases. Trabaja una fase a la vez y anota cada avance en su sección "Registro". Regla clave: publicar sigue siendo solo desde la PC; al celular nunca van el App Secret ni tokens con permiso de publicar.

## Páginas activas
En el `.env`: `PAGE_1` Cine Express, `PAGE_2` Así Se Hace, `PAGE_3` ÉTER: K-Pop Mexicano, `PAGE_4` Dedika Studio, `PAGE_6` Donde Quedo La Bolita y `PAGE_7` La Receta del Día. `PAGE_5` (Cocina para Todos) se eliminó en octubre 2026 porque su token dejó de funcionar; el número 5 quedó libre y el servidor acepta huecos en la numeración. Las demás páginas se agregan con el procedimiento de arriba.


## Colaboración en Reels de Facebook

Un Reel publicado en una página puede invitar a OTRA página como colaboradora
(`POST /{video-id}/collaborators` con `target_id` = ID de la página colaboradora,
usando el token de la página que publica). La colaboradora debe aceptar la
invitación para que el Reel aparezca en su página.

- **Páginas**: se leen del `.env` (`PAGE_N_NAME/ID/TOKEN`); cualquier página nueva
  queda disponible como principal o colaboradora sin tocar código.
- **Backend** (`server.py`): `find_collaborator_account`, `invite_reel_collaborator`,
  `invite_with_retries`, `save_collab_result`, `retry_pending_collab_invite`.
  Columnas en `publications`: `collab_page_id`, `collab_page_name`, `collab_status`
  (`invited` | `failed` | `pending`), `collab_link`, `collab_error`. En
  `media_library`: `collab_page_id`, `collab_page_name`.
- **Reels programados**: la invitación queda `pending` y se envía al sincronizar,
  cuando Facebook ya publicó el Reel. Un fallo de invitación NO tumba la publicación.
- **Gema**: el plan JSON admite `"colaborador": "Nombre exacto de otra página"`
  (solo videos/Reels, nunca igual a la página principal). El usuario puede decir
  "publica este video en A con colaboración con B".
- **Rutas**: `/api/publish` (form `collaborator`), `/api/library/<id>/schedule`
  (JSON `collaborator`), plan de Gema (`colaborador`), reenvío manual de invitación.
- **UI**: Publish.jsx tiene selector "Colaboración con" (solo Reels); la tarjeta
  del plan de Gema muestra "+ Colaboración con: X".
- Respaldos previos: `*.bak_antes_colaboracion`.



## Comparador de páginas (apartado "Comparador")

Compara varias páginas lado a lado: seguidores, crecimiento diario, seguidores nuevos y perdidos, alcance, interacciones y audiencia. Usa el token de página de cada una (permiso `read_insights`), nada nuevo que configurar.

- **Backend** (`server.py`, bloque "Comparador de páginas" antes del `if __name__`): `fetch_page_compare`, `save_page_compare`, `refresh_compare`, `build_compare_payload`, `compare_best_times`, `compare_refresh_loop` (hilo que refresca todas las páginas cada 6 h; arranca en el `__main__`).
- **Rutas**: `GET /api/compare?pages=id1,id2&days=7|14|28|90` (solo lee la base) y `POST /api/compare/refresh` (body `{"page_ids": [...]}`, vacío = todas; pide a Facebook y guarda).
- **Tablas**: `page_stats_daily` (una fila por página y día) y `page_compare_meta` (último conteo en vivo, audiencia, notas de lo que Facebook no entregó). Se crean solas.
- **Frontend**: `frontend/src/pages/Comparador.jsx`, ruta `/comparador`, funciones `getCompare` y `refreshCompare` en `api.js`. Sin librerías de gráficas: SVG propio.
- **Métricas que responden hoy (probado octubre 2026, API v26)**: `page_follows` (seguidores por día), `page_daily_follows_unique` (nuevos), `page_daily_unfollows_unique` (perdidos), `page_total_media_view_unique` (alcance), `page_media_view` (vistas), `page_post_engagements`, `page_follows_country`, `page_follows_city`.
- **Métricas que Facebook ya no da** (`#100 valid insights metric`): `page_follows_gender_age`, `page_fans_online_per_hour`, `page_fans_*`, `page_fan_adds/removes`, `page_impressions*`. El código las sigue probando en cada refresco; si alguna vuelve a funcionar, aparece sola en pantalla (género/edad y horas conectadas ya tienen su tarjeta). Mientras tanto, "mejores horas/días" sale del alcance promedio de las propias publicaciones (`publications.metrics_reach`), no de la audiencia conectada.
- Insights admite como máximo ~93 días por consulta; se piden 90. Los días siguen el corte horario de Facebook y el último día es parcial.
- Respaldos previos: `*.bak_antes_comparador` y `static_dist.bak_antes_comparador`.
- Tras cambiar el frontend: `cd frontend; npm run build` (compila a `static_dist`). Tras cambiar `server.py`: reiniciar el servidor.

## Centro de analisis (2026-10-03)
- Cada refresco de Analisis guarda TODO por video: columnas metrics_plays/replays/followers/view_time_ms en publications, historial en post_metrics_history, texto de comentarios en post_comments. Compartidos salen de post_video_social_actions (llaves en MAYUSCULAS: SHARE, COMMENT, LIKE).
- Facebook NO entrega por video: pais/region, edad/genero ni origen de vistas (error code 1).
- Pantalla 'Analisis de Claude' (/evaluacion, frontend/src/pages/Evaluacion.jsx): solo muestra la ultima fila de la tabla claude_evaluation (payload JSON: headline, summary, kpis, sections[bar|column|hours|line|text], recommendations, caveats). Claude la escribe cuando el usuario se lo pide en el chat; no llama a ningun modelo.
- Respaldos: *.bak_antes_centro

## Seguimiento de 30 dias (2026-10-03)
- Pantalla 'Seguimiento' (/seguimiento, frontend/src/pages/Seguimiento.jsx) y endpoint /api/tracking. Tabla tracking_plans: linea base CONGELADA (28 dias antes del inicio, de page_stats_daily + videos publicados antes) y progreso real contra ella.
- Plan activo: Dedika Studio (page_id 649013085463519), inicio 2026-10-03, 30 dias (termina 2026-11-01). Contexto: la pagina paso por muchos tipos de contenido; lo anterior a esa fecha no es su rendimiento normal.
- Para agregar otro plan: anadir un dict en TRACKING_DEFAULT_PLANS (server.py); se crea con su linea base al arrancar.
- Respaldos: *.bak_antes_seguimiento

## Historias (2026-10-03)
- Las historias (content_type historia_video / historia_video_con_musica / historia_foto) NO usan /video_insights (da error #100 'nonexisting field'). Sus metricas salen de GET /{id}/insights sin filtrar: story_total_media_view_unique, story_media_view, pages_fb_story_thread_lightweight_reactions, pages_fb_story_replies, pages_fb_story_shares (fetch_story_metrics en server.py). Las vistas tardan en aparecer.
- Se guardan en las mismas columnas (reach=personas unicas, plays=vistas, reactions, comments=respuestas, shares) pero se EXCLUYEN de Analisis (ranking/radar/totales), mejores horas del Comparador y Seguimiento; Analisis las muestra en una linea aparte ('stories' en /api/analytics). Al evaluar para 'Analisis de Claude' filtrar content_type NOT LIKE 'historia%'.
- Las historias vencen a las 24 h: si ya no hay datos se conservan los ultimos guardados, sin error y sin marcarlas como eliminadas.
- Respaldos: *.bak_antes_historias

- (2026-10-03, tarde) Seccion Historias en Analisis: /api/analytics devuelve stories.items (lista por historia) y Analytics.jsx muestra tarjetas por historia. Las REACCIONES de historias NO se muestran: pages_fb_story_thread_lightweight_reactions trae cifras irreales (102 reacciones con 5 vistas); no usarlas en evaluaciones.


## Registro compartido entre PCs (2026-10-04)
- Modulo egistro_compartido.py: cada PC escribe SOLO su JSON en egistro_compartido/<usuario@pc>.json (viaja por Syncthing) y mezcla los de las otras PCs cada 45 s. El .db vivo NUNCA se sincroniza (esta en .stignore; la copia inicial es eter_inicial.db).
- Se comparte: biblioteca (estado, publicado, programado), publicaciones, metricas, historial, comentarios, estadisticas diarias, comparador, seguimiento, ultima evaluacion y borrados. NO se comparte el chat de Gema (assistant_chat) ni los videos (.mp4 en .stignore).
- Columna owner_pc en media_library y publications = PC donde esta el archivo. /api/library devuelve rchivo_local y en_otra_pc; un item cuyo archivo esta en la otra PC NO es faltante: no se puede programar desde aqui (mensaje claro), el programador local lo salta y Gema lo cuenta aparte.
- Claves de mezcla: publicaciones por fb_post_id; biblioteca por huella+pagina. Estado en biblioteca: gana el mas avanzado (pendiente < fallido < programado < publicado). Respaldos: *.bak_antes_registro


## Pestaña TikTok (2026-10-07)
- Frontend: frontend/src/pages/TikTok.jsx, ruta /tiktok, funciones *Tiktok* en api.js. Backend: tiktok_publisher.py (blueprint): /api/tiktok/status|library|media/<id>|history|upload-draft|jobs. Tabla tiktok_drafts guarda el historial de envios.
- El panel viejo /api/tiktok/panel sigue existiendo pero ya no se usa. Respaldos: *.bak_antes_tiktokui y static_dist.bak_antes_tiktokui.

- (2026-10-07, tarde) La pestana TikTok ya NO muestra la biblioteca: es un chat con Gema-TikTok (/api/tiktok/assistant/chat|history|clear en tiktok_publisher.py, tabla tiktok_chat). Gema propone <TIKTOK_PLAN> (media_id, pagina, cuenta, description); el backend lo valida contra la biblioteca y las cuentas; el usuario confirma con boton y se mandan los borradores. server.py le pasa call_gemini y load_accounts a tiktok_publisher.init. Respaldos: *.bak_antes_tiktokgema y TikTok.jsx.bak_antes_gema.


## TikTok: publicación directa (cambio de borradores a publicar de verdad)
- tiktok_publisher.py ahora usa Direct Post (/v2/post/publish/video/init/) con scope `video.publish`; antes mandaba borradores a la bandeja (inbox). La ruta /api/tiktok/upload-draft conserva el nombre pero publica.
- Antes de publicar consulta creator_info y usa PUBLIC_TO_EVERYONE si la cuenta lo permite; si no (app en sandbox/sin auditar) cae a SELF_ONLY. Es una restricción de TikTok, no de la app.
- Las cuentas ya conectadas solo tienen video.upload: hay que quitarlas y volver a conectarlas para que pidan video.publish. En TikTok for Developers hay que activar Direct Post en Content Posting API y agregar el scope video.publish a la app.
- Gema lee la carpeta de pendientes (TIKTOK_PENDING_DIR o C:\Users\la_co\Desktop\REALS CANCIONES\videos para subir a eter) y puede proponer planes con {"archivo": "nombre.mp4"}.

## TikTok (auditoria) - 2026-10-07
- Pestana TikTok = formulario TikTokPublicar.jsx (cuenta, video, ajustes, consentimiento) con tarjeta de resultado; Gema oculta con SHOW_GEMA=false en TikTok.jsx.
- Cada cuenta lee su carpeta de videos desde tiktok_folders.json (open_id -> ruta).
- Scopes: sin video.upload (solo video.publish). Texto de aceptacion oficial en ingles + traduccion.

## TikTok · pestaña Borradores (oct 2026)
- Nueva pantalla /tiktok-borradores (frontend/src/pages/TikTokBorradores.jsx). Es la unica pestana TikTok del menu; la de publicacion directa (/tiktok, TikTok.jsx + TikTokPublicar.jsx) y Gema siguen en el codigo pero ocultas del menu (App.jsx, linea comentada).
- Envia el video como BORRADOR a la bandeja (inbox/video/init, video.upload). Al quedar cargado se mueve a <carpeta de la cuenta>/subidos (tiktok_publisher.py: _inbox_inner, _move_sent).
- Carpeta por cuenta: tiktok_folders.json (open_id -> ruta). Se cambia desde la pantalla (Examinar = /api/tiktok/pick-folder, Guardar = /api/tiktok/folders).
- "Iniciar sesion" = POST /api/tiktok/login-chrome: abre el OAuth de TikTok en Chrome. SCOPES ahora incluye video.upload.
- Endpoints nuevos: /api/tiktok/inbox/send, /api/tiktok/folders, /api/tiktok/pick-folder, /api/tiktok/login-chrome.
- Respaldos: *.bak_antes_borradores (tiktok_publisher.py, App.jsx, api.js).
- D:\tiktok-publisher (tkinter) es un organizador manual sin API de TikTok; no se modifico.

## TikTok: pantalla de análisis (2026-10-07)
- Menú TikTok -> /tiktok-analisis (TikTokHub.jsx): pestañas Resumen (TikTokAnalisis), Comparador (TikTokCompare) y Análisis de Claude (Evaluacion embedded con getTiktokEvaluation).
- Backend en tiktok_publisher.py: /api/tiktok/compare y /api/tiktok/evaluation. El publicador de TikTok queda manual; /tiktok-borradores y /tiktok siguen en el código pero ocultos del menú.
- Respaldo: frontend/src/App.jsx.bak_antes_tiktokanalisis
- Los datos son una foto diaria; las gráficas se llenan con los días.

## Banco de historias reutilizables (2026-10-08)
- .env: PAGE_3_STORY_POOL_DIR=<carpeta> (ÉTER K-Pop Mexicano). Los videos se leen EN SU CARPETA, sin copiar ni mover; tabla story_pool.
- Gema no elige ids: en el plan pone acciones {banco:true, media_id:0, pagina, content_type:'historia'} y check_and_enrich_plan sortea clips al azar sin repetir dentro del plan ni usar uno ya programado (media_id negativo = -pool_id).
- Al confirmar (apply-plan) se crea un registro nuevo en media_library por cada uso (file_hash 'banco:<id>:<rand>'); move_library_entry NO mueve archivos fuera de media/library.
- Respaldos: server.py.bak_antes_banco, .env.bak_antes_banco


## Historias programadas que no salieron (aviso "Publicar ahora") (2026-10-07)
- Facebook no programa historias: las sube la app (schedule_kind='local', local_scheduler_loop, cada minuto). Si la app estaba cerrada a la hora, antes se publicaban solas y tarde al volver; ahora NO.
- Tolerancia: STORY_LATE_GRACE_MINUTES en el .env (por defecto 15). due_local_stories() = las que se retrasaron poco (el scheduler las publica). overdue_local_stories() = las que pasaron la tolerancia (solo con archivo en ESTA PC).
- Endpoints: GET /api/stories/overdue (items + estado del lote) y POST /api/stories/overdue/publish (lote en segundo plano, pausa BULK_PUBLISH_DELAY_SECONDS entre historias; 409 si ya corre; 404 si no hay).
- Frontend: frontend/src/HistoriasVencidas.jsx, montado en App.jsx bajo el aviso de tokens (se ve en todas las páginas). Revisa cada 60 s (3 s mientras publica). "X" lo oculta hasta recargar.
- Las que fallan quedan como 'fallido' en Biblioteca (comportamiento normal de run_library_publish).
- El estado del lote vive en memoria: se pierde al reiniciar el servidor (las pendientes siguen en la base y vuelven a avisar).
- Respaldos: server.py.bak_antes_vencidas, App.jsx.bak_antes_vencidas, api.js.bak_antes_vencidas
- Descartar (2026-10-07): POST /api/stories/overdue/discard. Clip del banco (file_hash 'banco:...') -> se borra su registro de uso (el clip original sigue en el banco); video normal -> vuelve a 'pendiente' y a su carpeta 'pendientes'. 409 si hay un lote publicando. Botón "Descartar" con confirmación en HistoriasVencidas.jsx. Respaldos: *.bak_antes_descartar (server.py, api.js, HistoriasVencidas.jsx).
