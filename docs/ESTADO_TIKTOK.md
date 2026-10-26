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
