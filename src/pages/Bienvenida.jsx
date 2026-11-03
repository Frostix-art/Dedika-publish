// Pantalla de bienvenida: ilustración, mensaje y un solo botón "Siguiente".
import logoDedika from '../assets/logo-dedika.png'

function Ilustracion() {
  const punteada = { fill: 'none', stroke: '#000', strokeWidth: 1.6, strokeDasharray: '0.1 5', strokeLinecap: 'round' }
  return (
    <svg viewBox="0 0 420 175" role="img" aria-label="Una publicación que sale a YouTube, Facebook, Instagram y TikTok a través de la API" className="mx-auto w-full max-w-[460px]">
      <ellipse cx="190" cy="160" rx="120" ry="5" fill="#eef0fb" />
      {/* ventana de la publicación */}
      <rect x="10" y="22" width="170" height="118" rx="8" fill="#fff" stroke="#000" strokeWidth="2" />
      <circle cx="24" cy="36" r="2" /><circle cx="33" cy="36" r="2" /><circle cx="42" cy="36" r="2" />
      <rect x="26" y="52" width="52" height="38" rx="3" fill="#8b7cf6" />
      <path d="M26 90 L44 68 L56 80 L64 72 L78 90 Z" fill="#6a5bdb" />
      <circle cx="66" cy="62" r="4" fill="#d9d4ff" />
      <rect x="90" y="56" width="70" height="5" rx="2.5" fill="#d9d9e2" />
      <rect x="90" y="68" width="54" height="5" rx="2.5" fill="#d9d9e2" />
      <rect x="90" y="80" width="38" height="5" rx="2.5" fill="#d9d9e2" />
      <rect x="26" y="102" width="22" height="22" rx="3" fill="#000" />
      <path d="M30 120 L35 112 L39 117 L42 114 L45 120 Z" fill="#fff" />
      <rect x="58" y="104" width="90" height="5" rx="2.5" fill="#d9d9e2" />
      <rect x="58" y="116" width="60" height="5" rx="2.5" fill="#d9d9e2" />
      {/* nube con código */}
      <path d="M180 82 H214" {...punteada} />
      <path d="M232 112 h50 a20 20 0 0 0 4 -39.5 a26 26 0 0 0 -50 -4 a21 21 0 0 0 -4 43.5 z" fill="#fff" stroke="#000" strokeWidth="2" strokeLinejoin="round" />
      <text x="257" y="96" textAnchor="middle" fontSize="17" fontFamily="ui-monospace, monospace" fontWeight="500">&lt;/&gt;</text>
      {/* líneas punteadas a las redes */}
      <path d="M296 84 C318 84 318 26 334 26" {...punteada} />
      <path d="M296 88 C320 88 322 60 366 60" {...punteada} />
      <path d="M296 92 C320 92 322 106 366 106" {...punteada} />
      <path d="M290 98 C312 100 312 146 346 146" {...punteada} />
      {/* YouTube */}
      <rect x="338" y="10" width="34" height="32" rx="9" fill="#000" />
      <path d="M351 20 V32 L362 26 Z" fill="#fff" />
      {/* Facebook */}
      <circle cx="388" cy="60" r="17" fill="#000" />
      <text x="388" y="68" textAnchor="middle" fontSize="23" fontFamily="Arial, Helvetica, sans-serif" fontWeight="700" fill="#fff">f</text>
      {/* Instagram */}
      <circle cx="388" cy="106" r="17" fill="#000" />
      <rect x="380" y="98" width="16" height="16" rx="5" fill="none" stroke="#fff" strokeWidth="1.8" />
      <circle cx="388" cy="106" r="3.6" fill="none" stroke="#fff" strokeWidth="1.8" />
      <circle cx="392.4" cy="101.6" r="1" fill="#fff" />
      {/* TikTok */}
      <circle cx="362" cy="146" r="17" fill="#000" />
      <circle cx="359" cy="152" r="4" fill="#fff" />
      <path d="M363 152 V138 q1 5 7 5" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  )
}

export default function Bienvenida({ onSiguiente }) {
  return (
    <div className="flex min-h-screen flex-col px-4 py-4 sm:px-6">
      <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-soft">
        <header className="flex h-14 items-center border-b border-line px-6 sm:px-14">
          <img src={logoDedika} alt="Dedika Studio" className="h-9 w-auto sm:h-10" />
        </header>

        <main className="flex flex-1 flex-col items-center justify-center px-6 py-12 text-center">
          <Ilustracion />
          <h1 className="mt-10 text-5xl font-semibold leading-[1.05] tracking-tight sm:text-6xl">
            Programa y publica<br />tu contenido
          </h1>
          <p className="mt-8 max-w-md text-base font-light leading-relaxed text-[#333]">
            Gestiona tus publicaciones y automatiza su difusión en múltiples plataformas a través de la API.
          </p>
          <button type="button" onClick={onSiguiente} autoFocus
            className="mt-10 h-12 w-48 bg-black text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
            Siguiente
          </button>
        </main>

        <footer className="etiqueta border-t border-soft py-5 text-center text-[10px] text-muted">
          Tu contenido. En todas partes.
        </footer>
      </div>
    </div>
  )
}
