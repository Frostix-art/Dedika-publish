import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Plus, Trash2, Copy, Check, Send, LoaderCircle, CircleCheck, CircleAlert, Smartphone,
  History, RefreshCw, X, KeyRound, Link2, UserRound, ShieldCheck, Bot, User, Eraser, Film,
} from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import TikTokAnalisis from './TikTokAnalisis.jsx'
import TikTokPublicar from './TikTokPublicar.jsx'
import {
  getTiktokStatus, getTiktokLibrary, getTiktokHistory, deleteTiktokHistory, removeTiktokAccount,
  startTiktokLogin, uploadTiktokDraft, getTiktokJob, getTiktokChatHistory, clearTiktokChat, chatTiktokGema,
  getTiktokPending,
} from '../api.js'

const wait = (ms) => new Promise((r) => setTimeout(r, ms))
// Gema queda oculta mientras se pasa la auditoría de TikTok. Cambia a true para volver a mostrarla.
const SHOW_GEMA = false
const kid = (p) => p.media_id ?? `f:${p.folder_file}`

const card = 'rounded-2xl border border-panel-line bg-panel'
const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-amber px-4 py-2.5 font-grot text-sm font-bold text-[#1A1500] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'

const GREETING = {
  role: 'assistant',
  text: 'Hola, soy Gema. Aquí solo publico en TikTok: conozco tus cuentas conectadas, las páginas de tu biblioteca y tu carpeta de pendientes. Dime qué videos quieres publicar y en qué cuenta, y te armo el envío. Nada sale hasta que confirmes con el botón.',
}

function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

// Publica un video directo en TikTok y avisa del avance hasta que termina.
async function sendDraft(item, onUpdate) {
  onUpdate({ state: 'enviando', progress: 0, message: 'Preparando...' })
  try {
    const { job_id: jobId } = await uploadTiktokDraft(item.open_id, item.media_id, item.description || '', item.folder_file || '')
    for (;;) {
      await wait(1500)
      const j = await getTiktokJob(jobId)
      const state = j.status === 'listo' ? 'listo' : j.status === 'error' ? 'error' : 'enviando'
      onUpdate({ state, progress: j.progress || 0, message: j.message })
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

function Check4({ ok, icon: Icon, title, detail }) {
  return (
    <li className="flex items-start gap-3 rounded-xl border border-panel-line bg-bg px-3.5 py-3">
      <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${ok ? 'bg-ok/15 text-ok' : 'bg-rec/15 text-rec'}`}>
        <Icon size={14} />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-2 font-grot text-sm font-bold leading-tight">
          {title}
          {ok ? <CircleCheck size={13} className="text-ok" /> : <CircleAlert size={13} className="text-rec" />}
        </p>
        <p className="mt-1 break-words font-mono text-[10px] leading-relaxed text-muted">{detail}</p>
      </div>
    </li>
  )
}

function StateBadge({ q }) {
  if (!q) return null
  if (q.state === 'enviando') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-aqua/15 px-2 py-0.5 font-mono text-[9px] uppercase text-aqua">
        <LoaderCircle size={10} className="animate-spin" /> {q.progress ? `${q.progress}%` : 'enviando'}
      </span>
    )
  }
  if (q.state === 'listo') {
    return <span className="inline-flex items-center gap-1 rounded-full bg-ok/15 px-2 py-0.5 font-mono text-[9px] uppercase text-ok"><Check size={10} /> publicado</span>
  }
  if (q.state === 'error') {
    return <span className="inline-flex items-center gap-1 rounded-full bg-rec/15 px-2 py-0.5 font-mono text-[9px] uppercase text-rec"><X size={10} /> error</span>
  }
  return <span className="rounded-full bg-panel-line/40 px-2 py-0.5 font-mono text-[9px] uppercase text-muted">en cola</span>
}

function PlanCard({ plan, onDone }) {
  const [queue, setQueue] = useState({})
  const [busy, setBusy] = useState(false)
  const [finished, setFinished] = useState(false)
  const [copied, setCopied] = useState(null)
  const accounts = [...new Set(plan.map((p) => p.cuenta))]
  const pages = [...new Set(plan.map((p) => p.page_name).filter(Boolean))]

  async function confirm() {
    setBusy(true)
    setQueue(Object.fromEntries(plan.map((p) => [kid(p), { state: 'espera' }])))
    for (const item of plan) {
      await sendDraft(item, (patch) => setQueue((cur) => ({ ...cur, [kid(item)]: patch })))
    }
    setBusy(false)
    setFinished(true)
    onDone()
  }

  async function copy(item) {
    try {
      await navigator.clipboard.writeText(item.description || '')
      setCopied(kid(item))
      setTimeout(() => setCopied(null), 1500)
    } catch { /* sin permiso de portapapeles */ }
  }

  const okCount = Object.values(queue).filter((q) => q.state === 'listo').length

  return (
    <div className="mt-2 rounded-xl border border-panel-line bg-bg p-4">
      <p className="mb-3 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-aqua">
        <Smartphone size={13} /> Publicación propuesta ({plan.length}) → {accounts.join(' + ')}{pages.length ? ` · de ${pages.join(' + ')}` : ''}
      </p>
      {plan.map((item) => {
        const st = queue[kid(item)]
        return (
          <div key={kid(item)} className="border-t border-panel-line/60 py-2 first:border-t-0">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate font-mono text-xs">{item.media_id != null ? `id=${item.media_id} · ` : ''}{item.file_name}</p>
                <p className="font-mono text-[10px] text-muted">{item.page_name || 'sin página'}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <StateBadge q={st} />
                <button onClick={() => copy(item)} className="text-muted hover:text-aqua" title="Copiar texto" aria-label="Copiar texto">
                  {copied === kid(item) ? <Check size={14} className="text-ok" /> : <Copy size={14} />}
                </button>
              </div>
            </div>
            {item.description && <p className="mt-1 text-[13px] leading-snug text-muted">{item.description}</p>}
            {st?.state === 'enviando' && (
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-panel-line"><div className="h-full bg-rec transition-all" style={{ width: `${st.progress || 4}%` }} /></div>
            )}
            {st?.message && (st.state === 'error' || st.state === 'listo') && (
              <p className={`mt-1 font-mono text-[10px] ${st.state === 'error' ? 'text-rec' : 'text-ok'}`}>{st.message}</p>
            )}
          </div>
        )
      })}
      {!busy && !finished && (
        <button onClick={confirm} className={`${btnPrimary} mt-3 w-full`}>
          <Send size={15} /> Confirmar y publicar {plan.length > 1 ? `${plan.length} videos` : 'video'} en TikTok
        </button>
      )}
      {busy && <p className="mt-3 flex items-center gap-2 font-mono text-[11px] text-aqua"><LoaderCircle size={13} className="animate-spin" /> Publicando uno por uno, no cierres la pantalla…</p>}
      {finished && (
        <p className="mt-3 font-mono text-[11px] text-muted">
          {okCount} de {plan.length} se publicaron en TikTok.
        </p>
      )}
    </div>
  )
}

export default function TikTok() {
  const [status, setStatus] = useState(null)
  const [videos, setVideos] = useState([])
  const [history, setHistory] = useState([])
  const [pending, setPending] = useState([])
  const [view, setView] = useState('publicar')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [messages, setMessages] = useState([GREETING])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const chatRef = useRef(null)
  const alive = useRef(true)

  useEffect(() => () => { alive.current = false }, [])

  const load = useCallback(async () => {
    try {
      const [s, l, h, p] = await Promise.all([
        getTiktokStatus(), getTiktokLibrary(), getTiktokHistory(), getTiktokPending().catch(() => ({ items: [] })),
      ])
      if (!alive.current) return
      setStatus(s)
      setVideos(l.videos || [])
      setHistory(h.items || [])
      setPending(p.items || [])
      setError('')
    } catch (e) {
      if (alive.current) setError(e.message)
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    getTiktokChatHistory()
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

  const pageNames = [...new Set(videos.map((v) => v.page_name).filter(Boolean))]
  const unsent = videos.filter((v) => v.exists && !v.sent_count).length
  const pendingFree = pending.filter((p) => !p.sent_count).length
  const sentOk = history.filter((h) => h.status === 'listo').length
  const nothingConnected = status && !status.accounts.length
  const scopeOk = !!status?.accounts.length && status.accounts.every((a) => (a.scope || '').includes('video.publish'))
  const suggestions = [
    pendingFree ? `Publica los ${pendingFree} pendientes de la carpeta` : '¿Qué hay pendiente en la carpeta?',
    '¿Qué videos tengo sin enviar a TikTok?',
    pageNames[0] ? `Publica 3 videos de ${pageNames[0]} en TikTok` : 'Publica 3 videos en TikTok',
  ]

  async function send(text) {
    const message = (text ?? input).trim()
    if (!message || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text: message }])
    setBusy(true)
    try {
      const resp = await chatTiktokGema(message)
      setMessages((m) => [...m, { role: 'assistant', text: resp.reply, plan: resp.plan }])
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `Error: ${e.message}`, isError: true }])
    } finally {
      setBusy(false)
    }
  }

  async function newTopic() {
    if (busy) return
    await clearTiktokChat().catch(() => {})
    setMessages([GREETING])
  }

  async function connect() {
    try { window.location.href = await startTiktokLogin() } catch (e) { setError(e.message) }
  }

  async function quitAccount(a) {
    if (!window.confirm(`¿Quitar la cuenta ${a.display_name}?`)) return
    await removeTiktokAccount(a.open_id).catch((e) => setError(e.message))
    load()
  }

  async function dropHistory(id) {
    await deleteTiktokHistory(id).catch((e) => setError(e.message))
    setHistory((cur) => cur.filter((h) => h.id !== id))
  }

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · TikTok"
        title="Publicar en TikTok"
        description={SHOW_GEMA
          ? 'Pídele a Gema qué videos publicar y en qué cuenta. Ella reconoce tus cuentas, tus páginas y tu carpeta de pendientes; tú confirmas y se publican de verdad en TikTok.'
          : 'Elige la cuenta, el video y los ajustes de publicación. Tú decides la visibilidad y confirmas antes de que se publique en TikTok.'}
        action={
          <div className="flex gap-2">
            <button onClick={load} className={btnGhost}><RefreshCw size={14} /> Actualizar</button>
            <button onClick={connect} className={btnPrimary}><Plus size={15} /> Conectar cuenta</button>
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

      <div className="mb-5 flex gap-1.5">
        {[['publicar', 'Publicar'], ['analisis', 'Análisis']].map(([k, label]) => (
          <button key={k} onClick={() => setView(k)}
            className={`rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${view === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            {label}
          </button>
        ))}
      </div>

      {view === 'analisis' ? (
        <TikTokAnalisis />
      ) : !SHOW_GEMA ? (
        <TikTokPublicar onPublished={load} />
      ) : loading ? (
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando TikTok...</p>
      ) : (
        <>
          <section className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Cuentas" value={status?.accounts.length || 0} hint={status?.accounts[0]?.display_name || 'ninguna conectada'} tone="text-aqua" />
            <Stat label="Pendientes en carpeta" value={pendingFree} hint={`${pending.length} video(s) en la carpeta`} tone="text-amber" />
            <Stat label="Sin enviar (biblioteca)" value={unsent} hint={`${pageNames.length} página(s) con videos`} />
            <Stat label="Publicados" value={sentOk} hint="historial reciente" tone="text-ok" />
          </section>

          <div className="mb-5 lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start lg:gap-5">
            <div className={`${card} mb-5 overflow-hidden lg:mb-0`}>
              <div className="flex items-center justify-between border-b border-panel-line bg-bg/50 px-4 py-3">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl border border-aqua/50 bg-aqua/10 text-aqua"><Bot size={15} /></span>
                  <div>
                    <p className="font-chat text-sm font-bold">Gema · TikTok</p>
                    <p className="font-mono text-[9px] uppercase tracking-wider text-muted">Solo publicación</p>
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
                    placeholder="Ej: manda 2 videos de Dedika Studio a Eter Kpop Mx"
                    className="min-w-0 flex-1 border border-panel-line bg-bg px-3.5 py-2.5 text-sm outline-none" />
                  <button onClick={() => send()} disabled={busy || !input.trim()} className={btnPrimary} aria-label="Enviar mensaje"><Send size={15} /></button>
                </div>
              </div>
            </div>

            <aside className="space-y-5">
              <section className={`${card} p-4`}>
                <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><UserRound size={15} className="text-aqua" /> Cuentas</h3>
                {nothingConnected ? (
                  <p className="text-sm text-muted">Aún no hay cuentas. Conecta la tuya para que Gema pueda enviar.</p>
                ) : (
                  <div className="space-y-2">
                    {status.accounts.map((a) => (
                      <div key={a.open_id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3 py-2.5">
                        {a.avatar_url
                          ? <img src={a.avatar_url} alt="" className="h-9 w-9 rounded-full object-cover" />
                          : <span className="flex h-9 w-9 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={16} /></span>}
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-grot text-sm font-bold leading-none">{a.display_name}</span>
                          <span className={`mt-1 block font-mono text-[10px] ${a.reconnect_needed ? 'text-rec' : 'text-muted'}`}>
                            {a.reconnect_needed ? 'reconectar' : `acceso ${a.days_left} días`}
                          </span>
                        </span>
                        <button onClick={() => quitAccount(a)} className="text-muted hover:text-rec" aria-label={`Quitar ${a.display_name}`}><Trash2 size={14} /></button>
                      </div>
                    ))}
                  </div>
                )}
                {pageNames.length > 0 && (
                  <p className="mt-3 font-mono text-[10px] leading-relaxed text-muted">Páginas que Gema reconoce: {pageNames.join(' · ')}</p>
                )}
              </section>

              <section className={`${card} p-4`}>
                <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><ShieldCheck size={15} className="text-aqua" /> Conexión</h3>
                <ul className="space-y-2">
                  <Check4 ok={!!(status?.has_key && status?.has_secret)} icon={KeyRound} title="Claves de la app"
                    detail={status?.has_key && status?.has_secret ? 'Encontradas en .env' : 'Faltan TIKTOK_CLIENT_KEY / SECRET en .env'} />
                  <Check4 ok={!!status?.has_redirect} icon={Link2} title="URL de retorno"
                    detail={status?.redirect_uri || 'Falta TIKTOK_REDIRECT_URI en .env'} />
                  <Check4 ok={scopeOk} icon={Film} title="Permiso de publicar"
                    detail={scopeOk ? 'video.publish autorizado' : 'Quita y reconecta la cuenta para autorizar video.publish (publicación directa)'} />
                </ul>
              </section>
            </aside>
          </div>

          <section className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
            <div className={`${card} p-5`}>
              <h3 className="mb-3 flex items-center gap-2 font-grot text-lg font-bold"><History size={16} className="text-aqua" /> Historial de envíos</h3>
              {history.length === 0 ? (
                <p className="text-sm text-muted">Todavía no has publicado nada.</p>
              ) : (
                <ul className="space-y-2">
                  {history.map((h) => (
                    <li key={h.id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3.5 py-2.5">
                      <span className={`h-2 w-2 shrink-0 rounded-full ${h.status === 'listo' ? 'bg-ok' : h.status === 'error' ? 'bg-rec' : 'bg-aqua'}`} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-grot text-sm font-bold">{h.file_name}</p>
                        <p className="truncate font-mono text-[10px] text-muted">
                          {h.account_name} · {fmtDate(h.created_at)}{h.status === 'error' && h.message ? ` · ${h.message}` : ''}
                        </p>
                      </div>
                      <span className="font-mono text-[10px] uppercase text-muted">{h.status === 'listo' ? 'publicado' : h.status}</span>
                      {h.caption && (
                        <button onClick={() => navigator.clipboard.writeText(h.caption).catch(() => {})} className="text-muted hover:text-aqua" title="Copiar el texto" aria-label="Copiar el texto"><Copy size={13} /></button>
                      )}
                      <button onClick={() => dropHistory(h.id)} className="text-muted hover:text-rec" aria-label="Borrar del historial"><Trash2 size={13} /></button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className={`${card} p-5`}>
              <h3 className="mb-3 font-grot text-lg font-bold">Cómo funciona</h3>
              <ol className="space-y-3">
                {[
                  ['Pídeselo a Gema', 'Di "publica los pendientes" o elige videos y cuenta; revisa lo propuesto y confírmalo.'],
                  ['Se publica directo', 'La app sube el video a TikTok y lo publica con el texto que le pusiste, sin pasar por borradores.'],
                  ['Revisa tu perfil', 'En sandbox TikTok puede dejarlo visible solo para ti hasta que se apruebe la app; el historial te dice con qué visibilidad salió.'],
                ].map(([t, d], i) => (
                  <li key={t} className="flex gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-rec/15 font-mono text-[11px] font-bold text-rec">{i + 1}</span>
                    <span><span className="block font-grot text-sm font-bold">{t}</span><span className="block text-xs leading-relaxed text-muted">{d}</span></span>
                  </li>
                ))}
              </ol>
            </div>
          </section>
        </>
      )}
    </div>
  )
}
