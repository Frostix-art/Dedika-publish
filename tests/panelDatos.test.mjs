// Pruebas de los cálculos del panel de Inicio. Se corren con: node --test tests/panelDatos.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { actividadReciente, contarConexiones, cuandoTexto, drivesALeer, escalaBarras, sumarDrive } from '../src/panelDatos.js'

test('la escala de las barras queda redonda', () => {
  assert.deepEqual(escalaBarras([10, 96, 4]), { max: 100, marcas: [0, 20, 40, 60, 80, 100] })
  assert.deepEqual(escalaBarras([0, 0, 0]), { max: 5, marcas: [0, 1, 2, 3, 4, 5] })
  assert.equal(escalaBarras([142, 3, 2]).max, 200)
  assert.equal(escalaBarras([30]).max, 50)
  assert.equal(escalaBarras([6]).max, 10)
})

test('las conexiones separan las activas de las que hay que reconectar', () => {
  const r = contarConexiones({
    facebook: [{ conectado: true, estado: 'conectado' }, { conectado: true, estado: 'reautorizar' }, { conectado: false }],
    tiktok: [{ conectado: true, estado: 'conectado' }],
  })
  const fb = r.find((x) => x.red === 'facebook')
  assert.deepEqual([fb.activas, fb.revisar], [1, 1])
  assert.deepEqual([r.find((x) => x.red === 'tiktok').activas, r.find((x) => x.red === 'youtube').activas], [1, 0])
})

test('la actividad junta las redes del mismo video, ordena lo último primero y deja fuera lo programado', () => {
  const p = (red, cuando, estado, extra = {}) => ({ grupo_id: 'g1', archivo_id: 'a1', titulo: 'Receta', historia: false, red, cuando, estado, ...extra })
  const lista = actividadReciente([
    p('facebook', '2026-10-19T13:35:00', 'publicada'),
    p('tiktok', '2026-10-19T13:36:00', 'publicada'),
    p('youtube', '2026-10-19T13:36:00', 'problema'),
    p('tiktok', '2026-10-18T09:00:00', 'publicada', { archivo_id: 'a2' }),
    p('tiktok', '2026-10-25T09:00:00', 'programada', { archivo_id: 'a3' }),
    p('facebook', '2026-10-19T15:00:00', 'publicada', { archivo_id: 'a4', historia: true }),
  ])
  assert.equal(lista.length, 3)
  assert.equal(lista[0].titulo, 'Historia · Receta')
  assert.deepEqual(lista[1].redes, ['facebook', 'tiktok', 'youtube'])
  assert.equal(lista[1].problema, true)
  assert.equal(actividadReciente(Array.from({ length: 20 }, (_, i) => p('tiktok', `2026-10-${10 + (i % 9)}T10:00:00`, 'publicada', { archivo_id: `v${i}` })), 6).length, 6)
})

test('el texto de la hora dice hoy, ayer o la fecha', () => {
  const ahora = new Date(2026, 9, 19, 20, 0)
  assert.match(cuandoTexto('2026-10-19T13:35:00', ahora), /^hoy, 1:35/)
  assert.match(cuandoTexto('2026-10-18T09:00:00', ahora), /^ayer, 9:00/)
  assert.match(cuandoTexto('2026-10-12T16:10:00', ahora), /^12 oct, 4:10/)
  assert.equal(cuandoTexto('basura', ahora), '')
})

test('el espacio de Drive suma las cuentas y no inventa un tope', () => {
  const GB = 1024 ** 3
  const r = sumarDrive([{ usado: 2 * GB, limite: 15 * GB }, { usado: 3 * GB, limite: 15 * GB }, { estado: 'reautorizar' }])
  assert.deepEqual([r.usado, r.limite, r.cuentas], [5 * GB, 30 * GB, 2])
  assert.ok(Math.abs(r.pct - 16.666) < 0.01)
  const sin = sumarDrive([{ usado: GB, limite: 15 * GB }, { usado: GB, limite: null }])
  assert.deepEqual([sin.limite, sin.pct], [null, null])
  assert.deepEqual(sumarDrive([]), { usado: 0, limite: null, cuentas: 0, pct: null })
})

test('dos grupos con la misma cuenta de Google se leen una sola vez y se salta lo que pide reautorizar', () => {
  const ids = drivesALeer([
    { grupo_id: 'g1', conectado: true, estado: 'conectado', email: 'a@x.com' },
    { grupo_id: 'g2', conectado: true, estado: 'conectado', email: 'a@x.com' },
    { grupo_id: 'g3', conectado: true, estado: 'conectado', email: 'b@x.com' },
    { grupo_id: 'g4', conectado: true, estado: 'reautorizar', email: 'c@x.com' },
    { grupo_id: 'g5', conectado: false },
  ])
  assert.deepEqual(ids, ['g1', 'g3'])
})
