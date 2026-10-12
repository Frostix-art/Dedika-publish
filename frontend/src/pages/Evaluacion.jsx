import { useEffect, useState } from 'react'
import { Brain, Lightbulb, AlertCircle, Clock } from 'lucide-react'
import { getEvaluation } from '../api.js'
import PageHeader from '../PageHeader.jsx'

const COLORS = ['#6FBF8B', '#5D7CFF', '#E8A03D', '#F07C93', '#5CC8D7', '#B48CF2']
const PRIORITY = {
  alta: 'border-[#F07C93]/50 text-[#F07C93]',
  media: 'border-amber/50 text-amber',
  baja: 'border-aqua/50 text-aqua',
}

function fmt(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—'
  return Number(n).toLocaleString('es-MX', { maximumFractionDigits: 1 })
}

function fmtDate(s) {
  if (!s) return ''
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('es-MX', { dateStyle: 'long', timeStyle: 'short' })
}

function Card({ title, subtitle, children, insight }) {
  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-5">
      {title && <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-aqua">{title}</h3>}
      {subtitle && <p className="mt-1 text-xs text-muted">{subtitle}</p>}
      <div className="mt-4">{children}</div>
      {insight && (
        <p className="mt-4 border-l-2 border-amber/60 pl-3 text-sm leading-relaxed text-paper/90">{insight}</p>
      )}
    </section>
  )
}

function BarList({ items = [], unit }) {
  const max = Math.max(...items.map((i) => Number(i.value) || 0), 1)
  return (
    <div className="space-y-2.5">
      {items.map((it, idx) => (
        <div key={idx}>
          <div className="mb-1 flex justify-between gap-3 font-mono text-[10px] text-muted">
            <span className="truncate">{it.label}</span>
            <span className="shrink-0 text-paper">{fmt(it.value)}{unit ? ` ${unit}` : ''}</span>
          </div>
          <div className="h-2 rounded-full bg-bg">
            <div
              className="h-2 rounded-full"
              style={{ width: `${Math.max(2, ((Number(it.value) || 0) / max) * 100)}%`, background: it.color || COLORS[idx % COLORS.length] }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

function Columns({ items = [], unit }) {
  const max = Math.max(...items.map((i) => Number(i.value) || 0), 1)
  return (
    <div className="flex h-44 items-end gap-1.5 overflow-x-auto">
      {items.map((it, idx) => (
        <div key={idx} className="flex min-w-[26px] flex-1 flex-col items-center justify-end gap-1">
          <span className="font-mono text-[9px] text-paper">{fmt(it.value)}</span>
          <div
            className="w-full rounded-t"
            style={{ height: `${Math.max(3, ((Number(it.value) || 0) / max) * 100)}%`, background: it.color || COLORS[0], opacity: it.value ? 1 : 0.25 }}
            title={`${it.label}: ${fmt(it.value)}${unit ? ` ${unit}` : ''}`}
          />
          <span className="font-mono text-[9px] text-muted">{it.label}</span>
        </div>
      ))}
    </div>
  )
}

function Lines({ series = [] }) {
  const W = 640
  const H = 200
  const pad = 28
  const all = series.flatMap((s) => s.points || [])
  if (!all.length) return <p className="text-xs text-muted">Sin datos suficientes.</p>
  const xs = [...new Set(all.map((p) => p.x))]
  const ys = all.map((p) => Number(p.y) || 0)
  const maxY = Math.max(...ys, 1)
  const minY = Math.min(...ys, 0)
  const px = (x) => pad + (xs.length === 1 ? (W - 2 * pad) / 2 : (xs.indexOf(x) / (xs.length - 1)) * (W - 2 * pad))
  const py = (y) => H - pad - ((Number(y) - minY) / (maxY - minY || 1)) * (H - 2 * pad)
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img">
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad} x2={W - pad} y1={py(minY + t * (maxY - minY))} y2={py(minY + t * (maxY - minY))} stroke="#2A3550" strokeDasharray="3 4" />
            <text x={2} y={py(minY + t * (maxY - minY)) + 3} fontSize="9" fill="#8B93A7">{fmt(minY + t * (maxY - minY))}</text>
          </g>
        ))}
        {series.map((s, si) => {
          const color = s.color || COLORS[si % COLORS.length]
          const pts = (s.points || []).map((p) => `${px(p.x)},${py(p.y)}`).join(' ')
          return (
            <g key={si}>
              <polyline points={pts} fill="none" stroke={color} strokeWidth="2" />
              {(s.points || []).map((p, i) => <circle key={i} cx={px(p.x)} cy={py(p.y)} r="3" fill={color} />)}
            </g>
          )
        })}
        {xs.map((x, i) => (
          (xs.length <= 8 || i % Math.ceil(xs.length / 8) === 0) && (
            <text key={x} x={px(x)} y={H - 8} fontSize="9" textAnchor="middle" fill="#8B93A7">{x}</text>
          )
        ))}
      </svg>
      {series.length > 1 && (
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-muted">
          {series.map((s, si) => (
            <span key={si} className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full" style={{ background: s.color || COLORS[si % COLORS.length] }} /> {s.name}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

function Section({ s }) {
  if (s.type === 'text') {
    return (
      <Card title={s.title}>
        <p className="whitespace-pre-line text-sm leading-relaxed text-paper/90">{s.body}</p>
      </Card>
    )
  }
  return (
    <Card title={s.title} subtitle={s.subtitle} insight={s.insight}>
      {s.type === 'bar' && <BarList items={s.items} unit={s.unit} />}
      {(s.type === 'column' || s.type === 'hours') && <Columns items={s.items} unit={s.unit} />}
      {s.type === 'line' && <Lines series={s.series} />}
    </Card>
  )
}

export default function Evaluacion({ fetcher = getEvaluation, embedded = false, eyebrow = 'Interpretación', title = 'Análisis de Claude', description = 'Claude revisa todos los datos guardados de tus videos y páginas, y te explica qué funcionó, a qué hora y qué hacer. Se actualiza cuando se lo pides en el chat.' }) {
  const [state, setState] = useState({ loading: true, error: null, data: null })

  useEffect(() => {
    fetcher()
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((e) => setState({ loading: false, error: e.message, data: null }))
  }, [])

  const { loading, error, data } = state
  const p = data?.payload || {}

  return (
    <div>
      {!embedded && (
        <PageHeader eyebrow={eyebrow} title={title} description={description} />
      )}

      {loading && <p className="font-mono text-xs text-muted">Cargando…</p>}
      {error && (
        <p className="flex items-center gap-2 font-mono text-xs text-[#E8A0A0]"><AlertCircle size={14} /> {error}</p>
      )}

      {!loading && !error && data?.empty && (
        <div className="rounded-2xl border border-dashed border-panel-line p-8 text-center">
          <Brain size={28} className="mx-auto text-amber/80" />
          <p className="mt-3 font-grot text-lg font-bold">Todavía no hay una evaluación</p>
          <p className="mx-auto mt-1 max-w-md text-sm text-muted">
            Los datos ya se guardan solos. Cuando quieras, pídele a Claude en el chat que actualice el análisis y aquí aparecerá.
          </p>
        </div>
      )}

      {!loading && !error && data && !data.empty && (
        <div className="space-y-5">
          <div className="flex items-center gap-2 font-mono text-[10px] text-muted">
            <Clock size={11} /> Evaluación del {fmtDate(data.created_at)}
            {data.data_as_of && <span>· con datos hasta {fmtDate(data.data_as_of)}</span>}
          </div>

          {(p.headline || p.summary) && (
            <section className="rounded-2xl border border-amber/30 bg-amber/5 p-5">
              {p.headline && <h3 className="font-grot text-2xl font-bold leading-tight tracking-tight">{p.headline}</h3>}
              {p.summary && <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-paper/90">{p.summary}</p>}
            </section>
          )}

          {p.kpis?.length > 0 && (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {p.kpis.map((k, i) => (
                <div key={i} className="rounded-xl border border-panel-line bg-panel/60 p-4">
                  <p className="font-mono text-[9px] uppercase tracking-wider text-muted">{k.label}</p>
                  <p className="mt-1 font-grot text-2xl font-bold">{k.value}</p>
                  {k.note && <p className="mt-1 text-[11px] text-muted">{k.note}</p>}
                </div>
              ))}
            </div>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            {(p.sections || []).map((s, i) => (
              <div key={i} className={s.type === 'line' || s.type === 'text' || s.wide ? 'lg:col-span-2' : ''}>
                <Section s={s} />
              </div>
            ))}
          </div>

          {p.recommendations?.length > 0 && (
            <Card title="Recomendaciones">
              <div className="space-y-3">
                {p.recommendations.map((r, i) => (
                  <div key={i} className="flex gap-3 rounded-xl border border-panel-line bg-bg/60 p-4">
                    <Lightbulb size={16} className="mt-0.5 shrink-0 text-amber" />
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-grot text-base font-bold">{r.title}</p>
                        {r.priority && (
                          <span className={`rounded-full border px-2 py-0.5 font-mono text-[9px] uppercase ${PRIORITY[r.priority] || PRIORITY.baja}`}>
                            {r.priority}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-sm leading-relaxed text-muted">{r.detail}</p>
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {p.caveats?.length > 0 && (
            <Card title="Qué tan confiable es esto">
              <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
                {p.caveats.map((c, i) => <li key={i}>{c}</li>)}
              </ul>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
