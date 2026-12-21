import { useEffect, useMemo, useRef, useState } from 'react'
import { Bot, Building2, CalendarDays, ChartColumn, Clapperboard, Cloud, Ghost, Home as Casa, LogOut, Moon, Search, Send, Settings, Sparkles, Sun, Users } from 'lucide-react'
import { guardarTema } from '../api.js'
import { aplicarTema, leerTema } from '../tema.js'
import { calendarioReal, cambiarGrupo, cambiarVoz, cerrarSesion, crearGrupo, driveReal, eliminarGrupo, estadisticasReal, facebookReal, guardarElevenlabs, guardarGemini, instagramReal, leerAjustes, listarGrupos, publicarReal, quitarElevenlabs, quitarGemini, tiktokReal, youtubeReal } from '../api.js'
import { crearDriveDemo } from '../driveDemo.js'
import { crearPublicarDemo } from '../publicarDemo.js'
import { calendarioDemo } from '../calendarioDemo.js'
import { estadisticasDemo } from '../estadisticasDemo.js'
import { crearMetaDemo } from '../facebookDemo.js'
import { crearTiktokDemo } from '../tiktokDemo.js'
import { crearYoutubeDemo } from '../youtubeDemo.js'
import { useDemoEstado } from '../demoDb.js'
import { REDES } from '../components/Iconos.jsx'
import logoDedika from '../assets/logo-dedika.png'
import IndicadorSubidas from '../components/IndicadorSubidas.jsx'
import Campanita from '../components/Campanita.jsx'
import Cielo, { useEscena, RelojPrueba } from '../components/CieloDelDia.jsx'
import { subidas } from '../subidas.js'
import Ajustes from './Ajustes.jsx'
import Panel from './Panel.jsx'
import Calendario from './Calendario.jsx'
import Publicar from './Publicar.jsx'
import Estadisticas from './Estadisticas.jsx'
import Drive from './Drive.jsx'
import FacebookConfig from './FacebookConfig.jsx'
import Gemini from './Gemini.jsx'
import GeminiSetup from './GeminiSetup.jsx'
import { GEMINI_OCULTO, MUSE_OCULTO } from '../ocultas.js'
import MisGrupos from './MisGrupos.jsx'
import TiktokConfig from './TiktokConfig.jsx'
import YoutubeConfig from './YoutubeConfig.jsx'
import CrearGrupo from './CrearGrupo.jsx'
import MusePublish, { CLAVE_VUELTA_MUSE } from './MusePublish.jsx'
import Agentes from './Agentes.jsx'
import Organizaciones from './ChatAgentes.jsx'

// Google devuelve al usuario a /?youtube=ok&grupo=... o /?youtube=error&motivo=... al terminar de conectar un canal.
function leerRetornoYoutube() {
  const p = new URLSearchParams(window.location.search)
  const estado = p.get('youtube')
  if (estado !== 'ok' && estado !== 'error') return null
  return { tipo: estado, grupo: p.get('grupo') || null, motivo: p.get('motivo') || null }
}

// Google devuelve al usuario a /?drive=ok&grupo=... o /?drive=error&motivo=... al terminar de conectar un Drive.
function leerRetornoDrive() {
  const p = new URLSearchParams(window.location.search)
  const estado = p.get('drive')
  if (estado !== 'ok' && estado !== 'error') return null
  return { tipo: estado, grupo: p.get('grupo') || null, motivo: p.get('motivo') || null }
}

// Facebook devuelve al usuario a /?facebook=ok|elegir&grupo=... o /?facebook=error&motivo=...
function leerRetornoFacebook() {
  const p = new URLSearchParams(window.location.search)
  const estado = p.get('facebook')
  if (estado !== 'ok' && estado !== 'error' && estado !== 'elegir') return null
  return { tipo: estado, grupo: p.get('grupo') || null, motivo: p.get('motivo') || null }
}

// TikTok devuelve al usuario a /cuenta?tiktok=ok o /cuenta?tiktok=<motivo> al terminar (o cancelar) de conectar la cuenta de un grupo.
function leerRetornoTiktok() {
  const p = new URLSearchParams(window.location.search)
  const estado = p.get('tiktok')
  if (!estado) return null
  return estado === 'ok' ? { tipo: 'ok' } : { tipo: 'error', motivo: estado }
}

// Stripe devuelve al usuario a /cuenta?org=ok&sala=... (pagó) o /cuenta?org=cancelado: se abre Organizaciones, que lee el aviso.
const ORG_RETORNO = (() => { try { return ['ok', 'cancelado'].includes(new URLSearchParams(window.location.search).get('org')) } catch { return false } })()

// Stripe devuelve al usuario a /cuenta?agentes=ok (pagó el plan de Agentes) o /cuenta?agentes=cancelado: se abre Agentes, que lee el aviso.
const AGENTES_RETORNO = (() => { try { return ['ok', 'cancelado'].includes(new URLSearchParams(window.location.search).get('agentes')) } catch { return false } })()

// Prueba local (`npm run dev`, botón de modo prueba): empieza VACÍA, sin grupos ni cuentas, y lo que hagas se guarda en la base local.
// Si alguna vez quieres ver Inicio con grupos y cuentas de ejemplo, entra con /cuenta?ejemplo=1 (solo cuenta si la base está vacía).
const muestraPanel = (usuario) => {
  try { return !!usuario.demo && new URLSearchParams(window.location.search).get('ejemplo') === '1' } catch { return false }
}
const GRUPOS_MUESTRA = [
  { id: 'm1', nombre: 'Cine Express', redes: ['facebook', 'tiktok', 'youtube', 'drive'] },
  { id: 'm2', nombre: 'La Receta del Día', redes: ['facebook', 'tiktok', 'drive'] },
  { id: 'm3', nombre: 'Así se hace', redes: ['tiktok', 'youtube', 'drive'] },
]
const cuentaMuestra = (grupo, estado = 'conectado') => ({ grupo_id: grupo, conectado: true, estado })

// Al recargar la página la app se queda en la vista donde estabas (por pestaña). Solo se restauran las vistas que se pueden
// abrir sin contexto previo; facebook/youtube/tiktok/crear dependen de un grupo elegido y vuelven a Inicio.
const CLAVE_VISTA = `dk_vista:${window.location.pathname}`
// Agentes: en el servidor local (npm run dev) lo ve cualquiera; en producción SOLO el admin (pruebas del dueño, hasta cerrar pagos y suscripciones).
const AGENTES_EN_PRUEBA = import.meta.env.MODE === 'development'
const VISTAS_RESTAURABLES = ['home', 'grupos', 'publicar', 'calendario', 'estadisticas', 'drive', ...(GEMINI_OCULTO ? [] : ['gemini']), 'ajustes', ...(MUSE_OCULTO ? [] : ['muse']), 'agentes', 'organizaciones']
function leerVistaGuardada() {
  try {
    const v = window.sessionStorage.getItem(CLAVE_VISTA)
    return VISTAS_RESTAURABLES.includes(v) ? v : null
  } catch { return null }
}

const BOTON_NEGRO = 'h-12 w-48 bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'

// Home: bienvenida corta. Con grupos lleva a "Mis grupos"; sin grupos invita a crear el primero.
function Home({ grupos, cargando, onNuevo, onVer }) {
  if (cargando) return <div className="flex-1" />
  const hay = grupos.length > 0
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
      <h1 className="max-w-md text-3xl font-medium leading-tight tracking-tight sm:text-4xl">
        {hay ? 'Bienvenido a Dedika' : 'Aún no hay cuentas conectadas'}
      </h1>
      <p className="mt-5 max-w-sm text-sm font-light leading-relaxed text-[#333]">
        {hay ? 'Entra a Mis grupos para ver y conectar tus cuentas.' : 'Crea tu primer grupo de cuentas para empezar a programar y publicar tu contenido.'}
      </p>
      <button type="button" onClick={hay ? onVer : onNuevo} className={`mt-10 ${BOTON_NEGRO}`}>
        {hay ? 'Mis grupos' : 'Crear grupo'}
      </button>
    </div>
  )
}

// Foto de la cuenta de Google de quien entra; si no hay, su inicial.
function Avatar({ usuario, size = 40 }) {
  const [rota, setRota] = useState(false)
  const letra = String(usuario.nombre || usuario.email || '?').trim()[0]?.toUpperCase() || '?'
  if (usuario.foto && !rota) {
    return <img src={usuario.foto} alt="" referrerPolicy="no-referrer" onError={() => setRota(true)} width={size} height={size} className="shrink-0 rounded-full object-cover" style={{ width: size, height: size }} />
  }
  return <span aria-hidden="true" style={{ width: size, height: size }} className="flex shrink-0 items-center justify-center rounded-full bg-brand-soft text-sm font-semibold text-brand">{letra}</span>
}

export default function Inicio({ usuario, onSalir }) {
  const [saliendo, setSaliendo] = useState(false)
  const [tema, setTema] = useState(leerTema)
  function alternarTema() {
    const nuevo = aplicarTema(tema === 'oscuro' ? 'claro' : 'oscuro')
    setTema(nuevo)
    if (!usuario.demo) guardarTema(nuevo).catch(() => {}) // si falla el servidor, igual queda en este navegador
  }
  const escena = useEscena()
  const verAgentes = AGENTES_EN_PRUEBA || (!usuario.demo && (usuario.rol === 'admin' || !!usuario.agentes_abiertos))
  const [grupos, setGrupos] = useDemoEstado('prueba.grupos', () => (muestraPanel(usuario) ? GRUPOS_MUESTRA : []), !!usuario.demo)
  const [cargando, setCargando] = useState(!usuario.demo)
  const [errorCarga, setErrorCarga] = useState(false)
  const [driveRetorno] = useState(leerRetornoDrive) // al volver de Google con la cuenta de Drive conectada
  const [ytRetorno] = useState(leerRetornoYoutube)   // al volver de Google con el canal de YouTube conectado
  const [fbRetorno] = useState(leerRetornoFacebook) // al volver de Facebook
  const [ttRetorno] = useState(leerRetornoTiktok)   // al volver de TikTok (solo lo usa Muse Publish)
  // Muse Publish: si la persona salió a conectar una cuenta DESDE esa pantalla, al volver se abre de nuevo (no Mis grupos).
  const [vueltaMuse] = useState(() => {
    try { return !MUSE_OCULTO && window.sessionStorage.getItem(CLAVE_VUELTA_MUSE) === '1' && !!(driveRetorno || ytRetorno || fbRetorno || ttRetorno) } catch { return false }
  })
  useEffect(() => { try { window.sessionStorage.removeItem(CLAVE_VUELTA_MUSE) } catch { /* sin almacenamiento */ } }, [])
  const avisoMuse = vueltaMuse
    ? (driveRetorno && { ...driveRetorno, red: 'drive' }) || (ytRetorno && { ...ytRetorno, red: 'youtube' }) || (fbRetorno && { ...fbRetorno, red: 'facebook' }) || (ttRetorno && { ...ttRetorno, red: 'tiktok' })
    : null
  const [vista, setVista] = useState(ORG_RETORNO ? 'organizaciones' : AGENTES_RETORNO ? 'agentes' : vueltaMuse ? 'muse' : driveRetorno ? 'drive' : ytRetorno ? 'youtube' : fbRetorno ? 'facebook' : ttRetorno ? 'tiktok' : (leerVistaGuardada() || 'home')) // 'home' | 'grupos' | 'crear' | 'ajustes' | 'gemini' | 'drive' | 'facebook' | 'youtube' | 'muse'
  useEffect(() => { try { window.sessionStorage.setItem(CLAVE_VISTA, vista) } catch { /* sin almacenamiento: no se recuerda la vista */ } }, [vista])
  // Atrás/adelante del navegador: cada pantalla es una entrada del historial (misma URL, sin tocar la ruta). La primera se reemplaza, las demás se agregan.
  const vistaInicial = useRef(vista)
  const primeraVista = useRef(true)
  useEffect(() => {
    const actual = window.history.state?.dkVista
    if (primeraVista.current) { primeraVista.current = false; window.history.replaceState({ ...(window.history.state || {}), dkVista: vista }, ''); return }
    if (actual !== vista) window.history.pushState({ dkVista: vista }, '')
  }, [vista])
  useEffect(() => {
    const alVolver = (e) => setVista(e.state?.dkVista || vistaInicial.current)
    window.addEventListener('popstate', alVolver)
    return () => window.removeEventListener('popstate', alVolver)
  }, [])
  useEffect(() => { if ((vista === 'agentes' || vista === 'organizaciones') && !verAgentes) setVista('home') }, [vista, verAgentes]) // Agentes solo para admin: si no corresponde, vuelve a Inicio
  const [gemini, setGemini] = useDemoEstado('prueba.gemini', { configurada: false, ultimos4: null }, !!usuario.demo)
  const [voz, setVoz] = useDemoEstado('prueba.voz', { configurada: false, ultimos4: null, activa: true }, !!usuario.demo)
  const [ajustesListos, setAjustesListos] = useState(!!usuario.demo)
  // Drive (obligatorio por grupo). En demo vive en memoria; en Railway es la API real.
  const driveApi = useMemo(() => (usuario.demo ? crearDriveDemo() : driveReal), [usuario.demo])
  const [cuentasDrive, setCuentasDrive] = useDemoEstado('prueba.cuentasDrive', [], !!usuario.demo)
  const [driveListo, setDriveListo] = useState(!!usuario.demo)
  const [driveAbrir, setDriveAbrir] = useState(null)
  // Calendario: en demo se inventa a partir de los grupos; en Railway lee la API. Cambia solo si cambian los grupos (en demo).
  const leerCalendario = useMemo(() => (usuario.demo ? calendarioDemo(grupos, muestraPanel(usuario)) : calendarioReal), [usuario, grupos])
  // Estadísticas: en demo se inventan a partir de los grupos; en Railway lee la API.
  const leerEstadisticas = useMemo(() => (usuario.demo ? estadisticasDemo(grupos, muestraPanel(usuario)) : estadisticasReal), [usuario, grupos])
  // Facebook (opcional por grupo): nombre + ID + token de la pagina. Instagram cuelga de esa pagina y usa su token.
  // En demo viven en memoria (comparten estado); en Railway son la API real.
  const meta = useMemo(() => (usuario.demo ? crearMetaDemo() : { facebook: facebookReal, instagram: instagramReal }), [usuario.demo])
  const facebookApi = meta.facebook
  const instagramApi = meta.instagram
  const [cuentasFb, setCuentasFb] = useDemoEstado('prueba.cuentasFb', () => (muestraPanel(usuario) ? [cuentaMuestra('m1'), cuentaMuestra('m2', 'reautorizar')] : []), !!usuario.demo)
  const [cuentasIg, setCuentasIg] = useDemoEstado('prueba.cuentasIg', [], !!usuario.demo)
  const [fbListo, setFbListo] = useState(!!usuario.demo)
  const [fbAbrir, setFbAbrir] = useState(fbRetorno?.grupo || null)
  // YouTube (opcional por grupo): el dueño del canal autoriza con su Google. En demo vive en memoria.
  const ytApi = useMemo(() => (usuario.demo ? crearYoutubeDemo() : youtubeReal), [usuario.demo])
  const [cuentasYt, setCuentasYt] = useDemoEstado('prueba.cuentasYt', () => (muestraPanel(usuario) ? [cuentaMuestra('m1'), cuentaMuestra('m3')] : []), !!usuario.demo)
  const [ytListo, setYtListo] = useState(!!usuario.demo)
  // TikTok (opcional por grupo): API key de BulkPublish de cada cuenta, guardada cifrada. La foto de perfil la pone la persona.
  const ttApi = useMemo(() => (usuario.demo ? crearTiktokDemo() : tiktokReal), [usuario.demo])
  const publicarApi = useMemo(() => (usuario.demo ? crearPublicarDemo() : publicarReal), [usuario.demo])
  // En el demo TikTok arranca desconectado: se conecta con el login oficial (Sandbox) desde Publicar.
  const [cuentasTt, setCuentasTt] = useDemoEstado('prueba.cuentasTt', [], !!usuario.demo)
  const [ttListo, setTtListo] = useState(!!usuario.demo)
  const [ttAbrir, setTtAbrir] = useState(null)

  useEffect(() => {
    if (usuario.demo) return
    ttApi.cuentas().then(setCuentasTt).catch(() => {}).finally(() => setTtListo(true))
  }, [usuario.demo, ttApi])

  useEffect(() => {
    if (usuario.demo) return
    ytApi.cuentas().then(setCuentasYt).catch(() => {}).finally(() => setYtListo(true))
  }, [usuario.demo, ytApi])

  useEffect(() => {
    if (ytRetorno) window.history.replaceState(null, '', window.location.pathname) // limpia ?youtube=... de la barra
  }, [ytRetorno])

  useEffect(() => {
    if (fbRetorno) window.history.replaceState(null, '', window.location.pathname) // limpia ?facebook=... de la barra
  }, [fbRetorno])

  useEffect(() => {
    if (usuario.demo) return
    facebookApi.cuentas().then(setCuentasFb).catch(() => {}).finally(() => setFbListo(true))
    instagramApi.cuentas().then(setCuentasIg).catch(() => {})
  }, [usuario.demo, facebookApi, instagramApi])

  useEffect(() => {
    if (driveRetorno) window.history.replaceState(null, '', window.location.pathname) // limpia ?drive=... de la barra
  }, [driveRetorno])

  useEffect(() => {
    if (usuario.demo) return
    driveApi.cuentas().then(setCuentasDrive).catch(() => {}).finally(() => setDriveListo(true))
  }, [usuario.demo, driveApi])

  useEffect(() => {
    if (usuario.demo) return // el modo demo no tiene servidor: los grupos viven solo en memoria
    listarGrupos().then(setGrupos).catch(() => setErrorCarga(true)).finally(() => setCargando(false))
    leerAjustes().then((a) => { setGemini(a.gemini); if (a.elevenlabs) setVoz(a.elevenlabs); if (a.tema) setTema(aplicarTema(a.tema)) }).catch(() => {}).finally(() => setAjustesListos(true))
  }, [usuario.demo])

  async function salir() {
    if (subidas.hayPendientes() && !window.confirm('Hay subidas a Drive en curso. Si sales, se cancelan. ¿Salir de todos modos?')) return
    subidas.cancelarTodo() // la cola es de esta persona: no debe quedarle a la siguiente que entre en este navegador
    setSaliendo(true)
    try { window.sessionStorage.removeItem(CLAVE_VISTA) } catch { /* sin almacenamiento */ }
    try { await cerrarSesion() } catch { /* sin servidor en local: igual se sale */ } finally { onSalir() }
  }

  async function guardarClave(clave) {
    if (usuario.demo) { setGemini({ configurada: true, ultimos4: clave.slice(-4) }); return }
    setGemini(await guardarGemini(clave))
  }
  async function quitarClave() {
    if (usuario.demo) { setGemini({ configurada: false, ultimos4: null }); return }
    setGemini(await quitarGemini())
  }

  // Voz (ElevenLabs): clave opcional y interruptor para activarla o apagarla.
  async function guardarClaveVoz(clave) {
    if (usuario.demo) { setVoz({ configurada: true, ultimos4: clave.slice(-4), activa: true }); return }
    setVoz(await guardarElevenlabs(clave))
  }
  async function quitarClaveVoz() {
    if (usuario.demo) { setVoz((v) => ({ ...v, configurada: false, ultimos4: null })); return }
    setVoz(await quitarElevenlabs())
  }
  async function alternarVoz(activa) {
    if (usuario.demo) { setVoz((v) => ({ ...v, activa })); return }
    setVoz(await cambiarVoz(activa))
  }

  async function crear(nombre, redes, claveGemini) {
    if (claveGemini) await guardarClave(claveGemini) // si la clave no sirve, falla aquí y el grupo no se crea
    let g
    if (usuario.demo) {
      const repetido = grupos.some((x) => x.nombre.toLowerCase() === (nombre || 'Mi grupo').toLowerCase())
      if (repetido) throw new Error('Ya tienes un grupo con ese nombre.')
      g = { id: 'demo-' + Date.now(), nombre: nombre || 'Mi grupo', redes: [...REDES.map((r) => r.id).filter((id) => redes.includes(id)), 'drive'] }
    } else {
      g = await crearGrupo(nombre, redes)
    }
    setGrupos((v) => [...v, g])
    irADrive(g.id) // Drive es obligatorio: el grupo recién creado pasa directo a conectar su Drive
  }

  async function guardarGrupo(id, cambios) {
    let g
    if (usuario.demo) {
      const actual = grupos.find((x) => x.id === id)
      const nombre = cambios.nombre || 'Mi grupo'
      if (grupos.some((x) => x.id !== id && x.nombre.toLowerCase() === nombre.toLowerCase())) throw new Error('Ya tienes un grupo con ese nombre.')
      // Instagram no se elige: se conserva mientras el grupo siga usando Facebook y se va si se quita Facebook.
      const conserva = actual.redes.includes('instagram') && cambios.redes.includes('facebook')
      g = { ...actual, nombre, redes: [...REDES.map((r) => r.id).filter((r) => cambios.redes.includes(r)), ...(conserva ? ['instagram'] : []), 'drive'] }
      if (!conserva && actual.redes.includes('instagram')) setCuentasIg((v) => v.filter((x) => x.grupo_id !== id))
      if (!cambios.redes.includes('facebook')) setCuentasFb((v) => v.filter((x) => x.grupo_id !== id)) // sin Facebook, su página y su Instagram se van
      if (!cambios.redes.includes('tiktok')) setCuentasTt((v) => v.filter((x) => x.grupo_id !== id)) // sin TikTok, su cuenta, su key y su foto se van
    } else {
      g = await cambiarGrupo(id, cambios)
      if (!g.redes.includes('tiktok')) setCuentasTt((v) => v.filter((x) => x.grupo_id !== id)) // el servidor ya olvidó la cuenta
    }
    setGrupos((v) => v.map((x) => (x.id === id ? g : x)))
  }

  // Elimina el grupo y todo lo suyo. En el servidor ya se borraron sus conexiones; aquí se limpia lo que la pantalla tenía de ese grupo.
  async function borrarGrupo(id, confirmarNombre) {
    if (!usuario.demo) await eliminarGrupo(id, confirmarNombre)
    const fuera = (v) => v.filter((x) => x.grupo_id !== id)
    setCuentasDrive(fuera)
    setCuentasFb(fuera)
    setCuentasIg(fuera)
    setCuentasYt(fuera)
    setCuentasTt(fuera)
    setGrupos((v) => v.filter((x) => x.id !== id))
  }

  const itemMenu = (activo) => `relative flex shrink-0 items-center gap-3 whitespace-nowrap rounded-xl px-4 py-3 text-left text-[15px] transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand lg:w-full ${activo ? 'bg-brand-soft font-semibold text-brand before:absolute before:inset-y-2.5 before:left-0 before:w-1 before:rounded-full before:bg-brand' : 'text-slate hover:bg-canvas hover:text-navy'}`
  const [busqueda, setBusqueda] = useState('')
  const alBuscar = (texto) => { setBusqueda(texto); if (texto.trim() && vista !== 'grupos') setVista('grupos') }
  const enGrupos = vista === 'grupos' || vista === 'crear' || vista === 'facebook' || vista === 'youtube' || vista === 'tiktok'
  const conCielo = vista === 'home' && (cargando || grupos.length > 0) // el cielo y el panel solo en Inicio; sin grupos queda la invitación a crear el primero
  const driveConectado = (grupoId) => cuentasDrive.some((c) => c.grupo_id === grupoId && c.conectado)
  const faltaDrive = driveListo && grupos.some((g) => !driveConectado(g.id))
  const irADrive = (grupoId) => { setDriveAbrir(grupoId); setVista('drive') }
  // El circulo de Facebook solo se marca si la pagina esta conectada Y el token sigue valido.
  const facebookConectado = (grupoId) => cuentasFb.some((c) => c.grupo_id === grupoId && c.conectado && c.estado === 'conectado')
  const irAFacebook = (grupoId) => { setFbAbrir(grupoId); setVista('facebook') }
  // YouTube se marca cuando el canal está conectado y el permiso sigue válido.
  const youtubeConectado = (grupoId) => cuentasYt.some((c) => c.grupo_id === grupoId && c.conectado && c.estado === 'conectado')
  const irAYoutube = () => setVista('youtube')
  // TikTok se marca cuando la cuenta está conectada y su key sigue válida.
  const tiktokConectado = (grupoId) => cuentasTt.some((c) => c.grupo_id === grupoId && c.conectado && c.estado === 'conectado')
  const irATiktok = (grupoId) => { setTtAbrir(grupoId); setVista('tiktok') }
  // Instagram se marca igual: agregado y con el token de la página aún válido.
  // Foto real de la cuenta conectada en cada red (Instagram no tiene: queda su icono). Sin conexion no hay foto.
const fotoDe = (grupoId, red) => {
  const lista = { facebook: cuentasFb, youtube: cuentasYt, tiktok: cuentasTt, drive: cuentasDrive }[red]
  return (lista || []).find((c) => c.grupo_id === grupoId && c.conectado && c.foto)?.foto || null
}

// Imagen de la pagina del grupo (cuadro grande): la de Facebook; si no hay, la de TikTok o la de YouTube.
const fotoPagina = (grupoId) => ['facebook', 'tiktok', 'youtube'].map((r) => fotoDe(grupoId, r)).find(Boolean) || null

const instagramConectado = (grupoId) => cuentasIg.some((c) => c.grupo_id === grupoId && c.conectado && c.estado === 'conectado')
  // Agregar o quitar Instagram cambia las redes del grupo (el servidor ya lo hizo; aquí solo se refleja en pantalla).
  const ponerRedInstagram = (grupoId, activo) => setGrupos((v) => v.map((g) => {
    if (g.id !== grupoId) return g
    const sin = g.redes.filter((r) => r !== 'instagram')
    if (!activo) return { ...g, redes: sin }
    const i = sin.indexOf('drive')
    return { ...g, redes: i < 0 ? [...sin, 'instagram'] : [...sin.slice(0, i), 'instagram', ...sin.slice(i)] }
  }))

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-navy lg:flex-row">
      <aside className="flex shrink-0 flex-col border-b border-edge bg-white lg:sticky lg:top-0 lg:h-screen lg:w-64 lg:border-b-0 lg:border-r">
        <div className="flex h-16 items-center gap-3 px-5 lg:h-20 lg:px-6">
          <img src={logoDedika} alt="Dedika Studio" className="logo-dedika h-12 w-auto lg:h-14" />
        </div>
        <nav aria-label="Menú principal" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-1 lg:flex-col lg:overflow-visible lg:pt-2">
          <button type="button" onClick={() => setVista('home')} aria-current={vista === 'home' ? 'page' : undefined} className={itemMenu(vista === 'home')}>
            <Casa size={20} strokeWidth={1.8} aria-hidden="true" /><span>Inicio</span>
          </button>
          <button type="button" onClick={() => setVista('grupos')} aria-current={enGrupos ? 'page' : undefined} className={itemMenu(enGrupos)}>
            <Users size={20} strokeWidth={1.8} aria-hidden="true" /><span>Mis grupos</span>
          </button>
          <button type="button" onClick={() => setVista('publicar')} aria-current={vista === 'publicar' ? 'page' : undefined} className={itemMenu(vista === 'publicar')}>
            <Send size={20} strokeWidth={1.8} aria-hidden="true" /><span>Publicar</span>
          </button>
          <button type="button" onClick={() => setVista('calendario')} aria-current={vista === 'calendario' ? 'page' : undefined} className={itemMenu(vista === 'calendario')}>
            <CalendarDays size={20} strokeWidth={1.8} aria-hidden="true" /><span>Calendario</span>
          </button>
          <button type="button" onClick={() => setVista('estadisticas')} aria-current={vista === 'estadisticas' ? 'page' : undefined} className={itemMenu(vista === 'estadisticas')}>
            <ChartColumn size={20} strokeWidth={1.8} aria-hidden="true" /><span>Estadísticas</span>
          </button>
          {/* Drive: obligatorio en cada grupo. El punto avisa que todavía hay grupos sin Drive conectado. */}
          <button type="button" onClick={() => { setDriveAbrir(null); setVista('drive') }} aria-current={vista === 'drive' ? 'page' : undefined} className={itemMenu(vista === 'drive')}>
            <Cloud size={20} strokeWidth={1.8} aria-hidden="true" /><span>Drive</span>
            {faltaDrive && <span role="img" aria-label="Hay grupos sin Drive conectado" title="Hay grupos sin Drive conectado" className="ml-auto h-2 w-2 rounded-full bg-brand" />}
          </button>
          {!MUSE_OCULTO && usuario.rol === 'admin' && !usuario.demo && (
            <button type="button" onClick={() => setVista('muse')} aria-current={vista === 'muse' ? 'page' : undefined} className={itemMenu(vista === 'muse')}>
              <Clapperboard size={20} strokeWidth={1.8} aria-hidden="true" /><span>Muse Publish</span>
            </button>
          )}
          {verAgentes && (
            <button type="button" onClick={() => setVista('agentes')} aria-current={vista === 'agentes' ? 'page' : undefined} className={itemMenu(vista === 'agentes')}>
              <Bot size={20} strokeWidth={1.8} aria-hidden="true" /><span>Agentes</span>
            </button>
          )}
          {verAgentes && (
            <button type="button" onClick={() => setVista('organizaciones')} aria-current={vista === 'organizaciones' ? 'page' : undefined} className={itemMenu(vista === 'organizaciones')}>
              <Building2 size={20} strokeWidth={1.8} aria-hidden="true" /><span>Organizaciones</span>
            </button>
          )}
          {/* Gemini: despierto si hay API key; "fantasmita" apagado si no (al pulsarlo pide la clave). */}
          {!GEMINI_OCULTO && (
            <button type="button" onClick={() => setVista('gemini')} aria-current={vista === 'gemini' ? 'page' : undefined}
              className={`${itemMenu(vista === 'gemini')} ${gemini.configurada ? '' : 'opacity-60'}`}>
              {gemini.configurada ? <Sparkles size={20} strokeWidth={1.8} aria-hidden="true" /> : <Ghost size={20} strokeWidth={1.8} aria-hidden="true" />}<span>Gemini</span>
            </button>
          )}
          <button type="button" onClick={() => setVista('ajustes')} aria-current={vista === 'ajustes' ? 'page' : undefined} className={`${itemMenu(vista === 'ajustes')} lg:hidden`}>
            <Settings size={20} strokeWidth={1.8} aria-hidden="true" /><span>Configuración</span>
          </button>
        </nav>
        <div className="hidden border-t border-edge p-4 lg:block">
          <div className="flex items-center gap-3 px-2 py-2">
            <Avatar usuario={usuario} size={40} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">{usuario.nombre || usuario.email}</p>
              <p className="truncate text-xs text-slate">{usuario.email}</p>
            </div>
            <button type="button" onClick={salir} disabled={saliendo} aria-label="Salir" title="Salir"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate transition hover:bg-canvas hover:text-navy disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
              <LogOut size={18} strokeWidth={1.8} aria-hidden="true" />
            </button>
          </div>
          <button type="button" onClick={() => setVista('ajustes')} aria-current={vista === 'ajustes' ? 'page' : undefined} className={`${itemMenu(vista === 'ajustes')} mt-1 text-sm`}>
            <Settings size={18} strokeWidth={1.8} aria-hidden="true" /><span>Configuración</span>
          </button>
        </div>
      </aside>

      <div className="relative flex min-w-0 flex-1 flex-col">
        {conCielo && <Cielo escena={escena} />}
        <header className={`relative z-10 flex h-16 shrink-0 items-center gap-4 border-b px-4 sm:px-8 ${conCielo ? 'border-white/30 bg-white/60 backdrop-blur-md' : 'border-edge bg-white'}`}>
          <label className="relative block w-full max-w-xl">
            <span className="sr-only">Buscar grupos</span>
            <Search size={18} aria-hidden="true" className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate" />
            <input type="search" value={busqueda} onChange={(e) => alBuscar(e.target.value)} placeholder="Buscar grupos…"
              className="h-11 w-full rounded-xl border border-edge bg-white pl-11 pr-4 text-sm placeholder:text-slate/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand" />
          </label>
          <div className="ml-auto flex items-center gap-3">
            <IndicadorSubidas onAbrir={irADrive} />
            <button type="button" onClick={salir} disabled={saliendo} aria-label="Salir" title="Salir"
              className="flex h-10 w-10 items-center justify-center rounded-full text-slate transition hover:bg-canvas lg:hidden disabled:opacity-50">
              <LogOut size={18} strokeWidth={1.8} aria-hidden="true" />
            </button>
            <Campanita demo={!!usuario.demo} />
            <button type="button" onClick={alternarTema} aria-label={tema === 'oscuro' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'} title={tema === 'oscuro' ? 'Modo claro' : 'Modo oscuro'}
              className="flex h-10 w-10 items-center justify-center rounded-full text-slate transition hover:bg-canvas hover:text-navy focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
              {tema === 'oscuro' ? <Sun size={20} strokeWidth={1.8} aria-hidden="true" /> : <Moon size={20} strokeWidth={1.8} aria-hidden="true" />}
            </button>
            <Avatar usuario={usuario} size={40} />
          </div>
        </header>

        <main className="relative z-10 flex flex-1 flex-col">
            {vista === 'crear' && ajustesListos && (
              <CrearGrupo primero={!grupos.length} preguntarGemini={!grupos.length && !gemini.configurada}
                onCrear={crear} onCancelar={() => setVista('grupos')} />
            )}
            {vista === 'ajustes' && (
              <Ajustes gemini={gemini} onGuardar={guardarClave} onQuitar={quitarClave}
                elevenlabs={voz} onGuardarVoz={guardarClaveVoz} onQuitarVoz={quitarClaveVoz} onCambiarVoz={alternarVoz}
                admin={usuario.rol === 'admin' && !usuario.demo} real={!usuario.demo}
                usuario={usuario} tema={tema} onAlternarTema={alternarTema} onSalir={salir} grupos={grupos} verAgentes={verAgentes}
                cuentas={{ facebook: cuentasFb, instagram: cuentasIg, youtube: cuentasYt, tiktok: cuentasTt, drive: cuentasDrive }}
                onIr={(id) => { if (id === 'drive') setDriveAbrir(null); setVista(id) }} />
            )}
            {vista === 'gemini' && !GEMINI_OCULTO && ajustesListos && (gemini.configurada ? <Gemini demo={!!usuario.demo} voz={voz} /> : <GeminiSetup onGuardar={guardarClave} />)}
            {vista === 'home' && (conCielo && !cargando ? (
              <Panel usuario={usuario} grupos={grupos} escena={escena} leerCalendario={leerCalendario} driveApi={driveApi} driveListo={driveListo}
                cuentasDrive={cuentasDrive} redesListas={fbListo && ytListo && ttListo && !cargando} fotoPagina={fotoPagina}
                cuentas={{ facebook: cuentasFb, instagram: cuentasIg, youtube: cuentasYt, tiktok: cuentasTt }}
                onIr={(id) => { if (id === 'drive') setDriveAbrir(null); setVista(id) }} />
            ) : <Home grupos={grupos} cargando={cargando} onNuevo={() => setVista('crear')} onVer={() => setVista('grupos')} />)}
            {vista === 'publicar' && (
              <Publicar grupos={grupos} cargando={cargando} driveApi={driveApi} api={publicarApi} fotoPagina={fotoPagina}
                onNuevoGrupo={() => setVista('crear')} onDrive={irADrive} onConectar={() => setVista('grupos')} />
            )}
            {vista === 'calendario' && (
              <Calendario grupos={grupos} cargando={cargando} leer={leerCalendario} fotoPagina={fotoPagina}
                onNueva={() => setVista(GEMINI_OCULTO ? 'publicar' : 'gemini')} onNuevoGrupo={() => setVista('crear')} />
            )}
            {vista === 'estadisticas' && (
              <Estadisticas grupos={grupos} cargando={cargando} leer={leerEstadisticas} fotoPagina={fotoPagina} onNuevoGrupo={() => setVista('crear')} />
            )}
            {vista === 'drive' && (
              <Drive grupos={grupos} cuentas={cuentasDrive} listo={driveListo && !cargando} onCuentas={setCuentasDrive} api={driveApi} fotoPagina={fotoPagina}
                abrir={driveAbrir} aviso={driveRetorno} onNuevo={() => setVista('crear')} />
            )}
            {vista === 'muse' && !MUSE_OCULTO && usuario.rol === 'admin' && !usuario.demo && <MusePublish aviso={avisoMuse} onCalendario={() => setVista('calendario')} />}
            {vista === 'agentes' && verAgentes && <Agentes grupos={grupos} cargando={cargando} real={!usuario.demo} onCrearGrupo={() => setVista('crear')} driveApi={driveApi} cuentasDrive={cuentasDrive}
              geminiListo={!!gemini.configurada} onIrGemini={() => setVista(GEMINI_OCULTO ? 'ajustes' : 'gemini')} onIrDrive={irADrive} />}
            {vista === 'organizaciones' && verAgentes && <Organizaciones real={!usuario.demo} />}
            {vista === 'facebook' && (
              <FacebookConfig grupos={grupos} cuentas={cuentasFb} listo={fbListo && !cargando} onCuentas={setCuentasFb} api={facebookApi}
                igApi={instagramApi} cuentasIg={cuentasIg} onCuentasIg={setCuentasIg} onRedesInstagram={ponerRedInstagram}
                abrir={fbAbrir} aviso={fbRetorno} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'youtube' && (
              <YoutubeConfig grupos={grupos} cuentas={cuentasYt} listo={ytListo && !cargando} onCuentas={setCuentasYt} api={ytApi}
                aviso={ytRetorno} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'tiktok' && (
              <TiktokConfig grupos={grupos} cuentas={cuentasTt} listo={ttListo && !cargando} onCuentas={setCuentasTt} api={ttApi}
                aviso={ttRetorno}
                abrir={ttAbrir} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'grupos' && <MisGrupos grupos={grupos} cargando={cargando} errorCarga={errorCarga} onNuevo={() => setVista('crear')} onGuardar={guardarGrupo} onEliminar={borrarGrupo}
              driveConectado={driveConectado} onDrive={irADrive} facebookConectado={facebookConectado} onFacebook={irAFacebook} instagramConectado={instagramConectado}
              youtubeConectado={youtubeConectado} onYoutube={irAYoutube} tiktokConectado={tiktokConectado} onTiktok={irATiktok} fotoDe={fotoDe} fotoPagina={fotoPagina} busqueda={busqueda} onBusqueda={setBusqueda} />}
        </main>
      </div>
      {import.meta.env.MODE === 'development' && conCielo && <RelojPrueba />}
    </div>
  )
}
