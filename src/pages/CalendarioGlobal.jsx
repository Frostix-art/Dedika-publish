import { useEffect, useMemo, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ChevronLeft, ChevronRight, X, ExternalLink, Hand } from 'lucide-react'
import { getGlobalCalendar, cancelSuperYoutube } from '../api.js'
import PageHeader from '../PageHeader.jsx'
import { NET, NETS, NetBadge } from './GlobalBits.jsx'

const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
const DIAS = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb']
const ESTADO = { publicado: 'Publicado', programado: 'Programado', manual: 'Manual' }

const pad = (n) => String(n).padStart(2, '0')
const keyOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

// Punto de color por red: lleno = publicado, hueco = programado.
function Dot({ ev }) {
  const c = NET[ev.red].color
  const hollow = ev.estado === 'programado'
  return <span className="h-2 w-2 rounded-full" style={{ backgroundColor: hollow ? 'transparent' : c, border: `1.5px solid ${c}` }} />
}

export default function CalendarioGlobal() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [pagina, setPagina] = useState('todas')
  const [redes, setRedes] = useState({ facebook: true, youtube: true, tiktok: true })
  const [current, setCurrent] = useState(() => { const d = new Date(); d.setDate(1); return d })
  const [selected, setSelected] = useState(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const load = () => getGlobalCalendar().then(setData).catch((e) => setError(e.message))
    load()
    const t = window.setInterval(load, 60000)
    return () => window.clearInterval(t)
  }, [tick])

  const events = useMemo(() => (data?.events || []).filter((e) => redes[e.red] && (pagina === 'todas' || e.clave === pagina)), [data, redes, pagina])
  const byDay = useMemo(() => {
    const m = {}
    for (const e of events) (m[e.dia] ||= []).push(e)
    return m
  }, [events])

  const year = current.getFullYear()
  const month = current.getMonth()
  const cells = [
    ...Array.from({ length: new Date(year, month, 1).getDay() }, () => null),
    ...Array.from({ length: new Date(year, month + 1, 0).getDate() }, (_, i) => i + 1),
  ]
  const todayKey = keyOf(new Date())
  const selectedItems = selected ? byDay[selected] || [] : []
  const pages = data?.pages || []
  const shown = pagina === 'todas' ? pages : pages.filter((p) => p.clave === pagina)
  const upcoming = events.filter((e) => e.estado === 'programado' && e.dia >= todayKey)

  return (
    <div>
      <PageHeader
        eyebrow="Global · las 3 redes"
        title="Calendario de publicaciones"
        description="Todo lo que ya salió y lo que está programado en Facebook, YouTube y TikTok, por día. Lee el registro de F:\ETER PUBLISARE."
      />

      <div className="mb-4 flex flex-wrap gap-3 lg:items-center lg:justify-between">
        <div className="flex flex-wrap border border-panel-line">
          {[{ clave: 'todas', nombre: 'Todas' }, ...pages].map((p) => (
            <button key={p.clave} onClick={() => { setPagina(p.clave); setSelected(null) }}
              className={`min-w-[96px] border-r border-panel-line px-3 py-2.5 font-mono text-xs uppercase tracking-wider transition-colors last:border-r-0 ${
                pagina === p.clave ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
              }`}>
              {p.nombre}
            </button>
          ))}
        </div>
        <div className="flex gap-1.5">
          {NETS.map((n) => (
            <button key={n} onClick={() => setRedes((r) => ({ ...r, [n]: !r[n] }))}
              className={`rounded-full border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider transition-opacity ${redes[n] ? '' : 'opacity-35'}`}
              style={{ borderColor: `${NET[n].color}88`, color: NET[n].color }}>
              {NET[n].label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="mb-4 font-mono text-sm text-[#E8A0A0]">{error}</p>}

      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_300px] lg:items-start lg:gap-5">
        <div className="min-w-0">
          <div className="mb-4 flex items-center justify-between">
            <button onClick={() => setCurrent(new Date(year, month - 1, 1))} className="border border-panel-line bg-panel p-2 transition-colors hover:border-amber hover:text-amber"><ChevronLeft size={16} /></button>
            <span className="font-mono text-sm uppercase tracking-wider text-amber">{MESES[month]} {year}</span>
            <button onClick={() => setCurrent(new Date(year, month + 1, 1))} className="border border-panel-line bg-panel p-2 transition-colors hover:border-amber hover:text-amber"><ChevronRight size={16} /></button>
          </div>
          <div className="mb-1.5 grid grid-cols-7 gap-1.5 font-mono text-[11px] uppercase tracking-wider text-amber-dim">
            {DIAS.map((d) => <div key={d} className="py-1 text-center">{d}</div>)}
          </div>
          <div className="grid grid-cols-7 gap-1.5">
            {cells.map((day, i) => {
              if (!day) return <div key={`e${i}`} />
              const key = `${year}-${pad(month + 1)}-${pad(day)}`
              const items = byDay[key] || []
              return (
                <button key={key} disabled={!items.length} onClick={() => setSelected(key)}
                  className={`min-h-[84px] border bg-panel p-1.5 text-left transition-colors xl:min-h-[100px] ${items.length ? 'cursor-pointer hover:border-amber' : 'cursor-default'} ${key === todayKey ? 'border-amber-dim' : 'border-panel-line'}`}>
                  <div className={`font-mono text-xs ${key === todayKey ? 'text-amber' : 'text-muted'}`}>{day}</div>
                  {items.length > 0 && (
                    <>
                      <div className="mt-1.5 flex flex-wrap gap-1">{items.slice(0, 12).map((e, j) => <Dot key={j} ev={e} />)}</div>
                      <div className="mt-1.5 font-mono text-[10px] text-amber">{items.length} pub.</div>
                    </>
                  )}
                </button>
              )
            })}
          </div>
          <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] text-muted">
            <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-muted" /> Publicado</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full border-[1.5px] border-muted" /> Programado</span>
            <span>TikTok se publica solo en las páginas con cuenta conectada (API de terceros, BulkPublish); en las demás es manual y solo guarda el día.</span>
          </p>
        </div>

        <aside className="mt-5 space-y-4 lg:sticky lg:top-16 lg:mt-0">
          <div className="border border-panel-line bg-panel p-5">
            <p className="mb-3 font-mono text-[11px] uppercase tracking-wider text-amber">Falta publicar</p>
            {shown.map((p) => (
              <div key={p.clave} className="border-t border-panel-line/60 py-2 first:border-t-0 first:pt-0">
                <p className="mb-1 font-mono text-xs text-paper">{p.nombre} <span className="text-muted">· {p.videos} videos</span></p>
                <div className="flex flex-wrap gap-1.5">
                  {NETS.filter((n) => redes[n]).map((n) => (
                    <span key={n} className="rounded-full border px-2 py-0.5 font-mono text-[10px]"
                      style={{ borderColor: `${NET[n].color}66`, color: NET[n].color }}>
                      {NET[n].label}: {p.sin_cuenta[n] ? 'sin cuenta' : p.pendientes[n]}
                    </span>
                  ))}
                </div>
              </div>
            ))}
            {!shown.length && <p className="font-mono text-xs text-muted">Sin datos todavía.</p>}
          </div>
          <div className="border border-panel-line bg-panel p-5">
            <p className="mb-3 font-mono text-[11px] uppercase tracking-wider text-amber">Próximas programadas</p>
            {upcoming.length === 0 && <p className="font-mono text-xs text-muted">No hay publicaciones programadas por delante.</p>}
            {upcoming.slice(0, 8).map((e, i) => (
              <div key={i} className="border-t border-panel-line/60 py-2 first:border-t-0 first:pt-0">
                <p className="font-mono text-[11px] text-amber">{e.dia.split('-').reverse().join('/')}{e.hora ? ` · ${e.hora}` : ''}</p>
                <p className="truncate text-[13px] text-paper">{e.titulo}</p>
                <p className="mt-0.5 flex items-center gap-1.5"><NetBadge net={e.red} small /> <span className="font-mono text-[10px] text-muted">{e.pagina}</span></p>
              </div>
            ))}
          </div>
        </aside>
      </div>

      <AnimatePresence>
        {selected && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 z-10 flex items-center justify-center bg-black/60 p-6" onClick={() => setSelected(null)}>
            <motion.div initial={{ opacity: 0, y: 16, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }}
              transition={{ duration: 0.18 }} onClick={(e) => e.stopPropagation()}
              className="max-h-[80vh] w-full max-w-lg overflow-y-auto border border-panel-line bg-panel p-6">
              <div className="mb-4 flex items-center justify-between">
                <p className="font-mono text-xs uppercase tracking-wider text-amber">{selected.split('-').reverse().join('/')} — {selectedItems.length} publicación(es)</p>
                <button onClick={() => setSelected(null)} className="text-muted hover:text-paper"><X size={18} /></button>
              </div>
              {selectedItems.map((e, i) => (
                <div key={i} className="mb-3 border border-panel-line bg-bg p-3.5 last:mb-0">
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <NetBadge net={e.red} />
                    <span className="border border-panel-line px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-muted">{ESTADO[e.estado] || e.estado}</span>
                  </div>
                  <p className="text-sm text-paper">{e.titulo}</p>
                  <p className="mt-1 font-mono text-[11px] text-muted">
                    {e.pagina}{e.hora ? ` · ${e.hora}` : ''}
                    {e.red === 'tiktok' && <span className="ml-2 inline-flex items-center gap-1"><Hand size={10} /> manual</span>}
                  </p>
                  {e.url && (
                    <a href={e.url} target="_blank" rel="noreferrer" className="mt-1.5 inline-flex items-center gap-1 font-mono text-[11px] text-amber hover:underline">
                      Abrir en {NET[e.red].label} <ExternalLink size={11} />
                    </a>
                  )}
                  {e.cola_id && (
                    <button
                      onClick={async () => {
                        try { await cancelSuperYoutube(e.cola_id); setTick((n) => n + 1); setSelected(null) } catch (err) { setError(err.message) }
                      }}
                      className="mt-2 block border border-panel-line px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-muted hover:border-[#E8A0A0] hover:text-[#E8A0A0]">
                      Cancelar subida programada
                    </button>
                  )}
                </div>
              ))}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
