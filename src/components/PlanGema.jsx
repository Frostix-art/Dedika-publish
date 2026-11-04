import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Check, Clock, Loader2, X } from 'lucide-react'
import { Facebook, TikTok, YouTube } from './Iconos.jsx'

// Tarjeta de una propuesta de Gema (publicar, cancelar, marcar o mover de carpeta). Gemini solo propone: aquí la persona corrige texto y hora
// y confirma. Lo que hace cada paso lo decide el servidor (planes.py); esta tarjeta solo pinta y manda las ediciones.
const RED = { tiktok: 'TikTok', youtube: 'YouTube', facebook: 'Facebook' }
const TITULO = { recordar: 'Propuesta de recordatorio', publicar: 'Propuesta para publicar', cancelar: 'Propuesta para cancelar', marcar: 'Propuesta para marcar como publicado', mover: 'Propuesta para mover archivos de carpeta' }
const ESTADO = {
  pendiente: 'Esperando tu confirmación',
  ejecutando: 'Haciéndolo…',
  parcial: 'Quedaron pasos por reintentar',
  terminado: 'Listo',
  descartado: 'Descartada',
  caducado: 'Caducó: pídele una nueva a Gemini',
}
const CAMPO = 'w-full rounded-lg border border-[var(--gm-borde)] bg-[var(--gm-bg)] px-2.5 py-1.5 text-[13px] outline-none transition focus:border-[var(--gm-acento)]'
const BOTON = 'inline-flex h-9 items-center rounded-full px-4 text-[12px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40'

const fechaCorta = (v) => String(v).replace('T', ' ').slice(0, 16)
const soloHora = (v) => String(v).replace('T', ' ').slice(11, 16)

// Icono de red pequeño con color.
const COLORES = { tiktok: '#010101', youtube: '#ff0000', facebook: '#1877f2' }
const ICONOS_RED = { tiktok: TikTok, youtube: YouTube, facebook: Facebook }

function IconoRed({ red, size = 18 }) {
  const Comp = ICONOS_RED[red]
  if (!Comp) return null
  return <span style={{ color: COLORES[red] || 'currentColor' }} title={RED[red]}><Comp size={size} /></span>
}

function etiqueta(p) {
  if (p.accion === 'recordar') return p.texto
  if (p.accion === 'marcar') return p.archivo
  if (p.tipo === 'imagen') return `Imagen · ${p.archivo}`
  if (p.tipo === 'historia') return `Historia · ${p.archivo}`
  return p.archivo
}

// Tipo de contenido para el label del grupo.
function tipoContenido(p) {
  if (p.tipo === 'historia') return 'Historia'
  if (p.tipo === 'imagen') return 'Imagen'
  return 'Video'
}

// Lo que de verdad pasó con un paso. `estado: 'ok'` solo dice que el servidor recibió la orden: la publicación corre en segundo
// plano y puede seguir subiendo, haber salido o haber fallado. Por eso la palomita verde espera a que la red confirme (`vivo`).
const VIVO = {
  subiendo: { tipo: 'curso', texto: 'Subiendo el video…' },
  publicando: { tipo: 'curso', texto: 'La red lo está procesando…' },
  programado: { tipo: 'programado', texto: null },
  publicado: { tipo: 'ok', texto: 'Publicado.' },
  cancelado: { tipo: 'error', texto: 'Se canceló.' },
  vencido: { tipo: 'error', texto: null },
  fallido: { tipo: 'error', texto: null },
  sin_confirmar: { tipo: 'aviso', texto: null },
}

function avance(p) {
  if (p.estado === 'error') return { tipo: 'error', texto: p.mensaje }
  if (p.estado !== 'ok') return { tipo: 'pendiente', texto: p.mensaje }
  if (p.accion !== 'publicar' || !p.post_id) return { tipo: 'ok', texto: p.mensaje } // cancelar y marcar son inmediatos
  const v = p.vivo && VIVO[p.vivo.estado]
  if (!v) return { tipo: 'curso', texto: 'Verificando que se publique…' }
  return { tipo: v.tipo, texto: v.texto || p.vivo.mensaje || p.mensaje }
}

function Marca({ tipo, size = 14 }) {
  if (tipo === 'ok') return <Check size={size} aria-label="Hecho" className="shrink-0 text-[#188038]" />
  if (tipo === 'error') return <X size={size} aria-label="Falló" className="shrink-0 text-[#d93025]" />
  if (tipo === 'aviso') return <AlertTriangle size={size} aria-label="Sin confirmar" className="shrink-0 text-[#e37400]" />
  if (tipo === 'curso') return <Loader2 size={size} aria-label="En curso" className="shrink-0 animate-spin text-[var(--gm-acento)]" />
  if (tipo === 'programado') return <Clock size={size} aria-label="Programado" className="shrink-0 text-[var(--gm-acento)]" />
  return <span aria-hidden="true" className="mt-0.5 h-2 w-2 shrink-0 rounded-full border border-[var(--gm-suave)]" />
}

// Badge de estado de un paso de red dentro de una tarjeta agrupada.
const ESTADO_TEXTO = {
  ok: 'Listo', error: 'Error', aviso: 'Revisar', curso: 'En curso…', programado: 'Programado', pendiente: '',
}
const ESTADO_CLS = {
  ok: 'bg-[#e6f4ea] text-[#188038]', error: 'bg-[#fce8e6] text-[#d93025]', aviso: 'bg-[#fef7e0] text-[#e37400]',
  curso: 'bg-[#e8f0fe] text-[var(--gm-acento)]', programado: 'bg-[#e8f0fe] text-[var(--gm-acento)]',
  pendiente: 'bg-[var(--gm-borde)] text-[var(--gm-suave)]',
}

// Agrupa pasos que van al mismo video (o la misma acción sin archivo) para mostrar una sola tarjeta con múltiples redes.
function agrupar(pasos) {
  const mapa = new Map()
  for (const p of pasos) {
    // Recordatorios y pasos sin archivo van solos (cada uno su grupo).
    const clave = p.accion === 'recordar' ? `rec_${p.id}` : `${p.archivo_id || p.id}_${p.grupo_id || ''}_${p.tipo || ''}`
    if (!mapa.has(clave)) mapa.set(clave, [])
    mapa.get(clave).push(p)
  }
  return [...mapa.values()]
}

const CADA_MS = 4000          // cada cuánto se pregunta cómo va
const MAX_MS = 20 * 60 * 1000 // después de esto deja de preguntar (recargar la conversación lo retoma)

export default function PlanGema({ plan, api, onPlan }) {
  const [ed, setEd] = useState({})
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)
  const abierto = plan.estado === 'pendiente' || plan.estado === 'parcial'
  const hayError = plan.pasos.some((p) => p.estado === 'error')
  const avances = plan.pasos.map(avance)
  const enCurso = avances.some((a) => a.tipo === 'curso')
  const conProblema = avances.some((a) => a.tipo === 'error' || a.tipo === 'aviso')
  const alPlan = useRef(onPlan)
  alPlan.current = onPlan

  const grupos = agrupar(plan.pasos)

  // Mientras algo siga publicándose, se consulta el servidor y la tarjeta se actualiza sola.
  useEffect(() => {
    if (!enCurso || !api.ver) return undefined
    const inicio = Date.now()
    let vivo = true
    const reloj = setInterval(async () => {
      if (Date.now() - inicio > MAX_MS) { clearInterval(reloj); return }
      try {
        const r = await api.ver(plan.id)
        if (vivo) alPlan.current(r.plan)
      } catch { /* se vuelve a intentar en la siguiente vuelta */ }
    }, CADA_MS)
    return () => { vivo = false; clearInterval(reloj) }
  }, [enCurso, plan.id, api])

  const resumenEstado = plan.estado === 'terminado' && enCurso ? 'Publicando…'
    : plan.estado === 'terminado' && conProblema ? 'Terminó con avisos: revisa los pasos'
    : (ESTADO[plan.estado] || plan.estado)

  const poner = (id, campo, valor) => setEd((e) => ({ ...e, [id]: { ...e[id], [campo]: valor } }))

  async function confirmar(soloFallidos) {
    setOcupado(true); setError(null)
    try {
      const cuerpo = { ediciones: ed }
      if (soloFallidos) cuerpo.pasos = plan.pasos.filter((p) => p.estado === 'error').map((p) => p.id)
      const r = await api.confirmar(plan.id, cuerpo)
      setEd({})
      onPlan(r.plan)
    } catch (e) { setError(e.message) } finally { setOcupado(false) }
  }

  async function descartar() {
    setOcupado(true); setError(null)
    try { onPlan((await api.descartar(plan.id)).plan) } catch (e) { setError(e.message) } finally { setOcupado(false) }
  }

  // Estado resumen del badge del header.
  const headerBadge = plan.estado === 'terminado' && !conProblema
    ? { cls: 'bg-[#e6f4ea] text-[#188038]', txt: 'Listo' }
    : plan.estado === 'terminado' && conProblema
    ? { cls: 'bg-[#fef7e0] text-[#e37400]', txt: 'Con avisos' }
    : plan.estado === 'ejecutando' || enCurso
    ? { cls: 'bg-[#e8f0fe] text-[var(--gm-acento)]', txt: 'En curso' }
    : plan.estado === 'descartado'
    ? { cls: 'bg-[var(--gm-borde)] text-[var(--gm-suave)]', txt: 'Descartada' }
    : plan.estado === 'caducado'
    ? { cls: 'bg-[#fce8e6] text-[#d93025]', txt: 'Caducó' }
    : null

  return (
    <section aria-label={TITULO[plan.tipo] || 'Propuesta de Gemini'} className="mt-2 w-full max-w-xl overflow-hidden rounded-2xl border border-[var(--gm-borde)] bg-[var(--gm-panel)]">
      {/* Header */}
      <header className="flex items-center gap-3 border-b border-[var(--gm-borde)] px-4 py-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="text-[13px] font-semibold">{TITULO[plan.tipo] || 'Propuesta'}</p>
            {headerBadge && (
              <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold ${headerBadge.cls}`}>
                {headerBadge.txt}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-[11px] text-[var(--gm-suave)]">{plan.resumen}</p>
        </div>
      </header>

      {/* Tarjetas agrupadas por video */}
      <div className="space-y-0 divide-y divide-[var(--gm-borde)]">
        {grupos.map((pasosDelGrupo) => {
          const primero = pasosDelGrupo[0]
          const esRecordatorio = primero.accion === 'recordar'
          const esMarcar = primero.accion === 'marcar'
          const esCancelar = primero.accion === 'cancelar'

          // Para recordatorios, mantener la vista simple (1 paso = 1 item).
          if (esRecordatorio) {
            const av = avance(primero)
            return (
              <div key={primero.id} className="px-4 py-3">
                <div className="flex items-start gap-2.5">
                  <Marca tipo={av.tipo} size={15} />
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-[13px] font-medium">{primero.texto}</p>
                    <p className="text-[11px] text-[var(--gm-suave)]">Te aviso el {fechaCorta(primero.cuando)}{primero.por_defecto ? ' (un día antes)' : ''}{primero.evento ? ` · Evento: ${fechaCorta(primero.evento)}` : ''}</p>
                    {av.texto && <p className={`mt-1 text-[12px] ${av.tipo === 'error' ? 'text-[#d93025]' : 'text-[var(--gm-suave)]'}`}>{av.texto}</p>}
                  </div>
                </div>
              </div>
            )
          }

          // Tarjeta unificada: 1 archivo → todas las redes en la misma tarjeta.
          const avancesG = pasosDelGrupo.map(avance)
          const todosOk = avancesG.every((a) => a.tipo === 'ok' || a.tipo === 'programado')
          const algunError = avancesG.some((a) => a.tipo === 'error')
          const algunCurso = avancesG.some((a) => a.tipo === 'curso')
          // Estado visual general de esta tarjeta.
          const estadoCard = todosOk ? 'ok' : algunError ? 'error' : algunCurso ? 'curso' : 'pendiente'
          const borderCls = estadoCard === 'ok' ? 'border-l-[#188038]' : estadoCard === 'error' ? 'border-l-[#d93025]' : estadoCard === 'curso' ? 'border-l-[var(--gm-acento)]' : 'border-l-transparent'

          return (
            <div key={pasosDelGrupo.map((p) => p.id).join('-')} className={`border-l-[3px] px-4 py-3.5 ${borderCls} transition-colors`}>
              {/* Fila principal: nombre del archivo + iconos de redes */}
              <div className="flex items-start gap-3">
                {/* Info del archivo */}
                <div className="min-w-0 flex-1">
                  <p className="break-words text-[13px] font-semibold leading-snug">{etiqueta(primero)}</p>
                  <p className="mt-0.5 text-[11px] text-[var(--gm-suave)]">{primero.grupo}</p>
                </div>

                {/* Iconos de redes destino apilados */}
                <div className="flex shrink-0 items-center gap-1.5">
                  {pasosDelGrupo.map((p) => {
                    const av = avance(p)
                    return (
                      <span key={p.id} className="relative" title={`${RED[p.red] || p.red}: ${ESTADO_TEXTO[av.tipo] || 'Pendiente'}`}>
                        <IconoRed red={p.red} size={20} />
                        {/* Mini-badge de estado sobre el icono */}
                        {av.tipo !== 'pendiente' && (
                          <span className={`absolute -bottom-0.5 -right-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full border border-[var(--gm-panel)] ${
                            av.tipo === 'ok' || av.tipo === 'programado' ? 'bg-[#188038]' : av.tipo === 'error' ? 'bg-[#d93025]' : av.tipo === 'aviso' ? 'bg-[#e37400]' : 'bg-[var(--gm-acento)]'
                          }`}>
                            {av.tipo === 'ok' || av.tipo === 'programado'
                              ? <Check size={8} className="text-white" strokeWidth={3} />
                              : av.tipo === 'error'
                              ? <X size={8} className="text-white" strokeWidth={3} />
                              : av.tipo === 'curso'
                              ? <Loader2 size={8} className="animate-spin text-white" strokeWidth={3} />
                              : <AlertTriangle size={8} className="text-white" strokeWidth={3} />
                            }
                          </span>
                        )}
                      </span>
                    )
                  })}
                </div>
              </div>

              {/* Detalle por red: hora, texto, errores. Compacto cuando son solo horas distintas. */}
              <div className="mt-2.5 space-y-1.5">
                {pasosDelGrupo.map((p, i) => {
                  const av = avancesG[i]
                  const editable = abierto && p.estado !== 'ok' && p.accion === 'publicar'
                  const v = ed[p.id] || {}

                  return (
                    <div key={p.id}>
                      {/* Fila compacta: red + hora + estado */}
                      <div className="flex items-center gap-2 text-[12px]">
                        {p.accion === 'mover' ? (
                          <span className="min-w-0 break-words font-medium text-[var(--gm-texto)]">
                            {p.es_carpeta ? 'Carpeta · ' : ''}{p.origen} → {p.destino}
                          </span>
                        ) : (
                          <span className="font-medium text-[var(--gm-texto)]" style={{ minWidth: 64 }}>{RED[p.red] || p.red}</span>
                        )}
                        {p.accion === 'publicar' && !editable && (
                          <span className="text-[var(--gm-suave)]">{p.cuando ? soloHora(p.cuando) : 'Ahora'}</span>
                        )}
                        {(esCancelar || esMarcar) && p.cuando && (
                          <span className="text-[var(--gm-suave)]">{fechaCorta(p.cuando)}</span>
                        )}
                        {av.tipo !== 'pendiente' && ESTADO_TEXTO[av.tipo] && (
                          <span className={`ml-auto inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${ESTADO_CLS[av.tipo]}`}>
                            <Marca tipo={av.tipo} size={10} /> {ESTADO_TEXTO[av.tipo]}
                          </span>
                        )}
                      </div>

                      {/* Campos editables si el plan está abierto */}
                      {editable && (
                        <div className="mt-2 space-y-2 pl-0">
                          {p.cuando && (
                            <label className="block text-[11px] text-[var(--gm-suave)]">Hora de {RED[p.red] || p.red}
                              <input type="datetime-local" className={`${CAMPO} mt-1`} value={v.cuando ?? String(p.cuando).slice(0, 16)}
                                onChange={(e) => poner(p.id, 'cuando', e.target.value)} />
                            </label>
                          )}
                          {p.red === 'youtube' && (
                            <label className="block text-[11px] text-[var(--gm-suave)]">Título
                              <input type="text" maxLength={100} className={`${CAMPO} mt-1`} value={v.titulo ?? (p.titulo || '')}
                                onChange={(e) => poner(p.id, 'titulo', e.target.value)} />
                            </label>
                          )}
                          {p.tipo !== 'historia' && (
                            <label className="block text-[11px] text-[var(--gm-suave)]">Texto de {RED[p.red] || p.red}
                              <textarea rows={2} className={`${CAMPO} mt-1 resize-y`} value={v.texto ?? (p.texto || '')}
                                onChange={(e) => poner(p.id, 'texto', e.target.value)} />
                            </label>
                          )}
                        </div>
                      )}

                      {/* Mensaje de avance o error */}
                      {av.texto && (
                        <p role={av.tipo === 'error' ? 'alert' : undefined}
                          className={`mt-1 text-[11px] ${av.tipo === 'error' ? 'text-[#d93025]' : av.tipo === 'aviso' ? 'text-[#e37400]' : 'text-[var(--gm-suave)]'}`}>
                          {av.texto}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )
        })}
      </div>

      {error && <p role="alert" className="border-t border-[var(--gm-borde)] px-4 py-2.5 text-[12px] text-[#d93025]">{error}</p>}
      {abierto && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-[var(--gm-borde)] px-4 py-3">
          <button type="button" onClick={() => confirmar(false)} disabled={ocupado}
            className={`${BOTON} bg-[var(--gm-acento)] text-[var(--gm-bg)] hover:brightness-110`}>
            {ocupado ? 'Haciéndolo…' : plan.estado === 'parcial' ? 'Reintentar lo que falta' : 'Confirmar'}
          </button>
          {plan.estado === 'parcial' && hayError && (
            <button type="button" onClick={() => confirmar(true)} disabled={ocupado}
              className={`${BOTON} border border-[var(--gm-borde)] hover:border-[var(--gm-acento)]`}>Solo los que fallaron</button>
          )}
          <button type="button" onClick={descartar} disabled={ocupado}
            className={`${BOTON} text-[var(--gm-suave)] hover:text-[var(--gm-texto)]`}>Descartar</button>
        </footer>
      )}
    </section>
  )
}
