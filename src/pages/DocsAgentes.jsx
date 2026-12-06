import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import catalogo from '../../app/agentes_api.json'

// Documentación de la API de agentes. La fuente es app/agentes_api.json (el mismo archivo que usa el servidor en GET /api/agente/v1/docs),
// así la pantalla, el JSON del agente y docs/API_AGENTES.md no se contradicen.

const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const COLOR_METODO = {
  GET: 'bg-good-soft text-good',
  POST: 'bg-brand-soft text-brand',
  PATCH: 'bg-brand-soft text-brand',
  DELETE: 'bg-canvas text-rec',
}
const GRUPOS = [
  { titulo: 'Conexión', ids: ['indice', 'ping', 'docs', 'yo'] },
  { titulo: 'Publicaciones', ids: ['publicaciones', 'publicacion_estado', 'videos_red', 'publicaciones_crear', 'publicaciones_mover', 'estadisticas_grupo'] },
  { titulo: 'Conectar cuentas y skills', ids: ['skills_listar', 'skills_leer', 'facebook_app_ver', 'facebook_app_guardar', 'facebook_pagina_ver', 'facebook_pagina_conectar'] },
  { titulo: 'Flujos', ids: ['flujos_listar', 'flujos_crear', 'flujos_cambiar', 'flujos_pausar', 'flujos_activar', 'flujos_borrar'] },
]

function Copiar({ texto, etiqueta = 'Copiar' }) {
  const [copiado, setCopiado] = useState(false)
  async function copiar() {
    try { await navigator.clipboard.writeText(texto); setCopiado(true); setTimeout(() => setCopiado(false), 1800) } catch { /* sin permiso del portapapeles */ }
  }
  return (
    <button type="button" onClick={copiar} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-edge bg-white px-2.5 text-xs font-semibold text-navy transition hover:bg-brand-soft">
      {copiado ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}{copiado ? 'Copiado' : etiqueta}
    </button>
  )
}

function Codigo({ children }) {
  return <pre className="mt-2 overflow-x-auto rounded-xl border border-edge bg-canvas p-3 text-xs leading-relaxed text-navy"><code>{children}</code></pre>
}

function Endpoint({ e }) {
  const cuerpo = e.cuerpo ? Object.entries(e.cuerpo) : []
  return (
    <article className={`${TARJETA} mt-4`} id={`api-${e.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-md px-2 py-1 text-xs font-bold ${COLOR_METODO[e.metodo] || 'bg-canvas text-navy'}`}>{e.metodo}</span>
        <code className="break-all text-sm font-semibold text-navy">{e.ruta}</code>
        <span className="ml-auto"><Copiar texto={`${e.metodo} ${e.ruta}`} /></span>
      </div>
      <h3 className="mt-3 text-base font-semibold text-navy">{e.titulo}</h3>
      <p className="mt-1 text-sm text-navy/80">{e.para}</p>
      <p className="mt-2 text-xs text-slate">
        {e.llave ? 'Necesita llave' : 'No necesita llave'}{e.permiso ? <> · permiso <code>{e.permiso}</code></> : ''}
      </p>
      {cuerpo.length > 0 && (
        <>
          <h4 className="mt-4 text-sm font-semibold text-navy">Cuerpo (JSON)</h4>
          <dl className="mt-2 divide-y divide-edge text-sm">
            {cuerpo.map(([campo, texto]) => (
              <div key={campo} className="grid gap-1 py-2 sm:grid-cols-[9rem_1fr]">
                <dt><code className="text-xs font-semibold text-navy">{campo}</code></dt>
                <dd className="text-navy/80">{texto}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {e.ejemplo && (<><h4 className="mt-4 text-sm font-semibold text-navy">Ejemplo</h4><Codigo>{e.ejemplo}</Codigo></>)}
      {e.respuesta && (<><h4 className="mt-4 text-sm font-semibold text-navy">Responde</h4><Codigo>{e.respuesta}</Codigo></>)}
      {e.notas?.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate">{e.notas.map((n, i) => <li key={i}>{n}</li>)}</ul>
      )}
    </article>
  )
}

export default function DocsAgentes() {
  const c = catalogo
  const porId = Object.fromEntries(c.endpoints.map((e) => [e.id, e]))
  return (
    <div>
      <section aria-label="Resumen de la API" className={`${TARJETA} mt-6`}>
        <h2 className="text-lg font-semibold text-navy">{c.titulo} · {c.version}</h2>
        <p className="mt-2 max-w-3xl text-sm text-navy/80">{c.resumen}</p>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate">Dirección base</span>
          <code className="break-all text-sm text-navy">{c.base}</code>
          <Copiar texto={c.base} />
        </div>
        <h3 className="mt-5 text-sm font-semibold text-navy">Cómo empezar</h3>
        <ol className="mt-2 space-y-1 text-sm text-navy/80">{c.empezar.map((p, i) => <li key={i}>{p}</li>)}</ol>
        <h3 className="mt-5 text-sm font-semibold text-navy">Probar la conexión</h3>
        <Codigo>{c.ejemplo_curl}</Codigo>
        <div className="mt-2"><Copiar texto={c.ejemplo_curl} etiqueta="Copiar comando" /></div>
      </section>

      <section aria-label="Autenticación" className={`${TARJETA} mt-5`}>
        <h2 className="text-lg font-semibold text-navy">Autenticación</h2>
        <Codigo>{c.autenticacion.encabezado}</Codigo>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-navy/80">{c.autenticacion.notas.map((n, i) => <li key={i}>{n}</li>)}</ul>
      </section>

      {GRUPOS.map((gr) => (
        <section key={gr.titulo} aria-label={gr.titulo} className="mt-8">
          <h2 className="text-lg font-semibold text-navy">{gr.titulo}</h2>
          {gr.ids.map((id) => porId[id] && <Endpoint key={id} e={porId[id]} />)}
        </section>
      ))}

      <section aria-label="Errores y límites" className={`${TARJETA} mt-8`}>
        <h2 className="text-lg font-semibold text-navy">Errores y límites</h2>
        <p className="mt-2 text-sm text-navy/80">{c.formato_error}</p>
        <dl className="mt-3 divide-y divide-edge text-sm">
          {c.errores.map((er) => (
            <div key={er.codigo} className="grid gap-1 py-2 sm:grid-cols-[4rem_1fr]">
              <dt><code className="text-xs font-semibold text-navy">{er.codigo}</code></dt>
              <dd className="text-navy/80">{er.texto}</dd>
            </div>
          ))}
        </dl>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-navy/80">{c.limites.map((l, i) => <li key={i}>{l}</li>)}</ul>
      </section>

      <section aria-label="Próximamente" className={`${TARJETA} mt-5`}>
        <h2 className="text-lg font-semibold text-navy">Próximamente</h2>
        <p className="mt-1 text-xs text-slate">El permiso ya se puede dar a una llave, pero estas acciones todavía no existen en la API. Un agente no debe intentarlas.</p>
        <ul className="mt-3 divide-y divide-edge text-sm">
          {c.proximamente.map((p) => (
            <li key={p.permiso} className="grid gap-1 py-2 sm:grid-cols-[12rem_1fr]"><code className="text-xs font-semibold text-navy">{p.permiso}</code><span className="text-navy/80">{p.texto}</span></li>
          ))}
        </ul>
      </section>
    </div>
  )
}
