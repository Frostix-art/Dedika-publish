import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Menu, Mic, Moon, Plus, Settings, Square, Sun, Trash2, Volume2 } from 'lucide-react'
import { borrarConversacion, confirmarPlan, crearConversacion, descartarPlan, enviarMensaje, guardarContexto, leerContexto, leerConversacion, listarConversaciones, restablecerContexto, verPlan } from '../api.js'
import { grabar, hablar, transcribir } from '../voz.js'
import GeminiLogo from '../components/GeminiLogo.jsx'
import GeminiConfig from './GeminiConfig.jsx'
import PlanGema from '../components/PlanGema.jsx'

const CLAVE_TEMA = 'dk_gemini_tema'
const SUGERENCIAS = [
  'Ayúdame a escribir una descripción para mi video',
  'Dame ideas de contenido para esta semana',
  '¿Cuál es el mejor horario para publicar?',
]

function leerTema() {
  try { return localStorage.getItem(CLAVE_TEMA) === 'oscuro' ? 'oscuro' : 'claro' } catch { return 'claro' }
}

import { leerDemo, registrarDemo } from '../demoDb.js'

// En modo prueba no hay servidor: las conversaciones empiezan vacías y se guardan en la base local (demoDb.js), solo en npm run dev.
const CONTEXTO_VACIO = { nombre: '', tono: 'cercano', instrucciones: '' }
const demoStore = { convs: [], n: 0, ctx: { ...CONTEXTO_VACIO } }
let tiendaLista = false
// La base se lee después de que cargan los módulos, así que la tienda se llena la primera vez que se usa.
function tienda() {
  if (!tiendaLista) {
    tiendaLista = true
    const guardada = leerDemo('gemini.prueba', null)
    if (guardada) Object.assign(demoStore, guardada)
    registrarDemo('gemini.prueba', () => demoStore)
  }
  return demoStore
}
const demoApi = {
  listar: async () => tienda().convs.map(({ id, titulo, actualizada }) => ({ id, titulo, actualizada })),
  crear: async () => {
    const c = { id: 'demo-' + ++tienda().n, titulo: 'Nueva conversación', actualizada: new Date().toISOString(), mensajes: [] }
    tienda().convs.unshift(c)
    return { id: c.id, titulo: c.titulo, actualizada: c.actualizada }
  },
  leer: async (id) => tienda().convs.find((c) => c.id === id)?.mensajes || [],
  borrar: async (id) => { tienda().convs = tienda().convs.filter((c) => c.id !== id) },
  enviar: async (id, texto) => {
    const c = tienda().convs.find((x) => x.id === id)
    if (!c.mensajes.length) c.titulo = texto.length > 40 ? texto.slice(0, 40).trimEnd() + '…' : texto
    c.actualizada = new Date().toISOString()
    const mensajes = [
      { id: 'u' + Date.now(), rol: 'user', texto },
      { id: 'm' + Date.now(), rol: 'model', texto: 'Esta es una respuesta de prueba. Con tu API key real, aquí responde Gemini.' },
    ]
    c.mensajes.push(...mensajes)
    return { conversacion: { id: c.id, titulo: c.titulo, actualizada: c.actualizada }, mensajes }
  },
}
const apiPlanes = { confirmar: confirmarPlan, descartar: descartarPlan, ver: verPlan }
const realApi = { listar: listarConversaciones, crear: crearConversacion, leer: leerConversacion, borrar: borrarConversacion, enviar: enviarMensaje }

// Contexto de Gema (nombre, tono, instrucciones). En la prueba local se guarda en la base local.
const demoContexto = {
  leer: async () => ({ ...tienda().ctx }),
  guardar: async (d) => {
    tienda().ctx = { nombre: String(d.nombre || '').trim().slice(0, 40), tono: d.tono || 'cercano', instrucciones: String(d.instrucciones || '').trim().slice(0, 1500) }
    return { ...tienda().ctx }
  },
  restablecer: async () => { tienda().ctx = { ...CONTEXTO_VACIO }; return { ...tienda().ctx } },
}
const realContexto = { leer: leerContexto, guardar: guardarContexto, restablecer: restablecerContexto }

export default function Gemini({ demo, voz }) {
  const api = demo ? demoApi : realApi
  const apiContexto = demo ? demoContexto : realContexto
  const vozOk = !demo && !!voz?.configurada && !!voz?.activa

  const [tema, setTema] = useState(leerTema)
  const [convs, setConvs] = useState([])
  const [cargandoLista, setCargandoLista] = useState(true)
  const [activa, setActiva] = useState(null)
  const [mensajes, setMensajes] = useState([])
  const [cargandoChat, setCargandoChat] = useState(false)
  const [texto, setTexto] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState(null)
  const [verHistorial, setVerHistorial] = useState(false)
  const [verConfig, setVerConfig] = useState(false) // pantalla de Configuración (Contexto) en lugar del chat
  const [hablando, setHablando] = useState(null) // id del mensaje que suena
  const [grabando, setGrabando] = useState(false)
  const [transcribiendo, setTranscribiendo] = useState(false)
  const fin = useRef(null)
  const lista = useRef(null) // la caja de mensajes: es la única que se desplaza (la página y la tarjeta no se mueven)
  const voces = useRef(null)
  const grabadora = useRef(null)

  useEffect(() => {
    api.listar().then(setConvs).catch((e) => setError(e.message)).finally(() => setCargandoLista(false))
    return () => { voces.current?.stop?.() }
  }, [api])

  // Al llegar un mensaje (o abrir otra conversación) se baja SOLO la caja de mensajes. Depende del número de mensajes y no de su
  // contenido: así, cuando la tarjeta de un plan se actualiza sola, no te devuelve al final mientras lees algo anterior.
  useEffect(() => { const el = lista.current; if (el) el.scrollTop = el.scrollHeight }, [mensajes.length, enviando, activa, cargandoChat])

  function cambiarTema() {
    const nuevo = tema === 'oscuro' ? 'claro' : 'oscuro'
    setTema(nuevo)
    try { localStorage.setItem(CLAVE_TEMA, nuevo) } catch { /* sin almacenamiento */ }
  }

  function callar() { voces.current?.stop?.(); voces.current = null; setHablando(null) }

  function nueva() {
    callar(); setActiva(null); setMensajes([]); setError(null); setVerHistorial(false); setVerConfig(false)
  }

  async function abrir(id) {
    setVerConfig(false)
    if (id === activa) { setVerHistorial(false); return }
    callar(); setError(null); setActiva(id); setMensajes([]); setCargandoChat(true); setVerHistorial(false)
    try { setMensajes(await api.leer(id)) } catch (e) { setError(e.message) } finally { setCargandoChat(false) }
  }

  async function borrar(id) {
    if (!window.confirm('¿Borrar esta conversación? No se puede deshacer.')) return
    try {
      await api.borrar(id)
      setConvs((v) => v.filter((c) => c.id !== id))
      if (id === activa) nueva()
    } catch (e) { setError(e.message) }
  }

  async function enviar(forzado) {
    const msg = (forzado ?? texto).trim()
    if (!msg || enviando) return
    setError(null); setEnviando(true); setTexto('')
    setMensajes((m) => [...m, { id: 'pendiente', rol: 'user', texto: msg }])
    try {
      let id = activa
      if (!id) { id = (await api.crear()).id; setActiva(id) }
      const r = await api.enviar(id, msg)
      setMensajes((m) => [...m.filter((x) => x.id !== 'pendiente'), ...r.mensajes])
      setConvs((v) => [r.conversacion, ...v.filter((c) => c.id !== r.conversacion.id)])
    } catch (e) {
      setMensajes((m) => m.filter((x) => x.id !== 'pendiente'))
      setTexto(msg) // no se pierde lo escrito: se puede reintentar
      setError(e.message)
    } finally { setEnviando(false) }
  }

  async function leerEnVoz(m) {
    if (hablando === m.id) { callar(); return }
    callar(); setError(null); setHablando(m.id)
    try {
      voces.current = await hablar(m.texto, { onEnd: () => setHablando((h) => (h === m.id ? null : h)) })
    } catch (e) { setHablando(null); setError(e.message) }
  }

  async function alternarMicrofono() {
    setError(null)
    if (grabando) {
      setGrabando(false); setTranscribiendo(true)
      try {
        const t = await transcribir(await grabadora.current.stop())
        if (t) setTexto((x) => (x ? x + ' ' : '') + t)
      } catch (e) { setError(e.message) } finally { setTranscribiendo(false); grabadora.current = null }
      return
    }
    try { callar(); grabadora.current = await grabar(); setGrabando(true) } catch (e) { setError(e.message || 'No pude usar el micrófono.') }
  }

  function alTeclear(e) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); enviar() }
  }

  const vacio = !mensajes.length && !cargandoChat

  return (
    <div className={`${tema === 'oscuro' ? 'gm-oscuro' : 'gm-claro'} relative flex h-[calc(100dvh-4rem)] min-h-[480px] w-full shrink-0 grow-0 overflow-hidden bg-[var(--gm-bg)] text-[var(--gm-texto)]`}>
      {/* Historial de conversaciones */}
      <aside aria-label="Historial de conversaciones"
        className={`${verHistorial ? 'flex' : 'hidden'} absolute inset-y-0 left-0 z-20 w-64 shrink-0 flex-col border-r border-[var(--gm-borde)] bg-[var(--gm-panel)] sm:static sm:flex`}>
        <div className="p-3">
          <button type="button" onClick={nueva}
            className="flex h-10 w-full items-center justify-center gap-2 rounded-full border border-[var(--gm-borde)] bg-[var(--gm-bg)] text-[13px] font-medium transition hover:border-[var(--gm-acento)]">
            <Plus size={15} aria-hidden="true" /> Nueva conversación
          </button>
        </div>
        <p className="etiqueta px-4 pb-2 text-[10px] text-[var(--gm-suave)]">Historial</p>
        <ul className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
          {cargandoLista && <li className="px-3 py-2 text-xs text-[var(--gm-suave)]">Cargando…</li>}
          {!cargandoLista && !convs.length && <li className="px-3 py-2 text-xs text-[var(--gm-suave)]">Aún no hay conversaciones.</li>}
          {convs.map((c) => (
            <li key={c.id} className="group relative">
              <button type="button" onClick={() => abrir(c.id)} aria-current={c.id === activa ? 'true' : undefined}
                className={`block w-full truncate rounded-lg py-2 pl-3 pr-9 text-left text-[13px] transition ${c.id === activa ? 'bg-[var(--gm-burbuja)] font-medium' : 'hover:bg-[var(--gm-burbuja)]'}`}>
                {c.titulo}
              </button>
              <button type="button" onClick={() => borrar(c.id)} aria-label={`Borrar: ${c.titulo}`}
                className="absolute right-1.5 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-[var(--gm-suave)] opacity-0 transition hover:text-[#d93025] focus-visible:opacity-100 group-hover:opacity-100">
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
        {/* Configuración: al final del todo del historial. Hoy contiene "Contexto" (cómo es Gema contigo). */}
        <div className="shrink-0 border-t border-[var(--gm-borde)] p-2">
          <button type="button" onClick={() => { callar(); setVerConfig(true); setVerHistorial(false) }} aria-pressed={verConfig}
            className={`flex h-10 w-full items-center gap-2.5 rounded-lg px-3 text-[13px] transition ${verConfig ? 'bg-[var(--gm-burbuja)] font-medium' : 'text-[var(--gm-suave)] hover:bg-[var(--gm-burbuja)] hover:text-[var(--gm-texto)]'}`}>
            <Settings size={16} aria-hidden="true" /> Configuración
          </button>
        </div>
      </aside>
      {verHistorial && <button type="button" aria-label="Cerrar historial" onClick={() => setVerHistorial(false)} className="absolute inset-0 z-10 bg-black/30 sm:hidden" />}

      {/* Conversación */}
      <section className="flex min-h-0 min-w-0 flex-1 flex-col" aria-label="Conversación con Gemini">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[var(--gm-borde)] px-4">
          <div className="flex items-center gap-2.5">
            <button type="button" onClick={() => setVerHistorial((v) => !v)} aria-label="Abrir historial"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--gm-suave)] hover:bg-[var(--gm-burbuja)] sm:hidden">
              <Menu size={18} aria-hidden="true" />
            </button>
            <GeminiLogo size={22} />
            <span className="text-sm font-medium">Gemini</span>
            <span className="rounded-full border border-[var(--gm-borde)] bg-[var(--gm-panel)] px-2.5 py-0.5 text-[10px] font-medium tracking-wide text-[var(--gm-suave)]">3.1 Flash-Lite</span>
          </div>
          <button type="button" onClick={cambiarTema} aria-label={tema === 'oscuro' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--gm-suave)] transition hover:bg-[var(--gm-burbuja)] hover:text-[var(--gm-texto)]">
            {tema === 'oscuro' ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
          </button>
        </header>

        {verConfig ? <GeminiConfig api={apiContexto} onVolver={() => setVerConfig(false)} /> : (<>
        <div ref={lista} className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-8" aria-live="polite">
          {cargandoChat && <p className="text-center text-xs text-[var(--gm-suave)]">Cargando conversación…</p>}
          {vacio && (
            <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
              <GeminiLogo size={44} />
              <h2 className="mt-4 text-2xl font-medium tracking-tight sm:text-3xl">¿En qué te ayudo hoy?</h2>
              <p className="mt-2 text-sm text-[var(--gm-suave)]">Pregunta, pide ideas o redacta textos para tus publicaciones.</p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {SUGERENCIAS.map((s) => (
                  <button key={s} type="button" onClick={() => enviar(s)} disabled={enviando}
                    className="rounded-full border border-[var(--gm-borde)] bg-[var(--gm-panel)] px-3.5 py-2 text-[12px] text-[var(--gm-suave)] transition hover:border-[var(--gm-acento)] hover:text-[var(--gm-texto)] disabled:opacity-50">
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="mx-auto max-w-3xl space-y-4">
            {mensajes.map((m) => (
              <div key={m.id} className={`flex gap-2.5 ${m.rol === 'user' ? 'flex-row-reverse' : ''}`}>
                {m.rol !== 'user' && <div className="mt-1"><GeminiLogo size={20} /></div>}
                <div className={`flex min-w-0 max-w-[85%] flex-col ${m.rol === 'user' ? 'items-end' : 'items-start'}`}>
                  <div className={`whitespace-pre-wrap break-words rounded-2xl px-4 py-2.5 text-[14.5px] leading-relaxed ${m.rol === 'user' ? 'rounded-tr-md bg-[var(--gm-user)] text-white' : 'rounded-tl-md bg-[var(--gm-burbuja)]'}`}>
                    {m.texto}
                  </div>
                  {m.plan && (
                    <PlanGema key={m.plan.id} plan={m.plan} api={apiPlanes}
                      onPlan={(p) => setMensajes((ms) => ms.map((x) => (x.id === m.id ? { ...x, plan: p } : x)))} />
                  )}
                  {vozOk && m.rol !== 'user' && (
                    <button type="button" onClick={() => leerEnVoz(m)} aria-label={hablando === m.id ? 'Detener la voz' : 'Escuchar respuesta'}
                      className="mt-1 flex h-7 items-center gap-1.5 rounded-full px-2 text-[11px] text-[var(--gm-suave)] transition hover:bg-[var(--gm-burbuja)] hover:text-[var(--gm-texto)]">
                      {hablando === m.id ? <Square size={12} aria-hidden="true" /> : <Volume2 size={13} aria-hidden="true" />}
                      {hablando === m.id ? 'Detener' : 'Escuchar'}
                    </button>
                  )}
                </div>
              </div>
            ))}
            {enviando && (
              <div className="flex items-center gap-2.5" role="status">
                <GeminiLogo size={20} className="animate-pulse motion-reduce:animate-none" />
                <p className="text-sm text-[var(--gm-suave)]">Gemini está pensando…</p>
              </div>
            )}
            <div ref={fin} />
          </div>
        </div>

        <div className="shrink-0 px-4 pb-4 sm:px-8">
          <div className="mx-auto max-w-3xl">
            {error && <p role="alert" className="mb-2 rounded-lg border border-[#d93025]/50 px-3.5 py-2.5 text-xs text-[#d93025]">{error}</p>}
            <div className="flex items-end gap-2 rounded-3xl border border-[var(--gm-borde)] bg-[var(--gm-panel)] py-2 pl-5 pr-2 transition focus-within:border-[var(--gm-acento)]">
              <textarea value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={alTeclear} rows={1} maxLength={4000}
                aria-label="Mensaje para Gemini" placeholder={grabando ? 'Escuchando… pulsa el cuadro para terminar' : transcribiendo ? 'Transcribiendo…' : 'Escríbele a Gemini…'}
                className="max-h-40 min-h-[36px] flex-1 resize-none bg-transparent py-1.5 text-[14.5px] outline-none placeholder:text-[var(--gm-suave)]" />
              {vozOk && (
                <button type="button" onClick={alternarMicrofono} disabled={transcribiendo || enviando}
                  aria-label={grabando ? 'Terminar de grabar' : 'Hablar con el micrófono'}
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition disabled:opacity-40 ${grabando ? 'animate-pulse bg-[#d93025] text-white motion-reduce:animate-none' : 'text-[var(--gm-suave)] hover:bg-[var(--gm-burbuja)] hover:text-[var(--gm-texto)]'}`}>
                  {grabando ? <Square size={14} aria-hidden="true" /> : <Mic size={17} aria-hidden="true" />}
                </button>
              )}
              <button type="button" onClick={() => enviar()} disabled={!texto.trim() || enviando} aria-label="Enviar"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[var(--gm-acento)] text-[var(--gm-bg)] transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-35">
                <ArrowUp size={17} aria-hidden="true" />
              </button>
            </div>
            <p className="mt-2 text-center text-[10px] text-[var(--gm-suave)]">Gemini puede equivocarse. Revisa lo importante antes de publicar.</p>
          </div>
        </div>
        </>)}
      </section>
    </div>
  )
}
