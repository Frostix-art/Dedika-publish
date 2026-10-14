import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertCircle } from 'lucide-react'
import { getGlobalOverview, thumbUrl } from '../api.js'
import PageHeader from '../PageHeader.jsx'
import { NET, NETS, NetBadge, Delta, Spark, Controls, fmt, fmtDay } from './GlobalBits.jsx'

function Metric({ label, children, note }) {
  return (
    <div className="min-w-0">
      <p className="font-mono text-[9px] uppercase tracking-wider text-muted">{label}</p>
      <div className="mt-0.5 font-grot text-xl font-bold leading-tight">{children}</div>
      {note && <p className="mt-0.5 font-mono text-[9px] text-muted/80">{note}</p>}
    </div>
  )
}

function NetTotals({ net, t, days }) {
  const m = NET[net]
  const empty = !t.pages_with_data
  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-4" style={{ borderTopColor: m.color, borderTopWidth: 2 }}>
      <div className="mb-3 flex items-center justify-between">
        <NetBadge net={net} />
        <span className="font-mono text-[9px] text-muted">{t.last_day ? `al ${fmtDay(t.last_day)}` : 'sin datos'}</span>
      </div>
      {empty ? (
        <p className="font-mono text-xs text-muted">Todavía no hay datos guardados. Pulsa «Actualizar las 3 redes».</p>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Metric label={net === 'youtube' ? 'Suscriptores' : 'Seguidores'}>{fmt(t.followers)} <Delta value={t.followers_gain} /></Metric>
          <Metric label={`Vistas · ${days} d`} note={net === 'facebook' ? 'vistas de la página (Meta)' : 'ganadas en el periodo'}>{fmt(t.views_period)}</Metric>
          <Metric label="Vistas totales" note={net === 'facebook' ? 'alcance de sus videos' : 'de los videos guardados'}>{fmt(t.views_total)}</Metric>
          <Metric label="Interacciones" note="likes + comentarios + compartidos">{fmt(t.interactions_total)}</Metric>
        </div>
      )}
    </section>
  )
}

function NetCell({ net, n }) {
  const m = NET[net]
  if (n.status === 'sin_cuenta') return <div className="rounded-xl border border-dashed border-panel-line p-3 font-mono text-[11px] text-muted">Sin cuenta conectada</div>
  if (n.status === 'pendiente') return <div className="rounded-xl border border-dashed border-panel-line p-3 font-mono text-[11px] text-muted">Cuenta pendiente</div>
  return (
    <div className="rounded-xl border border-panel-line bg-bg/50 p-3">
      <div className="mb-2 flex items-center justify-between"><NetBadge net={net} small /><Spark points={n.series} color={m.color} /></div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-2">
        <Metric label={net === 'youtube' ? 'Suscriptores' : 'Seguidores'}>{fmt(n.followers)}</Metric>
        <Metric label="Cambio"><Delta value={n.followers_gain} /></Metric>
        <Metric label="Vistas periodo">{fmt(n.views_period)}</Metric>
        <Metric label="Vistas totales">{fmt(n.views_total)}</Metric>
        <Metric label="Interacciones">{fmt(n.interactions_total)}</Metric>
        <Metric label="Videos">{fmt(n.videos)}</Metric>
      </div>
      {net === 'youtube' && !n.videos && <p className="mt-2 font-mono text-[10px] text-muted">Canal conectado, todavía sin videos.</p>}
    </div>
  )
}

function Thumb({ v }) {
  const src = v.thumb ? (v.thumb_fb ? thumbUrl(v.thumb) : v.thumb) : null
  return src
    ? <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-14 w-14 shrink-0 border border-panel-line object-cover" />
    : <div className="h-14 w-14 shrink-0 border border-panel-line bg-bg" />
}

function TopVideos({ videos, pages }) {
  const [net, setNet] = useState('all')
  const [page, setPage] = useState('all')
  const [all, setAll] = useState(false)
  const list = useMemo(() => videos
    .filter((v) => (net === 'all' || v.network === net) && (page === 'all' || v.clave === page))
    .sort((a, b) => (b.views || 0) - (a.views || 0)), [videos, net, page])
  const shown = all ? list : list.slice(0, 10)
  const chip = (active) => `border px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors ${active ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:border-amber hover:text-amber'}`

  return (
    <section className="rounded-2xl border border-panel-line bg-panel/60 p-5">
      <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-aqua">Mejores videos · las 3 redes</h3>
      <p className="mt-1 text-xs text-muted">Ordenados por vistas. En Facebook la cifra es el alcance/reproducciones que reporta Meta, así que compáralos con cuidado.</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <button onClick={() => setNet('all')} className={chip(net === 'all')}>Todas</button>
        {NETS.map((n) => <button key={n} onClick={() => setNet(n)} className={chip(net === n)}>{NET[n].label}</button>)}
        <span className="mx-1 w-px bg-panel-line" />
        <button onClick={() => setPage('all')} className={chip(page === 'all')}>Todas las páginas</button>
        {pages.map((p) => <button key={p.clave} onClick={() => setPage(p.clave)} className={chip(page === p.clave)}>{p.nombre}</button>)}
      </div>
      <div className="mt-4 divide-y divide-panel-line/60">
        {shown.map((v, i) => (
          <a key={`${v.network}-${i}-${v.title}`} href={v.url || undefined} target="_blank" rel="noreferrer"
            className="flex items-center gap-3 py-2.5 transition-colors hover:bg-bg/40">
            <span className="w-5 shrink-0 text-center font-mono text-[11px] text-muted">{i + 1}</span>
            <Thumb v={v} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm text-paper">{v.title}</p>
              <p className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted">
                <NetBadge net={v.network} small /> {v.page} · {fmtDay(v.published_at)}
              </p>
            </div>
            <div className="shrink-0 text-right">
              <p className="font-grot text-lg font-bold leading-none">{fmt(v.views)}</p>
              <p className="font-mono text-[9px] uppercase text-muted">vistas</p>
              <p className="mt-1 font-mono text-[10px] text-muted">{fmt(v.interactions)} interacc.</p>
            </div>
          </a>
        ))}
        {shown.length === 0 && <p className="py-6 text-center font-mono text-xs text-muted">No hay videos con estos filtros todavía.</p>}
      </div>
      {list.length > 10 && (
        <button onClick={() => setAll((a) => !a)} className="mt-3 w-full border border-panel-line py-2 font-mono text-[10px] uppercase tracking-wider text-muted transition-colors hover:border-amber hover:text-amber">
          {all ? 'Ver solo los 10 mejores' : `Ver todos (${list.length})`}
        </button>
      )}
    </section>
  )
}

export default function AnalisisGlobal() {
  const [days, setDays] = useState(30)
  const [state, setState] = useState({ loading: true, error: null, data: null })

  const load = useCallback(() => {
    getGlobalOverview(days)
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((e) => setState({ loading: false, error: e.message, data: null }))
  }, [days])
  useEffect(() => { load() }, [load])

  const { loading, error, data } = state
  const last = data ? NETS.map((n) => data.totals[n].last_day).filter(Boolean).sort().pop() : null

  return (
    <div>
      <PageHeader eyebrow="Global · las 3 redes" title="Análisis"
        description="Facebook, YouTube y TikTok de tus tres páginas en un solo lugar. Cada red mide distinto, por eso las cifras se muestran lado a lado y no se suman entre redes." />
      <Controls days={days} setDays={setDays} onRefreshed={load} lastUpdated={last} />
      {loading && <p className="font-mono text-xs text-muted">Cargando…</p>}
      {error && <p className="flex items-center gap-2 font-mono text-xs text-[#E8A0A0]"><AlertCircle size={14} /> {error}</p>}
      {data && (
        <div className="space-y-5">
          <div className="grid gap-4 lg:grid-cols-3">
            {NETS.map((n) => <NetTotals key={n} net={n} t={data.totals[n]} days={days} />)}
          </div>

          <section className="rounded-2xl border border-panel-line bg-panel/60 p-5">
            <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-aqua">Por página</h3>
            <div className="mt-4 space-y-6">
              {data.pages.map((p) => (
                <div key={p.clave}>
                  <p className="mb-2 font-grot text-lg font-bold tracking-tight">{p.nombre}</p>
                  <div className="grid gap-3 lg:grid-cols-3">
                    {NETS.map((n) => <NetCell key={n} net={n} n={p.networks[n]} />)}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <TopVideos videos={data.videos} pages={data.pages} />
          <p className="font-mono text-[10px] text-muted">{data.note} El crecimiento y las vistas del periodo salen de las fotos diarias que guarda cada red: con pocos días de historia las curvas son cortas.</p>
        </div>
      )}
    </div>
  )
}
