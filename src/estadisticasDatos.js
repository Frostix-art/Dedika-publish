import { LOCALE } from './i18n/index.js'
// Cálculos de la pantalla Estadísticas (sin React, para poder probarlos).
// Forma de cada grupo: { grupo_id, redes: [{ red, seguidores, alcance, estado }], serie: [{ dia, seguidores }],
//   proxima: { titulo, red, cuando } | null, ultima: { titulo, red, cuando } | null, mejor: { titulo, red, vistas, me_gusta, compartidos, cuando } | null }
// Un dato que no se pudo leer viene como null: se muestra "—", nunca un 0 inventado.

const COMPACTO = new Intl.NumberFormat(LOCALE, { notation: 'compact', maximumFractionDigits: 1 })
const ENTERO = new Intl.NumberFormat(LOCALE)

export const compacto = (n) => (n == null || Number.isNaN(Number(n)) ? '—' : COMPACTO.format(Number(n)))
export const entero = (n) => (n == null || Number.isNaN(Number(n)) ? '—' : ENTERO.format(Number(n)))

const suma = (valores) => {
  const buenos = valores.filter((v) => v != null && !Number.isNaN(Number(v)))
  return buenos.length ? buenos.reduce((s, v) => s + Number(v), 0) : null
}

export function delFiltro(grupos, grupoId) {
  return grupoId ? grupos.filter((g) => g.grupo_id === grupoId) : grupos
}

export const seguidoresDe = (g) => suma((g.redes || []).map((r) => r.seguidores))
export const alcanceDe = (g) => suma((g.redes || []).map((r) => r.alcance))

// Crecimiento: suma de la serie diaria de cada grupo, solo los últimos `dias` días con datos.
export function serieTotal(grupos, dias) {
  const porDia = new Map()
  for (const g of grupos) for (const p of g.serie || []) {
    if (p.seguidores == null) continue
    porDia.set(p.dia, (porDia.get(p.dia) || 0) + Number(p.seguidores))
  }
  const orden = [...porDia.keys()].sort()
  const cola = dias ? orden.slice(-dias) : orden
  return cola.map((dia) => ({ dia, valor: porDia.get(dia) }))
}

// Cambio de cada día (NO acumulado): cuántos seguidores se ganaron o perdieron ese día. Se calcula por grupo contra su propio día
// anterior y luego se suma, así un grupo sin dato un día no inventa un salto en el total. El primer día de la ventana no tiene
// día anterior dentro de ella y no se incluye.
export function ganancias(grupos, dias) {
  const ventana = [...new Set(serieTotal(grupos, dias).map((p) => p.dia))].sort()
  const dentro = new Set(ventana)
  const porDia = new Map()
  for (const g of grupos) {
    const pts = (g.serie || []).filter((p) => p.seguidores != null).sort((a, b) => (a.dia < b.dia ? -1 : a.dia > b.dia ? 1 : 0))
    for (let i = 1; i < pts.length; i++) {
      if (!dentro.has(pts[i].dia)) continue
      porDia.set(pts[i].dia, (porDia.get(pts[i].dia) || 0) + Number(pts[i].seguidores) - Number(pts[i - 1].seguidores))
    }
  }
  return ventana.slice(1).filter((dia) => porDia.has(dia)).map((dia) => ({ dia, cambio: porDia.get(dia) }))
}

// Totales de arriba: seguidores, alcance y cuántos seguidores nuevos hubo en el periodo de la gráfica.
export function totales(grupos, dias) {
  const serie = serieTotal(grupos, dias)
  const nuevos = serie.length >= 2 ? serie[serie.length - 1].valor - serie[0].valor : null
  const base = serie.length >= 2 ? serie[0].valor : null
  return {
    seguidores: suma(grupos.map(seguidoresDe)),
    alcance: suma(grupos.map(alcanceDe)),
    nuevos,
    pct: nuevos != null && base ? (nuevos / base) * 100 : null,
  }
}

// El próximo lanzamiento programado y el último programado (el más lejano del calendario), entre los grupos elegidos.
export function proximoYUltimo(grupos) {
  let proximo = null
  let ultimo = null
  for (const g of grupos) {
    if (g.proxima && (!proximo || g.proxima.cuando < proximo.cuando)) proximo = { ...g.proxima, grupo_id: g.grupo_id }
    if (g.ultima && (!ultimo || g.ultima.cuando > ultimo.cuando)) ultimo = { ...g.ultima, grupo_id: g.grupo_id }
  }
  return { proximo, ultimo }
}

export function mejorVideo(grupos) {
  let mejor = null
  for (const g of grupos) if (g.mejor && g.mejor.vistas != null && (!mejor || g.mejor.vistas > mejor.vistas)) mejor = { ...g.mejor, grupo_id: g.grupo_id }
  return mejor
}

// "hoy, 8:00 p.m." / "mañana, 11:15 a.m." / "ayer, 9:00 a.m." / "12 oct, 4:10 p.m."
export function cuandoRelativo(cuando, ahora = new Date()) {
  const d = new Date(cuando)
  if (Number.isNaN(d.getTime())) return ''
  const hora = new Intl.DateTimeFormat(LOCALE, { hour: 'numeric', minute: '2-digit', hour12: true }).format(d).replace(/\s/g, ' ')
  const dias = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate())) / 86400000)
  const dia = dias === 0 ? 'hoy' : dias === 1 ? 'mañana' : dias === -1 ? 'ayer' : new Intl.DateTimeFormat(LOCALE, { day: 'numeric', month: 'short' }).format(d).replace(/\./g, '')
  return `${dia}, ${hora}`
}
