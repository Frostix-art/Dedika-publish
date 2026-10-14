import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  RefreshCw, LoaderCircle, CircleAlert, Users, Heart, Film, Eye, MessageCircle, Share2, TrendingUp, Clock, Info, ExternalLink,
} from 'lucide-react'
import { getTiktokCompare, refreshTiktokAnalytics } from '../api.js'

const COLORS = ['#2DD4BF', '#FF7191', '#E8C46A', '#7EA6FF', '#C79BFF', '#8EE59A']
const RANGES = [
  { days: 7, label: '7 días' },
  { days: 14, label: '14 días' },
  { days: 28, label: '28 días' },
  { days: 90, label: '90 días' },
]
const METRICS = [
  { key: 'followers', label: 'Seguidores' },
  { key: 'net', label: 'Crecimiento diario', zeroLine: true },
  { key: 'likes', label: 'Me gusta totales' },
  { key: 'videos', label: 'Videos publicados' },
]
const SORTS = [
  ['view_count', 'Vistas'], ['like_count', 'Me gusta'], ['comment_count', 'Comentarios'],
  ['share_count', 'Compartidos'], ['engagement', 'Interacción %'], ['gained_views', 'Vistas ganadas'],
]
const WEEKDAYS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
const HOUR_BLOCKS = [[0, 3], [4, 7], [8, 11], [12, 15], [16, 19], [20, 23]]

const card = 'rounded-2xl border border-panel-line bg-panel'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'
const nf = new Intl.NumberFormat('es-MX')
const nfc = new Intl.NumberFormat('es-MX', { notation: 'compact', maximumFractionDigits: 1 })
const isNum = (n) => n !== null && n !== undefined && !Number.isNaN(n)
const fmt = (n) => (isNum(n) ? nf.format(n) : '—')
const fmtC = (n) => (isNum(n) ? nfc.format(n) : '—')
const fmtSigned = (n) => (isNum(n) ? `${n > 0 ? '+' : ''}${nf.format(n)}` : '—')
const fmtPct = (n) => (isNum(n) ? `${n.toFixed(2)}%` : '—')

function fmtDay(day) {
  const d = new Date(`${day}T12:00:00`)
  return Number.isNaN(d.getTime()) ? day : d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short' })
}

function LineChart({ days, lines, zeroLine }) {
  const W = 800, H = 260, padL = 54, padR = 16, padT = 14, padB = 28
  const [hover, setHover] = useState(null)
  const n = days.length
  const all = lines.flatMap((l) => l.values.filter(isNum))
  if (n < 2 || all.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-panel-line p-4 font-mono text-xs text-muted">
        Todavía no hay suficientes días de datos para dibujar esta gráfica. TikTok no entrega historial: la app guarda una foto por día, así que la curva aparece desde el segundo día.
      </p>
    )
  }
  let min = Math.min(...all), max = Math.max(...all)
  if (zeroLine) { min = Math.min(min, 0); max = Math.max(max, 0) }
  if (min === max) { min -= 1; max += 1 }
  const p = (max - min) * 0.06
  min -= p; max += p
  const x = (i) => padL + (i / (n - 1)) * (W - padL - padR)
  const y = (v) => padT + (1 - (v - min) / (max - min)) * (H - padT - padB)
  const ticks = Array.from({ length: 5 }, (_, i) => min + ((max - min) * i) / 4)
  const step = Math.max(1, Math.ceil(n / 6))
  const path = (vals) => {
    let d = '', pen = false
    vals.forEach((v, i) => {
      if (!isNum(v)) { pen = false; return }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)} `
      pen = true
    })
    return d
  }
  function onMove(e) {
    const rect = e.currentTarget.getBoundingClientRect()
    const fx = ((e.clientX - rect.left) / rect.width) * W
    setHover(Math.min(n - 1, Math.max(0, Math.round(((fx - padL) / (W - padL - padR)) * (n - 1)))))
  }
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="#2A3550" strokeDasharray="3 4" />
            <text x={padL - 8} y={y(t) + 3} fontSize="10" textAnchor="end" fill="#8B93A7">{fmtC(Math.round(t))}</text>
          </g>
        ))}
        {zeroLine && <line x1={padL} x2={W - padR} y1={y(0)} y2={y(0)} stroke="#8B93A7" />}
        {days.map((d, i) => (i % step === 0 || i === n - 1) && (
          <text key={d} x={x(i)} y={H - 8} fontSize="10" textAnchor="middle" fill="#8B93A7">{fmtDay(d)}</text>
        ))}
        {lines.map((l) => (
          <g key={l.id}>
            <path d={path(l.values)} fill="none" stroke={l.color} strokeWidth="2.2" />
            {l.values.map((v, i) => isNum(v) && (n <= 31 || i === hover) && <circle key={i} cx={x(i)} cy={y(v)} r="3" fill={l.color} />)}
          </g>
        ))}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={padT} y2={H - padB} stroke="#8B93A7" strokeDasharray="2 3" />}
      </svg>
      {hover !== null && (
        <div className="pointer-events-none absolute top-2 rounded-lg border border-panel-line bg-bg/95 px-3 py-2 font-mono text-[10px]"
          style={{ left: `${Math.min(78, Math.max(2, (x(hover) / W) * 100))}%` }}>
          <p className="mb-1 text-muted">{fmtDay(days[hover])}</p>
          {lines.map((l) => (
            <p key={l.id} className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full" style={{ background: l.color }} /> {l.name}: <b>{fmt(l.values[hover])}</b>
            </p>
          ))}
        </div>
      )}
    </div>
  )
}

function Columns({ items, color }) {
  const max = Math.max(...items.map((i) => i.value || 0), 1)
  return (
    <div className="flex h-36 items-end gap-2">
      {items.map((it) => (
        <div key={it.label} className="flex flex-1 flex-col items-center justify-end gap-1" title={`${it.label}: ${it.videos} video(s), ${fmt(it.value)} vistas por video`}>
          <span className="font-mono text-[9px] text-paper">{it.videos ? fmtC(it.value) : ''}</span>
          <div className="w-full rounded-t" style={{ height: `${Math.max(3, ((it.value || 0) / max) * 100)}%`, background: color, opacity: it.videos ? 1 : 0.2 }} />
          <span className="font-mono text-[9px] text-muted">{it.label}</span>
          <span className="font-mono text-[8px] text-muted/70">{it.videos ? `${it.videos} v.` : ''}</span>
        </div>
      ))}
    </div>
  )
}

const Section = ({ title, icon: Icon, hint, children }) => (
  <section className={`${card} p-5`}>
    <h3 className="mb-1 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-amber-dim">
      {Icon && <Icon size={13} />} {title}
    </h3>
    {hint && <p className="mb-3 text-xs text-muted">{hint}</p>}
    <div className={hint ? '' : 'mt-3'}>{children}</div>
  </section>
)

export default function TikTokCompare() {
  const [days, setDays] = useState(28)
  const [data, setData] = useState(null)
  const [metric, setMetric] = useState('followers')
  const [sortKey, setSortKey] = useState('view_count')
  const [off, setOff] = useState([])        // cuentas ocultas
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async (d) => {
    try { setData(await getTiktokCompare(d)); setError('') } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [])
  useEffect(() => { load(days) }, [days, load])

  async function refresh() {
    setBusy(true); setError('')
    try {
      const r = await refreshTiktokAnalytics()
      const bad = r.results.find((x) => x.error)
      if (bad) setError(`${bad.account}: ${bad.error}`)
      await load(days)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const accounts = data?.accounts || []
  const shown = accounts.filter((a) => !off.includes(a.open_id))
  const color = (a) => COLORS[a.index % COLORS.length]

  const chart = useMemo(() => {
    const dayList = [...new Set(shown.flatMap((a) => a.series.map((s) => s.day)))].sort()
    const m = METRICS.find((x) => x.key === metric)
    return {
      days: dayList, zeroLine: m?.zeroLine,
      lines: shown.map((a) => {
        const by = Object.fromEntries(a.series.map((s) => [s.day, s[metric]]))
        return { id: a.open_id, name: a.display_name, color: color(a), values: dayList.map((d) => (d in by ? by[d] : null)) }
      }),
    }
  }, [shown, metric]) // eslint-disable-line react-hooks/exhaustive-deps

  const topVideos = useMemo(() => shown
    .flatMap((a) => a.videos.map((v) => ({ ...v, account: a.display_name, color: color(a) })))
    .sort((p, q) => (q[sortKey] ?? -1) - (p[sortKey] ?? -1)).slice(0, 12), [shown, sortKey]) // eslint-disable-line react-hooks/exhaustive-deps

  const timing = useMemo(() => {
    const wd = Array.from({ length: 7 }, () => ({ videos: 0, views: 0 }))
    const hr = Array.from({ length: 24 }, () => ({ videos: 0, views: 0 }))
    shown.forEach((a) => {
      a.by_weekday.forEach((b, i) => { wd[i].videos += b.videos; wd[i].views += b.views })
      a.by_hour.forEach((b, i) => { hr[i].videos += b.videos; hr[i].views += b.views })
    })
    const avg = (b) => (b.videos ? Math.round(b.views / b.videos) : 0)
    return {
      weekday: wd.map((b, i) => ({ label: WEEKDAYS[i], videos: b.videos, value: avg(b) })),
      hours: HOUR_BLOCKS.map(([a, z]) => {
        const sum = hr.slice(a, z + 1).reduce((s, b) => ({ videos: s.videos + b.videos, views: s.views + b.views }), { videos: 0, views: 0 })
        return { label: `${a}-${z + 1}h`, videos: sum.videos, value: avg(sum) }
      }),
      total: wd.reduce((s, b) => s + b.videos, 0),
    }
  }, [shown])

  const maxSnap = Math.max(0, ...accounts.map((a) => a.snapshots))

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {RANGES.map((r) => (
            <button key={r.days} onClick={() => setDays(r.days)}
              className={`rounded-full border px-3.5 py-1.5 font-mono text-[11px] uppercase ${days === r.days ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
              {r.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          {data?.last_updated && <span className="font-mono text-[10px] text-muted"><Clock size={11} className="mr-1 inline" />Último dato: {fmtDay(data.last_updated)}</span>}
          <button onClick={refresh} disabled={busy} className={btnGhost}>
            {busy ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />} Actualizar desde TikTok
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" /> <p className="flex-1">{error}</p>
        </div>
      )}

      {loading ? (
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando…</p>
      ) : accounts.length === 0 ? (
        <p className="text-sm text-muted">No hay cuentas conectadas.</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {accounts.map((a) => {
              const on = !off.includes(a.open_id)
              return (
                <button key={a.open_id} onClick={() => setOff((cur) => (on ? [...cur, a.open_id] : cur.filter((x) => x !== a.open_id)))}
                  className={`flex items-center gap-2 rounded-full border px-3.5 py-1.5 font-grot text-sm font-bold ${on ? 'border-panel-line bg-panel' : 'border-panel-line/50 text-muted opacity-50'}`}>
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: color(a) }} /> {a.display_name}
                </button>
              )
            })}
          </div>

          <Section title="Evolución" icon={TrendingUp}>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {METRICS.map((m) => (
                <button key={m.key} onClick={() => setMetric(m.key)}
                  className={`rounded-full border px-3 py-1 font-mono text-[10px] uppercase ${metric === m.key ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:text-amber'}`}>
                  {m.label}
                </button>
              ))}
            </div>
            <LineChart days={chart.days} lines={chart.lines} zeroLine={chart.zeroLine} />
            {maxSnap < 2 && <p className="mt-3 font-mono text-[10px] text-muted">Hay {maxSnap} día de datos guardado. La gráfica se llena sola: la app toma una foto por día mientras está abierta.</p>}
          </Section>

          <Section title="Comparativa" icon={Users} hint={`Últimos ${days} días. «Vistas» y la interacción salen de los videos públicos que TikTok entrega.`}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left">
                <thead>
                  <tr className="font-mono text-[10px] uppercase tracking-wider text-muted">
                    <th className="pb-2 pr-3 font-normal">Cuenta</th>
                    <th className="pb-2 pr-3 text-right font-normal">Seguidores</th>
                    <th className="pb-2 pr-3 text-right font-normal">Cambio</th>
                    <th className="pb-2 pr-3 text-right font-normal">Me gusta</th>
                    <th className="pb-2 pr-3 text-right font-normal">Videos</th>
                    <th className="pb-2 pr-3 text-right font-normal">Vistas</th>
                    <th className="pb-2 pr-3 text-right font-normal">Vistas/video</th>
                    <th className="pb-2 pr-3 text-right font-normal">Interacción</th>
                    <th className="pb-2 text-right font-normal">Vistas ganadas</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((a) => (
                    <tr key={a.open_id} className="border-t border-panel-line font-grot text-sm">
                      <td className="py-2.5 pr-3"><span className="mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: color(a) }} />{a.display_name}</td>
                      <td className="py-2.5 pr-3 text-right font-bold">{fmt(a.totals.followers)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmtSigned(a.totals.followers_delta)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmt(a.totals.likes)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmt(a.totals.videos)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmt(a.totals.views)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmt(a.totals.avg_views)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmtPct(a.totals.engagement)}</td>
                      <td className="py-2.5 text-right">{fmtSigned(a.totals.gained_views)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-3 font-mono text-[10px] text-muted">«Cambio» y «Vistas ganadas» comparan el primer y el último día guardados en el periodo; salen «—» hasta tener al menos dos días.</p>
          </Section>

          <Section title="Mejores videos" icon={Film}>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {SORTS.map(([k, label]) => (
                <button key={k} onClick={() => setSortKey(k)}
                  className={`rounded-full border px-3 py-1 font-mono text-[10px] uppercase ${sortKey === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
                  {label}
                </button>
              ))}
            </div>
            {topVideos.length === 0 ? <p className="text-sm text-muted">Aún no hay videos públicos guardados.</p> : (
              <ul className="space-y-2">
                {topVideos.map((v, i) => (
                  <li key={v.video_id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3 py-2.5">
                    <span className="w-5 text-center font-mono text-[11px] text-muted">{i + 1}</span>
                    {v.cover_url ? <img src={v.cover_url} alt="" className="h-12 w-9 rounded object-cover" /> : <span className="h-12 w-9 rounded bg-panel-line/50" />}
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-grot text-sm font-bold">{v.title || '(sin texto)'}</p>
                      <p className="font-mono text-[10px] text-muted">
                        <span className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: v.color }} />{v.account}
                        {v.create_time ? ` · ${new Date(v.create_time * 1000).toLocaleDateString('es-MX', { day: 'numeric', month: 'short', year: '2-digit' })}` : ''}
                        {v.duration ? ` · ${v.duration}s` : ''}
                      </p>
                    </div>
                    <div className="flex shrink-0 gap-3 font-mono text-[11px]">
                      <span title="Vistas"><Eye size={11} className="mr-0.5 inline" />{fmtC(v.view_count)}</span>
                      <span title="Me gusta"><Heart size={11} className="mr-0.5 inline" />{fmtC(v.like_count)}</span>
                      <span title="Comentarios"><MessageCircle size={11} className="mr-0.5 inline" />{fmtC(v.comment_count)}</span>
                      <span title="Compartidos"><Share2 size={11} className="mr-0.5 inline" />{fmtC(v.share_count)}</span>
                    </div>
                    {v.share_url && <a href={v.share_url} target="_blank" rel="noreferrer" className="text-muted hover:text-aqua" aria-label="Abrir en TikTok"><ExternalLink size={14} /></a>}
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <div className="grid gap-5 lg:grid-cols-2">
            <Section title="Mejor día para publicar" icon={Clock} hint="Vistas promedio por video, según el día en que se subió.">
              <Columns items={timing.weekday} color="#2DD4BF" />
            </Section>
            <Section title="Mejor hora para publicar" icon={Clock} hint="Vistas promedio por video, por bloque de 4 horas (hora de esta PC).">
              <Columns items={timing.hours} color="#E8C46A" />
            </Section>
          </div>
          {timing.total < 10 && (
            <p className="font-mono text-[10px] text-muted">Con {timing.total} video(s) estas barras son solo orientativas; se vuelven útiles con 20 o más videos publicados.</p>
          )}

          <Section title="Qué datos entrega TikTok" icon={Info}>
            <p className="text-sm leading-relaxed text-muted">
              La API de TikTok entrega seguidores, me gusta totales, número de videos y, por cada video público, vistas, me gusta, comentarios y compartidos. No entrega alcance, retención, tiempo de reproducción, origen del tráfico ni edad, género o país de la audiencia: eso solo se ve en TikTok Studio. Por eso aquí el historial se construye con una foto diaria desde que se conectó cada cuenta.
            </p>
          </Section>
        </>
      )}
    </div>
  )
}
