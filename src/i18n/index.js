// Segundo idioma de la página (inglés). El texto de la app está escrito en español; con el idioma en inglés
// se traduce al vuelo con un diccionario (textos fijos) y patrones (textos con nombres o números).
// Cambiar de idioma guarda la elección y recarga la página, así fechas y números también cambian de formato.
import { EN_1 } from './en_1.js'
import { EN_2 } from './en_2.js'
import { EN_3 } from './en_3.js'
import { EN_4 } from './en_4.js'
import { EN_5, PATRONES_5 } from './en_5.js'
import { PATRONES, DIAS_RELATIVOS } from './patrones.js'
const TODOS_PATRONES = [...PATRONES, ...PATRONES_5]

const CLAVE = 'dedika_idioma'

function elegirIdioma() {
  try {
    const guardado = localStorage.getItem(CLAVE)
    if (guardado === 'es' || guardado === 'en') return guardado
  } catch { /* sin almacenamiento: se usa el idioma del navegador */ }
  const nav = (typeof navigator !== 'undefined' && navigator.language) || 'es'
  return nav.toLowerCase().startsWith('es') ? 'es' : 'en'
}

export const idioma = elegirIdioma()
export const LOCALE = idioma === 'en' ? 'en-US' : 'es-MX'

export function cambiarIdioma(nuevo) {
  try { localStorage.setItem(CLAVE, nuevo) } catch { /* nada */ }
  location.reload()
}

const norm = (s) => s.replace(/\s+/g, ' ').trim()
const DICC = new Map()
for (const lista of [EN_1, EN_2, EN_3, EN_4, EN_5]) for (const [es, en] of lista) DICC.set(norm(es), en)

function ampm(s) { return s.replace(/\ba\.?\s?m\.?/gi, 'AM').replace(/\bp\.?\s?m\.?/gi, 'PM') }

export function traducir(texto) {
  if (idioma === 'es' || typeof texto !== 'string' || !texto.trim()) return texto
  const ini = texto.match(/^\s*/)[0]
  const fin = texto.match(/\s*$/)[0]
  const nucleo = norm(texto)
  const directo = DICC.get(nucleo)
  if (directo !== undefined) return ini + directo + fin
  for (const [re, en] of TODOS_PATRONES) {
    const m = nucleo.match(re)
    if (!m) continue
    if (en === null) return ini + DIAS_RELATIVOS[m[1]] + ampm(m[2] || '') + fin
    return ini + nucleo.replace(re, en) + fin
  }
  return texto
}

const ATRIBUTOS = ['placeholder', 'title', 'aria-label', 'alt']

function procesar(nodo) {
  if (nodo.nodeType === 3) {
    const v = nodo.nodeValue
    if (v && v.trim()) { const t = traducir(v); if (t !== v) nodo.nodeValue = t }
    return
  }
  if (nodo.nodeType !== 1 || nodo.tagName === 'SCRIPT' || nodo.tagName === 'STYLE') return
  for (const a of ATRIBUTOS) {
    if (nodo.hasAttribute(a)) { const v = nodo.getAttribute(a); const t = traducir(v); if (t !== v) nodo.setAttribute(a, t) }
  }
  nodo.childNodes.forEach(procesar)
}

export function iniciarTraduccion() {
  if (idioma === 'es' || typeof document === 'undefined') return
  document.documentElement.lang = 'en'
  document.title = traducir(document.title)
  for (const f of ['confirm', 'alert']) { const orig = window[f]; window[f] = (m) => orig.call(window, traducir(String(m))) }
  const aplicar = () => {
    procesar(document.body)
    new MutationObserver((muts) => {
      for (const m of muts) {
        if (m.type === 'childList') m.addedNodes.forEach(procesar)
        else procesar(m.target)
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATRIBUTOS })
  }
  if (document.body) aplicar(); else document.addEventListener('DOMContentLoaded', aplicar)
}
