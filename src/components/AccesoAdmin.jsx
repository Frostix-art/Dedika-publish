import { useEffect, useState } from 'react'
import { UserCheck } from 'lucide-react'
import { agregarCorreo, ignorarSolicitud, leerAcceso, quitarCorreo } from '../api.js'

// Solo para el administrador: quién puede entrar a la página. Quien intenta entrar sin estar en la lista queda como solicitud.
export default function AccesoAdmin() {
  const [datos, setDatos] = useState(null)
  const [email, setEmail] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    leerAcceso().then(setDatos).catch((e) => setError(e.message || 'No se pudo leer la lista de acceso.'))
  }, [])

  async function hacer(accion, valor) {
    setOcupado(true)
    setError(null)
    try {
      setDatos(await accion(valor))
      return true
    } catch (e) {
      setError(e.message || 'No se pudo guardar el cambio.')
      return false
    } finally {
      setOcupado(false)
    }
  }

  async function agregar(e) {
    e.preventDefault()
    if (await hacer(agregarCorreo, email.trim())) setEmail('')
  }

  const boton = 'text-xs underline underline-offset-4 hover:text-black disabled:opacity-50'

  return (
    <section className="mt-6 w-full rounded-xl border border-soft px-5 py-5 text-left" aria-labelledby="t-acceso">
      <div className="flex items-center gap-4">
        <UserCheck size={28} strokeWidth={1.8} aria-hidden="true" />
        <div className="flex-1">
          <h2 id="t-acceso" className="text-sm font-medium">Acceso a la página</h2>
          <p className="text-[11px] text-muted">Solo entran tú y los correos de esta lista.</p>
        </div>
      </div>

      <form onSubmit={agregar} className="mt-5">
        <label htmlFor="acceso-correo" className="etiqueta block">Agregar correo</label>
        <div className="mt-2 flex gap-3">
          <input id="acceso-correo" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} autoComplete="off"
            placeholder="nombre@gmail.com"
            className="h-11 min-w-0 flex-1 border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
          <button type="submit" disabled={!email.trim() || ocupado}
            className="h-11 bg-black px-5 text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35">
            Agregar
          </button>
        </div>
      </form>

      {datos && datos.solicitudes.length > 0 && (
        <div className="mt-6">
          <p className="etiqueta">Pidieron acceso</p>
          <ul className="mt-2 divide-y divide-soft border-y border-soft">
            {datos.solicitudes.map((s) => (
              <li key={s.email} className="flex items-center justify-between gap-3 py-2.5">
                <span className="min-w-0 text-xs"><span className="block truncate">{s.nombre}</span><span className="block truncate font-mono text-[11px] text-muted">{s.email}</span></span>
                <span className="flex shrink-0 gap-4">
                  <button type="button" disabled={ocupado} onClick={() => hacer(agregarCorreo, s.email)} className={boton}>Aprobar</button>
                  <button type="button" disabled={ocupado} onClick={() => hacer(ignorarSolicitud, s.email)} className={`${boton} text-muted`}>Ignorar</button>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-6">
        <p className="etiqueta">Con acceso {datos ? `(${datos.correos.length})` : ''}</p>
        {datos && datos.correos.length === 0 && <p className="mt-2 text-xs text-muted">Todavía no agregaste a nadie.</p>}
        {datos && datos.correos.length > 0 && (
          <ul className="mt-2 divide-y divide-soft border-y border-soft">
            {datos.correos.map((c) => (
              <li key={c.email} className="flex items-center justify-between gap-3 py-2.5">
                <span className="min-w-0 truncate font-mono text-[11px]">{c.email}</span>
                <button type="button" disabled={ocupado} onClick={() => hacer(quitarCorreo, c.email)} className={`${boton} shrink-0 text-muted`}>Quitar</button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-[11px] leading-relaxed text-muted">Al quitar un correo, esa persona pierde el acceso de inmediato.</p>
      </div>
      {error && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
    </section>
  )
}
