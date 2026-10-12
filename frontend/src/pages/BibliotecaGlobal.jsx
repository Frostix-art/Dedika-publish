import { useCallback, useEffect, useMemo, useState } from 'react'
import { LoaderCircle, RefreshCw, Search } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { getRegistroVideos } from '../api.js'

const REDES = [['facebook', 'Facebook'], ['youtube', 'YouTube'], ['tiktok', 'TikTok']]
const CHIP = {
  publicado: 'border-ok/40 bg-ok/10 text-ok',
  programado: 'border-aqua/40 bg-aqua/10 text-aqua',
  pendiente: 'border-panel-line text-muted',
  manual: 'border-amber/40 bg-amber/10 text-amber',
  fallido: 'border-[#E8A0A0] bg-[#2A1515] text-[#E8A0A0]',
  sin_cuenta: 'border-dashed border-panel-line text-muted/50',
}
const LABEL = { publicado: 'Publicado', programado: 'Programado', pendiente: 'Pendiente', manual: 'Manual', fallido: 'Falló', sin_cuenta: 'Sin cuenta' }
const field = 'border border-panel-line bg-bg px-3 py-2 text-sm outline-none focus:border-aqua'

function fmt(iso) {
  if (!iso) return ''
  // Una fecha sin hora ("2026-10-10") se lee como UTC y en México se veía un día antes:
  // se arma como fecha local para que muestre el día correcto.
  const solo = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  const d = solo ? new Date(Number(solo[1]), Number(solo[2]) - 1, Number(solo[3])) : new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return solo
    ? d.toLocaleDateString('es-MX', { day: '2-digit', month: 'short' })
    : d.toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function Chip({ info }) {
  const e = info?.estado || 'pendiente'
  return (
    <span className={`inline-flex flex-col rounded-lg border px-2 py-1 font-mono text-[10px] leading-tight ${CHIP[e] || CHIP.pendiente}`}>
      <span className="font-bold uppercase tracking-wider">{LABEL[e] || e}</span>
      {info?.fecha && <span className="opacity-80">{fmt(info.fecha)}</span>}
    </span>
  )
}

export default function BibliotecaGlobal() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [pagina, setPagina] = useState('')
  const [falta, setFalta] = useState('')
  const [q, setQ] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try { setData(await getRegistroVideos()) } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [])
  useEffect(() => { load() }, [load])

  const videos = data?.videos || []
  const paginas = (data?.paginas || []).filter((p) => videos.some((v) => v.clave === p.clave))

  const filtrados = useMemo(() => {
    const t = q.trim().toLowerCase()
    return videos
      .filter((v) => (!pagina || v.clave === pagina)
        && (!falta || ['pendiente', 'fallido'].includes(v[falta]?.estado))
        && (!t || (v.titulo || '').toLowerCase().includes(t)))
      .sort((a, b) => a.clave.localeCompare(b.clave) || (a.archivo || '').localeCompare(b.archivo || '', 'es', { numeric: true }))
  }, [videos, pagina, falta, q])

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · Global"
        title="Biblioteca"
        description="Todos tus videos con su estado en Facebook, YouTube y TikTok. Sale del registro de F:\ETER PUBLISARE: cada video tiene un solo archivo y un solo JSON, sin importar dónde se publicó."
        action={
          <button onClick={load} disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:opacity-40">
            {loading ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />} Actualizar
          </button>
        }
      />

      {error && <p className="mb-4 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">{error}</p>}

      {data && (
        <div className="mb-5 grid gap-3 md:grid-cols-3">
          {paginas.map((p) => {
            const mine = videos.filter((v) => v.clave === p.clave)
            return (
              <div key={p.clave} className="rounded-xl border border-panel-line bg-panel px-4 py-3">
                <p className="font-grot text-base font-bold leading-none">{p.nombre}</p>
                <p className="mt-1 font-mono text-[10px] text-muted">{mine.length} videos</p>
                <div className="mt-3 space-y-1.5">
                  {REDES.map(([k, label]) => {
                    const pub = mine.filter((v) => v[k]?.estado === 'publicado').length
                    const sinCuenta = p[k] !== 'activa'
                    return (
                      <div key={k} className="flex items-center gap-2 font-mono text-[11px]">
                        <span className="w-16 text-muted">{label}</span>
                        {sinCuenta
                          ? <span className="text-muted/50">sin cuenta aún</span>
                          : (<>
                              <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-panel-line">
                                <span className="block h-full bg-ok" style={{ width: `${mine.length ? (pub / mine.length) * 100 : 0}%` }} />
                              </span>
                              <span className="w-12 text-right">{pub}/{mine.length}</span>
                            </>)}
                      </div>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select value={pagina} onChange={(e) => setPagina(e.target.value)} className={field}>
          <option value="">Todas las páginas</option>
          {paginas.map((p) => <option key={p.clave} value={p.clave}>{p.nombre}</option>)}
        </select>
        <select value={falta} onChange={(e) => setFalta(e.target.value)} className={field}>
          <option value="">Cualquier estado</option>
          {REDES.map(([k, label]) => <option key={k} value={k}>Falta publicar en {label}</option>)}
        </select>
        <label className="relative">
          <Search size={13} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por título" className={`${field} pl-8`} />
        </label>
        <span className="ml-auto font-mono text-[11px] text-muted">{filtrados.length} de {videos.length}</span>
      </div>

      <div className="overflow-x-auto rounded-xl border border-panel-line">
        <table className="w-full min-w-[760px] text-left">
          <thead className="bg-panel font-mono text-[10px] uppercase tracking-wider text-muted">
            <tr>
              <th className="px-3 py-2">Video</th>
              <th className="px-3 py-2">Página</th>
              {REDES.map(([k, label]) => <th key={k} className="px-3 py-2">{label}</th>)}
            </tr>
          </thead>
          <tbody>
            {filtrados.map((v) => (
              <tr key={v.clave + v.id} className="border-t border-panel-line align-middle">
                <td className="max-w-[320px] px-3 py-2"><span className="block truncate text-sm" title={v.archivo}>{v.titulo}</span></td>
                <td className="px-3 py-2 font-mono text-[11px] text-muted">{v.pagina}</td>
                {REDES.map(([k]) => <td key={k} className="px-3 py-2"><Chip info={v[k]} /></td>)}
              </tr>
            ))}
            {!loading && filtrados.length === 0 && (
              <tr><td colSpan={5} className="px-3 py-6 text-center font-mono text-xs text-muted">No hay videos con ese filtro.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
