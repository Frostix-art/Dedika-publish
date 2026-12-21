import { useState } from 'react'
import { Check, CreditCard, Info, Lock, Minus, Plus, TriangleAlert, UserPlus, Users } from 'lucide-react'
import { agentesReal } from '../api.js'

// Cobro de Agentes (backend: app/agentes_pago.py): $199 MXN al mes por acceso total con hasta 3 agentes y +$100 MXN por cada agente extra.
// El código de descuento del 100% es el mismo de Organizaciones. Quien ya tenía agentes los conserva: solo debe activar el plan para usarlos.
const TARJETA = 'rounded-2xl border border-edge bg-white p-6 shadow-[0_10px_30px_-14px_rgba(23,21,63,0.16)]'
const BOTON = 'inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-brand px-6 text-sm font-semibold text-white transition hover:bg-brand-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50'
const BOTON_SUAVE = 'inline-flex h-10 items-center justify-center gap-2 rounded-xl border border-edge bg-white px-4 text-sm font-semibold text-navy transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50'
const CAMPO = 'mt-1.5 h-11 w-full rounded-xl border border-edge bg-white px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand'
const PASO = 'inline-flex h-9 w-9 items-center justify-center rounded-xl border border-edge bg-white text-navy transition hover:bg-canvas focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-40'
const pesos = (n) => `$${Number(n).toLocaleString('es-MX')}`

// Sin plan (o vencido): pantalla «Plan de compra» con el mismo diseño que Organizaciones.
export function CompraAgentes({ plan, precios, onActivado }) {
  const minimo = plan.minimo_extra || 0
  const [extra, setExtra] = useState(minimo)
  const [codigo, setCodigo] = useState('')
  const [conCodigo, setConCodigo] = useState(false)
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)
  const total = precios.base + extra * precios.extra
  const agentes = precios.agentes_base + extra
  const vencido = plan.estado === 'vencido'

  async function pagar() {
    setOcupado(true); setError(null)
    try {
      const j = await agentesReal.planComprar({ extra })
      if (j.url) { window.location.assign(j.url); return }
      setError('No recibí el enlace de pago. Intenta de nuevo.')
    } catch (e) { setError(e.message || 'No pude abrir el pago.') }
    setOcupado(false)
  }
  async function usarCodigo(e) {
    e.preventDefault()
    setOcupado(true); setError(null)
    try {
      const j = await agentesReal.planComprar({ extra, codigo })
      if (j.activado) { setCodigo(''); await onActivado(); return }
      setError('No pude activar el plan con ese código.')
    } catch (err) { setError(err.message || 'No pude usar el código.') }
    setOcupado(false)
  }

  return (
    <section className={`${TARJETA} mt-6 sm:p-8`} aria-label="Plan de compra de Agentes">
      <div className="flex items-center gap-4">
        <span className="inline-flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand"><Users size={30} aria-hidden="true" /></span>
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-navy">{vencido ? 'Renueva tu plan de Agentes' : 'Plan de compra'}</h2>
          <p className="mt-1 text-sm text-slate">Acceso total a Agentes: tus agentes publican, programan, mueven y analizan por ti.</p>
        </div>
      </div>
      {plan.usados > 0 && <p className="mt-4 rounded-xl bg-brand-soft px-4 py-3 text-sm text-navy">Ya tienes {plan.usados} {plan.usados === 1 ? 'agente' : 'agentes'} conectados: se conservan todos, con sus flujos y su actividad. Activa el plan para volver a usarlos.</p>}

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div>
          <div className="flex items-center gap-4 rounded-2xl border-2 border-brand bg-white p-4" aria-label="Plan Básico, incluido">
            <span className="inline-flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand"><Users size={26} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-lg font-semibold text-navy">Plan Básico</p>
              <p className="text-sm font-medium text-navy">Acceso total · hasta {precios.agentes_base} agentes</p>
              <p className="mt-1 text-sm text-slate">Todo lo que hace Agentes, sin límites de funciones.</p>
            </div>
            <div className="text-right">
              <p className="text-xl font-bold text-brand">{pesos(precios.base)} {precios.moneda}</p>
              <p className="text-xs text-slate">al mes</p>
            </div>
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand text-white"><Check size={18} aria-hidden="true" /></span>
          </div>

          <div className={`mt-3 flex flex-wrap items-center gap-4 rounded-2xl border p-4 transition ${extra > 0 ? 'border-2 border-brand bg-white' : 'border-edge bg-white'}`}>
            <span className="inline-flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand"><UserPlus size={26} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-lg font-semibold text-navy">Agentes extra</p>
              <p className="text-sm font-medium text-navy">1 agente +</p>
              <p className="mt-1 text-sm text-slate">Para cuando tu equipo de agentes crece.</p>
            </div>
            <div className="text-right">
              <p className="text-xl font-bold text-navy">{pesos(precios.extra)} {precios.moneda}</p>
              <p className="text-xs text-slate">por cada agente extra</p>
            </div>
            <div className="flex w-full items-center justify-end gap-3 sm:w-auto">
              <button type="button" onClick={() => setExtra(extra - 1)} disabled={extra <= minimo || ocupado} aria-label="Quitar un agente extra" className={PASO}><Minus size={16} aria-hidden="true" /></button>
              <span className="min-w-[2.5rem] text-center text-lg font-semibold text-navy" aria-live="polite">{extra}</span>
              <button type="button" onClick={() => setExtra(extra + 1)} disabled={extra >= precios.max_extra || ocupado} aria-label="Agregar un agente extra" className={PASO}><Plus size={16} aria-hidden="true" /></button>
            </div>
          </div>
          {minimo > 0 && <p className="mt-2 text-xs text-slate">Ya tienes {plan.usados} agentes, por eso no puedes elegir menos de {minimo} extra.</p>}
        </div>

        <aside className="rounded-2xl border border-edge bg-canvas/60 p-5" aria-label="Resumen de tu compra">
          <h3 className="text-lg font-semibold text-navy">Resumen de tu compra</h3>
          <dl className="mt-4 space-y-3 text-sm text-navy">
            <div className="flex items-baseline justify-between gap-3"><dt>Plan Básico (hasta {precios.agentes_base} agentes)</dt><dd className="shrink-0 font-semibold">{pesos(precios.base)} {precios.moneda} / mes</dd></div>
            {extra > 0 && <div className="flex items-baseline justify-between gap-3"><dt>Agentes extra ({extra} × {pesos(precios.extra)})</dt><dd className="shrink-0 font-semibold">{pesos(extra * precios.extra)} {precios.moneda} / mes</dd></div>}
          </dl>
          <div className="mt-4 flex items-baseline justify-between gap-3 border-t border-edge pt-4">
            <p className="text-lg font-semibold text-navy">Total mensual</p>
            <p className="text-2xl font-bold text-brand" aria-live="polite">{pesos(total)} {precios.moneda}</p>
          </div>
          <p className="mt-1 text-xs text-slate">Hasta {agentes} agentes en total.</p>
          {error && <p role="alert" className="mt-3 flex items-start gap-2 text-sm text-rec"><TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{error}</p>}
          <button type="button" onClick={pagar} disabled={ocupado || !precios.stripe} className={`${BOTON} mt-4 w-full`}><CreditCard size={18} aria-hidden="true" />{ocupado ? 'Un momento…' : 'Proceder al pago'}</button>
          <p className="mt-3 flex items-center justify-center gap-1.5 text-xs text-slate"><Lock size={14} aria-hidden="true" />Pago seguro y encriptado</p>
          {!precios.stripe && <p className="mt-2 text-center text-xs text-slate">El pago con tarjeta todavía no está disponible. Si tienes un código, úsalo aquí abajo.</p>}
          <div className="mt-4 text-center">
            {!conCodigo && <button type="button" onClick={() => setConCodigo(true)} className="text-sm font-semibold text-brand underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">Tengo un código</button>}
          </div>
          {conCodigo && (
            <form onSubmit={usarCodigo} className="mt-2">
              <label htmlFor="agentes-codigo" className="text-xs font-medium text-slate">Código de descuento</label>
              <input id="agentes-codigo" value={codigo} onChange={(e) => setCodigo(e.target.value)} maxLength={100} autoComplete="off" autoCapitalize="characters" spellCheck="false" className={CAMPO} />
              <button type="submit" disabled={ocupado || !codigo.trim()} className={`${BOTON_SUAVE} mt-2 w-full`}>Usar código</button>
            </form>
          )}
        </aside>
      </div>

      <p className="mt-6 flex items-start gap-3 rounded-2xl bg-brand-soft px-5 py-4 text-sm text-navy"><Info size={20} className="mt-0.5 shrink-0 text-brand" aria-hidden="true" />Tu plan se renovará automáticamente cada mes. Puedes cancelar cuando quieras desde Configuración.</p>
    </section>
  )
}

// Con plan activo: cuántos agentes usa, cuánto paga, cambiar agentes extra y administrar el pago.
export function PanelPlanAgentes({ plan, precios, onCambio }) {
  const [extra, setExtra] = useState(plan.extra)
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState(null)
  const total = precios.base + extra * precios.extra
  const cambiado = extra !== plan.extra

  async function guardar() {
    setOcupado(true); setError(null)
    try { await agentesReal.planCambiar(extra); await onCambio() } catch (e) { setError(e.message || 'No pude cambiar el plan.') }
    setOcupado(false)
  }
  async function administrar() {
    setOcupado(true); setError(null)
    try {
      const j = await agentesReal.planPortal()
      if (j.url) { window.location.assign(j.url); return }
      setError('No recibí el enlace del portal. Intenta de nuevo.')
    } catch (e) { setError(e.message || 'No pude abrir el portal.') }
    setOcupado(false)
  }

  return (
    <section className={`${TARJETA} mt-6`} aria-label="Tu plan de Agentes">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-navy">Tu plan de Agentes</h2>
          <p className="mt-1 text-sm text-slate">
            {plan.usados} de {plan.capacidad} agentes en uso · {plan.origen === 'codigo' ? 'activado con código' : `${pesos(plan.precio_mensual)} ${precios.moneda} al mes`}
            {plan.cancela_en && ` · cancelado: activo hasta el ${plan.cancela_en.split('-').reverse().join('/')}`}
          </p>
        </div>
        {plan.administrable && <button type="button" onClick={administrar} disabled={ocupado} className={BOTON_SUAVE}><CreditCard size={16} aria-hidden="true" />Administrar pago</button>}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => setExtra(extra - 1)} disabled={extra <= plan.minimo_extra || ocupado} aria-label="Quitar un agente extra" className={PASO}><Minus size={16} aria-hidden="true" /></button>
        <p className="min-w-[9rem] text-center text-sm font-semibold text-navy" aria-live="polite">Hasta {precios.agentes_base + extra} agentes</p>
        <button type="button" onClick={() => setExtra(extra + 1)} disabled={extra >= precios.max_extra || ocupado} aria-label="Agregar un agente extra" className={PASO}><Plus size={16} aria-hidden="true" /></button>
        {plan.origen !== 'codigo' && <span className="text-sm text-navy">Total: <strong>{pesos(total)} {precios.moneda} al mes</strong></span>}
        {cambiado && <button type="button" onClick={guardar} disabled={ocupado} className={BOTON_SUAVE}>{ocupado ? 'Guardando…' : 'Guardar cambio'}</button>}
      </div>
      {error && <p role="alert" className="mt-3 flex items-start gap-2 text-sm text-rec"><TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />{error}</p>}
    </section>
  )
}
