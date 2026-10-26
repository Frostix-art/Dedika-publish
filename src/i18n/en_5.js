// Textos que llegan al traductor como nodos sueltos (React parte el texto cuando hay {datos} en medio)
// y párrafos de ayuda que faltaban. Se suman a en_1..en_4; si una clave se repite, gana la última.
export const EN_5 = [
  // Ajustes
  [`(opcional)`, `(optional)`],
  // Acceso y Drive
  [`Con acceso`, `With access`],
  [`de`, `of`],
  [`espacio ilimitado`, `unlimited space`],
  [`en la caché`, `in cache`],
  [`usados en la cuenta`, `used in the account`],
  [`¿Borrar «`, `Delete “`],
  [`» definitivamente?`, `” permanently?`],
  [`¿Mover «`, `Move “`],
  [`» a la papelera de Drive?`, `” to the Drive trash?`],
  [`Suelta para subir a «`, `Drop to upload to “`],
  [`»`, `”`],
  [`esta carpeta`, `this folder`],
  [`cuenta conectada`, `connected account`],
  [`cuentas conectadas`, `connected accounts`],
  [`Falta 1 grupo por conectar su Drive.`, `1 group still needs its Drive connected.`],
  [`Sin Drive no se pueden publicar archivos.`, `Without Drive, files cannot be posted.`],
  // Grupos, calendario, estadísticas, Gema
  [`Ningún grupo coincide con «`, `No group matches “`],
  [`».`, `”.`],
  [`Publicación en`, `Post in`],
  [`completada`, `completed`],
  [`vs. día anterior`, `vs. previous day`],
  [`desde el`, `since`],
  [`Te aviso el`, `I will remind you on`],
  [`(un día antes)`, `(one day before)`],
  // Inicio de sesión y publicar
  [`Para pedir acceso:`, `To request access:`],
  [`Correo que intentó entrar:`, `Email that tried to sign in:`],
  [`Al dar en`, `By clicking`],
  [`aceptas nuestros`, `you agree to our`],
  // Facebook: ayuda para conseguir el ID y el token
  [`en Facebook, abre tu página y entra a Información o Transparencia de la página, o usa Meta Business Suite > Configuración > Información de la página. Son solo números.`,
    `on Facebook, open your page and go to About or Page Transparency, or use Meta Business Suite > Settings > Page information. Numbers only.`],
  [`en developers.facebook.com/tools/explorer elige tu app, genera un token con los permisos pages_show_list, pages_manage_posts y pages_read_engagement (marca tu página) y cámbialo por uno de larga duración. El token de la`,
    `at developers.facebook.com/tools/explorer choose your app, generate a token with the permissions pages_show_list, pages_manage_posts and pages_read_engagement (select your page), and exchange it for a long-lived one. The token of the`],
  [`que sale de ese es el que no vence. No pegues el token de tu usuario.`,
    `that comes out of that one is the one that does not expire. Do not paste your user token.`],
  [`si tu página tiene un Instagram vinculado, agrega también los permisos instagram_basic e instagram_content_publish al generar el token. La app lo detecta sola y te pregunta si quieres agregarlo; no hay que pegar nada más.`,
    `if your page has a linked Instagram, also add the permissions instagram_basic and instagram_content_publish when generating the token. The app detects it on its own and asks if you want to add it; nothing else needs to be pasted.`],
  [`Ya no se puede leer este Instagram con el token de la página (se desvinculó o falta el permiso de Instagram). Arréglalo en Facebook, cambia el token en «Cambiar datos» y pulsa «Probar».`,
    `This Instagram can no longer be read with the page token (it was unlinked or the Instagram permission is missing). Fix it on Facebook, change the token in “Change details” and press “Test”.`],
  [`El token no tiene permiso de Instagram, así que por ahora queda solo Facebook. Genera un token con instagram_basic e instagram_content_publish, cámbialo en «Cambiar datos» y pulsa «Probar»: la app lo vuelve a revisar.`,
    `The token does not have Instagram permission, so for now only Facebook stays. Generate a token with instagram_basic and instagram_content_publish, change it in “Change details” and press “Test”: the app checks it again.`],
  // TikTok (clave de BulkPublish, solo cuentas que ya la tenían)
  [`TikTok se conecta por BulkPublish (app.bulkpublish.com). Allí conecta la cuenta de TikTok del proyecto y crea una API key en la configuración de tu cuenta.`,
    `TikTok connects through BulkPublish (app.bulkpublish.com). There, connect the project's TikTok account and create an API key in your account settings.`],
  [`, así que cada grupo usa la suya.`, `, so each group uses its own.`],
  [`· key terminada en`, `· key ending in`],
  [`BulkPublish solo dice quién es la cuenta (su nombre); no entrega su foto de perfil. Por eso la pones tú. Se recorta en cuadrado, se guarda en este grupo y solo se ve en la app: no cambia nada en TikTok.`,
    `BulkPublish only tells us who the account is (its name); it does not provide its profile photo. That is why you add it yourself. It is cropped to a square, saved in this group and only shown in the app: nothing changes on TikTok.`],
]

const EM = { ene: 'Jan', feb: 'Feb', mar: 'Mar', abr: 'Apr', may: 'May', jun: 'Jun', jul: 'Jul', ago: 'Aug', sep: 'Sep', oct: 'Oct', nov: 'Nov', dic: 'Dec' }

export const PATRONES_5 = [
  [/^API key configurada \(termina en (.+)\)$/, 'API key set (ends in $1)'],
  [/^· Evento: (.+)$/, '· Event: $1'],
  [/^Drive conectado( al grupo «(.+)»)?\. En esa cuenta se creó la carpeta DEDIKA APP\.$/,
    (_, a, g) => `Drive connected${g ? ` to group “${g}”` : ''}. The DEDIKA APP folder was created in that account.`],
  [/^Facebook conectado al grupo «(.+)»\. El token quedó guardado cifrado\. Quedó conectado, pero esto no respondió: (.+)\.$/,
    'Facebook connected to group “$1”. The token was saved encrypted. It was connected, but this did not respond: $2.'],
  [/^Seguidores de (.+) a (.+) entre el (.+) y el (.+)$/, 'Followers from $1 to $2 between $3 and $4'],
  [/^Seguidores nuevos por día, del (.+) al (.+)$/, 'New followers per day, from $1 to $2'],
  [/^([+\-−]?[\d.,]+) en (\d+) días$/, '$1 in $2 days'],
  // Título de la semana del calendario: «26 oct. – 1 nov. 2026» / «26 – 30 oct. 2026»
  [/^(\d+)(?: ([a-z]{3})\.)? – (\d+) ([a-z]{3})\. (\d{4})$/,
    (_, d1, m1, d2, m2, y) => (m1 ? `${EM[m1] || m1} ${d1} – ${EM[m2] || m2} ${d2}, ${y}` : `${EM[m2] || m2} ${d1}–${d2}, ${y}`)],
]
