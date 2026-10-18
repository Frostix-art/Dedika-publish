import { appFetch as fetch } from './mockService.js'

const BASE = ''

export async function getAccounts() {
  const r = await fetch(`${BASE}/api/accounts`)
  if (!r.ok) throw new Error('No se pudo contactar al servidor local.')
  return r.json()
}

export async function getTokensStatus() {
  const r = await fetch(`${BASE}/api/tokens/status`)
  if (!r.ok) throw new Error('No se pudo contactar al servidor local.')
  return r.json()
}

export async function getPublications() {
  const r = await fetch(`${BASE}/api/publications`)
  if (!r.ok) throw new Error('No se pudo contactar al servidor local.')
  return r.json()
}

export async function getCollabNotifications() {
  const r = await fetch(`${BASE}/api/notifications/collab`)
  if (!r.ok) throw new Error('No se pudo leer las notificaciones.')
  return r.json()
}

export async function markCollabAccepted(id) {
  const r = await fetch(`${BASE}/api/publications/${id}/collab-accepted`, { method: 'POST' })
  if (!r.ok) throw new Error('No se pudo marcar como aceptada.')
  return r.json()
}

export async function undoCollabAccepted(id) {
  const r = await fetch(`${BASE}/api/publications/${id}/collab-undo`, { method: 'POST' })
  if (!r.ok) throw new Error('No se pudo deshacer.')
  return r.json()
}

export function thumbUrl(path) {
  return path ? `${BASE}/media/thumbnails/${path}` : null
}

export async function getLibrary(pageIndex) {
  const q = pageIndex !== undefined && pageIndex !== null ? `?page_index=${pageIndex}` : ''
  const r = await fetch(`${BASE}/api/library${q}`)
  if (!r.ok) throw new Error('No se pudo contactar al servidor local.')
  return r.json()
}

export async function scheduleLibraryItem(id, payload) {
  const r = await fetch(`${BASE}/api/library/${id}/schedule`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function deleteLibraryItem(id) {
  const r = await fetch(`${BASE}/api/library/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('No se pudo quitar el archivo de la biblioteca.')
  return r.json()
}

export async function chatAssistant(message) {
  const r = await fetch(`${BASE}/api/assistant/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function getAssistantHistory() {
  const r = await fetch(`${BASE}/api/assistant/history`)
  if (!r.ok) throw new Error('No se pudo cargar el historial del Asistente.')
  return r.json()
}

export async function clearAssistantHistory() {
  const r = await fetch(`${BASE}/api/assistant/clear-history`, { method: 'POST' })
  if (!r.ok) throw new Error('No se pudo borrar el historial.')
  return r.json()
}

export async function applyPlan(plan) {
  const r = await fetch(`${BASE}/api/library/apply-plan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function applyMarkPublished(mediaIds) {
  const r = await fetch(`${BASE}/api/library/apply-mark-published`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ media_ids: mediaIds }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function getAnalytics() {
  const r = await fetch(`${BASE}/api/analytics`)
  if (!r.ok) throw new Error('No se pudo contactar al servidor local.')
  return r.json()
}

export async function refreshAnalytics(force = false) {
  const r = await fetch(`${BASE}/api/analytics/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

// Semáforo de cada página: { pages: [{ name, page_id, days, level, label,
// last_date, covered_days, pending_stock, days_needed }], today }
export async function getPagesHealth() {
  const r = await fetch(`${BASE}/api/pages/health`)
  if (!r.ok) throw new Error('No se pudo leer el semáforo.')
  return r.json()
}

export function publish(formData, onProgress) {
  return new Promise((resolve, reject) => {
    let progress = 0
    const interval = setInterval(() => {
      progress += 25
      if (onProgress) onProgress(Math.min(progress, 100))
      if (progress >= 100) {
        clearInterval(interval)
        try {
          const res = { ok: true, message: 'Publicación enviada exitosamente a Facebook.', post_id: `pub_${Date.now()}` }
          resolve(res)
        } catch (err) {
          reject(err)
        }
      }
    }, 200)
  })
}


// Comparador de páginas: seguidores, crecimiento, alcance y audiencia.
// getCompare devuelve { days, last_updated, pages: [{ page_id, page_name,
// followers, series, totals, audience, best_times, notes, ... }] }.
export async function getCompare(pageIds, days = 28) {
  const q = new URLSearchParams({ days: String(days) })
  if (pageIds && pageIds.length) q.set('pages', pageIds.join(','))
  const r = await fetch(`${BASE}/api/compare?${q}`)
  if (!r.ok) throw new Error('No se pudo leer el comparador.')
  return r.json()
}

// Pide datos frescos a Facebook (solo las páginas indicadas; vacío = todas).
export async function refreshCompare(pageIds) {
  const r = await fetch(`${BASE}/api/compare/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ page_ids: pageIds || [] }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}


export async function getEvaluation() {
  const r = await fetch(`${BASE}/api/evaluation`)
  if (!r.ok) throw new Error('No se pudo leer la evaluación.')
  return r.json()
}

export async function getTracking() {
  const r = await fetch(`${BASE}/api/tracking`)
  if (!r.ok) throw new Error('No se pudo leer el seguimiento.')
  return r.json()
}

// ---- TikTok (borradores a la bandeja de la cuenta) ----
export async function getTiktokStatus() {
  const r = await fetch(`${BASE}/api/tiktok/status`)
  if (!r.ok) throw new Error('No se pudo leer el estado de TikTok.')
  return r.json()
}

export async function getTiktokLibrary() {
  const r = await fetch(`${BASE}/api/tiktok/library`)
  if (!r.ok) throw new Error('No se pudo leer la biblioteca de videos.')
  return r.json()
}

export async function getTiktokHistory() {
  const r = await fetch(`${BASE}/api/tiktok/history`)
  if (!r.ok) throw new Error('No se pudo leer el historial.')
  return r.json()
}

export async function deleteTiktokHistory(id) {
  const r = await fetch(`${BASE}/api/tiktok/history/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('No se pudo borrar del historial.')
  return r.json()
}

export async function removeTiktokAccount(openId) {
  const r = await fetch(`${BASE}/api/tiktok/accounts/${encodeURIComponent(openId)}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('No se pudo quitar la cuenta.')
  return r.json()
}

export async function startTiktokLogin() {
  const r = await fetch(`${BASE}/api/tiktok/login`)
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.url) throw new Error(resp?.error || 'No se pudo iniciar la conexion con TikTok.')
  return resp.url
}

// Publica el video directo en TikTok (la ruta conserva el nombre antiguo "upload-draft").
// Si viene folderFile, el video sale de la carpeta de pendientes; si no, de la biblioteca.
export async function uploadTiktokDraft(openId, libraryId, caption = '', folderFile = '', post = null) {
  const r = await fetch(`${BASE}/api/tiktok/upload-draft`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      ...(folderFile ? { open_id: openId, folder_file: folderFile, caption } : { open_id: openId, library_id: libraryId, caption }),
      ...(post ? { post } : {}),
    }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.job_id) throw new Error(resp?.error || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function getTiktokJob(jobId) {
  const r = await fetch(`${BASE}/api/tiktok/jobs/${jobId}`)
  if (!r.ok) throw new Error('No se pudo leer el avance del envio.')
  return r.json()
}

export async function getTiktokPending(openId = '') {
  const q = openId ? `?open_id=${encodeURIComponent(openId)}` : ''
  const r = await fetch(`${BASE}/api/tiktok/pending${q}`)
  if (!r.ok) throw new Error('No se pudo leer la carpeta de pendientes.')
  return r.json()
}

// Lo que TikTok permite publicar a esa cuenta (nombre, visibilidades, interacciones, duración máxima).
export async function getTiktokCreatorInfo(openId) {
  const r = await fetch(`${BASE}/api/tiktok/creator-info?open_id=${encodeURIComponent(openId)}`)
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.error || `No se pudo consultar la cuenta (HTTP ${r.status})`)
  return resp
}

export function tiktokPendingUrl(fileName, openId = '') {
  const q = openId ? `?open_id=${encodeURIComponent(openId)}` : ''
  return `${BASE}/api/tiktok/pending-media/${encodeURIComponent(fileName)}${q}`
}

export async function getTiktokAnalytics(days = 30) {
  const r = await fetch(`${BASE}/api/tiktok/analytics?days=${days}`)
  if (!r.ok) throw new Error('No se pudo leer el análisis de TikTok.')
  return r.json()
}

export async function refreshTiktokAnalytics() {
  const r = await fetch(`${BASE}/api/tiktok/analytics/refresh`, { method: 'POST' })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.error || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export function tiktokMediaUrl(libraryId) {
  return `${BASE}/api/tiktok/media/${libraryId}`
}

// ---- TikTok · borradores (bandeja de la cuenta) ----
export async function loginTiktokChrome() {
  const r = await fetch(`${BASE}/api/tiktok/login-chrome`, { method: 'POST' })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || 'No se pudo abrir el inicio de sesion de TikTok.')
  // En la nube el servidor no puede abrir Chrome: devuelve la URL y se abre aqui, en tu navegador.
  if (resp?.url) window.open(resp.url, '_blank', 'noopener')
  return resp
}

export async function sendTiktokInbox(openId, folderFile) {
  const r = await fetch(`${BASE}/api/tiktok/inbox/send`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ open_id: openId, folder_file: folderFile }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.job_id) throw new Error(resp?.error || 'No se pudo enviar el borrador.')
  return resp
}

export async function pickTiktokFolder() {
  const r = await fetch(`${BASE}/api/tiktok/pick-folder`, { method: 'POST' })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || 'No se pudo abrir el selector de carpetas.')
  return resp.path || ''
}

export async function setTiktokFolder(openId, path) {
  const r = await fetch(`${BASE}/api/tiktok/folders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ open_id: openId, path }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || 'No se pudo guardar la carpeta.')
  return resp
}
// ---- TikTok · comparador y análisis de Claude ----
export async function getTiktokCompare(days = 28) {
  const r = await fetch(`${BASE}/api/tiktok/compare?days=${days}`)
  if (!r.ok) throw new Error('No se pudo leer el comparador de TikTok.')
  return r.json()
}

export async function getTiktokEvaluation() {
  const r = await fetch(`${BASE}/api/tiktok/evaluation`)
  if (!r.ok) throw new Error('No se pudo leer el análisis de TikTok.')
  return r.json()
}

export async function getOverdueStories() {
  const r = await fetch(`${BASE}/api/stories/overdue`)
  if (!r.ok) throw new Error('No se pudo revisar las historias vencidas.')
  return r.json()
}

export async function publishOverdueStories() {
  const r = await fetch(`${BASE}/api/stories/overdue/publish`, { method: 'POST' })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}

export async function discardOverdueStories() {
  const r = await fetch(`${BASE}/api/stories/overdue/discard`, { method: 'POST' })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || `Error inesperado (HTTP ${r.status})`)
  return resp
}


// ---- YouTube (subida de videos por canal + Gema) ----
async function ytJson(path, opts, fallback) {
  const r = await fetch(`${BASE}${path}`, opts)
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || resp?.message || fallback)
  return resp
}
const ytPost = (path, body, fallback) =>
  ytJson(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }, fallback)

export const getYoutubeStatus = () => ytJson('/api/youtube/status', undefined, 'No se pudo leer el estado de YouTube.')
export const getYoutubeHistory = () => ytJson('/api/youtube/history', undefined, 'No se pudo leer el historial de YouTube.')
export const deleteYoutubeHistory = (id) => ytJson(`/api/youtube/history/${id}`, { method: 'DELETE' }, 'No se pudo borrar del historial.')
export const removeYoutubeChannel = (id) => ytJson(`/api/youtube/channels/${encodeURIComponent(id)}`, { method: 'DELETE' }, 'No se pudo quitar el canal.')
export const getYoutubePending = (channelId) => ytJson(`/api/youtube/pending?channel_id=${encodeURIComponent(channelId)}`, undefined, 'No se pudo leer la carpeta.')
export const setYoutubeFolder = (channelId, path) => ytPost('/api/youtube/folders', { channel_id: channelId, path }, 'No se pudo guardar la carpeta.')
export const pickYoutubeFolder = () => ytPost('/api/youtube/pick-folder', {}, 'No se pudo abrir el selector de carpetas.')
export const loginYoutubeChrome = async () => {
  const resp = await ytPost('/api/youtube/login-chrome', {}, 'No se pudo abrir el inicio de sesion de Google.')
  // En la nube el servidor no puede abrir Chrome: devuelve la URL y se abre aqui, en tu navegador.
  if (resp?.url) window.open(resp.url, '_blank', 'noopener')
  return resp
}
export const getYoutubeLoginUrl = async () => (await ytJson('/api/youtube/login', undefined, 'No se pudo iniciar la conexion con YouTube.')).url
// ---- TikTok manual: videos pendientes por pagina y marcarlos como publicados ----
export const getTiktokManual = () => ytJson('/api/tiktok/manual', undefined, 'No se pudieron leer los videos pendientes de TikTok.')
export const marcarTiktokManual = (clave, vid, estado) => ytPost('/api/tiktok/manual/marcar', { clave, vid, estado }, 'No se pudo marcar el video.')
export const syncTiktokManual = () => ytPost('/api/tiktok/manual/sync', {}, 'No se pudieron releer las carpetas.')
// Boton "Escanear" de la Biblioteca: lee Drive ahora sin esperar el ciclo de 5 minutos.
export const syncLibraryDrive = () => ytPost('/api/library/sync-drive', {}, 'No se pudo leer Drive.')
export const uploadYoutube = (item) =>
  ytPost('/api/youtube/upload', {
    channel_id: item.channel_id, folder_file: item.file_name, title: item.title,
    description: item.description, privacy: item.privacy, tags: item.tags,
  }, 'No se pudo iniciar la subida.')
export const getYoutubeJob = (jobId) => ytJson(`/api/youtube/jobs/${jobId}`, undefined, 'No se pudo leer el avance de la subida.')
export const getYoutubeChatHistory = () => ytJson('/api/youtube/assistant/history', undefined, 'No se pudo leer el chat.')
export const clearYoutubeChat = () => ytPost('/api/youtube/assistant/clear', {}, 'No se pudo borrar el chat.')
export const getYoutubeAnalytics = (days = 30) => ytJson(`/api/youtube/analytics?days=${days}`, undefined, 'No se pudieron leer las estadísticas de YouTube.')
export const refreshYoutubeAnalytics = () => ytPost('/api/youtube/analytics/refresh', {}, 'No se pudieron actualizar las estadísticas de YouTube.')
export const chatYoutubeGema = (message) => ytPost('/api/youtube/assistant/chat', { message }, 'Gema no pudo responder.')

export async function getRegistroVideos() {
  const r = await fetch(`${BASE}/api/registro/videos`)
  if (!r.ok) throw new Error('No se pudo leer el registro de videos.')
  return r.json()
}


// ---- Super Gema (global: Facebook + YouTube, TikTok manual) ----
export const getSuperHistory = () => ytJson('/api/super/history', undefined, 'No se pudo leer el chat de Super Gema.')
export const clearSuperChat = () => ytPost('/api/super/clear', {}, 'No se pudo borrar el chat.')
export const chatSuperGema = (message) => ytPost('/api/super/chat', { message }, 'Super Gema no pudo responder.')
export const applySuperPlan = (planId) => ytPost('/api/super/apply', { plan_id: planId }, 'No se pudo ejecutar el plan.')
export const applySuperCancel = (cancelId) => ytPost('/api/super/cancel-apply', { cancel_id: cancelId }, 'No se pudo cancelar.')
export const getSuperJob = (jobId) => ytJson(`/api/super/jobs/${jobId}`, undefined, 'No se pudo leer el avance del plan.')
export const superTiktokDone = (clave, archivo) => ytPost('/api/super/tiktok-done', { clave, archivo }, 'No se pudo anotar el video en TikTok.')

// ---- Estadísticas globales (Facebook + YouTube + TikTok) ----
export async function getGlobalOverview(days = 30) {
  const r = await fetch(`${BASE}/api/global/overview?days=${days}`)
  if (!r.ok) throw new Error('No se pudieron leer las estadísticas globales.')
  return r.json()
}
export async function getGlobalEvaluation() {
  const r = await fetch(`${BASE}/api/global/evaluation`)
  if (!r.ok) throw new Error('No se pudo leer el análisis global.')
  return r.json()
}
// Pide datos frescos a las tres redes a la vez. Si una falla, las otras siguen: devuelve qué pasó con cada una.
export async function refreshAllNetworks() {
  const jobs = {
    Facebook: () => refreshCompare([]).then(() => refreshAnalytics(false)),
    YouTube: () => refreshYoutubeAnalytics(),
    TikTok: () => refreshTiktokAnalytics(),
  }
  const names = Object.keys(jobs)
  const res = await Promise.allSettled(names.map((n) => jobs[n]()))
  return names.map((n, i) => ({ red: n, ok: res[i].status === 'fulfilled', error: res[i].status === 'rejected' ? res[i].reason?.message : null }))
}

// ---- Publicar y Calendario globales ----
export const getSuperLibrary = () => ytJson('/api/super/library', undefined, 'No se pudo leer la biblioteca de videos.')
export const buildSuperPlan = (items) => ytPost('/api/super/plan', { items }, 'No se pudo armar el plan.')
export const getGlobalCalendar = () => ytJson('/api/global/calendar', undefined, 'No se pudo leer el calendario global.')
export const cancelSuperYoutube = (id) => ytPost('/api/super/yt-queue/cancel', { id }, 'No se pudo cancelar la subida.')

// ---- Páginas: Facebook (principal) + su YouTube y su TikTok enlazados
export async function getPaginas() {
  const r = await fetch(`${BASE}/api/paginas`)
  if (!r.ok) throw new Error('No se pudieron leer las páginas.')
  return r.json()
}
export async function enlazarPagina(clave, red, id) {
  const r = await fetch(`${BASE}/api/paginas/enlace`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave, red, id: id || null }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || 'No se pudo guardar el enlace.')
  return resp
}
// Devuelve la dirección de inicio de sesión de YouTube/TikTok; al volver, la cuenta queda enlazada a esa página.
export async function loginRedParaPagina(red, clave) {
  const r = await fetch(`${BASE}/api/${red}/login?page=${encodeURIComponent(clave)}`)
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.url) throw new Error(resp?.error || 'No se pudo iniciar la conexión.')
  return resp.url
}
// Drive propio por pagina (OAuth): se autoriza una vez con la cuenta de Google de esa pagina.
export async function driveAutorizarUrl(clave) {
  const r = await ytJson(`/api/drive/oauth/start?clave=${encodeURIComponent(clave)}`, undefined, 'No se pudo iniciar la conexion con Drive.')
  if (!r?.url) throw new Error(r?.message || 'No se pudo iniciar la conexion con Drive.')
  return r.url
}
export const driveProbar = (clave) => ytPost('/api/drive/probar', { clave }, 'No se pudo comprobar el Drive.')
export const driveDesconectar = (clave) => ytPost('/api/drive/desconectar', { clave }, 'No se pudo desconectar el Drive.')
export const driveSubirTerminar = (clave) => ytPost('/api/drive/subir/terminar', { clave }, 'No se pudo avisar que termino la subida.')

// Sube un video DIRECTO a Google Drive de la pagina (subida reanudable por pedazos; no pasa por el servidor).
// onProgreso(bytesSubidos). Si se pasa `senal` (AbortController.signal) se puede cancelar.
const PEDAZO = 16 * 1024 * 1024 // multiplo de 256 KB, como pide Google
function putPedazo(url, blob, cabeceras, onBytes, senal) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    Object.entries(cabeceras).forEach(([k, v]) => xhr.setRequestHeader(k, v))
    xhr.upload.onprogress = (e) => onBytes && onBytes(e.loaded)
    xhr.onload = () => resolve({ status: xhr.status, rango: xhr.getResponseHeader('Range'), texto: xhr.responseText })
    xhr.onerror = () => reject(new Error('Se corto la conexion.'))
    xhr.ontimeout = () => reject(new Error('La subida tardo demasiado.'))
    xhr.onabort = () => reject(new Error('Subida cancelada.'))
    if (senal) senal.addEventListener('abort', () => xhr.abort(), { once: true })
    xhr.send(blob)
  })
}
const espera = (ms) => new Promise((r) => setTimeout(r, ms))
export async function subirVideoDrive(clave, file, destino, onProgreso, senal) {
  const ini = await ytPost('/api/drive/subir/iniciar', { clave, destino, nombre: file.name, tipo: file.type || 'video/mp4', tamano: file.size }, 'No se pudo iniciar la subida.')
  if (!ini?.ok || !ini.url) throw new Error(ini?.message || 'No se pudo iniciar la subida.')
  const total = file.size
  let inicio = 0
  let fallos = 0
  while (inicio < total) {
    if (senal?.aborted) throw new Error('Subida cancelada.')
    const fin = Math.min(inicio + PEDAZO, total)
    try {
      const r = await putPedazo(ini.url, file.slice(inicio, fin),
        { 'Content-Range': `bytes ${inicio}-${fin - 1}/${total}` }, (n) => onProgreso && onProgreso(inicio + n), senal)
      if (r.status === 200 || r.status === 201) { onProgreso && onProgreso(total); break }
      if (r.status === 308) {
        const m = /bytes=0-(\d+)/.exec(r.rango || '')
        inicio = m ? Number(m[1]) + 1 : fin
        fallos = 0
        onProgreso && onProgreso(inicio)
        continue
      }
      if (r.status === 404 || r.status === 410) throw new Error('La subida caduco. Vuelve a intentarla.')
      throw new Error(`Google respondio ${r.status}.`)
    } catch (e) {
      if (senal?.aborted || /caduco|cancelada/.test(e.message) || ++fallos > 4) throw e
      await espera(1500 * fallos)
      // Pregunta a Google hasta donde llego realmente y sigue desde ahi.
      try {
        const q = await putPedazo(ini.url, new Blob([]), { 'Content-Range': `bytes */${total}` }, null, senal)
        if (q.status === 200 || q.status === 201) { onProgreso && onProgreso(total); break }
        const m = /bytes=0-(\d+)/.exec(q.rango || '')
        if (q.status === 308) inicio = m ? Number(m[1]) + 1 : 0
      } catch { /* se reintenta el mismo pedazo */ }
    }
  }
  await driveSubirTerminar(clave).catch(() => {})
  return ini.nombre
}
// TikTok por API key (BulkPublish): conecta o REEMPLAZA la cuenta de esa página con una API key nueva.
export async function conectarTikTokApi(clave, apiKey, reemplazar) {
  const r = await fetch(`${BASE}/api/tiktok-bp/cuentas`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clave, api_key: apiKey, reemplazar: !!reemplazar }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.error || 'No se pudo conectar la cuenta de TikTok.')
  return resp
}
// Borra las credenciales de TikTok de una pagina (tokens del sistema anterior o API key). id: open_id o "bp:N".
export async function borrarCredencialesTikTok(clave, id) {
  const r = await fetch(`${BASE}/api/paginas/tiktok/borrar-credenciales`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave, id }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.message || 'No se pudieron borrar las credenciales.')
  return resp
}
// Enlaza (clave) o desenlaza (clave vacía) una cuenta de TikTok por API key ya guardada.
export async function enlazarTikTokApi(cuentaId, clave) {
  const r = await fetch(`${BASE}/api/tiktok-bp/cuentas/${cuentaId}/enlazar`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clave: clave || '' }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok || !resp?.ok) throw new Error(resp?.error || 'No se pudo guardar el enlace.')
  return resp
}

// =========================================================================
// NUEVA GEMA & CENTRO DE SALUD (Plan 14/10/2026 - Fases 0, 1, 3, 4, 6)
// =========================================================================

// Fase 0 & 6: Centro de Salud y Modo Simulación (DRY_RUN)
export async function getSalud() {
  const r = await fetch(`${BASE}/api/salud`)
  if (!r.ok) throw new Error('No se pudo leer el estado de salud del sistema.')
  return r.json()
}

export async function toggleDryRun() {
  const r = await fetch(`${BASE}/api/salud/toggle-dry-run`, { method: 'POST' })
  if (!r.ok) throw new Error('No se pudo alternar el modo simulación.')
  return r.json()
}

export async function runCoherenceCheck() {
  const r = await fetch(`${BASE}/api/salud/run-coherence-check`, { method: 'POST' })
  if (!r.ok) throw new Error('Error al ejecutar la verificación de coherencia.')
  return r.json()
}

// Fase 3 & 4: Nueva Gema estilo Gemini (conversaciones con títulos e historial)
export async function getGemaConversations() {
  const r = await fetch(`${BASE}/api/gema/conversations`)
  if (!r.ok) throw new Error('No se pudieron leer las conversaciones de Gema.')
  return r.json()
}

export async function createGemaConversation(title = 'Nueva conversación') {
  const r = await fetch(`${BASE}/api/gema/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
  if (!r.ok) throw new Error('No se pudo crear la conversación.')
  return r.json()
}

export async function getGemaConversation(id) {
  const r = await fetch(`${BASE}/api/gema/conversations/${encodeURIComponent(id)}`)
  if (!r.ok) throw new Error('No se pudo cargar la conversación.')
  return r.json()
}

export async function renameGemaConversation(id, title) {
  const r = await fetch(`${BASE}/api/gema/conversations/${encodeURIComponent(id)}/rename`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
  if (!r.ok) throw new Error('No se pudo renombrar la conversación.')
  return r.json()
}

export async function deleteGemaConversation(id) {
  const r = await fetch(`${BASE}/api/gema/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('No se pudo borrar la conversación.')
  return r.json()
}

export async function sendGemaMessage(conversationId, message) {
  const r = await fetch(`${BASE}/api/gema/conversations/${encodeURIComponent(conversationId)}/message`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || 'Gema no pudo responder en este momento.')
  return resp
}

// Fase 3.4: Memoria permanente (notas y reglas aprendidas por Gema)
export async function getGemaNotes() {
  const r = await fetch(`${BASE}/api/gema/notes`)
  if (!r.ok) throw new Error('No se pudieron leer las notas de Gema.')
  return r.json()
}

export async function createGemaNote(text) {
  const r = await fetch(`${BASE}/api/gema/notes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
  if (!r.ok) throw new Error('No se pudo guardar la nota permanente.')
  return r.json()
}

export async function deleteGemaNote(id) {
  const r = await fetch(`${BASE}/api/gema/notes/${encodeURIComponent(id)}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('No se pudo eliminar la nota.')
  return r.json()
}

// Fase 1: Trabajos en segundo plano (Jobs y Job Steps persistentes)
export async function getJobs() {
  const r = await fetch(`${BASE}/api/jobs`)
  if (!r.ok) throw new Error('No se pudieron leer los trabajos en segundo plano.')
  return r.json()
}

export async function getJob(id) {
  const r = await fetch(`${BASE}/api/jobs/${encodeURIComponent(id)}`)
  if (!r.ok) throw new Error('No se pudo leer el estado del trabajo.')
  return r.json()
}

export async function retryJobStep(jobId, stepId) {
  const r = await fetch(`${BASE}/api/jobs/${encodeURIComponent(jobId)}/retry-step`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ step_id: stepId }),
  })
  if (!r.ok) throw new Error('No se pudo reintentar el paso.')
  return r.json()
}

export async function applyGemaPlan(plan) {
  const r = await fetch(`${BASE}/api/gema/apply-plan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || resp?.message || 'No se pudo iniciar la ejecución del plan.')
  return resp
}

export async function applyGemaMark(markId) {
  const r = await fetch(`${BASE}/api/gema/apply-mark`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mark_id: markId }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || resp?.message || 'No se pudo aplicar la marca.')
  return resp
}

export async function applyGemaCancel(cancelId) {
  const r = await fetch(`${BASE}/api/gema/apply-cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cancel_id: cancelId }),
  })
  const resp = await r.json().catch(() => null)
  if (!r.ok) throw new Error(resp?.error || resp?.message || 'No se pudo aplicar la cancelación.')
  return resp
}

