import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CalendarClock, ChevronDown, CircleAlert, CircleCheck, Film, Globe, Lock, Play, Send, Upload, Users, X } from 'lucide-react'
import { Facebook, TikTok, YouTube } from '../components/Iconos.jsx'

// Pantalla Publicar (/cuenta): grupo y redes arriba, videos del Drive a la izquierda y detalles a la derecha.
// Facebook y YouTube se publican ya o se programan; TikTok se publica al momento con las reglas de Direct Post
// (privacidad sin valor preseleccionado, comentarios/dúo/stitch los activa la persona, aviso de consentimiento antes del botón).
// El diseño es el de la pantalla de prueba del /publicador; la lógica y la API son las reales (app/publicar.py).
// Subir desde el equipo (botón o arrastrar): el video se sube directo a la carpeta principal del Drive del grupo (driveApi.subir, con progreso)
// y, cuando ya está en Drive, queda elegido y se publica desde ahí igual que cualquier otro: la publicación no sabe que vino del equipo.

const VIDEO = /\.(mp4|mov|m4v|webm)$/i
const MB = 1024 * 1024
const esArchivos = (e) => Array.from(e.dataTransfer?.types || []).includes('Files')
const tam = (b) => (b ? `${(b / MB).toFixed(1)} MB` : '')
const grande = (url) => (url ? url.replace(/=s\d+$/, '=s400') : null)
const PRIVACIDAD = [
  { id: 'publico', texto: 'Público', Icono: Globe },
  { id: 'amigos', texto: 'Solo amigos', Icono: Users },
  { id: 'privado', texto: 'Privado', Icono: Lock },
]
const YT_PRIV = { publico: 'public', amigos: 'unlisted', privado: 'private' }   // YouTube no tiene "amigos": el equivalente es "no listado"
const REDES_DESTINO = [
  { id: 'tiktok', nombre: 'TikTok', Icono: TikTok, fondo: 'bg-black text-white' },
  { id: 'facebook', nombre: 'Facebook', Icono: Facebook, fondo: 'bg-white' },
  { id: 'youtube', nombre: 'YouTube', Icono: YouTube, fondo: 'bg-white' },
]
const NOMBRES = { facebook: 'Facebook', youtube: 'YouTube', tiktok: 'TikTok' }
const ESTADO = {
  programado: ['Programado', 'text-brand'], subiendo: ['Enviando…', 'text-brand'], publicado: ['Publicado', 'text-emerald-600'],
  sin_confirmar: ['Sin confirmar: revisa la red', 'text-amber-600'], vencido: ['No salió a su hora', 'text-amber-600'],
  fallido: ['Con error', 'text-red-600'], cancelado: ['Cancelado', 'text-slate'],
}
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-sm'
const CAMPO = 'w-full rounded-xl border border-edge bg-white px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const ETIQUETA = 'mb-2 block text-xs font-semibold uppercase tracking-[0.12em] text-slate'
const BOTON = 'inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

const pad = (n) => String(n).padStart(2, '0')
const hoyLocal = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }
const formatoHora = (iso) => {
  try { return new Date(iso).toLocaleString('es', { dateStyle: 'medium', timeStyle: 'short' }) } catch { return iso || '' }
}
// El servidor recibe la hora con zona explícita (UTC), así no depende de dónde esté el servidor.
const aIso = (local) => new Date(local).toISOString().replace(/\.\d{3}Z$/, '+00:00')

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

// Menú desplegable de privacidad (guía de TikTok): sin valor por defecto; las opciones que TikTok no permite quedan grises, con aviso al pasar el cursor.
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
function Miniatura({ v, activo, onElegir, onVer }) {
  const [rota, setRota] = useState(false)
  const url = grande(v.miniatura)
  const sinImg = !url || rota       // sin miniatura: tarjeta neutra, igual que el resto de la página
  return (
    <div className="relative h-56 w-full">
    <button type="button" role="option" aria-selected={activo} onClick={onElegir}
      className={`group relative h-full w-full overflow-hidden rounded-2xl text-left shadow-sm ring-2 transition ${sinImg ? 'border border-edge bg-brand-soft' : ''} ${activo ? 'ring-brand' : 'ring-transparent hover:ring-edge'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand`}>
      {!sinImg
        ? <img src={url} alt="" referrerPolicy="no-referrer" loading="lazy" onError={() => setRota(true)} className="absolute inset-0 h-full w-full object-cover" />
        : <span className="absolute inset-x-0 top-0 flex h-36 items-center justify-center text-slate/50"><Film size={34} strokeWidth={1.5} aria-hidden="true" /></span>}
      {!sinImg && <span className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/10 to-transparent" />}
      {(activo || !onVer) && (
        <span className={`absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-full ${activo ? 'bg-brand text-white' : sinImg ? 'border border-edge bg-white text-slate' : 'bg-black/50 text-white'} backdrop-blur`}>
          {activo ? <CircleCheck size={18} aria-hidden="true" /> : <Play size={14} fill="currentColor" aria-hidden="true" />}
        </span>
      )}
      <span className={`absolute inset-x-0 bottom-0 p-3 ${sinImg ? 'text-navy' : 'text-white'}`}>
        <span className="line-clamp-2 block text-xs font-semibold leading-tight">{v.nombre.replace(/\.[^.]+$/, '')}</span>
        <span className={`mt-0.5 block text-[10px] ${sinImg ? 'text-slate' : 'opacity-80'}`}>{v.carpeta ? `${v.carpeta} · ` : ''}{tam(v.tamano)}</span>
      </span>
    </button>
    {onVer && (
      <button type="button" onClick={() => onVer(v)} aria-label={`Ver vista previa de ${v.nombre.replace(/\.[^.]+$/, '')}`}
        className={`absolute left-1/2 top-[34%] flex h-12 w-12 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full shadow-lg backdrop-blur transition hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${sinImg ? 'border border-edge bg-white text-navy hover:bg-white' : 'bg-black/55 text-white hover:bg-black/75'}`}>
        <Play size={22} fill="currentColor" aria-hidden="true" />
      </button>
    )}
    </div>
  )
}

// Vista previa: reproduce el video del Drive (la app lo reenvía por tramos, no lo guarda) para verlo antes de elegirlo.
function VistaPrevia({ v, url, elegido, onElegir, onCerrar }) {
  const [fallo, setFallo] = useState(false)
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onCerrar() }
    document.addEventListener('keydown', tecla)
    return () => document.removeEventListener('keydown', tecla)
  }, [onCerrar])
  return (
    <div role="dialog" aria-modal="true" aria-label={`Vista previa: ${v.nombre}`} onClick={onCerrar}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-sm overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-center justify-between gap-3 px-4 py-3">
          <span className="min-w-0 truncate text-sm font-semibold">{v.nombre.replace(/\.[^.]+$/, '')}</span>
          <button type="button" autoFocus onClick={onCerrar} aria-label="Cerrar vista previa" className="shrink-0 rounded-full p-1 text-slate hover:text-navy"><X size={18} aria-hidden="true" /></button>
        </div>
        {fallo
          ? <p role="alert" className="px-4 pb-4 text-sm text-red-600">No pude reproducir este video aquí (puede que Drive aún lo esté procesando o que el formato no lo admita el navegador). Puedes elegirlo y publicarlo igual.</p>
          : <video src={url} controls autoPlay playsInline preload="metadata" onError={() => setFallo(true)} className="max-h-[70vh] w-full bg-black" />}
        <div className="flex justify-end px-4 py-3">
          <button type="button" onClick={() => { onElegir(); onCerrar() }} disabled={elegido}
            className="rounded-xl bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{elegido ? 'Ya está elegido' : 'Elegir este video'}</button>
        </div>
      </div>
    </div>
  )
}

export default function Publicar({ grupos, cargando, driveApi, api, fotoPagina, onNuevoGrupo, onDrive, onConectar }) {
  const [grupoId, setGrupoId] = useState('')
  const [redes, setRedes] = useState(null)               // { drive, facebook, youtube, tiktok } del grupo elegido
  const [errorRedes, setErrorRedes] = useState('')
  const [videos, setVideos] = useState([])
  const [cargandoV, setCargandoV] = useState(false)
  const [errorV, setErrorV] = useState('')
  const [video, setVideo] = useState(null)
  const [viendo, setViendo] = useState(null)             // video abierto en la vista previa
  const [elegidas, setElegidas] = useState({ facebook: false, youtube: false, tiktok: false })
  const [descripcion, setDescripcion] = useState('')
  const [titulo, setTitulo] = useState('')               // solo YouTube
  const [tags, setTags] = useState('')                   // solo YouTube
  const [privacidad, setPrivacidad] = useState('')
  const [comentarios, setComentarios] = useState(false)
  const [duo, setDuo] = useState(false)
  const [stitch, setStitch] = useState(false)
  const [comercial, setComercial] = useState(false)
  const [marcaPropia, setMarcaPropia] = useState(false)
  const [marcaTercero, setMarcaTercero] = useState(false)
  const [portadaSeg, setPortadaSeg] = useState(0)
  const [creador, setCreador] = useState(null)           // lo que TikTok permite a esta cuenta
  const [errorCreador, setErrorCreador] = useState('')
  const [programar, setProgramar] = useState(false)
  const [fecha, setFecha] = useState('')
  const [hora, setHora] = useState('')
  const [errores, setErrores] = useState([])
  const [enviando, setEnviando] = useState(false)
  const [resultados, setResultados] = useState({})
  const [estado, setEstado] = useState([])
  const [subida, setSubida] = useState(null)             // { nombre, tamano, progreso, guardando } mientras sube a Drive
  const [errorSubida, setErrorSubida] = useState('')
  const [arrastrando, setArrastrando] = useState(false)
  const grupoActual = useRef('')
  const cargaActual = useRef(0)
  const abortar = useRef(null)
  const archivoPc = useRef(null)

  useEffect(() => () => abortar.current?.abort(), [])   // al salir de la pantalla se corta la subida en curso

  useEffect(() => { if (!grupoId && grupos.length) setGrupoId(grupos[0].id) }, [grupos, grupoId])

  const leerEstado = useCallback(() => {
    if (!grupoId) return
    api.estado(grupoId).then((l) => { if (grupoActual.current === grupoId) setEstado(l || []) }).catch(() => {})
  }, [api, grupoId])

  // Al cambiar de grupo se empieza de cero: redes conectadas, videos y lista de publicaciones.
  useEffect(() => {
    grupoActual.current = grupoId
    abortar.current?.abort(); setSubida(null); setErrorSubida(''); setArrastrando(false); setViendo(null)
    setRedes(null); setErrorRedes(''); setVideos([]); setVideo(null); setErrorV('')
    setElegidas({ facebook: false, youtube: false, tiktok: false }); setCreador(null); setErrorCreador('')
    setResultados({}); setErrores([]); setEstado([])
    setDescripcion(''); setTitulo(''); setTags(''); setPrivacidad(''); setComentarios(false); setDuo(false); setStitch(false)
    setComercial(false); setMarcaPropia(false); setMarcaTercero(false); setPortadaSeg(0)
    if (!grupoId) return
    api.redes(grupoId).then((r) => { if (grupoActual.current === grupoId) setRedes(r) })
      .catch((e) => { if (grupoActual.current === grupoId) setErrorRedes(e.message) })
    leerEstado()
  }, [grupoId, api, leerEstado])

  // Videos del Drive: los de la carpeta raíz y los de sus subcarpetas, sin lo ya publicado (no se vuelve a ofrecer).
  useEffect(() => {
    if (!grupoId || !redes?.drive) return
    const turno = ++cargaActual.current
    const vigente = () => turno === cargaActual.current && grupoActual.current === grupoId
    setCargandoV(true); setErrorV(''); setVideos([])
    ;(async () => {
      try {
        const raiz = await driveApi.carpeta(grupoId, null)
        const subs = await Promise.all(raiz.carpetas.filter((c) => c.id !== raiz.publicados_id)
          .map((c) => driveApi.carpeta(grupoId, c.id).then((s) => s.archivos.map((a) => ({ ...a, carpeta: c.nombre }))).catch(() => [])))
        const lista = [...raiz.archivos.map((a) => ({ ...a, carpeta: '' })), ...subs.flat()].filter((a) => VIDEO.test(a.nombre))
        if (vigente()) setVideos(lista)
      } catch (e) {
        if (vigente()) setErrorV(e.message || 'No se pudo leer el Drive de este grupo.')
      }
      if (vigente()) setCargandoV(false)
    })()
  }, [grupoId, redes, driveApi])

  // TikTok exige consultar al creador al mostrar la pantalla de publicar: se hace al marcar TikTok.
  useEffect(() => {
    if (!elegidas.tiktok || !grupoId || creador) return
    setErrorCreador('')
    api.tiktokCreador(grupoId).then((d) => { if (grupoActual.current === grupoId) setCreador(d) })
      .catch((e) => { if (grupoActual.current === grupoId) setErrorCreador(e.message) })
  }, [elegidas.tiktok, grupoId, creador, api])

  useEffect(() => {
    const t = setInterval(leerEstado, 15000)
    return () => clearInterval(t)
  }, [leerEstado])

  // Si TikTok bloquea comentarios, dúo o stitch para esta cuenta, quedan apagados y sin poder activarse.
  useEffect(() => {
    if (creador?.comentarios_bloqueados) setComentarios(false)
    if (creador?.duo_bloqueado) setDuo(false)
    if (creador?.stitch_bloqueado) setStitch(false)
  }, [creador])

  const tiktokActivo = elegidas.tiktok
  const opcionesTt = creador?.privacidad || null
  const privadoPorMarca = (id) => id === 'privado' && tiktokActivo && comercial && marcaTercero
  const bloqueada = (id) => privadoPorMarca(id) || (tiktokActivo && !!opcionesTt && !opcionesTt.includes(id))
  // Si la opción elegida deja de estar permitida (otra cuenta, contenido de marca), se limpia: TikTok no admite un valor preseleccionado.
  useEffect(() => { if (privacidad && bloqueada(privacidad)) setPrivacidad('') })   // eslint-disable-line react-hooks/exhaustive-deps

  const elegirVideo = (v) => {
    setVideo(v); setResultados({}); setErrores([]); setPortadaSeg(0)
    setTitulo((t) => t || v.nombre.replace(/\.[^.]+$/, ''))
  }

  const duracionVideo = video?.duracion_seg || null
  const excedeDuracion = !!(tiktokActivo && creador?.max_seg && duracionVideo && duracionVideo > creador.max_seg)

  const problemas = () => {
    const e = []
    if (!video) e.push('Elige un video de tu Drive.')
    if (!elegidas.facebook && !elegidas.youtube && !elegidas.tiktok) e.push('Elige al menos una red para publicar.')
    if (elegidas.youtube && !titulo.trim()) e.push('Escribe el título del video para YouTube.')
    if (programar) {
      if (!fecha || !hora) e.push('Elige el día y la hora para programar.')
      else if (new Date(`${fecha}T${hora}`).getTime() < Date.now() + 3 * 60000) e.push('La hora debe ser al menos 3 minutos desde ahora.')
      if (elegidas.tiktok) e.push('TikTok se publica al momento: quítalo o elige "Publicar ahora".')
    }
    if (tiktokActivo) {
      if (errorCreador) e.push(errorCreador)
      else if (!creador) e.push('Espera a que TikTok entregue los datos de tu cuenta.')
      if (!privacidad) e.push('TikTok pide que elijas quién puede ver el video.')
      if (comercial && !marcaPropia && !marcaTercero) e.push('Si el video promociona algo, indica si es tu marca o contenido de marca.')
      if (excedeDuracion) e.push(`El video dura ${Math.round(duracionVideo)} s y TikTok permite hasta ${creador.max_seg} s en esta cuenta.`)
    }
    return e
  }

  async function enviar() {
    const e = problemas()
    setErrores(e)
    if (e.length) return
    setEnviando(true); setResultados({})
    const res = {}
    const cuerpo = {}
    if (elegidas.facebook) cuerpo.facebook = { descripcion }
    if (elegidas.youtube) cuerpo.youtube = { titulo: titulo.trim(), descripcion, tags, privacidad: YT_PRIV[privacidad] || 'public' }
    if (programar) cuerpo.cuando = aIso(`${fecha}T${hora}`)
    if (cuerpo.facebook || cuerpo.youtube) {
      try {
        const r = await api.publicar(grupoId, video.id, cuerpo)
        Object.assign(res, r.resultado)
      } catch (err) {
        for (const red of ['facebook', 'youtube']) if (cuerpo[red]) res[red] = { ok: false, error: err.message }
      }
    }
    if (elegidas.tiktok) {
      try {
        const r = await api.tiktokPublicar(grupoId, video.id, {
          descripcion, privacidad, comentarios, duo, stitch,
          comercial, marca_propia: marcaPropia, marca_tercero: marcaTercero, portada_seg: portadaSeg,
        })
        res.tiktok = { ok: true, mensaje: r.mensaje || 'Enviado a TikTok.' }
      } catch (err) {
        res.tiktok = { ok: false, error: err.message }
      }
    }
    setResultados(res); setEnviando(false); leerEstado()
  }

  // Sube un video del equipo a la carpeta principal del Drive del grupo; al terminar lo deja elegido para publicar desde Drive.
  async function subirVideo(archivo) {
    if (!archivo || subida || !grupoId) return
    setErrorSubida(''); setResultados({}); setErrores([])
    if (!(VIDEO.test(archivo.name) || (archivo.type || '').startsWith('video/'))) { setErrorSubida('Ese archivo no es un video. Usa MP4, MOV, M4V o WEBM.'); return }
    if (!archivo.size) { setErrorSubida('El archivo está vacío.'); return }
    const gid = grupoId
    const control = new AbortController()
    abortar.current = control
    setSubida({ nombre: archivo.name, tamano: archivo.size, progreso: 0, guardando: false })
    try {
      const raiz = await driveApi.carpeta(gid, null)
      const padre = raiz.ruta?.[raiz.ruta.length - 1]?.id || null
      const nuevo = await driveApi.subir(gid, padre, archivo, {
        senal: control.signal,
        onProgreso: (p) => { if (grupoActual.current === gid) setSubida((s) => (s ? { ...s, progreso: p, guardando: p >= 1 } : s)) },
      })
      if (grupoActual.current !== gid) return                      // cambiaste de grupo: el video quedó en el Drive del anterior
      let fila = null
      try { fila = (await driveApi.carpeta(gid, null)).archivos.find((a) => a.id === nuevo.id) } catch { /* se usa lo que devolvió la subida */ }
      const v = { ...(fila || { id: nuevo.id, nombre: nuevo.nombre || nuevo.name || archivo.name, tamano: Number(nuevo.tamano || nuevo.size) || archivo.size, miniatura: nuevo.miniatura || nuevo.thumbnailLink || null }), carpeta: '' }
      setVideos((l) => [v, ...l.filter((x) => x.id !== v.id)])
      elegirVideo(v)
      setSubida(null)
    } catch (e) {
      if (grupoActual.current !== gid) return
      setSubida(null)
      if (e?.name !== 'AbortError') setErrorSubida(e?.message || 'No se pudo subir el video a tu Drive.')
    } finally {
      if (abortar.current === control) abortar.current = null
    }
  }

  async function cancelar(p) {
    try { await api.cancelar(grupoId, p.red, p.id) } catch (e) { setResultados((r) => ({ ...r, [p.red]: { ok: false, error: e.message } })) }
    leerEstado()
  }

  if (cargando) return <div className="flex-1" />
  if (!grupos.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="text-2xl font-medium">Primero crea un grupo</h1>
        <p className="mt-3 max-w-sm text-sm text-slate">Publicar usa el Drive y las redes de un grupo.</p>
        <button type="button" onClick={onNuevoGrupo} className={`${BOTON} mt-6`}>Crear mi primer grupo</button>
      </div>
    )
  }

  const grupo = grupos.find((g) => g.id === grupoId) || grupos[0]
  const sinDrive = redes && !redes.drive
  const hayRedes = redes && REDES_DESTINO.some((r) => redes[r.id])
  const sePuedeBloquear = tiktokActivo && (!!errorCreador || excedeDuracion || (comercial && !marcaPropia && !marcaTercero))
  const avisoMarca = 'La visibilidad del contenido de marca no puede ser privada.'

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
            <select value={grupo.id} onChange={(ev) => setGrupoId(ev.target.value)} className={CAMPO}>
              {grupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
            </select>
          </label>
          <fieldset>
            <legend className={ETIQUETA}>2 · Plataformas destino</legend>
            {errorRedes && <p role="alert" className="mb-2 text-sm text-red-600">{errorRedes}</p>}
            <div className="grid gap-3 sm:grid-cols-3">
              {REDES_DESTINO.map(({ id, nombre, Icono, fondo }) => {
                const conectado = !!redes?.[id]
                const marcado = elegidas[id]
                return (
                  <label key={id} className={`flex flex-wrap items-center gap-3 rounded-2xl border-2 p-3 transition ${conectado ? 'cursor-pointer' : 'cursor-default'} ${marcado ? 'border-brand bg-brand-soft' : 'border-edge hover:bg-canvas'}`}>
                    <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-edge ${fondo}`}><Icono size={22} /></span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">{nombre}</span>
                      <span className={`flex items-center gap-1.5 text-xs ${conectado ? 'text-emerald-600' : 'text-slate'}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${conectado ? 'bg-emerald-500' : 'bg-slate/50'}`} />{conectado ? 'Conectado' : 'Desconectado'}
                      </span>
                    </span>
                    {conectado
                      ? <input type="checkbox" checked={marcado} onChange={(ev) => setElegidas((x) => ({ ...x, [id]: ev.target.checked }))} aria-label={`Publicar en ${nombre}`} className="h-5 w-5 shrink-0 accent-[var(--color-brand)]" />
                      : <button type="button" onClick={(ev) => { ev.preventDefault(); onConectar?.() }} className="w-full shrink-0 rounded-lg bg-brand px-3 py-2 text-center text-xs font-semibold text-white shadow transition hover:opacity-90">Conectar</button>}
                  </label>
                )
              })}
            </div>
            {redes && !hayRedes && <p className="mt-3 text-sm text-slate">Este grupo todavía no tiene redes conectadas. Conéctalas en Mis grupos.</p>}
          </fieldset>
        </div>
      </section>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        {/* Izquierda: video, modalidad y botón */}
        <section className={`${TARJETA} ${arrastrando ? 'ring-2 ring-brand' : ''}`} aria-label="Video y publicación"
          onDragOver={(ev) => { if (esArchivos(ev)) { ev.preventDefault(); if (redes?.drive && !subida) setArrastrando(true) } }}
          onDragLeave={(ev) => { if (!ev.currentTarget.contains(ev.relatedTarget)) setArrastrando(false) }}
          onDrop={(ev) => { if (!esArchivos(ev)) return; ev.preventDefault(); setArrastrando(false); if (redes?.drive) subirVideo(ev.dataTransfer.files?.[0]) }}>
          <Titulo Icono={Film} color="bg-fuchsia-50 text-fuchsia-600">Seleccionar video de Drive</Titulo>
          {sinDrive && (
            <p className="py-6 text-sm text-slate">Este grupo todavía no tiene Drive conectado.{' '}
              <button type="button" onClick={() => onDrive(grupo.id)} className="font-semibold text-brand underline">Conectar Drive</button></p>
          )}
          {cargandoV && <p className="py-10 text-center text-sm text-slate">Buscando videos en el Drive…</p>}
          {errorV && <p role="alert" className="py-4 text-sm text-red-600">{errorV}</p>}
          {!cargandoV && !errorV && redes?.drive && !videos.length && <p className="py-6 text-sm text-slate">No hay videos pendientes en el Drive de este grupo.</p>}
          {!!videos.length && (
            <div className="grid max-h-[30rem] grid-cols-3 gap-2 overflow-y-auto pr-1" role="listbox" aria-label="Videos del Drive">
              {videos.map((v) => <Miniatura key={v.id} v={v} activo={video?.id === v.id} onElegir={() => elegirVideo(v)}
                onVer={driveApi.vistaUrl ? setViendo : undefined} />)}
            </div>
          )}
          {viendo && driveApi.vistaUrl && (
            <VistaPrevia v={viendo} url={driveApi.vistaUrl(grupo.id, viendo.id)} elegido={video?.id === viendo.id}
              onElegir={() => elegirVideo(viendo)} onCerrar={() => setViendo(null)} />
          )}
          {redes?.drive && (
            <>
              <input ref={archivoPc} type="file" accept="video/mp4,video/quicktime,video/x-m4v,video/webm,.mp4,.mov,.m4v,.webm" className="sr-only" tabIndex={-1}
                onChange={(ev) => { const f = ev.target.files?.[0]; ev.target.value = ''; subirVideo(f) }} />
              {subida ? (
                <div role="status" className="mt-4 rounded-xl border border-brand/30 bg-brand-soft p-4 text-sm">
                  <div className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate font-semibold">{subida.nombre}</span>
                    {!subida.guardando && <button type="button" onClick={() => abortar.current?.abort()} className="flex shrink-0 items-center gap-1 text-xs font-semibold text-slate underline hover:text-navy"><X size={14} aria-hidden="true" />Cancelar</button>}
                  </div>
                  <div className="mt-3 h-2 overflow-hidden rounded-full bg-white" role="progressbar" aria-label="Subiendo a tu Drive" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(subida.progreso * 100)}>
                    <div className="h-full rounded-full bg-brand transition-all" style={{ width: `${Math.round(subida.progreso * 100)}%` }} />
                  </div>
                  <p className="mt-2 text-xs text-slate">
                    {subida.guardando ? 'Ya está en tu Drive. Preparándolo para publicar…' : `Subiendo a tu Drive… ${Math.round(subida.progreso * 100)}% de ${tam(subida.tamano)}`}
                  </p>
                </div>
              ) : (
                <button type="button" onClick={() => archivoPc.current?.click()}
                  className={`mt-4 flex w-full flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed px-4 py-5 text-sm font-semibold text-brand transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${arrastrando ? 'border-brand bg-brand-soft' : 'border-brand/30 hover:bg-brand-soft'}`}>
                  <span className="flex items-center gap-2"><Upload size={16} aria-hidden="true" /> Subir video de mi equipo</span>
                  <span className="text-xs font-normal text-slate">o arrastra el archivo aquí. Se guarda en tu Drive y se publica desde ahí.</span>
                </button>
              )}
              {errorSubida && <p role="alert" className="mt-2 text-sm text-red-600">{errorSubida}</p>}
            </>
          )}
          {video && (
            <div className="mt-4 text-sm">
              <p className="font-semibold">{video.nombre}</p>
              <p className="text-xs text-slate">Del Drive{video.tamano ? ` · ${tam(video.tamano)}` : ''}{duracionVideo ? ` · ${Math.round(duracionVideo)} s` : ''}</p>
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
              <>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <label><span className="sr-only">Día</span><input type="date" min={hoyLocal()} value={fecha} onChange={(ev) => setFecha(ev.target.value)} className={CAMPO} /></label>
                  <label><span className="sr-only">Hora</span><input type="time" value={hora} onChange={(ev) => setHora(ev.target.value)} className={CAMPO} /></label>
                </div>
                <p className="mt-3 text-sm text-slate">Facebook y YouTube salen solos a esa hora, aunque cierres la página. TikTok todavía no se puede programar aquí.</p>
              </>
            )}

            {!!errores.length && (
              <ul role="alert" className="mt-4 space-y-1 rounded-2xl border border-red-300 bg-red-50 p-4 text-sm text-red-700">
                {errores.map((t) => <li key={t} className="flex gap-2"><CircleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{t}</li>)}
              </ul>
            )}
            {Object.keys(resultados).length > 0 && (
              <ul aria-live="polite" className="mt-4 space-y-2 rounded-2xl border border-edge bg-white p-4 text-sm shadow-sm">
                {Object.entries(resultados).map(([red, r]) => (
                  <li key={red} className="flex gap-2">
                    {r.ok ? <CircleCheck size={18} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" /> : <CircleAlert size={18} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />}
                    <span><strong>{NOMBRES[red]}:</strong> {r.ok ? r.mensaje : r.error}</span>
                  </li>
                ))}
              </ul>
            )}

            {/* Declaraciones ANTES del botón (guía de TikTok): consentimiento de música / contenido de marca y aviso de procesamiento. */}
            {tiktokActivo && (
              <p className="mt-5 text-sm leading-relaxed">
                Al publicar en TikTok aceptas la {comercial && marcaTercero
                  ? <><a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank" rel="noreferrer" className="underline">Política de contenido de marca</a>{' y la '}<a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a></>
                  : <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a>}.
              </p>
            )}
            <p className="mt-2 text-xs leading-relaxed text-slate">
              Al dar en {programar ? 'Programar' : 'Publicar'} aceptas nuestros <a href="/terminos" target="_blank" rel="noreferrer" className="underline">términos y condiciones</a> y la <a href="/privacidad" target="_blank" rel="noreferrer" className="underline">política de privacidad</a>.
            </p>
            {tiktokActivo && <p className="mt-2 text-xs leading-relaxed text-slate">Después de publicar, TikTok puede tardar unos minutos en procesar el video y mostrarlo en tu perfil. Tu video solo se envía a TikTok cuando pulsas Publicar.</p>}
            <div title={tiktokActivo && comercial && !marcaPropia && !marcaTercero ? 'Debes indicar si tu contenido promociona tu marca, a un tercero o ambos.' : undefined}>
              <button type="button" onClick={enviar} disabled={enviando || sePuedeBloquear}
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

          {elegidas.youtube && (
            <div className="mt-2 grid gap-3 sm:grid-cols-2">
              <label><span className={ETIQUETA}>Título (YouTube)</span>
                <input value={titulo} onChange={(ev) => setTitulo(ev.target.value)} maxLength={100} className={CAMPO} /></label>
              <label><span className={ETIQUETA}>Etiquetas (YouTube)</span>
                <input value={tags} onChange={(ev) => setTags(ev.target.value)} placeholder="Separadas por coma" className={CAMPO} /></label>
            </div>
          )}

          <fieldset className="mt-4">
            <legend className={ETIQUETA}>¿Quién puede verlo?{tiktokActivo ? ' (obligatorio en TikTok)' : ''}</legend>
            <SelectorPrivacidad valor={privacidad} onChange={setPrivacidad} bloqueada={bloqueada} aviso={(id) => (privadoPorMarca(id) ? avisoMarca : undefined)} />
            {tiktokActivo && comercial && marcaTercero && <p className="mt-2 text-xs text-slate">{avisoMarca}</p>}
            {elegidas.youtube && <p className="mt-2 text-xs text-slate">En YouTube, "Solo amigos" se publica como "No listado".</p>}
          </fieldset>

          <div className="mt-5">
            <span className={ETIQUETA}>Portada y fotograma</span>
            <div className="flex items-center gap-4 rounded-2xl border border-edge p-3">
              <span className="flex h-24 w-16 shrink-0 items-center justify-center overflow-hidden rounded-xl border-2 border-dashed border-edge text-slate">
                {video?.miniatura
                  ? <img src={grande(video.miniatura)} alt="Video elegido" referrerPolicy="no-referrer" className="h-full w-full object-cover" />
                  : <Film size={24} aria-hidden="true" />}
              </span>
              <label className="block flex-1 text-sm">
                <span className="flex justify-between text-xs"><span className="font-semibold">Seleccionar fotograma</span><span className="text-brand">{portadaSeg} seg</span></span>
                <input type="range" min={0} max={duracionVideo ? Math.max(1, Math.floor(duracionVideo)) : 30} value={portadaSeg} onChange={(ev) => setPortadaSeg(Number(ev.target.value))} className="mt-2 w-full accent-[var(--color-brand)]" />
                <span className="text-xs text-slate">Desplaza para elegir el momento clave del video como portada (se aplica en TikTok).</span>
              </label>
            </div>
          </div>

          <div className="mt-5 border-t border-edge pt-4">
            <span className="mb-1 block text-xs font-semibold tracking-[0.12em] text-slate uppercase">Ajustes adicionales de red</span>
            <p className="mb-1 text-xs text-slate">{tiktokActivo ? <>Publicas en TikTok como <strong>{creador?.usuario || 'tu cuenta'}</strong></> : 'Estos ajustes se aplican a TikTok.'}</p>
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
                {(marcaPropia || marcaTercero) && <p className="text-xs text-slate">{`Tu foto/video se etiquetará como '${marcaTercero ? 'Paid partnership' : 'Promotional content'}'`}</p>}
              </div>
            )}
          </div>
        </section>
      </div>

      {estado.length > 0 && (
        <section className={`${TARJETA} mt-6`} aria-label="Últimas publicaciones">
          <span className={ETIQUETA}>Últimas publicaciones</span>
          <ul className="divide-y divide-edge">
            {estado.map((p) => {
              const [texto, color] = ESTADO[p.estado] || [p.estado, 'text-slate']
              return (
                <li key={`${p.red}-${p.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 text-sm">
                  <span className="w-20 shrink-0 font-semibold">{NOMBRES[p.red]}</span>
                  <span className="min-w-0 flex-1 truncate">{p.titulo || p.archivo}</span>
                  <span className="text-slate">{formatoHora(p.programada_para)}</span>
                  <span className={`font-semibold ${color}`} title={p.mensaje || undefined}>{texto}</span>
                  {p.cancelable && <button type="button" onClick={() => cancelar(p)} className="text-slate underline hover:text-navy">Cancelar</button>}
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </div>
  )
}
