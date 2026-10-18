import { useState } from 'react'
import { Check } from 'lucide-react'
import { REDES_DE_GRUPO, DRIVE, Engrane } from './Iconos.jsx'

function Ranura({ red, onPulsar, conectado = false }) {
  const { Icono, nombre } = red
  return (
    <li className="flex w-28 flex-col items-center">
      <button type="button" onClick={() => onPulsar(red)} aria-label={conectado ? `Abrir ${nombre}` : `Conectar ${nombre}`}
        className={`flex h-24 w-24 items-center justify-center rounded-full border border-soft bg-[#f1f1f1] text-4xl font-extralight leading-none transition hover:border-black hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black ${conectado ? 'text-ok' : ''}`}>
        {conectado ? <Check size={36} strokeWidth={1.6} aria-hidden="true" /> : '+'}
      </button>
      <span className="mt-4"><Icono size={26} /></span>
      <span className="mt-2 text-sm">{nombre}</span>
    </li>
  )
}

// Un grupo solo, ampliado y centrado (como se veía antes). El botón de configuración va al final de los círculos.
export default function GrupoAmpliado({ grupo, onConfig, onNuevo, driveConectado = false, onDrive, facebookConectado = false, onFacebook, instagramConectado = false, youtubeConectado = false, onYoutube, tiktokConectado = false, onTiktok }) {
  const [aviso, setAviso] = useState(null)
  const redes = REDES_DE_GRUPO.filter((r) => grupo.redes.includes(r.id))
  const alPulsar = (red) => {
    if (red.id === 'youtube' && onYoutube) return onYoutube() // YouTube: pantalla de YouTube
    if (red.id === 'tiktok' && onTiktok) return onTiktok() // TikTok: pantalla de TikTok
    if ((red.id === 'facebook' || red.id === 'instagram') && onFacebook) return onFacebook() // Facebook y su Instagram: pantalla de Facebook
    return setAviso(`Conectar ${red.nombre} es el siguiente paso que vamos a construir.`)
  }
  const alPulsarDrive = () => (onDrive ? onDrive() : alPulsar(DRIVE)) // Drive: conecta o abre su carpeta en la pantalla Drive

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-center px-6 py-12 text-center sm:py-16">
      <h1 className="break-words text-4xl font-medium tracking-tight sm:text-5xl">{grupo.nombre}</h1>
      <p className="mt-3 text-base text-muted">Cuentas conectadas</p>

      <ul className="mt-14 flex flex-wrap justify-center gap-x-6 gap-y-10">
        {redes.map((r) => <Ranura key={r.id} red={r} onPulsar={alPulsar} conectado={(r.id === 'facebook' && facebookConectado) || (r.id === 'instagram' && instagramConectado) || (r.id === 'youtube' && youtubeConectado) || (r.id === 'tiktok' && tiktokConectado)} />)}
      </ul>
      <ul className="mt-10 flex justify-center">
        <Ranura red={DRIVE} onPulsar={alPulsarDrive} conectado={driveConectado} />
      </ul>

      <div className="mt-12 flex flex-wrap items-center justify-center gap-4">
        <button type="button" onClick={onConfig}
          className="inline-flex h-10 items-center gap-2 border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
          <Engrane size={16} /> Configuración del grupo
        </button>
        {onNuevo && (
          <button type="button" onClick={onNuevo}
            className="h-10 bg-black px-4 text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
            + Nuevo grupo
          </button>
        )}
      </div>
      <p role="status" className="mt-8 min-h-5 max-w-sm text-xs leading-relaxed text-muted">{aviso}</p>
    </div>
  )
}
