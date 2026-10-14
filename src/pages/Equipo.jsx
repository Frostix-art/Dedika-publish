import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '../auth.jsx'
import { appFetch as fetch } from '../mockService.js'

const inputClass =
  'w-full rounded-lg border border-panel-line bg-[#141418] px-3 py-2 font-mono text-sm text-paper outline-none focus:border-amber'
const labelClass = 'mb-1 block font-mono text-[10px] uppercase tracking-wider text-muted'
const btnClass = 'rounded-lg bg-amber px-4 py-2 font-grot text-sm font-bold text-[#1A1500] disabled:opacity-60'
const btnGhost = 'rounded-lg border border-panel-line px-3 py-1.5 font-mono text-[11px] text-muted hover:text-paper'

async function call(url, method, body) {
  const r = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.error || `Error inesperado (HTTP ${r.status})`)
  return data
}

function Msg({ msg }) {
  if (!msg) return null
  const bad = msg.type === 'error'
  return (
    <p className={`rounded-lg border px-3 py-2 font-mono text-xs ${bad ? 'border-[#E8A0A0] bg-[#2A1515] text-[#E8A0A0]' : 'border-ok/40 bg-ok/10 text-ok'}`}>
      {msg.text}
    </p>
  )
}

function MyPassword() {
  const [f, setF] = useState({ current_password: '', new_password: '', confirm: '' })
  const [msg, setMsg] = useState(null)
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }))

  async function submit(e) {
    e.preventDefault()
    if (f.new_password !== f.confirm) return setMsg({ type: 'error', text: 'Las contraseñas nuevas no coinciden.' })
    try {
      await call('/api/auth/password', 'POST', { current_password: f.current_password, new_password: f.new_password })
      setF({ current_password: '', new_password: '', confirm: '' })
      setMsg({ type: 'ok', text: 'Contraseña actualizada. Tus otras sesiones se cerraron.' })
    } catch (err) {
      setMsg({ type: 'error', text: err.message })
    }
  }

  return (
    <form onSubmit={submit} className="max-w-md space-y-3 rounded-2xl border border-panel-line bg-[#141418] p-5">
      <h2 className="font-grot text-lg font-bold">Mi contraseña</h2>
      <div><label className={labelClass}>Contraseña actual</label><input className={inputClass} type="password" value={f.current_password} onChange={set('current_password')} autoComplete="current-password" required /></div>
      <div><label className={labelClass}>Nueva (mínimo 10 caracteres)</label><input className={inputClass} type="password" value={f.new_password} onChange={set('new_password')} autoComplete="new-password" required /></div>
      <div><label className={labelClass}>Repite la nueva</label><input className={inputClass} type="password" value={f.confirm} onChange={set('confirm')} autoComplete="new-password" required /></div>
      <Msg msg={msg} />
      <button className={btnClass}>Cambiar contraseña</button>
    </form>
  )
}

function Team({ me }) {
  const [users, setUsers] = useState([])
  const [msg, setMsg] = useState(null)
  const [form, setForm] = useState({ username: '', display_name: '', password: '', role: 'member' })
  const [resetFor, setResetFor] = useState(null)
  const [resetPass, setResetPass] = useState('')
  const set = (k) => (e) => setForm((x) => ({ ...x, [k]: e.target.value }))

  const load = useCallback(async () => {
    try {
      setUsers((await call('/api/auth/users', 'GET')).users)
    } catch (err) {
      setMsg({ type: 'error', text: err.message })
    }
  }, [])
  useEffect(() => { load() }, [load])

  async function patch(id, body, okText) {
    try {
      await call(`/api/auth/users/${id}`, 'PATCH', body)
      setMsg({ type: 'ok', text: okText })
      setResetFor(null)
      setResetPass('')
      await load()
    } catch (err) {
      setMsg({ type: 'error', text: err.message })
    }
  }

  async function create(e) {
    e.preventDefault()
    try {
      await call('/api/auth/users', 'POST', form)
      setMsg({ type: 'ok', text: `Cuenta "${form.username}" creada. Pásale su usuario y contraseña.` })
      setForm({ username: '', display_name: '', password: '', role: 'member' })
      await load()
    } catch (err) {
      setMsg({ type: 'error', text: err.message })
    }
  }

  return (
    <div className="space-y-5">
      <form onSubmit={create} className="space-y-3 rounded-2xl border border-panel-line bg-[#141418] p-5">
        <h2 className="font-grot text-lg font-bold">Crear cuenta del equipo</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div><label className={labelClass}>Usuario</label><input className={inputClass} value={form.username} onChange={set('username')} autoComplete="off" required /></div>
          <div><label className={labelClass}>Nombre</label><input className={inputClass} value={form.display_name} onChange={set('display_name')} autoComplete="off" /></div>
          <div><label className={labelClass}>Contraseña inicial (mín. 10)</label><input className={inputClass} type="text" value={form.password} onChange={set('password')} autoComplete="off" required /></div>
          <div>
            <label className={labelClass}>Rol</label>
            <select className={inputClass} value={form.role} onChange={set('role')}>
              <option value="member">Miembro (publica y ve todo)</option>
              <option value="admin">Administrador (también crea cuentas)</option>
            </select>
          </div>
        </div>
        <button className={btnClass}>Crear cuenta</button>
      </form>

      <Msg msg={msg} />

      <div className="overflow-x-auto rounded-2xl border border-panel-line bg-[#141418]">
        <table className="w-full min-w-[640px] text-left">
          <thead>
            <tr className="border-b border-panel-line font-mono text-[10px] uppercase tracking-wider text-muted">
              <th className="px-4 py-3">Nombre</th><th className="px-4 py-3">Usuario</th><th className="px-4 py-3">Rol</th>
              <th className="px-4 py-3">Último acceso</th><th className="px-4 py-3">Estado</th><th className="px-4 py-3">Acciones</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-b border-panel-line/60 align-top last:border-0">
                <td className="px-4 py-3 font-grot font-bold">{u.display_name}</td>
                <td className="px-4 py-3 font-mono text-xs text-muted">{u.username}</td>
                <td className="px-4 py-3 font-mono text-xs">{u.role === 'admin' ? 'Administrador' : 'Miembro'}</td>
                <td className="px-4 py-3 font-mono text-xs text-muted">{u.last_login_at ? new Date(u.last_login_at).toLocaleString('es-MX') : 'Nunca'}</td>
                <td className="px-4 py-3 font-mono text-xs">{u.active ? <span className="text-ok">Activa</span> : <span className="text-[#E8A0A0]">Desactivada</span>}</td>
                <td className="space-y-2 px-4 py-3">
                  <div className="flex flex-wrap gap-2">
                    {u.id !== me.id && (
                      <button className={btnGhost} onClick={() => patch(u.id, { active: !u.active }, u.active ? 'Cuenta desactivada.' : 'Cuenta activada.')}>
                        {u.active ? 'Desactivar' : 'Activar'}
                      </button>
                    )}
                    <button className={btnGhost} onClick={() => patch(u.id, { role: u.role === 'admin' ? 'member' : 'admin' }, 'Rol actualizado.')}>
                      {u.role === 'admin' ? 'Quitar admin' : 'Hacer admin'}
                    </button>
                    <button className={btnGhost} onClick={() => { setResetFor(resetFor === u.id ? null : u.id); setResetPass('') }}>Restablecer contraseña</button>
                  </div>
                  {resetFor === u.id && (
                    <div className="flex gap-2">
                      <input className={inputClass} type="text" placeholder="Nueva contraseña (mín. 10)" value={resetPass} onChange={(e) => setResetPass(e.target.value)} autoComplete="off" />
                      <button className={btnClass} onClick={() => patch(u.id, { password: resetPass }, 'Contraseña restablecida; sus sesiones se cerraron.')}>Guardar</button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function Equipo() {
  const { user } = useAuth()
  return (
    <div className="space-y-6">
      <div>
        <p className="font-mono text-[9px] uppercase tracking-[0.15em] text-muted">Cuenta</p>
        <h2 className="font-grot text-2xl font-bold tracking-tight">Equipo</h2>
        <p className="mt-1 text-sm text-muted">Sesión iniciada como {user.display_name} ({user.role === 'admin' ? 'administrador' : 'miembro'}).</p>
      </div>
      {user.role === 'admin' && <Team me={user} />}
      <MyPassword />
    </div>
  )
}
