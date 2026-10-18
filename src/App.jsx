import { useEffect, useState } from 'react'
import { leerSesion } from './api.js'
import Login from './pages/Login.jsx'
import Bienvenida from './pages/Bienvenida.jsx'
import Inicio from './pages/Inicio.jsx'

// Solo existe al correr `npm run dev`; en la versión compilada (Railway) MODE es 'production' y se elimina.
const USUARIO_DEMO = { id: 'demo', email: 'demo@dedika.local', nombre: 'Usuario Demo', foto: null, rol: 'admin', demo: true }
const CLAVE_VISTO = 'dk_bienvenida_vista'

function leerVisto() {
  try { return sessionStorage.getItem(CLAVE_VISTO) === '1' } catch { return false }
}
function guardarVisto(valor) {
  try { valor ? sessionStorage.setItem(CLAVE_VISTO, '1') : sessionStorage.removeItem(CLAVE_VISTO) } catch { /* sin almacenamiento */ }
}

// Orden: 1) Iniciar sesión  2) Bienvenida (botón Siguiente)  3) Inicio.
export default function App() {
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
