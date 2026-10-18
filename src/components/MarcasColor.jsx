// Logos de las redes a todo color (Mis grupos). Los iconos de una sola tinta siguen en Iconos.jsx para el resto de la app.
const base = { viewBox: '0 0 24 24', 'aria-hidden': true }

export function FacebookColor({ size = 36 }) {
  return (
    <svg {...base} width={size} height={size}>
      <circle cx="12" cy="12" r="12" fill="#1877f2" />
      <path fill="#fff" d="M13.4 21.5v-7.6h2.4l.4-3h-2.8V9c0-.9.3-1.5 1.5-1.5h1.4V4.8c-.3 0-1.2-.1-2.2-.1-2.2 0-3.7 1.3-3.7 3.8v2.4H8v3h2.4v7.6z" />
    </svg>
  )
}

export function TikTokColor({ size = 36 }) {
  const nota = 'M16.6 5.8A4.3 4.3 0 0 1 15.5 3h-3.1v12.4a2.6 2.6 0 1 1-1.8-2.5V9.7a5.7 5.7 0 1 0 4.9 5.7V9.1a7.4 7.4 0 0 0 4.3 1.4V7.4a4.3 4.3 0 0 1-3.2-1.6z'
  return (
    <svg {...base} width={size} height={size}>
      <rect width="24" height="24" rx="7" fill="#000" />
      <g transform="translate(4.2 4.5) scale(.62)">
        <path d={nota} fill="#25f4ee" transform="translate(-.9 -.9)" />
        <path d={nota} fill="#fe2c55" transform="translate(.9 .9)" />
        <path d={nota} fill="#fff" />
      </g>
    </svg>
  )
}

export function YouTubeColor({ size = 36 }) {
  return (
    <svg {...base} width={size} height={size}>
      <rect x="0" y="3.2" width="24" height="17.6" rx="5.2" fill="#ff0000" />
      <path fill="#fff" d="M9.8 8.7v6.6l5.7-3.3z" />
    </svg>
  )
}

export function InstagramColor({ size = 36 }) {
  return (
    <svg {...base} width={size} height={size}>
      <defs>
        <linearGradient id="dk-ig" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#feda75" />
          <stop offset=".35" stopColor="#fa7e1e" />
          <stop offset=".65" stopColor="#d62976" />
          <stop offset="1" stopColor="#4f5bd5" />
        </linearGradient>
      </defs>
      <rect width="24" height="24" rx="7" fill="url(#dk-ig)" />
      <rect x="5.2" y="5.2" width="13.6" height="13.6" rx="4" fill="none" stroke="#fff" strokeWidth="1.7" />
      <circle cx="12" cy="12" r="3.2" fill="none" stroke="#fff" strokeWidth="1.7" />
      <circle cx="16.1" cy="7.9" r="1" fill="#fff" />
    </svg>
  )
}

export function DriveColor({ size = 36 }) {
  return (
    <svg {...base} width={size} height={size}>
      <polygon points="8.6,2.5 15.4,2.5 22,14 18.4,14 11.6,2.5" fill="#ffba00" />
      <polygon points="8.6,2.5 2,14 5.6,20.5 12.2,9" fill="#0f9d58" />
      <polygon points="5.6,20.5 18.4,20.5 22,14 9.2,14" fill="#4285f4" />
    </svg>
  )
}

export function LogoDedika({ size = 36 }) {
  return (
    <svg viewBox="0 0 40 40" width={size} height={size} aria-hidden="true">
      <defs>
        <linearGradient id="dk-logo" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7c6cf2" />
          <stop offset="1" stopColor="#4f3fe0" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="11" fill="url(#dk-logo)" />
      <path fill="#fff" d="M15 11.5v17a1.5 1.5 0 0 0 2.3 1.3l13.4-8.5a1.5 1.5 0 0 0 0-2.6l-13.4-8.5A1.5 1.5 0 0 0 15 11.5z" />
    </svg>
  )
}

export const MARCA_COLOR = {
  facebook: FacebookColor,
  tiktok: TikTokColor,
  youtube: YouTubeColor,
  instagram: InstagramColor,
  drive: DriveColor,
}
