import { useEffect } from 'react'
import { idioma } from '../i18n/index.js'
import { TEXTOS_PRODUCTOS } from './productosTextos.js'
import logoDedika from '../assets/logo-dedika.png'

// Página pública /productos: qué hace cada parte de Dedika Studio, con ejemplos. Se ve sin iniciar sesión y no usa la API.
// Se llega desde el pie de la presentación («/»); la presentación no cambia de URL.
const RUTA_APP = '/cuenta'
const ENLACE = 'underline underline-offset-2 hover:text-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'
const BOTON = 'flex h-12 w-64 items-center justify-center bg-black text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'
const SECCION = 'border-t border-soft px-6 py-14 sm:px-14 sm:py-16'
const PARRAFO = 'text-sm font-light leading-relaxed text-[#333]'

function Producto({ p, t, invertir }) {
  return (
    <article id={p.id} className={`${SECCION} scroll-mt-4`}>
      <div className="mx-auto grid max-w-5xl items-start gap-8 lg:grid-cols-2 lg:gap-14">
        <div>
          <p className="etiqueta text-muted">{p.etiqueta}</p>
          <h2 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">{p.titulo}</h2>
          <p className={`mt-4 ${PARRAFO}`}>{p.texto}</p>
          {p.aviso && <p className="mt-4 inline-block border border-soft px-3 py-1.5 text-xs font-medium">{p.aviso}</p>}
        </div>
        <div className={invertir ? 'lg:order-first' : ''}>
          <p className="etiqueta text-muted">{t.funcionesEtiqueta}</p>
          <ul className="mt-4 space-y-3">
            {p.puntos.map((punto) => (
              <li key={punto} className={`flex gap-3 ${PARRAFO}`}>
                <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 bg-black" />
                <span>{punto}</span>
              </li>
            ))}
          </ul>
          <div className="mt-6 border border-soft p-5">
            <p className="etiqueta text-muted">{t.ejemploEtiqueta}</p>
            <p className={`mt-2 ${PARRAFO}`}>{p.ejemplo}</p>
          </div>
        </div>
      </div>
    </article>
  )
}

export default function Productos() {
  const t = TEXTOS_PRODUCTOS[idioma === 'en' ? 'en' : 'es']

  useEffect(() => {
    document.title = t.titulo
    let meta = document.querySelector('meta[name="description"]')
    if (!meta) { meta = document.createElement('meta'); meta.name = 'description'; document.head.appendChild(meta) }
    meta.content = t.descripcion
  }, [t])

  return (
    <div className="flex min-h-screen flex-col px-4 py-4 sm:px-6">
      <div className="flex flex-1 flex-col overflow-hidden rounded-xl border border-soft">
        <header className="flex min-h-14 flex-wrap items-center justify-between gap-x-6 gap-y-1 border-b border-line px-6 py-2 sm:px-14">
          <a href="/" aria-label="Dedika Studio"><img src={logoDedika} alt="Dedika Studio" className="h-9 w-auto sm:h-10" /></a>
          <a href={RUTA_APP} className="flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
            {t.entrar}
          </a>
        </header>

        <main className="flex flex-1 flex-col">
          <section className="px-6 py-12 text-center sm:px-14 sm:py-16">
            <p className="etiqueta text-muted">{t.etiquetaPagina}</p>
            <h1 className="mx-auto mt-4 max-w-3xl text-3xl font-semibold leading-tight tracking-tight sm:text-5xl">{t.h1}</h1>
            <p className="mx-auto mt-6 max-w-xl text-base font-light leading-relaxed text-[#333]">{t.intro}</p>
          </section>

          <nav aria-label={t.etiquetaPagina} className="flex flex-wrap items-center justify-center gap-2 border-t border-soft px-6 py-5 sm:px-14">
            {t.productos.map((p) => (
              <a key={p.id} href={`#${p.id}`} className="border border-soft px-4 py-2 text-xs font-medium transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">{p.etiqueta}</a>
            ))}
          </nav>

          {t.productos.map((p, i) => <Producto key={p.id} p={p} t={t} invertir={i % 2 === 1} />)}

          <section className={`${SECCION} flex flex-col items-center text-center`}>
            <p className="max-w-xl text-xs text-muted">{t.notaEjemplos}</p>
            <h2 className="mt-8 text-3xl font-semibold tracking-tight sm:text-4xl">{t.ctaTitulo}</h2>
            <a href={RUTA_APP} className={`mt-8 ${BOTON}`}>{t.ctaBoton}</a>
          </section>
        </main>

        <footer className="border-t border-soft px-6 py-6 text-center text-xs text-muted">
          <a className={ENLACE} href="/">{t.inicio}</a>
          <span aria-hidden="true"> · </span>
          <a className={ENLACE} href={t.rutaTerminos}>{t.terminos}</a>
          <span aria-hidden="true"> · </span>
          <a className={ENLACE} href={t.rutaPrivacidad}>{t.privacidad}</a>
          <p className="mt-3">© Dedika Studio</p>
        </footer>
      </div>
    </div>
  )
}
