// Prepara una foto de perfil en el navegador: la recorta al centro en cuadrado y la reduce, para guardarla pequeña (unos 20 a 60 KB).
// Se lee con FileReader (data:) y no con blob: porque la política de seguridad de la página solo permite imágenes de la página y data:.
const TIPOS = ['image/jpeg', 'image/png', 'image/webp']
const MAX_ORIGINAL = 10 * 1024 * 1024

export function prepararFoto(archivo, lado = 256) {
  return new Promise((resolve, reject) => {
    if (!archivo || !TIPOS.includes(archivo.type)) return reject(new Error('Elige una imagen JPG, PNG o WebP.'))
    if (archivo.size > MAX_ORIGINAL) return reject(new Error('La imagen pesa demasiado (máximo 10 MB).'))
    const lector = new FileReader()
    lector.onerror = () => reject(new Error('No pude leer ese archivo.'))
    lector.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('No pude abrir esa imagen. Prueba con otra.'))
      img.onload = () => {
        const corto = Math.min(img.naturalWidth, img.naturalHeight)
        if (!corto) return reject(new Error('La imagen está vacía.'))
        const lienzo = document.createElement('canvas')
        lienzo.width = lienzo.height = lado
        const ctx = lienzo.getContext('2d')
        ctx.fillStyle = '#fff' // los PNG con transparencia quedan sobre blanco
        ctx.fillRect(0, 0, lado, lado)
        ctx.drawImage(img, (img.naturalWidth - corto) / 2, (img.naturalHeight - corto) / 2, corto, corto, 0, 0, lado, lado)
        resolve(lienzo.toDataURL('image/jpeg', 0.85))
      }
      img.src = lector.result
    }
    lector.readAsDataURL(archivo)
  })
}
