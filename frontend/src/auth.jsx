import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Radio } from 'lucide-react'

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
  const [form, setForm] = useState({ username: '', display_name: '', password: '', confirm: '', setup_code: '' })
  const [error, setError] = useState(serverError || '')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  async function submit(e) {
    e.preventDefault()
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
          display_name: form.display_name,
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

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 text-paper">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-panel-line bg-[#141418] p-6">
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
            ? 'Primera vez: crea la cuenta de administrador. Después podrás crear las cuentas del equipo.'
            : 'Inicia sesión para continuar.'}
        </p>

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
              <label className={labelClass}>Repite la contraseña (mínimo 10 caracteres)</label>
              <input className={inputClass} type="password" value={form.confirm} onChange={set('confirm')} autoComplete="new-password" required />
            </div>
            <div>
              <label className={labelClass}>Código de configuración (si el servidor lo pide)</label>
              <input className={inputClass} type="password" value={form.setup_code} onChange={set('setup_code')} />
            </div>
          </>
        )}

        {error && <p className="rounded-lg border border-[#E8A0A0] bg-[#2A1515] px-3 py-2 font-mono text-xs text-[#E8A0A0]">{error}</p>}

        <button disabled={busy} className="w-full rounded-lg bg-amber px-4 py-2.5 font-grot text-base font-bold text-[#1A1500] disabled:opacity-60">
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
      setState({ loading: false, ...data })
    } catch {
      setServerError('No se pudo contactar al servidor.')
      setState({ loading: false, authenticated: false, needs_setup: false, user: null })
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  // Si cualquier llamada a /api/ responde 401 (sesión vencida o cuenta desactivada), vuelve al login.
  useEffect(() => {
    const original = window.fetch
    window.fetch = async (...args) => {
      const res = await original(...args)
      if (res.status === 401) {
        const url = typeof args[0] === 'string' ? args[0] : args[0]?.url || ''
        if (url.includes('/api/') && !url.includes('/api/auth/')) {
          setState((s) => ({ ...s, authenticated: false, user: null }))
        }
      }
      return res
    }
    return () => {
      window.fetch = original
    }
  }, [])

  const logout = useCallback(async () => {
    await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {})
    await refresh()
  }, [refresh])

  if (state.loading) {
    return <div className="flex min-h-screen items-center justify-center bg-bg font-mono text-xs text-muted">Cargando…</div>
  }
  if (!state.authenticated) {
    return <LoginScreen needsSetup={state.needs_setup} onDone={refresh} serverError={serverError} />
  }
  return <AuthCtx.Provider value={{ user: state.user, logout, refresh }}>{children}</AuthCtx.Provider>
}
