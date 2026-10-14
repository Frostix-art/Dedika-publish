import { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Send, Bot, User, Eraser, CalendarClock, CheckCircle2, XCircle, Loader2, Clock3, Hand, ExternalLink, ThumbsUp, Music2, CirclePlay as Youtube } from 'lucide-react'
import { chatSuperGema, getSuperHistory, clearSuperChat, applySuperPlan, applySuperCancel, getSuperJob, superTiktokDone } from '../api.js'
import { GeminiLogo } from '../GeminiLogo.jsx'

const GREETING = {
  role: 'assistant',
  text: 'Hola, soy Super Gema. Veo tus tres páginas y sus tres redes a la vez. Conozco el plan de actualización (TikTok 1 al día; Facebook y YouTube 2 al día) y redacto yo los textos de cada publicación. Puedo decirte qué falta publicar y dónde, y armar un plan para Facebook y YouTube (a la vez o una por una). TikTok es manual por ahora: te lo recuerdo y tú me avisas cuando lo subas. No publico nada yo sola: siempre te muestro el plan para que lo confirmes.',
}

const SUGGESTIONS = [
  '¿Qué falta publicar y dónde?',
  '¿Qué hago hoy?',
  '¿Qué toca mañana según el plan?',
  'Sube un video de Así Se Hace a Facebook y YouTube',
]

const RED = {
  facebook: { label: 'Facebook', icon: ThumbsUp },
  youtube: { label: 'YouTube', icon: Youtube },
  tiktok: { label: 'TikTok (manual)', icon: Music2 },
}

function fmt(dtStr) {
  if (!dtStr) return '—'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString()
}

function StepState({ step, onTiktokDone, tiktokDone }) {
  if (step.red === 'tiktok') {
    if (tiktokDone) return <span className="inline-flex items-center gap-1 font-mono text-[10px] text-ok"><CheckCircle2 size={12} /> Anotado en TikTok</span>
    return (
      <button onClick={onTiktokDone}
        className="inline-flex items-center gap-1 border border-panel-line px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-muted hover:border-amber hover:text-amber transition-colors">
        <Hand size={11} /> Ya lo subí
      </button>
    )
  }
  if (step.state === 'listo') return <span className="inline-flex items-center gap-1 font-mono text-[10px] text-ok"><CheckCircle2 size={12} /> Listo</span>
  if (step.state === 'error') return <span className="inline-flex items-center gap-1 font-mono text-[10px] text-[#E8A0A0]"><XCircle size={12} /> Error</span>
  if (step.state === 'enviando') return <span className="inline-flex items-center gap-1 font-mono text-[10px] text-amber"><Loader2 size={12} className="animate-spin motion-reduce:animate-none" /> {step.progress ? `${step.progress}%` : 'Enviando'}</span>
  return <span className="inline-flex items-center gap-1 font-mono text-[10px] text-muted"><Clock3 size={12} /> En espera</span>
}

export function CancelCard({ items, cancelId }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  async function confirm() {
    setBusy(true)
    setError('')
    try {
      setResult(await applySuperCancel(cancelId))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const resFor = (it) => (result?.resultados || []).find((r) => r.archivo === it.archivo && r.red === it.red && r.pagina === it.pagina)

  return (
    <div className="bg-bg border border-panel-line p-4 mt-2 w-full">
      <p className="font-mono text-[11px] uppercase tracking-wider text-[#E8A0A0] mb-3 flex items-center gap-1.5">
        <XCircle size={13} /> Cancelar programados ({items.length})
      </p>
      {items.map((it) => {
        const meta = RED[it.red]
        const Icon = meta.icon
        const r = resFor(it)
        return (
          <div key={`${it.red}|${it.clave}|${it.archivo}|${it.cuando}`} className="py-2 border-t border-panel-line/60 first:border-t-0 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-mono text-xs text-paper break-all">{it.archivo}</p>
              <p className="font-mono text-[11px] text-amber">{it.pagina}</p>
              <p className="font-mono text-[11px] text-muted flex items-center gap-1.5"><Icon size={12} className="text-amber" /> {meta.label} · {fmt(it.cuando)}</p>
              {r && !r.ok && <p className="font-mono text-[10px] text-[#E8A0A0] mt-1">{r.message}</p>}
            </div>
            {r && (
              <div className="shrink-0">
                {r.ok
                  ? <span className="inline-flex items-center gap-1 font-mono text-[10px] text-ok"><CheckCircle2 size={12} /> Cancelado</span>
                  : <span className="inline-flex items-center gap-1 font-mono text-[10px] text-[#E8A0A0]"><XCircle size={12} /> No se pudo</span>}
              </div>
            )}
          </div>
        )
      })}
      {!result && (
        <>
          <p className="font-mono text-[11px] text-muted mt-3">Los videos vuelven a pendiente. Lo programado dentro de Facebook se borra allá primero.</p>
          <button onClick={confirm} disabled={busy}
            className="mt-3 inline-flex items-center gap-1.5 border border-[#E8A0A0] px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider text-[#E8A0A0] hover:bg-[#E8A0A0]/10 disabled:opacity-50 transition-colors">
            {busy ? <Loader2 size={12} className="animate-spin motion-reduce:animate-none" /> : <XCircle size={12} />} Confirmar cancelación
          </button>
        </>
      )}
      {result && (
        <p className="font-mono text-[11px] text-muted mt-3">
          {result.cancelados} cancelado{result.cancelados === 1 ? '' : 's'}{result.fallidos ? ` · ${result.fallidos} no se pudo` : ''}.
        </p>
      )}
      {error && <p className="font-mono text-[11px] text-[#E8A0A0] mt-2">{error}</p>}
    </div>
  )
}

export function PlanCard({ plan, planId }) {
  const [busy, setBusy] = useState(false)
  const [started, setStarted] = useState(false)
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const [ttDone, setTtDone] = useState({})
  const timer = useRef(null)

  useEffect(() => () => window.clearInterval(timer.current), [])

  const hasNow = plan.some((p) => p.facebook?.mode === 'now')
  const hasYt = plan.some((p) => p.youtube)
  const hasPublicYt = plan.some((p) => p.youtube?.privacidad === 'public')

  async function confirm() {
    setBusy(true)
    setError('')
    try {
      const resp = await applySuperPlan(planId)
      setStarted(true)
      const poll = async () => {
        try {
          const j = await getSuperJob(resp.job_id)
          setJob(j)
          if (j.done) window.clearInterval(timer.current)
        } catch (err) {
          setError(err.message)
          window.clearInterval(timer.current)
        }
      }
      await poll()
      timer.current = window.setInterval(poll, 2000)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function tiktokDone(step) {
    try {
      await superTiktokDone(step.clave, step.archivo)
      setTtDone((d) => ({ ...d, [`${step.clave}|${step.archivo}`]: true }))
    } catch (err) {
      setError(err.message)
    }
  }

  const stepsFor = (i) => (job?.steps || []).filter((s) => s.item === i)

  return (
    <div className="bg-bg border border-panel-line p-4 mt-2 w-full">
      <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-3 flex items-center gap-1.5">
        <CalendarClock size={13} /> Plan propuesto ({plan.length} video{plan.length === 1 ? '' : 's'})
      </p>
      {plan.map((item, i) => (
        <div key={`${item.clave}|${item.archivo}`} className="py-2 border-t border-panel-line/60 first:border-t-0">
          <p className="font-mono text-xs text-paper break-all">{item.archivo}</p>
          <p className="font-mono text-[11px] text-amber">Página: {item.pagina}</p>
          {item.redes.map((red) => {
            const meta = RED[red]
            const Icon = meta.icon
            const step = stepsFor(i).find((s) => s.red === red)
            return (
              <div key={red} className="mt-1.5 flex items-start justify-between gap-3 border border-panel-line/60 px-2.5 py-2">
                <div className="min-w-0">
                  <p className="font-mono text-[11px] text-paper flex items-center gap-1.5"><Icon size={12} className="text-amber" /> {meta.label}</p>
                  {red === 'facebook' && item.facebook && (
                    <p className="font-mono text-[11px] text-muted">
                      {item.facebook.mode === 'now' ? 'Ahora mismo (publicación real)' : fmt(item.facebook.scheduled_at)}
                      {item.facebook.description ? ` · ${item.facebook.description}` : ''}
                    </p>
                  )}
                  {red === 'youtube' && item.youtube && (
                    <>
                      <p className="font-mono text-[11px] text-muted">Canal «{item.youtube.canal}» · {item.youtube.privacidad} · {item.youtube.scheduled_at ? `se sube sola ${fmt(item.youtube.scheduled_at)}` : 'se sube al confirmar'}</p>
                      <p className="text-[13px] text-paper mt-0.5">{item.youtube.titulo}</p>
                      {item.youtube.description && <p className="text-[12px] text-muted mt-0.5 line-clamp-3 whitespace-pre-wrap">{item.youtube.description}</p>}
                    </>
                  )}
                  {red === 'tiktok' && <p className="font-mono text-[11px] text-muted">Súbelo tú a TikTok; esta app no lo publica todavía.</p>}
                  {step?.message && step.red !== 'tiktok' && (
                    <p className={`font-mono text-[10px] mt-1 ${step.state === 'error' ? 'text-[#E8A0A0]' : 'text-muted'}`}>{step.message}</p>
                  )}
                  {step?.url && (
                    <a href={step.url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 font-mono text-[10px] text-aqua hover:underline">
                      <ExternalLink size={10} /> Abrir en YouTube
                    </a>
                  )}
                </div>
                {step && (
                  <div className="shrink-0">
                    <StepState step={step} tiktokDone={!!ttDone[`${step.clave}|${step.archivo}`]} onTiktokDone={() => tiktokDone(step)} />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      ))}

      {!started && hasNow && (
        <p className="font-mono text-[11px] text-[#E8A0A0] mt-3">⚠ Parte de esto publica de inmediato en Facebook al confirmar — no se puede deshacer.</p>
      )}
      {!started && hasYt && (
        <p className="font-mono text-[11px] text-muted mt-2">
          Los videos de YouTube con fecha se suben ahora (gastan la cuota de hoy) y YouTube los publica solo a esa hora, aunque la app esté cerrada.
        </p>
      )}
      {error && <p className="font-mono text-[11px] text-[#E8A0A0] mt-2">{error}</p>}
      {!started && (
        <button onClick={confirm} disabled={busy}
          className="w-full mt-3 bg-amber disabled:bg-amber-dim text-[#1A1500] font-mono text-xs uppercase tracking-wider py-2.5 hover:enabled:bg-[#F0B25A] transition-colors">
          {busy ? 'Iniciando…' : hasNow ? 'Confirmar (incluye publicación inmediata)' : 'Confirmar y ejecutar el plan'}
        </button>
      )}
      {started && job && (
        <p className="font-mono text-[11px] text-muted mt-3">
          {job.done ? 'Plan terminado. Revisa cada red arriba.' : 'Ejecutando… puedes seguir en esta pantalla; Facebook va con una pausa entre videos.'}
        </p>
      )}
    </div>
  )
}

export default function SuperGema() {
  const [messages, setMessages] = useState([GREETING])
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const chatRef = useRef(null)

  useEffect(() => {
    getSuperHistory()
      .then((resp) => {
        const rows = resp.items || []
        if (rows.length > 0) setMessages(rows.map((r) => ({ role: r.role === 'model' ? 'assistant' : 'user', text: r.content })))
      })
      .catch(() => {})
      .finally(() => setLoadingHistory(false))
  }, [])

  useEffect(() => {
    const el = chatRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  async function newTopic() {
    if (busy) return
    try { await clearSuperChat() } catch { /* si falla igual limpiamos la vista */ }
    setMessages([GREETING])
  }

  async function send(text) {
    const message = (text ?? input).trim()
    if (!message || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text: message }])
    setBusy(true)
    try {
      const resp = await chatSuperGema(message)
      setMessages((m) => [...m, { role: 'assistant', text: resp.reply, plan: resp.plan, planId: resp.plan_id, cancel: resp.cancel, cancelId: resp.cancel_id }])
    } catch (err) {
      setMessages((m) => [...m, { role: 'assistant', text: `Error: ${err.message}`, isError: true }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <section className="mb-5 overflow-hidden border border-amber/25 bg-[radial-gradient(ellipse_at_top_left,_rgba(34,211,238,0.12),transparent_43%),linear-gradient(135deg,#1F1E24,#17161A)] px-5 py-5 lg:flex lg:items-end lg:justify-between lg:px-6">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-[#8ab4f8]/30 bg-[#1e1f20] px-3 py-1 font-mono text-[10px] uppercase tracking-wider text-[#8ab4f8]">
            <GeminiLogo size={14} glow={true} title="Google Gemini" /> Super Gema · Facebook + YouTube · TikTok manual
          </div>
          <h2 className="font-grot text-3xl font-bold leading-none tracking-tight lg:text-4xl">Todas tus redes, un solo lugar</h2>
          <p className="mt-2 max-w-2xl font-chat text-sm leading-relaxed text-muted">Super Gema lee el registro de F:\ETER PUBLISARE: sabe qué video salió en qué red y cuál falta. Te propone el plan y publica solo cuando confirmas.</p>
        </div>
        <div className="mt-4 flex items-center gap-3 lg:mt-0">
          <div className="hidden border-l border-panel-line pl-4 font-mono text-[10px] text-muted sm:block">
            {loadingHistory ? 'Cargando historial…' : 'Historial guardado automáticamente'}
          </div>
          <button onClick={newTopic} disabled={busy}
            className="flex shrink-0 items-center gap-1.5 border border-panel-line bg-bg px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-muted transition-colors hover:border-amber hover:text-amber">
            <Eraser size={12} /> Nuevo tema
          </button>
        </div>
      </section>

      <div className="overflow-hidden rounded-2xl border border-panel-line bg-panel shadow-[0_18px_45px_rgba(0,0,0,0.14)]">
        <div className="flex items-center justify-between border-b border-panel-line bg-bg/50 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#8ab4f8]/30 bg-[#1e1f20] text-aqua shadow-[0_0_12px_rgba(66,133,244,0.18)]">
              <GeminiLogo size={18} glow={true} title="Google Gemini" />
            </span>
            <div>
              <p className="font-chat text-sm font-bold text-paper flex items-center gap-2">
                Super Gema
                <span className="rounded-full bg-[#1e1f20] px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-[#8ab4f8] border border-[#8ab4f8]/30">
                  Gemini
                </span>
              </p>
              <p className="font-mono text-[9px] uppercase tracking-wider text-muted">Planificación y publicación global</p>
            </div>
          </div>
          <span className="font-mono text-[10px] text-ok flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-ok shadow-[0_0_0_3px_rgba(129,201,149,0.2)]" />
            En línea
          </span>
        </div>
        <div ref={chatRef} className="max-h-[52vh] min-h-[390px] overflow-y-auto p-4 lg:max-h-[calc(100vh-350px)] lg:min-h-[480px]">
          {messages.map((m, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
              className={`flex gap-2.5 mb-3 last:mb-0 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
              <div className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center border ${
                m.role === 'user' ? 'border-blue-strong/60 bg-blue-strong/15 text-blue-strong' : 'border-[#8ab4f8]/40 bg-[#1e1f20] text-aqua'
              }`}>
                {m.role === 'user' ? <User size={14} /> : <GeminiLogo size={16} decorative={true} glow={true} />}
              </div>
              <div className={`min-w-0 max-w-[88%] flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                <div className={`font-chat text-[14.5px] leading-snug whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 shadow-sm ${
                  m.role === 'user'
                    ? 'bg-blue-strong text-paper rounded-tr-md'
                    : m.isError
                      ? 'bg-rec/10 border border-rec/40 text-[#E8A0A0] rounded-tl-md'
                      : 'bg-aqua text-aqua-ink rounded-tl-md'
                }`}>
                  {m.text}
                </div>
                {m.plan && m.plan.length > 0 && m.planId && <PlanCard plan={m.plan} planId={m.planId} />}
                {m.cancel && m.cancel.length > 0 && m.cancelId && <CancelCard items={m.cancel} cancelId={m.cancelId} />}
              </div>
            </motion.div>
          ))}
          {busy && (
            <div className="flex items-center gap-2 pl-11">
              <span className="flex gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-aqua animate-bounce [animation-delay:-0.3s]" />
                <span className="w-1.5 h-1.5 rounded-full bg-aqua animate-bounce [animation-delay:-0.15s]" />
                <span className="w-1.5 h-1.5 rounded-full bg-aqua animate-bounce" />
              </span>
              <p className="font-chat text-sm text-muted">Super Gema está pensando…</p>
            </div>
          )}
        </div>
      </div>

      <div className="mt-3 flex gap-1.5 flex-wrap">
        {SUGGESTIONS.map((s) => (
          <button key={s} onClick={() => send(s)}
            className="font-chat text-[12px] font-semibold rounded-full border border-panel-line bg-panel px-3 py-1.5 text-muted hover:text-amber hover:border-amber transition-colors">
            {s}
          </button>
        ))}
      </div>

      <div className="mt-2 flex gap-2 items-center rounded-2xl border border-panel-line bg-panel py-1.5 pl-4 pr-1.5 transition-colors focus-within:border-amber focus-within:shadow-[0_0_0_3px_rgba(232,163,61,0.10)]">
        <input
          className="flex-1 min-w-0 bg-transparent text-paper font-chat text-[14.5px] focus:outline-none placeholder:text-muted/60"
          placeholder="Dile a Super Gema qué quieres publicar y en qué redes..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && send()}
        />
        <button onClick={() => send()} disabled={busy}
          className="shrink-0 w-8 h-8 rounded-full flex items-center justify-center bg-amber disabled:bg-amber-dim text-[#1A1500] hover:enabled:bg-[#F0B25A] transition-colors">
          <Send size={15} />
        </button>
      </div>
    </div>
  )
}
