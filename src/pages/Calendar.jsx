import { useEffect, useMemo, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ChevronLeft, ChevronRight, X, ExternalLink } from 'lucide-react'
import { getAccounts, getPublications, getPagesHealth, thumbUrl } from '../api.js'
import PageHeader from '../PageHeader.jsx'

// Semáforo literal: carcasa negra con tres focos (rojo, naranja, verde).
// "muerte" deja el semáforo completamente apagado (ningún foco encendido);
// "rojo" enciende el foco rojo;
// "naranja" (3 a 5 días, justo) el de en medio; "verde" (más de 5 días) el de abajo.
const LAMP_COLORS = { red: '#FF7191', orange: '#F8C35C', green: '#63D8BC' }
const LEVEL_LAMP = { muerte: null, rojo: 'red', naranja: 'orange', verde: 'green' }
const LEVEL_TEXT = {
  muerte: 'text-rec',
  rojo: 'text-rec',
  naranja: 'text-[#F8C35C]',
  verde: 'text-ok',
}
const LEVEL_HINT = {
  muerte: 'Sin publicaciones por delante',
  rojo: 'Por debajo del mínimo de 3 días',
  naranja: 'Justo: cumple el mínimo (3 a 5 días)',
  verde: 'Colchón sano (más de 5 días)',
}

function TrafficLight({ level, size = 'lg' }) {
  const lit = LEVEL_LAMP[level]
  const lamp = size === 'lg' ? 'w-14 h-14' : 'w-3.5 h-3.5'
  const box = size === 'lg' ? 'p-3 gap-3 rounded-2xl' : 'p-1 gap-1 rounded-md'
  return (
    <div className={`inline-flex flex-col bg-black border border-panel-line ${box}`} role="img" aria-label={`Semáforo: ${level}`}>
      {['red', 'orange', 'green'].map((k) => {
        const on = lit === k
        return (
          <span
            key={k}
            className={`${lamp} rounded-full transition-all`}
            style={{
              backgroundColor: LAMP_COLORS[k],
              opacity: on ? 1 : 0.14,
              boxShadow: on && size === 'lg' ? `0 0 22px 4px ${LAMP_COLORS[k]}99` : 'none',
            }}
          />
        )
      })}
    </div>
  )
}

function SemaforoPanel({ health, allHealth, onPick }) {
  if (!health) {
    return (
      <aside className="bg-panel border border-panel-line p-5 text-center">
        <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-3">Semáforo</p>
        <p className="font-mono text-xs text-muted">Sin datos del semáforo todavía.</p>
      </aside>
    )
  }
  const noData = health.last_date === null
  return (
    <aside className="bg-panel border border-panel-line p-5">
      <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-4 text-center">Semáforo — {health.name}</p>
      <div className="flex justify-center mb-4">
        <TrafficLight level={health.level} />
      </div>
      <p className={`font-grot font-bold text-2xl text-center leading-none ${LEVEL_TEXT[health.level]}`}>{health.label}</p>
      <p className="font-mono text-3xl text-paper text-center mt-2">{noData ? '—' : health.days}</p>
      <p className="font-mono text-[10px] uppercase tracking-wider text-amber-dim text-center mb-3">
        {noData ? 'sin publicaciones' : 'días por delante'}
      </p>
      <p className="font-mono text-[11px] text-muted text-center mb-4">{LEVEL_HINT[health.level]}</p>
      <div className="font-mono text-[11px] text-muted leading-relaxed border-t border-panel-line pt-3">
        Última fecha cubierta: {health.last_date ? health.last_date.split('-').reverse().join('/') : '—'}<br />
        Días con publicación por delante: {health.covered_days}<br />
        Archivos pendientes: {health.pending_stock}
        {health.days_needed > 0 && <><br /><span className="text-rec">Faltan {health.days_needed} día(s) para el mínimo</span></>}
      </div>
      {allHealth.length > 1 && (
        <div className="border-t border-panel-line mt-3 pt-3">
          <p className="font-mono text-[10px] uppercase tracking-wider text-amber-dim mb-2">Todas las páginas</p>
          {allHealth.map((h) => (
            <button
              key={h.page_id}
              type="button"
              onClick={() => onPick(h.page_id)}
              className="w-full flex items-center justify-between gap-2 py-1 text-left hover:text-amber transition-colors"
            >
              <span className="font-mono text-xs truncate">{h.name}</span>
              <span className="flex items-center gap-1.5 shrink-0">
                <span className={`font-mono text-[10px] ${LEVEL_TEXT[h.level]}`}>{h.last_date ? h.days : '—'}</span>
                <TrafficLight level={h.level} size="sm" />
              </span>
            </button>
          ))}
        </div>
      )}
    </aside>
  )
}

const MESES = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre']
const DIAS = ['Dom','Lun','Mar','Mié','Jue','Vie','Sáb']
const STATUS_LABEL = { published: 'Publicado', scheduled: 'Programado', failed: 'Falló' }
const STATUS_DOT = { published: 'bg-ok', scheduled: 'bg-sched', failed: 'bg-rec' }
const STATUS_BADGE = {
  published: 'text-ok border-ok',
  scheduled: 'text-sched border-sched',
  failed: 'text-rec border-rec',
}

function dayKey(pub) {
  const raw = pub.scheduled_at || pub.created_at
  if (!raw) return null
  const d = new Date(raw)
  if (Number.isNaN(d.getTime())) return null
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function fmt(dtStr) {
  if (!dtStr) return '—'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString()
}

export default function Calendar() {
  const [accounts, setAccounts] = useState([])
  const [accountsError, setAccountsError] = useState('')
  const [pageIndex, setPageIndex] = useState(0)
  const [pubs, setPubs] = useState([])
  const [error, setError] = useState('')
  const [current, setCurrent] = useState(() => { const d = new Date(); d.setDate(1); return d })
  const [selectedKey, setSelectedKey] = useState(null)
  const [health, setHealth] = useState([])

  // El semáforo se calcula en el servidor (/api/pages/health); se refresca
  // cada minuto por si cambian las programaciones mientras la pestaña
  // está abierta.
  useEffect(() => {
    let alive = true
    const load = () => getPagesHealth().then((d) => { if (alive) setHealth(d.pages || []) }).catch(() => {})
    load()
    const timer = window.setInterval(load, 60000)
    return () => { alive = false; window.clearInterval(timer) }
  }, [])

  useEffect(() => {
    getAccounts()
      .then((list) => {
        setAccounts(list)
        if (!list.length) setAccountsError('No se encontraron páginas en el .env')
      })
      .catch(() => setAccountsError('No se pudo contactar al servidor local.'))
  }, [])

  useEffect(() => {
    getPublications().then(setPubs).catch(() => setError('No se pudo conectar con el servidor local.'))
  }, [])

  // Cada página tiene su propio calendario: las publicaciones se filtran
  // por el page_id de la página activa (la pestaña seleccionada arriba).
  // Si se agrega una PAGE_N_ nueva al .env, getAccounts() la trae sola y
  // aparece aquí como una pestaña más, sin tocar código.
  const activeAccount = accounts[pageIndex]
  const pagePubs = useMemo(() => {
    if (!activeAccount) return []
    // También aparecen aquí los Reels publicados por otra página donde esta
    // fue invitada como colaboradora (salvo si la invitación falló).
    return pubs.filter((p) =>
      p.page_id === activeAccount.id ||
      (p.collab_page_id === activeAccount.id && p.collab_status !== 'failed')
    )
  }, [pubs, activeAccount])

  const byDay = useMemo(() => {
    const map = {}
    for (const p of pagePubs) {
      const k = dayKey(p)
      if (!k) continue
      ;(map[k] ||= []).push(p)
    }
    return map
  }, [pagePubs])

  const todayKey = dayKey({ created_at: new Date().toISOString() })
  const year = current.getFullYear()
  const month = current.getMonth()
  const firstWeekday = new Date(year, month, 1).getDay()
  const daysInMonth = new Date(year, month + 1, 0).getDate()
  const cells = [
    ...Array.from({ length: firstWeekday }, () => null),
    ...Array.from({ length: daysInMonth }, (_, i) => i + 1),
  ]

  const selectedItems = selectedKey ? byDay[selectedKey] || [] : []
  const activeHealth = activeAccount ? health.find((h) => h.page_id === activeAccount.id) : null
  const pickPage = (pageId) => {
    const idx = accounts.findIndex((a) => a.id === pageId)
    if (idx >= 0) { setPageIndex(idx); setSelectedKey(null) }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Planificación"
        title="Calendario de publicaciones"
        description="Ve de un vistazo la cobertura de cada página y detecta los días que necesitan contenido antes de que se conviertan en un problema."
      />
      {accounts.length > 1 && (
        <div className="flex border border-panel-line mb-4 flex-wrap">
          {accounts.map((a, i) => (
            <button
              key={a.id}
              type="button"
              onClick={() => { setPageIndex(i); setSelectedKey(null) }}
              className={`flex-1 min-w-[110px] py-2.5 px-2 font-mono text-xs uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
                pageIndex === i ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
              }`}
            >
              {a.name}
            </button>
          ))}
        </div>
      )}

      {accountsError && <p className="font-mono text-sm text-[#E8A0A0] mb-4">{accountsError}</p>}

      {/* Calendario a la izquierda y semáforo a un lado (en pantallas
          chicas el semáforo queda abajo del calendario). */}
      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_280px] lg:gap-5 lg:items-start">
      <div className="min-w-0">

      <div className="flex items-center justify-between mb-4">
        <button
          onClick={() => setCurrent(new Date(year, month - 1, 1))}
          className="bg-panel border border-panel-line p-2 hover:border-amber hover:text-amber transition-colors"
        >
          <ChevronLeft size={16} />
        </button>
        <span className="font-mono text-sm uppercase tracking-wider text-amber">
          {activeAccount ? `${activeAccount.name} — ` : ''}{MESES[month]} {year}
        </span>
        <button
          onClick={() => setCurrent(new Date(year, month + 1, 1))}
          className="bg-panel border border-panel-line p-2 hover:border-amber hover:text-amber transition-colors"
        >
          <ChevronRight size={16} />
        </button>
      </div>

      {error && <p className="font-mono text-sm text-[#E8A0A0] mb-4">{error}</p>}

      <div className="grid grid-cols-7 gap-1.5 mb-1.5 font-mono text-[11px] uppercase tracking-wider text-amber-dim">
        {DIAS.map((d) => <div key={d} className="text-center py-1">{d}</div>)}
      </div>

      <div className="grid grid-cols-7 gap-1.5">
        {cells.map((day, i) => {
          if (!day) return <div key={`e${i}`} />
          const key = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
          const items = byDay[key] || []
          const isToday = key === todayKey
          return (
            <button
              key={key}
              disabled={!items.length}
              onClick={() => setSelectedKey(key)}
              className={`min-h-[84px] xl:min-h-[104px] p-1.5 text-left bg-panel border transition-colors ${
                items.length ? 'cursor-pointer hover:border-amber' : 'cursor-default'
              } ${isToday ? 'border-amber-dim' : 'border-panel-line'}`}
            >
              <div className={`font-mono text-xs ${isToday ? 'text-amber' : 'text-muted'}`}>{day}</div>
              {items.length > 0 && (
                <>
                  <div className="flex gap-1 mt-1.5 flex-wrap">
                    {items.slice(0, 8).map((p, j) => (
                      <span key={j} className={`w-1.5 h-1.5 rounded-full ${STATUS_DOT[p.status]}`} />
                    ))}
                  </div>
                  <div className="flex gap-1 mt-1.5">
                    {items.filter((p) => p.thumbnail_path).slice(0, 3).map((p) => (
                      <img key={p.id} src={thumbUrl(p.thumbnail_path)} alt="" className="w-5 h-5 object-cover border border-panel-line" />
                    ))}
                  </div>
                  <div className="font-mono text-[10px] text-amber mt-1">{items.length} pub.</div>
                </>
              )}
            </button>
          )
        })}
      </div>

      </div>

      <div className="mt-5 lg:mt-0 lg:sticky lg:top-16">
        <SemaforoPanel health={activeHealth} allHealth={health} onPick={pickPage} />
      </div>
      </div>

      <AnimatePresence>
        {selectedKey && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/60 flex items-center justify-center p-6 z-10"
            onClick={() => setSelectedKey(null)}
          >
            <motion.div
              initial={{ opacity: 0, y: 16, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.98 }}
              transition={{ duration: 0.18 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-panel border border-panel-line max-w-lg w-full max-h-[80vh] overflow-y-auto p-6"
            >
              <div className="flex items-center justify-between mb-4">
                <p className="font-mono text-xs uppercase tracking-wider text-amber">
                  {selectedKey.split('-').reverse().join('/')} — {selectedItems.length} publicación(es)
                </p>
                <button onClick={() => setSelectedKey(null)} className="text-muted hover:text-paper">
                  <X size={18} />
                </button>
              </div>

              {selectedItems.map((p) => (
                <div key={p.id} className="flex gap-3.5 bg-bg border border-panel-line p-3.5 mb-3 last:mb-0">
                  {p.thumbnail_path ? (
                    <img src={thumbUrl(p.thumbnail_path)} alt="" className="w-24 h-24 object-cover border border-panel-line shrink-0" />
                  ) : (
                    <div className="w-24 h-24 border border-dashed border-panel-line shrink-0 flex items-center justify-center text-center font-mono text-[10px] text-amber-dim p-1">
                      Sin captura
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-mono text-xs text-amber">
                        {activeAccount && p.page_id !== activeAccount.id
                          ? `Colaboración · publica ${p.page_name}`
                          : p.page_name}
                      </span>
                      <span className={`font-mono text-[10px] uppercase tracking-wider px-2 py-0.5 border ${STATUS_BADGE[p.status]}`}>
                        {STATUS_LABEL[p.status] || p.status}
                      </span>
                    </div>
                    <p className="text-sm my-2">{p.description || <em className="text-muted">Sin descripción</em>}</p>
                    <div className="font-mono text-[11px] text-muted leading-relaxed">
                      Creado: {fmt(p.created_at)}<br />
                      Programado: {fmt(p.scheduled_at)}<br />
                      Publicado: {fmt(p.published_at)}<br />
                      Publicó: {p.publisher || '—'}<br />
                      {p.fb_post_id ? (
                        <a
                          href={`https://www.facebook.com/${p.fb_post_id}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-amber inline-flex items-center gap-1 mt-0.5"
                        >
                          Ver en Facebook <ExternalLink size={11} />
                        </a>
                      ) : '—'}
                      {p.collab_page_name && (
                        <>
                          <br />
                          Colaboración con {activeAccount && p.page_id !== activeAccount.id ? p.page_name : p.collab_page_name}: {p.collab_status === 'invited' ? 'invitación enviada' : p.collab_status === 'failed' ? 'falló' : 'pendiente'}
                          {p.collab_link && (
                            <>
                              {' · '}
                              <a
                                href={p.collab_link.startsWith('http') ? p.collab_link : `https://${p.collab_link}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-amber inline-flex items-center gap-1"
                              >
                                Aceptar invitación <ExternalLink size={11} />
                              </a>
                            </>
                          )}
                          {p.collab_error && <><br />Error colaboración: {p.collab_error}</>}
                        </>
                      )}
                      {p.error_message && <><br />Error: {p.error_message}</>}
                    </div>
                  </div>
                </div>
              ))}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
