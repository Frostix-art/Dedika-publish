import { Settings } from 'lucide-react'
// Iconos en una sola tinta (negro), tomados del color del texto.
const base = { viewBox: '0 0 24 24', fill: 'currentColor', 'aria-hidden': true }

export function Facebook({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size}>
      <circle cx="12" cy="12" r="11" />
      <path fill="#fff" d="M13.4 20v-6.6h2.2l.4-2.7h-2.6V9c0-.8.3-1.3 1.4-1.3H16V5.3c-.3 0-1.1-.1-2-.1-2 0-3.4 1.2-3.4 3.5v2h-2.3v2.7h2.3V20z" />
    </svg>
  )
}

export function TikTok({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size}>
      <path d="M16.6 5.8A4.3 4.3 0 0 1 15.5 3h-3.1v12.4a2.6 2.6 0 1 1-1.8-2.5V9.7a5.7 5.7 0 1 0 4.9 5.7V9.1a7.4 7.4 0 0 0 4.3 1.4V7.4a4.3 4.3 0 0 1-3.2-1.6z" />
    </svg>
  )
}

export function YouTube({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size}>
      <rect x="1.5" y="4.5" width="21" height="15" rx="4.5" />
      <path fill="#fff" d="M10 9v6l5.2-3z" />
    </svg>
  )
}

export function Instagram({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="3" y="3" width="18" height="18" rx="5.5" />
      <circle cx="12" cy="12" r="4.2" />
      <circle cx="17.3" cy="6.7" r="1" fill="currentColor" stroke="none" />
    </svg>
  )
}

export function Drive({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size} stroke="#fff" strokeWidth="0.9" strokeLinejoin="round">
      <polygon points="8.6,2.5 15.4,2.5 22,14 18.4,14 11.6,2.5 8.6,2.5" />
      <polygon points="8.6,2.5 2,14 5.6,20.5 12.2,9" />
      <polygon points="5.6,20.5 18.4,20.5 22,14 9.2,14" />
    </svg>
  )
}

export function Gemini({ size = 28 }) {
  return (
    <svg {...base} width={size} height={size}>
      <path d="M12 1.5c.7 6.2 4.3 9.8 10.5 10.5-6.2.7-9.8 4.3-10.5 10.5C11.3 16.3 7.7 12.7 1.5 12 7.7 11.3 11.3 7.7 12 1.5z" />
    </svg>
  )
}

// Engrane de ajustes (el icono clásico de lucide; el anterior parecía un sol).
export function Engrane({ size = 20 }) {
  return <Settings size={size} strokeWidth={1.8} aria-hidden="true" />
}

export function Grupo({ size = 18 }) {
  return (
    <svg {...base} width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="9" cy="8" r="3.2" />
      <path d="M3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5" />
      <path d="M16 4.9a3.2 3.2 0 0 1 0 6.2M18 14.8c1.8.7 3 2.4 3 5.2" />
    </svg>
  )
}

// Las redes que se pueden elegir (Drive va aparte: siempre está). Instagram no se elige: cuelga de la página de Facebook.
export const REDES = [
  { id: 'facebook', nombre: 'Facebook', Icono: Facebook },
  { id: 'tiktok', nombre: 'TikTok', Icono: TikTok },
  { id: 'youtube', nombre: 'YouTube', Icono: YouTube },
]
export const INSTAGRAM = { id: 'instagram', nombre: 'Instagram', Icono: Instagram }
// Todas las que puede mostrar un grupo, en orden (Instagram aparece solo si el grupo lo tiene agregado).
export const REDES_DE_GRUPO = [...REDES, INSTAGRAM]
export const DRIVE = { id: 'drive', nombre: 'Drive', Icono: Drive }
