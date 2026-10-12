import { useEffect, useState } from 'react'
import { AlertCircle, CalendarClock } from 'lucide-react'
import { getTracking } from '../api.js'
import PageHeader from '../PageHeader.jsx'

const GOOD = '#6FBF8B'
const BAD = '#F07C93'
const BLUE = '#5D7CFF'
const AMBER = '#E8A03D'

function fmt(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—'
  return Number(n).toLocaleString('es-MX', { maximumFractionDigits: digits })
}

function fmtDay(d) {
  if (!d) return ''
  const [y, m, day] = d.split('-').map(Number)
  return new Date(y, m - 1, day).toLocaleDateString('es-MX', { day: 'numeric', month: 'short' })
}

function Delta({ cur, base, invert }) {
  if (cur === null || cur === undefined || base === null || base === undefined || base === 0) return null
  const pct = ((cur - base) / Math.abs(base)) * 100
  const good = invert ? pct <= 0 : pct >= 0
  return (
    <span className="rounded-full border px-2 py-0.5 font-mono text-[10px]" style={{ color: good ? GOOD : BAD, borderColor: good ? GOOD : BAD }}>
      {pct >= 0 ? '+' : ''}{fmt(pct, 0)}%
    </span>
  )
}

function Tile({ label, value, base, children, note }) {
  return (
    <div className="rounded-xl border border-panel-line bg-panel/60 p-4">
      <p className="font-mono text-[9px] uppercase tracking-wider text-muted">{label}</p>
      <div className="mt-1 flex items-center gap-2">
        <p className="font-grot text-2xl font-bold">{value}</p>
        {children}
      </div>
      <p className="mt-1 text-[11px] text-muted">Antes: {base}</p>
      {note && <p className="mt-1 text-[11px] text-muted">{note}</p>}
    </div>
  )
}

function DailyChart({ title, series, field, baseline, color, baselineLabel }) {
  const W = 640
  const H = 190
  const pad = 30
  const pts = series.filter((r) => r[field] !== null && r[field] !== undefined)
  if (pts.length < 2) return null
  const vals = pts.map((r) => r[field]).concat(baseline !== null && baseline !== undefined ? [baseline] : [])
  const lo = Math.min(...vals)
  const hi = Math.max(...vals)
  const px = (i) => pad + (i / (pts.length - 1)) * (W - 2 * pad)
  const py = (v) => H - pad - ((v - lo) / (hi - lo || 1)) * (H - 2 * pad)
  const startIdx = pts.findIndex((r) => r.in_plan)
  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-5">
      <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-aqua">{title}</h3>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 w-full" role="img">
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad} x2={W - pad} y1={py(lo + t * (hi - lo))} y2={py(lo + t * (hi - lo))} stroke="#2A3550" strokeDasharray="3 4" />
            <text x={2} y={py(lo + t * (hi - lo)) + 3} fontSize="9" fill="#8B93A7">{fmt(lo + t * (hi - lo))}</text>
          </g>
        ))}
        {baseline !== null && baseline !== undefined && (
          <g>
            <line x1={pad} x2={W - pad} y1={py(baseline)} y2={py(baseline)} stroke={AMBER} strokeDasharray="6 4" />
            <text x={W - pad} y={py(baseline) - 4} fontSize="9" textAnchor="end" fill={AMBER}>{baselineLabel}</text>
          </g>
        )}
        {startIdx > 0 && (
          <g>
            <line x1={px(startIdx)} x2={px(startIdx)} y1={pad / 2} y2={H - pad} stroke={GOOD} strokeDasharray="2 3" />
            <text x={px(startIdx) + 4} y={pad / 2 + 8} fontSize="9" fill={GOOD}>inicio</text>
          </g>
        )}
        <polyline points={pts.map((r, i) => `${px(i)},${py(r[field])}`).join(' ')} fill="none" stroke={color} strokeWidth="2" />
        {pts.map((r, i) => (
          <circle key={r.day} cx={px(i)} cy={py(r[field])} r="3" fill={r.partial ? '#0B1020' : r.in_plan ? GOOD : color} stroke={r.partial ? color : 'none'} />
        ))}
        {pts.map((r, i) => (
          (pts.length <= 9 || i % Math.ceil(pts.length / 8) === 0) && (
            <text key={r.day} x={px(i)} y={H - 8} fontSize="9" textAnchor="middle" fill="#8B93A7">{fmtDay(r.day)}</text>
          )
        ))}
      </svg>
      <p className="mt-2 font-mono text-[10px] text-muted">Punto hueco = día en curso (incompleto) · puntos verdes = días del plan</p>
    </section>
  )
}

function Plan({ p }) {
  const b = p.baseline
  const c = p.current
  const pct = Math.round((p.day_number / p.days) * 100)
  const noDays = c.complete_days === 0
  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-amber/30 bg-amber/5 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 font-grot text-xl font-bold"><CalendarClock size={18} className="text-amber" /> Día {p.day_number} de {p.days}</h3>
          <p className="font-mono text-[10px] text-muted">{fmtDay(p.start_date)} → {fmtDay(p.end_date)} · faltan {p.days_left} días</p>
        </div>
        <div className="mt-3 h-2 rounded-full bg-bg"><div className="h-2 rounded-full bg-amber" style={{ width: `${Math.max(3, pct)}%` }} /></div>
        {p.notes && <p className="mt-3 text-sm leading-relaxed text-muted">{p.notes}</p>}
      </section>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Tile
          label="Seguidores"
          value={fmt(c.followers_now)}
          base={`${fmt(b.net_followers)} en los 28 días previos (${fmt(b.avg_daily_net, 1)}/día)`}
          note={`Desde el inicio: ${c.followers_change > 0 ? '+' : ''}${fmt(c.followers_change)} (${fmt(c.total_new)} nuevos, ${fmt(c.total_lost)} perdidos)`}
        />
        <Tile
          label="Alcance diario promedio"
          value={noDays ? '—' : fmt(c.avg_daily_reach)}
          base={`${fmt(b.avg_daily_reach)} personas/día`}
          note={noDays ? 'El primer día completo estará mañana' : `${c.complete_days} días completos`}
        >
          {!noDays && <Delta cur={c.avg_daily_reach} base={b.avg_daily_reach} />}
        </Tile>
        <Tile
          label="Alcance por video"
          value={fmt(c.video_avg_reach_per_video, 0)}
          base={`${fmt(b.video_avg_reach_per_video, 0)} (${b.video_videos} videos)`}
          note={`${c.video_videos} videos nuevos desde el inicio`}
        >
          <Delta cur={c.video_avg_reach_per_video} base={b.video_avg_reach_per_video} />
        </Tile>
        <Tile
          label="Siguen viendo a los 3 s"
          value={c.video_avg_retention_3s === null ? '—' : `${fmt(c.video_avg_retention_3s)}%`}
          base={b.video_avg_retention_3s === null ? '—' : `${fmt(b.video_avg_retention_3s)}%`}
          note="Mide si los primeros segundos enganchan"
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <DailyChart title="Alcance diario de la página" series={p.series} field="reach" baseline={b.avg_daily_reach} color={BLUE} baselineLabel={`promedio previo ${fmt(b.avg_daily_reach)}`} />
        <DailyChart title="Seguidores día a día" series={p.series} field="followers" baseline={null} color={BLUE} />
      </div>

      <section className="rounded-2xl border border-panel-line bg-panel/60 p-5">
        <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-aqua">Cómo leer esto</h3>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted">
          <li>La línea base se congeló el {fmtDay(p.start_date)}: son los {b.window_days} días anteriores, cuando la página tenía otros tipos de contenido.</li>
          <li>Los videos nuevos tienen pocas horas de vida y todavía están sumando alcance, mientras los de la línea base ya terminaron de crecer. Al principio la comparación es más favorable a los viejos.</li>
          <li>Con pocos videos nuevos, un solo éxito mueve mucho el promedio. Cuenta más la tendencia semanal que un día suelto.</li>
        </ul>
      </section>
    </div>
  )
}

export default function Seguimiento() {
  const [state, setState] = useState({ loading: true, error: null, plans: [] })
  useEffect(() => {
    getTracking()
      .then((d) => setState({ loading: false, error: null, plans: d.plans || [] }))
      .catch((e) => setState({ loading: false, error: e.message, plans: [] }))
  }, [])

  return (
    <div>
      <PageHeader
        eyebrow="Seguimiento"
        title="Crecimiento con contenido nuevo"
        description="Compara cada página contra cómo estaba el día que empezaste a trabajarla. Se actualiza solo con los datos que ya guarda el publicador."
      />
      {state.loading && <p className="font-mono text-xs text-muted">Cargando…</p>}
      {state.error && <p className="flex items-center gap-2 font-mono text-xs text-[#E8A0A0]"><AlertCircle size={14} /> {state.error}</p>}
      {!state.loading && !state.error && state.plans.length === 0 && <p className="text-sm text-muted">No hay seguimientos activos.</p>}
      <div className="space-y-10">
        {state.plans.map((p) => (
          <div key={p.id}>
            <h2 className="mb-3 font-grot text-2xl font-bold tracking-tight">{p.page_name}</h2>
            <Plan p={p} />
          </div>
        ))}
      </div>
    </div>
  )
}
