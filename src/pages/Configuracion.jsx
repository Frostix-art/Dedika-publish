import { useCallback, useEffect, useState } from 'react'
import { ExternalLink, HardDrive, RefreshCw, Trash2 } from 'lucide-react'
import { appFetch as fetch } from '../mockService.js'

const btnClass =
  'inline-flex items-center gap-2 rounded-lg bg-amber px-4 py-2 font-grot text-sm font-bold text-[#1A1500] disabled:opacity-60'
const btnGhost =
  'inline-flex items-center gap-2 rounded-lg border border-panel-line px-3 py-2 font-mono text-[11px] text-muted hover:text-paper disabled:opacity-60'

function formatBytes(n) {
  if (!n) return '0 MB'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  let v = n
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i += 1
  }
  return `${v.toFixed(i >= 3 ? 2 : 1)} ${units[i]}`
}

function CacheSection() {
  const [state, setState] = useState({ loading: true, data: null, error: null })

  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }))
    try {
      const r = await fetch('/api/cache/status')
      const data = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(data.error || `Error inesperado (HTTP ${r.status})`)
      setState({ loading: false, data, error: null })
    } catch (e) {
      setState({ loading: false, data: null, error: e.message })
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const { loading, data, error } = state

  return (
    <section className="rounded-2xl border border-panel-line bg-panel p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber/12 text-amber">
            <HardDrive size={16} />
          </span>
          <div>
            <h2 className="font-grot text-lg font-bold tracking-tight">Caché</h2>
            <p className="mt-1 max-w-xl font-mono text-[11px] leading-relaxed text-muted">
              Cuando un video queda publicado, se mueve a la carpeta «{data?.folder_name || 'YA PUBLICADOS'}» de Drive.
              Ahí siguen ocupando espacio hasta que los borres.
            </p>
          </div>
        </div>
        <button onClick={load} disabled={loading} className={btnGhost} title="Volver a leer la carpeta">
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} /> Actualizar
        </button>
      </div>

      <div className="mt-5">
        {error && (
          <p className="rounded-lg border border-[#E8A0A0] bg-[#2A1515] px-3 py-2 font-mono text-xs text-[#E8A0A0]">{error}</p>
        )}

        {!error && data && !data.configured && (
          <p className="font-mono text-xs text-muted">Drive no está configurado en este servidor todavía.</p>
        )}

        {!error && data && data.configured && !data.found && (
          <p className="rounded-lg border border-panel-line px-3 py-2 font-mono text-xs text-muted">
            Todavía no existe la carpeta «{data.folder_name}» dentro de DEDIKA APP en Drive. Se crea sola con el primer
            video publicado, o puedes crearla tú.
          </p>
        )}

        {!error && data && data.configured && data.found && (
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="flex gap-8">
              <div>
                <p className="font-mono text-[10px] uppercase tracking-wider text-muted">Videos</p>
                <p className="font-grot text-3xl font-bold tracking-tight">{data.count}</p>
              </div>
              <div>
                <p className="font-mono text-[10px] uppercase tracking-wider text-muted">Ocupan</p>
                <p className="font-grot text-3xl font-bold tracking-tight">{formatBytes(data.bytes)}</p>
              </div>
            </div>
            <a href={data.url} target="_blank" rel="noopener noreferrer" className={btnClass}>
              <Trash2 size={14} /> Borrar caché <ExternalLink size={12} />
            </a>
          </div>
        )}

        {loading && !data && !error && <p className="font-mono text-xs text-muted">Leyendo Drive…</p>}
      </div>
    </section>
  )
}

export default function Configuracion() {
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="font-grot text-2xl font-bold tracking-tight">Configuración</h1>
        <p className="mt-1 font-mono text-[11px] text-muted">Ajustes del servidor y del almacenamiento.</p>
      </div>
      <CacheSection />
    </div>
  )
}
