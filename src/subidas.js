// Cola de subidas a Drive. Vive FUERA de React a propósito: las pantallas se montan y se desmontan al navegar, y una cola guardada
// dentro de la pantalla de Drive se perdía al salir de ella. Aquí sigue su curso aunque cambies de pantalla; las pantallas solo
// la leen (useSubidas) y le dan órdenes (subidas.agregar, cancelar...). Una subida a la vez, directo a Google.
import { useSyncExternalStore } from 'react'

let lista = []   // la cola completa; se reemplaza entera en cada cambio (nunca se modifica) para que React note que cambió
let lote = 0     // cada tanda nueva (cuando no había nada pendiente) es un lote; el indicador de arriba mide el lote actual
const oyentes = new Set()
const alTerminarOyentes = new Set()
const controles = new Map()

const enCurso = (x) => x.estado === 'espera' || x.estado === 'subiendo'
const nuevoId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

// Mientras haya algo subiendo, cerrar o recargar la pestaña SÍ corta la subida: el navegador avisa antes.
let vigilando = false
const avisarAlCerrar = (e) => { e.preventDefault(); e.returnValue = '' }
function vigilarCierre() {
  if (typeof window === 'undefined') return
  const hay = lista.some(enCurso)
  if (hay && !vigilando) { window.addEventListener('beforeunload', avisarAlCerrar); vigilando = true }
  else if (!hay && vigilando) { window.removeEventListener('beforeunload', avisarAlCerrar); vigilando = false }
}

function emitir() {
  vigilarCierre()
  oyentes.forEach((f) => f())
}

function cambiar(id, cambios) {
  lista = lista.map((x) => (x.id === id ? { ...x, ...cambios } : x))
  emitir()
}

function avisarTermino(item, error) {
  alTerminarOyentes.forEach((f) => { try { f(item, error) } catch { /* una pantalla que falle no frena la cola */ } })
}

function avanzar() {
  if (lista.some((x) => x.estado === 'subiendo')) return
  const sig = lista.find((x) => x.estado === 'espera')
  if (!sig) return
  const ctrl = new AbortController()
  controles.set(sig.id, ctrl)
  cambiar(sig.id, { estado: 'subiendo', progreso: 0 })
  Promise.resolve()
    .then(() => sig.api.subir(sig.grupoId, sig.padre, sig.archivo, { onProgreso: (p) => cambiar(sig.id, { progreso: p }), senal: ctrl.signal }))
    .then(() => { cambiar(sig.id, { estado: 'listo', progreso: 1 }); avisarTermino(sig, null) })
    .catch((e) => {
      cambiar(sig.id, e && e.name === 'AbortError' ? { estado: 'cancelado' } : { estado: 'error', error: (e && e.message) || 'No se pudo subir.' })
      avisarTermino(sig, e)
    })
    .finally(() => { controles.delete(sig.id); avanzar() })
}

export const subidas = {
  agregar(archivos, { grupoId, grupoNombre, padre, padreNombre, api }) {
    if (!archivos.length) return
    if (!lista.some(enCurso)) lote += 1
    lista = [...lista, ...archivos.map((f) => ({
      id: nuevoId(), lote, grupoId, grupoNombre, padre, padreNombre, api, archivo: f, nombre: f.name, tam: f.size, estado: 'espera', progreso: 0, error: null,
    }))]
    emitir()
    avanzar()
  },
  cancelar(id) {
    const x = lista.find((y) => y.id === id)
    if (!x) return
    if (x.estado === 'subiendo') { const c = controles.get(id); if (c) c.abort() } else if (x.estado === 'espera') cambiar(id, { estado: 'cancelado' })
  },
  reintentar(id) {
    if (!lista.some((x) => x.id === id)) return
    if (!lista.some(enCurso)) lote += 1
    cambiar(id, { estado: 'espera', progreso: 0, error: null, lote })
    avanzar()
  },
  quitar(id) { lista = lista.filter((x) => x.id !== id); emitir() },
  limpiarTerminadas() { lista = lista.filter(enCurso); emitir() },
  // Al cerrar sesión: nada de la persona anterior debe quedar subiendo (ni verse) para la siguiente.
  cancelarTodo() { controles.forEach((c) => c.abort()); lista = []; emitir() },
  hayPendientes: () => lista.some(enCurso),
  // Avisa cuando termina (bien o mal) cada archivo: (item, error). Devuelve la función para dejar de escuchar.
  alTerminar(fn) { alTerminarOyentes.add(fn); return () => alTerminarOyentes.delete(fn) },
}

const suscribir = (f) => { oyentes.add(f); return () => oyentes.delete(f) }
export const leerSubidas = () => lista
export const useSubidas = () => useSyncExternalStore(suscribir, leerSubidas)

// Números del lote actual para el indicador de arriba. `pct` es sobre el total de bytes, así un video grande pesa más que uno chico.
export function resumenSubidas(items) {
  const ultimo = items.reduce((m, x) => Math.max(m, x.lote), 0)
  const delLote = items.filter((x) => x.lote === ultimo && x.estado !== 'cancelado')
  const total = delLote.reduce((s, x) => s + x.tam, 0)
  const subido = delLote.reduce((s, x) => s + x.tam * (x.estado === 'listo' ? 1 : x.estado === 'error' ? 0 : x.progreso), 0)
  const actual = delLote.find((x) => x.estado === 'subiendo') || delLote.find((x) => x.estado === 'espera') || null
  return {
    cantidad: delLote.length,
    pendientes: delLote.filter(enCurso).length,
    hechas: delLote.filter((x) => x.estado === 'listo').length,
    errores: delLote.filter((x) => x.estado === 'error').length,
    pct: total ? subido / total : 0,
    actual,
    grupoId: (actual || delLote[0] || {}).grupoId || null,
  }
}
