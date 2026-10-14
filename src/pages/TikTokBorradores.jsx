import { useCallback, useEffect, useRef, useState } from 'react'
import {
  LogIn, RefreshCw, Trash2, FolderOpen, FolderSearch, Send, LoaderCircle, CircleCheck, CircleAlert,
  Smartphone, UserRound, X, History, Film, ShieldCheck, KeyRound, Link2,
} from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import TikTokAnalisis from './TikTokAnalisis.jsx'
import {
  getTiktokStatus, getTiktokPending, getTiktokHistory, getTiktokJob, removeTiktokAccount,
  loginTiktokChrome, sendTiktokInbox, pickTiktokFolder, setTiktokFolder,
} from '../api.js'

const wait = (ms) => new Promise((r) => setTimeout(r, ms))
const card = 'rounded-2xl border border-panel-line bg-panel'
const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-xl bg-amber px-4 py-2.5 font-grot text-sm font-bold text-[#1A1500] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40'
const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'

function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('es-MX', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

const hasUpload = (a) => (a?.scope || '').split(',').includes('video.upload')

export default function TikTokBorradores() {
  const [view, setView] = useState('borradores')
  const [status, setStatus] = useState(null)
  const [openId, setOpenId] = useState('')
  const [pending, setPending] = useState(null)
  const [history, setHistory] = useState([])
  const [rows, setRows] = useState({})          // file_name -> { state, progress, message }
  const [running, setRunning] = useState(false)
  const [folderText, setFolderText] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [loading, setLoading] = useState(true)
  const pollRef = useRef(null)

  const loadStatus = useCallback(async () => {
    const s = await getTiktokStatus()
    setStatus(s)
    setOpenId((cur) => (cur && s.accounts.some((a) => a.open_id === cur) ? cur : s.accounts[0]?.open_id || ''))
    return s
  }, [])

  const loadPending = useCallback(async (id) => {
    if (!id) { setPending(null); return }
    const p = await getTiktokPending(id)
    setPending(p)
    setFolderText(p.dir || '')
  }, [])

  const loadHistory = useCallback(async () => {
    const h = await getTiktokHistory()
    setHistory((h.items || []).filter((x) => x.source === 'borrador').slice(0, 15))
  }, [])

  const reload = useCallback(async () => {
    try {
      const s = await loadStatus()
      await Promise.all([loadPending(s.accounts.find((a) => a.open_id === openId)?.open_id || s.accounts[0]?.open_id), loadHistory()])
    } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [loadStatus, loadPending, loadHistory, openId])

  useEffect(() => { reload() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadPending(openId).catch((e) => setError(e.message)); setRows({}) }, [openId, loadPending])
  useEffect(() => () => clearInterval(pollRef.current), [])

  async function login() {
    setError(''); setInfo('')
    try {
      const r = await loginTiktokChrome()
      setInfo(r.browser === 'chrome'
        ? 'Se abrió Chrome. Inicia sesión en TikTok y autoriza la app; esta pantalla se actualiza sola.'
        : 'Se abrió tu navegador predeterminado (no encontré Chrome). Inicia sesión y autoriza la app.')
      const before = status?.accounts.length || 0
      let n = 0
      clearInterval(pollRef.current)
      pollRef.current = setInterval(async () => {
        n += 1
        try {
          const s = await loadStatus()
          if (s.accounts.length !== before || n > 60) {
            clearInterval(pollRef.current)
            if (s.accounts.length !== before) { setInfo('Cuenta conectada.'); reload() }
          }
        } catch { /* se reintenta */ }
      }, 3000)
    } catch (e) { setError(e.message) }
  }

  async function quitAccount(a) {
    if (!window.confirm(`¿Quitar la cuenta ${a.display_name}?`)) return
    await removeTiktokAccount(a.open_id).catch((e) => setError(e.message))
    reload()
  }

  async function chooseFolder() {
    setError('')
    try {
      const p = await pickTiktokFolder()
      if (!p) return
      await setTiktokFolder(openId, p)
      await loadPending(openId)
    } catch (e) { setError(e.message) }
  }

  async function saveFolderText() {
    setError('')
    try { await setTiktokFolder(openId, folderText); await loadPending(openId) } catch (e) { setError(e.message) }
  }

  const setRow = (name, patch) => setRows((cur) => ({ ...cur, [name]: { ...(cur[name] || {}), ...patch } }))

  async function sendOne(name) {
    setRow(name, { state: 'enviando', progress: 0, message: 'Preparando...' })
    try {
      const { job_id: jobId } = await sendTiktokInbox(openId, name)
      for (;;) {
        await wait(1500)
        const j = await getTiktokJob(jobId)
        const state = j.status === 'listo' ? 'listo' : j.status === 'error' ? 'error' : 'enviando'
        setRow(name, { state, progress: j.progress || 0, message: j.message })
        if (state !== 'enviando') return state
      }
    } catch (e) {
      setRow(name, { state: 'error', message: e.message })
      return 'error'
    }
  }

  async function sendAll() {
    const names = (pending?.items || []).filter((i) => rows[i.file_name]?.state !== 'listo').map((i) => i.file_name)
    if (!names.length) return
    setRunning(true); setError('')
    for (const n of names) {
      const st = await sendOne(n)
      if (st === 'error') break   // si falla uno (permiso, cuota), no seguimos golpeando a TikTok
    }
    setRunning(false)
    await Promise.all([loadPending(openId), loadHistory()])
  }

  async function sendSingle(name) {
    setRunning(true); setError('')
    await sendOne(name)
    setRunning(false)
    await Promise.all([loadPending(openId), loadHistory()])
  }

  const account = status?.accounts.find((a) => a.open_id === openId)
  const items = pending?.items || []
  const nothingConnected = !status || status.accounts.length === 0
  const scopeOk = hasUpload(account)

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · TikTok"
        title="Borradores de TikTok"
        description="Cada cuenta tiene su carpeta. Envía los videos como borrador a la bandeja de TikTok y publícalos tú desde el celular. Al cargarse, cada video se mueve a la subcarpeta «subidos»."
        action={
          <div className="flex gap-2">
            <button onClick={reload} className={btnGhost}><RefreshCw size={14} /> Actualizar</button>
            <button onClick={login} className={btnPrimary}><LogIn size={15} /> Iniciar sesión</button>
          </div>
        }
      />

      {error && (
        <div className="mb-4 flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
          <CircleAlert size={15} className="mt-0.5 shrink-0" />
          <p className="flex-1">{error}</p>
          <button onClick={() => setError('')} aria-label="Cerrar"><X size={14} /></button>
        </div>
      )}
      {info && (
        <div className="mb-4 flex items-start gap-3 border border-aqua/40 bg-aqua/10 px-4 py-3 font-mono text-xs text-aqua">
          <CircleCheck size={15} className="mt-0.5 shrink-0" />
          <p className="flex-1">{info}</p>
          <button onClick={() => setInfo('')} aria-label="Cerrar"><X size={14} /></button>
        </div>
      )}

      <div className="mb-5 flex gap-1.5">
        {[['borradores', 'Borradores'], ['analisis', 'Análisis']].map(([k, label]) => (
          <button key={k} onClick={() => setView(k)}
            className={`rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${view === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            {label}
          </button>
        ))}
      </div>

      {view === 'analisis' ? <TikTokAnalisis /> : loading ? (
        <p className="flex items-center gap-2 font-mono text-xs text-muted"><LoaderCircle size={14} className="animate-spin" /> Cargando TikTok...</p>
      ) : (
        <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start lg:gap-5">
          <div className="space-y-5">
            <section className={`${card} p-4`}>
              <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><UserRound size={15} className="text-aqua" /> Cuenta</h3>
              {nothingConnected ? (
                <p className="text-sm text-muted">Aún no hay cuentas. Toca «Iniciar sesión»: se abre Chrome para que entres a TikTok y autorices la app.</p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {status.accounts.map((a) => (
                    <div key={a.open_id}
                      className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 ${a.open_id === openId ? 'border-aqua bg-aqua/10' : 'border-panel-line bg-bg'}`}>
                      <button onClick={() => setOpenId(a.open_id)} className="flex items-center gap-2.5 text-left">
                        {a.avatar_url
                          ? <img src={a.avatar_url} alt="" className="h-8 w-8 rounded-full object-cover" />
                          : <span className="flex h-8 w-8 items-center justify-center rounded-full bg-panel-line/50"><UserRound size={15} /></span>}
                        <span>
                          <span className="block font-grot text-sm font-bold leading-none">{a.display_name}</span>
                          <span className={`mt-1 block font-mono text-[10px] ${a.reconnect_needed || !hasUpload(a) ? 'text-rec' : 'text-muted'}`}>
                            {a.reconnect_needed ? 'reconectar' : !hasUpload(a) ? 'falta permiso: inicia sesión' : `acceso ${a.days_left} días`}
                          </span>
                        </span>
                      </button>
                      <button onClick={() => quitAccount(a)} className="text-muted hover:text-rec" aria-label={`Quitar ${a.display_name}`}><Trash2 size={13} /></button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {account && (
              <section className={`${card} p-4`}>
                <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><FolderOpen size={15} className="text-aqua" /> Carpeta de {account.display_name}</h3>
                <div className="flex flex-wrap gap-2">
                  <input value={folderText} onChange={(e) => setFolderText(e.target.value)}
                    placeholder="C:\Users\...\carpeta de videos"
                    className="min-w-0 flex-1 border border-panel-line bg-bg px-3.5 py-2.5 font-mono text-xs outline-none" />
                  <button onClick={chooseFolder} className={btnGhost}><FolderSearch size={14} /> Examinar…</button>
                  <button onClick={saveFolderText} disabled={!folderText || folderText === pending?.dir} className={btnGhost}>Guardar</button>
                </div>
                {pending && !pending.exists && (
                  <p className="mt-2 font-mono text-[11px] text-rec">Esa carpeta no existe. Elige otra.</p>
                )}
                <p className="mt-2 font-mono text-[10px] text-muted">Se lee cada vez que abres la cuenta. Los videos enviados pasan a «{pending?.dir ? pending.dir.split('\\').pop() : 'carpeta'}\subidos».</p>
              </section>
            )}

            {account && (
              <section className={`${card} overflow-hidden`}>
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-panel-line bg-bg/50 px-4 py-3">
                  <h3 className="flex items-center gap-2 font-grot text-base font-bold">
                    <Film size={15} className="text-aqua" /> Pendientes <span className="font-mono text-xs text-muted">({items.length})</span>
                  </h3>
                  <button onClick={sendAll} disabled={running || !scopeOk || items.length === 0} className={btnPrimary}>
                    {running ? <LoaderCircle size={15} className="animate-spin" /> : <Send size={15} />} Enviar todos como borrador
                  </button>
                </div>
                {!scopeOk && (
                  <p className="border-b border-panel-line px-4 py-2.5 font-mono text-[11px] text-rec">
                    Esta cuenta no tiene el permiso de borradores (video.upload). Toca «Iniciar sesión» para autorizarla de nuevo.
                  </p>
                )}
                {items.length === 0 ? (
                  <p className="px-4 py-6 text-sm text-muted">No hay videos en la carpeta. Deja ahí tus .mp4 y toca Actualizar.</p>
                ) : (
                  <ul className="divide-y divide-panel-line">
                    {items.map((it) => {
                      const r = rows[it.file_name] || {}
                      return (
                        <li key={it.file_name} className="flex items-center gap-3 px-4 py-3">
                          <span className={`h-2 w-2 shrink-0 rounded-full ${r.state === 'listo' ? 'bg-ok' : r.state === 'error' ? 'bg-rec' : r.state === 'enviando' ? 'bg-aqua' : 'bg-panel-line'}`} />
                          <div className="min-w-0 flex-1">
                            <p className="truncate font-grot text-sm font-bold">{it.file_name}</p>
                            <p className={`truncate font-mono text-[10px] ${r.state === 'error' ? 'text-rec' : 'text-muted'}`}>
                              {r.message || `${it.size_mb} MB`}
                            </p>
                            {r.state === 'enviando' && (
                              <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-panel-line"><div className="h-full bg-aqua transition-all" style={{ width: `${r.progress || 5}%` }} /></div>
                            )}
                          </div>
                          <button onClick={() => sendSingle(it.file_name)} disabled={running || !scopeOk || r.state === 'listo'} className={btnGhost}>
                            {r.state === 'enviando' ? <LoaderCircle size={14} className="animate-spin" /> : <Send size={14} />}
                            {r.state === 'listo' ? 'Enviado' : 'Borrador'}
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </section>
            )}

            <section className={`${card} p-5`}>
              <h3 className="mb-3 flex items-center gap-2 font-grot text-lg font-bold"><History size={16} className="text-aqua" /> Historial de borradores</h3>
              {history.length === 0 ? (
                <p className="text-sm text-muted">Todavía no has enviado borradores.</p>
              ) : (
                <ul className="space-y-2">
                  {history.map((h) => (
                    <li key={h.id} className="flex items-center gap-3 rounded-xl border border-panel-line bg-bg px-3.5 py-2.5">
                      <span className={`h-2 w-2 shrink-0 rounded-full ${h.status === 'listo' ? 'bg-ok' : h.status === 'error' ? 'bg-rec' : 'bg-aqua'}`} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-grot text-sm font-bold">{h.file_name}</p>
                        <p className="truncate font-mono text-[10px] text-muted">{h.account_name} · {fmtDate(h.created_at)}{h.status === 'error' && h.message ? ` · ${h.message}` : ''}</p>
                      </div>
                      <span className="font-mono text-[10px] uppercase text-muted">{h.status === 'listo' ? 'en bandeja' : h.status}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <aside className="mt-5 space-y-5 lg:mt-0">
            <section className={`${card} p-4`}>
              <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><ShieldCheck size={15} className="text-aqua" /> Conexión</h3>
              <ul className="space-y-2 font-mono text-[11px]">
                <li className={status?.has_key && status?.has_secret ? 'text-ok' : 'text-rec'}><KeyRound size={12} className="mr-1.5 inline" />{status?.has_key && status?.has_secret ? 'Claves de la app en .env' : 'Faltan claves en .env'}</li>
                <li className={status?.has_redirect ? 'text-ok' : 'text-rec'}><Link2 size={12} className="mr-1.5 inline" />{status?.redirect_uri || 'Falta URL de retorno'}</li>
                <li className={scopeOk ? 'text-ok' : 'text-muted'}><Film size={12} className="mr-1.5 inline" />{scopeOk ? 'Permiso video.upload autorizado' : 'Permiso de borradores pendiente'}</li>
              </ul>
            </section>
            <section className={`${card} p-4`}>
              <h3 className="mb-3 flex items-center gap-2 font-grot text-base font-bold"><Smartphone size={15} className="text-aqua" /> Cómo funciona</h3>
              <ol className="space-y-3">
                {[
                  ['Inicia sesión', 'Se abre Chrome; entras a TikTok y autorizas la app. Repite con cada cuenta.'],
                  ['Elige la carpeta', 'Cada cuenta lee su propia carpeta de videos.'],
                  ['Envía borradores', 'El video llega a la bandeja de TikTok y se mueve a «subidos».'],
                  ['Publica en el celular', 'Abre TikTok, revisa el borrador, pon texto y visibilidad, y publícalo.'],
                ].map(([t, d], i) => (
                  <li key={t} className="flex gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-rec/15 font-mono text-[11px] font-bold text-rec">{i + 1}</span>
                    <span><span className="block font-grot text-sm font-bold">{t}</span><span className="block text-xs leading-relaxed text-muted">{d}</span></span>
                  </li>
                ))}
              </ol>
              <p className="mt-3 font-mono text-[10px] leading-relaxed text-muted">El texto del video no viaja en el borrador: TikTok lo pide al publicar desde el celular.</p>
            </section>
          </aside>
        </div>
      )}
    </div>
  )
}
