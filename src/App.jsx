import { useEffect, useState } from 'react'
import { leerSesion } from './api.js'
import Login from './pages/Login.jsx'
import Bienvenida from './pages/Bienvenida.jsx'
import Inicio from './pages/Inicio.jsx'
import TiktokSandbox from './components/TiktokSandbox.jsx'

// Solo existe al correr `npm run dev`; en la versión compilada (Railway) MODE es 'production' y se elimina.
const USUARIO_DEMO = { id: 'demo', email: 'demo@dedika.local', nombre: 'Usuario Demo', foto: null, rol: 'admin', demo: true }
const CLAVE_VISTO = 'dk_bienvenida_vista'

// /publicador = la misma app en modo demo: todo vive en memoria, no pide sesión y NO puede llamar a la API real.
const ES_PUBLICADOR = /^\/publicador(\/|$)/.test(window.location.pathname)
// Únicas lecturas reales que /publicador deja pasar (pantalla Publicar): grupos, cuentas de Facebook/YouTube y listar carpetas del Drive.
const LECTURAS_REALES = [/^\/api\/grupos$/, /^\/api\/(facebook|youtube)\/cuentas$/, /^\/api\/drive\/cuentas\/[^/]+\/carpeta$/]

if (ES_PUBLICADOR) {
  // Candado duro: aunque la persona tenga su sesión real abierta en este navegador, cualquier llamada a /api/* se rechaza
  // antes de salir. Así nada real se crea, se publica ni se borra desde esta ruta, pase lo que pase en las pantallas.
  const fetchOriginal = window.fetch.bind(window)
  window.fetch = (entrada, opciones) => {
    try {
      const url = new URL(typeof entrada === 'string' ? entrada : entrada.url, window.location.origin)
      const metodo = String(opciones?.method || (typeof entrada === 'object' && entrada.method) || 'GET').toUpperCase()
      // Lecturas permitidas (solo GET): grupos y cuentas de la persona. El servidor igual exige su sesión real; sin ella responde 401.
      const lecturaPermitida = metodo === 'GET' && LECTURAS_REALES.some((r) => r.test(url.pathname))
      if (url.origin === window.location.origin && url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/tiktok/oauth/') && !lecturaPermitida) {
        return Promise.reject(new Error('Modo demo: esta página no se conecta al servidor real.'))
      }
    } catch { /* URL rara: se deja pasar solo si no es de /api */ }
    return fetchOriginal(entrada, opciones)
  }
  // Es una página de demostración: que los buscadores no la indexen.
  const meta = document.createElement('meta')
  meta.name = 'robots'
  meta.content = 'noindex'
  document.head.appendChild(meta)
}

function leerVisto() {
  try { return sessionStorage.getItem(CLAVE_VISTO) === '1' } catch { return false }
}
function guardarVisto(valor) {
  try { valor ? sessionStorage.setItem(CLAVE_VISTO, '1') : sessionStorage.removeItem(CLAVE_VISTO) } catch { /* sin almacenamiento */ }
}

function AvisoDemo() {
  return (
    <div role="status" className="pointer-events-none fixed bottom-3 left-3 z-50 max-w-[calc(100vw-1.5rem)] rounded-full bg-black/85 px-4 py-2 text-xs font-medium text-white shadow-lg">
      Modo demo · nada se publica ni se borra de verdad
    </div>
  )
}

function Publicador() {
  // Sin sesión ni servidor: los datos de ejemplo viven en memoria y se pierden al recargar.
  return (
    <>
      <Inicio usuario={USUARIO_DEMO} onSalir={() => { window.location.href = '/' }} />
      <AvisoDemo />
      <TiktokSandbox />
    </>
  )
}

// Orden: 1) Iniciar sesión  2) Bienvenida (botón Siguiente)  3) Inicio.
function AppReal() {
  // undefined = comprobando sesión, null = sin sesión, objeto = usuario dentro
  const [usuario, setUsuario] = useState(undefined)
  const [visto, setVisto] = useState(leerVisto)

  useEffect(() => {
    leerSesion().then(setUsuario).catch(() => setUsuario(null))
  }, [])

  function siguiente() { guardarVisto(true); setVisto(true) }
  function salir() { guardarVisto(false); setVisto(false); setUsuario(null) }

  if (usuario === undefined) return <div className="min-h-screen" />
  if (!usuario) return <Login onDemo={import.meta.env.MODE === 'development' ? () => setUsuario(USUARIO_DEMO) : null} />
  if (!visto) return <Bienvenida onSiguiente={siguiente} />
  return <Inicio usuario={usuario} onSalir={salir} />
}

export default function App() {
  return ES_PUBLICADOR ? <Publicador /> : <AppReal />
}
