import { useCallback, useEffect, useRef, useState } from 'react'
import { Check } from 'lucide-react'
import { YouTube as IconoYoutube } from '../components/Iconos.jsx'

const BOTON_NEGRO = 'inline-flex h-9 items-center bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const BOTON_LINEA = 'inline-flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'

const MOTIVOS = {
  cancelado: 'Cancelaste la autorización. Ese grupo sigue sin YouTube.',
  estado_invalido: 'El enlace de autorización venció. Vuelve a pulsar Conectar YouTube.',
  faltan_permisos: 'Google no entregó todos los permisos. Al autorizar, deja marcadas las casillas de subir videos y ver tu cuenta de YouTube.',
  sin_permiso_offline: 'Google no entregó el permiso permanente. Vuelve a intentarlo y acepta todo lo que pide.',
  canal_repetido: 'Ese canal ya está conectado a otro grupo. Cada grupo necesita su propio canal.',
  canal_otro_usuario: 'Esta cuenta ya está enlazada a otro usuario.',
  sin_canal: 'Esa cuenta de Google no tiene un canal de YouTube. Al conectar, elige la cuenta o el canal correcto.',
  youtube_no_configurado: 'Faltan las claves de YouTube en Railway (YOUTUBE_CLIENT_ID y YOUTUBE_CLIENT_SECRET).',
  grupo_no_existe: 'Ese grupo ya no existe.',
  google_fallo: 'Google no pudo completar la autorización. Inténtalo de nuevo.',
}

// Pantalla YouTube: aquí se conecta el canal de cada grupo que eligió YouTube. El dueño del canal entra con su Google y autoriza.
export default function YoutubeConfig({ grupos, cuentas, listo, onCuentas, api, aviso, onVolver }) {
  const [estados, setEstados] = useState({}) // grupoId -> { cargando, error }
  const [ocupado, setOcupado] = useState(null)
  const [confirmar, setConfirmar] = useState(null)
  const [mensaje, setMensaje] = useState(null)
  const probados = useRef(new Set())

  const delGrupo = grupos.filter((g) => g.redes.includes('youtube'))
  const cuentaDe = (gid) => cuentas.find((c) => c.grupo_id === gid && c.conectado) || null

  useEffect(() => {
    if (!aviso) return
    if (aviso.tipo === 'ok') {
      const g = grupos.find((x) => x.id === aviso.grupo)
      setMensaje({ tipo: 'ok', texto: `YouTube conectado${g ? ` al grupo «${g.nombre}»` : ''}.` })
    } else {
      setMensaje({ tipo: 'error', texto: MOTIVOS[aviso.motivo] || MOTIVOS.google_fallo })
    }
  }, [aviso, grupos])

  const probar = useCallback(async (gid) => {
    setEstados((s) => ({ ...s, [gid]: { cargando: true, error: null } }))
    try {
      const r = await api.probar(gid)
      setEstados((s) => ({ ...s, [gid]: { cargando: false, error: r.error || null } }))
      onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, estado: r.estado, titulo: r.titulo || c.titulo, usuario: r.usuario ?? c.usuario } : c)))
    } catch (e) {
      setEstados((s) => ({ ...s, [gid]: { cargando: false, error: e.message || 'No pude comprobar YouTube.' } }))
      if (e.reautorizar) onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, estado: 'reautorizar' } : c)))
    }
  }, [api, onCuentas])

  // Al entrar, comprueba cada canal conectado.
  useEffect(() => {
    cuentas.filter((c) => c.conectado && !probados.current.has(c.grupo_id)).forEach((c) => { probados.current.add(c.grupo_id); probar(c.grupo_id) })
  }, [cuentas, probar])

  async function conectar(g) {
    setOcupado(g.id); setMensaje(null)
    try {
      const c = await api.conectar(g.id, g.nombre) // en Railway navega a Google y no vuelve aquí
      if (c) {
        onCuentas((prev) => [...prev.filter((x) => x.grupo_id !== g.id), c])
        probados.current.add(g.id)
      }
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo conectar YouTube.' })
    } finally { setOcupado(null) }
  }

  async function desconectar(g) {
    setOcupado(g.id); setConfirmar(null); setMensaje(null)
    try {
      await api.desconectar(g.id)
      onCuentas((prev) => prev.filter((c) => c.grupo_id !== g.id))
      probados.current.delete(g.id)
      setEstados((s) => { const { [g.id]: _quitado, ...resto } = s; return resto })
      setMensaje({ tipo: 'ok', texto: `YouTube desconectado de «${g.nombre}». Tu canal y sus videos no se tocaron.` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo desconectar.' })
    } finally { setOcupado(null) }
  }

  if (!listo) return <div className="flex-1" />

  if (!delGrupo.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="max-w-md text-3xl font-medium leading-tight tracking-tight sm:text-4xl">Ningún grupo usa YouTube</h1>
        <p className="mt-5 max-w-sm text-sm font-light leading-relaxed text-[#333]">
          Para conectar un canal, elige YouTube en la configuración de un grupo (Mis grupos).
        </p>
        <button type="button" onClick={onVolver} className={`mt-10 h-12 w-48 justify-center text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>Mis grupos</button>
      </div>
    )
  }

  return (
    <div className="w-full px-6 py-12 sm:px-12 sm:py-14">
      <p className="etiqueta text-muted">YouTube</p>

      {mensaje && (
        <p role={mensaje.tipo === 'error' ? 'alert' : 'status'}
          className={`mt-6 max-w-xl border px-3.5 py-3 text-xs leading-relaxed ${mensaje.tipo === 'error' ? 'border-rec text-rec' : 'border-black'}`}>
          {mensaje.texto}
        </p>
      )}

      <div className="mt-10 divide-y divide-soft border-b border-soft">
        {delGrupo.map((g) => {
          const c = cuentaDe(g.id)
          const e = estados[g.id] || {}
          const reautorizar = c?.estado === 'reautorizar'
          const trabajando = ocupado === g.id
          return (
            <section key={g.id} aria-label={`YouTube de ${g.nombre}`} className="py-8 first:pt-0">
              <h2 className="break-words text-4xl font-medium tracking-tight">{g.nombre}</h2>
              <p className="mt-2 text-base text-muted">{c ? `${c.titulo}${c.usuario ? ` · ${c.usuario}` : ''}` : 'YouTube sin conectar'}</p>

              <div className="mt-8 flex flex-wrap items-start gap-x-12 gap-y-8">
                <div className="flex items-center gap-3">
                  <span className="text-base">YouTube</span>
                  <span className="relative">
                    <span className="flex h-20 w-20 items-center justify-center rounded-full border border-soft bg-[#f1f1f1]"><IconoYoutube size={38} /></span>
                    {c ? (
                      <span aria-hidden="true" className={`absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white shadow-sm ${reautorizar ? 'text-warn' : 'text-ok'}`}>
                        {reautorizar ? <span className="text-base font-semibold leading-none">!</span> : <Check size={16} strokeWidth={2.4} />}
                      </span>
                    ) : (
                      <button type="button" onClick={() => conectar(g)} disabled={trabajando} aria-label={`Conectar YouTube de ${g.nombre}`}
                        className="absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white text-base leading-none shadow-sm transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:opacity-50">
                        +
                      </button>
                    )}
                  </span>
                </div>

                {!c && (
                  <div className="max-w-sm">
                    <p className="text-sm font-light leading-relaxed text-[#333]">
                      El dueño del canal inicia sesión con su cuenta de Google y autoriza a Dedika a subir videos. Puede ser tu cuenta o la de otra persona; no se pide ninguna contraseña.
                    </p>
                    <button type="button" onClick={() => conectar(g)} disabled={trabajando}
                      className={`mt-5 h-12 px-6 text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>
                      {trabajando ? 'Conectando…' : 'Conectar YouTube'}
                    </button>
                  </div>
                )}

                {c && (
                  <div className="min-w-0 flex-1 basis-80">
                    <p className="flex items-center gap-2 text-sm">
                      <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${reautorizar ? 'bg-warn' : 'bg-ok'}`} />
                      <span className={`font-medium ${reautorizar ? 'text-warn' : 'text-ok'}`}>{reautorizar ? 'Hay que volver a autorizar' : 'Conectado'}</span>
                    </p>
                    {e.error && <p role="alert" className="mt-3 max-w-md text-xs text-rec">{e.error}</p>}

                    <div className="mt-6 flex flex-wrap items-center gap-2">
                      <button type="button" onClick={() => probar(g.id)} disabled={e.cargando} className={BOTON_NEGRO}>{e.cargando ? 'Probando…' : 'Probar'}</button>
                      <button type="button" onClick={() => conectar(g)} disabled={trabajando} className={BOTON_LINEA}>{reautorizar ? 'Reautorizar' : 'Cambiar de canal'}</button>
                      {confirmar === g.id ? (
                        <span className="flex flex-wrap items-center gap-3 pl-2 text-xs">
                          <span>¿Desconectar? No borra nada en YouTube.</span>
                          <button type="button" onClick={() => desconectar(g)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, desconectar</button>
                          <button type="button" onClick={() => setConfirmar(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                        </span>
                      ) : (
                        <button type="button" onClick={() => setConfirmar(g.id)} disabled={trabajando}
                          className="h-9 px-3 text-xs text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">Desconectar</button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </section>
          )
        })}
      </div>
    </div>
  )
}
