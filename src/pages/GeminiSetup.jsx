import { useState } from 'react'
import { ExternalLink, Ghost } from 'lucide-react'
import CampoSecreto from '../components/CampoSecreto.jsx'

const PASOS = [
  <>Entra a <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 underline underline-offset-4">aistudio.google.com/apikey<ExternalLink size={11} aria-hidden="true" /></a> e inicia sesión con tu cuenta de Google.</>,
  <>Pulsa <b className="font-medium">Crear clave de API</b> (si te pide un proyecto, elige o crea uno).</>,
  <>Copia la clave que aparece (empieza con <code className="text-[12px]">AIza…</code>) y pégala aquí abajo.</>,
]

// Pantalla de Gemini cuando todavía no hay API key: el "fantasmita" que pide la clave con una guía corta.
export default function GeminiSetup({ onGuardar }) {
  const [clave, setClave] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)

  async function guardar(e) {
    e.preventDefault()
    const limpia = clave.trim()
    if (!limpia || ocupado) return
    setOcupado(true); setError(null)
    try { await onGuardar(limpia) } catch (err) { setError(err.message || 'No se pudo guardar la API key.'); setOcupado(false) }
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col items-center justify-center px-6 py-12 text-center">
      <Ghost size={64} strokeWidth={1.2} className="text-[#b5b5b5]" aria-hidden="true" />
      <h1 className="mt-5 text-3xl font-medium tracking-tight sm:text-4xl">Gemini está dormido</h1>
      <p className="mt-3 text-sm font-light leading-relaxed text-[#333]">
        Para despertarlo necesita tu propia API key de Google. Es gratis y se consigue en un minuto.
      </p>

      <ol className="mt-8 w-full space-y-3 text-left text-sm leading-relaxed">
        {PASOS.map((p, i) => (
          <li key={i} className="flex gap-3">
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-black text-[11px] font-medium">{i + 1}</span>
            <span>{p}</span>
          </li>
        ))}
      </ol>

      <form onSubmit={guardar} className="mt-8 w-full text-left">
        <label htmlFor="gs-clave" className="etiqueta block">API key de Gemini</label>
        <CampoSecreto id="gs-clave" value={clave} onChange={(e) => setClave(e.target.value)} autoComplete="off" spellCheck={false}
          maxLength={200} placeholder="Pega tu API key"
          className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
        <button type="submit" disabled={!clave.trim() || ocupado}
          className="mt-4 h-11 w-full bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35">
          {ocupado ? 'Comprobando…' : 'Despertar a Gemini'}
        </button>
        {error && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      </form>
      <p className="mt-4 text-[11px] leading-relaxed text-muted">Se comprueba con Google y se guarda cifrada; nunca se vuelve a mostrar completa.</p>
    </div>
  )
}
