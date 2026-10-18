// Voz (ElevenLabs a través del servidor: la clave nunca llega al navegador).

async function errorDe(r, defecto) {
  const d = await r.json().catch(() => ({}))
  return new Error(d.error || defecto)
}

// Reproduce el texto con voz. Devuelve { stop } para poder callarla.
export async function hablar(texto, { onEnd } = {}) {
  const r = await fetch('/api/voz/tts', {
    method: 'POST', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ texto }),
  })
  if (!r.ok) throw await errorDe(r, `Error de voz (${r.status})`)
  const url = URL.createObjectURL(await r.blob())
  const audio = new Audio(url)
  const limpiar = () => { URL.revokeObjectURL(url); onEnd?.() }
  audio.onended = limpiar
  audio.onerror = limpiar
  await audio.play()
  return { stop: () => { audio.pause(); limpiar() } }
}

// Graba del micrófono. Devuelve { stop(): Promise<Blob> }.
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
    stop: () => new Promise((resolve) => {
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
  const r = await fetch('/api/voz/stt', { method: 'POST', credentials: 'same-origin', body: fd })
  if (!r.ok) throw await errorDe(r, `Error al transcribir (${r.status})`)
  return (await r.json()).texto || ''
}
