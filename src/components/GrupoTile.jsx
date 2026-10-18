import { useState } from 'react'

// Cuadro del grupo: muestra la imagen de su pagina (`foto`). Si no hay foto, o no carga, queda el cuadro de color con las iniciales.
// El color sale de su id: no cambia entre visitas.
const COLORES = [['#8b7cf6', '#5b4bea'], ['#343a52', '#171a2e'], ['#ffb84d', '#ff9a1f'], ['#34c79a', '#0f9d76'], ['#f2709c', '#d63f76'], ['#4aa8f7', '#2578de']]
const colorDe = (id) => COLORES[[...String(id)].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORES.length]
const iniciales = (nombre) => (String(nombre).trim().split(/\s+/).slice(0, 2).map((p) => p[0]).join('') || '?').toUpperCase()

// `children` se dibuja encima, en la esquina de abajo a la derecha (por ejemplo, el logo de una red).
export default function GrupoTile({ grupo, size = 80, foto = null, children }) {
  const [rota, setRota] = useState(null)
  const [c1, c2] = colorDe(grupo.id)
  const url = foto && rota !== foto ? foto : null
  return (
    <span className="relative inline-block shrink-0" style={{ width: size, height: size }}>
      {url ? (
        <img src={url} alt={`Imagen de ${grupo.nombre}`} referrerPolicy="no-referrer" onError={() => setRota(foto)}
          className="h-full w-full rounded-2xl object-cover ring-1 ring-edge" />
      ) : (
        <span aria-hidden="true" style={{ backgroundImage: `linear-gradient(145deg, ${c1}, ${c2})`, fontSize: Math.round(size * 0.3) }}
          className="flex h-full w-full items-center justify-center rounded-2xl font-bold tracking-wide text-white">{iniciales(grupo.nombre)}</span>
      )}
      {children && <span className="absolute -bottom-2 -right-2 flex items-center justify-center rounded-full bg-white p-1 shadow-[0_4px_10px_-2px_rgba(30,27,75,.3)]">{children}</span>}
    </span>
  )
}
