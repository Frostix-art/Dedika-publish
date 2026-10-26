import { useEffect, useMemo, useState } from 'react'
import { CalendarClock, CalendarRange, Eye, Heart, Share2, Users } from 'lucide-react'
import { Facebook, TikTok, YouTube } from '../components/Iconos.jsx'
import { NOMBRE_RED } from '../panelDatos.js'
import { compacto, cuandoRelativo, delFiltro, entero, ganancias, mejorVideo, proximoYUltimo, seguidoresDe, alcanceDe, serieTotal, totales } from '../estadisticasDatos.js'
import { LOCALE } from '../i18n/index.js'

// Estadísticas: lo básico y con aire. Seguidores por página, alcance del día, próxima publicación, crecimiento, mejor video,
// el próximo lanzamiento y hasta qué día está programada cada página. Lo que una red no pudo leer se ve como "—" (nunca un cero inventado).
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const PERIODOS = [{ dias: 7, texto: '7 días' }, { dias: 30, texto: '30 días' }, { dias: 90, texto: '90 días' }]

function Esqueleto({ className = 'h-40' }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-xl bg-canvas ${className}`} />
}

function Insignia({ red, size = 20 }) {
  if (red === 'facebook') return <span className="text-[#1877f2]" title="Facebook"><Facebook size={size} /></span>
  if (red === 'youtube') return <span className="text-[#ff0000]" title="YouTube"><YouTube size={size} /></span>
  return <span className="flex items-center justify-center rounded-full bg-black text-white" style={{ width: size, height: size }} title="TikTok"><TikTok size={Math.round(size * 0.6)} /></span>
}

function Avatar({ foto, nombre }) {
  const [rota, setRota] = useState(false)
  if (foto && !rota) return <img src={foto} alt="" onError={() => setRota(true)} className="h-10 w-10 shrink-0 rounded-xl object-cover" />
  return <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-sm font-semibold text-brand">{String(nombre || '?').trim()[0]?.toUpperCase() || '?'}</span>
}

function Cifra({ Icono, titulo, valor, nota, tono = 'bg-brand-soft text-brand' }) {
  return (
    <article className={TARJETA}>
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-slate">{titulo}</h3>
        <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${tono}`}><Icono size={19} strokeWidth={1.9} aria-hidden="true" /></span>
      </div>
      <p className="mt-3 text-3xl font-semibold tracking-tight text-navy">{valor}</p>
      <p className="mt-1 text-xs text-slate">{nota}</p>
    </article>
  )
}

function Lanzamiento({ Icono, titulo, dato, nombreGrupo, vacio, tono }) {
  return (
    <article className={TARJETA}>
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-slate">{titulo}</h3>
        <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${tono}`}><Icono size={19} strokeWidth={1.9} aria-hidden="true" /></span>
      </div>
      {dato ? (
        <>
          <p className="mt-3 line-clamp-2 text-base font-semibold leading-snug text-navy">{dato.titulo}</p>
          <p className="mt-2 flex items-center gap-2 text-xs text-slate"><Insignia red={dato.red} size={16} /><span className="truncate">{nombreGrupo(dato.grupo_id)} · {cuandoRelativo(dato.cuando)}</span></p>
        </>
      ) : <p className="mt-3 text-sm leading-relaxed text-slate">{vacio}</p>}
    </article>
  )
}

function Crecimiento({ serie }) {
  const [activo, setActivo] = useState(null)
  if (serie.length < 2) {
    return <p className="flex h-52 items-center text-sm leading-relaxed text-slate">La gráfica se va llenando con un punto cada día. Vuelve mañana para ver cómo avanzan tus seguidores.</p>
  }
  const n = serie.length
  const PAD = 8 // margen vertical interno (%) para que la línea no pegue con los bordes
  const vs = serie.map((p) => p.valor)
  const min = Math.min(...vs), max = Math.max(...vs)
  const holgura = Math.max(1, Math.round((max - min) * 0.15))
  const yMin = Math.max(0, Math.floor(min - holgura)), yMax = Math.ceil(max + holgura)
  const rango = yMax - yMin || 1
  const xp = (i) => (i / (n - 1)) * 100
  const yp = (v) => PAD + (1 - (v - yMin) / rango) * (100 - 2 * PAD)
  // Marcas del eje vertical: 4 valores enteros, sin repetirse.
  const marcas = [...new Set([0, 1 / 3, 2 / 3, 1].map((f) => Math.round(yMin + f * rango)))]
  // Fechas del eje horizontal: hasta 5, repartidas parejo.
  const nMarcasX = Math.min(5, n)
  const idxX = [...new Set(Array.from({ length: nMarcasX }, (_, k) => Math.round((k / (nMarcasX - 1)) * (n - 1))))]
  const corto = (dia) => new Intl.DateTimeFormat(LOCALE, { day: 'numeric', month: 'short' }).format(new Date(`${dia}T12:00:00`)).replace(/\./g, '')
  const largo = (dia) => new Intl.DateTimeFormat(LOCALE, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(`${dia}T12:00:00`)).replace(/\./g, '')
  const linea = serie.map((p, i) => `${i ? 'L' : 'M'} ${xp(i).toFixed(2)} ${yp(p.valor).toFixed(2)}`).join(' ')
  const area = `${linea} L 100 100 L 0 100 Z`

  const mover = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    if (!r.width) return
    const f = (e.clientX - r.left) / r.width
    setActivo(Math.min(n - 1, Math.max(0, Math.round(f * (n - 1)))))
  }
  const p = activo != null ? serie[activo] : null
  const cambio = p && activo > 0 ? p.valor - serie[activo - 1].valor : null
  const desdeInicio = p ? p.valor - serie[0].valor : null
  const signo = (v) => `${v >= 0 ? '+' : ''}${entero(v)}`
  const alinear = activo == null ? '' : xp(activo) < 15 ? '0%' : xp(activo) > 85 ? '-100%' : '-50%'

  return (
    <div>
      <div className="flex">
        {/* Eje vertical: cuántos seguidores */}
        <div className="relative h-52 w-12 shrink-0" aria-hidden="true">
          {marcas.map((m) => (
            <span key={m} className="absolute right-2 -translate-y-1/2 text-[11px] tabular-nums text-slate" style={{ top: `${yp(m)}%` }}>{entero(m)}</span>
          ))}
        </div>
        <div className="relative h-52 min-w-0 flex-1 cursor-crosshair touch-pan-y select-none" onPointerMove={mover} onPointerDown={mover} onPointerLeave={() => setActivo(null)}
          role="img" aria-label={`Seguidores de ${entero(vs[0])} a ${entero(vs[n - 1])} entre el ${corto(serie[0].dia)} y el ${corto(serie[n - 1].dia)}`}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible">
            <defs><linearGradient id="relleno-crecimiento" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--color-brand)" stopOpacity="0.18" /><stop offset="1" stopColor="var(--color-brand)" stopOpacity="0" /></linearGradient></defs>
            {marcas.map((m) => <line key={m} x1="0" x2="100" y1={yp(m)} y2={yp(m)} stroke="var(--color-edge)" strokeDasharray="4 6" vectorEffect="non-scaling-stroke" />)}
            <path d={area} fill="url(#relleno-crecimiento)" />
            <path d={linea} fill="none" stroke="var(--color-brand)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            {activo != null && <line x1={xp(activo)} x2={xp(activo)} y1="0" y2="100" stroke="var(--color-brand)" strokeOpacity="0.35" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />}
          </svg>
          {/* Punto final siempre visible; punto activo al pasar el mouse */}
          <span aria-hidden="true" className="pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-brand bg-white" style={{ left: `${xp(n - 1)}%`, top: `${yp(vs[n - 1])}%` }} />
          {p && (
            <>
              <span aria-hidden="true" className="pointer-events-none absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-brand bg-white shadow" style={{ left: `${xp(activo)}%`, top: `${yp(p.valor)}%` }} />
              <div role="status" className="pointer-events-none absolute z-10 min-w-[9rem] rounded-xl border border-edge bg-white px-3 py-2 text-xs shadow-[0_10px_30px_-10px_rgba(23,21,63,0.35)]"
                style={{ left: `${xp(activo)}%`, bottom: `calc(${100 - yp(p.valor)}% + 14px)`, transform: `translateX(${alinear})` }}>
                <p className="capitalize text-slate">{largo(p.dia)}</p>
                <p className="mt-0.5 text-base font-semibold tabular-nums text-navy">{entero(p.valor)} <span className="text-xs font-medium text-slate">seguidores</span></p>
                {cambio != null && <p className={`mt-0.5 tabular-nums ${cambio > 0 ? 'text-good' : cambio < 0 ? 'text-rec' : 'text-slate'}`}>{signo(cambio)} vs. día anterior</p>}
                {activo > 0 && <p className="tabular-nums text-slate">{signo(desdeInicio)} desde el {corto(serie[0].dia)}</p>}
              </div>
            </>
          )}
        </div>
      </div>
      {/* Eje horizontal: fechas */}
      <div className="relative ml-12 mt-2 h-4 text-xs text-slate" aria-hidden="true">
        {idxX.map((i) => (
          <span key={i} className="absolute whitespace-nowrap" style={{ left: `${xp(i)}%`, transform: `translateX(${i === 0 ? '0' : i === n - 1 ? '-100%' : '-50%'})` }}>{corto(serie[i].dia)}</span>
        ))}
      </div>
    </div>
  )
}

const diaCorto = (dia) => new Intl.DateTimeFormat(LOCALE, { day: 'numeric', month: 'short' }).format(new Date(`${dia}T12:00:00`)).replace(/\./g, '')
const diaLargo = (dia) => new Intl.DateTimeFormat(LOCALE, { weekday: 'short', day: 'numeric', month: 'short' }).format(new Date(`${dia}T12:00:00`)).replace(/\./g, '')
const conSigno = (v) => `${v > 0 ? '+' : ''}${entero(v)}`
const colorCambio = (v) => (v > 0 ? 'text-good' : v < 0 ? 'text-rec' : 'text-slate')

// Lo que la línea no dice: cuántos seguidores entraron CADA día (no acumulado), cuándo fue el mejor día y el detalle día por día.
function PorDia({ datos, serie }) {
  if (!datos.length) return null
  const total = datos.reduce((s, d) => s + d.cambio, 0)
  const mejor = datos.reduce((m, d) => (d.cambio > m.cambio ? d : m), datos[0])
  const promedio = total / datos.length
  const maxAbs = Math.max(1, ...datos.map((d) => Math.abs(d.cambio)))
  const rotulos = datos.length <= 15
  const totalDe = new Map(serie.map((p) => [p.dia, p.valor]))
  return (
    <div className="mt-6 border-t border-edge pt-5">
      <h3 className="text-sm font-semibold text-navy">Seguidores nuevos por día</h3>
      <p className="mt-1 text-xs text-slate">
        <span className={`font-semibold ${colorCambio(total)}`}>{conSigno(total)}</span> en {datos.length} {datos.length === 1 ? 'día' : 'días'}
        {mejor.cambio > 0 && <> · mejor día: <span className="font-semibold text-navy">{diaCorto(mejor.dia)} ({conSigno(mejor.cambio)})</span></>}
        {' '}· promedio {promedio >= 0 ? '+' : ''}{promedio.toLocaleString(LOCALE, { maximumFractionDigits: 1 })} por día
      </p>
      <div className="mt-4 flex h-28 items-end gap-1" role="img" aria-label={`Seguidores nuevos por día, del ${diaCorto(datos[0].dia)} al ${diaCorto(datos[datos.length - 1].dia)}`}>
        {datos.map((d) => (
          <div key={d.dia} title={`${diaLargo(d.dia)}: ${conSigno(d.cambio)}`} className="flex h-full min-w-0 flex-1 flex-col justify-end">
            {rotulos && <span className={`mb-1 text-center text-[10px] font-semibold tabular-nums ${colorCambio(d.cambio)}`}>{conSigno(d.cambio)}</span>}
            <div className={`w-full rounded-t ${d.cambio < 0 ? 'bg-rec' : d.cambio > 0 ? 'bg-brand' : 'bg-edge'}`} style={{ height: `${Math.max(3, (Math.abs(d.cambio) / maxAbs) * (rotulos ? 70 : 100))}%` }} />
          </div>
        ))}
      </div>
      {rotulos ? (
        <div className="mt-1 flex gap-1" aria-hidden="true">
          {datos.map((d) => <span key={d.dia} className="min-w-0 flex-1 text-center text-[10px] leading-tight text-slate">{diaCorto(d.dia)}</span>)}
        </div>
      ) : (
        <div className="mt-1 flex justify-between text-[10px] text-slate" aria-hidden="true"><span>{diaCorto(datos[0].dia)}</span><span>{diaCorto(datos[datos.length - 1].dia)}</span></div>
      )}
      <div className="mt-5 max-h-64 overflow-y-auto rounded-xl border border-edge">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-white text-xs text-slate">
            <tr><th scope="col" className="px-4 py-2 text-left font-medium">Día</th><th scope="col" className="px-4 py-2 text-right font-medium">Nuevos ese día</th><th scope="col" className="px-4 py-2 text-right font-medium">Total ese día</th></tr>
          </thead>
          <tbody>
            {[...datos].reverse().map((d) => (
              <tr key={d.dia} className="border-t border-edge">
                <td className="px-4 py-2 capitalize text-navy">{diaLargo(d.dia)}</td>
                <td className={`px-4 py-2 text-right font-semibold tabular-nums ${colorCambio(d.cambio)}`}>{conSigno(d.cambio)}</td>
                <td className="px-4 py-2 text-right tabular-nums text-slate">{entero(totalDe.get(d.dia))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function Estadisticas({ grupos, cargando, leer, fotoPagina, onNuevoGrupo }) {
  const [datos, setDatos] = useState({ cargando: true })
  const [filtro, setFiltro] = useState(null)
  const [dias, setDias] = useState(30)

  useEffect(() => {
    if (cargando) return undefined
    let vivo = true
    setDatos({ cargando: true })
    leer().then((r) => { if (vivo) setDatos({ cargando: false, grupos: r.grupos || [], avisos: r.avisos || [] }) })
      .catch(() => { if (vivo) setDatos({ cargando: false, error: true }) })
    return () => { vivo = false }
  }, [leer, cargando])

  const nombreGrupo = (id) => grupos.find((g) => g.id === id)?.nombre || 'tu grupo'
  const visibles = useMemo(() => delFiltro(datos.grupos || [], filtro), [datos.grupos, filtro])
  const t = useMemo(() => totales(visibles, dias), [visibles, dias])
  const serie = useMemo(() => serieTotal(visibles, dias), [visibles, dias])
  const porDia = useMemo(() => ganancias(visibles, dias), [visibles, dias])
  const { proximo, ultimo } = useMemo(() => proximoYUltimo(visibles), [visibles])
  const mejor = useMemo(() => mejorVideo(visibles), [visibles])
  const sinGrupos = !cargando && !grupos.length
  const espera = cargando || datos.cargando

  return (
    <div className="w-full px-4 pb-14 pt-3 sm:px-8">
      <h1 className="text-3xl font-semibold tracking-tight text-navy sm:text-4xl">Estadísticas</h1>
      <p className="mt-1 text-[15px] text-navy/70">Cómo van tus páginas: seguidores, alcance y lo que sigue por publicar.</p>

      {sinGrupos && (
        <div className="mt-10 max-w-md">
          <p className="text-sm leading-relaxed text-slate">Aún no tienes grupos. Crea uno y conecta sus redes para ver aquí sus números.</p>
          <button type="button" onClick={onNuevoGrupo} className="mt-5 inline-flex h-11 items-center justify-center rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">Crear grupo</button>
        </div>
      )}

      {!sinGrupos && (
        <>
          <div role="group" aria-label="Filtrar por grupo" className="mt-6 flex flex-wrap gap-2">
            {[{ id: null, nombre: 'Todas' }, ...grupos].map((g) => (
              <button key={g.id || 'todas'} type="button" aria-pressed={filtro === g.id} onClick={() => setFiltro(g.id)}
                className={`h-10 max-w-[14rem] truncate rounded-full border px-4 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${filtro === g.id ? 'border-brand bg-brand text-white' : 'border-edge bg-white text-navy hover:bg-canvas'}`}>
                {g.nombre}
              </button>
            ))}
          </div>

          {datos.error && <p role="alert" className="mt-6 text-sm text-rec">No pude leer las estadísticas ahora. Inténtalo de nuevo en un momento.</p>}

          <section aria-label="Resumen" className="mt-6 grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
            {espera ? [0, 1, 2, 3].map((i) => <Esqueleto key={i} className="h-36" />) : (
              <>
                <Cifra Icono={Users} titulo="Seguidores" valor={compacto(t.seguidores)}
                  nota={t.nuevos != null ? `${t.nuevos >= 0 ? '+' : ''}${entero(t.nuevos)} en ${dias} días` : 'Suma de tus páginas conectadas'} />
                <Cifra Icono={Eye} titulo="Alcance del día" valor={compacto(t.alcance)} nota="Personas alcanzadas en el último día medido" tono="bg-[#e8f0ff] text-[#3b6fe0]" />
                <Lanzamiento Icono={CalendarClock} titulo="Próximo lanzamiento" dato={proximo} nombreGrupo={nombreGrupo} vacio="No hay nada programado todavía." tono="bg-brand-soft text-brand" />
                <Lanzamiento Icono={CalendarRange} titulo="Último programado" dato={ultimo} nombreGrupo={nombreGrupo} vacio="No hay nada programado todavía." tono="bg-good-soft text-good" />
              </>
            )}
          </section>

          <section aria-label="Crecimiento y mejor video" className="mt-5 grid gap-5 lg:grid-cols-3">
            <article className={`${TARJETA} lg:col-span-2`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-semibold text-navy">Crecimiento en el tiempo</h2>
                <div role="group" aria-label="Periodo" className="flex gap-1 rounded-xl bg-canvas p-1">
                  {PERIODOS.map((p) => (
                    <button key={p.dias} type="button" aria-pressed={dias === p.dias} onClick={() => setDias(p.dias)}
                      className={`h-8 rounded-lg px-3 text-xs font-semibold transition ${dias === p.dias ? 'bg-white text-navy shadow-sm' : 'text-slate hover:text-navy'}`}>{p.texto}</button>
                  ))}
                </div>
              </div>
              <div className="mt-5">{espera ? <Esqueleto className="h-52" /> : <Crecimiento serie={serie} />}</div>
              {!espera && <PorDia datos={porDia} serie={serie} />}
            </article>

            <article className={TARJETA}>
              <h2 className="text-lg font-semibold text-navy">Mejor video a la fecha</h2>
              {espera ? <Esqueleto className="mt-5 h-52" /> : !mejor ? (
                <p className="mt-5 text-sm leading-relaxed text-slate">Cuando tus redes reporten vistas, aquí verás el video que más ha funcionado.</p>
              ) : (
                <>
                  <p className="mt-5 line-clamp-3 text-base font-semibold leading-snug text-navy">{mejor.titulo}</p>
                  <p className="mt-2 flex items-center gap-2 text-xs text-slate"><Insignia red={mejor.red} size={16} /><span className="truncate">{nombreGrupo(mejor.grupo_id)} · {NOMBRE_RED[mejor.red] || mejor.red}</span></p>
                  <dl className="mt-6 grid grid-cols-3 gap-3 text-center">
                    {[[Eye, 'Vistas', mejor.vistas], [Heart, 'Me gusta', mejor.me_gusta], [Share2, 'Compartidos', mejor.compartidos]].map(([Ic, n, v]) => (
                      <div key={n} className="rounded-xl bg-canvas px-2 py-3">
                        <dt className="flex items-center justify-center gap-1 text-[11px] text-slate"><Ic size={12} aria-hidden="true" />{n}</dt>
                        <dd className="mt-1 text-lg font-semibold text-navy">{compacto(v)}</dd>
                      </div>
                    ))}
                  </dl>
                </>
              )}
            </article>
          </section>

          <section aria-labelledby="por-pagina" className="mt-5">
            <div className={TARJETA}>
              <h2 id="por-pagina" className="text-lg font-semibold text-navy">Rendimiento por página</h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead><tr className="text-xs text-slate">
                    <th scope="col" className="pb-3 pr-4 font-medium">Página</th>
                    <th scope="col" className="pb-3 pr-4 font-medium">Redes</th>
                    <th scope="col" className="pb-3 pr-4 text-right font-medium">Seguidores</th>
                    <th scope="col" className="pb-3 pr-4 text-right font-medium">Alcance del día</th>
                    <th scope="col" className="pb-3 pr-4 font-medium">Próxima publicación</th>
                    <th scope="col" className="pb-3 font-medium">Programado hasta</th>
                  </tr></thead>
                  <tbody>
                    {espera && [0, 1, 2].map((i) => <tr key={i}><td colSpan={6} className="py-2"><Esqueleto className="h-12" /></td></tr>)}
                    {!espera && visibles.map((g) => (
                      <tr key={g.grupo_id} className="border-t border-edge">
                        <td className="py-4 pr-4"><span className="flex items-center gap-3"><Avatar foto={fotoPagina(g.grupo_id)} nombre={nombreGrupo(g.grupo_id)} /><span className="truncate font-semibold text-navy">{nombreGrupo(g.grupo_id)}</span></span></td>
                        <td className="py-4 pr-4"><span className="flex items-center gap-1.5">{g.redes.length ? g.redes.map((r) => <Insignia key={r.red} red={r.red} size={20} />) : <span className="text-slate">—</span>}</span></td>
                        <td className="py-4 pr-4 text-right font-semibold text-navy">{compacto(seguidoresDe(g))}</td>
                        <td className="py-4 pr-4 text-right text-navy">{compacto(alcanceDe(g))}</td>
                        <td className="py-4 pr-4 text-slate">{g.proxima ? <>{g.proxima.titulo}<span className="block text-xs">{cuandoRelativo(g.proxima.cuando)}</span></> : 'Sin programar'}</td>
                        <td className="py-4 text-slate">{g.ultima ? <>{cuandoRelativo(g.ultima.cuando)}<span className="block truncate text-xs">{g.ultima.titulo}</span></> : 'Sin programar'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!espera && datos.avisos?.length > 0 && <p className="mt-4 text-xs text-[#b36b00]">{datos.avisos.join(' ')}</p>}
            </div>
          </section>
        </>
      )}
    </div>
  )
}
