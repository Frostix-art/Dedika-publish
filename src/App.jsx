import { useEffect, useState } from 'react'
import { leerSesion, leerAjustes, marcarBienvenida } from './api.js'
import Login from './pages/Login.jsx'
import Bienvenida from './pages/Bienvenida.jsx'
import Inicio from './pages/Inicio.jsx'
import { ES_PUBLICADOR, RUTA_PUBLICADOR } from './modoPublicador.js'
import PieLegal from './PieLegal.jsx'
import Presentacion from './pages/Presentacion.jsx'

// /inicio = página pública de presentación (sin sesión, sin API). La piden los formularios de revisión de TikTok / Meta.
// Tambien es la raiz "/" (TikTok tiene fija esa URL). Si la raiz es el publicador (RAIZ_ES_PUBLICADOR), manda el publicador.
const ES_PRESENTACION = !ES_PUBLICADOR && /^\/(inicio\/?)?$/.test(window.location.pathname)

// Usuario de la demo (/publicador y `npm run dev`): no existe en el servidor, solo vive en memoria.
const USUARIO_DEMO = { id: 'demo', email: 'demo@dedika.local', nombre: 'Usuario Demo', foto: null, rol: 'admin', demo: true }

// /publicador = la misma app en modo demo: todo vive en memoria, no pide sesión y NO puede llamar a la API real.
// (ES_PUBLICADOR sale de modoPublicador.js: normalmente /publicador; "/" mientras el servidor tenga RAIZ_ES_PUBLICADOR.)
if (ES_PUBLICADOR) {
  // Candado duro: aunque la persona tenga su sesión real abierta en este navegador, cualquier llamada a /api/* se rechaza
  // antes de salir. Así nada real se crea, se publica ni se borra desde esta ruta, pase lo que pase en las pantallas.
  const fetchOriginal = window.fetch.bind(window)
  window.fetch = (entrada, opciones) => {
    try {
      const url = new URL(typeof entrada === 'string' ? entrada : entrada.url, window.location.origin)
      const metodo = String(opciones?.method || (typeof entrada === 'object' && entrada.method) || 'GET').toUpperCase()
      if (url.origin === window.location.origin && url.pathname.startsWith('/api/') && !url.pathname.startsWith('/api/tiktok/oauth/')) {
        // Las keys de TikTok (BulkPublish) se quedan fuera: aquí TikTok entra con el login oficial, así que siempre se ve sin cuentas.
        if (metodo === 'GET' && url.pathname === '/api/tiktok/cuentas') {
          return Promise.resolve(new Response(JSON.stringify({ cuentas: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
        }
        // Solo lecturas. Cualquier escritura (y los /conectar, que guardan una cuenta) se rechaza antes de salir.
        if (metodo !== 'GET' || url.pathname.includes('/conectar')) {
          return Promise.reject(new Error('Modo demo: esta página no guarda nada.'))
        }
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

const CLAVE_PUB = 'dk_publicador_entrado'
// /publicador pide Google en cada pestaña nueva: aunque haya sesión en el navegador, se ignora hasta volver del login (?entrado=1).
// La marca vive en sessionStorage (se borra al cerrar la pestaña) y NO toca la sesión de la app principal.
function leerEntrada() {
  try {
    if (new URLSearchParams(window.location.search).get('entrado') === '1') {
      sessionStorage.setItem(CLAVE_PUB, '1')
      window.history.replaceState({}, '', RUTA_PUBLICADOR)
    }
    return sessionStorage.getItem(CLAVE_PUB) === '1'
  } catch { return false }
}
function borrarEntrada() { try { sessionStorage.removeItem(CLAVE_PUB) } catch { /* sin almacenamiento */ } }

function Publicador() {
  // Siempre empieza en el login de Google; al entrar, cae en la home de /publicador (solo lectura, candado de arriba).
  const [usuario, setUsuario] = useState(undefined)
  const [entrado, setEntrado] = useState(leerEntrada)
  useEffect(() => { leerSesion().then(setUsuario).catch(() => setUsuario(null)) }, [])
  if (usuario === undefined) return <div className="min-h-screen" />
  if (!usuario || !entrado) {
    return (
      <>
        {/* La demo de /publicador está abierta también en producción: es segura porque todo vive en memoria y el candado de arriba bloquea /api. */}
        <Login destino="publicador" onDemo={() => { setUsuario(USUARIO_DEMO); setEntrado(true) }} />
        <PieLegal />
      </>
    )
  }
  return (
    <>
      <Inicio usuario={usuario} onSalir={() => { borrarEntrada(); window.location.href = RUTA_PUBLICADOR }} />
      <PieLegal />
    </>
  )
}

// Orden: 1) Iniciar sesión  2) Bienvenida (botón Siguiente)  3) Inicio.
function AppReal() {
  // undefined = comprobando sesión, null = sin sesión, objeto = usuario dentro
  const [usuario, setUsuario] = useState(undefined)
  // La bienvenida sale una sola vez por cuenta (se guarda en el servidor). undefined = todavía comprobando.
  const [visto, setVisto] = useState(undefined)

  useEffect(() => {
    leerSesion().then(setUsuario).catch(() => setUsuario(null))
  }, [])

  useEffect(() => {
    if (!usuario) { setVisto(undefined); return }
    // La cuenta de prueba (correo y contraseña) no tiene ajustes en el servidor: siempre ve la bienvenida y luego la demo.
    if (usuario.demo) { setVisto(false); return }
    // Si no se puede consultar (por ejemplo, el usuario demo local), se muestra la bienvenida como siempre.
    leerAjustes().then((a) => setVisto(!!a.bienvenida_vista)).catch(() => setVisto(false))
  }, [usuario])

  function siguiente() {
    setVisto(true)
    if (!usuario?.demo) marcarBienvenida().catch(() => { /* si falla, volverá a salir una vez más */ })
  }
  // Al cerrar sesión se vuelve a la presentación pública (/), no al login.
  function salir() { window.location.assign('/') }

  if (usuario === undefined) return <div className="min-h-screen" />
  if (!usuario) return <Login onDemo={import.meta.env.MODE === 'development' ? () => setUsuario(USUARIO_DEMO) : null} />
  if (visto === undefined) return <div className="min-h-screen" />
  if (!visto) return <Bienvenida onSiguiente={siguiente} />
  return <Inicio usuario={usuario} onSalir={salir} />
}

export default function App() {
  if (ES_PRESENTACION) return <Presentacion />
  return ES_PUBLICADOR ? <Publicador /> : <AppReal />
}
