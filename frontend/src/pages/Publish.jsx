import { useEffect, useRef, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { UploadCloud, CheckCircle2, XCircle, Music2, X } from 'lucide-react'
import { getAccounts, publish } from '../api.js'
import PageHeader from '../PageHeader.jsx'

const Panel = ({ title, children }) => (
  <section className="bg-panel border border-panel-line p-5 mb-5 lg:p-6">
    <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-aqua mb-4">{title}</p>
    {children}
  </section>
)

const fieldClass =
  'w-full bg-bg border border-panel-line text-paper px-3 py-2.5 font-mono text-sm mb-4 ' +
  'focus:outline-none focus:border-amber placeholder:text-muted/60'

const CONTENT_TYPES = [
  ['video', 'Video'],
  ['imagen', 'Imagen'],
  ['historia', 'Historia'],
]

function defaultScheduleTime() {
  const d = new Date(Date.now() + 15 * 60000)
  return d.toISOString().slice(0, 16)
}

export default function Publish() {
  const [accounts, setAccounts] = useState([])
  const [accountIndex, setAccountIndex] = useState(0)
  const [accountsError, setAccountsError] = useState('')
  const [publisher, setPublisher] = useState(() => localStorage.getItem('eter_publisher_name') || '')
  const [contentType, setContentType] = useState('video') // video | imagen | historia
  const [storyMediaType, setStoryMediaType] = useState('video') // video | foto (solo si contentType=historia)
  const [file, setFile] = useState(null)
  const [musicFile, setMusicFile] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [description, setDescription] = useState('')
  const [mode, setMode] = useState('now')
  const [scheduleTime, setScheduleTime] = useState('')
  const [progress, setProgress] = useState(0)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState(null)
  const [collaboratorId, setCollaboratorId] = useState('')
  const fileInputRef = useRef(null)

  const isStory = contentType === 'historia'
  const isStoryVideo = isStory && storyMediaType === 'video'
  const acceptsVideo = contentType === 'video' || isStoryVideo
  const fileAccept = acceptsVideo ? 'video/*' : 'image/*'
  // La música solo aplica cuando lo que se sube es una imagen (Imagen normal
  // o Historia de foto): el backend la convierte en video con audio vía ffmpeg.
  const isImagePrimary = contentType === 'imagen' || (isStory && storyMediaType === 'foto')
  const musicInputRef = useRef(null)

  useEffect(() => {
    getAccounts()
      .then((list) => {
        setAccounts(list)
        if (!list.length) setAccountsError('No se encontraron cuentas en el .env')
      })
      .catch(() => setAccountsError('No se pudo contactar al servidor local (¿arrancaste el .bat?)'))
  }, [])

  useEffect(() => {
    localStorage.setItem('eter_publisher_name', publisher)
  }, [publisher])

  function resetMedia() {
    setFile(null)
    setMusicFile(null)
  }

  function handleContentTypeChange(nextType) {
    setContentType(nextType)
    resetMedia()
    if (nextType === 'historia') setMode('now')
  }

  function handleStoryMediaTypeChange(nextType) {
    setStoryMediaType(nextType)
    resetMedia()
  }

  function handleModeChange(nextMode) {
    setMode(nextMode)
    if (nextMode === 'later' && !scheduleTime) {
      setScheduleTime(defaultScheduleTime())
    }
  }

  const account = accounts[accountIndex]
  const tokenStatus = !accounts.length
    ? { ok: false, label: accountsError || 'Cargando cuentas…' }
    : !account?.id || !account?.has_token
      ? { ok: false, label: 'Falta ID o token de esta cuenta en el .env.' }
      : { ok: true, label: 'Credenciales cargadas ✓' }

  function handleFile(f) {
    if (f) setFile(f)
  }

  async function handleSubmit() {
    setStatus(null)
    if (!tokenStatus.ok) return setStatus({ ok: false, message: tokenStatus.label })
    if (!file) return setStatus({ ok: false, message: 'Selecciona o arrastra un archivo primero.' })
    if (!publisher.trim()) return setStatus({ ok: false, message: 'Escribe quién está publicando.' })

    if (mode === 'later' && !isStory) {
      const scheduledUnix = Math.floor(new Date(scheduleTime).getTime() / 1000)
      const minAllowed = Math.floor(Date.now() / 1000) + 600
      if (!scheduleTime || scheduledUnix < minAllowed) {
        return setStatus({ ok: false, message: 'La fecha debe ser al menos 10 minutos en el futuro.' })
      }
    }

    const formData = new FormData()
    formData.append('source', file)
    formData.append('description', isStory ? '' : description)
    formData.append('account_index', accountIndex)
    formData.append('publisher', publisher)
    formData.append('content_type', contentType)
    if (isStory) formData.append('story_media_type', storyMediaType)
    formData.append('mode', isStory ? 'now' : mode)
    if (!isStory && mode === 'later') formData.append('scheduled_time', scheduleTime)
    if (isImagePrimary && musicFile) formData.append('music', musicFile)
    const collab = contentType === 'video' ? accounts.find((a) => a.id === collaboratorId && a.id !== account?.id) : null
    if (collab) formData.append('collaborator', collab.name)

    setBusy(true)
    setProgress(0)
    try {
      const resp = await publish(formData, setProgress)
      const label = isStory ? 'Historia' : contentType === 'imagen' ? 'Imagen' : 'Video'
      const collabNote = resp.collaborator
        ? resp.status === 'scheduled'
          ? ` Invitación a ${resp.collaborator}: se enviará cuando el Reel se publique.`
          : resp.collab_ok
            ? ` Invitación de colaboración enviada a ${resp.collaborator} (debe aceptarla).`
            : ` Pero la invitación a ${resp.collaborator} falló: ${resp.collab_error || 'error desconocido'}. Se puede reenviar desde la Biblioteca.`
        : ''
      setStatus({
        ok: true,
        message:
          (resp.status === 'scheduled'
            ? `${label} programado. ID: ${resp.fb_id} — se publicará el ${new Date(scheduleTime).toLocaleString()}`
            : `${label} publicado correctamente. ID: ${resp.fb_id}`) + collabNote,
      })
      setCollaboratorId('')
      setFile(null)
      setMusicFile(null)
      setDescription('')
    } catch (err) {
      setStatus({ ok: false, message: err.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Publicación manual"
        title="Comparte algo nuevo"
        description="Configura el contenido, revisa sus detalles y publícalo ahora o déjalo listo para el mejor momento."
      />
      {/* Dos columnas en pantallas anchas: izquierda = cuenta, tipo, archivo
          y música; derecha = texto/programación, botón y estado. */}
      <div className="lg:grid lg:grid-cols-2 lg:gap-x-6 lg:items-start">
      <div className="min-w-0">
      <Panel title="Cuenta">
        <label className="block text-sm text-muted mb-1.5" htmlFor="account">Página</label>
        <select
          id="account"
          className={`${fieldClass} appearance-none`}
          value={accountIndex}
          onChange={(e) => setAccountIndex(Number(e.target.value))}
        >
          {accounts.map((a, i) => (
            <option key={a.id} value={i}>{a.name}</option>
          ))}
        </select>
        <p className={`font-mono text-xs mb-3 ${tokenStatus.ok ? 'text-ok' : 'text-[#E8A0A0]'}`}>
          {tokenStatus.label}
        </p>
        {contentType === 'video' && accounts.length > 1 && (
          <>
            <label className="block text-sm text-muted mb-1.5" htmlFor="collaborator">Colaboración con (opcional, solo Reels)</label>
            <select
              id="collaborator"
              className={`${fieldClass} appearance-none`}
              value={collaboratorId}
              onChange={(e) => setCollaboratorId(e.target.value)}
            >
              <option value="">Sin colaboración</option>
              {accounts.filter((a) => a.id !== account?.id).map((a) => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))}
            </select>
          </>
        )}
        <label className="block text-sm text-muted mb-1.5" htmlFor="publisher">Publicado por</label>
        <input
          id="publisher"
          className={fieldClass}
          style={{ marginBottom: 0 }}
          placeholder="Tu nombre..."
          value={publisher}
          onChange={(e) => setPublisher(e.target.value)}
        />
      </Panel>

      <Panel title="Tipo de publicación">
        <div className="flex border border-panel-line mb-4">
          {CONTENT_TYPES.map(([val, label]) => (
            <button
              key={val}
              type="button"
              onClick={() => handleContentTypeChange(val)}
              className={`flex-1 py-2.5 font-mono text-xs uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
                contentType === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <AnimatePresence>
          {isStory && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              className="overflow-hidden"
            >
              <p className="text-sm text-muted mb-1.5">¿Foto o video?</p>
              <div className="flex border border-panel-line mb-1">
                {[['video', 'Video (máx. 60s)'], ['foto', 'Foto']].map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => handleStoryMediaTypeChange(val)}
                    className={`flex-1 py-2 font-mono text-xs uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
                      storyMediaType === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <p className="font-mono text-[11px] text-amber-dim mb-4">
                Las historias se publican de inmediato: Facebook no permite programarlas ni ponerles descripción vía API.
              </p>
            </motion.div>
          )}
        </AnimatePresence>
      </Panel>

      <Panel title="Archivo">
        <div
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={(e) => { e.preventDefault(); setDragging(false) }}
          onDrop={(e) => {
            e.preventDefault()
            setDragging(false)
            handleFile(e.dataTransfer.files[0])
          }}
          className={`border border-dashed p-10 text-center cursor-pointer transition-colors ${
            dragging ? 'border-amber bg-amber/5' : file ? 'border-ok border-solid' : 'border-panel-line'
          }`}
        >
          <UploadCloud size={22} className="mx-auto mb-2 text-muted" />
          {file ? (
            <>
              <p className="font-mono text-sm break-all">{file.name}</p>
              <p className="text-muted text-sm mt-1">{(file.size / (1024 * 1024)).toFixed(1)} MB</p>
            </>
          ) : (
            <p className="text-muted text-sm">
              Arrastra {acceptsVideo ? 'el video' : 'la imagen'} aquí, o haz clic para elegirla
            </p>
          )}
          <input
            ref={fileInputRef}
            type="file"
            accept={fileAccept}
            className="hidden"
            onChange={(e) => handleFile(e.target.files[0])}
          />
        </div>
      </Panel>

      <AnimatePresence>
        {isImagePrimary && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden"
          >
            <Panel title="Música (opcional)">
              <p className="font-mono text-[11px] text-muted mb-4">
                Si le pones una pista, la imagen se convierte en video con esa música de fondo antes de publicarse.
              </p>
              {musicFile ? (
                <div className="flex items-center justify-between border border-panel-line px-3 py-2.5">
                  <span className="flex items-center gap-2 font-mono text-sm text-paper truncate">
                    <Music2 size={16} className="text-amber shrink-0" />
                    <span className="truncate">{musicFile.name}</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setMusicFile(null)
                      if (musicInputRef.current) musicInputRef.current.value = ''
                    }}
                    className="text-muted hover:text-paper shrink-0 ml-2"
                  >
                    <X size={16} />
                  </button>
                </div>
              ) : (
                <div
                  onClick={() => musicInputRef.current?.click()}
                  className="border border-dashed border-panel-line p-5 text-center cursor-pointer hover:border-amber/60 transition-colors"
                >
                  <Music2 size={18} className="mx-auto mb-2 text-muted" />
                  <p className="text-muted text-sm">Haz clic para elegir una pista (mp3, wav...)</p>
                </div>
              )}
              <input
                ref={musicInputRef}
                type="file"
                accept="audio/*"
                className="hidden"
                onChange={(e) => setMusicFile(e.target.files[0] || null)}
              />
            </Panel>
          </motion.div>
        )}
      </AnimatePresence>

      </div>
      <div className="min-w-0">
      <Panel title="Publicación">
        {!isStory && (
          <>
            <label className="block text-sm text-muted mb-1.5" htmlFor="desc">Descripción</label>
            <textarea
              id="desc"
              className={`${fieldClass} min-h-20 resize-y font-grot text-[15px]`}
              placeholder="Texto que acompaña la publicación..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </>
        )}

        {!isStory && (
          <div className="flex border border-panel-line mb-4">
            {[['now', 'Publicar ahora'], ['later', 'Programar']].map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => handleModeChange(val)}
                className={`flex-1 py-2.5 font-mono text-xs uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
                  mode === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}

        <AnimatePresence>
          {!isStory && mode === 'later' && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              className="overflow-hidden"
            >
              <label className="block text-sm text-muted mb-1.5" htmlFor="schedule">Fecha y hora de publicación</label>
              <input
                id="schedule"
                type="datetime-local"
                className={fieldClass}
                value={scheduleTime}
                onChange={(e) => setScheduleTime(e.target.value)}
              />
              <p className="font-mono text-[11px] text-amber-dim -mt-3 mb-4">
                Debe ser al menos 10 minutos en el futuro. Facebook rechaza fechas fuera de su ventana permitida.
              </p>
            </motion.div>
          )}
        </AnimatePresence>

        {isStory && (
          <p className="font-mono text-xs text-muted">
            Esta historia se publicará de inmediato en {account?.name || 'la página seleccionada'}, sin texto ni programación.
          </p>
        )}
      </Panel>

      <button
        onClick={handleSubmit}
        disabled={busy}
        className="w-full bg-amber disabled:bg-amber-dim disabled:text-[#4A3D22] text-[#1A1500] font-grot font-bold text-lg tracking-tight py-3.5 hover:enabled:bg-[#F0B25A] transition-colors"
      >
        {busy
          ? (progress < 100 ? `Subiendo… ${progress}%` : 'Publicando en Facebook…')
          : isStory
            ? `Publicar historia de ${storyMediaType === 'video' ? 'video' : 'foto'}${isImagePrimary && musicFile ? ' con música' : ''}`
            : contentType === 'imagen'
              ? `Subir imagen${musicFile ? ' con música' : ''}`
              : 'Subir video'}
      </button>

      {busy && (
        <div className="mt-4">
          <div className="h-1.5 bg-bg border border-panel-line">
            <div className="h-full bg-amber transition-all duration-150" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}

      <AnimatePresence>
        {status && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className={`mt-4 flex gap-2 items-start px-4 py-3.5 font-mono text-sm border-l-2 ${
              status.ok
                ? 'bg-ok/10 border-ok text-ok'
                : 'bg-rec/10 border-rec text-[#E8A0A0]'
            }`}
          >
            {status.ok ? <CheckCircle2 size={16} className="shrink-0 mt-0.5" /> : <XCircle size={16} className="shrink-0 mt-0.5" />}
            <span>{status.message}</span>
          </motion.div>
        )}
      </AnimatePresence>
      </div>
      </div>
    </div>
  )
}
