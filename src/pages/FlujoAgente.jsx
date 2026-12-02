import { useEffect, useState } from 'react'
import { agentesReal, geminiDedikaDescripcion, geminiDedikaEstado } from '../api.js'
import { ArrowLeft, ArrowRight, CalendarDays, Check, Clock, Folder, FolderInput, GitBranch, Layers, ListOrdered, Pause, Play, Plus, Send, SkipForward, Sparkles, Trash2, TriangleAlert, Workflow, X } from 'lucide-react'

// Flujos de un agente (EN PRUEBAS, solo local): una sub-pantalla tipo n8n donde la persona arma "qué hace su agente cada día".
// Flujo: a la hora fijada busca 1 video en la carpeta de Drive; si hay, Gemini escribe la descripción y se publica en las redes elegidas;
// si no hay, se salta ese horario. Hoy es solo interfaz con datos de la base local de prueba: todavía no existe quien lo ejecute solo.
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const BOTON = 'inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50'
const BOTON_SUAVE = 'inline-flex h-10 items-center justify-center gap-2 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-navy transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const CAMPO = 'mt-1.5 h-11 w-full rounded-xl border border-edge bg-white px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const FICHA = 'h-10 rounded-full border px-4 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'

const REDES = [{ id: 'facebook', nombre: 'Facebook' }, { id: 'youtube', nombre: 'YouTube' }, { id: 'tiktok', nombre: 'TikTok' }]
const NOMBRE_RED = Object.fromEntries(REDES.map((r) => [r.id, r.nombre]))
const TONOS = [{ id: 'cercano', texto: 'Cercano' }, { id: 'formal', texto: 'Formal' }, { id: 'divertido', texto: 'Divertido' }, { id: 'inspirador', texto: 'Inspirador' }, { id: 'directo', texto: 'Directo' }]
const IDIOMAS = [{ id: 'es', texto: 'Español' }, { id: 'en', texto: 'English' }, { id: 'pt', texto: 'Português' }]
const LONGITUDES = [{ id: 'corta', texto: 'Corta' }, { id: 'media', texto: 'Media' }, { id: 'larga', texto: 'Larga' }]
const HASHTAGS = [{ id: 'ninguno', texto: 'Sin hashtags' }, { id: 'pocos', texto: 'Pocos (3 a 5)' }, { id: 'muchos', texto: 'Muchos (8 a 12)' }]
const PRIV_YT = { private: 'Privado', unlisted: 'No listado', public: 'Público' }
const PRIV_TT = { PUBLIC_TO_EVERYONE: 'Todos', FOLLOWER_OF_CREATOR: 'Mis seguidores', MUTUAL_FOLLOW_FRIENDS: 'Amigos', SELF_ONLY: 'Solo yo' }
const MAX_HORARIOS = 6
const ORDEN = ['nombre', 'horarios', 'dias', 'carpeta', 'toma', 'estilo', 'adaptar', 'redes', 'mover']
const TITULO_CORTO = { nombre: 'nombre', horarios: 'horarios', dias: 'días', carpeta: 'carpeta', toma: 'qué video toma', estilo: 'descripción', adaptar: 'adaptar por red', redes: 'redes', mover: 'mover a publicados' }
const DIAS = [{ id: 'lun', texto: 'Lunes' }, { id: 'mar', texto: 'Martes' }, { id: 'mie', texto: 'Miércoles' }, { id: 'jue', texto: 'Jueves' }, { id: 'vie', texto: 'Viernes' }, { id: 'sab', texto: 'Sábado' }, { id: 'dom', texto: 'Domingo' }]
const IDS_DIAS = DIAS.map((d) => d.id)
const TOMAS = [
  { id: 'antiguo', texto: 'El más antiguo', frase: 'el video más antiguo', ayuda: 'Sale primero lo que subiste primero, como una cola.' },
  { id: 'reciente', texto: 'El más reciente', frase: 'el video más reciente', ayuda: 'Sale primero lo último que subiste.' },
  { id: 'aleatorio', texto: 'Al azar', frase: 'un video al azar', ayuda: 'Cada vez toma uno cualquiera de la carpeta.' },
  { id: 'nombre', texto: 'Por nombre (A-Z)', frase: 'el primer video por orden de nombre', ayuda: 'Sigue el orden alfabético del nombre: ponles 01, 02, 03 para decidir el orden.' },
]
const extras = () => ({
  dias: [...IDS_DIAS], toma: 'antiguo', adaptar: true,
  mover: { activo: true, nombre: 'Publicados' },
})

const nuevoBorrador = () => ({
  id: 'f' + Date.now(), nombre: '', horarios: ['09:00'], carpeta: null, redes: [], activo: true, ...extras(),
  estilo: { fuente: 'dedika', tono: 'cercano', idioma: 'es', longitud: 'media', hashtags: 'pocos', emojis: true, extra: '' },
})
const copia = (f) => JSON.parse(JSON.stringify(f))
const completar = (f) => ({ ...extras(), ...copia(f) })   // un flujo guardado antes de los nodos nuevos recibe sus valores por defecto
const unir = (l) => (l.length > 1 ? `${l.slice(0, -1).join(', ')} y ${l[l.length - 1]}` : l[0] || '')
const texto = (lista, id) => lista.find((x) => x.id === id)?.texto || id

function Ficha({ marcada, onClick, children }) {
  return <button type="button" aria-pressed={marcada} onClick={onClick} className={`${FICHA} ${marcada ? 'border-brand bg-brand text-white' : 'border-edge bg-white text-navy hover:bg-canvas'}`}>{children}</button>
}

function Nodo({ n, icono: Icono, titulo, resumen, ok, activo, onClick }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={activo}
      className={`relative w-40 shrink-0 rounded-2xl border bg-white p-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${activo ? 'border-brand ring-2 ring-brand shadow-[0_8px_24px_-14px_rgba(23,21,63,0.3)]' : ok ? 'border-good bg-good-soft shadow-[0_8px_24px_-14px_rgba(23,21,63,0.3)]' : 'border-dashed border-edge opacity-50 hover:opacity-100'}`}>
      <span className="flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-soft text-brand"><Icono size={15} aria-hidden="true" /></span>
        <span className="text-[11px] font-semibold text-slate">Paso {n}</span>
      </span>
      <span className="mt-2 block text-sm font-semibold text-navy">{titulo}</span>
      <span className="mt-0.5 block min-h-[2rem] break-words text-xs leading-snug text-slate">{resumen}</span>
      <span className={`absolute right-2 top-2 flex h-5 w-5 items-center justify-center rounded-full ${ok ? 'bg-good text-white' : 'bg-canvas text-slate'}`} title={ok ? 'Listo' : 'Pendiente'}>
        {ok ? <Check size={12} aria-label="Listo" /> : <span className="text-[10px] font-bold" aria-label="Pendiente">!</span>}
      </span>
    </button>
  )
}

function Conector({ etiqueta, hecho }) {
  return (
    <div aria-hidden="true" className="flex shrink-0 flex-col items-center justify-center px-1">
      {etiqueta && <span className="mb-0.5 text-[10px] font-semibold text-slate">{etiqueta}</span>}
      <div className={`flex items-center ${hecho ? '' : 'opacity-40'}`}>
        <span className={`h-0.5 w-6 ${hecho ? 'bg-good' : 'bg-slate'}`} />
        <span className={`h-0 w-0 border-y-4 border-l-[6px] border-y-transparent ${hecho ? 'border-l-good' : 'border-l-slate'}`} />
      </div>
    </div>
  )
}

function PanelNombre({ valor, onCambia, repetido }) {
  return (
    <>
      <label className="block text-sm font-medium text-navy" htmlFor="fl-nombre">Nombre del flujo</label>
      <input id="fl-nombre" value={valor} onChange={(e) => onCambia(e.target.value)} maxLength={40} placeholder="Ej. Un video diario a las 9" className={`${CAMPO} sm:max-w-md`} />
      {repetido && <p role="alert" className="mt-2 text-sm text-rec">Este agente ya tiene un flujo con ese nombre.</p>}
    </>
  )
}

function PanelHorarios({ valor, onCambia, redesElegidas, excede }) {
  const cambiar = (i, v) => onCambia(valor.map((h, j) => (j === i ? v : h)))
  return (
    <>
      <p className="text-sm text-slate">Todos los días, a estas horas, el flujo se pone en marcha. Puedes poner hasta {MAX_HORARIOS} horarios.</p>
      <div className="mt-3 flex flex-wrap gap-3">
        {valor.map((h, i) => (
          <div key={i} className="flex items-center gap-2">
            <label className="sr-only" htmlFor={`fl-h-${i}`}>Horario {i + 1}</label>
            <input id={`fl-h-${i}`} type="time" value={h} onChange={(e) => cambiar(i, e.target.value)} className={`${CAMPO} mt-0 w-32`} />
            {valor.length > 1 && <button type="button" onClick={() => onCambia(valor.filter((_, j) => j !== i))} className={`${BOTON_SUAVE} w-10 px-0`} aria-label={`Quitar horario ${h}`}><X size={16} aria-hidden="true" /></button>}
          </div>
        ))}
        {valor.length < MAX_HORARIOS && <button type="button" onClick={() => onCambia([...valor, '18:00'])} className={BOTON_SUAVE}><Plus size={16} aria-hidden="true" />Agregar horario</button>}
      </div>
      {new Set(valor).size !== valor.length && <p className="mt-3 text-sm text-rec">Hay horarios repetidos.</p>}
      {excede.length > 0 && <p role="alert" className="mt-3 text-sm text-rec">Con {valor.length} {valor.length === 1 ? 'horario' : 'horarios'} al día superas el máximo diario de tu agente en {unir(excede.map((r) => NOMBRE_RED[r]))}.</p>}
      {redesElegidas.length === 0 && <p className="mt-3 text-xs text-slate">Cada horario publica 1 video por red elegida; el máximo diario de cada red lo fijaste al crear el agente.</p>}
    </>
  )
}

function PanelCarpeta({ agente, grupos, cuentasDrive, driveApi, valor, onCambia, onIrDrive }) {
  const propios = grupos.filter((g) => agente.grupos.includes(g.id))
  const conectado = (id) => cuentasDrive.some((c) => c.grupo_id === id && c.conectado)
  const [grupoId, setGrupoId] = useState(valor?.grupo_id || propios.find((g) => conectado(g.id))?.id || propios[0]?.id || '')
  const [dir, setDir] = useState(valor?.id || null)
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState(null)
  const [creando, setCreando] = useState(false)   // formulario de "Nueva carpeta"
  const [nombreNueva, setNombreNueva] = useState('')
  const [errorNueva, setErrorNueva] = useState(null)
  const [guardando, setGuardando] = useState(false)

  useEffect(() => {
    setDatos(null); setError(null); setCreando(false); setNombreNueva(''); setErrorNueva(null)
    if (!grupoId || !conectado(grupoId)) return undefined
    let vivo = true
    driveApi.carpeta(grupoId, dir || undefined).then((d) => { if (vivo) setDatos(d) })
      .catch((e) => { if (vivo) { if (dir) setDir(null); else setError(e.message || 'No se pudo leer la carpeta.') } })
    return () => { vivo = false }
  }, [grupoId, dir])

  const rutaTexto = (r) => r.map((x) => x.nombre).join(' / ')
  // Crea la carpeta dentro de la que se está viendo y entra en ella para poder usarla enseguida.
  const crearCarpeta = async (e) => {
    e.preventDefault()
    const nombre = nombreNueva.trim()
    if (!nombre) { setErrorNueva('Escribe el nombre de la carpeta.'); return }
    if (datos.carpetas.some((c) => c.nombre.toLowerCase() === nombre.toLowerCase())) { setErrorNueva('Ya hay una carpeta con ese nombre aquí.'); return }
    setGuardando(true); setErrorNueva(null)
    try {
      const nueva = await driveApi.crearCarpeta(grupoId, datos.ruta[datos.ruta.length - 1].id, nombre)
      setCreando(false); setNombreNueva('')
      if (nueva?.id) setDir(nueva.id)
    } catch (err) {
      setErrorNueva(err.message || 'No se pudo crear la carpeta.')
    } finally {
      setGuardando(false)
    }
  }
  return (
    <>
      <p className="text-sm text-slate">El flujo toma <strong className="text-navy">1 video</strong> de esta carpeta de Drive: el más antiguo que todavía no se haya publicado.</p>
      {valor && <p className="mt-3 flex items-center gap-2 text-sm font-medium text-navy"><Check size={16} className="text-good" aria-hidden="true" />Carpeta elegida: {valor.ruta}</p>}
      <label className="mt-4 block text-sm font-medium text-navy" htmlFor="fl-grupo">Grupo (su Drive)</label>
      <select id="fl-grupo" value={grupoId} onChange={(e) => { setGrupoId(e.target.value); setDir(null) }} className={`${CAMPO} sm:max-w-md`}>
        {propios.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
      </select>
      {grupoId && !conectado(grupoId) && (
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl bg-brand-soft p-3 text-sm text-navy">
          <TriangleAlert size={16} className="shrink-0" aria-hidden="true" />Este grupo todavía no tiene Drive conectado.
          <button type="button" onClick={() => onIrDrive(grupoId)} className={BOTON_SUAVE}>Conectar Drive</button>
        </div>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-rec">{error}</p>}
      {datos && (
        <div className="mt-4 rounded-xl border border-edge p-3">
          <p className="text-xs font-medium text-slate">{rutaTexto(datos.ruta)} · {datos.archivos.length} {datos.archivos.length === 1 ? 'archivo' : 'archivos'} aquí</p>
          <ul className="mt-2 divide-y divide-edge">
            {datos.ruta.length > 1 && <li><button type="button" onClick={() => setDir(datos.ruta[datos.ruta.length - 2].id)} className="flex h-10 w-full items-center gap-2 text-left text-sm text-navy hover:bg-canvas"><ArrowLeft size={16} aria-hidden="true" />Subir un nivel</button></li>}
            {datos.carpetas.map((c) => (
              <li key={c.id}><button type="button" onClick={() => setDir(c.id)} className="flex h-10 w-full items-center gap-2 text-left text-sm text-navy hover:bg-canvas"><Folder size={16} aria-hidden="true" /><span className="min-w-0 flex-1 truncate">{c.nombre}</span><span className="text-xs text-slate">{c.archivos} archivos</span></button></li>
            ))}
            {datos.carpetas.length === 0 && datos.ruta.length <= 1 && <li className="py-2 text-sm text-slate">No hay subcarpetas.</li>}
          </ul>
          {creando ? (
            <form onSubmit={crearCarpeta} className="mt-3 flex flex-wrap items-center gap-2">
              <label htmlFor="fl-nueva-carpeta" className="sr-only">Nombre de la carpeta nueva</label>
              <input id="fl-nueva-carpeta" autoFocus value={nombreNueva} onChange={(e) => setNombreNueva(e.target.value)} maxLength={100} placeholder="Nombre de la carpeta" className={`${CAMPO} !mt-0 sm:max-w-xs`} />
              <button type="submit" disabled={guardando} className={BOTON}><Plus size={16} aria-hidden="true" />{guardando ? 'Creando...' : 'Crear'}</button>
              <button type="button" onClick={() => { setCreando(false); setNombreNueva(''); setErrorNueva(null) }} className={BOTON_SUAVE}>Cancelar</button>
            </form>
          ) : (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button type="button" onClick={() => onCambia({ grupo_id: grupoId, id: datos.ruta[datos.ruta.length - 1].id, ruta: rutaTexto(datos.ruta) })} className={BOTON}><Folder size={16} aria-hidden="true" />Usar esta carpeta</button>
              <button type="button" onClick={() => setCreando(true)} className={BOTON_SUAVE}><Plus size={16} aria-hidden="true" />Nueva carpeta</button>
            </div>
          )}
          {errorNueva && <p role="alert" className="mt-2 text-sm text-rec">{errorNueva}</p>}
        </div>
      )}
    </>
  )
}

const FUENTES = [
  { id: 'dedika', titulo: 'Gemini de Dedika', texto: 'No conectas nada: Dedika escribe las descripciones por ti, con el límite diario de tu plan.' },
  { id: 'propia', titulo: 'Mi propia API de Gemini', texto: 'Usas tu llave y tu cuota de Google; Dedika no cobra por las descripciones.' },
]
const geminiOk = (estilo, geminiListo) => (estilo.fuente || 'dedika') === 'dedika' || geminiListo

function PanelEstilo({ valor, onCambia, geminiListo, onIrGemini }) {
  const poner = (k, v) => onCambia({ ...valor, [k]: v })
  const fuente = valor.fuente || 'dedika'
  return (
    <>
      <p className="text-sm font-medium text-navy">Con qué Gemini se escribe</p>
      <div className="mt-2 grid gap-2 md:grid-cols-2" role="radiogroup" aria-label="Origen de Gemini">
        {FUENTES.map((f) => (
          <button key={f.id} type="button" role="radio" aria-checked={fuente === f.id} onClick={() => poner('fuente', f.id)}
            className={`rounded-xl border p-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${fuente === f.id ? 'border-brand bg-brand-soft' : 'border-edge bg-white hover:bg-canvas'}`}>
            <span className="block text-sm font-semibold text-navy">{f.titulo}</span>
            <span className="mt-0.5 block text-xs text-slate">{f.texto}</span>
          </button>
        ))}
      </div>
      {fuente === 'propia' && !geminiListo && (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-brand-soft p-3 text-sm text-navy">
          <TriangleAlert size={16} className="shrink-0" aria-hidden="true" />Para escribir las descripciones necesitas conectar tu API de Gemini.
          <button type="button" onClick={onIrGemini} className={BOTON_SUAVE}>Conectar Gemini</button>
        </div>
      )}
      <p className="mt-4 text-sm text-slate">Gemini escribe la descripción con este estilo a partir del texto del video (su nombre y tus instrucciones); no analiza el video, así que cuesta muy poco.</p>
      <p className="mt-4 text-sm font-medium text-navy">Tono</p>
      <div className="mt-2 flex flex-wrap gap-2">{TONOS.map((t) => <Ficha key={t.id} marcada={valor.tono === t.id} onClick={() => poner('tono', t.id)}>{t.texto}</Ficha>)}</div>
      <p className="mt-4 text-sm font-medium text-navy">Idioma</p>
      <div className="mt-2 flex flex-wrap gap-2">{IDIOMAS.map((t) => <Ficha key={t.id} marcada={valor.idioma === t.id} onClick={() => poner('idioma', t.id)}>{t.texto}</Ficha>)}</div>
      <p className="mt-4 text-sm font-medium text-navy">Longitud</p>
      <div className="mt-2 flex flex-wrap gap-2">{LONGITUDES.map((t) => <Ficha key={t.id} marcada={valor.longitud === t.id} onClick={() => poner('longitud', t.id)}>{t.texto}</Ficha>)}</div>
      <p className="mt-4 text-sm font-medium text-navy">Hashtags</p>
      <div className="mt-2 flex flex-wrap gap-2">{HASHTAGS.map((t) => <Ficha key={t.id} marcada={valor.hashtags === t.id} onClick={() => poner('hashtags', t.id)}>{t.texto}</Ficha>)}</div>
      <label className="mt-4 flex cursor-pointer items-center gap-3 text-sm text-navy">
        <input type="checkbox" checked={valor.emojis} onChange={(e) => poner('emojis', e.target.checked)} className="h-4 w-4 accent-[var(--color-brand)]" />Usar emojis
      </label>
      <label className="mt-4 block text-sm font-medium text-navy" htmlFor="fl-extra">Instrucciones extra (opcional)</label>
      <textarea id="fl-extra" value={valor.extra} onChange={(e) => poner('extra', e.target.value.slice(0, 300))} rows={3} placeholder="Ej. Termina siempre con una pregunta para el público."
        className="mt-1.5 w-full rounded-xl border border-edge bg-white p-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand" />
      <p className="mt-1 text-xs text-slate">{valor.extra.length}/300</p>
      {fuente === 'dedika' && <PruebaDedika estilo={valor} />}
    </>
  )
}

// Prueba real contra /api/gemini-dedika: escribe una descripción de ejemplo con el estilo elegido y muestra el cupo del día.
// Cada prueba cuenta como una descripción del plan (igual que las del flujo).
function PruebaDedika({ estilo }) {
  const [nombre, setNombre] = useState('')
  const [cupo, setCupo] = useState(null)
  const [cargando, setCargando] = useState(false)
  const [resultado, setResultado] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let vivo = true
    geminiDedikaEstado().then((e) => { if (vivo) setCupo(e) }).catch(() => {})
    return () => { vivo = false }
  }, [])

  const mensaje = (e) => (e.status === 401 ? 'Para probar Gemini de Dedika entra con la cuenta de prueba (correo y contraseña), no con el botón «Entrar como demo».' : e.message)
  async function probar() {
    setCargando(true); setError(null); setResultado(null)
    try {
      const j = await geminiDedikaDescripcion(nombre.trim(), estilo)
      setResultado(j.descripcion); setCupo(j)
    } catch (e) {
      setError(mensaje(e))
      geminiDedikaEstado().then(setCupo).catch(() => {})
    } finally {
      setCargando(false)
    }
  }
  const sinCupo = cupo && (!cupo.disponible || cupo.restantes_hoy <= 0)
  return (
    <div className="mt-6 rounded-xl border border-edge p-4">
      <p className="text-sm font-semibold text-navy">Probar el estilo</p>
      <p className="mt-0.5 text-xs text-slate">Escribe el nombre de un video de ejemplo y mira cómo quedaría la descripción.</p>
      <label className="sr-only" htmlFor="fl-prueba">Nombre del video de ejemplo</label>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input id="fl-prueba" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={200} placeholder="Ej. Así se hace la sopa de tortilla.mp4" className={`${CAMPO} !mt-0 sm:max-w-md`} />
        <button type="button" onClick={probar} disabled={cargando || !nombre.trim() || sinCupo} className={BOTON_SUAVE}><Sparkles size={16} aria-hidden="true" />{cargando ? 'Escribiendo...' : 'Probar descripción'}</button>
      </div>
      {cupo && <p className="mt-2 text-xs text-slate">{!cupo.disponible ? 'Gemini de Dedika no está disponible por ahora. Usa tu propia API de Gemini.' : `Hoy te quedan ${cupo.restantes_hoy} de ${cupo.tope_dia} descripciones de tu plan.`}</p>}
      {error && <p role="alert" className="mt-2 text-sm text-rec">{error}</p>}
      {resultado && <p role="status" className="mt-3 whitespace-pre-wrap rounded-xl bg-canvas p-3 text-sm text-navy">{resultado}</p>}
    </div>
  )
}

function PanelRedes({ agente, cfg, valor, onCambia, excede }) {
  const alternar = (id) => onCambia(valor.includes(id) ? valor.filter((x) => x !== id) : [...valor, id])
  const reglas = (id) => {
    const c = cfg[id]
    if (!c) return null
    const partes = []
    if (id === 'youtube' && c.privacidad) partes.push(`privacidad ${PRIV_YT[c.privacidad] || c.privacidad}`)
    if (id === 'tiktok') partes.push(`privacidad ${PRIV_TT[c.privacidad] || c.privacidad}`, `comentarios ${c.comentarios ? 'sí' : 'no'}`, `dúo ${c.duo ? 'sí' : 'no'}`, `stitch ${c.stitch ? 'sí' : 'no'}`)
    if (c.max_por_dia) partes.push(`máximo ${c.max_por_dia} por día`)
    return partes.join(' · ')
  }
  const hay = REDES.some((r) => agente.permisos.includes(r.id))
  return (
    <>
      <p className="text-sm text-slate">Dónde se publica el video cuando el flujo lo encuentra. Cada red usa las reglas que fijaste al crear el agente.</p>
      {!hay && <p className="mt-3 text-sm text-rec">Este agente no tiene permiso para publicar en ninguna red. Crea otro agente con ese permiso.</p>}
      <div className="mt-3 grid gap-2 md:grid-cols-3">
        {REDES.map((r) => {
          const permitida = agente.permisos.includes(r.id)
          return (
            <label key={r.id} className={`flex items-start gap-3 rounded-xl border border-edge p-3 ${permitida ? 'cursor-pointer hover:bg-canvas' : 'opacity-50'}`}>
              <input type="checkbox" disabled={!permitida} checked={valor.includes(r.id)} onChange={() => alternar(r.id)} className="mt-1 h-4 w-4 accent-[var(--color-brand)]" />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-navy">{r.nombre}</span>
                <span className="mt-0.5 block text-xs text-slate">{permitida ? (reglas(r.id) || 'Con las reglas de tu agente.') : 'Tu agente no tiene este permiso.'}</span>
                {permitida && r.id === 'tiktok' && cfg.tiktok?.aprobacion && <span className="mt-1 block text-xs text-slate">Cada video espera tu aprobación antes de salir en TikTok.</span>}
              </span>
            </label>
          )
        })}
      </div>
      {excede.length > 0 && <p role="alert" className="mt-3 text-sm text-rec">Tus horarios superan el máximo diario de {unir(excede.map((r) => NOMBRE_RED[r]))}. Quita horarios o cambia las redes.</p>}
    </>
  )
}

function Interruptor({ id, activo, onCambia, children }) {
  return (
    <label htmlFor={id} className="flex cursor-pointer items-start gap-3">
      <input id={id} type="checkbox" checked={activo} onChange={(e) => onCambia(e.target.checked)} className="mt-1 h-4 w-4 accent-[var(--color-brand)]" />
      <span className="text-sm font-medium text-navy">{children}</span>
    </label>
  )
}

function PanelDias({ valor, onCambia }) {
  const alternar = (id) => onCambia(valor.includes(id) ? valor.filter((x) => x !== id) : [...valor, id])
  return (
    <>
      <p className="text-sm text-slate">Los días en que el flujo se pone en marcha. Los demás días descansa y no publica nada.</p>
      <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Días activos">
        {DIAS.map((d) => <Ficha key={d.id} marcada={valor.includes(d.id)} onClick={() => alternar(d.id)}>{d.texto}</Ficha>)}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={() => onCambia([...IDS_DIAS])} className={BOTON_SUAVE}>Todos los días</button>
        <button type="button" onClick={() => onCambia(IDS_DIAS.slice(0, 5))} className={BOTON_SUAVE}>Lunes a viernes</button>
        <button type="button" onClick={() => onCambia(IDS_DIAS.slice(5))} className={BOTON_SUAVE}>Fin de semana</button>
      </div>
      {valor.length === 0 && <p role="alert" className="mt-3 text-sm text-rec">Elige al menos un día.</p>}
    </>
  )
}

function PanelToma({ valor, onCambia }) {
  return (
    <>
      <p className="text-sm text-slate">Cuando la carpeta tiene varios videos, cuál se publica en cada horario.</p>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {TOMAS.map((o) => (
          <label key={o.id} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 hover:bg-canvas ${valor === o.id ? 'border-brand ring-1 ring-brand' : 'border-edge'}`}>
            <input type="radio" name="fl-toma" checked={valor === o.id} onChange={() => onCambia(o.id)} className="mt-1 h-4 w-4 accent-[var(--color-brand)]" />
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-navy">{o.texto}</span>
              <span className="mt-0.5 block text-xs text-slate">{o.ayuda}</span>
            </span>
          </label>
        ))}
      </div>
    </>
  )
}

function PanelAdaptar({ valor, onCambia }) {
  return (
    <>
      <Interruptor id="fl-adaptar" activo={valor} onCambia={onCambia}>Escribir una descripción distinta para cada red</Interruptor>
      <p className="mt-2 max-w-2xl text-sm text-slate">Con esto prendido, Gemini ajusta el largo y los hashtags a cada red (por ejemplo, más corta en TikTok). Apagado, se escribe una sola descripción y se usa igual en todas.</p>
      <p className="mt-2 max-w-2xl text-xs text-slate">Se pide una descripción por red, así que cada red cuenta como un uso de tu cupo diario de Gemini de Dedika.</p>
    </>
  )
}

function PanelMover({ valor, onCambia, carpeta }) {
  return (
    <>
      <Interruptor id="fl-mover" activo={valor.activo} onCambia={(v) => onCambia({ ...valor, activo: v })}>Mover el video a una subcarpeta cuando se publique</Interruptor>
      {valor.activo ? (
        <>
          <label className="mt-4 block text-sm font-medium text-navy" htmlFor="fl-mover-nombre">Nombre de la subcarpeta</label>
          <input id="fl-mover-nombre" value={valor.nombre} maxLength={60} onChange={(e) => onCambia({ ...valor, nombre: e.target.value.replace(/[\\/]/g, '') })} className={`${CAMPO} sm:max-w-sm`} />
          <p className="mt-2 max-w-2xl text-sm text-slate">Se crea dentro de {carpeta ? `«${carpeta.ruta}»` : 'la carpeta que elijas'} si todavía no existe. Así los videos publicados no se repiten y la carpeta se queda solo con los pendientes.</p>
        </>
      ) : <p className="mt-2 max-w-2xl text-sm text-slate">Los videos se quedan donde están y tendrás que quitar tú los que ya salieron.</p>}
    </>
  )
}

export default function FlujoAgente({ agente, grupos = [], flujos = [], setFlujos, real = false, cupo = null, setCupo, driveApi, cuentasDrive = [], geminiListo = false, onIrGemini, onIrDrive, onVolver }) {
  const propios = flujos.filter((f) => f.agenteId === agente.id)
  const [sel, setSel] = useState(propios[0]?.id || 'nuevo')
  const [borrador, setBorrador] = useState(() => (propios[0] ? completar(propios[0]) : nuevoBorrador()))
  const [nodo, setNodo] = useState('nombre')
  const [borrando, setBorrando] = useState(false)
  const [aviso, setAviso] = useState(null)
  const [errorApi, setErrorApi] = useState(null)   // usuario real: lo que responde el servidor si no pudo guardar, pausar o borrar
  const [ocupado, setOcupado] = useState(false)    // usuario real: hay una llamada al servidor en curso
  const sinCupo = real && cupo && cupo.restantes <= 0
  const cfg = agente.config || (agente.tiktok ? { tiktok: agente.tiktok } : {})
  const guardado = propios.some((f) => f.id === borrador.id)

  const nombreLimpio = borrador.nombre.trim()
  const repetido = propios.some((f) => f.id !== borrador.id && f.nombre.toLowerCase() === nombreLimpio.toLowerCase())
  const excede = borrador.redes.filter((r) => cfg[r]?.max_por_dia && borrador.horarios.length > cfg[r].max_por_dia)
  const ok = {
    dias: borrador.dias.length > 0,
    toma: TOMAS.some((o) => o.id === borrador.toma),
    adaptar: true,
    mover: !borrador.mover.activo || borrador.mover.nombre.trim().length > 0,
    nombre: nombreLimpio.length > 0 && !repetido,
    horarios: borrador.horarios.length > 0 && borrador.horarios.every((h) => /^\d{2}:\d{2}$/.test(h)) && new Set(borrador.horarios).size === borrador.horarios.length && excede.length === 0,
    carpeta: !!borrador.carpeta,
    estilo: geminiOk(borrador.estilo, geminiListo),
    redes: borrador.redes.length > 0 && excede.length === 0,
  }
  const listo = Object.values(ok).every(Boolean)
  const poner = (k, v) => { setAviso(null); setBorrador((b) => ({ ...b, [k]: v })) }
  const pos = ORDEN.indexOf(nodo)
  const irPaso = (i) => { setNodo(ORDEN[i]); document.getElementById('fl-paso')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }

  function elegir(id) {
    setSel(id); setNodo('nombre'); setBorrando(false); setAviso(null)
    setBorrador(id === 'nuevo' ? nuevoBorrador() : completar(propios.find((f) => f.id === id)))
  }
  async function guardar() {
    const b = { ...copia(borrador), agenteId: agente.id, nombre: nombreLimpio, horarios: [...new Set(borrador.horarios)].sort(), dias: IDS_DIAS.filter((d) => borrador.dias.includes(d)), mover: { ...borrador.mover, nombre: borrador.mover.nombre.trim() } }
    if (real) {   // usuario real: se guarda en la base con las mismas reglas que cuando el agente lo crea por su API
      setOcupado(true); setAviso(null); setErrorApi(null)
      try {
        const j = guardado ? await agentesReal.cambiarFlujo(agente.id, borrador.id, b) : await agentesReal.crearFlujo(agente.id, b)
        const s = { ...j.flujo, agenteId: agente.id }
        setFlujos((l) => (l.some((f) => f.id === borrador.id) ? l.map((f) => (f.id === borrador.id ? s : f)) : [...l, s]))
        setCupo?.(j.cupo)
        setBorrador(completar(s)); setSel(s.id); setAviso('Flujo guardado.')
      } catch (e) { setErrorApi(e.message || 'No pude guardar el flujo.') }
      setOcupado(false)
      return
    }
    setFlujos((l) => (l.some((f) => f.id === b.id) ? l.map((f) => (f.id === b.id ? b : f)) : [...l, b]))
    setBorrador(b); setSel(b.id); setAviso('Flujo guardado.')
  }
  async function alternarActivo() {
    if (real) {
      setOcupado(true); setAviso(null); setErrorApi(null)
      try {
        const j = borrador.activo ? await agentesReal.pausarFlujo(agente.id, borrador.id) : await agentesReal.activarFlujo(agente.id, borrador.id)
        const s = { ...j.flujo, agenteId: agente.id }
        setFlujos((l) => l.map((f) => (f.id === s.id ? s : f)))
        setBorrador((b) => ({ ...b, activo: s.activo }))
      } catch (e) { setErrorApi(e.message || 'No pude cambiar el estado del flujo.') }
      setOcupado(false)
      return
    }
    const activo = !borrador.activo
    setBorrador((b) => ({ ...b, activo }))
    setFlujos((l) => l.map((f) => (f.id === borrador.id ? { ...f, activo } : f)))
  }
  async function borrar() {
    if (real) {
      setOcupado(true); setAviso(null); setErrorApi(null)
      try { const j = await agentesReal.borrarFlujo(agente.id, borrador.id); setCupo?.(j.cupo) } catch (e) {
        setErrorApi(e.message || 'No pude borrar el flujo.'); setOcupado(false); setBorrando(false)
        return
      }
      setOcupado(false)
    }
    const resto = propios.filter((f) => f.id !== borrador.id)
    setFlujos((l) => l.filter((f) => f.id !== borrador.id))
    setBorrando(false)
    setSel(resto[0]?.id || 'nuevo'); setNodo('nombre'); setAviso(null)
    setBorrador(resto[0] ? completar(resto[0]) : nuevoBorrador())
  }

  const redesTxt = unir(borrador.redes.map((r) => NOMBRE_RED[r]))
  const diasTxt = borrador.dias.length === 7 ? 'Cada día' : `Los ${unir(DIAS.filter((d) => borrador.dias.includes(d.id)).map((d) => d.texto.toLowerCase())) || '…'}`
  const resumen = `${diasTxt} a las ${unir([...borrador.horarios].sort()) || '…'} revisa ${borrador.carpeta ? `la carpeta «${borrador.carpeta.ruta}»` : 'la carpeta que elijas'} y toma ${TOMAS.find((o) => o.id === borrador.toma)?.frase}. Si hay uno, Gemini escribe la descripción (tono ${texto(TONOS, borrador.estilo.tono).toLowerCase()}${borrador.adaptar ? ', distinta para cada red' : ''}) y se publica en ${redesTxt || 'las redes que elijas'}.${borrador.mover.activo ? ` Al terminar mueve el video a la subcarpeta «${borrador.mover.nombre.trim() || '…'}».` : ''} Si no hay video, se salta ese horario y no se publica nada.`

  return (
    <div className="w-full px-4 pb-14 pt-3 sm:px-8">
      <button type="button" onClick={onVolver} className={BOTON_SUAVE}><ArrowLeft size={16} aria-hidden="true" />Volver a agentes</button>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <h1 className="text-3xl font-semibold tracking-tight text-navy sm:text-4xl">Flujos de «{agente.nombre}»</h1>
        <span className="rounded-full bg-brand-soft px-3 py-1 text-xs font-semibold text-brand">{real ? 'En pruebas · solo administrador' : 'En pruebas · solo local'}</span>
      </div>
      <p className="mt-1 max-w-3xl text-[15px] text-navy/70">Arma qué hace tu agente cada día: a qué hora sale, de qué carpeta toma el video, cómo se escribe la descripción y a qué redes va. Por ahora es el diseño: todavía no se ejecuta solo.</p>

      <div className="mt-5 flex flex-wrap items-center gap-2" role="group" aria-label="Tus flujos">
        {propios.map((f) => (
          <button key={f.id} type="button" aria-pressed={sel === f.id} onClick={() => elegir(f.id)}
            className={`${FICHA} inline-flex items-center gap-2 ${sel === f.id ? 'border-brand bg-brand text-white' : 'border-edge bg-white text-navy hover:bg-canvas'}`}>
            <span className={`h-2 w-2 rounded-full ${f.activo ? 'bg-good' : 'bg-slate'}`} aria-hidden="true" />{f.nombre}<span className="sr-only">{f.activo ? ' (activo)' : ' (en pausa)'}</span>
          </button>
        ))}
        {sel !== 'nuevo' && <button type="button" disabled={sinCupo} onClick={() => elegir('nuevo')} className={`${BOTON_SUAVE} disabled:cursor-not-allowed disabled:opacity-50`}><Plus size={16} aria-hidden="true" />Crear flujo</button>}
        {real && cupo && <span className="text-xs text-slate">{cupo.creados} de {cupo.max} {cupo.max === 1 ? 'flujo' : 'flujos'} de tu plan{sinCupo ? ': borra uno para crear otro' : ''}</span>}
      </div>

      <section aria-label="Lienzo del flujo" className="flujo-lienzo mt-4 rounded-2xl border border-edge">
        <div className="flex flex-wrap items-center gap-3 px-6 pt-5">
          <Workflow size={18} className="text-brand" aria-hidden="true" />
          <span className="text-sm font-semibold text-navy">{nombreLimpio || (guardado ? 'Flujo' : 'Flujo nuevo')}</span>
          {guardado && <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${borrador.activo ? 'bg-good-soft text-good' : 'bg-canvas text-slate'}`}>{borrador.activo ? 'Activo' : 'En pausa'}</span>}
        </div>
        <div className="overflow-x-auto px-6 pb-36 pt-8">
          <div className="flex min-w-max items-center">
            <Nodo n={1} icono={Workflow} titulo="Nombre" resumen={nombreLimpio || 'Ponle un nombre'} ok={ok.nombre} activo={nodo === 'nombre'} onClick={() => setNodo('nombre')} />
            <Conector hecho={ok.nombre} />
            <Nodo n={2} icono={Clock} titulo="Horarios" resumen={borrador.horarios.length ? [...borrador.horarios].sort().join(' · ') : 'Sin horarios'} ok={ok.horarios} activo={nodo === 'horarios'} onClick={() => setNodo('horarios')} />
            <Conector hecho={ok.horarios} />
            <Nodo n={3} icono={CalendarDays} titulo="Días activos" resumen={borrador.dias.length === 7 ? 'Todos los días' : borrador.dias.length ? unir(DIAS.filter((d) => borrador.dias.includes(d.id)).map((d) => d.texto.slice(0, 3))) : 'Elige días'} ok={ok.dias} activo={nodo === 'dias'} onClick={() => setNodo('dias')} />
            <Conector hecho={ok.dias} />
            <Nodo n={4} icono={Folder} titulo="Carpeta de Drive" resumen={borrador.carpeta ? borrador.carpeta.ruta : 'Elige una carpeta'} ok={ok.carpeta} activo={nodo === 'carpeta'} onClick={() => setNodo('carpeta')} />
            <Conector hecho={ok.carpeta} />
            <Nodo n={5} icono={ListOrdered} titulo="Qué video toma" resumen={texto(TOMAS, borrador.toma)} ok={ok.toma} activo={nodo === 'toma'} onClick={() => setNodo('toma')} />
            <Conector hecho={ok.toma && ok.carpeta} />
            <div className="relative shrink-0">
              <div className={`flex w-32 flex-col items-center rounded-2xl border border-dashed bg-white p-3 text-center ${ok.carpeta ? 'border-good' : 'border-edge opacity-50'}`}>
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-soft text-brand"><GitBranch size={15} aria-hidden="true" /></span>
                <span className="mt-2 text-sm font-semibold text-navy">¿Hay un video?</span>
              </div>
              <div aria-hidden="true" className="absolute left-1/2 top-full flex -translate-x-1/2 flex-col items-center">
                <span className="mt-1 text-[10px] font-semibold text-slate">No</span>
                <span className="h-6 w-0.5 bg-slate opacity-50" />
              </div>
              <div className="absolute left-1/2 top-full mt-9 flex w-36 -translate-x-1/2 items-center gap-2 rounded-2xl border border-edge bg-white p-3">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-canvas text-slate"><SkipForward size={15} aria-hidden="true" /></span>
                <span className="text-xs leading-snug text-slate">Se salta y no se publica nada</span>
              </div>
            </div>
            <Conector etiqueta="Sí" hecho={ok.carpeta} />
            <Nodo n={6} icono={Sparkles} titulo="Descripción (Gemini)" resumen={geminiOk(borrador.estilo, geminiListo) ? `${texto(TONOS, borrador.estilo.tono)} · ${texto(IDIOMAS, borrador.estilo.idioma)}` : 'Falta conectar Gemini'} ok={ok.estilo} activo={nodo === 'estilo'} onClick={() => setNodo('estilo')} />
            <Conector hecho={ok.estilo} />
            <Nodo n={7} icono={Layers} titulo="Adaptar por red" resumen={borrador.adaptar ? 'Una por red' : 'Igual en todas'} ok={ok.adaptar} activo={nodo === 'adaptar'} onClick={() => setNodo('adaptar')} />
            <Conector hecho={ok.adaptar} />
            <Nodo n={8} icono={Send} titulo="Redes" resumen={redesTxt || 'Elige dónde publicar'} ok={ok.redes} activo={nodo === 'redes'} onClick={() => setNodo('redes')} />
            <Conector hecho={ok.redes} />
            <Nodo n={9} icono={FolderInput} titulo="Mover a publicados" resumen={borrador.mover.activo ? `A «${borrador.mover.nombre.trim() || '…'}»` : 'No mueve nada'} ok={ok.mover} activo={nodo === 'mover'} onClick={() => setNodo('mover')} />
          </div>
        </div>
      </section>

      <section id="fl-paso" aria-label="Configuración del paso" className={`${TARJETA} mt-5 scroll-mt-20`}>
        <h2 className="text-lg font-semibold text-navy">{{ nombre: '1 · Nombre del flujo', horarios: '2 · Horarios de salida', dias: '3 · Días activos', carpeta: '4 · Carpeta de Drive', toma: '5 · Qué video toma', estilo: '6 · Estilo de las descripciones', adaptar: '7 · Adaptar la descripción por red', redes: '8 · Redes donde se publica', mover: '9 · Mover a publicados' }[nodo]}</h2>
        <div className="mt-3">
          {nodo === 'nombre' && <PanelNombre valor={borrador.nombre} onCambia={(v) => poner('nombre', v)} repetido={repetido} />}
          {nodo === 'horarios' && <PanelHorarios valor={borrador.horarios} onCambia={(v) => poner('horarios', v)} redesElegidas={borrador.redes} excede={excede} />}
          {nodo === 'carpeta' && <PanelCarpeta key={borrador.id} agente={agente} grupos={grupos} cuentasDrive={cuentasDrive} driveApi={driveApi} valor={borrador.carpeta} onCambia={(v) => poner('carpeta', v)} onIrDrive={onIrDrive} />}
          {nodo === 'estilo' && <PanelEstilo valor={borrador.estilo} onCambia={(v) => poner('estilo', v)} geminiListo={geminiListo} onIrGemini={onIrGemini} />}
          {nodo === 'redes' && <PanelRedes agente={agente} cfg={cfg} valor={borrador.redes} onCambia={(v) => poner('redes', v)} excede={excede} />}
          {nodo === 'dias' && <PanelDias valor={borrador.dias} onCambia={(v) => poner('dias', v)} />}
          {nodo === 'toma' && <PanelToma valor={borrador.toma} onCambia={(v) => poner('toma', v)} />}
          {nodo === 'adaptar' && <PanelAdaptar valor={borrador.adaptar} onCambia={(v) => poner('adaptar', v)} />}
          {nodo === 'mover' && <PanelMover valor={borrador.mover} onCambia={(v) => poner('mover', v)} carpeta={borrador.carpeta} />}
        </div>
        <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-edge pt-5">
          {pos > 0 && <button type="button" onClick={() => irPaso(pos - 1)} className={BOTON_SUAVE}><ArrowLeft size={16} aria-hidden="true" />Anterior</button>}
          {pos < ORDEN.length - 1 ? (
            <>
              <button type="button" disabled={!ok[nodo]} onClick={() => irPaso(pos + 1)} className={`${BOTON} disabled:cursor-not-allowed`}>Siguiente: {TITULO_CORTO[ORDEN[pos + 1]]}<ArrowRight size={18} aria-hidden="true" /></button>
              {!ok[nodo] && <span className="text-sm text-slate">Completa este paso para continuar.</span>}
            </>
          ) : <span className="text-sm text-slate">{listo ? 'Último paso: revisa el resumen y guarda.' : 'Último paso: completa lo que falta para poder guardar.'}</span>}
        </div>
      </section>

      {nodo === 'mover' && <section aria-label="Resumen del flujo" className={`${TARJETA} mt-5`}>
        <h2 className="text-lg font-semibold text-navy">Así funcionará</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-navy">{resumen}</p>
        {!listo && <p className="mt-3 text-xs text-slate">Faltan pasos por completar (los marcados con «!»).</p>}
        {aviso && <p role="status" className="mt-3 text-sm font-medium text-good">{aviso}</p>}
        {errorApi && <p role="alert" className="mt-3 text-sm font-medium text-rec">{errorApi}</p>}
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="button" disabled={!listo || ocupado} onClick={guardar} className={BOTON}><Check size={18} aria-hidden="true" />{guardado ? 'Guardar cambios' : 'Guardar flujo'}</button>
          {guardado && (
            <button type="button" disabled={ocupado} onClick={alternarActivo} className={BOTON_SUAVE}>{borrador.activo ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}{borrador.activo ? 'Pausar' : 'Activar'}</button>
          )}
          {guardado && (borrando ? (
            <>
              <button type="button" disabled={ocupado} onClick={borrar} className="inline-flex h-10 items-center gap-2 rounded-xl bg-rec px-4 text-sm font-semibold text-white"><Trash2 size={16} aria-hidden="true" />Sí, borrar</button>
              <button type="button" onClick={() => setBorrando(false)} className={BOTON_SUAVE}>No</button>
            </>
          ) : <button type="button" onClick={() => setBorrando(true)} className={BOTON_SUAVE}><Trash2 size={16} aria-hidden="true" />Borrar flujo</button>)}
        </div>
      </section>}
    </div>
  )
}
