import { cambiarIdioma, idioma } from './index.js'

// Selector de idioma (ES | EN), fijo en la esquina inferior derecha de toda la página.
export default function BotonIdioma() {
  const base = 'h-7 min-w-9 px-2 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
  const opcion = (id, texto, nombre) => (
    <button
      type="button"
      onClick={() => id !== idioma && cambiarIdioma(id)}
      aria-pressed={idioma === id}
      aria-label={nombre}
      title={nombre}
      className={`${base} ${idioma === id ? 'bg-black text-white' : 'bg-white text-slate hover:bg-canvas'}`}
    >
      {texto}
    </button>
  )
  return (
    <div
      role="group"
      aria-label="Idioma / Language"
      className="fixed right-3 bottom-3 z-[60] flex overflow-hidden rounded-full border border-edge shadow-md"
    >
      {opcion('es', 'ES', 'Español')}
      {opcion('en', 'EN', 'English')}
    </div>
  )
}
