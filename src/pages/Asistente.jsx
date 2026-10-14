import { useCallback, useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Send, Bot, User, CalendarClock, CheckCircle2, XCircle, PackageCheck, Eraser, Activity, RefreshCw, Clock3, CircleAlert } from 'lucide-react'
import { chatAssistant, applyPlan, applyMarkPublished, getAssistantHistory, clearAssistantHistory, getLibrary, getAccounts } from '../api.js'
import { GeminiLogo } from '../GeminiLogo.jsx'

const CONTENT_LABEL = { video: 'Video', imagen: 'Imagen', historia: 'Historia' }

function fmt(dtStr) {
  if (!dtStr) return '—'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString()
}

const SUGGESTIONS = [
  '¿Cuántos videos me faltan por publicar?',
  '¿Qué hay programado para esta semana?',
  'Publica uno cada día empezando hoy a las 5pm',
]

const STATUS = {
  pendiente: { label: 'Pendiente', className: 'border-muted text-muted', icon: Clock3 },
  programado: { label: 'Aceptado', className: 'border-ok text-ok', icon: CheckCircle2 },
  publicado: { label: 'Publicado', className: 'border-ok text-ok', icon: CheckCircle2 },
  fallido: { label: 'Error anterior', className: 'border-[#E8A0A0] text-[#E8A0A0]', icon: CircleAlert },
}

function LiveProcessMonitor() {
  const [items, setItems] = useState([])
  const [accountNames, setAccountNames] = useState([])
  const [selectedPage, setSelectedPage] = useState('all')
  const [lastUpdate, setLastUpdate] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    try {
      // Las páginas configuradas se piden aparte de la biblioteca: una página
      // nueva todavía no tiene archivos, y si solo se sacaran de la biblioteca
      // no aparecería en el selector.
      const [library, accounts] = await Promise.all([
        getLibrary(),
        getAccounts().catch(() => null),
      ])
      setItems(library)
      if (accounts) setAccountNames(accounts.map((a) => a.name).filter(Boolean))
      // Cuando hay un lote programándose, enfocamos automáticamente la página
      // que lo contiene. El selector permite volver a ver todas las demás.
      setSelectedPage((current) => {
        if (current !== 'all') return current
        const activePage = library.find((item) => item.status === 'programado')?.page_name
        return activePage || current
      })
      setLastUpdate(new Date())
      setError('')
    } catch {
      setError('No se pudo actualizar el estado del proceso.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    // Diferimos la primera lectura para no disparar un cambio de estado
    // durante el montaje del efecto; después se actualiza cada 4 segundos.
    const firstRefresh = window.setTimeout(refresh, 0)
    const timer = window.setInterval(refresh, 4000)
    return () => {
      window.clearTimeout(firstRefresh)
      window.clearInterval(timer)
    }
  }, [refresh])

  const pages = [...new Set([...accountNames, ...items.map((item) => item.page_name).filter(Boolean)])]
  const activeItems = items
    .filter((item) => selectedPage === 'all' || item.page_name === selectedPage)
    .filter((item) => ['pendiente', 'programado', 'fallido'].includes(item.status))
    .sort((a, b) => String(a.added_at).localeCompare(String(b.added_at)))

  const counts = activeItems.reduce((acc, item) => {
    acc[item.status] = (acc[item.status] || 0) + 1
    return acc
  }, {})

  return (
    <section className="bg-panel border border-panel-line p-3 mb-3" aria-labelledby="live-process-title">
      <div className="flex items-start justify-between gap-3 mb-2">
        <div>
          <p id="live-process-title" className="font-mono text-[11px] uppercase tracking-wider text-amber flex items-center gap-1.5">
            <Activity size={13} /> Proceso en vivo
          </p>
          <p className="font-mono text-[10px] text-muted mt-0.5" aria-live="polite">
            {loading ? 'Leyendo biblioteca…' : lastUpdate ? `Actualizado ${lastUpdate.toLocaleTimeString()} · cada 4 s` : 'Esperando datos…'}
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="min-h-9 min-w-9 inline-flex items-center justify-center border border-panel-line text-muted hover:text-amber hover:border-amber focus:outline-none focus-visible:ring-2 focus-visible:ring-amber transition-colors"
          aria-label="Actualizar el estado del proceso"
          title="Actualizar ahora"
        >
          <RefreshCw size={14} className={loading ? 'animate-spin motion-reduce:animate-none' : ''} />
        </button>
      </div>

      <div className="mb-2">
        <label htmlFor="process-page" className="block font-mono text-[10px] uppercase tracking-wider text-muted mb-1">
          Página del proceso
        </label>
        <select
          id="process-page"
          value={selectedPage}
          onChange={(event) => setSelectedPage(event.target.value)}
          className="w-full min-h-9 bg-bg border border-panel-line px-2.5 font-mono text-xs text-paper focus:outline-none focus-visible:ring-2 focus-visible:ring-amber"
        >
          <option value="all">Todas las páginas</option>
          {pages.map((page) => <option key={page} value={page}>{page}</option>)}
        </select>
      </div>

      <div className="grid grid-cols-3 gap-2 mb-2" aria-label="Resumen del proceso">
        <div className="border border-panel-line px-2 py-1.5">
          <p className="font-mono text-base text-paper">{counts.programado || 0}</p>
          <p className="font-mono text-[9px] uppercase tracking-wider text-ok">Aceptados</p>
        </div>
        <div className="border border-panel-line px-2 py-1.5">
          <p className="font-mono text-base text-paper">{counts.pendiente || 0}</p>
          <p className="font-mono text-[9px] uppercase tracking-wider text-muted">En cola</p>
        </div>
        <div className="border border-panel-line px-2 py-1.5">
          <p className="font-mono text-base text-paper">{counts.fallido || 0}</p>
          <p className="font-mono text-[9px] uppercase tracking-wider text-[#E8A0A0]">Por reintentar</p>
        </div>
      </div>

      {error && <p className="font-mono text-xs text-[#E8A0A0]">{error}</p>}
      {!loading && !error && activeItems.length === 0 && (
        <p className="font-mono text-xs text-muted">No hay archivos pendientes, en proceso o con error.</p>
      )}
      <div className="max-h-56 lg:max-h-[calc(100vh-320px)] overflow-y-auto border-t border-panel-line" aria-live="polite">
        {activeItems.map((item) => {
          const status = STATUS[item.status] || STATUS.pendiente
          const Icon = status.icon
          return (
            <div key={item.id} className="flex items-start justify-between gap-3 py-2 border-b border-panel-line/60 last:border-b-0">
              <div className="min-w-0">
                <p className="font-mono text-xs text-paper truncate" title={item.file_name}>{item.file_name}</p>
                <p className="font-mono text-[11px] text-muted mt-0.5">
                  {item.page_name}{item.scheduled_at ? ` · ${fmt(item.scheduled_at)}` : ''}
                </p>
                {item.status === 'fallido' && item.error_message && (
                  <p className="font-mono text-[10px] text-[#E8A0A0] mt-1 line-clamp-2">Último resultado: {item.error_message}</p>
                )}
              </div>
              <span className={`shrink-0 inline-flex items-center gap-1 border px-1.5 py-1 font-mono text-[10px] ${status.className}`}>
                <Icon size={11} /> {status.label}
              </span>
            </div>
          )
        })}
      </div>
      <p className="font-mono text-[10px] text-muted mt-2 leading-relaxed">
        Cada archivo cambia a “Aceptado” cuando Facebook termina de recibirlo. Durante la conversión y la carga, el último resultado permanece visible hasta que finaliza.
      </p>
    </section>
  )
}

function PlanCard({ plan, onApplied }) {
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState(null)
  const hasNow = plan.some((p) => p.mode === 'now')
  const allNow = plan.every((p) => p.mode === 'now')
  const pageNames = [...new Set(plan.map((p) => p.page_name).filter(Boolean))]

  async function confirm() {
    setBusy(true)
    try {
      const resp = await applyPlan(plan)
      setResults(resp.results)
      onApplied()
    } catch {
      setResults(plan.map((p) => ({ media_id: p.media_id, ok: false, message: 'Error de conexión.' })))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bg-bg border border-panel-line p-4 mt-2">
      <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-3 flex items-center gap-1.5">
        <CalendarClock size={13} /> Plan propuesto ({plan.length}){pageNames.length > 0 ? ` → ${pageNames.join(' + ')}` : ''}
      </p>
      {plan.map((item, i) => {
        const res = results?.find((r) => r.media_id === item.media_id)
        return (
          <div key={i} className="flex items-start justify-between gap-2 py-1.5 border-t border-panel-line/60 first:border-t-0">
            <div className="min-w-0">
              <p className="font-mono text-[11px] text-amber">
                Página: {item.page_name || 'sin confirmar'}
              </p>
              {item.colaborador && (
                <p className="font-mono text-[11px] text-amber">
                  + Colaboración con: {item.colaborador} (pendiente de que acepte)
                </p>
              )}
              <p className="font-mono text-xs">
                id={item.media_id}{item.file_name ? ` · ${item.file_name}` : ''} · {CONTENT_LABEL[item.content_type] || item.content_type}
                {item.story_media_type ? ` (${item.story_media_type})` : ''}
              </p>
              <p className="font-mono text-[11px] text-muted">
                {item.mode === 'now' ? 'Ahora mismo (publicación real)' : fmt(item.scheduled_at)}
              </p>
              {item.description && <p className="text-[13px] text-muted mt-0.5">{item.description}</p>}
            </div>
            {res && (
              res.ok
                ? <CheckCircle2 size={15} className="text-ok shrink-0 mt-0.5" />
                : <XCircle size={15} className="text-[#E8A0A0] shrink-0 mt-0.5" title={res.message} />
            )}
          </div>
        )
      })}

      {hasNow && !results && (
        <p className="font-mono text-[11px] text-[#E8A0A0] mt-3">
          ⚠ {allNow ? 'Esto' : 'Parte de esto'} publica de inmediato en Facebook al confirmar — no se puede deshacer.
        </p>
      )}
      {!results && (
        <button onClick={confirm} disabled={busy}
          className="w-full mt-3 bg-amber disabled:bg-amber-dim text-[#1A1500] font-mono text-xs uppercase tracking-wider py-2.5 hover:enabled:bg-[#F0B25A] transition-colors">
          {busy ? 'Aplicando…' : allNow
            ? `Confirmar y publicar ${plan.length} ahora`
            : hasNow
              ? `Confirmar (incluye publicación inmediata)`
              : `Confirmar y programar ${plan.length} publicación(es)`}
        </button>
      )}
      {results && (
        <p className="font-mono text-[11px] text-muted mt-3">
          {results.filter((r) => r.ok).length} de {results.length} se aplicaron. Revisa la pestaña Biblioteca.
        </p>
      )}
    </div>
  )
}

function MarkPublishedCard({ mediaIds, onApplied }) {
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState(null)

  async function confirm() {
    setBusy(true)
    try {
      const resp = await applyMarkPublished(mediaIds)
      setResults(resp.results)
      onApplied()
    } catch {
      setResults(mediaIds.map((id) => ({ media_id: id, ok: false, message: 'Error de conexión.' })))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bg-bg border border-panel-line p-4 mt-2">
      <p className="font-mono text-[11px] uppercase tracking-wider text-amber mb-3 flex items-center gap-1.5">
        <PackageCheck size={13} /> Marcar como ya publicados ({mediaIds.length})
      </p>
      {mediaIds.map((id) => {
        const res = results?.find((r) => r.media_id === id)
        return (
          <div key={id} className="flex items-center justify-between gap-2 py-1.5 border-t border-panel-line/60 first:border-t-0">
            <p className="font-mono text-xs">id={id}</p>
            {res && (
              res.ok
                ? <CheckCircle2 size={15} className="text-ok shrink-0" />
                : <XCircle size={15} className="text-[#E8A0A0] shrink-0" title={res.message} />
            )}
          </div>
        )
      })}

      {!results && (
        <button onClick={confirm} disabled={busy}
          className="w-full mt-3 bg-amber disabled:bg-amber-dim text-[#1A1500] font-mono text-xs uppercase tracking-wider py-2.5 hover:enabled:bg-[#F0B25A] transition-colors">
          {busy ? 'Actualizando…' : `Confirmar: mover ${mediaIds.length} archivo(s) a publicados`}
        </button>
      )}
      {results && (
        <p className="font-mono text-[11px] text-muted mt-3">
          {results.filter((r) => r.ok).length} de {results.length} quedaron marcados. Esto NO publicó nada en Facebook.
        </p>
      )}
    </div>
  )
}

const GREETING = { role: 'assistant', text: 'Hola, soy Gema — puedo contarte cómo va tu biblioteca de publicaciones, redactar descripciones, o armar un plan de programación si me lo pides. No publico nada yo sola: siempre te muestro el plan para que lo confirmes.' }

export default function Asistente() {
  const [messages, setMessages] = useState([GREETING])
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const chatScrollRef = useRef(null)

  useEffect(() => {
    getAssistantHistory()
      .then((rows) => {
        if (rows.length > 0) {
          setMessages(rows.map((r) => ({ role: r.role === 'model' ? 'assistant' : 'user', text: r.content })))
        }
      })
      .catch(() => {})
      .finally(() => setLoadingHistory(false))
  }, [])

  async function newTopic() {
    if (busy) return
    try {
      await clearAssistantHistory()
    } catch { /* si falla igual limpiamos la vista */ }
    setMessages([GREETING])
  }

  useEffect(() => {
    const chat = chatScrollRef.current
    if (chat) chat.scrollTop = chat.scrollHeight
  }, [messages])

  async function send(text) {
    const message = (text ?? input).trim()
    if (!message || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text: message }])
    setBusy(true)
    try {
      const resp = await chatAssistant(message)
      setMessages((m) => [...m, { role: 'assistant', text: resp.reply, plan: resp.plan, markPublishedPlan: resp.mark_published_plan }])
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
            <GeminiLogo size={14} glow={true} title="Google Gemini" /> Gema está lista
          </div>
          <h2 className="font-grot text-3xl font-bold leading-none tracking-tight lg:text-4xl">Tu centro editorial</h2>
          <p className="mt-2 max-w-2xl font-chat text-sm leading-relaxed text-muted">Dile qué quieres lograr: Gema revisa tu biblioteca, encuentra huecos en el calendario y te propone el plan antes de publicar.</p>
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

      {/* Gema es el área de trabajo principal; el estado operativo queda a
          la derecha como contexto de apoyo, no como competencia del chat. */}
      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:gap-5 lg:items-start">
        <div className="flex min-w-0 flex-col">
          <div className="overflow-hidden rounded-2xl border border-panel-line bg-panel shadow-[0_18px_45px_rgba(0,0,0,0.14)]">
            <div className="flex items-center justify-between border-b border-panel-line bg-bg/50 px-4 py-3">
              <div className="flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-xl border border-[#8ab4f8]/30 bg-[#1e1f20] text-aqua shadow-[0_0_12px_rgba(66,133,244,0.18)]">
                  <GeminiLogo size={18} glow={true} title="Google Gemini" />
                </span>
                <div>
                  <p className="font-chat text-sm font-bold text-paper flex items-center gap-2">
                    Gema
                    <span className="rounded-full bg-[#1e1f20] px-2 py-0.5 font-mono text-[9px] uppercase tracking-wider text-[#8ab4f8] border border-[#8ab4f8]/30">
                      Gemini
                    </span>
                  </p>
                  <p className="font-mono text-[9px] uppercase tracking-wider text-muted">Planificación y publicación</p>
                </div>
              </div>
              <span className="font-mono text-[10px] text-ok flex items-center gap-1.5">
                <span className="h-1.5 w-1.5 rounded-full bg-ok shadow-[0_0_0_3px_rgba(129,201,149,0.2)]" />
                En línea
              </span>
            </div>
            <div ref={chatScrollRef} className="max-h-[52vh] min-h-[390px] overflow-y-auto p-4 lg:max-h-[calc(100vh-305px)] lg:min-h-[510px]">
            {messages.map((m, i) => (
              <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
                className={`flex gap-2.5 mb-3 last:mb-0 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
                <div className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center border ${
                  m.role === 'user'
                    ? 'border-blue-strong/60 bg-blue-strong/15 text-blue-strong'
                    : 'border-[#8ab4f8]/40 bg-[#1e1f20] text-aqua'
                }`}>
                  {m.role === 'user' ? <User size={14} /> : <GeminiLogo size={16} decorative={true} glow={true} />}
                </div>
                <div className={`min-w-0 max-w-[85%] flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                  <div className={`font-chat text-[14.5px] leading-snug whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 shadow-sm ${
                    m.role === 'user'
                      ? 'bg-blue-strong text-paper rounded-tr-md'
                      : m.isError
                        ? 'bg-rec/10 border border-rec/40 text-[#E8A0A0] rounded-tl-md'
                        : 'bg-aqua text-aqua-ink rounded-tl-md'
                  }`}>
                    {m.text}
                  </div>
                  {m.plan && m.plan.length > 0 && <PlanCard plan={m.plan} onApplied={() => {}} />}
                  {m.markPublishedPlan && m.markPublishedPlan.length > 0 && (
                    <MarkPublishedCard mediaIds={m.markPublishedPlan} onApplied={() => {}} />
                  )}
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
                <p className="font-chat text-sm text-muted">Gema está pensando…</p>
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
              placeholder="Dile a Gema qué quieres publicar o planear..."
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

        <aside className="mt-5 lg:sticky lg:top-24 lg:mt-0">
          <div className="mb-3 border border-panel-line bg-panel px-4 py-3">
            <p className="font-mono text-[10px] uppercase tracking-wider text-amber">Contexto para Gema</p>
            <p className="mt-1 font-chat text-xs leading-relaxed text-muted">Este estado se actualiza mientras conversas; úsalo para pedir cambios sobre contenido real.</p>
          </div>
          <LiveProcessMonitor />
        </aside>
      </div>
    </div>
  )
}
