import { useState } from 'react'
import { LogIn, CircleAlert, CircleCheck, X } from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import TikTokAnalisis from './TikTokAnalisis.jsx'
import TikTokCompare from './TikTokCompare.jsx'
import Evaluacion from './Evaluacion.jsx'
import { getTiktokEvaluation, loginTiktokChrome } from '../api.js'

const TABS = [
  ['resumen', 'Resumen'],
  ['comparador', 'Comparador'],
  ['claude', 'Análisis de Claude'],
]

export default function TikTokHub() {
  const [tab, setTab] = useState('resumen')
  const [msg, setMsg] = useState(null)

  async function login() {
    setMsg(null)
    try {
      const r = await loginTiktokChrome()
      setMsg({ ok: true, text: r.browser === 'chrome'
        ? 'Se abrió Chrome. Inicia sesión en TikTok y autoriza la app para reconectar la cuenta.'
        : 'Se abrió tu navegador. Inicia sesión en TikTok y autoriza la app.' })
    } catch (e) { setMsg({ ok: false, text: e.message }) }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Eter Music Publisher · TikTok"
        title="Análisis de TikTok"
        description="Seguidores, videos y comparativa de tus cuentas de TikTok. La app guarda una foto diaria, así que el historial crece solo mientras el publicador esté abierto."
        action={
          <button onClick={login}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-panel-line px-3.5 py-2 font-grot text-sm font-bold text-paper hover:border-aqua hover:text-aqua">
            <LogIn size={14} /> Conectar / reconectar cuenta
          </button>
        }
      />

      {msg && (
        <div className={`mb-4 flex items-start gap-3 border px-4 py-3 font-mono text-xs ${msg.ok ? 'border-aqua/40 bg-aqua/10 text-aqua' : 'border-[#E8A0A0] bg-[#2A1515] text-[#E8A0A0]'}`}>
          {msg.ok ? <CircleCheck size={15} className="mt-0.5 shrink-0" /> : <CircleAlert size={15} className="mt-0.5 shrink-0" />}
          <p className="flex-1">{msg.text}</p>
          <button onClick={() => setMsg(null)} aria-label="Cerrar"><X size={14} /></button>
        </div>
      )}

      <div className="mb-5 flex flex-wrap gap-1.5">
        {TABS.map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)}
            className={`rounded-full border px-4 py-1.5 font-grot text-sm font-bold ${tab === k ? 'border-aqua bg-aqua/10 text-aqua' : 'border-panel-line text-muted hover:text-aqua'}`}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'resumen' && <TikTokAnalisis />}
      {tab === 'comparador' && <TikTokCompare />}
      {tab === 'claude' && (
        <Evaluacion
          embedded
          fetcher={getTiktokEvaluation}
        />
      )}
    </div>
  )
}
