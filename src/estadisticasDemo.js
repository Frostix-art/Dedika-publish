// Estadísticas de ejemplo para el modo demo: números inventados (pero estables) a partir de los grupos, sin servidor.
const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const hashDe = (txt) => [...txt].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7)
const TITULOS = ['Las 5 escenas de terror no planificadas', 'Receta rápida de empanadas', 'Truco de cocina', 'Dato curioso del día', 'Top 5 películas', 'Estreno semanal']
const REDES = ['facebook', 'tiktok', 'youtube']

function de(grupo) {
  const h = hashDe(grupo.id)
  const redes = (grupo.redes || []).filter((r) => REDES.includes(r)).map((red, i) => {
    const base = 4000 + ((h >> (i + 2)) % 40000)
    return { red, seguidores: base, alcance: Math.round(base * (0.8 + ((h >> (i + 5)) % 15) / 10)), estado: 'ok' }
  })
  const total = redes.reduce((s, r) => s + r.seguidores, 0)
  const hoy = new Date()
  const serie = []
  for (let i = 89; i >= 0; i -= 1) {
    const d = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() - i)
    const sube = Math.round(total * (0.12 * (1 - i / 89)) + ((h >> (i % 9)) % 40))
    serie.push({ dia: iso(d), seguidores: total - Math.round(total * 0.12) + sube })
  }
  const en = (horas) => { const d = new Date(hoy.getTime() + horas * 3600000); d.setMinutes(d.getMinutes() < 30 ? 0 : 30, 0, 0); return `${iso(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:00` }
  const red = redes.length ? redes[h % redes.length].red : 'facebook'
  return {
    grupo_id: grupo.id, redes, serie,
    proxima: redes.length ? { titulo: TITULOS[h % TITULOS.length], red, cuando: en(8 + (h % 30)) } : null,
    ultima: redes.length ? { titulo: TITULOS[(h >> 3) % TITULOS.length], red, cuando: en(8 + (h % 30) + 3 + (h % 12)) } : null,
    mejor: redes.length ? { titulo: TITULOS[(h >> 5) % TITULOS.length], red, vistas: 90000 + (h % 1300000), me_gusta: 4000 + (h % 90000), compartidos: 300 + (h % 9000), cuando: en(-(200 + (h % 500))) } : null,
  }
}

// Estadísticas de la prueba local: empiezan en cero (sin redes, sin números). Con ejemplos (/cuenta?ejemplo=1) se inventan a partir de los grupos.
const vacio = (grupo) => ({ grupo_id: grupo.id, redes: [], serie: [], proxima: null, ultima: null, mejor: null })

export function estadisticasDemo(grupos, conEjemplos = false) {
  return () => Promise.resolve({ grupos: grupos.map(conEjemplos ? de : vacio), avisos: [] })
}
