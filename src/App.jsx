import { useEffect, useState } from 'react'
import { NavLink, Routes, Route, useLocation, Navigate } from 'react-router-dom'
import {
  Radio,
  AlertTriangle,
  X,
  Sparkles,
  LibraryBig,
  CalendarDays,
  Send,
  ChartNoAxesCombined,
  GitCompareArrows,
  Brain,
  TrendingUp,
  Music2,
  CirclePlay as Youtube,
  ThumbsUp,
  Users,
  LogOut,
  Settings,
  Link2,
  ListChecks,
  Activity,
  Bot,
  ShieldCheck,
  RefreshCw,
} from 'lucide-react'
import { useAuth } from './auth.jsx'
import Equipo from './pages/Equipo.jsx'
import Configuracion from './pages/Configuracion.jsx'
import { getTokensStatus, getGlobalEvaluation, syncLibraryDrive } from './api.js'
import PublicarGlobal from './pages/PublicarGlobal.jsx'
import CalendarioGlobal from './pages/CalendarioGlobal.jsx'
import BibliotecaGlobal from './pages/BibliotecaGlobal.jsx'
import FacebookHub from './pages/FacebookHub.jsx'
import NuevaGema, { GeminiLogo } from './pages/NuevaGema.jsx'
import SuperGema from './pages/SuperGema.jsx'
import { MOSTRAR_GEMAS_VIEJAS } from './config.js'
import Salud from './pages/Salud.jsx'
import AnalisisGlobal from './pages/AnalisisGlobal.jsx'
import ComparadorGlobal from './pages/ComparadorGlobal.jsx'
import Evaluacion from './pages/Evaluacion.jsx'
import TikTok from './pages/TikTok.jsx'
import TikTokBorradores from './pages/TikTokBorradores.jsx'
import TikTokHub from './pages/TikTokHub.jsx'
import YouTube from './pages/YouTube.jsx'
import Paginas from './pages/Paginas.jsx'
import TikTokManual from './pages/TikTokManual.jsx'
import NotificationBell from './NotificationBell.jsx'
import HistoriasVencidas from './HistoriasVencidas.jsx'

// GLOBAL: leen los datos de las tres redes a la vez. REDES: cada una lee y publica en su propia red.
const NAV_GLOBAL = [
  { to: '/', label: 'Gema (Gemini)', icon: GeminiLogo, end: true, note: 'Cerebro multirred unificado' },
  { to: '/salud', label: 'Salud del Sistema', icon: Activity, note: 'Tokens, jobs y simulación' },
  { to: '/paginas', label: 'Páginas', icon: Link2, note: 'Facebook + su YouTube y TikTok' },
  { to: '/biblioteca', label: 'Biblioteca', icon: LibraryBig, note: 'Facebook · YouTube · TikTok' },
  { to: '/calendario', label: 'Calendario', icon: CalendarDays, note: 'Facebook · YouTube · TikTok' },
  { to: '/publicar', label: 'Publicar', icon: Send, note: 'Facebook · YouTube · TikTok manual' },
  { to: '/analisis', label: 'Análisis', icon: ChartNoAxesCombined, note: 'Facebook · YouTube · TikTok' },
  { to: '/comparador', label: 'Comparador', icon: GitCompareArrows, note: 'Facebook · YouTube · TikTok' },
  { to: '/evaluacion', label: 'Análisis de Claude', icon: Brain, note: 'Facebook · YouTube · TikTok' },
]

const NAV_REDES_TODAS = [
  { to: '/facebook', label: 'Facebook', icon: ThumbsUp, note: 'Publicar y análisis' },
  { to: '/youtube', label: 'YouTube', icon: Youtube, note: 'Subir videos y estadísticas' },
  { to: '/tiktok-analisis', label: 'TikTok', icon: Music2, note: 'Análisis' },
  { to: '/tiktok-manual', label: 'TikTok manual', icon: ListChecks, note: 'Pendientes y marcar publicado' },
  { to: '/super-gema-clasica', label: 'Super Gema (Clásica)', icon: Bot, note: 'Gema previa (Fase 5)' },
]

const NAV_REDES = MOSTRAR_GEMAS_VIEJAS ? NAV_REDES_TODAS : NAV_REDES_TODAS.filter((n) => n.to !== '/super-gema-clasica')

const NAV_CUENTA = [
  { to: '/equipo', label: 'Equipo', icon: Users, note: 'Cuentas y contraseña' },
]

const NAV_ITEMS = [...NAV_GLOBAL, ...NAV_REDES, ...NAV_CUENTA]

const sidebarLinkClass = ({ isActive }) =>
  `group flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors ${
    isActive
      ? 'bg-amber/12 text-paper shadow-[inset_0_0_0_1px_rgba(232,163,61,0.3)]'
      : 'text-muted hover:bg-panel hover:text-paper'
  }`

function SideLink({ to, label, icon: Icon, end, note }) {
  return (
    <NavLink to={to} end={end} className={sidebarLinkClass}>
      <Icon size={16} className="shrink-0 text-amber/80 group-hover:text-amber" />
      <span className="min-w-0">
        <span className="block font-grot text-base font-bold leading-none tracking-tight">{label}</span>
        {note && <span className="mt-1 block font-mono text-[9px] text-muted/70">{note}</span>}
      </span>
    </NavLink>
  )
}

const mobileLinkClass = ({ isActive }) =>
  `flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider px-2.5 py-1.5 rounded-lg transition-colors shrink-0 ${
    isActive ? 'bg-amber text-[#1A1500]' : 'text-muted hover:bg-panel hover:text-paper'
  }`

export default function App() {
  const { pathname } = useLocation()
  const isGema = pathname === '/' || pathname === '/gema'
  const [badTokens, setBadTokens] = useState([])
  const [dismissed, setDismissed] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [scanMsg, setScanMsg] = useState('')
  const [pageKey, setPageKey] = useState(0)

  // Lee Drive ahora (sin esperar el ciclo de 5 minutos). En la pantalla de Gema no se
  // recarga la pagina para no perder la conversacion; en las demas se recarga para ver lo nuevo.
  const leerDrive = async () => {
    setScanning(true)
    setScanMsg('')
    try {
      const r = await syncLibraryDrive()
      setScanMsg(r.message || (r.nuevos || r.actualizados
        ? `Drive leido: ${r.nuevos} nuevo(s), ${r.actualizados} actualizado(s)`
        : 'Drive leido: sin videos nuevos'))
      if (!isGema) setPageKey((k) => k + 1)
    } catch (err) {
      setScanMsg(err.message || 'No se pudo leer Drive')
    } finally {
      setScanning(false)
      window.setTimeout(() => setScanMsg(''), 10000)
    }
  }
  const { user, logout } = useAuth()
  const initials = (user?.display_name || user?.username || '?')
    .split(/\s+/)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  useEffect(() => {
    getTokensStatus()
      .then((list) => setBadTokens(list.filter((t) => !t.ok)))
      .catch(() => {})
  }, [])

  return (
    <div className="min-h-screen bg-bg text-paper lg:grid lg:grid-cols-[236px_minmax(0,1fr)]">
      <aside className="hidden lg:flex lg:sticky lg:top-0 lg:h-screen lg:flex-col border-r border-panel-line bg-[#141418] px-3 py-5">
        <div className="flex items-center gap-2 px-3 pb-7">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber text-[#1A1500]">
            <Radio size={15} strokeWidth={2.8} />
          </span>
          <div>
            <h1 className="font-grot text-xl font-bold leading-none tracking-tight">Dedika Studio</h1>
            <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.18em] text-amber-dim">Publisher</p>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto">
          <p className="px-3 pb-2 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">Global · las 3 redes</p>
          <nav className="space-y-1" aria-label="Navegación global">
            {NAV_GLOBAL.map((it) => (
              <SideLink key={it.to} {...it} />
            ))}
          </nav>

          <p className="px-3 pb-2 pt-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">Cada red por separado</p>
          <nav className="space-y-1" aria-label="Redes sociales">
            {NAV_REDES.map((it) => (
              <SideLink key={it.to} {...it} />
            ))}
          </nav>

          <p className="px-3 pb-2 pt-5 font-mono text-[9px] uppercase tracking-[0.16em] text-muted/60">Cuenta</p>
          <nav className="space-y-1" aria-label="Cuenta">
            {NAV_CUENTA.map((it) => (
              <SideLink key={it.to} {...it} />
            ))}
          </nav>
        </div>

        <div className="mt-auto border-t border-panel-line px-3 pt-4 space-y-1.5">
          <NavLink
            to="/salud"
            className="flex items-center gap-2 font-mono text-[10px] text-muted hover:text-paper"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-ok shadow-[0_0_0_4px_rgba(111,191,139,0.1)]" />
            Salud: Sistema Estable
          </NavLink>
        </div>
      </aside>

      <main className="min-w-0">
        <header className="sticky top-0 z-30 border-b border-panel-line bg-bg/95 px-4 py-3 backdrop-blur lg:px-7">
          <div className="mx-auto flex max-w-[1520px] items-center justify-between gap-4">
            <div className="flex min-w-0 items-center gap-3">
              <div className="lg:hidden flex h-8 w-8 items-center justify-center rounded-lg bg-amber text-[#1A1500]">
                <Radio size={15} strokeWidth={2.8} />
              </div>
              <div className="min-w-0">
                <p className="font-mono text-[9px] uppercase tracking-[0.15em] text-muted">Dedika Studio Publisher</p>
                <p className="truncate font-grot text-lg font-bold tracking-tight">
                  {isGema ? (
                    <span className="inline-flex items-center gap-2">
                      <GeminiLogo size={20} glow={true} title="Google Gemini" />
                      <span>Gemini — Gema</span>
                    </span>
                  ) : pathname === '/salud'
                    ? 'Salud del Sistema'
                    : pathname === '/configuracion'
                    ? 'Configuración'
                    : pathname === '/super-gema-clasica'
                    ? 'Super Gema (Clásica)'
                    : NAV_ITEMS.find((item) => item.to === pathname)?.label || 'Dedika Studio'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <NavLink
                to="/salud"
                title="Centro de Salud y Simulación"
                className={({ isActive }) =>
                  `hidden sm:flex items-center gap-1.5 rounded-full border border-panel-line px-3 py-1 font-mono text-xs transition ${
                    isActive ? 'border-amber bg-amber/10 text-amber' : 'text-muted hover:text-paper'
                  }`
                }
              >
                <Activity size={13} className="text-ok" />
                <span>Salud</span>
              </NavLink>

              {scanMsg && (
                <span title={scanMsg} className="hidden max-w-[260px] truncate font-mono text-[10px] text-amber-dim md:inline">
                  {scanMsg}
                </span>
              )}

              <button
                onClick={leerDrive}
                disabled={scanning}
                title="Lee Drive ahora, sin esperar los 5 minutos del escaneo automatico"
                className="flex items-center gap-1.5 rounded-full border border-panel-line px-3 py-1 font-mono text-xs text-muted transition hover:text-paper disabled:opacity-50"
              >
                <RefreshCw size={13} className={scanning ? 'animate-spin text-amber' : ''} />
                <span className="hidden sm:inline">{scanning ? 'Leyendo...' : 'Leer Drive'}</span>
              </button>

              <NotificationBell />

              <NavLink
                to="/configuracion"
                title="Configuración"
                aria-label="Configuración"
                className={({ isActive }) =>
                  `flex h-8 w-8 items-center justify-center rounded-full border border-panel-line hover:text-paper ${
                    isActive ? 'bg-amber text-[#1A1500]' : 'text-muted'
                  }`
                }
              >
                <Settings size={14} />
              </NavLink>

              <span
                title={user?.display_name}
                className="hidden h-8 w-8 items-center justify-center rounded-full bg-[#3453A4] font-mono text-[10px] text-paper sm:flex"
              >
                {initials}
              </span>

              <button
                onClick={logout}
                title="Cerrar sesión"
                aria-label="Cerrar sesión"
                className="flex h-8 w-8 items-center justify-center rounded-full border border-panel-line text-muted hover:text-paper"
              >
                <LogOut size={14} />
              </button>
            </div>
          </div>

          <nav className="mt-3 flex gap-1 overflow-x-auto lg:hidden" aria-label="Navegación móvil">
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end} className={mobileLinkClass}>
                <Icon size={12} /> {label}
              </NavLink>
            ))}
          </nav>
        </header>

        <div className={`mx-auto max-w-[1520px] px-4 py-5 lg:px-7 lg:py-6 ${isGema ? 'p-0 lg:p-0' : ''}`}>
          {!isGema && badTokens.length > 0 && !dismissed && (
            <div className="mb-5 flex items-start gap-3 border border-[#E8A0A0] bg-[#2A1515] px-4 py-3 font-mono text-xs text-[#E8A0A0]">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" />
              <div className="flex-1">
                <p className="mb-1 uppercase tracking-wider">Token con problema: publicar en estas páginas va a fallar</p>
                {badTokens.map((t) => (
                  <p key={t.index}>
                    {t.name} — {t.error}
                  </p>
                ))}
              </div>
              <button onClick={() => setDismissed(true)} className="shrink-0 hover:text-paper" aria-label="Cerrar aviso">
                <X size={14} />
              </button>
            </div>
          )}

          {!isGema && <HistoriasVencidas />}

          <Routes key={pageKey}>
            <Route path="/" element={<NuevaGema />} />
            <Route path="/gema" element={<NuevaGema />} />
            <Route path="/salud" element={<Salud />} />
            <Route path="/super-gema-clasica" element={MOSTRAR_GEMAS_VIEJAS ? <SuperGema /> : <Navigate to="/" replace />} />
            <Route path="/configuracion" element={<Configuracion />} />
            <Route path="/biblioteca" element={<BibliotecaGlobal />} />
            <Route path="/facebook" element={<FacebookHub />} />
            <Route path="/calendario" element={<CalendarioGlobal />} />
            <Route path="/publicar" element={<PublicarGlobal />} />
            <Route path="/analisis" element={<AnalisisGlobal />} />
            <Route path="/comparador" element={<ComparadorGlobal />} />
            <Route
              path="/evaluacion"
              element={
                <Evaluacion
                  fetcher={getGlobalEvaluation}
                  eyebrow="Global · las 3 redes"
                  description="Claude revisa los datos guardados de Facebook, YouTube y TikTok y te explica qué funcionó y qué hacer. Se actualiza cuando se lo pides en el chat."
                />
              }
            />
            <Route path="/tiktok" element={<TikTok />} />
            <Route path="/tiktok-analisis" element={<TikTokHub />} />
            <Route path="/tiktok-borradores" element={<TikTokBorradores />} />
            <Route path="/youtube" element={<YouTube />} />
            <Route path="/paginas" element={<Paginas />} />
            <Route path="/tiktok-manual" element={<TikTokManual />} />
            <Route path="/equipo" element={<Equipo />} />
          </Routes>
        </div>
      </main>
    </div>
  )
}
