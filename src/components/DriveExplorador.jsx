import { useCallback, useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import DriveArchivos from './DriveArchivos.jsx'
import DriveAlmacenamiento from './DriveAlmacenamiento.jsx'
import { gb } from '../formato.js'

// Vista de una cuenta de Drive abierta: "Archivos" (explorador) y "Almacenamiento" (caché de YA PUBLICADOS).
// Las dos pestañas se mantienen montadas para no perder una subida en curso al cambiar de pestaña.
export default function DriveExplorador({ grupo, cuenta, api, inicialTab = 'archivos', uso, onUso, onVolver, onReautorizar }) {
  const [tab, setTab] = useState(inicialTab)
  const [reautorizar, setReautorizar] = useState(false)
  const alFallar = useCallback((e) => { if (e && e.reautorizar) setReautorizar(true) }, [])
  const alCambiar = useCallback(() => onUso(), [onUso])

  const pestana = (id, texto) => (
    <button type="button" role="tab" id={`dt-${id}`} aria-selected={tab === id} aria-controls={`dp-${id}`} onClick={() => setTab(id)}
      className={`etiqueta -mb-px mr-8 h-11 border-b-2 px-1 text-[11px] transition ${tab === id ? 'border-black font-semibold' : 'border-transparent text-muted hover:text-black'}`}>
      {texto}
    </button>
  )

  return (
    <div className="w-full px-6 py-10 sm:px-12 sm:py-12">
      <button type="button" onClick={onVolver}
        className="inline-flex items-center gap-2 text-xs text-muted transition hover:text-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
        <ArrowLeft size={14} aria-hidden="true" /> Drive
      </button>
      <h2 className="mt-5 break-words text-4xl font-medium tracking-tight">{grupo.nombre}</h2>
      <p className="mt-2 text-base text-muted">
        Google Drive · {cuenta.email}
        {uso?.usado != null && <span className="text-sm"> · {gb(uso.usado)}{uso.limite ? ` de ${gb(uso.limite)}` : ''} usados</span>}
      </p>

      {reautorizar && (
        <p role="alert" className="mt-6 flex max-w-xl flex-wrap items-center gap-4 border border-warn px-3.5 py-3 text-xs text-warn">
          <span>Google ya no tiene el permiso de esta cuenta. Hay que volver a autorizarla.</span>
          <button type="button" onClick={onReautorizar} className="font-semibold underline underline-offset-4">Reautorizar</button>
        </p>
      )}

      <div role="tablist" aria-label="Secciones de Drive" className="mt-8 flex border-b border-soft">
        {pestana('archivos', 'Archivos')}
        {pestana('almacenamiento', 'Almacenamiento')}
      </div>

      <div className="mt-6">
        <div role="tabpanel" id="dp-archivos" aria-labelledby="dt-archivos" className={tab === 'archivos' ? '' : 'hidden'}>
          <DriveArchivos grupoId={grupo.id} grupoNombre={grupo.nombre} api={api} onFalla={alFallar} onCambio={alCambiar} />
        </div>
        <div role="tabpanel" id="dp-almacenamiento" aria-labelledby="dt-almacenamiento" className={tab === 'almacenamiento' ? '' : 'hidden'}>
          <DriveAlmacenamiento grupoId={grupo.id} api={api} activa={tab === 'almacenamiento'} onFalla={alFallar} onCambio={alCambiar} />
        </div>
      </div>
    </div>
  )
}
