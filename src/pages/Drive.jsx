import { useCallback, useEffect, useRef, useState } from 'react'
import { Cloud, Database, FolderOpen, HardDrive, PieChart, RefreshCw, Unlink, UserRound, Users } from 'lucide-react'
import { DriveColor } from '../components/MarcasColor.jsx'
import GrupoTile from '../components/GrupoTile.jsx'
import DriveExplorador from '../components/DriveExplorador.jsx'
import { gb } from '../formato.js'

const FOCO = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const SOMBRA = 'shadow-[0_1px_2px_rgba(30,27,75,.05),0_12px_28px_-16px_rgba(30,27,75,.18)]'
const BTN = `inline-flex h-11 items-center justify-center gap-2 rounded-xl px-4 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${FOCO}`
const BTN_PRIMARIO = `${BTN} bg-brand font-semibold text-white shadow-[0_10px_22px_-12px_rgba(91,75,234,.85)] hover:bg-brand-ink`
const BTN_SUAVE = `${BTN} border border-edge bg-canvas text-[#4a4c78] hover:bg-brand-soft`
const BTN_PELIGRO = `${BTN} border border-[#fbd9de] bg-[#fff5f6] text-rec hover:bg-[#ffe9ec]`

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

// Espacio usado: cifra a la izquierda, barra y porcentaje debajo.
function Espacio({ usado, limite, cargando }) {
  if (usado == null) {
    return <p className="text-sm text-slate">{cargando ? 'Comprobando espacio…' : 'Espacio usado: —'}</p>
  }
  const pct = limite ? (usado / limite) * 100 : 0
  const ancho = usado > 0 ? Math.min(100, Math.max(1, pct)) : 0
  const etiqueta = usado > 0 && pct < 1 ? '<1%' : `${Math.round(pct)}%`
  return (
    <div>
      <div className="flex items-baseline justify-between gap-4 text-sm">
        <span className="text-slate">Espacio usado</span>
        <span className="font-medium text-navy">{gb(usado)}{limite ? ` de ${gb(limite)}` : ''}</span>
      </div>
      <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-brand-soft" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label="Espacio usado">
        <div className="h-full rounded-full bg-brand" style={{ width: `${ancho}%` }} />
      </div>
      {limite ? <p className="mt-2 text-xs text-slate">{etiqueta}</p> : null}
    </div>
  )
}

function Dato({ icono, tono, cifra, texto }) {
  return (
    <div className={`flex items-center gap-4 rounded-2xl border border-edge bg-white px-5 py-5 ${SOMBRA}`}>
      <span className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${tono}`}>{icono}</span>
      <div className="min-w-0">
        <p className="text-2xl font-bold leading-none text-navy">{cifra}</p>
        <p className="mt-1.5 text-sm text-slate">{texto}</p>
      </div>
    </div>
  )
}

function Etiqueta({ tipo, children }) {
  const estilos = { ok: 'bg-good-soft text-good', aviso: 'bg-[#fff1d6] text-[#9a5b00]', nada: 'bg-canvas text-slate ring-1 ring-edge' }
  const punto = { ok: 'bg-good', aviso: 'bg-[#e09a1a]', nada: 'bg-[#c4c5d8]' }
  return (
    <span className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-medium ${estilos[tipo]}`}>
      <span aria-hidden="true" className={`h-2 w-2 rounded-full ${punto[tipo]}`} />{children}
    </span>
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
        <h1 className="max-w-md text-3xl font-bold leading-tight tracking-tight text-navy sm:text-4xl">Primero crea un grupo</h1>
        <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate">
          Cada grupo guarda sus archivos en su propia cuenta de Google Drive. Crea tu primer grupo y conecta su Drive.
        </p>
        <button type="button" onClick={onNuevo} className={`mt-8 h-12 px-6 ${BTN_PRIMARIO}`}>Crear grupo</button>
      </div>
    )
  }

  const faltan = grupos.filter((g) => !cuentaDe(g.id)).length
  const conectadas = grupos.length - faltan
  const medidos = grupos.map((g) => (cuentaDe(g.id) ? estados[g.id] : null)).filter((e) => e && e.usado != null)
  const totalUsado = medidos.reduce((n, e) => n + e.usado, 0)
  const totalLimite = medidos.reduce((n, e) => n + (e.limite || 0), 0)

  return (
    <div className="w-full px-4 py-8 sm:px-8 lg:py-10">
      <div className="flex items-center gap-5">
        <span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-[#8b7cf6] to-[#5b4bea] text-white shadow-[0_12px_24px_-12px_rgba(91,75,234,.8)]">
          <Cloud size={30} fill="currentColor" aria-hidden="true" />
        </span>
        <div>
          <h1 className="text-4xl font-bold tracking-tight text-navy">Drive</h1>
          <p className="mt-1 text-base text-slate">Administra las cuentas de Google Drive de tus marcas.</p>
        </div>
      </div>

      <div className="mt-7 grid gap-4 md:grid-cols-3">
        <Dato icono={<Users size={22} aria-hidden="true" />} tono="bg-good-soft text-good" cifra={conectadas} texto={conectadas === 1 ? 'cuenta conectada' : 'cuentas conectadas'} />
        <Dato icono={<HardDrive size={22} aria-hidden="true" />} tono="bg-[#e2dffd] text-brand" cifra={totalLimite ? gb(totalLimite) : '—'} texto="almacenamiento total" />
        <Dato icono={<PieChart size={22} aria-hidden="true" />} tono="bg-[#e2dffd] text-brand" cifra={medidos.length ? gb(totalUsado) : '—'} texto="utilizados" />
      </div>

      {mensaje && (
        <p role={mensaje.tipo === 'error' ? 'alert' : 'status'}
          className={`mt-6 max-w-2xl rounded-xl border px-4 py-3 text-sm leading-relaxed ${mensaje.tipo === 'error' ? 'border-[#fbd9de] bg-[#fff5f6] text-rec' : 'border-[#cfeedd] bg-good-soft text-[#136d4a]'}`}>
          {mensaje.texto}
        </p>
      )}
      {!mensaje && faltan > 0 && (
        <p role="status" className="mt-6 max-w-2xl rounded-xl border border-[#ffe2ad] bg-[#fff8e8] px-4 py-3 text-sm leading-relaxed text-[#7a4a00]">
          {faltan === 1 ? 'Falta 1 grupo por conectar su Drive.' : `Faltan ${faltan} grupos por conectar su Drive.`} Sin Drive no se pueden publicar archivos.
        </p>
      )}

      <ul className="mt-6 flex flex-col gap-5">
        {grupos.map((g) => {
          const c = cuentaDe(g.id)
          const e = estados[g.id] || {}
          const reautorizar = c?.estado === 'reautorizar'
          const trabajando = ocupado === g.id
          return (
            <li key={g.id}>
              <section aria-label={`Drive de ${g.nombre}`} className={`flex flex-col gap-6 rounded-2xl border border-edge bg-white p-5 xl:flex-row xl:items-center xl:gap-0 ${SOMBRA}`}>
                <div className="flex items-center gap-5 xl:w-[340px] xl:shrink-0">
                  <GrupoTile grupo={g} size={84}><DriveColor size={26} /></GrupoTile>
                  <div className="min-w-0">
                    <h2 className="break-words text-lg font-bold leading-tight text-navy">{g.nombre}</h2>
                    <p className="mt-1 break-all text-sm text-slate">{c ? c.email : 'Drive sin conectar'}</p>
                    <div className="mt-3">
                      {!c ? <Etiqueta tipo="nada">Sin conectar</Etiqueta>
                        : reautorizar ? <Etiqueta tipo="aviso">Hay que volver a autorizar</Etiqueta>
                        : <Etiqueta tipo="ok">Conectado</Etiqueta>}
                    </div>
                  </div>
                </div>

                {!c && (
                  <div className="flex flex-1 flex-col items-start gap-4 xl:border-l xl:border-edge xl:pl-8 sm:flex-row sm:items-center">
                    <p className="max-w-md text-sm leading-relaxed text-slate">
                      Inicia sesión con la cuenta de Google de este grupo. Se crea la carpeta DEDIKA APP y todo lo que subas ocupa el espacio de esa cuenta.
                    </p>
                    <button type="button" onClick={() => conectar(g)} disabled={trabajando} className={`${BTN_PRIMARIO} h-12 shrink-0 px-6`}>
                      {trabajando ? 'Conectando…' : 'Conectar Drive'}
                    </button>
                  </div>
                )}

                {c && (
                  <>
                    <div className="min-w-0 xl:flex-1 xl:border-l xl:border-edge xl:px-8">
                      <Espacio usado={e.usado} limite={e.limite} cargando={e.cargando} />
                      {e.error && <p role="alert" className="mt-3 max-w-md text-xs text-rec">{e.error}</p>}
                    </div>
                    <div className="xl:w-[440px] xl:shrink-0 xl:border-l xl:border-edge xl:pl-8">
                      <div className="flex flex-wrap items-center gap-3">
                        <button type="button" onClick={() => setAbierto({ id: g.id, tab: 'archivos' })} disabled={reautorizar} className={BTN_PRIMARIO}>
                          <FolderOpen size={17} aria-hidden="true" /> Abrir carpeta
                        </button>
                        <button type="button" onClick={() => setAbierto({ id: g.id, tab: 'almacenamiento' })} disabled={reautorizar} className={BTN_SUAVE}>
                          <Database size={17} aria-hidden="true" /> Almacenamiento
                        </button>
                        <button type="button" onClick={() => probar(g.id)} disabled={e.cargando} className={BTN_SUAVE}>
                          <RefreshCw size={17} aria-hidden="true" className={e.cargando ? 'animate-spin' : ''} /> {e.cargando ? 'Probando…' : 'Probar'}
                        </button>
                        <button type="button" onClick={() => conectar(g)} disabled={trabajando} className={BTN_SUAVE}>
                          <UserRound size={17} aria-hidden="true" /> Reautorizar
                        </button>
                        <button type="button" onClick={() => setConfirmar(g.id)} disabled={trabajando} className={BTN_PELIGRO}>
                          <Unlink size={17} aria-hidden="true" /> Desconectar
                        </button>
                      </div>
                      {confirmar === g.id && (
                        <div role="alertdialog" aria-label="Confirmar desconexión" className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-[#fbd9de] bg-[#fff5f6] px-4 py-3 text-sm">
                          <span className="text-navy">¿Desconectar? No borra nada en Drive.</span>
                          <button type="button" onClick={() => desconectar(g)} className="font-semibold text-rec underline underline-offset-4">Sí, desconectar</button>
                          <button type="button" onClick={() => setConfirmar(null)} className="text-slate underline underline-offset-4 hover:text-navy">Cancelar</button>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </section>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
