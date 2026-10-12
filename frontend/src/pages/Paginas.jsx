import { useCallback, useEffect, useState } from 'react'
import { ThumbsUp, CirclePlay as Youtube, Music2, Link2, Unlink, RefreshCw, Check } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { getPaginas, enlazarPagina, loginRedParaPagina } from '../api.js'

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-panel-line px-3 py-1.5 font-grot text-xs font-bold hover:border-aqua hover:text-aqua disabled:opacity-50'
const btnMain = 'inline-flex items-center gap-1.5 rounded-lg bg-aqua px-3 py-1.5 font-grot text-xs font-bold text-black hover:opacity-90 disabled:opacity-50'

function Red({ red, label, Icon, cuenta, sugerido, libres, clave, busy, onConectar, onEnlazar }) {
  const [elegida, setElegida] = useState('')
  const reconectar = cuenta?.necesita_reconectar
  return (
    <div className="rounded-xl border border-panel-line bg-black/20 p-4">
      <div className="mb-3 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-muted"><Icon size={13} /> {label}</div>
      {cuenta ? (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            {cuenta.avatar ? <img src={cuenta.avatar} alt="" className="h-9 w-9 rounded-full object-cover" /> : <div className="h-9 w-9 rounded-full bg-panel-line" />}
            <div className="min-w-0">
              <div className="truncate font-grot text-sm font-bold">{cuenta.nombre}</div>
              <div className="text-xs text-muted">
                {sugerido ? 'Mismo nombre que la página: confirma el enlace.' : reconectar ? 'Hay que reconectarla.' : 'Conectada y enlazada.'}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {sugerido && <button className={btnMain} disabled={busy} onClick={() => onEnlazar(red, clave, cuenta.id)}><Check size={12} /> Confirmar enlace</button>}
            <button className={btn} disabled={busy} onClick={() => onConectar(red, clave)}><RefreshCw size={12} /> {reconectar ? 'Reconectar' : 'Cambiar cuenta'}</button>
            {!sugerido && <button className={btn} disabled={busy} onClick={() => onEnlazar(red, clave, null)}><Unlink size={12} /> Desenlazar</button>}
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-xs text-muted">Sin cuenta enlazada a esta página.</p>
          <button className={btnMain} disabled={busy} onClick={() => onConectar(red, clave)}><Link2 size={12} /> Conectar {label}</button>
          {libres.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <select value={elegida} onChange={(e) => setElegida(e.target.value)} className="rounded-lg border border-panel-line bg-[#141418] px-2 py-1.5 text-xs">
                <option value="">o elige una ya conectada…</option>
                {libres.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
              </select>
              <button className={btn} disabled={busy || !elegida} onClick={() => onEnlazar(red, clave, elegida)}>Enlazar</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function Paginas() {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try { setData(await getPaginas()) } catch (e) { setMsg({ type: 'error', text: e.message }) }
  }, [])
  useEffect(() => { load() }, [load])

  async function conectar(red, clave) {
    setBusy(true); setMsg(null)
    try { window.location.href = await loginRedParaPagina(red, clave) } catch (e) { setMsg({ type: 'error', text: e.message }); setBusy(false) }
  }
  async function enlazar(red, clave, id) {
    setBusy(true); setMsg(null)
    try { await enlazarPagina(clave, red, id); setMsg({ type: 'ok', text: id ? 'Enlace guardado.' : 'Cuenta desenlazada.' }); await load() }
    catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }

  const norm = (c, k) => (c ? { id: c.id ?? c.open_id, nombre: c.nombre, avatar: c.avatar, necesita_reconectar: c.necesita_reconectar } : null)

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · Páginas"
        title="Páginas"
        description="Cada página de Facebook (la que tiene token) es la principal. A su lado van su YouTube y su TikTok: al conectar desde aquí, la cuenta queda enlazada a esa misma página."
      />
      {msg && <div className={`mb-4 rounded-xl border px-4 py-2.5 text-sm ${msg.type === 'ok' ? 'border-emerald-500/40 text-emerald-300' : 'border-red-500/40 text-red-300'}`}>{msg.text}</div>}
      {!data && !msg && <p className="text-sm text-muted">Cargando…</p>}
      <div className="space-y-4">
        {data?.pages.map((p) => (
          <section key={p.page_id} className="rounded-2xl border border-panel-line bg-[#141418] p-5">
            <div className="mb-4 flex items-center gap-3">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-400/40 px-3 py-1 font-mono text-[10px] uppercase tracking-wider text-blue-300"><ThumbsUp size={12} /> Facebook</span>
              <h2 className="font-grot text-lg font-bold">{p.nombre}</h2>
              <span className="text-xs text-emerald-300">token activo</span>
            </div>
            {!p.clave && <p className="mb-3 text-xs text-amber-300">Esta página todavía no está en el registro; se creará sola en un minuto. Recarga después.</p>}
            <div className="grid gap-3 md:grid-cols-2">
              <Red red="youtube" label="YouTube" Icon={Youtube} clave={p.clave} busy={busy || !p.clave}
                cuenta={norm(p.youtube.canal)} sugerido={p.youtube.sugerido} libres={data.libres.youtube} onConectar={conectar} onEnlazar={enlazar} />
              <Red red="tiktok" label="TikTok" Icon={Music2} clave={p.clave} busy={busy || !p.clave}
                cuenta={norm(p.tiktok.cuenta)} sugerido={p.tiktok.sugerido} libres={data.libres.tiktok.map((c) => ({ id: c.open_id, nombre: c.nombre }))} onConectar={conectar} onEnlazar={enlazar} />
            </div>
          </section>
        ))}
        {data && data.pages.length === 0 && <p className="text-sm text-muted">No hay páginas de Facebook con token. Agrega PAGE_n_NAME / ID / TOKEN en Variables de Railway.</p>}
      </div>
    </div>
  )
}
