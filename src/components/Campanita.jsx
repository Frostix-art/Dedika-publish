import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell, Check, X } from 'lucide-react'
import { recordatoriosReal } from '../api.js'

// Campanita de recordatorios (arriba, junto al botón de modo claro/oscuro). Los recordatorios los crea Gemini; aquí solo se ven:
// los avisos que ya llegaron a su hora (con un número rojo si hay sin leer) y los que vienen. Consulta cada medio minuto.
const CADA_MS = 30000
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

function cuando(v) {
  if (!v) return ''
  const [dia, hora] = String(v).split('T')
  const [a, m, d] = dia.split('-').map(Number)
  if (!a || !m || !d) return String(v)
  return `${d} ${MESES[m - 1]}${hora ? `, ${hora.slice(0, 5)}` : ''}`
}

export default function Campanita({ demo }) {
  const [datos, setDatos] = useState({ sin_leer: 0, avisos: [], proximos: [] })
  const [abierto, setAbierto] = useState(false)
  const [error, setError] = useState(null)
  const caja = useRef(null)

  const cargar = useCallback(async () => {
    if (demo) return // el demo no tiene servidor: no hay recordatorios
    try {
      const zona = Intl.DateTimeFormat().resolvedOptions().timeZone
      setDatos(await recordatoriosReal.listar(zona))
      setError(null)
    } catch { /* si falla, se vuelve a intentar en la siguiente vuelta */ }
  }, [demo])

  useEffect(() => {
    cargar()
    const reloj = setInterval(() => { if (!document.hidden) cargar() }, CADA_MS)
    const alVolver = () => { if (!document.hidden) cargar() }
    document.addEventListener('visibilitychange', alVolver)
    return () => { clearInterval(reloj); document.removeEventListener('visibilitychange', alVolver) }
  }, [cargar])

  useEffect(() => {
    if (!abierto) return undefined
    const fuera = (e) => { if (caja.current && !caja.current.contains(e.target)) setAbierto(false) }
    const tecla = (e) => { if (e.key === 'Escape') setAbierto(false) }
    document.addEventListener('mousedown', fuera)
    document.addEventListener('keydown', tecla)
    return () => { document.removeEventListener('mousedown', fuera); document.removeEventListener('keydown', tecla) }
  }, [abierto])

  async function accion(fn) {
    setError(null)
    try { await fn(); await cargar() } catch (e) { setError(e.message) }
  }

  const sinLeer = datos.sin_leer
  const vacio = !datos.avisos.length && !datos.proximos.length
  return (
    <div ref={caja} className="relative">
      <button type="button" onClick={() => setAbierto((a) => !a)} aria-expanded={abierto} aria-haspopup="true"
        aria-label={sinLeer ? `Recordatorios: ${sinLeer} sin leer` : 'Recordatorios'} title="Recordatorios"
        className="relative flex h-10 w-10 items-center justify-center rounded-full text-slate transition hover:bg-canvas hover:text-navy focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
        <Bell size={20} strokeWidth={1.8} aria-hidden="true" />
        {sinLeer > 0 && (
          <span aria-hidden="true" className="absolute right-0.5 top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-[#d93025] px-1 text-[10px] font-semibold leading-none text-white">
            {sinLeer > 9 ? '9+' : sinLeer}
          </span>
        )}
      </button>

      {abierto && (
        <div role="region" aria-label="Recordatorios"
          className="absolute right-0 top-12 z-50 w-[min(22rem,calc(100vw-1.5rem))] overflow-hidden rounded-2xl border border-edge bg-white text-navy shadow-xl">
          <div className="flex items-center justify-between border-b border-edge px-4 py-3">
            <p className="text-sm font-semibold">Recordatorios</p>
            {sinLeer > 0 && (
              <button type="button" onClick={() => accion(recordatoriosReal.todosLeidos)} className="text-xs text-slate underline underline-offset-4 hover:text-navy">
                Marcar todo como leído
              </button>
            )}
          </div>

          <div className="max-h-[26rem] overflow-y-auto">
            {vacio && (
              <p className="px-4 py-6 text-sm text-slate">
                No tienes recordatorios. Pídele a Gemini, por ejemplo: «recuérdame el 4 de noviembre que se acaban los videos de la página…».
              </p>
            )}

            {datos.avisos.length > 0 && (
              <section aria-label="Avisos">
                <h3 className="px-4 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate">Avisos</h3>
                <ul>
                  {datos.avisos.map((r) => {
                    const nuevo = r.estado === 'pendiente'
                    return (
                      <li key={r.id} className={`flex items-start gap-2 border-t border-edge px-4 py-3 ${nuevo ? '' : 'opacity-60'}`}>
                        <span aria-hidden="true" className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${nuevo ? 'bg-[#d93025]' : 'border border-slate'}`} />
                        <div className="min-w-0 flex-1">
                          <p className="break-words text-sm font-medium">{r.texto}</p>
                          <p className="mt-0.5 text-xs text-slate">
                            Aviso: {cuando(r.avisar)}{r.evento ? ` · Evento: ${cuando(r.evento)}` : ''}
                          </p>
                        </div>
                        {nuevo && (
                          <button type="button" onClick={() => accion(() => recordatoriosReal.leido(r.id))} title="Marcar como leído" aria-label={`Marcar como leído: ${r.texto}`}
                            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate hover:bg-canvas hover:text-navy"><Check size={16} /></button>
                        )}
                        <button type="button" onClick={() => accion(() => recordatoriosReal.quitar(r.id))} title="Quitar" aria-label={`Quitar: ${r.texto}`}
                          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate hover:bg-canvas hover:text-navy"><X size={16} /></button>
                      </li>
                    )
                  })}
                </ul>
              </section>
            )}

            {datos.proximos.length > 0 && (
              <section aria-label="Próximos">
                <h3 className="px-4 pb-1 pt-3 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate">Próximos</h3>
                <ul>
                  {datos.proximos.map((r) => (
                    <li key={r.id} className="flex items-start gap-2 border-t border-edge px-4 py-3">
                      <Bell size={14} aria-hidden="true" className="mt-1 shrink-0 text-slate" />
                      <div className="min-w-0 flex-1">
                        <p className="break-words text-sm">{r.texto}</p>
                        <p className="mt-0.5 text-xs text-slate">
                          Te aviso: {cuando(r.avisar)}{r.evento ? ` · Evento: ${cuando(r.evento)}` : ''}
                        </p>
                      </div>
                      <button type="button" onClick={() => accion(() => recordatoriosReal.quitar(r.id))} title="Quitar" aria-label={`Quitar: ${r.texto}`}
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate hover:bg-canvas hover:text-navy"><X size={16} /></button>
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
