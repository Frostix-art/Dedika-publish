import { useEffect, useState } from 'react'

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

export function useEscena() {
  const [escena, setEscena] = useState(() => forzada() || escenaDe(new Date()))
  useEffect(() => {
    if (forzada()) return undefined
    const t = setInterval(() => setEscena(escenaDe(new Date())), 60000)
    return () => clearInterval(t)
  }, [])
  return escena
}

// Estrellas en posiciones fijas (generador simple con semilla): no saltan de lugar cada vez que se pinta.
const ESTRELLAS = (() => {
  let s = 7
  const r = () => { s = (s * 16807) % 2147483647; return s / 2147483647 }
  return Array.from({ length: 52 }, () => ({ x: r() * 100, y: r() * 80, t: 1 + r() * 1.9, d: r() * 5, s: 2.6 + r() * 3.4 }))
})()

function Estrellas({ lista, opacidad = 1 }) {
  return lista.map((e, i) => (
    <span key={i} className="cielo-anim cielo-titilar absolute rounded-full bg-white"
      style={{ left: `${e.x}%`, top: `${e.y}%`, width: e.t, height: e.t, opacity: opacidad, animationDuration: `${e.s}s`, animationDelay: `${e.d}s` }} />
  ))
}

// Sol: halo, rayos que giran muy despacio y disco.
function Sol({ x, y, tam = 84, nucleo = ['#fffbe0', '#ffd23f'], halo = 'rgba(255,214,64,.55)', rayos = true }) {
  const m = 'radial-gradient(circle, #000 12%, transparent 68%)'
  return (
    <div className="absolute" style={{ left: `${x}%`, top: `${y}%`, width: 0, height: 0 }}>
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
    <div className="absolute" style={{ left: `${x}%`, top: `${y}%`, width: 0, height: 0 }}>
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
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 z-0 h-[360px] overflow-hidden">
      <Capa activa={escena === 'manana'} fondo="linear-gradient(180deg,#a9d8ff 0%,#d8efff 38%,#fff0c4 78%,#ffe3a0 100%)">
        <Sol x={64} y={36} tam={84} />
        <Nube x={10} y={50} escala={1} dur={80} />
        <Nube x={36} y={20} escala={0.7} dur={100} delay={-20} />
        <Nube x={80} y={58} escala={0.9} dur={90} delay={-40} />
      </Capa>
      <Capa activa={escena === 'tarde'} fondo="linear-gradient(180deg,#58b0ff 0%,#a2d6ff 46%,#e4f3ff 86%,#fff6dc 100%)">
        <Sol x={80} y={24} tam={70} nucleo={['#ffffff', '#fff0a6']} halo="rgba(255,244,170,.6)" />
        <Nube x={8} y={32} escala={1.1} dur={90} />
        <Nube x={44} y={54} escala={0.8} dur={110} delay={-30} />
        <Nube x={62} y={14} escala={0.6} dur={100} delay={-50} />
      </Capa>
      <Capa activa={escena === 'atardecer'} fondo="linear-gradient(180deg,#4f43b0 0%,#9a5bb5 30%,#ee7a82 58%,#ffad6b 80%,#ffd79a 100%)">
        <Estrellas lista={ESTRELLAS.filter((e) => e.y < 28)} opacidad={0.6} />
        <Sol x={68} y={72} tam={124} nucleo={['#fff4d0', '#ff9f55']} halo="rgba(255,150,90,.62)" rayos={false} />
        <Nube x={6} y={50} escala={1.3} color="rgba(255,190,170,.5)" dur={110} />
        <Nube x={34} y={64} escala={1.5} color="rgba(255,168,150,.45)" dur={130} delay={-40} />
        <Nube x={84} y={46} escala={1} color="rgba(255,200,180,.5)" dur={120} delay={-60} />
      </Capa>
      <Capa activa={escena === 'noche'} fondo="linear-gradient(180deg,#070b2e 0%,#17185a 46%,#3b2a85 86%,#5a3f9e 100%)">
        <div className="absolute inset-0" style={{ background: 'radial-gradient(ellipse at 80% 100%, rgba(150,120,255,.38), transparent 60%)' }} />
        <Estrellas lista={ESTRELLAS} />
        <Luna x={88} y={27} />
      </Capa>
      <div className="absolute inset-0" style={{ background: 'linear-gradient(to bottom, transparent 38%, var(--color-canvas) 97%)' }} />
    </div>
  )
}
