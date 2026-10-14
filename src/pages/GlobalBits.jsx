import { useState } from 'react'
import { RefreshCw, ThumbsUp, Music2, CirclePlay as Youtube, AlertCircle, CheckCircle2 } from 'lucide-react'
import { refreshAllNetworks } from '../api.js'

export const NET = {
  facebook: { label: 'Facebook', icon: ThumbsUp, color: '#5D7CFF' },
  youtube: { label: 'YouTube', icon: Youtube, color: '#F07C93' },
  tiktok: { label: 'TikTok', icon: Music2, color: '#5CC8D7' },
}
export const NETS = ['facebook', 'youtube', 'tiktok']

export function fmt(n, dash = '—') {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return dash
  const v = Number(n)
  if (Math.abs(v) >= 10000) return v.toLocaleString('es-MX', { maximumFractionDigits: 0 })
  return v.toLocaleString('es-MX', { maximumFractionDigits: 1 })
}

export function fmtDay(s) {
  if (!s) return '—'
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? String(s).slice(0, 10) : d.toLocaleDateString('es-MX', { day: 'numeric', month: 'short' })
}

export function NetBadge({ net, small }) {
  const m = NET[net]
  const Icon = m.icon
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono ${small ? 'text-[9px]' : 'text-[10px]'}`}
      style={{ borderColor: `${m.color}66`, color: m.color }}>
      <Icon size={small ? 10 : 11} /> {m.label}
    </span>
  )
}

export function Delta({ value, suffix = '' }) {
  if (value === null || value === undefined) return <span className="font-mono text-[10px] text-muted">sin histórico</span>
  const up = value > 0
  const flat = value === 0
  return (
    <span className={`font-mono text-[11px] ${flat ? 'text-muted' : up ? 'text-ok' : 'text-[#E8A0A0]'}`}>
      {up ? '+' : ''}{fmt(value)}{suffix}
    </span>
  )
}

export function Spark({ points = [], color = '#5CC8D7', w = 120, h = 32 }) {
  const vals = points.map((p) => p.followers).filter((v) => v !== null && v !== undefined)
  if (vals.length < 2) return <span className="font-mono text-[9px] text-muted/70">1 foto: la curva aparece con los días</span>
  const min = Math.min(...vals)
  const max = Math.max(...vals)
  const x = (i) => 2 + (i / (vals.length - 1)) * (w - 4)
  const y = (v) => h - 3 - ((v - min) / (max - min || 1)) * (h - 6)
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} role="img" aria-label="Evolución de seguidores">
      <polyline points={vals.map((v, i) => `${x(i)},${y(v)}`).join(' ')} fill="none" stroke={color} strokeWidth="2" />
    </svg>
  )
}

export function Controls({ days, setDays, onRefreshed, lastUpdated }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)

  async function refresh() {
    setBusy(true)
    setResult(null)
    try {
      setResult(await refreshAllNetworks())
      onRefreshed()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-1.5">
        {[7, 30, 90].map((d) => (
          <button key={d} onClick={() => setDays(d)}
            className={`border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider transition-colors ${
              days === d ? 'border-amber bg-amber/10 text-amber' : 'border-panel-line text-muted hover:border-amber hover:text-amber'}`}>
            {d} días
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {lastUpdated && <span className="font-mono text-[10px] text-muted">Datos más recientes: {fmtDay(lastUpdated)}</span>}
        <button onClick={refresh} disabled={busy}
          className="inline-flex items-center gap-1.5 border border-panel-line bg-bg px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-muted transition-colors hover:border-amber hover:text-amber disabled:opacity-60">
          <RefreshCw size={12} className={busy ? 'animate-spin motion-reduce:animate-none' : ''} /> {busy ? 'Actualizando las 3 redes…' : 'Actualizar las 3 redes'}
        </button>
      </div>
      {result && (
        <div className="flex w-full flex-wrap gap-3 font-mono text-[10px]">
          {result.map((r) => (
            <span key={r.red} className={`inline-flex items-center gap-1 ${r.ok ? 'text-ok' : 'text-[#E8A0A0]'}`} title={r.error || ''}>
              {r.ok ? <CheckCircle2 size={11} /> : <AlertCircle size={11} />} {r.red}{r.ok ? ' actualizado' : `: ${r.error || 'falló'}`}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}
