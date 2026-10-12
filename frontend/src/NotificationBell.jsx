import { useEffect, useRef, useState } from 'react'
import { Bell, ExternalLink, Check, Undo2 } from 'lucide-react'
import { getCollabNotifications, markCollabAccepted, undoCollabAccepted, thumbUrl } from './api.js'

// Campanita de notificaciones: invitaciones de colaboración de Reels.
// Pendientes arriba; las ya aceptadas quedan abajo con botón "Deshacer".
export default function NotificationBell() {
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const boxRef = useRef(null)

  const load = () => {
    getCollabNotifications().then(setItems).catch(() => {})
  }

  useEffect(() => {
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    if (!open) return
    const onClick = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [open])

  const setAccepted = (id, accepted) =>
    setItems((prev) => prev.map((i) => (i.id === id ? { ...i, accepted } : i)))

  const accept = async (id) => {
    try {
      await markCollabAccepted(id)
      setAccepted(id, true)
    } catch { /* ignore */ }
  }

  const undo = async (id) => {
    try {
      await undoCollabAccepted(id)
      setAccepted(id, false)
    } catch { /* ignore */ }
  }

  const pending = items.filter((i) => !i.accepted)
  const done = items.filter((i) => i.accepted)

  const Row = ({ i, isDone }) => (
    <div className={`flex gap-3 px-3 py-3 border-b border-panel-line last:border-b-0 ${isDone ? 'opacity-70' : ''}`}>
      {i.thumbnail_path ? (
        <img src={thumbUrl(i.thumbnail_path)} alt="" className="w-10 h-14 object-cover shrink-0" />
      ) : (
        <div className="w-10 h-14 bg-panel-line shrink-0" />
      )}
      <div className="flex-1 min-w-0">
        <p className="font-mono text-xs text-paper">
          {i.page_name} → <span className="text-amber">{i.collab_page_name}</span>
        </p>
        <p className="font-mono text-[11px] text-muted truncate">{i.description}</p>
        <div className="flex gap-2 mt-2">
          <a
            href={i.collab_link}
            target="_blank"
            rel="noreferrer"
            className="font-mono text-[10px] uppercase tracking-wider border border-amber text-amber px-2 py-1 flex items-center gap-1 hover:bg-amber hover:text-bg"
          >
            <ExternalLink size={11} /> Abrir
          </a>
          {isDone ? (
            <button
              onClick={() => undo(i.id)}
              className="font-mono text-[10px] uppercase tracking-wider border border-panel-line text-muted px-2 py-1 flex items-center gap-1 hover:text-paper"
            >
              <Undo2 size={11} /> Deshacer
            </button>
          ) : (
            <button
              onClick={() => accept(i.id)}
              className="font-mono text-[10px] uppercase tracking-wider border border-panel-line text-muted px-2 py-1 flex items-center gap-1 hover:text-paper"
            >
              <Check size={11} /> Ya la acepté
            </button>
          )}
        </div>
      </div>
    </div>
  )

  return (
    <div className="relative" ref={boxRef}>
      <button
        onClick={() => { setOpen((o) => !o); if (!open) load() }}
        className={`relative font-mono border px-2 py-1 transition-colors ${
          pending.length > 0 ? 'border-amber text-amber' : 'border-panel-line text-muted hover:text-paper'
        }`}
        title="Invitaciones de colaboración"
      >
        <Bell size={14} />
        {pending.length > 0 && (
          <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 rounded-full bg-rec text-white text-[10px] leading-4 text-center">
            {pending.length}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-[380px] max-h-[70vh] overflow-y-auto border border-panel-line bg-bg-solid shadow-xl z-50">
          <p className="font-mono text-[10px] uppercase tracking-wider text-muted px-3 py-2 border-b border-panel-line">
            Por aceptar ({pending.length})
          </p>
          {pending.length === 0 ? (
            <p className="font-mono text-xs text-muted px-3 py-4">No tienes invitaciones pendientes.</p>
          ) : (
            pending.map((i) => <Row key={i.id} i={i} isDone={false} />)
          )}
          {done.length > 0 && (
            <>
              <p className="font-mono text-[10px] uppercase tracking-wider text-muted px-3 py-2 border-y border-panel-line">
                Aceptadas ({done.length})
              </p>
              {done.map((i) => <Row key={i.id} i={i} isDone />)}
            </>
          )}
        </div>
      )}
    </div>
  )
}
