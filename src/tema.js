// Tema de toda la app: claro u oscuro. Se aplica con la clase "oscuro" en <html> (ver oscuro.css).
// Se guarda en este navegador (para pintar rapido, sin parpadeo) y en el servidor por usuario (para que lo siga a cualquier equipo).
const CLAVE = 'dk_tema'

export function leerTema() {
  try { return localStorage.getItem(CLAVE) === 'oscuro' ? 'oscuro' : 'claro' } catch { return 'claro' }
}

export function aplicarTema(tema) {
  const t = tema === 'oscuro' ? 'oscuro' : 'claro'
  document.documentElement.classList.toggle('oscuro', t === 'oscuro')
  document.documentElement.style.colorScheme = t === 'oscuro' ? 'dark' : 'light'
  try { localStorage.setItem(CLAVE, t) } catch { /* sin almacenamiento */ }
  return t
}

// Antes de pintar: evita el destello blanco al recargar en modo oscuro.
aplicarTema(leerTema())
