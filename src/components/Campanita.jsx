import { useCallback, useEffect, useRef, useState } from 'react'
import { Archive, Bell, Trash2 } from 'lucide-react'
import { recordatoriosReal } from '../api.js'

// Campanita de notificaciones (arriba, junto al botón de modo claro/oscuro). Los recordatorios los crea Gemini; aquí solo salen
// los avisos que YA llegaron a su hora, con un número rojo. Al abrir la campanita se leen: al cerrarla se marcan como leídos y
// desaparecen. Si uno se quiere conservar, el botón «Archivar» lo deja debajo cada vez que se abra, hasta que se borre del archivo.
const CADA_MS = 3600000 // una vez por hora
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

function cuando(v) {
  if (!v) return ''
  const [dia, hora] = String(v).split('T')
  const [a, m, d] = dia.split('-').map(Number)
  if (!a || !m || !d) return String(v)
  return `${d} ${MESES[m - 1]}${hora ? `, ${hora.slice(0, 5)}` : ''}`
}

export default function Campanita({ demo }) {
  const [datos, setDatos] = useState({ sin_leer: 0, avisos: [] })
  const [abierto, setAbierto] = useState(false)
  const [error, setError] = useState(null)
  const caja = useRef(null)
  const visto = useRef(datos)
  visto.current = datos

  const cargar = useCallback(async () => {
    if (demo) return // el demo no tiene servidor: no hay avisos
    try {
      const zona = Intl.DateTimeFormat().resolvedOptions().timeZone
      setDatos(await recordatoriosReal.listar(zona))
    } catch { /* si falla, se vuelve a intentar en la siguiente vuelta */ }
  }, [demo])

  useEffect(() => {
    cargar()
    const reloj = setInterval(() => { if (!document.hidden) cargar() }, CADA_MS)
    const alVolver = () => { if (!document.hidden) cargar() }
    document.addEventListener('visibilitychange', alVolver)
    return () => { clearInterval(reloj); document.removeEventListener('visibilitychange', alVolver) }
  }, [cargar])

  // Al cerrar la campanita, lo que estaba a la vista sin leer queda leído (y deja de mostrarse). Lo archivado se queda.
  const cerrar = useCallback(async () => {
    setAbierto(false)
    const ids = visto.current.avisos.filter((r) => r.estado === 'pendiente').map((r) => r.id)
    if (!ids.length || demo) return
    try { await recordatoriosReal.todosLeidos(ids) } catch { /* se marcarán la próxima vez */ }
    cargar()
  }, [demo, cargar])

  useEffect(() => {
    if (!abierto) return undefined
    const fuera = (e) => { if (caja.current && !caja.current.contains(e.target)) cerrar() }
    const tecla = (e) => { if (e.key === 'Escape') cerrar() }
    document.addEventListener('mousedown', fuera)
    document.addEventListener('keydown', tecla)
    return () => { document.removeEventListener('mousedown', fuera); document.removeEventListener('keydown', tecla) }
  }, [abierto, cerrar])

  async function accion(fn) {
    setError(null)
    try { await fn(); await cargar() } catch (e) { setError(e.message) }
  }

  const sinLeer = datos.sin_leer
  const nuevos = datos.avisos.filter((r) => r.estado === 'pendiente')
  const archivados = datos.avisos.filter((r) => r.estado === 'archivado')
  return (
    <div ref={caja} className="relative">
      <button type="button" onClick={() => (abierto ? cerrar() : setAbierto(true))} aria-expanded={abierto} aria-haspopup="true"
        aria-label={sinLeer ? `Notificaciones: ${sinLeer} sin leer` : 'Notificaciones'} title="Notificaciones"
        className="relative flex h-10 w-10 items-center justify-center rounded-full text-slate transition hover:bg-canvas hover:text-navy focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
        <Bell size={20} strokeWidth={1.8} aria-hidden="true" />
        {sinLeer > 0 && (
          <span aria-hidden="true" className="absolute right-0.5 top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-[#d93025] px-1 text-[10px] font-semibold leading-none text-white">
            {sinLeer > 9 ? '9+' : sinLeer}
          </span>
        )}
      </button>

      {abierto && (
        <div role="region" aria-label="Notificaciones"
          className="absolute right-0 top-12 z-50 w-[min(22rem,calc(100vw-1.5rem))] overflow-hidden rounded-2xl border border-edge bg-white text-navy shadow-xl">
          <div className="border-b border-edge px-4 py-3">
            <p className="text-sm font-semibold">Notificaciones</p>
          </div>

          <div className="max-h-[26rem] overflow-y-auto">
            {!nuevos.length && !archivados.length && (
              <p className="px-4 py-6 text-sm text-slate">No tienes notificaciones.</p>
            )}

            {nuevos.length > 0 && (
              <section aria-label="Nuevas">
                <h3 className="px-4 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate">Nuevas</h3>
                <ul>
                  {nuevos.map((r) => (
                    <li key={r.id} className="flex items-start gap-2 border-t border-edge px-4 py-3">
                      <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[#d93025]" />
                      <div className="min-w-0 flex-1">
                        <p className="break-words text-sm font-medium">{r.texto}</p>
                        <p className="mt-0.5 text-xs text-slate">{r.evento ? `Evento: ${cuando(r.evento)}` : `Aviso: ${cuando(r.avisar)}`}</p>
                      </div>
                      <button type="button" onClick={() => accion(() => recordatoriosReal.archivar(r.id))} title="Archivar (se queda guardada)" aria-label={`Archivar: ${r.texto}`}
                        className="flex shrink-0 items-center gap-1 rounded-full border border-edge px-2.5 py-1 text-xs text-slate hover:bg-canvas hover:text-navy">
                        <Archive size={13} aria-hidden="true" />Archivar
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {archivados.length > 0 && (
              <section aria-label="Archivadas">
                <h3 className="px-4 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate">Archivadas</h3>
                <ul>
                  {archivados.map((r) => (
                    <li key={r.id} className="flex items-start gap-2 border-t border-edge px-4 py-3">
                      <Archive size={14} aria-hidden="true" className="mt-1 shrink-0 text-slate" />
                      <div className="min-w-0 flex-1">
                        <p className="break-words text-sm">{r.texto}</p>
                        <p className="mt-0.5 text-xs text-slate">{r.evento ? `Evento: ${cuando(r.evento)}` : `Aviso: ${cuando(r.avisar)}`}</p>
                      </div>
                      <button type="button" onClick={() => accion(() => recordatoriosReal.quitar(r.id))} title="Borrar del archivo" aria-label={`Borrar del archivo: ${r.texto}`}
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate hover:bg-canvas hover:text-navy"><Trash2 size={16} /></button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
          {error && <p role="alert" className="border-t border-edge px-4 py-2 text-xs text-[#d93025]">{error}</p>}
        </div>
      )}
    </div>
  )
}
