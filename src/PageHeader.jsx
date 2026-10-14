import { createContext, useContext } from 'react'

// Cuando una pantalla va dentro de un "hub" (Facebook, etc.) el hub pone su propio encabezado:
// la pantalla solo conserva sus botones de acción.
export const EmbeddedContext = createContext(false)

export default function PageHeader({ eyebrow = 'Dedika Studio Publisher', title, description, action }) {
  const embedded = useContext(EmbeddedContext)
  if (embedded) return action ? <div className="mb-4 flex justify-end">{action}</div> : null
  return (
    <section className="mb-5 overflow-hidden rounded-2xl border border-panel-line bg-[radial-gradient(ellipse_at_top_right,_rgba(93,124,255,0.16),transparent_52%),linear-gradient(135deg,rgba(18,26,43,0.96),rgba(11,16,32,0.88))] px-5 py-5 lg:flex lg:items-end lg:justify-between lg:px-6">
      <div>
        <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-aqua">{eyebrow}</p>
        <h2 className="mt-2 font-grot text-3xl font-bold leading-none tracking-tight lg:text-4xl">{title}</h2>
        {description && <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted">{description}</p>}
      </div>
      {action && <div className="mt-4 shrink-0 lg:mt-0">{action}</div>}
    </section>
  )
}
