import { idioma } from './i18n/index.js'

// Pie fijo con los enlaces a los textos legales (TikTok pide que se lleguen desde el propio sitio).
// Se abren en pestaña nueva para no perder la sesión ni el estado de la pantalla.
export default function PieLegal() {
  const en = idioma === 'en'
  const enlace = 'underline underline-offset-2 hover:text-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
  return (
    <footer
      aria-label={en ? 'Legal' : 'Legal'}
      className="fixed bottom-2 left-2 z-40 rounded-md border border-black/10 bg-white/95 px-3 py-1.5 text-xs text-slate shadow-sm"
    >
      <a className={enlace} href={en ? '/terms' : '/terminos'} target="_blank" rel="noopener noreferrer">
        {en ? 'Terms of Service' : 'Términos de Servicio'}
      </a>
      <span aria-hidden="true"> · </span>
      <a className={enlace} href={en ? '/privacy' : '/privacidad'} target="_blank" rel="noopener noreferrer">
        {en ? 'Privacy Policy' : 'Política de Privacidad'}
      </a>
    </footer>
  )
}
