import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  RefreshCw, Users, UserPlus, UserMinus, TrendingUp, Globe, MapPin, Clock, Info, Eye,
} from 'lucide-react'
import { getCompare, refreshCompare } from '../api.js'
import PageHeader from '../PageHeader.jsx'

// Un color fijo por página (según su posición en la lista completa), para que
// no cambie al seleccionar o quitar páginas.
const PAGE_COLORS = ['#8EE59A', '#7EA6FF', '#FF7191', '#63D8BC', '#E8C46A', '#C79BFF', '#FFA36B', '#66D9E8']
const RANGES = [
  { days: 7, label: '7 días' },
  { days: 14, label: '14 días' },
  { days: 28, label: '28 días' },
  { days: 90, label: '90 días' },
]
const METRICS = [
  { key: 'followers', label: 'Seguidores', get: (s) => s.followers },
  { key: 'net', label: 'Crecimiento diario', get: (s) => (s.net ?? s.delta), zeroLine: true },
  { key: 'new', label: 'Nuevos', get: (s) => s.new },
  { key: 'lost', label: 'Perdidos', get: (s) => s.lost },
  { key: 'reach', label: 'Alcance diario', get: (s) => s.reach },
  { key: 'views', label: 'Vistas', get: (s) => s.views },
  { key: 'engagements', label: 'Interacciones', get: (s) => s.engagements },
]
const STALE_MS = 6 * 3600 * 1000

const nf = new Intl.NumberFormat('es-MX')
const nfCompact = new Intl.NumberFormat('es-MX', { notation: 'compact', maximumFractionDigits: 1 })
const isNum = (n) => n !== null && n !== undefined && !Number.isNaN(n)
const fmtNum = (n) => (isNum(n) ? nf.format(n) : '—')
const fmtSigned = (n) => (isNum(n) ? `${n > 0 ? '+' : ''}${nf.format(n)}` : '—')
const fmtPct = (n) => (isNum(n) ? `${n > 0 ? '+' : ''}${n.toFixed(2)}%` : '—')
const fmtCompact = (n) => (isNum(n) ? nfCompact.format(n) : '—')

function fmtDay(day) {
  const d = new Date(`${day}T12:00:00`)
  return Number.isNaN(d.getTime()) ? day : d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short' })
}

function fmtWhen(dtStr) {
  if (!dtStr) return 'nunca'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString('es-MX')
}

function countryName(code) {
  try {
    return new Intl.DisplayNames(['es'], { type: 'region' }).of(code) || code
  } catch {
    return code
  }
}

function genderAgeLabel(key) {
  const [g, age] = String(key).split('.')
  const who = g === 'F' ? 'Mujeres' : g === 'M' ? 'Hombres' : 'Sin especificar'
  return age ? `${who} ${age}` : who
}

// Gráfica de líneas (una por página) con cursor que muestra los valores del día.
function LineChart({ days, lines, fmt, zeroLine }) {
  const W = 800
  const H = 280
  const padL = 54
  const padR = 16
  const padT = 14
  const padB = 28
  const [hover, setHover] = useState(null)
  const n = days.length
  const all = lines.flatMap((l) => l.values.filter(isNum))

  if (n < 2 || all.length === 0) {
    return (
      <p className="border border-dashed border-panel-line p-4 font-mono text-xs text-muted">
        Todavía no hay suficientes datos de esta métrica para dibujar la gráfica.
      </p>
    )
  }

  let min = Math.min(...all)
  let max = Math.max(...all)
  if (zeroLine) {
    min = Math.min(min, 0)
    max = Math.max(max, 0)
  }
  if (min === max) {
    min -= 1
    max += 1
  }
  const pad = (max - min) * 0.06
  min -= pad
  max += pad

  const x = (i) => padL + (i / (n - 1)) * (W - padL - padR)
  const y = (v) => padT + (1 - (v - min) / (max - min)) * (H - padT - padB)
  const ticks = Array.from({ length: 5 }, (_, i) => min + ((max - min) * i) / 4)
  const step = Math.max(1, Math.ceil(n / 6))

  function pathFor(values) {
    let d = ''
    let pen = false
    values.forEach((v, i) => {
      if (!isNum(v)) {
        pen = false
        return
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)} `
      pen = true
    })
    return d
  }

  function onMove(e) {
    const rect = e.currentTarget.getBoundingClientRect()
    const fx = ((e.clientX - rect.left) / rect.width) * W
    const idx = Math.round(((fx - padL) / (W - padL - padR)) * (n - 1))
    setHover(Math.min(n - 1, Math.max(0, idx)))
  }

  const hoverPct = hover === null ? 0 : (x(hover) / W) * 100

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
        role="img"
        aria-label="Gráfica comparativa entre páginas"
      >
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="#26334d" strokeWidth={1} />
            <text x={padL - 8} y={y(t) + 4} textAnchor="end" fill="#9cabc4" style={{ font: '10px "DM Mono", monospace' }}>
              {fmt === 'pct' ? `${t.toFixed(1)}%` : fmtCompact(Math.round(t))}
            </text>
          </g>
        ))}
        {zeroLine && min < 0 && max > 0 && (
          <line x1={padL} x2={W - padR} y1={y(0)} y2={y(0)} stroke="#9cabc4" strokeWidth={1} strokeDasharray="4 4" />
        )}
        {days.map((d, i) =>
          i % step === 0 ? (
            <text key={d} x={x(i)} y={H - 8} textAnchor="middle" fill="#9cabc4" style={{ font: '10px "DM Mono", monospace' }}>
              {fmtDay(d)}
            </text>
          ) : null
        )}
        {lines.map((l) => (
          <path key={l.id} d={pathFor(l.values)} fill="none" stroke={l.color} strokeWidth={2.2} strokeLinejoin="round" strokeLinecap="round" />
        ))}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={padT} y2={H - padB} stroke="#9cabc4" strokeWidth={1} strokeDasharray="3 3" />
            {lines.map((l) =>
              isNum(l.values[hover]) ? <circle key={l.id} cx={x(hover)} cy={y(l.values[hover])} r={4} fill={l.color} /> : null
            )}
          </g>
        )}
      </svg>
      {hover !== null && (
        <div
          className="pointer-events-none absolute top-0 z-10 min-w-[150px] border border-panel-line bg-bg-solid px-3 py-2 font-mono text-[11px]"
          style={{ left: `${hoverPct}%`, transform: `translateX(${hoverPct > 70 ? '-105%' : '8%'})` }}
        >
          <p className="mb-1 uppercase tracking-wider text-amber-dim">{fmtDay(days[hover])}</p>
          {lines.map((l) => (
            <p key={l.id} className="flex items-center justify-between gap-3 text-paper">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: l.color }} />
                <span className="truncate">{l.name}</span>
              </span>
              <span>{isNum(l.values[hover]) ? (fmt === 'pct' ? `${l.values[hover].toFixed(2)}%` : fmtNum(l.values[hover])) : '—'}</span>
            </p>
          ))}
        </div>
      )}
    </div>
  )
}

function BarList({ items, color, labelFn }) {
  const max = Math.max(1, ...items.map((i) => i.pct))
  return (
    <ul className="space-y-2">
      {items.map((i) => (
        <li key={i.key}>
          <div className="mb-0.5 flex items-center justify-between font-mono text-[11px]">
            <span className="truncate pr-2 text-paper">{labelFn(i.key)}</span>
            <span className="shrink-0 text-muted">{i.pct}% · {fmtNum(i.value)}</span>
          </div>
          <div className="h-1.5 rounded bg-panel-line/60">
            <div className="h-full rounded" style={{ width: `${(i.pct / max) * 100}%`, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

// Columnas verticales (horas del día / días de la semana). La mejor se resalta.
function MiniBars({ items, color, unit }) {
  const max = Math.max(1, ...items.map((i) => i.value || 0))
  const best = items.reduce((b, i, idx) => ((i.value || 0) > (items[b]?.value || 0) ? idx : b), 0)
  const labelEvery = items.length > 12 ? 3 : 1
  return (
    <div>
      <div className="flex h-28 items-end gap-[3px]">
        {items.map((i, idx) => (
          <div
            key={i.label}
            className="min-w-0 flex-1 rounded-t"
            title={`${i.label}: ${i.value ? fmtNum(i.value) : 'sin datos'}${unit ? ` ${unit}` : ''}${i.posts !== undefined ? ` · ${i.posts} pub.` : ''}`}
            style={{
              height: `${i.value ? Math.max(4, (i.value / max) * 100) : 2}%`,
              background: idx === best && i.value ? color : `${color}55`,
            }}
          />
        ))}
      </div>
      <div className="mt-1 flex gap-[3px]">
        {items.map((i, idx) => (
          <span key={i.label} className="min-w-0 flex-1 text-center font-mono text-[9px] text-muted">
            {idx % labelEvery === 0 ? i.label : ''}
          </span>
        ))}
      </div>
    </div>
  )
}

function StatTile({ icon: Icon, label, value, tone = 'text-paper' }) {
  return (
    <div className="bg-panel border border-panel-line px-4 py-3.5">
      <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-amber-dim">
        <Icon size={12} />
        {label}
      </div>
      <div className={`font-mono text-xl font-semibold ${tone}`}>{value}</div>
    </div>
  )
}

function Card({ title, icon: Icon, children, hint }) {
  return (
    <section className="bg-panel border border-panel-line p-4">
      <h3 className="mb-3 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-amber-dim">
        {Icon && <Icon size={12} />}
        {title}
      </h3>
      {children}
      {hint && <p className="mt-3 font-mono text-[10px] leading-snug text-muted">{hint}</p>}
    </section>
  )
}

const TABLE_COLS = [
  { key: 'followers', label: 'Seguidores', get: (p) => p.followers, fmt: fmtNum },
  { key: 'growth', label: 'Crec. del periodo', get: (p) => p.totals.growth, fmt: fmtSigned },
  { key: 'growth_pct', label: '% crec.', get: (p) => p.totals.growth_pct, fmt: fmtPct },
  { key: 'avg', label: 'Prom. diario', get: (p) => p.totals.avg_daily_growth, fmt: fmtSigned },
  { key: 'new', label: 'Nuevos', get: (p) => p.totals.new, fmt: fmtNum },
  { key: 'lost', label: 'Perdidos', get: (p) => p.totals.lost, fmt: fmtNum, lowerIsBetter: true },
  { key: 'net', label: 'Neto', get: (p) => p.totals.net, fmt: fmtSigned },
  { key: 'reach', label: 'Alcance diario prom.', get: (p) => p.totals.reach_avg, fmt: fmtNum },
  { key: 'peak', label: 'Pico de alcance', get: (p) => p.totals.reach_peak, fmt: fmtNum },
  { key: 'views', label: 'Vistas', get: (p) => p.totals.views, fmt: fmtNum },
  { key: 'eng', label: 'Interacciones', get: (p) => p.totals.engagements, fmt: fmtNum },
]

export default function Comparador() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(28)
  const [selected, setSelected] = useState(null) // null = aún sin inicializar
  const [metricKey, setMetricKey] = useState('followers')
  const [pctMode, setPctMode] = useState(false)
  const [focusId, setFocusId] = useState(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshMsg, setRefreshMsg] = useState('')
  const [refreshErrors, setRefreshErrors] = useState([])
  const autoRan = useRef(false)

  const load = useCallback(
    () =>
      getCompare([], days)
        .then((d) => {
          setData(d)
          setError('')
          return d
        })
        .catch(() => {
          setError('No se pudo contactar al servidor local.')
          return null
        }),
    [days]
  )

  const handleRefresh = useCallback(
    async (ids, silent = false) => {
      setRefreshing(true)
      setRefreshMsg('')
      setRefreshErrors([])
      try {
        const resp = await refreshCompare(ids)
        if (!silent) setRefreshMsg(`Páginas actualizadas: ${resp.refreshed.length}`)
        setRefreshErrors((resp.errors || []).map((e) => `${e.page_name}: ${e.message}`))
        await load()
      } catch (e) {
        setRefreshMsg(e.message || 'No se pudo actualizar desde Facebook.')
      } finally {
        setRefreshing(false)
      }
    },
    [load]
  )

  useEffect(() => {
    load().then((d) => {
      setLoading(false)
      // Al abrir por primera vez, si los datos están viejos (o no hay), se
      // piden a Facebook en segundo plano.
      if (d && !autoRan.current) {
        autoRan.current = true
        const stale = !d.last_updated || Date.now() - new Date(d.last_updated).getTime() > STALE_MS
        const missing = d.pages.filter((p) => !p.has_data).map((p) => p.page_id)
        if (d.pages.length > 0 && stale) handleRefresh([], true)
        else if (missing.length > 0) handleRefresh(missing, true)
      }
    })
  }, [load, handleRefresh])

  const allPages = useMemo(() => data?.pages || [], [data])
  const colorOf = useMemo(() => {
    const map = {}
    allPages.forEach((p, i) => { map[p.page_id] = PAGE_COLORS[i % PAGE_COLORS.length] })
    return map
  }, [allPages])

  const selectedIds = selected ?? allPages.map((p) => p.page_id)
  const chosen = allPages.filter((p) => selectedIds.includes(p.page_id))
  const withData = chosen.filter((p) => p.has_data)
  const focus = chosen.find((p) => p.page_id === focusId) || chosen[0] || null
  const metric = METRICS.find((m) => m.key === metricKey) || METRICS[0]
  const usePct = pctMode && metric.key === 'followers'

  function toggle(id) {
    const base = selected ?? allPages.map((p) => p.page_id)
    setSelected(base.includes(id) ? base.filter((x) => x !== id) : [...base, id])
  }

  const chart = (() => {
    const daySet = new Set()
    withData.forEach((p) => p.series.forEach((s) => daySet.add(s.day)))
    const dayList = [...daySet].sort()
    const lines = withData.map((p) => {
      const byDay = {}
      p.series.forEach((s) => { byDay[s.day] = metric.get(s) })
      const raw = dayList.map((d) => (isNum(byDay[d]) ? byDay[d] : null))
      let values = raw
      if (usePct) {
        const base = raw.find(isNum)
        values = raw.map((v) => (isNum(v) && base ? ((v - base) / base) * 100 : null))
      }
      return { id: p.page_id, name: p.page_name, color: colorOf[p.page_id], values }
    })
    return { dayList, lines }
  })()

  const summary = (() => {
    const sum = (get) => {
      const vals = withData.map(get).filter(isNum)
      return vals.length ? vals.reduce((a, b) => a + b, 0) : null
    }
    return {
      followers: sum((p) => p.followers),
      growth: sum((p) => p.totals.growth),
      new: sum((p) => p.totals.new),
      lost: sum((p) => p.totals.lost),
    }
  })()

  if (loading) return <p className="font-mono text-sm text-muted">Cargando…</p>
  if (error) return <p className="font-mono text-sm text-[#E8A0A0]">{error}</p>

  const anyData = allPages.some((p) => p.has_data)
  const lastUpdated = data?.last_updated

  return (
    <div>
      <PageHeader
        eyebrow="Comparar"
        title="Comparador de páginas"
        description="Elige una o varias páginas y compara seguidores, crecimiento diario, alcance, quién entra y quién se va, y cómo es su audiencia."
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider text-amber-dim">
          Última actualización: {fmtWhen(lastUpdated)}
        </span>
        <button
          type="button"
          onClick={() => handleRefresh(selectedIds)}
          disabled={refreshing || selectedIds.length === 0}
          className="flex items-center gap-1.5 border border-panel-line px-2.5 py-1.5 font-mono text-[11px] uppercase tracking-wider text-muted transition-colors hover:border-amber hover:text-amber disabled:opacity-50"
        >
          <RefreshCw size={12} className={refreshing ? 'animate-spin' : ''} />
          {refreshing ? 'Pidiendo datos a Facebook…' : 'Actualizar desde Facebook'}
        </button>
      </div>
      {refreshing && (
        <p className="mb-3 font-mono text-[11px] text-muted">Esto puede tardar hasta un minuto según cuántas páginas haya.</p>
      )}
      {refreshMsg && <p className="mb-2 font-mono text-xs text-amber-dim">{refreshMsg}</p>}
      {refreshErrors.length > 0 && (
        <div className="mb-4 max-w-2xl border border-[#5A3030] bg-[#2A1A1A] px-3 py-2 font-mono text-[11px] text-[#E8A0A0]">
          {refreshErrors.map((msg, i) => <p key={i} className="leading-snug">{msg}</p>)}
        </div>
      )}

      {/* Selector de páginas */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-muted">Páginas</span>
        {allPages.map((p) => {
          const on = selectedIds.includes(p.page_id)
          return (
            <button
              key={p.page_id}
              type="button"
              onClick={() => toggle(p.page_id)}
              className={`flex items-center gap-2 border px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
                on ? 'border-amber-dim bg-panel text-paper' : 'border-panel-line text-muted hover:text-paper'
              }`}
            >
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: on ? colorOf[p.page_id] : '#52617d' }} />
              {p.page_name}
            </button>
          )
        })}
        <button
          type="button"
          onClick={() => setSelected(selectedIds.length === allPages.length ? [] : allPages.map((p) => p.page_id))}
          className="px-2 py-1.5 font-mono text-[10px] uppercase tracking-wider text-muted hover:text-amber"
        >
          {selectedIds.length === allPages.length ? 'Quitar todas' : 'Elegir todas'}
        </button>
      </div>

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-muted">Periodo</span>
        {RANGES.map((r) => (
          <button
            key={r.days}
            type="button"
            onClick={() => setDays(r.days)}
            className={`border px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
              days === r.days ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:text-paper'
            }`}
          >
            {r.label}
          </button>
        ))}
      </div>

      {!anyData && (
        <p className="border border-dashed border-panel-line p-4 font-mono text-sm text-muted">
          {refreshing
            ? 'Trayendo las estadísticas de tus páginas…'
            : 'Todavía no hay estadísticas guardadas. Pulsa "Actualizar desde Facebook" para traerlas.'}
        </p>
      )}

      {chosen.length === 0 && anyData && (
        <p className="border border-dashed border-panel-line p-4 font-mono text-sm text-muted">
          Elige al menos una página para ver sus estadísticas.
        </p>
      )}

      {withData.length > 0 && (
        <>
          <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile icon={Users} label="Seguidores (selección)" value={fmtNum(summary.followers)} />
            <StatTile
              icon={TrendingUp}
              label={`Crecimiento ${days} d`}
              value={fmtSigned(summary.growth)}
              tone={isNum(summary.growth) && summary.growth < 0 ? 'text-rec' : 'text-ok'}
            />
            <StatTile icon={UserPlus} label="Seguidores nuevos" value={fmtNum(summary.new)} tone="text-ok" />
            <StatTile icon={UserMinus} label="Seguidores perdidos" value={fmtNum(summary.lost)} tone="text-rec" />
          </div>

          {/* Gráfica comparativa */}
          <Card title="Evolución día a día">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              {METRICS.map((m) => (
                <button
                  key={m.key}
                  type="button"
                  onClick={() => setMetricKey(m.key)}
                  className={`border px-2.5 py-1 font-mono text-[11px] transition-colors ${
                    metricKey === m.key ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:text-paper'
                  }`}
                >
                  {m.label}
                </button>
              ))}
              {metric.key === 'followers' && (
                <button
                  type="button"
                  onClick={() => setPctMode((v) => !v)}
                  title="Útil para comparar páginas de tamaños muy distintos"
                  className={`ml-auto border px-2.5 py-1 font-mono text-[11px] transition-colors ${
                    pctMode ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:text-paper'
                  }`}
                >
                  Ver como % de cambio
                </button>
              )}
            </div>
            <LineChart days={chart.dayList} lines={chart.lines} fmt={usePct ? 'pct' : 'num'} zeroLine={metric.zeroLine || usePct} />
            <p className="mt-2 font-mono text-[10px] leading-snug text-muted">
              Los días siguen el corte de Facebook y el último punto (hoy) es parcial. Pasa el cursor por la gráfica para ver los valores.
            </p>
          </Card>

          {/* Tabla comparativa */}
          <div className="mt-5 overflow-x-auto border border-panel-line bg-panel">
            <table className="w-full min-w-[900px] border-collapse font-mono text-[11px]">
              <thead>
                <tr className="border-b border-panel-line text-left text-[10px] uppercase tracking-wider text-amber-dim">
                  <th className="px-3 py-2.5">Página</th>
                  {TABLE_COLS.map((c) => <th key={c.key} className="px-3 py-2.5 text-right">{c.label}</th>)}
                </tr>
              </thead>
              <tbody>
                {withData.map((p) => (
                  <tr key={p.page_id} className="border-b border-panel-line/60 last:border-0">
                    <td className="px-3 py-2.5 text-paper">
                      <span className="mr-2 inline-block h-2.5 w-2.5 rounded-full align-middle" style={{ background: colorOf[p.page_id] }} />
                      {p.page_name}
                    </td>
                    {TABLE_COLS.map((c) => {
                      const vals = withData.map(c.get).filter(isNum)
                      const mine = c.get(p)
                      const best = vals.length > 1 && isNum(mine) && mine === (c.lowerIsBetter ? Math.min(...vals) : Math.max(...vals))
                      return (
                        <td key={c.key} className={`px-3 py-2.5 text-right ${best ? 'font-semibold text-amber' : 'text-paper'}`}>
                          {c.fmt(mine)}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {withData.length > 1 && (
            <p className="mt-2 font-mono text-[10px] text-muted">
              En verde se marca la página que va mejor en cada columna (en "Perdidos", la que menos pierde). El alcance diario es de personas únicas por día, por eso se promedia y no se suma.
            </p>
          )}
        </>
      )}

      {/* Detalle por página: audiencia y mejores momentos */}
      {focus && (
        <div className="mt-8">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted">Detalle de</span>
            {chosen.map((p) => (
              <button
                key={p.page_id}
                type="button"
                onClick={() => setFocusId(p.page_id)}
                className={`flex items-center gap-2 border px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
                  focus.page_id === p.page_id ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:text-paper'
                }`}
              >
                <span className="h-2 w-2 rounded-full" style={{ background: colorOf[p.page_id] }} />
                {p.page_name}
              </button>
            ))}
          </div>

          {!focus.has_data ? (
            <p className="border border-dashed border-panel-line p-4 font-mono text-xs text-muted">
              Esta página todavía no tiene estadísticas guardadas.
              {focus.notes?.find((n) => n.key === 'pagina') && ` Facebook respondió: ${focus.notes.find((n) => n.key === 'pagina').reason}`}
            </p>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {focus.audience.countries && (
                <Card title="Países de los seguidores" icon={Globe}>
                  <BarList items={focus.audience.countries.slice(0, 8)} color={colorOf[focus.page_id]} labelFn={countryName} />
                </Card>
              )}
              {focus.audience.cities && (
                <Card title="Ciudades de los seguidores" icon={MapPin}>
                  <BarList items={focus.audience.cities.slice(0, 8)} color={colorOf[focus.page_id]} labelFn={(k) => k} />
                </Card>
              )}
              {focus.audience.gender_age && (
                <Card title="Género y edad" icon={Users}>
                  <BarList items={focus.audience.gender_age.slice(0, 10)} color={colorOf[focus.page_id]} labelFn={genderAgeLabel} />
                </Card>
              )}
              {focus.audience.online_hours && (
                <Card title="Horas en que tu audiencia está conectada" icon={Clock}>
                  <MiniBars
                    items={focus.audience.online_hours.map((h) => ({ label: `${String(h.hour).padStart(2, '0')}h`, value: h.value }))}
                    color={colorOf[focus.page_id]}
                    unit="personas"
                  />
                </Card>
              )}

              <Card
                title="Mejores horas para publicar (según tus publicaciones)"
                icon={Clock}
                hint={
                  focus.best_times.posts_used === 0
                    ? 'Aún no hay publicaciones con alcance medido en esta página (se llenan desde Análisis → Refrescar).'
                    : focus.best_times.posts_used < 10
                      ? `Solo hay ${focus.best_times.posts_used} publicaciones medidas: tómalo como pista, no como regla. Facebook ya no entrega la hora en que tu audiencia está conectada, así que esto sale del alcance promedio de lo que ya publicaste.`
                      : `Basado en ${focus.best_times.posts_used} publicaciones: alcance promedio según la hora en que se publicó. Facebook ya no entrega la hora en que tu audiencia está conectada.`
                }
              >
                <MiniBars
                  items={focus.best_times.by_hour.map((h) => ({ label: h.label, value: h.avg_reach, posts: h.posts }))}
                  color={colorOf[focus.page_id]}
                  unit="de alcance prom."
                />
              </Card>
              <Card title="Mejores días de la semana (según tus publicaciones)" icon={Eye}>
                <MiniBars
                  items={focus.best_times.by_weekday.map((d) => ({ label: d.label, value: d.avg_reach, posts: d.posts }))}
                  color={colorOf[focus.page_id]}
                  unit="de alcance prom."
                />
              </Card>
            </div>
          )}

          {focus.has_data && focus.notes?.length > 0 && (
            <details className="mt-4 border border-panel-line bg-panel px-4 py-3">
              <summary className="flex cursor-pointer items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-muted">
                <Info size={12} /> Datos que Facebook no entregó para esta página ({focus.notes.length})
              </summary>
              <ul className="mt-2 space-y-1 font-mono text-[11px] text-muted">
                {focus.notes.map((n) => (
                  <li key={n.key}><span className="text-paper">{n.label}:</span> {n.reason}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  )
}
