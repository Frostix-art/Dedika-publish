import { LOCALE } from './i18n/index.js'
// Formatos para mostrar archivos igual que Drive: "87.1 MB", "12 oct".
const UNIDADES = ['B', 'KB', 'MB', 'GB', 'TB']

export function bytes(n) {
  if (n == null) return '—'
  let v = Number(n)
  let i = 0
  while (v >= 1024 && i < UNIDADES.length - 1) { v /= 1024; i += 1 }
  return `${i === 0 ? v : v.toFixed(1)} ${UNIDADES[i]}`
}

// Espacio en GB con un decimal ("9.5 GB"), como en la ficha de la cuenta.
export const gb = (n) => `${(Number(n || 0) / 1024 ** 3).toFixed(1)} GB`

export function fecha(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const mismoAnio = d.getFullYear() === new Date().getFullYear()
  return new Intl.DateTimeFormat(LOCALE, mismoAnio ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', year: 'numeric' })
    .format(d).replace(/\./g, '')
}
