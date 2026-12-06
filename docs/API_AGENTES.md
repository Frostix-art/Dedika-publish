# API de agentes de Dedika (v1)

> Generado desde `app/agentes_api.json` con `python docs/generar_api_agentes.py`. No lo edites a mano: cambia el JSON y vuelve a generarlo.
> La misma documentación está en la pestaña **Documentación** de la pantalla Agentes y, en JSON, en `GET /api/agente/v1/docs`.

Con esta API un agente de IA trabaja dentro de una cuenta de Dedika con una llave propia. Esta guía lista cada ruta que existe HOY; lo que dice «próximamente» todavía no está en el servidor y no debe intentarse.

**Dirección base:** `https://dedika-app.up.railway.app/api/agente/v1`

## Cómo empezar

- 1. La persona crea el agente en Dedika (menú Agentes) y copia la llave: empieza con dk_ag_ y se muestra UNA sola vez.
- 2. Llama GET /ping con la llave: si responde 200 {"ok": true}, la ruta y la llave funcionan.
- 3. Llama GET /yo: devuelve todo lo que ese agente puede hacer (puede_hacer), sus grupos y las reglas por red que fijó la persona. Léelo primero.
- 4. Usa solo las rutas que aparezcan en puede_hacer. Lo que no aparezca no está permitido para esa llave.

Probar la conexión:

```
curl -H "Authorization: Bearer dk_ag_TU_LLAVE" https://dedika-app.up.railway.app/api/agente/v1/ping
```

## Autenticación

```
Authorization: Bearer dk_ag_XXXXXXXX
```

- No se usa cookie ni Origin: solo el encabezado Authorization.
- La ruta debe llevar el prefijo completo /api/agente/v1/. /api/agente (sin v1) y /api/agentes (con s, es la gestión de llaves con sesión web) NO son esta API y responden 401 «No has iniciado sesion.» aunque lleves la llave.
- La llave deja de servir si se revoca, se pausa el agente, vence, o si la cuenta de su dueño se bloquea.
- Si rotas la llave desde la pantalla, la anterior muere al instante.

## Resumen de rutas

| Método | Ruta | Permiso | Para qué |
|---|---|---|---|
| GET | `/api/agente/v1` | sin llave | Índice |
| GET | `/api/agente/v1/ping` | — | Comprobar conexión |
| GET | `/api/agente/v1/docs` | — | Esta documentación en JSON |
| GET | `/api/agente/v1/yo` | — | Quién soy y qué puedo hacer |
| GET | `/api/agente/v1/grupos/{grupo_id}/publicaciones` | `leer` | Ver publicaciones de un grupo |
| GET | `/api/agente/v1/grupos/{grupo_id}/publicaciones/{red}/{post_id}/estado` | `leer` | Estado real de una publicación |
| GET | `/api/agente/v1/grupos/{grupo_id}/videos/{red}` | `leer` | Videos del canal o la página |
| POST | `/api/agente/v1/grupos/{grupo_id}/publicaciones` | `crear` | Crear o programar una publicación |
| PATCH | `/api/agente/v1/grupos/{grupo_id}/publicaciones/{red}/{post_id}` | `mover` | Mover una publicación de fecha |
| GET | `/api/agente/v1/grupos/{grupo_id}/estadisticas` | `estadisticas` | Ver las estadísticas de un grupo |
| GET | `/api/agente/v1/flujos` | `flujos` | Ver mis flujos |
| POST | `/api/agente/v1/flujos` | `flujos` | Crear un flujo |
| PATCH | `/api/agente/v1/flujos/{flujo_id}` | `flujos` | Cambiar un flujo |
| POST | `/api/agente/v1/flujos/{flujo_id}/pausar` | `flujos` | Pausar un flujo |
| POST | `/api/agente/v1/flujos/{flujo_id}/activar` | `flujos` | Activar un flujo |
| DELETE | `/api/agente/v1/flujos/{flujo_id}` | `flujos` | Borrar un flujo |
| GET | `/api/agente/v1/skills` | — | Ver las skills |
| GET | `/api/agente/v1/skills/{skill_id}` | — | Leer una skill |
| GET | `/api/agente/v1/facebook/app` | `conectar` | Ver la app de Meta registrada |
| PUT | `/api/agente/v1/facebook/app` | `conectar` | Registrar la app de Meta de la persona |
| GET | `/api/agente/v1/grupos/{grupo_id}/facebook` | `conectar` | Ver la página conectada de un grupo |
| POST | `/api/agente/v1/grupos/{grupo_id}/facebook` | `conectar` | Conectar una página a un grupo |

## Conexión

### GET `/api/agente/v1`

**Índice.** Dice dónde empezar. No necesita llave.

- Llave: no

Responde:

```
{"api": "dedika-agentes", "version": "v1", "empieza_aqui": ["GET /api/agente/v1/ping", "GET /api/agente/v1/yo", "GET /api/agente/v1/docs"]}
```

### GET `/api/agente/v1/ping`

**Comprobar conexión.** Verifica en una sola llamada que la ruta y la llave funcionan. Sirve cualquier llave válida.

- Llave: sí

Responde:

```
{"ok": true, "version": "v1", "agente": {"id": "...", "nombre": "Mi agente"}, "hora": "2026-12-02T10:00:00+00:00"}
```

### GET `/api/agente/v1/docs`

**Esta documentación en JSON.** Devuelve este mismo catálogo (rutas, permisos, cuerpos y errores) para que el agente lo lea solo.

- Llave: sí

Responde:

```
El catálogo completo de la API.
```

### GET `/api/agente/v1/yo`

**Quién soy y qué puedo hacer.** Lo primero que debe leer el agente: sus permisos, sus grupos, las reglas por red que fijó la persona y, por cada habilidad, sus rutas y límites.

- Llave: sí

Responde:

```
{"empieza_aqui": "...", "puede_hacer": [{"id": "flujos", "acciones": [...], "limites": {...}, "forma": {...}}], "agente": {"id", "nombre", "vence"}, "permisos": [{"id", "disponible"}], "reglas": {"youtube": {...}, "tiktok": {...}}, "grupos": [{"id", "nombre", "redes"}]}
```

- Si un permiso trae disponible: false, la llave lo puede tener pero la acción aún no existe en la API.

## Publicaciones

### GET `/api/agente/v1/grupos/{grupo_id}/publicaciones`

**Ver publicaciones de un grupo.** Publicaciones del grupo en Facebook, YouTube, TikTok e Instagram (programadas, en curso, publicadas o con error), de la más reciente a la más antigua, con el id del video y el enlace cuando existen. Filtros: ?red=, ?limite= (1 a 100, por defecto 30) y ?desde=. Solo lectura.

- Llave: sí · Permiso: `leer`

Responde:

```
{"publicaciones": [{"red": "youtube", "id": "...", "archivo": "video.mp4", "archivo_id": "...", "titulo": "...", "programada_para": "...", "estado": "publicado", "mensaje": "...", "video_id": "...", "url": "https://youtu.be/...", "publish_id": null}], "siguiente": 30}
```

- El grupo debe estar entre los grupos de la llave; si no, 403.
- `estado` es lo que anotó la app. Para lo que dice la red usa la ruta de estado.
- TikTok solo aparece desde que existe este registro y se borra al desconectar la cuenta.

### GET `/api/agente/v1/grupos/{grupo_id}/publicaciones/{red}/{post_id}/estado`

**Estado real de una publicación.** Pregunta a Facebook, YouTube o TikTok cómo está ese video ahora (Instagram: el resultado que anotó Dedika al publicar). red y post_id salen de la lista de publicaciones.

- Llave: sí · Permiso: `leer`

Responde:

```
{"red": "youtube", "id": "...", "estado_app": "publicado", "estado_real": "publicado", "en_red": {"video_id": "...", "url": "...", "privacidad": "public", "vistas": 12}}
```

- estado_real: publicado, programado, procesando, fallido, no_existe, sin_subir o desconocido.
- TikTok entrega el id del video solo si es público y ya pasó su revisión; no da enlace ni cifras con los permisos actuales.
- Solo lectura: no cambia nada en la red.
- En TikTok, post_id puede ser el id de la lista o el publish_id que devolvió la publicación (también las anteriores al registro, si TikTok aún las reconoce).

### GET `/api/agente/v1/grupos/{grupo_id}/videos/{red}`

**Videos del canal o la página.** Lista lo que hay en el canal de YouTube o en la página de Facebook, haya salido o no de Dedika. red: youtube o facebook. Pide además publicar_<red>.

- Llave: sí · Permiso: `leer`

Responde:

```
{"red": "youtube", "videos": [{"video_id": "...", "url": "...", "estado_real": "publicado", "titulo": "..."}], "siguiente": "..."}
```

- Para la página siguiente manda ?cursor= con el valor de `siguiente`; null significa que no hay más.
- En Facebook, ?tipo=reels (por defecto) o ?tipo=videos.
- TikTok todavía no se puede listar: falta el permiso video.list.

### POST `/api/agente/v1/grupos/{grupo_id}/publicaciones`

**Crear o programar una publicación.** Publica YA (o programa con `cuando`, solo Facebook y YouTube) un video del Drive del grupo en Facebook, YouTube, TikTok y/o Instagram (TikTok e Instagram solo salen ya). Cada red pide además su permiso (publicar_facebook, publicar_youtube, publicar_tiktok, publicar_instagram) y se rige por las reglas y el tope diario que fijó la persona en la llave.

- Llave: sí · Permiso: `crear`

Cuerpo (JSON):

- `archivo_id`: Id del video dentro de DEDIKA APP en el Drive del grupo. (obligatorio)
- `cuando`: Hora futura en ISO 8601 (ej. 2026-12-05T18:30; sin zona es la hora local de la app), a 2 minutos o más. Opcional: sin ella sale ya. Pide además el permiso programar.
- `facebook`: {descripcion}. Opcional: solo si la llave puede publicar en Facebook.
- `youtube`: {titulo, descripcion, tags, miniatura_id}. miniatura_id: id de una imagen JPG o PNG de hasta 2 MB dentro de DEDIKA APP. Opcional: solo si la llave puede publicar en YouTube. La privacidad no se elige aquí: la fijó la persona.
- `instagram`: {descripcion}. Opcional: solo si la llave puede publicar en Instagram. Sube el video como Reel de la cuenta de Instagram vinculada a la página de Facebook del grupo. Solo sale YA (con `cuando` da 400).
- `tiktok`: {descripcion, portada_segundo}. portada_segundo: momento del video que sale de portada. Opcional: solo si la llave puede publicar en TikTok. Privacidad, comentarios, dúo y stitch no se eligen aquí: los fijó la persona al crear la llave. Solo sale YA (con `cuando` da 400).

Ejemplo:

```json
{"archivo_id": "1AbC...", "youtube": {"titulo": "Mi video", "descripcion": "Texto", "tags": ["dedika"]}, "facebook": {"descripcion": "Texto"}}
```

Responde:

```
{"archivo": "video.mp4", "resultado": {"youtube": {"ok": true, "id": "...", "mensaje": "Enviando ahora..."}, "facebook": {"ok": false, "error": "..."}}}
```

- Miniatura: solo YouTube acepta imagen propia. Se manda cuando YouTube termina de procesar el video (unos minutos): el mensaje dice "Miniatura enviada" al terminar. Si YouTube la rechaza, el video se publica igual y el mensaje de la publicación lo dice. En TikTok solo se elige un momento del video; los Reels de Facebook no permiten elegir portada.
- Manda al menos una red. Una red que falla no frena a la otra: cada una trae su propio ok o error.
- 201 si al menos una red se envió; 409 si ninguna se pudo enviar. 403 si la llave no puede publicar en una red pedida.
- El tope diario por red (max_por_dia) lo fijó la persona; al llegar a él, esa red responde con error hasta el día siguiente (hora local de la app). Una publicación programada cuenta en el día de su hora, no en el que se creó.
- Con `cuando` el video se sube de inmediato y queda programado en Facebook o YouTube; desde entonces se cambia o cancela alli, no por la API. Excepcion: YouTube privado o no listado, y Facebook a menos de 11 minutos o mas de 29 dias, se quedan en la app y salen a su hora. 403 si falta el permiso programar; 400 si la fecha no es válida o ya pasó (o está a menos de 2 minutos).
- TikTok sale por el sistema oficial (Direct Post) de la cuenta de TikTok que la persona conectó en el grupo, con la privacidad, comentarios, dúo y stitch que fijó al crear la llave. Sale directo, sin pedir aprobación por video. Sin TikTok conectado en el grupo: error en esa red. Programar en TikTok todavía no existe: con `cuando` da 400.
- El video pasa solo a YA PUBLICADOS cuando ya salió en todas las redes de video que usa el grupo; mientras falte alguna, se queda en DEDIKA APP.
- Instagram: el grupo debe tener el Instagram agregado (usa el token de la página de Facebook, con instagram_content_publish). El Reel tarda unos minutos en procesarse; el enlace llega en `url` cuando sale. Si se corta al final queda `sin_confirmar`: revisa Instagram antes de volver a publicar. Instagram no mueve el video a YA PUBLICADOS.
- Revisa el estado de lo enviado con GET /api/agente/v1/grupos/{grupo_id}/publicaciones.
- En TikTok, `id` es un id propio de Dedika (sirve en .../publicaciones/tiktok/{id}/estado) y `publish_id` es el de TikTok. Dedika le pregunta a TikTok cada 2 minutos la primera hora (luego cada ~16 minutos, hasta 3 dias) y guarda el estado solo cuando TikTok avisa que ya salio o fallo.

### PATCH `/api/agente/v1/grupos/{grupo_id}/publicaciones/{red}/{post_id}`

**Mover una publicación de fecha.** Cambia la fecha de una publicación programada (o vencida) de Facebook o YouTube. Hace falta el permiso mover y poder publicar en esa red.

- Llave: sí · Permiso: `mover`

Cuerpo (JSON):

- `cuando`: Nueva hora en ISO 8601 (ej. 2026-12-05T18:30; sin zona es la hora local de la app), a 2 minutos o más. (obligatorio)

Ejemplo:

```json
{"cuando": "2026-12-05T18:30"}
```

Responde:

```
{"ok": true, "red": "youtube", "id": "...", "programada_para": "2026-12-05T18:30:00", "mensaje": "Movida a 2026-12-05 18:30."}
```

- {red} es facebook o youtube; {post_id} sale de la respuesta al programar o de GET /api/agente/v1/grupos/{grupo_id}/publicaciones.
- Lo que ya quedo programado en Facebook o YouTube da 409: se cambia alli. Solo mueve las programadas (en la app) o vencidas que aún no salen (una vencida vuelve a quedar programada); si ya salió, se canceló o está subiendo: 409.
- 403 si la llave no tiene mover o no puede publicar en esa red; 404 si la publicación no es de ese grupo; 400 si la fecha no es válida, ya pasó o está a menos de 2 minutos.
- El tope diario (max_por_dia) cuenta por el día nuevo; la publicación que se mueve no cuenta contra sí misma.

### GET `/api/agente/v1/grupos/{grupo_id}/estadisticas`

**Ver las estadísticas de un grupo.** Seguidores, alcance, crecimiento, mejor video y lanzamientos programados de un grupo de la llave. Solo lectura.

- Llave: sí · Permiso: `estadisticas`

Responde:

```
{"grupo": {"id": "...", "nombre": "..."}, "redes": [{"red": "facebook", "seguidores": 1200, "alcance": 340, "estado": "ok"}], "serie": [{"dia": "2026-12-01", "seguidores": 1190}], "proxima": {"titulo": "...", "red": "youtube", "cuando": "..."}, "ultima": null, "mejor": null, "avisos": [], "nota": "..."}
```

- Muestra lo que la app ya guardó: las redes se leen una sola vez al día, así que llamar muchas veces no gasta cuota de las redes ni trae datos más nuevos.
- Un valor null es que la red no lo entregó (nunca un cero inventado). estado: ok, sin_dato (conectada pero aún sin lectura) o reconectar (la persona debe reconectar esa red).
- El grupo debe estar entre los grupos de la llave; si no, 403. Sin el permiso estadisticas, 403.

## Conectar cuentas y skills

### GET `/api/agente/v1/skills`

**Ver las skills.** Guías paso a paso que el agente puede leer.

- Llave: sí

Responde:

```
{"skills": [{"id": "conectar-facebook", "titulo": "...", "permiso": "conectar", "puedes_usarla": true}]}
```

### GET `/api/agente/v1/skills/{skill_id}`

**Leer una skill.** El texto completo de una skill (Markdown).

- Llave: sí

Responde:

```
{"id": "conectar-facebook", "titulo": "...", "permiso": "conectar", "texto": "..."}
```

### GET `/api/agente/v1/facebook/app`

**Ver la app de Meta registrada.** Dice si la persona ya registró su app y qué datos poner en developers.facebook.com.

- Llave: sí · Permiso: `conectar`

Responde:

```
{"registrada": false, "app_id": null, "nombre": null, "datos_para_meta": {"dominio", "redirect_uri", "privacidad_url", "terminos_url", "borrado_datos_url", "permisos"}}
```

### PUT `/api/agente/v1/facebook/app`

**Registrar la app de Meta de la persona.** Comprueba el par con Facebook y lo guarda cifrado. Desde entonces «Conectar con Facebook» usa esa app.

- Llave: sí · Permiso: `conectar`

Cuerpo (JSON):

- `app_id`: Identificador de la app. (obligatorio)
- `app_secret`: Clave secreta de la app. (obligatorio) Nunca se devuelve.
- `reemplazar`: true para cambiar una app ya registrada por otra. Confirmalo antes con la persona. (opcional)

Responde:

```
{"registrada": true, "app_id": "...", "nombre": "...", "datos_para_meta": {...}}
```

- 409 si ya hay registrada OTRA app y no mandas reemplazar: true. Al reemplazar, la respuesta trae app_anterior, paginas_conectadas y un aviso.
- La app es de la persona: vale para todos sus grupos.

### GET `/api/agente/v1/grupos/{grupo_id}/facebook`

**Ver la página conectada de un grupo.** Qué página (e Instagram) tiene el grupo. Nunca devuelve tokens.

- Llave: sí · Permiso: `conectar`

Responde:

```
{"conectado": true, "pagina_id": "...", "nombre": "...", "estado": "conectado", "instagram": null}
```

### POST `/api/agente/v1/grupos/{grupo_id}/facebook`

**Conectar una página a un grupo.** Guarda cifrado el token de la página, con las mismas comprobaciones que la pantalla.

- Llave: sí · Permiso: `conectar`

Cuerpo (JSON):

- `pagina_id`: ID de la página. (obligatorio)
- `token`: Token de la PÁGINA, sin vencimiento. (obligatorio)
- `nombre`: Nombre para mostrar. Opcional.
- `instagram`: true para agregar el Instagram vinculado. Opcional.

Responde:

```
{"conectado": true, "pagina_id": "...", "nombre": "...", "vencimiento": "no_vence", "instagram": {"estado", "usuario", "agregado", "aviso"}}
```

- El grupo debe usar Facebook (409 si no).
- 409 si el grupo ya tiene otra página, o si la página ya está en otro grupo o en otro usuario.
- Si el token es de la app registrada, se rechaza cuando vence. Si no, responde vencimiento: sin_comprobar.

## Flujos

### GET `/api/agente/v1/flujos`

**Ver mis flujos.** Lista los flujos del agente y cuántos más puede crear según el plan.

- Llave: sí · Permiso: `flujos`

Responde:

```
{"flujos": [{"id", "nombre", "activo", "horarios", "carpeta", "estilo", "redes", "dias", "toma", "adaptar", "mover", "creado", "actualizado"}], "cupo": {"plan", "max", "creados", "restantes"}}
```

### POST `/api/agente/v1/flujos`

**Crear un flujo.** Crea un flujo: qué hace el agente cada día (a qué hora, de qué carpeta de Drive toma el video, cómo se escribe la descripción y a qué redes va).

- Llave: sí · Permiso: `flujos`

Cuerpo (JSON):

- `nombre`: Texto de hasta 40 letras. No puede repetirse en tu agente. (obligatorio)
- `horarios`: Lista de 1 a 6 horas «HH:MM» (24 horas), sin repetir. Cada horario publica 1 video por red. No puede superar el máximo diario por red que fijó la persona. (obligatorio)
- `carpeta`: {grupo_id, id, ruta}: uno de tus grupos, el id de la carpeta de Drive de ese grupo y un texto para mostrar. (obligatorio)
- `redes`: Lista con las redes que tu llave puede publicar (permisos publicar_facebook, publicar_youtube, publicar_tiktok). (obligatorio)
- `estilo`: Opcional: {fuente: dedika|propia, tono, idioma, longitud, hashtags, emojis: true|false, extra: hasta 300 letras}. Las opciones válidas de tono, idioma, longitud y hashtags vienen en puede_hacer de /yo.
- `dias`: Opcional: lista con al menos uno de lun, mar, mie, jue, vie, sab, dom. Por defecto, todos.
- `toma`: Opcional: antiguo (por defecto), reciente, aleatorio o nombre.
- `adaptar`: Opcional: true (por defecto) escribe una descripción distinta por red; false usa la misma.
- `mover`: Opcional: {activo: true|false}. Con activo true (por defecto), al publicar mueve el video a YA PUBLICADOS; siempre esa carpeta, no se elige otra.

Ejemplo:

```json
{"nombre": "Diario", "horarios": ["09:00", "18:00"], "carpeta": {"grupo_id": "GRUPO_ID", "id": "CARPETA_ID", "ruta": "DEDIKA APP / Videos"}, "redes": ["youtube"]}
```

Responde:

```
201 {"flujo": {...}, "cupo": {...}}
```

- Si ya llegaste al tope de flujos de tu plan, responde 403.
- Los flujos se guardan, se pausan y se borran. Los activos se ejecutan solos a su hora (hora local de la app); sin video nuevo, ese horario se salta.

### PATCH `/api/agente/v1/flujos/{flujo_id}`

**Cambiar un flujo.** Cambia cualquiera de los campos de crear. Lo que no mandes se conserva.

- Llave: sí · Permiso: `flujos`

Cuerpo (JSON):

- `cualquiera`: Los mismos campos de «Crear un flujo», todos opcionales.

Responde:

```
{"flujo": {...}, "cupo": {...}}
```

### POST `/api/agente/v1/flujos/{flujo_id}/pausar`

**Pausar un flujo.** Lo pausa sin borrarlo.

- Llave: sí · Permiso: `flujos`

Responde:

```
{"flujo": {... "activo": false}, "cupo": {...}}
```

### POST `/api/agente/v1/flujos/{flujo_id}/activar`

**Activar un flujo.** Vuelve a activar un flujo pausado.

- Llave: sí · Permiso: `flujos`

Responde:

```
{"flujo": {... "activo": true}, "cupo": {...}}
```

### DELETE `/api/agente/v1/flujos/{flujo_id}`

**Borrar un flujo.** Lo borra para siempre y libera un lugar del cupo.

- Llave: sí · Permiso: `flujos`

Responde:

```
{"borrado": "FLUJO_ID", "cupo": {...}}
```

## Errores

Todos los errores son JSON: {"error": "texto en español"}.

- **400**: Datos inválidos. El cuerpo {"error": "..."} dice qué corregir.
- **401**: Falta la llave, es incorrecta, está vencida, revocada o pausada.
- **403**: La llave no tiene el permiso o el grupo de esa ruta, o ya llegaste al tope de tu plan.
- **404**: Esa ruta o ese recurso no existe (o es de otro agente).
- **429**: Demasiadas llamadas o demasiados intentos con llaves malas. Espera.

## Límites

- 120 llamadas por minuto por llave (si pasas, 429).
- 20 llaves incorrectas por IP en 15 minutos (después, 429 para esa IP).
- Cada llamada queda en el registro de actividad del agente (visible para la persona).

## Próximamente

Estas acciones todavía no existen en la API:

- `publicar_tiktok`: Programar en TikTok desde esta API (hoy con `cuando` da 400)
- `publicar_instagram`: Programar en Instagram desde esta API (hoy con `cuando` da 400)
- `leer`: Listar todos los videos de TikTok y ver sus cifras (faltan video.list y user.info.stats)
