// Drive de mentira para el modo demo (npm run dev): mismo contrato que driveReal. Se guarda en la base del demo (ver demoDb.js).
import { mapaDemo } from './demoDb.js'
const GB = 1024 ** 3
const MB = 1024 ** 2
const espera = (ms) => new Promise((r) => setTimeout(r, ms))

export function crearDriveDemo() {
  const cuentas = mapaDemo('drive.cuentas') // grupoId -> { email, estado, raiz, publicados, base }
  const nodos = mapaDemo('drive.nodos')     // id -> { id, nombre, carpeta, padre, tamano, modificado }
  let n = Math.max(0, ...[...nodos.keys()].map((k) => Number(String(k).replace('demo', '')) || 0)) // sigue contando después de lo guardado

  function nodo(nombre, padre, carpeta = false, tamano = null, dias = 0) {
    n += 1
    const id = `demo${n}`
    nodos.set(id, { id, nombre, carpeta, padre, tamano, modificado: new Date(Date.now() - dias * 864e5).toISOString() })
    return id
  }
  const hijos = (id) => [...nodos.values()].filter((x) => x.padre === id)
  const publico = (x) => ({ id: x.id, nombre: x.nombre, carpeta: x.carpeta, tamano: x.tamano, modificado: x.modificado, enlace: null, ruta: '' })
  const orden = (a, b) => a.nombre.localeCompare(b.nombre, 'es', { numeric: true })
  const cuenta = (gid) => {
    const c = cuentas.get(gid)
    if (!c) throw Object.assign(new Error('Este grupo todavía no tiene Drive conectado.'), { status: 409 })
    return c
  }
  const descendientes = (id) => hijos(id).flatMap((x) => (x.carpeta ? descendientes(x.id) : [x]))
  const usado = (c) => c.base + descendientes(c.raiz).reduce((s, x) => s + (x.tamano || 0), 0)
  const enArbol = (c, id) => { for (let x = nodos.get(id); x; x = nodos.get(x.padre)) if (x.id === c.raiz) return true; return false }
  const resumen = (gid) => { const c = cuentas.get(gid); return { grupo_id: gid, conectado: true, email: c.email, estado: c.estado } }

  return {
    cuentas: async () => [...cuentas.keys()].map(resumen),

    async conectar(grupoId, nombreGrupo = 'grupo') {
      await espera(500)
      const raiz = nodo('DEDIKA APP', null, true)
      const publicados = nodo('YA PUBLICADOS', raiz, true)
      const asi = nodo('ASI SE HACE', raiz, true)
      nodo('BANCO DE HISTORIAS', raiz, true)
      ;[['Asi se hace Sopa Maruchan.mp4', 87.1], ['Asi se hace Sofa.mp4', 52.9], ['Asi se hace Sal.mp4', 113.4], ['Asi se hace Pasta de dientes.mp4', 103.7]]
        .forEach(([nom, mb], i) => nodo(nom, asi, false, Math.round(mb * MB), i))
      ;[['Asi se hace Papel.mp4', 115.4], ['Asi se hace Cerveza.mp4', 70.1], ['Asi se hace Balon.mp4', 138.9]]
        .forEach(([nom, mb], i) => nodo(nom, publicados, false, Math.round(mb * MB), 5 + i))
      const email = `${nombreGrupo.toLowerCase().replace(/[^a-z0-9]/g, '') || 'demo'}@gmail.com`
      cuentas.set(grupoId, { email, estado: 'conectado', raiz, publicados, base: 0.4 * GB })
      return resumen(grupoId)
    },

    async probar(grupoId) {
      await espera(400)
      const c = cuenta(grupoId)
      return { estado: c.estado === 'reautorizar' ? 'reautorizar' : 'conectado', usado: usado(c), limite: 15 * GB }
    },

    async desconectar(grupoId) {
      const c = cuentas.get(grupoId)
      if (c) cuentas.delete(grupoId) // en Drive los archivos se quedan: aquí también
      return { conectado: false, grupo_id: grupoId }
    },

    async carpeta(grupoId, id) {
      await espera(120)
      const c = cuenta(grupoId)
      const actual = id || c.raiz
      if (!enArbol(c, actual)) throw Object.assign(new Error('Eso está fuera de la carpeta DEDIKA APP de esta cuenta.'), { status: 403 })
      const ruta = []
      for (let x = nodos.get(actual); x; x = x.id === c.raiz ? null : nodos.get(x.padre)) ruta.unshift({ id: x.id, nombre: x.nombre })
      const todos = hijos(actual).map(publico).sort(orden)
      return { ruta, carpetas: todos.filter((x) => x.carpeta).map((x) => ({ ...x, archivos: hijos(x.id).filter((h) => !h.carpeta).length })), archivos: todos.filter((x) => !x.carpeta), publicados_id: c.publicados }
    },

    async crearCarpeta(grupoId, padre, nombre) {
      const c = cuenta(grupoId)
      return publico(nodos.get(nodo(nombre, padre || c.raiz, true)))
    },

    async renombrar(grupoId, id, nombre) {
      const x = nodos.get(id)
      x.nombre = nombre
      return publico(x)
    },

    async eliminar(grupoId, id) {
      const borrar = (i) => { hijos(i).forEach((h) => borrar(h.id)); nodos.delete(i) }
      borrar(id)
      return { ok: true }
    },

    // Simula la subida con progreso; el archivo no se lee ni se envía a ninguna parte.
    async subir(grupoId, padre, archivo, { onProgreso, senal } = {}) {
      cuenta(grupoId)
      for (let p = 0; p <= 10; p += 1) {
        if (senal?.aborted) throw new DOMException('Cancelado', 'AbortError')
        if (onProgreso) onProgreso(p / 10)
        await espera(120)
      }
      return publico(nodos.get(nodo(archivo.name, padre, false, archivo.size)))
    },

    async almacenamiento(grupoId) {
      await espera(120)
      const c = cuenta(grupoId)
      const archivos = descendientes(c.publicados).map(publico).sort((a, b) => (b.modificado || '').localeCompare(a.modificado || ''))
      return { archivos, parcial: false, total: archivos.reduce((s, a) => s + (a.tamano || 0), 0), usado: usado(c), limite: 15 * GB }
    },

    async vaciar(grupoId) {
      const c = cuenta(grupoId)
      hijos(c.publicados).forEach((x) => nodos.delete(x.id))
      return { borrados: 1, quedan: false }
    },
  }
}
