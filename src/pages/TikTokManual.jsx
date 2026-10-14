import { useCallback, useEffect, useState } from 'react'
import { Music2, Check, Undo2, RefreshCw, CheckCircle2, Clock, AlertCircle } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { getTiktokManual, marcarTiktokManual, syncTiktokManual } from '../api.js'

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-panel-line px-3 py-1.5 font-grot text-xs font-bold hover:border-aqua hover:text-aqua disabled:opacity-50'
const btnMain = 'inline-flex items-center gap-1.5 rounded-lg bg-aqua px-3 py-1.5 font-grot text-xs font-bold text-black hover:opacity-90 disabled:opacity-50'

const LISTO = new Set(['publicado', 'manual'])
const RED = { facebook: 'Facebook', youtube: 'YouTube' }

function Chip({ red, info }) {
  const e = info?.estado || 'pendiente'
  const color = LISTO.has(e) ? 'text-ok' : e === 'programado' ? 'text-aqua' : e === 'fallido' ? 'text-[#E8A0A0]' : 'text-muted'
  const texto = e === 'sin_cuenta' ? 'sin cuenta' : e
  return (
    <span className={`inline-flex items-center gap-1 rounded-md border border-panel-line px-2 py-0.5 font-mono text-[10px] ${color}`}>
      {LISTO.has(e) ? <CheckCircle2 size={10} /> : <Clock size={10} />} {RED[red]}: {texto}
    </span>
  )
}

function Fila({ v, hecho, busy, onMarcar }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-panel-line bg-black/20 px-4 py-3">
      <div className="min-w-0 flex-1">
        <div className="truncate font-grot text-sm font-bold">{v.titulo}</div>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          <Chip red="facebook" info={v.facebook} />
          <Chip red="youtube" info={v.youtube} />
        </div>
      </div>
      {hecho ? (
        <button className={btn} disabled={busy} onClick={() => onMarcar(v, 'pendiente')}><Undo2 size={12} /> Deshacer</button>
      ) : (
        <button className={btnMain} disabled={busy} onClick={() => onMarcar(v, 'publicado')}><Check size={12} /> Marcar publicado</button>
      )}
    </div>
  )
}

export default function TikTokManual() {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try { setData(await getTiktokManual()) } catch (e) { setMsg({ type: 'error', text: e.message }) }
  }, [])
  useEffect(() => { load() }, [load])

  async function marcar(v, estado) {
    setBusy(true); setMsg(null)
    try {
      const r = await marcarTiktokManual(v.clave, v.id, estado)
      setMsg({ type: 'ok', text: estado === 'publicado'
        ? (r.movido_a_publicados ? 'Marcado. Ya salió en las 3 redes: pasó a YA PUBLICADOS.' : 'Marcado como publicado en TikTok.')
        : 'Vuelve a pendiente.' })
      await load()
    } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }
  async function releer() {
    setBusy(true); setMsg(null)
    try {
      const r = await syncTiktokManual()
      setMsg({ type: 'ok', text: r.nuevos ? `${r.nuevos} video(s) nuevo(s) encontrado(s).` : 'No hay videos nuevos en las carpetas.' })
      await load()
    } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }

  const paginas = data?.paginas || []
  const conTiktok = paginas.filter((p) => p.tiktok_activa)
  const sinTiktok = paginas.filter((p) => !p.tiktok_activa)

  return (
    <div>
      <PageHeader eyebrow="TikTok · manual" title="TikTok manual"
        description="TikTok aún no permite publicar por API. Aquí ves los videos de la carpeta de cada página que faltan en TikTok: súbelos tú y márcalos como publicados. Al quedar en las 3 redes, el video pasa a YA PUBLICADOS." />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <button className={btn} disabled={busy} onClick={releer}><RefreshCw size={12} /> Releer carpetas</button>
        {data && <span className="font-mono text-xs text-muted">{data.total_pendientes} pendiente(s) en total</span>}
      </div>
      {msg && (
        <p className={`mb-4 flex items-center gap-2 font-mono text-xs ${msg.type === 'error' ? 'text-[#E8A0A0]' : 'text-ok'}`}>
          {msg.type === 'error' && <AlertCircle size={14} />} {msg.text}
        </p>
      )}
      {!data && !msg && <p className="font-mono text-xs text-muted">Cargando…</p>}
      <div className="space-y-5">
        {conTiktok.map((p) => (
          <section key={p.clave} className="rounded-2xl border border-panel-line bg-panel/60 p-5">
            <div className="mb-3 flex items-center gap-3">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-panel-line px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-muted"><Music2 size={12} /> TikTok</span>
              <h2 className="font-grot text-base font-bold">{p.nombre}</h2>
              <span className="font-mono text-[11px] text-muted">{p.pendientes.length} pendiente(s)</span>
            </div>
            {p.pendientes.length === 0
              ? <p className="text-xs text-muted">No hay videos pendientes en la carpeta de esta página.</p>
              : <div className="space-y-2">{p.pendientes.map((v) => <Fila key={v.id} v={v} busy={busy} onMarcar={marcar} />)}</div>}
            {p.subidos.length > 0 && (
              <details className="mt-4">
                <summary className="cursor-pointer font-mono text-[11px] text-muted hover:text-aqua">
                  Ya marcados en TikTok, esperando cerrar en las otras redes ({p.subidos.length})
                </summary>
                <div className="mt-2 space-y-2">{p.subidos.map((v) => <Fila key={v.id} v={v} hecho busy={busy} onMarcar={marcar} />)}</div>
              </details>
            )}
          </section>
        ))}
        {data && conTiktok.length === 0 && <p className="text-xs text-muted">Ninguna página tiene una cuenta de TikTok enlazada. Conéctala en Páginas.</p>}
        {sinTiktok.length > 0 && (
          <p className="font-mono text-[11px] text-muted">Sin TikTok enlazado (no se muestran): {sinTiktok.map((p) => p.nombre).join(', ')}.</p>
        )}
      </div>
    </div>
  )
}
