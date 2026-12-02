import { useEffect, useRef, useState } from 'react'

// Base de datos del DEMO local (solo `npm run dev`): el servidor de desarrollo guarda el estado en SQLite (ver vite.config.js)
// y aquí se lee al arrancar y se guarda solo cuando algo cambia. En producción (Railway) todo esto queda apagado: ACTIVO es falso.
export const ACTIVO = import.meta.env.MODE === 'development'
let cache = {}                 // lo último que se sabe de la base (clave -> valor)
const fuentes = new Map()      // clave -> () => valor serializable en este momento
let ultimo = ''
let timer = null

export async function cargarDemo() {
  if (!ACTIVO) return
  try {
    const r = await fetch('/__demo/todo')
    if (r.ok) cache = await r.json()
  } catch { /* sin base: el demo sigue en memoria */ }
}

export const leerDemo = (clave, defecto) => (ACTIVO && clave in cache ? cache[clave] : defecto)

// Guarda un valor suelto al instante (sesión, bienvenida vista...). Con keepalive sobrevive aunque la página se cierre justo después.
export function fijarDemo(clave, valor) {
  if (!ACTIVO) return
  cache[clave] = valor
  fuentes.delete(clave)
  guardarSiCambio()
}

function guardarSiCambio() {
  const todo = { ...cache }
  for (const [clave, f] of fuentes) { try { todo[clave] = f() } catch { /* esa fuente no se guarda ahora */ } }
  const s = JSON.stringify(todo)
  if (s === ultimo) return
  ultimo = s
  cache = JSON.parse(s)
  fetch('/__demo/todo', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: s, keepalive: true }).catch(() => {})
}

// Registra de dónde sacar el valor de una clave. Un revisor cada segundo detecta cualquier cambio (también los hechos dentro de objetos).
export function registrarDemo(clave, serializar) {
  if (!ACTIVO) return
  fuentes.set(clave, serializar)
  if (!timer) {
    timer = window.setInterval(guardarSiCambio, 1000)
    window.addEventListener('pagehide', guardarSiCambio)
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') guardarSiCambio() })
  }
}

// Un Map que arranca con lo guardado. `limpiar` quita de cada valor lo que no debe quedar en disco (llaves, tokens).
export function mapaDemo(clave, limpiar = (v) => v) {
  const m = new Map(ACTIVO && Array.isArray(cache[clave]) ? cache[clave] : [])
  registrarDemo(clave, () => [...m.entries()].map(([k, v]) => [k, limpiar(v)]))
  return m
}

// useState que sobrevive a recargar en el demo. `activo` falso = useState normal (usuarios reales).
export function useDemoEstado(clave, inicial, activo = true) {
  const [valor, setValor] = useState(() => {
    const base = typeof inicial === 'function' ? inicial() : inicial
    return activo ? leerDemo(clave, base) : base
  })
  const ref = useRef(valor)
  ref.current = valor
  useEffect(() => { if (activo) registrarDemo(clave, () => ref.current) }, [clave, activo])
  return [valor, setValor]
}
