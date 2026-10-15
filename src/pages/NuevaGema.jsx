import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Send,
  Plus,
  Trash2,
  Edit2,
  Check,
  X,
  Search,
  Bookmark,
  ShieldAlert,
  ShieldCheck,
  CheckCircle2,
  Clock3,
  Loader2,
  RefreshCw,
  ThumbsUp,
  ThumbsDown,
  Copy,
  MoreHorizontal,
  CirclePlay as Youtube,
  Music2,
  AlertTriangle,
  Mic,
  SlidersHorizontal,
  PanelLeftClose,
  PanelLeft,
  ChevronDown,
  Sparkles,
  Layers,
  Settings,
  Volume2,
  VolumeX,
  Square,
} from 'lucide-react'
import {
  getGemaConversations,
  createGemaConversation,
  getGemaConversation,
  renameGemaConversation,
  deleteGemaConversation,
  sendGemaMessage,
  getGemaNotes,
  createGemaNote,
  deleteGemaNote,
  applyGemaPlan,
  applyGemaCancel,
  applyGemaMark,
  getJob,
  getJobs,
  retryJobStep,
  toggleDryRun,
  getSalud,
} from '../api.js'

import { GeminiLogo } from '../GeminiLogo.jsx'
import { vozEstado, hablar, grabar, transcribir } from '../voz.js'
export { GeminiLogo }

const RED_ICONS = {
  facebook: { label: 'Facebook', icon: ThumbsUp, color: 'text-[#8ab4f8] border-[#8ab4f8]/30 bg-[#8ab4f8]/10' },
  youtube: { label: 'YouTube', icon: Youtube, color: 'text-[#ff8bcb] border-[#ff8bcb]/30 bg-[#ff8bcb]/10' },
  tiktok: { label: 'TikTok (manual)', icon: Music2, color: 'text-[#81c995] border-[#81c995]/30 bg-[#81c995]/10' },
}

const STARTER_PROMPTS = [
  '¿Qué falta publicar y dónde?',
  'Plan para hoy en las 3 redes',
  '¿Qué falló en el último lote?',
  'Cancela lo programado para mañana',
  'Recuerda que: los videos de cocina van siempre a las 15:30 hrs',
]

export default function NuevaGema() {
  const [conversations, setConversations] = useState([])
  const [currentId, setCurrentId] = useState(null)
  const [currentConv, setCurrentConv] = useState(null)
  const [search, setSearch] = useState('')
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [editingTitleId, setEditingTitleId] = useState(null)
  const [editTitleText, setEditTitleText] = useState('')
  const [notes, setNotes] = useState([])
  const [showNotesModal, setShowNotesModal] = useState(false)
  const [newNoteText, setNewNoteText] = useState('')
  const [dryRun, setDryRun] = useState(true)
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [model, setModel] = useState('Gema Multirred')
  const [modelMenuOpen, setModelMenuOpen] = useState(false)
  const [activeJobs, setActiveJobs] = useState({}) // jobId -> job object
  const [copiedId, setCopiedId] = useState(null)
  // Voz (ElevenLabs): solo aparece si el servidor tiene la clave
  const [vozOk, setVozOk] = useState(false)
  const [vozOn, setVozOn] = useState(() => {
    try {
      return localStorage.getItem('gema_voz') === '1'
    } catch {
      return false
    }
  })
  const [grabando, setGrabando] = useState(false)
  const [transcribiendo, setTranscribiendo] = useState(false)
  const [hablando, setHablando] = useState(false)
  const [vozError, setVozError] = useState('')
  const grabadoraRef = useRef(null)
  const vozRef = useRef(null)

  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)
  const aliveRef = useRef(true)

  useEffect(() => {
    aliveRef.current = true
    return () => { aliveRef.current = false }
  }, [])

  // Carga inicial
  const loadInitial = useCallback(async () => {
    try {
      const salud = await getSalud()
      setDryRun(Boolean(salud.dry_run))

      const [convsRes, notesRes] = await Promise.all([
        getGemaConversations(),
        getGemaNotes(),
      ])

      setConversations(convsRes.conversations || [])
      setNotes(notesRes || [])

      const initialId = convsRes.current_id || convsRes.conversations?.[0]?.id
      if (initialId) {
        setCurrentId(initialId)
        const fullConv = await getGemaConversation(initialId)
        setCurrentConv(fullConv)
      }
    } catch (err) {
      console.error('Error cargando Gema:', err)
    }
  }, [])

  useEffect(() => {
    loadInitial()
  }, [loadInitial])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [currentConv?.messages, loading])

  // Cambiar conversación
  async function selectConversation(id) {
    if (id === currentId) return
    setCurrentId(id)
    try {
      const conv = await getGemaConversation(id)
      setCurrentConv(conv)
    } catch { /* ignore */ }
  }

  // Nueva conversación
  async function handleNewConversation() {
    try {
      const newConv = await createGemaConversation('Nueva conversación')
      setConversations((prev) => [newConv, ...prev])
      setCurrentId(newConv.id)
      setCurrentConv(newConv)
      setTimeout(() => textareaRef.current?.focus(), 100)
    } catch (err) {
      alert(err.message)
    }
  }

  // Renombrar
  async function saveRename(id) {
    if (!editTitleText.trim()) {
      setEditingTitleId(null)
      return
    }
    try {
      await renameGemaConversation(id, editTitleText.trim())
      setConversations((prev) =>
        prev.map((c) => (c.id === id ? { ...c, title: editTitleText.trim() } : c))
      )
      if (currentConv?.id === id) {
        setCurrentConv((prev) => ({ ...prev, title: editTitleText.trim() }))
      }
    } finally {
      setEditingTitleId(null)
    }
  }

  // Borrar
  async function handleDelete(id, e) {
    e.stopPropagation()
    if (!confirm('¿Deseas eliminar esta conversación?')) return
    try {
      await deleteGemaConversation(id)
      const remaining = conversations.filter((c) => c.id !== id)
      setConversations(remaining)
      if (currentId === id) {
        if (remaining[0]) {
          selectConversation(remaining[0].id)
        } else {
          handleNewConversation()
        }
      }
    } catch (err) {
      alert(err.message)
    }
  }

  // Alternar modo simulación
  async function handleToggleDryRun() {
    try {
      const res = await toggleDryRun()
      setDryRun(Boolean(res.dry_run))
    } catch (err) {
      alert(err.message)
    }
  }

  useEffect(() => {
    vozEstado().then((ok) => {
      if (aliveRef.current) setVozOk(ok)
    })
  }, [])

  function callarVoz() {
    vozRef.current?.stop?.()
    vozRef.current = null
    setHablando(false)
  }

  async function decir(texto) {
    callarVoz()
    setVozError('')
    try {
      setHablando(true)
      vozRef.current = await hablar(texto, { onEnd: () => setHablando(false) })
    } catch (err) {
      setHablando(false)
      setVozError(err.message)
    }
  }

  function toggleVoz() {
    if (hablando) {
      callarVoz()
      return
    }
    const nuevo = !vozOn
    setVozOn(nuevo)
    try {
      localStorage.setItem('gema_voz', nuevo ? '1' : '0')
    } catch {
      /* sin almacenamiento: queda solo en esta sesion */
    }
    if (!nuevo) callarVoz()
  }

  // Micro: un clic empieza a grabar, otro clic termina y transcribe. Con la voz activada se envia solo.
  async function handleMic() {
    setVozError('')
    if (grabando) {
      setGrabando(false)
      setTranscribiendo(true)
      try {
        const blob = await grabadoraRef.current.stop()
        grabadoraRef.current = null
        const texto = await transcribir(blob)
        if (!texto) setVozError('No te escuché. Intenta de nuevo.')
        else if (vozOn) handleSend(texto)
        else setInput((p) => (p ? p + ' ' : '') + texto)
      } catch (err) {
        setVozError(err.message)
      } finally {
        setTranscribiendo(false)
      }
      return
    }
    callarVoz()
    try {
      grabadoraRef.current = await grabar()
      setGrabando(true)
    } catch (err) {
      setVozError(err.message)
    }
  }

  // Enviar mensaje
  async function handleSend(customText) {
    const textToSend = typeof customText === 'string' ? customText : input
    if (!textToSend.trim() || loading || !currentId) return

    setInput('')
    setLoading(true)

    const userMsg = {
      id: `usr_${Date.now()}`,
      role: 'user',
      text: textToSend.trim(),
      created_at: new Date().toISOString(),
    }

    setCurrentConv((prev) => ({
      ...prev,
      messages: [...(prev?.messages || []), userMsg],
    }))

    try {
      const res = await sendGemaMessage(currentId, textToSend.trim())
      if (res?.message) {
        setCurrentConv((prev) => ({
          ...prev,
          messages: [...(prev?.messages || []).filter((m) => m.id !== userMsg.id), userMsg, res.message],
        }))
        if (res.message.note_learned) {
          getGemaNotes().then(setNotes).catch(() => {})
        }
        getGemaConversations().then((c) => setConversations(c.conversations || []))
        if (vozOn && vozOk && res.message.text) decir(res.message.text)
      }
    } catch (err) {
      setCurrentConv((prev) => ({
        ...prev,
        messages: [
          ...(prev?.messages || []),
          {
            id: `err_${Date.now()}`,
            role: 'assistant',
            text: `⚠️ Hubo un inconveniente al contactar a Gema: ${err.message}`,
            isError: true,
          },
        ],
      }))
    } finally {
      setLoading(false)
      setTimeout(() => textareaRef.current?.focus(), 50)
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  // Confirmar y aplicar plan multirred
  async function handleConfirmPlan(plan) {
    try {
      const res = await applyGemaPlan(plan)
      pollJobProgress(res.job_id, plan.plan_id)
    } catch (err) {
      alert(err.message)
    }
  }

  // El avance se guarda por plan_id (así lo busca la tarjeta del plan) y se consulta cada segundo
  // mientras el trabajo corre. Si la consulta falla, la tarjeta lo AVISA y se sigue intentando.
  function pollJobProgress(jobId, planId) {
    const check = async () => {
      if (!aliveRef.current) return
      let wait = 0
      try {
        const jobData = await getJob(jobId)
        setActiveJobs((prev) => ({ ...prev, [planId || jobData.plan_id || jobId]: jobData }))
        if (jobData.status === 'running') wait = 1000
      } catch {
        const key = planId || jobId
        setActiveJobs((prev) => ({
          ...prev,
          [key]: {
            ...(prev[key] || { id: jobId, status: 'running', steps: [] }),
            pollError: 'No pude consultar el avance (¿se cayó la conexión?). Sigo intentando; lo que ya salió sigue publicado en la red.',
          },
        }))
        wait = 3000
      }
      if (wait) setTimeout(check, wait)
    }
    check()
  }

  // Al abrir la pantalla se recuperan los trabajos guardados, para ver el avance aunque se haya recargado.
  useEffect(() => {
    getJobs()
      .then((jobs) => {
        const porPlan = {}
        for (const jb of jobs) if (jb.plan_id && !porPlan[jb.plan_id]) porPlan[jb.plan_id] = jb
        setActiveJobs((prev) => ({ ...porPlan, ...prev }))
        jobs.filter((jb) => jb.status === 'running' && jb.plan_id).forEach((jb) => pollJobProgress(jb.id, jb.plan_id))
      })
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function handleRetryStep(jobId, stepId) {
    try {
      await retryJobStep(jobId, stepId)
      pollJobProgress(jobId, Object.keys(activeJobs).find((k) => activeJobs[k]?.id === jobId))
    } catch (err) {
      alert(err.message)
    }
  }

  async function handleConfirmCancel(cancelId) {
    try {
      const res = await applyGemaCancel(cancelId)
      alert(res.message || 'Cancelación aplicada con éxito.')
    } catch (err) {
      alert(err.message)
    }
  }

  async function handleConfirmMark(markId) {
    try {
      const res = await applyGemaMark(markId)
      alert(res.message || 'Marca aplicada con éxito.')
      return !res.fallidos
    } catch (err) {
      alert(err.message)
      return false
    }
  }

  async function handleAddNote(e) {
    e.preventDefault()
    if (!newNoteText.trim()) return
    try {
      await createGemaNote(newNoteText.trim())
      setNewNoteText('')
      getGemaNotes().then(setNotes)
    } catch (err) {
      alert(err.message)
    }
  }

  async function handleDeleteNote(id) {
    try {
      await deleteGemaNote(id)
      setNotes((prev) => prev.filter((n) => n.id !== id))
    } catch (err) {
      alert(err.message)
    }
  }

  function copyToClipboard(text, id) {
    navigator.clipboard?.writeText(text)
    setCopiedId(id)
    setTimeout(() => setCopiedId(null), 2000)
  }

  const filteredConversations = conversations.filter((c) =>
    c.title.toLowerCase().includes(search.toLowerCase())
  )

  return (
    // CONTENEDOR MAESTRO: Color de fondo oficial Google Gemini Dark Mode (#131314)
    <div className="relative -mx-4 -my-5 flex h-[calc(100vh-65px)] min-w-0 bg-[#131314] text-[#e3e3e3] font-sans lg:-mx-7 lg:-my-6">
      {/* =========================================================================
          BARRA LATERAL DE GOOGLE GEMINI (#1e1f20)
         ========================================================================= */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-[280px] flex-col bg-[#1e1f20] transition-all duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:hidden'
        }`}
      >
        {/* Cabecera Sidebar con Logo Gemini */}
        <div className="flex items-center justify-between px-4 py-3.5">
          <div className="flex items-center gap-2.5">
            <GeminiLogo size={24} />
            <span className="font-medium text-lg tracking-tight text-[#e3e3e3]">Gema</span>
            <span className="rounded-full bg-[#282a2c] px-2 py-0.5 text-[10px] font-medium text-[#c4c7c5]">
              Gemini
            </span>
          </div>

          <div className="flex items-center gap-1">
            <button
              onClick={() => setSidebarOpen(false)}
              className="rounded-full p-2 text-[#c4c7c5] hover:bg-[#282a2c] hover:text-white"
              title="Cerrar panel lateral"
            >
              <PanelLeftClose size={18} />
            </button>
          </div>
        </div>

        {/* Botón "+ Nuevo chat" idéntico a Gemini */}
        <div className="px-3 pt-1 pb-3">
          <button
            onClick={handleNewConversation}
            className="flex w-full items-center gap-3 rounded-full bg-[#131314] px-4 py-3 text-sm font-medium text-[#e3e3e3] transition hover:bg-[#282a2c]"
          >
            <Plus size={18} className="text-[#c4c7c5]" />
            Nuevo chat
          </button>
        </div>

        {/* Buscador de conversaciones */}
        <div className="px-3 pb-2">
          <div className="relative">
            <Search size={14} className="absolute left-3 top-2.5 text-[#8e918f]" />
            <input
              type="text"
              placeholder="Buscar chats…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full rounded-full bg-[#131314] py-1.5 pl-8 pr-3 text-xs text-[#e3e3e3] placeholder-[#8e918f] outline-none focus:ring-1 focus:ring-[#8ab4f8]"
            />
          </div>
        </div>

        {/* Lista de Chats con estilo píldora de Google */}
        <div className="flex-1 overflow-y-auto px-2 py-1">
          <p className="px-3 pb-2 text-[11px] font-medium text-[#8e918f]">Recientes</p>
          <div className="space-y-0.5">
            {filteredConversations.map((c) => {
              const isSelected = c.id === currentId
              const isEditing = editingTitleId === c.id

              return (
                <div
                  key={c.id}
                  onClick={() => selectConversation(c.id)}
                  className={`group relative flex cursor-pointer items-center justify-between rounded-full px-3.5 py-2 text-xs transition-colors ${
                    isSelected
                      ? 'bg-[#004a77]/35 text-[#c2e7ff] font-medium'
                      : 'text-[#c4c7c5] hover:bg-[#282a2c] hover:text-[#e3e3e3]'
                  }`}
                >
                  <div className="min-w-0 flex-1 pr-2">
                    {isEditing ? (
                      <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="text"
                          value={editTitleText}
                          onChange={(e) => setEditTitleText(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && saveRename(c.id)}
                          autoFocus
                          className="w-full rounded bg-[#131314] px-2 py-0.5 text-xs text-white outline-none focus:ring-1 focus:ring-[#8ab4f8]"
                        />
                        <button onClick={() => saveRename(c.id)} className="text-[#81c995]">
                          <Check size={13} />
                        </button>
                        <button onClick={() => setEditingTitleId(null)} className="text-[#8e918f]">
                          <X size={13} />
                        </button>
                      </div>
                    ) : (
                      <p className="truncate">{c.title}</p>
                    )}
                  </div>

                  {!isEditing && (
                    <div className="hidden shrink-0 items-center gap-1 group-hover:flex">
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          setEditingTitleId(c.id)
                          setEditTitleText(c.title)
                        }}
                        className="rounded-full p-1 text-[#8e918f] hover:text-white"
                        title="Renombrar"
                      >
                        <Edit2 size={12} />
                      </button>
                      <button
                        onClick={(e) => handleDelete(c.id, e)}
                        className="rounded-full p-1 text-[#8e918f] hover:text-[#f28b82]"
                        title="Eliminar"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        {/* Acceso a Notas y Modo Simulación */}
        <div className="border-t border-[#282a2c] p-3 space-y-2">
          <button
            onClick={() => setShowNotesModal(true)}
            className="flex w-full items-center justify-between rounded-full bg-[#131314] px-3.5 py-2 text-left text-xs text-[#c4c7c5] hover:bg-[#282a2c] hover:text-[#e3e3e3]"
          >
            <span className="flex items-center gap-2">
              <Bookmark size={14} className="text-[#8ab4f8]" />
              Reglas permanentes
            </span>
            <span className="rounded-full bg-[#282a2c] px-2 py-0.5 text-[10px] font-bold text-[#8ab4f8]">
              {notes.length}
            </span>
          </button>

          <div className="flex items-center justify-between rounded-full bg-[#131314] px-3.5 py-2 text-xs">
            <span className="flex items-center gap-1.5 text-[11px] text-[#c4c7c5]">
              {dryRun ? <ShieldCheck size={13} className="text-[#81c995]" /> : <ShieldAlert size={13} className="text-[#fdd663]" />}
              {dryRun ? 'DRY_RUN Simulación' : 'En Vivo (Real)'}
            </span>
            <button
              onClick={handleToggleDryRun}
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase transition ${
                dryRun ? 'bg-[#81c995]/20 text-[#81c995]' : 'bg-[#fdd663]/20 text-[#fdd663]'
              }`}
            >
              {dryRun ? 'Activo' : 'Desactivado'}
            </button>
          </div>
        </div>
      </aside>

      {/* =========================================================================
          LIENZO CENTRAL DE CONVERSACIÓN DE GOOGLE GEMINI (#131314)
         ========================================================================= */}
      <main className="flex min-w-0 flex-1 flex-col bg-[#131314]">
        {/* Barra superior estilo Google Gemini con Logotipo Oficial */}
        <header
          role="banner"
          aria-label="Cabecera del chat Gemini"
          className="relative flex h-14 shrink-0 items-center justify-between border-b border-[#282a2c]/60 bg-[#131314]/90 px-4 backdrop-blur-md lg:px-6 z-20"
        >
          <div className="flex items-center gap-3">
            {!sidebarOpen && (
              <button
                onClick={() => setSidebarOpen(true)}
                className="rounded-full p-2 text-[#c4c7c5] hover:bg-[#1e1f20] hover:text-white transition-colors"
                title="Abrir panel lateral"
                aria-label="Abrir panel lateral"
              >
                <PanelLeft size={20} />
              </button>
            )}

            {/* Selector de modelo y Logotipo oficial de Google Gemini */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setModelMenuOpen((prev) => !prev)}
                className="flex items-center gap-2.5 rounded-full px-2.5 py-1.5 transition-all hover:bg-[#1e1f20] focus:outline-none focus:ring-2 focus:ring-[#8ab4f8]/40"
                aria-haspopup="listbox"
                aria-expanded={modelMenuOpen}
                aria-label="Seleccionar modelo Gemini"
              >
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#1e1f20] border border-[#282a2c] shadow-[0_0_12px_rgba(66,133,244,0.18)]">
                  <GeminiLogo size={22} glow={true} title="Google Gemini" />
                </div>
                <div className="flex items-center gap-1.5 text-left">
                  <span className="text-base font-semibold tracking-tight text-[#e3e3e3] font-grot">
                    {model}
                  </span>
                  <span className="hidden sm:inline-flex items-center rounded-full bg-[#282a2c] px-2 py-0.5 text-[10px] font-medium text-[#8ab4f8] border border-[#8ab4f8]/20">
                    Gemini 2.5
                  </span>
                  <ChevronDown
                    size={14}
                    className={`text-[#8e918f] transition-transform duration-200 ${modelMenuOpen ? 'rotate-180 text-[#8ab4f8]' : ''}`}
                    aria-hidden="true"
                  />
                </div>
              </button>

              {/* Menú desplegable de modelos Gemini */}
              {modelMenuOpen && (
                <div
                  role="listbox"
                  aria-label="Modelos disponibles"
                  className="absolute left-0 top-full mt-2 w-72 rounded-2xl border border-[#282a2c] bg-[#1e1f20] p-1.5 shadow-2xl z-50 backdrop-blur-lg"
                >
                  {[
                    { id: 'Gema 2.5 Pro', desc: 'Razonamiento complejo y redacción completa', badge: 'Pro' },
                    { id: 'Gema 2.5 Flash', desc: 'Respuesta ultra rápida para publicaciones', badge: 'Flash' },
                    { id: 'Gema Multirred', desc: 'Coordinación Facebook + YouTube + TikTok', badge: 'Auto' },
                  ].map((m) => (
                    <button
                      key={m.id}
                      role="option"
                      aria-selected={model === m.id}
                      onClick={() => {
                        setModel(m.id)
                        setModelMenuOpen(false)
                      }}
                      className={`flex w-full items-start gap-2.5 rounded-xl px-3 py-2.5 text-left transition-colors ${
                        model === m.id
                          ? 'bg-[#004a77]/35 text-[#c2e7ff]'
                          : 'text-[#e3e3e3] hover:bg-[#282a2c]'
                      }`}
                    >
                      <GeminiLogo size={18} decorative={true} className="mt-0.5 shrink-0" />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-[#e3e3e3]">{m.id}</span>
                          <span className="rounded bg-[#131314] px-1.5 py-0.2 text-[9px] font-mono text-[#8ab4f8]">{m.badge}</span>
                        </div>
                        <p className="text-[11px] text-[#8e918f] leading-snug mt-0.5">{m.desc}</p>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Indicador de conexión multirred accesible */}
            <div
              className="hidden md:flex items-center gap-1.5 rounded-full border border-[#282a2c] bg-[#1e1f20] px-3 py-1 text-[11px] text-[#c4c7c5]"
              title="3 redes sincronizadas con Super Gema"
              role="status"
              aria-label="Estado: Facebook, YouTube y TikTok sincronizados"
            >
              <span className="h-2 w-2 rounded-full bg-[#81c995] animate-pulse" aria-hidden="true" />
              <span>Facebook · YouTube · TikTok</span>
            </div>

            {/* Botón Actualizar */}
            <button
              onClick={() => handleSend('¿Qué falta publicar y dónde?')}
              className="flex items-center gap-1.5 rounded-full bg-[#1a73e8] px-3.5 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-[#1557b0] transition active:scale-95"
              aria-label="Actualizar estado editorial con Gemini"
            >
              <Sparkles size={13} aria-hidden="true" />
              <span>Actualizar</span>
            </button>

            {/* Botón Reglas */}
            <button
              onClick={() => setShowNotesModal(true)}
              className="flex items-center gap-1.5 rounded-full bg-[#1e1f20] border border-[#282a2c] px-3 py-1.5 text-xs text-[#c4c7c5] hover:bg-[#282a2c] hover:text-white transition"
              aria-label={`Ver reglas permanentes, ${notes.length} activas`}
            >
              <Bookmark size={13} className="text-[#8ab4f8]" aria-hidden="true" />
              <span className="hidden sm:inline">Reglas ({notes.length})</span>
            </button>
          </div>
        </header>

        {/* Banner de Modo Simulación si está activo */}
        {dryRun && (
          <div className="mx-6 my-1 flex items-center justify-between rounded-xl bg-[#1e1f20] px-4 py-2 text-xs text-[#81c995] border border-[#81c995]/20">
            <div className="flex items-center gap-2">
              <ShieldCheck size={14} className="shrink-0" />
              <span>
                <strong>Modo Simulación (DRY_RUN) Activo:</strong> Se validan y simulan las publicaciones sin llamar a las APIs de Facebook ni YouTube reales.
              </span>
            </div>
            <button onClick={handleToggleDryRun} className="underline text-[11px] hover:text-white">
              Cambiar a En Vivo
            </button>
          </div>
        )}

        {/* Contenedor de Mensajes */}
        <div className="flex-1 overflow-y-auto px-4 py-4 lg:px-12 xl:px-24">
          <div className="mx-auto max-w-3xl space-y-7">
            {currentConv?.messages?.length === 0 && (
              <div className="py-20 text-center">
                <div className="mx-auto mb-4 flex justify-center">
                  <div className="flex h-16 w-16 items-center justify-center rounded-3xl bg-[#1e1f20] border border-[#282a2c] shadow-[0_0_24px_rgba(66,133,244,0.18)]">
                    <GeminiLogo size={36} glow={true} title="Google Gemini" />
                  </div>
                </div>
                <h2 className="text-3xl font-medium tracking-tight text-[#e3e3e3]">
                  Hola, <span className="bg-gradient-to-r from-[#4285f4] via-[#9b72cb] to-[#d96570] bg-clip-text text-transparent">Tecate</span>
                </h2>
                <p className="mx-auto mt-2 max-w-md text-sm text-[#8e918f]">
                  ¿Cómo puedo ayudarte hoy con Facebook, YouTube y TikTok?
                </p>
              </div>
            )}

            {currentConv?.messages?.map((msg) => {
              const isUser = msg.role === 'user'

              return (
                <div key={msg.id} className="space-y-2">
                  {/* Mensaje de Usuario: Burbuja redonda en el lateral derecho (#282a2c) */}
                  {isUser ? (
                    <div className="flex justify-end">
                      <div className="max-w-[80%] rounded-[20px] bg-[#282a2c] px-5 py-3 text-[14px] leading-relaxed text-[#e3e3e3] shadow-sm">
                        <p className="whitespace-pre-wrap">{msg.text}</p>
                      </div>
                    </div>
                  ) : (
                    // Mensaje de Gema: Texto directo sobre el fondo (#131314) sin burbuja, exactamente como Gemini
                    <div className="flex items-start gap-3.5">
                      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#1e1f20] border border-[#282a2c] shadow-sm">
                        <GeminiLogo size={18} decorative={true} glow={true} />
                      </div>

                      <div className="flex-1 min-w-0 space-y-3.5">
                        <div className="font-sans text-[14.5px] leading-relaxed text-[#e3e3e3] whitespace-pre-wrap">
                          {msg.text}
                        </div>

                        {/* Tarjeta de Plan Multirred */}
                        {msg.plan && (
                          <PlanCard
                            plan={msg.plan}
                            dryRun={dryRun}
                            onConfirm={handleConfirmPlan}
                            activeJob={activeJobs[msg.plan.plan_id]}
                            onRetryStep={handleRetryStep}
                          />
                        )}

                        {/* Tarjeta de Cancelación */}
                        {msg.cancel && (
                          <CancelCard cancel={msg.cancel} onConfirm={handleConfirmCancel} />
                        )}

                        {/* Tarjeta de «Ya publicado» */}
                        {msg.mark && (
                          <MarkCard mark={msg.mark} onConfirm={handleConfirmMark} />
                        )}

                        {/* Banner de regla aprendida */}
                        {msg.note_learned && (
                          <div className="rounded-2xl border border-[#8ab4f8]/30 bg-[#1e1f20] p-3.5 text-xs text-[#8ab4f8] flex items-start gap-2.5">
                            <Bookmark size={15} className="mt-0.5 shrink-0" />
                            <div>
                              <p className="font-medium">Regla guardada en la memoria permanente</p>
                              <p className="mt-0.5 text-[#e3e3e3]">«{msg.note_learned.text}»</p>
                            </div>
                          </div>
                        )}

                        {/* Fila de Acciones de Gemini debajo de cada respuesta (thumbs up, thumbs down, copy, more) */}
                        <div className="flex items-center gap-1 pt-1 text-[#8e918f]">
                          <button
                            className="rounded-full p-1.5 hover:bg-[#282a2c] hover:text-[#e3e3e3]"
                            title="Buen resultado"
                          >
                            <ThumbsUp size={15} />
                          </button>
                          <button
                            className="rounded-full p-1.5 hover:bg-[#282a2c] hover:text-[#e3e3e3]"
                            title="Mala respuesta"
                          >
                            <ThumbsDown size={15} />
                          </button>
                          <button
                            onClick={() => copyToClipboard(msg.text, msg.id)}
                            className="rounded-full p-1.5 hover:bg-[#282a2c] hover:text-[#e3e3e3]"
                            title="Copiar texto"
                          >
                            {copiedId === msg.id ? <Check size={15} className="text-[#81c995]" /> : <Copy size={15} />}
                          </button>
                          <button
                            className="rounded-full p-1.5 hover:bg-[#282a2c] hover:text-[#e3e3e3]"
                            title="Más opciones"
                          >
                            <MoreHorizontal size={15} />
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )
            })}

            {loading && (
              <div className="flex items-start gap-4">
                <div className="mt-1">
                  <GeminiLogo size={20} className="animate-spin" />
                </div>
                <div className="flex items-center gap-2 text-sm text-[#8e918f]">
                  <Loader2 size={15} className="animate-spin text-[#8ab4f8]" />
                  <span>Gema está pensando…</span>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>
        </div>

        {/* =========================================================================
            BARRA DE ENTRADA INFERIOR ESTILO CAPSULA FLOTANTE DE GEMINI (#1e1f20)
           ========================================================================= */}
        <div className="px-4 pb-4 pt-1 lg:px-12 xl:px-24">
          <div className="mx-auto max-w-3xl space-y-2.5">
            {/* Sugerencias Rápidas */}
            {currentConv?.messages?.length <= 2 && (
              <div className="flex gap-2 overflow-x-auto pb-1 text-xs">
                {STARTER_PROMPTS.map((promptText, i) => (
                  <button
                    key={i}
                    onClick={() => handleSend(promptText)}
                    className="flex shrink-0 items-center gap-1.5 rounded-full bg-[#1e1f20] px-3.5 py-2 text-xs text-[#c4c7c5] hover:bg-[#282a2c] hover:text-[#e3e3e3] transition border border-[#282a2c]"
                  >
                    <span>{promptText}</span>
                  </button>
                ))}
              </div>
            )}

            {/* Cápsula de entrada grande redondeada de Gemini (rounded-[28px], bg-[#1e1f20]) */}
            <div className="relative rounded-[28px] bg-[#1e1f20] p-3 shadow-md border border-[#282a2c] focus-within:bg-[#232427] focus-within:border-[#3c4043] transition">
              <textarea
                ref={textareaRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Preguntarle a Gema…"
                rows={1}
                className="w-full resize-none bg-transparent px-3 py-1 text-[14.5px] text-[#e3e3e3] placeholder-[#8e918f] outline-none"
              />

              <div className="flex items-center justify-between pt-1 px-1">
                <div className="flex items-center gap-1 text-[#8e918f]">
                  <button
                    onClick={() => handleSend('¿Qué toca hoy según el plan?')}
                    className="flex h-8 w-8 items-center justify-center rounded-full hover:bg-[#282a2c] hover:text-[#e3e3e3]"
                    title="Añadir contexto"
                  >
                    <Plus size={18} />
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  {vozOk && (
                    <>
                      <button
                        onClick={toggleVoz}
                        className={`flex h-9 w-9 items-center justify-center rounded-full transition hover:bg-[#282a2c] ${
                          vozOn || hablando ? 'text-[#8ab4f8]' : 'text-[#8e918f]'
                        }`}
                        title={hablando ? 'Callar a Gema' : vozOn ? 'Gema habla: activado (clic para apagar)' : 'Que Gema hable'}
                      >
                        {hablando ? <Square size={15} /> : vozOn ? <Volume2 size={18} /> : <VolumeX size={18} />}
                      </button>
                      <button
                        onClick={handleMic}
                        disabled={transcribiendo || loading}
                        className={`flex h-9 w-9 items-center justify-center rounded-full transition disabled:opacity-40 ${
                          grabando ? 'animate-pulse bg-[#b3261e] text-white' : 'text-[#8e918f] hover:bg-[#282a2c] hover:text-[#e3e3e3]'
                        }`}
                        title={grabando ? 'Terminar de grabar' : transcribiendo ? 'Transcribiendo…' : 'Hablarle a Gema'}
                      >
                        {transcribiendo ? <Loader2 size={17} className="animate-spin" /> : <Mic size={18} />}
                      </button>
                    </>
                  )}
                  {/* Selector de modelo en píldora idéntico al screenshot */}
                  <div className="flex items-center gap-1 rounded-full bg-[#131314] px-3 py-1 text-xs text-[#c4c7c5]">
                    <span>Gemini Automático</span>
                    <ChevronDown size={13} className="text-[#8e918f]" />
                  </div>

                  <button
                    onClick={() => handleSend()}
                    disabled={!input.trim() || loading}
                    className="flex h-9 w-9 items-center justify-center rounded-full bg-[#e3e3e3] text-[#131314] transition hover:bg-white disabled:opacity-30 disabled:hover:bg-[#e3e3e3]"
                    title="Enviar"
                  >
                    <Send size={15} />
                  </button>
                </div>
              </div>
            </div>

            {vozError && <p className="text-center text-[11px] text-[#f2b8b5]">{vozError}</p>}
            <p className="text-center text-[11px] text-[#8e918f]">
              Gema puede mostrar información sobre publicaciones y estadísticas. Confirma siempre antes de publicar.
            </p>
          </div>
        </div>
      </main>

      {/* MODAL DE REGLAS Y NOTAS PERMANENTES (FASE 3.4) */}
      {showNotesModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-[28px] bg-[#1e1f20] border border-[#282a2c] p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#282a2c] pb-3.5">
              <div className="flex items-center gap-2.5">
                <Bookmark size={20} className="text-[#8ab4f8]" />
                <h3 className="text-lg font-medium text-[#e3e3e3]">Memoria permanente de Gema</h3>
              </div>
              <button onClick={() => setShowNotesModal(false)} className="rounded-full p-1 text-[#8e918f] hover:text-white">
                <X size={18} />
              </button>
            </div>

            <p className="mt-2.5 text-xs text-[#8e918f] leading-relaxed">
              Reglas y preferencias que Gema tiene presentes en cada propuesta. Puedes agregar reglas escribiendo en el chat: «Recuerda que…» o directamente aquí.
            </p>

            <form onSubmit={handleAddNote} className="mt-4 flex gap-2">
              <input
                type="text"
                placeholder="Ej: Publicar videos de terror únicamente después de las 21:00 hrs"
                value={newNoteText}
                onChange={(e) => setNewNoteText(e.target.value)}
                className="flex-1 rounded-full bg-[#131314] border border-[#282a2c] px-4 py-2 text-xs text-[#e3e3e3] outline-none focus:border-[#8ab4f8]"
              />
              <button
                type="submit"
                className="rounded-full bg-[#8ab4f8] px-4 py-2 text-xs font-medium text-[#041e49] hover:bg-[#aecbfa]"
              >
                Agregar
              </button>
            </form>

            <div className="mt-4 max-h-64 space-y-2 overflow-y-auto pr-1">
              {notes.length === 0 ? (
                <p className="py-4 text-center text-xs text-[#8e918f]">No hay reglas registradas aún.</p>
              ) : (
                notes.map((n) => (
                  <div
                    key={n.id}
                    className="flex items-center justify-between rounded-2xl bg-[#131314] border border-[#282a2c] p-3 text-xs"
                  >
                    <p className="min-w-0 flex-1 pr-3 leading-relaxed text-[#e3e3e3]">«{n.text}»</p>
                    <button
                      onClick={() => handleDeleteNote(n.id)}
                      className="text-[#8e918f] hover:text-[#f28b82]"
                      title="Eliminar regla"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="mt-5 border-t border-[#282a2c] pt-3 text-right">
              <button
                onClick={() => setShowNotesModal(false)}
                className="rounded-full bg-[#282a2c] px-4 py-1.5 text-xs text-[#c4c7c5] hover:text-white"
              >
                Cerrar
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// -----------------------------------------------------------------------------
// TARJETAS ACCIONABLES CON ESTÉTICA GOOGLE DARK MODE
// -----------------------------------------------------------------------------

function PlanCard({ plan, dryRun, onConfirm, activeJob, onRetryStep }) {
  const [steps, setSteps] = useState(plan.steps || [])
  const [confirmedLocal, setConfirmed] = useState(false)
  const confirmed = confirmedLocal || Boolean(activeJob)
  const jobSteps = activeJob?.steps || []
  const nOk = jobSteps.filter((s) => s.status === 'completed').length
  const nErr = jobSteps.filter((s) => s.status === 'error').length
  const nUnc = jobSteps.filter((s) => s.status === 'unconfirmed').length
  const isRunning = activeJob?.status === 'running'
  const isCompleted = activeJob?.status === 'completed'
  const isWarning = activeJob?.status === 'warning' || activeJob?.status === 'failed'

  function updateStepText(stepId, field, val) {
    setSteps((prev) =>
      prev.map((s) => (s.id === stepId ? { ...s, [field]: val } : s))
    )
  }

  function handleAction() {
    setConfirmed(true)
    onConfirm({ ...plan, steps })
  }

  return (
    <div className="rounded-2xl border border-[#3c4043] bg-[#1e1f20] p-5 shadow-lg">
      <div className="flex items-center justify-between border-b border-[#282a2c] pb-3">
        <div className="flex items-center gap-2">
          <GeminiLogo size={18} />
          <span className="text-sm font-medium text-[#e3e3e3]">Propuesta de Plan Multirred</span>
        </div>
        {dryRun && (
          <span className="rounded-full bg-[#81c995]/15 border border-[#81c995]/30 px-2.5 py-0.5 text-[10px] font-medium text-[#81c995] uppercase">
            Simulación DRY_RUN
          </span>
        )}
      </div>

      <p className="mt-2.5 text-xs text-[#c4c7c5] leading-relaxed">{plan.summary}</p>
      {jobSteps.length > 0 && (
        <p className="mt-1 text-[11px] text-[#8e918f]">
          {nOk} de {jobSteps.length} listos · {nErr} con error · {nUnc} sin confirmar
        </p>
      )}
      {activeJob?.pollError && <p className="mt-1 text-[11px] text-[#fdd663]">{activeJob.pollError}</p>}

      {/* Lista de Pasos editables */}
      <div className="mt-4 space-y-3">
        {steps.map((st, idx) => {
          const cfg0 = RED_ICONS[st.red] || RED_ICONS.facebook
          const cfg = st.red === 'tiktok' && st.tiktok_cuenta ? { ...cfg0, label: 'TikTok' } : cfg0
          const Icon = cfg.icon
          const jobStep = activeJob?.steps?.find((js) => js.id === `step_${idx + 1}`)

          return (
            <div key={st.id} className="rounded-xl border border-[#282a2c] bg-[#131314] p-3.5 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <div className="flex items-center gap-2">
                  <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${cfg.color}`}>
                    <Icon size={11} /> {cfg.label}
                  </span>
                  <span className="font-medium text-[#e3e3e3]">{st.pagina}</span>
                  {st.content_type === 'historia' && (
                    <span className="text-[10px] text-[#c2e7ff]">📸 Historia{st.story_media_type ? ` (${st.story_media_type})` : ''}</span>
                  )}
                  {st.banco && (
                    <span className="text-[10px] text-[#c2e7ff]">🏦 Historia del banco</span>
                  )}
                  {st.collab_page_name && (
                    <span className="text-[10px] text-[#fdd663]">
                      🤝 Reel con colaborador: {st.collab_page_name}
                    </span>
                  )}
                </div>

                <div className="text-[10px] text-[#8e918f]">
                  {st.mode === 'now'
                    ? 'Ahora mismo (real)'
                    : st.scheduled_at
                      ? new Date(st.scheduled_at).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
                      : 'Sin hora'}
                </div>
              </div>

              {/* Título y descripción editables en la tarjeta antes de confirmar */}
              {!confirmed ? (
                <div className="space-y-1.5 pt-1">
                  <input
                    type="text"
                    value={st.title || ''}
                    onChange={(e) => updateStepText(st.id, 'title', e.target.value)}
                    placeholder="Título de la publicación…"
                    className="w-full rounded-lg border border-[#282a2c] bg-[#1e1f20] px-3 py-1.5 text-xs text-[#e3e3e3] focus:border-[#8ab4f8] outline-none"
                  />
                  {st.description !== undefined && st.content_type !== 'historia' && (
                    <textarea
                      value={st.description}
                      onChange={(e) => updateStepText(st.id, 'description', e.target.value)}
                      placeholder="Texto del post / hashtags…"
                      rows={2}
                      className="w-full rounded-lg border border-[#282a2c] bg-[#1e1f20] px-3 py-1.5 text-xs text-[#e3e3e3] focus:border-[#8ab4f8] outline-none resize-none"
                    />
                  )}
                </div>
              ) : (
                <div className="pt-1">
                  <p className="font-medium text-xs text-[#e3e3e3]">{st.title}</p>
                  {st.description && <p className="text-[11px] text-[#8e918f] line-clamp-2 mt-0.5">{st.description}</p>}
                </div>
              )}

              {/* Avance del paso en vivo si está ejecutándose */}
              {jobStep && (
                <div className="flex items-center justify-between border-t border-[#282a2c] pt-2 text-[11px]">
                  <div className="flex items-center gap-1.5">
                    {jobStep.status === 'completed' && <CheckCircle2 size={13} className="text-[#81c995]" />}
                    {jobStep.status === 'publishing' && <Loader2 size={13} className="animate-spin text-[#8ab4f8]" />}
                    {jobStep.status === 'validating' && <RefreshCw size={13} className="animate-spin text-[#c2e7ff]" />}
                    {jobStep.status === 'error' && <AlertTriangle size={13} className="text-[#f28b82]" />}
                    {jobStep.status === 'unconfirmed' && <AlertTriangle size={13} className="text-[#fdd663]" />}
                    {jobStep.status === 'pending' && <Clock3 size={13} className="text-[#8e918f]" />}

                    <span className={jobStep.status === 'error' ? 'text-[#f28b82]' : jobStep.status === 'unconfirmed' ? 'text-[#fdd663]' : 'text-[#e3e3e3]'}>
                      {jobStep.message}
                    </span>
                  </div>

                  {(jobStep.status === 'error' || jobStep.status === 'unconfirmed') && (
                    <button
                      onClick={() => onRetryStep(activeJob.id, jobStep.id)}
                      className="rounded-full bg-[#f28b82]/20 px-2.5 py-0.5 text-[10px] text-[#f28b82] hover:bg-[#f28b82]/30"
                    >
                      {jobStep.status === 'unconfirmed' ? 'Ya revisé: reintentar' : 'Reintentar paso'}
                    </button>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>

      {/* Botón de Confirmación */}
      <div className="mt-5 border-t border-[#282a2c] pt-3.5 flex items-center justify-between">
        <span className="text-xs text-[#8e918f]">
          {isCompleted
            ? (activeJob?.dry_run
              ? '✓ Simulación terminada: no se publicó nada en las redes.'
              : '✓ Todas las publicaciones quedaron confirmadas.')
            : isRunning
            ? 'En curso: cada paso se actualiza aquí en vivo.'
            : isWarning
            ? 'Terminó, pero hay pasos con error o sin confirmar: revísalos arriba.'
            : 'Revisa los textos y confirma cuando estés de acuerdo.'}
        </span>

        {!confirmed ? (
          <button
            onClick={handleAction}
            className="flex items-center gap-1.5 rounded-full bg-[#8ab4f8] px-4 py-2 text-xs font-medium text-[#041e49] hover:bg-[#aecbfa] transition shadow"
          >
            <Check size={14} /> Confirmar y ejecutar plan
          </button>
        ) : (
          <div className="flex items-center gap-2 text-xs text-[#81c995]">
            {isRunning && <Loader2 size={14} className="animate-spin" />}
            <span>{isCompleted ? 'Completado' : isRunning ? 'Ejecutando…' : 'En proceso'}</span>
          </div>
        )}
      </div>
    </div>
  )
}

function MarkCard({ mark, onConfirm }) {
  const [state, setState] = useState('idle') // idle | working | done

  async function handleAction() {
    setState('working')
    const ok = await onConfirm(mark.mark_id)
    setState(ok ? 'done' : 'idle')
  }

  return (
    <div className="rounded-2xl border border-[#8ab4f8]/30 bg-[#1e1f20] p-5 shadow-lg">
      <div className="flex items-center gap-2 border-b border-[#282a2c] pb-3">
        <CheckCircle2 size={16} className="text-[#8ab4f8]" />
        <span className="text-sm font-medium text-[#8ab4f8]">Confirmar «Ya publicado»</span>
      </div>

      <p className="mt-2.5 text-xs text-[#c4c7c5] leading-relaxed">{mark.summary}</p>

      <div className="mt-3 space-y-2">
        {mark.items?.map((it) => (
          <div key={it.id} className="rounded-xl border border-[#282a2c] bg-[#131314] p-3 text-xs flex justify-between items-center">
            <div>
              <p className="font-medium text-[#e3e3e3]">{it.title}</p>
              <p className="text-[10px] text-[#8e918f]">{it.pagina}</p>
            </div>
            <span className="text-[10px] text-[#8ab4f8]">{it.red}</span>
          </div>
        ))}
      </div>

      <div className="mt-4 border-t border-[#282a2c] pt-3 flex justify-end">
        {state === 'done' ? (
          <span className="text-xs text-[#81c995]">✓ Marcado como publicado</span>
        ) : (
          <button
            onClick={handleAction}
            disabled={state === 'working'}
            className="rounded-full bg-[#8ab4f8] px-4 py-1.5 text-xs font-medium text-[#062e6f] hover:bg-[#aecbfa] disabled:opacity-60"
          >
            {state === 'working' ? 'Marcando…' : 'Confirmar marca'}
          </button>
        )}
      </div>
    </div>
  )
}

function CancelCard({ cancel, onConfirm }) {
  const [confirmed, setConfirmed] = useState(false)

  function handleAction() {
    setConfirmed(true)
    onConfirm(cancel.cancel_id)
  }

  return (
    <div className="rounded-2xl border border-[#f28b82]/30 bg-[#1e1f20] p-5 shadow-lg">
      <div className="flex items-center gap-2 border-b border-[#282a2c] pb-3">
        <AlertTriangle size={16} className="text-[#f28b82]" />
        <span className="text-sm font-medium text-[#f28b82]">Confirmar Cancelación Programada</span>
      </div>

      <p className="mt-2.5 text-xs text-[#c4c7c5] leading-relaxed">{cancel.summary}</p>

      <div className="mt-3 space-y-2">
        {cancel.items?.map((it) => (
          <div key={it.id} className="rounded-xl border border-[#282a2c] bg-[#131314] p-3 text-xs flex justify-between items-center">
            <div>
              <p className="font-medium text-[#e3e3e3]">{it.title}</p>
              <p className="text-[10px] text-[#8e918f]">{it.pagina} · {it.red}</p>
            </div>
            <span className="text-[10px] text-[#fdd663]">{it.scheduled_at}</span>
          </div>
        ))}
      </div>

      <div className="mt-4 border-t border-[#282a2c] pt-3 flex justify-end">
        {!confirmed ? (
          <button
            onClick={handleAction}
            className="rounded-full bg-[#f28b82] px-4 py-1.5 text-xs font-medium text-[#5c0000] hover:bg-[#f6aea9]"
          >
            Confirmar cancelación
          </button>
        ) : (
          <span className="text-xs text-[#81c995]">✓ Cancelación procesada</span>
        )}
      </div>
    </div>
  )
}
