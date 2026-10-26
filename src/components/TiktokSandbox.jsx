import { useEffect, useRef, useState } from 'react'

// Solo para /publicador: login oficial de TikTok (Login Kit) y subida como borrador (Content Posting API), en Sandbox.
// Habla con /api/tiktok/oauth/*, las únicas rutas que el candado de /publicador deja pasar.
const AVISOS = {
  ok: 'Cuenta de TikTok conectada.',
  cancelado: 'Cancelaste la conexión con TikTok.',
  no_configurado: 'Falta configurar las credenciales Sandbox en el servidor.',
  estado_invalido: 'La conexión caducó. Vuelve a intentarlo.',
  faltan_permisos: 'TikTok no concedió el permiso de subir videos.',
  tiktok_fallo: 'TikTok no completó la conexión. Inténtalo de nuevo.',
}

export default function TiktokSandbox() {
  const [abierto, setAbierto] = useState(false)
  const [info, setInfo] = useState(null)
  const [aviso, setAviso] = useState('')
  const [subiendo, setSubiendo] = useState(false)
  const archivo = useRef(null)

  async function cargar() {
    try { setInfo(await (await fetch('/api/tiktok/oauth/estado')).json()) } catch { setInfo(null) }
  }

  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get('tiktok')
    if (p) {
      setAbierto(true)
      setAviso(AVISOS[p] || '')
      window.history.replaceState(null, '', window.location.pathname)
    }
    cargar()
  }, [])

  async function subir() {
    const f = archivo.current?.files?.[0]
    if (!f) { setAviso('Elige un video primero.'); return }
    setSubiendo(true); setAviso('Subiendo a TikTok…')
    try {
      const datos = new FormData()
      datos.append('video', f)
      const r = await fetch('/api/tiktok/oauth/subir', { method: 'POST', body: datos })
      const j = await r.json().catch(() => ({}))
      setAviso(r.ok ? j.mensaje : (j.error || 'No se pudo subir el video.'))
    } catch { setAviso('No se pudo subir el video.') }
    setSubiendo(false)
  }

  async function desconectar() {
    await fetch('/api/tiktok/oauth/desconectar', { method: 'POST' }).catch(() => {})
    setAviso('Cuenta desconectada.')
    cargar()
  }

  return (
    <div className="fixed bottom-1.5 right-3 z-50 max-w-[calc(100vw-1.5rem)] text-sm">
      {!abierto ? (
        <button onClick={() => setAbierto(true)} className="rounded-md px-2 py-1 text-[10px] text-slate opacity-50 transition hover:opacity-100">
          TikTok oficial (Sandbox)
        </button>
      ) : (
        <div className="w-80 rounded-2xl bg-white p-4 text-black shadow-2xl ring-1 ring-black/10">
          <div className="mb-2 flex items-center justify-between">
            <strong>TikTok oficial · Sandbox</strong>
            <button onClick={() => setAbierto(false)} aria-label="Cerrar" className="px-2 text-lg leading-none">×</button>
          </div>
          <p className="mb-3 text-xs text-black/60">Conecta una cuenta de prueba y sube un video como borrador. Nada se publica.</p>
          {info && !info.configurado && <p className="mb-2 text-xs text-red-600">Faltan las credenciales Sandbox en el servidor.</p>}
          {info?.conectado ? (
            <>
              <p className="mb-2">Conectado como <strong>{info.nombre}</strong></p>
              <input ref={archivo} type="file" accept="video/mp4,video/quicktime,video/webm" className="mb-2 w-full text-xs" />
              <div className="flex gap-2">
                <button onClick={subir} disabled={subiendo} className="rounded-lg bg-black px-3 py-2 text-xs font-medium text-white disabled:opacity-50">Subir como borrador</button>
                <button onClick={desconectar} className="rounded-lg px-3 py-2 text-xs ring-1 ring-black/20">Desconectar</button>
              </div>
            </>
          ) : (
            <a href="/api/tiktok/oauth/iniciar" className="inline-block rounded-lg bg-black px-3 py-2 text-xs font-medium text-white">Conectar con TikTok</a>
          )}
          {aviso && <p role="status" className="mt-3 text-xs">{aviso}</p>}
        </div>
      )}
    </div>
  )
}
