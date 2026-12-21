import { useEffect, useMemo, useState } from 'react'
import { Bot, Workflow, Check, Code2, Copy, KeyRound, Pause, Pencil, Play, Plus, ShieldCheck, Trash2, TriangleAlert } from 'lucide-react'
import { Facebook, TikTok, YouTube } from '../components/Iconos.jsx'
import { useDemoEstado } from '../demoDb.js'
import { agentesReal } from '../api.js'
import TuAppMeta from './TuAppMeta.jsx'
import FlujoAgente from './FlujoAgente.jsx'
import DocsAgentes from './DocsAgentes.jsx'
import { CompraAgentes, PanelPlanAgentes } from '../components/PlanAgentes.jsx'

// Agentes (EN PRUEBAS, solo local): la persona conecta su propio agente de IA y le da acceso a sus grupos, a las skills,
// plantillas y procesos de Dedika, y a los permisos que ella elija (ver, crear, programar, mover, publicar).
// Con `real` (usuario de verdad) los agentes se guardan en la base por /api/agentes; en la prueba local (`real` falso) se guardan en la base local de prueba.
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const BOTON = 'inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50'
const BOTON_SUAVE = 'inline-flex h-10 items-center justify-center gap-2 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-navy transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const CAMPO = 'mt-1.5 h-11 w-full rounded-xl border border-edge bg-white px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

const PERMISOS = [
  { id: 'leer', titulo: 'Ver estadísticas y calendario', nota: 'Solo lectura de los grupos que le des.' },
  { id: 'crear', titulo: 'Crear y programar publicaciones', nota: 'Usa los videos de tu Drive (carpeta DEDIKA APP).' },
  { id: 'mover', titulo: 'Mover, editar y cancelar programadas', nota: 'Cambia fechas y textos de lo que todavía no sale.' },
  { id: 'flujos', titulo: 'Crear y manejar flujos', nota: 'Lo que se publica solo cada día. El número depende de tu plan.' },
  { id: 'conectar', titulo: 'Conectar sus páginas de Facebook', nota: 'Crea tu app de Meta contigo y deja tus páginas conectadas. Tú inicias sesión y autorizas.' },
  { id: 'youtube', titulo: 'Publicar en YouTube', nota: 'Con la cuenta de YouTube conectada a cada grupo.', red: 'youtube' },
  { id: 'tiktok', titulo: 'Publicar en TikTok', nota: 'Por el sistema oficial de TikTok. Tú fijas sus reglas abajo.', red: 'tiktok' },
  { id: 'facebook', titulo: 'Publicar en Facebook', nota: 'Modo desarrollador: solo con el token de tus propias páginas.', red: 'facebook' },
]
const PRIVACIDAD = [
  { id: 'PUBLIC_TO_EVERYONE', texto: 'Todos' },
  { id: 'FOLLOWER_OF_CREATOR', texto: 'Mis seguidores' },
  { id: 'MUTUAL_FOLLOW_FRIENDS', texto: 'Amigos' },
  { id: 'SELF_ONLY', texto: 'Solo yo' },
]
// De prueba: aquí irán las skills, plantillas y procesos reales de Dedika.
const BIBLIOTECA = [
  { id: 's1', tipo: 'Proceso', titulo: 'Cómo publicar en TikTok', nota: 'Reglas de Direct Post y qué decide siempre la persona.' },
  { id: 's2', tipo: 'Proceso', titulo: 'Programar una semana de contenido', nota: 'Reparto por grupo, horas y redes sin chocar.' },
  { id: 's3', tipo: 'Plantilla', titulo: 'Título y descripción para Reels y Shorts', nota: 'Estructura, longitud y etiquetas.' },
  { id: 's4', tipo: 'Skill', titulo: 'Revisión semanal de estadísticas', nota: 'Qué mirar y cómo resumirlo.' },
  { id: 'conectar-facebook', tipo: 'Skill', titulo: 'Conectar tu Facebook', nota: 'Tu agente te guia para crear tu app de Meta y conectar tus paginas con su token.', requiere: 'conectar' },
  { id: 's5', tipo: 'Skill', titulo: 'Mover programadas sin perder el orden', nota: 'Cambios de fecha con el calendario a la vista.' },
]

// Lo que la pantalla llama «permiso» y lo que guarda el servidor (app/agentes.py: PERMISOS).
const A_SERVIDOR = { leer: ['leer', 'estadisticas'], crear: ['crear', 'programar'], mover: ['mover'], flujos: ['flujos'], conectar: ['conectar'], youtube: ['publicar_youtube'], tiktok: ['publicar_tiktok'], facebook: ['publicar_facebook'] }
const DE_SERVIDOR = { leer: 'leer', crear: 'crear', mover: 'mover', flujos: 'flujos', conectar: 'conectar', publicar_youtube: 'youtube', publicar_tiktok: 'tiktok', publicar_facebook: 'facebook' }
function deServidor(a) {
  const { skills = [], ...redes } = a.config || {}
  return { id: a.id, nombre: a.nombre, activo: a.estado === 'activa', grupos: a.grupos || [], permisos: [...new Set((a.permisos || []).map((p) => DE_SERVIDOR[p]).filter(Boolean))], config: redes, skills }
}
function cuandoServidor(iso) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('es-MX', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}
const textoActividad = (x) => `«${x.agente}»: ${x.accion}${x.resultado && x.resultado !== 'ok' ? ` (${x.resultado})` : ''}${x.detalle ? ` · ${x.detalle}` : ''}`

function Insignia({ red }) {
  if (red === 'facebook') return <span className="text-[#1877f2]" title="Facebook"><Facebook size={16} /></span>
  if (red === 'youtube') return <span className="text-[#ff0000]" title="YouTube"><YouTube size={16} /></span>
  return <span className="flex h-4 w-4 items-center justify-center rounded-full bg-black text-white" title="TikTok"><TikTok size={10} /></span>
}

function generarToken() {
  const b = new Uint8Array(24)
  window.crypto.getRandomValues(b)
  return 'dk_ag_' + Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
}

// En http por IP de la red local el portapapeles moderno no está disponible: se usa el método clásico.
async function copiar(texto) {
  try { await navigator.clipboard.writeText(texto); return true } catch { /* sigue con el método clásico */ }
  try {
    const t = document.createElement('textarea')
    t.value = texto; t.style.position = 'fixed'; t.style.opacity = '0'
    document.body.appendChild(t); t.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(t)
    return ok
  } catch { return false }
}

function Interruptor({ marcado, onChange, titulo, nota, red, deshabilitado }) {
  return (
    <label className={`flex items-start gap-3 rounded-xl border border-edge p-3 ${deshabilitado ? 'opacity-50' : 'cursor-pointer hover:bg-canvas'}`}>
      <input type="checkbox" checked={marcado} disabled={deshabilitado} onChange={(e) => onChange(e.target.checked)} className="mt-1 h-4 w-4 accent-[var(--color-brand)]" />
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2 text-sm font-semibold text-navy">{red && <Insignia red={red} />}{titulo}</span>
        <span className="mt-0.5 block text-xs text-slate">{nota}</span>
      </span>
    </label>
  )
}

const NOMBRE_RED = { facebook: 'Facebook', youtube: 'YouTube', tiktok: 'TikTok' }
// Topes por plan (de pago; se conectan al cobro después): free 1, pro 3, max de 3 a 10. Por ahora la prueba tiene el máximo.
// Deben coincidir con app/agentes.py (TOPE_PLAN / PLAN_ACTUAL).
const TOPE_PLAN = { free: 1, pro: 3, max: 10 }
const PLAN_ACTUAL = 'max'
const TOPE_DIA = { facebook: TOPE_PLAN[PLAN_ACTUAL], youtube: TOPE_PLAN[PLAN_ACTUAL], tiktok: TOPE_PLAN[PLAN_ACTUAL] }
const PRIVACIDAD_YT = [{ id: 'private', texto: 'Privado' }, { id: 'unlisted', texto: 'No listado' }, { id: 'public', texto: 'Público' }]
const TITULO_PASO = { basico: 'Nombre y grupos', permisos: 'Qué puede hacer', facebook: 'Reglas de Facebook', youtube: 'Reglas de YouTube', tiktok: 'Reglas de TikTok', skills: 'Skills y plantillas', resumen: 'Revisa y crea' }

function CampoMaximo({ red, valor, onChange }) {
  return (
    <>
      <label className="mt-4 block text-sm font-medium text-navy" htmlFor={`ag-max-${red}`}>Máximo de publicaciones por día en {NOMBRE_RED[red]}</label>
      <input id={`ag-max-${red}`} type="number" min={1} max={TOPE_DIA[red]} value={valor} onChange={(e) => onChange(e.target.value)} className={`${CAMPO} sm:w-40`} />
      <p className="mt-1 text-xs text-slate">De 1 a {TOPE_DIA[red]}. Es el tope de tu plan; tu agente no puede pasarse.</p>
    </>
  )
}

function FormularioNuevo({ grupos, ocupados = new Map(), permisosOk = null, onCrear, onCancelar }) {
  const [paso, setPaso] = useState(0)
  const [nombre, setNombre] = useState('')
  const [gruposSel, setGruposSel] = useState([])
  const [permisos, setPermisos] = useState(['leer'])
  const [fb, setFb] = useState({ max: '3' })
  const [yt, setYt] = useState({ privacidad: 'private', max: '3' })
  const [tt, setTt] = useState({ privacidad: '', comentarios: false, duo: false, stitch: false, consentimiento: false, max: '3' })
  const [skillsSel, setSkillsSel] = useState([])
  const [error, setError] = useState(null)
  const [guardando, setGuardando] = useState(false)

  const redes = ['facebook', 'youtube', 'tiktok'].filter((r) => permisos.includes(r))
  const pasos = ['basico', 'permisos', ...redes, 'skills', 'resumen']
  const actual = pasos[paso]
  const ultimo = paso === pasos.length - 1
  const alternar = (lista, set, id) => set(lista.includes(id) ? lista.filter((x) => x !== id) : [...lista, id])
  const maximoValido = (red, v) => { const n = Number(v); return Number.isInteger(n) && n >= 1 && n <= TOPE_DIA[red] }

  function validar(que) {
    if (que === 'basico') {
      if (!nombre.trim()) return 'Ponle un nombre a tu agente.'
      if (!gruposSel.length) return 'Elige al menos un grupo al que pueda entrar.'
    }
    if (que === 'permisos' && !permisos.length) return 'Elige al menos una cosa que pueda hacer.'
    if (que === 'facebook' && !maximoValido('facebook', fb.max)) return `El máximo diario de Facebook va de 1 a ${TOPE_DIA.facebook}.`
    if (que === 'youtube' && !maximoValido('youtube', yt.max)) return `El máximo diario de YouTube va de 1 a ${TOPE_DIA.youtube}.`
    if (que === 'tiktok') {
      if (!tt.privacidad) return 'Para TikTok elige quién puede ver sus videos.'
      if (!maximoValido('tiktok', tt.max)) return `El máximo diario de TikTok va de 1 a ${TOPE_DIA.tiktok}.`
      if (!tt.consentimiento) return 'Para TikTok debes aceptar el aviso de consentimiento.'
    }
    return null
  }

  function siguiente() {
    const e = validar(actual)
    if (e) return setError(e)
    setError(null)
    setPaso((p) => p + 1)
  }
  function atras() { setError(null); setPaso((p) => Math.max(0, p - 1)) }

  async function enviar(e) {
    e.preventDefault()
    if (!ultimo) return siguiente()
    const fallo = pasos.slice(0, -1).map(validar).find(Boolean)
    if (fallo) return setError(fallo)
    const config = {}
    if (redes.includes('facebook')) config.facebook = { max_por_dia: Number(fb.max) }
    if (redes.includes('youtube')) config.youtube = { privacidad: yt.privacidad, max_por_dia: Number(yt.max) }
    if (redes.includes('tiktok')) config.tiktok = { privacidad: tt.privacidad, comentarios: tt.comentarios, duo: tt.duo, stitch: tt.stitch, consentimiento: true, max_por_dia: Number(tt.max), aprobacion: true }
    setGuardando(true)
    const mensaje = await onCrear({ nombre: nombre.trim(), grupos: gruposSel, permisos, config, skills: skillsSel })
    setGuardando(false)
    if (mensaje) setError(mensaje)
  }

  return (
    <form onSubmit={enviar} className={`${TARJETA} mt-6`} aria-label="Conectar un agente">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate">Paso {paso + 1} de {pasos.length}</p>
      <div className="mt-2 flex gap-1.5" aria-hidden="true">
        {pasos.map((p, i) => <span key={p} className={`h-1.5 flex-1 rounded-full ${i <= paso ? 'bg-brand' : 'bg-edge'}`} />)}
      </div>
      <h2 className="mt-4 text-lg font-semibold text-navy">{TITULO_PASO[actual]}</h2>

      {actual === 'basico' && (
        <>
          <label className="mt-4 block text-sm font-medium text-navy" htmlFor="ag-nombre">Nombre de tu agente</label>
          <input id="ag-nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={40} placeholder="Ej. Mi agente de contenido" className={CAMPO} />
          <p className="mt-5 text-sm font-medium text-navy">Grupos a los que puede entrar</p>
          <p className="mt-1 text-xs text-slate">Cada grupo solo puede tener un agente. Los grupos que ya tienen uno no se pueden elegir.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {grupos.length === 0 && <p className="text-sm text-slate">Aún no tienes grupos. Crea uno primero.</p>}
            {grupos.map((g) => {
              const dueno = ocupados.get(g.id)
              return (
                <button key={g.id} type="button" disabled={!!dueno} aria-pressed={gruposSel.includes(g.id)} onClick={() => alternar(gruposSel, setGruposSel, g.id)}
                  title={dueno ? `Ya tiene un agente: «${dueno}»` : undefined}
                  className={`h-10 max-w-[18rem] truncate rounded-full border px-4 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:cursor-not-allowed disabled:opacity-50 ${gruposSel.includes(g.id) ? 'border-brand bg-brand text-white' : 'border-edge bg-white text-navy hover:bg-canvas'}`}>
                  {g.nombre}{dueno ? ` · ya tiene agente` : ''}
                </button>
              )
            })}
          </div>
          {grupos.length > 0 && grupos.every((g) => ocupados.has(g.id)) && <p className="mt-3 text-sm text-slate">Todos tus grupos ya tienen un agente. Crea otro grupo o revoca un acceso para liberar uno.</p>}
        </>
      )}

      {actual === 'permisos' && (
        <>
          <p className="mt-1 text-sm text-slate">Marca solo lo que quieras que haga. Por cada red de publicación que elijas, el siguiente paso te pedirá sus reglas.</p>
          <div className="mt-4 grid gap-2 md:grid-cols-2">
            {PERMISOS.filter((p) => !permisosOk || (A_SERVIDOR[p.id] || []).every((s) => permisosOk.includes(s))).map((p) => (
              <Interruptor key={p.id} marcado={permisos.includes(p.id)} onChange={() => alternar(permisos, setPermisos, p.id)} titulo={p.titulo} nota={p.nota} red={p.red} />
            ))}
          </div>
        </>
      )}

      {actual === 'facebook' && (
        <>
          <p className="mt-1 flex items-start gap-2 rounded-xl bg-brand-soft p-3 text-xs leading-relaxed text-navy">
            <TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
            Facebook todavía no está verificado para iniciar sesión con cualquier página, así que funciona solo con el token de las páginas de las que eres dueño o administrador.
          </p>
          <CampoMaximo red="facebook" valor={fb.max} onChange={(v) => setFb({ ...fb, max: v })} />
        </>
      )}

      {actual === 'youtube' && (
        <>
          <label className="mt-3 block text-sm font-medium text-navy" htmlFor="ag-yt-priv">Privacidad de los videos que suba</label>
          <select id="ag-yt-priv" value={yt.privacidad} onChange={(e) => setYt({ ...yt, privacidad: e.target.value })} className={CAMPO}>
            {PRIVACIDAD_YT.map((o) => <option key={o.id} value={o.id}>{o.texto}</option>)}
          </select>
          <p className="mt-1 text-xs text-slate">Empieza en «Privado» si quieres revisar antes de que alguien lo vea.</p>
          <CampoMaximo red="youtube" valor={yt.max} onChange={(v) => setYt({ ...yt, max: v })} />
        </>
      )}

      {actual === 'tiktok' && (
        <fieldset className="mt-3">
          <legend className="sr-only">Reglas de TikTok para este agente</legend>
          <p className="text-xs leading-relaxed text-slate">TikTok pide que la persona decida cómo se publica. Lo fijas tú aquí y el agente lo respeta en cada publicación. Además, tú apruebas cada video antes de que salga.</p>
          <label className="mt-3 block text-sm font-medium text-navy" htmlFor="ag-priv">Quién puede ver sus videos</label>
          <select id="ag-priv" value={tt.privacidad} onChange={(e) => setTt({ ...tt, privacidad: e.target.value })} className={CAMPO}>
            <option value="">Elige una opción…</option>
            {PRIVACIDAD.map((o) => <option key={o.id} value={o.id}>{o.texto}</option>)}
          </select>
          <div className="mt-3 grid gap-2 sm:grid-cols-3">
            <Interruptor marcado={tt.comentarios} onChange={(v) => setTt({ ...tt, comentarios: v })} titulo="Comentarios" nota={tt.comentarios ? 'Encendido: la gente podrá comentar tus videos y recibirás esos comentarios.' : 'Apagado: nadie podrá comentar tus videos. Enciéndelo si quieres recibir comentarios.'} />
            <Interruptor marcado={tt.duo} onChange={(v) => setTt({ ...tt, duo: v })} titulo="Dúo" nota={tt.duo ? 'Encendido: otras personas podrán grabar su video al lado del tuyo.' : 'Apagado: nadie podrá hacer un Dúo con tus videos. Enciéndelo si quieres que lo hagan.'} />
            <Interruptor marcado={tt.stitch} onChange={(v) => setTt({ ...tt, stitch: v })} titulo="Stitch" nota={tt.stitch ? 'Encendido: otras personas podrán usar un pedazo de tu video dentro del suyo.' : 'Apagado: nadie podrá usar partes de tus videos. Enciéndelo si quieres que lo hagan.'} />
          </div>
          <p className="mt-2 text-xs leading-relaxed text-slate">Tú decides: todo empieza apagado y solo se enciende si tú lo marcas.</p>
          <CampoMaximo red="tiktok" valor={tt.max} onChange={(v) => setTt({ ...tt, max: v })} />
          <label className="mt-4 flex cursor-pointer items-start gap-3 text-xs leading-relaxed text-navy">
            <input type="checkbox" checked={tt.consentimiento} onChange={(e) => setTt({ ...tt, consentimiento: e.target.checked })} className="mt-0.5 h-4 w-4 accent-[var(--color-brand)]" />
            <span>Entiendo que mi agente publicará en mi cuenta de TikTok con estas reglas y acepto las condiciones de TikTok para publicar contenido desde una app.</span>
          </label>
        </fieldset>
      )}

      {actual === 'skills' && (
        <>
          <p className="mt-1 text-sm text-slate">Skills, plantillas y procesos de Dedika que tu agente podrá leer para trabajar mejor. Es opcional: elige solo los que quieras. Estas son de prueba; aquí irán las reales.</p>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {BIBLIOTECA.filter((b) => !b.requiere || permisos.includes(b.requiere)).map((b) => (
              <Interruptor key={b.id} marcado={skillsSel.includes(b.id)} onChange={() => alternar(skillsSel, setSkillsSel, b.id)} titulo={`${b.titulo} · ${b.tipo}`} nota={b.nota} />
            ))}
          </div>
        </>
      )}

      {actual === 'resumen' && (
        <dl className="mt-3 space-y-3 text-sm">
          <div><dt className="text-xs font-medium text-slate">Agente</dt><dd className="text-navy">{nombre.trim()}</dd></div>
          <div><dt className="text-xs font-medium text-slate">Grupos</dt><dd className="text-navy">{gruposSel.map((id) => grupos.find((g) => g.id === id)?.nombre || 'Grupo').join(' · ')}</dd></div>
          <div><dt className="text-xs font-medium text-slate">Puede</dt><dd className="text-navy">{permisos.map((id) => PERMISOS.find((p) => p.id === id)?.titulo || id).join(' · ')}</dd></div>
          {redes.includes('facebook') && <div><dt className="text-xs font-medium text-slate">Facebook</dt><dd className="text-navy">Hasta {fb.max} por día · solo tus páginas</dd></div>}
          {redes.includes('youtube') && <div><dt className="text-xs font-medium text-slate">YouTube</dt><dd className="text-navy">{PRIVACIDAD_YT.find((o) => o.id === yt.privacidad)?.texto} · hasta {yt.max} por día</dd></div>}
          {redes.includes('tiktok') && <div><dt className="text-xs font-medium text-slate">TikTok</dt><dd className="text-navy">{PRIVACIDAD.find((o) => o.id === tt.privacidad)?.texto} · comentarios {tt.comentarios ? 'sí' : 'no'} · dúo {tt.duo ? 'sí' : 'no'} · stitch {tt.stitch ? 'sí' : 'no'} · hasta {tt.max} por día · tú apruebas cada video</dd></div>}
          <div><dt className="text-xs font-medium text-slate">Aprende con</dt><dd className="text-navy">{skillsSel.length ? skillsSel.map((id) => BIBLIOTECA.find((b) => b.id === id)?.titulo || id).join(' · ') : 'Nada por ahora'}</dd></div>
          <p className="text-xs text-slate">Al crear el acceso verás la llave una sola vez.</p>
        </dl>
      )}

      {error && <p role="alert" className="mt-4 text-sm text-rec">{error}</p>}
      <div className="mt-6 flex flex-wrap gap-3">
        {paso > 0 && <button type="button" onClick={atras} className={BOTON_SUAVE}>Atrás</button>}
        {ultimo
          ? <button type="submit" disabled={guardando} className={BOTON}><KeyRound size={18} aria-hidden="true" />{guardando ? 'Creando…' : 'Crear acceso'}</button>
          : <button type="submit" className={BOTON}>Siguiente</button>}
        <button type="button" onClick={onCancelar} className={BOTON_SUAVE}>Cancelar</button>
      </div>
    </form>
  )
}

function AccesoNuevo({ nuevo, onListo, prueba }) {
  const [copiado, setCopiado] = useState(null)   // qué se copió último: 'llave' | 'direccion' | 'encabezado' | 'todo'
  const base = `${window.location.origin}/api/agente/v1`
  const encabezado = `Authorization: Bearer ${nuevo.token}`
  const todo = `Dirección de Dedika: ${base}\n${encabezado}`
  const copiarCampo = async (clave, texto) => { setCopiado((await copiar(texto)) ? clave : null) }
  const Fila = ({ clave, titulo, texto, nota }) => (
    <div className="mt-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate">{titulo}</p>
      <div className="mt-1 flex flex-col gap-2 sm:flex-row">
        <code className="block min-w-0 flex-1 break-all rounded-xl bg-canvas px-3 py-3 font-mono text-xs text-navy">{texto}</code>
        <button type="button" onClick={() => copiarCampo(clave, texto)} className={BOTON_SUAVE} aria-label={`Copiar ${titulo.toLowerCase()}`}>
          {copiado === clave ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copiado === clave ? 'Copiado' : 'Copiar'}
        </button>
      </div>
      {nota && <p className="mt-1 text-xs text-slate">{nota}</p>}
    </div>
  )
  return (
    <section className={`${TARJETA} mt-6 border-brand`} aria-label="Acceso creado">
      <h2 className="flex items-center gap-2 text-lg font-semibold text-navy"><ShieldCheck size={20} aria-hidden="true" />Acceso creado para «{nuevo.nombre}»</h2>
      <p className="mt-2 text-sm text-slate">Para conectar tu agente necesita estos datos. Cada uno tiene su botón para copiarlo. <strong className="text-navy">La llave se muestra una sola vez</strong>: si la pierdes, revoca el acceso y crea otro.</p>
      {Fila({ clave: 'llave', titulo: 'Llave', texto: nuevo.token, nota: 'Es la contraseña de tu agente. No la compartas con nadie más.' })}
      {Fila({ clave: 'direccion', titulo: 'Dirección de Dedika', texto: base, nota: 'A dónde se conecta tu agente.' })}
      {Fila({ clave: 'encabezado', titulo: 'Encabezado', texto: encabezado, nota: 'Ya lleva tu llave puesta: tu agente lo manda en cada petición para identificarse.' })}
      <button type="button" onClick={() => copiarCampo('todo', todo)} className={`${BOTON_SUAVE} mt-4`}>
        {copiado === 'todo' ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copiado === 'todo' ? 'Todo copiado' : 'Copiar dirección y encabezado'}
      </button>
      {prueba && <p className="mt-2 text-xs text-slate">Es una llave de prueba: la API de agentes todavía no existe, así que esta llave no abre nada real.</p>}
      <button type="button" onClick={onListo} className={`${BOTON} mt-5`}>Listo, ya la copié</button>
    </section>
  )
}

// Qué rutas de la API puede usar un agente según sus permisos (el detalle completo está en la pestaña Documentación).
const RUTAS_API = [
  ['GET', '/ping', null, 'Comprueba que la llave funciona'],
  ['GET', '/yo', null, 'Dice qué puede hacer este agente'],
  ['GET', '/skills', null, 'Lista las skills que puede leer'],
  ['GET', '/grupos/{grupo_id}/publicaciones', 'leer', 'Ver sus publicaciones y su estado'],
  ['GET', '/grupos/{grupo_id}/videos/{red}', 'leer', 'Ver los videos del canal o la página'],
  ['POST', '/grupos/{grupo_id}/publicaciones', 'crear', 'Publicar o programar un video de Drive'],
  ['PATCH', '/grupos/{grupo_id}/publicaciones/{red}/{post_id}', 'mover', 'Cambiar la fecha de una programada'],
  ['GET', '/grupos/{grupo_id}/estadisticas', 'estadisticas', 'Ver las estadísticas guardadas'],
  ['GET', '/flujos', 'flujos', 'Ver y manejar sus flujos'],
  ['GET', '/facebook/app', 'conectar', 'Conectar tu app y tus páginas de Facebook'],
]

// Panel «Ver API» de un agente ya creado: dirección, encabezado y rutas. La llave NO se puede mostrar otra vez (solo se guarda su huella).
function ApiAgente({ agente, nombreGrupo, onDocs }) {
  const [copiado, setCopiado] = useState(null)
  const base = `${window.location.origin}/api/agente/v1`
  const encabezado = 'Authorization: Bearer TU_LLAVE'
  const permisos = new Set((agente.permisos || []).flatMap((p) => A_SERVIDOR[p] || []))
  const rutas = RUTAS_API.filter((r) => !r[2] || permisos.has(r[2]))
  const copiarCampo = async (clave, texto) => { setCopiado((await copiar(texto)) ? clave : null) }
  const Dato = ({ clave, titulo, texto }) => (
    <div className="mt-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate">{titulo}</p>
      <div className="mt-1 flex gap-2">
        <code className="block min-w-0 flex-1 break-all rounded-xl bg-canvas px-3 py-2.5 font-mono text-xs text-navy">{texto}</code>
        <button type="button" onClick={() => copiarCampo(clave, texto)} className={BOTON_SUAVE} aria-label={`Copiar ${titulo.toLowerCase()}`}>
          {copiado === clave ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}{copiado === clave ? 'Copiado' : 'Copiar'}
        </button>
      </div>
    </div>
  )
  return (
    <div className="mt-4 rounded-xl border border-edge p-4" role="region" aria-label={`API de ${agente.nombre}`}>
      <p className="flex items-center gap-2 text-sm font-semibold text-navy"><Code2 size={16} aria-hidden="true" />API de «{agente.nombre}»</p>
      {Dato({ clave: 'direccion', titulo: 'Dirección de Dedika', texto: base })}
      {Dato({ clave: 'encabezado', titulo: 'Encabezado', texto: encabezado })}
      <p className="mt-2 text-xs text-slate"><strong className="text-navy">La llave no se puede volver a mostrar</strong>: por seguridad solo se ve al crear el acceso. Si la perdiste, revoca este acceso y crea otro con los mismos permisos.</p>
      {(agente.grupos || []).length > 0 && (
        <>
          <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate">ID de cada grupo (va en lugar de {'{grupo_id}'})</p>
          <ul className="mt-1 space-y-1.5">
            {agente.grupos.map((g) => (
              <li key={g} className="flex flex-wrap items-center gap-2 text-xs text-navy">
                <span className="font-medium">{nombreGrupo(g)}</span>
                <code className="break-all rounded-lg bg-canvas px-2 py-1 font-mono">{g}</code>
                <button type="button" onClick={() => copiarCampo(`g-${g}`, String(g))} className="text-brand underline" aria-label={`Copiar el ID de ${nombreGrupo(g)}`}>{copiado === `g-${g}` ? 'Copiado' : 'Copiar'}</button>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate">Lo que puede usar este agente</p>
      <ul className="mt-1 divide-y divide-edge">
        {rutas.map(([metodo, ruta, , nota]) => (
          <li key={metodo + ruta} className="py-2 text-xs">
            <p className="break-all font-mono text-navy"><span className="mr-2 font-semibold text-brand">{metodo}</span>{ruta}</p>
            <p className="mt-0.5 text-slate">{nota}</p>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-slate">Las rutas van después de la dirección. Los permisos y la red de cada petición (publicar, programar en cada red) están explicados en la documentación.</p>
      <button type="button" onClick={onDocs} className={`${BOTON_SUAVE} mt-3`}>Ver la documentación completa</button>
    </div>
  )
}

const ahora = () => new Date().toLocaleString('es-MX', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export default function Agentes({ grupos = [], cargando = false, real = false, onCrearGrupo, driveApi, cuentasDrive = [], geminiListo = false, onIrGemini, onIrDrive }) {
  const [agentes, setAgentes] = useDemoEstado('prueba.agentes', [], !real)
  const [abierto, setAbierto] = useState(false)
  const [pestana, setPestana] = useState('agentes')   // 'agentes' | 'docs' (documentación de la API)
  const [flujoDe, setFlujoDe] = useState(null)   // id del agente cuyos flujos se están viendo (sub-pantalla)
  const [flujos, setFlujos] = useDemoEstado('prueba.agentes.flujos', [], !real)
  const [cupoFlujos, setCupoFlujos] = useState(null)         // usuario real: {plan, max, creados, restantes} del agente abierto
  const [abriendoFlujos, setAbriendoFlujos] = useState(null)  // id del agente cuyos flujos se estan trayendo de la base
  const sinGrupos = !cargando && grupos.length === 0   // sin grupos no hay a dónde dar acceso: primero se crea uno
  const [nuevo, setNuevo] = useState(null)
  const [revocando, setRevocando] = useState(null)
  const [editando, setEditando] = useState(null)   // {id, topes:{red:'n'}, error, guardando}: edición del tope diario de un agente
  const [verApi, setVerApi] = useState(null)   // id del agente cuyo panel «Ver API» está abierto
  const [registro, setRegistro] = useDemoEstado('prueba.agentes.actividad', [], !real)
  const [cargandoAg, setCargandoAg] = useState(real)
  const [permisosOk, setPermisosOk] = useState(null)           // usuario real: permisos que el servidor ofrece a esta cuenta (null = todos, prueba local)
  const [errorApi, setErrorApi] = useState(null)
  const [plan, setPlan] = useState(null)             // usuario real: plan de pago de Agentes ({estado, exento, capacidad, usados, ...})
  const [precios, setPrecios] = useState(null)
  const [avisoPago, setAvisoPago] = useState(null)   // {ok, texto} al volver de Stripe

  // Usuario real: los agentes y su actividad vienen de la base (nada se guarda en el navegador).
  async function cargarReal() {
    const [lista, actividad] = await Promise.all([agentesReal.listar(), agentesReal.actividad()])
    setPlan(lista.plan || null)
    setPrecios(lista.precios || null)
    setAgentes(lista.agentes.filter((a) => a.estado !== 'revocada').map(deServidor))
    setPermisosOk((lista.permisos || []).map((x) => x.id))
    setRegistro(actividad.map((x) => ({ cuando: cuandoServidor(x.creado), texto: textoActividad(x) })))
    setErrorApi(null)
  }
  useEffect(() => {
    if (!real) return
    cargarReal().catch((e) => setErrorApi(e.message || 'No pude cargar tus agentes.')).finally(() => setCargandoAg(false))
  }, [real]) // eslint-disable-line react-hooks/exhaustive-deps
  // Stripe devuelve a /cuenta?agentes=ok al pagar: el plan lo activa el aviso de Stripe al servidor (puede tardar unos segundos), asi que se espera.
  useEffect(() => {
    if (!real) return undefined
    const retorno = new URLSearchParams(window.location.search).get('agentes')
    if (retorno !== 'ok' && retorno !== 'cancelado') return undefined
    window.history.replaceState(null, '', window.location.pathname)
    if (retorno === 'cancelado') { setAvisoPago({ ok: false, texto: 'Cancelaste el pago: no se cobró nada.' }); return undefined }
    setAvisoPago({ ok: true, texto: 'Pago recibido. Estamos activando tu plan…' })
    let vueltas = 0
    const t = setInterval(async () => {
      vueltas += 1
      try {
        const lista = await agentesReal.listar()
        if (lista.plan?.estado === 'activo') { clearInterval(t); setAvisoPago(null); await cargarReal(); return }
      } catch { /* se reintenta en la siguiente vuelta */ }
      if (vueltas >= 20) { clearInterval(t); setAvisoPago({ ok: false, texto: 'Tu pago se está procesando. Si en unos minutos no se activa, escríbenos.' }) }
    }, 2000)
    return () => clearInterval(t)
  }, [real]) // eslint-disable-line react-hooks/exhaustive-deps
  const sinPlan = real && !!plan && !plan.exento && plan.estado !== 'activo'   // sin plan: se ven sus agentes, pero hay que activarlo para usarlos
  const nombreGrupo = useMemo(() => { const m = new Map(grupos.map((g) => [g.id, g.nombre])); return (id) => m.get(id) || 'Grupo' }, [grupos])
  const ocupados = useMemo(() => { const m = new Map(); agentes.forEach((a) => (a.grupos || []).forEach((g) => m.set(g, a.nombre))); return m }, [agentes])   // un grupo = un agente
  const titulo = (id) => PERMISOS.find((p) => p.id === id)?.titulo || id

  async function crear(datos) {
    if (datos.grupos.some((g) => ocupados.has(g))) return 'Alguno de esos grupos ya tiene un agente.'   // un grupo solo puede tener un agente
    if (real) {
      try {
        const config = datos.skills.length ? { ...datos.config, skills: datos.skills } : datos.config
        const j = await agentesReal.crear({ nombre: datos.nombre, grupos: datos.grupos, permisos: datos.permisos.flatMap((p) => A_SERVIDOR[p] || []), config })
        setNuevo({ nombre: j.agente.nombre, token: j.llave })
        setAbierto(false)
        await cargarReal().catch(() => {})
        return null
      } catch (e) { return e.message || 'No pude crear el acceso.' }
    }
    const id = 'a' + Date.now()
    setAgentes((a) => [...a, { id, nombre: datos.nombre, activo: true, grupos: datos.grupos, permisos: datos.permisos, config: datos.config, skills: datos.skills || [] }])
    setRegistro((r) => [{ cuando: ahora(), texto: `Creaste el acceso de «${datos.nombre}»` }, ...r])
    setNuevo({ nombre: datos.nombre, token: generarToken() })
    setAbierto(false)
    return null
  }
  // Usuario real: trae de la base los flujos del agente y abre la sub-pantalla (en la prueba local ya estan en la base local).
  async function abrirFlujos(id) {
    setAbriendoFlujos(id); setErrorApi(null)
    try {
      const j = await agentesReal.flujos(id)
      setFlujos((l) => [...l.filter((f) => f.agenteId !== id), ...j.flujos.map((f) => ({ ...f, agenteId: id }))])
      setCupoFlujos(j.cupo)
      setFlujoDe(id)
    } catch (e) { setErrorApi(e.message || 'No pude traer los flujos de este agente.') }
    setAbriendoFlujos(null)
  }
  async function alternarActivo(id) {
    if (real) {
      try { await agentesReal.cambiar(id, { activo: !agentes.find((x) => x.id === id)?.activo }); await cargarReal() } catch (e) { setErrorApi(e.message || 'No pude cambiarlo.') }
      return
    }
    setAgentes((a) => a.map((x) => (x.id === id ? { ...x, activo: !x.activo } : x)))
  }
  // Editar el tope diario de publicaciones por red de un agente (el servidor lo vuelve a validar contra el tope de tu plan).
  function empezarEditar(a) {
    const topes = {}
    Object.entries(a.config || {}).forEach(([red, c]) => { if (c && typeof c === 'object' && !Array.isArray(c)) topes[red] = String(c.max_por_dia || '') })
    setEditando({ id: a.id, topes, error: null, guardando: false })
  }
  async function guardarEdicion(a) {
    const redes = Object.keys(editando.topes)
    for (const red of redes) {
      const n = Number(editando.topes[red])
      const tope = TOPE_DIA[red] || TOPE_PLAN[PLAN_ACTUAL]
      if (editando.topes[red] === '' || !Number.isInteger(n) || n < 1 || n > tope) {
        setEditando((e) => ({ ...e, error: `El máximo diario de ${NOMBRE_RED[red] || red} va de 1 a ${tope}.` }))
        return
      }
    }
    const config = {}
    redes.forEach((red) => { config[red] = { ...a.config[red], max_por_dia: Number(editando.topes[red]) } })
    if (real) {
      setEditando((e) => ({ ...e, guardando: true, error: null }))
      try { await agentesReal.cambiar(a.id, { config }); await cargarReal(); setEditando(null) }
      catch (err) { setEditando((e) => ({ ...e, guardando: false, error: err.message || 'No pude guardar el cambio.' })) }
      return
    }
    setAgentes((l) => l.map((x) => (x.id === a.id ? { ...x, config: { ...x.config, ...config } } : x)))
    setRegistro((r) => [{ cuando: ahora(), texto: `Cambiaste el tope diario de «${a.nombre}»` }, ...r])
    setEditando(null)
  }
  async function revocar(id) {
    if (real) {
      try { await agentesReal.revocar(id); await cargarReal() } catch (e) { setErrorApi(e.message || 'No pude revocar el acceso.') }
      setRevocando(null)
      return
    }
    const a = agentes.find((x) => x.id === id)
    setAgentes((l) => l.filter((x) => x.id !== id))
    setFlujos((l) => l.filter((f) => f.agenteId !== id))
    setRegistro((r) => [{ cuando: ahora(), texto: `Revocaste el acceso de «${a?.nombre}»` }, ...r])
    setRevocando(null)
  }

  const agenteFlujo = flujoDe && agentes.find((x) => x.id === flujoDe)
  if (agenteFlujo) {
    return <FlujoAgente agente={agenteFlujo} grupos={grupos} flujos={flujos} setFlujos={setFlujos} real={real} cupo={cupoFlujos} setCupo={setCupoFlujos} driveApi={driveApi} cuentasDrive={cuentasDrive}
      geminiListo={geminiListo} onIrGemini={onIrGemini} onIrDrive={onIrDrive} onVolver={() => setFlujoDe(null)} />
  }

  return (
    <div className="w-full px-4 pb-14 pt-3 sm:px-8">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-3xl font-semibold tracking-tight text-navy sm:text-4xl">Agentes</h1>
        <span className="rounded-full bg-brand-soft px-3 py-1 text-xs font-semibold text-brand">{real ? 'En pruebas · solo administrador' : 'En pruebas · solo local'}</span>
      </div>
      <p className="mt-1 max-w-3xl text-[15px] text-navy/70">Conecta tu propio agente de IA para que trabaje en Dedika por ti: aprende con nuestras skills, plantillas y procesos, y puede programar, crear, mover, publicar y analizar tus estadísticas, solo en lo que tú le permitas.</p>

      <div role="tablist" aria-label="Secciones de Agentes" className="mt-5 flex gap-2 border-b border-edge">
        {[['agentes', 'Mis agentes'], ['docs', 'Documentación']].map(([id, texto]) => (
          <button key={id} type="button" role="tab" aria-selected={pestana === id} onClick={() => setPestana(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-semibold transition ${pestana === id ? 'border-brand text-brand' : 'border-transparent text-slate hover:text-navy'}`}>{texto}</button>
        ))}
      </div>

      {pestana === 'docs' ? <DocsAgentes /> : (<>
      {nuevo && <AccesoNuevo nuevo={nuevo} onListo={() => setNuevo(null)} prueba={!real} />}
      {errorApi && <p role="alert" className="mt-4 text-sm text-rec">{errorApi}</p>}
      {avisoPago && <p role="status" className={`mt-4 text-sm ${avisoPago.ok ? 'text-good' : 'text-rec'}`}>{avisoPago.texto}</p>}
      {sinPlan && precios && <CompraAgentes plan={plan} precios={precios} onActivado={cargarReal} />}
      {real && plan && !plan.exento && plan.estado === 'activo' && precios && <PanelPlanAgentes key={plan.extra} plan={plan} precios={precios} onCambio={cargarReal} />}

      <section aria-label="Tus agentes" className="mt-6">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-navy">Tus agentes</h2>
          {!abierto && !sinGrupos && !sinPlan && <button type="button" onClick={() => setAbierto(true)} className={BOTON}><Plus size={18} aria-hidden="true" />Conectar un agente</button>}
        </div>
        {sinGrupos && (
          <div role="status" className={`${TARJETA} mt-4 flex flex-col items-start gap-3`}>
            <p className="flex items-start gap-2 text-sm font-medium text-navy"><TriangleAlert size={18} className="mt-0.5 shrink-0" aria-hidden="true" />Primero crea un grupo para usar agentes.</p>
            <p className="text-sm text-slate">Un agente trabaja dentro de tus grupos de cuentas, así que necesitas al menos uno para poder darle acceso.</p>
            {onCrearGrupo && <button type="button" onClick={onCrearGrupo} className={BOTON}><Plus size={18} aria-hidden="true" />Crear grupo</button>}
          </div>
        )}
        {abierto && !sinGrupos && <FormularioNuevo grupos={grupos} ocupados={ocupados} permisosOk={real ? permisosOk : null} onCrear={crear} onCancelar={() => setAbierto(false)} />}
        {!cargando && !cargandoAg && !sinGrupos && agentes.length === 0 && !abierto && <p className="mt-4 text-sm text-slate">Aún no has conectado ningún agente.</p>}
        <div className="mt-4 grid gap-5 lg:grid-cols-2">
          {agentes.map((a) => (
            <article key={a.id} className={TARJETA}>
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand"><Bot size={20} aria-hidden="true" /></span>
                <div className="min-w-0 flex-1">
                  <h3 className="truncate text-base font-semibold text-navy">{a.nombre}</h3>
                  <p className="text-xs text-slate">{a.activo ? 'Activo' : 'En pausa: no puede hacer nada'} · {a.grupos.length} {a.grupos.length === 1 ? 'grupo' : 'grupos'}</p>
                </div>
                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${a.activo ? 'bg-good-soft text-good' : 'bg-canvas text-slate'}`}>{a.activo ? 'Activo' : 'Pausado'}</span>
              </div>
              <p className="mt-4 text-xs font-medium text-slate">Grupos</p>
              <p className="mt-1 text-sm text-navy">{a.grupos.length ? a.grupos.map(nombreGrupo).join(' · ') : '—'}</p>
              <p className="mt-3 text-xs font-medium text-slate">Permisos</p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {a.permisos.map((p) => <span key={p} className="rounded-full border border-edge px-2.5 py-1 text-xs text-navy">{titulo(p)}</span>)}
              </div>
              {(a.skills || []).length > 0 && (
                <>
                  <p className="mt-3 text-xs font-medium text-slate">Aprende con</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {a.skills.map((id) => <span key={id} className="rounded-full border border-edge px-2.5 py-1 text-xs text-navy">{BIBLIOTECA.find((b) => b.id === id)?.titulo || id}</span>)}
                  </div>
                </>
              )}
              {editando?.id === a.id ? (
                <div className="mt-4 rounded-xl border border-edge p-4">
                  <p className="text-sm font-semibold text-navy">Publicaciones por día</p>
                  <p className="mt-1 text-xs text-slate">Cuántos videos puede publicar o programar tu agente cada día en cada red. Máximo de tu plan: {TOPE_PLAN[PLAN_ACTUAL]}.</p>
                  <div className="mt-3 grid gap-3 sm:grid-cols-3">
                    {Object.keys(editando.topes).map((red) => (
                      <div key={red}>
                        <label htmlFor={`ed-${a.id}-${red}`} className="text-xs font-medium text-slate">{NOMBRE_RED[red] || red}</label>
                        <input id={`ed-${a.id}-${red}`} type="number" min={1} max={TOPE_DIA[red] || TOPE_PLAN[PLAN_ACTUAL]} value={editando.topes[red]} onChange={(ev) => setEditando((s) => ({ ...s, topes: { ...s.topes, [red]: ev.target.value } }))} className={CAMPO} />
                      </div>
                    ))}
                  </div>
                  {editando.error && <p role="alert" className="mt-3 text-sm text-rec">{editando.error}</p>}
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button type="button" onClick={() => guardarEdicion(a)} disabled={editando.guardando} className={BOTON}><Check size={16} aria-hidden="true" />{editando.guardando ? 'Guardando…' : 'Guardar'}</button>
                    <button type="button" onClick={() => setEditando(null)} disabled={editando.guardando} className={BOTON_SUAVE}>Cancelar</button>
                  </div>
                </div>
              ) : (
                <>
                {Object.entries(a.config || (a.tiktok ? { tiktok: a.tiktok } : {})).map(([red, c]) => (
                  <p key={red} className="mt-3 text-xs text-slate">
                    {NOMBRE_RED[red]}:{red === 'youtube' && ` privacidad «${PRIVACIDAD_YT.find((o) => o.id === c.privacidad)?.texto}» ·`}{red === 'tiktok' && ` privacidad «${PRIVACIDAD.find((o) => o.id === c.privacidad)?.texto}» · comentarios ${c.comentarios ? 'sí' : 'no'} · dúo ${c.duo ? 'sí' : 'no'} · stitch ${c.stitch ? 'sí' : 'no'} ·`}{c.max_por_dia ? ` hasta ${c.max_por_dia} por día` : ' sin tope fijado'}{red === 'tiktok' && c.aprobacion ? ' · tú apruebas cada video' : ''}
                  </p>
                ))}
                </>
              )}
              {verApi === a.id && <ApiAgente agente={a} nombreGrupo={nombreGrupo} onDocs={() => { setPestana('docs'); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />}
              <div className="mt-5 flex flex-wrap items-center gap-2">
                {real
                  ? (a.permisos.includes('flujos')
                    ? <button type="button" onClick={() => abrirFlujos(a.id)} disabled={abriendoFlujos === a.id} className={BOTON}><Workflow size={16} aria-hidden="true" />{abriendoFlujos === a.id ? 'Abriendo…' : 'Flujos'}</button>
                    : <p className="w-full text-xs text-slate">Este agente no tiene el permiso «Crear y manejar flujos»: sin él no puede tener flujos.</p>)
                  : <button type="button" onClick={() => setFlujoDe(a.id)} className={BOTON}><Workflow size={16} aria-hidden="true" />Flujos ({flujos.filter((f) => f.agenteId === a.id).length})</button>}
                {Object.values(a.config || {}).some((c) => c && typeof c === 'object' && !Array.isArray(c)) && (
                  <button type="button" onClick={() => (editando?.id === a.id ? setEditando(null) : empezarEditar(a))} className={BOTON_SUAVE}><Pencil size={16} aria-hidden="true" />Editar</button>
                )}
                <button type="button" onClick={() => setVerApi((v) => (v === a.id ? null : a.id))} aria-expanded={verApi === a.id} className={BOTON_SUAVE}><Code2 size={16} aria-hidden="true" />{verApi === a.id ? 'Ocultar API' : 'Ver API'}</button>
                <button type="button" onClick={() => alternarActivo(a.id)} className={BOTON_SUAVE}>
                  {a.activo ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}{a.activo ? 'Pausar' : 'Reanudar'}
                </button>
                {revocando === a.id ? (
                  <>
                    <button type="button" onClick={() => revocar(a.id)} className="inline-flex h-10 items-center gap-2 rounded-xl bg-rec px-4 text-sm font-semibold text-white"><Trash2 size={16} aria-hidden="true" />Sí, revocar</button>
                    <button type="button" onClick={() => setRevocando(null)} className={BOTON_SUAVE}>No</button>
                  </>
                ) : (
                  <button type="button" onClick={() => setRevocando(a.id)} className={BOTON_SUAVE}><Trash2 size={16} aria-hidden="true" />Revocar acceso</button>
                )}
              </div>
            </article>
          ))}
        </div>
      </section>

      {real && <TuAppMeta key={registro.length} />}

      <section aria-label="Actividad reciente" className={`${TARJETA} mt-8`}>
        <h2 className="text-lg font-semibold text-navy">Actividad reciente de tus agentes</h2>
        <p className="mt-1 text-xs text-slate">Aquí verás cada cosa que haga un agente en tu cuenta.</p>
        {registro.length === 0 && <p className="mt-4 text-sm text-slate">Aún no hay actividad.</p>}
        <ul className="mt-4 divide-y divide-edge">
          {registro.map((r, i) => (
            <li key={i} className="flex items-baseline gap-4 py-2.5 text-sm"><span className="w-28 shrink-0 text-xs text-slate">{r.cuando}</span><span className="text-navy">{r.texto}</span></li>
          ))}
        </ul>
      </section>
      </>)}
    </div>
  )
}
