import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertCircle, Trophy } from 'lucide-react'
import { getGlobalOverview } from '../api.js'
import PageHeader from '../PageHeader.jsx'
import { NET, NETS, NetBadge, Controls, fmt, fmtDay } from './GlobalBits.jsx'

const PAGE_COLORS = ['#E8A03D', '#6FBF8B', '#B48CF2', '#F07C93']
const METRICS = [
  { key: 'followers_gain', label: 'Seguidores ganados', hint: 'cambio en el periodo' },
  { key: 'followers', label: 'Seguidores totales', hint: 'hoy' },
  { key: 'views_period', label: 'Vistas del periodo', hint: 'ganadas entre fotos' },
  { key: 'views_total', label: 'Vistas totales', hint: 'de los videos guardados' },
  { key: 'interactions_total', label: 'Interacciones', hint: 'likes + comentarios + compartidos' },
  { key: 'videos', label: 'Videos publicados', hint: 'en la red' },
]

function Ranking({ net, pages, metric }) {
  const rows = pages
    .map((p, i) => ({ nombre: p.nombre, n: p.networks[net], color: PAGE_COLORS[i % PAGE_COLORS.length] }))
    .filter((r) => r.n.status === 'ok')
  const vals = rows.map((r) => r.n[metric.key])
  const known = vals.filter((v) => v !== null && v !== undefined)
  const max = Math.max(...known.map((v) => Math.abs(v)), 1)
  const best = known.length > 1 && Math.max(...known) > 0 ? Math.max(...known) : null
  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-4" style={{ borderTopColor: NET[net].color, borderTopWidth: 2 }}>
      <div className="mb-3"><NetBadge net={net} /></div>
      {rows.length === 0 && <p className="font-mono text-xs text-muted">Ninguna página tiene cuenta activa en esta red.</p>}
      <div className="space-y-3">
        {rows.map((r) => {
          const v = r.n[metric.key]
          return (
            <div key={r.nombre}>
              <div className="mb-1 flex justify-between gap-2 font-mono text-[11px]">
                <span className="flex items-center gap-1.5 truncate text-muted">
                  {best !== null && v === best && <Trophy size={11} className="text-amber" />} {r.nombre}
                </span>
                <span className="shrink-0 text-paper">{v === null || v === undefined ? 'sin datos' : `${v > 0 && metric.key === 'followers_gain' ? '+' : ''}${fmt(v)}`}</span>
              </div>
              <div className="h-2 rounded-full bg-bg">
                <div className="h-2 rounded-full" style={{ width: `${v === null || v === undefined ? 0 : Math.max(v ? 3 : 0, (Math.abs(v) / max) * 100)}%`, background: r.color }} />
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function GrowthLines({ net, pages }) {
  const W = 420, H = 170, pad = 28
  const series = pages.map((p, i) => ({ name: p.nombre, color: PAGE_COLORS[i % PAGE_COLORS.length],
    pts: p.networks[net].status === 'ok' ? p.networks[net].series.filter((x) => x.followers !== null && x.followers !== undefined) : [] }))
  const all = series.flatMap((s) => s.pts)
  const days = [...new Set(all.map((p) => p.day))].sort()
  const body = (() => {
    if (days.length < 2) return <p className="py-8 text-center font-mono text-[11px] text-muted">Con una sola foto no hay curva todavía: aparece con los días.</p>
    const ys = all.map((p) => p.followers)
    const minY = Math.min(...ys), maxY = Math.max(...ys)
    const px = (d) => pad + (days.indexOf(d) / (days.length - 1)) * (W - 2 * pad)
    const py = (y) => H - pad - ((y - minY) / (maxY - minY || 1)) * (H - 2 * pad)
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`Seguidores en ${NET[net].label}`}>
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad} x2={W - pad} y1={py(minY + t * (maxY - minY))} y2={py(minY + t * (maxY - minY))} stroke="#2A3550" strokeDasharray="3 4" />
            <text x={2} y={py(minY + t * (maxY - minY)) + 3} fontSize="9" fill="#8B93A7">{fmt(minY + t * (maxY - minY))}</text>
          </g>
        ))}
        {series.map((s) => s.pts.length > 0 && <polyline key={s.name} fill="none" stroke={s.color} strokeWidth="2" points={s.pts.map((p) => `${px(p.day)},${py(p.followers)}`).join(' ')} />)}
        {days.filter((_, i) => i % Math.ceil(days.length / 6) === 0).map((d) => <text key={d} x={px(d)} y={H - 8} fontSize="9" textAnchor="middle" fill="#8B93A7">{fmtDay(d)}</text>)}
      </svg>
    )
  })()
  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-4">
      <div className="mb-2 flex items-center justify-between"><NetBadge net={net} /><span className="font-mono text-[9px] uppercase text-muted">seguidores por día</span></div>
      {body}
    </section>
  )
}

export default function ComparadorGlobal() {
  const [days, setDays] = useState(30)
  const [metricKey, setMetricKey] = useState('followers_gain')
  const [state, setState] = useState({ loading: true, error: null, data: null })
  const load = useCallback(() => {
    getGlobalOverview(days)
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((e) => setState({ loading: false, error: e.message, data: null }))
  }, [days])
  useEffect(() => { load() }, [load])

  const { loading, error, data } = state
  const metric = METRICS.find((m) => m.key === metricKey)
  const last = useMemo(() => (data ? NETS.map((n) => data.totals[n].last_day).filter(Boolean).sort().pop() : null), [data])

  return (
    <div>
      <PageHeader eyebrow="Global · las 3 redes" title="Comparador"
        description="Compara tus tres páginas entre sí, red por red: quién crece más, quién tiene más vistas y cómo evolucionan los seguidores." />
      <Controls days={days} setDays={setDays} onRefreshed={load} lastUpdated={last} />
      <div className="mb-5">
        <p className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-muted">Qué comparar · {metric.hint}</p>
        <div className="flex flex-wrap gap-1.5">
          {METRICS.map((m) => (
            <button key={m.key} onClick={() => setMetricKey(m.key)}
              className={`border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider transition-colors ${metricKey === m.key ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:border-amber hover:text-amber'}`}>
              {m.label}
            </button>
          ))}
        </div>
      </div>
      {loading && <p className="font-mono text-xs text-muted">Cargando…</p>}
      {error && <p className="flex items-center gap-2 font-mono text-xs text-[#E8A0A0]"><AlertCircle size={14} /> {error}</p>}
      {data && (
        <div className="space-y-5">
          <div className="grid gap-4 lg:grid-cols-3">
            {NETS.map((n) => <Ranking key={n} net={n} pages={data.pages} metric={metric} />)}
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-muted">
            {data.pages.map((p, i) => <span key={p.clave} className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: PAGE_COLORS[i % PAGE_COLORS.length] }} /> {p.nombre}</span>)}
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            {NETS.map((n) => <GrowthLines key={n} net={n} pages={data.pages} />)}
          </div>
          <p className="font-mono text-[10px] text-muted">{data.note} La comparación es entre páginas dentro de la misma red; entre redes las cifras no son equivalentes (alcance en Facebook, vistas en YouTube y TikTok).</p>
        </div>
      )}
    </div>
  )
}
