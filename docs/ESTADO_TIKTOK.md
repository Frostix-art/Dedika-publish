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

## Pendiente / bloqueos

1. TikTok NO deja guardar mientras falten dos campos de "App review": descripcion de uso (texto) y al menos un video demo (mp4/mov, hasta 50 MB, 5 archivos max) del flujo completo. Por eso lo llenado en el formulario no esta guardado; si se recarga la pagina hay que repetirlo.
2. La app hoy conecta TikTok por BulkPublish (key de terceros, app/tiktok.py y app/tiktok_publicar.py). NO existe login OAuth oficial con TikTok. Para tener algo que mostrar en el video demo hay que construir:
   - Login Kit: ruta de inicio y callback (propuesta: `https://dedika-app.up.railway.app/api/tiktok/oauth/callback`, mismo patron que YouTube) y guardar tokens cifrados.
   - Content Posting API (subida como borrador con `video.upload`; publicacion directa requiere `video.publish` + auditoria de TikTok).
   - Redirect URI de Login Kit (Web) en el portal.
3. Mientras la app no este aprobada, TikTok pide usar el entorno Sandbox para el video demo.
4. Decidir correo publico de contacto y ponerlo en `CONTACTO_EMAIL` (Railway) para /terminos y /privacidad.

## Otro pendiente (sesion anterior): fallo de ffmpeg en Railway

- Commit 834ee77 ya muestra el codigo de salida y el error real de ffmpeg. Falta que el usuario reintente publicar un video y pase el mensaje (-9/137 = memoria; "No space left" = disco; otro = formato).
- Idea pendiente: "mejor video de cada plataforma" para la barra.
