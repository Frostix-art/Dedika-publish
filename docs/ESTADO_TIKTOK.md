# Estado de la integracion oficial con TikTok (traspaso entre sesiones)

Ultima actualizacion: 2026-10-26 (madrugada). Sin secretos en este archivo: client key / client secret se ven en el portal de TikTok.

## Hecho

- Organizacion "Dedika Studio" creada en TikTok for Developers (gratis, solo nombre; el nombre no se puede cambiar).
- App "Dedika Studio" creada (estado Draft, tipo Organization / Other). URL del portal: developers.tiktok.com/app/7700811287638591508
- Paginas publicas en la app (commit 56801f9): `/terminos` y `/privacidad` (app/legal.py). Contacto opcional con la variable `CONTACTO_EMAIL` en Railway.
- Verificacion de URL por "URL prefix" de `https://dedika-app.up.railway.app/` -> VERIFICADA. El archivo de firma esta en `app/verificacion/tiktokxRSGQ....txt` y lo sirve la ruta de `app/legal.py` (commit cf74df0). NO borrar ese archivo.
- Icono 1024x1024 generado desde `src/assets/logo-dedika-original.png` -> `C:\Users\la_co\Desktop\dedika-icon-1024.png`.
- En el formulario (SIN GUARDAR, ver abajo) se llenaron: icono, categoria Business, descripcion, Terms URL, Privacy URL, plataforma Web, Web URL.
- Productos agregados: Login Kit y Content Posting API. Scopes automaticos: `user.info.basic` y `video.upload` (borrador en TikTok).

## /publicador (fase 1, hecho, commit 46bb84e)

- `https://dedika-app.up.railway.app/publicador` = la misma interfaz en modo demo (usuario "Usuario Demo", sin login). Reutiliza el demo en memoria que ya existia (`usuario.demo`, archivos `src/*Demo.js`): grupos, Drive, Facebook, Instagram, YouTube, TikTok, calendario, estadisticas y Gemini son de mentira y se pierden al recargar.
- Candado en `src/App.jsx`: en esa ruta `window.fetch` rechaza cualquier llamada a `/api/*`, aunque la persona tenga sesion real abierta. Nada real se crea, publica ni borra desde ahi. Tiene `noindex` y un aviso fijo "Modo demo".
- Para publicar cambios del frontend: `npm run build` y commitear `static_dist` (esta versionado).
- LIMITE: TikTok exige ver el login oficial (Login Kit) y la subida reales, en Sandbox. El demo 100% falso NO basta para el video de revision.

## Fase 2 (pendiente): TikTok real solo en Sandbox dentro de /publicador

Plan acordado/propuesto: en /publicador todo sigue en memoria EXCEPTO TikTok, que usara Login Kit + Content Posting API reales con las credenciales de la pestana **Sandbox** del portal (solo cuentas de prueba agregadas como target users; sube como borrador, nada publico). Requiere: rutas `/api/tiktok/oauth/*` sin sesion (estado en cookie firmada, tokens en memoria o cifrados), excepcion en el candado de fetch solo para esas rutas, credenciales Sandbox como variables en Railway (client key/secret, NUNCA en el repo), Redirect URI de Sandbox y target user en el portal.

## Pendiente / bloqueos

1. BORRADOR GUARDADO (26 oct, ~00:51) con un video PROVISIONAL (`dedika-demo-provisional.mp4`, 5 s con el logo, en el Escritorio) solo para que TikTok permita guardar. NO ENVIAR A REVISION con ese video: hay que reemplazarlo por el demo real (mp4/mov, hasta 50 MB) antes de pulsar "Submit for review". Tambien quedo guardado el texto de descripcion de uso y el Redirect URI de Login Kit `https://dedika-app.up.railway.app/api/tiktok/oauth/callback` (esa ruta aun NO existe en el codigo; hay que implementarla con ese mismo nombre o cambiarlo en el portal).
2. La app hoy conecta TikTok por BulkPublish (key de terceros, app/tiktok.py y app/tiktok_publicar.py). NO existe login OAuth oficial con TikTok. Para tener algo que mostrar en el video demo hay que construir:
   - Login Kit: ruta de inicio y callback (propuesta: `https://dedika-app.up.railway.app/api/tiktok/oauth/callback`, mismo patron que YouTube) y guardar tokens cifrados.
   - Content Posting API (subida como borrador con `video.upload`; publicacion directa requiere `video.publish` + auditoria de TikTok).
   - Redirect URI de Login Kit (Web) en el portal.
3. Mientras la app no este aprobada, TikTok pide usar el entorno Sandbox para el video demo.
4. Decidir correo publico de contacto y ponerlo en `CONTACTO_EMAIL` (Railway) para /terminos y /privacidad.

## Otro pendiente (sesion anterior): fallo de ffmpeg en Railway

- Commit 834ee77 ya muestra el codigo de salida y el error real de ffmpeg. Falta que el usuario reintente publicar un video y pase el mensaje (-9/137 = memoria; "No space left" = disco; otro = formato).
- Idea pendiente: "mejor video de cada plataforma" para la barra.

## Fase 2 (CODIGO HECHO, falta configurar Sandbox) - 26 oct

- Backend: `app/tiktok_oficial.py` (Login Kit + Content Posting API, solo Sandbox, solo borrador `video.upload`). Rutas publicas `/api/tiktok/oauth/{iniciar,callback,estado,subir,desconectar}` (agregadas a `PUBLICAS` en `app/auth.py` porque /publicador no tiene login). Tokens solo en memoria del servidor; el navegador recibe una cookie aleatoria. Sin credenciales responde "no configurado".
- Frontend: `src/components/TiktokSandbox.jsx` (boton flotante "TikTok oficial (Sandbox)" en /publicador). El candado de `src/App.jsx` ahora deja pasar SOLO `/api/tiktok/oauth/*`; el resto de /api sigue bloqueado.
- Pruebas: `tests/test_tiktok_oficial.py` (8, TikTok simulado, pasan).
- Prueba ya EXISTENTE que falla en main (no es de la fase 2): `test_tiktok_publicar.test_video_mas_pesado_que_el_maximo_no_cancela_el_plan` (hay una llamada a /api/quotas/usage que el test no espera).
- NO PROBADO contra TikTok real: faltan credenciales Sandbox.

### Falta (lo hace el usuario / siguiente sesion)
1. Portal TikTok -> app -> pestana Sandbox: copiar client key/secret, agregar la cuenta de prueba como target user, y poner el Redirect URI de Login Kit `https://dedika-app.up.railway.app/api/tiktok/oauth/callback`.
2. Railway: variables `TIKTOK_SANDBOX_CLIENT_KEY` y `TIKTOK_SANDBOX_CLIENT_SECRET` (nunca en el repo).
3. Probar en /publicador: Conectar con TikTok -> subir un video -> verlo como borrador en la app de TikTok. Corregir lo que TikTok rechace.
4. Grabar el video demo real (mp4/mov, hasta 50 MB), reemplazar el provisional en el portal y recien entonces "Submit for review".
## Avance 26 oct (sesion 3): Sandbox configurado

- Sandbox "Dedika Sandbox": target user charlasimposibles1 agregado y "Apply changes" guardado.
- Railway (servicio publisher): variables TIKTOK_SANDBOX_CLIENT_KEY y TIKTOK_SANDBOX_CLIENT_SECRET creadas, redeploy hecho. /api/tiktok/oauth/estado responde configurado=true.
- /publicador -> "Conectar con TikTok" ya redirige al login oficial de TikTok con la client key del Sandbox (flujo OAuth arranca bien).
- SIGUE: el usuario inicia sesion con charlasimposibles1 y autoriza; luego probar "Subir como borrador" y verlo en la app de TikTok. Despues grabar el video demo real, reemplazar el provisional y recien entonces "Submit for review".
- RECOMENDADO: regenerar el client secret del Sandbox al terminar (se vio en una captura de pantalla de la sesion).
- Pendientes: CONTACTO_EMAIL en Railway y error de ffmpeg (reintentar publicar un video y pasar el mensaje).

## Avance 26 oct (sesion 4): pantalla "Publicar" en /publicador

- Nueva pagina `src/pages/Publicar.jsx` y boton "Publicar" en el menu (solo cuando `usuario.demo`, o sea solo en /publicador). Es un publicador manual: arriba grupo + interruptores de TikTok / Facebook / YouTube; izquierda tira deslizable con los videos del Drive del grupo (excluye YA PUBLICADOS) y boton "Subir video de mi equipo"; derecha descripcion, quien puede verlo (publico / solo amigos / privado, sin valor por defecto en TikTok), portada y ajustes de TikTok (comentarios, duo, stitch, contenido comercial / de marca); abajo selector Publicar ahora / Programar (dia y hora) y aviso de aceptacion de terminos (/terminos, /privacidad, confirmacion de musica de TikTok y politica de contenido de marca).
- Modo prueba: NADA se guarda en la base de datos. Programar solo muestra un aviso. Publicar: TikTok sube un borrador REAL al Sandbox solo si el video es de este equipo y la cuenta esta conectada; Facebook y YouTube se simulan. Los videos del Drive de ejemplo no tienen archivo real.
- En el demo las cuentas de TikTok de los grupos de ejemplo arrancan DESCONECTADAS; el interruptor de TikTok depende del login oficial (Sandbox) via `/api/tiktok/oauth/estado`, con enlace "Conectar".
- PENDIENTE: usar las cuentas REALES del usuario en el demo (requiere decidir como exponerlas sin login: lo seguro es una ruta de solo lectura que exija sesion real); llevar "Publicar" a la pagina principal (necesita backend: guardar programacion, publicar real en Facebook/YouTube, TikTok con direct post tras la auditoria); "mejor video de cada plataforma" para la barra; ffmpeg y CONTACTO_EMAIL.

- Sesion 4 (cont.): Publicar ya usa las cuentas REALES en solo lectura. El candado de /publicador (src/App.jsx, `LECTURAS_REALES`) deja pasar solo GET a /api/grupos, /api/facebook/cuentas, /api/youtube/cuentas y /api/drive/cuentas/<id>/carpeta; el servidor sigue exigiendo sesion real (sin sesion = 401 y se queda el ejemplo). Interruptor "Usar mis cuentas reales (solo lectura)" en Publicar. TikTok sigue viniendo del login oficial Sandbox (desconectado hasta conectar). Publicar/Programar siguen en prueba: no escriben en redes ni en la base. Commit 0cf5246.

## 2026-10-26 (commit 04b90dd)
- Publicar muestra miniaturas de los videos del Drive (thumbnailLink en app/drive.py).
- Candado de /publicador tambien en servidor (app/auth.py, por Referer): solo lectura, excepto /api/tiktok/oauth/*.
- Publicar aparece en el menu con sesion real en /publicador.
- Pendiente: probar Conectar TikTok + subir borrador en Sandbox; ffmpeg; CONTACTO_EMAIL; regenerar client secret del Sandbox; borrar %TEMP%\tk_key.txt y tk_secret.txt; demo real y Submit for review; test viejo que falla (test_video_mas_pesado...).


## 2026-10-26 (rediseno de Publicar)
- Publicar rediseñado segun referencia del usuario: selector de grupo + redes (TikTok, Facebook, YouTube) arriba; video en cuadricula 2 columnas; modalidad (Publicar ahora/Programar) y boton Publicar debajo de los videos; detalles a la derecha.
- Boton generico 'Publicar'. Solo TikTok publica de verdad (borrador en Sandbox); Facebook y YouTube se simulan.


## 2026-10-26 (recarga y boton Conectar)
- Al recargar, la app se queda en la vista actual (sessionStorage 'dk_vista:<ruta>' en Inicio.jsx; solo vistas sin contexto: home, grupos, calendario, estadisticas, drive, gemini, ajustes y publicar en /publicador).
- Publicar: el boton Conectar de TikTok va en su propia fila (ya no se empalma).


## 2026-10-26 (sin letreros de demo)
- Quitados el aviso fijo 'Modo demo', los textos de modo prueba/simulado en Publicar y la frase 'Nada se publica' del panel TikTok. Facebook y YouTube siguen sin publicar nada (resultado 'Listo.'); el candado de solo lectura sigue igual.


## 2026-10-26 (sin interruptor ni panel flotante)
- Quitados el interruptor 'Usar mis cuentas reales' (con sesion se usan siempre) y el panel flotante 'TikTok oficial - Sandbox' (App.jsx ya no lo monta; el componente TiktokSandbox.jsx sigue en el repo). Conectar y subir se hacen desde Publicar. Ya no hay boton Desconectar en pantalla.


- 2026-10-26: Login oficial TikTok ahora envia disable_auto_auth=1 para mostrar siempre la pantalla de permisos al pulsar Conectar (necesario para grabar el video demo). Pruebas no ejecutadas (Flask no instalado en el Python local); solo py_compile OK.

- 2026-10-26: Publicar: titulo 'Seleccionar video de Drive' y cuadricula de 3 videos por fila.

- 2026-10-26: Publicar: boton 'Desconectar' en la tarjeta de TikTok (POST /api/tiktok/oauth/desconectar, revoca el token en TikTok si la sesion sigue en memoria del servidor).

- 2026-10-26: Publicar: videos del Drive ya se envian a TikTok como borrador. Nuevo POST /api/tiktok/oauth/subir-drive (exige sesion real y grupo propio; baja el video con tiktok_publicar._bajar a un temporal y lo sube por partes con _enviar, refactor de subir). Con grupos de ejemplo sigue simulado. Pruebas no ejecutadas (Flask no instalado en el Python local); solo py_compile y build OK.

- 2026-10-26: CONTACTO_EMAIL ya esta configurada en Railway (confirmado por el usuario). Error de ffmpeg: resuelto segun el usuario. Pendientes: regenerar client secret del Sandbox, probar Conectar/Desconectar y subir-drive, grabar demo real, reemplazar video provisional y enviar a revision.

- 2026-10-26: /publicador respeta el tema claro/oscuro elegido en el navegador: ya no lo pisa con el tema guardado en el servidor (el candado impedia guardarlo alli, por eso volvia a oscuro al recargar).

- 2026-10-26: Publicar: si el servidor responde 401 al subir a TikTok (sesion en memoria perdida tras un despliegue), la tarjeta pasa a Desconectado y se pide volver a Conectar. Causa probable no confirmada en logs: cada despliegue de Railway borra la sesion de TikTok.

- 2026-10-26: TikTok oficial pasa de borrador (inbox, video.upload) a DIRECT POST (video.publish). POST /post/publish/video/init/ con post_info (titulo, privacidad, comentarios, duo, stitch, marca, portada) + consulta previa creator_info (nuevo GET /api/tiktok/oauth/creador, publico acotado a la sesion TikTok) + estado con status/fetch. Sin auditoria TikTok fuerza SELF_ONLY y la cuenta debe estar en modo privado. Frontend envia los ajustes y deshabilita privacidades que TikTok no permita. Pruebas actualizadas pero NO ejecutadas (Flask no instalado en el Python local). REQUIERE EN EL PORTAL: Content Posting API -> activar Direct Post y agregar scope video.publish (Sandbox y Draft); luego volver a Conectar para aceptar el permiso nuevo.


## 2026-10-26 (sesion 5, commit 3925847)
- ALCANCE ACLARADO POR EL USUARIO: todo el trabajo es SOLO en /publicador. No tocar la pagina principal ni su base de datos.
- Aviso legal de TikTok en Publicar con el texto exacto de la guia: "By posting, you agree to TikTok's Music Usage Confirmation" (con contenido de marca: "Branded Content Policy and Music Usage Confirmation"). Diccionario en src/i18n/en_3.js. Build OK, subido a main.
- Railway redespliega al subir: se pierde la sesion de TikTok. Desconectar y Conectar antes de grabar el demo.
- NUEVO ENFOQUE: /publicador se plantea como producto multiusuario competidor directo de Metricool (cada creador conecta SU cuenta y publica SU contenido), no como herramienta personal. Revisar textos (login, legales, descripcion de la app en TikTok, nombres de ejemplo).
- Archivo suelto sin versionar: src/pages/Estadisticas.jsx.bak (no subir).
- REGLA DE TRABAJO: no deducir sin preguntar; avisar antes y despues de cada bloque.

## 2026-10-26 (sesion 5, auditoria de UX de Direct Post en Publicar.jsx)
- Hecho: apodo del creador (creator_info) en 'Publicas en TikTok como'; comentarios/duo/stitch bloqueados si creator_info los desactiva; opcion Privado deshabilitada con tooltip 'Branded content visibility cannot be set to private.' al marcar contenido de marca; boton Publicar deshabilitado si contenido comercial esta activo sin 'Tu marca' ni 'Contenido de marca'.
- PENDIENTE (guia de TikTok): validar duracion del video contra max_video_post_duration_sec (backend ya devuelve max_seg en /api/tiktok/oauth/creador; falta la duracion del video: local con <video>, Drive requiere pedir videoMediaMetadata en app/drive.py); manejar can_not_post; aviso de 'el contenido puede tardar unos minutos en procesarse' tras publicar.
- Pruebas no ejecutadas (Flask no instalado local); solo build OK, sin probar en navegador.

- 2026-10-26 (sesion 5, cont.): HECHO lo pendiente de UX de Direct Post: validacion de duracion contra max_video_post_duration_sec (Drive: app/drive.py ahora pide videoMediaMetadata(durationMillis) y _entrada agrega duracion_seg solo si existe; equipo: se lee con <video> en el navegador), cuenta que no puede publicar (error de /api/tiktok/oauth/creador se muestra y deshabilita Publicar), y aviso de que TikTok puede tardar unos minutos en procesar. Traducciones EN en en_3.js y patrones.js. py_compile y build OK; sin probar en navegador ni correr pruebas (Flask no instalado local).


## 2026-10-26 - Cumplimiento UX de Direct Post (commit be8fab8)
- Publicar.jsx: privacidad ahora es menu desplegable SIN valor por defecto (opciones no permitidas en gris con aviso).
- Declaraciones de musica / contenido de marca van ANTES del boton Publicar; boton deshabilitado muestra aviso al pasar el cursor.
- Etiqueta dinamica: "Promotional content" o "Paid partnership" segun lo marcado; aviso si marca de tercero + privado.
- Compilo bien (npm run build). NO probado en navegador.
- Antes de grabar: Railway debe estar Active con be8fab8; Desconectar y Conectar TikTok; no desplegar entre conectar y grabar.
- Pendiente: CONTACTO_EMAIL, error ffmpeg (pedir mensaje nuevo), regenerar client secret Sandbox, decidir registro abierto vs invitacion, grabar demo y reemplazar video provisional, Submit for review.

## 2026-10-26 - Login de /publicador
- /publicador siempre pide Google al abrir una pesta�a nueva (marca en sessionStorage dk_publicador_entrado; no toca la sesion de la app principal).
- Google start acepta ?volver=/publicador (lista cerrada); el callback regresa a /publicador?entrado=1 y cae en la home. Errores tambien regresan a /publicador.
- Salir en /publicador borra la marca y vuelve al login (no cierra la sesion real).
- No probado en navegador; Python solo py_compile.

## 2026-10-26 - Textos de acceso (plataforma multiusuario)
- Login: 'Conecta tus propias cuentas y publica tu propio contenido.' en lugar de 'solo correos autorizados por el administrador'; errores sin_acceso/registro_cerrado/bloqueado hablan del equipo/soporte de Dedika Studio. EN actualizado en en_3.js.
- Boton 'Entrar como demo' solo en desarrollo tambien en /publicador.
- Terminos ES/EN: 'plataforma web independiente para que cada creador...' en sus propias redes.
- NO se cambio la politica real de acceso (variable REGISTRO_ABIERTO / lista de correos en Railway): sigue como estaba.

## 2026-10-26 - Registro abierto
- REGISTRO_ABIERTO ahora es true por defecto en app/config.py: cualquier cuenta de Google crea su cuenta (rol miembro). Para cerrarlo: variable REGISTRO_ABIERTO=false en Railway. OJO: si Railway ya tiene REGISTRO_ABIERTO=false definida, esa variable gana; hay que borrarla o ponerla en true.
- Aislamiento revisado: grupos, Drive, Facebook, YouTube y planes filtran por usuario; TikTok oficial usa cookie aleatoria por visitante.
- Tests nuevos en tests/test_auth.py (regreso a /publicador, destino en lista cerrada, errores, registro abierto). Suite: 405 tests, 1 falla previa (test_video_mas_pesado...).

## 2026-10-26 - Aviso de TikTok en cuentas nuevas
- TiktokConfig.jsx: si el grupo NO tiene cuenta conectada, en lugar de pedir la API key de BulkPublish sale 'Publicar en TikTok estara disponible pronto' (esperando autorizacion de TikTok). Quien ya tiene cuenta conectada conserva Probar / Cambiar key / Desconectar. En /publicador el aviso agrega 'abre Publicar y pulsa Conectar con TikTok'. EN en en_4.js.
- PENDIENTE en portal TikTok: la Web URL de la app apunta a la raiz (https://dedika-app.up.railway.app/), no a /publicador.

## 2026-10-26 - Aviso TikTok y contacto
- Pagina principal: cuentas nuevas ven aviso de autorizacion pendiente de TikTok en lugar del formulario de API key (a0ad833). Quien ya tenia cuenta conserva Cambiar key.
- Registro abierto confirmado en produccion (/api/config registro_abierto=true).
- CONTACTO_EMAIL=dedikastudio@gmail.com puesto en Railway. ffmpeg resuelto.
- Pendiente: probar /publicador en EN y ES, regenerar client secret Sandbox, grabar demo real, reemplazar video provisional, Submit for review.

## 2026-10-26 - Ingles completo (cfc5531)
- index.html: translate=no y meta notranslate (Chrome retraducia la app al espanol y daba errores: Hogar, Conducir, Geminis).
- src/i18n/en_5.js: fragmentos y patrones faltantes (Drive, Facebook, TikTok, calendario, estadisticas). Nombres de grupos y carpetas ya no se traducen.
- Verificado en pantalla: login en ingles. Pendiente: recorrer en pantalla Inicio, Mis grupos, Calendario, Estadisticas, Drive, Gemini, Ajustes y Publicar con sesion.
- Pendiente: ~550 mensajes del servidor (app/*.py) siguen en espanol; prioridad tiktok_oficial.py, tiktok_publicar.py, auth.py, drive.py.

## 2026-10-26 - Ingles: Ajustes
- en_5.js: '(opcional)' -> '(optional)' (Ajustes, Crear grupo, Gema, foto de perfil). Visto en pantalla en Settings; compilo bien.
- Recorrido EN con sesion: Publicar y Settings revisados. Faltan Inicio, Mis grupos, Calendario, Estadisticas, Drive, Gemini.

## 2026-10-26 - TEMPORAL: la raiz lleva a /publicador (demo de TikTok)
- app/__init__.py: GET / (solo la raiz exacta) responde 302 a /publicador mientras cfg RAIZ_A_PUBLICADOR sea true. Default true en app/config.py. /terms, /privacy, el archivo de verificacion de TikTok y el resto de rutas NO se tocan.
- OJO: tras iniciar sesion en la app principal el callback regresa a '/', que durante este periodo tambien va a /publicador.
- REVERTIR despues de grabar/aprobar: poner RAIZ_A_PUBLICADOR=false en Railway (o cambiar el default a False en app/config.py y subir) y quitar tests/test_raiz.py si ya no hace falta. La principal ya muestra el aviso de autorizacion pendiente de TikTok a cuentas nuevas.
- Pruebas: 405 + 3 nuevas (tests/test_raiz.py); la unica que falla es la previa test_video_mas_pesado...

## 2026-10-26 - Intercambio real de rutas para el demo (RAIZ_ES_PUBLICADOR)
- Reemplaza la redireccion anterior (RAIZ_A_PUBLICADOR, ya eliminada). Apagado por defecto: sin la variable no cambia nada.
- Con RAIZ_ES_PUBLICADOR=true en Railway: '/' muestra el publicador (la URL que coincide con la Web URL del portal de TikTok) y la app principal pasa a '/publicador'. Sin redireccion: la barra del navegador queda en la raiz.
- Servidor: ayudantes ruta_publicador/ruta_principal en app/config.py; auth.py (candado de solo lectura, regreso tras Google y TikTok) y tiktok_oficial.py usan la misma regla. Pagina: src/modoPublicador.js decide el modo (meta dk-raiz inyectada en index.html).
- Pruebas: 413 en total (8 nuevas en tests/test_raiz.py, incl. candado); unica falla la previa test_video_mas_pesado... Build OK.
- No probado en navegador todavia. SIGUE: desplegar, poner RAIZ_ES_PUBLICADOR=true en Railway, verificar en pantalla que '/' muestra el publicador, y entonces el paso de Connect real con TikTok.
- REVERTIR despues de grabar/aprobar: borrar RAIZ_ES_PUBLICADOR en Railway (o ponerla en false).

## 2026-10-26 - Verificado en produccion: raiz = publicador
- RAIZ_ES_PUBLICADOR=true ya puesta en Railway; despliegue 58e8baa activo (meta dk-raiz presente).
- Ventana privada en https://dedika-app.up.railway.app/ : la barra se queda en la raiz y muestra el login del publicador (sin redireccion). La app principal queda en /publicador.
- SIGUE: iniciar sesion con Google en la raiz, probar Connect con TikTok (charlasimposibles1, privado, video.publish), regenerar client secret Sandbox, grabar demo, reemplazar video provisional, Submit for review. Despues: borrar RAIZ_ES_PUBLICADOR en Railway.

## 2026-10-26 - Pie legal
- Nuevo src/PieLegal.jsx: pie fijo abajo a la izquierda con Terms of Service / Privacy Policy (EN: /terms y /privacy, ES: /terminos y /privacidad), en pestana nueva. Se muestra en el login y dentro del publicador (solo modo publicador, App.jsx). El boton ES/EN sigue abajo a la derecha.
- Sin probar en navegador; solo compilo.

- Inicio.jsx: en modo publicador el bloque inferior del menu (usuario + Configuracion) lleva lg:pb-16 para que no lo tape el pie legal.

- Login: cada entrada nueva abre Inicio. Login.jsx borra las claves dk_vista:* de sessionStorage al pulsar Google, e Inicio.jsx borra la vista guardada al Salir. F5 sigue conservando la vista de la pestana.


## 2026-10-26 (sesion 6) - Revision previa al envio (solo lectura, no se cambio nada en el portal)
- Video real ya cargado en Production > App review: 2026-10-26 07-41-38.mp4 (el provisional ya no esta).
- Sandbox: scopes user.info.basic, video.publish, video.upload; target user charlasimposibles1; Direct Post activado; Redirect URI .../api/tiktok/oauth/callback. OK.
- Production: Login Kit + Content Posting API (Direct Post activado) con los mismos 3 scopes MAS user.info.stats y video.list agregados a mano. DESCUADRE: esos 2 no estan en Sandbox, no se usan en la app y no salen en el guion del video. TikTok pide quitar lo que no se demuestra.
- Descripcion de uso (656/1000) DESACTUALIZADA: habla solo de video.upload / borrador. No menciona video.publish (Direct Post), privacidad, ajustes de interaccion ni contenido comercial. Hay que reescribirla.
- PENDIENTE antes de Submit for review: (1) quitar user.info.stats y video.list en Production > Scopes; (2) reescribir la descripcion para Direct Post + video.publish; (3) confirmar que la Web URL de App details sea https://dedika-app.up.railway.app/ ; (4) ver el video completo y confirmar tomas; (5) regenerar client secret Sandbox; (6) quitar RAIZ_ES_PUBLICADOR de Railway tras enviar.

- 2026-10-26 (sesion 6, cont.): HECHO en Production > Scopes: quitados user.info.stats y video.list, guardado ("Saved"). Production y Sandbox quedan con los mismos 3 scopes (user.info.basic, video.publish, video.upload). Por error se abrio el dialogo "Submit for review" y se CANCELO: NO se envio nada. Sigue pendiente reescribir la descripcion de uso (Direct Post / video.publish), confirmar Web URL, ver el video, regenerar client secret.


## 2026-10-26 (cierre del dia)
- TikTok Production: descripcion de uso reescrita (790/1000, Login Kit + Direct Post + video.publish) y guardada; Web URL confirmada (https://dedika-app.up.railway.app/); scopes user.info.basic, video.publish, video.upload; video 2026-10-26 07-41-38.mp4 cargado. Segun Francisco, client secret del Sandbox regenerado y envio a revision hecho (no verificado por Claude en el portal).
- Railway: se quito la variable RAIZ_ES_PUBLICADOR (la principal vuelve a ser la raiz). El deploy que disparo esa baja fallo en "Build image" con "No start command detected" (Railpack no leyo startCommand de railway.json).
- Arreglo: Procfile en la raiz con el mismo comando gunicorn (commit 5572792, subido a main). Respaldo si vuelve a pasar: variable RAILPACK_START_CMD con ese comando.
- Verificado tras el deploy: / responde 200 (SPA "Dedika"), /healthz 200, /terminos 200. No se pudo confirmar desde fuera que vista muestra la raiz (la pagina se arma con JS); Francisco indico que todo quedo en orden.
- ffmpeg al recomprimir videos de TikTok: sigue SIN diagnosticar. El commit 834ee77 ya muestra codigo de salida y ultimas lineas del error. SIGUE: reintentar un video (ej. "Chimichangas de cerdo") y leer el mensaje (-9/137 = memoria, "No space left" = disco, otro = formato/comando). TIKTOK_MAX_MB=0 evita recomprimir pero vuelve el limite de 100 MB.
- Pendiente de la sesion anterior: idea de "mejor video de cada plataforma" para la barra.


## 2026-11-03 - Pagina publica /inicio (presentacion) - SIN commit ni push todavia
- Nueva pagina publica /inicio (src/pages/Presentacion.jsx + presentacionTextos.js, ES/EN, mismo estilo del login). Portada en 2 columnas con captura del panel, franja "Ir directo a" (6 accesos), Que es, Como funciona (5 pasos), Funciones con capturas demo, Asistente Gemini, redes, tabla de permisos, Quienes somos, Contacto, FAQ, pie con Terminos y Privacidad. Anclas con id en cada seccion; menu superior conectado.
- Favicon generado desde dedika-icon-1024.png (el mismo que TikTok), recortado el margen. Pendiente decidir icono cuadrado solo con la D.
- Boton segun sesion: Presentacion.jsx llama leerSesion() (api.js, /api/auth/me). Con sesion, barra superior, portada y cierre muestran "Ir a mis cuentas" y llevan a RUTA_APP; sin sesion, "Iniciar sesion"/"Continuar con Google" a RUTA_PUBLICADOR.
- Verificado: npm run build OK; /inicio, /favicon.ico, /legal/terminos y /legal/privacidad responden 200 en local (127.0.0.1:5173). No visto aun en navegador con sesion iniciada.
- PENDIENTE: (1) Francisco revisa /inicio en el navegador (Ctrl+F5); (2) confirmar si tras iniciar sesion la app debe llevar siempre a /inicio como home; (3) commit y push (Railway redeploya y se pierde la sesion Sandbox de TikTok); (4) cambiar URL del sitio en TikTok a https://dedika-app.up.railway.app/inicio y revisar icono en Informacion basica.

- 2026-11-03: PUSH hecho (commit 5a76889 en main). Produccion sirve /inicio, favicon, capturas, /terminos y /privacidad con 200. Railway redeployo, asi que la sesion de TikTok Sandbox se perdio (hay que reconectar antes de grabar demo). PENDIENTE: Francisco prueba el login en produccion y confirma el boton Ir a mis cuentas; luego cambiar URL del sitio en TikTok a https://dedika-app.up.railway.app/inicio y revisar el icono en Informacion basica.

## 2026-11-03 - La raiz pasa a ser la presentacion (commit f59e9b9, subido)
- Motivo: en TikTok la Web/Desktop URL esta bloqueada en https://dedika-app.up.railway.app/ y no se puede editar. Solucion: '/' muestra la presentacion publica (Presentacion.jsx; /inicio sigue como alias) y la app con login pasa a /cuenta.
- Servidor: config.ruta_principal() devuelve /cuenta (con RAIZ_ES_PUBLICADOR sigue siendo /publicador). Retornos de Google, Facebook, Drive y YouTube van a /cuenta (drive.py y youtube.py ya no tienen '/' escrito a mano). Frontend: RUTA_APP='/cuenta' en modoPublicador.js; App.jsx pinta la presentacion en '/' o '/inicio'.
- Verificado: 419 pruebas unittest OK (comando: python -m unittest discover -s tests; no hay pytest instalado); en produccion '/' sirve el build nuevo y /inicio, /cuenta, /healthz, /terminos, /privacidad dan 200.
- OJO al verificar deploys: Flask devuelve index.html con 200 para rutas inexistentes, asi que un 200 en /assets/<archivo> no prueba nada; hay que mirar que el HTML de '/' mencione el archivo js nuevo.
- PENDIENTE: Francisco prueba el login en produccion (Google -> debe caer en /cuenta; en /inicio o '/' el boton debe decir Ir a mis cuentas). Sesion Sandbox de TikTok perdida por el redeploy: reconectar antes del demo. Favicon: decidir si icono cuadrado con la D. Si Google Cloud tiene URIs de redireccion o 'origen autorizado' con '/', no cambian (los callbacks son /api/...).

- 2026-11-03: Presentacion.jsx: los botones Iniciar sesion / Continuar con Google ya llevan a /cuenta (app real) y no a /publicador (demo de TikTok). Sin enlace a /publicador en la presentacion (pendiente decidir).


## 2026-11-16 - Bloques 1 y 2 (credenciales de produccion + sesiones en Postgres) - SIN commit todavia
- Bloque 1: nuevas variables TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET (app/config.py, .env.example). Si estan las dos se usan; si falta alguna cae a las de Sandbox. Se ponen SOLO en Railway.
- Bloque 2: tabla tiktok_oficial_sesiones (app/db.py). Access y refresh token cifrados con app/cifrado.py; la fila se ubica por sha256 de la cookie (la cookie no se guarda). Sobrevive a los redeploys. Al desconectar se borra la fila y se revoca el token (cumple lo escrito en el formulario del audit). La renovacion del token se guarda en Postgres.
- LIMITE: la sesion sigue ligada a la cookie del navegador, NO a usuario ni grupo (eso es el bloque 3). Vida de la sesion: 6 h, igual que antes.
- Pruebas: tests/test_tiktok_oficial.py pasa de 8 a 19; suite completa 465 OK (tarda ~4 min).
- SIGUE: commit y push; poner las 2 variables de produccion en Railway; verificar que la pantalla de permisos diga "Dedika Studio" sin Sandbox; grabar el video del audit (flujo: autorizacion, pantalla Publicar, resultado); enviar el audit. Despues: bloques 3 y 4 (Login Kit por grupo y Publicar en /cuenta).


## 2026-11-16 (cont.) - Bloque 3 (TikTok oficial por grupo, backend) - SIN commit todavia
- Audit de Direct Post ENVIADO el 16 nov (TikTok responde en 2 a 4 semanas; estado en Manage apps). Lo prometido en el formulario (tokens cifrados + borrado al desconectar) ya esta implementado en el codigo, falta desplegarlo.
- Tabla nueva tiktok_oficial_cuentas (app/db.py): una cuenta por grupo, ligada al usuario dueno, tokens cifrados (app/cifrado.py), ON DELETE CASCADE con grupo y usuario.
- app/tiktok_oficial.py: GET /api/tiktok/cuenta/iniciar?grupo=ID (Login Kit de la app real; el state firmado lleva usuario y grupo), mismo callback del portal (distingue demo vs grupo), GET /api/tiktok/cuenta/estado?grupo=ID (solo nombre y foto), POST /api/tiktok/cuenta/desconectar {grupo_id} (borra la fila y revoca el token). Estas 2 ultimas exigen sesion real (no estan en PUBLICAS).
- app/grupos.py: al quitar TikTok de un grupo (PATCH) tambien se borra tiktok_oficial_cuentas.
- Pruebas: tests/test_tiktok_oficial.py 19 -> 25 (clase PruebasTikTokPorGrupo: conectar/cifrado, otro usuario, callback con otra sesion, desconectar+revocar, quitar TikTok del grupo, sin sesion). Suite completa: 471 OK.
- PENDIENTE: commit y push (Railway redespliega); bloque 4 = interfaz en /cuenta (boton Conectar/Desconectar por grupo en TiktokConfig.jsx y Publicar con la cuenta del grupo; hoy _enviar/subir/subir-drive solo usan la sesion de navegador del demo); variables TIKTOK_CLIENT_KEY/SECRET de produccion en Railway; sin publicar real en grupos hasta que TikTok apruebe el audit.


## 2026-11-29 - Guerra Z (Roblox): animacion del stickman verde (Stickman_N2_v3) - en Studio "nuevo intento", SIN guardar
- Hecho: el verde ya camina, apunta, dispara y baja el arma en Play, con los datos reales de Blender (anim_N2_blender.json: 168 fotogramas a 24 fps). Pies sin hundirse (y >= 0.16) y manos pegadas al M4.
- Como esta armado: ModuleScript Workspace.Stickman_N2_v3.AnimData (66 poses unicas + secuencia) y LocalScript StarterPlayer.StarterPlayerScripts.AnimarStickmanN2. El arma Arma_M4 ya no esta soldada: va anclada y el script la mueve cada fotograma con el hueso antebrazo.R + atributo WeaponOffset del modelo.
- CLAVE de la conversion Blender -> Roblox: los ejes de cada hueso en Roblox estan girados 180 grados sobre Y. Para cada cuaternion de Blender (w,x,y,z) se usa CFrame.new(0, loc_y*1.69, 0, -x, y, -z, w). Escala de posiciones: 1.69. Validado: posiciones coinciden con la cinematica de Blender (error ~0.01 studs).
- Errores a evitar: (1) NO mover el arma con CFrame mientras siga soldada al cuerpo (arrastra y gira el modelo); (2) NO usar WaitForChild(nombre) para huesos anidados (solo "cadera" es hijo directo del MeshPart: espera 10 s por hueso); (3) Bone.Transform puesto en modo edicion NO se guarda, solo vale con script en Play.
- Falta: hacer lo mismo con el negro (Stickman_N1_v3, MPX; usar anim_N1_blender.json y su propio offset del arma); hoy en Play el negro se ve rigido con el arma flotando. Guardar el lugar (Ctrl+S). Opcional: que el verde avance por el mapa (en Blender camina en el sitio).
- Los datos (JSON) estan en C:\Users\la_co\Documents\Stickman_Roblox. Se uso un servidor local en el puerto 8765 solo para probar; Studio lo bloquea (lista de dominios), ya esta apagado.


## 2026-11-30 - Muse Publish publica tambien en TikTok (Direct Post oficial) - SIN commit ni push todavia
- Contexto: el portal de TikTok muestra Direct Post "Approved". Muse ya publicaba solo en YouTube y Facebook; ahora los REELS salen en las tres redes. El video largo sigue yendo solo a YouTube.
- Backend: app/tiktok_oficial.py ahora tiene cuenta_de_grupo(grupo_id, usuario_id) (sin peticion) y publicar_video(...) que lanza TikTokError; _enviar (pantalla Publicar) usa lo mismo y responde igual que antes. publicar_video ademas respeta lo que dice creator_info: comentarios/duo/stitch bloqueados y duracion maxima.
- app/muse_publish.py: REDES_DE["reel"] = ("fb","yt","tt"); _publicar_tiktok baja el video una sola vez (el mismo archivo temporal de YouTube/Facebook); estado propio tt_estado/tt_mensaje/tt_publish_id; _cerrar y _recuperar_interrumpidos cuentan TikTok; un reintento SOLO de TikTok no recalcula la hora de YouTube/Facebook.
- Privacidad: muse_config.tt_privacidad arranca en 'privado' (SELF_ONLY) para las pruebas. Se cambia desde Muse (selector "Quien ve los reels en TikTok") o con POST /api/muse/tiktok/privacidad {privacidad: privado|amigos|publico}. 'publico' solo funciona si TikTok lo permite a la cuenta; si no, el reel queda 'fallido' con el aviso y se reintenta con su boton.
- Base de datos: columnas nuevas (se agregan solas al arrancar): muse_videos.tt_estado (default 'omitido'), tt_mensaje, tt_publish_id; muse_config.tt_privacidad.
- Frontend: MusePublish.jsx tiene fila TikTok con Conectar / Cambiar cuenta / Desconectar (Conectar usa /api/tiktok/cuenta/iniciar?grupo=<grupo de Muse>; Desconectar usa /api/tiktok/cuenta/desconectar y borra los tokens) y una tarjeta de TikTok por reel. Inicio.jsx lee el regreso /cuenta?tiktok=ok|<motivo> y reabre Muse. api.js: privacidadTiktok y desconectarTiktok.
- Pruebas: tests/test_muse_publish.py +11 (TikTok simulado en publicar_video); Muse + TikTok oficial = 61 OK. npm run build OK. Suite completa: 511 OK. Calendario: TikTok aparece como fila propia con su hora real de salida (app/calendario.py, +1 prueba).
- DECISIONES (cambiables en una linea): TikTok solo en REELS (REDES_DE en muse_publish.py); TikTok NO programa: el reel sale en cuanto Muse lo procesa, no a las 6/10/13/17/20 (fase 2 posible: guardarlo y publicarlo en el tick cuando llegue su hora).
- PENDIENTE (lo hace Francisco / siguiente sesion): (1) commit y push (Railway redespliega); (2) confirmar en Railway que TIKTOK_CLIENT_KEY y TIKTOK_CLIENT_SECRET (produccion) estan puestas; si no, cae a las de Sandbox y solo funciona con la cuenta de prueba; (3) Muse > TikTok > Conectar con la cuenta real; (4) primera prueba en 'Solo yo' con un reel en MUSE REELS y mirar el resultado; (5) pasar a 'Publico' cuando funcione; (6) el texto de exito de _esperar_resultado (pantalla Publicar) aun habla de "mientras la app no pase la auditoria": revisarlo si el audit ya esta aprobado.


## 2026-11-30 (cont.) - TikTok programado por Muse + carpeta MUSE PUBLISH VERTICAL - SIN commit ni push todavia
- Sustituye la decision anterior "solo reels, sale de inmediato": ahora Muse programa TikTok por su cuenta. Queda 'programado' con la misma hora que YouTube/Facebook y un reloj de 1 minuto (publicar_tiktok_vencidos) lo baja de Drive y lo publica a su hora. El archivo pasa a YA PUBLICADOS solo cuando TikTok sale (o no aplica).
- Carpeta nueva MUSE PUBLISH VERTICAL (tipo 'vertical'): el video largo en vertical -> Facebook y TikTok (NO YouTube), regla de las 5 am del largo (si llega despues de las 5, sale en ese momento). Columna nueva muse_config.carpeta_vertical_id. La carpeta se crea sola en la siguiente revision; lo que ya tenga dentro al crearse queda 'omitido'.
- Un envio que espero en la cola y ya quedo 'sin_confirmar' no se manda (evita duplicados).
- Frontend: MusePublish.jsx muestra tres listas y las redes propias de cada tipo; npm run build hecho (static_dist actualizado).
- Ojo: la duracion maxima del video en TikTok la dice creator_info de cada cuenta; si el vertical la supera, queda 'fallido' con el aviso.
- Sin probar contra TikTok real. PENDIENTE: commit y push, variables TIKTOK_CLIENT_KEY/SECRET de produccion en Railway, conectar la cuenta en Muse y primera prueba en 'Solo yo'.


## 2026-12-01 - Backend de Agentes (llaves, Bearer, permisos, actividad) - SIN commit ni push todavia
- Archivos: app/agentes.py (nuevo), tablas agentes_llaves y agentes_actividad en app/db.py, PREFIJO_AGENTE en app/auth.py (el guardia deja pasar /api/agente/ sin cookie ni Origin; /api/agentes con "s" sigue pidiendo sesion), blueprint en app/__init__.py, tests/test_agentes.py (24 pruebas OK).
- Gestion (con la sesion de la persona): GET/POST /api/agentes, PATCH /api/agentes/<id> (nombre, grupos, permisos), POST /api/agentes/<id>/rotar, DELETE /api/agentes/<id> (revoca; la actividad queda), GET /api/agentes/actividad?agente=&limite=.
- API del agente (Authorization: Bearer dk_ag_...): GET /api/agente/v1/yo y GET /api/agente/v1/grupos/<grupo_id>/publicaciones (permiso "leer"). Decorador agente_requerido(permiso) para las rutas que vengan.
- Seguridad: la llave se muestra una sola vez; en la base solo huella sha256 + ultimos 4. La llave deja de servir si se revoca, vence, se rota, bloquean al dueno o lo sacan de la lista de acceso. Grupo no permitido, ajeno o inexistente = el mismo 403. Limites en memoria: 20 llaves malas por IP/15 min (429) y 120 llamadas por llave/minuto. El grupo interno de Muse nunca se ofrece. Maximo 10 agentes activos por persona; vigencia opcional 1-365 dias.
- Permisos del catalogo: leer, crear, programar, mover, estadisticas, publicar_tiktok, publicar_youtube, publicar_facebook (este solo para admin = paginas propias). Solo "leer" tiene acciones hoy; el resto aparece con disponible=false.
- DECISION mia (cambiable en una linea, SOLO_ADMIN en agentes.py): publicar_facebook limitado a cuentas admin.
- PENDIENTE: (1) acciones reales: crear/programar/mover, estadisticas, publicar en YouTube y en TikTok; (2) TikTok con agente: verificar la documentacion vigente de Direct Post ANTES del codigo (privacidad sin valor preseleccionado, comentarios/duo/stitch apagados, consentimiento puesto por la persona); (3) conectar la pantalla Agentes.jsx (hoy con datos de ejemplo) a estas rutas; (4) flujo de configuracion amigable (lo siguiente que pidio el dueno); (5) commit y push a paginas y origin.
- Asistente de configuracion (02/12, solo local, src/pages/Agentes.jsx): pasos Nombre y grupos -> Que puede hacer -> una pantalla por red con permiso (Facebook: tope diario; YouTube: privacidad y tope; TikTok: privacidad sin valor preseleccionado, comentarios/duo/stitch apagados, tope, consentimiento) -> Resumen y crear. Genera `config` con la misma forma que valida app/agentes.py (_limpiar_config). Sigue con datos de prueba: aun NO llama a /api/agentes.


## Gemini de Dedika (02/12/2026)
- Módulo `app/gemini_dedika.py`: escribe la descripción de un video con la llave DE LA EMPRESA (`GEMINI_DEDIKA_KEY`, solo en Railway). Solo texto: manda el nombre del video y el estilo (tono, idioma, longitud, hashtags, emojis, extra); Gemini no ve el video.
- Rutas (sesión de usuario): `GET /api/gemini-dedika/estado` (cupo del día) y `POST /api/gemini-dedika/descripcion` (`{titulo, estilo}`).
- Topes: por persona y día según el plan (`agentes.TOPE_PLAN`: free 1, pro 3, max 10; `PLAN_ACTUAL="max"` es temporal) y global por mes (`GEMINI_DEDIKA_TOPE_MES`, 20000). Si Gemini falla, el uso se devuelve. Tabla `gemini_dedika_uso`.
- Estilo en el flujo (FlujoAgente.jsx, paso 4): ids de tono formal/cercano/divertido/inspirador/directo, idioma es/en/pt; la pantalla tiene «Probar el estilo» que llama a esta API.
- Falta: el ejecutor diario del flujo que usará `gemini_dedika.generar(usuario_id, titulo, estilo)`.



## Flujos del agente por la API (02/12/2026) - SIN commit
- Permiso `flujos` (en `/yo` aparece en `puede_hacer` con sus 6 acciones, `limites` y `forma`: lo primero que lee el agente). Tabla `agentes_flujos` (datos JSON ya validado, `activo` 1/0). Revocar la llave pausa sus flujos.
- Rutas (Bearer, permiso `flujos`), base `/api/agente/v1/flujos`: GET (lista + `cupo`), POST (crear), PATCH `/<id>` (lo que no se manda se conserva), POST `/<id>/pausar`, POST `/<id>/activar`, DELETE `/<id>`. Un agente solo ve y toca los suyos (404 si no son suyos).
- Cuerpo: `nombre` (único por agente, sin importar mayúsculas), `horarios` (1 a MAX_HORARIOS_FLUJO, "HH:MM", sin repetir, se guardan ordenados), `carpeta` {grupo_id, id, ruta} (grupo permitido a la llave), `estilo` (fuente dedika|propia, tono, idioma, longitud, hashtags, emojis, extra; "propia" exige Gemini conectado), `redes` (solo las que la llave puede publicar; los horarios no pueden superar el `max_por_dia` de cada red).
- Límite de flujos por agente según plan: `agentes.FLUJOS_PLAN` free 1 / pro 3 / max 10 (TEMPORAL, con `PLAN_ACTUAL="max"`; el dueño debe confirmar los números). Al llegar al tope, POST responde 403 con el `cupo`.
- Pruebas: tests/test_agentes.py, clase PruebasFlujosAgente (9 pruebas); el archivo completo da 41 OK.
- Falta: el ejecutor diario (hora -> 1 video de la carpeta -> Gemini -> publicar -> saltar si no hay video); conectar FlujoAgente.jsx a estas rutas; commit y push.

## Agentes solo para el administrador (02/12/2026) - SIN commit
- Mientras se conecta Stripe y se ajustan suscripciones, la pantalla Agentes se ve en produccion SOLO si la persona es admin (Inicio.jsx: verAgentes); en npm run dev se ve siempre. Si no corresponde, la vista vuelve a Inicio.
- Backend: AGENTES_SOLO_ADMIN (app/config.py, por defecto true; en Railway se pone en false cuando el dueno abra la funcion). Guardia _solo_admin_en_pruebas en app/agentes.py: /api/agentes responde 403 a quien no sea admin. La API con llave (/api/agente/v1) no se toca: solo existen llaves creadas por un admin. Pruebas: PruebasAgentesSoloAdmin en tests/test_agentes.py.

## Crear publicación del agente (02/12/2026) - SIN commit
- Ruta: `POST /api/agente/v1/grupos/{grupo_id}/publicaciones` (app/agentes.py, `publicaciones_crear`). Permiso `crear` y, por cada red pedida, `publicar_facebook` (solo admin) o `publicar_youtube`.
- Cuerpo: `{archivo_id, facebook?: {descripcion}, youtube?: {titulo, descripcion, tags}}`. Sale YA: `cuando` y `tiktok` dan 400 (siguen en «próximamente»).
- Usa los publicadores de siempre (`facebook_publicar.programar` / `youtube_publicar.programar`): guardan la publicación y su `_lanzar` la sube. Ellos marcan la red y mueven el video a YA PUBLICADOS cuando salió en todas las redes del grupo (`publicados.py`).
- Reglas de la persona: la privacidad de YouTube sale de `config.youtube.privacidad` (el agente no la elige) y el tope diario `config.<red>.max_por_dia` cuenta lo creado hoy (UTC) en ese grupo y red, sin las canceladas.
- Respuesta: 201 si al menos una red se envió, 409 si ninguna; cada red trae su `ok` o `error`. El video debe estar dentro de DEDIKA APP del grupo.
- Catálogo único: `app/agentes_api.json` (de él salen /docs, docs/API_AGENTES.md y la pestaña Documentación); `python docs/generar_api_agentes.py` regenera el .md. Pruebas: `PruebasPublicacionesAgente` y `PruebasApiAgenteDocs` en tests/test_agentes.py.


## Programar publicación del agente (02/12/2026) - SIN commit
- Misma ruta que crear, con `cuando` en el cuerpo (ISO 8601, sin zona = hora local de la app, a 2 minutos o más). Pide además el permiso `programar` (403 si falta; 400 si la fecha no es válida o ya pasó).
- Pasa `cuando` a los mismos `programar` de los publicadores: guardan la publicación como «programado» y el reloj de cada uno (`tick`) la envía a su hora; no hay ejecutor nuevo.
- Tope diario: ahora se cuenta por el día de `programada_para` (hora local de la app), no por «creada hoy (UTC)». Una programada gasta el tope de su día; una que sale ya, el de hoy.
- Respuesta por red: `programada_para` y mensaje «Programado para ...». Pruebas nuevas en `PruebasPublicacionesAgente` (4). Siguen en «próximamente»: mover de fecha, estadísticas, TikTok y el ejecutor diario.

## Mover publicación de fecha del agente (02/12/2026) - SIN commit
- Ruta: `PATCH /api/agente/v1/grupos/{grupo_id}/publicaciones/{red}/{post_id}` con `{cuando}` (app/agentes.py, `publicaciones_mover`). Permiso `mover` + poder publicar en esa red (`publicar_<red>`); `red` = facebook o youtube.
- Solo mueve las `programado` o `vencido` (la vencida vuelve a `programado`); `UPDATE ... WHERE estado IN (...) RETURNING` atómico, así no choca con el reloj. Ya salió, subiendo o cancelada: 409. Otro grupo: 403; id inexistente: 404; fecha inválida, pasada o a menos de 2 min: 400.
- Tope diario por el día nuevo (`_publicadas_el_dia(..., excepto=post_id)`: la que se mueve no cuenta contra sí misma).
- Pruebas: 5 nuevas en `PruebasPublicacionesAgente`; la prueba de catálogo vs rutas reales ahora conoce `{red}` y `{post_id}`. Siguen en «próximamente»: estadísticas, TikTok y el ejecutor diario.

## Estadísticas del agente (02/12/2026) - SIN commit
- Ruta: `GET /api/agente/v1/grupos/{grupo_id}/estadisticas` (app/agentes.py, `estadisticas_grupo`). Permiso `estadisticas`; el grupo debe ser de la llave.
- Solo lectura de lo ya guardado: nunca llama a las redes (la lectura es una vez al día, en estadisticas.py). Para eso se sacó el cuerpo del bucle de `/api/estadisticas` a `estadisticas.datos_grupo(..., leer_nuevas=True)`; la pantalla se comporta igual y el agente usa `leer_nuevas=False`.
- Respuesta: `grupo`, `redes` (seguidores, alcance, estado ok/sin_dato/reconectar), `serie`, `proxima`, `ultima`, `mejor`, `avisos`, `nota`. null = la red no lo entregó (nunca un cero inventado).
- Pruebas: clase `PruebasEstadisticasAgente` (3) en tests/test_agentes.py; test_agentes + test_gemini_dedika + test_estadisticas 245 OK. Siguen en «próximamente»: TikTok y el ejecutor diario.
- TikTok por agente (02/12): `POST /api/agente/v1/grupos/{grupo}/publicaciones` acepta `tiktok: {descripcion}` (permiso `publicar_tiktok`, ya disponible). Sale YA por el sistema oficial (`tiktok_oficial.publicar_video`, cuenta oficial del grupo) con la privacidad, comentarios, duo y stitch que la persona fijo al crear la llave; el agente solo manda la descripcion. Decision del dueno: sin aprobacion por video (la persona autorizo al crear el agente). Tope diario por grupo contado en `agentes_actividad` (accion `tiktok.publicado`; un envio fallido no cuenta). Sin TikTok conectado en el grupo: error en esa red. Con `cuando` da 400: programar en TikTok todavia no existe (haria falta tabla y reloj propios; reutilizar muse_publish.py). No marca el video en YA PUBLICADOS (igual que la pantalla Publicar de /cuenta).

## Revisar videos por la API de agentes (05/12/2026)

- `GET /api/agente/v1/grupos/{grupo}/publicaciones`: Facebook, YouTube y TikTok, con `video_id`, `url`, `publish_id`; `?red=`, `?limite=`, `?desde=`.
- `GET .../publicaciones/{red}/{post_id}/estado`: pregunta a la red el estado real (publicado, programado, procesando, fallido, no_existe, sin_subir, desconocido). No cambia Facebook ni YouTube; en TikTok actualiza lo anotado.
- `GET .../grupos/{grupo}/videos/{youtube|facebook}`: todo el canal o la página, por páginas (`?cursor=`; Facebook `?tipo=reels|videos`). Pide además `publicar_<red>`.
- Código: `app/agentes_videos.py`; pruebas: `tests/test_agentes_videos.py`. Sin permisos OAuth nuevos.
- TikTok oficial ahora guarda cada publicación en `tiktok_oficial_posts` (desde este cambio; lo anterior no está). Se borra al desconectar la cuenta.
- TikTok sin `video.list` (05/12): al publicar, el agente recibe un `id` propio de Dedika (el de `tiktok_oficial_posts`) y aparte el `publish_id` de TikTok; ambos valen en `.../publicaciones/tiktok/{id}/estado`. Un reloj (`tiktok_oficial.iniciar`) consulta `status/fetch` de lo que sigue «procesando»: cada 2 min la primera hora y cada ~16 min después, hasta 3 días y guarda el estado solo cuando TikTok avisa que ya salió (con el id del video si lo da) o que falló.
- Sin probar contra las redes reales.
- Fase 2 (necesita permisos nuevos y aprobación): TikTok `video.list`, `user.info.stats`, `video.manage`; YouTube `youtube.force-ssl`; Facebook comentarios.
