import { useEffect, useRef, useState } from 'react'
import { CalendarClock, ChevronDown, CircleAlert, CircleCheck, Film, Globe, ImagePlus, Lock, Play, Send, Upload, Users } from 'lucide-react'
import { Facebook, TikTok, YouTube } from '../components/Iconos.jsx'
import { driveReal, listarGrupos } from '../api.js'
import { idioma } from '../i18n/index.js'

// Publicador manual (solo /publicador, modo prueba): nada se guarda en la base de datos.
// Sirve para TikTok, Facebook y YouTube, pero por ahora SOLO TikTok publica de verdad (login oficial, Sandbox: sube como borrador
// cuando el video es de este equipo). Facebook y YouTube se simulan. Programar solo muestra un aviso.
const EXT_VIDEO = /\.(mp4|mov|webm|m4v)$/i
const MB = 1024 * 1024
const tam = (b) => (b ? `${(b / MB).toFixed(1)} MB` : '')
const grande = (url) => (url ? url.replace(/=s\d+$/, '=s400') : null)
const PRIVACIDAD = [
  { id: 'publico', texto: 'Público', Icono: Globe, color: 'text-emerald-600 bg-emerald-50' },
  { id: 'amigos', texto: 'Solo amigos', Icono: Users, color: 'text-sky-600 bg-sky-50' },
  { id: 'privado', texto: 'Privado', Icono: Lock, color: 'text-amber-600 bg-amber-50' },
]
const REDES_DESTINO = [
  { id: 'tiktok', nombre: 'TikTok', Icono: TikTok, fondo: 'bg-black text-white' },
  { id: 'facebook', nombre: 'Facebook', Icono: Facebook, fondo: 'bg-white' },
  { id: 'youtube', nombre: 'YouTube', Icono: YouTube, fondo: 'bg-white' },
]
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-sm'
const CAMPO = 'w-full rounded-xl border border-edge bg-white px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const ETIQUETA = 'mb-2 block text-xs font-semibold tracking-[0.12em] text-slate uppercase'
const pad = (n) => String(n).padStart(2, '0')
const hoyLocal = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }

function Titulo({ Icono, color = 'bg-brand-soft text-brand', children }) {
  return (
    <h2 className="mb-4 flex items-center gap-3 text-lg font-semibold">
      <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${color}`}><Icono size={20} strokeWidth={2} aria-hidden="true" /></span>
      {children}
    </h2>
  )
}

function Interruptor({ activo, onChange, children, bloqueado = false, aviso }) {
  return (
    <label className={`flex items-center justify-between gap-4 py-2.5 text-sm ${bloqueado ? 'opacity-50' : ''}`} title={bloqueado ? aviso : undefined}>
      <span>{children}</span>
      <button type="button" role="switch" aria-checked={activo} disabled={bloqueado} onClick={() => onChange(!activo)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${bloqueado ? 'cursor-not-allowed' : ''} ${activo ? 'bg-brand' : 'bg-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${activo ? 'left-[22px]' : 'left-0.5'}`} />
      </button>
    </label>
  )
}

// Menu desplegable de privacidad (guia de TikTok): sin valor por defecto; las opciones que TikTok no permite quedan grises, con aviso al pasar el cursor.
function SelectorPrivacidad({ valor, onChange, bloqueada, aviso }) {
  const [abierto, setAbierto] = useState(false)
  const caja = useRef(null)
  useEffect(() => {
    if (!abierto) return undefined
    const fuera = (ev) => { if (caja.current && !caja.current.contains(ev.target)) setAbierto(false) }
    const tecla = (ev) => { if (ev.key === 'Escape') setAbierto(false) }
    document.addEventListener('mousedown', fuera)
    document.addEventListener('keydown', tecla)
    return () => { document.removeEventListener('mousedown', fuera); document.removeEventListener('keydown', tecla) }
  }, [abierto])
  const actual = PRIVACIDAD.find((p) => p.id === valor)
  const elegir = (id) => { if (!bloqueada(id)) { onChange(id); setAbierto(false) } }
  return (
    <div ref={caja} className="relative">
      <button type="button" aria-haspopup="listbox" aria-expanded={abierto} onClick={() => setAbierto((a) => !a)}
        className={`${CAMPO} flex items-center justify-between gap-2 text-left`}>
        {actual
          ? <span className="flex items-center gap-2"><actual.Icono size={16} aria-hidden="true" />{actual.texto}</span>
          : <span className="text-slate">Selecciona quién puede verlo</span>}
        <ChevronDown size={16} aria-hidden="true" />
      </button>
      {abierto && (
        <ul role="listbox" aria-label="Privacidad" className="absolute z-20 mt-1 w-full overflow-hidden rounded-xl border border-edge bg-white shadow-lg">
          {PRIVACIDAD.map(({ id, texto, Icono }) => (
            <li key={id} role="option" aria-selected={valor === id} aria-disabled={bloqueada(id)} title={aviso(id)} tabIndex={bloqueada(id) ? -1 : 0}
              onClick={() => elegir(id)} onKeyDown={(ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); elegir(id) } }}
              className={`flex items-center gap-2 px-3 py-2.5 text-sm ${bloqueada(id) ? 'cursor-not-allowed opacity-40' : 'cursor-pointer hover:bg-canvas'} ${valor === id ? 'font-semibold text-brand' : ''}`}>
              <Icono size={16} aria-hidden="true" />{texto}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// Tarjeta de un video del Drive: miniatura real (si Drive la tiene) con botón de play encima.
function Miniatura({ v, activo, onElegir }) {
  const [rota, setRota] = useState(false)
  const url = grande(v.miniatura)
  return (
    <button type="button" role="option" aria-selected={activo} onClick={onElegir}
      className={`group relative h-56 w-full overflow-hidden rounded-2xl text-left shadow-sm ring-2 transition ${activo ? 'ring-brand' : 'ring-transparent hover:ring-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
      {url && !rota
        ? <img src={url} alt="" referrerPolicy="no-referrer" loading="lazy" onError={() => setRota(true)} className="absolute inset-0 h-full w-full object-cover" />
        : <span className="absolute inset-0 flex items-center justify-center bg-gradient-to-br from-violet-500 to-fuchsia-500 text-white"><Film size={34} strokeWidth={1.5} aria-hidden="true" /></span>}
      <span className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/10 to-transparent" />
      <span className={`absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-full ${activo ? 'bg-brand' : 'bg-black/50'} text-white backdrop-blur`}>
        {activo ? <CircleCheck size={18} aria-hidden="true" /> : <Play size={14} fill="currentColor" aria-hidden="true" />}
      </span>
      <span className="absolute inset-x-0 bottom-0 p-3 text-white">
        <span className="line-clamp-2 block text-xs font-semibold leading-tight">{v.nombre.replace(/\.[^.]+$/, '')}</span>
        <span className="mt-0.5 block text-[10px] opacity-80">{v.carpeta ? `${v.carpeta} · ` : ''}{tam(v.tamano)}</span>
      </span>
    </button>
  )
}

export default function Publicar({ grupos: gruposDemo, cargando: cargandoDemo, driveApi: driveDemo, onCuentasDrive, conectada }) {
  // Mis cuentas reales (solo lectura): con sesión real el servidor entrega tus grupos y su Drive; sin ella queda el ejemplo.
  const [real, setReal] = useState({ estado: 'comprobando', grupos: [] })
  const usarReal = true // con sesión real siempre se usan tus cuentas (solo lectura)
  useEffect(() => {
    let vivo = true
    listarGrupos().then((g) => { if (vivo) setReal({ estado: 'si', grupos: g }) }).catch(() => { if (vivo) setReal({ estado: 'no', grupos: [] }) })
    return () => { vivo = false }
  }, [])
  const modoReal = usarReal && real.estado === 'si'
  const grupos = modoReal ? real.grupos : gruposDemo
  const cargando = modoReal ? false : cargandoDemo
  const driveApi = modoReal ? driveReal : driveDemo

  const [grupoId, setGrupoId] = useState('')
  const grupo = grupos.find((g) => g.id === grupoId) || grupos[0] || null

  const [videos, setVideos] = useState([])
  const [cargandoV, setCargandoV] = useState(false)
  const [errorV, setErrorV] = useState('')
  const [seleccion, setSeleccion] = useState(null) // { tipo: 'drive', id, nombre, tamano } | { tipo: 'local', archivo }
  const [vistaLocal, setVistaLocal] = useState(null)
  const cargaActual = useRef(0)
  const archivoVideo = useRef(null)

  const [tt, setTt] = useState({ configurado: false, conectado: false, nombre: '' })
  const [redes, setRedes] = useState({ tiktok: true, facebook: false, youtube: false })
  const [descripcion, setDescripcion] = useState('')
  const [privacidad, setPrivacidad] = useState('')
  const [comentarios, setComentarios] = useState(false)
  const [duo, setDuo] = useState(false)
  const [stitch, setStitch] = useState(false)
  const [comercial, setComercial] = useState(false)
  const [marcaPropia, setMarcaPropia] = useState(false)
  const [marcaTercero, setMarcaTercero] = useState(false)
  const [portadaSeg, setPortadaSeg] = useState(0)
  const [portada, setPortada] = useState(null)
  const [vistaPortada, setVistaPortada] = useState(null)
  const [programar, setProgramar] = useState(false)
  const [fecha, setFecha] = useState('')
  const [hora, setHora] = useState('')
  const [errores, setErrores] = useState([])
  const [enviando, setEnviando] = useState(false)
  const [resultado, setResultado] = useState([])

  useEffect(() => {
    fetch('/api/tiktok/oauth/estado').then((r) => r.json()).then((j) => setTt({ configurado: !!j.configurado, conectado: !!j.conectado, nombre: j.nombre || '' }))
      .catch(() => setTt({ configurado: false, conectado: false, nombre: '' }))
  }, [])

  // TikTok exige consultar al creador y mostrar solo las opciones de privacidad que permite a esa cuenta (null = sin datos).
  const [opcionesTt, setOpcionesTt] = useState(null)
  const [creador, setCreador] = useState(null) // respuesta completa de creator_info (apodo, ajustes bloqueados, duracion maxima)
  const [errorCreador, setErrorCreador] = useState('') // TikTok no dejo consultar/publicar con esta cuenta (limite diario, cuenta restringida, etc.)
  useEffect(() => {
    if (!tt.conectado) { setOpcionesTt(null); setCreador(null); setErrorCreador(''); return }
    fetch('/api/tiktok/oauth/creador')
      .then(async (r) => {
        const j = await r.json().catch(() => null)
        if (!r.ok) { setErrorCreador(j?.error || 'TikTok no permite publicar con esta cuenta en este momento.'); return null }
        setErrorCreador(''); return j
      })
      .then((j) => { setCreador(j || null); setOpcionesTt(j?.privacidad?.length ? j.privacidad : null) })
      .catch(() => { setCreador(null); setOpcionesTt(null) })
  }, [tt.conectado])
  // Si TikTok bloquea comentarios, duo o stitch para esta cuenta, quedan apagados y sin poder activarse.
  useEffect(() => {
    if (creador?.comentarios_bloqueados) setComentarios(false)
    if (creador?.duo_bloqueado) setDuo(false)
    if (creador?.stitch_bloqueado) setStitch(false)
  }, [creador])
  // "Público" se deja siempre activable (aunque TikTok no lo permita a esta cuenta mientras la app no esté auditada).
  useEffect(() => { if (opcionesTt && privacidad && privacidad !== 'publico' && !opcionesTt.includes(privacidad)) setPrivacidad('') }, [opcionesTt, privacidad])
  // Contenido de marca en TikTok: "Privado" (solo yo) queda deshabilitado, con aviso al pasar el cursor.
  const privadoPorMarca = (id) => id === 'privado' && tiktokActivo && comercial && marcaTercero
  useEffect(() => { if (comercial && marcaTercero && privacidad === 'privado') setPrivacidad('') }, [comercial, marcaTercero, privacidad])
  const bloqueada = (id) => privadoPorMarca(id) || (id !== 'publico' && tiktokActivo && !!opcionesTt && !opcionesTt.includes(id))

  useEffect(() => { if (!grupoId && grupos[0]) setGrupoId(grupos[0].id) }, [grupos, grupoId])

  async function cargarVideos(g) {
    const turno = ++cargaActual.current
    setCargandoV(true); setErrorV(''); setVideos([])
    try {
      let raiz
      try {
        raiz = await driveApi.carpeta(g.id, null)
      } catch (e) {
        if (e.status === 409 && !modoReal) { // demo: el Drive de ejemplo se conecta solo para tener videos que mostrar
          await driveApi.conectar(g.id, g.nombre)
          onCuentasDrive?.(await driveApi.cuentas())
          raiz = await driveApi.carpeta(g.id, null)
        } else throw e
      }
      const subs = await Promise.all(raiz.carpetas.filter((c) => c.id !== raiz.publicados_id) // lo ya publicado no se vuelve a ofrecer
        .map((c) => driveApi.carpeta(g.id, c.id).then((s) => s.archivos.map((a) => ({ ...a, carpeta: c.nombre }))).catch(() => [])))
      const lista = [...raiz.archivos.map((a) => ({ ...a, carpeta: '' })), ...subs.flat()]
      if (turno === cargaActual.current) setVideos(lista.filter((a) => EXT_VIDEO.test(a.nombre)))
    } catch (e) {
      if (turno === cargaActual.current) setErrorV(e.message || 'No se pudo leer el Drive de este grupo.')
    }
    if (turno === cargaActual.current) setCargandoV(false)
  }

  useEffect(() => {
    if (!grupo) return
    setSeleccion((s) => (s?.tipo === 'drive' ? null : s))
    cargarVideos(grupo)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [grupo?.id])

  const [durLocal, setDurLocal] = useState(null) // duracion (seg) del video subido desde el equipo, leida en el navegador
  useEffect(() => {
    if (seleccion?.tipo !== 'local') { setVistaLocal(null); setDurLocal(null); return undefined }
    const url = URL.createObjectURL(seleccion.archivo)
    setVistaLocal(url)
    setDurLocal(null)
    const v = document.createElement('video')
    v.preload = 'metadata'
    v.onloadedmetadata = () => { if (Number.isFinite(v.duration)) setDurLocal(v.duration) }
    v.src = url
    return () => { v.onloadedmetadata = null; v.removeAttribute('src'); URL.revokeObjectURL(url) }
  }, [seleccion])

  useEffect(() => {
    if (!portada) { setVistaPortada(null); return undefined }
    const url = URL.createObjectURL(portada)
    setVistaPortada(url)
    return () => URL.revokeObjectURL(url)
  }, [portada])

  // Estado de cada red: TikTok sale del login oficial; Facebook y YouTube, de las cuentas del grupo (solo informativo, se simulan).
  const estadoRed = (id) => (id === 'tiktok' ? tt.conectado : !!(grupo && conectada?.(grupo.id, id)))
  const tiktokActivo = redes.tiktok && tt.conectado
  const elegidas = REDES_DESTINO.filter((r) => (r.id === 'tiktok' ? tiktokActivo : redes[r.id]))
  // Duracion del video elegido (Drive la informa si ya la proceso; los de equipo se leen en el navegador) contra el maximo de TikTok.
  const duracionVideo = seleccion?.tipo === 'drive' ? seleccion.duracion : seleccion?.tipo === 'local' ? durLocal : null
  const excedeDuracion = !!(tiktokActivo && creador?.max_seg && duracionVideo && duracionVideo > creador.max_seg)

  function validar() {
    const e = []
    if (!seleccion) e.push('Elige un video del Drive o sube uno de tu equipo.')
    if (!elegidas.length) e.push('Elige al menos una red para publicar (TikTok necesita estar conectado).')
    if (tiktokActivo && errorCreador) e.push(errorCreador)
    if (tiktokActivo && creador?.max_seg && duracionVideo && duracionVideo > creador.max_seg) e.push(`El video dura ${Math.round(duracionVideo)} s y TikTok permite hasta ${creador.max_seg} s en esta cuenta.`)
    if (tiktokActivo && !privacidad) e.push('TikTok pide que elijas quién puede ver el video.')
    if (tiktokActivo && comercial && !marcaPropia && !marcaTercero) e.push('Si el video promociona algo, indica si es tu marca o contenido de marca.')
    if (tiktokActivo && comercial && marcaTercero && privacidad === 'privado') e.push('El contenido de marca no puede ser privado en TikTok.')
    if (programar) {
      if (!fecha || !hora) e.push('Elige el día y la hora para programar.')
      else if (new Date(`${fecha}T${hora}`).getTime() <= Date.now()) e.push('La fecha y hora programadas ya pasaron.')
    }
    return e
  }

  // El servidor guarda la sesión de TikTok solo en memoria: si se reinició (despliegue), hay que volver a conectar.
  function sesionTiktokPerdida() {
    setTt((t) => ({ ...t, conectado: false, nombre: '' }))
    return { ok: false, texto: 'La sesión de TikTok se reinició. Pulsa Conectar en la tarjeta de TikTok y vuelve a intentarlo.' }
  }

  // Lo que eligió la persona en la pantalla; el servidor lo convierte a los campos de TikTok (Direct Post).
  function ajustesTiktok() {
    return { descripcion, privacidad, comentarios, duo, stitch, comercial, marca_propia: marcaPropia, marca_tercero: marcaTercero, portada_seg: portadaSeg }
  }

  async function publicarEnTiktok() {
    if (seleccion.tipo === 'local') {
      try {
        const datos = new FormData()
        datos.append('video', seleccion.archivo)
        Object.entries(ajustesTiktok()).forEach(([k, v]) => datos.append(k, String(v)))
        const r = await fetch('/api/tiktok/oauth/subir', { method: 'POST', body: datos })
        if (r.status === 401) return sesionTiktokPerdida()
        const j = await r.json().catch(() => ({}))
        return { ok: r.ok, texto: r.ok ? (j.mensaje || 'Publicado en TikTok.') : (j.error || 'TikTok no aceptó el video.') }
      } catch { return { ok: false, texto: 'No se pudo subir el video a TikTok.' } }
    }
    if (!modoReal) return { ok: true, texto: 'Publicado en TikTok (simulación: este video de ejemplo no tiene archivo real).' }
    try {
      const r = await fetch('/api/tiktok/oauth/subir-drive', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ grupo_id: grupo.id, archivo_id: seleccion.id, ...ajustesTiktok() }),
      })
      if (r.status === 401) return sesionTiktokPerdida()
      const j = await r.json().catch(() => ({}))
      return { ok: r.ok, texto: r.ok ? (j.mensaje || 'Publicado en TikTok.') : (j.error || 'TikTok no aceptó el video.') }
    } catch { return { ok: false, texto: 'No se pudo subir el video del Drive a TikTok.' } }
  }

  async function publicar() {
    const e = validar()
    setErrores(e)
    if (e.length) return
    setEnviando(true); setResultado([])
    const salidas = []
    for (const red of elegidas) {
      if (programar) {
        salidas.push({ red: red.nombre, ok: true, texto: `Programado para el ${fecha} a las ${hora}.` })
      } else if (red.id === 'tiktok') {
        salidas.push({ red: red.nombre, ...(await publicarEnTiktok()) })
      } else {
        salidas.push({ red: red.nombre, ok: true, texto: 'Listo.' })
      }
    }
    setResultado(salidas)
    setEnviando(false)
  }

  if (cargando || real.estado === 'comprobando') return <div className="flex-1" />
  if (!grupo) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="text-2xl font-medium">Primero crea un grupo</h1>
        <p className="mt-3 max-w-sm text-sm text-slate">Publicar usa el Drive de un grupo.</p>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-8">
      <div className="flex flex-wrap items-center gap-4">
        <span className="flex h-16 w-16 items-center justify-center rounded-2xl bg-white text-brand shadow-sm"><Send size={28} strokeWidth={1.8} aria-hidden="true" /></span>
        <div className="flex-1">
          <h1 className="text-4xl font-semibold tracking-tight">Publicar contenido</h1>
          <p className="mt-1 text-slate">Sube y programa tus videos en TikTok, Facebook y YouTube.</p>
        </div>
      </div>

      {/* Grupo y redes de destino */}
      <section className={`${TARJETA} mt-6`} aria-label="Dónde publicar">
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
          <label>
            <span className={ETIQUETA}>1 · Selecciona tu grupo / marca</span>
            <select value={grupo.id} onChange={(ev) => { setGrupoId(ev.target.value); setResultado([]) }} className={CAMPO}>
              {grupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
            </select>
          </label>
          <fieldset>
            <legend className={ETIQUETA}>2 · Plataformas destino</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              {REDES_DESTINO.map(({ id, nombre, Icono, fondo }) => {
                const conectado = estadoRed(id)
                const puede = id !== 'tiktok' || tt.conectado
                const marcado = id === 'tiktok' ? tiktokActivo : redes[id]
                return (
                  <label key={id} className={`flex flex-wrap items-center gap-3 rounded-2xl border-2 p-3 transition ${puede ? 'cursor-pointer' : 'cursor-default'} ${marcado ? 'border-brand bg-brand-soft' : 'border-edge hover:bg-canvas'}`}>
                    <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-edge ${fondo}`}><Icono size={22} /></span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">{nombre}</span>
                      <span className={`flex items-center gap-1.5 text-xs ${conectado ? 'text-emerald-600' : 'text-slate'}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${conectado ? 'bg-emerald-500' : 'bg-slate/50'}`} />{conectado ? 'Conectado' : 'Desconectado'}
                      </span>
                      {id === 'tiktok' && tt.conectado && (
                        <button type="button" onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); fetch('/api/tiktok/oauth/desconectar', { method: 'POST' }).catch(() => {}).finally(() => setTt((t) => ({ ...t, conectado: false, nombre: '' }))) }}
                          className="mt-1 text-xs font-semibold text-red-500 underline hover:opacity-80">Desconectar</button>
                      )}
                    </span>
                    {puede
                      ? <input type="checkbox" checked={marcado} onChange={(ev) => setRedes((r) => ({ ...r, [id]: ev.target.checked }))} aria-label={`Publicar en ${nombre}`} className="h-5 w-5 shrink-0 accent-[var(--color-brand,#5b4be0)]" />
                      : <a href="/api/tiktok/oauth/iniciar" className="w-full shrink-0 rounded-lg bg-brand px-3 py-2 text-center text-xs font-semibold text-white shadow transition hover:opacity-90">Conectar</a>}
                  </label>
                )
              })}
            </div>
          </fieldset>
        </div>
      </section>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        {/* Izquierda: video, modalidad y botón */}
        <section className={TARJETA} aria-label="Video y publicación">
          <Titulo Icono={Film} color="bg-fuchsia-50 text-fuchsia-600">Seleccionar video de Drive</Titulo>
          {cargandoV && <p className="py-10 text-center text-sm text-slate">Buscando videos en el Drive…</p>}
          {errorV && <p role="alert" className="py-4 text-sm text-red-600">{errorV}</p>}
          {!cargandoV && !errorV && !videos.length && <p className="py-6 text-sm text-slate">No hay videos pendientes en el Drive de este grupo.</p>}
          {!!videos.length && (
            <div className="grid max-h-[30rem] grid-cols-3 gap-2 overflow-y-auto pr-1" role="listbox" aria-label="Videos del Drive">
              {videos.map((v) => (
                <Miniatura key={v.id} v={v} activo={seleccion?.tipo === 'drive' && seleccion.id === v.id}
                  onElegir={() => setSeleccion({ tipo: 'drive', id: v.id, nombre: v.nombre, tamano: v.tamano, duracion: v.duracion_seg })} />
              ))}
            </div>
          )}
          <input ref={archivoVideo} type="file" accept="video/mp4,video/quicktime,video/webm" className="sr-only" tabIndex={-1}
            onChange={(ev) => { const f = ev.target.files?.[0]; if (f) setSeleccion({ tipo: 'local', archivo: f }) }} />
          <button type="button" onClick={() => archivoVideo.current?.click()}
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl border border-brand/30 bg-brand-soft px-4 py-3 text-sm font-semibold text-brand transition hover:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
            <Upload size={16} aria-hidden="true" /> Subir video de mi equipo
          </button>
          {seleccion && (
            <div className="mt-4 text-sm">
              <p className="font-semibold">{seleccion.tipo === 'local' ? seleccion.archivo.name : seleccion.nombre}</p>
              <p className="text-xs text-slate">{seleccion.tipo === 'local' ? `De tu equipo · ${tam(seleccion.archivo.size)}` : `Del Drive · ${tam(seleccion.tamano)}`}</p>
              {vistaLocal && <video src={vistaLocal} controls className="mt-3 max-h-64 rounded-2xl bg-black" />}
            </div>
          )}

          <div className="mt-5 border-t border-edge pt-5">
            <h3 className="text-base font-semibold">Modalidad de publicación</h3>
            <p className="mb-3 text-sm text-slate">Elige si deseas publicar inmediatamente o agendar la salida.</p>
            <div className="inline-flex rounded-xl bg-canvas p-1" role="group" aria-label="Cuándo">
              <button type="button" aria-pressed={!programar} onClick={() => setProgramar(false)} className={`inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold transition ${!programar ? 'bg-brand text-white shadow' : 'text-slate'}`}><Send size={15} aria-hidden="true" />Publicar ahora</button>
              <button type="button" aria-pressed={programar} onClick={() => setProgramar(true)} className={`inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold transition ${programar ? 'bg-brand text-white shadow' : 'text-slate'}`}><CalendarClock size={15} aria-hidden="true" />Programar</button>
            </div>
            {programar && (
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <label><span className="sr-only">Día</span><input type="date" min={hoyLocal()} value={fecha} onChange={(ev) => setFecha(ev.target.value)} className={CAMPO} /></label>
                <label><span className="sr-only">Hora</span><input type="time" value={hora} onChange={(ev) => setHora(ev.target.value)} className={CAMPO} /></label>
              </div>
            )}

            {!!errores.length && (
              <ul role="alert" className="mt-4 space-y-1 rounded-2xl border border-red-300 bg-red-50 p-4 text-sm text-red-700">
                {errores.map((t) => <li key={t} className="flex gap-2"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{t}</li>)}
              </ul>
            )}
            {!!resultado.length && (
              <ul role="status" className="mt-4 space-y-2 rounded-2xl border border-edge bg-white p-4 text-sm shadow-sm">
                {resultado.map((r) => (
                  <li key={r.red} className="flex gap-2">
                    {r.ok ? <CircleCheck size={18} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" /> : <CircleAlert size={18} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />}
                    <span><strong>{r.red}:</strong> {r.texto}</span>
                  </li>
                ))}
              </ul>
            )}

            {/* Declaraciones ANTES del boton (guia de TikTok): consentimiento de musica / contenido de marca y aviso de procesamiento. */}
            {tiktokActivo && (
              <p className="mt-5 text-sm leading-relaxed">
                Al publicar en TikTok aceptas la {comercial && marcaTercero
                  ? <><a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank" rel="noreferrer" className="underline">Política de contenido de marca</a>{' y '}<a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a></>
                  : <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a>}.
              </p>
            )}
            <p className="mt-2 text-xs leading-relaxed text-slate">
              Al dar en {programar ? 'Programar' : 'Publicar'} aceptas nuestros <a href="/terminos" target="_blank" rel="noreferrer" className="underline">términos y condiciones</a> y la <a href="/privacidad" target="_blank" rel="noreferrer" className="underline">política de privacidad</a>.
            </p>
            {tiktokActivo && <p className="mt-2 text-xs leading-relaxed text-slate">Después de publicar, TikTok puede tardar unos minutos en procesar el video y mostrarlo en tu perfil.</p>}
            <div title={tiktokActivo && comercial && !marcaPropia && !marcaTercero ? (idioma === 'en' ? 'You need to indicate if your content promotes yourself, a third party, or both.' : 'Debes indicar si tu contenido promociona tu marca, a un tercero o ambos.') : undefined}>
              <button type="button" onClick={publicar} disabled={enviando || (tiktokActivo && (!!errorCreador || excedeDuracion || (comercial && !marcaPropia && !marcaTercero)))}
                className="mt-4 flex h-14 w-full items-center justify-center gap-3 rounded-2xl bg-brand text-base font-semibold text-white shadow-lg transition hover:opacity-90 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
                <Send size={20} aria-hidden="true" />{enviando ? 'Enviando…' : programar ? 'Programar' : 'Publicar'}
              </button>
            </div>
          </div>
        </section>

        {/* Derecha: detalles */}
        <section className={TARJETA} aria-label="Detalles">
          <Titulo Icono={Send}>Detalles de la publicación</Titulo>
          <label>
            <span className={ETIQUETA}>Descripción del video</span>
            <textarea value={descripcion} onChange={(ev) => setDescripcion(ev.target.value)} rows={4} maxLength={2200} placeholder="Escribe el texto del video, #hashtags y @menciones"
              className={`${CAMPO} resize-y`} />
            <span className="mt-1 block text-right text-xs text-slate">{descripcion.length}/2200</span>
          </label>

          <fieldset className="mt-4">
            <legend className={ETIQUETA}>¿Quién puede verlo?{tiktokActivo ? ' (obligatorio en TikTok)' : ''}</legend>
            <SelectorPrivacidad valor={privacidad} onChange={setPrivacidad} bloqueada={bloqueada}
              aviso={(id) => (privadoPorMarca(id) ? (idioma === 'en' ? 'Branded content visibility cannot be set to private.' : 'La visibilidad del contenido de marca no puede ser privada.') : undefined)} />
            {tiktokActivo && comercial && marcaTercero && <p className="mt-2 text-xs text-slate">{idioma === 'en' ? 'Branded content visibility cannot be set to private.' : 'La visibilidad del contenido de marca no puede ser privada.'}</p>}
            {tiktokActivo && <p className="mt-2 text-xs text-slate">Mientras la app de TikTok no esté auditada, solo permite publicaciones privadas: el video se publica en tu cuenta, pero solo tú lo ves (tu cuenta debe estar en modo privado).</p>}
          </fieldset>

          <div className="mt-5">
            <span className={ETIQUETA}>Portada y fotograma</span>
            <div className="flex items-center gap-4 rounded-2xl border border-edge p-3">
              <label className="flex h-24 w-16 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl border-2 border-dashed border-edge text-brand hover:bg-brand-soft">
                {vistaPortada ? <img src={vistaPortada} alt="Portada elegida" className="h-full w-full object-cover" /> : <ImagePlus size={24} aria-label="Elegir imagen de portada" />}
                <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(ev) => setPortada(ev.target.files?.[0] || null)} />
              </label>
              <label className="block flex-1 text-sm">
                <span className="flex justify-between text-xs"><span className="font-semibold">Seleccionar fotograma</span><span className="text-brand">{portadaSeg} seg</span></span>
                <input type="range" min={0} max={30} value={portadaSeg} onChange={(ev) => setPortadaSeg(Number(ev.target.value))} className="mt-2 w-full accent-[var(--color-brand,#5b4be0)]" />
                <span className="text-xs text-slate">Desplaza para elegir el momento clave del video como portada.</span>
              </label>
            </div>
          </div>

          <div className="mt-5 border-t border-edge pt-4">
            <span className="mb-1 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Ajustes adicionales de red</span>
            {tiktokActivo && <p className="mb-1 text-xs text-slate">Publicas en TikTok como <strong>{creador?.usuario || tt.nombre || 'tu cuenta'}</strong></p>}
            {tiktokActivo && errorCreador && <p role="alert" className="mb-1 text-xs text-red-600">{errorCreador}</p>}
            {excedeDuracion && <p role="alert" className="mb-1 text-xs text-red-600">{`El video dura ${Math.round(duracionVideo)} s y TikTok permite hasta ${creador.max_seg} s en esta cuenta.`}</p>}
            <Interruptor activo={comentarios} onChange={setComentarios} bloqueado={tiktokActivo && !!creador?.comentarios_bloqueados} aviso="Esta cuenta de TikTok tiene los comentarios desactivados.">Permitir comentarios</Interruptor>
            <Interruptor activo={duo} onChange={setDuo} bloqueado={tiktokActivo && !!creador?.duo_bloqueado} aviso="Esta cuenta de TikTok tiene el dúo desactivado.">Permitir dúo / remix</Interruptor>
            <Interruptor activo={stitch} onChange={setStitch} bloqueado={tiktokActivo && !!creador?.stitch_bloqueado} aviso="Esta cuenta de TikTok tiene el stitch desactivado.">Permitir stitch</Interruptor>
            <Interruptor activo={comercial} onChange={(v) => { setComercial(v); if (!v) { setMarcaPropia(false); setMarcaTercero(false) } }}>Este video promociona una marca o producto</Interruptor>
            {comercial && (
              <div className="ml-2 border-l-2 border-brand pl-4">
                <Interruptor activo={marcaPropia} onChange={setMarcaPropia}>Tu marca (promocionas tu propio negocio)</Interruptor>
                <Interruptor activo={marcaTercero} onChange={setMarcaTercero}>Contenido de marca (promocionas a un tercero)</Interruptor>
                {(marcaPropia || marcaTercero) && (
                  <p className="text-xs text-slate">{idioma === 'en'
                    ? `Your photo/video will be labeled as '${marcaTercero ? 'Paid partnership' : 'Promotional content'}'`
                    : `Tu foto/video se etiquetará como '${marcaTercero ? 'Paid partnership' : 'Promotional content'}'`}</p>
                )}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
