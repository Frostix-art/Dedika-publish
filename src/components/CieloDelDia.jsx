import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

// Cielo del Inicio: cambia con la hora de quien entra. Mañana (sol y luz amarilla), tarde (cielo abierto), atardecer (naranjas y
// violetas) y noche (estrellas y luna). Todo es degradado y dibujo vectorial: no baja imágenes y se ve nítido en cualquier pantalla.
export const ESCENAS = ['manana', 'tarde', 'atardecer', 'noche']

// 6:00 a 11:59 mañana · 12:00 a 17:29 tarde · 17:30 a 19:59 atardecer · 20:00 a 5:59 noche.
export function escenaDe(fecha) {
  const m = fecha.getHours() * 60 + fecha.getMinutes()
  if (m >= 360 && m < 720) return 'manana'
  if (m >= 720 && m < 1050) return 'tarde'
  if (m >= 1050 && m < 1200) return 'atardecer'
  return 'noche'
}

export function saludoDe(escena) {
  return escena === 'manana' ? 'Buenos días' : escena === 'noche' ? 'Buenas noches' : 'Buenas tardes'
}

// Para ver una escena sin esperar a que cambie la hora: /?escena=noche
function forzada() {
  try {
    const e = new URLSearchParams(window.location.search).get('escena')
    return ESCENAS.includes(e) ? e : null
  } catch { return null }
}

// Reloj de prueba: solo existe con `npm run dev` (modo "development"; en el build de producción se descarta).
let minutoPrueba = null
const oyentes = new Set()
const fechaDeMinuto = (m) => { const d = new Date(); d.setHours(Math.floor(m / 60), m % 60, 0, 0); return d }
const escenaActual = () => forzada() || (import.meta.env.MODE === 'development' && minutoPrueba != null ? escenaDe(fechaDeMinuto(minutoPrueba)) : escenaDe(new Date()))

export function useEscena() {
  const [escena, setEscena] = useState(escenaActual)
  useEffect(() => {
    const act = () => setEscena(escenaActual())
    oyentes.add(act)
    const t = forzada() ? null : setInterval(act, 60000)
    return () => { oyentes.delete(act); if (t) clearInterval(t) }
  }, [])
  return escena
}

// Minuto del día (0 a 1439) que manda en el cielo: el de la escena forzada, el del reloj de prueba o el real.
const MIN_ESCENA = { manana: 480, tarde: 840, atardecer: 1110, noche: 1380 }
const minutoActual = () => {
  const f = forzada()
  if (f) return MIN_ESCENA[f]
  if (import.meta.env.MODE === 'development' && minutoPrueba != null) return minutoPrueba
  const d = new Date()
  return d.getHours() * 60 + d.getMinutes()
}
export function useMinuto() {
  const [m, setM] = useState(minutoActual)
  useEffect(() => {
    const act = () => setM(minutoActual())
    oyentes.add(act)
    const t = forzada() ? null : setInterval(act, 60000)
    return () => { oyentes.delete(act); if (t) clearInterval(t) }
  }, [])
  return m
}

// Rutas del sol y de la luna: [minuto, x %, y %]. Salen por la izquierda y se ponen por la derecha; entre un punto y otro se avanza en línea recta.
// Sol: sale a las 6:00 (casi tapado por las tarjetas), está arriba y al centro a las 14:00 y se mete a las 20:00 a la altura de la tarjeta de Gemini.
const RUTA_SOL = [[360, 8, 62], [480, 14, 52], [840, 50, 24], [1110, 86, 58], [1200, 92, 68]]
// Luna: sale a las 20:00 por la izquierda, llega al centro arriba a la 1:00 y se pone a las 6:00 por la derecha (la noche cruza la medianoche).
const RUTA_LUNA = [[1200, 8, 56], [1500, 50, 26], [1800, 92, 56]]
const sobreRuta = (ruta, m) => {
  if (m <= ruta[0][0]) return { x: ruta[0][1], y: ruta[0][2] }
  for (let i = 1; i < ruta.length; i++) {
    if (m <= ruta[i][0]) {
      const [m0, x0, y0] = ruta[i - 1]
      const [m1, x1, y1] = ruta[i]
      const k = (m - m0) / (m1 - m0)
      return { x: x0 + (x1 - x0) * k, y: y0 + (y1 - y0) * k }
    }
  }
  const u = ruta[ruta.length - 1]
  return { x: u[1], y: u[2] }
}
// Antes de las 13:00 la luna ya se puso (queda al final de su ruta); de 13:00 a 20:00 espera en el inicio. Así no salta mientras se funde.
const minutoDeNoche = (m) => (m < 780 ? m + 1440 : m)

const hhmm = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
const NOMBRE_ESCENA = { manana: 'Mañana', tarde: 'Tarde', atardecer: 'Atardecer', noche: 'Noche' }
const SALTOS = [['manana', 8 * 60], ['tarde', 14 * 60], ['atardecer', 18 * 60 + 30], ['noche', 22 * 60]]

// Control flotante para ver las 4 tomas con la hora que quieras (solo en desarrollo).
export function RelojPrueba() {
  const [min, setMin] = useState(() => { const d = new Date(); return d.getHours() * 60 + d.getMinutes() })
  const [corre, setCorre] = useState(false)
  useEffect(() => { minutoPrueba = min; oyentes.forEach((f) => f()) }, [min])
  useEffect(() => {
    if (!corre) return undefined
    const t = setInterval(() => setMin((m) => (m + 3) % 1440), 50) // un día entero en unos 24 segundos
    return () => clearInterval(t)
  }, [corre])
  const escena = escenaDe(fechaDeMinuto(min))
  return createPortal( // en el body: así queda pegado a la ventana aunque algún contenedor padre tenga transformaciones
    <div className="fixed bottom-4 right-4 z-[9999] w-72 rounded-2xl border border-slate-300 bg-white p-3 text-slate-900 shadow-2xl">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Reloj de prueba</span>
        <span className="text-sm font-semibold tabular-nums">{hhmm(min)} · {NOMBRE_ESCENA[escena]}</span>
      </div>
      <input type="range" min="0" max="1439" step="1" value={min} aria-label="Hora del día"
        onChange={(e) => { setCorre(false); setMin(Number(e.target.value)) }} className="mt-2 w-full" />
      <div className="mt-2 flex gap-1.5">
        {SALTOS.map(([k, m]) => (
          <button key={k} type="button" onClick={() => { setCorre(false); setMin(m) }}
            className={`h-8 flex-1 rounded-lg text-[11px] font-semibold ${escena === k ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-900 hover:bg-slate-200'}`}>{NOMBRE_ESCENA[k]}</button>
        ))}
      </div>
      <button type="button" onClick={() => setCorre((v) => !v)} className="mt-2 h-8 w-full rounded-lg bg-slate-900 text-xs font-semibold text-white">
        {corre ? '⏸ Pausar' : '▶ Recorrer el día'}
      </button>
    </div>,
    document.body,
  )
}

// Estrellas en posiciones fijas (generador simple con semilla): no saltan de lugar cada vez que se pinta.
const ESTRELLAS = (() => {
  let s = 7
  const r = () => { s = (s * 16807) % 2147483647; return s / 2147483647 }
  return Array.from({ length: 52 }, () => ({ x: r() * 100, y: r() * 80, t: 1 + r() * 1.9, d: r() * 5, s: 2.6 + r() * 3.4 }))
})()

function Estrellas({ lista, opacidad = 1 }) {
  return lista.map((e, i) => (
    <span key={i} className="cielo-anim cielo-titilar absolute rounded-full"
      style={{ left: `${e.x}%`, top: `${e.y}%`, width: e.t, height: e.t, background: '#ffffff', opacity: opacidad, animationDuration: `${e.s}s`, animationDelay: `${e.d}s` }} />
  ))
}

// Sol: halo, rayos que giran muy despacio y disco.
function Sol({ x, y, tam = 84, nucleo = ['#fffbe0', '#ffd23f'], halo = 'rgba(255,214,64,.55)', rayos = true }) {
  const m = 'radial-gradient(circle, #000 12%, transparent 68%)'
  return (
    <div className="absolute" style={{ left: `${x}%`, top: `${y}%`, width: 0, height: 0, transition: 'left .6s linear, top .6s linear' }}>
      {rayos && (
        <div className="cielo-anim cielo-girar absolute rounded-full" style={{ width: tam * 4, height: tam * 4, left: -tam * 2, top: -tam * 2, animationDuration: '140s',
          background: 'repeating-conic-gradient(from 0deg, rgba(255,236,150,.32) 0deg 7deg, transparent 7deg 22deg)', WebkitMaskImage: m, maskImage: m }} />
      )}
      <div className="absolute rounded-full" style={{ width: tam * 3.6, height: tam * 3.6, left: -tam * 1.8, top: -tam * 1.8, background: `radial-gradient(circle, ${halo} 0%, transparent 68%)` }} />
      <div className="cielo-anim cielo-latir absolute rounded-full" style={{ width: tam, height: tam, left: -tam / 2, top: -tam / 2, animationDuration: '5s',
        background: `radial-gradient(circle at 36% 34%, ${nucleo[0]} 0%, ${nucleo[1]} 78%)`, boxShadow: `0 0 ${tam * 0.6}px ${tam * 0.2}px ${halo}` }} />
    </div>
  )
}

// Nube: tres bultos redondos. El de afuera la agranda; el de adentro la mueve (así no se pelean las dos transformaciones).
function Nube({ x, y, escala = 1, color = 'rgba(255,255,255,.88)', dur = 70, delay = 0 }) {
  const parte = (l, t, w, h) => <span className="absolute rounded-full" style={{ left: l, top: t, width: w, height: h, background: color }} />
  return (
    <div className="absolute" style={{ left: `${x}%`, top: `${y}%`, transform: `scale(${escala})`, transformOrigin: 'left top' }}>
      <div className="cielo-anim cielo-deriva relative h-[70px] w-[170px]" style={{ animationDuration: `${dur}s`, animationDelay: `${delay}s`, filter: 'blur(1.5px)' }}>
        {parte(0, 32, 170, 36)}{parte(26, 8, 72, 72)}{parte(82, 0, 66, 66)}
      </div>
    </div>
  )
}

function Luna({ x, y }) {
  return (
    <div className="absolute" style={{ left: `${x}%`, top: `${y}%`, width: 0, height: 0, transition: 'left .6s linear, top .6s linear' }}>
      <div className="absolute rounded-full" style={{ width: 250, height: 250, left: -125, top: -125, background: 'radial-gradient(circle, rgba(255,246,208,.38) 0%, transparent 66%)' }} />
      <svg viewBox="0 0 100 100" width="92" height="92" className="cielo-anim cielo-latir absolute" style={{ left: -46, top: -46, animationDuration: '7s' }}>
        <defs>
          <mask id="cielo-luna"><rect width="100" height="100" fill="#fff" /><circle cx="63" cy="40" r="33" fill="#000" /></mask>
        </defs>
        <circle cx="50" cy="50" r="36" fill="#fff6d0" mask="url(#cielo-luna)" />
      </svg>
    </div>
  )
}

// Una escena es una capa a pantalla completa; las cuatro están apiladas y solo se ve la de la hora (cambian con un fundido).
function Capa({ activa, fondo, children }) {
  return (
    <div className="absolute inset-0 transition-opacity duration-[1600ms] ease-in-out motion-reduce:transition-none"
      style={{ opacity: activa ? 1 : 0, background: fondo, '--cielo-pausa': activa ? 'running' : 'paused' }}>
      {children}
    </div>
  )
}

export default function Cielo({ escena }) {
  const minuto = useMinuto()
  const sol = sobreRuta(RUTA_SOL, minuto)
  const luna = sobreRuta(RUTA_LUNA, minutoDeNoche(minuto))
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 z-0 h-[360px] overflow-hidden">
      <Capa activa={escena === 'manana'} fondo="linear-gradient(180deg,#5f8fc4 0%,#86aed6 42%,#b3cde3 78%,#e6dcc8 100%)">
        <Sol x={sol.x} y={sol.y} tam={84} nucleo={['#fff6d6', '#f3cc68']} halo="rgba(255,214,120,.36)" rayos={false} />
        <Nube x={32} y={50} escala={1} color="rgba(246,249,252,.86)" dur={80} />
        <Nube x={56} y={8} escala={1.2} color="rgba(122,138,162,.8)" dur={120} delay={-35} />
        <Nube x={36} y={22} escala={0.7} color="rgba(196,207,222,.85)" dur={100} delay={-20} />
        <Nube x={80} y={40} escala={1} color="rgba(132,148,171,.78)" dur={110} delay={-60} />
        <Nube x={82} y={62} escala={0.9} color="rgba(240,245,250,.84)" dur={90} delay={-40} />
      </Capa>
      <Capa activa={escena === 'tarde'} fondo="linear-gradient(180deg,#3f7fc0 0%,#6fa2d3 46%,#a9c7e0 86%,#dde5ea 100%)">
        <Sol x={sol.x} y={sol.y} tam={70} nucleo={['#fffbe8', '#f6d880']} halo="rgba(255,230,150,.4)" rayos={false} />
        <Nube x={8} y={32} escala={1.1} color="rgba(244,248,252,.86)" dur={90} />
        <Nube x={44} y={54} escala={0.8} color="rgba(190,202,219,.85)" dur={110} delay={-30} />
        <Nube x={62} y={10} escala={1.1} color="rgba(118,134,158,.8)" dur={100} delay={-50} />
        <Nube x={86} y={34} escala={1.2} color="rgba(128,144,167,.78)" dur={125} delay={-70} />
        <Nube x={78} y={62} escala={0.8} color="rgba(238,243,249,.84)" dur={95} delay={-15} />
      </Capa>
      <Capa activa={escena === 'atardecer'} fondo="linear-gradient(180deg,#4f43b0 0%,#9a5bb5 30%,#ee7a82 58%,#ffad6b 80%,#ffd79a 100%)">
        <Estrellas lista={ESTRELLAS.filter((e) => e.y < 28)} opacidad={0.6} />
        <Sol x={sol.x} y={sol.y} tam={124} nucleo={['#fff4d0', '#ff9f55']} halo="rgba(255,150,90,.62)" rayos={false} />
        <Nube x={6} y={50} escala={1.3} color="rgba(255,190,170,.5)" dur={110} />
        <Nube x={34} y={64} escala={1.5} color="rgba(255,168,150,.45)" dur={130} delay={-40} />
        <Nube x={62} y={48} escala={1} color="rgba(255,200,180,.5)" dur={120} delay={-60} />
      </Capa>
      <Capa activa={escena === 'noche'} fondo="linear-gradient(180deg,#070b2e 0%,#17185a 46%,#3b2a85 86%,#5a3f9e 100%)">
        <div className="absolute inset-0" style={{ background: 'radial-gradient(ellipse at 80% 100%, rgba(150,120,255,.38), transparent 60%)' }} />
        <Estrellas lista={ESTRELLAS} />
        <Luna x={luna.x} y={luna.y} />
      </Capa>
      <div className="absolute inset-0" style={{ background: 'linear-gradient(to bottom, transparent 38%, var(--color-canvas) 97%)' }} />
    </div>
  )
}
