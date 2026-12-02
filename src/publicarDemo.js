// Publicar en la demo local (`npm run dev`): todo vive en memoria, no se envía nada a ninguna red.
export function crearPublicarDemo() {
  let lista = []
  const espera = (v) => new Promise((ok) => setTimeout(() => ok(v), 250))
  return {
    redes: () => espera({ drive: true, facebook: true, youtube: true, tiktok: true, tiktok_programar: false }),
    publicar: (_g, archivoId, cuerpo) => {
      const resultado = {}
      for (const red of ['facebook', 'youtube']) {
        if (!cuerpo[red]) continue
        const id = `demo-${red}-${lista.length}`
        lista = [{ red, id, archivo: archivoId, titulo: cuerpo[red].titulo || null, programada_para: cuerpo.cuando || new Date().toISOString(),
          estado: cuerpo.cuando ? 'programado' : 'publicado', mensaje: 'Demo: no se envió nada.', cancelable: !!cuerpo.cuando }, ...lista]
        resultado[red] = { ok: true, id, mensaje: cuerpo.cuando ? 'Programado.' : 'Enviando ahora. Revisa el estado abajo.' }
      }
      return espera({ archivo: archivoId, resultado })
    },
    estado: () => espera(lista),
    cancelar: (_g, _red, id) => { lista = lista.map((p) => (p.id === id ? { ...p, estado: 'cancelado', cancelable: false } : p)); return espera({ ok: true }) },
    tiktokCreador: () => espera({ usuario: 'cuenta_demo', privacidad: ['publico', 'amigos', 'privado'], comentarios_bloqueados: false, duo_bloqueado: false, stitch_bloqueado: false, max_seg: 600 }),
    tiktokPublicar: () => espera({ ok: true, publish_id: 'demo', mensaje: 'Demo: no se envió nada a TikTok.' }),
  }
}
