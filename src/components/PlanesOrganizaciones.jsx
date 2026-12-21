import { useEffect, useState } from 'react'
import { organizacionesPagoReal } from '../api.js'

// Configuración general > Plan de Organizaciones: planes activos (de una organización o libres) y cancelación con motivo.
// Con Stripe el plan sigue activo hasta el fin del periodo pagado; con código termina al momento.
function fechaBonita(s) {
  if (!s || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return s
  const [a, m, d] = s.split('-')
  return `${d}/${m}/${a}`
}

export default function PlanesOrganizaciones() {
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState(null)
  const [ok, setOk] = useState(null)
  const [cancelando, setCancelando] = useState(null) // `${tipo}:${id}`
  const [motivo, setMotivo] = useState('')
  const [comentario, setComentario] = useState('')
  const [ocupado, setOcupado] = useState(false)

  async function cargar() {
    try { setDatos(await organizacionesPagoReal.planes()) } catch (e) { setError(e.message || 'No pude leer tus planes.') }
  }
  useEffect(() => { cargar() }, [])

  async function confirmar(p) {
    setOcupado(true); setError(null); setOk(null)
    try {
      const j = await organizacionesPagoReal.cancelar({ tipo: p.tipo, id: p.id, motivo, comentario })
      setOk(j.cancela_en ? `Plan cancelado: sigue activo hasta el ${fechaBonita(j.cancela_en)} y no se volverá a cobrar.` : 'Plan cancelado.')
      setCancelando(null); setMotivo(''); setComentario('')
      await cargar()
    } catch (e) { setError(e.message || 'No pude cancelar el plan.') } finally { setOcupado(false) }
  }

  // Sin planes y sin errores no hay nada que mostrar.
  if (!datos && !error) return null
  if (datos && !datos.planes.length && !ok && !error) return null

  return (
    <section className="mt-6 w-full rounded-xl border border-soft px-5 py-5 text-left" aria-labelledby="t-planes-org">
      <h2 id="t-planes-org" className="text-sm font-medium">Planes de Organizaciones y Agentes</h2>
      <p className="text-[11px] text-muted">Tus planes activos. Si cancelas, sigue funcionando hasta el final del periodo que ya pagaste.</p>

      <ul className="mt-4 flex flex-col gap-3">
        {(datos?.planes || []).map((p) => {
          const clave = `${p.tipo}:${p.id}`
          const abierto = cancelando === clave
          return (
            <li key={clave} className="rounded-lg border border-soft px-4 py-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-sm">{p.nombre}</p>
                  <p className="text-[11px] text-muted">
                    Hasta {p.capacidad} agentes · {p.origen === 'codigo' ? 'con código' : `$${p.precio_mensual} ${datos.moneda} al mes`}
                  </p>
                  {p.cancela_en && <p className="mt-1 text-[11px]">Cancelado: activo hasta el {fechaBonita(p.cancela_en)}.</p>}
                </div>
                {!p.cancela_en && !abierto && (
                  <button type="button" onClick={() => { setCancelando(clave); setMotivo(''); setComentario(''); setError(null); setOk(null) }}
                    className="shrink-0 text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar plan</button>
                )}
              </div>

              {abierto && (
                <div className="mt-4 border-t border-soft pt-4">
                  <p className="text-xs font-medium">¿Por qué cancelas?</p>
                  <div className="mt-2 flex flex-col gap-1.5">
                    {datos.motivos.map((m) => (
                      <label key={m.id} className="flex items-center gap-2 text-xs">
                        <input type="radio" name={`motivo-${clave}`} value={m.id} checked={motivo === m.id} onChange={() => setMotivo(m.id)} />
                        {m.titulo}
                      </label>
                    ))}
                  </div>
                  <label htmlFor={`com-${clave}`} className="etiqueta mt-3 block">Algo más que quieras contarnos (opcional)</label>
                  <textarea id={`com-${clave}`} value={comentario} onChange={(e) => setComentario(e.target.value)} maxLength={1000} rows={3}
                    className="mt-2 w-full border border-black bg-white px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-black focus:ring-offset-1" />
                  <div className="mt-3 flex items-center gap-5">
                    <button type="button" onClick={() => confirmar(p)} disabled={!motivo || ocupado}
                      className="h-10 bg-black px-5 text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35">
                      {ocupado ? 'Cancelando…' : 'Confirmar cancelación'}
                    </button>
                    <button type="button" onClick={() => setCancelando(null)} disabled={ocupado} className="text-xs text-muted underline underline-offset-4 hover:text-black">Mejor no</button>
                  </div>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {error && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {ok && <p role="status" className="mt-4 text-xs">{ok}</p>}
    </section>
  )
}
