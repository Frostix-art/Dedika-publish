// Que pagina es esta: el publicador (demo de solo lectura para la revision de TikTok) o la app principal.
// Normalmente el publicador vive en /publicador. TEMPORAL (grabacion del demo): si el servidor tiene RAIZ_ES_PUBLICADOR,
// agrega la etiqueta <meta name="dk-raiz" content="publicador"> y las rutas se intercambian: "/" es el publicador y
// "/publicador" la app principal. Una sola regla aqui para que ninguna pantalla decida por su cuenta.
function intercambiadas() {
  try { return document.querySelector('meta[name="dk-raiz"]')?.getAttribute('content') === 'publicador' } catch { return false }
}

const RUTA = window.location.pathname

export const RUTA_PUBLICADOR = intercambiadas() ? '/' : '/publicador'
// La app real (mis cuentas): /cuenta. "/" es la pagina publica de presentacion (la URL fija de TikTok).
export const RUTA_APP = intercambiadas() ? '/publicador' : '/cuenta'
export const ES_PUBLICADOR = intercambiadas() ? RUTA === '/' : /^\/publicador(\/|$)/.test(RUTA)
