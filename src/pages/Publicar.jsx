import { useEffect, useMemo, useRef, useState } from 'react'
import { CalendarClock, CircleAlert, CircleCheck, Film, ImagePlus, Send, Upload } from 'lucide-react'
import { REDES } from '../components/Iconos.jsx'
import { driveReal, facebookReal, listarGrupos, youtubeReal } from '../api.js'

// Publicador manual. Por ahora solo vive en /publicador (modo demo): nada se guarda en la base de datos.
// TikTok usa el login oficial (Sandbox) y sube como borrador cuando hay un video de este equipo; Facebook y YouTube se simulan.
const EXT_VIDEO = /\.(mp4|mov|webm|m4v)$/i
const MB = 1024 * 1024
const tam = (b) => (b ? `${(b / MB).toFixed(1)} MB` : '')
const PRIVACIDAD = [
  { id: 'publico', texto: 'Público' },
  { id: 'amigos', texto: 'Solo amigos' },
  { id: 'privado', texto: 'Privado' },
]
const TARJETA = 'rounded-2xl border border-edge bg-white p-5'
const CAMPO = 'w-full rounded-xl border border-edge bg-white px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const ETIQUETA = 'mb-2 block text-xs font-semibold tracking-[0.12em] uppercase text-slate'
const pad = (n) => String(n).padStart(2, '0')
const hoyLocal = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }

function Interruptor({ activo, onChange, children, deshabilitado = false }) {
  return (
    <label className={`flex items-center justify-between gap-4 py-2 text-sm ${deshabilitado ? 'opacity-50' : ''}`}>
      <span>{children}</span>
      <button type="button" role="switch" aria-checked={activo} disabled={deshabilitado} onClick={() => onChange(!activo)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${activo ? 'bg-brand' : 'bg-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${activo ? 'left-[22px]' : 'left-0.5'}`} />
      </button>
    </label>
  )
}

export default function Publicar({ grupos: gruposDemo, cargando: cargandoDemo, driveApi: driveDemo, onCuentasDrive, conectada: conectadaDemo }) {
  // Mis cuentas reales (solo lectura): si en este navegador hay sesión real, el servidor entrega tus grupos y cuentas
  // (esas rutas exigen sesión); si no, se queda el ejemplo. Publicar sigue siendo prueba: nada se escribe en tus redes ni en la base.
  const [real, setReal] = useState({ estado: 'comprobando', grupos: [], fb: [], yt: [] })
  const [usarReal, setUsarReal] = useState(true)
  useEffect(() => {
    let vivo = true
    Promise.all([listarGrupos(), facebookReal.cuentas().catch(() => []), youtubeReal.cuentas().catch(() => [])])
      .then(([g, fb, yt]) => { if (vivo) setReal({ estado: 'si', grupos: g, fb, yt }) })
      .catch(() => { if (vivo) setReal({ estado: 'no', grupos: [], fb: [], yt: [] }) })
    return () => { vivo = false }
  }, [])
  const modoReal = usarReal && real.estado === 'si'
  const grupos = modoReal ? real.grupos : gruposDemo
  const cargando = modoReal ? false : cargandoDemo
  const driveApi = modoReal ? driveReal : driveDemo
  const demo = !modoReal
  const conectada = (gid, red) => (modoReal
    ? (red === 'facebook' ? real.fb : real.yt).some((c) => c.grupo_id === gid && c.conectado && c.estado === 'conectado')
    : conectadaDemo?.(gid, red))

  const [grupoId, setGrupoId] = useState('')
  const grupo = grupos.find((g) => g.id === grupoId) || grupos[0] || null

  // Videos del Drive del grupo
  const [videos, setVideos] = useState([])
  const [cargandoV, setCargandoV] = useState(false)
  const [errorV, setErrorV] = useState('')
  const [seleccion, setSeleccion] = useState(null) // { tipo: 'drive', id, nombre, tamano } | { tipo: 'local', archivo }
  const [vistaLocal, setVistaLocal] = useState(null)
  const cargaActual = useRef(0)
  const archivoVideo = useRef(null)

  // TikTok oficial (Sandbox): su estado manda sobre el TikTok de ejemplo del grupo
  const [tt, setTt] = useState({ cargado: false, configurado: false, conectado: false, nombre: '' })

  // Redes, detalles y programación
  const [activas, setActivas] = useState({ facebook: false, tiktok: false, youtube: false })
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
    fetch('/api/tiktok/oauth/estado').then((r) => r.json()).then((j) => setTt({ cargado: true, configurado: !!j.configurado, conectado: !!j.conectado, nombre: j.nombre || '' }))
      .catch(() => setTt({ cargado: true, configurado: false, conectado: false, nombre: '' }))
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
        if (e.status === 409 && demo) { // demo: el Drive de ejemplo se conecta solo para tener videos que mostrar
          await driveApi.conectar(g.id, g.nombre)
          onCuentasDrive?.(await driveApi.cuentas())
          raiz = await driveApi.carpeta(g.id, null)
        } else throw e
      }
      const lista = [...raiz.archivos.map((a) => ({ ...a, carpeta: '' }))]
      for (const c of raiz.carpetas) {
        if (c.id === raiz.publicados_id) continue // lo ya publicado no se vuelve a ofrecer
        const sub = await driveApi.carpeta(g.id, c.id)
        lista.push(...sub.archivos.map((a) => ({ ...a, carpeta: c.nombre })))
      }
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

  // Al cambiar de grupo, las redes se encienden solo si el grupo las tiene y están conectadas
  const disponible = (red) => {
    if (!grupo || !grupo.redes.includes(red)) return false
    if (red === 'tiktok') return tt.conectado
    return !!conectada?.(grupo.id, red)
  }
  useEffect(() => {
    if (!grupo) return
    setActivas({ facebook: disponible('facebook'), tiktok: disponible('tiktok'), youtube: disponible('youtube') })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [grupo?.id, tt.conectado])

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

  const hayTiktok = activas.tiktok
  const nombresActivos = useMemo(() => REDES.filter((r) => activas[r.id]).map((r) => r.nombre), [activas])

  function validar() {
    const e = []
    if (!seleccion) e.push('Elige un video del Drive o sube uno de tu equipo.')
    if (!nombresActivos.length) e.push('Enciende al menos una red.')
    if (hayTiktok && !privacidad) e.push('TikTok pide que elijas quién puede ver el video.')
    if (hayTiktok && comercial && !marcaPropia && !marcaTercero) e.push('Si el video promociona algo, indica si es tu marca o contenido de marca.')
    if (hayTiktok && comercial && marcaTercero && privacidad === 'privado') e.push('El contenido de marca no puede ser privado en TikTok.')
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
    const salida = []
    for (const red of REDES.filter((r) => activas[r.id])) {
      if (programar) {
        salida.push({ red: red.nombre, ok: true, texto: `Programado para el ${fecha} a las ${hora} (modo prueba: no se guardó en la base de datos).` })
      } else if (red.id === 'tiktok' && seleccion.tipo === 'local') {
        try {
          const datos = new FormData()
          datos.append('video', seleccion.archivo)
          const r = await fetch('/api/tiktok/oauth/subir', { method: 'POST', body: datos })
          const j = await r.json().catch(() => ({}))
          salida.push({ red: red.nombre, ok: r.ok, texto: r.ok ? (j.mensaje || 'Enviado a TikTok como borrador.') : (j.error || 'TikTok no aceptó el video.') })
        } catch { salida.push({ red: red.nombre, ok: false, texto: 'No se pudo subir el video a TikTok.' }) }
      } else if (red.id === 'tiktok') {
        salida.push({ red: red.nombre, ok: true, texto: 'Simulado: en modo prueba los videos del Drive no se envían a TikTok. Para probar TikTok de verdad sube un video de tu equipo.' })
      } else {
        salida.push({ red: red.nombre, ok: true, texto: 'Simulado en modo prueba: no se publicó nada.' })
      }
    }
    setResultado(salida)
    setEnviando(false)
  }

  if (cargando || real.estado === 'comprobando') return <div className="flex-1" />
  if (!grupo) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="text-2xl font-medium">Primero crea un grupo</h1>
        <p className="mt-3 max-w-sm text-sm text-slate">Publicar usa el Drive y las redes de un grupo.</p>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-8">
      <h1 className="text-2xl font-medium tracking-tight">Publicar</h1>
      <p className="mt-1 text-sm text-slate">Publicación manual. En modo prueba nada se guarda en la base de datos.</p>
      {real.estado === 'si' ? (
        <div className="mt-3 max-w-md">
          <Interruptor activo={usarReal} onChange={(v) => { setUsarReal(v); setGrupoId(''); setResultado([]); setSeleccion(null) }}>Usar mis cuentas reales (solo lectura)</Interruptor>
          {usarReal && <p className="text-xs text-slate">Ves tus grupos, redes y videos del Drive de verdad. Publicar y programar siguen en prueba: no se escribe nada en tus redes.</p>}
        </div>
      ) : (
        <p className="mt-3 max-w-md text-xs text-slate">Con grupos de ejemplo. Para ver tus cuentas reales, inicia sesión en la app principal en este mismo navegador y recarga.</p>
      )}

      {/* Arriba: grupo y redes */}
      <section className={`${TARJETA} mt-6`} aria-label="Dónde publicar">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end">
          <label className="sm:w-64">
            <span className={ETIQUETA}>Grupo</span>
            <select value={grupo.id} onChange={(ev) => { setGrupoId(ev.target.value); setResultado([]) }} className={CAMPO}>
              {grupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
            </select>
          </label>
          <div className="flex flex-1 flex-wrap gap-3">
            {REDES.map(({ id, nombre, Icono }) => {
              const hay = grupo.redes.includes(id)
              const ok = disponible(id)
              return (
                <div key={id} className={`flex items-center gap-3 rounded-xl border border-edge px-4 py-2.5 ${ok ? '' : 'opacity-70'}`}>
                  <Icono size={22} />
                  <div className="leading-tight">
                    <p className="text-sm font-medium">{nombre}</p>
                    {!hay ? <p className="text-xs text-slate">No está en este grupo</p>
                      : !ok ? (id === 'tiktok'
                        ? <a href="/api/tiktok/oauth/iniciar" className="text-xs font-semibold text-brand underline">TikTok desconectado · Conectar</a>
                        : <p className="text-xs text-slate">Desconectado</p>)
                      : <p className="text-xs text-slate">{id === 'tiktok' && tt.nombre ? tt.nombre : 'Conectado'}</p>}
                  </div>
                  <button type="button" role="switch" aria-checked={!!activas[id]} aria-label={`Publicar en ${nombre}`} disabled={!ok}
                    onClick={() => setActivas((a) => ({ ...a, [id]: !a[id] }))}
                    className={`relative ml-2 h-6 w-11 shrink-0 rounded-full transition disabled:cursor-not-allowed ${activas[id] ? 'bg-brand' : 'bg-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
                    <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${activas[id] ? 'left-[22px]' : 'left-0.5'}`} />
                  </button>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {/* Izquierda: video */}
        <section className={TARJETA} aria-label="Video">
          <span className={ETIQUETA}>Video</span>
          {cargandoV && <p className="py-8 text-center text-sm text-slate">Buscando videos en el Drive…</p>}
          {errorV && <p role="alert" className="py-4 text-sm text-red-600">{errorV}</p>}
          {!cargandoV && !errorV && !videos.length && <p className="py-6 text-sm text-slate">No hay videos pendientes en el Drive de este grupo.</p>}
          {!!videos.length && (
            <div className="-mx-1 flex snap-x gap-3 overflow-x-auto px-1 pb-3" role="listbox" aria-label="Videos del Drive">
              {videos.map((v) => {
                const activo = seleccion?.tipo === 'drive' && seleccion.id === v.id
                return (
                  <button key={v.id} type="button" role="option" aria-selected={activo} onClick={() => setSeleccion({ tipo: 'drive', id: v.id, nombre: v.nombre, tamano: v.tamano })}
                    className={`flex h-44 w-32 shrink-0 snap-start flex-col justify-between rounded-xl border p-3 text-left transition ${activo ? 'border-brand bg-brand-soft' : 'border-edge hover:bg-canvas'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
                    <Film size={28} strokeWidth={1.6} aria-hidden="true" className={activo ? 'text-brand' : 'text-slate'} />
                    <span>
                      <span className="line-clamp-3 block text-xs font-medium">{v.nombre.replace(/\.[^.]+$/, '')}</span>
                      <span className="mt-1 block text-[11px] text-slate">{v.carpeta ? `${v.carpeta} · ` : ''}{tam(v.tamano)}</span>
                    </span>
                  </button>
                )
              })}
            </div>
          )}
          <div className="mt-3 border-t border-edge pt-4">
            <input ref={archivoVideo} type="file" accept="video/mp4,video/quicktime,video/webm" className="sr-only" tabIndex={-1}
              onChange={(ev) => { const f = ev.target.files?.[0]; if (f) setSeleccion({ tipo: 'local', archivo: f }) }} />
            <button type="button" onClick={() => archivoVideo.current?.click()}
              className="inline-flex items-center gap-2 rounded-xl border border-edge px-4 py-2.5 text-sm font-medium transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
              <Upload size={16} aria-hidden="true" /> Subir video de mi equipo
            </button>
            {seleccion && (
              <div className="mt-4 text-sm">
                <p className="font-medium">{seleccion.tipo === 'local' ? seleccion.archivo.name : seleccion.nombre}</p>
                <p className="text-xs text-slate">{seleccion.tipo === 'local' ? `De tu equipo · ${tam(seleccion.archivo.size)}` : `Del Drive · ${tam(seleccion.tamano)}`}</p>
                {vistaLocal && <video src={vistaLocal} controls className="mt-3 max-h-64 rounded-xl bg-black" />}
              </div>
            )}
          </div>
        </section>

        {/* Derecha: detalles */}
        <section className={TARJETA} aria-label="Detalles">
          <label>
            <span className={ETIQUETA}>Descripción</span>
            <textarea value={descripcion} onChange={(ev) => setDescripcion(ev.target.value)} rows={4} maxLength={2200} placeholder="Escribe el texto del video, #hashtags y @menciones"
              className={`${CAMPO} resize-y`} />
            <span className="mt-1 block text-right text-xs text-slate">{descripcion.length}/2200</span>
          </label>

          <fieldset className="mt-4">
            <legend className={ETIQUETA}>Quién puede verlo{hayTiktok ? ' (obligatorio en TikTok)' : ''}</legend>
            <div className="flex flex-wrap gap-2">
              {PRIVACIDAD.map((p) => (
                <label key={p.id} className={`cursor-pointer rounded-xl border px-4 py-2 text-sm transition ${privacidad === p.id ? 'border-brand bg-brand-soft font-semibold text-brand' : 'border-edge hover:bg-canvas'}`}>
                  <input type="radio" name="privacidad" value={p.id} checked={privacidad === p.id} onChange={() => setPrivacidad(p.id)} className="sr-only" />
                  {p.texto}
                </label>
              ))}
            </div>
            {hayTiktok && <p className="mt-2 text-xs text-slate">Mientras la app de TikTok no esté auditada, TikTok solo permite publicaciones privadas y el video llega como borrador.</p>}
          </fieldset>

          <div className="mt-4">
            <span className={ETIQUETA}>Portada</span>
            <div className="flex items-center gap-4">
              <label className="flex h-24 w-16 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl border border-dashed border-edge text-slate hover:bg-canvas">
                {vistaPortada ? <img src={vistaPortada} alt="Portada elegida" className="h-full w-full object-cover" /> : <ImagePlus size={22} aria-label="Elegir imagen de portada" />}
                <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(ev) => setPortada(ev.target.files?.[0] || null)} />
              </label>
              <div className="flex-1 text-sm">
                <p className="text-xs text-slate">Imagen para Facebook y YouTube.</p>
                {hayTiktok && (
                  <label className="mt-2 block">
                    <span className="text-xs text-slate">TikTok usa un fotograma del video: segundo {portadaSeg}</span>
                    <input type="range" min={0} max={30} value={portadaSeg} onChange={(ev) => setPortadaSeg(Number(ev.target.value))} className="mt-1 w-full accent-[var(--color-brand,#000)]" />
                  </label>
                )}
              </div>
            </div>
          </div>

          {hayTiktok && (
            <div className="mt-4 border-t border-edge pt-4">
              <span className={ETIQUETA}>Ajustes de TikTok</span>
              <p className="mb-1 text-xs text-slate">Publicas como <strong>{tt.nombre || 'tu cuenta de TikTok'}</strong></p>
              <Interruptor activo={comentarios} onChange={setComentarios}>Permitir comentarios</Interruptor>
              <Interruptor activo={duo} onChange={setDuo}>Permitir dúo</Interruptor>
              <Interruptor activo={stitch} onChange={setStitch}>Permitir stitch</Interruptor>
              <Interruptor activo={comercial} onChange={(v) => { setComercial(v); if (!v) { setMarcaPropia(false); setMarcaTercero(false) } }}>Este video promociona una marca o producto</Interruptor>
              {comercial && (
                <div className="ml-2 border-l-2 border-edge pl-4">
                  <Interruptor activo={marcaPropia} onChange={setMarcaPropia}>Tu marca (promocionas tu propio negocio)</Interruptor>
                  <Interruptor activo={marcaTercero} onChange={setMarcaTercero}>Contenido de marca (promocionas a un tercero)</Interruptor>
                  <p className="text-xs text-slate">TikTok mostrará la etiqueta “Promotional content” o “Paid partnership”.</p>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Programar */}
      <section className={`${TARJETA} mt-6`} aria-label="Cuándo publicar">
        <div className="flex flex-wrap items-center gap-x-8 gap-y-3">
          <div className="inline-flex rounded-xl border border-edge p-1" role="group" aria-label="Cuándo">
            <button type="button" aria-pressed={!programar} onClick={() => setProgramar(false)} className={`rounded-lg px-4 py-2 text-sm ${!programar ? 'bg-black font-semibold text-white' : 'text-slate'}`}>Publicar ahora</button>
            <button type="button" aria-pressed={programar} onClick={() => setProgramar(true)} className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm ${programar ? 'bg-black font-semibold text-white' : 'text-slate'}`}><CalendarClock size={15} aria-hidden="true" />Programar</button>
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
      <section className="mt-6">
        {!!errores.length && (
          <ul role="alert" className="mb-4 space-y-1 rounded-xl border border-red-300 bg-red-50 p-4 text-sm text-red-700">
            {errores.map((t) => <li key={t} className="flex gap-2"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{t}</li>)}
          </ul>
        )}
        {!!resultado.length && (
          <ul role="status" className="mb-4 space-y-2 rounded-xl border border-edge bg-white p-4 text-sm">
            {resultado.map((r) => (
              <li key={r.red} className="flex gap-2">
                {r.ok ? <CircleCheck size={16} className="mt-0.5 shrink-0 text-green-600" aria-hidden="true" /> : <CircleAlert size={16} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />}
                <span><strong>{r.red}:</strong> {r.texto}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs leading-relaxed text-slate">
          Al dar en {programar ? 'Programar' : 'Publicar'} aceptas nuestros <a href="/terminos" target="_blank" rel="noreferrer" className="underline">términos y condiciones</a> y la <a href="/privacidad" target="_blank" rel="noreferrer" className="underline">política de privacidad</a>.
          {hayTiktok && <> Al publicar en TikTok aceptas la <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a>{comercial && marcaTercero && <> y la <a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank" rel="noreferrer" className="underline">Política de contenido de marca</a></>}.</>}
        </p>
        <button type="button" onClick={publicar} disabled={enviando}
          className="mt-4 inline-flex h-12 items-center gap-2 bg-black px-8 text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
          <Send size={15} aria-hidden="true" />{enviando ? 'Enviando…' : programar ? 'Programar' : 'Publicar'}
        </button>
      </section>
    </div>
  )
}
