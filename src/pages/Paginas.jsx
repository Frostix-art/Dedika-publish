import { useCallback, useEffect, useRef, useState } from 'react'
import { ThumbsUp, CirclePlay as Youtube, Music2, Link2, Unlink, RefreshCw, Check, KeyRound, Trash2, HardDrive, ExternalLink, Upload, X } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { getPaginas, enlazarPagina, loginRedParaPagina, conectarTikTokApi, enlazarTikTokApi, borrarCredencialesTikTok, driveAutorizarUrl, driveProbar, driveDesconectar, subirVideoDrive } from '../api.js'

const btn = 'inline-flex items-center gap-1.5 rounded-lg border border-panel-line px-3 py-1.5 font-grot text-xs font-bold hover:border-aqua hover:text-aqua disabled:opacity-50'
const btnMain = 'inline-flex items-center gap-1.5 rounded-lg bg-aqua px-3 py-1.5 font-grot text-xs font-bold text-black hover:opacity-90 disabled:opacity-50'

// TikTok se conecta con la API key de BulkPublish: al pulsar Conectar / Cambiar cuenta se pide la key en la misma tarjeta.
function Red({ red, label, Icon, cuenta, sugerido, libres, clave, busy, onConectar, onEnlazar, onGuardarKey, onBorrar }) {
  const [elegida, setElegida] = useState('')
  const [pidiendo, setPidiendo] = useState(false)
  const [key, setKey] = useState('')
  const porApi = red === 'tiktok'
  const reconectar = cuenta?.necesita_reconectar
  const iniciar = () => (porApi ? setPidiendo(true) : onConectar(red, clave))
  async function guardar() {
    if (await onGuardarKey(clave, key.trim(), !!cuenta)) { setKey(''); setPidiendo(false) }
  }
  const formKey = pidiendo && (
    <div className="space-y-2 rounded-lg border border-aqua/40 bg-black/30 p-3">
      <label className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-muted"><KeyRound size={12} /> API key de BulkPublish</label>
      <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Pega aquí la API key"
        className="w-full rounded-lg border border-panel-line bg-transparent px-3 py-2 font-mono text-xs outline-none focus:border-aqua" />
      <p className="text-[11px] text-muted">
        {cuenta ? 'Reemplaza la cuenta actual de esta página. Si es otra cuenta de TikTok, se cancelan sus programadas.' : 'Se valida con BulkPublish y queda enlazada a esta página.'}
      </p>
      <div className="flex gap-2">
        <button className={btnMain} disabled={busy || !key.trim()} onClick={guardar}><Check size={12} /> Guardar</button>
        <button className={btn} disabled={busy} onClick={() => { setPidiendo(false); setKey('') }}>Cancelar</button>
      </div>
    </div>
  )
  const estado = sugerido ? 'Mismo nombre que la página: confirma el enlace.'
    : cuenta?.bp ? `Conectada por API · hoy: ${cuenta.libre_hoy ? 'libre' : 'ya publicó'}`
    : cuenta?.legacy && porApi ? 'Sistema anterior (token). Pulsa Cambiar cuenta para pasarla a API key.'
    : reconectar ? 'Hay que reconectarla.' : 'Conectada y enlazada.'
  return (
    <div className="rounded-xl border border-panel-line bg-black/20 p-4">
      <div className="mb-3 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-muted"><Icon size={13} /> {label}</div>
      {cuenta ? (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            {cuenta.avatar ? <img src={cuenta.avatar} alt="" className="h-9 w-9 rounded-full object-cover" /> : <div className="h-9 w-9 rounded-full bg-panel-line" />}
            <div className="min-w-0">
              <div className="truncate font-grot text-sm font-bold">{cuenta.nombre}</div>
              <div className="text-xs text-muted">{estado}</div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {sugerido && <button className={btnMain} disabled={busy} onClick={() => onEnlazar(red, clave, cuenta.id)}><Check size={12} /> Confirmar enlace</button>}
            <button className={btn} disabled={busy} onClick={iniciar}><RefreshCw size={12} /> {reconectar && !porApi ? 'Reconectar' : 'Cambiar cuenta'}</button>
            {!sugerido && <button className={btn} disabled={busy} onClick={() => onEnlazar(red, clave, null, cuenta)}><Unlink size={12} /> Desenlazar</button>}
            {porApi && onBorrar && <button className={btn + ' hover:!border-red-400 hover:!text-red-300'} disabled={busy} onClick={() => onBorrar(clave, cuenta)}><Trash2 size={12} /> Borrar credenciales</button>}
          </div>
          {formKey}
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-xs text-muted">Sin cuenta enlazada a esta página.</p>
          {!pidiendo && <button className={btnMain} disabled={busy} onClick={iniciar}><Link2 size={12} /> Conectar {label}</button>}
          {formKey}
          {libres.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <select value={elegida} onChange={(e) => setElegida(e.target.value)} className="rounded-lg border border-panel-line bg-[#141418] px-2 py-1.5 text-xs">
                <option value="">o elige una ya conectada…</option>
                {libres.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
              </select>
              <button className={btn} disabled={busy || !elegida} onClick={() => onEnlazar(red, clave, elegida)}>Enlazar</button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

const gb = (b) => (b / 1024 ** 3).toFixed(1) + ' GB'
const ESTADOS_DRIVE = {
  conectada: ['Conectado', 'text-emerald-300'],
  reautorizar: ['Hay que volver a autorizar la cuenta', 'text-amber-300'],
  sin_acceso: ['Sin acceso a la carpeta', 'text-red-300'],
  error: ['Error al usar Drive', 'text-red-300'],
}

const EXT_VIDEO = ['.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v']
const mb = (b) => (b >= 1024 ** 3 ? (b / 1024 ** 3).toFixed(2) + ' GB' : (b / 1024 ** 2).toFixed(1) + ' MB')

// Sube videos al Drive de la pagina (directo a Google, de a uno). Al terminar el servidor los mete a la cola.
function SubirVideos({ clave, onTermino }) {
  const [destino, setDestino] = useState('videos')
  const [items, setItems] = useState([])
  const [activo, setActivo] = useState(false)
  const [aviso, setAviso] = useState(null)
  const ctl = useRef(null)
  const entrada = useRef(null)
  const sig = useRef(1)

  useEffect(() => {
    if (!activo) return undefined
    const avisar = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', avisar)
    return () => window.removeEventListener('beforeunload', avisar)
  }, [activo])

  const poner = (id, cambio) => setItems((l) => l.map((i) => (i.id === id ? { ...i, ...cambio } : i)))

  function agregar(lista) {
    const ok = [], malos = []
    Array.from(lista || []).forEach((f) => {
      const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase()
      if (EXT_VIDEO.includes(ext) && f.size > 0) ok.push({ id: sig.current++, file: f, estado: 'espera', subido: 0, error: '' })
      else malos.push(f.name)
    })
    setAviso(malos.length ? `No son videos y se ignoraron: ${malos.join(', ')}` : null)
    if (ok.length) setItems((l) => [...l, ...ok])
  }

  async function subir() {
    setActivo(true)
    ctl.current = new AbortController()
    const pendientes = items.filter((i) => i.estado === 'espera' || i.estado === 'error' || i.estado === 'cancelado')
    for (const it of pendientes) {
      if (ctl.current.signal.aborted) { poner(it.id, { estado: 'cancelado' }); continue }
      poner(it.id, { estado: 'subiendo', subido: 0, error: '' })
      try {
        await subirVideoDrive(clave, it.file, destino, (n) => poner(it.id, { subido: n }), ctl.current.signal)
        poner(it.id, { estado: 'listo', subido: it.file.size })
      } catch (e) {
        poner(it.id, { estado: ctl.current.signal.aborted ? 'cancelado' : 'error', error: e.message })
      }
    }
    setActivo(false)
    onTermino && onTermino()
  }
  const cancelar = () => ctl.current && ctl.current.abort()
  const quitar = (id) => setItems((l) => l.filter((i) => i.id !== id))
  const hayPendientes = items.some((i) => ['espera', 'error', 'cancelado'].includes(i.estado))

  return (
    <div className="mt-3 space-y-3 rounded-lg border border-aqua/40 bg-black/30 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="font-mono text-[10px] uppercase tracking-wider text-muted">Subir a</label>
        <select value={destino} disabled={activo} onChange={(e) => setDestino(e.target.value)} className="rounded-lg border border-panel-line bg-[#141418] px-2 py-1.5 text-xs">
          <option value="videos">Videos de la pagina (entran a la cola)</option>
          <option value="historias">Banco de historias</option>
        </select>
      </div>
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); if (!activo) agregar(e.dataTransfer.files) }}
        onClick={() => !activo && entrada.current && entrada.current.click()}
        className="cursor-pointer rounded-lg border border-dashed border-panel-line px-4 py-6 text-center text-xs text-muted hover:border-aqua"
      >
        Arrastra videos aqui o pulsa para elegirlos ({EXT_VIDEO.join(' ')})
        <input ref={entrada} type="file" multiple accept="video/*,.mkv" className="hidden"
          onChange={(e) => { agregar(e.target.files); e.target.value = '' }} />
      </div>
      {aviso && <p className="text-xs text-amber-300">{aviso}</p>}
      {items.length > 0 && (
        <ul className="space-y-2">
          {items.map((i) => {
            const pct = i.file.size ? Math.min(100, Math.round((i.subido / i.file.size) * 100)) : 0
            return (
              <li key={i.id} className="rounded-lg border border-panel-line p-2">
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-xs font-bold">{i.file.name}</span>
                  <span className="text-[11px] text-muted">{mb(i.file.size)}</span>
                  {i.estado !== 'subiendo' && <button className="text-muted hover:text-red-300" title="Quitar" onClick={() => quitar(i.id)}><X size={13} /></button>}
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-panel-line">
                  <div className={`h-full ${i.estado === 'error' ? 'bg-red-400' : i.estado === 'listo' ? 'bg-emerald-400' : 'bg-aqua'}`} style={{ width: `${i.estado === 'listo' ? 100 : pct}%` }} />
                </div>
                <div className="mt-1 text-[11px] text-muted">
                  {i.estado === 'espera' && 'En espera'}
                  {i.estado === 'subiendo' && `Subiendo ${pct}%`}
                  {i.estado === 'listo' && <span className="text-emerald-300">Listo en Drive</span>}
                  {i.estado === 'cancelado' && 'Cancelado'}
                  {i.estado === 'error' && <span className="text-red-300">{i.error || 'Fallo la subida'}</span>}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button className={btnMain} disabled={activo || !hayPendientes} onClick={subir}><Upload size={12} /> {activo ? 'Subiendo...' : 'Subir'}</button>
        {activo && <button className={btn} onClick={cancelar}>Cancelar</button>}
        {activo && <span className="text-[11px] text-muted">No cierres esta pestana hasta que termine.</span>}
      </div>
    </div>
  )
}

// Drive propio de la pagina: se autoriza una vez con la cuenta de Google de esa pagina (OAuth). Sin conexion usa la carpeta general.
function DriveBloque({ clave, drive, busy, onConectar, onProbar, onDesconectar, onRecargar }) {
  const [subiendo, setSubiendo] = useState(false)
  const conectado = !!drive?.conectado
  const [txt, color] = ESTADOS_DRIVE[drive?.estado] || ['Conectado', 'text-emerald-300']
  const cuota = drive?.cuota
  return (
    <div className="mt-3 rounded-xl border border-panel-line bg-black/20 p-4">
      <div className="mb-3 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-muted"><HardDrive size={13} /> Google Drive</div>
      {conectado ? (
        <div className="space-y-3">
          <div className="min-w-0">
            <div className="truncate font-grot text-sm font-bold">{drive.email || 'Cuenta de Google'}</div>
            <div className={`text-xs ${color}`}>{txt}{drive.error ? ` — ${drive.error}` : ''}</div>
            {cuota && <div className="text-xs text-muted">Espacio usado: {gb(cuota.usada)}{cuota.limite ? ` de ${gb(cuota.limite)}` : ''}</div>}
          </div>
          <div className="flex flex-wrap gap-2">
            {drive.carpeta_url && <a className={btnMain} href={drive.carpeta_url} target="_blank" rel="noreferrer"><ExternalLink size={12} /> Abrir carpeta</a>}
            {drive.estado !== 'reautorizar' && <button className={btn + (subiendo ? ' !border-aqua !text-aqua' : '')} disabled={busy} onClick={() => setSubiendo((v) => !v)}><Upload size={12} /> Subir videos</button>}
            <button className={btn} disabled={busy} onClick={() => onProbar(clave)}><RefreshCw size={12} /> Probar</button>
            <button className={btn} disabled={busy} onClick={() => onConectar(clave)}><Link2 size={12} /> {drive.estado === 'reautorizar' ? 'Volver a autorizar' : 'Reautorizar'}</button>
            <button className={btn + ' hover:!border-red-400 hover:!text-red-300'} disabled={busy} onClick={() => onDesconectar(clave)}><Unlink size={12} /> Desconectar</button>
          </div>
          {subiendo && drive.estado !== 'reautorizar' && <SubirVideos clave={clave} onTermino={onRecargar} />}
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-xs text-muted">Usa la carpeta general (DEDIKA APP). Conecta el Drive de la cuenta de Google de esta pagina para que sus videos ocupen el espacio de esa cuenta.</p>
          <button className={btnMain} disabled={busy} onClick={() => onConectar(clave)}><Link2 size={12} /> Conectar Drive</button>
        </div>
      )}
    </div>
  )
}

export default function Paginas() {
  const [data, setData] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try { setData(await getPaginas()) } catch (e) { setMsg({ type: 'error', text: e.message }) }
  }, [])
  useEffect(() => { load() }, [load])

  async function conectarDrive(clave) {
    setBusy(true); setMsg(null)
    try { window.location.href = await driveAutorizarUrl(clave) } catch (e) { setMsg({ type: 'error', text: e.message }); setBusy(false) }
  }
  async function probarDrive(clave) {
    setBusy(true); setMsg(null)
    try {
      const r = await driveProbar(clave)
      setMsg(r.ok ? { type: 'ok', text: 'Drive funcionando.' } : { type: 'error', text: r.message || 'El Drive de esta pagina no responde.' }); await load()
    } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }
  async function desconectarDrive(clave) {
    if (!window.confirm('La pagina volvera a usar la carpeta general. No se borra nada de Drive. ¿Desconectar?')) return
    setBusy(true); setMsg(null)
    try { await driveDesconectar(clave); setMsg({ type: 'ok', text: 'Drive desconectado.' }); await load() } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }
  async function conectar(red, clave) {
    setBusy(true); setMsg(null)
    try { window.location.href = await loginRedParaPagina(red, clave) } catch (e) { setMsg({ type: 'error', text: e.message }); setBusy(false) }
  }
  async function enlazar(red, clave, id, actual) {
    setBusy(true); setMsg(null)
    try {
      if (red === 'tiktok' && (actual?.bp || String(id || '').startsWith('bp:'))) {
        const cid = String(actual?.bp ? actual.id : id).replace('bp:', '')
        await enlazarTikTokApi(cid, id ? clave : '')
      } else {
        await enlazarPagina(clave, red, id)
      }
      setMsg({ type: 'ok', text: id ? 'Enlace guardado.' : 'Cuenta desenlazada.' }); await load()
    } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }
  async function borrarCreds(clave, cuenta) {
    const que = cuenta.bp ? 'la API key de esta cuenta y cancelara sus publicaciones programadas' : 'los tokens del sistema anterior de esta cuenta'
    if (!window.confirm(`Se borraran ${que}. Despues podras conectar una API key nueva. ¿Continuar?`)) return
    setBusy(true); setMsg(null)
    try {
      await borrarCredencialesTikTok(clave, String(cuenta.id))
      setMsg({ type: 'ok', text: 'Credenciales borradas. Ya puedes conectar la API key nueva.' }); await load()
    } catch (e) { setMsg({ type: 'error', text: e.message }) }
    setBusy(false)
  }
  async function guardarKey(clave, apiKey, reemplazar) {
    setBusy(true); setMsg(null)
    try {
      const r = await conectarTikTokApi(clave, apiKey, reemplazar)
      setMsg({ type: 'ok', text: r.aviso || `Cuenta de TikTok conectada${r.usuario ? ': ' + r.usuario : ''}.` }); await load()
      setBusy(false)
      return true
    } catch (e) { setMsg({ type: 'error', text: e.message }); setBusy(false); return false }
  }

  const norm = (c) => (c ? { id: c.id ?? c.open_id, nombre: c.nombre, avatar: c.avatar, necesita_reconectar: c.necesita_reconectar, bp: c.bp, legacy: c.legacy, libre_hoy: c.libre_hoy } : null)

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · Páginas"
        title="Páginas"
        description="Cada página de Facebook (la que tiene token) es la principal. A su lado van su YouTube y su TikTok: YouTube se conecta con su cuenta de Google y TikTok con la API key de BulkPublish."
      />
      {msg && <div className={`mb-4 rounded-xl border px-4 py-2.5 text-sm ${msg.type === 'ok' ? 'border-emerald-500/40 text-emerald-300' : 'border-red-500/40 text-red-300'}`}>{msg.text}</div>}
      {!data && !msg && <p className="text-sm text-muted">Cargando…</p>}
      <div className="space-y-4">
        {data?.pages.map((p) => (
          <section key={p.page_id} className="rounded-2xl border border-panel-line bg-[#141418] p-5">
            <div className="mb-4 flex items-center gap-3">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-400/40 px-3 py-1 font-mono text-[10px] uppercase tracking-wider text-blue-300"><ThumbsUp size={12} /> Facebook</span>
              <h2 className="font-grot text-lg font-bold">{p.nombre}</h2>
              <span className="text-xs text-emerald-300">token activo</span>
            </div>
            {!p.clave && <p className="mb-3 text-xs text-amber-300">Esta página todavía no está en el registro; se creará sola en un minuto. Recarga después.</p>}
            <div className="grid gap-3 md:grid-cols-2">
              <Red red="youtube" label="YouTube" Icon={Youtube} clave={p.clave} busy={busy || !p.clave}
                cuenta={norm(p.youtube.canal)} sugerido={p.youtube.sugerido} libres={data.libres.youtube} onConectar={conectar} onEnlazar={enlazar} />
              <Red red="tiktok" label="TikTok" Icon={Music2} clave={p.clave} busy={busy || !p.clave}
                cuenta={norm(p.tiktok.cuenta)} sugerido={p.tiktok.sugerido} libres={data.libres.tiktok.map((c) => ({ id: c.open_id, nombre: c.nombre }))}
                onConectar={conectar} onEnlazar={enlazar} onGuardarKey={guardarKey} onBorrar={borrarCreds} />
            </div>
            {p.clave && <DriveBloque clave={p.clave} drive={p.drive} busy={busy} onConectar={conectarDrive} onProbar={probarDrive} onDesconectar={desconectarDrive} onRecargar={() => setTimeout(load, 5000)} />}
          </section>
        ))}
        {data && data.pages.length === 0 && <p className="text-sm text-muted">No hay páginas de Facebook con token. Agrega PAGE_n_NAME / ID / TOKEN en Variables de Railway.</p>}
      </div>
    </div>
  )
}
