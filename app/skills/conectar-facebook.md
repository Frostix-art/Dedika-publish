# Skill: conectar las páginas de Facebook de la persona

Sirve para crear la app de Meta **de la propia persona** y dejar sus páginas conectadas en Dedika. Solo para páginas que ella administra.
Las pantallas de Meta cambian: si algo no coincide, explícale lo que ves y pregúntale antes de seguir.

## Reglas que no se rompen
- Nunca pidas ni escribas su contraseña ni sus códigos. Para iniciar sesión, verificar su identidad o autorizar, pídele que **tome el control** del navegador.
- La clave secreta de la app y los tokens solo van a la API de Dedika. No los repitas en el chat, no los guardes en notas ni en tu memoria y no los dejes en archivos.
- Si Meta pide revisión de la app, verificación del negocio, un documento o un pago, **detente** y cuéntaselo.
- No cambies nada de sus páginas ni de otras apps suyas.
- No reemplaces una página que ya esté conectada: si la API responde 409, explícaselo y que ella la quite.
- Cambiar la app de Meta registrada solo con su confirmación expresa: dile cuál es la actual y cuál será la nueva, y avisa que las páginas ya conectadas siguen con el token de la app vieja (dejarán de publicar si esa app se borra).

## Antes de empezar
1. `GET /api/agente/v1/yo`: necesitas el permiso `conectar` y un grupo que use Facebook.
2. `GET /api/agente/v1/facebook/app`: trae `datos_para_meta` (dominio, dirección de retorno, políticas y permisos). Si `registrada` es true, la app ya existe: úsala y salta a la sección 4.
3. Pregúntale qué página va en cada grupo (una página solo puede estar en un grupo) y si quiere Instagram.
4. **Revisa a qué portafolio comercial pertenece cada página. No lo asumas ni lo deduzcas del nombre: compruébalo.** Abre `https://business.facebook.com/settings`, elige el portafolio, ve a Cuentas → Páginas y busca la página; o abre la página en Meta Business Suite y mira el `business_id` de la dirección. Una persona puede tener varios portafolios y la misma página solo aparece en el suyo. Anota el nombre del portafolio, dile cuál encontraste y confírmalo con ella antes de crear nada. Si la página no sale en ninguno, o sale en más de uno, detente y pregúntale.

## 1. Crear la app
1. Abre `https://developers.facebook.com` en tu navegador y pídele que inicie sesión.
2. Si no tiene cuenta de desarrollador, que la registre ella (Meta puede pedir teléfono o correo).
3. Pregúntale el nombre de la app. Correo de contacto: el suyo.
4. Crea una app de negocio para administrar páginas que permita agregar **Facebook Login**. Cuando Meta pregunte por el portafolio comercial, elige **el que comprobaste en «Antes de empezar»**, nunca el que salga por defecto. Al terminar, confirma en la app (Configuración → Básica, campo del portafolio) que quedó en ese. No debería hacer falta verificar un negocio para páginas propias.

## 2. Configurarla
Con los valores de `datos_para_meta`:
- Dominio de la app: `dominio`.
- Política de privacidad: `privacidad_url`. Términos: `terminos_url`. Instrucciones de borrado de datos: `borrado_datos_url`. Elige una categoría.
- En Facebook Login, URI de redireccionamiento de OAuth válido: `redirect_uri` (exacto).
- Agrega **todos** los permisos de `permisos` (si falta alguno, «Conectar con Facebook» puede fallar).
- Pasa la app a **Publicado (Live)**. En modo desarrollo lo publicado solo lo ven quienes tienen un rol en la app.

## 3. Registrar la app en Dedika
1. En Configuración básica, pídele que muestre la clave secreta (Meta le pide su contraseña).
2. `PUT /api/agente/v1/facebook/app` con `{"app_id": "...", "app_secret": "..."}`.
3. Si ya hab?a otra app y la API responde 409, confirma con la persona que quiere cambiarla y repite con `"reemplazar": true`. La respuesta trae `paginas_conectadas` y un `aviso`: cu?ntaselo. No borres la app vieja de Meta hasta reconectar esas p?ginas.

Desde aquí el botón «Conectar con Facebook» de sus grupos usa su app.

## 4. Conectar la página (OAuth: camino normal)
**No generes tokens a mano si no hace falta.** Con la app registrada, la página se conecta por OAuth desde Dedika:
1. Abre su grupo en Dedika (Mis grupos) y pulsa «Conectar con Facebook». Pídele que **tome el control** para autorizar.
2. En el diálogo de Meta debe **marcar expresamente su página** (y su Instagram si lo pidió). Si la página no aparece, casi siempre es el portafolio equivocado: vuelve a «Antes de empezar», paso 4, y compruébalo en vez de seguir probando.
3. Dedika guarda el token de la página sola. Salta a la sección 6.

## 4b. Respaldo: sacar el token a mano (solo si el OAuth falla)
Úsalo únicamente si el OAuth no deja conectar la página después de revisar el portafolio.
1. En el Explorador de la API Graph elige su app, marca los permisos y genera un token de usuario. Ella autoriza y marca sus páginas.
2. Cámbialo por uno de larga duración (botón de extender en el Depurador de tokens, o `oauth/access_token` con `grant_type=fb_exchange_token`).
3. Con el token largo, pide `me/accounts`: cada página trae su `id` y su `access_token`.
4. Comprueba en el Depurador de tokens que el de la página es de tipo **Page** y **no vence**.

## 5. Conectarlo al grupo (solo si usaste el respaldo 4b)
`POST /api/agente/v1/grupos/{grupo_id}/facebook` con `{"pagina_id": "...", "token": "...", "instagram": true}`.
- `vencimiento` debe decir `no_vence`. Si dice `sin_comprobar`, revisa que registraste la misma app que generó el token.
- Si pidió Instagram y `instagram.agregado` es false, dile por qué (`instagram.estado` o `instagram.aviso`).

## 6. Terminar
1. Cierra las pestañas con la clave o los tokens.
2. Dile que quedó listo, que abra su grupo en Dedika y pulse **Probar** en Facebook.
3. Pídele que, con la primera publicación, compruebe desde una cuenta sin rol en la app que se ve.
4. Para otra página puede usar «Conectar con Facebook» en ese otro grupo, o pedirte que repitas las secciones 4 y 5.

## 7. Publicar en Instagram (si lo pidió)
1. Instagram no se conecta aparte: usa la página de Facebook del grupo. Comprueba con `GET /api/agente/v1/grupos/{grupo_id}/facebook` que `instagram.agregado` sea true; si no, dile por qué (`instagram.estado` o `instagram.aviso`) y que lo agregue en Dedika (Facebook del grupo → Instagram).
2. Tu llave necesita el permiso `publicar_instagram` (además de `crear`). Si no lo tiene, dile que cree otra llave con ese permiso: tú no puedes dártelo.
3. Para publicar: `POST /api/agente/v1/grupos/{grupo_id}/publicaciones` con `{"archivo_id": "...", "instagram": {"descripcion": "..."}}`. Sube el video como Reel y sale YA: Instagram no se programa todavía (con `cuando` da 400).
4. Tarda unos minutos en procesarse. Revisa con `GET .../publicaciones?red=instagram`: cuando sale trae `url`. Si queda `sin_confirmar`, no vuelvas a publicarlo: dile que lo revise en Instagram primero.
