import { useEffect, useRef, useState } from 'react'
import { CalendarClock, CircleAlert, CircleCheck, Film, Globe, ImagePlus, Lock, Play, Send, Upload, Users } from 'lucide-react'
import { TikTok } from '../components/Iconos.jsx'
import { driveReal, listarGrupos } from '../api.js'

// Publicador manual (solo /publicador, modo prueba): nada se guarda en la base de datos.
// Solo TikTok: login oficial (Sandbox); sube como borrador cuando el video es de este equipo. Programar solo muestra un aviso.
const EXT_VIDEO = /\.(mp4|mov|webm|m4v)$/i
const MB = 1024 * 1024
const tam = (b) => (b ? `${(b / MB).toFixed(1)} MB` : '')
const grande = (url) => (url ? url.replace(/=s\d+$/, '=s400') : null)
const PRIVACIDAD = [
  { id: 'publico', texto: 'Público', Icono: Globe, color: 'text-emerald-600 bg-emerald-50' },
  { id: 'amigos', texto: 'Solo amigos', Icono: Users, color: 'text-sky-600 bg-sky-50' },
  { id: 'privado', texto: 'Privado', Icono: Lock, color: 'text-amber-600 bg-amber-50' },
]
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-sm'
const CAMPO = 'w-full rounded-xl border border-edge bg-white px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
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

function Interruptor({ activo, onChange, children }) {
  return (
    <label className="flex items-center justify-between gap-4 py-2.5 text-sm">
      <span>{children}</span>
      <button type="button" role="switch" aria-checked={activo} onClick={() => onChange(!activo)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${activo ? 'bg-brand' : 'bg-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${activo ? 'left-[22px]' : 'left-0.5'}`} />
      </button>
    </label>
  )
}

// Tarjeta de un video del Drive: miniatura real (si Drive la tiene) con botón de play encima.
function Miniatura({ v, activo, onElegir }) {
  const [rota, setRota] = useState(false)
  const url = grande(v.miniatura)
  return (
    <button type="button" role="option" aria-selected={activo} onClick={onElegir}
      className={`group relative h-52 w-36 shrink-0 snap-start overflow-hidden rounded-2xl text-left shadow-sm ring-2 transition ${activo ? 'ring-brand' : 'ring-transparent hover:ring-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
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

export default function Publicar({ grupos: gruposDemo, cargando: cargandoDemo, driveApi: driveDemo, onCuentasDrive }) {
  // Mis cuentas reales (solo lectura): con sesión real el servidor entrega tus grupos y su Drive; sin ella queda el ejemplo.
  const [real, setReal] = useState({ estado: 'comprobando', grupos: [] })
  const [usarReal, setUsarReal] = useState(true)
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
  const [usarTiktok, setUsarTiktok] = useState(true)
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

  useEffect(() => {
    if (seleccion?.tipo !== 'local') { setVistaLocal(null); return undefined }
    const url = URL.createObjectURL(seleccion.archivo)
    setVistaLocal(url)
    return () => URL.revokeObjectURL(url)
  }, [seleccion])

  useEffect(() => {
    if (!portada) { setVistaPortada(null); return undefined }
    const url = URL.createObjectURL(portada)
    setVistaPortada(url)
    return () => URL.revokeObjectURL(url)
  }, [portada])

  const activo = usarTiktok && tt.conectado

  function validar() {
    const e = []
    if (!seleccion) e.push('Elige un video del Drive o sube uno de tu equipo.')
    if (!tt.conectado) e.push('Conecta TikTok primero.')
    else if (!usarTiktok) e.push('Enciende TikTok para publicar.')
    if (activo && !privacidad) e.push('TikTok pide que elijas quién puede ver el video.')
    if (activo && comercial && !marcaPropia && !marcaTercero) e.push('Si el video promociona algo, indica si es tu marca o contenido de marca.')
    if (activo && comercial && marcaTercero && privacidad === 'privado') e.push('El contenido de marca no puede ser privado en TikTok.')
    if (programar) {
      if (!fecha || !hora) e.push('Elige el día y la hora para programar.')
      else if (new Date(`${fecha}T${hora}`).getTime() <= Date.now()) e.push('La fecha y hora programadas ya pasaron.')
    }
    return e
  }

  async function publicar() {
    const e = validar()
    setErrores(e)
    if (e.length) return
    setEnviando(true); setResultado([])
    let salida
    if (programar) {
      salida = { ok: true, texto: `Programado para el ${fecha} a las ${hora} (modo prueba: no se guardó en la base de datos).` }
    } else if (seleccion.tipo === 'local') {
      try {
        const datos = new FormData()
        datos.append('video', seleccion.archivo)
        const r = await fetch('/api/tiktok/oauth/subir', { method: 'POST', body: datos })
        const j = await r.json().catch(() => ({}))
        salida = { ok: r.ok, texto: r.ok ? (j.mensaje || 'Enviado a TikTok como borrador.') : (j.error || 'TikTok no aceptó el video.') }
      } catch { salida = { ok: false, texto: 'No se pudo subir el video a TikTok.' } }
    } else {
      salida = { ok: true, texto: 'Simulado: en modo prueba los videos del Drive no se envían a TikTok. Para probar de verdad sube un video de tu equipo.' }
    }
    setResultado([salida])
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
          <h1 className="text-4xl font-semibold tracking-tight">Publicar</h1>
          <p className="mt-1 text-slate">Sube tu video a TikTok. En modo prueba nada se guarda en la base de datos.</p>
        </div>
        {real.estado === 'si' && (
          <div className="rounded-2xl border border-edge bg-white px-4 py-1 shadow-sm">
            <Interruptor activo={usarReal} onChange={(v) => { setUsarReal(v); setGrupoId(''); setResultado([]); setSeleccion(null) }}>Usar mis cuentas reales (solo lectura)</Interruptor>
          </div>
        )}
      </div>

      {/* Grupo y TikTok */}
      <section className={`${TARJETA} mt-6`} aria-label="Dónde publicar">
        <div className="flex flex-col gap-5 md:flex-row md:items-center">
          <label className="md:w-64">
            <span className="mb-2 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Grupo</span>
            <select value={grupo.id} onChange={(ev) => { setGrupoId(ev.target.value); setResultado([]) }} className={CAMPO}>
              {grupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
            </select>
          </label>
          <div className={`flex flex-1 items-center gap-4 rounded-2xl border p-4 ${activo ? 'border-brand bg-brand-soft' : 'border-edge'}`}>
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-black text-white"><TikTok size={30} /></span>
            <div className="min-w-0 flex-1">
              <p className="text-base font-semibold">TikTok</p>
              {tt.conectado
                ? <p className="flex items-center gap-1.5 text-sm text-emerald-600"><span className="h-2 w-2 rounded-full bg-emerald-500" />Conectado como {tt.nombre || 'tu cuenta'}</p>
                : <p className="flex items-center gap-1.5 text-sm text-slate"><span className="h-2 w-2 rounded-full bg-slate/50" />Desconectado</p>}
            </div>
            {tt.conectado
              ? <button type="button" role="switch" aria-checked={usarTiktok} aria-label="Publicar en TikTok" onClick={() => setUsarTiktok((v) => !v)}
                  className={`relative h-7 w-12 shrink-0 rounded-full transition ${usarTiktok ? 'bg-brand' : 'bg-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
                  <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all ${usarTiktok ? 'left-[26px]' : 'left-1'}`} />
                </button>
              : <a href="/api/tiktok/oauth/iniciar" className="inline-flex h-11 items-center rounded-xl bg-brand px-5 text-sm font-semibold text-white shadow-lg transition hover:opacity-90">Conectar TikTok</a>}
          </div>
        </div>
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {/* Video */}
        <section className={TARJETA} aria-label="Video">
          <Titulo Icono={Film} color="bg-fuchsia-50 text-fuchsia-600">Video</Titulo>
          {cargandoV && <p className="py-10 text-center text-sm text-slate">Buscando videos en el Drive…</p>}
          {errorV && <p role="alert" className="py-4 text-sm text-red-600">{errorV}</p>}
          {!cargandoV && !errorV && !videos.length && <p className="py-6 text-sm text-slate">No hay videos pendientes en el Drive de este grupo.</p>}
          {!!videos.length && (
            <div className="-mx-1 flex snap-x gap-3 overflow-x-auto px-1 pb-3" role="listbox" aria-label="Videos del Drive">
              {videos.map((v) => (
                <Miniatura key={v.id} v={v} activo={seleccion?.tipo === 'drive' && seleccion.id === v.id}
                  onElegir={() => setSeleccion({ tipo: 'drive', id: v.id, nombre: v.nombre, tamano: v.tamano })} />
              ))}
            </div>
          )}
          <div className="mt-3 border-t border-edge pt-4">
            <input ref={archivoVideo} type="file" accept="video/mp4,video/quicktime,video/webm" className="sr-only" tabIndex={-1}
              onChange={(ev) => { const f = ev.target.files?.[0]; if (f) setSeleccion({ tipo: 'local', archivo: f }) }} />
            <button type="button" onClick={() => archivoVideo.current?.click()}
              className="inline-flex items-center gap-2 rounded-xl bg-brand-soft px-4 py-2.5 text-sm font-semibold text-brand transition hover:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
              <Upload size={16} aria-hidden="true" /> Subir video de mi equipo
            </button>
            {seleccion && (
              <div className="mt-4 text-sm">
                <p className="font-semibold">{seleccion.tipo === 'local' ? seleccion.archivo.name : seleccion.nombre}</p>
                <p className="text-xs text-slate">{seleccion.tipo === 'local' ? `De tu equipo · ${tam(seleccion.archivo.size)}` : `Del Drive · ${tam(seleccion.tamano)}`}</p>
                {vistaLocal && <video src={vistaLocal} controls className="mt-3 max-h-72 rounded-2xl bg-black" />}
              </div>
            )}
          </div>
        </section>

        {/* Detalles */}
        <section className={TARJETA} aria-label="Detalles">
          <Titulo Icono={Send}>Detalles</Titulo>
          <label>
            <span className="mb-2 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Descripción</span>
            <textarea value={descripcion} onChange={(ev) => setDescripcion(ev.target.value)} rows={4} maxLength={2200} placeholder="Escribe el texto del video, #hashtags y @menciones"
              className={`${CAMPO} resize-y`} />
            <span className="mt-1 block text-right text-xs text-slate">{descripcion.length}/2200</span>
          </label>

          <fieldset className="mt-4">
            <legend className="mb-2 text-xs font-semibold tracking-[0.12em] text-slate uppercase">Quién puede verlo (obligatorio en TikTok)</legend>
            <div className="grid grid-cols-3 gap-2">
              {PRIVACIDAD.map(({ id, texto, Icono, color }) => (
                <label key={id} className={`flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 px-3 py-3 text-sm transition ${privacidad === id ? 'border-brand bg-brand-soft font-semibold text-brand' : 'border-edge hover:bg-canvas'}`}>
                  <input type="radio" name="privacidad" value={id} checked={privacidad === id} onChange={() => setPrivacidad(id)} className="sr-only" />
                  <span className={`flex h-9 w-9 items-center justify-center rounded-full ${color}`}><Icono size={18} aria-hidden="true" /></span>
                  {texto}
                </label>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate">Mientras la app de TikTok no esté auditada, solo permite publicaciones privadas y el video llega como borrador.</p>
          </fieldset>

          <div className="mt-5">
            <span className="mb-2 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Portada</span>
            <div className="flex items-center gap-4">
              <label className="flex h-24 w-16 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl border-2 border-dashed border-edge text-brand hover:bg-brand-soft">
                {vistaPortada ? <img src={vistaPortada} alt="Portada elegida" className="h-full w-full object-cover" /> : <ImagePlus size={24} aria-label="Elegir imagen de portada" />}
                <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(ev) => setPortada(ev.target.files?.[0] || null)} />
              </label>
              <label className="block flex-1 text-sm">
                <span className="text-xs text-slate">TikTok usa un fotograma del video: segundo {portadaSeg}</span>
                <input type="range" min={0} max={30} value={portadaSeg} onChange={(ev) => setPortadaSeg(Number(ev.target.value))} className="mt-1 w-full accent-[var(--color-brand,#5b4be0)]" />
              </label>
            </div>
          </div>

          <div className="mt-5 border-t border-edge pt-4">
            <span className="mb-1 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Ajustes de TikTok</span>
            <p className="mb-1 text-xs text-slate">Publicas como <strong>{tt.nombre || 'tu cuenta de TikTok'}</strong></p>
            <Interruptor activo={comentarios} onChange={setComentarios}>Permitir comentarios</Interruptor>
            <Interruptor activo={duo} onChange={setDuo}>Permitir dúo</Interruptor>
            <Interruptor activo={stitch} onChange={setStitch}>Permitir stitch</Interruptor>
            <Interruptor activo={comercial} onChange={(v) => { setComercial(v); if (!v) { setMarcaPropia(false); setMarcaTercero(false) } }}>Este video promociona una marca o producto</Interruptor>
            {comercial && (
              <div className="ml-2 border-l-2 border-brand pl-4">
                <Interruptor activo={marcaPropia} onChange={setMarcaPropia}>Tu marca (promocionas tu propio negocio)</Interruptor>
                <Interruptor activo={marcaTercero} onChange={setMarcaTercero}>Contenido de marca (promocionas a un tercero)</Interruptor>
                <p className="text-xs text-slate">TikTok mostrará la etiqueta “Promotional content” o “Paid partnership”.</p>
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Programar */}
      <section className={`${TARJETA} mt-6`} aria-label="Cuándo publicar">
        <div className="flex flex-wrap items-center gap-x-8 gap-y-3">
          <div className="inline-flex rounded-xl bg-canvas p-1" role="group" aria-label="Cuándo">
            <button type="button" aria-pressed={!programar} onClick={() => setProgramar(false)} className={`inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold transition ${!programar ? 'bg-brand text-white shadow' : 'text-slate'}`}><Send size={15} aria-hidden="true" />Publicar ahora</button>
            <button type="button" aria-pressed={programar} onClick={() => setProgramar(true)} className={`inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold transition ${programar ? 'bg-brand text-white shadow' : 'text-slate'}`}><CalendarClock size={15} aria-hidden="true" />Programar</button>
          </div>
          {programar && (
            <div className="flex flex-wrap gap-3">
              <label><span className="sr-only">Día</span><input type="date" min={hoyLocal()} value={fecha} onChange={(ev) => setFecha(ev.target.value)} className={CAMPO} /></label>
              <label><span className="sr-only">Hora</span><input type="time" value={hora} onChange={(ev) => setHora(ev.target.value)} className={CAMPO} /></label>
            </div>
          )}
        </div>
      </section>

      {/* Consentimiento y botón */}
      <section className="mt-6 pb-10">
        {!!errores.length && (
          <ul role="alert" className="mb-4 space-y-1 rounded-2xl border border-red-300 bg-red-50 p-4 text-sm text-red-700">
            {errores.map((t) => <li key={t} className="flex gap-2"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{t}</li>)}
          </ul>
        )}
        {!!resultado.length && (
          <ul role="status" className="mb-4 space-y-2 rounded-2xl border border-edge bg-white p-4 text-sm shadow-sm">
            {resultado.map((r) => (
              <li key="tt" className="flex gap-2">
                {r.ok ? <CircleCheck size={18} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" /> : <CircleAlert size={18} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />}
                <span><strong>TikTok:</strong> {r.texto}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs leading-relaxed text-slate">
          Al dar en {programar ? 'Programar' : 'Publicar'} aceptas nuestros <a href="/terminos" target="_blank" rel="noreferrer" className="underline">términos y condiciones</a> y la <a href="/privacidad" target="_blank" rel="noreferrer" className="underline">política de privacidad</a>.
          {' '}Al publicar en TikTok aceptas la <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a>{comercial && marcaTercero && <> y la <a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank" rel="noreferrer" className="underline">Política de contenido de marca</a></>}.
        </p>
        <button type="button" onClick={publicar} disabled={enviando}
          className="mt-4 inline-flex h-14 items-center gap-3 rounded-2xl bg-brand px-10 text-base font-semibold text-white shadow-lg transition hover:opacity-90 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
          <TikTok size={22} />{enviando ? 'Enviando…' : programar ? 'Programar' : 'Publicar en TikTok'}
        </button>
      </section>
    </div>
  )
}
