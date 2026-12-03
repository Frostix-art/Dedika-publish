import { useEffect, useState } from 'react'
import { agentesReal } from '../api.js'

// La app de Meta propia que registró un agente (permiso «conectar»). Aquí la persona la ve y la quita. Si no hay ninguna, no se muestra nada.
export default function TuAppMeta() {
  const [app, setApp] = useState(null)
  const [confirmar, setConfirmar] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    agentesReal.appFacebook().then((j) => setApp(j.app)).catch((e) => setError(e.message || 'No pude leer tu app de Meta.'))
  }, [])

  async function quitar() {
    try { await agentesReal.quitarAppFacebook(); setApp(null); setError(null) } catch (e) { setError(e.message || 'No pude quitarla.') }
    setConfirmar(false)
  }

  if (!app && !error) return null
  return (
    <section className="mt-8 rounded-2xl border border-edge bg-white p-6">
      <h2 className="text-base font-semibold text-navy">Tu app de Meta</h2>
      {app && (
        <>
          <p className="mt-1 text-sm text-slate">«{app.nombre || 'Sin nombre'}» · ID {app.app_id}. «Conectar con Facebook» usa esta app en todos tus grupos.</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {confirmar ? (
              <>
                <button type="button" onClick={quitar} className="h-10 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-rec">Sí, quitar</button>
                <button type="button" onClick={() => setConfirmar(false)} className="h-10 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-navy">Cancelar</button>
                <span className="text-xs text-slate">Se borra su clave secreta. Las páginas ya conectadas siguen.</span>
              </>
            ) : (
              <button type="button" onClick={() => setConfirmar(true)} className="h-10 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-navy">Quitar app</button>
            )}
          </div>
        </>
      )}
      {error && <p className="mt-2 text-sm text-rec">{error}</p>}
    </section>
  )
}
