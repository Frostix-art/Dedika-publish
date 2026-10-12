import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  RefreshCw, LoaderCircle, CircleAlert, Eye, Heart, MessageCircle, Share2, Users, Film, ExternalLink, UserRound,
} from 'lucide-react'
import { getTiktokAnalytics, refreshTiktokAnalytics } from '../api.js'

const card = 'rounded-2xl border border-panel-line bg-panel'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'

const nf = new Intl.NumberFormat('es-MX')
const fmt = (n) => (n == null ? '—' : nf.format(n))
const RANGES = [7, 30, 90]
const SORTS = [
  ['view_count', 'Vistas', Eye],
  ['like_count', 'Me gusta', Heart],
  ['comment_count', 'Comentarios', MessageCircle],
  ['share_count', 'Compartidos', Share2],
]

function fmtDay(d) {
  if (!d) return ''
  const [y, m, dd] = d.split('-')
  return `${dd}/${m}/${y.slice(2)}`
}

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

function Metric({ label, value, delta, icon: Icon, series, color }) {
  return (
    <div className={`${card} px-4 py-3.5`}>
      <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted"><Icon size={11} /> {label}</p>
      <p className="mt-1.5 font-grot text-3xl font-bold leading-none">{fmt(value)}</p>
      <p className={`mt-1.5 font-mono text-[10px] ${delta > 0 ? 'text-ok' : delta < 0 ? 'text-rec' : 'text-muted'}`}>
        {delta == null ? 'sin comparar todavía' : `${delta > 0 ? '+' : ''}${fmt(delta)} en el periodo`}
      </p>
      <div className="mt-2"><Spark values={series} color={color} /></div>
    </div>
  )
}

function AccountBlock({ acc }) {
  const [sort, setSort] = useState('view_count')
  const series = acc.series || []
  const first = series[0]
  const last = series[series.length - 1]
  const delta = (k) => (first && last && series.length > 1 && first[k] != null && last[k] != null ? last[k] - first[k] : null)
  const videos = useMemo(() => [...(acc.videos || [])].sort((a, b) => (b[sort] || 0) - (a[sort] || 0)), [acc.videos, sort])
  const totals = useMemo(() => (acc.videos || []).reduce((t, v) => ({
    views: t.views + (v.view_count || 0), likes: t.likes + (v.like_count || 0),
    comments: t.comments + (v.comment_count || 0), shares: t.shares + (v.share_count || 0),
  }), { views: 0, likes: 0, comments: 0, shares: 0 }), [acc.videos])
  const engagement = totals.views ? ((totals.likes + totals.comments + totals.shares) / totals.views) * 100 : null
  const noPerm = !acc.has_stats_scope || !acc.has_video_scope

  return (
    <section className="mb-8">
      <div className="mb-3 flex items-center gap-3">
        {acc.avatar_url
          ? <img src={acc.avatar_url} alt="" className="h-10 w-10 rounded-full object-cover" />
          : <span className="flex h-10 w-10 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={18} /></span>}
        <div>
          <h2 className="font-grot text-xl font-bold leading-tight">{acc.display_name}</h2>
          <p className="font-mono text-[10px] text-muted">
            {last ? `Último dato: ${fmtDay(last.day)}` : 'Sin datos todavía'}{acc.videos_day ? ` · videos al ${fmtDay(acc.videos_day)}` : ''}
          </p>
        </div>
      </div>

      {noPerm && (
        <div className="mb-3 flex items-start gap-3 rounded-xl border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" />
          <p>Esta cuenta no dio los permisos de estadísticas. Quítala en la pestaña Publicar y vuelve a conectarla.</p>
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Metric label="Seguidores" value={last?.follower_count} delta={delta('follower_count')} icon={Users} series={series.map((s) => s.follower_count)} color="#2DD4BF" />
        <Metric label="Me gusta totales" value={last?.likes_count} delta={delta('likes_count')} icon={Heart} series={series.map((s) => s.likes_count)} color="#FE2C55" />
        <Metric label="Videos" value={last?.video_count} delta={delta('video_count')} icon={Film} series={series.map((s) => s.video_count)} color="#F5B301" />
        <div className={`${card} px-4 py-3.5`}>
          <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted"><Eye size={11} /> Interacción</p>
          <p className="mt-1.5 font-grot text-3xl font-bold leading-none">{engagement == null ? '—' : `${engagement.toFixed(1)}%`}</p>
          <p className="mt-1.5 font-mono text-[10px] text-muted">(likes + comentarios + compartidos) / vistas</p>
          <p className="mt-2 font-mono text-[10px] text-muted">{fmt(totals.views)} vistas · {fmt(totals.likes)} likes en {acc.videos.length} video(s)</p>
        </div>
      </div>

      <div className={`${card} p-4`}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-grot text-base font-bold">Videos públicos</h3>
          <div className="flex flex-wrap gap-1.5">
            {SORTS.map(([k, label, Icon]) => (
              <button key={k} onClick={() => setSort(k)}
                className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 font-mono text-[10px] uppercase ${sort === k ? 'border-aqua text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
                <Icon size={11} /> {label}
              </button>
            ))}
          </div>
        </div>
        {videos.length === 0 ? (
          <p className="text-sm text-muted">
            TikTok no devolvió videos. Esta API solo ve videos <b>públicos</b>: los publicados con visibilidad "solo yo" en sandbox no aparecen aquí.
          </p>
        ) : (
          <ul className="space-y-2">
            {videos.map((v, i) => (
              <li key={v.video_id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3 py-2.5">
                <span className="w-5 text-center font-mono text-[11px] text-muted">{i + 1}</span>
                {v.cover_url ? <img src={v.cover_url} alt="" className="h-14 w-10 shrink-0 rounded-md object-cover" /> : <span className="h-14 w-10 shrink-0 rounded-md bg-panel-line/40" />}
                <div className="min-w-0 flex-1">
                  <p className="truncate font-grot text-sm font-bold">{v.title || '(sin texto)'}</p>
                  <p className="font-mono text-[10px] text-muted">
                    {v.create_time ? new Date(v.create_time * 1000).toLocaleDateString('es-MX', { day: '2-digit', month: 'short', year: 'numeric' }) : ''}
                    {v.duration ? ` · ${v.duration}s` : ''}
                  </p>
                  <p className="mt-1 flex flex-wrap gap-x-3 font-mono text-[11px]">
                    <span className="inline-flex items-center gap-1"><Eye size={11} /> {fmt(v.view_count)}</span>
                    <span className="inline-flex items-center gap-1"><Heart size={11} /> {fmt(v.like_count)}</span>
                    <span className="inline-flex items-center gap-1"><MessageCircle size={11} /> {fmt(v.comment_count)}</span>
                    <span className="inline-flex items-center gap-1"><Share2 size={11} /> {fmt(v.share_count)}</span>
                  </p>
                </div>
                {v.share_url && (
                  <a href={v.share_url} target="_blank" rel="noreferrer" className="text-muted hover:text-aqua" aria-label="Abrir en TikTok"><ExternalLink size={14} /></a>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

export default function TikTokAnalisis() {
  const [days, setDays] = useState(30)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [notes, setNotes] = useState([])
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      setData(await getTiktokAnalytics(days))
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
      const r = await refreshTiktokAnalytics()
      setNotes(r.results.filter((x) => x.error).map((x) => `${x.account}: ${x.error}`))
      await load()
    } catch (e) {
      setError(e.message)
    } finally {
      setRefreshing(false)
    }
  }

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
          {refreshing ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />} Actualizar desde TikTok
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
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando análisis…</p>
      ) : !data?.accounts.length ? (
        <p className="text-sm text-muted">Conecta una cuenta de TikTok en la pestaña Publicar para ver su análisis.</p>
      ) : (
        <>
          {data.accounts.every((a) => !a.series.length && !a.videos.length) && (
            <p className="mb-5 rounded-xl border border-panel-line bg-panel px-4 py-3 text-sm text-muted">
              Todavía no hay datos guardados. Toca <b>Actualizar desde TikTok</b>: cada vez que lo haces se guarda una foto del día, y con los días se arma la curva de crecimiento. Además se guarda sola una vez al día mientras el publicador esté abierto.
            </p>
          )}
          {data.accounts.map((a) => <AccountBlock key={a.open_id} acc={a} />)}
        </>
      )}
    </div>
  )
}
