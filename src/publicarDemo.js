// Publicar en la prueba local (`npm run dev`): lo publicado se guarda en la base local (demoDb.js), no se envía nada a ninguna red.
import { leerDemo, registrarDemo } from './demoDb.js'

export function crearPublicarDemo() {
  let lista = leerDemo('publicar.lista', [])
  registrarDemo('publicar.lista', () => lista)
  const espera = (v) => new Promise((ok) => setTimeout(() => ok(v), 250))
  return {
    redes: () => espera({ drive: true, facebook: true, youtube: true, tiktok: true, tiktok_programar: false }),
    publicar: (_g, archivoId, cuerpo) => {
      const resultado = {}
      for (const red of ['facebook', 'youtube']) {
        if (!cuerpo[red]) continue
        const id = `demo-${red}-${lista.length}`
        lista = [{ red, id, archivo: archivoId, titulo: cuerpo[red].titulo || null, programada_para: cuerpo.cuando || new Date().toISOString(),
          estado: cuerpo.cuando ? 'programado' : 'publicado', mensaje: 'Prueba: no se envió nada.', cancelable: !!cuerpo.cuando }, ...lista]
        resultado[red] = { ok: true, id, mensaje: cuerpo.cuando ? 'Programado.' : 'Enviando ahora. Revisa el estado abajo.' }
      }
      return espera({ archivo: archivoId, resultado })
    },
    estado: () => espera(lista),
    cancelar: (_g, _red, id) => { lista = lista.map((p) => (p.id === id ? { ...p, estado: 'cancelado', cancelable: false } : p)); return espera({ ok: true }) },
    tiktokCreador: () => espera({ usuario: 'cuenta_prueba', privacidad: ['publico', 'amigos', 'privado'], comentarios_bloqueados: false, duo_bloqueado: false, stitch_bloqueado: false, max_seg: 600 }),
    tiktokPublicar: () => espera({ ok: true, publish_id: 'demo', mensaje: 'Prueba: no se envió nada a TikTok.' }),
  }
}
