import { useCallback, useEffect, useRef, useState } from 'react'
import { Check } from 'lucide-react'
import { Drive as IconoDrive } from '../components/Iconos.jsx'
import DriveExplorador from '../components/DriveExplorador.jsx'
import { gb } from '../formato.js'

const BOTON_NEGRO = 'inline-flex h-9 items-center bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const BOTON_LINEA = 'inline-flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'

const MOTIVOS = {
  cancelado: 'Cancelaste la autorización. Ese grupo sigue sin Drive.',
  estado_invalido: 'El enlace de autorización venció. Vuelve a pulsar Conectar Drive.',
  faltan_permisos: 'Google no entregó el permiso de Drive. Al autorizar, deja marcada la casilla para ver y administrar archivos de Drive.',
  sin_permiso_offline: 'Google no entregó el permiso permanente. Vuelve a intentarlo y acepta todo lo que pide.',
  cuenta_repetida: 'Esa cuenta de Google ya está conectada a otro de tus grupos. Cada grupo necesita su propio Drive para tener su propio espacio.',
  carpetas_fallo: 'No pude crear las carpetas en esa cuenta. Revisa que la API de Google Drive esté activada en Google Cloud.',
  google_no_configurado: 'Faltan las claves de Google en Railway (GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET).',
  grupo_no_existe: 'Ese grupo ya no existe.',
  google_fallo: 'Google no pudo completar la autorización. Inténtalo de nuevo.',
}

function Barra({ usado, limite }) {
  if (usado == null) return null
  const pct = limite ? Math.min(100, Math.max(1, (usado / limite) * 100)) : 0
  return (
    <div className="mt-3 w-full max-w-xs">
      <div className="h-1 w-full bg-soft" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label="Espacio usado">
        <div className="h-full bg-black" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

// Pantalla Drive: aquí se conecta el Drive de cada grupo (obligatorio) y se abre su carpeta para subir archivos.
// Solo se admiten archivos que estén en el Drive conectado: no hay subida manual a la app.
export default function Drive({ grupos, cuentas, listo, onCuentas, api, abrir, aviso, onNuevo }) {
  const [abierto, setAbierto] = useState(null) // { id, tab }
  const [estados, setEstados] = useState({})   // grupoId -> { usado, limite, cargando, error }
  const [ocupado, setOcupado] = useState(null)
  const [confirmar, setConfirmar] = useState(null)
  const [mensaje, setMensaje] = useState(null)
  const probados = useRef(new Set())
  const abrio = useRef(false)

  const cuentaDe = (gid) => cuentas.find((c) => c.grupo_id === gid && c.conectado) || null

  useEffect(() => {
    if (!aviso) return
    if (aviso.tipo === 'ok') {
      const g = grupos.find((x) => x.id === aviso.grupo)
      setMensaje({ tipo: 'ok', texto: `Drive conectado${g ? ` al grupo «${g.nombre}»` : ''}. En esa cuenta se creó la carpeta DEDIKA APP.` })
    } else {
      setMensaje({ tipo: 'error', texto: MOTIVOS[aviso.motivo] || MOTIVOS.google_fallo })
    }
  }, [aviso, grupos])

  // Venir desde el "+" de Drive en Mis grupos: si ya está conectado, abre su carpeta.
  useEffect(() => {
    if (abrio.current || !abrir || !listo) return
    abrio.current = true
    if (cuentas.some((c) => c.grupo_id === abrir && c.conectado)) setAbierto({ id: abrir, tab: 'archivos' })
  }, [abrir, listo, cuentas])

  const probar = useCallback(async (gid) => {
    setEstados((s) => ({ ...s, [gid]: { ...s[gid], cargando: true, error: null } }))
    try {
      const r = await api.probar(gid)
      setEstados((s) => ({ ...s, [gid]: { usado: r.usado, limite: r.limite, cargando: false, error: null } }))
      onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, estado: r.estado } : c)))
    } catch (e) {
      setEstados((s) => ({ ...s, [gid]: { ...s[gid], cargando: false, error: e.message || 'No pude comprobar Drive.' } }))
      if (e.reautorizar) onCuentas((prev) => prev.map((c) => (c.grupo_id === gid ? { ...c, estado: 'reautorizar' } : c)))
    }
  }, [api, onCuentas])

  // Al entrar, comprueba cada Drive conectado (estado y espacio usado).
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
        probar(g.id)
      }
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo conectar Drive.' })
    } finally { setOcupado(null) }
  }

  async function desconectar(g) {
    setOcupado(g.id); setConfirmar(null); setMensaje(null)
    try {
      await api.desconectar(g.id)
      onCuentas((prev) => prev.filter((c) => c.grupo_id !== g.id))
      probados.current.delete(g.id)
      setEstados((s) => { const { [g.id]: _quitado, ...resto } = s; return resto })
      setMensaje({ tipo: 'ok', texto: `Drive desconectado de «${g.nombre}». Los archivos siguen en esa cuenta de Google.` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo desconectar.' })
    } finally { setOcupado(null) }
  }

  if (!listo) return <div className="flex-1" />

  const gAbierto = abierto && grupos.find((g) => g.id === abierto.id)
  if (gAbierto && cuentaDe(gAbierto.id)) {
    return (
      <DriveExplorador key={gAbierto.id} grupo={gAbierto} cuenta={cuentaDe(gAbierto.id)} api={api} inicialTab={abierto.tab}
        uso={estados[gAbierto.id]} onUso={() => probar(gAbierto.id)} onVolver={() => setAbierto(null)}
        onReautorizar={() => conectar(gAbierto)} />
    )
  }

  if (!grupos.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="max-w-md text-3xl font-medium leading-tight tracking-tight sm:text-4xl">Primero crea un grupo</h1>
        <p className="mt-5 max-w-sm text-sm font-light leading-relaxed text-[#333]">
          Cada grupo guarda sus archivos en su propia cuenta de Google Drive. Crea tu primer grupo y conecta su Drive.
        </p>
        <button type="button" onClick={onNuevo} className={`mt-10 h-12 w-48 justify-center text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>Crear grupo</button>
      </div>
    )
  }

  const faltan = grupos.filter((g) => !cuentaDe(g.id)).length

  return (
    <div className="w-full px-6 py-12 sm:px-12 sm:py-14">
      <p className="etiqueta text-muted">Drive</p>

      {mensaje && (
        <p role={mensaje.tipo === 'error' ? 'alert' : 'status'}
          className={`mt-6 max-w-xl border px-3.5 py-3 text-xs leading-relaxed ${mensaje.tipo === 'error' ? 'border-rec text-rec' : 'border-black'}`}>
          {mensaje.texto}
        </p>
      )}
      {!mensaje && faltan > 0 && (
        <p role="status" className="mt-6 max-w-xl border border-black px-3.5 py-3 text-xs leading-relaxed">
          {faltan === 1 ? 'Falta 1 grupo por conectar su Drive.' : `Faltan ${faltan} grupos por conectar su Drive.`} Sin Drive no se pueden publicar archivos.
        </p>
      )}

      <div className="mt-10 divide-y divide-soft border-b border-soft">
        {grupos.map((g) => {
          const c = cuentaDe(g.id)
          const e = estados[g.id] || {}
          const reautorizar = c?.estado === 'reautorizar'
          const trabajando = ocupado === g.id
          return (
            <section key={g.id} aria-label={`Drive de ${g.nombre}`} className="py-8 first:pt-0">
              <h2 className="break-words text-4xl font-medium tracking-tight">{g.nombre}</h2>
              <p className="mt-2 text-base text-muted">{c ? c.email : 'Drive sin conectar'}</p>

              <div className="mt-8 flex flex-wrap items-start gap-x-12 gap-y-8">
                <div className="flex items-center gap-3">
                  <span className="text-base">Drive</span>
                  <span className="relative">
                    <span className="flex h-20 w-20 items-center justify-center rounded-full border border-soft bg-[#f1f1f1]"><IconoDrive size={38} /></span>
                    {c ? (
                      <span aria-hidden="true" className={`absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white shadow-sm ${reautorizar ? 'text-warn' : 'text-ok'}`}>
                        {reautorizar ? <span className="text-base font-semibold leading-none">!</span> : <Check size={16} strokeWidth={2.4} />}
                      </span>
                    ) : (
                      <button type="button" onClick={() => conectar(g)} disabled={trabajando} aria-label={`Conectar Drive de ${g.nombre}`}
                        className="absolute -bottom-1 -right-1 flex h-8 w-8 items-center justify-center rounded-full border border-soft bg-white text-base leading-none shadow-sm transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:opacity-50">
                        +
                      </button>
                    )}
                  </span>
                </div>

                {!c && (
                  <div className="max-w-sm">
                    <p className="text-sm font-light leading-relaxed text-[#333]">
                      Inicia sesión con la cuenta de Google de este grupo. Se crea la carpeta DEDIKA APP y todo lo que subas ocupa el espacio de esa cuenta.
                    </p>
                    <button type="button" onClick={() => conectar(g)} disabled={trabajando}
                      className={`mt-5 h-12 px-6 text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>
                      {trabajando ? 'Conectando…' : 'Conectar Drive'}
                    </button>
                  </div>
                )}

                {c && (
                  <div className="min-w-0 flex-1 basis-80">
                    <p className="flex items-center gap-2 text-sm">
                      <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${reautorizar ? 'bg-warn' : 'bg-ok'}`} />
                      <span className={`font-medium ${reautorizar ? 'text-warn' : 'text-ok'}`}>{reautorizar ? 'Hay que volver a autorizar' : 'Conectado'}</span>
                    </p>
                    <p className="mt-2 text-xs text-muted">
                      {e.usado != null
                        ? `Espacio usado: ${gb(e.usado)}${e.limite ? ` de ${gb(e.limite)}` : ''}`
                        : e.cargando ? 'Comprobando espacio…' : 'Espacio usado: —'}
                    </p>
                    <Barra usado={e.usado} limite={e.limite} />
                    {e.error && <p role="alert" className="mt-3 max-w-md text-xs text-rec">{e.error}</p>}

                    <div className="mt-6 flex flex-wrap items-center gap-2">
                      <button type="button" onClick={() => setAbierto({ id: g.id, tab: 'archivos' })} disabled={reautorizar} className={BOTON_NEGRO}>Abrir carpeta</button>
                      <button type="button" onClick={() => setAbierto({ id: g.id, tab: 'almacenamiento' })} disabled={reautorizar} className={BOTON_LINEA}>Almacenamiento</button>
                      <button type="button" onClick={() => probar(g.id)} disabled={e.cargando} className={BOTON_LINEA}>{e.cargando ? 'Probando…' : 'Probar'}</button>
                      <button type="button" onClick={() => conectar(g)} disabled={trabajando} className={BOTON_LINEA}>Reautorizar</button>
                      {confirmar === g.id ? (
                        <span className="flex flex-wrap items-center gap-3 pl-2 text-xs">
                          <span>¿Desconectar? No borra nada en Drive.</span>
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
