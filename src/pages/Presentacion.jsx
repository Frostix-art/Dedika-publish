import { useEffect, useState } from 'react'
import { idioma } from '../i18n/index.js'
import { leerSesion } from '../api.js'
import { RUTA_APP, RUTA_PUBLICADOR } from '../modoPublicador.js'
import { TEXTOS } from './presentacionTextos.js'
import logoDedika from '../assets/logo-dedika.png'

// Página pública de presentación (/inicio): se puede ver sin iniciar sesión. Es la URL que se da en los formularios
// de revisión de TikTok / Meta / Google. Se ve sin iniciar sesión; solo consulta si ya hay sesión para cambiar el botón
// de entrada por «Ir a mis cuentas». Si esa consulta falla, se queda como visitante (nunca bloquea la página).
// Los textos y las capturas (modo demo, datos inventados) están en presentacionTextos.js y public/capturas.
const ENLACE = 'underline underline-offset-2 hover:text-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'
const BOTON = 'flex h-12 w-64 items-center justify-center bg-black text-xs font-semibold text-white transition hover:bg-[#222] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black'
const SECCION = 'border-t border-soft px-6 py-14 sm:px-14 sm:py-20'
const PARRAFO = 'text-sm font-light leading-relaxed text-[#333]'
// Correo público de contacto. Mismo valor que usan los Términos y la Privacidad (app/legal.py). VITE_CONTACTO_EMAIL lo reemplaza al compilar.
const CORREO = (import.meta.env.VITE_CONTACTO_EMAIL || 'dedikastudio@gmail.com').trim()

function Captura({ src, ancho, alto, alt, prioridad = false }) {
  return (
    <img src={src} alt={alt} width={ancho} height={alto} loading={prioridad ? 'eager' : 'lazy'} decoding="async"
      className="h-auto w-full rounded-lg border border-soft" />
  )
}

function Funcion({ f, invertir }) {
  return (
    <article id={f.id} className="grid items-center gap-8 lg:grid-cols-2 lg:gap-14">
      <div className={invertir ? 'lg:order-2' : ''}>
        <p className="etiqueta text-muted">{f.etiqueta}</p>
        <h3 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">{f.titulo}</h3>
        <p className={`mt-4 ${PARRAFO}`}>{f.texto}</p>
        <ul className="mt-6 space-y-3">
          {f.puntos.map((p) => (
            <li key={p} className={`flex gap-3 ${PARRAFO}`}>
              <span aria-hidden="true" className="mt-2 h-1.5 w-1.5 shrink-0 bg-black" />
              <span>{p}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className={invertir ? 'lg:order-1' : ''}>
        <Captura src={f.imagen} ancho={f.ancho} alto={f.alto} alt={f.alt} />
      </div>
    </article>
  )
}

export default function Presentacion() {
  const t = TEXTOS[idioma === 'en' ? 'en' : 'es']
  // undefined = comprobando, null = visitante, objeto = ya tiene sesión. Mientras comprueba se ve como visitante.
  const [usuario, setUsuario] = useState(undefined)
  useEffect(() => { leerSesion().then(setUsuario).catch(() => setUsuario(null)) }, [])
  const dentro = !!usuario
  // Con o sin sesión, el botón lleva a la app real (/cuenta): ahí está el login de Google. /publicador es solo la demo de TikTok.
  const destino = RUTA_APP
  const textoEntrada = dentro ? t.irCuentas : t.entrar
  const textoGoogle = dentro ? t.irCuentas : t.google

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
          <a href="#" aria-label="Dedika Studio"><img src={logoDedika} alt="Dedika Studio" className="h-9 w-auto sm:h-10" /></a>
          <nav aria-label="Secciones" className="order-3 flex w-full gap-1 overflow-x-auto lg:order-none lg:w-auto lg:flex-1 lg:justify-center">
            {t.navegacion.map(([nombre, destino]) => (
              <a key={destino} href={destino} className="whitespace-nowrap px-3 py-2 text-xs font-medium tracking-wide underline-offset-8 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">{nombre}</a>
            ))}
          </nav>
          <a href={destino} className="flex h-9 items-center border border-black px-4 text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">
            {textoEntrada}
          </a>
        </header>

        <main className="flex flex-1 flex-col">
          {/* Portada */}
          <section className="grid items-center gap-10 px-6 py-10 sm:px-14 sm:py-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-14">
            <div className="text-center lg:text-left">
              <h1 className="text-4xl font-semibold leading-[1.05] tracking-tight sm:text-5xl xl:text-6xl">
                {t.h1[0]}<br />{t.h1[1]}
              </h1>
              <p className="mt-6 text-base font-light leading-relaxed text-[#333]">{t.intro}</p>
              <div className="mt-8 flex flex-col items-center gap-4 lg:items-start">
                <a href={destino} className={BOTON}>{textoGoogle}</a>
                <a href={RUTA_PUBLICADOR} className="flex h-12 w-64 items-center justify-center border border-black text-xs font-semibold transition hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">{t.demo}</a>
                <p className="text-xs text-muted">{t.demoNota}</p>
                {!dentro && <p className="text-xs text-muted">{t.nota}</p>}
              </div>
              <ul className="mt-8 flex flex-wrap justify-center gap-2 lg:justify-start">
                {t.redes.map(([nombre]) => (
                  <li key={nombre} className="border border-soft px-3 py-1.5 text-xs font-medium">{nombre}</li>
                ))}
              </ul>
            </div>
            <div>
              <Captura src="/capturas/panel.jpg" ancho={1440} alto={900} alt={t.altPanel} prioridad />
              <p className="mt-3 text-center text-xs text-muted">{t.pieCaptura}</p>
            </div>
          </section>

          {/* Accesos directos */}
          <nav aria-label={t.accesosTitulo} className="flex flex-wrap items-center justify-center gap-2 border-t border-soft px-6 py-5 sm:px-14">
            <span className="etiqueta mr-2 text-muted">{t.accesosTitulo}</span>
            {t.accesos.map(([nombre, destino]) => (
              <a key={destino} href={destino} className="border border-soft px-4 py-2 text-xs font-medium transition hover:border-black hover:bg-black hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-black">{nombre}</a>
            ))}
          </nav>

          {/* Qué es */}
          <section id="que-es" className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.queEsTitulo}</h2>
            <div className="mx-auto mt-8 max-w-2xl space-y-5 text-center">
              {t.queEs.map((p) => <p key={p} className="text-base font-light leading-relaxed text-[#333]">{p}</p>)}
            </div>
          </section>

          {/* Cómo funciona */}
          <section id="como" className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.comoTitulo}</h2>
            <ol className="mx-auto mt-10 grid max-w-5xl gap-10 sm:grid-cols-2 lg:grid-cols-5">
              {t.pasos.map(([n, titulo, texto]) => (
                <li key={n}>
                  <p className="text-3xl font-light tracking-tight">{n}</p>
                  <h3 className="mt-3 text-sm font-semibold">{titulo}</h3>
                  <p className={`mt-2 ${PARRAFO}`}>{texto}</p>
                </li>
              ))}
            </ol>
          </section>

          {/* Funciones con capturas */}
          <section id="funciones" className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.funcionesTitulo}</h2>
            <div className="mx-auto mt-12 flex max-w-6xl flex-col gap-20 sm:gap-28">
              {t.funciones.map((f, i) => <Funcion key={f.id} f={f} invertir={i % 2 === 1} />)}
            </div>
            <p className="mt-12 text-center text-xs text-muted">{t.pieCaptura}</p>
          </section>

          {/* Asistente */}
          <section id="asistente" className={SECCION}>
            <p className="etiqueta text-center text-muted">{t.asistenteEtiqueta}</p>
            <h2 className="mt-3 text-center text-2xl font-semibold tracking-tight sm:text-3xl">{t.asistenteTitulo}</h2>
            <div className="mx-auto mt-8 max-w-2xl space-y-4 text-center">
              {t.asistente.map((p) => <p key={p} className={PARRAFO}>{p}</p>)}
            </div>
          </section>

          {/* Redes compatibles */}
          <section className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.redesTitulo}</h2>
            <ul className="mx-auto mt-10 grid max-w-5xl gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {t.redes.map(([nombre, texto]) => (
                <li key={nombre} className="border border-soft p-5">
                  <h3 className="text-sm font-semibold">{nombre}</h3>
                  <p className={`mt-2 ${PARRAFO}`}>{texto}</p>
                </li>
              ))}
            </ul>
          </section>

          {/* Permisos */}
          <section id="permisos" className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.permisosTitulo}</h2>
            <p className={`mx-auto mt-6 max-w-2xl text-center ${PARRAFO}`}>{t.permisosIntro}</p>
            <div className="mx-auto mt-10 max-w-5xl overflow-x-auto">
              <table className="w-full min-w-[640px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-black">
                    {t.permisosCols.map((c) => <th key={c} scope="col" className="px-3 py-3 text-xs font-semibold uppercase tracking-[0.12em]">{c}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {t.permisos.map(([servicio, permiso, uso]) => (
                    <tr key={servicio + permiso} className="border-b border-soft align-top">
                      <td className="px-3 py-3 font-medium">{servicio}</td>
                      <td className="px-3 py-3"><code className="text-xs">{permiso}</code></td>
                      <td className={`px-3 py-3 ${PARRAFO}`}>{uso}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Control */}
          <section className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.controlTitulo}</h2>
            <ul className="mx-auto mt-8 max-w-xl space-y-3 text-center">
              {t.control.map((c) => <li key={c} className={PARRAFO}>{c}</li>)}
            </ul>
          </section>

          {/* Preguntas frecuentes */}
          <section id="faq" className={SECCION}>
            <h2 className="etiqueta text-center text-muted">{t.faqTitulo}</h2>
            <dl className="mx-auto mt-10 max-w-2xl space-y-8">
              {t.faq.map(([q, r]) => (
                <div key={q}>
                  <dt className="text-sm font-semibold">{q}</dt>
                  <dd className={`mt-2 ${PARRAFO}`}>{r}</dd>
                </div>
              ))}
            </dl>
          </section>

          {/* Quiénes somos */}
          <section id="nosotros" className={SECCION}>
            <p className="etiqueta text-center text-muted">{t.nosotrosEtiqueta}</p>
            <h2 className="mt-3 text-center text-2xl font-semibold tracking-tight sm:text-3xl">{t.nosotrosTitulo}</h2>
            <div className="mx-auto mt-8 max-w-2xl space-y-4 text-center">
              {t.nosotros.map((p) => <p key={p} className="text-base font-light leading-relaxed text-[#333]">{p}</p>)}
            </div>
            <ul className="mx-auto mt-12 grid max-w-5xl gap-4 sm:grid-cols-3">
              {t.valores.map(([titulo, texto]) => (
                <li key={titulo} className="border border-soft p-5">
                  <h3 className="text-sm font-semibold">{titulo}</h3>
                  <p className={`mt-2 ${PARRAFO}`}>{texto}</p>
                </li>
              ))}
            </ul>
          </section>

          {/* Contacto */}
          <section id="contacto" className={`${SECCION} text-center`}>
            <p className="etiqueta text-muted">{t.contactoEtiqueta}</p>
            <h2 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">{t.contactoTitulo}</h2>
            <p className={`mx-auto mt-6 max-w-xl ${PARRAFO}`}>{t.contactoTexto}</p>
            {CORREO ? (
              <p className="mt-6 text-sm">
                {t.contactoEscribir}{' '}
                <a className={`font-semibold ${ENLACE}`} href={`mailto:${CORREO}?subject=${encodeURIComponent(t.contactoAsunto)}`}>{CORREO}</a>
              </p>
            ) : null}
          </section>

          <section className={`${SECCION} flex flex-col items-center text-center`}>
            <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">{t.ctaTitulo}</h2>
            <a href={destino} className={`mt-8 ${BOTON}`}>{textoGoogle}</a>
            {!dentro && <p className="mt-5 text-xs text-muted">{t.nota}</p>}
          </section>
        </main>

        <footer className="border-t border-soft px-6 py-6 text-center text-xs text-muted">
          <a className={ENLACE} href={t.rutaTerminos}>{t.terminos}</a>
          <span aria-hidden="true"> · </span>
          <a className={ENLACE} href={t.rutaPrivacidad}>{t.privacidad}</a>
          <p className="mt-3">© Dedika Studio</p>
        </footer>
      </div>
    </div>
  )
}
