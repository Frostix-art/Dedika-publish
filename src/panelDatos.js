import { LOCALE } from './i18n/index.js'
// Cálculos del panel de Inicio (sin pantalla): escala de las barras, conteo de conexiones, actividad reciente y espacio de Drive.
// Están aparte para poder probarlos con `node --test tests/` sin abrir el navegador.

export const NOMBRE_RED = { facebook: 'Facebook', tiktok: 'TikTok', youtube: 'YouTube', instagram: 'Instagram' }

const pad = (n) => String(n).padStart(2, '0')
export const isoDia = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

// Escala "bonita" del eje de las barras: 6 marcas (de 0 al máximo) con un máximo redondo (5, 10, 20, 50, 100, 200…).
export function escalaBarras(valores) {
  const mayor = Math.max(0, ...valores.map((v) => Number(v) || 0))
  if (mayor <= 5) return { max: 5, marcas: [0, 1, 2, 3, 4, 5] }
  const p = 10 ** Math.floor(Math.log10(mayor))
  const max = [1, 2, 5, 10].map((k) => k * p).find((m) => m >= mayor)
  return { max, marcas: Array.from({ length: 6 }, (_, i) => (i * max) / 5) }
}

// Una cuenta cuenta como "activa" si está conectada y su permiso sigue válido; si está conectada pero pide volver a pegar la key o
// reautorizar, se cuenta aparte como "por reconectar" (así no se infla el número).
export function contarConexiones(porRed) {
  return Object.keys(NOMBRE_RED).map((red) => {
    const lista = porRed[red] || []
    const conectadas = lista.filter((c) => c && c.conectado)
    const activas = conectadas.filter((c) => c.estado === 'conectado').length
    return { red, nombre: NOMBRE_RED[red], activas, revisar: conectadas.length - activas }
  })
}

// Lo último que salió (o falló): junta en una sola fila lo que se publicó el mismo día, del mismo video, en varias redes.
export function actividadReciente(publicaciones, limite = 6) {
  const filas = new Map()
  for (const p of publicaciones || []) {
    if (!p || p.estado === 'programada') continue
    const k = `${p.grupo_id}|${p.archivo_id}|${String(p.cuando).slice(0, 10)}|${p.historia ? 'h' : p.imagen ? 'i' : 'v'}`
    const x = filas.get(k)
    if (!x) {
      filas.set(k, { key: k, grupo_id: p.grupo_id, titulo: p.historia ? `Historia · ${p.titulo}` : p.imagen ? `Imagen · ${p.titulo}` : p.titulo, cuando: p.cuando, redes: [p.red], problema: p.estado === 'problema' })
    } else {
      if (!x.redes.includes(p.red)) x.redes.push(p.red)
      if (p.cuando > x.cuando) x.cuando = p.cuando
      x.problema = x.problema || p.estado === 'problema'
    }
  }
  return [...filas.values()].sort((a, b) => (a.cuando < b.cuando ? 1 : a.cuando > b.cuando ? -1 : 0)).slice(0, limite)
}

// "hoy, 1:35 p.m." / "ayer, 9:00 a.m." / "12 oct, 4:10 p.m."
export function cuandoTexto(cuando, ahora = new Date()) {
  const d = new Date(cuando)
  if (Number.isNaN(d.getTime())) return ''
  const hora = new Intl.DateTimeFormat(LOCALE, { hour: 'numeric', minute: '2-digit', hour12: true }).format(d).replace(/\s/g, ' ')
  const dias = Math.round((new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000)
  const dia = dias === 0 ? 'hoy' : dias === 1 ? 'ayer' : new Intl.DateTimeFormat(LOCALE, { day: 'numeric', month: 'short' }).format(d).replace(/\./g, '')
  return `${dia}, ${hora}`
}

// Suma el espacio de las cuentas de Drive leídas. Si alguna no tiene tope (cuenta de empresa), el total es "sin límite" (null).
export function sumarDrive(lecturas) {
  const buenas = (lecturas || []).filter((l) => l && l.usado != null)
  const usado = buenas.reduce((s, l) => s + Number(l.usado || 0), 0)
  const topes = buenas.map((l) => l.limite)
  const limite = buenas.length && topes.every((t) => t != null && Number(t) > 0) ? topes.reduce((s, t) => s + Number(t), 0) : null
  return { usado, limite, cuentas: buenas.length, pct: limite ? Math.min(100, (usado / limite) * 100) : null }
}

// Cuentas de Drive distintas a leer: si dos grupos comparten la misma cuenta de Google se lee (y se suma) una sola vez.
export function drivesALeer(cuentas) {
  const vistos = new Set()
  const grupos = []
  for (const c of cuentas || []) {
    if (!c || !c.conectado || c.estado === 'reautorizar') continue
    const id = c.email || c.grupo_id
    if (vistos.has(id)) continue
    vistos.add(id)
    grupos.push(c.grupo_id)
  }
  return grupos
}
