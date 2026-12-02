
import { useCallback, useEffect, useRef, useState } from 'react'
import { Check } from 'lucide-react'
import CampoSecreto from '../components/CampoSecreto.jsx'
import { TikTok as IconoTiktok } from '../components/Iconos.jsx'
import { prepararFoto } from '../foto.js'

const BOTON_NEGRO = 'inline-flex h-9 items-center bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const BOTON_LINEA = 'inline-flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const MOTIVOS_TIKTOK = {
  cancelado: 'Cancelaste la conexión con TikTok.',
  no_configurado: 'TikTok todavía no está configurado en este servidor.',
  grupo_invalido: 'Ese grupo no existe. Vuelve a intentarlo desde tu grupo.',
  estado_invalido: 'No se pudo confirmar la conexión con TikTok. Inténtalo de nuevo.',
  sesion_invalida: 'Tu sesión cambió mientras conectabas TikTok. Inténtalo de nuevo.',
  tiktok_fallo: 'TikTok no respondió bien. Inténtalo de nuevo en un momento.',
  faltan_permisos: 'Debes aceptar todos los permisos de TikTok, incluido el de publicar videos.',
  cuenta_repetida: 'Esa cuenta de TikTok ya está conectada a otro grupo. Cada grupo necesita su propia cuenta de TikTok.',
  cuenta_otro_usuario: 'Esta cuenta ya está enlazada a otro usuario.',
}
const CAMPO = 'mt-2 h-11 w-full border border-line bg-white px-3 text-sm outline-none transition focus:border-black'

// Formulario de la API key. La key solo vive aquí mientras se escribe: al conectar, el servidor la cifra y no vuelve nunca.
function Formulario({ id, onConectar, onCancelar }) {
  const [key, setKey] = useState('')
  const [ver, setVer] = useState(false)
  const [error, setError] = useState(null)
  const [enviando, setEnviando] = useState(false)

  async function enviar(e) {
    e.preventDefault()
    if (!key.trim() || enviando) return
    setEnviando(true); setError(null)
    try {
      await onConectar(key.trim())
    } catch (err) {
      setError(err.message || 'No se pudo conectar TikTok.')
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} className="max-w-md" autoComplete="off">
      <label className="block text-sm">
        API key de BulkPublish
        <span className="relative block">
          <CampoSecreto id={id} visible={ver} value={key} onChange={(e) => setKey(e.target.value)} maxLength={300}
            placeholder="Pega aquí la key completa" className={`${CAMPO} pr-20`} autoComplete="off" spellCheck={false} />
          <button type="button" onClick={() => setVer((v) => !v)} aria-pressed={ver}
            className="absolute right-1 top-3 h-9 px-3 text-xs text-muted underline underline-offset-4 hover:text-black">
            {ver ? 'Ocultar' : 'Mostrar'}
          </button>
        </span>
      </label>

      <details className="mt-6 text-xs leading-relaxed text-[#333]">
        <summary className="cursor-pointer font-semibold">¿Dónde consigo la API key?</summary>
        <div className="mt-3 space-y-3 border-l border-soft pl-4">
          <p>TikTok se conecta por BulkPublish (app.bulkpublish.com). Allí conecta la cuenta de TikTok del proyecto y crea una API key en la
            configuración de tu cuenta. <span className="font-semibold">Una key corresponde a una cuenta de TikTok</span>, así que cada grupo usa la suya.</p>
          <p>Usa una key de propietario o administrador: la de un colaborador no puede publicar directo.</p>
          <p>La app comprueba la key con BulkPublish antes de guardarla y la guarda cifrada. No se vuelve a mostrar.</p>
        </div>
      </details>

      {error && <p role="alert" className="mt-6 border border-rec px-3.5 py-3 text-xs leading-relaxed text-rec">{error}</p>}

      <div className="mt-8 flex flex-wrap items-center gap-3">
        <button type="submit" disabled={!key.trim() || enviando} className={`h-12 px-6 text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>
          {enviando ? 'Comprobando con BulkPublish…' : 'Conectar TikTok'}
        </button>
        {onCancelar && <button type="button" onClick={onCancelar} disabled={enviando} className="h-9 px-3 text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>}
      </div>
    </form>
  )
}

// Cuentas nuevas: se conectan con el inicio de sesión OFICIAL de TikTok (Login Kit). No se pide ninguna API key.
function ConectarOficial({ id, onConectar, ocupado }) {
  return (
    <div id={id} tabIndex={-1} className="max-w-md border border-soft px-4 py-4 outline-none">
      <p className="text-sm font-semibold">Conecta tu cuenta de TikTok</p>
      <p className="mt-2 text-xs leading-relaxed text-[#333]">Inicias sesión en TikTok y le das permiso a Dedika para publicar videos en tu cuenta. Tú decides la privacidad y los ajustes de cada video antes de publicarlo.</p>
      <button type="button" onClick={onConectar} disabled={ocupado} className={`mt-4 h-12 px-6 text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>{ocupado ? 'Abriendo TikTok…' : 'Conectar con TikTok'}</button>
    </div>
  )
}

// Pantalla TikTok: una cuenta por grupo, conectada con la API key de BulkPublish. Se abre desde el "+" de TikTok de cada grupo.
export default function TiktokConfig({ grupos, cuentas, listo, onCuentas, api, abrir, onVolver, aviso = null }) {
  const [editando, setEditando] = useState(null)   // grupoId cuyo formulario está abierto aunque ya tenga cuenta
  const [estados, setEstados] = useState({})       // grupoId -> { cargando, error }
  const [ocupado, setOcupado] = useState(null)
  const [fotoOcupada, setFotoOcupada] = useState(null)
  const [errorFoto, setErrorFoto] = useState({})   // grupoId -> texto
  const [confirmar, setConfirmar] = useState(null)
  const [confirmarMedios, setConfirmarMedios] = useState(null)
  const [borrando, setBorrando] = useState(null)
  const [mensaje, setMensaje] = useState(null)
  const probados = useRef(new Set())
  const sigue = useRef(true)

  const usan = grupos.filter((g) => g.redes.includes('tiktok'))
  const cuentaDe = (gid) => cuentas.find((c) => c.grupo_id === gid && c.conectado) || null
  const poner = (c) => onCuentas((prev) => [...prev.filter((x) => x.grupo_id !== c.grupo_id), c])

  useEffect(() => () => { sigue.current = false }, [])
  useEffect(() => {   // al volver del inicio de sesión de TikTok (?tiktok=ok o ?tiktok=<motivo>)
    if (!aviso) return
    setMensaje(aviso.tipo === 'ok' ? { tipo: 'ok', texto: 'TikTok conectado.' } : { tipo: 'error', texto: MOTIVOS_TIKTOK[aviso.motivo] || 'No se pudo conectar TikTok. Inténtalo de nuevo.' })
    try { window.history.replaceState(null, '', window.location.pathname) } catch { /* sin historial */ }
  }, [aviso])
  useEffect(() => {
    if (!abrir || !listo) return
    document.getElementById(`tt-${abrir}`)?.scrollIntoView({ block: 'start' })
  }, [abrir, listo])

  const probar = useCallback(async (gid) => {
    setEstados((s) => ({ ...s, [gid]: { cargando: true, error: null } }))
    try {
      const r = await api.probar(gid)
      if (!sigue.current) return
      setEstados((s) => ({ ...s, [gid]: { cargando: false, error: null } }))
      onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, ...r.cuenta } : c)))
    } catch (e) {
      if (!sigue.current) return
      setEstados((s) => ({ ...s, [gid]: { cargando: false, error: e.message || 'No pude comprobar TikTok.' } }))
      if (e.reautorizar) onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, estado: 'reautorizar' } : c)))
    }
  }, [api, onCuentas])

  // Al entrar, comprueba cada cuenta conectada (una vez por visita).
  useEffect(() => {
    cuentas.filter((c) => c.conectado && !c.oficial && !probados.current.has(c.grupo_id)).forEach((c) => { probados.current.add(c.grupo_id); probar(c.grupo_id) })
  }, [cuentas, probar])

  async function conectar(g, apiKey) {
    const r = await api.conectar(g.id, { api_key: apiKey }) // si falla, el formulario muestra el motivo y no se pierde lo escrito
    probados.current.add(g.id)
    poner(r.cuenta)
    setEditando(null)
    setEstados((s) => ({ ...s, [g.id]: { cargando: false, error: null } }))
    setMensaje(r.aviso ? { tipo: 'aviso', texto: r.aviso } : { tipo: 'ok', texto: `TikTok conectado al grupo «${g.nombre}».` })
  }

  async function conectarOficial(g) {
    setOcupado(g.id); setMensaje(null)
    try {
      const r = await api.conectarOficial(g.id)   // en producción sale a TikTok y no vuelve hasta que la persona termina
      if (r?.cuenta) { poner(r.cuenta); setMensaje({ tipo: 'ok', texto: `TikTok conectado al grupo «${g.nombre}».` }) }
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo abrir TikTok.' })
    } finally { setOcupado(null) }
  }

  async function desconectar(g) {
    const oficial = !!cuentaDe(g.id)?.oficial
    setOcupado(g.id); setConfirmar(null); setMensaje(null)
    try {
      await (oficial ? api.desconectarOficial(g.id) : api.desconectar(g.id))
      onCuentas((prev) => prev.filter((c) => c.grupo_id !== g.id))
      probados.current.delete(g.id)
      setEstados((s) => { const { [g.id]: _quitado, ...resto } = s; return resto })
      setMensaje({ tipo: 'ok', texto: oficial ? `TikTok desconectado de «${g.nombre}». Se revocó el acceso en TikTok y se borraron tus datos de TikTok en Dedika.` : `TikTok desconectado de «${g.nombre}». Tu cuenta de TikTok no se tocó; la key sigue existiendo en BulkPublish (bórrala allá si ya no la usas).` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo desconectar.' })
    } finally { setOcupado(null) }
  }

  async function borrarMedios(g) {
    setBorrando(g.id); setConfirmarMedios(null); setMensaje(null)
    try {
      const r = await api.borrarMedios(g.id)
      const n = r.borrados
      const texto = n === 0
        ? `No había medios guardados en BulkPublish para «${g.nombre}».`
        : `Se borraron ${n} ${n === 1 ? 'archivo' : 'archivos'} de BulkPublish.${r.quedan > 0 ? ` Quedan ${r.quedan}: vuelve a pulsar «Borrar medios».` : ''}`
      setMensaje({ tipo: 'ok', texto })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudieron borrar los medios.' })
    } finally { setBorrando(null) }
  }

  async function elegirFoto(g, archivo) {
    if (!archivo) return
    setFotoOcupada(g.id); setErrorFoto((s) => ({ ...s, [g.id]: null }))
    try {
      poner(await api.ponerFoto(g.id, await prepararFoto(archivo)))
    } catch (e) {
      setErrorFoto((s) => ({ ...s, [g.id]: e.message || 'No se pudo guardar la foto.' }))
    } finally { setFotoOcupada(null) }
  }

  async function quitarFoto(g) {
    setFotoOcupada(g.id); setErrorFoto((s) => ({ ...s, [g.id]: null }))
    try {
      poner(await api.quitarFoto(g.id))
    } catch (e) {
      setErrorFoto((s) => ({ ...s, [g.id]: e.message || 'No se pudo quitar la foto.' }))
    } finally { setFotoOcupada(null) }
  }

  if (!listo) return <div className="flex-1" />

  if (!usan.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="max-w-md text-3xl font-medium leading-tight tracking-tight sm:text-4xl">Ningún grupo usa TikTok</h1>
        <p className="mt-5 max-w-sm text-sm font-light leading-relaxed text-[#333]">
          Para conectar una cuenta, elige TikTok en la configuración de un grupo (Mis grupos).
        </p>
        <button type="button" onClick={onVolver} className="mt-10 h-12 w-48 justify-center bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222]">Mis grupos</button>
      </div>
    )
  }

  return (
    <div className="w-full px-6 py-12 sm:px-12 sm:py-14">
      <p className="etiqueta text-muted">TikTok</p>

      {mensaje && (
        <p role={mensaje.tipo === 'ok' ? 'status' : 'alert'}
          className={`mt-6 max-w-xl border px-3.5 py-3 text-xs leading-relaxed ${mensaje.tipo === 'error' ? 'border-rec text-rec' : mensaje.tipo === 'aviso' ? 'border-warn text-warn' : 'border-black'}`}>
          {mensaje.texto}
        </p>
      )}

      <div className="mt-10 divide-y divide-soft border-b border-soft">
        {usan.map((g) => {
          const c = cuentaDe(g.id)
          const e = estados[g.id] || {}
          const reautorizar = c?.estado === 'reautorizar'
          const trabajando = ocupado === g.id
          const usuario = c?.usuario ? (c.oficial || c.usuario.startsWith('@') ? c.usuario : `@${c.usuario}`) : null
          return (
            <section key={g.id} id={`tt-${g.id}`} aria-label={`TikTok de ${g.nombre}`} className="py-8 first:pt-0">
              <h2 className="break-words text-4xl font-medium tracking-tight">{g.nombre}</h2>
              <p className="mt-2 text-base text-muted">{c ? (usuario || 'Cuenta de TikTok') : 'TikTok sin conectar'}</p>

              <div className="mt-8 flex flex-wrap items-start gap-x-12 gap-y-8">
                <div className="flex items-center gap-3">
                  <span className="text-base">TikTok</span>
                  <span className="relative">
                    <span className="flex h-20 w-20 items-center justify-center overflow-hidden rounded-full border border-soft bg-[#f1f1f1]">
                      {c?.foto ? <img src={c.foto} alt={`Foto de ${usuario || 'la cuenta'}`} className="h-full w-full object-cover" /> : <IconoTiktok size={38} />}
                    </span>
                    {c ? (
                      <span aria-hidden="true" className={`absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white shadow-sm ${reautorizar ? 'text-warn' : 'text-ok'}`}>
                        {reautorizar ? <span className="text-base font-semibold leading-none">!</span> : <Check size={16} strokeWidth={2.4} />}
                      </span>
                    ) : (
                      <button type="button" onClick={() => conectarOficial(g)} disabled={trabajando} aria-label={`Conectar TikTok de ${g.nombre}`}
                        className="absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white text-base leading-none shadow-sm transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
                        +
                      </button>
                    )}
                  </span>
                </div>

                <div className="min-w-0 flex-1 basis-80">
                  {c?.oficial && (
                    <>
                      <p className="flex items-center gap-2 text-sm">
                        <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-ok" />
                        <span className="font-medium text-ok">Conectado con TikTok</span>
                      </p>
                      <p className="mt-2 max-w-md text-xs leading-relaxed text-muted">Publicas con tu propia cuenta de TikTok. Al desconectar se revoca el acceso en TikTok y se borran tus datos de Dedika.</p>
                      <div className="mt-6 flex flex-wrap items-center gap-2">
                        {confirmar === g.id ? (
                          <span className="flex flex-wrap items-center gap-3 text-xs">
                            <span>¿Desconectar TikTok de este grupo?</span>
                            <button type="button" onClick={() => desconectar(g)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, desconectar</button>
                            <button type="button" onClick={() => setConfirmar(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                          </span>
                        ) : (
                          <button type="button" onClick={() => setConfirmar(g.id)} disabled={trabajando} className={BOTON_LINEA}>Desconectar</button>
                        )}
                      </div>
                    </>
                  )}
                  {c && !c.oficial && (
                    <>
                      <p className="flex items-center gap-2 text-sm">
                        <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${reautorizar ? 'bg-warn' : 'bg-ok'}`} />
                        <span className={`font-medium ${reautorizar ? 'text-warn' : 'text-ok'}`}>{reautorizar ? 'Hay que volver a pegar la key' : 'Conectado'}</span>
                        <span className="text-xs text-muted">· key terminada en {c.key_ultimos4}</span>
                      </p>
                      {e.error && <p role="alert" className="mt-3 max-w-md text-xs leading-relaxed text-rec">{e.error}</p>}

                      <div className="mt-6 flex flex-wrap items-center gap-2">
                        <button type="button" onClick={() => probar(g.id)} disabled={e.cargando} className={BOTON_NEGRO}>{e.cargando ? 'Probando…' : 'Probar'}</button>
                        <button type="button" onClick={() => setEditando(editando === g.id ? null : g.id)} className={BOTON_LINEA}>{editando === g.id ? 'Cerrar' : reautorizar ? 'Pegar key nueva' : 'Cambiar key'}</button>
                        {confirmarMedios === g.id ? (
                          <span className="flex flex-wrap items-center gap-3 pl-2 text-xs">
                            <span>¿Borrar los videos guardados en BulkPublish? No toca TikTok ni lo ya publicado.</span>
                            <button type="button" onClick={() => borrarMedios(g)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, borrar medios</button>
                            <button type="button" onClick={() => setConfirmarMedios(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                          </span>
                        ) : (
                          <button type="button" onClick={() => setConfirmarMedios(g.id)} disabled={borrando === g.id}
                            className="h-9 px-3 text-xs text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">{borrando === g.id ? 'Borrando…' : 'Borrar medios'}</button>
                        )}
                        {confirmar === g.id ? (
                          <span className="flex flex-wrap items-center gap-3 pl-2 text-xs">
                            <span>¿Desconectar? No borra nada en TikTok.</span>
                            <button type="button" onClick={() => desconectar(g)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, desconectar</button>
                            <button type="button" onClick={() => setConfirmar(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                          </span>
                        ) : (
                          <button type="button" onClick={() => setConfirmar(g.id)} disabled={trabajando}
                            className="h-9 px-3 text-xs text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">Desconectar</button>
                        )}
                      </div>
                    </>
                  )}

                  {!c && <ConectarOficial id={`tt-key-${g.id}`} onConectar={() => conectarOficial(g)} ocupado={trabajando} />}
                  {c && !c.oficial && editando === g.id && (
                    <div className="mt-8 border-t border-soft pt-6">
                      <Formulario id={`tt-key-${g.id}`} onConectar={(k) => conectar(g, k)} onCancelar={() => setEditando(null)} />
                    </div>
                  )}

                  {c && !c.oficial && (
                    <div className="mt-8 border-t border-soft pt-6">
                      <p className="text-sm font-medium">Foto de perfil <span className="font-normal text-muted">(opcional)</span></p>
                      <p className="mt-2 max-w-md text-xs leading-relaxed text-muted">
                        BulkPublish solo dice quién es la cuenta (su nombre); no entrega su foto de perfil. Por eso la pones tú. Se recorta en cuadrado,
                        se guarda en este grupo y solo se ve en la app: no cambia nada en TikTok.
                      </p>
                      <div className="mt-4 flex flex-wrap items-center gap-2">
                        <label className={`${BOTON_LINEA} cursor-pointer ${fotoOcupada === g.id ? 'pointer-events-none opacity-40' : ''}`}>
                          {fotoOcupada === g.id ? 'Guardando…' : c.foto ? 'Cambiar foto' : 'Poner foto'}
                          <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={fotoOcupada === g.id}
                            onChange={(ev) => { const a = ev.target.files?.[0]; ev.target.value = ''; elegirFoto(g, a) }} />
                        </label>
                        {c.foto && (
                          <button type="button" onClick={() => quitarFoto(g)} disabled={fotoOcupada === g.id}
                            className="h-9 px-3 text-xs text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">Quitar foto</button>
                        )}
                      </div>
                      {errorFoto[g.id] && <p role="alert" className="mt-3 max-w-md text-xs leading-relaxed text-rec">{errorFoto[g.id]}</p>}
                    </div>
                  )}
                </div>
              </div>
            </section>
          )
        })}
      </div>
    </div>
  )
}
