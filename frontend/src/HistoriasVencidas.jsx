import { useCallback, useEffect, useState } from 'react'
import { AlarmClock, AlertTriangle, CircleCheck, LoaderCircle, Send, X } from 'lucide-react'
import { discardOverdueStories, getOverdueStories, publishOverdueStories } from './api.js'

// Aviso global: historias que estaban programadas pero no salieron a su hora
// porque la app estaba cerrada. Facebook no deja programar historias, las sube
// esta app; si se pasaron de la tolerancia, el servidor NO las publica solo y
// aquí se ofrece "Publicar ahora".

function formatWhen(iso) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso || ''
  return d.toLocaleString('es-MX', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
}

function formatLate(min) {
  if (min == null) return ''
  if (min < 60) return `hace ${min} min`
  const h = Math.floor(min / 60)
  const m = min % 60
  if (h < 24) return m ? `hace ${h} h ${m} min` : `hace ${h} h`
  const d = Math.floor(h / 24)
  return `hace ${d} ${d === 1 ? 'día' : 'días'}`
}

const BOX = 'mb-5 flex items-start gap-3 border px-4 py-3 font-mono text-xs'
const BTN = 'inline-flex items-center gap-1.5 rounded-lg bg-amber px-3 py-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#1A1500] transition-opacity hover:opacity-90 disabled:opacity-50'

const BTN_GHOST = 'inline-flex items-center gap-1.5 rounded-lg border border-panel-line px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-muted transition-colors hover:border-amber/60 hover:text-paper disabled:opacity-50'
const BTN_DANGER = 'inline-flex items-center gap-1.5 rounded-lg bg-[#E8A0A0] px-3 py-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#2A1515] transition-opacity hover:opacity-90 disabled:opacity-50'

export default function HistoriasVencidas() {
  const [data, setData] = useState(null)
  const [closed, setClosed] = useState(false)
  const [doneSeen, setDoneSeen] = useState('')
  const [starting, setStarting] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState('')

  const refresh = useCallback(
    () =>
      getOverdueStories()
        .then((d) => {
          const fin = d.job?.finished_at ? new Date(d.job.finished_at).getTime() : 0
          setData({ ...d, recent: fin > 0 && Date.now() - fin < 10 * 60 * 1000 })
        })
        .catch(() => {
          // El servidor puede estar ocupado: se reintenta en el siguiente ciclo.
        }),
    [],
  )

  const running = Boolean(data?.job?.running)

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    const t = setInterval(refresh, running ? 3000 : 60000)
    return () => clearInterval(t)
  }, [refresh, running])

  async function publicarAhora() {
    setError('')
    setStarting(true)
    try {
      await publishOverdueStories()
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setStarting(false)
    }
  }

  async function descartar() {
    setError('')
    setStarting(true)
    try {
      await discardOverdueStories()
      setConfirming(false)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setStarting(false)
    }
  }

  if (!data) return null
  const { items, job, grace_minutes: grace, delay_seconds: delay } = data
  const results = job.results || []

  // 1) Publicando en segundo plano.
  if (job.running) {
    const pct = job.total ? Math.round((job.done / job.total) * 100) : 0
    return (
      <div className={`${BOX} border-amber/60 bg-amber/10 text-paper`}>
        <LoaderCircle size={15} className="mt-0.5 shrink-0 animate-spin text-amber" />
        <div className="flex-1">
          <p className="mb-1 uppercase tracking-wider text-amber">Publicando historias… {job.done} de {job.total}</p>
          <p className="text-muted">
            Salen una tras otra, con una pausa de {delay} s entre cada una para no saturar a Facebook.
            Puedes seguir usando la app, pero no la cierres hasta que termine.
          </p>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded bg-panel">
            <div className="h-full bg-amber transition-all" style={{ width: `${pct}%` }} />
          </div>
        </div>
      </div>
    )
  }

  // 2) Resultado del último lote (hasta que se acepte o pasen 10 min).
  if (job.finished_at && data.recent && job.finished_at !== doneSeen && results.length > 0) {
    const okN = results.filter((r) => r.ok).length
    const bad = results.filter((r) => !r.ok)
    const allOk = bad.length === 0
    return (
      <div className={`${BOX} ${allOk ? 'border-ok/60 bg-ok/10' : 'border-[#E8A0A0] bg-[#2A1515]'} text-paper`}>
        {allOk
          ? <CircleCheck size={15} className="mt-0.5 shrink-0 text-ok" />
          : <AlertTriangle size={15} className="mt-0.5 shrink-0 text-[#E8A0A0]" />}
        <div className="flex-1">
          <p className="mb-1 uppercase tracking-wider">
            {allOk ? 'Listo' : 'Terminó con problemas'}: se publicaron {okN} de {results.length} historias
          </p>
          {bad.map((r) => (
            <p key={r.id} className="text-[#E8A0A0]">{r.file_name || `Historia ${r.id}`} — {r.message}</p>
          ))}
          {!allOk && <p className="mt-1 text-muted">Las que fallaron quedaron como «fallidas» en la Biblioteca para reintentarlas desde ahí.</p>}
        </div>
        <button onClick={() => setDoneSeen(job.finished_at)} className="shrink-0 hover:text-amber" aria-label="Aceptar">
          <X size={14} />
        </button>
      </div>
    )
  }

  // 3) Aviso principal: hay historias vencidas.
  if (!items.length || closed) return null
  const shown = items.slice(0, 6)
  const n = items.length
  return (
    <div className={`${BOX} border-amber/60 bg-amber/10 text-paper`}>
      <AlarmClock size={15} className="mt-0.5 shrink-0 text-amber" />
      <div className="flex-1">
        <p className="mb-1 uppercase tracking-wider text-amber">
          {n === 1 ? '1 historia programada no se publicó' : `${n} historias programadas no se publicaron`} porque la app estaba cerrada a su hora
        </p>
        <ul className="mb-2 space-y-0.5">
          {shown.map((it) => (
            <li key={it.id} className="text-muted">
              <span className="text-paper">{it.page_name}</span> · {it.file_name} · era para {formatWhen(it.scheduled_at)} ({formatLate(it.minutes_late)})
            </li>
          ))}
          {n > shown.length && <li className="text-muted">…y {n - shown.length} más</li>}
        </ul>
        <p className="mb-3 text-muted">
          No se publican solas porque ya pasaron más de {grace} min de su hora. Al pulsar el botón salen una tras otra, con {delay} s entre cada una.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={publicarAhora} disabled={starting} className={BTN}>
            {starting && !confirming ? <LoaderCircle size={12} className="animate-spin" /> : <Send size={12} />}
            Publicar ahora{n > 1 ? ` (${n})` : ''}
          </button>
          {confirming ? (
            <>
              <span className="text-muted">¿Descartar {n === 1 ? 'esta historia' : `estas ${n}`} sin publicar?</span>
              <button onClick={descartar} disabled={starting} className={BTN_DANGER}>Sí, descartar</button>
              <button onClick={() => setConfirming(false)} disabled={starting} className={BTN_GHOST}>No</button>
            </>
          ) : (
            <button onClick={() => setConfirming(true)} disabled={starting} className={BTN_GHOST}>Descartar</button>
          )}
        </div>
        <p className="mt-2 text-muted/80">
          Descartar no publica nada: los clips del banco siguen disponibles y los demás videos vuelven a «pendientes» en la Biblioteca.
        </p>
        {error && <p className="mt-2 text-[#E8A0A0]">{error}</p>}
      </div>
      <button onClick={() => setClosed(true)} className="shrink-0 hover:text-amber" aria-label="Cerrar aviso">
        <X size={14} />
      </button>
    </div>
  )
}
