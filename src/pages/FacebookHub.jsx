import { useSearchParams } from 'react-router-dom'
import { Sparkles, LibraryBig, CalendarDays, Send, ChartNoAxesCombined, GitCompareArrows } from 'lucide-react'
import PageHeader, { EmbeddedContext } from '../PageHeader.jsx'
import Asistente from './Asistente.jsx'
import { MOSTRAR_GEMAS_VIEJAS } from '../config.js'
import Biblioteca from './Biblioteca.jsx'
import Calendar from './Calendar.jsx'
import Publish from './Publish.jsx'
import Analytics from './Analytics.jsx'
import Comparador from './Comparador.jsx'

// Todo lo de Facebook en un solo lugar. Cada pestaña lee y escribe SOLO datos de Facebook,
// y la Gema de aquí publica solo en Facebook.
const TABS = [
  ...(MOSTRAR_GEMAS_VIEJAS ? [['gema', 'Gema', Sparkles, Asistente]] : []),
  ['biblioteca', 'Biblioteca', LibraryBig, Biblioteca],
  ['calendario', 'Calendario', CalendarDays, Calendar],
  ['publicar', 'Publicar', Send, Publish],
  ['analisis', 'Análisis', ChartNoAxesCombined, Analytics],
  ['comparador', 'Comparador', GitCompareArrows, Comparador],
]

export default function FacebookHub() {
  const [params, setParams] = useSearchParams()
  const current = TABS.find(([k]) => k === params.get('tab')) || TABS[0]
  const Current = current[3]

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · Facebook"
        title="Facebook"
        description="Gema, biblioteca, calendario, publicación y análisis de tus páginas de Facebook. Aquí todo se limita a Facebook: la Gema de esta pantalla solo publica en Facebook."
      />

      <div className="mb-5 flex flex-wrap gap-1.5">
        {TABS.map(([k, label, Icon]) => (
          <button key={k} onClick={() => setParams({ tab: k })}
            className={`inline-flex items-center gap-1.5 rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${current[0] === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            <Icon size={13} /> {label}
          </button>
        ))}
      </div>

      <EmbeddedContext.Provider value={true}>
        <Current key={current[0]} />
      </EmbeddedContext.Provider>
    </div>
  )
}
