import { useEffect, useRef, useState } from 'react'
import { Check } from 'lucide-react'
import CampoSecreto from '../components/CampoSecreto.jsx'
import { Facebook as IconoFacebook, Instagram as IconoInstagram } from '../components/Iconos.jsx'

const BOTON_NEGRO = 'inline-flex h-9 items-center bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const BOTON_LINEA = 'inline-flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:cursor-not-allowed disabled:opacity-40'
const CAMPO = 'mt-2 h-11 w-full border border-line bg-white px-3 text-sm outline-none transition focus:border-black'

const MOTIVOS = {
  cancelado: 'Cancelaste la autorización en Facebook. Ese grupo sigue sin Facebook.',
  estado_invalido: 'El enlace de autorización venció. Vuelve a pulsar «Conectar con Facebook».',
  faltan_permisos: 'Facebook no entregó todos los permisos necesarios. Al autorizar, deja marcadas todas las opciones solicitadas.',
  sin_paginas: 'Tu cuenta de Facebook no administra ninguna página. Para conectar, crea una página en Facebook o pide que te agreguen como administrador.',
  sin_facebook: 'Ese grupo no tiene Facebook activado en su configuración.',
  facebook_no_configurado: 'Faltan las claves de Facebook en Railway (FACEBOOK_APP_ID y FACEBOOK_APP_SECRET).',
  facebook_fallo: 'Facebook no respondió bien. Inténtalo de nuevo en un momento.',
  pagina_repetida: 'Esa página ya está conectada a otro grupo. Cada grupo necesita su propia página.',
  pagina_otro_usuario: 'Esta cuenta ya está enlazada a otro usuario.',
  token_malo: 'Facebook no aceptó el permiso de esa página. Vuelve a pulsar «Conectar con Facebook» y deja marcada la página.',
  grupo_no_existe: 'Ese grupo ya no existe.',
}

// Avatar por defecto de la página (letra inicial en un círculo con gradiente de Facebook).
function AvatarPagina({ nombre, size = 48, className = '' }) {
  const letra = (nombre || '?')[0].toUpperCase()
  return (
    <span
      className={`flex shrink-0 items-center justify-center rounded-full text-white font-bold select-none ${className}`}
      style={{ width: size, height: size, fontSize: size * 0.42, background: 'linear-gradient(135deg, #1877f2, #42a5f5)' }}
      aria-hidden="true"
    >
      {letra}
    </span>
  )
}

// Foto de perfil de la página de Facebook con fallback al avatar inicial.
function FotoPagina({ foto, nombre, size = 48, className = '' }) {
  const [fallo, setFallo] = useState(false)
  if (foto && !fallo) {
    return (
      <img
        src={foto}
        alt=""
        onError={() => setFallo(true)}
        className={`shrink-0 rounded-full object-cover border border-soft ${className}`}
        style={{ width: size, height: size }}
      />
    )
  }
  return <AvatarPagina nombre={nombre} size={size} className={className} />
}

// Selector cuando la persona autoriza varias páginas en Facebook y debe elegir cuál conectar a este grupo.
function SelectorPagina({ g, paginas, seleccionada, onSeleccionar, onConfirmar, onCancelar, ocupado, cargando }) {
  return (
    <div className="w-full max-w-4xl">
      {/* Cabecera */}
      <div className="flex items-center gap-3 pb-2">
        <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#1877f2] text-white shadow-xs">
          <IconoFacebook size={22} />
        </span>
        <div>
          <h3 className="text-base font-semibold leading-tight text-[var(--color-ink)]">Elige tu página</h3>
          <p className="text-xs leading-relaxed text-muted">
            Selecciona cuál corresponde al grupo «{g.nombre}»
          </p>
        </div>
      </div>

      {cargando ? (
        <div className="mt-6 flex items-center gap-3 text-xs text-muted">
          <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
          Cargando tus páginas…
        </div>
      ) : paginas.length === 0 ? (
        <p className="mt-6 text-xs text-warn">No encontramos páginas disponibles para este grupo.</p>
      ) : (
        <div className="mt-5 max-h-[30rem] overflow-y-auto pr-1">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {paginas.map((p) => {
              const activa = seleccionada === p.id
              return (
                <label
                  key={p.id}
                  className={`group relative flex cursor-pointer items-center gap-3.5 rounded-xl border-2 p-3.5 transition-all duration-150 ${
                    activa
                      ? 'tarjeta-fb-activa border-[#1877f2] bg-[#eff6ff] shadow-sm'
                      : 'tarjeta-fb-inactiva border-soft bg-white hover:border-[#888]'
                  }`}
                >
                  {/* Radio oculto */}
                  <input type="radio" name={`pag-${g.id}`} value={p.id} checked={activa} onChange={() => onSeleccionar(p.id)} className="sr-only" />

                  {/* Foto de la página */}
                  <FotoPagina foto={p.foto} nombre={p.nombre} size={46} />

                  {/* Info */}
                  <div className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-[var(--color-ink)] leading-snug">{p.nombre}</span>
                    {p.instagram ? (
                      <span className="badge-ig-chip mt-1 inline-flex items-center gap-1.5 rounded-full bg-[#fdf2f8] px-2.5 py-0.5 text-[11px] font-semibold text-[#be185d]">
                        <IconoInstagram size={13} /> @{p.instagram}
                      </span>
                    ) : (
                      <span className="mt-1 block text-[11px] text-muted">Sin Instagram vinculado</span>
                    )}
                  </div>

                  {/* Indicador de selección */}
                  <span
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2 transition-all duration-150 ${
                      activa ? 'border-[#1877f2] bg-[#1877f2]' : 'border-soft bg-transparent group-hover:border-[#888]'
                    }`}
                  >
                    {activa && (
                      <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                        <path d="M2 5.2L4.2 7.5L8 2.5" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    )}
                  </span>
                </label>
              )
            })}
          </div>
        </div>
      )}

      {/* Acciones */}
      <div className="mt-6 flex items-center gap-3">
        <button
          type="button"
          onClick={onConfirmar}
          disabled={!seleccionada || ocupado || cargando}
          className="inline-flex h-11 items-center gap-2 rounded-lg bg-[#1877f2] px-6 text-sm font-semibold text-white shadow-sm transition hover:bg-[#166fe5] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1877f2] disabled:cursor-not-allowed disabled:opacity-40"
        >
          {ocupado ? (
            <>
              <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" />
              Conectando…
            </>
          ) : (
            'Conectar página elegida'
          )}
        </button>
        <button type="button" onClick={onCancelar} disabled={ocupado} className="text-xs text-muted underline underline-offset-4 hover:text-black transition">
          Cancelar
        </button>
      </div>
    </div>
  )
}

// Formulario de los 3 datos manuales (respaldo si se quiere pegar el token a mano).
function Formulario({ inicial, onConectar, onCancelar }) {
  const [nombre, setNombre] = useState(inicial?.nombre || '')
  const [paginaId, setPaginaId] = useState(inicial?.pagina_id || '')
  const [token, setToken] = useState('')
  const [ver, setVer] = useState(false)
  const [error, setError] = useState(null)
  const [enviando, setEnviando] = useState(false)
  const completo = nombre.trim() && paginaId.trim() && token.trim()

  async function enviar(e) {
    e.preventDefault()
    if (!completo || enviando) return
    setEnviando(true); setError(null)
    try {
      await onConectar({ nombre: nombre.trim(), pagina_id: paginaId.trim(), token: token.trim() })
    } catch (err) {
      setError(err.message || 'No se pudo conectar Facebook.')
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} className="max-w-md" autoComplete="off">
      <p className="mb-6 rounded-lg bg-[#f1f5ff] px-3.5 py-3 text-xs leading-relaxed text-[#1e3a8a]">¿No sabes cómo sacar el ID y el token? En <span className="font-semibold">Agentes</span>, tu agente te ayuda a crearlos con la skill «conectar Facebook».</p>
      <label className="block text-sm">
        Nombre de la página
        <input type="text" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={80} placeholder="Ej. Cine Express"
          className={CAMPO} autoComplete="off" />
      </label>
      <label className="mt-5 block text-sm">
        ID de la página
        <input type="text" inputMode="numeric" value={paginaId} onChange={(e) => setPaginaId(e.target.value)} maxLength={25}
          placeholder="Solo números" className={CAMPO} autoComplete="off" spellCheck={false} />
      </label>
      <label className="mt-5 block text-sm">
        Token de la página
        <span className="relative block">
          <CampoSecreto visible={ver} value={token} onChange={(e) => setToken(e.target.value)} maxLength={1000}
            placeholder="Pega aquí el token completo" className={`${CAMPO} pr-20`} autoComplete="off" spellCheck={false} />
          <button type="button" onClick={() => setVer((v) => !v)} aria-pressed={ver}
            className="absolute right-1 top-3 h-9 px-3 text-xs text-muted underline underline-offset-4 hover:text-black">
            {ver ? 'Ocultar' : 'Mostrar'}
          </button>
        </span>
      </label>

      <details className="mt-6 text-xs leading-relaxed text-[#333]">
        <summary className="cursor-pointer font-semibold">¿Dónde consigo el ID y el token?</summary>
        <div className="mt-3 space-y-3 border-l border-soft pl-4">
          <p><span className="font-semibold">ID de la página:</span> en Facebook, abre tu página y entra a Información o Transparencia de la página,
            o usa Meta Business Suite &gt; Configuración &gt; Información de la página. Son solo números.</p>
          <p><span className="font-semibold">Token:</span> en developers.facebook.com/tools/explorer elige tu app, genera un token con los permisos
            pages_show_list, pages_manage_posts y pages_read_engagement (marca tu página) y cámbialo por uno de larga duración.
            El token de la <span className="font-semibold">página</span> que sale de ese es el que no vence. No pegues el token de tu usuario.</p>
          <p><span className="font-semibold">Instagram (opcional):</span> si tu página tiene un Instagram vinculado, agrega también los permisos
            instagram_basic e instagram_content_publish al generar el token. La app lo detecta sola y te pregunta si quieres agregarlo; no hay que pegar nada más.</p>
          <p>La app comprueba el token con Facebook antes de guardarlo y lo guarda cifrado. No se vuelve a mostrar.</p>
        </div>
      </details>

      {error && <p role="alert" className="mt-6 border border-rec px-3.5 py-3 text-xs leading-relaxed text-rec">{error}</p>}

      <div className="mt-8 flex flex-wrap items-center gap-3">
        <button type="submit" disabled={!completo || enviando} className={`h-12 px-6 text-xs tracking-[0.12em] uppercase ${BOTON_NEGRO}`}>
          {enviando ? 'Comprobando con Facebook…' : 'Conectar Facebook'}
        </button>
        {onCancelar && <button type="button" onClick={onCancelar} disabled={enviando} className="h-9 px-3 text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>}
      </div>
    </form>
  )
}

// Resultado de cada lectura pequeña que se hizo al conectar o probar (solo se muestra en esta sesión; el servidor no lo guarda).
function Lecturas({ lecturas }) {
  if (!lecturas?.length) return null
  return (
    <ul aria-label="Resultado de las lecturas" className="mt-4 space-y-1.5 text-xs">
      {lecturas.map((l) => (
        <li key={l.clave} className="flex items-start gap-2">
          <span aria-hidden="true" className={`mt-px font-semibold ${l.ok ? 'text-ok' : 'text-warn'}`}>{l.ok ? '✓' : '!'}</span>
          <span>{l.nombre}{!l.ok && <span className="text-warn"> — {l.detalle || 'no respondió'}</span>}
            <span className="sr-only">{l.ok ? ': bien' : ': con problema'}</span></span>
        </li>
      ))}
    </ul>
  )
}

// Instagram cuelga de la página de Facebook: usa su mismo token. Aquí se decide si agregarlo al grupo.
function BloqueInstagram({ cuentaIg, deteccion, ocupado, onAgregar, onDejar, onQuitar }) {
  const [confirmar, setConfirmar] = useState(false)

  // Gradiente de Instagram para acentos visuales.
  const gradienteIg = 'linear-gradient(135deg, #f09433, #e6683c, #dc2743, #cc2366, #bc1888)'

  if (cuentaIg) {
    const revisar = cuentaIg.estado === 'reautorizar'
    return (
      <div className="mt-8 rounded-xl border border-soft bg-white p-5 shadow-sm">
        {/* Cabecera con icono gradiente */}
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full text-white" style={{ background: gradienteIg }}>
            <IconoInstagram size={22} />
          </span>
          <div className="min-w-0 flex-1">
            <span className="block text-sm font-semibold text-black">
              Instagram {cuentaIg.usuario ? `@${cuentaIg.usuario}` : ''}
            </span>
            <span className={`flex items-center gap-1.5 text-xs ${revisar ? 'text-warn' : 'text-ok'}`}>
              <span aria-hidden="true" className={`inline-block h-1.5 w-1.5 rounded-full ${revisar ? 'bg-warn' : 'bg-ok'}`} />
              {revisar ? 'Necesita revisión' : 'Conectado'}
            </span>
          </div>
        </div>

        {revisar && (
          <p className="mt-3 rounded-lg bg-[#fffbeb] px-3.5 py-2.5 text-xs leading-relaxed text-[#92400e]">
            Ya no se puede leer este Instagram con el token de la página (se desvinculó o falta el permiso).
            Arréglalo en Facebook, cambia el token en «Cambiar datos» y pulsa «Probar».
          </p>
        )}
        <p className="mt-3 text-xs leading-relaxed text-muted">
          Usa el token de la página. La lectura está comprobada; el permiso de publicar queda sin comprobar hasta el primer post real.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-xs">
          {confirmar ? (
            <>
              <span>¿Quitar Instagram de este grupo? Facebook sigue conectado.</span>
              <button type="button" onClick={() => { setConfirmar(false); onQuitar() }} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, quitar</button>
              <button type="button" onClick={() => setConfirmar(false)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
            </>
          ) : (
            <button type="button" onClick={() => setConfirmar(true)} disabled={ocupado} className="h-9 text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">Quitar Instagram</button>
          )}
        </div>
      </div>
    )
  }

  if (deteccion?.estado === 'vinculado' && !deteccion.descartado) {
    return (
      <div className="mt-8 rounded-xl border-2 border-dashed border-[#e4508f] bg-gradient-to-br from-[#fdf2f8] to-[#fce7f3] p-5">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full text-white" style={{ background: gradienteIg }}>
            <IconoInstagram size={22} />
          </span>
          <div>
            <span className="block text-sm font-semibold text-black">Instagram detectado</span>
            <span className="text-xs text-[#be185d]">Esta página está vinculada a <strong>@{deteccion.usuario}</strong></span>
          </div>
        </div>
        <p className="mt-3 text-xs leading-relaxed text-[#6b213f]">¿Quieres usar ese Instagram en este grupo? Comparte el token de la página, no necesitas configurar nada más.</p>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button type="button" onClick={onAgregar} disabled={ocupado}
            className="inline-flex h-10 items-center gap-2 rounded-lg px-5 text-xs font-semibold text-white shadow-sm transition hover:opacity-90 disabled:opacity-40"
            style={{ background: gradienteIg }}>
            {ocupado ? (
              <><span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" /> Agregando…</>
            ) : (
              <><IconoInstagram size={16} /> Agregar Instagram</>
            )}
          </button>
          <button type="button" onClick={onDejar} disabled={ocupado} className={BOTON_LINEA}>Dejar solo Facebook</button>
        </div>
      </div>
    )
  }

  if (deteccion?.estado === 'sin_permiso') {
    return (
      <div className="mt-8 rounded-xl border border-soft bg-[#fffbeb] p-5">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-full bg-[#fef3c7] text-[#92400e]">
            <IconoInstagram size={20} />
          </span>
          <div>
            <span className="block text-sm font-semibold text-[#92400e]">
              {deteccion.usuario ? `Instagram @${deteccion.usuario} detectado` : 'Instagram'}
            </span>
            <span className="text-xs text-[#a16207]">Falta permiso en el token</span>
          </div>
        </div>
        <p className="mt-3 text-xs leading-relaxed text-[#92400e]">
          El token no tiene permiso de Instagram, así que por ahora queda solo Facebook. Genera un token con instagram_basic e
          instagram_content_publish, cámbialo en «Cambiar datos» y pulsa «Probar»: la app lo vuelve a revisar.
        </p>
      </div>
    )
  }

  // Sin Instagram detectado, o dijo "Dejar solo Facebook": queda el botón por si cambia de idea (sin volver a pegar nada).
  if (deteccion?.estado === 'ninguno') return null
  return (
    <div className="mt-6">
      <button type="button" onClick={onAgregar} disabled={ocupado}
        className="inline-flex items-center gap-2 rounded-lg border border-dashed border-[#d0d7de] bg-[#fafafa] px-4 py-2.5 text-xs text-muted transition hover:border-[#999] hover:bg-white hover:text-black disabled:opacity-40">
        <IconoInstagram size={16} />{ocupado ? 'Buscando Instagram…' : 'Agregar Instagram'}
      </button>
    </div>
  )
}

// Pantalla de configuración de Facebook: una página por grupo. Se abre desde el "+" de Facebook de cada grupo.
export default function FacebookConfig({
  grupos, cuentas, listo, onCuentas, api, abrir, aviso, onVolver,
  igApi, cuentasIg = [], onCuentasIg = () => {}, onRedesInstagram = () => {},
}) {
  const [editando, setEditando] = useState(null)   // grupoId cuyo formulario está abierto aunque ya tenga cuenta
  const [modoManual, setModoManual] = useState({}) // grupoId -> boolean si eligió el formulario manual
  const [grupoElegir, setGrupoElegir] = useState(aviso?.tipo === 'elegir' ? aviso.grupo : null)
  const [paginasDisponibles, setPaginasDisponibles] = useState([])
  const [cargandoPaginas, setCargandoPaginas] = useState(false)
  const [paginaSeleccionada, setPaginaSeleccionada] = useState('')
  const [ocupado, setOcupado] = useState(null)
  const [ocupadoIg, setOcupadoIg] = useState(null)
  const [confirmar, setConfirmar] = useState(null)
  const [mensaje, setMensaje] = useState(null)
  // «Conectar con Facebook» (OAuth) solo existe si la persona ya registró su propia app de Meta (la registra su agente con la skill
  // «conectar Facebook»). Mientras no, se piden el ID y el token de la página. La app global de Dedika no se usa para esto.
  const [usaOAuth, setUsaOAuth] = useState(false)
  const CONECTAR_CON_OAUTH = usaOAuth
  const [hallazgos, setHallazgos] = useState({})   // grupoId -> { lecturas, instagram } de la última conexión o prueba (solo esta sesión)
  const sigue = useRef(true)
  const cuentaDe = (gid) => cuentas.find((c) => c.grupo_id === gid && c.conectado) || null
  const cuentaIgDe = (gid) => cuentasIg.find((c) => c.grupo_id === gid && c.conectado) || null
  const usan = grupos.filter((g) => g.redes.includes('facebook'))

  useEffect(() => () => { sigue.current = false }, [])
  useEffect(() => {
    if (!api.appPropia) return
    api.appPropia().then((a) => { if (sigue.current) setUsaOAuth(!!a) }).catch(() => {})
  }, [api])
  useEffect(() => {
    if (!abrir || !listo) return
    document.getElementById(`fb-${abrir}`)?.scrollIntoView({ block: 'start' })
  }, [abrir, listo])

  // Si volvemos de OAuth con un aviso (?facebook=ok | elegir | error)
  useEffect(() => {
    if (!aviso) return
    if (aviso.tipo === 'ok') {
      const g = grupos.find((x) => x.id === aviso.grupo)
      setMensaje({ tipo: 'ok', texto: `Facebook conectado${g ? ` al grupo «${g.nombre}»` : ''}.` })
      api.cuentas().then(onCuentas).catch(() => {})
      if (g) probar(g)
    } else if (aviso.tipo === 'elegir') {
      setGrupoElegir(aviso.grupo)
    } else if (aviso.tipo === 'error') {
      setMensaje({ tipo: 'error', texto: MOTIVOS[aviso.motivo] || MOTIVOS.facebook_fallo })
    }
  }, [aviso, grupos, api, onCuentas])

  // Carga las páginas autorizadas cuando hay que elegir entre varias
  useEffect(() => {
    if (!grupoElegir) return
    setCargandoPaginas(true)
    api.paginasOAuth(grupoElegir)
      .then((p) => {
        const pags = p || []
        setPaginasDisponibles(pags)
        if (pags.length > 0) setPaginaSeleccionada(pags[0].id)
      })
      .catch((err) => {
        setMensaje({ tipo: 'error', texto: err.message || 'No se pudieron cargar las páginas.' })
        setGrupoElegir(null)
      })
      .finally(() => { if (sigue.current) setCargandoPaginas(false) })
  }, [grupoElegir, api])

  // Instagram cuelga de la página: si la página se desconecta o cambia, el servidor se lo lleva. Aquí solo se refleja en pantalla.
  function soltarInstagram(gid) {
    onCuentasIg((prev) => prev.filter((x) => x.grupo_id !== gid))
    onRedesInstagram(gid, false)
  }

  async function conectarOAuth(g) {
    setOcupado(g.id); setMensaje(null)
    try {
      const c = await api.conectarOAuth(g.id) // en Railway navega a Facebook
      if (c?.cuenta) { // modo demo
        onCuentas((prev) => [...prev.filter((x) => x.grupo_id !== g.id), c.cuenta])
        setMensaje({ tipo: 'ok', texto: `Facebook conectado al grupo «${g.nombre}».` })
      }
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo iniciar la conexión con Facebook.' })
    } finally { if (sigue.current) setOcupado(null) }
  }

  async function confirmarEleccion(g) {
    if (!paginaSeleccionada) return
    setOcupado(g.id); setMensaje(null)
    try {
      const r = await api.elegirOAuth(g.id, paginaSeleccionada)
      onCuentas((prev) => [...prev.filter((x) => x.grupo_id !== g.id), r.cuenta])
      setGrupoElegir(null)
      setMensaje({ tipo: 'ok', texto: `Facebook conectado al grupo «${g.nombre}».` })
      probar(g)
    } catch (err) {
      setMensaje({ tipo: 'error', texto: err.message || 'No se pudo conectar la página elegida.' })
    } finally { if (sigue.current) setOcupado(null) }
  }

  async function conectar(g, datos) {
    const previa = cuentaDe(g.id)
    const r = await api.conectar(g.id, datos) // si falla, el formulario muestra el motivo y no se pierde lo escrito
    onCuentas((prev) => [...prev.filter((x) => x.grupo_id !== g.id), r.cuenta])
    if (previa && previa.pagina_id !== r.cuenta.pagina_id && cuentaIgDe(g.id)) soltarInstagram(g.id) // el Instagram era de la página anterior
    setHallazgos((h) => ({ ...h, [g.id]: { lecturas: r.lecturas, instagram: r.instagram } }))
    setEditando(null)
    setModoManual((m) => ({ ...m, [g.id]: false }))
    const fallan = (r.lecturas || []).filter((l) => !l.ok).map((l) => l.nombre.toLowerCase())
    setMensaje({ tipo: 'ok', texto: `Facebook conectado al grupo «${g.nombre}». El token quedó guardado cifrado.`
      + (fallan.length ? ` Quedó conectado, pero esto no respondió: ${fallan.join(', ')}.` : '') })
  }

  async function probar(g) {
    setOcupado(g.id); setMensaje(null)
    try {
      const r = await api.probar(g.id)
      onCuentas((prev) => prev.map((x) => (x.grupo_id === g.id ? r.cuenta : x)))
      setHallazgos((h) => ({ ...h, [g.id]: { lecturas: r.lecturas, instagram: r.instagram } }))
      if (igApi) igApi.cuentas().then(onCuentasIg).catch(() => {}) // "Probar" también revisa el Instagram agregado
      const fallan = (r.lecturas || []).filter((l) => !l.ok).map((l) => l.nombre.toLowerCase())
      setMensaje({ tipo: 'ok', texto: 'Facebook respondió bien: el token sigue funcionando.' + (fallan.length ? ` Esto no respondió: ${fallan.join(', ')}.` : '') })
    } catch (e) {
      if (e.reautorizar) onCuentas((prev) => prev.map((x) => (x.grupo_id === g.id ? { ...x, estado: 'reautorizar' } : x)))
      setMensaje({ tipo: 'error', texto: e.message || 'No pude comprobar Facebook.' })
    } finally { if (sigue.current) setOcupado(null) }
  }

  async function desconectar(g) {
    setOcupado(g.id); setConfirmar(null); setMensaje(null)
    try {
      await api.desconectar(g.id)
      onCuentas((prev) => prev.filter((x) => x.grupo_id !== g.id))
      soltarInstagram(g.id)
      setHallazgos((h) => { const { [g.id]: _quitado, ...resto } = h; return resto })
      setEditando(null)
      setModoManual((m) => ({ ...m, [g.id]: false }))
      setMensaje({ tipo: 'ok', texto: `Facebook desconectado de «${g.nombre}». Se borró el token guardado${cuentaIgDe(g.id) ? ' y también se quitó su Instagram' : ''}; en Facebook no se tocó nada.` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo desconectar.' })
    } finally { if (sigue.current) setOcupado(null) }
  }

  async function agregarInstagram(g) {
    setOcupadoIg(g.id); setMensaje(null)
    try {
      const cuenta = await igApi.agregar(g.id) // el servidor vuelve a buscarlo y solo lo agrega si se puede leer
      onCuentasIg((prev) => [...prev.filter((x) => x.grupo_id !== g.id), cuenta])
      onRedesInstagram(g.id, true)
      setHallazgos((h) => ({ ...h, [g.id]: { ...h[g.id], instagram: { estado: 'vinculado', usuario: cuenta.usuario, agregado: true } } }))
      setMensaje({ tipo: 'ok', texto: `Instagram @${cuenta.usuario} agregado al grupo «${g.nombre}». Usa el token de la página.` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo agregar Instagram.' })
    } finally { if (sigue.current) setOcupadoIg(null) }
  }

  async function quitarInstagram(g) {
    setOcupadoIg(g.id); setMensaje(null)
    try {
      await igApi.quitar(g.id)
      soltarInstagram(g.id)
      // Al quitarlo queda el botón "Agregar Instagram" por si cambia de idea.
      setHallazgos((h) => ({ ...h, [g.id]: { ...h[g.id], instagram: { estado: 'vinculado', usuario: null, descartado: true } } }))
      setMensaje({ tipo: 'ok', texto: `Instagram quitado del grupo «${g.nombre}». Facebook sigue conectado.` })
    } catch (e) {
      setMensaje({ tipo: 'error', texto: e.message || 'No se pudo quitar Instagram.' })
    } finally { if (sigue.current) setOcupadoIg(null) }
  }

  function dejarSoloFacebook(g) {
    setHallazgos((h) => ({ ...h, [g.id]: { ...h[g.id], instagram: { ...h[g.id]?.instagram, descartado: true } } }))
  }

  if (!listo) return <div className="flex-1" />

  return (
    <div className="w-full px-6 py-12 sm:px-12 sm:py-14">
      <button type="button" onClick={onVolver} className="text-xs text-muted underline underline-offset-4 hover:text-black">← Mis grupos</button>
      <p className="etiqueta mt-6 text-muted">Facebook</p>

      {mensaje && (
        <p role={mensaje.tipo === 'error' ? 'alert' : 'status'}
          className={`mt-6 max-w-xl border px-3.5 py-3 text-xs leading-relaxed ${mensaje.tipo === 'error' ? 'border-rec text-rec' : 'border-black'}`}>
          {mensaje.texto}
        </p>
      )}

      {!usan.length && (
        <p className="mt-8 max-w-sm text-sm font-light leading-relaxed text-[#333]">
          Ningún grupo usa Facebook todavía. Actívalo en la configuración de un grupo (el engrane) y vuelve aquí.
        </p>
      )}

      <div className="mt-10 divide-y divide-soft border-b border-soft empty:hidden">
        {usan.map((g) => {
          const c = cuentaDe(g.id)
          const reautorizar = c?.estado === 'reautorizar'
          const formulario = !c || editando === g.id
          const trabajando = ocupado === g.id
          const eligiendo = grupoElegir === g.id
          const esManual = !CONECTAR_CON_OAUTH || !!modoManual[g.id]

          return (
            <section key={g.id} id={`fb-${g.id}`} aria-label={`Facebook de ${g.nombre}`} className="scroll-mt-6 py-8 first:pt-0">
              <h2 className="break-words text-4xl font-medium tracking-tight">{g.nombre}</h2>
              <p className="mt-2 text-base text-muted">{c ? c.nombre : 'Facebook sin conectar'}</p>

              {eligiendo ? (
                <div className="mt-8 w-full">
                  <SelectorPagina
                    g={g}
                    paginas={paginasDisponibles}
                    seleccionada={paginaSeleccionada}
                    onSeleccionar={setPaginaSeleccionada}
                    onConfirmar={() => confirmarEleccion(g)}
                    onCancelar={() => setGrupoElegir(null)}
                    ocupado={trabajando}
                    cargando={cargandoPaginas}
                  />
                </div>
              ) : (
                <div className="mt-8 flex flex-wrap items-start gap-x-12 gap-y-8">
                  <div className="flex items-center gap-3">
                    <span className="text-base font-medium">Facebook</span>
                    <span className="relative">
                      {c ? (
                        <FotoPagina foto={c.foto} nombre={c.nombre_fb || c.nombre} size={72} />
                      ) : (
                        <span className="flex h-20 w-20 items-center justify-center rounded-full border border-soft bg-[#f1f1f1]"><IconoFacebook size={38} /></span>
                      )}
                      {c && (
                        <span aria-hidden="true" className={`absolute -bottom-1 -right-1 flex h-7 w-7 items-center justify-center rounded-full border border-soft bg-white shadow-sm ${reautorizar ? 'text-warn' : 'text-ok'}`}>
                          {reautorizar ? <span className="text-sm font-semibold leading-none">!</span> : <Check size={14} strokeWidth={2.4} />}
                        </span>
                      )}
                    </span>
                  </div>

                  {formulario ? (
                    <div className="min-w-0 flex-1 basis-80 max-w-xl">
                      {esManual ? (
                        <div>
                          <div className={CONECTAR_CON_OAUTH ? 'mb-4' : 'hidden'}>
                            <button type="button" onClick={() => setModoManual((m) => ({ ...m, [g.id]: false }))}
                              className="text-xs text-muted underline underline-offset-4 hover:text-black">
                              ← Volver a «Conectar con Facebook» (automático)
                            </button>
                          </div>
                          {c && <p className="mb-5 max-w-md text-xs leading-relaxed text-muted">Escribe los datos otra vez. El token anterior se reemplaza solo si Facebook acepta el nuevo.</p>}
                          <Formulario key={`${g.id}-${editando === g.id}`} inicial={c} onConectar={(d) => conectar(g, d)} onCancelar={c ? () => { setEditando(null); setModoManual((m) => ({ ...m, [g.id]: false })) } : null} />
                        </div>
                      ) : (
                        <div className="max-w-md">
                          <p className="text-xs leading-relaxed text-muted">
                            Conéctate con tu cuenta de Facebook para vincular la página de este grupo automáticamente, sin tener que generar ni pegar tokens manualmente.
                          </p>
                          <div className="mt-5 flex flex-wrap items-center gap-3">
                            <button type="button" onClick={() => conectarOAuth(g)} disabled={trabajando}
                              className="inline-flex h-11 items-center gap-2.5 bg-[#1877f2] px-5 text-xs font-semibold tracking-wide text-white transition hover:bg-[#166fe5] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1877f2] disabled:opacity-40">
                              <IconoFacebook size={20} />
                              <span>{trabajando ? 'Abriendo Facebook…' : 'Conectar con Facebook'}</span>
                            </button>
                            {editando === g.id && (
                              <button type="button" onClick={() => setEditando(null)} className="h-9 px-3 text-xs text-muted underline hover:text-black">
                                Cancelar
                              </button>
                            )}
                          </div>
                          <div className="mt-6 border-t border-soft pt-4">
                            <button type="button" onClick={() => setModoManual((m) => ({ ...m, [g.id]: true }))}
                              className="text-xs text-muted underline underline-offset-4 hover:text-black">
                              ¿Prefieres pegar el ID y token manualmente?
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="min-w-0 flex-1 basis-80">
                    <p className="flex items-center gap-2 text-sm">
                      <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${reautorizar ? 'bg-warn' : 'bg-ok'}`} />
                      <span className={`font-medium ${reautorizar ? 'text-warn' : 'text-ok'}`}>{reautorizar ? 'Hay que volver a conectar' : 'Conectado'}</span>
                    </p>
                    {reautorizar && (
                      <p className="mt-2 max-w-md text-xs leading-relaxed text-warn">Facebook ya no acepta el token de esta página. {CONECTAR_CON_OAUTH ? 'Vuelve a pulsar «Conectar con Facebook» para renovarlo.' : 'Pulsa «Cambiar datos» y pega un token nuevo de la página.'}</p>
                    )}
                    <dl className="mt-4 space-y-1.5 text-xs text-muted">
                      <div className="flex gap-2"><dt>Página en Facebook:</dt><dd className="text-black">{c.nombre_fb || c.nombre}</dd></div>
                      <div className="flex gap-2"><dt>ID:</dt><dd className="text-black">{c.pagina_id}</dd></div>
                      <div className="flex gap-2"><dt>Token:</dt><dd className="text-black">•••••••• {c.token_ultimos4}</dd></div>
                    </dl>

                    <div className="mt-6 flex flex-wrap items-center gap-2">
                      <button type="button" onClick={() => conectarOAuth(g)} disabled={trabajando}
                        className={!CONECTAR_CON_OAUTH ? 'hidden' : reautorizar ? BOTON_NEGRO : BOTON_LINEA}>
                        {trabajando ? 'Abriendo…' : reautorizar ? 'Reconectar con Facebook' : 'Reconectar'}
                      </button>
                      <button type="button" onClick={() => setEditando(g.id)} className={reautorizar && !CONECTAR_CON_OAUTH ? BOTON_NEGRO : BOTON_LINEA}>
                        Cambiar datos
                      </button>
                      <button type="button" onClick={() => probar(g)} disabled={trabajando} className={BOTON_LINEA}>{trabajando ? 'Comprobando…' : 'Probar'}</button>
                      {confirmar === g.id ? (
                        <span className="flex flex-wrap items-center gap-3 pl-2 text-xs">
                          <span>¿Desconectar? Se borra el token guardado.</span>
                          <button type="button" onClick={() => desconectar(g)} className="font-semibold underline underline-offset-4 hover:text-rec">Sí, desconectar</button>
                          <button type="button" onClick={() => setConfirmar(null)} className="text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
                        </span>
                      ) : (
                        <button type="button" onClick={() => setConfirmar(g.id)} disabled={trabajando}
                          className="h-9 px-3 text-xs text-muted underline underline-offset-4 transition hover:text-rec disabled:opacity-40">Desconectar</button>
                      )}
                    </div>

                    <Lecturas lecturas={hallazgos[g.id]?.lecturas} />

                    {igApi && !reautorizar && (
                      <BloqueInstagram cuentaIg={cuentaIgDe(g.id)} deteccion={hallazgos[g.id]?.instagram} ocupado={ocupadoIg === g.id}
                        onAgregar={() => agregarInstagram(g)} onDejar={() => dejarSoloFacebook(g)} onQuitar={() => quitarInstagram(g)} />
                    )}
                  </div>
                )}
              </div>
            )}
          </section>
          )
        })}
      </div>
    </div>
  )
}
