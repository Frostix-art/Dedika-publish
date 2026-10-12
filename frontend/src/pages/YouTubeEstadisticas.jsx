import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  RefreshCw, LoaderCircle, CircleAlert, Eye, ThumbsUp, MessageCircle, Users, Film, ExternalLink, UserRound, TrendingUp,
  ArrowLeft, Search, Clock, Trophy,
} from 'lucide-react'
import { getYoutubeAnalytics, refreshYoutubeAnalytics } from '../api.js'

const card = 'rounded-2xl border border-panel-line bg-panel'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'

const nf = new Intl.NumberFormat('es-MX')
const fmt = (n) => (n == null ? '—' : nf.format(n))
const RANGES = [7, 30, 90]
const TOP_N = 10
const SORTS = [
  ['views', 'Vistas', Eye],
  ['gained_views', 'Ganadas en el periodo', TrendingUp],
  ['likes', 'Me gusta', ThumbsUp],
  ['comments', 'Comentarios', MessageCircle],
]
const PRIV = { private: 'privado', unlisted: 'no listado', public: 'público' }

function fmtDay(d) {
  if (!d) return ''
  const [y, m, dd] = d.split('-')
  return `${dd}/${m}/${y.slice(2)}`
}

function fmtDur(s) {
  if (s == null) return ''
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

const byRecent = (a, b) => (b.published_at || '').localeCompare(a.published_at || '')
const byKey = (k) => (a, b) => (b[k] ?? -1) - (a[k] ?? -1)

function Spark({ values, color = '#2DD4BF' }) {
  const pts = values.filter((v) => v != null)
  if (pts.length < 2) return <p className="font-mono text-[10px] text-muted">Aún no hay suficientes días para dibujar la curva.</p>
  const w = 260
  const h = 48
  const min = Math.min(...pts)
  const max = Math.max(...pts)
  const span = max - min || 1
  const path = pts.map((v, i) => `${i ? 'L' : 'M'}${((i / (pts.length - 1)) * w).toFixed(1)},${(h - 4 - ((v - min) / span) * (h - 8)).toFixed(1)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-12 w-full" preserveAspectRatio="none" aria-hidden="true">
      <path d={path} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

function Metric({ label, value, delta, icon: Icon, series, color, note }) {
  return (
    <div className={`${card} px-4 py-3.5`}>
      <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted"><Icon size={11} /> {label}</p>
      <p className="mt-1.5 font-grot text-3xl font-bold leading-none">{fmt(value)}</p>
      <p className={`mt-1.5 font-mono text-[10px] ${delta > 0 ? 'text-ok' : delta < 0 ? 'text-rec' : 'text-muted'}`}>
        {note || (delta == null ? 'sin comparar todavía' : `${delta > 0 ? '+' : ''}${fmt(delta)} en el periodo`)}
      </p>
      <div className="mt-2"><Spark values={series} color={color} /></div>
    </div>
  )
}

function VideoRow({ v, i }) {
  return (
    <li className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3 py-2.5">
      <span className="w-5 text-center font-mono text-[11px] text-muted">{i + 1}</span>
      {v.thumbnail ? <img src={v.thumbnail} alt="" className="h-14 w-24 shrink-0 rounded-md object-cover" /> : <span className="h-14 w-24 shrink-0 rounded-md bg-panel-line/40" />}
      <div className="min-w-0 flex-1">
        <p className="truncate font-grot text-sm font-bold">{v.title || '(sin título)'}</p>
        <p className="font-mono text-[10px] text-muted">
          {v.published_at ? new Date(v.published_at).toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' }) : ''}
          {v.duration != null ? ` · ${fmtDur(v.duration)}` : ''}
          {v.privacy ? ` · ${PRIV[v.privacy] || v.privacy}` : ''}
        </p>
        <p className="mt-1 flex flex-wrap gap-x-3 font-mono text-[11px]">
          <span className="inline-flex items-center gap-1"><Eye size={11} /> {fmt(v.views)}</span>
          <span className="inline-flex items-center gap-1"><ThumbsUp size={11} /> {fmt(v.likes)}</span>
          <span className="inline-flex items-center gap-1"><MessageCircle size={11} /> {fmt(v.comments)}</span>
          {v.gained_views != null && (
            <span className={`inline-flex items-center gap-1 ${v.gained_views > 0 ? 'text-ok' : 'text-muted'}`}>
              <TrendingUp size={11} /> {v.gained_views > 0 ? '+' : ''}{fmt(v.gained_views)}
            </span>
          )}
        </p>
      </div>
      <a href={v.url} target="_blank" rel="noreferrer" className="text-muted hover:text-aqua" aria-label="Abrir en YouTube"><ExternalLink size={14} /></a>
    </li>
  )
}

function SortChips({ sort, setSort, extra }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {[...(extra || []), ...SORTS].map(([k, label, Icon]) => (
        <button key={k} onClick={() => setSort(k)}
          className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 font-mono text-[10px] uppercase ${sort === k ? 'border-aqua text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
          <Icon size={11} /> {label}
        </button>
      ))}
    </div>
  )
}

function ChannelBlock({ ch, onViewAll }) {
  const [sort, setSort] = useState('views')
  const series = ch.series || []
  const first = series[0]
  const last = series[series.length - 1]
  const delta = (k) => (first && last && series.length > 1 && first[k] != null && last[k] != null ? last[k] - first[k] : null)
  const all = ch.videos || []
  const recent = useMemo(() => [...all].sort(byRecent).slice(0, TOP_N), [all])
  const best = useMemo(() => [...all].sort(byKey(sort)).slice(0, TOP_N), [all, sort])
  const totals = useMemo(() => all.reduce((t, v) => ({
    views: t.views + (v.views || 0), likes: t.likes + (v.likes || 0), comments: t.comments + (v.comments || 0),
  }), { views: 0, likes: 0, comments: 0 }), [all])
  const engagement = totals.views ? ((totals.likes + totals.comments) / totals.views) * 100 : null
  const hidden = last?.hidden_subs === 1
  const viewAll = (
    <button onClick={() => onViewAll(ch.channel_id)} className={`${btnGhost} mt-3 w-full`}>
      Ver todos ({fmt(all.length)})
    </button>
  )

  return (
    <section className="mb-8">
      <div className="mb-3 flex items-center gap-3">
        {ch.thumbnail
          ? <img src={ch.thumbnail} alt="" className="h-10 w-10 rounded-full object-cover" />
          : <span className="flex h-10 w-10 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={18} /></span>}
        <div>
          <h2 className="font-grot text-xl font-bold leading-tight">{ch.title}</h2>
          <p className="font-mono text-[10px] text-muted">
            {last ? `Último dato: ${fmtDay(last.day)}` : 'Sin datos todavía'}{ch.videos_day ? ` · videos al ${fmtDay(ch.videos_day)}` : ''}
          </p>
        </div>
      </div>

      {ch.reconnect_needed && (
        <div className="mb-3 flex items-start gap-3 rounded-xl border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" />
          <p>Este canal necesita reconectarse para leer sus estadísticas. Quítalo y conéctalo de nuevo en la pestaña Subir videos.</p>
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Metric label="Suscriptores" value={hidden ? null : last?.subscribers} delta={delta('subscribers')} icon={Users}
          series={series.map((s) => s.subscribers)} color="#2DD4BF" note={hidden ? 'el canal oculta sus suscriptores' : null} />
        <Metric label="Vistas totales" value={last?.views} delta={delta('views')} icon={Eye} series={series.map((s) => s.views)} color="#FF0000" />
        <Metric label="Videos" value={last?.video_count} delta={delta('video_count')} icon={Film} series={series.map((s) => s.video_count)} color="#F5B301" />
        <div className={`${card} px-4 py-3.5`}>
          <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted"><ThumbsUp size={11} /> Interacción</p>
          <p className="mt-1.5 font-grot text-3xl font-bold leading-none">{engagement == null ? '—' : `${engagement.toFixed(1)}%`}</p>
          <p className="mt-1.5 font-mono text-[10px] text-muted">(me gusta + comentarios) / vistas</p>
          <p className="mt-2 font-mono text-[10px] text-muted">{fmt(totals.views)} vistas · {fmt(totals.likes)} me gusta en {all.length} video(s)</p>
        </div>
      </div>

      {all.length === 0 ? (
        <div className={`${card} p-4`}>
          <p className="text-sm text-muted">Todavía no hay videos guardados. Toca <b>Actualizar desde YouTube</b>.</p>
        </div>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <div className={`${card} p-4`}>
            <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><Clock size={15} className="text-aqua" /> Los {Math.min(TOP_N, all.length)} más recientes</h3>
            <ul className="space-y-2">{recent.map((v, i) => <VideoRow key={v.video_id} v={v} i={i} />)}</ul>
            {viewAll}
          </div>
          <div className={`${card} p-4`}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 font-grot text-base font-bold"><Trophy size={15} className="text-amber" /> Los {Math.min(TOP_N, all.length)} mejores</h3>
              <SortChips sort={sort} setSort={setSort} />
            </div>
            <ul className="space-y-2">{best.map((v, i) => <VideoRow key={v.video_id} v={v} i={i} />)}</ul>
            {viewAll}
          </div>
        </div>
      )}
    </section>
  )
}

function AllVideos({ ch, onBack }) {
  const [sort, setSort] = useState('recent')
  const [q, setQ] = useState('')
  const all = ch.videos || []
  const total = ch.series?.[ch.series.length - 1]?.video_count
  const list = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const base = needle ? all.filter((v) => (v.title || '').toLowerCase().includes(needle)) : all
    return [...base].sort(sort === 'recent' ? byRecent : byKey(sort))
  }, [all, sort, q])

  return (
    <div>
      <button onClick={onBack} className={`${btnGhost} mb-4`}><ArrowLeft size={14} /> Volver a estadísticas</button>
      <div className="mb-4 flex items-center gap-3">
        {ch.thumbnail
          ? <img src={ch.thumbnail} alt="" className="h-10 w-10 rounded-full object-cover" />
          : <span className="flex h-10 w-10 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={18} /></span>}
        <div>
          <h2 className="font-grot text-xl font-bold leading-tight">Todos los videos · {ch.title}</h2>
          <p className="font-mono text-[10px] text-muted">
            {fmt(list.length)}{q ? ` de ${fmt(all.length)}` : ''} video(s)
            {ch.videos_day ? ` · al ${fmtDay(ch.videos_day)}` : ''}
          </p>
        </div>
      </div>

      {total != null && all.length < total && (
        <p className="mb-4 rounded-xl border border-panel-line bg-panel px-4 py-3 font-mono text-[11px] text-muted">
          Se cargaron {fmt(all.length)} de los {fmt(total)} videos del canal (los más recientes).
        </p>
      )}

      <div className={`${card} p-4`}>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <label className="flex min-w-[200px] flex-1 items-center gap-2 rounded-xl border border-panel-line bg-bg px-3 py-2">
            <Search size={14} className="text-muted" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por título…"
              className="w-full bg-transparent font-mono text-xs text-paper outline-none placeholder:text-muted" />
          </label>
          <SortChips sort={sort} setSort={setSort} extra={[['recent', 'Más recientes', Clock]]} />
        </div>
        {list.length === 0
          ? <p className="text-sm text-muted">Ningún video coincide con la búsqueda.</p>
          : <ul className="space-y-2">{list.map((v, i) => <VideoRow key={v.video_id} v={v} i={i} />)}</ul>}
      </div>
    </div>
  )
}

export default function YouTubeEstadisticas() {
  const [days, setDays] = useState(30)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [notes, setNotes] = useState([])
  const [error, setError] = useState('')
  const [allFor, setAllFor] = useState(null)

  const load = useCallback(async () => {
    try {
      setData(await getYoutubeAnalytics(days))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [days])

  useEffect(() => { load() }, [load])

  async function refresh() {
    setRefreshing(true)
    setNotes([])
    try {
      const r = await refreshYoutubeAnalytics()
      setNotes(r.results.filter((x) => x.error).map((x) => `${x.channel}: ${x.error}`))
      await load()
    } catch (e) {
      setError(e.message)
    } finally {
      setRefreshing(false)
    }
  }

  function openAll(id) {
    setAllFor(id)
    window.scrollTo({ top: 0 })
  }

  const allCh = allFor ? data?.channels.find((c) => c.channel_id === allFor) : null
  if (allCh) return <AllVideos ch={allCh} onBack={() => setAllFor(null)} />

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-1.5">
          {RANGES.map((d) => (
            <button key={d} onClick={() => setDays(d)}
              className={`rounded-full border px-3.5 py-1.5 font-mono text-[11px] uppercase ${days === d ? 'border-aqua text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
              {d} días
            </button>
          ))}
        </div>
        <button onClick={refresh} disabled={refreshing} className={btnGhost}>
          {refreshing ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />} Actualizar desde YouTube
        </button>
      </div>

      {error && (
        <div className="mb-4 flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" /><p>{error}</p>
        </div>
      )}
      {notes.length > 0 && (
        <div className="mb-4 space-y-1 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          {notes.map((n) => <p key={n}>{n}</p>)}
        </div>
      )}

      {loading ? (
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando estadísticas…</p>
      ) : !data?.channels.length ? (
        <p className="text-sm text-muted">Conecta un canal de YouTube en la pestaña Subir videos para ver sus estadísticas.</p>
      ) : (
        <>
          {data.channels.every((c) => !c.series.length && !c.videos.length) && (
            <p className="mb-5 rounded-xl border border-panel-line bg-panel px-4 py-3 text-sm text-muted">
              Todavía no hay datos guardados. Toca <b>Actualizar desde YouTube</b>: cada vez que lo haces se guarda una foto del día, y con los días se arma la curva de crecimiento. Además se guarda sola una vez al día mientras el publicador esté abierto.
            </p>
          )}
          {data.channels.map((c) => <ChannelBlock key={c.channel_id} ch={c} onViewAll={openAll} />)}
          <p className="font-mono text-[10px] leading-relaxed text-muted">
            Incluye videos privados y no listados porque eres el dueño del canal. YouTube puede redondear el número de suscriptores. «Ganadas en el periodo» compara con la primera foto guardada dentro del rango elegido.
          </p>
        </>
      )}
    </div>
  )
}
