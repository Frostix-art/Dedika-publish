import { useState } from 'react'
import { RefreshCw } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import TikTokAnalisis from './TikTokAnalisis.jsx'
import TikTokPublicar from './TikTokPublicar.jsx'
import TikTokBulk from './TikTokBulk.jsx'

const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua disabled:cursor-not-allowed disabled:opacity-40'

export default function TikTok() {
  const [view, setView] = useState('cuentas')
  const [refreshKey, setRefreshKey] = useState(0)

  return (
    <div>
      <PageHeader
        eyebrow="Dedika Studio Publisher · TikTok"
        title="Publicar en TikTok"
        description="Conecta cada cuenta con su API key de BulkPublish. Cada cuenta publica un solo video al día; las programadas se guardan en la app y salen a su hora."
        action={
          <button onClick={() => setRefreshKey((k) => k + 1)} className={btnGhost}><RefreshCw size={14} /> Actualizar</button>
        }
      />

      <div className="mb-5 flex gap-1.5">
        {[['cuentas', 'Cuentas y programadas'], ['publicar', 'Cuentas anteriores'], ['analisis', 'Análisis']].map(([k, label]) => (
          <button key={k} onClick={() => setView(k)}
            className={`rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${view === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            {label}
          </button>
        ))}
      </div>

      {view === 'analisis' ? <TikTokAnalisis /> : view === 'publicar' ? <TikTokPublicar key={refreshKey} /> : <TikTokBulk key={refreshKey} />}
    </div>
  )
}
