// YouTube de mentira para el modo demo (npm run dev): mismo contrato que youtubeReal. Se guarda en la base del demo (ver demoDb.js).
import { mapaDemo } from './demoDb.js'
const espera = (ms) => new Promise((r) => setTimeout(r, ms))

export function crearYoutubeDemo() {
  const cuentas = mapaDemo('youtube.cuentas') // grupoId -> { titulo, usuario, estado }
  const resumen = (gid) => {
    const c = cuentas.get(gid)
    return { grupo_id: gid, conectado: true, canal_id: 'demo-' + gid, titulo: c.titulo, usuario: c.usuario, estado: c.estado }
  }
  return {
    async cuentas() { return [...cuentas.keys()].map(resumen) },
    async conectar(gid, nombre) {
      await espera(400)
      cuentas.set(gid, { titulo: `Canal de ${nombre || 'prueba'}`, usuario: '@canal_demo', estado: 'conectado' })
      return resumen(gid)
    },
    async probar(gid) {
      await espera(300)
      const c = cuentas.get(gid)
      if (!c) throw Object.assign(new Error('Este grupo todavía no tiene YouTube conectado.'), { status: 409 })
      return { estado: c.estado, ...resumen(gid) }
    },
    async desconectar(gid) { cuentas.delete(gid); return { conectado: false, grupo_id: gid } },
  }
}
