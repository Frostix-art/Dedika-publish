// Subida directa del navegador a Google Drive (sesión reanudable). El archivo NO pasa por nuestro servidor:
// el servidor solo abre la sesión en la cuenta del grupo y aquí se manda el archivo en pedazos.
const PEDAZO = 16 * 1024 * 1024 // múltiplo de 256 KB, como exige Google

export function subirAGoogle(url, archivo, { onProgreso, senal } = {}) {
  return new Promise((resolve, reject) => {
    const total = archivo.size
    let inicio = 0
    let xhr = null
    let cancelado = false

    const cancelar = () => { cancelado = true; if (xhr) xhr.abort() }
    if (senal) {
      if (senal.aborted) return reject(new DOMException('Cancelado', 'AbortError'))
      senal.addEventListener('abort', cancelar, { once: true })
    }
    const fallar = (mensaje) => reject(new Error(mensaje))

    function enviar() {
      if (cancelado) return reject(new DOMException('Cancelado', 'AbortError'))
      const fin = Math.min(inicio + PEDAZO, total)
      xhr = new XMLHttpRequest()
      xhr.open('PUT', url)
      xhr.setRequestHeader('Content-Range', `bytes ${inicio}-${fin - 1}/${total}`)
      xhr.upload.onprogress = (e) => { if (onProgreso) onProgreso(Math.min(inicio + e.loaded, total) / total) }
      xhr.onload = () => {
        if (xhr.status === 200 || xhr.status === 201) {
          if (onProgreso) onProgreso(1)
          let datos = {}
          try { datos = JSON.parse(xhr.responseText || '{}') } catch { /* sin cuerpo */ }
          resolve(datos)
        } else if (xhr.status === 308) { // pedazo recibido, falta el resto
          inicio = fin
          enviar()
        } else if (xhr.status === 403 || xhr.status === 507) {
          fallar('La cuenta de Drive no tiene espacio. Libera espacio en Almacenamiento.')
        } else if (xhr.status === 404 || xhr.status === 410) {
          fallar('La subida venció. Vuelve a intentarlo.')
        } else {
          fallar(`Drive rechazó la subida (código ${xhr.status}).`)
        }
      }
      xhr.onerror = () => fallar('Se cortó la conexión con Drive. Vuelve a intentarlo.')
      xhr.onabort = () => reject(new DOMException('Cancelado', 'AbortError'))
      xhr.send(archivo.slice(inicio, fin))
    }
    enviar()
  })
}
