import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, UploadCloud, X } from 'lucide-react'
import { resumenSubidas, subidas, useSubidas } from '../subidas.js'

// Indicador de subidas a Drive, en el encabezado de toda la app: una línea de progreso en el borde de abajo del encabezado y un
// recuadro con "Subiendo 3 de 12". Las subidas siguen aunque cambies de pantalla (subidas.js); esto es lo que te lo muestra.
// Debe ir dentro de un contenedor con `relative` (el encabezado): la línea se pega a su borde inferior. No ocupa alto, no empuja nada.
export default function IndicadorSubidas({ onAbrir }) {
  const r = resumenSubidas(useSubidas())
  const [cerrado, setCerrado] = useState(false)
  const termino = r.cantidad > 0 && r.pendientes === 0
  const falla = termino && r.errores > 0

  // Con subidas nuevas se vuelve a mostrar. El aviso de "terminó" se quita solo a los 6 s; si hubo fallas se queda hasta que lo cierres.
  useEffect(() => {
    if (r.pendientes > 0) { setCerrado(false); return undefined }
    if (!termino || r.errores > 0) return undefined
    const t = setTimeout(() => setCerrado(true), 6000)
    return () => clearTimeout(t)
  }, [r.pendientes, r.errores, r.hechas, termino])

  if (!r.cantidad || cerrado) return null

  const pct = Math.round(r.pct * 100)
  const ancho = termino && !falla ? 100 : pct
  const color = falla ? 'bg-rec' : termino ? 'bg-ok' : 'bg-brand'
  const abrir = () => { if (onAbrir && r.grupoId) onAbrir(r.grupoId) }

  let Icono = UploadCloud
  let titulo = `Subiendo ${Math.min(r.hechas + 1, r.cantidad)} de ${r.cantidad} · ${pct}%`
  let detalle = r.actual ? r.actual.nombre : ''
  let tono = 'text-brand'
  if (falla) { Icono = AlertTriangle; tono = 'text-rec'; titulo = `${r.errores} subida${r.errores === 1 ? '' : 's'} no se pudo${r.errores === 1 ? '' : 'ieron'} completar`; detalle = 'Toca para verlas en Drive' }
  else if (termino) { Icono = CheckCircle2; tono = 'text-ok'; titulo = 'Subidas completas'; detalle = `${r.hechas} archivo${r.hechas === 1 ? '' : 's'} ya en Drive` }

  return (
    <>
      <div role="progressbar" aria-label="Progreso de las subidas a Drive" aria-valuemin={0} aria-valuemax={100} aria-valuenow={ancho}
        className="absolute inset-x-0 bottom-0 h-[3px] bg-soft">
        <div className={`h-full ${color} transition-[width] duration-300`} style={{ width: `${ancho}%` }} />
      </div>
      <span className="sr-only" role="status">{falla ? titulo : termino ? 'Subidas completas' : ''}</span>
      <div className="hidden items-center sm:flex">
        <button type="button" onClick={abrir} title={detalle || titulo}
          className="flex max-w-[17rem] items-center gap-2.5 rounded-lg px-3 py-1.5 text-left transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
          <Icono size={18} strokeWidth={1.9} aria-hidden="true" className={`shrink-0 ${tono} ${termino ? '' : 'animate-pulse'}`} />
          <span className="min-w-0">
            <span className="block truncate text-xs font-semibold">{titulo}</span>
            {detalle && <span className="block truncate text-[11px] text-slate">{detalle}</span>}
          </span>
        </button>
        {termino && (
          <button type="button" onClick={() => { setCerrado(true); if (!falla) subidas.limpiarTerminadas() }} aria-label="Cerrar aviso de subidas"
            className="flex h-7 w-7 items-center justify-center rounded-full text-slate transition hover:bg-canvas hover:text-navy focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
            <X size={14} aria-hidden="true" />
          </button>
        )}
      </div>
    </>
  )
}
