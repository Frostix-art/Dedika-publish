import { useState } from 'react'
import { REDES, DRIVE } from './Iconos.jsx'
import Interruptor from './Interruptor.jsx'

// Configuración de ESTE grupo: nombre y redes (Drive siempre queda activo).
export default function ConfigGrupo({ grupo, onGuardar, onEliminar, onCerrar }) {
  const [nombre, setNombre] = useState(grupo.nombre)
  const [elegidas, setElegidas] = useState(grupo.redes.filter((r) => r !== 'drive' && r !== 'instagram')) // Instagram lo maneja Facebook
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState(null)
  // Eliminar: 0 = botón cerrado, 1 = primera confirmación (aviso), 2 = segunda (escribir el nombre exacto del grupo).
  const [paso, setPaso] = useState(0)
  const [escrito, setEscrito] = useState('')
  const [eliminando, setEliminando] = useState(false)
  const [errorEliminar, setErrorEliminar] = useState(null)
  const coincide = escrito.trim().replace(/\s+/g, ' ') === grupo.nombre
  const alternar = (id) => setElegidas((v) => (v.includes(id) ? v.filter((x) => x !== id) : [...v, id]))

  async function eliminar() {
    if (!coincide || eliminando) return
    setEliminando(true)
    setErrorEliminar(null)
    try {
      await onEliminar(grupo.nombre)
      onCerrar() // el grupo ya no existe: se vuelve a la lista
    } catch (err) {
      setErrorEliminar(err.message || 'No se pudo eliminar el grupo.')
      setEliminando(false)
    }
  }

  async function enviar(e) {
    e.preventDefault()
    if (!elegidas.length || guardando) return
    setGuardando(true)
    setError(null)
    try {
      await onGuardar({ nombre: nombre.trim(), redes: elegidas })
      onCerrar()
    } catch (err) {
      setError(err.message || 'No se pudo guardar.')
      setGuardando(false)
    }
  }

  return (
    <>
    <form onSubmit={enviar} className="mx-auto flex w-full max-w-md flex-col items-center text-center">
      <h1 className="text-3xl font-medium tracking-tight sm:text-4xl">Configuración del grupo</h1>
      <div className="mt-10 w-full text-left">
        <label htmlFor="cfg-nombre" className="etiqueta block">Nombre del grupo</label>
        <input id="cfg-nombre" type="text" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={60} autoComplete="off"
          className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none focus:ring-2 focus:ring-black focus:ring-offset-1" />
      </div>
      <ul className="mt-8 w-full rounded-xl border border-soft px-5 text-left">
        {REDES.map(({ id, nombre: n, Icono }) => (
          <li key={id} className="flex items-center gap-4 border-b border-soft py-4">
            <Icono size={28} />
            <span className="flex-1 text-sm">{n}</span>
            <Interruptor activo={elegidas.includes(id)} onCambiar={() => alternar(id)} etiqueta={n} />
          </li>
        ))}
        <li className="flex items-center gap-4 py-4">
          <DRIVE.Icono size={28} />
          <span className="flex-1 text-sm">Drive<span className="block text-[11px] text-muted">Siempre activo</span></span>
          <Interruptor activo bloqueado onCambiar={() => {}} etiqueta="Drive (siempre activo)" />
        </li>
      </ul>
      {error && <p role="alert" className="mt-6 w-full border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {!elegidas.length && <p className="mt-6 text-xs text-muted">Deja al menos una cuenta.</p>}
      <button type="submit" disabled={!elegidas.length || guardando}
        className="mt-6 h-12 w-48 bg-black text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
        {guardando ? 'Guardando…' : 'Guardar'}
      </button>
      <button type="button" onClick={onCerrar} className="mt-4 text-xs text-muted underline underline-offset-4 hover:text-black">Cancelar</button>
    </form>

    {onEliminar && (
      <section aria-label="Eliminar grupo" className="mx-auto mt-12 w-full max-w-md border-t border-soft pt-8 text-left">
        {paso === 0 && (
          <button type="button" onClick={() => setPaso(1)}
            className="h-11 w-full rounded-xl border border-rec px-4 text-sm font-semibold text-rec transition hover:bg-rec hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rec">
            Eliminar grupo
          </button>
        )}
        {paso === 1 && (
          <div role="alertdialog" aria-label="Confirmar eliminación, paso 1 de 2" className="rounded-xl border border-rec p-5">
            <p className="text-sm font-semibold text-rec">¿Eliminar «{grupo.nombre}»? (1 de 2)</p>
            <p className="mt-3 text-xs leading-relaxed text-muted">
              Se borrarán todas las conexiones del grupo (Drive, Facebook, Instagram, YouTube y TikTok), sus publicaciones programadas, su historial y sus estadísticas.
              Lo que ya está publicado en las redes y tus archivos de Drive no se tocan. Esta acción no se puede deshacer.
            </p>
            <div className="mt-5 flex gap-3">
              <button type="button" onClick={() => setPaso(0)} className="h-10 flex-1 rounded-xl border border-soft text-sm hover:bg-canvas">Cancelar</button>
              <button type="button" onClick={() => setPaso(2)} className="h-10 flex-1 rounded-xl bg-rec text-sm font-semibold text-white hover:opacity-90">Continuar</button>
            </div>
          </div>
        )}
        {paso === 2 && (
          <div role="alertdialog" aria-label="Confirmar eliminación, paso 2 de 2" className="rounded-xl border border-rec p-5">
            <p className="text-sm font-semibold text-rec">Confirmación final (2 de 2)</p>
            <label htmlFor="cfg-eliminar" className="mt-3 block text-xs leading-relaxed text-muted">
              Escribe el nombre del grupo exactamente como aparece para confirmar: <span className="font-semibold text-black">{grupo.nombre}</span>
            </label>
            <input id="cfg-eliminar" type="text" value={escrito} onChange={(e) => setEscrito(e.target.value)} autoComplete="off" autoFocus
              className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none focus:ring-2 focus:ring-black focus:ring-offset-1" />
            {errorEliminar && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{errorEliminar}</p>}
            <div className="mt-5 flex gap-3">
              <button type="button" onClick={() => { setPaso(0); setEscrito(''); setErrorEliminar(null) }} disabled={eliminando}
                className="h-10 flex-1 rounded-xl border border-soft text-sm hover:bg-canvas disabled:opacity-40">Cancelar</button>
              <button type="button" onClick={eliminar} disabled={!coincide || eliminando}
                className="h-10 flex-1 rounded-xl bg-rec text-sm font-semibold text-white transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-35">
                {eliminando ? 'Eliminando…' : 'Eliminar definitivamente'}
              </button>
            </div>
          </div>
        )}
      </section>
    )}
    </>
  )
}
