import { useCallback, useEffect, useState } from 'react'
import {
  RefreshCw, ExternalLink, Eye, Heart, MessageCircle, Share2, TrendingUp, Sparkles,
  Trophy, ChevronDown, ChevronUp,
} from 'lucide-react'
import { getAnalytics, refreshAnalytics, thumbUrl } from '../api.js'
import PageHeader from '../PageHeader.jsx'

// Mismos tonos que --color-amber / --color-ok / --color-sched / --color-rec
// de index.css, pero en hex crudo porque los <circle> del SVG necesitan un
// valor de color real en `stroke`, no una clase de Tailwind.
const PAGE_COLORS = ['#8EE59A', '#63D8BC', '#7EA6FF', '#FF7191']
const PAGE_DOT_CLASS = ['bg-amber', 'bg-ok', 'bg-sched', 'bg-rec']

function fmtNum(n) {
  if (n === null || n === undefined) return '—'
  return n.toLocaleString()
}

function fmtWatch(ms) {
  if (!ms && ms !== 0) return '—'
  const s = ms / 1000
  return s >= 60 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : `${s.toFixed(1)}s`
}

function fmtWhen(dtStr) {
  if (!dtStr) return 'nunca'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString()
}

// Anillo tipo "donut": un segmento de color por página, proporcional a su
// participación en el alcance total. El número grande en el centro es el
// alcance combinado de todas las páginas.
function ReachDonut({ pages }) {
  const size = 176
  const stroke = 20
  const radius = (size - stroke) / 2
  const cx = size / 2
  const cy = size / 2
  const circumference = 2 * Math.PI * radius
  const total = pages.reduce((s, p) => s + (p.reach || 0), 0)

  let cumulative = 0
  const segments = pages.map((p, i) => {
    const fraction = total > 0 ? (p.reach || 0) / total : 0
    const gap = pages.length > 1 && fraction > 0 ? 3 : 0
    const dash = Math.max(fraction * circumference - gap, 0)
    const offset = cumulative * circumference
    cumulative += fraction
    return { id: p.page_id, color: PAGE_COLORS[i % PAGE_COLORS.length], dash, offset }
  })

  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <g transform={`rotate(-90 ${cx} ${cy})`}>
          <circle cx={cx} cy={cy} r={radius} fill="none" stroke="#2A2933" strokeWidth={stroke} />
          {total > 0 && segments.map((s) => (
            <circle
              key={s.id}
              cx={cx}
              cy={cy}
              r={radius}
              fill="none"
              stroke={s.color}
              strokeWidth={stroke}
              strokeLinecap="round"
              strokeDasharray={`${s.dash} ${circumference - s.dash}`}
              strokeDashoffset={-s.offset}
              className="transition-[stroke-dasharray] duration-500"
            />
          ))}
        </g>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-mono text-2xl text-paper font-semibold leading-none">{fmtNum(total)}</span>
        <span className="font-mono text-[10px] uppercase tracking-wider text-amber-dim mt-1">Alcance total</span>
      </div>
    </div>
  )
}

// Ejes del radar: un aspecto por vértice. Cada eje se normaliza contra el
// máximo de ESE aspecto entre las páginas (no un máximo global), para que
// el radar muestre en qué es más fuerte cada página relativo a las demás,
// no solo cuál publica más en volumen absoluto.
const RADAR_AXES = [
  { key: 'reach', label: 'Alcance' },
  { key: 'reactions', label: 'Reacciones' },
  { key: 'comments', label: 'Comentarios' },
  { key: 'shares', label: 'Compartidos' },
  { key: 'posts', label: 'Publicaciones' },
]

function radarPoint(cx, cy, radius, angleDeg) {
  const rad = (angleDeg * Math.PI) / 180
  return { x: cx + radius * Math.cos(rad), y: cy + radius * Math.sin(rad) }
}

// Radar tipo "spider": superpone una línea de color por página sobre los
// mismos ejes, para ver de un vistazo en qué aspecto cada página destaca
// por encima de las otras (donde su línea sobresale más hacia afuera).
function StrengthRadar({ pages }) {
  const size = 280
  const cx = size / 2
  const cy = size / 2 + 6
  const outerR = 92
  const levels = 4
  const axisCount = RADAR_AXES.length
  const angleStep = 360 / axisCount
  const startAngle = -90 // primer eje apuntando hacia arriba

  const maxByAxis = RADAR_AXES.map((axis) =>
    Math.max(1, ...pages.map((p) => p[axis.key] || 0))
  )

  const pagePolygons = pages.map((p, pi) => {
    const points = RADAR_AXES.map((axis, ai) => {
      const value = (p[axis.key] || 0) / maxByAxis[ai]
      return radarPoint(cx, cy, value * outerR, startAngle + ai * angleStep)
    })
    return { id: p.page_id, color: PAGE_COLORS[pi % PAGE_COLORS.length], points }
  })

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="overflow-visible">
      {/* Anillos de fondo */}
      {Array.from({ length: levels }, (_, li) => {
        const r = (outerR * (li + 1)) / levels
        const pts = RADAR_AXES.map((_, ai) => radarPoint(cx, cy, r, startAngle + ai * angleStep))
        return (
          <polygon
            key={li}
            points={pts.map((p) => `${p.x},${p.y}`).join(' ')}
            fill="none"
            stroke="#33323A"
            strokeWidth={1}
          />
        )
      })}
      {/* Líneas radiales + etiquetas */}
      {RADAR_AXES.map((axis, ai) => {
        const angle = startAngle + ai * angleStep
        const edge = radarPoint(cx, cy, outerR, angle)
        const labelPos = radarPoint(cx, cy, outerR + 20, angle)
        const cos = Math.cos((angle * Math.PI) / 180)
        const sin = Math.sin((angle * Math.PI) / 180)
        const anchor = cos > 0.3 ? 'start' : cos < -0.3 ? 'end' : 'middle'
        const dy = sin > 0.5 ? 10 : sin < -0.5 ? -4 : 4
        return (
          <g key={axis.key}>
            <line x1={cx} y1={cy} x2={edge.x} y2={edge.y} stroke="#33323A" strokeWidth={1} />
            <text
              x={labelPos.x}
              y={labelPos.y + dy}
              textAnchor={anchor}
              className="fill-amber-dim"
              style={{ font: '10px "JetBrains Mono", monospace', textTransform: 'uppercase', letterSpacing: '0.05em' }}
            >
              {axis.label}
            </text>
          </g>
        )
      })}
      {/* Un polígono por página, semitransparente para que se vean los cruces */}
      {pagePolygons.map((pg) => (
        <polygon
          key={pg.id}
          points={pg.points.map((p) => `${p.x},${p.y}`).join(' ')}
          fill={pg.color}
          fillOpacity={0.16}
          stroke={pg.color}
          strokeWidth={2}
          strokeLinejoin="round"
          className="transition-all duration-500"
        />
      ))}
      {pagePolygons.map((pg) =>
        pg.points.map((p, i) => (
          <circle key={`${pg.id}-${i}`} cx={p.x} cy={p.y} r={3} fill={pg.color} />
        ))
      )}
    </svg>
  )
}

function StatTile({ icon: Icon, label, value }) {
  return (
    <div className="bg-panel border border-panel-line px-4 py-3.5 hover:border-amber-dim transition-colors">
      <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-amber-dim mb-1.5">
        <Icon size={12} />
        {label}
      </div>
      <div className="font-mono text-xl text-paper font-semibold">{value}</div>
    </div>
  )
}

export default function Analytics() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshMsg, setRefreshMsg] = useState('')
  const [refreshErrors, setRefreshErrors] = useState([])
  const [showAllTop, setShowAllTop] = useState(false)

  const load = useCallback(() => {
    setError('')
    return getAnalytics()
      .then(setData)
      .catch(() => setError('No se pudo contactar al servidor local.'))
  }, [])

  useEffect(() => {
    load().finally(() => setLoading(false))
  }, [load])

  async function handleRefresh(force) {
    setRefreshing(true)
    setRefreshMsg('')
    setRefreshErrors([])
    try {
      const resp = await refreshAnalytics(force)
      setRefreshMsg(
        `Actualizadas: ${resp.updated} · Sin cambios: ${resp.skipped}${resp.errors ? ` · Con error: ${resp.errors}` : ''}`
      )
      setRefreshErrors(resp.error_samples || [])
      await load()
    } catch {
      setRefreshMsg('No se pudo refrescar las métricas.')
    } finally {
      setRefreshing(false)
    }
  }

  if (loading) return <p className="font-mono text-sm text-muted">Cargando…</p>
  if (error) return <p className="font-mono text-sm text-[#E8A0A0]">{error}</p>

  const pages = data?.pages || []
  const topVideos = data?.top_videos || []
  const hasData = pages.length > 0

  const totals = pages.reduce(
    (acc, p) => ({
      reach: acc.reach + (p.reach || 0),
      reactions: acc.reactions + (p.reactions || 0),
      comments: acc.comments + (p.comments || 0),
      shares: acc.shares + (p.shares || 0),
    }),
    { reach: 0, reactions: 0, comments: 0, shares: 0 }
  )

  return (
    <div>
      <PageHeader
        eyebrow="Rendimiento"
        title="Análisis que sí ayuda a decidir"
        description="Revisa qué páginas y publicaciones están conectando mejor con tu audiencia para que el siguiente plan de Gema tenga más intención."
      />
      <div className="flex items-center justify-between mb-5 flex-wrap gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider text-amber-dim">
          Última actualización: {fmtWhen(data?.last_updated)}
        </span>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => handleRefresh(false)}
            disabled={refreshing}
            className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider px-2.5 py-1.5 border border-panel-line text-muted hover:text-amber hover:border-amber transition-colors disabled:opacity-50"
          >
            <RefreshCw size={12} className={refreshing ? 'animate-spin' : ''} />
            Refrescar
          </button>
          <button
            type="button"
            onClick={() => handleRefresh(true)}
            disabled={refreshing}
            title="Vuelve a pedir todas las métricas a Facebook, incluso las recientes"
            className="font-mono text-[11px] uppercase tracking-wider px-2.5 py-1.5 border border-panel-line text-muted hover:text-amber hover:border-amber transition-colors disabled:opacity-50"
          >
            Forzar todo
          </button>
        </div>
      </div>

      {refreshMsg && <p className="font-mono text-xs text-amber-dim mb-1">{refreshMsg}</p>}
      {refreshErrors.length > 0 && (
        <div className="font-mono text-[11px] text-[#E8A0A0] border border-[#5A3030] bg-[#2A1A1A] px-3 py-2 mb-4 max-w-2xl">
          {refreshErrors.map((msg, i) => (
            <p key={i} className="leading-snug">{msg}</p>
          ))}
        </div>
      )}
      {refreshMsg && refreshErrors.length === 0 && <div className="mb-3" />}

      {!hasData && (
        <p className="font-mono text-sm text-muted border border-dashed border-panel-line p-4">
          Todavía no hay métricas guardadas. Publica algo y luego dale a "Refrescar".
        </p>
      )}

      {hasData && (
        <>
          {/* Totales combinados */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mb-4">
            <StatTile icon={Eye} label="Alcance" value={fmtNum(totals.reach)} />
            <StatTile icon={Heart} label="Reacciones" value={fmtNum(totals.reactions)} />
            <StatTile icon={MessageCircle} label="Comentarios" value={fmtNum(totals.comments)} />
            <StatTile icon={Share2} label="Compartidos" value={fmtNum(totals.shares)} />
          </div>
          {data?.stories?.count > 0 && (
            <div className="bg-panel border border-panel-line p-5 mb-5">
              <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-1">
                Historias (aparte de los videos)
              </p>
              <p className="font-mono text-[10px] text-muted mb-4">
                Histórico: {data.stories.count} publicadas · {fmtNum(data.stories.reach)} personas alcanzadas · {fmtNum(data.stories.views)} vistas · {fmtNum(data.stories.replies)} respuestas · {fmtNum(data.stories.shares)} compartidos.
                Las historias duran 24 h: solo se listan las vigentes y Facebook tarda en reportar sus vistas.
              </p>
              {(data.stories.items || []).length === 0 ? (
                <p className="font-mono text-[10px] text-muted">No hay historias vigentes ahora.</p>
              ) : (
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {(data.stories.items || []).map((s) => (
                  <div key={s.id} className="flex items-center gap-3 border border-panel-line bg-bg px-3 py-2">
                    {s.thumbnail_path ? (
                      <img src={thumbUrl(s.thumbnail_path)} alt="" className="w-11 h-11 object-cover border border-panel-line" />
                    ) : (
                      <div className="w-11 h-11 border border-panel-line" />
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="font-mono text-[10px] text-amber truncate">{s.page_name} · {fmtWhen(s.published_at)}</p>
                      <p className="font-mono text-[11px] text-paper">
                        {s.reach == null ? 'sin datos aún' : `${fmtNum(s.reach)} personas · ${fmtNum(s.views)} vistas`}
                      </p>
                      <p className="font-mono text-[10px] text-muted">
                        {fmtNum(s.replies)} respuestas · {fmtNum(s.shares)} compart.
                      </p>
                    </div>
                  </div>
                ))}
              </div>
              )}
              <p className="font-mono text-[10px] text-muted mt-3">
                No muestro reacciones de historias: Facebook reporta cifras que no cuadran con las vistas (por ejemplo 102 reacciones con 5 vistas), así que no son confiables.
              </p>
            </div>
          )}

          {/* Las tres comparativas van en una sola fila para aprovechar el
              ancho: donut de alcance, radar de fortalezas, y el top 10 de
              publicaciones como lista compacta con scroll al lado (en vez
              de una grilla completa debajo, como antes). */}
          <div className="grid lg:grid-cols-[1fr_1fr_1.1fr] gap-4 mb-5 items-stretch">
            <div className="bg-panel border border-panel-line p-5">
              <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-4 flex items-center gap-1.5">
                <TrendingUp size={13} /> Alcance por página
              </p>
              <div className="flex flex-col items-center gap-5">
                <ReachDonut pages={pages} />
                <div className="flex flex-col gap-2 w-full">
                  {pages.map((p, i) => (
                    <div key={p.page_id} className="border border-panel-line bg-bg px-3.5 py-2">
                      <div className="flex items-center justify-between gap-2 mb-1.5">
                        <span className="flex items-center gap-2 font-mono text-xs text-paper">
                          <span className={`w-2.5 h-2.5 rounded-full ${PAGE_DOT_CLASS[i % PAGE_DOT_CLASS.length]}`} />
                          {p.page_name}
                        </span>
                        <span className="font-mono text-xs text-amber font-semibold">{p.reach_share}%</span>
                      </div>
                      <div className="h-1.5 w-full bg-panel-line overflow-hidden mb-2">
                        <div
                          className={`h-full ${PAGE_DOT_CLASS[i % PAGE_DOT_CLASS.length]} transition-all duration-500`}
                          style={{ width: `${p.reach_share}%` }}
                        />
                      </div>
                      <div className="font-mono text-[10px] text-muted flex flex-wrap gap-x-3">
                        <span>{p.posts} pub.</span>
                        <span>{fmtNum(p.reach)} alcance</span>
                        <span>{fmtNum(p.reactions)} reacc.</span>
                        <span>{fmtNum(p.comments)} coment.</span>
                        <span>{fmtNum(p.shares)} comp.</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="bg-panel border border-panel-line p-5">
              <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-4 flex items-center gap-1.5">
                <Sparkles size={13} /> Fortalezas por aspecto
              </p>
              <div className="flex justify-center">
                <StrengthRadar pages={pages} />
              </div>
              <div className="flex flex-wrap justify-center gap-x-4 gap-y-1.5 mt-3">
                {pages.map((p, i) => (
                  <span key={p.page_id} className="flex items-center gap-1.5 font-mono text-[11px] text-muted">
                    <span className={`w-2 h-2 rounded-full ${PAGE_DOT_CLASS[i % PAGE_DOT_CLASS.length]}`} />
                    {p.page_name}
                  </span>
                ))}
              </div>
              <p className="font-mono text-[10px] text-amber-dim text-center mt-2">
                Cada eje compara a las páginas entre sí, no volumen absoluto
              </p>
            </div>

            {/* Top 10 publicaciones: lista compacta. Muestra 5 de entrada y
                el resto queda en una caja con scroll que se abre con el
                botón "Ver los 10", así no empuja el resto de la página
                hacia abajo. */}
            <div className="bg-panel border border-panel-line p-5 flex flex-col">
              <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-4 flex items-center gap-1.5">
                <Trophy size={13} /> Mejores publicaciones
              </p>
              {topVideos.length === 0 ? (
                <p className="font-mono text-xs text-muted border border-dashed border-panel-line p-3 flex-1 flex items-center justify-center text-center">
                  Ninguna publicación tiene métricas todavía.
                </p>
              ) : (
                <>
                  <div
                    className={`flex flex-col gap-2 ${showAllTop ? 'max-h-[420px] overflow-y-auto pr-1' : ''}`}
                  >
                    {(showAllTop ? topVideos : topVideos.slice(0, 5)).map((v, i) => (
                      <div
                        key={v.id}
                        className="flex gap-2.5 bg-bg border border-panel-line p-2 hover:border-amber-dim transition-colors"
                      >
                        <div className="relative shrink-0">
                          {v.thumbnail_path ? (
                            <img src={thumbUrl(v.thumbnail_path)} alt="" className="w-11 h-11 object-cover border border-panel-line" />
                          ) : (
                            <div className="w-11 h-11 border border-dashed border-panel-line flex items-center justify-center text-center font-mono text-[8px] text-amber-dim">
                              —
                            </div>
                          )}
                          <span className="absolute -top-1.5 -left-1.5 w-4 h-4 flex items-center justify-center bg-amber text-[#1A1500] font-mono text-[9px] font-bold rounded-full">
                            {i + 1}
                          </span>
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-baseline justify-between gap-1.5">
                            <span className="font-mono text-[10px] text-amber truncate">{v.page_name}</span>
                            {v.fb_post_id && (
                              <a
                                href={`https://www.facebook.com/${v.fb_post_id}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-muted hover:text-amber shrink-0"
                              >
                                <ExternalLink size={10} />
                              </a>
                            )}
                          </div>
                          <p className="text-[11px] truncate text-paper">
                            {v.description || <em className="text-muted">Sin descripción</em>}
                          </p>
                          <div className="flex flex-wrap gap-x-2.5 gap-y-0.5 font-mono text-[9px] text-muted mt-0.5">
                            <span className="flex items-center gap-0.5"><Eye size={10} /> {fmtNum(v.reach)}</span>
                            <span className="flex items-center gap-0.5"><Heart size={10} /> {fmtNum(v.reactions)}</span>
                            <span className="flex items-center gap-0.5"><MessageCircle size={10} /> {fmtNum(v.comments)}</span>
                            <span className="flex items-center gap-0.5"><Share2 size={10} /> {fmtNum(v.shares)}</span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                  {topVideos.length > 5 && (
                    <button
                      type="button"
                      onClick={() => setShowAllTop((v) => !v)}
                      className="flex items-center justify-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-amber-dim hover:text-amber transition-colors mt-3 pt-2 border-t border-panel-line"
                    >
                      {showAllTop ? <>Ver menos <ChevronUp size={12} /></> : <>Ver los {topVideos.length} <ChevronDown size={12} /></>}
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
