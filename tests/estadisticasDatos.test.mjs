// Pruebas de los cálculos de Estadísticas. Se corren con: node --test tests/estadisticasDatos.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compacto, cuandoRelativo, delFiltro, ganancias, mejorVideo, proximoYUltimo, serieTotal, totales, seguidoresDe, alcanceDe } from '../src/estadisticasDatos.js'

const A = { grupo_id: 'a', redes: [{ red: 'facebook', seguidores: 1000, alcance: 500 }, { red: 'tiktok', seguidores: 200, alcance: null }],
  serie: [{ dia: '2026-10-01', seguidores: 1100 }, { dia: '2026-10-02', seguidores: 1150 }, { dia: '2026-10-03', seguidores: 1200 }],
  proxima: { titulo: 'B', red: 'facebook', cuando: '2026-10-21T10:00:00' }, ultima: { titulo: 'U1', red: 'tiktok', cuando: '2026-10-19T09:00:00' },
  mejor: { titulo: 'M1', red: 'tiktok', vistas: 900, me_gusta: 1, compartidos: 1, cuando: '2026-09-01T10:00:00' } }
const B = { grupo_id: 'b', redes: [{ red: 'youtube', seguidores: null, alcance: null }],
  serie: [{ dia: '2026-10-02', seguidores: 300 }, { dia: '2026-10-03', seguidores: 330 }],
  proxima: { titulo: 'A', red: 'youtube', cuando: '2026-10-20T20:00:00' }, ultima: { titulo: 'U2', red: 'youtube', cuando: '2026-10-20T08:00:00' },
  mejor: { titulo: 'M2', red: 'youtube', vistas: 5000, me_gusta: 1, compartidos: 1, cuando: '2026-09-02T10:00:00' } }

test('un dato que no se pudo leer es null y no cuenta como cero', () => {
  assert.equal(seguidoresDe(A), 1200)
  assert.equal(alcanceDe(A), 500)
  assert.equal(seguidoresDe(B), null)
  assert.equal(alcanceDe(B), null)
  assert.equal(compacto(null), '—')
})

test('el filtro deja solo el grupo elegido', () => {
  assert.deepEqual(delFiltro([A, B], 'b'), [B])
  assert.equal(delFiltro([A, B], null).length, 2)
})

test('la serie suma los grupos por día y respeta el periodo', () => {
  assert.deepEqual(serieTotal([A, B], 30), [{ dia: '2026-10-01', valor: 1100 }, { dia: '2026-10-02', valor: 1450 }, { dia: '2026-10-03', valor: 1530 }])
  assert.deepEqual(serieTotal([A, B], 2).map((p) => p.dia), ['2026-10-02', '2026-10-03'])
})

test('los totales dicen cuántos seguidores nuevos hubo en el periodo', () => {
  const t = totales([A], 30)
  assert.equal(t.seguidores, 1200)
  assert.equal(t.nuevos, 100)
  assert.equal(totales([{ grupo_id: 'x', redes: [], serie: [] }], 30).nuevos, null)
})

test('el próximo es el más cercano y el último el más reciente', () => {
  const { proximo, ultimo } = proximoYUltimo([A, B])
  assert.equal(proximo.titulo, 'A')
  assert.equal(proximo.grupo_id, 'b')
  assert.equal(ultimo.titulo, 'U2')
  assert.deepEqual(proximoYUltimo([{ grupo_id: 'z', redes: [], serie: [], proxima: null, ultima: null }]), { proximo: null, ultimo: null })
})

test('el mejor video es el de más vistas', () => {
  assert.equal(mejorVideo([A, B]).titulo, 'M2')
  assert.equal(mejorVideo([{ grupo_id: 'z', mejor: null }]), null)
})

test('la fecha se dice en español: hoy, mañana, ayer', () => {
  const ahora = new Date(2026, 9, 20, 12, 0)
  assert.match(cuandoRelativo('2026-10-20T20:00:00', ahora), /^hoy, 8:00/)
  assert.match(cuandoRelativo('2026-10-21T11:15:00', ahora), /^mañana, 11:15/)
  assert.match(cuandoRelativo('2026-10-19T09:00:00', ahora), /^ayer, 9:00/)
})

test('ganancias: cambio de cada dia (no acumulado), por grupo, sin inventar saltos', () => {
  // A: 1100 -> 1150 -> 1200. B aparece desde el 02 (300 -> 330): su primer dia no tiene dia anterior y no cuenta como salto.
  assert.deepEqual(ganancias([A, B], 30), [{ dia: '2026-10-02', cambio: 50 }, { dia: '2026-10-03', cambio: 80 }])
  assert.deepEqual(ganancias([A], 2), [{ dia: '2026-10-03', cambio: 50 }])
  assert.deepEqual(ganancias([], 30), [])
})
