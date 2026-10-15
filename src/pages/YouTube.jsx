import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Plus, Trash2, Send, LoaderCircle, CircleCheck, CircleAlert, History, RefreshCw, X, UserRound,
  Bot, User, Eraser, Film, FolderOpen, Save, ExternalLink, CirclePlay as Youtube,
} from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { MOSTRAR_GEMAS_VIEJAS } from '../config.js'
import YouTubeEstadisticas from './YouTubeEstadisticas.jsx'
import {
  getYoutubeStatus, getYoutubeHistory, deleteYoutubeHistory, removeYoutubeChannel, setYoutubeFolder,
  pickYoutubeFolder, loginYoutubeChrome, getYoutubeLoginUrl, uploadYoutube, getYoutubeJob,
  getYoutubeChatHistory, clearYoutubeChat, chatYoutubeGema,
} from '../api.js'

const wait = (ms) => new Promise((r) => setTimeout(r, ms))
const card = 'rounded-2xl border border-panel-line bg-panel'
const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-amber px-4 py-2.5 font-grot text-sm font-bold text-[#1A1500] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'
const field = 'w-full border border-panel-line bg-bg px-3 py-2 text-sm outline-none focus:border-aqua'
const PRIV = { private: 'Privado', unlisted: 'No listado', public: 'Público' }
const kid = (p) => `${p.channel_id}:${p.file_name}`

const GREETING = {
  role: 'assistant',
  text: 'Hola, soy Gema. Aquí solo subo videos a YouTube: veo tus canales conectados. Dime qué subir y a qué canal, y te armo el envío con título y descripción. Nada se sube hasta que confirmes con el botón.',
}

function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

// Sube un video y avisa del avance hasta que termina.
async function sendUpload(item, onUpdate) {
  onUpdate({ state: 'enviando', progress: 0, message: 'Preparando...' })
  try {
    const { job_id: jobId } = await uploadYoutube(item)
    for (;;) {
      await wait(2000)
      const j = await getYoutubeJob(jobId)
      const state = j.status === 'listo' ? 'listo' : j.status === 'error' ? 'error' : 'enviando'
      onUpdate({ state, progress: j.progress || 0, message: j.message, url: j.url })
      if (state !== 'enviando') return state
    }
  } catch (e) {
    onUpdate({ state: 'error', message: e.message })
    return 'error'
  }
}

function Stat({ label, value, hint, tone = 'text-paper' }) {
  return (
    <div className={`${card} px-4 py-3.5`}>
      <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-muted">{label}</p>
      <p className={`mt-1.5 font-grot text-3xl font-bold leading-none ${tone}`}>{value}</p>
      {hint && <p className="mt-1.5 truncate font-mono text-[10px] text-muted/80">{hint}</p>}
    </div>
  )
}

function StateBadge({ q }) {
  if (!q) return null
  if (q.state === 'enviando') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-aqua/15 px-2 py-0.5 font-mono text-[9px] uppercase text-aqua">
        <LoaderCircle size={10} className="animate-spin" /> {q.progress ? `${q.progress}%` : 'subiendo'}
      </span>
    )
  }
  if (q.state === 'listo') return <span className="rounded-full bg-ok/15 px-2 py-0.5 font-mono text-[9px] uppercase text-ok">subido</span>
  if (q.state === 'error') return <span className="rounded-full bg-rec/15 px-2 py-0.5 font-mono text-[9px] uppercase text-rec">error</span>
  return <span className="rounded-full bg-panel-line/40 px-2 py-0.5 font-mono text-[9px] uppercase text-muted">en cola</span>
}

function PlanCard({ plan: initial, onDone }) {
  const [plan, setPlan] = useState(initial)
  const [queue, setQueue] = useState({})
  const [busy, setBusy] = useState(false)
  const [finished, setFinished] = useState(false)
  const locked = busy || finished
  const channels = [...new Set(plan.map((p) => p.canal))]

  const edit = (key, patch) => setPlan((cur) => cur.map((p) => (kid(p) === key ? { ...p, ...patch } : p)))

  async function confirm() {
    setBusy(true)
    setQueue(Object.fromEntries(plan.map((p) => [kid(p), { state: 'espera' }])))
    for (const item of plan) {
      await sendUpload(item, (patch) => setQueue((cur) => ({ ...cur, [kid(item)]: patch })))
    }
    setBusy(false)
    setFinished(true)
    onDone()
  }

  const okCount = Object.values(queue).filter((q) => q.state === 'listo').length

  return (
    <div className="mt-2 rounded-xl border border-panel-line bg-bg p-4">
      <p className="mb-3 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-aqua">
        <Youtube size={13} /> Subida propuesta ({plan.length}) → {channels.join(' + ')}
      </p>
      {plan.map((item) => {
        const key = kid(item)
        const st = queue[key]
        return (
          <div key={key} className="border-t border-panel-line/60 py-3 first:border-t-0">
            <div className="flex items-start justify-between gap-2">
              <p className="min-w-0 truncate font-mono text-xs"><Film size={11} className="mr-1 inline" />{item.file_name}</p>
              <StateBadge q={st} />
            </div>
            <input value={item.title} disabled={locked} maxLength={100} onChange={(e) => edit(key, { title: e.target.value })}
              className={`${field} mt-2 font-bold`} aria-label="Título" />
            <textarea value={item.description} disabled={locked} rows={3} onChange={(e) => edit(key, { description: e.target.value })}
              className={`${field} mt-2 resize-y`} aria-label="Descripción" />
            <div className="mt-2 flex items-center gap-2">
              <label className="font-mono text-[10px] uppercase text-muted">Visibilidad</label>
              <select value={item.privacy} disabled={locked} onChange={(e) => edit(key, { privacy: e.target.value })}
                className="border border-panel-line bg-bg px-2 py-1 text-xs outline-none">
                {Object.entries(PRIV).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
            {st?.state === 'enviando' && (
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-panel-line"><div className="h-full bg-rec transition-all" style={{ width: `${st.progress || 4}%` }} /></div>
            )}
            {st?.message && (st.state === 'error' || st.state === 'listo') && (
              <p className={`mt-1.5 font-mono text-[10px] ${st.state === 'error' ? 'text-rec' : 'text-ok'}`}>
                {st.message}{' '}
                {st.url && <a href={st.url} target="_blank" rel="noreferrer" className="underline">Abrir <ExternalLink size={9} className="inline" /></a>}
              </p>
            )}
          </div>
        )
      })}
      {!locked && (
        <button onClick={confirm} className={`${btnPrimary} mt-3 w-full`}>
          <Send size={15} /> Confirmar y subir {plan.length > 1 ? `${plan.length} videos` : 'video'} a YouTube
        </button>
      )}
      {busy && <p className="mt-3 flex items-center gap-2 font-mono text-[11px] text-aqua"><LoaderCircle size={13} className="animate-spin" /> Subiendo uno por uno, no cierres la pantalla…</p>}
      {finished && <p className="mt-3 font-mono text-[11px] text-muted">{okCount} de {plan.length} se subieron a YouTube.</p>}
    </div>
  )
}

function ChannelCard({ ch, onChanged, onError }) {
  async function quit() {
    if (!window.confirm(`¿Quitar el canal ${ch.title}?`)) return
    try { await removeYoutubeChannel(ch.channel_id); onChanged() } catch (e) { onError(e.message) }
  }

  return (
    <div className="rounded-xl border border-panel-line bg-bg px-3 py-3">
      <div className="flex items-center gap-3">
        {ch.thumbnail
          ? <img src={ch.thumbnail} alt="" className="h-9 w-9 rounded-full object-cover" />
          : <span className="flex h-9 w-9 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={16} /></span>}
        <span className="min-w-0 flex-1">
          <span className="block truncate font-grot text-sm font-bold leading-none">{ch.title}</span>
          <span className={`mt-1 block font-mono text-[10px] ${ch.reconnect_needed ? 'text-rec' : 'text-muted'}`}>
            {ch.reconnect_needed ? 'reconectar' : 'conectado'}
          </span>
        </span>
        <button onClick={quit} className="text-muted hover:text-rec" aria-label={`Quitar ${ch.title}`}><Trash2 size={14} /></button>
      </div>
    </div>
  )
}

export default function YouTube() {
  const [status, setStatus] = useState(null)
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [messages, setMessages] = useState([GREETING])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [fallbackUrl, setFallbackUrl] = useState('')
  const [tab, setTab] = useState('subir')
  const chatRef = useRef(null)
  const alive = useRef(true)

  useEffect(() => () => { alive.current = false }, [])

  const load = useCallback(async () => {
    try {
      const [s, h] = await Promise.all([getYoutubeStatus(), getYoutubeHistory()])
      if (!alive.current) return
      setStatus(s)
      setHistory(h.items || [])
      setError('')
    } catch (e) {
      if (alive.current) setError(e.message)
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    getYoutubeChatHistory()
      .then((r) => {
        if (alive.current && r.items?.length) {
          setMessages(r.items.map((m) => ({ role: m.role === 'model' ? 'assistant' : 'user', text: m.content })))
        }
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    const el = chatRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, busy])

  const channels = status?.channels || []
  const pendingTotal = channels.reduce((n, c) => n + (c.pending || 0), 0)
  const uploaded = history.filter((h) => h.status === 'listo').length
  const suggestions = [
    pendingTotal ? `¿Qué hay pendiente en las carpetas?` : '¿Qué canales tengo conectados?',
    channels[0] ? `Sube los pendientes de ${channels[0].title}` : 'Sube un video a YouTube',
  ]

  async function send(text) {
    const message = (text ?? input).trim()
    if (!message || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text: message }])
    setBusy(true)
    try {
      const resp = await chatYoutubeGema(message)
      setMessages((m) => [...m, { role: 'assistant', text: resp.reply, plan: resp.plan }])
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `Error: ${e.message}`, isError: true }])
    } finally {
      setBusy(false)
    }
  }

  async function newTopic() {
    if (busy) return
    await clearYoutubeChat().catch(() => {})
    setMessages([GREETING])
  }

  async function connect() {
    try {
      await loginYoutubeChrome()
      setFallbackUrl('')
    } catch (e) { setError(e.message) }
  }

  async function connectHere() {
    try { window.location.href = await getYoutubeLoginUrl() } catch (e) { setError(e.message) }
  }

  async function dropHistory(id) {
    await deleteYoutubeHistory(id).catch((e) => setError(e.message))
    setHistory((cur) => cur.filter((h) => h.id !== id))
  }

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · YouTube"
        title="YouTube"
        description={MOSTRAR_GEMAS_VIEJAS ? "Sube videos y consulta las estadísticas de tus canales. Conecta solo los canales que quieras, asigna una carpeta de videos a cada uno y pídele a Gema qué subir: tú revisas título, descripción y visibilidad, y confirmas." : "Consulta las estadísticas de tus canales. Conecta solo los canales que quieras y asigna una carpeta de videos a cada uno. Para subir videos, pídeselo a Gema en la pantalla de inicio: tú revisas y confirmas."}
        action={
          <div className="flex gap-2">
            <button onClick={load} className={btnGhost}><RefreshCw size={14} /> Actualizar</button>
            <button onClick={connect} className={btnPrimary}><Plus size={15} /> Conectar canal</button>
          </div>
        }
      />

      {error && (
        <div className="mb-4 flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" />
          <p className="flex-1">{error}</p>
          <button onClick={() => setError('')} aria-label="Cerrar"><X size={14} /></button>
        </div>
      )}

      {status && !status.configured && (
        <div className="mb-4 border border-amber/50 bg-amber/10 px-4 py-3 font-mono text-xs text-amber">
          Faltan claves de YouTube en el .env (YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REDIRECT_URI).
        </div>
      )}

      <div className="mb-5 flex flex-wrap gap-1.5">
        {[['subir', 'Subir videos'], ['estadisticas', 'Estadísticas']].map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)}
            className={`rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${tab === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'estadisticas' ? (
        <YouTubeEstadisticas />
      ) : loading ? (
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando YouTube...</p>
      ) : (
        <>
          <section className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Canales" value={channels.length} hint={channels[0]?.title || 'ninguno conectado'} tone="text-aqua" />
            <Stat label="Sin subir" value={pendingTotal} hint="en las carpetas de los canales" tone="text-amber" />
            <Stat label="Cuota de hoy" value={`${status?.uploads_today ?? 0}/${status?.uploads_limit ?? 100}`} hint="subidas (se reinicia a medianoche del Pacífico)" />
            <Stat label="Subidos" value={uploaded} hint="historial reciente" tone="text-ok" />
          </section>

          <div className={`mb-5 ${MOSTRAR_GEMAS_VIEJAS ? 'lg:grid lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start lg:gap-5' : ''}`}>
            {MOSTRAR_GEMAS_VIEJAS && (
            <div className={`${card} mb-5 overflow-hidden lg:mb-0`}>
              <div className="flex items-center justify-between border-b border-panel-line bg-bg/50 px-4 py-3">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl border border-aqua/50 bg-aqua/10 text-aqua"><Bot size={15} /></span>
                  <div>
                    <p className="font-chat text-sm font-bold">Gema · YouTube</p>
                    <p className="font-mono text-[9px] uppercase tracking-wider text-muted">Solo subida de videos</p>
                  </div>
                </div>
                <button onClick={newTopic} disabled={busy} className="flex items-center gap-1.5 border border-panel-line bg-bg px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-muted hover:border-aqua hover:text-aqua">
                  <Eraser size={12} /> Nuevo tema
                </button>
              </div>
              <div ref={chatRef} className="max-h-[56vh] min-h-[380px] overflow-y-auto p-4 lg:max-h-[calc(100vh-380px)] lg:min-h-[440px]">
                {messages.map((m, i) => (
                  <div key={i} className={`mb-3 flex gap-2.5 last:mb-0 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
                    <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full border ${m.role === 'user' ? 'border-blue-strong/60 bg-blue-strong/15 text-blue-strong' : 'border-aqua/60 bg-aqua/15 text-aqua'}`}>
                      {m.role === 'user' ? <User size={14} /> : <Bot size={14} />}
                    </div>
                    <div className={`flex min-w-0 max-w-[88%] flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                      <div className={`whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 font-chat text-[14.5px] leading-snug ${
                        m.role === 'user' ? 'rounded-tr-md bg-blue-strong text-paper' : m.isError ? 'rounded-tl-md border border-[#E8A0A0] text-[#E8A0A0]' : 'rounded-tl-md border border-panel-line bg-bg'
                      }`}>{m.text}</div>
                      {m.plan && <div className="w-full"><PlanCard plan={m.plan} onDone={load} /></div>}
                    </div>
                  </div>
                ))}
                {busy && <p className="mt-3 flex items-center gap-2 font-mono text-[11px] text-muted"><LoaderCircle size={13} className="animate-spin" /> Gema está pensando…</p>}
              </div>
              <div className="border-t border-panel-line p-3">
                {messages.length <= 1 && (
                  <div className="mb-2 flex flex-wrap gap-1.5">
                    {suggestions.map((s) => (
                      <button key={s} onClick={() => send(s)} className="rounded-full border border-panel-line px-3 py-1 font-mono text-[10px] text-muted hover:border-aqua hover:text-aqua">{s}</button>
                    ))}
                  </div>
                )}
                <div className="flex gap-2">
                  <input value={input} onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
                    placeholder="Ej: sube los 3 videos de la carpeta a mi canal"
                    className="min-w-0 flex-1 border border-panel-line bg-bg px-3.5 py-2.5 text-sm outline-none" />
                  <button onClick={() => send()} disabled={busy || !input.trim()} className={btnPrimary} aria-label="Enviar mensaje"><Send size={15} /></button>
                </div>
              </div>
            </div>
            )}

            <aside className="space-y-5">
              <section className={`${card} p-4`}>
                <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><Youtube size={15} className="text-aqua" /> Canales</h3>
                {!channels.length ? (
                  <p className="text-sm text-muted">Aún no hay canales. Pulsa «Conectar canal», inicia sesión y elige el canal que quieras usar. Repite para cada canal.</p>
                ) : (
                  <div className="space-y-2.5">
                    {channels.map((c) => <ChannelCard key={c.channel_id} ch={c} onChanged={load} onError={setError} />)}
                  </div>
                )}
                {status?.allowed?.length > 0 && (
                  <p className="mt-3 font-mono text-[10px] leading-relaxed text-muted">Solo se aceptan estos canales: {status.allowed.join(' · ')}</p>
                )}
                <button onClick={connectHere} className="mt-3 font-mono text-[10px] text-muted underline hover:text-aqua">
                  Conectar en esta ventana en vez de abrir Chrome
                </button>
                {fallbackUrl && <p className="mt-1 break-all font-mono text-[10px] text-muted">{fallbackUrl}</p>}
              </section>

              <section className={`${card} p-4`}>
                <h3 className="mb-2 flex items-center gap-2 font-grot text-base font-bold"><CircleCheck size={15} className="text-aqua" /> Ten en cuenta</h3>
                <ul className="space-y-1.5 font-mono text-[10px] leading-relaxed text-muted">
                  <li>YouTube deja unas {status?.uploads_limit ?? 100} subidas al día para todo el proyecto.</li>
                  <li>La visibilidad que elijas es la que se aplica. Para programar a una hora, usa Publicar o Super Gema.</li>
                  <li>Los videos de la carpeta de F: no se mueven: el estado queda anotado en su JSON del registro.</li>
                </ul>
              </section>

              <section className={`${card} p-4`}>
                <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><History size={15} className="text-aqua" /> Historial</h3>
                {!history.length ? (
                  <p className="text-sm text-muted">Todavía no se ha subido nada.</p>
                ) : (
                  <ul className="space-y-2">
                    {history.slice(0, 12).map((h) => (
                      <li key={h.id} className="rounded-xl border border-panel-line bg-bg px-3 py-2">
                        <div className="flex items-start justify-between gap-2">
                          <p className="min-w-0 truncate font-grot text-sm font-bold">{h.title || h.file_name}</p>
                          <button onClick={() => dropHistory(h.id)} className="shrink-0 text-muted hover:text-rec" aria-label="Quitar del historial"><X size={13} /></button>
                        </div>
                        <p className="font-mono text-[10px] text-muted">{h.channel_title} · {fmtDate(h.created_at)}</p>
                        <p className={`mt-1 font-mono text-[10px] ${h.status === 'listo' ? 'text-ok' : h.status === 'error' ? 'text-rec' : 'text-aqua'}`}>
                          {h.status === 'listo' ? `Subido (${PRIV[h.privacy] || h.privacy})` : h.status === 'error' ? 'Error' : 'Subiendo…'}
                          {h.url && <> · <a href={h.url} target="_blank" rel="noreferrer" className="underline">abrir</a></>}
                        </p>
                        {h.status === 'error' && h.message && <p className="mt-1 break-words font-mono text-[10px] text-rec">{h.message}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </aside>
          </div>
        </>
      )}
    </div>
  )
}
