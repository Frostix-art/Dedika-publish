import { useState } from 'react'
import { Check } from 'lucide-react'
import { Engrane } from './Iconos.jsx'

// Circulo de una red: con la red conectada muestra la foto real de la cuenta; si falta la conexion (o la foto no carga) queda el icono de la red.
function Circulo({ r, circulo, grande }) {
  const [rota, setRota] = useState(null)
  const foto = r.conectado && r.foto && rota !== r.foto ? r.foto : null
  return (
    <span className={`${circulo} flex items-center justify-center overflow-hidden rounded-full border border-soft bg-[#f1f1f1]`}>
      {foto
        ? <img src={foto} alt={`Foto de ${r.nombre}`} referrerPolicy="no-referrer" onError={() => setRota(foto)} className="h-full w-full object-cover" />
        : <r.Icono size={grande ? 38 : 26} />}
    </span>
  )
}

// Fila de cuentas de un grupo: nombre de la red a la izquierda y su círculo, con el "+" pequeño empalmado en la esquina del círculo.
export default function FilaRedes({ redes, onPulsar, onConfig, grande = false }) {
  const circulo = grande ? 'h-20 w-20' : 'h-14 w-14'
  const mas = grande ? 'h-8 w-8 text-base' : 'h-6 w-6 text-sm'
  return (
    <ul className={`flex flex-wrap items-center ${grande ? 'gap-x-10 gap-y-8' : 'gap-x-8 gap-y-5'}`}>
      {redes.map((r) => (
        <li key={r.id} className="flex items-center gap-3">
          <span className={grande ? 'text-base' : 'text-sm'}>{r.nombre}</span>
          <span className="relative">
            <Circulo r={r} circulo={circulo} grande={grande} />
            <button type="button" onClick={() => onPulsar(r)} aria-label={r.conectado ? `Abrir ${r.nombre}` : `Conectar ${r.nombre}`}
              className={`${mas} absolute -bottom-1 -right-1 flex items-center justify-center rounded-full border border-soft bg-white leading-none shadow-sm transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black ${r.conectado ? 'text-ok' : ''}`}>
              {r.conectado ? <Check size={grande ? 16 : 13} strokeWidth={2.4} aria-hidden="true" /> : '+'}
            </button>
          </span>
        </li>
      ))}
      {onConfig && (
        <li>
          <button type="button" onClick={onConfig} aria-label="Configuración del grupo" title="Configuración del grupo"
            className="flex h-10 w-10 items-center justify-center rounded-full border border-soft transition hover:border-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
            <Engrane size={18} />
          </button>
        </li>
      )}
    </ul>
  )
}
