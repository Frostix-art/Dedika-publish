import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Check, Clock, Loader2, X } from 'lucide-react'

// Tarjeta de una propuesta de Gema (publicar, cancelar o marcar). Gemini solo propone: aquí la persona corrige texto y hora
// y confirma. Lo que hace cada paso lo decide el servidor (planes.py); esta tarjeta solo pinta y manda las ediciones.
const RED = { tiktok: 'TikTok', youtube: 'YouTube', facebook: 'Facebook' }
const TITULO = { recordar: 'Propuesta de recordatorio', publicar: 'Propuesta para publicar', cancelar: 'Propuesta para cancelar', marcar: 'Propuesta para marcar como publicado' }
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

function etiqueta(p) {
  if (p.accion === 'recordar') return `Recordatorio · ${p.texto}`
  if (p.accion === 'marcar') return `${RED[p.red] || p.red} · ${p.archivo}`
  if (p.tipo === 'imagen') return `Facebook · imagen · ${p.archivo}`
  if (p.tipo === 'historia') return `Facebook · historia · ${p.archivo}`
  return `${RED[p.red] || p.red} · ${p.archivo}`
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

function Marca({ tipo }) {
  if (tipo === 'ok') return <Check size={15} aria-label="Hecho" className="mt-0.5 shrink-0 text-[#188038]" />
  if (tipo === 'error') return <X size={15} aria-label="Falló" className="mt-0.5 shrink-0 text-[#d93025]" />
  if (tipo === 'aviso') return <AlertTriangle size={15} aria-label="Sin confirmar" className="mt-0.5 shrink-0 text-[#e37400]" />
  if (tipo === 'curso') return <Loader2 size={15} aria-label="En curso" className="mt-0.5 shrink-0 animate-spin text-[var(--gm-acento)]" />
  if (tipo === 'programado') return <Clock size={15} aria-label="Programado" className="mt-0.5 shrink-0 text-[var(--gm-acento)]" />
  return <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full border border-[var(--gm-suave)]" />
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

  return (
    <section aria-label={TITULO[plan.tipo] || 'Propuesta de Gemini'} className="mt-2 w-full max-w-xl overflow-hidden rounded-2xl border border-[var(--gm-borde)] bg-[var(--gm-panel)]">
      <header className="border-b border-[var(--gm-borde)] px-3.5 py-3">
        <p className="text-[13px] font-medium">{TITULO[plan.tipo] || 'Propuesta'}</p>
        <p className="mt-0.5 text-[11px] text-[var(--gm-suave)]">{plan.resumen} · {resumenEstado}</p>
      </header>

      <ul className="divide-y divide-[var(--gm-borde)]">
        {plan.pasos.map((p, i) => {
          const av = avances[i]
          const editable = abierto && p.estado !== 'ok' && p.accion === 'publicar'
          const v = ed[p.id] || {}
          return (
            <li key={p.id} className="px-3.5 py-3">
              <div className="flex items-start gap-2">
                <Marca tipo={av.tipo} />
                <div className="min-w-0 flex-1">
                  <p className="break-words text-[13px] font-medium">{etiqueta(p)}</p>
                  {p.accion === 'recordar' && <p className="text-[11px] text-[var(--gm-suave)]">Te aviso el {fechaCorta(p.cuando)}{p.por_defecto ? ' (un día antes)' : ''}{p.evento ? ` · Evento: ${fechaCorta(p.evento)}` : ''}</p>}
                  {p.accion !== 'recordar' && <p className="text-[11px] text-[var(--gm-suave)]">{p.grupo}{p.accion !== 'publicar' && p.cuando ? ` · ${String(p.cuando).replace('T', ' ').slice(0, 16)}` : ''}</p>}

                  {p.accion === 'publicar' && !editable && (
                    <p className="mt-1 text-[12px] text-[var(--gm-suave)]">{p.cuando ? String(p.cuando).replace('T', ' ').slice(0, 16) : 'Ahora'}</p>
                  )}
                  {editable && (
                    <div className="mt-2 space-y-2">
                      {p.cuando && (
                        <label className="block text-[11px] text-[var(--gm-suave)]">Hora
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
                        <label className="block text-[11px] text-[var(--gm-suave)]">Texto
                          <textarea rows={3} className={`${CAMPO} mt-1 resize-y`} value={v.texto ?? (p.texto || '')}
                            onChange={(e) => poner(p.id, 'texto', e.target.value)} />
                        </label>
                      )}
                    </div>
                  )}
                  {av.texto && <p role={av.tipo === 'error' ? 'alert' : undefined} className={`mt-1.5 text-[12px] ${av.tipo === 'error' ? 'text-[#d93025]' : av.tipo === 'aviso' ? 'text-[#e37400]' : 'text-[var(--gm-suave)]'}`}>{av.texto}</p>}
                </div>
              </div>
            </li>
          )
        })}
      </ul>

      {error && <p role="alert" className="border-t border-[var(--gm-borde)] px-3.5 py-2.5 text-[12px] text-[#d93025]">{error}</p>}
      {abierto && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-[var(--gm-borde)] px-3.5 py-3">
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
