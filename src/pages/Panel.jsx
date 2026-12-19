import { useEffect, useMemo, useState } from 'react'
import { CalendarDays, Sparkles, Users } from 'lucide-react'
import { Drive as IconoDrive, Facebook, Instagram, TikTok, YouTube } from '../components/Iconos.jsx'
import { saludoDe } from '../components/CieloDelDia.jsx'
import { gb } from '../formato.js'
import { NOMBRE_RED, actividadReciente, contarConexiones, cuandoTexto, drivesALeer, escalaBarras, isoDia, sumarDrive } from '../panelDatos.js'
import { LOCALE } from '../i18n/index.js'
import { GEMINI_OCULTO } from '../ocultas.js'

// Inicio con datos reales: accesos rápidos, resumen (publicaciones, conexiones, espacio de Drive) y lo último que se publicó.
const TARJETA = 'flex flex-col rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const BOTON = 'mt-6 inline-flex h-11 w-full items-center justify-center rounded-xl bg-brand text-sm font-semibold text-white transition hover:bg-brand-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const CINCO_MIN = 5 * 60 * 1000
const cacheDrive = new Map() // clave de cuentas -> { t, v }: al volver a Inicio no se le pregunta a Google otra vez de inmediato

const ACCESOS = [
  { id: 'grupos', texto: 'Mis grupos', Icono: Users, tono: 'bg-brand-soft text-brand' },
  { id: 'calendario', texto: 'Calendario', Icono: CalendarDays, tono: 'bg-brand-soft text-brand' },
  { id: 'drive', texto: 'Drive', Icono: ({ size }) => <IconoDrive size={size + 2} />, tono: 'bg-[#fff3d6] text-[#e8a317]' },
  ...(GEMINI_OCULTO ? [] : [{ id: 'gemini', texto: 'Gemini', Icono: Sparkles, tono: 'bg-[#fde7ee] text-[#e0476e]' }]),
]
const COLOR_RED = { facebook: '#1877f2', tiktok: '#17153f', youtube: '#ff2d2d', instagram: '#d6249f' }

function Esqueleto({ className = 'h-40' }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-xl bg-canvas ${className}`} />
}

function Barras({ datos }) {
  const { max, marcas } = escalaBarras(datos.map((d) => d.valor))
  return (
    <div>
      <div className="relative ml-8 h-44" role="img" aria-label={datos.map((d) => `${d.valor} ${d.nombre.toLowerCase()}`).join(', ')}>
        {marcas.map((t) => (
          <div key={t} className="absolute inset-x-0 border-t border-edge" style={{ bottom: `${(t / max) * 100}%` }}>
            <span className="absolute -left-8 w-6 -translate-y-1/2 text-right text-[11px] text-slate">{t}</span>
          </div>
        ))}
        <div className="absolute inset-0 grid grid-cols-3 items-end">
          {datos.map((d) => (
            <div key={d.nombre} className="flex h-full items-end justify-center">
              <div className="relative w-[52%] rounded-t-md" style={{ height: `${(d.valor / max) * 100}%`, minHeight: 3, background: d.color }}>
                <span className="absolute inset-x-0 -top-6 text-center text-sm font-semibold text-navy">{d.valor}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="ml-8 mt-2.5 grid grid-cols-3 text-center text-xs text-slate">
        {datos.map((d) => <span key={d.nombre}>{d.nombre}</span>)}
      </div>
    </div>
  )
}

function Anillo({ partes, total }) {
  const R = 40
  const C = 2 * Math.PI * R
  const con = partes.filter((p) => p.activas > 0)
  let acumulado = 0
  return (
    <div className="relative h-36 w-36 shrink-0">
      <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden="true">
        <circle cx="50" cy="50" r={R} fill="none" stroke="var(--color-edge)" strokeWidth="16" />
        {total > 0 && con.map((p) => {
          const f = p.activas / total
          const trozo = (
            <circle key={p.red} cx="50" cy="50" r={R} fill="none" stroke={COLOR_RED[p.red]} strokeWidth="16"
              strokeDasharray={`${Math.max(f * C - (con.length > 1 ? 1.2 : 0), 0.1)} ${C}`} strokeDashoffset={-acumulado * C} />
          )
          acumulado += f
          return trozo
        })}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-2xl font-semibold leading-none text-navy">{total}</span>
        <span className="mt-1 text-[11px] text-slate">{total === 1 ? 'cuenta' : 'cuentas'}</span>
      </div>
    </div>
  )
}

function InsigniaRed({ red }) {
  if (red === 'facebook') return <span className="text-[#1877f2]"><Facebook size={40} /></span>
  if (red === 'youtube') return <span className="text-[#ff0000]"><YouTube size={40} /></span>
  if (red === 'tiktok') return <span className="flex h-10 w-10 items-center justify-center rounded-full bg-black text-white"><TikTok size={22} /></span>
  return <span className="flex h-10 w-10 items-center justify-center rounded-full text-white" style={{ background: 'linear-gradient(45deg,#f9a03f,#d6249f,#5b4bea)' }}><Instagram size={22} /></span>
}

function Medidor({ pct }) {
  const p = Math.min(100, Math.max(0, pct))
  const ang = Math.PI * (1 - p / 100)
  const ax = 100 + 56 * Math.cos(ang)
  const ay = 100 - 56 * Math.sin(ang)
  const arco = 'M 20 100 A 80 80 0 0 1 180 100'
  return (
    <svg viewBox="0 0 200 116" className="w-full" aria-hidden="true">
      <path d={arco} pathLength="100" fill="none" stroke="#e6e3fb" strokeWidth="18" strokeLinecap="round" />
      <path d={arco} pathLength="100" fill="none" stroke="var(--color-brand)" strokeWidth="18" strokeLinecap="round" strokeDasharray={`${Math.max(p, 1.5)} 100`} />
      <line x1="100" y1="100" x2={ax} y2={ay} stroke="var(--color-navy)" strokeWidth="5" strokeLinecap="round" />
      <circle cx="100" cy="100" r="9" fill="var(--color-navy)" />
    </svg>
  )
}

function Avatar({ foto, nombre }) {
  const [rota, setRota] = useState(false)
  if (foto && !rota) return <img src={foto} alt="" onError={() => setRota(true)} className="h-10 w-10 shrink-0 rounded-xl object-cover" />
  return <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-sm font-semibold text-brand">{String(nombre || '?').trim()[0]?.toUpperCase() || '?'}</span>
}

export default function Panel({ usuario, grupos, escena, leerCalendario, driveApi, driveListo, cuentasDrive, cuentas, redesListas, fotoPagina, onIr }) {
  const oscuro = escena === 'noche' || escena === 'atardecer'
  const colorTitulo = oscuro ? 'text-white [text-shadow:0_2px_14px_rgba(10,8,50,.5)]' : 'text-navy'
  const fechaLarga = useMemo(() => {
    const t = new Intl.DateTimeFormat(LOCALE, { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())
    return t.charAt(0).toUpperCase() + t.slice(1)
  }, [])

  // Calendario: da el resumen (publicadas, programadas y con problema) y las publicaciones de los últimos 30 días.
  const [cal, setCal] = useState({ cargando: true })
  useEffect(() => {
    let vivo = true
    const hoy = new Date()
    const desde = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() - 29)
    setCal({ cargando: true })
    leerCalendario(isoDia(desde), isoDia(hoy))
      .then((r) => { if (vivo) setCal({ cargando: false, resumen: r.resumen, publicaciones: r.publicaciones || [] }) })
      .catch(() => { if (vivo) setCal({ cargando: false, error: true }) })
    return () => { vivo = false }
  }, [leerCalendario])

  // Drive: se le pregunta el espacio a cada cuenta de Google distinta (en paralelo) y se suma.
  const clave = drivesALeer(cuentasDrive).join(',')
  const [drive, setDrive] = useState({ cargando: true })
  useEffect(() => {
    if (!driveListo) return undefined
    const ids = clave ? clave.split(',') : []
    if (!ids.length) { setDrive({ cargando: false, vacio: true }); return undefined }
    const memo = cacheDrive.get(clave)
    if (memo && Date.now() - memo.t < CINCO_MIN) { setDrive(memo.v); return undefined }
    let vivo = true
    setDrive({ cargando: true })
    Promise.allSettled(ids.map((g) => driveApi.probar(g))).then((rs) => {
      if (!vivo) return
      const buenas = rs.filter((r) => r.status === 'fulfilled' && r.value && r.value.usado != null).map((r) => r.value)
      const v = { cargando: false, ...sumarDrive(buenas), fallidas: rs.length - buenas.length }
      if (buenas.length) cacheDrive.set(clave, { t: Date.now(), v })
      setDrive(v)
    })
    return () => { vivo = false }
  }, [clave, driveListo, driveApi])

  const conexiones = contarConexiones(cuentas)
  const totalConexiones = conexiones.reduce((s, c) => s + c.activas, 0)
  const porReconectar = conexiones.reduce((s, c) => s + c.revisar, 0)
  const mostradas = conexiones.filter((c) => c.activas > 0 || c.revisar > 0 || ['facebook', 'tiktok', 'youtube'].includes(c.red))
  const actividad = useMemo(() => (cal.publicaciones ? actividadReciente(cal.publicaciones, 6) : []), [cal.publicaciones])
  const nombreGrupo = (id) => grupos.find((g) => g.id === id)?.nombre || 'tu grupo'
  const r = cal.resumen || { publicadas: 0, programadas: 0, problemas: 0 }

  return (
    <div className="w-full px-4 pb-14 pt-3 sm:px-8">
      <section aria-label="Bienvenida">
        <h1 className={`max-w-full truncate text-3xl font-semibold tracking-tight sm:text-4xl ${colorTitulo}`}>¡{saludoDe(escena)}, {usuario.nombre || 'bienvenido'}!</h1>
        <p className={`mt-1 text-[15px] ${oscuro ? 'text-white/85' : 'text-navy/70'}`}>{fechaLarga}</p>
      </section>

      <section aria-labelledby="accesos" className="mt-7">
        <h2 id="accesos" className={`text-xl font-semibold ${colorTitulo}`}>Accesos rápidos</h2>
        <div className="mt-3.5 grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-5">
          {ACCESOS.map(({ id, texto, Icono, tono }) => (
            <button key={id} type="button" onClick={() => onIr(id)}
              className="flex h-[68px] items-center gap-3 rounded-2xl border border-edge bg-white px-4 text-left text-[15px] font-semibold text-navy shadow-[0_10px_30px_-16px_rgba(23,21,63,0.2)] transition hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-14px_rgba(23,21,63,0.28)] motion-reduce:transition-none motion-reduce:hover:translate-y-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
              <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${tono}`}><Icono size={21} strokeWidth={1.9} aria-hidden="true" /></span>
              <span className="truncate">{texto}</span>
            </button>
          ))}
        </div>
      </section>

      <section aria-labelledby="resumen" className="mt-10">
        <h2 id="resumen" className="text-xl font-semibold text-navy">Resumen operativo</h2>
        <div className="mt-4 grid gap-5 lg:grid-cols-3">
          <article className={TARJETA}>
            <h3 className="text-lg font-semibold text-navy">Estado de publicaciones</h3>
            <div className="mt-8 flex-1">
              {cal.cargando && <Esqueleto className="h-48" />}
              {cal.error && <p role="alert" className="text-sm text-rec">No pude leer el calendario ahora. Inténtalo de nuevo en un momento.</p>}
              {!cal.cargando && !cal.error && (
                <Barras datos={[{ nombre: 'Publicadas', valor: r.publicadas, color: 'var(--color-good)' }, { nombre: 'Programadas', valor: r.programadas, color: 'var(--color-brand)' }, { nombre: 'Con problema', valor: r.problemas, color: '#e5484d' }]} />
              )}
            </div>
            <button type="button" onClick={() => onIr('calendario')} className={BOTON}>Ver calendario</button>
          </article>

          <article className={TARJETA}>
            <h3 className="text-lg font-semibold text-navy">Conexiones activas</h3>
            <div className="mt-6 flex flex-1 flex-wrap items-center gap-x-6 gap-y-5">
              {!redesListas ? <Esqueleto className="h-36 w-full" /> : (
                <>
                  <Anillo partes={conexiones} total={totalConexiones} />
                  <ul className="min-w-0 flex-1 space-y-3.5">
                    {mostradas.map((c) => (
                      <li key={c.red} className="flex items-center gap-3">
                        <InsigniaRed red={c.red} />
                        <span className="min-w-0">
                          <span className="block text-xl font-semibold leading-tight text-navy">{c.activas}</span>
                          <span className="block truncate text-xs text-slate">{c.nombre}{c.revisar > 0 && <span className="text-[#b36b00]"> · {c.revisar} por reconectar</span>}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
            {redesListas && totalConexiones === 0 && porReconectar === 0 && <p className="mt-4 text-xs text-slate">Aún no hay cuentas conectadas. Conéctalas desde Mis grupos.</p>}
            <button type="button" onClick={() => onIr('grupos')} className={BOTON}>Administrar conexiones</button>
          </article>

          <article className={TARJETA}>
            <h3 className="text-lg font-semibold text-navy">Almacenamiento Drive</h3>
            <div className="mt-6 flex-1">
              {drive.cargando && <Esqueleto className="h-36" />}
              {!drive.cargando && drive.vacio && <p className="text-sm leading-relaxed text-slate">Conecta el Drive de un grupo para ver aquí cuánto espacio usas.</p>}
              {!drive.cargando && !drive.vacio && drive.cuentas === 0 && <p role="alert" className="text-sm leading-relaxed text-rec">No pude leer el espacio de Drive ahora. Inténtalo de nuevo en un momento.</p>}
              {!drive.cargando && drive.cuentas > 0 && (
                <div className="flex flex-wrap items-center gap-x-5 gap-y-4">
                  <div className="w-[150px] shrink-0">
                    {drive.limite ? (
                      <>
                        <Medidor pct={drive.pct} />
                        <div className="-mt-1 flex justify-between px-2 text-[11px] text-slate"><span>0</span><span>{gb(drive.limite).replace('.0 GB', ' GB')}</span></div>
                      </>
                    ) : <p className="text-sm text-slate">Sin tope de espacio en tus cuentas.</p>}
                  </div>
                  <div className="min-w-0 flex-1">
                    {drive.limite && (<><p className="text-2xl font-semibold leading-tight text-navy">{gb(drive.limite)}</p><p className="text-xs text-slate">Total · {drive.cuentas} {drive.cuentas === 1 ? 'cuenta' : 'cuentas'}</p></>)}
                    <p className={`${drive.limite ? 'mt-3.5' : ''} text-2xl font-semibold leading-tight text-navy`}>{gb(drive.usado)}</p>
                    <p className="text-xs text-slate">Utilizado{drive.pct != null ? ` · ${drive.pct < 1 ? '<1' : Math.round(drive.pct)}%` : ''}</p>
                  </div>
                </div>
              )}
              {!drive.cargando && drive.fallidas > 0 && drive.cuentas > 0 && <p className="mt-4 text-xs text-[#b36b00]">{drive.fallidas} {drive.fallidas === 1 ? 'cuenta no se pudo leer' : 'cuentas no se pudieron leer'} (revisa Drive).</p>}
            </div>
            <button type="button" onClick={() => onIr('drive')} className={BOTON}>Ir a Drive</button>
          </article>
        </div>
      </section>

      <section aria-labelledby="actividad" className="mt-10">
        <h2 id="actividad" className="text-xl font-semibold text-navy">Actividad reciente</h2>
        {cal.cargando && <div className="mt-5 max-w-3xl space-y-4"><Esqueleto className="h-10" /><Esqueleto className="h-10" /><Esqueleto className="h-10" /></div>}
        {cal.error && <p role="alert" className="mt-4 text-sm text-rec">No pude leer la actividad ahora.</p>}
        {!cal.cargando && !cal.error && !actividad.length && (
          <p className="mt-4 max-w-xl text-sm leading-relaxed text-slate">Todavía no hay publicaciones en los últimos 30 días. Cuando salga la primera, la verás aquí.</p>
        )}
        {actividad.length > 0 && (
          <ol className="mt-5 max-w-3xl">
            {actividad.map((a, i) => (
              <li key={a.key} className="relative flex gap-4 pb-5 last:pb-0">
                {i < actividad.length - 1 && <span aria-hidden="true" className="absolute bottom-0 left-5 top-12 w-px bg-edge" />}
                <Avatar foto={fotoPagina(a.grupo_id)} nombre={nombreGrupo(a.grupo_id)} />
                <div className="min-w-0 pt-0.5">
                  <p className="truncate text-[15px] font-semibold text-navy">
                    Publicación en {nombreGrupo(a.grupo_id)} <span className={a.problema ? 'text-rec' : 'text-good'}>{a.problema ? 'con problema' : 'completada'}</span>
                  </p>
                  <p className="truncate text-xs text-slate">{a.titulo} · {a.redes.map((x) => NOMBRE_RED[x] || x).join(', ')} · {cuandoTexto(a.cuando)}</p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  )
}
