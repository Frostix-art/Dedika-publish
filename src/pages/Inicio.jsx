import { useEffect, useMemo, useState } from 'react'
import { Ghost, HardDrive } from 'lucide-react'
import { cambiarGrupo, cambiarVoz, cerrarSesion, crearGrupo, driveReal, facebookReal, guardarElevenlabs, guardarGemini, instagramReal, leerAjustes, listarGrupos, quitarElevenlabs, quitarGemini, tiktokReal, youtubeReal } from '../api.js'
import { crearDriveDemo } from '../driveDemo.js'
import { crearMetaDemo } from '../facebookDemo.js'
import { crearTiktokDemo } from '../tiktokDemo.js'
import { crearYoutubeDemo } from '../youtubeDemo.js'
import { REDES, Grupo, Engrane } from '../components/Iconos.jsx'
import GeminiLogo from '../components/GeminiLogo.jsx'
import Ajustes from './Ajustes.jsx'
import Drive from './Drive.jsx'
import FacebookConfig from './FacebookConfig.jsx'
import Gemini from './Gemini.jsx'
import GeminiSetup from './GeminiSetup.jsx'
import MisGrupos from './MisGrupos.jsx'
import TiktokConfig from './TiktokConfig.jsx'
import YoutubeConfig from './YoutubeConfig.jsx'
import CrearGrupo from './CrearGrupo.jsx'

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

// Icono de la nube con código (marca de la API) que va arriba a la derecha.
function IconoNube() {
  return (
    <svg width="30" height="30" viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <path d="M11 30 h16 a7 7 0 0 0 1.4 -13.9 a9 9 0 0 0 -17.3 -1.4 A7.4 7.4 0 0 0 11 30 z" stroke="#000" strokeWidth="1.8" strokeLinejoin="round" />
      <path d="M17 19.5 l-3 3 3 3 M23 19.5 l3 3 -3 3 M20.5 18.5 l-1.5 8" stroke="#000" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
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

export default function Inicio({ usuario, onSalir }) {
  const [saliendo, setSaliendo] = useState(false)
  const [grupos, setGrupos] = useState([])
  const [cargando, setCargando] = useState(!usuario.demo)
  const [errorCarga, setErrorCarga] = useState(false)
  const [driveRetorno] = useState(leerRetornoDrive) // al volver de Google con la cuenta de Drive conectada
  const [ytRetorno] = useState(leerRetornoYoutube)   // al volver de Google con el canal de YouTube conectado
  const [vista, setVista] = useState(driveRetorno ? 'drive' : ytRetorno ? 'youtube' : 'home') // 'home' | 'grupos' | 'crear' | 'ajustes' | 'gemini' | 'drive' | 'facebook' | 'youtube'
  const [gemini, setGemini] = useState({ configurada: false, ultimos4: null })
  const [voz, setVoz] = useState({ configurada: false, ultimos4: null, activa: true })
  const [ajustesListos, setAjustesListos] = useState(!!usuario.demo)
  // Drive (obligatorio por grupo). En demo vive en memoria; en Railway es la API real.
  const driveApi = useMemo(() => (usuario.demo ? crearDriveDemo() : driveReal), [usuario.demo])
  const [cuentasDrive, setCuentasDrive] = useState([])
  const [driveListo, setDriveListo] = useState(!!usuario.demo)
  const [driveAbrir, setDriveAbrir] = useState(null)
  // Facebook (opcional por grupo): nombre + ID + token de la pagina. Instagram cuelga de esa pagina y usa su token.
  // En demo viven en memoria (comparten estado); en Railway son la API real.
  const meta = useMemo(() => (usuario.demo ? crearMetaDemo() : { facebook: facebookReal, instagram: instagramReal }), [usuario.demo])
  const facebookApi = meta.facebook
  const instagramApi = meta.instagram
  const [cuentasFb, setCuentasFb] = useState([])
  const [cuentasIg, setCuentasIg] = useState([])
  const [fbListo, setFbListo] = useState(!!usuario.demo)
  const [fbAbrir, setFbAbrir] = useState(null)
  // YouTube (opcional por grupo): el dueño del canal autoriza con su Google. En demo vive en memoria.
  const ytApi = useMemo(() => (usuario.demo ? crearYoutubeDemo() : youtubeReal), [usuario.demo])
  const [cuentasYt, setCuentasYt] = useState([])
  const [ytListo, setYtListo] = useState(!!usuario.demo)
  // TikTok (opcional por grupo): API key de BulkPublish de cada cuenta, guardada cifrada. La foto de perfil la pone la persona.
  const ttApi = useMemo(() => (usuario.demo ? crearTiktokDemo() : tiktokReal), [usuario.demo])
  const [cuentasTt, setCuentasTt] = useState([])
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
    leerAjustes().then((a) => { setGemini(a.gemini); if (a.elevenlabs) setVoz(a.elevenlabs) }).catch(() => {}).finally(() => setAjustesListos(true))
  }, [usuario.demo])

  async function salir() {
    setSaliendo(true)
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

  const itemMenu = (activo) => `flex w-full items-center gap-3 whitespace-nowrap px-3 py-2.5 text-left text-sm transition ${activo ? 'bg-[#f1f1f1] font-medium' : 'hover:bg-[#f7f7f7]'}`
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
    <div className="flex min-h-screen flex-col px-4 py-4 sm:px-6">
      <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-soft">
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-line px-6 sm:px-14">
          <span className="text-sm font-medium tracking-[0.2em]">DEDIKA</span>
          <div className="flex items-center gap-5">
            <span className="hidden text-xs text-muted md:inline">{usuario.email}</span>
            <button onClick={salir} disabled={saliendo}
              className="h-8 border border-black px-3.5 text-[11px] font-semibold transition hover:bg-black hover:text-white disabled:opacity-50">
              Salir
            </button>
            <IconoNube />
          </div>
        </header>

        <div className="flex flex-1 flex-col sm:flex-row">
          <nav aria-label="Menú principal"
            className="flex shrink-0 gap-1 overflow-x-auto border-b border-line px-3 py-2 sm:flex-col sm:overflow-visible sm:border-b-0 sm:border-r sm:px-3 sm:py-6 sm:w-52 lg:w-60">
            <button type="button" onClick={() => setVista('home')} aria-current={vista === 'home' ? 'page' : undefined}
              className={`etiqueta ${itemMenu(vista === 'home')} text-[12px]`}>Home</button>

            <button type="button" onClick={() => setVista('grupos')} aria-current={vista === 'grupos' || vista === 'crear' || vista === 'facebook' || vista === 'youtube' || vista === 'tiktok' ? 'page' : undefined}
              className={itemMenu(vista === 'grupos' || vista === 'crear' || vista === 'facebook' || vista === 'youtube' || vista === 'tiktok')}>
              <Grupo size={18} /><span>Mis grupos</span>
            </button>
            {/* Drive: obligatorio en cada grupo. El punto avisa que todavía hay grupos sin Drive conectado. */}
            <button type="button" onClick={() => { setDriveAbrir(null); setVista('drive') }} aria-current={vista === 'drive' ? 'page' : undefined}
              className={itemMenu(vista === 'drive')}>
              <HardDrive size={18} strokeWidth={1.6} aria-hidden="true" /><span>Drive</span>
              {faltaDrive && <span role="img" aria-label="Hay grupos sin Drive conectado" title="Hay grupos sin Drive conectado" className="ml-auto h-2 w-2 rounded-full bg-black" />}
            </button>
            {/* Gemini: despierto con su logo si hay API key; "fantasmita" apagado si no (al pulsarlo pide la clave). */}
            <button type="button" onClick={() => setVista('gemini')} aria-current={vista === 'gemini' ? 'page' : undefined}
              className={`${itemMenu(vista === 'gemini')} ${gemini.configurada ? '' : 'opacity-50'}`}>
              {gemini.configurada ? <GeminiLogo size={18} /> : <Ghost size={18} strokeWidth={1.6} aria-hidden="true" />}<span>Gemini</span>
            </button>
            <button type="button" onClick={() => setVista('ajustes')} aria-current={vista === 'ajustes' ? 'page' : undefined}
              className={`${itemMenu(vista === 'ajustes')} sm:mt-auto`}>
              <Engrane size={18} /><span>Configuración general</span>
            </button>
          </nav>

          <main className="flex flex-1 flex-col">
            {vista === 'crear' && ajustesListos && (
              <CrearGrupo primero={!grupos.length} preguntarGemini={!grupos.length && !gemini.configurada}
                onCrear={crear} onCancelar={() => setVista('grupos')} />
            )}
            {vista === 'ajustes' && (
              <Ajustes gemini={gemini} onGuardar={guardarClave} onQuitar={quitarClave}
                elevenlabs={voz} onGuardarVoz={guardarClaveVoz} onQuitarVoz={quitarClaveVoz} onCambiarVoz={alternarVoz} />
            )}
            {vista === 'gemini' && ajustesListos && (gemini.configurada ? <Gemini demo={!!usuario.demo} voz={voz} /> : <GeminiSetup onGuardar={guardarClave} />)}
            {vista === 'home' && <Home grupos={grupos} cargando={cargando} onNuevo={() => setVista('crear')} onVer={() => setVista('grupos')} />}
            {vista === 'drive' && (
              <Drive grupos={grupos} cuentas={cuentasDrive} listo={driveListo && !cargando} onCuentas={setCuentasDrive} api={driveApi}
                abrir={driveAbrir} aviso={driveRetorno} onNuevo={() => setVista('crear')} />
            )}
            {vista === 'facebook' && (
              <FacebookConfig grupos={grupos} cuentas={cuentasFb} listo={fbListo && !cargando} onCuentas={setCuentasFb} api={facebookApi}
                igApi={instagramApi} cuentasIg={cuentasIg} onCuentasIg={setCuentasIg} onRedesInstagram={ponerRedInstagram}
                abrir={fbAbrir} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'youtube' && (
              <YoutubeConfig grupos={grupos} cuentas={cuentasYt} listo={ytListo && !cargando} onCuentas={setCuentasYt} api={ytApi}
                aviso={ytRetorno} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'tiktok' && (
              <TiktokConfig grupos={grupos} cuentas={cuentasTt} listo={ttListo && !cargando} onCuentas={setCuentasTt} api={ttApi}
                abrir={ttAbrir} onVolver={() => setVista('grupos')} />
            )}
            {vista === 'grupos' && <MisGrupos grupos={grupos} cargando={cargando} errorCarga={errorCarga} onNuevo={() => setVista('crear')} onGuardar={guardarGrupo}
              driveConectado={driveConectado} onDrive={irADrive} facebookConectado={facebookConectado} onFacebook={irAFacebook} instagramConectado={instagramConectado}
              youtubeConectado={youtubeConectado} onYoutube={irAYoutube} tiktokConectado={tiktokConectado} onTiktok={irATiktok} fotoDe={fotoDe} />}
          </main>
        </div>

        <footer className="etiqueta shrink-0 border-t border-soft py-5 text-center text-[10px] text-muted">
          Tu contenido. En todas partes.
        </footer>
      </div>
    </div>
  )
}
