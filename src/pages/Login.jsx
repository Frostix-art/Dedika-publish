import { useEffect, useState } from 'react'
import logoDedika from '../assets/logo-dedika.png'
import { IR_A_GOOGLE, entrarDemo, leerConfig } from '../api.js'

const ERRORES = {
  google_no_configurado: 'Falta terminar de configurar el inicio con Google.',
  cancelado: 'Cancelaste el inicio de sesión. Puedes intentarlo de nuevo cuando quieras.',
  estado_invalido: 'El intento de inicio venció o no era válido. Vuelve a intentarlo.',
  google_fallo: 'Google no pudo confirmar tu cuenta. Vuelve a intentarlo.',
  correo_no_verificado: 'El correo de esa cuenta de Google no está verificado.',
  registro_cerrado: 'Por ahora no se están aceptando cuentas nuevas. Solicita acceso al equipo de Dedika Studio.',
  sin_acceso: 'Esta cuenta todavía no tiene acceso a la plataforma. Solicítalo al equipo de Dedika Studio.',
  bloqueado: 'Esta cuenta está bloqueada. Contacta al soporte de Dedika Studio.',
  cuenta_duplicada: 'Ese correo ya está asociado a otra cuenta de Google.',
}

function LogoGoogle() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}

export default function Login({ onDemo, destino = null }) {
  const [config, setConfig] = useState(null)
  const [error, setError] = useState(null)
  const [sinAcceso, setSinAcceso] = useState(null)
  // Cuenta de prueba (correo y contraseña) para quien revisa la app: solo si el servidor la tiene activada.
  const [correo, setCorreo] = useState('')
  const [clave, setClave] = useState('')
  const [verClave, setVerClave] = useState(false)
  const [enviando, setEnviando] = useState(false)

  async function alEntrarConCorreo(e) {
    e.preventDefault()
    setError(null)
    setSinAcceso(null)
    setEnviando(true)
    try {
      await entrarDemo(correo, clave)
      window.location.reload()      // la sesión de prueba ya quedó en la cookie: la app la lee al cargar
    } catch (err) {
      setError(err.status === 401 ? 'Correo o contraseña incorrectos.'
        : err.status === 429 ? 'Demasiados intentos. Vuelve a probar en unos minutos.'
        : (err.message || 'No se pudo iniciar sesión.'))
      setEnviando(false)
    }
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const codigo = params.get('error')
    if (codigo) {
      setError(ERRORES[codigo] || 'No se pudo iniciar sesión.')
      if (codigo === 'sin_acceso') setSinAcceso(params.get('correo') || '')
      window.history.replaceState({}, '', window.location.pathname)
    }
    leerConfig().then(setConfig).catch(() => setConfig({ google_listo: true, faltan: [], apiCaida: true }))
  }, [])

  const sinConfigurar = config && !config.google_listo

  function alPulsarGoogle(e) {
    // Cada entrada nueva empieza en Inicio: se olvida la vista recordada de esta pestaña (solo F5 la conserva).
    try { Object.keys(window.sessionStorage).filter((k) => k.startsWith('dk_vista:')).forEach((k) => window.sessionStorage.removeItem(k)) } catch { /* sin almacenamiento */ }
    if (config?.apiCaida) {
      e.preventDefault()
      setError(onDemo
        ? (destino === 'publicador'
          ? 'No se pudo conectar con el servidor. Puedes usar "Entrar en modo prueba" para ver las pantallas sin registro.'
          : 'El servidor (API) no está corriendo en local, así que Google no puede responder. Usa "Entrar en modo prueba" para seguir viendo las pantallas.')
        : 'No se pudo conectar con el servidor. Inténtalo de nuevo en un momento.')
    }
  }

  return (
    <div className="flex min-h-screen flex-col px-4 py-4 sm:px-6">
      <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-soft">
        <header className="flex h-14 items-center border-b border-line px-6 sm:px-14">
          <img src={logoDedika} alt="Dedika Studio" className="h-9 w-auto sm:h-10" />
        </header>

        <main className="flex flex-1 flex-col items-center px-6 pt-20 sm:pt-28">
          <h1 className="text-center text-4xl font-medium tracking-tight sm:text-5xl">Iniciar sesión</h1>
          <p className="mt-6 text-center text-sm">Entra con tu cuenta de Google</p>

          <div className="mt-12 w-full max-w-[300px]">
            {error && (
              <div role="alert" className="mb-5 border border-rec px-3.5 py-3 text-xs leading-relaxed text-rec">
                <p>{error}</p>
                {sinAcceso !== null && (
                  <>
                    {sinAcceso && <p className="mt-2">Correo que intentó entrar: <span className="font-mono break-all">{sinAcceso}</span></p>}
                    {config?.contacto_acceso && <p className="mt-2">Para pedir acceso: {config.contacto_acceso}</p>}
                  </>
                )}
              </div>
            )}

            <a href={destino ? `${IR_A_GOOGLE}?volver=${encodeURIComponent(destino)}` : IR_A_GOOGLE} aria-disabled={sinConfigurar} onClick={alPulsarGoogle}
              className={`flex h-12 w-full items-center justify-center gap-3 bg-black text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black ${sinConfigurar ? 'pointer-events-none opacity-40' : ''}`}>
              <span className="flex h-6 w-6 items-center justify-center bg-white"><LogoGoogle /></span>
              Continuar con Google
            </a>

            <p className="mt-5 text-center text-xs leading-relaxed text-muted">
              Conecta tus propias cuentas y publica tu propio contenido.
            </p>

            {config?.demo_login && destino !== 'publicador' && (
              <form onSubmit={alEntrarConCorreo} className="mt-10 border-t border-soft pt-8">
                <p className="etiqueta text-center text-muted">Cuenta de prueba</p>
                <p className="mt-3 text-center text-xs leading-relaxed text-muted">
                  Para quien revisa la app: entra con correo y contraseña, sin Google. Empieza vacía, sin datos de ejemplo.
                </p>
                <label className="mt-5 block text-xs font-medium" htmlFor="demo-correo">Correo</label>
                <input id="demo-correo" type="email" autoComplete="username" required value={correo} onChange={(e) => setCorreo(e.target.value)}
                  className="mt-1.5 h-11 w-full border border-black bg-transparent px-3 text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black" />
                <label className="mt-4 block text-xs font-medium" htmlFor="demo-clave">Contraseña</label>
                <div className="relative mt-1.5">
                  <input id="demo-clave" type={verClave ? 'text' : 'password'} autoComplete="current-password" required value={clave} onChange={(e) => setClave(e.target.value)}
                    className="h-11 w-full border border-black bg-transparent pl-3 pr-11 text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black" />
                  <button type="button" onClick={() => setVerClave((v) => !v)}
                    aria-label={verClave ? 'Ocultar contraseña' : 'Mostrar contraseña'} aria-pressed={verClave}
                    className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-muted hover:text-black focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-black">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
                      <circle cx="12" cy="12" r="3" />
                      {verClave && <path d="M3 3l18 18" />}
                    </svg>
                  </button>
                </div>
                <button type="submit" disabled={enviando}
                  className="mt-5 h-11 w-full border border-black text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black disabled:opacity-50">
                  {enviando ? 'Entrando…' : 'Entrar con correo'}
                </button>
              </form>
            )}

            {onDemo && (
              <button type="button" onClick={onDemo}
                className="mt-8 h-11 w-full border border-dashed border-black text-xs font-semibold transition hover:bg-black hover:text-white">
                {destino === 'publicador' ? 'Entrar en modo prueba (sin registro)' : 'Entrar en modo prueba (solo en local)'}
              </button>
            )}
            {onDemo && destino === 'publicador' && (
              <p className="mt-3 text-center text-xs leading-relaxed text-muted">
                Prueba sin datos de ejemplo: no conecta cuentas reales.
              </p>
            )}

            {sinConfigurar && (
              <div className="mt-8 border border-warn px-3.5 py-3 text-xs leading-relaxed text-warn">
                <p className="etiqueta mb-2 font-medium">Falta configurar en Railway</p>
                <p>Variables sin valor: <span className="font-mono">{config.faltan.join(', ')}</span></p>
                <p className="mt-2">Dirección de redirección autorizada en Google Cloud:</p>
                <p className="mt-1 break-all font-mono text-[11px] text-black">{config.redirect_uri}</p>
              </div>
            )}
          </div>
        </main>

        <footer className="px-6 pb-8 text-center text-[11px] text-muted">
          Solo pedimos tu nombre, correo y foto de perfil. Nunca publicamos nada sin que tú lo programes.
        </footer>
      </div>
    </div>
  )
}
