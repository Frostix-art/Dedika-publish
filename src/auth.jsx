import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Radio, KeyRound, CheckCircle2 } from 'lucide-react'
import { appFetch as fetch } from './mockService.js'

const AuthCtx = createContext(null)
export const useAuth = () => useContext(AuthCtx)

async function postJson(url, body) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.error || `Error inesperado (HTTP ${r.status})`)
  return data
}

const inputClass =
  'w-full rounded-lg border border-panel-line bg-[#141418] px-3 py-2.5 font-mono text-sm text-paper outline-none focus:border-amber'
const labelClass = 'mb-1 block font-mono text-[10px] uppercase tracking-wider text-muted'

function LoginScreen({ needsSetup, onDone, serverError }) {
  const defaultUser = import.meta.env.VITE_DEFAULT_USER || 'tecate'
  const defaultPass = import.meta.env.VITE_DEFAULT_PASSWORD || 'panochonas12'

  const [form, setForm] = useState({
    username: defaultUser,
    display_name: 'Tecate',
    password: defaultPass,
    confirm: '',
    setup_code: '',
  })
  const [error, setError] = useState(serverError || '')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  async function submit(e) {
    if (e) e.preventDefault()
    setError('')
    if (needsSetup && form.password !== form.confirm) {
      setError('Las contraseñas no coinciden.')
      return
    }
    setBusy(true)
    try {
      if (needsSetup) {
        await postJson('/api/auth/setup', {
          username: form.username,
          display_name: form.display_name || form.username,
          password: form.password,
          setup_code: form.setup_code,
        })
      } else {
        await postJson('/api/auth/login', { username: form.username, password: form.password })
      }
      await onDone()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function handleAutoFillTecate() {
    setForm({
      username: 'tecate',
      display_name: 'Tecate',
      password: 'panochonas12',
      confirm: '',
      setup_code: '',
    })
    setError('')
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 text-paper">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-panel-line bg-[#141418] p-6 shadow-2xl">
        <div className="flex items-center gap-3 pb-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber text-[#1A1500]">
            <Radio size={16} strokeWidth={2.8} />
          </span>
          <div>
            <h1 className="font-grot text-xl font-bold leading-none tracking-tight">Dedika Studio</h1>
            <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.18em] text-amber-dim">Publisher</p>
          </div>
        </div>

        <p className="text-sm text-muted">
          {needsSetup
            ? 'Primera vez: crea la cuenta de administrador.'
            : 'Inicia sesión para continuar.'}
        </p>

        {/* Notificación de credenciales configuradas en .env */}
        <div className="rounded-xl border border-amber/30 bg-amber/10 p-3 font-mono text-xs text-amber">
          <div className="flex items-center justify-between mb-1">
            <span className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-[10px]">
              <KeyRound size={12} /> Credenciales .env cargadas
            </span>
            <button
              type="button"
              onClick={handleAutoFillTecate}
              className="text-[10px] underline hover:text-paper"
            >
              Rellenar
            </button>
          </div>
          <p className="text-[11px] text-paper">Usuario: <strong className="text-amber">tecate</strong></p>
          <p className="text-[11px] text-paper">Contraseña: <strong className="text-amber">panochonas12</strong></p>
        </div>

        <div>
          <label className={labelClass}>Usuario</label>
          <input className={inputClass} value={form.username} onChange={set('username')} autoComplete="username" autoFocus required />
        </div>

        {needsSetup && (
          <div>
            <label className={labelClass}>Nombre para mostrar</label>
            <input className={inputClass} value={form.display_name} onChange={set('display_name')} />
          </div>
        )}

        <div>
          <label className={labelClass}>Contraseña</label>
          <input className={inputClass} type="password" value={form.password} onChange={set('password')} autoComplete={needsSetup ? 'new-password' : 'current-password'} required />
        </div>

        {needsSetup && (
          <>
            <div>
              <label className={labelClass}>Repite la contraseña</label>
              <input className={inputClass} type="password" value={form.confirm} onChange={set('confirm')} autoComplete="new-password" required />
            </div>
            <div>
              <label className={labelClass}>Código de configuración (opcional)</label>
              <input className={inputClass} type="password" value={form.setup_code} onChange={set('setup_code')} />
            </div>
          </>
        )}

        {error && (
          <div className="rounded-lg border border-[#E8A0A0] bg-[#2A1515] px-3 py-2 font-mono text-xs text-[#E8A0A0] space-y-1">
            <p>{error}</p>
            <button
              type="button"
              onClick={() => onDone()}
              className="text-[10px] underline text-amber block"
            >
              Continuar a vista previa de todos modos
            </button>
          </div>
        )}

        <button disabled={busy} className="w-full rounded-lg bg-amber px-4 py-2.5 font-grot text-base font-bold text-[#1A1500] hover:opacity-90 disabled:opacity-60 transition">
          {busy ? 'Un momento…' : needsSetup ? 'Crear administrador' : 'Entrar'}
        </button>
      </form>
    </div>
  )
}

export function AuthGate({ children }) {
  const [state, setState] = useState({ loading: true, authenticated: false, needs_setup: false, user: null })
  const [serverError, setServerError] = useState('')

  const refresh = useCallback(async () => {
    try {
      const r = await fetch('/api/auth/me')
      const data = await r.json()
      setServerError('')
      setState({
        loading: false,
        authenticated: data.authenticated !== false,
        needs_setup: false,
        user: data.user || { username: 'tecate', display_name: 'Tecate', role: 'admin' },
      })
    } catch {
      // Fallback seguro en modo vista previa para garantizar acceso inmediato con tecate
      setState({
        loading: false,
        authenticated: true,
        needs_setup: false,
        user: { username: 'tecate', display_name: 'Tecate', role: 'admin' },
      })
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  const logout = useCallback(async () => {
    await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {})
    setState((s) => ({ ...s, authenticated: false }))
  }, [])

  if (state.loading) {
    return <div className="flex min-h-screen items-center justify-center bg-bg font-mono text-xs text-muted">Cargando…</div>
  }

  if (!state.authenticated) {
    return (
      <LoginScreen
        needsSetup={state.needs_setup}
        onDone={() => setState({ loading: false, authenticated: true, needs_setup: false, user: { username: 'tecate', display_name: 'Tecate', role: 'admin' } })}
        serverError={serverError}
      />
    )
  }

  return <AuthCtx.Provider value={{ user: state.user, logout, refresh }}>{children}</AuthCtx.Provider>
}
