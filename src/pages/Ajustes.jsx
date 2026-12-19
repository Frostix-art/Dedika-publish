import { useState } from 'react'
import { Volume2 } from 'lucide-react'
import { Gemini } from '../components/Iconos.jsx'
import CampoSecreto from '../components/CampoSecreto.jsx'
import Interruptor from '../components/Interruptor.jsx'
import AccesoAdmin from '../components/AccesoAdmin.jsx'
import PlanesOrganizaciones from '../components/PlanesOrganizaciones.jsx'

// Tarjeta de una API key opcional: guardar, cambiar o quitar. Nunca muestra la clave completa.
function TarjetaClave({ id, icono, titulo, estado, etiqueta, ayuda, onGuardar, onQuitar, children }) {
  const [clave, setClave] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)
  const [ok, setOk] = useState(null)

  async function guardar(e) {
    e.preventDefault()
    const limpia = clave.trim()
    if (!limpia || ocupado) return
    setOcupado(true); setError(null); setOk(null)
    try {
      await onGuardar(limpia)
      setClave('')
      setOk('API key guardada.')
    } catch (err) {
      setError(err.message || 'No se pudo guardar la API key.')
    } finally { setOcupado(false) }
  }

  async function quitar() {
    if (ocupado) return
    setOcupado(true); setError(null); setOk(null)
    try {
      await onQuitar()
      setOk('API key quitada.')
    } catch (err) {
      setError(err.message || 'No se pudo quitar la API key.')
    } finally { setOcupado(false) }
  }

  return (
    <section className="mt-6 w-full rounded-xl border border-soft px-5 py-5 text-left first:mt-10" aria-labelledby={`t-${id}`}>
      <div className="flex items-center gap-4">
        {icono}
        <div className="flex-1">
          <h2 id={`t-${id}`} className="text-sm font-medium">{titulo} <span className="text-[11px] font-normal text-muted">(opcional)</span></h2>
          <p className="text-[11px] text-muted">
            {estado.configurada ? `API key configurada (termina en ${estado.ultimos4})` : 'Todavía no agregaste una API key.'}
          </p>
        </div>
      </div>

      {children}

      <form onSubmit={guardar} className="mt-5">
        <label htmlFor={`aj-${id}`} className="etiqueta block">{estado.configurada ? 'Cambiar API key' : etiqueta}</label>
        <CampoSecreto id={`aj-${id}`} value={clave} onChange={(e) => setClave(e.target.value)} autoComplete="off" spellCheck={false}
          maxLength={200} placeholder="Pega tu API key"
          className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
        <div className="mt-4 flex items-center gap-5">
          <button type="submit" disabled={!clave.trim() || ocupado}
            className="h-10 bg-black px-5 text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35">
            {ocupado ? 'Comprobando…' : 'Guardar'}
          </button>
          {estado.configurada && (
            <button type="button" onClick={quitar} disabled={ocupado} className="text-xs text-muted underline underline-offset-4 hover:text-black disabled:opacity-50">Quitar</button>
          )}
        </div>
      </form>
      <p className="mt-4 text-[11px] leading-relaxed text-muted">{ayuda}</p>
      {error && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {ok && <p role="status" className="mt-4 text-xs">{ok}</p>}
    </section>
  )
}

// Configuración general de la cuenta: API key de Gemini y de ElevenLabs (voz), las dos opcionales.
export default function Ajustes({ gemini, onGuardar, onQuitar, elevenlabs, onGuardarVoz, onQuitarVoz, onCambiarVoz, admin, real }) {
  const [errorVoz, setErrorVoz] = useState(null)

  async function alternarVoz() {
    setErrorVoz(null)
    try { await onCambiarVoz(!elevenlabs.activa) } catch (err) { setErrorVoz(err.message || 'No se pudo cambiar la voz.') }
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-col items-center px-6 py-12 text-center sm:py-16">
      <h1 className="text-3xl font-medium tracking-tight sm:text-4xl">Configuración general</h1>
      <p className="mt-3 text-sm text-muted">Aplica a toda tu cuenta, en todos tus grupos.</p>

      <TarjetaClave id="gemini" icono={<Gemini size={28} />} titulo="Gemini" estado={gemini} etiqueta="API key de Gemini"
        ayuda="Se comprueba con Google y se guarda cifrada; nunca se vuelve a mostrar completa."
        onGuardar={onGuardar} onQuitar={onQuitar} />

      <TarjetaClave id="elevenlabs" icono={<Volume2 size={28} strokeWidth={1.8} aria-hidden="true" />} titulo="ElevenLabs (voz)" estado={elevenlabs}
        etiqueta="API key de ElevenLabs"
        ayuda="Con la voz activa, Gemini puede leer sus respuestas en voz alta y tú puedes dictarle con el micrófono. Se comprueba con ElevenLabs y se guarda cifrada."
        onGuardar={onGuardarVoz} onQuitar={onQuitarVoz}>
        {elevenlabs.configurada && (
          <div className="mt-5 flex items-center justify-between gap-4 border-t border-soft pt-4">
            <div>
              <p className="text-sm">Voz de Gemini</p>
              <p className="text-[11px] text-muted">{elevenlabs.activa ? 'Activada' : 'Desactivada (la clave sigue guardada)'}</p>
            </div>
            <Interruptor activo={elevenlabs.activa} onCambiar={alternarVoz} etiqueta="Activar la voz de Gemini" />
          </div>
        )}
        {errorVoz && <p role="alert" className="mt-3 border border-rec px-3.5 py-3 text-xs text-rec">{errorVoz}</p>}
      </TarjetaClave>

      {real && <PlanesOrganizaciones />}

      {admin && <AccesoAdmin />}
    </div>
  )
}
