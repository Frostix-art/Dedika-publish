import { useEffect, useMemo, useState } from 'react'
import { CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Plus, Search, TriangleAlert } from 'lucide-react'
import { MARCA_COLOR } from '../components/MarcasColor.jsx'
import GrupoTile from '../components/GrupoTile.jsx'

const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
const MESES_CORTO = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
const DIAS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
const DIAS_LARGO = ['Domingo', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado']
const NOMBRE_RED = { facebook: 'Facebook', tiktok: 'TikTok', youtube: 'YouTube' }
const VACIO = { publicaciones: [], resumen: { programadas: 0, publicadas: 0, problemas: 0 }, proximas: [] }
const MAX_POR_DIA = 2

const FOCO = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const SOMBRA = 'shadow-[0_1px_2px_rgba(30,27,75,.05),0_12px_28px_-16px_rgba(30,27,75,.18)]'
const ESTADOS = {
  programada: { etiqueta: 'Programadas', singular: 'Programada', punto: 'bg-brand', pill: 'bg-[#edeafe] text-[#4337b8]', badge: 'bg-[#edeafe] text-[#4337b8]', clave: 'programadas' },
  publicada: { etiqueta: 'Publicadas', singular: 'Publicada', punto: 'bg-good', pill: 'bg-good-soft text-[#136d4a]', badge: 'bg-good-soft text-[#136d4a]', clave: 'publicadas' },
  problema: { etiqueta: 'Con problema', singular: 'Con problema', punto: 'bg-[#e8a100]', pill: 'bg-[#fff2d9] text-[#7a4a00]', badge: 'bg-[#fff2d9] text-[#7a4a00]', clave: 'problemas' },
}

// ---- fechas (todo en hora local de la pantalla; las publicaciones traen su fecha como texto AAAA-MM-DDTHH:MM:SS)
const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const leerDia = (s) => { const [y, m, d] = s.slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d) }
const sumar = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
const lunesDe = (d) => sumar(d, -((d.getDay() + 6) % 7))
const hora12 = (cuando) => { const h = Number(cuando.slice(11, 13)); return `${h % 12 || 12}:${cuando.slice(14, 16)} ${h < 12 ? 'a.m.' : 'p.m.'}` }
const diasEntre = (a, b) => Math.round((leerDia(b) - leerDia(a)) / 86400000)

function cuandoAmigable(cuando, hoy) {
  const n = diasEntre(hoy, cuando)
  const dia = n === 0 ? 'Hoy' : n === 1 ? 'Mañana' : `${Number(cuando.slice(8, 10))} ${MESES_CORTO[Number(cuando.slice(5, 7)) - 1]}.`
  return `${dia} · ${hora12(cuando)}`
}

// Un mismo video en varias redes el mismo día es una sola pastilla con los logos de sus redes.
function juntar(lista) {
  const m = new Map()
  for (const p of lista) {
    const k = `${p.grupo_id}|${p.archivo_id}|${p.cuando.slice(0, 10)}|${p.historia ? 'h' : 'v'}`
    const x = m.get(k)
    if (!x) m.set(k, { key: k, grupo_id: p.grupo_id, titulo: p.historia ? `Historia · ${p.titulo}` : p.titulo, cuando: p.cuando, redes: [p.red], estados: [p.estado] })
    else {
      if (!x.redes.includes(p.red)) x.redes.push(p.red)
      x.estados.push(p.estado)
      if (p.cuando < x.cuando) x.cuando = p.cuando
    }
  }
  return [...m.values()]
    .map((x) => ({ ...x, estado: x.estados.includes('programada') ? 'programada' : x.estados.includes('problema') ? 'problema' : 'publicada' }))
    .sort((a, b) => a.cuando.localeCompare(b.cuando) || a.titulo.localeCompare(b.titulo))
}

// ---- piezas
function Redes({ redes, size = 14 }) {
  return (
    <span role="img" aria-label={`Redes: ${redes.map((r) => NOMBRE_RED[r] || r).join(', ')}`} className="flex shrink-0 items-center gap-1">
      {redes.map((r) => { const Marca = MARCA_COLOR[r]; return Marca ? <Marca key={r} size={size} /> : null })}
    </span>
  )
}

function Pastilla({ it, grupo, foto }) {
  const e = ESTADOS[it.estado]
  return (
    <div title={`${grupo.nombre} · ${it.titulo} · ${hora12(it.cuando)} · ${e.etiqueta.toLowerCase()}`} className={`rounded-lg px-2 py-1.5 ${e.pill}`}>
      <p className="flex items-center gap-1.5 text-[11px] font-semibold leading-tight">
        <GrupoTile grupo={grupo} size={14} foto={foto} />
        <span className="truncate">{it.titulo}</span>
      </p>
      <p className="mt-1 flex items-center gap-1.5">
        <Redes redes={it.redes} size={13} />
        <span className="truncate text-[10px] opacity-75">{hora12(it.cuando)}</span>
      </p>
    </div>
  )
}

function Dia({ d, dentro, esHoy, items, porGrupo, fotoPagina, expandido, onAlternar, todos, alto }) {
  const mostrados = todos || expandido ? items : items.slice(0, MAX_POR_DIA)
  const resto = items.length - MAX_POR_DIA
  return (
    <div className={`${alto} border-b border-r border-edge p-1.5 ${dentro ? 'bg-white' : 'bg-canvas'}`}>
      <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs ${esHoy ? 'bg-brand font-semibold text-white' : dentro ? 'font-medium text-navy' : 'text-slate/50'}`}>{d.getDate()}</span>
      <div className="mt-1 flex flex-col gap-1">
        {mostrados.map((it) => <Pastilla key={it.key} it={it} grupo={porGrupo.get(it.grupo_id)} foto={fotoPagina(it.grupo_id)} />)}
        {!todos && resto > 0 && (
          <button type="button" onClick={onAlternar} className={`self-start rounded px-1 text-left text-[11px] font-medium text-slate hover:text-brand ${FOCO}`}>
            {expandido ? 'Ver menos' : `+${resto} más`}
          </button>
        )}
      </div>
    </div>
  )
}

function Dato({ icono, tono, cifra, texto, punto }) {
  return (
    <div className={`flex items-center gap-4 rounded-2xl border border-edge bg-white px-5 py-4 ${SOMBRA}`}>
      <span className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${tono}`}>{icono}</span>
      <div>
        <p className="text-sm text-slate">{texto}</p>
        <p className="mt-0.5 flex items-center gap-2 text-2xl font-bold leading-none text-navy">{cifra}<span className={`h-2 w-2 rounded-full ${punto}`} aria-hidden="true" /></p>
      </div>
    </div>
  )
}

export default function Calendario({ grupos, cargando: cargandoGrupos = false, leer, fotoPagina = () => null, onNueva, onNuevoGrupo }) {
  const [vista, setVista] = useState('mes') // 'mes' | 'semana' | 'lista'
  const [ancla, setAncla] = useState(() => new Date())
  const [cuenta, setCuenta] = useState('todas')
  const [texto, setTexto] = useState('')
  const [ocultos, setOcultos] = useState(() => new Set())
  const [abierto, setAbierto] = useState(null)
  const [datos, setDatos] = useState(VACIO)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState(null)

  // Rango que se pide: el mes con sus días de relleno (para completar semanas), la semana, o el mes sin relleno en la lista.
  const { desde, hasta } = useMemo(() => {
    if (vista === 'semana') { const ini = lunesDe(ancla); return { desde: ini, hasta: sumar(ini, 6) } }
    const primero = new Date(ancla.getFullYear(), ancla.getMonth(), 1)
    const ultimo = new Date(ancla.getFullYear(), ancla.getMonth() + 1, 0)
    if (vista === 'lista') return { desde: primero, hasta: ultimo }
    return { desde: lunesDe(primero), hasta: sumar(lunesDe(ultimo), 6) }
  }, [vista, ancla])
  const desdeIso = iso(desde)
  const hastaIso = iso(hasta)

  useEffect(() => {
    let vivo = true
    setCargando(true)
    setError(null)
    leer(desdeIso, hastaIso)
      .then((j) => { if (vivo) setDatos({ ...VACIO, ...j }) })
      .catch((e) => { if (vivo) setError(e.message || 'No se pudo cargar el calendario.') })
      .finally(() => { if (vivo) setCargando(false) })
    return () => { vivo = false }
  }, [leer, desdeIso, hastaIso])

  // Muse Publish tiene su propio grupo interno (no sale en Mis grupos): la API lo manda aparte para que sus publicaciones tambien se vean aquí.
  const todosGrupos = useMemo(() => [...grupos, ...(datos.grupos_extra || [])], [grupos, datos.grupos_extra])
  const porGrupo = useMemo(() => new Map(todosGrupos.map((g) => [g.id, g])), [todosGrupos])
  const q = texto.trim().toLowerCase()
  const coincide = (p) => porGrupo.has(p.grupo_id) && (cuenta === 'todas' || p.grupo_id === cuenta)
    && (!q || p.titulo.toLowerCase().includes(q) || porGrupo.get(p.grupo_id).nombre.toLowerCase().includes(q))

  const items = useMemo(() => juntar(datos.publicaciones.filter((p) => coincide(p) && !ocultos.has(p.estado))), [datos, cuenta, q, ocultos, porGrupo]) // eslint-disable-line react-hooks/exhaustive-deps
  const proximas = useMemo(() => juntar(datos.proximas.filter(coincide)).slice(0, 5), [datos, cuenta, q, porGrupo]) // eslint-disable-line react-hooks/exhaustive-deps
  const porDia = useMemo(() => {
    const m = new Map()
    items.forEach((it) => { const k = it.cuando.slice(0, 10); m.set(k, [...(m.get(k) || []), it]) })
    return m
  }, [items])

  if (cargandoGrupos) return <div className="flex-1" />
  if (!grupos.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-6 py-16 text-center">
        <h1 className="max-w-md text-3xl font-bold leading-tight tracking-tight text-navy sm:text-4xl">Primero crea un grupo</h1>
        <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate">Aquí verás todo lo que programes y publiques en las cuentas de tus grupos.</p>
        <button type="button" onClick={onNuevoGrupo} className={`mt-8 inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink ${FOCO}`}>Crear grupo</button>
      </div>
    )
  }

  const hoy = new Date()
  const hoyIso = iso(hoy)
  const dias = []
  for (let d = desde; d <= hasta; d = sumar(d, 1)) dias.push(d)
  const mover = (n) => setAncla((a) => (vista === 'semana' ? sumar(a, 7 * n) : new Date(a.getFullYear(), a.getMonth() + n, 1)))
  const alternarEstado = (e) => setOcultos((s) => { const n = new Set(s); if (n.has(e)) n.delete(e); else n.add(e); return n })
  const titulo = vista === 'semana'
    ? `${desde.getDate()}${desde.getMonth() === hasta.getMonth() ? '' : ` ${MESES_CORTO[desde.getMonth()]}.`} – ${hasta.getDate()} ${MESES_CORTO[hasta.getMonth()]}. ${hasta.getFullYear()}`
    : `${MESES[ancla.getMonth()]} ${ancla.getFullYear()}`
  const celda = (d, i, extra) => (
    <Dia key={iso(d)} d={d} dentro={vista === 'semana' || d.getMonth() === ancla.getMonth()} esHoy={iso(d) === hoyIso} items={porDia.get(iso(d)) || []}
      porGrupo={porGrupo} fotoPagina={fotoPagina} expandido={abierto === iso(d)} onAlternar={() => setAbierto(abierto === iso(d) ? null : iso(d))} {...extra} />
  )
  const flecha = `flex h-9 w-9 items-center justify-center rounded-lg text-slate transition hover:bg-brand-soft hover:text-brand ${FOCO}`
  const r = datos.resumen

  return (
    <div className="w-full px-4 py-8 sm:px-8 lg:py-10">
      <div className="flex flex-wrap items-center gap-5">
        <span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl border border-edge bg-white text-brand shadow-[0_12px_24px_-12px_rgba(30,27,75,.35)]">
          <CalendarDays size={30} strokeWidth={1.8} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <h1 className="text-4xl font-bold tracking-tight text-navy">Calendario</h1>
          <p className="mt-1 text-base text-slate">Gestiona y visualiza todas tus publicaciones en un solo lugar.</p>
        </div>
        <button type="button" onClick={onNueva}
          className={`inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white shadow-[0_10px_22px_-10px_rgba(91,75,234,.8)] transition hover:bg-brand-ink ${FOCO}`}>
          <Plus size={18} aria-hidden="true" /> Nueva publicación
        </button>
      </div>

      <div className="mt-7 flex flex-col gap-6 xl:flex-row xl:items-start">
        <div className="flex min-w-0 flex-1 flex-col gap-5">
          <div className="grid gap-4 md:grid-cols-3">
            <Dato icono={<CalendarDays size={22} aria-hidden="true" />} tono="bg-[#e2dffd] text-brand" cifra={r.programadas} texto="Programadas" punto="bg-brand" />
            <Dato icono={<Check size={24} strokeWidth={2.4} aria-hidden="true" />} tono="bg-good-soft text-good" cifra={r.publicadas} texto="Publicadas" punto="bg-good" />
            <Dato icono={<TriangleAlert size={22} aria-hidden="true" />} tono="bg-[#fff2d9] text-[#9a5b00]" cifra={r.problemas} texto="Con problema" punto="bg-[#e8a100]" />
          </div>

          <div className={`flex items-center gap-3 rounded-2xl border border-edge bg-white px-4 py-3 ${SOMBRA}`}>
            <button type="button" onClick={() => setCuenta('todas')} aria-pressed={cuenta === 'todas'}
              className={`shrink-0 rounded-full px-3 py-1.5 text-[13px] font-semibold transition ${cuenta === 'todas' ? 'bg-brand-soft text-brand' : 'text-navy hover:bg-canvas'} ${FOCO}`}>Todas las cuentas</button>
            <span className="h-7 w-px shrink-0 bg-edge" aria-hidden="true" />
            <div className="flex flex-1 items-center gap-2 overflow-x-auto py-0.5">
              {todosGrupos.map((g) => (
                <button key={g.id} type="button" onClick={() => setCuenta(cuenta === g.id ? 'todas' : g.id)} aria-pressed={cuenta === g.id}
                  className={`inline-flex shrink-0 items-center gap-2 rounded-full py-1 pl-1.5 pr-3 text-[13px] font-medium transition ${cuenta === g.id ? 'bg-brand-soft text-brand ring-1 ring-brand/30' : 'bg-[#f4f3ff] text-navy hover:bg-brand-soft'} ${FOCO}`}>
                  <GrupoTile grupo={g} size={24} foto={fotoPagina(g.id)} />{g.nombre}
                </button>
              ))}
            </div>
          </div>

          <section aria-label="Calendario de publicaciones" className={`rounded-2xl border border-edge bg-white p-5 ${SOMBRA}`}>
            <div className="flex flex-wrap items-center gap-3">
              <button type="button" onClick={() => mover(-1)} aria-label={vista === 'semana' ? 'Semana anterior' : 'Mes anterior'} className={flecha}><ChevronLeft size={20} aria-hidden="true" /></button>
              <h2 className="min-w-[10rem] text-xl font-bold text-navy" aria-live="polite">{titulo}</h2>
              <button type="button" onClick={() => mover(1)} aria-label={vista === 'semana' ? 'Semana siguiente' : 'Mes siguiente'} className={flecha}><ChevronRight size={20} aria-hidden="true" /></button>
              <button type="button" onClick={() => setAncla(new Date())} className={`h-9 rounded-lg border border-edge px-3 text-sm font-medium text-slate transition hover:border-brand hover:text-brand ${FOCO}`}>Hoy</button>
              <div role="group" aria-label="Vista del calendario" className="ml-auto inline-flex rounded-xl border border-edge bg-white p-0.5">
                {[['mes', 'Mes'], ['semana', 'Semana'], ['lista', 'Lista']].map(([id, t]) => (
                  <button key={id} type="button" onClick={() => setVista(id)} aria-pressed={vista === id}
                    className={`h-9 rounded-[10px] px-4 text-sm font-medium transition ${vista === id ? 'bg-brand text-white shadow-sm' : 'text-slate hover:text-navy'} ${FOCO}`}>{t}</button>
                ))}
              </div>
            </div>

            {error && <p role="alert" className="mt-4 rounded-xl border border-[#fbd9de] bg-[#fff5f6] px-4 py-3 text-sm text-rec">{error}</p>}

            <div className={`mt-5 transition-opacity ${cargando ? 'opacity-60' : ''}`} aria-busy={cargando}>
              {vista === 'lista' ? (
                <ListaDias porDia={porDia} porGrupo={porGrupo} fotoPagina={fotoPagina} cargando={cargando} />
              ) : (
                <div className="overflow-x-auto">
                  <div className="min-w-[760px]">
                    <div className="grid grid-cols-7 rounded-t-xl bg-[#f6f5ff] text-center text-xs font-semibold text-slate">
                      {(vista === 'semana' ? dias : DIAS.map((n) => n)).map((x, i) => (
                        <div key={i} className="py-3">{vista === 'semana' ? `${DIAS[i]} ${x.getDate()}` : x}</div>
                      ))}
                    </div>
                    <div className="grid grid-cols-7 border-l border-t border-edge">
                      {dias.map((d, i) => celda(d, i, vista === 'semana' ? { todos: true, alto: 'min-h-[320px]' } : { todos: false, alto: 'min-h-[112px]' }))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </section>
        </div>

        <aside aria-label="Filtros y próximas publicaciones" className={`flex flex-col gap-6 rounded-2xl border border-edge bg-white p-5 xl:w-[340px] xl:shrink-0 ${SOMBRA}`}>
          <label className="relative block">
            <span className="sr-only">Cuenta</span>
            <CalendarDays size={18} aria-hidden="true" className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-brand" />
            <select value={cuenta} onChange={(e) => setCuenta(e.target.value)}
              className={`h-12 w-full appearance-none rounded-xl border border-edge bg-white pl-11 pr-10 text-sm font-semibold text-navy ${FOCO}`}>
              <option value="todas">Todas las cuentas</option>
              {todosGrupos.map((g) => <option key={g.id} value={g.id}>{g.nombre}</option>)}
            </select>
            <ChevronDown size={18} aria-hidden="true" className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-slate" />
          </label>
          <label className="relative block">
            <span className="sr-only">Buscar publicaciones</span>
            <Search size={16} aria-hidden="true" className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate" />
            <input type="search" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Buscar publicaciones…"
              className={`h-11 w-full rounded-xl border border-edge bg-white pl-10 pr-3 text-sm text-navy placeholder:text-slate/70 ${FOCO}`} />
          </label>

          <div>
            <h2 className="text-sm font-bold text-navy">Filtrar por estado</h2>
            <ul className="mt-3 flex flex-col gap-1">
              {Object.entries(ESTADOS).map(([id, e]) => (
                <li key={id}>
                  <button type="button" onClick={() => alternarEstado(id)} aria-pressed={!ocultos.has(id)}
                    className={`flex w-full items-center gap-3 rounded-lg px-2 py-2 text-sm transition hover:bg-canvas ${ocultos.has(id) ? 'opacity-45' : ''} ${FOCO}`}>
                    <span className={`h-2.5 w-2.5 rounded-full ${e.punto}`} aria-hidden="true" />
                    <span className="flex-1 text-left text-navy">{e.etiqueta}</span>
                    <span className="min-w-[2rem] rounded-md bg-canvas px-2 py-0.5 text-center text-xs font-semibold text-slate">{r[e.clave]}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div className="border-t border-edge pt-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-navy">Próximas publicaciones</h2>
              <button type="button" onClick={() => { setAncla(new Date()); setVista('lista') }} className={`rounded text-xs font-semibold text-brand hover:underline ${FOCO}`}>Ver todas</button>
            </div>
            {proximas.length === 0 ? (
              <p className="mt-4 text-sm leading-relaxed text-slate">No hay nada programado por ahora.</p>
            ) : (
              <ul className="mt-4 flex flex-col gap-4">
                {proximas.map((it) => {
                  const g = porGrupo.get(it.grupo_id)
                  return (
                    <li key={it.key} className="flex items-center gap-3">
                      <GrupoTile grupo={g} size={48} foto={fotoPagina(g.id)} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-semibold text-navy">{g.nombre}</p>
                        <p className="truncate text-[13px] text-slate">{it.titulo}</p>
                        <p className="truncate text-xs text-slate/80">{cuandoAmigable(it.cuando, hoyIso)}</p>
                      </div>
                      <Redes redes={it.redes} size={22} />
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}

// Vista Lista: lo del mes, día por día.
function ListaDias({ porDia, porGrupo, fotoPagina, cargando }) {
  const dias = [...porDia.entries()].sort(([a], [b]) => a.localeCompare(b))
  if (!dias.length) return <p role="status" className="py-10 text-center text-sm text-slate">{cargando ? 'Cargando…' : 'No hay publicaciones en este periodo.'}</p>
  return (
    <div className="flex flex-col gap-6">
      {dias.map(([dia, lista]) => {
        const d = leerDia(dia)
        return (
          <section key={dia} aria-label={dia}>
            <h3 className="text-sm font-bold text-navy">{DIAS_LARGO[d.getDay()]} {d.getDate()} de {MESES[d.getMonth()].toLowerCase()}</h3>
            <ul className="mt-2 flex flex-col gap-2">
              {lista.map((it) => {
                const g = porGrupo.get(it.grupo_id)
                const e = ESTADOS[it.estado]
                return (
                  <li key={it.key} className="flex flex-wrap items-center gap-3 rounded-xl border border-edge p-3">
                    <GrupoTile grupo={g} size={40} foto={fotoPagina(g.id)} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-navy">{it.titulo}</p>
                      <p className="truncate text-xs text-slate">{g.nombre}</p>
                    </div>
                    <Redes redes={it.redes} size={20} />
                    <span className="w-20 text-right text-xs text-slate">{hora12(it.cuando)}</span>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${e.badge}`}>{e.singular}</span>
                  </li>
                )
              })}
            </ul>
          </section>
        )
      })}
    </div>
  )
}
