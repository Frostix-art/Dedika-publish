import { useId } from 'react'

/**
 * Logotipo oficial de Google Gemini
 * Representa la estrella de 4 puntas con curvas hiperbólicas cóncavas y el
 * gradiente característico de 4 colores de Google (Azul #4285F4, Violeta #9B72CB,
 * Coral #D96570 y Dorado #F4B400).
 *
 * Cumple con accesibilidad (WCAG) en modo oscuro mediante role="img",
 * title dinámico, descripción para lectores de pantalla y contraste optimizado.
 */
export function GeminiLogo({
  size = 26,
  className = '',
  title = 'Google Gemini',
  ariaLabel,
  decorative = false,
  glow = false,
}) {
  const uniqueId = useId()
  const rawId = uniqueId.replace(/[^a-zA-Z0-9_-]/g, '')
  const gradId = `gemini-grad-${rawId}`
  const titleId = `gemini-title-${rawId}`

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 28 28"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role={decorative ? 'presentation' : 'img'}
      aria-hidden={decorative ? 'true' : undefined}
      aria-labelledby={!decorative && title ? titleId : undefined}
      aria-label={!decorative ? (ariaLabel || title) : undefined}
      className={`shrink-0 transition-transform ${glow ? 'drop-shadow-[0_0_8px_rgba(155,114,203,0.45)]' : ''} ${className}`}
      style={{ display: 'inline-block', verticalAlign: 'middle' }}
    >
      {!decorative && title && <title id={titleId}>{title}</title>}
      <path
        d="M14 0C14 7.73199 7.73199 14 0 14C7.73199 14 14 20.268 14 28C14 20.268 20.268 14 28 14C20.268 14 14 7.73199 14 0Z"
        fill={`url(#${gradId})`}
      />
      <defs>
        <linearGradient
          id={gradId}
          x1="0"
          y1="0"
          x2="28"
          y2="28"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#4285F4" />
          <stop offset="35%" stopColor="#9B72CB" />
          <stop offset="70%" stopColor="#D96570" />
          <stop offset="100%" stopColor="#F4B400" />
        </linearGradient>
      </defs>
    </svg>
  )
}

export default GeminiLogo
