import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { LoaderCircle, CircleAlert, CircleCheck, Send, Info, History, Trash2, UserRound, Copy, Check, ExternalLink, RotateCcw } from 'lucide-react'
import {
  getTiktokStatus, getTiktokLibrary, getTiktokPending, getTiktokCreatorInfo, getTiktokHistory,
  deleteTiktokHistory, uploadTiktokDraft, getTiktokJob, tiktokMediaUrl, tiktokPendingUrl, removeTiktokAccount,
} from '../api.js'

// Formulario de publicación pensado para cumplir las reglas de la auditoría de
// Content Posting API de TikTok: el usuario elige todo, nada llega con valores por defecto.

const wait = (ms) => new Promise((r) => setTimeout(r, ms))
// Para la demo de la auditoría: el selector solo muestra los videos de la carpeta. Pon false para ver también la biblioteca.
const SOLO_CARPETA = true
const card = 'rounded-2xl border border-panel-line bg-panel'
const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-amber px-4 py-2.5 font-grot text-sm font-bold text-[#1A1500] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40'
const label = 'mb-1.5 block font-mono text-[10px] uppercase tracking-wider text-muted'
const field = 'w-full rounded-xl border border-panel-line bg-bg px-3.5 py-2.5 text-sm outline-none focus:border-aqua'

const PRIVACY_TEXT = {
  PUBLIC_TO_EVERYONE: 'Todos (público)',
  MUTUAL_FOLLOW_FRIENDS: 'Amigos',
  FOLLOWER_OF_CREATOR: 'Seguidores',
  SELF_ONLY: 'Solo yo (privado)',
}

const MUSIC_URL = 'https://www.tiktok.com/legal/page/global/music-usage-confirmation/en'
const BRAND_URL = 'https://www.tiktok.com/legal/page/global/bc-policy/en'

function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function Toggle({ checked, onChange, disabled, children, hint }) {
  return (
    <label className={`flex items-start gap-3 rounded-xl border border-panel-line bg-bg px-3.5 py-2.5 ${disabled ? 'opacity-50' : 'cursor-pointer hover:border-aqua/60'}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="mt-1 h-4 w-4 accent-[#E8A33D]" />
      <span className="min-w-0">
        <span className="block font-grot text-sm font-bold leading-tight">{children}</span>
        {hint && <span className="mt-0.5 block font-mono text-[10px] text-muted">{hint}</span>}
      </span>
    </label>
  )
}

function Row({ k, children }) {
  return (
    <div className="grid grid-cols-[130px_minmax(0,1fr)] gap-3 border-t border-panel-line/60 py-2 first:border-t-0">
      <span className="font-mono text-[10px] uppercase tracking-wider text-muted">{k}</span>
      <span className="min-w-0 break-words text-sm leading-snug">{children}</span>
    </div>
  )
}

function ResultCard({ job, s, onAnother }) {
  const [copied, setCopied] = useState(false)
  const real = job.privacy || s.chosenPrivacy
  const secs = Math.max(1, Math.round((s.finishedAt - s.startedAt) / 1000))
  const when = new Date(s.finishedAt).toLocaleString('es-MX', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' })
  const postId = (job.post_ids || [])[0]
  const profile = s.username ? `https://www.tiktok.com/@${s.username}` : ''
  const videoUrl = profile && postId ? `${profile}/video/${postId}` : ''
  async function copyId() {
    try { await navigator.clipboard.writeText(String(job.publish_id || '')); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* sin permiso */ }
  }
  return (
    <div className="overflow-hidden rounded-xl border border-ok/40 bg-bg">
      <div className="flex items-center gap-2.5 border-b border-ok/30 bg-ok/10 px-4 py-3">
        <CircleCheck size={18} className="text-ok" />
        <div>
          <p className="font-grot text-sm font-bold text-ok">Publicado correctamente en TikTok</p>
          <p className="font-mono text-[10px] text-muted">{when} · tardó {secs}s en total</p>
        </div>
      </div>
      <div className="px-4 py-2">
        <Row k="Cuenta">
          <span className="flex items-center gap-2">
            {s.avatar ? <img src={s.avatar} alt="" className="h-6 w-6 rounded-full object-cover" /> : null}
            <span className="font-bold">{s.account}</span>
            {s.username && <span className="font-mono text-[11px] text-muted">@{s.username}</span>}
          </span>
        </Row>
        <Row k="Video">{s.file}{job.size_mb ? <span className="ml-2 font-mono text-[11px] text-muted">{job.size_mb} MB</span> : null}</Row>
        <Row k="Carpeta"><span className="font-mono text-[11px] text-muted">{s.folder || '—'}</span></Row>
        <Row k="Texto">{s.caption ? <span className="whitespace-pre-wrap">{s.caption}</span> : <span className="text-muted">(sin texto)</span>}</Row>
        <Row k="Visibilidad">
          <span className="font-bold">{PRIVACY_TEXT[real] || real}</span>
          {real !== s.chosenPrivacy && <span className="ml-2 font-mono text-[10px] text-amber">TikTok la ajustó (elegiste {PRIVACY_TEXT[s.chosenPrivacy] || s.chosenPrivacy})</span>}
        </Row>
        <Row k="Interacción">
          <span className="font-mono text-[11px]">Comentarios: {s.comments}  ·  Dúo: {s.duet}  ·  Stitch: {s.stitch}</span>
        </Row>
        <Row k="Contenido comercial">{s.commercial}</Row>
        <Row k="Estado en TikTok"><span className="font-mono text-[11px]">{job.tiktok_status || 'PUBLISH_COMPLETE'}</span></Row>
        <Row k="ID de publicación">
          <span className="flex items-center gap-2">
            <span className="break-all font-mono text-[11px]">{job.publish_id || '—'}</span>
            {job.publish_id && (
              <button onClick={copyId} className="shrink-0 text-muted hover:text-aqua" title="Copiar ID" aria-label="Copiar ID">
                {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />}
              </button>
            )}
          </span>
        </Row>
      </div>
      <div className="border-t border-panel-line/60 px-4 py-3">
        <p className="mb-2 flex items-start gap-1.5 font-mono text-[10px] leading-relaxed text-muted">
          <Info size={12} className="mt-0.5 shrink-0" />
          {real === 'SELF_ONLY'
            ? 'Como es «Solo yo», solo lo ves tú: en la app de TikTok entra a tu perfil y abre la pestaña del candado. Puede tardar unos minutos en aparecer.'
            : 'Puede tardar unos minutos en aparecer en tu perfil.'}
        </p>
        <div className="flex flex-wrap gap-2">
          {videoUrl && <a href={videoUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-xl border border-panel-line px-3 py-1.5 font-grot text-sm font-bold hover:border-aqua hover:text-aqua"><ExternalLink size={13} /> Ver el video</a>}
          {profile && <a href={profile} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-xl border border-panel-line px-3 py-1.5 font-grot text-sm font-bold hover:border-aqua hover:text-aqua"><ExternalLink size={13} /> Abrir perfil</a>}
          <button onClick={onAnother} className="inline-flex items-center gap-1.5 rounded-xl border border-panel-line px-3 py-1.5 font-grot text-sm font-bold hover:border-aqua hover:text-aqua"><RotateCcw size={13} /> Publicar otro video</button>
        </div>
      </div>
    </div>
  )
}

export default function TikTokPublicar({ onPublished }) {
  const [accounts, setAccounts] = useState([])
  const [openId, setOpenId] = useState('')
  const [creator, setCreator] = useState(null)
  const [creatorErr, setCreatorErr] = useState('')
  const [creatorLoading, setCreatorLoading] = useState(false)

  const [pending, setPending] = useState([])
  const [folderDir, setFolderDir] = useState('')
  const [library, setLibrary] = useState([])
  const [source, setSource] = useState('')
  const [duration, setDuration] = useState(null)

  const [caption, setCaption] = useState('')
  const [privacy, setPrivacy] = useState('')
  const [allowComment, setAllowComment] = useState(false)
  const [allowDuet, setAllowDuet] = useState(false)
  const [allowStitch, setAllowStitch] = useState(false)
  const [commercial, setCommercial] = useState(false)
  const [brandOrganic, setBrandOrganic] = useState(false)
  const [brandContent, setBrandContent] = useState(false)
  const [consent, setConsent] = useState(false)

  const [job, setJob] = useState(null) // { state, progress, message }
  const [summary, setSummary] = useState(null)
  const [history, setHistory] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const alive = useRef(true)

  useEffect(() => () => { alive.current = false }, [])

  const loadAll = useCallback(async () => {
    try {
      const [s, l, h] = await Promise.all([
        getTiktokStatus(), getTiktokLibrary(), getTiktokHistory(),
      ])
      if (!alive.current) return
      setAccounts(s.accounts || [])
      setLibrary((l.videos || []).filter((v) => v.exists))
      setHistory(h.items || [])
      setOpenId((cur) => cur || s.accounts?.[0]?.open_id || '')
      setError('')
    } catch (e) {
      if (alive.current) setError(e.message)
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [])

  useEffect(() => { loadAll() }, [loadAll])

  // Los videos salen de la carpeta asignada a la cuenta elegida.
  const loadPending = useCallback(async (id) => {
    if (!id) return
    try {
      const p = await getTiktokPending(id)
      if (!alive.current) return
      setPending(p.items || [])
      setFolderDir(p.exists ? p.dir : '')
    } catch {
      if (alive.current) { setPending([]); setFolderDir('') }
    }
  }, [])

  useEffect(() => {
    setSource(''); setCaption(''); setDuration(null); setJob(null); setConsent(false); setPending([])
    loadPending(openId)
  }, [openId, loadPending])

  // Cada vez que cambia la cuenta se le pregunta a TikTok qué puede hacer (obligatorio antes de publicar).
  useEffect(() => {
    if (!openId) return
    let cancelled = false
    setCreator(null); setCreatorErr(''); setCreatorLoading(true); setPrivacy('')
    getTiktokCreatorInfo(openId)
      .then((r) => { if (!cancelled) setCreator(r.info || {}) })
      .catch((e) => { if (!cancelled) setCreatorErr(e.message) })
      .finally(() => { if (!cancelled) setCreatorLoading(false) })
    return () => { cancelled = true }
  }, [openId])

  const videos = useMemo(() => [
    ...pending.map((p) => ({ key: `f:${p.file_name}`, kind: 'folder', name: p.file_name, group: 'Videos de la cuenta', sent: p.sent_count, caption: '', src: tiktokPendingUrl(p.file_name, openId) })),
    ...(SOLO_CARPETA ? [] : library).map((v) => ({ key: `l:${v.id}`, kind: 'library', id: v.id, name: v.file_name, group: v.page_name || 'Biblioteca', sent: v.sent_count, caption: v.description || '', src: tiktokMediaUrl(v.id) })),
  ], [pending, library, openId])

  const current = videos.find((v) => v.key === source) || null

  function pickVideo(key) {
    setSource(key)
    setDuration(null)
    setJob(null)
    setConsent(false)
    const v = videos.find((x) => x.key === key)
    setCaption(v?.caption || '')
  }

  const options = creator?.privacy_level_options || []
  const maxDur = creator?.max_video_post_duration_sec
  const tooLong = !!(maxDur && duration && duration > maxDur)
  const commercialIncomplete = commercial && !brandOrganic && !brandContent
  const brandBlocksPrivate = commercial && brandContent
  const publishing = job?.state === 'enviando'

  const ready = !!(openId && current && creator && privacy && consent && !tooLong && !commercialIncomplete && !publishing)

  function toggleCommercial(on) {
    setCommercial(on)
    if (!on) { setBrandOrganic(false); setBrandContent(false) }
  }
  function toggleBrandContent(on) {
    setBrandContent(on)
    if (on && privacy === 'SELF_ONLY') setPrivacy('')
  }

  const declaration = commercial && brandContent
    ? (
      <span className="block">
        <span className="block font-bold">By posting, you agree to TikTok&apos;s <a href={BRAND_URL} target="_blank" rel="noreferrer" className="text-aqua underline">Branded Content Policy</a> and <a href={MUSIC_URL} target="_blank" rel="noreferrer" className="text-aqua underline">Music Usage Confirmation</a>.</span>
        <span className="mt-0.5 block text-[12px] text-muted">Al publicar aceptas la Política de contenido de marca y la Confirmación de uso de música de TikTok.</span>
      </span>
    )
    : (
      <span className="block">
        <span className="block font-bold">By posting, you agree to TikTok&apos;s <a href={MUSIC_URL} target="_blank" rel="noreferrer" className="text-aqua underline">Music Usage Confirmation</a></span>
        <span className="mt-0.5 block text-[12px] text-muted">Al publicar aceptas la Confirmación de uso de música de TikTok.</span>
      </span>
    )

  const commercialNote = commercial && (brandOrganic || brandContent)
    ? (brandContent
      ? 'Tu video se marcará como "Colaboración pagada".'
      : 'Tu video se marcará como "Contenido promocional".')
    : ''

  async function publishNow() {
    if (!ready) return
    setError('')
    setSummary(null)
    const acc = accounts.find((a) => a.open_id === openId)
    const yn = (disabled, on) => (disabled ? 'desactivado por la cuenta' : on ? 'permitido' : 'no permitido')
    const snap = {
      account: creator?.creator_nickname || acc?.display_name || '',
      username: creator?.creator_username || '',
      avatar: creator?.creator_avatar_url || '',
      file: current.name,
      folder: current.kind === 'folder' ? folderDir : '',
      caption,
      chosenPrivacy: privacy,
      comments: yn(creator?.comment_disabled, allowComment),
      duet: yn(creator?.duet_disabled, allowDuet),
      stitch: yn(creator?.stitch_disabled, allowStitch),
      commercial: commercial
        ? [brandOrganic && 'Tu marca (contenido promocional)', brandContent && 'Contenido de marca (colaboración pagada)'].filter(Boolean).join(' + ')
        : 'No promociona nada',
      startedAt: Date.now(),
    }
    setJob({ state: 'enviando', progress: 0, message: 'Preparando...' })
    try {
      const post = {
        privacy_level: privacy,
        disable_comment: !allowComment,
        disable_duet: !allowDuet,
        disable_stitch: !allowStitch,
        commercial,
        brand_organic: commercial && brandOrganic,
        brand_content: commercial && brandContent,
      }
      const { job_id: jobId } = await uploadTiktokDraft(
        openId, current.kind === 'library' ? current.id : null, caption,
        current.kind === 'folder' ? current.name : '', post)
      for (;;) {
        await wait(1500)
        const j = await getTiktokJob(jobId)
        if (!alive.current) return
        const state = j.status === 'listo' ? 'listo' : j.status === 'error' ? 'error' : 'enviando'
        setJob({ state, progress: j.progress || 0, message: j.message, publish_id: j.publish_id, privacy: j.privacy, post_ids: j.post_ids, size_mb: j.size_mb, tiktok_status: j.tiktok_status })
        if (state === 'listo') setSummary({ ...snap, finishedAt: Date.now() })
        if (state !== 'enviando') break
      }
      loadAll()
      loadPending(openId)
      onPublished?.()
    } catch (e) {
      setJob({ state: 'error', message: e.message })
    }
  }

  async function quitAccount() {
    const acc = accounts.find((a) => a.open_id === openId)
    if (!acc || !window.confirm(`¿Quitar la cuenta ${acc.display_name}? Después la puedes volver a conectar con «Conectar cuenta».`)) return
    try {
      await removeTiktokAccount(openId)
      setOpenId('')
      await loadAll()
    } catch (e) {
      setError(e.message)
    }
  }

  async function dropHistory(id) {
    await deleteTiktokHistory(id).catch((e) => setError(e.message))
    setHistory((cur) => cur.filter((h) => h.id !== id))
  }

  if (loading) {
    return <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando TikTok...</p>
  }

  if (!accounts.length) {
    return (
      <div className={`${card} p-6`}>
        <p className="font-grot text-base font-bold">Conecta una cuenta de TikTok para publicar</p>
        <p className="mt-1 text-sm text-muted">Usa el botón «Conectar cuenta» de arriba.</p>
      </div>
    )
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px] lg:items-start">
      <div className="space-y-5">
        {error && (
          <div className="flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
            <CircleAlert size={15} className="mt-0.5 shrink-0" /><p className="flex-1">{error}</p>
          </div>
        )}

        {/* 1. Cuenta */}
        <section className={`${card} p-5`}>
          <h3 className="mb-3 font-grot text-base font-bold">1 · Cuenta de TikTok</h3>
          <div className="flex gap-2">
            <select value={openId} onChange={(e) => setOpenId(e.target.value)} className={field}>
              {accounts.map((a) => <option key={a.open_id} value={a.open_id}>{a.display_name}{a.reconnect_needed ? ' (reconectar)' : ''}</option>)}
            </select>
            <button onClick={quitAccount} disabled={publishing} className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-panel-line px-3.5 font-grot text-sm font-bold text-muted hover:border-rec hover:text-rec disabled:opacity-40" title="Quitar esta cuenta">
              <Trash2 size={14} /> Quitar
            </button>
          </div>
          <div className="mt-3 rounded-xl border border-panel-line bg-bg px-3.5 py-3">
            {creatorLoading && <p className="flex items-center gap-2 font-mono text-[11px] text-muted"><LoaderCircle size={13} className="animate-spin" /> Consultando a TikTok qué puede publicar esta cuenta…</p>}
            {creatorErr && <p className="font-mono text-[11px] text-rec">{creatorErr}</p>}
            {creator && (
              <div className="flex items-center gap-3">
                {creator.creator_avatar_url
                  ? <img src={creator.creator_avatar_url} alt="" className="h-10 w-10 rounded-full object-cover" />
                  : <span className="flex h-10 w-10 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={16} /></span>}
                <div className="min-w-0">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-muted">Publicando como</p>
                  <p className="truncate font-grot text-sm font-bold">{creator.creator_nickname || creator.creator_username || '—'}{creator.creator_username ? <span className="ml-2 font-mono text-[11px] font-normal text-muted">@{creator.creator_username}</span> : null}</p>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* 2. Video */}
        <section className={`${card} p-5`}>
          <h3 className="mb-3 font-grot text-base font-bold">2 · Video</h3>
          {folderDir && <p className="mb-2 break-all font-mono text-[10px] text-muted">Carpeta de esta cuenta: {folderDir}</p>}
          {!folderDir && <p className="mb-2 font-mono text-[10px] text-rec">Esta cuenta no tiene una carpeta de videos asignada o no existe.</p>}
          <select value={source} onChange={(e) => pickVideo(e.target.value)} className={field}>
            <option value="">Elige un video…</option>
            {[...new Set(videos.map((v) => v.group))].map((g) => (
              <optgroup key={g} label={g}>
                {videos.filter((v) => v.group === g).map((v) => (
                  <option key={v.key} value={v.key}>{v.name}{v.sent ? ' · ya publicado' : ''}</option>
                ))}
              </optgroup>
            ))}
          </select>
          {current && (
            <div className="mt-3">
              <video key={current.key} src={current.src} controls preload="metadata"
                onLoadedMetadata={(e) => setDuration(Math.round(e.currentTarget.duration))}
                className="max-h-[320px] w-full rounded-xl border border-panel-line bg-black" />
              <p className="mt-1.5 font-mono text-[10px] text-muted">
                {duration ? `Duración: ${duration}s` : 'Leyendo duración…'}{maxDur ? ` · máximo permitido en esta cuenta: ${maxDur}s` : ''}
              </p>
              {tooLong && <p className="mt-1 font-mono text-[11px] text-rec">Este video dura más de lo que permite la cuenta. Elige uno más corto.</p>}
            </div>
          )}
        </section>

        {/* 3. Ajustes de publicación */}
        <section className={`${card} space-y-4 p-5`}>
          <h3 className="font-grot text-base font-bold">3 · Ajustes de publicación</h3>

          <div>
            <span className={label}>Texto del video (puedes editarlo)</span>
            <textarea value={caption} onChange={(e) => setCaption(e.target.value.slice(0, 2200))} rows={4} className={field} placeholder="Escribe el texto y los hashtags…" />
            <p className="mt-1 text-right font-mono text-[10px] text-muted">{caption.length}/2200</p>
          </div>

          <div>
            <span className={label}>¿Quién puede ver este video? *</span>
            <select value={privacy} onChange={(e) => setPrivacy(e.target.value)} disabled={!creator} className={field}>
              <option value="">Elige una opción…</option>
              {options.map((o) => {
                const blocked = o === 'SELF_ONLY' && brandBlocksPrivate
                return <option key={o} value={o} disabled={blocked}>{PRIVACY_TEXT[o] || o}{blocked ? ' — no disponible con contenido de marca' : ''}</option>
              })}
            </select>
            {creator && options.length === 1 && options[0] === 'SELF_ONLY' && (
              <p className="mt-1.5 flex items-start gap-1.5 font-mono text-[10px] text-muted"><Info size={12} className="mt-0.5 shrink-0" /> Mientras la app no esté auditada, TikTok solo permite publicar con visibilidad «Solo yo».</p>
            )}
          </div>

          <div>
            <span className={label}>Interacción permitida</span>
            <div className="grid gap-2 sm:grid-cols-3">
              <Toggle checked={allowComment} onChange={setAllowComment} disabled={!!creator?.comment_disabled} hint={creator?.comment_disabled ? 'Desactivado en tu cuenta' : ''}>Comentarios</Toggle>
              <Toggle checked={allowDuet} onChange={setAllowDuet} disabled={!!creator?.duet_disabled} hint={creator?.duet_disabled ? 'Desactivado en tu cuenta' : ''}>Dúo</Toggle>
              <Toggle checked={allowStitch} onChange={setAllowStitch} disabled={!!creator?.stitch_disabled} hint={creator?.stitch_disabled ? 'Desactivado en tu cuenta' : ''}>Stitch</Toggle>
            </div>
          </div>

          <div>
            <span className={label}>Divulgación de contenido</span>
            <Toggle checked={commercial} onChange={toggleCommercial} hint="Actívalo si el video promociona una marca, producto o servicio (tuyo o de un tercero).">Este video promociona algo</Toggle>
            {commercial && (
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                <Toggle checked={brandOrganic} onChange={setBrandOrganic} hint="Promocionas tu propio negocio o marca.">Tu marca</Toggle>
                <Toggle checked={brandContent} onChange={toggleBrandContent} hint="Promocionas una marca de otra persona a cambio de algo.">Contenido de marca</Toggle>
              </div>
            )}
            {commercialIncomplete && <p className="mt-1.5 font-mono text-[11px] text-rec">Elige al menos una opción: «Tu marca» o «Contenido de marca».</p>}
            {commercialNote && <p className="mt-1.5 flex items-start gap-1.5 font-mono text-[10px] text-muted"><Info size={12} className="mt-0.5 shrink-0" /> {commercialNote}</p>}
          </div>
        </section>

        {/* 4. Consentimiento */}
        <section className={`${card} space-y-3 p-5`}>
          <h3 className="font-grot text-base font-bold">4 · Confirmar</h3>
          <label className="flex cursor-pointer items-start gap-3">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 h-4 w-4 accent-[#E8A33D]" />
            <span className="text-sm leading-snug">{declaration}</span>
          </label>
          <button onClick={publishNow} disabled={!ready} className={`${btnPrimary} w-full`}>
            {publishing ? <LoaderCircle size={15} className="animate-spin" /> : <Send size={15} />} Publicar en TikTok
          </button>
          {!ready && !publishing && (
            <p className="font-mono text-[10px] text-muted">
              Falta: {[
                !current && 'elegir un video',
                !privacy && 'elegir la visibilidad',
                commercialIncomplete && 'completar la divulgación',
                !consent && 'aceptar la confirmación',
              ].filter(Boolean).join(', ') || '—'}
            </p>
          )}
          {job && job.state === 'listo' && summary ? (
            <ResultCard job={job} s={summary} onAnother={() => { setJob(null); setSummary(null); setSource(''); setCaption(''); setConsent(false); setPrivacy('') }} />
          ) : job && (
            <div className="rounded-xl border border-panel-line bg-bg px-3.5 py-3">
              {job.state === 'enviando' && <div className="mb-2 h-1.5 overflow-hidden rounded-full bg-panel-line"><div className="h-full bg-rec transition-all" style={{ width: `${job.progress || 4}%` }} /></div>}
              <p className={`flex items-start gap-2 font-mono text-[11px] ${job.state === 'error' ? 'text-rec' : job.state === 'listo' ? 'text-ok' : 'text-aqua'}`}>
                {job.state === 'listo' ? <CircleCheck size={13} className="mt-0.5 shrink-0" /> : job.state === 'error' ? <CircleAlert size={13} className="mt-0.5 shrink-0" /> : <LoaderCircle size={13} className="mt-0.5 shrink-0 animate-spin" />}
                <span>{job.message}</span>
              </p>
              {job.state === 'listo' && <p className="mt-1.5 font-mono text-[10px] text-muted">El video puede tardar unos minutos en aparecer en tu perfil.</p>}
            </div>
          )}
        </section>
      </div>

      <aside className={`${card} p-5`}>
        <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><History size={15} className="text-aqua" /> Historial</h3>
        {history.length === 0 ? (
          <p className="text-sm text-muted">Todavía no has publicado nada.</p>
        ) : (
          <ul className="space-y-2">
            {history.slice(0, 15).map((h) => (
              <li key={h.id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3 py-2.5">
                <span className={`h-2 w-2 shrink-0 rounded-full ${h.status === 'listo' ? 'bg-ok' : h.status === 'error' ? 'bg-rec' : 'bg-aqua'}`} />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-grot text-sm font-bold">{h.file_name}</p>
                  <p className="truncate font-mono text-[10px] text-muted">{h.account_name} · {fmtDate(h.created_at)}{h.message ? ` · ${h.message}` : ''}</p>
                </div>
                <button onClick={() => dropHistory(h.id)} className="text-muted hover:text-rec" aria-label="Borrar del historial"><Trash2 size={13} /></button>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  )
}
