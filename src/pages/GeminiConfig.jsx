import { useEffect, useState } from 'react'
import { ArrowLeft } from 'lucide-react'

const MAX_NOMBRE = 40
const MAX_INSTRUCCIONES = 1500
const VACIO = { nombre: '', tono: 'cercano', instrucciones: '' }
const TONOS = [
  { id: 'cercano', nombre: 'Cercano', desc: 'Cálida y natural. Te habla de tú.' },
  { id: 'profesional', nombre: 'Profesional', desc: 'Ordenada y formal, pero amable.' },
  { id: 'directo', nombre: 'Directo', desc: 'Al punto y breve, sin rodeos.' },
]

const CAMPO = 'mt-2 w-full rounded-xl border border-[var(--gm-borde)] bg-[var(--gm-panel)] px-3.5 text-sm outline-none transition placeholder:text-[var(--gm-suave)] focus:border-[var(--gm-acento)]'
const BOTON = 'inline-flex h-10 items-center rounded-full px-5 text-[13px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40'

// Configuración de Gemini. Hoy solo tiene "Contexto": cómo es Gema con esta persona. Aquí van las secciones nuevas que vengan.
export default function GeminiConfig({ api, onVolver }) {
  const [guardado, setGuardado] = useState(null) // lo último que hay en el servidor (para saber si hay cambios sin guardar)
  const [form, setForm] = useState(VACIO)
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [trabajando, setTrabajando] = useState(false)
  const [mensaje, setMensaje] = useState(null)

  function cargar() {
    setEstado('cargando'); setMensaje(null)
    api.leer()
      .then((c) => { setGuardado(c); setForm(c); setEstado('listo') })
      .catch((e) => { setMensaje({ tipo: 'error', texto: e.message || 'No pude cargar el contexto.' }); setEstado('error') })
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(cargar, [api])

  const hayCambios = !!guardado && (form.nombre !== guardado.nombre || form.tono !== guardado.tono || form.instrucciones !== guardado.instrucciones)
  const esDefecto = !!guardado && !guardado.nombre && guardado.tono === 'cercano' && !guardado.instrucciones
  const cambiar = (campo) => (e) => { setMensaje(null); setForm((f) => ({ ...f, [campo]: e.target.value })) }

  async function guardar(e) {
    e.preventDefault()
    if (!hayCambios || trabajando) return
    setTrabajando(true); setMensaje(null)
    try {
      const c = await api.guardar(form)
      setGuardado(c); setForm(c)
      setMensaje({ tipo: 'ok', texto: 'Guardado. Gema lo usa desde tu siguiente mensaje.' })
    } catch (err) {
      setMensaje({ tipo: 'error', texto: err.message || 'No se pudo guardar.' })
    } finally { setTrabajando(false) }
  }

  async function restablecer() {
    if (!window.confirm('¿Volver al contexto por defecto? Se borran el nombre y las instrucciones.')) return
    setTrabajando(true); setMensaje(null)
    try {
      const c = await api.restablecer()
      setGuardado(c); setForm(c)
      setMensaje({ tipo: 'ok', texto: 'Contexto restablecido.' })
    } catch (err) {
      setMensaje({ tipo: 'error', texto: err.message || 'No se pudo restablecer.' })
    } finally { setTrabajando(false) }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-6 sm:px-8">
      <div className="mx-auto w-full max-w-2xl">
        <button type="button" onClick={onVolver}
          className="inline-flex items-center gap-1.5 text-xs text-[var(--gm-suave)] transition hover:text-[var(--gm-texto)]">
          <ArrowLeft size={14} aria-hidden="true" /> Volver al chat
        </button>
        <p className="etiqueta mt-6 text-[10px] text-[var(--gm-suave)]">Configuración</p>

        <div className="mt-4 flex flex-col gap-8 sm:flex-row">
          <nav aria-label="Secciones de configuración" className="shrink-0 sm:w-36">
            <button type="button" aria-current="page"
              className="w-full rounded-lg bg-[var(--gm-burbuja)] px-3 py-2 text-left text-[13px] font-medium">Contexto</button>
          </nav>

          <section aria-label="Contexto de Gema" className="min-w-0 flex-1">
            <h2 className="text-2xl font-medium tracking-tight">Contexto</h2>
            <p className="mt-2 max-w-md text-sm leading-relaxed text-[var(--gm-suave)]">
              Cómo es Gema contigo: cómo te llama, con qué tono te habla y lo que quieras que tenga siempre presente.
            </p>

            {estado === 'cargando' && <p className="mt-8 text-xs text-[var(--gm-suave)]">Cargando…</p>}
            {estado === 'error' && (
              <div className="mt-8">
                {mensaje && <p role="alert" className="rounded-lg border border-[#d93025]/50 px-3.5 py-2.5 text-xs text-[#d93025]">{mensaje.texto}</p>}
                <button type="button" onClick={cargar} className={`mt-4 border border-[var(--gm-borde)] hover:border-[var(--gm-acento)] ${BOTON}`}>Reintentar</button>
              </div>
            )}

            {estado === 'listo' && (
              <form onSubmit={guardar} className="mt-8" autoComplete="off">
                <label className="block text-sm font-medium">
                  ¿Cómo quieres que te llame?
                  <input type="text" value={form.nombre} onChange={cambiar('nombre')} maxLength={MAX_NOMBRE} placeholder="Ej. Carlos"
                    className={`${CAMPO} h-11`} />
                </label>

                <fieldset className="mt-7">
                  <legend className="text-sm font-medium">Tono</legend>
                  <div role="radiogroup" aria-label="Tono de Gema" className="mt-2 grid gap-2 sm:grid-cols-3">
                    {TONOS.map((t) => {
                      const activo = form.tono === t.id
                      return (
                        <button key={t.id} type="button" role="radio" aria-checked={activo}
                          onClick={() => { setMensaje(null); setForm((f) => ({ ...f, tono: t.id })) }}
                          className={`rounded-xl border px-3.5 py-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--gm-acento)] ${activo ? 'border-[var(--gm-acento)] bg-[var(--gm-burbuja)]' : 'border-[var(--gm-borde)] bg-[var(--gm-panel)] hover:border-[var(--gm-acento)]'}`}>
                          <span className="block text-[13px] font-medium">{t.nombre}</span>
                          <span className="mt-1 block text-[11px] leading-snug text-[var(--gm-suave)]">{t.desc}</span>
                        </button>
                      )
                    })}
                  </div>
                </fieldset>

                <label className="mt-7 block text-sm font-medium">
                  Instrucciones para Gema <span className="font-normal text-[var(--gm-suave)]">(opcional)</span>
                  <textarea value={form.instrucciones} onChange={cambiar('instrucciones')} maxLength={MAX_INSTRUCCIONES} rows={7}
                    placeholder={'Ej. Mis páginas son de cine y series. Responde corto, sin emojis y dame siempre ideas de títulos para YouTube.'}
                    className={`${CAMPO} resize-y py-3 leading-relaxed`} />
                </label>
                <p className="mt-1.5 text-right text-[11px] text-[var(--gm-suave)]">{form.instrucciones.length}/{MAX_INSTRUCCIONES}</p>
                <p className="mt-1 max-w-md text-[11px] leading-relaxed text-[var(--gm-suave)]">
                  Son preferencias de estilo. Gema sigue viendo solo lo que tienes conectado en la app y no puede inventar datos de tus cuentas.
                </p>

                {mensaje && (
                  <p role={mensaje.tipo === 'error' ? 'alert' : 'status'}
                    className={`mt-6 rounded-lg border px-3.5 py-2.5 text-xs ${mensaje.tipo === 'error' ? 'border-[#d93025]/50 text-[#d93025]' : 'border-[var(--gm-borde)]'}`}>
                    {mensaje.texto}
                  </p>
                )}

                <div className="mt-6 flex flex-wrap items-center gap-3">
                  <button type="submit" disabled={!hayCambios || trabajando}
                    className={`bg-[var(--gm-acento)] text-[var(--gm-bg)] hover:brightness-110 ${BOTON}`}>
                    {trabajando ? 'Guardando…' : 'Guardar'}
                  </button>
                  <button type="button" onClick={restablecer} disabled={trabajando || esDefecto}
                    className="h-10 px-3 text-xs text-[var(--gm-suave)] underline underline-offset-4 transition hover:text-[#d93025] disabled:cursor-not-allowed disabled:opacity-40 disabled:no-underline">
                    Restablecer
                  </button>
                </div>
              </form>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
