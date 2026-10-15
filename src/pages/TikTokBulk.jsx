import { useCallback, useEffect, useState } from 'react'
import { LoaderCircle, CircleAlert, Trash2, Plus, KeyRound, X } from 'lucide-react'

const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-amber px-4 py-2.5 font-grot text-sm font-bold text-[#1A1500] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3 py-1.5 font-grot text-xs font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'
const input =
  'w-full rounded-xl border border-panel-line bg-transparent px-3 py-2 font-mono text-sm text-paper outline-none focus:border-aqua'

async function call(url, opts) {
  const r = await fetch(url, opts)
  const j = await r.json().catch(() => null)
  if (!r.ok) throw new Error(j?.error || 'No se pudo completar la acción.')
  return j
}
const post = (url, body) =>
  call(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })

const ESTADOS = {
  programado: 'Programado', subiendo: 'Subiendo…', publicando: 'Publicando…', publicado: 'Publicado',
  fallido: 'Falló', vencido: 'Vencido (la app estaba apagada)', cancelado: 'Cancelado', sin_confirmar: 'Sin confirmar',
}
const fmt = (iso) => (iso ? String(iso).replace('T', ' ').slice(0, 16) : '')

export default function TikTokBulk() {
  const [cuentas, setCuentas] = useState([])
  const [posts, setPosts] = useState([])
  const [paginas, setPaginas] = useState([])
  const [cifrado, setCifrado] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [aviso, setAviso] = useState('')
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState('')
  const [clave, setClave] = useState('')
  const [nombre, setNombre] = useState('')
  const [busy, setBusy] = useState(false)

  const cargar = useCallback(async () => {
    try {
      const [c, p] = await Promise.all([call('/api/tiktok-bp/cuentas'), call('/api/tiktok-bp/posts')])
      setCuentas(c.cuentas || [])
      setCifrado(!!c.cifrado)
      setPosts(p.items || [])
      setError('')
    } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [])

  useEffect(() => {
    cargar()
    call('/api/paginas').then((d) => setPaginas(d.pages || [])).catch(() => {})
    const t = setInterval(cargar, 15000)
    return () => clearInterval(t)
  }, [cargar])

  async function accion(fn) {
    setBusy(true); setError(''); setAviso('')
    try { await fn(); await cargar() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const conectar = () => accion(async () => {
    const r = await post('/api/tiktok-bp/cuentas', { api_key: key.trim(), clave: clave || null, nombre: nombre.trim() || null })
    setKey(''); setNombre(''); setClave(''); setOpen(false)
    setAviso(r.aviso || `Cuenta conectada${r.usuario ? ': ' + r.usuario : ''}.`)
  })
  const quitar = (c) => {
    if (!window.confirm(`¿Quitar la cuenta «${c.nombre}»? Se cancelan sus publicaciones programadas.`)) return
    accion(() => call(`/api/tiktok-bp/cuentas/${c.id}`, { method: 'DELETE' }))
  }
  const enlazar = (c, k) => accion(() => post(`/api/tiktok-bp/cuentas/${c.id}/enlazar`, { clave: k }))
  const nombrePagina = (k) => paginas.find((p) => p.clave === k)?.nombre || k

  return (
    <div className="space-y-6">
      {error && (
        <div className="flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" />
          <p className="flex-1">{error}</p>
          <button onClick={() => setError('')} aria-label="Cerrar"><X size={14} /></button>
        </div>
      )}
      {aviso && <p className="font-mono text-xs text-aqua">{aviso}</p>}
      {!cifrado && (
        <p className="font-mono text-xs text-muted">Las API keys se guardan sin cifrar hasta que se defina ENCRYPTION_KEY.</p>
      )}

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="font-grot text-sm font-bold text-paper">Cuentas (una API key por cuenta)</h3>
          <button onClick={() => setOpen((o) => !o)} className={btnPrimary}><Plus size={15} /> Conectar cuenta</button>
        </div>

        {open && (
          <div className="mb-4 space-y-3 rounded-xl border border-panel-line p-4">
            <label className="block font-mono text-xs text-muted">API key de BulkPublish
              <div className="mt-1 flex items-center gap-2">
                <KeyRound size={15} className="text-muted" />
                <input type="password" autoComplete="off" className={input} value={key} onChange={(e) => setKey(e.target.value)}
                  placeholder="Pega aquí la API key de esta cuenta" />
              </div>
            </label>
            <label className="block font-mono text-xs text-muted">Página a la que pertenece
              <select className={input + ' mt-1'} value={clave} onChange={(e) => setClave(e.target.value)}>
                <option value="">Sin enlazar por ahora</option>
                {paginas.filter((p) => p.clave).map((p) => <option key={p.clave} value={p.clave}>{p.nombre}</option>)}
              </select>
            </label>
            <label className="block font-mono text-xs text-muted">Nombre (opcional)
              <input className={input + ' mt-1'} value={nombre} onChange={(e) => setNombre(e.target.value)} />
            </label>
            <div className="flex gap-2">
              <button onClick={conectar} disabled={busy || !key.trim()} className={btnPrimary}>
                {busy ? <LoaderCircle size={14} className="animate-spin" /> : null} Conectar
              </button>
              <button onClick={() => setOpen(false)} className={btnGhost}>Cancelar</button>
            </div>
          </div>
        )}

        {loading ? <LoaderCircle size={18} className="animate-spin text-aqua" /> : cuentas.length === 0 ? (
          <p className="font-mono text-xs text-muted">Todavía no hay cuentas conectadas por API.</p>
        ) : (
          <ul className="space-y-2">
            {cuentas.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-panel-line px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="font-grot text-sm font-bold text-paper">{c.nombre}{c.usuario ? ` · @${c.usuario}` : ''}</p>
                  <p className="font-mono text-xs text-muted">
                    {c.clave ? `Página: ${nombrePagina(c.clave)}` : 'Sin página enlazada'} · Hoy:{' '}
                    <span className={c.hoy?.libre ? 'text-aqua' : 'text-amber'}>{c.hoy?.libre ? 'libre' : 'ya usó su publicación'}</span>
                  </p>
                </div>
                {!c.clave && (
                  <select className={input + ' !w-auto'} defaultValue="" onChange={(e) => e.target.value && enlazar(c, e.target.value)}>
                    <option value="">Enlazar a página…</option>
                    {paginas.filter((p) => p.clave).map((p) => <option key={p.clave} value={p.clave}>{p.nombre}</option>)}
                  </select>
                )}
                <button onClick={() => quitar(c)} disabled={busy} className={btnGhost} aria-label="Quitar cuenta"><Trash2 size={14} /></button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h3 className="mb-3 font-grot text-sm font-bold text-paper">Publicaciones</h3>
        {posts.length === 0 ? (
          <p className="font-mono text-xs text-muted">Aún no hay publicaciones. Pídeselas a Gema o prográmalas desde aquí.</p>
        ) : (
          <ul className="space-y-2">
            {posts.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-panel-line px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-grot text-sm font-bold text-paper">{p.archivo}</p>
                  <p className="font-mono text-xs text-muted">
                    {ESTADOS[p.estado] || p.estado} · {fmt(p.programada_para)}{p.mensaje ? ` · ${p.mensaje}` : ''}
                  </p>
                  {p.url && <a href={p.url} target="_blank" rel="noreferrer" className="font-mono text-xs text-aqua">Ver en TikTok</a>}
                </div>
                {['programado', 'vencido', 'fallido'].includes(p.estado) && (
                  <button disabled={busy} className={btnGhost}
                    onClick={() => window.confirm('Se publicará ahora, en una cuenta con un solo cupo por día. ¿Continuar?') &&
                      accion(() => post(`/api/tiktok-bp/posts/${p.id}/publicar-ahora`))}>Publicar ahora</button>
                )}
                {['programado', 'vencido'].includes(p.estado) && (
                  <button disabled={busy} className={btnGhost} onClick={() => accion(() => post(`/api/tiktok-bp/posts/${p.id}/cancelar`))}>Cancelar</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
