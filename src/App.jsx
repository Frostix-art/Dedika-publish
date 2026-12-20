import { useEffect, useState } from 'react'
import { leerSesion, leerAjustes, marcarBienvenida } from './api.js'
import Login from './pages/Login.jsx'
import Bienvenida from './pages/Bienvenida.jsx'
import Inicio from './pages/Inicio.jsx'
import Presentacion from './pages/Presentacion.jsx'
import Productos from './pages/Productos.jsx'
import { fijarDemo, leerDemo } from './demoDb.js'

// / y /inicio = página pública de presentación (sin sesión, sin API). La piden los formularios de revisión de TikTok / Meta
// (TikTok tiene fija la raíz). La app real vive en /cuenta.
const ES_PRESENTACION = /^\/(inicio\/?)?$/.test(window.location.pathname)
// /productos = página pública con lo que hace cada parte de Dedika (sin sesión, sin API). Se llega desde el pie de «/».
const ES_PRODUCTOS = /^\/productos\/?$/.test(window.location.pathname)

// Usuario de la prueba local (`npm run dev`): no existe en el servidor. Empieza vacío; su estado se guarda en la base local (demoDb.js).
const USUARIO_DEMO = { id: 'demo', email: 'prueba@dedika.local', nombre: 'Usuario de prueba', foto: null, rol: 'admin', demo: true }
const EN_DESARROLLO = import.meta.env.MODE === 'development'

// Orden: 1) Iniciar sesión  2) Bienvenida (botón Siguiente)  3) Inicio.
function AppReal() {
  // undefined = comprobando sesión, null = sin sesión, objeto = usuario dentro
  const [usuario, setUsuario] = useState(undefined)
  // La bienvenida sale una sola vez por cuenta (se guarda en el servidor). undefined = todavía comprobando.
  const [visto, setVisto] = useState(undefined)

  useEffect(() => {
    // Sin servidor en local, si ya se había entrado en modo prueba se vuelve a entrar solo (no se pide entrar en cada recarga).
    // Con el servidor local encendido /api/auth/me responde 200 con usuario null (no falla): también ahí se recupera la sesión de prueba.
    const volverAPrueba = () => (EN_DESARROLLO && leerDemo('sesion', false) ? USUARIO_DEMO : null)
    leerSesion().then((u) => setUsuario(u || volverAPrueba())).catch(() => setUsuario(volverAPrueba()))
  }, [])

  function entrarPrueba() { fijarDemo('sesion', true); setUsuario(USUARIO_DEMO) }

  useEffect(() => {
    if (!usuario) { setVisto(undefined); return }
    // La cuenta de prueba (correo y contraseña) no tiene ajustes en el servidor: ve la bienvenida y luego la prueba.
    // En local la bienvenida solo sale una vez (queda guardada en la base local); en producción leerDemo siempre da falso.
    if (usuario.demo) { setVisto(leerDemo('bienvenida', false)); return }
    // Si no se puede consultar (por ejemplo, el usuario de prueba local), se muestra la bienvenida como siempre.
    leerAjustes().then((a) => setVisto(!!a.bienvenida_vista)).catch(() => setVisto(false))
  }, [usuario])

  function siguiente() {
    setVisto(true)
    if (usuario?.demo) fijarDemo('bienvenida', true)
    else marcarBienvenida().catch(() => { /* si falla, volverá a salir una vez más */ })
  }
  // Al cerrar sesión se vuelve a la presentación pública (/), no al login. Si era la prueba local, se olvida la sesión.
  function salir() { fijarDemo('sesion', false); window.location.assign('/') }

  if (usuario === undefined) return <div className="min-h-screen" />
  if (!usuario) return <Login onDemo={EN_DESARROLLO ? entrarPrueba : null} />
  if (visto === undefined) return <div className="min-h-screen" />
  if (!visto) return <Bienvenida onSiguiente={siguiente} />
  return <Inicio usuario={usuario} onSalir={salir} />
}

export default function App() {
  if (ES_PRODUCTOS) return <Productos />
  return ES_PRESENTACION ? <Presentacion /> : <AppReal />
}
