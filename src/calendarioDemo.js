// Calendario de ejemplo para el modo demo: publicaciones inventadas a partir de los grupos (sin servidor).
const TITULOS = ['Ideas de video', '5 productos cotidianos', 'Receta rápida', 'Truco de cocina', 'Estreno semanal', 'Top 5 películas', 'Dato curioso', 'Tips tech', 'Nueva receta', 'Video resumen', 'Análisis', 'Ideas creativas']
const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const leerDia = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
const hashDe = (txt) => [...txt].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7)

function generar(grupos, desde, hasta) {
  const ahora = new Date()
  const ahoraIso = `${iso(ahora)}T${pad(ahora.getHours())}:${pad(ahora.getMinutes())}:00`
  const salida = []
  for (let d = leerDia(desde); d <= leerDia(hasta); d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) {
    for (const g of grupos) {
      const h = hashDe(`${g.id}${iso(d)}`)
      if (h % 5 > 1) continue
      const hora = 9 + (h >> 3) % 11
      const cuando = `${iso(d)}T${pad(hora)}:${(h >> 5) % 2 ? '30' : '00'}:00`
      const redes = g.redes.filter((r) => r === 'facebook' || r === 'tiktok' || r === 'youtube')
      const futuro = cuando >= ahoraIso
      const estado = futuro ? 'programada' : (h % 17 === 0 ? 'problema' : 'publicada')
      const archivo = `demo-${g.id}-${iso(d)}`
      const titulo = TITULOS[(h >> 7) % TITULOS.length]
      redes.forEach((red) => salida.push({ id: `${archivo}-${red}`, grupo_id: g.id, red, historia: false, archivo_id: archivo, titulo, cuando, estado }))
    }
  }
  return salida
}

// Calendario de la prueba local: empieza en cero (sin publicaciones). Con ejemplos (/cuenta?ejemplo=1) inventa publicaciones a partir de los grupos.
export function calendarioDemo(grupos, conEjemplos = false) {
  if (!conEjemplos) return () => Promise.resolve({ publicaciones: [], resumen: { programadas: 0, publicadas: 0, problemas: 0 }, proximas: [] })
  return (desde, hasta) => {
    const hoy = new Date()
    const adelante = generar(grupos, iso(hoy), iso(new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() + 21)))
    const ahoraIso = `${iso(hoy)}T${pad(hoy.getHours())}:${pad(hoy.getMinutes())}:00`
    const proximas = adelante.filter((p) => p.estado === 'programada' && p.cuando >= ahoraIso).slice(0, 8)
    const resumen = { programadas: adelante.filter((p) => p.estado === 'programada').length, publicadas: 142, problemas: 2 }
    return Promise.resolve({ publicaciones: generar(grupos, desde, hasta), resumen, proximas })
  }
}
