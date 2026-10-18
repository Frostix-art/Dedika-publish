import { useId } from 'react'

// Logotipo de Gemini (estrella de 4 puntas con el degradado de Google).
export default function GeminiLogo({ size = 26, className = '', decorative = true, title = 'Gemini' }) {
  const id = 'gm-' + useId().replace(/[^a-zA-Z0-9_-]/g, '')
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none" className={`shrink-0 ${className}`}
      role={decorative ? 'presentation' : 'img'} aria-hidden={decorative ? 'true' : undefined} aria-label={decorative ? undefined : title}>
      <path d="M14 0C14 7.73199 7.73199 14 0 14C7.73199 14 14 20.268 14 28C14 20.268 20.268 14 28 14C20.268 14 14 7.73199 14 0Z" fill={`url(#${id})`} />
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="28" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#4285F4" />
          <stop offset="35%" stopColor="#9B72CB" />
          <stop offset="70%" stopColor="#D96570" />
          <stop offset="100%" stopColor="#F4B400" />
        </linearGradient>
      </defs>
    </svg>
  )
}
