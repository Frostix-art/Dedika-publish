// Interruptor accesible (encendido = negro). Con `bloqueado` queda fijo y no se puede cambiar.
export default function Interruptor({ activo, onCambiar, bloqueado = false, etiqueta }) {
  return (
    <button type="button" role="switch" aria-checked={activo} aria-label={etiqueta} disabled={bloqueado} onClick={onCambiar}
      className={`relative h-6 w-11 shrink-0 rounded-full border transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black ${activo ? 'border-black bg-black' : 'border-soft bg-[#e9e9e9]'} ${bloqueado ? 'cursor-not-allowed opacity-60' : ''}`}>
      <span className="absolute top-0.5 rounded-full bg-white shadow transition-all" style={{ height: 18, width: 18, left: activo ? 22 : 2 }} />
    </button>
  )
}
