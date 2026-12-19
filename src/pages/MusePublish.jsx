import { useCallback, useEffect, useState } from 'react'
import { Clapperboard, ExternalLink, RefreshCw } from 'lucide-react'
import { museReal as api } from '../api.js'

// Marca que dejamos antes de ir a Google/Facebook a conectar una cuenta: al volver, Inicio abre esta pantalla (y no Mis grupos).
export const CLAVE_VUELTA_MUSE = 'dk_muse_vuelta'

const BOTON_NEGRO = 'inline-flex h-9 items-center gap-2 bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const BOTON_LINEA = 'inline-flex h-9 items-center gap-2 border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const TARJETA = 'rounded-xl border border-edge bg-white p-5'

const MOTIVOS = {
  cancelado: 'Cancelaste la autorización. Esa cuenta sigue sin conectarse.',
  estado_invalido: 'El enlace de autorización venció. Vuelve a pulsar Conectar.',
  faltan_permisos: 'No se entregaron todos los permisos. Al autorizar, deja marcadas todas las casillas.',
  sin_permiso_offline: 'No se entregó el permiso permanente. Vuelve a intentarlo y acepta todo lo que pide.',
  cuenta_repetida: 'Esa cuenta ya está conectada en otro grupo.',
  cuenta_otro_usuario: 'Esta cuenta ya está enlazada a otro usuario.',
  canal_repetido: 'Ese canal ya está conectado en otro grupo.',
  canal_otro_usuario: 'Esta cuenta ya está enlazada a otro usuario.',
  sin_canal: 'Esa cuenta de Google no tiene un canal de YouTube. Elige la cuenta o el canal correcto.',
  sin_paginas: 'Esa cuenta de Facebook no administra ninguna página.',
  grupo_no_existe: 'Muse Publish no está preparado todavía.',
  sin_facebook: 'Muse Publish no está preparado todavía.',
  google_fallo: 'No se pudo completar la autorización. Inténtalo de nuevo.',
  facebook_fallo: 'Facebook no pudo completar la autorización. Inténtalo de nuevo.',
  carpetas_fallo: 'Se conectó, pero no pude preparar las carpetas en Drive. Inténtalo de nuevo.',
  tiktok_fallo: 'TikTok no pudo completar la autorización. Inténtalo de nuevo.',
  no_configurado: 'Faltan las credenciales de TikTok en Railway (TIKTOK_CLIENT_KEY y TIKTOK_CLIENT_SECRET).',
  grupo_invalido: 'Muse Publish no está preparado todavía.',
  sesion_invalida: 'Tu sesión cambió mientras autorizabas. Vuelve a pulsar Conectar.',
}
const NOMBRE_RED = { drive: 'Google Drive', youtube: 'YouTube', facebook: 'Facebook', tiktok: 'TikTok' }
const REDES_DE = { largo: ['youtube'], vertical: ['facebook', 'tiktok'], reel: ['youtube', 'facebook', 'tiktok'] }
const ETIQUETA = { pendiente: 'En espera', subiendo: 'Subiendo…', programado: 'Programado', publicado: 'Publicado', fallido: 'Falló', sin_confirmar: 'Sin confirmar', omitido: 'No se publicó',
  detectado: 'Detectado', procesando: 'Procesando…', listo: 'Listo', parcial: 'Parcial' }
const COLOR = { publicado: 'bg-emerald-50 text-emerald-700', listo: 'bg-emerald-50 text-emerald-700', programado: 'bg-sky-50 text-sky-700',
  subiendo: 'bg-amber-50 text-amber-700', procesando: 'bg-amber-50 text-amber-700', detectado: 'bg-amber-50 text-amber-700',
  sin_confirmar: 'bg-amber-50 text-amber-700', parcial: 'bg-amber-50 text-amber-700', fallido: 'bg-red-50 text-red-700' }

const Etiqueta = ({ estado }) => (
  <span className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${COLOR[estado] || 'bg-canvas text-slate'}`}>{ETIQUETA[estado] || estado}</span>
)

function duracion(seg) {
  if (!seg) return null
  const s = Math.round(seg)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`
}
function cuando(iso) {
  if (!iso) return null
  const [f, h] = String(iso).replace('Z', '').split('T')
  return `${f.slice(8, 10)}/${f.slice(5, 7)} ${(h || '').slice(0, 5)}`
}

function FilaCuenta({ nombre, ok, detalle, avisoReconectar, onConectar, onDesconectar, deshabilitado, children }) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-edge py-3 first:border-t-0 first:pt-0 last:pb-0">
      <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${ok ? 'bg-emerald-500' : 'bg-slate/40'}`} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">{nombre}</p>
        <p className="truncate text-xs text-slate">{avisoReconectar || detalle}</p>
      </div>
      {onConectar && <button type="button" onClick={onConectar} disabled={deshabilitado} className={ok && !avisoReconectar ? BOTON_LINEA : BOTON_NEGRO}>{ok && !avisoReconectar ? 'Cambiar cuenta' : avisoReconectar ? 'Reconectar' : 'Conectar'}</button>}
      {onDesconectar && ok && <button type="button" onClick={onDesconectar} disabled={deshabilitado} className={BOTON_LINEA}>Desconectar</button>}
      {children && <div className="basis-full pl-[22px]">{children}</div>}
    </div>
  )
}

function ElegirPagina({ grupoId, onListo, onError }) {
  const [paginas, setPaginas] = useState(null)
  const [ocupado, setOcupado] = useState(null)
  useEffect(() => { api.paginasFacebook(grupoId).then(setPaginas).catch((e) => { onError(e.message); setPaginas([]) }) }, [grupoId, onError])
  async function elegir(id) {
    setOcupado(id)
    try { await api.elegirPaginaFacebook(grupoId, id); onListo() } catch (e) { onError(e.message) } finally { setOcupado(null) }
  }
  if (!paginas) return <p className="text-sm text-slate">Cargando tus páginas de Facebook…</p>
  return (
    <div className={`${TARJETA} border-brand`}>
      <p className="text-sm font-semibold">¿En qué página de Facebook se publica Muse?</p>
      <ul className="mt-3 flex flex-col gap-2">
        {paginas.map((p) => (
          <li key={p.id}><button type="button" disabled={!!ocupado} onClick={() => elegir(p.id)} className={`${BOTON_LINEA} w-full justify-start`}>{ocupado === p.id ? 'Guardando…' : p.nombre}</button></li>
        ))}
      </ul>
    </div>
  )
}

function Video({ v, onReintentar }) {
  const reel = v.tipo === 'reel'
  // Cada tipo muestra sus redes (REDES_DE); una red ajena solo aparece si ya tiene algo.
  const propias = REDES_DE[v.tipo] || REDES_DE.largo
  const redes = [['youtube', 'YouTube', v.youtube], ['facebook', 'Facebook', v.facebook], ['tiktok', 'TikTok', v.tiktok || { estado: 'omitido' }]]
    .filter(([clave, , r]) => propias.includes(clave) || !['omitido', 'pendiente'].includes(r.estado))
  return (
    <li className={`${TARJETA} flex flex-col gap-3`}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold" title={v.archivo}>{v.archivo}</p>
          <p className="text-xs text-slate">
            Detectado {cuando(v.detectado)}{duracion(v.duracion_seg) ? ` · ${duracion(v.duracion_seg)}` : ''}{v.sale_para ? ` · sale a las ${cuando(v.sale_para)}` : ''}
          </p>
        </div>
        <span className="inline-flex shrink-0 items-center rounded-full border border-edge px-2.5 py-0.5 text-xs font-semibold text-slate">{reel ? 'Reel' : v.tipo === 'vertical' ? 'Largo vertical' : 'Video largo'}</span>
        <Etiqueta estado={v.estado} />
      </div>
      {v.titulo && <p className="text-xs text-slate">Título: <span className="text-navy">{v.titulo}</span>{!v.con_gemini && ' (Gemini no respondió: se usó el nombre del archivo)'}</p>}
      <div className={`grid gap-2 ${redes.length > 2 ? 'sm:grid-cols-3' : redes.length > 1 ? 'sm:grid-cols-2' : ''}`}>
        {redes.map(([clave, nombre, r]) => (
          <div key={clave} className="rounded-lg bg-canvas p-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold">{nombre}{clave === 'facebook' && r.formato ? (r.formato === 'reel' ? ' · Reel' : ' · video') : ''}{clave === 'youtube' && reel ? ' · Short' : ''}</span>
              <Etiqueta estado={r.estado} />
              {r.url && <a href={r.url} target="_blank" rel="noreferrer" aria-label={`Abrir en ${nombre}`} className="ml-auto text-slate hover:text-navy"><ExternalLink size={15} aria-hidden="true" /></a>}
            </div>
            {r.mensaje && <p className="mt-1.5 text-xs text-slate">{r.mensaje}</p>}
            {['fallido', 'omitido', 'pendiente'].includes(r.estado) && v.estado !== 'procesando' && v.estado !== 'detectado' && (
              <button type="button" onClick={() => onReintentar(v.id, clave, false)} className={`${BOTON_LINEA} mt-2`}>{r.estado === 'fallido' ? 'Reintentar' : 'Publicar'}</button>
            )}
            {r.estado === 'sin_confirmar' && (
              <button type="button" onClick={() => onReintentar(v.id, clave, true)} className={`${BOTON_LINEA} mt-2`}>Ya revisé: reintentar</button>
            )}
          </div>
        ))}
      </div>
    </li>
  )
}

// Muse Publish (solo administradores): Drive -> Gemini -> Facebook y YouTube, sin tocar los grupos normales.
export default function MusePublish({ aviso, onCalendario }) {
  const [e, setE] = useState(null)
  const [error, setError] = useState(null)
  const [msg, setMsg] = useState(null)
  const [ocupado, setOcupado] = useState(false)

  const cargar = useCallback(async () => {
    try { setE(await api.estado()); setError((x) => (x && x.fatal ? null : x)) } catch (err) { setError({ texto: err.message || 'No pude leer Muse Publish.', fatal: true }) }
  }, [])
  useEffect(() => { cargar() }, [cargar])
  useEffect(() => { const t = setInterval(cargar, 15000); return () => clearInterval(t) }, [cargar])
  useEffect(() => {
    if (!aviso) return
    if (aviso.tipo === 'ok') setMsg({ tipo: 'ok', texto: `${NOMBRE_RED[aviso.red] || 'La cuenta'} conectado.` })
    else if (aviso.tipo === 'error') setMsg({ tipo: 'error', texto: MOTIVOS[aviso.motivo] || MOTIVOS.google_fallo })
  }, [aviso])

  async function accion(fn) {
    setOcupado(true); setError(null)
    try { setE(await fn()) } catch (err) { setError({ texto: err.message || 'No se pudo completar.' }) } finally { setOcupado(false) }
  }
  function conectar(red) {
    try { window.sessionStorage.setItem(CLAVE_VUELTA_MUSE, '1') } catch { /* sin almacenamiento: al volver abrirá Mis grupos */ }
    // TikTok usa su propio Login Kit (cuenta oficial por grupo); las demás redes, su ruta de siempre.
    window.location.href = red === 'tiktok' ? `/api/tiktok/cuenta/iniciar?grupo=${encodeURIComponent(e.grupo_id)}` : `/api/${red}/conectar/${encodeURIComponent(e.grupo_id)}`
  }
  function desconectarTiktok() {
    if (!window.confirm('¿Desconectar TikTok? Se borran los permisos guardados y Muse dejará de publicar ahí.')) return
    accion(() => api.desconectarTiktok(e.grupo_id).then(() => api.estado()))
  }
  function desconectarRed(red) {
    const nombre = NOMBRE_RED[red]
    if (!window.confirm(`¿Desconectar ${nombre}? Se borran los permisos guardados y Muse dejará de publicar ahí. No se borra nada en ${nombre}. Después podrás conectar otra cuenta.`)) return
    accion(() => api.desconectarRed(red, e.grupo_id).then(() => api.estado()))
  }
  function reintentar(id, red, forzar) {
    if (forzar && !window.confirm('Antes de reintentar revisa en la red que el video NO haya salido; si ya salió se duplicaría. ¿Reintentar de todos modos?')) return
    accion(() => api.publicar(id, [red], forzar).then(() => api.estado()))
  }
  const falloElegir = useCallback((t) => setError({ texto: t }), [])

  if (!e) return <div className="p-8 text-sm text-slate">{error ? error.texto : 'Cargando…'}</div>
  const c = e.cuentas || {}
  const sana = (x) => x?.conectado && x.estado === 'conectado'
  const elegirFb = aviso?.red === 'facebook' && aviso.tipo === 'elegir' && !sana(c.facebook)

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6 p-4 sm:p-8">
      <header className="flex flex-wrap items-center gap-3">
        <Clapperboard size={26} strokeWidth={1.8} aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-bold">Muse Publish</h1>
          <p className="text-sm text-slate">Cada {e.reglas?.cada_min || 10} minutos revisa tres carpetas de Drive: el video largo sale en YouTube, su versión vertical en Facebook y TikTok, y cada reel corto en Facebook, como Short en YouTube y en TikTok.</p>
        </div>
      </header>

      {msg && <p role="status" className={`rounded-lg px-4 py-3 text-sm ${msg.tipo === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>{msg.texto}</p>}
      {error && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error.texto}</p>}

      {!e.preparado ? (
        <section className={TARJETA}>
          <h2 className="text-base font-semibold">Primero, prepara Muse Publish</h2>
          <p className="mt-1 text-sm text-slate">Crea tu espacio propio de Muse (aparte de tus grupos normales) para conectar su Drive, su YouTube, su Facebook y su TikTok.</p>
          <button type="button" disabled={ocupado} onClick={() => accion(api.preparar)} className={`${BOTON_NEGRO} mt-4`}>{ocupado ? 'Preparando…' : 'Preparar Muse Publish'}</button>
        </section>
      ) : (
        <>
          <section className={TARJETA} aria-label="Cuentas de Muse">
            <h2 className="mb-3 text-base font-semibold">Cuentas</h2>
            <FilaCuenta nombre="Google Drive" ok={sana(c.drive)} detalle={c.drive?.conectado ? c.drive.email : 'Sin conectar'}
              avisoReconectar={c.drive?.conectado && c.drive.estado !== 'conectado' ? 'Hay que volver a autorizar.' : null} onConectar={() => conectar('drive')} deshabilitado={ocupado} />
            <FilaCuenta nombre="YouTube" ok={sana(c.youtube)} detalle={c.youtube?.conectado ? c.youtube.nombre : 'Sin conectar'}
              avisoReconectar={c.youtube?.conectado && c.youtube.estado !== 'conectado' ? 'Hay que volver a autorizar.' : null} onConectar={() => conectar('youtube')} onDesconectar={() => desconectarRed('youtube')} deshabilitado={ocupado} />
            <FilaCuenta nombre="Facebook" ok={sana(c.facebook)} detalle={c.facebook?.conectado ? c.facebook.nombre : 'Sin conectar'}
              avisoReconectar={c.facebook?.conectado && c.facebook.estado !== 'conectado' ? 'Hay que volver a autorizar.' : null} onConectar={() => conectar('facebook')} onDesconectar={() => desconectarRed('facebook')} deshabilitado={ocupado} />
            <FilaCuenta nombre="TikTok" ok={sana(c.tiktok)} detalle={c.tiktok?.conectado ? c.tiktok.nombre : 'Sin conectar'}
              onConectar={() => conectar('tiktok')} onDesconectar={desconectarTiktok} deshabilitado={ocupado}>
              {c.tiktok?.conectado && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate">
                  <label htmlFor="tt-privacidad" className="font-semibold text-navy">Quién ve los videos en TikTok</label>
                  <select id="tt-privacidad" value={e.tiktok?.privacidad || 'privado'} disabled={ocupado}
                    onChange={(ev) => accion(() => api.privacidadTiktok(ev.target.value))} className="h-8 rounded-md border border-edge bg-white px-2 text-xs text-navy">
                    <option value="privado">Solo yo (pruebas)</option>
                    <option value="amigos">Amigos</option>
                    <option value="publico">Público</option>
                  </select>
                  <span>TikTok no programa: Muse guarda el video y lo envía a su hora.</span>
                </div>
              )}
            </FilaCuenta>
            <FilaCuenta nombre="Gemini" ok={!!e.gemini?.configurada} detalle={e.gemini?.configurada ? `API key terminada en ${e.gemini.ultimos4}` : 'Sin API key: se guarda en Configuración'} />
          </section>

          {elegirFb && <ElegirPagina grupoId={e.grupo_id} onListo={() => { setMsg({ tipo: 'ok', texto: 'Facebook conectado.' }); cargar() }} onError={falloElegir} />}

          <section className={`${TARJETA} flex flex-wrap items-center gap-4`} aria-label="Estado del reloj">
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-2 text-sm font-semibold">{e.activo ? 'Encendido' : 'Apagado'} <Etiqueta estado={e.activo ? 'listo' : 'pendiente'} /></p>
              <p className="text-xs text-slate">
                {e.ultima_revision ? `Última revisión: ${cuando(e.ultima_revision)} (UTC)` : 'Todavía no ha revisado la carpeta.'}
                {e.ultimo_error ? ` · ${e.ultimo_error}` : ''}
              </p>
              <p className="mt-1 text-xs text-slate">Si el video largo (horizontal o vertical) llega entre las 00:00 y las 4:59 (hora de Ciudad Juárez) se programa para las 5:00 (YouTube y Facebook lo programan en su propia red; TikTok no programa, así que Muse lo envía a esa hora); si llega después, sale en ese momento. En YouTube y Facebook sale público; en TikTok, según el selector de arriba.</p>
              <p className="mt-1 text-xs text-slate">Los reels se programan en la primera hora libre del día: {(e.reglas?.horas_reels || [6, 10, 13, 17, 20]).map((h) => h + ':00').join(', ')} (hora de Ciudad Juárez); si hoy ya no hay ninguna libre, pasan al día siguiente.</p>
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
                {[[e.carpeta, 'video largo → YouTube'], [e.carpeta_vertical, 'el largo en vertical → Facebook + TikTok'], [e.carpeta_reels, 'reels → Facebook + YouTube Shorts + TikTok']].map(([f, para]) => f && (
                  <a key={f.id} href={f.enlace} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-semibold underline">Carpeta «{f.nombre}» ({para}) <ExternalLink size={12} aria-hidden="true" /></a>
                ))}
              </div>
            </div>
            {e.activo && <button type="button" disabled={ocupado} onClick={() => accion(api.revisar)} className={BOTON_LINEA}><RefreshCw size={14} aria-hidden="true" />Revisar ahora</button>}
            <button type="button" disabled={ocupado} onClick={() => accion(() => api.activar(!e.activo))} className={e.activo ? BOTON_LINEA : BOTON_NEGRO}>{e.activo ? 'Pausar' : 'Encender'}</button>
          </section>

          {e.ya_publicados > 0 && (
            <p className="text-xs text-slate">
              {e.ya_publicados === 1 ? '1 video ya se publicó y salió de esta lista' : `${e.ya_publicados} videos ya se publicaron y salieron de esta lista`}. Aquí solo queda lo programado o lo que necesita revisión; todo lo demás lo ves en el Calendario.
              {onCalendario && <> <button type="button" onClick={onCalendario} className="font-semibold underline">Ver calendario</button></>}
            </p>
          )}

          {[['largo', 'Videos largos (YouTube)', 'la carpeta MUSE PUBLISH'], ['vertical', 'Largos en vertical (Facebook y TikTok)', 'la carpeta MUSE PUBLISH VERTICAL'], ['reel', 'Reels (Facebook, YouTube Shorts y TikTok)', 'la carpeta MUSE REELS']].map(([tipo, titulo, carpeta]) => {
            const lista = (e.videos || []).filter((v) => (v.tipo || 'largo') === tipo)
            return (
              <section key={tipo} aria-label={titulo}>
                <h2 className="mb-3 text-base font-semibold">{titulo}</h2>
                {lista.length ? (
                  <ul className="flex flex-col gap-3">{lista.map((v) => <Video key={v.id} v={v} onReintentar={reintentar} />)}</ul>
                ) : (
                  <p className={`${TARJETA} text-sm text-slate`}>No hay videos programados ni pendientes. Cuando pongas uno en {carpeta} de Drive, aparecerá aquí.</p>
                )}
              </section>
            )
          })}
        </>
      )}
    </div>
  )
}
