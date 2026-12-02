// TikTok de mentira para el modo demo (npm run dev): mismo contrato que tiktokReal, todo en memoria.
// Palabras dentro de la key para ver los casos: «malo» (BulkPublish la rechaza), «sintiktok» (sin cuenta de TikTok),
// «varias» (la key tiene 2 cuentas), «caida» (BulkPublish no responde al probar) y «revocada» (al probar pide reautorizar).
import { mapaDemo } from './demoDb.js'
const espera = (ms) => new Promise((r) => setTimeout(r, ms))
const falla = (mensaje, extra = {}) => Object.assign(new Error(mensaje), extra)

export function crearTiktokDemo() {
  // La key que se pegó nunca se guarda en disco (podría ser real); después de recargar el demo ya no recuerda sus trucos.
  const cuentas = mapaDemo('tiktok.cuentas', ({ key, ...resto }) => resto) // grupoId -> { usuario, estado, ultimos4, foto, key }
  const resumen = (gid) => {
    const c = cuentas.get(gid)
    return { grupo_id: gid, conectado: true, usuario: c.usuario, canal_id: 'demo-' + gid, key_ultimos4: c.ultimos4, foto: c.foto, estado: c.estado, oficial: !!c.oficial, ...(c.oficial ? { key_ultimos4: null } : {}) }
  }
  const existe = (gid) => {
    if (!cuentas.has(gid)) throw falla('Este grupo todavía no tiene TikTok conectado.', { status: 409 })
  }
  return {
    async cuentas() { return [...cuentas.keys()].map(resumen) },
    async conectar(gid, datos) {
      await espera(500)
      const key = String(datos.api_key || '').trim()
      if (key.length < 16 || /\s/.test(key)) throw falla('Pega la API key de BulkPublish completa, sin espacios.', { status: 400 })
      if (key.includes('malo')) throw falla('BulkPublish no aceptó la API key: es incorrecta, está incompleta o fue revocada. Copia una nueva y pégala completa.', { status: 400 })
      if (key.includes('sintiktok')) throw falla('Esa key no tiene ninguna cuenta de TikTok conectada en BulkPublish. Conecta la cuenta allá y vuelve a intentarlo.', { status: 400 })
      for (const [otro, c] of cuentas) {
        if (otro !== gid && c.key === key) throw falla('Esa API key ya está conectada a otro grupo. Cada grupo necesita la key de su propia cuenta.', { status: 409 })
      }
      const previa = cuentas.get(gid)
      cuentas.set(gid, { usuario: 'cuenta_demo', estado: 'conectado', ultimos4: key.slice(-4), foto: previa && previa.key === key ? previa.foto : null, key })
      return { cuenta: resumen(gid), aviso: key.includes('varias') ? 'Esa key tiene 2 cuentas de TikTok; se conectó la primera. Usa una key con una sola cuenta por grupo.' : null }
    },
    async conectarOficial(gid) {   // simula el login oficial de TikTok (en producción sale a TikTok y vuelve a /cuenta?tiktok=ok)
      await espera(500)
      cuentas.set(gid, { usuario: 'cuenta_oficial_demo', estado: 'conectado', ultimos4: null, foto: null, key: '', oficial: true })
      return { cuenta: resumen(gid) }
    },
    async desconectarOficial(gid) { cuentas.delete(gid); return { conectado: false } },
    async probar(gid) {
      await espera(300)
      existe(gid)
      const c = cuentas.get(gid)
      if (c.key.includes('caida')) throw falla('No pude comunicarme con BulkPublish. Inténtalo de nuevo en un momento.', { status: 502 })
      if (c.key.includes('revocada')) {
        c.estado = 'reautorizar'
        throw falla('BulkPublish no aceptó la API key: es incorrecta, está incompleta o fue revocada. Copia una nueva y pégala completa.', { status: 409, reautorizar: true })
      }
      c.estado = 'conectado'
      return { cuenta: resumen(gid) }
    },
    async desconectar(gid) { cuentas.delete(gid); return { conectado: false, grupo_id: gid } },
    async ponerFoto(gid, foto) { await espera(150); existe(gid); cuentas.get(gid).foto = foto; return resumen(gid) },
    async borrarMedios(gid) { await espera(500); existe(gid); return { borrados: 3, quedan: 0 } },
    async quitarFoto(gid) { existe(gid); cuentas.get(gid).foto = null; return resumen(gid) },
  }
}
