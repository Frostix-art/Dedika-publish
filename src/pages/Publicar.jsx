import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronRight, Film, Folder, Send, X } from 'lucide-react'

// Pantalla Publicar: eliges grupo, un video de su Drive y las redes. Facebook y YouTube se publican ya o se programan;
// TikTok se publica al momento con las reglas de Direct Post (privacidad sin valor preseleccionado, comentarios/dúo/stitch
// los activa la persona, aviso de consentimiento antes del botón).

const VIDEO = /\.(mp4|mov|m4v|webm)$/i
const ETIQUETA = 'mb-2 block text-xs font-semibold uppercase tracking-[0.12em] text-slate'
const CAMPO = 'w-full rounded-xl border border-edge bg-white px-4 py-3 text-sm text-navy placeholder:text-slate/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const TARJETA = 'rounded-2xl border border-edge bg-white p-5 sm:p-6'
const BOTON = 'inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const NOMBRES = { facebook: 'Facebook', youtube: 'YouTube', tiktok: 'TikTok' }
const PRIV_TT = [['publico', 'Todos'], ['amigos', 'Amigos'], ['privado', 'Solo yo']]
const PRIV_YT = [['public', 'Público'], ['unlisted', 'No listado'], ['private', 'Privado']]
const ESTADO = {
  programado: ['Programado', 'text-brand'], subiendo: ['Enviando…', 'text-brand'], publicado: ['Publicado', 'text-emerald-600'],
  sin_confirmar: ['Sin confirmar: revisa la red', 'text-amber-600'], vencido: ['No salió a su hora', 'text-amber-600'],
  fallido: ['Con error', 'text-red-600'], cancelado: ['Cancelado', 'text-slate'],
}
const TT_VACIO = { descripcion: '', privacidad: '', comentarios: false, duo: false, stitch: false, comercial: false, marcaPropia: false, marcaTercero: false }

const formatoHora = (iso) => {
  try { return new Date(iso).toLocaleString('es', { dateStyle: 'medium', timeStyle: 'short' }) } catch { return iso || '' }
}
// Para <input type="datetime-local">: hora local del navegador, sin zona.
const localMin = (minutos) => {
  const d = new Date(Date.now() + minutos * 60000)
  d.setSeconds(0, 0)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
// El servidor recibe la hora con zona explícita (UTC), así no depende de dónde esté el servidor.
const aIso = (local) => new Date(local).toISOString().replace(/\.\d{3}Z$/, '+00:00')

function Casilla({ marcada, onChange, bloqueada, children, ayuda }) {
  return (
    <label title={ayuda} className={`flex items-start gap-3 text-sm ${bloqueada ? 'cursor-not-allowed opacity-50' : 'cursor-pointer'}`}>
      <input type="checkbox" checked={marcada} disabled={bloqueada} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 h-4 w-4 accent-[var(--color-brand)]" />
      <span>{children}</span>
    </label>
  )
}

export default function Publicar({ grupos, cargando, driveApi, api, fotoPagina, onNuevoGrupo, onDrive }) {
  const [grupoId, setGrupoId] = useState('')
  const [redes, setRedes] = useState(null)               // { drive, facebook, youtube, tiktok } del grupo elegido
  const [errorRedes, setErrorRedes] = useState('')
  const [idCarpeta, setIdCarpeta] = useState(null)
  const [carpeta, setCarpeta] = useState(null)           // { ruta, carpetas, archivos }
  const [cargandoCarpeta, setCargandoCarpeta] = useState(false)
  const [errorCarpeta, setErrorCarpeta] = useState('')
  const [video, setVideo] = useState(null)
  const [elegidas, setElegidas] = useState({ facebook: false, youtube: false, tiktok: false })
  const [fb, setFb] = useState({ descripcion: '' })
  const [yt, setYt] = useState({ titulo: '', descripcion: '', tags: '', privacidad: 'public' })
  const [tt, setTt] = useState(TT_VACIO)
  const [creador, setCreador] = useState(null)           // lo que TikTok permite a esta cuenta
  const [errorCreador, setErrorCreador] = useState('')
  const [modo, setModo] = useState('ahora')
  const [cuando, setCuando] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [resultados, setResultados] = useState({})
  const [estado, setEstado] = useState([])
  const grupoActual = useRef('')

  useEffect(() => { if (!grupoId && grupos.length) setGrupoId(grupos[0].id) }, [grupos, grupoId])

  const leerEstado = useCallback(() => {
    if (!grupoId) return
    api.estado(grupoId).then((l) => { if (grupoActual.current === grupoId) setEstado(l || []) }).catch(() => {})
  }, [api, grupoId])

  // Al cambiar de grupo se empieza de cero: redes conectadas, carpeta raíz y lista de publicaciones.
  useEffect(() => {
    grupoActual.current = grupoId
    setRedes(null); setErrorRedes(''); setCarpeta(null); setIdCarpeta(null); setVideo(null)
    setElegidas({ facebook: false, youtube: false, tiktok: false }); setCreador(null); setErrorCreador(''); setResultados({}); setEstado([])
    setTt(TT_VACIO)
    if (!grupoId) return
    api.redes(grupoId).then((r) => { if (grupoActual.current === grupoId) setRedes(r) })
      .catch((e) => { if (grupoActual.current === grupoId) setErrorRedes(e.message) })
    leerEstado()
  }, [grupoId, api, leerEstado])

  useEffect(() => {
    if (!grupoId || !redes?.drive) return
    setCargandoCarpeta(true); setErrorCarpeta('')
    driveApi.carpeta(grupoId, idCarpeta)
      .then((c) => { if (grupoActual.current === grupoId) setCarpeta(c) })
      .catch((e) => { if (grupoActual.current === grupoId) setErrorCarpeta(e.message) })
      .finally(() => setCargandoCarpeta(false))
  }, [grupoId, redes, idCarpeta, driveApi])

  // TikTok exige consultar al creador al mostrar la pantalla de publicar: se hace al marcar TikTok.
  useEffect(() => {
    if (!elegidas.tiktok || !grupoId || creador) return
    setErrorCreador('')
    api.tiktokCreador(grupoId).then((d) => { if (grupoActual.current === grupoId) setCreador(d) })
      .catch((e) => { if (grupoActual.current === grupoId) setErrorCreador(e.message) })
  }, [elegidas.tiktok, grupoId, creador, api])

  useEffect(() => {
    const t = setInterval(leerEstado, 15000)
    return () => clearInterval(t)
  }, [leerEstado])

  const elegirVideo = (f) => {
    setVideo(f); setResultados({})
    setYt((y) => ({ ...y, titulo: y.titulo || f.nombre.replace(/\.[^.]+$/, '') }))
  }

  const privadoPorMarca = tt.comercial && tt.marcaTercero
  useEffect(() => { if (privadoPorMarca && tt.privacidad === 'privado') setTt((t) => ({ ...t, privacidad: '' })) }, [privadoPorMarca, tt.privacidad])
  const opcionesTt = creador?.privacidad || []

  const problemas = useMemo(() => {
    const e = []
    if (!video) e.push('Elige un video de tu Drive.')
    if (!elegidas.facebook && !elegidas.youtube && !elegidas.tiktok) e.push('Elige al menos una red.')
    if (modo === 'luego') {
      if (!cuando) e.push('Elige el día y la hora.')
      else if (new Date(cuando).getTime() < Date.now() + 3 * 60000) e.push('La hora debe ser al menos 3 minutos desde ahora.')
      if (elegidas.tiktok) e.push('TikTok se publica al momento: quítalo o elige "Publicar ahora".')
    }
    if (elegidas.tiktok) {
      if (!creador) e.push('Espera a que TikTok entregue los datos de tu cuenta.')
      if (!tt.privacidad) e.push('En TikTok, elige quién puede ver el video.')
      if (tt.comercial && !tt.marcaPropia && !tt.marcaTercero) e.push('Si el video promociona algo, indica si es tu marca o contenido de marca.')
      if (creador?.max_seg && video?.duracion_seg && video.duracion_seg > creador.max_seg) e.push(`El video dura más de lo que permite esta cuenta de TikTok (${creador.max_seg} s).`)
    }
    return e
  }, [video, elegidas, modo, cuando, creador, tt])

  async function enviar() {
    setEnviando(true); setResultados({})
    const res = {}
    const cuerpo = {}
    if (elegidas.facebook) cuerpo.facebook = { descripcion: fb.descripcion }
    if (elegidas.youtube) cuerpo.youtube = { titulo: yt.titulo, descripcion: yt.descripcion, tags: yt.tags, privacidad: yt.privacidad }
    if (modo === 'luego') cuerpo.cuando = aIso(cuando)
    if (cuerpo.facebook || cuerpo.youtube) {
      try {
        const r = await api.publicar(grupoId, video.id, cuerpo)
        Object.assign(res, r.resultado)
      } catch (e) {
        for (const red of ['facebook', 'youtube']) if (cuerpo[red]) res[red] = { ok: false, error: e.message }
      }
    }
    if (elegidas.tiktok) {
      try {
        const r = await api.tiktokPublicar(grupoId, video.id, {
          descripcion: tt.descripcion, privacidad: tt.privacidad, comentarios: tt.comentarios, duo: tt.duo, stitch: tt.stitch,
          comercial: tt.comercial, marca_propia: tt.marcaPropia, marca_tercero: tt.marcaTercero,
        })
        res.tiktok = { ok: true, mensaje: r.mensaje || 'Enviado a TikTok.' }
      } catch (e) {
        res.tiktok = { ok: false, error: e.message }
      }
    }
    setResultados(res); setEnviando(false); leerEstado()
  }

  async function cancelar(p) {
    try { await api.cancelar(grupoId, p.red, p.id) } catch (e) { setResultados((r) => ({ ...r, [p.red]: { ok: false, error: e.message } })) }
    leerEstado()
  }

  if (cargando) return <div className="flex-1" />
  if (!grupos.length) {
    return (
      <section className="mx-auto w-full max-w-3xl px-4 py-12 text-center sm:px-8">
        <h1 className="text-2xl font-bold">Publicar</h1>
        <p className="mt-3 text-slate">Para publicar primero crea un grupo y conecta sus redes y su Drive.</p>
        <button type="button" onClick={onNuevoGrupo} className={`${BOTON} mt-6`}>Crear mi primer grupo</button>
      </section>
    )
  }

  const conectadas = redes ? ['facebook', 'youtube', 'tiktok'].filter((r) => redes[r]) : []
  const sinNada = redes && !redes.drive
  const foto = fotoPagina?.(grupoId)

  return (
    <section className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-4 py-8 sm:px-8">
      <header>
        <h1 className="text-2xl font-bold">Publicar</h1>
        <p className="mt-1 text-sm text-slate">Elige un video de tu Drive y publícalo en tus redes, ya o a una hora.</p>
      </header>

      <div className={TARJETA}>
        <label className={ETIQUETA} htmlFor="pub-grupo">1 · Grupo</label>
        <div className="flex items-center gap-3">
          {foto && <img src={foto} alt="" className="h-11 w-11 shrink-0 rounded-xl object-cover" />}
          <select id="pub-grupo" value={grupoId} onChange={(e) => setGrupoId(e.target.value)} className={CAMPO}>
            {grupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
          </select>
        </div>
        {errorRedes && <p role="alert" className="mt-3 text-sm text-red-600">{errorRedes}</p>}
        {redes && !sinNada && (
          <p className="mt-3 text-sm text-slate">
            {conectadas.length ? `Redes conectadas: ${conectadas.map((r) => NOMBRES[r]).join(', ')}.` : 'Este grupo todavía no tiene redes conectadas. Conéctalas en Mis grupos.'}
          </p>
        )}
        {sinNada && (
          <p className="mt-3 text-sm text-slate">Este grupo todavía no tiene Drive conectado.{' '}
            <button type="button" onClick={() => onDrive(grupoId)} className="font-semibold text-brand underline">Conectar Drive</button></p>
        )}
      </div>

      {redes?.drive && (
        <div className={TARJETA}>
          <span className={ETIQUETA}>2 · Video</span>
          {video ? (
            <div className="flex items-center gap-4">
              {video.miniatura ? <img src={video.miniatura} alt="" referrerPolicy="no-referrer" className="h-20 w-32 shrink-0 rounded-xl object-cover" />
                : <span className="flex h-20 w-32 shrink-0 items-center justify-center rounded-xl bg-canvas text-slate"><Film size={28} aria-hidden="true" /></span>}
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{video.nombre}</p>
                {video.duracion_seg && <p className="text-sm text-slate">{Math.round(video.duracion_seg)} s</p>}
              </div>
              <button type="button" onClick={() => setVideo(null)} aria-label="Cambiar de video" className="flex h-9 w-9 items-center justify-center rounded-lg text-slate hover:bg-canvas"><X size={18} aria-hidden="true" /></button>
            </div>
          ) : (
            <>
              <nav aria-label="Ruta en Drive" className="mb-3 flex flex-wrap items-center gap-1 text-sm text-slate">
                {(carpeta?.ruta || []).map((r, i, a) => (
                  <span key={r.id} className="flex items-center gap-1">
                    {i > 0 && <ChevronRight size={14} aria-hidden="true" />}
                    <button type="button" disabled={i === a.length - 1} onClick={() => setIdCarpeta(i === 0 ? null : r.id)} className="hover:text-navy disabled:font-semibold disabled:text-navy">{r.nombre}</button>
                  </span>
                ))}
              </nav>
              {errorCarpeta && <p role="alert" className="text-sm text-red-600">{errorCarpeta}</p>}
              {cargandoCarpeta && !carpeta && <p className="text-sm text-slate">Cargando tu Drive…</p>}
              {carpeta && (
                <ul className="divide-y divide-edge rounded-xl border border-edge">
                  {carpeta.carpetas.map((f) => (
                    <li key={f.id}><button type="button" onClick={() => setIdCarpeta(f.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left text-sm hover:bg-canvas">
                      <Folder size={18} aria-hidden="true" className="text-slate" /><span className="truncate">{f.nombre}</span></button></li>
                  ))}
                  {carpeta.archivos.filter((f) => VIDEO.test(f.nombre)).map((f) => (
                    <li key={f.id}><button type="button" onClick={() => elegirVideo(f)} className="flex w-full items-center gap-3 px-4 py-3 text-left text-sm hover:bg-canvas">
                      <Film size={18} aria-hidden="true" className="text-brand" /><span className="truncate">{f.nombre}</span></button></li>
                  ))}
                  {!carpeta.carpetas.length && !carpeta.archivos.some((f) => VIDEO.test(f.nombre)) && <li className="px-4 py-6 text-center text-sm text-slate">No hay videos en esta carpeta.</li>}
                </ul>
              )}
            </>
          )}
        </div>
      )}

      {video && conectadas.length > 0 && (
        <div className={TARJETA}>
          <span className={ETIQUETA}>3 · Redes</span>
          <div className="flex flex-col gap-5">
            {conectadas.includes('facebook') && (
              <div>
                <Casilla marcada={elegidas.facebook} onChange={(v) => setElegidas((x) => ({ ...x, facebook: v }))}><b>Facebook</b> (reel)</Casilla>
                {elegidas.facebook && <textarea value={fb.descripcion} onChange={(e) => setFb({ descripcion: e.target.value })} rows={3} maxLength={2200} placeholder="Descripción del reel" aria-label="Descripción de Facebook" className={`${CAMPO} mt-3`} />}
              </div>
            )}
            {conectadas.includes('youtube') && (
              <div>
                <Casilla marcada={elegidas.youtube} onChange={(v) => setElegidas((x) => ({ ...x, youtube: v }))}><b>YouTube</b></Casilla>
                {elegidas.youtube && (
                  <div className="mt-3 flex flex-col gap-3">
                    <input value={yt.titulo} onChange={(e) => setYt({ ...yt, titulo: e.target.value })} maxLength={100} placeholder="Título" aria-label="Título de YouTube" className={CAMPO} />
                    <textarea value={yt.descripcion} onChange={(e) => setYt({ ...yt, descripcion: e.target.value })} rows={3} maxLength={4900} placeholder="Descripción" aria-label="Descripción de YouTube" className={CAMPO} />
                    <input value={yt.tags} onChange={(e) => setYt({ ...yt, tags: e.target.value })} placeholder="Etiquetas separadas por coma" aria-label="Etiquetas de YouTube" className={CAMPO} />
                    <select value={yt.privacidad} onChange={(e) => setYt({ ...yt, privacidad: e.target.value })} aria-label="Privacidad en YouTube" className={CAMPO}>
                      {PRIV_YT.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
                    </select>
                  </div>
                )}
              </div>
            )}
            {conectadas.includes('tiktok') && (
              <div>
                <Casilla marcada={elegidas.tiktok} onChange={(v) => setElegidas((x) => ({ ...x, tiktok: v }))}><b>TikTok</b> (se publica al momento)</Casilla>
                {elegidas.tiktok && (
                  <div className="mt-3 flex flex-col gap-4">
                    {errorCreador && <p role="alert" className="text-sm text-red-600">{errorCreador}</p>}
                    {!creador && !errorCreador && <p className="text-sm text-slate">Consultando tu cuenta de TikTok…</p>}
                    {creador && (
                      <>
                        <p className="text-sm text-slate">Publicarás como <b className="text-navy">{creador.usuario}</b>.</p>
                        <textarea value={tt.descripcion} onChange={(e) => setTt({ ...tt, descripcion: e.target.value })} rows={3} maxLength={2200} placeholder="Título o descripción (puedes editarla)" aria-label="Descripción de TikTok" className={CAMPO} />
                        <div>
                          <label htmlFor="pub-tt-priv" className={ETIQUETA}>¿Quién puede ver este video?</label>
                          <select id="pub-tt-priv" value={tt.privacidad} onChange={(e) => setTt({ ...tt, privacidad: e.target.value })} className={CAMPO}>
                            <option value="">Elige una opción…</option>
                            {PRIV_TT.filter(([v]) => opcionesTt.includes(v)).map(([v, t]) => (
                              <option key={v} value={v} disabled={v === 'privado' && privadoPorMarca}>{t}{v === 'privado' && privadoPorMarca ? ' (no disponible con contenido de marca)' : ''}</option>
                            ))}
                          </select>
                        </div>
                        <fieldset className="flex flex-col gap-2">
                          <legend className={ETIQUETA}>Permitir</legend>
                          <Casilla marcada={tt.comentarios} bloqueada={creador.comentarios_bloqueados} ayuda={creador.comentarios_bloqueados ? 'Desactivado en los ajustes de tu cuenta de TikTok' : undefined} onChange={(v) => setTt({ ...tt, comentarios: v })}>Comentarios</Casilla>
                          <Casilla marcada={tt.duo} bloqueada={creador.duo_bloqueado} ayuda={creador.duo_bloqueado ? 'Desactivado en los ajustes de tu cuenta de TikTok' : undefined} onChange={(v) => setTt({ ...tt, duo: v })}>Dúo</Casilla>
                          <Casilla marcada={tt.stitch} bloqueada={creador.stitch_bloqueado} ayuda={creador.stitch_bloqueado ? 'Desactivado en los ajustes de tu cuenta de TikTok' : undefined} onChange={(v) => setTt({ ...tt, stitch: v })}>Stitch</Casilla>
                        </fieldset>
                        <div className="flex flex-col gap-2">
                          <Casilla marcada={tt.comercial} onChange={(v) => setTt({ ...tt, comercial: v, ...(v ? {} : { marcaPropia: false, marcaTercero: false }) })}>Este video promociona algo (revelar contenido comercial)</Casilla>
                          {tt.comercial && (
                            <div className="ml-7 flex flex-col gap-2">
                              <Casilla marcada={tt.marcaPropia} onChange={(v) => setTt({ ...tt, marcaPropia: v })}>Tu marca (te promocionas a ti o a tu negocio)</Casilla>
                              <Casilla marcada={tt.marcaTercero} onChange={(v) => setTt({ ...tt, marcaTercero: v })}>Contenido de marca (promocionas a un tercero)</Casilla>
                            </div>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {video && conectadas.length > 0 && (
        <div className={TARJETA}>
          <span className={ETIQUETA}>4 · Cuándo</span>
          <div className="flex flex-wrap items-center gap-5 text-sm">
            <label className="flex items-center gap-2"><input type="radio" name="pub-modo" checked={modo === 'ahora'} onChange={() => setModo('ahora')} className="accent-[var(--color-brand)]" />Publicar ahora</label>
            <label className="flex items-center gap-2"><input type="radio" name="pub-modo" checked={modo === 'luego'} onChange={() => { setModo('luego'); if (!cuando) setCuando(localMin(60)) }} className="accent-[var(--color-brand)]" />Programar</label>
            {modo === 'luego' && <input type="datetime-local" value={cuando} min={localMin(3)} onChange={(e) => setCuando(e.target.value)} aria-label="Día y hora" className={`${CAMPO} w-auto`} />}
          </div>
          {modo === 'luego' && <p className="mt-3 text-sm text-slate">Facebook y YouTube salen solos a esa hora, aunque cierres la página. TikTok todavía no se puede programar aquí.</p>}

          {elegidas.tiktok && (
            <p className="mt-5 text-xs text-slate">
              Al publicar en TikTok aceptas la{' '}
              {tt.comercial && tt.marcaTercero
                ? <><a href="https://www.tiktok.com/legal/page/global/bc-policy/en" target="_blank" rel="noreferrer" className="underline">Política de contenido de marca</a>{' y la '}</> : null}
              <a href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en" target="_blank" rel="noreferrer" className="underline">Confirmación de uso de música de TikTok</a>.
              {' '}Tu video solo se envía a TikTok cuando pulsas Publicar.
            </p>
          )}

          {problemas.length > 0 && video && (
            <ul className="mt-5 list-disc pl-5 text-sm text-slate">{problemas.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
          <button type="button" onClick={enviar} disabled={enviando || problemas.length > 0} className={`${BOTON} mt-5`}>
            <Send size={18} aria-hidden="true" />{enviando ? 'Enviando…' : modo === 'luego' ? 'Programar' : 'Publicar'}
          </button>

          {Object.keys(resultados).length > 0 && (
            <ul aria-live="polite" className="mt-5 flex flex-col gap-2 text-sm">
              {Object.entries(resultados).map(([red, r]) => (
                <li key={red} className={r.ok ? 'text-emerald-600' : 'text-red-600'}><b>{NOMBRES[red]}:</b> {r.ok ? r.mensaje : r.error}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {estado.length > 0 && (
        <div className={TARJETA}>
          <span className={ETIQUETA}>Últimas publicaciones</span>
          <ul className="divide-y divide-edge">
            {estado.map((p) => {
              const [texto, color] = ESTADO[p.estado] || [p.estado, 'text-slate']
              return (
                <li key={`${p.red}-${p.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 text-sm">
                  <span className="w-20 shrink-0 font-semibold">{NOMBRES[p.red]}</span>
                  <span className="min-w-0 flex-1 truncate">{p.titulo || p.archivo}</span>
                  <span className="text-slate">{formatoHora(p.programada_para)}</span>
                  <span className={`font-semibold ${color}`} title={p.mensaje || undefined}>{texto}</span>
                  {p.cancelable && <button type="button" onClick={() => cancelar(p)} className="text-slate underline hover:text-navy">Cancelar</button>}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </section>
  )
}
