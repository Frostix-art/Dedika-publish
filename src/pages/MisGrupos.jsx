import { useState } from 'react'
import { ArrowRight, Check, Link2, Plus, Search, Users } from 'lucide-react'
import { REDES_DE_GRUPO, DRIVE } from '../components/Iconos.jsx'
import { MARCA_COLOR, DriveColor, FacebookColor, TikTokColor, YouTubeColor } from '../components/MarcasColor.jsx'
import ConfigGrupo from '../components/ConfigGrupo.jsx'
import GrupoTile from '../components/GrupoTile.jsx'

// Instagram solo aparece si el grupo lo tiene agregado; se maneja desde la pantalla de Facebook (cuelga de su página).
const redesDe = (g, driveOk, fbOk, igOk, ytOk, ttOk) => [...REDES_DE_GRUPO.filter((r) => g.redes.includes(r.id))
  .map((r) => (r.id === 'facebook' ? { ...r, conectado: fbOk } : r.id === 'instagram' ? { ...r, conectado: igOk } : r.id === 'youtube' ? { ...r, conectado: ytOk } : r.id === 'tiktok' ? { ...r, conectado: ttOk } : r)),
  { ...DRIVE, conectado: driveOk }]

const FOCO = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const SOMBRA_TARJETA = 'shadow-[0_1px_2px_rgba(30,27,75,.05),0_12px_28px_-16px_rgba(30,27,75,.18)]'
const BOTON_PRIMARIO = `inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white shadow-[0_10px_22px_-10px_rgba(91,75,234,.8)] transition hover:bg-brand-ink ${FOCO}`

// Una red dentro de la tarjeta del grupo: su logo (o la foto de la cuenta si ya está conectada) y su estado.
function Red({ red, onPulsar }) {
  const [rota, setRota] = useState(null)
  const Marca = MARCA_COLOR[red.id] || red.Icono
  const foto = red.conectado && red.foto && rota !== red.foto ? red.foto : null
  return (
    <li className="flex md:border-l md:border-edge md:first:border-l-0">
      <button type="button" onClick={() => onPulsar(red)} aria-label={red.conectado ? `Abrir ${red.nombre}` : `Conectar ${red.nombre}`}
        className={`flex w-full flex-col items-center gap-1.5 rounded-xl px-5 py-2 transition hover:bg-canvas ${FOCO}`}>
        <span className="relative flex h-11 w-11 items-center justify-center">
          {foto ? (
            <>
              <img src={foto} alt="" referrerPolicy="no-referrer" onError={() => setRota(foto)} className="h-11 w-11 rounded-full object-cover ring-1 ring-edge" />
              <span className="absolute -bottom-1 -right-1 rounded-full bg-white p-px ring-2 ring-white"><Marca size={18} /></span>
            </>
          ) : (
            <span className={red.conectado ? '' : 'opacity-40 grayscale'}><Marca size={38} /></span>
          )}
        </span>
        <span className="text-[13px] font-medium text-navy">{red.nombre}</span>
        <span className={`flex items-center gap-1.5 text-xs ${red.conectado ? 'text-good' : 'text-slate'}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${red.conectado ? 'bg-good' : 'bg-[#c4c5d8]'}`} aria-hidden="true" />
          {red.conectado ? 'Conectado' : 'Conectar'}
        </span>
      </button>
    </li>
  )
}

function Dato({ icono, tono, cifra, texto }) {
  return (
    <div className="flex items-center gap-4">
      <span className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${tono}`}>{icono}</span>
      <div>
        <p className="text-2xl font-bold leading-none text-navy">{cifra}</p>
        <p className="mt-1 text-sm text-slate">{texto}</p>
      </div>
    </div>
  )
}

// Logos sueltos del resumen: adorno, no llevan información.
function Adorno() {
  const tile = 'absolute flex items-center justify-center rounded-2xl bg-white shadow-[0_10px_24px_-10px_rgba(30,27,75,.35)]'
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-6 hidden w-72 xl:block">
      <span className={`${tile} right-40 top-3 h-14 w-14`}><FacebookColor size={34} /></span>
      <span className={`${tile} right-20 top-7 h-14 w-14`}><TikTokColor size={34} /></span>
      <span className={`${tile} right-0 top-3 h-14 w-14`}><YouTubeColor size={34} /></span>
      <span className={`${tile} right-8 top-[4.6rem] h-14 w-14`}><DriveColor size={34} /></span>
    </div>
  )
}

export default function MisGrupos({ grupos, cargando, errorCarga, onNuevo, onGuardar, driveConectado = () => false, onDrive, facebookConectado = () => false, onFacebook, instagramConectado = () => false, youtubeConectado = () => false, onYoutube, tiktokConectado = () => false, onTiktok, fotoDe = () => null, busqueda = '', onBusqueda = () => {} }) {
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
        <h1 className="max-w-md text-3xl font-bold leading-tight tracking-tight text-navy sm:text-4xl">Aún no hay cuentas conectadas</h1>
        <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate">Crea tu primer grupo de cuentas para empezar a programar y publicar tu contenido.</p>
        {errorCarga && <p role="alert" className="mt-5 max-w-sm text-xs text-rec">No se pudieron cargar tus grupos. Recarga la página.</p>}
        <button type="button" onClick={onNuevo} className={`mt-8 ${BOTON_PRIMARIO}`}><Plus size={18} aria-hidden="true" /> Crear grupo</button>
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

  const filas = grupos.map((g) => ({
    g,
    redes: redesDe(g, driveConectado(g.id), facebookConectado(g.id), instagramConectado(g.id), youtubeConectado(g.id), tiktokConectado(g.id))
      .map((r) => ({ ...r, foto: fotoDe(g.id, r.id) })),
  }))
  const activas = filas.reduce((n, f) => n + f.redes.filter((r) => r.conectado).length, 0)
  const q = busqueda.trim().toLowerCase()
  const visibles = q ? filas.filter((f) => f.g.nombre.toLowerCase().includes(q)) : filas

  return (
    <div className="w-full px-4 py-8 sm:px-8 lg:py-10">
      <h1 className="text-4xl font-bold tracking-tight text-navy">Mis grupos</h1>
      <p className="mt-2 text-base text-slate">Administra tus marcas y sus conexiones.</p>

      <section aria-label="Resumen de conexiones" className="relative mt-7 overflow-hidden rounded-2xl border border-edge bg-gradient-to-r from-[#efeefe] via-[#f5f4ff] to-white px-6 py-5">
        <div className="relative flex flex-wrap items-center gap-x-10 gap-y-5">
          <div className="flex items-center gap-4">
            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#e2dffd] text-brand"><Link2 size={22} aria-hidden="true" /></span>
            <div>
              <p className="text-lg font-bold text-navy">Resumen de conexiones</p>
              <p className="text-sm text-slate">Todas tus marcas en un solo lugar</p>
            </div>
          </div>
          <span className="hidden h-12 w-px bg-edge md:block" aria-hidden="true" />
          <Dato icono={<Users size={22} aria-hidden="true" />} tono="bg-[#e2dffd] text-brand" cifra={grupos.length} texto={grupos.length === 1 ? 'Grupo' : 'Grupos'} />
          <Dato icono={<Check size={24} strokeWidth={2.4} aria-hidden="true" />} tono="bg-good-soft text-good" cifra={activas} texto={activas === 1 ? 'Conexión activa' : 'Conexiones activas'} />
        </div>
        <Adorno />
      </section>

      <div className="mt-7 flex flex-col gap-3 sm:flex-row">
        <label className="relative block flex-1">
          <span className="sr-only">Buscar grupo</span>
          <Search size={18} aria-hidden="true" className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate" />
          <input type="search" value={busqueda} onChange={(e) => onBusqueda(e.target.value)} placeholder="Buscar grupo…"
            className={`h-12 w-full rounded-xl border border-edge bg-white pl-11 pr-4 text-sm text-navy placeholder:text-slate/70 ${FOCO}`} />
        </label>
        <button type="button" onClick={onNuevo} className={BOTON_PRIMARIO}><Plus size={18} aria-hidden="true" /> Crear grupo</button>
      </div>

      <ul className="mt-6 flex flex-col gap-5">
        {visibles.map(({ g, redes }) => {
          const conectadas = redes.filter((r) => r.conectado).length
          const completo = conectadas === redes.length
          return (
            <li key={g.id}>
              <section aria-label={g.nombre} className={`flex flex-col gap-5 rounded-2xl border border-edge bg-white p-5 xl:flex-row xl:items-center ${SOMBRA_TARJETA}`}>
                <div className="flex items-center gap-5 xl:w-[340px] xl:shrink-0">
                  <GrupoTile grupo={g} size={80} />
                  <div className="min-w-0">
                    <h2 className="break-words text-lg font-bold leading-tight text-navy">{g.nombre}</h2>
                    <p className="mt-3 flex items-center gap-2 text-sm text-slate">
                      <span className={`flex h-5 w-5 items-center justify-center rounded-full ${completo ? 'bg-good text-white' : 'bg-[#ffe9c7] text-[#9a5b00]'}`}>
                        {completo ? <Check size={13} strokeWidth={3} aria-hidden="true" /> : <span className="text-[11px] font-bold leading-none" aria-hidden="true">!</span>}
                      </span>
                      {conectadas} de {redes.length} cuentas conectadas
                    </p>
                  </div>
                </div>
                <ul className="grid flex-1 grid-cols-2 gap-1 sm:grid-cols-3 md:flex md:justify-center md:gap-0">
                  {redes.map((r) => <Red key={r.id} red={r} onPulsar={(x) => alPulsar(x, g)} />)}
                </ul>
                <button type="button" onClick={() => setConfigId(g.id)}
                  className={`inline-flex h-11 shrink-0 items-center justify-center gap-2 self-start rounded-xl bg-brand-soft px-5 text-sm font-semibold text-brand transition hover:bg-[#e2dffd] xl:self-center ${FOCO}`}>
                  Configurar <ArrowRight size={16} aria-hidden="true" />
                </button>
              </section>
            </li>
          )
        })}
      </ul>
      {!visibles.length && <p role="status" className="mt-8 text-sm text-slate">Ningún grupo coincide con «{busqueda.trim()}».</p>}
      <p role="status" className="mt-6 min-h-5 max-w-sm text-xs leading-relaxed text-slate">{aviso}</p>
    </div>
  )
}
