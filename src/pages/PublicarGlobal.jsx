import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Hand, Loader2, RotateCcw, Search } from 'lucide-react'
import { getSuperLibrary, buildSuperPlan } from '../api.js'
import PageHeader from '../PageHeader.jsx'
import { NET, NETS } from './GlobalBits.jsx'
import { PlanCard } from './SuperGema.jsx'

const pad = (n) => String(n).padStart(2, '0')
const toLocalInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`

// Mañana a una hora normal pero con minutos "raros": Facebook rinde mejor sin horas redondas.
function defaultSchedule() {
  const d = new Date()
  d.setDate(d.getDate() + 1)
  d.setHours(17, [7, 13, 23, 37, 43, 52][Math.floor(Math.random() * 6)], 0, 0)
  return toLocalInput(d)
}

const inputCls = 'w-full bg-bg border border-panel-line px-3 py-2 font-chat text-sm text-paper focus:border-amber focus:outline-none'
const labelCls = 'mb-1 block font-mono text-[10px] uppercase tracking-wider text-muted'

function StateChip({ net, block }) {
  const e = (block || {}).estado || 'pendiente'
  const done = e === 'publicado' || e === 'programado' || e === 'manual'
  const c = NET[net].color
  return (
    <span className="rounded-full border px-1.5 py-0.5 font-mono text-[9px]"
      style={{ borderColor: `${c}${done ? 'AA' : '44'}`, color: done ? c : '#8A8A94', backgroundColor: done ? `${c}1A` : 'transparent' }}>
      {NET[net].label.slice(0, 2)} {e === 'sin_cuenta' ? '—' : e}
    </span>
  )
}

export default function PublicarGlobal() {
  const [lib, setLib] = useState(null)
  const [error, setError] = useState('')
  const [clave, setClave] = useState(null)
  const [archivo, setArchivo] = useState(null)
  const [q, setQ] = useState('')
  const [soloPend, setSoloPend] = useState(true)
  const [redes, setRedes] = useState({ facebook: false, youtube: false, tiktok: false })
  const [fb, setFb] = useState({ mode: 'later', when: defaultSchedule(), description: '' })
  const [ytf, setYtf] = useState({ titulo: '', description: '', privacidad: 'private', tags: '' })
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')
  const [planOut, setPlanOut] = useState(null)

  const load = () => getSuperLibrary().then((d) => {
    setLib(d)
    setClave((c) => c || d.pages[0]?.clave || null)
  }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])

  const page = lib?.pages.find((p) => p.clave === clave)
  const videos = useMemo(() => {
    if (!page) return []
    const term = q.trim().toLowerCase()
    return page.videos.filter((v) => {
      if (term && !`${v.titulo} ${v.archivo}`.toLowerCase().includes(term)) return false
      if (!soloPend) return true
      return NETS.some((n) => ['pendiente', 'fallido'].includes((v[n] || {}).estado || 'pendiente') && (page.redes[n].ok))
    })
  }, [page, q, soloPend])
  const video = page?.videos.find((v) => v.archivo === archivo)

  // Qué se puede elegir para este video: la red tiene cuenta y el video aún no salió ahí.
  const avail = (n) => {
    if (!page || !video) return { ok: false, why: '' }
    const est = (video[n] || {}).estado || 'pendiente'
    if (!page.redes[n].ok) return { ok: false, why: page.redes[n].motivo }
    if (['publicado', 'programado', 'manual'].includes(est)) return { ok: false, why: `ya está ${est}` }
    return { ok: true, why: '' }
  }

  function pickVideo(v) {
    setArchivo(v.archivo)
    setFormError('')
    setPlanOut(null)
    const next = {}
    for (const n of NETS) {
      const est = (v[n] || {}).estado || 'pendiente'
      next[n] = page.redes[n].ok && !['publicado', 'programado', 'manual'].includes(est)
    }
    // TikTok es solo un recordatorio manual: no lo marcamos solo.
    next.tiktok = false
    setRedes(next)
    setYtf((y) => ({ ...y, titulo: v.titulo || v.archivo.replace(/\.[^.]+$/, '') }))
    setFb((f) => ({ ...f, when: defaultSchedule() }))
  }

  async function review() {
    setFormError('')
    const sel = NETS.filter((n) => redes[n])
    if (!sel.length) { setFormError('Elige al menos una red.'); return }
    const item = { archivo, pagina: page.nombre, redes: sel }
    if (redes.facebook) {
      if (fb.mode === 'later') {
        const t = new Date(fb.when).getTime()
        if (!fb.when || Number.isNaN(t) || t < Date.now() + 11 * 60 * 1000) {
          setFormError('Facebook pide programar con al menos 10 minutos de anticipación.')
          return
        }
      }
      item.facebook = { mode: fb.mode, scheduled_at: fb.mode === 'later' ? `${fb.when}:00` : null, description: fb.description }
    }
    if (redes.youtube) {
      if (!ytf.titulo.trim()) { setFormError('Escribe el título de YouTube.'); return }
      item.youtube = {
        titulo: ytf.titulo.trim(), description: ytf.description, privacidad: ytf.privacidad,
        tags: ytf.tags.split(',').map((t) => t.trim()).filter(Boolean),
      }
    }
    setBusy(true)
    try {
      setPlanOut(await buildSuperPlan([item]))
    } catch (err) {
      setFormError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function another() {
    setPlanOut(null)
    setArchivo(null)
    setFormError('')
    load()
  }

  if (error) return <p className="font-mono text-sm text-[#E8A0A0]">{error}</p>
  if (!lib) return <p className="flex items-center gap-2 font-mono text-sm text-muted"><Loader2 size={14} className="animate-spin" /> Leyendo el registro…</p>

  return (
    <div>
      <PageHeader
        eyebrow="Global · las 3 redes"
        title="Publicar"
        description="Elige página y video, marca en qué redes sale y confirma. Facebook y YouTube los publica la app; TikTok es manual y solo se anota."
      />

      <div className="mb-4 flex flex-wrap border border-panel-line">
        {lib.pages.map((p) => (
          <button key={p.clave} onClick={() => { setClave(p.clave); setArchivo(null); setPlanOut(null) }}
            className={`min-w-[110px] flex-1 border-r border-panel-line px-3 py-2.5 font-mono text-xs uppercase tracking-wider transition-colors last:border-r-0 ${clave === p.clave ? 'bg-amber text-[#1A1500]' : 'bg-bg text-muted hover:text-paper'}`}>
            {p.nombre}
          </button>
        ))}
      </div>

      <div className="lg:grid lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)] lg:items-start lg:gap-5">
        <section className="border border-panel-line bg-panel">
          <div className="flex items-center gap-2 border-b border-panel-line p-3">
            <Search size={14} className="text-muted" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar video…" className="min-w-0 flex-1 bg-transparent font-chat text-sm text-paper placeholder:text-muted/60 focus:outline-none" />
            <label className="flex shrink-0 cursor-pointer items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-muted">
              <input type="checkbox" checked={soloPend} onChange={(e) => setSoloPend(e.target.checked)} /> Solo con pendientes
            </label>
          </div>
          <div className="max-h-[64vh] overflow-y-auto">
            {videos.map((v) => (
              <button key={v.archivo} onClick={() => pickVideo(v)}
                className={`block w-full border-b border-panel-line/60 px-3.5 py-2.5 text-left transition-colors last:border-b-0 hover:bg-bg/60 ${archivo === v.archivo ? 'bg-amber/10 shadow-[inset_3px_0_0_#E8A33D]' : ''}`}>
                <p className="truncate text-[13.5px] text-paper">{v.titulo || v.archivo}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">{NETS.map((n) => <StateChip key={n} net={n} block={v[n]} />)}</div>
              </button>
            ))}
            {!videos.length && <p className="p-4 font-mono text-xs text-muted">No hay videos con ese filtro.</p>}
          </div>
        </section>

        <section className="mt-5 lg:mt-0">
          {!video && <div className="border border-dashed border-panel-line p-8 text-center font-mono text-xs text-muted">Elige un video de la lista para armar su publicación.</div>}

          {video && !planOut && (
            <div className="border border-panel-line bg-panel p-5">
              <p className="font-grot text-xl font-bold leading-tight">{video.titulo || video.archivo}</p>
              <p className="mb-4 mt-0.5 break-all font-mono text-[11px] text-muted">{video.archivo} · {page.nombre}</p>

              <p className={labelCls}>Redes</p>
              <div className="mb-4 grid gap-2 sm:grid-cols-3">
                {NETS.map((n) => {
                  const a = n === 'tiktok' ? (avail(n).ok ? { ok: true } : avail(n)) : avail(n)
                  const on = redes[n]
                  const Icon = NET[n].icon
                  return (
                    <button key={n} disabled={!a.ok} onClick={() => setRedes((r) => ({ ...r, [n]: !r[n] }))}
                      className={`border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${on ? 'bg-bg' : 'bg-panel hover:border-amber/60'}`}
                      style={{ borderColor: on ? NET[n].color : undefined }}>
                      <span className="flex items-center gap-1.5 font-mono text-xs" style={{ color: NET[n].color }}>
                        <Icon size={13} /> {NET[n].label} {on && <CheckCircle2 size={12} />}
                      </span>
                      <span className="mt-0.5 block font-mono text-[10px] text-muted">
                        {!a.ok ? a.why : n === 'tiktok' ? 'Manual: recordatorio' : n === 'youtube' ? `Canal «${page.redes.youtube.canal}»` : 'Página de Facebook'}
                      </span>
                    </button>
                  )
                })}
              </div>

              {redes.facebook && (
                <div className="mb-4 border border-panel-line/70 p-3.5">
                  <p className="mb-2 font-mono text-[11px] uppercase tracking-wider" style={{ color: NET.facebook.color }}>Facebook</p>
                  <div className="mb-3 flex gap-2">
                    {[['later', 'Programar'], ['now', 'Publicar ya']].map(([m, l]) => (
                      <button key={m} onClick={() => setFb((f) => ({ ...f, mode: m }))}
                        className={`border px-3 py-1.5 font-mono text-[11px] uppercase tracking-wider ${fb.mode === m ? 'border-amber bg-amber text-[#1A1500]' : 'border-panel-line text-muted hover:text-paper'}`}>{l}</button>
                    ))}
                  </div>
                  {fb.mode === 'later' && (
                    <div className="mb-3">
                      <label className={labelCls}>Fecha y hora</label>
                      <input type="datetime-local" value={fb.when} onChange={(e) => setFb((f) => ({ ...f, when: e.target.value }))} className={inputCls} />
                    </div>
                  )}
                  <label className={labelCls}>Descripción</label>
                  <textarea rows={3} value={fb.description} onChange={(e) => setFb((f) => ({ ...f, description: e.target.value }))} className={inputCls} />
                </div>
              )}

              {redes.youtube && (
                <div className="mb-4 border border-panel-line/70 p-3.5">
                  <p className="mb-2 font-mono text-[11px] uppercase tracking-wider" style={{ color: NET.youtube.color }}>YouTube · quedan {lib.youtube_left} de {lib.youtube_daily} subidas hoy</p>
                  <label className={labelCls}>Título</label>
                  <input value={ytf.titulo} maxLength={100} onChange={(e) => setYtf((y) => ({ ...y, titulo: e.target.value }))} className={`${inputCls} mb-3`} />
                  <label className={labelCls}>Descripción</label>
                  <textarea rows={3} value={ytf.description} onChange={(e) => setYtf((y) => ({ ...y, description: e.target.value }))} className={`${inputCls} mb-3`} />
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className={labelCls}>Visibilidad</label>
                      <select value={ytf.privacidad} onChange={(e) => setYtf((y) => ({ ...y, privacidad: e.target.value }))} className={inputCls}>
                        <option value="private">Privado</option>
                        <option value="unlisted">No listado</option>
                        <option value="public">Público</option>
                      </select>
                    </div>
                    <div>
                      <label className={labelCls}>Etiquetas (separadas por coma)</label>
                      <input value={ytf.tags} onChange={(e) => setYtf((y) => ({ ...y, tags: e.target.value }))} className={inputCls} />
                    </div>
                  </div>
                </div>
              )}

              {redes.tiktok && (
                <p className="mb-4 flex items-start gap-2 border border-panel-line/70 p-3 font-mono text-[11px] text-muted">
                  <Hand size={13} className="mt-0.5 shrink-0" style={{ color: NET.tiktok.color }} />
                  TikTok queda como recordatorio: súbelo tú y después pulsa «Ya lo subí» en el plan.
                </p>
              )}

              {formError && <p className="mb-3 font-mono text-[11px] leading-relaxed text-[#E8A0A0]">{formError}</p>}
              <button onClick={review} disabled={busy}
                className="w-full bg-amber py-2.5 font-mono text-xs uppercase tracking-wider text-[#1A1500] transition-colors hover:enabled:bg-[#F0B25A] disabled:bg-amber-dim">
                {busy ? 'Revisando…' : 'Revisar plan'}
              </button>
              <p className="mt-2 text-center font-mono text-[10px] text-muted">Revisar no publica nada: primero te muestro el plan para que lo confirmes.</p>
            </div>
          )}

          {video && planOut && (
            <div>
              {planOut.warning && <p className="mb-2 border border-[#E8A0A0]/50 bg-[#2A1515] p-3 font-mono text-[11px] text-[#E8A0A0]">{planOut.warning}</p>}
              <PlanCard plan={planOut.plan} planId={planOut.plan_id} />
              <div className="mt-3 flex gap-2">
                <button onClick={() => setPlanOut(null)} className="flex items-center gap-1.5 border border-panel-line px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-muted hover:border-amber hover:text-amber">
                  <RotateCcw size={12} /> Editar
                </button>
                <button onClick={another} className="border border-panel-line px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-muted hover:border-amber hover:text-amber">
                  Otro video
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
