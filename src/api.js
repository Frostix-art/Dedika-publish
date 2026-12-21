// Cliente de la API. Todas las llamadas van a la misma direccion de la pagina (nada local).
import { subirAGoogle } from './subida.js'

async function pedir(ruta, opciones = {}) {
  const r = await fetch(ruta, { credentials: 'same-origin', ...opciones })
  const cuerpo = await r.json().catch(() => null)
  if (!r.ok) {
    const e = new Error(cuerpo?.error || cuerpo?.message || 'Algo salio mal.')
    e.status = r.status
    e.reautorizar = !!cuerpo?.reautorizar
    throw e
  }
  return cuerpo
}

const enJson = (metodo, datos) => ({ method: metodo, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(datos) })

export const leerConfig = () => pedir('/api/config')
export const leerSesion = () => pedir('/api/auth/me').then((j) => j.usuario)
export const cerrarSesion = () => pedir('/api/auth/logout', { method: 'POST' })
// Cuenta de prueba para quien revisa la app (correo y contraseña de Railway): deja una cookie de sesión de demo, sin Google.
export const entrarDemo = (email, clave) => pedir('/api/auth/demo', enJson('POST', { email, clave }))
// La entrada con Google es una navegacion completa (Google devuelve al usuario a la pagina).
export const IR_A_GOOGLE = '/api/auth/google/start'

// Lista de acceso (solo el administrador): quien puede entrar y quien lo pidio.
export const leerAcceso = () => pedir('/api/acceso')
export const agregarCorreo = (email) => pedir('/api/acceso/correos', enJson('POST', { email }))
export const quitarCorreo = (email) => pedir(`/api/acceso/correos/${encodeURIComponent(email)}`, { method: 'DELETE' })
export const ignorarSolicitud = (email) => pedir(`/api/acceso/solicitudes/${encodeURIComponent(email)}`, { method: 'DELETE' })

export const listarGrupos = () => pedir('/api/grupos').then((j) => j.grupos)
export const crearGrupo = (nombre, redes) => pedir('/api/grupos', enJson('POST', { nombre, redes })).then((j) => j.grupo)
export const cambiarGrupo = (id, cambios) => pedir(`/api/grupos/${encodeURIComponent(id)}`, enJson('PATCH', cambios)).then((j) => j.grupo)
// Elimina el grupo y todas sus conexiones. El servidor exige el nombre exacto (segunda confirmación).
export const eliminarGrupo = (id, confirmarNombre) => pedir(`/api/grupos/${encodeURIComponent(id)}`, enJson('DELETE', { confirmar_nombre: confirmarNombre }))

// Ajustes de la cuenta: la API key de Gemini es opcional y nunca vuelve completa (solo los ultimos 4).
export const leerAjustes = () => pedir('/api/ajustes')
export const guardarGemini = (clave) => pedir('/api/ajustes/gemini', enJson('PUT', { clave })).then((j) => j.gemini)
// Gemini de Dedika (llave de la empresa, solo texto): cupo del dia y una descripcion de prueba segun el estilo elegido.
export const geminiDedikaEstado = () => pedir('/api/gemini-dedika/estado')
export const geminiDedikaDescripcion = (titulo, estilo) => pedir('/api/gemini-dedika/descripcion', enJson('POST', { titulo, estilo }))
export const quitarGemini = () => pedir('/api/ajustes/gemini', { method: 'DELETE' }).then((j) => j.gemini)

// ElevenLabs (voz): clave opcional y interruptor para activar o desactivar la voz sin borrarla.
export const guardarElevenlabs = (clave) => pedir('/api/ajustes/elevenlabs', enJson('PUT', { clave })).then((j) => j.elevenlabs)
export const quitarElevenlabs = () => pedir('/api/ajustes/elevenlabs', { method: 'DELETE' }).then((j) => j.elevenlabs)
export const cambiarVoz = (activa) => pedir('/api/ajustes/voz', enJson('PUT', { activa })).then((j) => j.elevenlabs)
// Tema de la app (claro u oscuro), guardado por usuario.
export const guardarTema = (tema) => pedir('/api/ajustes/tema', enJson('PUT', { tema })).then((j) => j.tema)
// La bienvenida sale una sola vez por cuenta: se guarda en el servidor, no en el navegador.
export const marcarBienvenida = () => pedir('/api/ajustes/bienvenida', { method: 'PUT' })

// Gemini: conversaciones con historial. El modelo es fijo (lo decide el servidor).
export const listarConversaciones = () => pedir('/api/gemini/conversaciones').then((j) => j.conversaciones)
export const crearConversacion = () => pedir('/api/gemini/conversaciones', { method: 'POST' }).then((j) => j.conversacion)
export const leerConversacion = (id) => pedir(`/api/gemini/conversaciones/${encodeURIComponent(id)}`).then((j) => j.mensajes)
export const borrarConversacion = (id) => pedir(`/api/gemini/conversaciones/${encodeURIComponent(id)}`, { method: 'DELETE' })
// Contexto de Gema (como trata a esta persona): nombre con el que la llama, tono e instrucciones libres. Por usuario.
export const leerContexto = () => pedir('/api/gemini/contexto').then((j) => j.contexto)
export const guardarContexto = (datos) => pedir('/api/gemini/contexto', enJson('PUT', datos)).then((j) => j.contexto)
export const restablecerContexto = () => pedir('/api/gemini/contexto', { method: 'DELETE' }).then((j) => j.contexto)
// Zona horaria del navegador: Gemini y los planes la usan para entender "a las 5" y para guardar las horas.
const zonaNavegador = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone } catch { return undefined } }
export const enviarMensaje = (id, texto) => pedir(`/api/gemini/conversaciones/${encodeURIComponent(id)}/mensajes`, enJson('POST', { texto, zona: zonaNavegador() }))
// Propuestas de Gema (publicar, cancelar, marcar): Gemini propone y la persona confirma o descarta en la tarjeta.
export const confirmarPlan = (id, cuerpo = {}) => pedir(`/api/gema/planes/${encodeURIComponent(id)}/confirmar`, enJson('POST', { ...cuerpo, zona: zonaNavegador() }))
export const descartarPlan = (id) => pedir(`/api/gema/planes/${encodeURIComponent(id)}/descartar`, enJson('POST', {}))
export const verPlan = (id) => pedir(`/api/gema/planes/${encodeURIComponent(id)}`)

// Drive de cada grupo (obligatorio). La app no guarda archivos: lista Drive en vivo y la subida va directo a Google.
const g = (id) => encodeURIComponent(id)
export const driveReal = {
  cuentas: () => pedir('/api/drive/cuentas').then((j) => j.cuentas),
  // Conectar es una navegacion completa a Google; al volver, la pagina abre la pantalla Drive.
  conectar: async (grupoId) => { window.location.href = `/api/drive/conectar/${g(grupoId)}`; return null },
  probar: (grupoId) => pedir(`/api/drive/cuentas/${g(grupoId)}/estado`),
  desconectar: (grupoId) => pedir(`/api/drive/cuentas/${g(grupoId)}`, { method: 'DELETE' }).then((j) => j.cuenta),
  carpeta: (grupoId, id) => pedir(`/api/drive/cuentas/${g(grupoId)}/carpeta${id ? `?id=${g(id)}` : ''}`),
  crearCarpeta: (grupoId, padre, nombre) => pedir(`/api/drive/cuentas/${g(grupoId)}/carpetas`, enJson('POST', { padre, nombre })).then((j) => j.carpeta),
  // Vista previa de un video: direccion que el <video> del navegador pide por tramos (la sesion va en la cookie; no se guarda nada).
  vistaUrl: (grupoId, id) => `/api/drive/cuentas/${g(grupoId)}/archivos/${g(id)}/vista`,
  renombrar: (grupoId, id, nombre) => pedir(`/api/drive/cuentas/${g(grupoId)}/archivos/${g(id)}`, enJson('PATCH', { nombre })).then((j) => j.archivo),
  eliminar: (grupoId, id, definitivo = false) => pedir(`/api/drive/cuentas/${g(grupoId)}/archivos/${g(id)}${definitivo ? '?definitivo=1' : ''}`, { method: 'DELETE' }),
  async subir(grupoId, padre, archivo, { onProgreso, senal } = {}) {
    const { url } = await pedir(`/api/drive/cuentas/${g(grupoId)}/subidas`,
      enJson('POST', { padre, nombre: archivo.name, tipo: archivo.type || 'application/octet-stream', tamano: archivo.size }))
    return subirAGoogle(url, archivo, { onProgreso, senal })
  },
  almacenamiento: (grupoId) => pedir(`/api/drive/cuentas/${g(grupoId)}/almacenamiento`),
  vaciar: (grupoId) => pedir(`/api/drive/cuentas/${g(grupoId)}/almacenamiento/vaciar`, { method: 'POST' }),
}

// Facebook de cada grupo: nombre + ID + token de la pagina. El servidor comprueba el token con Facebook, lo guarda cifrado
// y nunca lo devuelve (solo sus ultimos 4 caracteres). conectar y probar devuelven { cuenta, lecturas, instagram }:
// el resultado de cada lectura pequeña y el Instagram vinculado a la pagina (solo detectado, aun no agregado).
export const facebookReal = {
  cuentas: () => pedir('/api/facebook/cuentas').then((j) => j.cuentas),
  conectar: (grupoId, datos) => pedir(`/api/facebook/cuentas/${g(grupoId)}`, enJson('PUT', datos)),
  appPropia: () => pedir('/api/facebook/app').then((j) => j.app),   // app de Meta propia de la persona (si la hay, se usa OAuth)
  conectarOAuth: async (grupoId) => { window.location.href = `/api/facebook/conectar/${g(grupoId)}`; return null },
  paginasOAuth: (grupoId) => pedir(`/api/facebook/oauth/paginas/${g(grupoId)}`).then((j) => j.paginas),
  elegirOAuth: (grupoId, paginaId) => pedir(`/api/facebook/oauth/elegir/${g(grupoId)}`, enJson('POST', { pagina_id: paginaId })),
  probar: (grupoId) => pedir(`/api/facebook/cuentas/${g(grupoId)}/probar`, { method: 'POST' }),
  desconectar: (grupoId) => pedir(`/api/facebook/cuentas/${g(grupoId)}`, { method: 'DELETE' }).then((j) => j.cuenta),
}

// YouTube de cada grupo: el dueño del canal entra con su Google y autoriza (OAuth). Nunca se pide ni se guarda una contraseña;
// el permiso de renovación vive cifrado en el servidor y no vuelve nunca al navegador.
export const youtubeReal = {
  cuentas: () => pedir('/api/youtube/cuentas').then((j) => j.cuentas),
  // Conectar es una navegacion completa a Google; al volver, la pagina abre la pantalla YouTube.
  conectar: async (grupoId) => { window.location.href = `/api/youtube/conectar/${g(grupoId)}`; return null },
  probar: (grupoId) => pedir(`/api/youtube/cuentas/${g(grupoId)}/estado`),
  desconectar: (grupoId) => pedir(`/api/youtube/cuentas/${g(grupoId)}`, { method: 'DELETE' }).then((j) => j.cuenta),
}

// TikTok de cada grupo: se conecta pegando la API key de BulkPublish (una key = una cuenta). El servidor la comprueba, la guarda cifrada
// y nunca la devuelve (solo sus ultimos 4 caracteres). BulkPublish no entrega la foto de perfil: la pone la persona (ponerFoto).
export const tiktokReal = {
  cuentas: () => pedir('/api/tiktok/cuentas').then((j) => j.cuentas),
  conectar: (grupoId, datos) => pedir(`/api/tiktok/cuentas/${g(grupoId)}`, enJson('PUT', datos)), // { cuenta, aviso }
  probar: (grupoId) => pedir(`/api/tiktok/cuentas/${g(grupoId)}/probar`, { method: 'POST' }),   // { cuenta }
  desconectar: (grupoId) => pedir(`/api/tiktok/cuentas/${g(grupoId)}`, { method: 'DELETE' }).then((j) => j.cuenta),
  ponerFoto: (grupoId, foto) => pedir(`/api/tiktok/cuentas/${g(grupoId)}/foto`, enJson('PUT', { foto })).then((j) => j.cuenta),
  quitarFoto: (grupoId) => pedir(`/api/tiktok/cuentas/${g(grupoId)}/foto`, { method: 'DELETE' }).then((j) => j.cuenta),
  borrarMedios: (grupoId) => pedir(`/api/tiktok/cuentas/${g(grupoId)}/borrar-medios`, { method: 'POST' }), // { borrados, quedan }
  conectarOficial: (grupoId) => { window.location.assign(`/api/tiktok/cuenta/iniciar?grupo=${g(grupoId)}`); return new Promise(() => {}) }, // login oficial de TikTok: sale a TikTok y vuelve a /cuenta?tiktok=
  desconectarOficial: (grupoId) => pedir('/api/tiktok/cuenta/desconectar', enJson('POST', { grupo_id: grupoId })),
}

// Instagram de cada grupo: cuelga de la pagina de Facebook y usa su token (no se pega nada). Solo se guarda su ID y usuario.
export const instagramReal = {
  cuentas: () => pedir('/api/instagram/cuentas').then((j) => j.cuentas),
  detectar: (grupoId) => pedir(`/api/instagram/cuentas/${g(grupoId)}/detectar`, { method: 'POST' }).then((j) => j.instagram),
  agregar: (grupoId) => pedir(`/api/instagram/cuentas/${g(grupoId)}`, { method: 'PUT' }).then((j) => j.cuenta),
  quitar: (grupoId) => pedir(`/api/instagram/cuentas/${g(grupoId)}`, { method: 'DELETE' }).then((j) => j.cuenta),
}

// Recordatorios (la campanita): los avisos ya vencidos, los proximos y marcarlos leidos o quitarlos.
export const recordatoriosReal = {
  listar: (zona) => pedir(`/api/recordatorios?zona=${encodeURIComponent(zona || '')}`),
  leido: (id) => pedir(`/api/recordatorios/${encodeURIComponent(id)}/leido`, enJson('POST', {})),
  todosLeidos: (ids) => pedir('/api/recordatorios/leidos', enJson('POST', { ids })),
  archivar: (id) => pedir(`/api/recordatorios/${encodeURIComponent(id)}/archivar`, enJson('POST', {})),
  quitar: (id) => pedir(`/api/recordatorios/${encodeURIComponent(id)}`, { method: 'DELETE' }),
}
export const calendarioReal = (desde, hasta) => pedir(`/api/calendario?desde=${encodeURIComponent(desde)}&hasta=${encodeURIComponent(hasta)}`)

// Pantalla Publicar: publicar o programar un video de Drive en Facebook y YouTube; TikTok va por su ruta oficial (Direct Post).
export const publicarReal = {
  redes: (grupoId) => pedir(`/api/publicar/grupos/${g(grupoId)}/redes`),
  // cuerpo: { cuando?: ISO con zona, facebook?: { descripcion }, youtube?: { titulo, descripcion, tags, privacidad } }
  publicar: (grupoId, archivoId, cuerpo) => pedir(`/api/publicar/grupos/${g(grupoId)}/videos/${g(archivoId)}`, enJson('POST', cuerpo)),
  estado: (grupoId) => pedir(`/api/publicar/grupos/${g(grupoId)}/estado`).then((j) => j.publicaciones),
  cancelar: (grupoId, red, id) => pedir(`/api/publicar/grupos/${g(grupoId)}/${g(red)}/${g(id)}`, { method: 'DELETE' }),
  tiktokCreador: (grupoId) => pedir(`/api/tiktok/cuenta/creador?grupo=${g(grupoId)}`),
  tiktokPublicar: (grupoId, archivoId, ajustes) => pedir('/api/tiktok/cuenta/subir-drive', enJson('POST', { grupo_id: grupoId, archivo_id: archivoId, ...ajustes })),
}
export const estadisticasReal = () => pedir('/api/estadisticas')

// Agentes (llaves de acceso de la persona, guardadas en la base). La llave completa solo llega al crear o rotar.
export const agentesReal = {
  listar: () => pedir('/api/agentes'),
  crear: (datos) => pedir('/api/agentes', enJson('POST', datos)),
  cambiar: (id, cambios) => pedir(`/api/agentes/${g(id)}`, enJson('PATCH', cambios)).then((j) => j.agente),
  revocar: (id) => pedir(`/api/agentes/${g(id)}`, { method: 'DELETE' }),
  actividad: () => pedir('/api/agentes/actividad?limite=50').then((j) => j.actividad),
  // Plan de pago de Agentes (app/agentes_pago.py): comprar abre el pago de Stripe ({url}) o activa el plan con un codigo ({activado}).
  planComprar: (datos) => pedir('/api/agentes/plan/comprar', enJson('POST', datos)),
  planCambiar: (extra) => pedir('/api/agentes/plan/cambiar', enJson('POST', { extra })),
  planPortal: () => pedir('/api/agentes/plan/portal', { method: 'POST' }),
  // App de Meta propia que registro un agente (permiso conectar).
  appFacebook: () => pedir('/api/facebook/app'),
  quitarAppFacebook: () => pedir('/api/facebook/app', { method: 'DELETE' }),
  // Flujos del agente (los mismos que crea el agente por su API): cada llamada devuelve {flujo|flujos, cupo}.
  flujos: (id) => pedir(`/api/agentes/${g(id)}/flujos`),
  crearFlujo: (id, datos) => pedir(`/api/agentes/${g(id)}/flujos`, enJson('POST', datos)),
  cambiarFlujo: (id, fid, datos) => pedir(`/api/agentes/${g(id)}/flujos/${g(fid)}`, enJson('PATCH', datos)),
  pausarFlujo: (id, fid) => pedir(`/api/agentes/${g(id)}/flujos/${g(fid)}/pausar`, { method: 'POST' }),
  activarFlujo: (id, fid) => pedir(`/api/agentes/${g(id)}/flujos/${g(fid)}/activar`, { method: 'POST' }),
  borrarFlujo: (id, fid) => pedir(`/api/agentes/${g(id)}/flujos/${g(fid)}`, { method: 'DELETE' }),
}

// Chat de agentes (Agentes > Chat de agentes): salas grupales, un acceso con rol por agente y los mensajes. La llave de cada acceso solo llega al crearlo o rotarlo.
export const chatAgentesReal = {
  salas: () => pedir('/api/agentes/chat/salas'),
  crearSala: (datos) => pedir('/api/agentes/chat/salas', enJson('POST', datos)).then((j) => j.sala),
  cambiarSala: (sid, cambios) => pedir(`/api/agentes/chat/salas/${g(sid)}`, enJson('PATCH', cambios)).then((j) => j.sala),
  borrarSala: (sid) => pedir(`/api/agentes/chat/salas/${g(sid)}`, { method: 'DELETE' }),
  darAcceso: (sid, datos) => pedir(`/api/agentes/chat/salas/${g(sid)}/miembros`, enJson('POST', datos)),
  cambiarAcceso: (sid, mid, cambios) => pedir(`/api/agentes/chat/salas/${g(sid)}/miembros/${g(mid)}`, enJson('PATCH', cambios)).then((j) => j.miembro),
  rotarAcceso: (sid, mid) => pedir(`/api/agentes/chat/salas/${g(sid)}/miembros/${g(mid)}/rotar`, { method: 'POST' }),
  quitarAcceso: (sid, mid) => pedir(`/api/agentes/chat/salas/${g(sid)}/miembros/${g(mid)}`, { method: 'DELETE' }),
  // despues = seq del ultimo mensaje visto (sin el: los ultimos); devuelve {mensajes, ultimo, estado, miembros?}. conMiembros=false: sin la lista de accesos (sondeo rapido)
  mensajes: (sid, despues, conMiembros = true) => pedir(`/api/agentes/chat/salas/${g(sid)}/mensajes?${despues != null ? `despues=${despues}&` : ''}miembros=${conMiembros ? 1 : 0}`),
  escribir: (sid, datos) => pedir(`/api/agentes/chat/salas/${g(sid)}/mensajes`, enJson('POST', datos)),
}


// Muse Publish (solo administradores): vigila una carpeta de Drive y publica cada video nuevo en Facebook y YouTube.
export const museReal = {
  estado: () => pedir('/api/muse'),
  preparar: () => pedir('/api/muse/preparar', { method: 'POST' }),
  activar: (activo) => pedir('/api/muse/activar', enJson('POST', { activo })),
  revisar: () => pedir('/api/muse/revisar', { method: 'POST' }),
  publicar: (id, redes, forzar = false) => pedir(`/api/muse/videos/${encodeURIComponent(id)}/publicar`, enJson('POST', { redes, forzar })),
  // Facebook con varias paginas: la persona elige cual (mismos pasos que en Mis grupos).
  paginasFacebook: (gid) => pedir(`/api/facebook/oauth/paginas/${encodeURIComponent(gid)}`).then((j) => j.paginas),
  elegirPaginaFacebook: (gid, paginaId) => pedir(`/api/facebook/oauth/elegir/${encodeURIComponent(gid)}`, enJson('POST', { pagina_id: paginaId })),
  // TikTok oficial del grupo de Muse: conectar es una redirección (/api/tiktok/cuenta/iniciar); aquí, quién ve los reels y desconectar.
  privacidadTiktok: (privacidad) => pedir('/api/muse/tiktok/privacidad', enJson('POST', { privacidad })),
  desconectarTiktok: (gid) => pedir('/api/tiktok/cuenta/desconectar', enJson('POST', { grupo_id: gid })),
  // YouTube y Facebook del grupo de Muse: misma ruta de siempre (DELETE), no borra nada en la red.
  desconectarRed: (red, gid) => pedir(`/api/${red}/cuentas/${encodeURIComponent(gid)}`, { method: 'DELETE' }),
}

// Cobro de Organizaciones (app/organizaciones_pago.py): comprar abre el pago de Stripe ({url}) o activa el plan con un codigo ({activado}).
export const organizacionesPagoReal = {
  comprar: (sid, datos) => pedir(`/api/organizaciones/${g(sid)}/comprar`, enJson('POST', datos)),
  cambiar: (sid, extra) => pedir(`/api/organizaciones/${g(sid)}/cambiar`, enJson('POST', { extra })),
  portal: (sid) => pedir(`/api/organizaciones/${g(sid)}/portal`, { method: 'POST' }),
planes: () => pedir('/api/organizaciones/planes'),
cancelar: (datos) => pedir('/api/organizaciones/cancelar', enJson('POST', datos)),
}
