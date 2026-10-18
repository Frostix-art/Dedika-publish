import { useState } from 'react'
import { REDES_DE_GRUPO, DRIVE } from '../components/Iconos.jsx'
import FilaRedes from '../components/FilaRedes.jsx'
import GrupoAmpliado from '../components/GrupoAmpliado.jsx'
import ConfigGrupo from '../components/ConfigGrupo.jsx'

// Instagram solo aparece si el grupo lo tiene agregado; se maneja desde la pantalla de Facebook (cuelga de su página).
const redesDe = (g, driveOk, fbOk, igOk, ytOk, ttOk) => [...REDES_DE_GRUPO.filter((r) => g.redes.includes(r.id))
  .map((r) => (r.id === 'facebook' ? { ...r, conectado: fbOk } : r.id === 'instagram' ? { ...r, conectado: igOk } : r.id === 'youtube' ? { ...r, conectado: ytOk } : r.id === 'tiktok' ? { ...r, conectado: ttOk } : r)),
  { ...DRIVE, conectado: driveOk }]

const BOTON_NEGRO = 'h-12 w-48 bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'

// Una sola pantalla: con 1 grupo se ve ampliado y centrado; con 2 o más se apilan en filas. No cambia de pantalla, solo de vista.
export default function MisGrupos({ grupos, cargando, errorCarga, onNuevo, onGuardar, driveConectado = () => false, onDrive, facebookConectado = () => false, onFacebook, instagramConectado = () => false, youtubeConectado = () => false, onYoutube, tiktokConectado = () => false, onTiktok, fotoDe = () => null }) {
  const [aviso, setAviso] = useState(null)
  const [configId, setConfigId] = useState(null)
  const alPulsar = (red, g) => {
    if (red.id === 'drive' && onDrive) return onDrive(g.id) // Drive: conecta o abre su carpeta en la pantalla Drive
    if (red.id === 'youtube' && onYoutube) return onYoutube(g.id) // YouTube: pantalla de YouTube
    if (red.id === 'tiktok' && onTiktok) return onTiktok(g.id) // TikTok: pantalla de TikTok
    if ((red.id === 'facebook' || red.id === 'instagram') && onFacebook) return onFacebook(g.id) // Facebook (y su Instagram): pantalla de Facebook
    return setAviso(`Conectar ${red.nombre} es el siguiente paso que vamos a construir.`)
  }

  if (cargando) return <div className="flex-1" />

  if (!grupos.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="max-w-md text-3xl font-medium leading-tight tracking-tight sm:text-4xl">Aún no hay cuentas conectadas</h1>
        <p className="mt-5 max-w-sm text-sm font-light leading-relaxed text-[#333]">
          Crea tu primer grupo de cuentas para empezar a programar y publicar tu contenido.
        </p>
        {errorCarga && <p role="alert" className="mt-5 max-w-sm text-xs text-rec">No se pudieron cargar tus grupos. Recarga la página.</p>}
        <button type="button" onClick={onNuevo} className={`mt-10 ${BOTON_NEGRO}`}>Crear grupo</button>
      </div>
    )
  }

  const enConfig = grupos.find((g) => g.id === configId)
  if (enConfig) {
    return (
      <div className="mx-auto w-full max-w-md px-6 py-12 sm:py-16">
        <ConfigGrupo key={enConfig.id} grupo={enConfig} onGuardar={(c) => onGuardar(enConfig.id, c)} onCerrar={() => setConfigId(null)} />
      </div>
    )
  }

  if (grupos.length === 1) {
    return <GrupoAmpliado grupo={grupos[0]} onConfig={() => setConfigId(grupos[0].id)} onNuevo={onNuevo}
      driveConectado={driveConectado(grupos[0].id)} onDrive={onDrive ? () => onDrive(grupos[0].id) : null}
      facebookConectado={facebookConectado(grupos[0].id)} onFacebook={onFacebook ? () => onFacebook(grupos[0].id) : null}
      instagramConectado={instagramConectado(grupos[0].id)} youtubeConectado={youtubeConectado(grupos[0].id)} onYoutube={onYoutube ? () => onYoutube(grupos[0].id) : null}
      tiktokConectado={tiktokConectado(grupos[0].id)} onTiktok={onTiktok ? () => onTiktok(grupos[0].id) : null} />
  }

  return (
    <div className="w-full px-6 py-12 sm:px-12 sm:py-14">
      <div className="divide-y divide-soft border-b border-soft">
        {grupos.map((g) => (
          <section key={g.id} aria-label={g.nombre} className="py-8 first:pt-0">
            <h2 className="break-words text-4xl font-medium tracking-tight">{g.nombre}</h2>
            <p className="mt-2 text-base text-muted">Cuentas conectadas</p>
            <div className="mt-8">
              <FilaRedes redes={redesDe(g, driveConectado(g.id), facebookConectado(g.id), instagramConectado(g.id), youtubeConectado(g.id), tiktokConectado(g.id)).map((r) => ({ ...r, foto: fotoDe(g.id, r.id) }))} onPulsar={(r) => alPulsar(r, g)} onConfig={() => setConfigId(g.id)} grande />
            </div>
          </section>
        ))}
      </div>
      <p role="status" className="mt-6 min-h-5 max-w-sm text-xs leading-relaxed text-muted">{aviso}</p>
      <button type="button" onClick={onNuevo} className={`mt-6 ${BOTON_NEGRO}`}>Nuevo grupo</button>
    </div>
  )
}
