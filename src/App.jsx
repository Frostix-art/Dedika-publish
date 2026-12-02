import { useEffect, useState } from 'react'
import { leerSesion, leerAjustes, marcarBienvenida } from './api.js'
import Login from './pages/Login.jsx'
import Bienvenida from './pages/Bienvenida.jsx'
import Inicio from './pages/Inicio.jsx'
import Presentacion from './pages/Presentacion.jsx'

// / y /inicio = página pública de presentación (sin sesión, sin API). La piden los formularios de revisión de TikTok / Meta
// (TikTok tiene fija la raíz). La app real vive en /cuenta.
const ES_PRESENTACION = /^\/(inicio\/?)?$/.test(window.location.pathname)

// Usuario de la demo local (`npm run dev`): no existe en el servidor, solo vive en memoria.
const USUARIO_DEMO = { id: 'demo', email: 'demo@dedika.local', nombre: 'Usuario Demo', foto: null, rol: 'admin', demo: true }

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
  return ES_PRESENTACION ? <Presentacion /> : <AppReal />
}
