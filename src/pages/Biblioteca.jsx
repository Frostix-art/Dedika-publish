import { useCallback, useEffect, useMemo, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { FolderOpen, RefreshCw, ExternalLink, Trash2 } from 'lucide-react'
import { getAccounts, getLibrary, scheduleLibraryItem, deleteLibraryItem, syncLibraryDrive } from '../api.js'
import PageHeader from '../PageHeader.jsx'

const Panel = ({ title, right, children }) => (
  <section className="bg-panel border border-panel-line p-5 mb-5 lg:p-6">
    <div className="flex items-center justify-between mb-4">
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-aqua">{title}</p>
      {right}
    </div>
    {children}
  </section>
)

const fieldClass =
  'w-full bg-bg border border-panel-line text-paper px-3 py-2.5 font-mono text-sm mb-3 ' +
  'focus:outline-none focus:border-amber placeholder:text-muted/60'

const CONTENT_TYPES = [
  ['video', 'Video'],
  ['imagen', 'Imagen'],
  ['historia', 'Historia'],
]

function fmt(dtStr) {
  if (!dtStr) return '—'
  const d = new Date(dtStr)
  return Number.isNaN(d.getTime()) ? dtStr : d.toLocaleString()
}

function ScheduleForm({ item, onDone, accounts = [], currentAccountId = null }) {
  const [collaboratorId, setCollaboratorId] = useState('')
  const [contentType, setContentType] = useState(item.media_type === 'video' ? 'video' : 'imagen')
  const [storyMediaType, setStoryMediaType] = useState(item.media_type === 'video' ? 'video' : 'foto')
  const [description, setDescription] = useState('')
  const [mode, setMode] = useState('now')
  const [scheduleTime, setScheduleTime] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const isStory = contentType === 'historia'

  async function submit() {
    setError('')
    if (mode === 'later' && !scheduleTime) {
      setError('Elige fecha y hora.')
      return
    }
    setBusy(true)
    try {
      const collab = contentType === 'video'
        ? accounts.find((a) => a.id === collaboratorId && a.id !== currentAccountId)
        : null
      await scheduleLibraryItem(item.id, {
        content_type: contentType,
        story_media_type: isStory ? storyMediaType : null,
        description: isStory ? '' : description,
        mode,
        scheduled_at: mode === 'later' ? scheduleTime : null,
        collaborator: collab ? collab.name : null,
      })
      onDone()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-3 pt-3 border-t border-panel-line">
      <div className="flex border border-panel-line mb-3">
        {CONTENT_TYPES.map(([val, label]) => (
          <button key={val} type="button" onClick={() => setContentType(val)}
            className={`flex-1 py-2 font-mono text-[11px] uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
              contentType === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
            }`}>
            {label}
          </button>
        ))}
      </div>

      {isStory && (
        <div className="flex border border-panel-line mb-3">
          {[['video', 'Video (60s)'], ['foto', 'Foto']].map(([val, label]) => (
            <button key={val} type="button" onClick={() => setStoryMediaType(val)}
              className={`flex-1 py-2 font-mono text-[11px] uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
                storyMediaType === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
              }`}>
              {label}
            </button>
          ))}
        </div>
      )}

      {!isStory && (
        <textarea className={`${fieldClass} min-h-16 resize-y`} placeholder="Descripción..."
          value={description} onChange={(e) => setDescription(e.target.value)} />
      )}

      {contentType === 'video' && accounts.length > 1 && (
        <>
          <label className="block font-mono text-[11px] uppercase tracking-wider text-muted mb-1.5">
            Colaboración con (opcional, solo Reels)
          </label>
          <select className={`${fieldClass} appearance-none`} value={collaboratorId}
            onChange={(e) => setCollaboratorId(e.target.value)}>
            <option value="">Sin colaboración</option>
            {accounts.filter((a) => a.id !== currentAccountId).map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
        </>
      )}

      <div className="flex border border-panel-line mb-3">
        {[['now', 'Publicar ahora'], ['later', 'Programar']].map(([val, label]) => (
          <button key={val} type="button" onClick={() => setMode(val)}
            className={`flex-1 py-2 font-mono text-[11px] uppercase tracking-wider border-r last:border-r-0 border-panel-line transition-colors ${
              mode === val ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'
            }`}>
            {label}
          </button>
        ))}
      </div>

      {mode === 'later' && (
        <input type="datetime-local" className={fieldClass} value={scheduleTime}
          onChange={(e) => setScheduleTime(e.target.value)} />
      )}

      {isStory && mode === 'later' && (
        <p className="font-mono text-[10px] text-amber-dim -mt-2 mb-3">
          Facebook no programa historias: quedará esperando en esta PC y se publicará sola a esa hora
          (la PC y el servidor deben seguir encendidos).
        </p>
      )}

      {error && <p className="font-mono text-xs text-[#E8A0A0] mb-2">{error}</p>}

      <button onClick={submit} disabled={busy}
        className="w-full bg-amber disabled:bg-amber-dim text-[#1A1500] font-mono text-xs uppercase tracking-wider py-2.5 hover:enabled:bg-[#F0B25A] transition-colors">
        {busy ? 'Guardando…' : mode === 'now' ? 'Publicar ahora' : 'Programar'}
      </button>
    </div>
  )
}

function LibraryItem({ item, expandable, onChanged, accounts = [], currentAccountId = null }) {
  const [open, setOpen] = useState(false)
  const isPending = item.status === 'pendiente' || item.status === 'fallido'

  return (
    <div className="bg-bg border border-panel-line p-3.5 mb-2.5 last:mb-0">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-sm break-all">{item.file_name}</p>
          <p className="font-mono text-[11px] text-muted mt-0.5">
            {item.media_type === 'video' ? 'Video' : 'Imagen'}
            {item.status === 'pendiente' && ` · agregado ${fmt(item.added_at)}`}
            {item.status === 'programado' &&
              ` · programado para ${fmt(item.scheduled_at)} (${item.schedule_kind === 'nativo' ? 'Facebook' : 'esta PC'})`}
            {item.status === 'publicado' && ` · publicado ${fmt(item.published_at)}`}
            {item.status === 'fallido' && ` · falló: ${item.error_message || 'error desconocido'}`}
            {item.en_otra_pc && ` · archivo en ${item.owner_pc || 'la otra PC'}`}
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {item.status === 'publicado' && item.fb_post_id && (
            <a href={`https://www.facebook.com/${item.fb_post_id}`} target="_blank" rel="noopener noreferrer"
              className="text-amber">
              <ExternalLink size={15} />
            </a>
          )}
          {isPending && expandable && item.en_otra_pc && (
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted border border-panel-line px-2 py-1">
              En la otra PC
            </span>
          )}
          {isPending && expandable && !item.en_otra_pc && (
            <button onClick={() => setOpen((v) => !v)}
              className="font-mono text-[11px] uppercase tracking-wider border border-panel-line px-2.5 py-1.5 text-muted hover:text-amber hover:border-amber transition-colors">
              {open ? 'Cerrar' : 'Programar'}
            </button>
          )}
          {isPending && (
            <button onClick={() => deleteLibraryItem(item.id).then(onChanged)}
              className="text-muted hover:text-[#E8A0A0] transition-colors">
              <Trash2 size={15} />
            </button>
          )}
        </div>
      </div>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <ScheduleForm item={item} accounts={accounts} currentAccountId={currentAccountId}
              onDone={() => { setOpen(false); onChanged() }} />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function Biblioteca() {
  const [accounts, setAccounts] = useState([])
  const [accountIndex, setAccountIndex] = useState(0)
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [syncing, setSyncing] = useState(false)
  const [syncMsg, setSyncMsg] = useState('')

  useEffect(() => { getAccounts().then(setAccounts).catch(() => {}) }, [])

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      setItems(await getLibrary(accountIndex))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [accountIndex])

  // Lee Drive ahora (sin esperar el ciclo de 5 minutos) y luego recarga la lista.
  const escanear = useCallback(async () => {
    setSyncing(true)
    setSyncMsg('')
    let fallo = ''
    try {
      const r = await syncLibraryDrive()
      if (r.message) setSyncMsg(r.message)
      else if (r.nuevos || r.actualizados) setSyncMsg(`Drive leido: ${r.nuevos} nuevo(s), ${r.actualizados} actualizado(s).`)
      else setSyncMsg('Drive leido: sin videos nuevos. Si acabas de subir uno, espera 20 segundos y vuelve a pulsar.')
    } catch (err) {
      fallo = err.message
    }
    await refresh()
    if (fallo) setError(fallo)
    setSyncing(false)
  }, [refresh])

  useEffect(() => {
    if (!accounts.length) return undefined
    const timer = window.setTimeout(() => { void refresh() }, 0)
    return () => window.clearTimeout(timer)
  }, [accounts.length, refresh])

  const account = accounts[accountIndex]
  const pendientes = useMemo(() => items.filter((i) => i.status === 'pendiente' || i.status === 'fallido'), [items])
  const programados = useMemo(() => items.filter((i) => i.status === 'programado'), [items])
  const publicados = useMemo(() => items.filter((i) => i.status === 'publicado'), [items])

  return (
    <div>
      <PageHeader
        eyebrow="Contenido"
        title="Biblioteca editorial"
        description="Todo tu material disponible, programado y publicado en un solo espacio para que Gema y tú trabajen sobre el mismo contexto."
        action={
          <button onClick={refresh} disabled={loading}
            className="flex items-center gap-2 rounded-lg bg-amber px-3.5 py-2.5 font-mono text-[10px] uppercase tracking-wider text-[#102117] hover:bg-[#a8efb0] disabled:opacity-50">
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Actualizar biblioteca
          </button>
        }
      />
      <Panel
        title="Página"
        right={
          <button onClick={escanear} disabled={loading || syncing}
            title="Lee Drive ahora, sin esperar los 5 minutos del escaneo automatico"
            className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-muted hover:text-amber transition-colors disabled:opacity-50">
            <RefreshCw size={13} className={loading || syncing ? 'animate-spin' : ''} /> Escanear
          </button>
        }
      >
        <select className={`${fieldClass} appearance-none mb-0`} value={accountIndex}
          onChange={(e) => setAccountIndex(Number(e.target.value))}>
          {accounts.map((a, i) => <option key={a.id} value={i}>{a.name}</option>)}
        </select>
        {account && (
          <p className="font-mono text-[11px] text-amber-dim mt-2 flex items-center gap-1.5">
            <FolderOpen size={12} /> media/library/{account.name}/pendientes — deja ahí los archivos de esta página
          </p>
        )}
      </Panel>

      {syncMsg && <p className="font-mono text-xs text-amber-dim mb-4">{syncMsg}</p>}
      {error && <p className="font-mono text-sm text-[#E8A0A0] mb-4">{error}</p>}

      {/* Pendientes / Programados / Publicados en tres columnas cuando la
          pantalla es ancha; en pantallas chicas se apilan como antes. */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-x-5 items-start">
      <Panel title={`Pendientes (${pendientes.length})`}>
        {pendientes.length === 0 && (
          <p className="font-mono text-xs text-muted">Nada pendiente. Deja archivos en la carpeta y presiona Escanear.</p>
        )}
        {pendientes.map((item) => <LibraryItem key={item.id} item={item} expandable onChanged={refresh}
          accounts={accounts} currentAccountId={account?.id ?? null} />)}
      </Panel>

      <Panel title={`Programados (${programados.length})`}>
        {programados.length === 0 && <p className="font-mono text-xs text-muted">Nada programado todavía.</p>}
        {programados.map((item) => <LibraryItem key={item.id} item={item} onChanged={refresh} />)}
      </Panel>

      <Panel title={`Publicados (${publicados.length})`}>
        {publicados.length === 0 && (
          <p className="font-mono text-xs text-muted">Todavía no hay publicaciones desde la biblioteca.</p>
        )}
        {publicados.slice(0, 20).map((item) => <LibraryItem key={item.id} item={item} onChanged={refresh} />)}
      </Panel>
      </div>
    </div>
  )
}
