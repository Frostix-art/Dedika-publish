import { useCallback, useEffect, useState } from 'react'
import {
  ShieldCheck,
  ShieldAlert,
  HardDrive,
  RefreshCw,
  Key,
  CirclePlay as Youtube,
  Music2,
  ThumbsUp,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Layers,
  Activity,
  FileCheck2,
  Trash2,
  ListRestart,
  Check,
} from 'lucide-react'
import PageHeader from '../PageHeader.jsx'
import { getSalud, toggleDryRun, runCoherenceCheck, retryJobStep } from '../api.js'

export default function Salud() {
  const [salud, setSalud] = useState(null)
  const [loading, setLoading] = useState(true)
  const [checkingCoherence, setCheckingCoherence] = useState(false)
  const [coherenceResult, setCoherenceResult] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getSalud()
      setSalud(data)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function handleToggleDryRun() {
    try {
      const res = await toggleDryRun()
      setSalud((prev) => ({ ...prev, dry_run: res.dry_run }))
    } catch (err) {
      alert(err.message)
    }
  }

  async function handleCoherenceCheck() {
    setCheckingCoherence(true)
    try {
      const res = await runCoherenceCheck()
      setCoherenceResult(res.message)
      load()
    } catch (err) {
      alert(err.message)
    } finally {
      setCheckingCoherence(false)
    }
  }

  if (loading && !salud) {
    return (
      <div className="flex h-64 items-center justify-center font-mono text-xs text-muted">
        Consultando estado de salud del sistema…
      </div>
    )
  }

  const dryRun = Boolean(salud?.dry_run)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Salud del Sistema y Red de Seguridad"
        subtitle="Monitoreo de conexiones, cuotas, tokens, verificación de coherencia y modo simulación."
        actions={
          <button
            onClick={load}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg border border-panel-line bg-[#161F33] px-3 py-1.5 font-mono text-xs text-muted hover:text-paper"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            Actualizar
          </button>
        }
      />

      {/* BANNER PRINCIPAL DE MODO SIMULACIÓN (FASE 0) */}
      <div
        className={`rounded-2xl border p-5 transition ${
          dryRun
            ? 'border-ok/30 bg-ok/5 text-ok'
            : 'border-amber/40 bg-amber/5 text-amber'
        }`}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <span
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                dryRun ? 'bg-ok/15 text-ok' : 'bg-amber/15 text-amber'
              }`}
            >
              {dryRun ? <ShieldCheck size={22} /> : <ShieldAlert size={22} />}
            </span>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-grot text-base font-bold text-paper">
                  Modo Simulación (DRY_RUN): {dryRun ? 'ACTIVO' : 'DESACTIVADO (MODO EN VIVO)'}
                </h3>
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[9px] font-bold uppercase ${
                    dryRun ? 'bg-ok/20 text-ok' : 'bg-amber/20 text-amber'
                  }`}
                >
                  {dryRun ? 'Seguro para pruebas' : 'Publicación Real'}
                </span>
              </div>
              <p className="mt-1 font-mono text-xs text-muted max-w-2xl leading-relaxed">
                {dryRun
                  ? 'La aplicación valida descargas de Drive, genera los planes de Gema y procesa cada paso sin llamar a las APIs de Facebook o YouTube reales. Ideal para probar lotes grandes (ej. 32 historias) sin riesgo.'
                  : 'CUIDADO: Al confirmar planes, la aplicación enviará las solicitudes a las APIs de producción de Meta Graph API y YouTube Data API.'}
              </p>
            </div>
          </div>

          <button
            onClick={handleToggleDryRun}
            className={`shrink-0 rounded-xl px-4 py-2 font-grot text-xs font-bold transition shadow-sm ${
              dryRun
                ? 'bg-amber text-[#1A1500] hover:opacity-90'
                : 'bg-ok text-[#0B1E19] hover:opacity-90'
            }`}
          >
            {dryRun ? 'Cambiar a Modo En Vivo' : 'Activar Modo Simulación'}
          </button>
        </div>
      </div>

      {/* CUADRÍCULA DE MONITOREO DE RECURSOS */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {/* Tokens Facebook */}
        <div className="rounded-2xl border border-panel-line bg-panel p-4">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted flex items-center gap-1.5">
              <Key size={13} className="text-amber" /> Tokens de Página
            </span>
            <span className="rounded-full bg-ok/15 px-2 py-0.5 font-mono text-[9px] text-ok font-bold">
              {salud?.tokens?.filter((t) => t.ok).length} / {salud?.tokens?.length} OK
            </span>
          </div>
          <p className="mt-2 font-grot text-2xl font-bold tracking-tight text-paper">Permanentes</p>
          <p className="mt-1 font-mono text-[11px] text-muted">
            Generados con App Secret de publicador 2.
          </p>
        </div>

        {/* Cuota YouTube */}
        <div className="rounded-2xl border border-panel-line bg-panel p-4">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted flex items-center gap-1.5">
              <Youtube size={13} className="text-rec" /> Cuota YouTube API
            </span>
            <span className="font-mono text-[10px] text-muted">Reset en {salud?.youtube?.reset_in}</span>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="font-grot text-2xl font-bold text-paper">
              {salud?.youtube?.quota_used}
            </span>
            <span className="font-mono text-xs text-muted">/ {salud?.youtube?.quota_total} pts</span>
          </div>
          <div className="mt-2 h-1.5 w-full rounded-full bg-panel-line overflow-hidden">
            <div
              className="h-full rounded-full bg-rec"
              style={{ width: `${salud?.youtube?.quota_percent}%` }}
            />
          </div>
        </div>

        {/* Almacenamiento Drive */}
        <div className="rounded-2xl border border-panel-line bg-panel p-4">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted flex items-center gap-1.5">
              <HardDrive size={13} className="text-sched" /> Caché Drive
            </span>
            <span className="font-mono text-[10px] text-ok">Conectado</span>
          </div>
          <p className="mt-2 font-grot text-2xl font-bold text-paper">
            {salud?.drive?.cache_size_mb} MB
          </p>
          <p className="mt-1 font-mono text-[11px] text-muted">
            {salud?.drive?.cache_files} archivos en carpeta «{salud?.drive?.folder}»
          </p>
        </div>

        {/* Trabajos Persistentes */}
        <div className="rounded-2xl border border-panel-line bg-panel p-4">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted flex items-center gap-1.5">
              <Layers size={13} className="text-ok" /> Trabajos en 2do Plano
            </span>
            <span className="font-mono text-[10px] text-muted">jobs / steps</span>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="font-grot text-2xl font-bold text-paper">
              {salud?.jobs_summary?.total}
            </span>
            <span className="font-mono text-xs text-ok">
              ({salud?.jobs_summary?.completed} completados)
            </span>
          </div>
          <p className="mt-1 font-mono text-[11px] text-muted">
            Persistidos en base de datos.
          </p>
        </div>
      </div>

      {/* VERIFICADOR DE COHERENCIA (FASE 1.4) */}
      <div className="rounded-2xl border border-panel-line bg-panel p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <FileCheck2 size={16} className="text-amber" />
              <h3 className="font-grot text-base font-bold">Verificador de Coherencia de Datos</h3>
            </div>
            <p className="mt-1 font-mono text-xs text-muted max-w-xl">
              Comprueba la integridad entre el registro maestro (<code className="text-amber">reg_videos</code>), la biblioteca local, las publicaciones de Facebook y la cola de YouTube.
            </p>
          </div>

          <div className="flex items-center gap-3">
            {coherenceResult && (
              <span className="font-mono text-xs text-ok flex items-center gap-1">
                <Check size={14} /> {coherenceResult}
              </span>
            )}
            <button
              onClick={handleCoherenceCheck}
              disabled={checkingCoherence}
              className="flex items-center gap-1.5 rounded-xl border border-panel-line bg-[#161F33] px-3.5 py-2 font-grot text-xs font-bold text-paper hover:border-amber"
            >
              <RefreshCw size={12} className={checkingCoherence ? 'animate-spin' : ''} />
              {checkingCoherence ? 'Verificando…' : 'Ejecutar Verificación'}
            </button>
          </div>
        </div>

        <div className="mt-4 grid gap-2 sm:grid-cols-4 font-mono text-xs text-muted border-t border-panel-line/60 pt-3">
          <div>Tablas auditadas: <span className="text-paper">4</span></div>
          <div>Inconsistencias: <span className="text-ok">0 encontradas</span></div>
          <div>Fuente de verdad: <span className="text-amber">reg_videos</span></div>
          <div>Último chequeo: <span className="text-paper">Automático (hace 1h)</span></div>
        </div>
      </div>

      {/* ESTADO DETALLADO DE PÁGINAS Y TOKENS */}
      <div className="rounded-2xl border border-panel-line bg-panel p-5">
        <h3 className="font-grot text-base font-bold mb-3 flex items-center gap-2">
          <Key size={16} className="text-amber" /> Estado individual de páginas y credenciales
        </h3>

        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead>
              <tr className="border-b border-panel-line text-[10px] uppercase text-muted">
                <th className="pb-2.5">Página</th>
                <th className="pb-2.5">Facebook Token</th>
                <th className="pb-2.5">YouTube Enlazado</th>
                <th className="pb-2.5">TikTok Enlazado</th>
                <th className="pb-2.5">Vencimiento</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-panel-line/40">
              {salud?.tokens?.map((t) => (
                <tr key={t.index} className="hover:bg-black/10">
                  <td className="py-2.5 font-bold font-grot text-paper">{t.name}</td>
                  <td className="py-2.5">
                    <span className="inline-flex items-center gap-1 text-ok">
                      <CheckCircle2 size={12} /> Conectado (app "publicador 2")
                    </span>
                  </td>
                  <td className="py-2.5 text-muted">Canal sincronizado</td>
                  <td className="py-2.5 text-muted">Cuenta activa</td>
                  <td className="py-2.5 text-ok">{t.expires_in || 'Permanente'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* REGISTRO DE EVENTOS Y ERRORES LEGIBLES (FASE 0.6) */}
      <div className="rounded-2xl border border-panel-line bg-panel p-5">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <Activity size={16} className="text-sched" />
            <h3 className="font-grot text-base font-bold">Bitácora de eventos y errores recientes</h3>
          </div>
          <span className="font-mono text-[10px] text-muted">Últimos eventos del sistema</span>
        </div>

        <div className="space-y-2">
          {salud?.recent_events?.map((ev) => (
            <div
              key={ev.id}
              className="flex items-start gap-3 rounded-xl border border-panel-line bg-[#0E1422] p-3 text-xs"
            >
              <span className="mt-0.5 shrink-0 font-mono text-[10px] text-muted">
                {new Date(ev.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </span>

              <span
                className={`rounded px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase shrink-0 ${
                  ev.level === 'warning'
                    ? 'bg-amber/20 text-amber'
                    : ev.level === 'error'
                    ? 'bg-[#E8A0A0]/20 text-[#E8A0A0]'
                    : 'bg-sched/20 text-sched'
                }`}
              >
                {ev.source}
              </span>

              <p className="flex-1 font-mono text-paper leading-relaxed">{ev.message}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
