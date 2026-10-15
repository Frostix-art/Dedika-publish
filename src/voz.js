// Voz de Gema (ElevenLabs a traves del servidor: la clave nunca llega al navegador).
import { appFetch as fetch } from './mockService.js'

export async function vozEstado() {
  try {
    const r = await fetch('/api/voz/estado')
    const d = await r.json().catch(() => ({}))
    return r.ok && d.configurada === true
  } catch {
    return false
  }
}

// Reproduce el texto con la voz de Gema. Devuelve { stop } para poder callarla.
export async function hablar(texto, { onEnd } = {}) {
  const r = await fetch('/api/voz/tts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: texto }),
  })
  if (!r.ok) {
    const d = await r.json().catch(() => ({}))
    throw new Error(d.message || `Error de voz (HTTP ${r.status})`)
  }
  const url = URL.createObjectURL(await r.blob())
  const audio = new Audio(url)
  const limpiar = () => {
    URL.revokeObjectURL(url)
    onEnd?.()
  }
  audio.onended = limpiar
  audio.onerror = limpiar
  await audio.play()
  return {
    stop: () => {
      audio.pause()
      limpiar()
    },
  }
}

// Graba del microfono. Devuelve { stop(): Promise<Blob> }.
export async function grabar() {
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    throw new Error('Este navegador no permite grabar voz.')
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const rec = new MediaRecorder(stream)
  const trozos = []
  rec.ondataavailable = (e) => e.data.size && trozos.push(e.data)
  rec.start()
  return {
    stop: () =>
      new Promise((resolve) => {
        rec.onstop = () => {
          stream.getTracks().forEach((t) => t.stop())
          resolve(new Blob(trozos, { type: rec.mimeType || 'audio/webm' }))
        }
        rec.stop()
      }),
  }
}

export async function transcribir(blob) {
  const fd = new FormData()
  fd.append('audio', blob, 'voz.webm')
  const r = await fetch('/api/voz/stt', { method: 'POST', body: fd })
  const d = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(d.message || `Error al transcribir (HTTP ${r.status})`)
  return d.text || ''
}
