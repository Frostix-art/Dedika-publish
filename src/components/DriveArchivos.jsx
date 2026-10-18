import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronRight, ExternalLink, File, FileVideo, Folder, FolderPlus, Pencil, Trash2, Upload } from 'lucide-react'
import { bytes, fecha } from '../formato.js'

const BOTON_NEGRO = 'inline-flex h-9 cursor-pointer items-center gap-2 bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-black'
const BOTON_LINEA = 'inline-flex h-9 items-center gap-2 border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'
const ICONO_ACCION = 'flex h-8 w-8 items-center justify-center text-muted transition hover:text-black focus-visible:outline-2 focus-visible:outline-black'
const FILA = 'grid items-center gap-x-4 grid-cols-[minmax(0,1fr)_auto] sm:grid-cols-[minmax(0,1fr)_96px_88px_104px]'
const ES_VIDEO = /\.(mp4|mov|avi|mkv|webm|m4v)$/i
const nuevoId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

// Explorador de la carpeta DEDIKA APP de la cuenta, como Drive: abres una carpeta, arrastras archivos y se suben.
// La app no guarda nada: cada vez lee Drive, por eso los nombres salen idénticos.
export default function DriveArchivos({ grupoId, api, onFalla, onCambio }) {
  const [datos, setDatos] = useState(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState(null)
  const [aviso, setAviso] = useState(null)
  const [creando, setCreando] = useState(false)
  const [nombreNuevo, setNombreNuevo] = useState('')
  const [editando, setEditando] = useState(null) // { id, valor }
  const [borrando, setBorrando] = useState(null)
  const [arrastrando, setArrastrando] = useState(false)
  const [cola, setCola] = useState([])
  const actualRef = useRef(null)
  const fallaRef = useRef(onFalla)
  const cambioRef = useRef(onCambio)
  const controles = useRef(new Map())
  const profundidad = useRef(0)

  useEffect(() => { fallaRef.current = onFalla; cambioRef.current = onCambio })

  const cargar = useCallback(async (id, silencioso = false) => {
    if (!silencioso) setCargando(true)
    setError(null)
    try {
      const d = await api.carpeta(grupoId, id || undefined)
      actualRef.current = d.ruta[d.ruta.length - 1].id
      setDatos(d)
    } catch (e) {
      setError(e.message || 'No pude abrir la carpeta.')
      if (fallaRef.current) fallaRef.current(e)
    } finally { setCargando(false) }
  }, [api, grupoId])

  useEffect(() => { cargar(null) }, [cargar])

  // ---- subidas: una a la vez, directo a Google
  const actualizar = (id, cambios) => setCola((c) => c.map((x) => (x.id === id ? { ...x, ...cambios } : x)))

  useEffect(() => {
    if (cola.some((x) => x.estado === 'subiendo')) return
    const sig = cola.find((x) => x.estado === 'espera')
    if (!sig || controles.current.has(sig.id)) return
    const ctrl = new AbortController()
    controles.current.set(sig.id, ctrl)
    setCola((c) => c.map((x) => (x.id === sig.id ? { ...x, estado: 'subiendo', progreso: 0 } : x)))
    api.subir(grupoId, sig.padre, sig.archivo, { onProgreso: (p) => actualizar(sig.id, { progreso: p }), senal: ctrl.signal })
      .then(() => {
        actualizar(sig.id, { estado: 'listo', progreso: 1 })
        if (sig.padre === actualRef.current) cargar(actualRef.current, true)
        if (cambioRef.current) cambioRef.current()
      })
      .catch((e) => {
        actualizar(sig.id, e.name === 'AbortError' ? { estado: 'cancelado' } : { estado: 'error', error: e.message || 'No se pudo subir.' })
        if (e.reautorizar && fallaRef.current) fallaRef.current(e)
      })
      .finally(() => controles.current.delete(sig.id))
  }, [cola, api, grupoId, cargar])

  useEffect(() => {
    if (!cola.some((x) => x.estado === 'subiendo' || x.estado === 'espera')) return undefined
    const avisar = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [cola])

  function agregar(lista, hayCarpetas = false) {
    const validos = lista.filter((f) => f.size > 0)
    const omitidos = lista.length - validos.length
    const notas = []
    if (hayCarpetas) notas.push('Las carpetas no se pueden arrastrar: crea la carpeta aquí y arrastra sus archivos.')
    if (omitidos) notas.push(`${omitidos === 1 ? '1 archivo vacío se omitió' : `${omitidos} archivos vacíos se omitieron`}.`)
    setAviso(notas.length ? notas.join(' ') : null)
    if (!validos.length || !datos) return
    const padre = actualRef.current
    const padreNombre = datos.ruta[datos.ruta.length - 1].nombre
    setCola((c) => [...c, ...validos.map((f) => ({ id: nuevoId(), archivo: f, nombre: f.name, tam: f.size, padre, padreNombre, estado: 'espera', progreso: 0, error: null }))])
  }

  function alSoltar(e) {
    e.preventDefault()
    profundidad.current = 0
    setArrastrando(false)
    const entradas = [...(e.dataTransfer.items || [])].map((i) => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null))
    const todos = [...e.dataTransfer.files]
    const archivos = todos.filter((_, i) => !(entradas[i] && entradas[i].isDirectory))
    agregar(archivos, archivos.length < todos.length)
  }
  const esArchivos = (e) => [...(e.dataTransfer?.types || [])].includes('Files')

  function cancelar(x) {
    if (x.estado === 'subiendo') { const c = controles.current.get(x.id); if (c) c.abort() } else actualizar(x.id, { estado: 'cancelado' })
  }

  // ---- carpetas y archivos
  async function crearCarpeta(e) {
    e.preventDefault()
    const nombre = nombreNuevo.trim()
    if (!nombre) return
    try {
      await api.crearCarpeta(grupoId, actualRef.current, nombre)
      setCreando(false); setNombreNuevo(''); setAviso(null)
      await cargar(actualRef.current, true)
    } catch (err) { setAviso(err.message || 'No se pudo crear la carpeta.'); if (fallaRef.current) fallaRef.current(err) }
  }

  async function renombrar(e) {
    e.preventDefault()
    const nombre = editando.valor.trim()
    if (!nombre) return
    try {
      await api.renombrar(grupoId, editando.id, nombre)
      setEditando(null); setAviso(null)
      await cargar(actualRef.current, true)
    } catch (err) { setAviso(err.message || 'No se pudo cambiar el nombre.'); if (fallaRef.current) fallaRef.current(err) }
  }

  async function eliminar(id) {
    setBorrando(null)
    try {
      await api.eliminar(grupoId, id)
      setAviso(null)
      await cargar(actualRef.current, true)
      if (cambioRef.current) cambioRef.current()
    } catch (err) { setAviso(err.message || 'No se pudo eliminar.'); if (fallaRef.current) fallaRef.current(err) }
  }

  const filas = datos ? [...datos.carpetas, ...datos.archivos] : []
  const ruta = datos?.ruta || []
  const pendientes = cola.filter((x) => x.estado === 'espera' || x.estado === 'subiendo').length

  return (
    <div
      onDragEnter={(e) => { if (!esArchivos(e)) return; e.preventDefault(); profundidad.current += 1; setArrastrando(true) }}
      onDragOver={(e) => { if (esArchivos(e)) e.preventDefault() }}
      onDragLeave={(e) => { if (!esArchivos(e)) return; profundidad.current -= 1; if (profundidad.current <= 0) { profundidad.current = 0; setArrastrando(false) } }}
      onDrop={alSoltar}
      className={`relative min-h-[22rem] border border-dashed p-4 transition sm:p-6 ${arrastrando ? 'border-black bg-[#f7f7f7]' : 'border-transparent'}`}>

      <nav aria-label="Ruta de la carpeta" className="flex flex-wrap items-center gap-1 text-lg">
        {ruta.map((r, i) => (
          <span key={r.id} className="flex items-center gap-1">
            {i > 0 && <ChevronRight size={16} className="text-muted" aria-hidden="true" />}
            {i === ruta.length - 1
              ? <span className="font-medium" aria-current="page">{r.nombre}</span>
              : <button type="button" onClick={() => cargar(r.id)} className="text-muted underline-offset-4 transition hover:text-black hover:underline">{r.nombre}</button>}
          </span>
        ))}
      </nav>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <label className={BOTON_NEGRO}>
          <Upload size={15} aria-hidden="true" /> Subir archivos
          <input type="file" multiple className="sr-only" onChange={(e) => { agregar([...e.target.files]); e.target.value = '' }} />
        </label>
        <button type="button" onClick={() => { setCreando((v) => !v); setNombreNuevo('') }} className={BOTON_LINEA}>
          <FolderPlus size={15} aria-hidden="true" /> Nueva carpeta
        </button>
        <span className="text-xs text-muted">o arrastra archivos aquí</span>
      </div>

      {creando && (
        <form onSubmit={crearCarpeta} className="mt-4 flex flex-wrap items-center gap-2">
          <input autoFocus value={nombreNuevo} onChange={(e) => setNombreNuevo(e.target.value)} maxLength={200} placeholder="Nombre de la carpeta"
            aria-label="Nombre de la carpeta nueva" onKeyDown={(e) => { if (e.key === 'Escape') setCreando(false) }}
            className="h-9 w-64 max-w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
          <button type="submit" disabled={!nombreNuevo.trim()} className="h-9 bg-black px-4 text-xs font-semibold text-white disabled:opacity-35">Crear</button>
          <button type="button" onClick={() => setCreando(false)} className="text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
        </form>
      )}

      {aviso && <p role="status" className="mt-4 max-w-xl border border-black px-3.5 py-3 text-xs leading-relaxed">{aviso}</p>}
      {error && <p role="alert" className="mt-4 max-w-xl border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}

      <div className="mt-6 border-t border-line">
        <div className={`${FILA} border-b border-soft py-2.5`}>
          <span className="etiqueta text-[10px] text-muted">Nombre</span>
          <span className="etiqueta hidden text-[10px] text-muted sm:block">Modificado</span>
          <span className="etiqueta hidden text-[10px] text-muted sm:block">Tamaño</span>
          <span />
        </div>

        {cargando && !datos && <p className="py-10 text-center text-sm text-muted">Abriendo carpeta…</p>}
        {datos && !filas.length && !error && (
          <p className="py-14 text-center text-sm text-muted">Esta carpeta está vacía. Arrastra archivos aquí para subirlos.</p>
        )}

        <ul className={cargando && datos ? 'opacity-50 transition' : 'transition'}>
          {filas.map((f) => (
            <li key={f.id} className="border-b border-soft">
              <div className={`${FILA} py-2.5`}>
                {editando?.id === f.id ? (
                  <form onSubmit={renombrar} className="col-span-full flex flex-wrap items-center gap-2">
                    <input autoFocus value={editando.valor} onChange={(e) => setEditando({ id: f.id, valor: e.target.value })} maxLength={200} aria-label="Nuevo nombre"
                      onKeyDown={(e) => { if (e.key === 'Escape') setEditando(null) }}
                      className="h-9 min-w-0 flex-1 border border-black bg-white px-3 text-sm outline-none focus:ring-2 focus:ring-black focus:ring-offset-1" />
                    <button type="submit" className="h-9 bg-black px-4 text-xs font-semibold text-white">Guardar</button>
                    <button type="button" onClick={() => setEditando(null)} className="text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                  </form>
                ) : (
                  <>
                    {f.carpeta ? (
                      <button type="button" onClick={() => cargar(f.id)} className="flex min-w-0 items-center gap-3 text-left text-sm hover:underline hover:underline-offset-4">
                        <Folder size={20} strokeWidth={1.6} className="shrink-0" aria-hidden="true" /><span className="truncate">{f.nombre}</span>
                      </button>
                    ) : (
                      <span className="flex min-w-0 items-center gap-3 text-sm">
                        {ES_VIDEO.test(f.nombre) ? <FileVideo size={20} strokeWidth={1.6} className="shrink-0 text-[#d93025]" aria-hidden="true" /> : <File size={20} strokeWidth={1.6} className="shrink-0 text-muted" aria-hidden="true" />}
                        <span className="truncate" title={f.nombre}>{f.nombre}</span>
                      </span>
                    )}
                    <span className="hidden text-xs text-muted sm:block">{fecha(f.modificado)}</span>
                    <span className="hidden text-xs text-muted sm:block">{f.carpeta ? '—' : bytes(f.tamano)}</span>
                    <span className="flex justify-end">
                      {f.enlace && <a href={f.enlace} target="_blank" rel="noopener noreferrer" className={ICONO_ACCION} title="Abrir en Drive" aria-label={`Abrir ${f.nombre} en Drive`}><ExternalLink size={16} /></a>}
                      <button type="button" onClick={() => setEditando({ id: f.id, valor: f.nombre })} className={ICONO_ACCION} title="Cambiar nombre" aria-label={`Cambiar nombre de ${f.nombre}`}><Pencil size={16} /></button>
                      <button type="button" onClick={() => setBorrando(f.id)} className={`${ICONO_ACCION} hover:text-rec`} title="Mover a la papelera" aria-label={`Eliminar ${f.nombre}`}><Trash2 size={16} /></button>
                    </span>
                  </>
                )}
              </div>
              {borrando === f.id && (
                <p className="flex flex-wrap items-center gap-4 pb-3 text-xs">
                  <span>¿Mover «{f.nombre}» a la papelera de Drive?</span>
                  <button type="button" onClick={() => eliminar(f.id)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, mover</button>
                  <button type="button" onClick={() => setBorrando(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                </p>
              )}
            </li>
          ))}
        </ul>
      </div>

      {arrastrando && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-white/80">
          <p className="border border-black bg-white px-5 py-4 text-sm font-medium">Suelta para subir a «{ruta.length ? ruta[ruta.length - 1].nombre : 'esta carpeta'}»</p>
        </div>
      )}

      {cola.length > 0 && (
        <div className="sticky bottom-4 z-10 mt-8 border border-black bg-white shadow-sm">
          <div className="flex items-center justify-between border-b border-soft px-4 py-2.5">
            <p className="etiqueta text-[10px]">{pendientes ? `Subiendo (${pendientes} pendiente${pendientes === 1 ? '' : 's'})` : 'Subidas'}</p>
            <button type="button" onClick={() => setCola((c) => c.filter((x) => x.estado === 'espera' || x.estado === 'subiendo'))}
              className="text-xs text-muted underline underline-offset-4 hover:text-black">Limpiar terminadas</button>
          </div>
          <ul className="max-h-60 divide-y divide-soft overflow-y-auto">
            {cola.map((x) => (
              <li key={x.id} className="px-4 py-3">
                <div className="flex items-center justify-between gap-4">
                  <p className="min-w-0 truncate text-sm" title={x.nombre}>{x.nombre}</p>
                  <p className={`shrink-0 text-xs ${x.estado === 'error' ? 'text-rec' : x.estado === 'listo' ? 'text-ok' : 'text-muted'}`}>
                    {x.estado === 'espera' && 'En espera'}
                    {x.estado === 'subiendo' && `${Math.round(x.progreso * 100)}%`}
                    {x.estado === 'listo' && 'Listo en Drive'}
                    {x.estado === 'cancelado' && 'Cancelado'}
                    {x.estado === 'error' && 'Falló'}
                  </p>
                </div>
                <p className="mt-0.5 truncate text-[11px] text-muted">A «{x.padreNombre}» · {bytes(x.tam)}</p>
                {(x.estado === 'subiendo' || x.estado === 'espera') && (
                  <div className="mt-2 h-1 w-full bg-soft" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(x.progreso * 100)} aria-label={`Subiendo ${x.nombre}`}>
                    <div className="h-full bg-black transition-[width]" style={{ width: `${x.progreso * 100}%` }} />
                  </div>
                )}
                {x.estado === 'error' && <p role="alert" className="mt-1.5 text-xs text-rec">{x.error}</p>}
                <div className="mt-1.5 flex gap-4 text-xs">
                  {(x.estado === 'subiendo' || x.estado === 'espera') && <button type="button" onClick={() => cancelar(x)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>}
                  {(x.estado === 'error' || x.estado === 'cancelado') && <button type="button" onClick={() => actualizar(x.id, { estado: 'espera', progreso: 0, error: null })} className="font-semibold underline underline-offset-4">Reintentar</button>}
                  {(x.estado === 'listo' || x.estado === 'error' || x.estado === 'cancelado') && <button type="button" onClick={() => setCola((c) => c.filter((y) => y.id !== x.id))} className="text-muted underline underline-offset-4 hover:text-black">Quitar</button>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
