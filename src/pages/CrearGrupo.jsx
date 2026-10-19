import { useState } from 'react'
import { REDES, DRIVE, Gemini } from '../components/Iconos.jsx'
import CampoSecreto from '../components/CampoSecreto.jsx'
import Interruptor from '../components/Interruptor.jsx'

// `preguntarGemini` es true solo la primera vez (sin grupos y sin clave guardada): después ya no se vuelve a preguntar.
export default function CrearGrupo({ primero, preguntarGemini, onCrear, onCancelar }) {
  const [nombre, setNombre] = useState('')
  const [elegidas, setElegidas] = useState([])
  const [usarGemini, setUsarGemini] = useState(false)
  const [clave, setClave] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState(null)

  const alternar = (id) => setElegidas((v) => (v.includes(id) ? v.filter((x) => x !== id) : [...v, id]))
  const claveGemini = preguntarGemini && usarGemini ? clave.trim() : ''
  const faltaClave = preguntarGemini && usarGemini && !claveGemini

  async function enviar(e) {
    e.preventDefault()
    if (!elegidas.length || faltaClave || enviando) return
    setEnviando(true)
    setError(null)
    try {
      await onCrear(nombre.trim(), elegidas, claveGemini)
    } catch (err) {
      setError(err.message || 'No se pudo crear el grupo.')
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} className="mx-auto flex w-full max-w-lg flex-col items-center px-6 py-12 text-center sm:py-16">
      <h1 className="text-3xl font-medium tracking-tight sm:text-4xl">
        {primero ? 'Crea tu primer grupo de cuentas' : 'Nuevo grupo de cuentas'}
      </h1>

      <div className="mt-10 w-full max-w-sm text-left">
        <label htmlFor="nombre-grupo" className="etiqueta block">Nombre del grupo</label>
        <input id="nombre-grupo" type="text" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={60}
          placeholder="Mi grupo" autoComplete="off"
          className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
      </div>

      <h2 className="mt-12 text-xl font-medium">¿Qué cuentas deseas conectar?</h2>
      <p className="mt-3 max-w-md text-sm font-light leading-relaxed text-[#333]">
        Selecciona las plataformas que quieres vincular para comenzar a programar y publicar tu contenido a través de la API.
      </p>

      <ul className="mt-8 w-full max-w-md rounded-xl border border-soft px-5 text-left">
        {REDES.map(({ id, nombre: n, Icono }) => (
          <li key={id} className="flex items-center gap-4 border-b border-soft py-4">
            <Icono size={28} />
            <span className="flex-1 text-sm">{n}</span>
            <Interruptor activo={elegidas.includes(id)} onCambiar={() => alternar(id)} etiqueta={n} />
          </li>
        ))}
        {preguntarGemini && (
          <li className="border-b border-soft py-4">
            <div className="flex items-center gap-4">
              <Gemini size={28} />
              <span className="flex-1 text-sm">
                Gemini <span className="text-[11px] text-muted">(opcional)</span>
                <span className="block text-[11px] text-muted">Usa tu propia API key para generar con tu cuenta</span>
              </span>
              <Interruptor activo={usarGemini} onCambiar={() => setUsarGemini((v) => !v)} etiqueta="Gemini (opcional)" />
            </div>
            {usarGemini && (
              <div className="mt-4">
                <label htmlFor="clave-gemini" className="etiqueta block">API key de Gemini</label>
                <CampoSecreto id="clave-gemini" value={clave} onChange={(e) => setClave(e.target.value)}
                  autoComplete="off" spellCheck={false} maxLength={200} placeholder="Pega tu API key"
                  className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
                <p className="mt-2 text-[11px] text-muted">Se comprueba con Google y se guarda cifrada. Solo se pide una vez.</p>
              </div>
            )}
          </li>
        )}
        <li className="flex items-center gap-4 py-4">
          <DRIVE.Icono size={28} />
          <span className="flex-1 text-sm">
            Drive
            <span className="block text-[11px] text-muted">Se activa automáticamente en todo grupo</span>
          </span>
          <Interruptor activo bloqueado onCambiar={() => {}} etiqueta="Drive (siempre activo)" />
        </li>
      </ul>

      {preguntarGemini && (
        <p className="mt-4 max-w-md text-xs leading-relaxed text-muted">
          Esta configuración se puede cambiar después en la configuración de la cuenta.
        </p>
      )}

      {error && <p role="alert" className="mt-6 w-full max-w-md border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {!elegidas.length && <p className="mt-6 text-xs text-muted">Elige al menos una cuenta para continuar.</p>}
      {elegidas.length > 0 && faltaClave && <p className="mt-6 text-xs text-muted">Pega tu API key de Gemini o apaga esa opción.</p>}

      <button type="submit" disabled={!elegidas.length || faltaClave || enviando}
        className="mt-6 h-12 w-48 bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
        {enviando ? 'Creando…' : 'Crear grupo'}
      </button>
      {!primero && (
        <button type="button" onClick={onCancelar} className="mt-4 text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
      )}
    </form>
  )
}
