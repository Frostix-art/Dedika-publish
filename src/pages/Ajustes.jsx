import { useState } from 'react'
import { BookOpen, Bot, CreditCard, KeyRound, LogOut, Moon, Palette, Plug, Sun, User, Volume2 } from 'lucide-react'
import { Gemini } from '../components/Iconos.jsx'
import CampoSecreto from '../components/CampoSecreto.jsx'
import Interruptor from '../components/Interruptor.jsx'
import AccesoAdmin from '../components/AccesoAdmin.jsx'
import PlanesOrganizaciones from '../components/PlanesOrganizaciones.jsx'

// Tarjeta de una API key opcional: guardar, cambiar o quitar. Nunca muestra la clave completa.
function TarjetaClave({ id, icono, titulo, estado, etiqueta, ayuda, onGuardar, onQuitar, children }) {
  const [clave, setClave] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)
  const [ok, setOk] = useState(null)

  async function guardar(e) {
    e.preventDefault()
    const limpia = clave.trim()
    if (!limpia || ocupado) return
    setOcupado(true); setError(null); setOk(null)
    try {
      await onGuardar(limpia)
      setClave('')
      setOk('API key guardada.')
    } catch (err) {
      setError(err.message || 'No se pudo guardar la API key.')
    } finally { setOcupado(false) }
  }

  async function quitar() {
    if (ocupado) return
    setOcupado(true); setError(null); setOk(null)
    try {
      await onQuitar()
      setOk('API key quitada.')
    } catch (err) {
      setError(err.message || 'No se pudo quitar la API key.')
    } finally { setOcupado(false) }
  }

  return (
    <section className="w-full rounded-xl border border-soft px-5 py-5 text-left" aria-labelledby={`t-${id}`}>
      <div className="flex items-center gap-4">
        {icono}
        <div className="flex-1">
          <h2 id={`t-${id}`} className="text-sm font-medium">{titulo} <span className="text-[11px] font-normal text-muted">(opcional)</span></h2>
          <p className="text-[11px] text-muted">
            {estado.configurada ? `API key configurada (termina en ${estado.ultimos4})` : 'Todavía no agregaste una API key.'}
          </p>
        </div>
      </div>

      {children}

      <form onSubmit={guardar} className="mt-5">
        <label htmlFor={`aj-${id}`} className="etiqueta block">{estado.configurada ? 'Cambiar API key' : etiqueta}</label>
        <CampoSecreto id={`aj-${id}`} value={clave} onChange={(e) => setClave(e.target.value)} autoComplete="off" spellCheck={false}
          maxLength={200} placeholder="Pega tu API key"
          className="mt-2 h-11 w-full border border-black bg-white px-3 text-sm outline-none placeholder:text-[#9a9a9a] focus:ring-2 focus:ring-black focus:ring-offset-1" />
        <div className="mt-4 flex items-center gap-5">
          <button type="submit" disabled={!clave.trim() || ocupado}
            className="h-10 bg-black px-5 text-xs font-semibold tracking-[0.12em] text-white uppercase transition hover:bg-[#222] disabled:cursor-not-allowed disabled:opacity-35">
            {ocupado ? 'Comprobando…' : 'Guardar'}
          </button>
          {estado.configurada && (
            <button type="button" onClick={quitar} disabled={ocupado} className="text-xs text-muted underline underline-offset-4 hover:text-black disabled:opacity-50">Quitar</button>
          )}
        </div>
      </form>
      <p className="mt-4 text-[11px] leading-relaxed text-muted">{ayuda}</p>
      {error && <p role="alert" className="mt-4 border border-rec px-3.5 py-3 text-xs text-rec">{error}</p>}
      {ok && <p role="status" className="mt-4 text-xs">{ok}</p>}
    </section>
  )
}


// Fila simple "título + texto + acción" que se repite en varias secciones.
function Fila({ titulo, texto, children }) {
  return (
    <div className="flex items-center justify-between gap-4 border-t border-soft py-4 first:border-t-0 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="text-sm">{titulo}</p>
        {texto && <p className="text-[11px] text-muted">{texto}</p>}
      </div>
      {children}
    </div>
  )
}

function Tarjeta({ titulo, ayuda, children }) {
  return (
    <section className="w-full rounded-xl border border-soft px-5 py-5 text-left">
      {titulo && <h2 className="text-sm font-medium">{titulo}</h2>}
      {ayuda && <p className="mt-1 text-[11px] leading-relaxed text-muted">{ayuda}</p>}
      <div className={titulo || ayuda ? 'mt-4' : ''}>{children}</div>
    </section>
  )
}

function BotonLinea({ onClick, children }) {
  return (
    <button type="button" onClick={onClick}
      className="h-9 shrink-0 border border-black px-4 text-[11px] font-semibold tracking-[0.12em] uppercase transition hover:bg-black hover:text-white">
      {children}
    </button>
  )
}

const SECCIONES = [
  { id: 'cuenta', nombre: 'Cuenta', Icono: User },
  { id: 'apariencia', nombre: 'Apariencia', Icono: Palette },
  { id: 'claves', nombre: 'APIs y claves', Icono: KeyRound },
  { id: 'conectadas', nombre: 'Cuentas conectadas', Icono: Plug },
  { id: 'planes', nombre: 'Planes', Icono: CreditCard },
  { id: 'agentes', nombre: 'Agentes y API', Icono: Bot },
  { id: 'docs', nombre: 'Documentación', Icono: BookOpen },
]

function SeccionCuenta({ usuario, admin, onSalir }) {
  const letra = String(usuario?.nombre || usuario?.email || '?').trim()[0]?.toUpperCase() || '?'
  const [fotoRota, setFotoRota] = useState(false)
  return (
    <div className="flex flex-col gap-6">
      <Tarjeta>
        <div className="flex items-center gap-4">
          {usuario?.foto && !fotoRota
            ? <img src={usuario.foto} alt="" referrerPolicy="no-referrer" onError={() => setFotoRota(true)} width={56} height={56} className="h-14 w-14 shrink-0 rounded-full object-cover" />
            : <span aria-hidden="true" className="grid h-14 w-14 shrink-0 place-items-center rounded-full bg-black text-lg font-medium text-white">{letra}</span>}
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">{usuario?.nombre || 'Tu cuenta'}</p>
            {usuario?.email && <p className="truncate text-[11px] text-muted">{usuario.email}</p>}
            <p className="mt-0.5 text-[11px] text-muted">{usuario?.demo ? 'Modo de prueba' : admin ? 'Administrador' : 'Cuenta de Google'}</p>
          </div>
        </div>
      </Tarjeta>
      <Tarjeta titulo="Sesión">
        <Fila titulo="Cerrar sesión" texto="Sales de Dedika en este navegador.">
          <button type="button" onClick={onSalir}
            className="flex h-9 shrink-0 items-center gap-2 border border-black px-4 text-[11px] font-semibold tracking-[0.12em] uppercase transition hover:bg-black hover:text-white">
            <LogOut size={14} strokeWidth={1.8} aria-hidden="true" /> Salir
          </button>
        </Fila>
      </Tarjeta>
      {admin && <AccesoAdmin />}
    </div>
  )
}

function SeccionApariencia({ tema, onAlternarTema }) {
  const oscuro = tema === 'oscuro'
  return (
    <Tarjeta titulo="Tema" ayuda="Se guarda en tu cuenta y te sigue a cualquier equipo.">
      <Fila titulo="Modo oscuro" texto={oscuro ? 'Activado' : 'Desactivado'}>
        <div className="flex items-center gap-3">
          {oscuro ? <Moon size={18} strokeWidth={1.8} aria-hidden="true" /> : <Sun size={18} strokeWidth={1.8} aria-hidden="true" />}
          <Interruptor activo={oscuro} onCambiar={onAlternarTema} etiqueta="Activar el modo oscuro" />
        </div>
      </Fila>
    </Tarjeta>
  )
}

function SeccionConectadas({ grupos, cuentas, onIr }) {
  const total = grupos?.length || 0
  const n = (lista) => (lista || []).filter((c) => c.conectado).length
  const redes = [
    { id: 'facebook', nombre: 'Facebook', cant: n(cuentas?.facebook) },
    { id: 'instagram', nombre: 'Instagram', cant: n(cuentas?.instagram) },
    { id: 'youtube', nombre: 'YouTube', cant: n(cuentas?.youtube) },
    { id: 'tiktok', nombre: 'TikTok', cant: n(cuentas?.tiktok) },
    { id: 'drive', nombre: 'Google Drive', cant: n(cuentas?.drive) },
  ]
  return (
    <Tarjeta titulo="Redes y Drive" ayuda={total ? `Tienes ${total} ${total === 1 ? 'grupo' : 'grupos'}. Cada cuenta se conecta desde su grupo.` : 'Todavía no tienes grupos. Crea uno para conectar tus cuentas.'}>
      {redes.map((r) => (
        <Fila key={r.id} titulo={r.nombre} texto={r.cant ? `${r.cant} ${r.cant === 1 ? 'conectada' : 'conectadas'}` : 'Sin conectar'}>
          <BotonLinea onClick={() => onIr(r.id === 'drive' ? 'drive' : 'grupos')}>{r.cant ? 'Administrar' : 'Conectar'}</BotonLinea>
        </Fila>
      ))}
    </Tarjeta>
  )
}

function SeccionPlanes({ real, verAgentes, onIr }) {
  if (!real) return <Tarjeta titulo="Planes" ayuda="Los planes se ven con tu cuenta real; el modo de prueba no cobra." />
  return (
    <div className="flex flex-col gap-6">
      <PlanesOrganizaciones />
      {verAgentes && (
        <Tarjeta>
          <Fila titulo="Organizaciones" texto="Aquí compras o cambias el plan de cada organización.">
            <BotonLinea onClick={() => onIr('organizaciones')}>Abrir</BotonLinea>
          </Fila>
        </Tarjeta>
      )}
    </div>
  )
}

function SeccionAgentes({ verAgentes, onIr }) {
  if (!verAgentes) return <Tarjeta titulo="Agentes y API" ayuda="Esta función todavía no está abierta para tu cuenta." />
  return (
    <Tarjeta titulo="Agentes y API" ayuda="Conecta tu propio agente de IA con una llave y revisa lo que hace.">
      <Fila titulo="Agentes" texto="Crea agentes, sus llaves, permisos y flujos.">
        <BotonLinea onClick={() => onIr('agentes')}>Abrir</BotonLinea>
      </Fila>
      <Fila titulo="Organizaciones" texto="Sala de chat donde tus agentes trabajan juntos.">
        <BotonLinea onClick={() => onIr('organizaciones')}>Abrir</BotonLinea>
      </Fila>
    </Tarjeta>
  )
}

function SeccionDocs({ verAgentes, onIr }) {
  if (!verAgentes) return <Tarjeta titulo="Documentación" ayuda="La documentación de la API de agentes estará disponible cuando abras Agentes." />
  return (
    <Tarjeta titulo="Documentación" ayuda="La referencia de la API de agentes está en Agentes, pestaña «Documentación».">
      <Fila titulo="API de agentes" texto="Rutas, permisos y ejemplos.">
        <BotonLinea onClick={() => onIr('agentes')}>Ver</BotonLinea>
      </Fila>
    </Tarjeta>
  )
}

// Configuración general de la cuenta, por secciones: cuenta, apariencia, claves (Gemini y ElevenLabs, opcionales),
// cuentas conectadas, planes, agentes/API y documentación. Solo reutiliza lo que ya existe en la app.
export default function Ajustes({
  gemini, onGuardar, onQuitar, elevenlabs, onGuardarVoz, onQuitarVoz, onCambiarVoz, admin, real,
  usuario, tema, onAlternarTema, onSalir, grupos, cuentas, verAgentes, onIr,
}) {
  const [errorVoz, setErrorVoz] = useState(null)
  const [seccion, setSeccion] = useState('cuenta')
  const ir = onIr || (() => {})

  async function alternarVoz() {
    setErrorVoz(null)
    try { await onCambiarVoz(!elevenlabs.activa) } catch (err) { setErrorVoz(err.message || 'No se pudo cambiar la voz.') }
  }

  return (
    <div className="mx-auto w-full max-w-4xl px-6 py-10 sm:py-14">
      <h1 className="text-3xl font-medium tracking-tight sm:text-4xl">Configuración general</h1>
      <p className="mt-3 text-sm text-muted">Aplica a toda tu cuenta, en todos tus grupos.</p>

      <div className="mt-8 flex flex-col gap-6 sm:flex-row sm:gap-10">
        <nav aria-label="Secciones de configuración" className="-mx-6 flex shrink-0 gap-2 overflow-x-auto px-6 sm:mx-0 sm:w-52 sm:flex-col sm:gap-1 sm:overflow-visible sm:px-0">
          {SECCIONES.map(({ id, nombre, Icono }) => {
            const activa = seccion === id
            return (
              <button key={id} type="button" onClick={() => setSeccion(id)} aria-current={activa ? 'page' : undefined}
                className={`flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-lg px-3.5 py-2.5 text-left text-sm transition ${activa ? 'bg-black text-white' : 'text-muted hover:text-black'}`}>
                <Icono size={16} strokeWidth={1.8} aria-hidden="true" /> {nombre}
              </button>
            )
          })}
        </nav>

        <div className="min-w-0 flex-1">
          {seccion === 'cuenta' && <SeccionCuenta usuario={usuario} admin={admin} onSalir={onSalir} />}
          {seccion === 'apariencia' && <SeccionApariencia tema={tema} onAlternarTema={onAlternarTema} />}
          {seccion === 'claves' && (
            <div className="flex flex-col gap-6">
              <TarjetaClave id="gemini" icono={<Gemini size={28} />} titulo="Gemini" estado={gemini} etiqueta="API key de Gemini"
                ayuda="Se comprueba con Google y se guarda cifrada; nunca se vuelve a mostrar completa."
                onGuardar={onGuardar} onQuitar={onQuitar} />

              <TarjetaClave id="elevenlabs" icono={<Volume2 size={28} strokeWidth={1.8} aria-hidden="true" />} titulo="ElevenLabs (voz)" estado={elevenlabs}
                etiqueta="API key de ElevenLabs"
                ayuda="Con la voz activa, Gemini puede leer sus respuestas en voz alta y tú puedes dictarle con el micrófono. Se comprueba con ElevenLabs y se guarda cifrada."
                onGuardar={onGuardarVoz} onQuitar={onQuitarVoz}>
                {elevenlabs.configurada && (
                  <div className="mt-5 flex items-center justify-between gap-4 border-t border-soft pt-4">
                    <div>
                      <p className="text-sm">Voz de Gemini</p>
                      <p className="text-[11px] text-muted">{elevenlabs.activa ? 'Activada' : 'Desactivada (la clave sigue guardada)'}</p>
                    </div>
                    <Interruptor activo={elevenlabs.activa} onCambiar={alternarVoz} etiqueta="Activar la voz de Gemini" />
                  </div>
                )}
                {errorVoz && <p role="alert" className="mt-3 border border-rec px-3.5 py-3 text-xs text-rec">{errorVoz}</p>}
              </TarjetaClave>
            </div>
          )}
          {seccion === 'conectadas' && <SeccionConectadas grupos={grupos} cuentas={cuentas} onIr={ir} />}
          {seccion === 'planes' && <SeccionPlanes real={real} verAgentes={verAgentes} onIr={ir} />}
          {seccion === 'agentes' && <SeccionAgentes verAgentes={verAgentes} onIr={ir} />}
          {seccion === 'docs' && <SeccionDocs verAgentes={verAgentes} onIr={ir} />}
        </div>
      </div>
    </div>
  )
}
