import { useCallback, useEffect, useRef, useState } from 'react'
import { File, FileVideo, Trash2 } from 'lucide-react'
import { bytes, fecha, gb } from '../formato.js'

const ES_VIDEO = /\.(mp4|mov|avi|mkv|webm|m4v)$/i

// Almacenamiento: lo que ya se publicó vive en YA PUBLICADOS y funciona como caché. Se puede borrar para liberar espacio
// en la cuenta de Drive del grupo; el borrado es definitivo (no pasa por la papelera de Drive).
export default function DriveAlmacenamiento({ grupoId, api, activa, onFalla, onCambio }) {
  const [datos, setDatos] = useState(null)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState(null)
  const [confirmaId, setConfirmaId] = useState(null)
  const [confirmaTodo, setConfirmaTodo] = useState(false)
  const [vaciando, setVaciando] = useState(null) // cantidad borrada hasta ahora
  const [aviso, setAviso] = useState(null)
  const fallaRef = useRef(onFalla)
  const cambioRef = useRef(onCambio)
  useEffect(() => { fallaRef.current = onFalla; cambioRef.current = onCambio })

  const cargar = useCallback(async () => {
    setCargando(true); setError(null)
    try { setDatos(await api.almacenamiento(grupoId)) } catch (e) {
      setError(e.message || 'No pude leer el almacenamiento.')
      if (fallaRef.current) fallaRef.current(e)
    } finally { setCargando(false) }
  }, [api, grupoId])

  useEffect(() => { if (activa) cargar() }, [activa, cargar])

  async function eliminar(id) {
    setConfirmaId(null); setAviso(null)
    try {
      await api.eliminar(grupoId, id, true)
      await cargar()
      if (cambioRef.current) cambioRef.current()
    } catch (e) { setAviso(e.message || 'No se pudo eliminar.') }
  }

  async function vaciar() {
    setConfirmaTodo(false); setAviso(null); setVaciando(0)
    let total = 0
    try {
      for (let i = 0; i < 200; i += 1) { // por lotes: cada llamada borra un grupo de archivos
        const r = await api.vaciar(grupoId)
        total += r.borrados
        setVaciando(total)
        if (!r.quedan) break
      }
      setAviso(total ? `Listo: se borraron ${total} elemento${total === 1 ? '' : 's'} de YA PUBLICADOS.` : 'YA PUBLICADOS ya estaba vacío.')
    } catch (e) {
      setAviso(e.message || 'No se pudo vaciar.')
    } finally {
      setVaciando(null)
      await cargar()
      if (cambioRef.current) cambioRef.current()
    }
  }

  const n = datos?.archivos.length || 0
  const pct = datos?.limite ? Math.min(100, Math.max(1, (datos.usado / datos.limite) * 100)) : 0

  return (
    <section aria-label="Almacenamiento: ya publicados">
      <p className="etiqueta text-muted">Ya publicados · caché</p>
      <p className="mt-3 max-w-xl text-sm font-light leading-relaxed text-[#333]">
        Lo que ya se publicó pasa a la carpeta YA PUBLICADOS de esta cuenta. Sirve de caché: ocupa espacio, pero puedes borrarlo cuando quieras.
        El borrado es definitivo y no pasa por la papelera de Drive.
      </p>

      {error && <p role="alert" className="mt-5 max-w-xl border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {aviso && <p role="status" className="mt-5 max-w-xl border border-black px-3.5 py-3 text-xs leading-relaxed">{aviso}</p>}

      {!datos && cargando && <p className="mt-10 text-sm text-muted">Leyendo Drive…</p>}

      {datos && (
        <>
          <div className="mt-8 flex flex-wrap gap-x-14 gap-y-6">
            <div>
              <p className="text-3xl font-medium tracking-tight">{bytes(datos.total)}</p>
              <p className="mt-1 text-xs text-muted">{n} archivo{n === 1 ? '' : 's'} en la caché{datos.parcial ? ' (se muestran los primeros)' : ''}</p>
            </div>
            <div className="min-w-0 basis-64">
              <p className="text-3xl font-medium tracking-tight">{gb(datos.usado)}</p>
              <p className="mt-1 text-xs text-muted">de {datos.limite ? gb(datos.limite) : 'espacio ilimitado'} usados en la cuenta</p>
              {datos.limite && (
                <div className="mt-3 h-1 w-full max-w-xs bg-soft" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label="Espacio usado de la cuenta">
                  <div className="h-full bg-black" style={{ width: `${pct}%` }} />
                </div>
              )}
            </div>
          </div>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            {confirmaTodo ? (
              <span className="flex flex-wrap items-center gap-4 text-xs">
                <span>¿Borrar definitivamente todo YA PUBLICADOS?</span>
                <button type="button" onClick={vaciar} className="font-semibold text-rec underline underline-offset-4">Sí, vaciar</button>
                <button type="button" onClick={() => setConfirmaTodo(false)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
              </span>
            ) : (
              <button type="button" onClick={() => setConfirmaTodo(true)} disabled={!n || vaciando !== null}
                className="inline-flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:border-rec hover:bg-rec hover:text-white disabled:cursor-not-allowed disabled:opacity-35">
                {vaciando !== null ? `Borrando… (${vaciando})` : 'Vaciar caché'}
              </button>
            )}
          </div>

          <div className="mt-8 border-t border-line">
            {!n && <p className="py-12 text-center text-sm text-muted">No hay nada en YA PUBLICADOS. Los videos publicados aparecerán aquí.</p>}
            <ul>
              {datos.archivos.map((f) => (
                <li key={f.id} className="border-b border-soft">
                  <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-2.5 sm:grid-cols-[minmax(0,1fr)_96px_88px_40px]">
                    <span className="flex min-w-0 items-center gap-3 text-sm">
                      {ES_VIDEO.test(f.nombre) ? <FileVideo size={20} strokeWidth={1.6} className="shrink-0 text-[#d93025]" aria-hidden="true" /> : <File size={20} strokeWidth={1.6} className="shrink-0 text-muted" aria-hidden="true" />}
                      <span className="min-w-0">
                        <span className="block truncate" title={f.nombre}>{f.nombre}</span>
                        {f.ruta && <span className="block truncate text-[11px] text-muted">{f.ruta}</span>}
                      </span>
                    </span>
                    <span className="hidden text-xs text-muted sm:block">{fecha(f.modificado)}</span>
                    <span className="hidden text-xs text-muted sm:block">{bytes(f.tamano)}</span>
                    <button type="button" onClick={() => setConfirmaId(f.id)} title="Borrar definitivamente" aria-label={`Borrar ${f.nombre} definitivamente`}
                      className="flex h-8 w-8 items-center justify-center justify-self-end text-muted transition hover:text-rec focus-visible:outline-2 focus-visible:outline-black"><Trash2 size={16} /></button>
                  </div>
                  {confirmaId === f.id && (
                    <p className="flex flex-wrap items-center gap-4 pb-3 text-xs">
                      <span>¿Borrar «{f.nombre}» definitivamente?</span>
                      <button type="button" onClick={() => eliminar(f.id)} className="font-semibold text-rec underline underline-offset-4">Sí, borrar</button>
                      <button type="button" onClick={() => setConfirmaId(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </section>
  )
}
