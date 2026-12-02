// Facebook e Instagram de mentira para la prueba local (npm run dev): mismo contrato que facebookReal e instagramReal. Se guardan en la base local (demoDb.js); el token nunca se guarda.
// No habla con Meta. Trucos para ver cada caso al conectar una página:
//   token con "malo"        -> Facebook rechaza el token.
//   token con "sinlecturas" -> la página conecta, pero fallan las lecturas de publicaciones y estadísticas.
//   token con "sinpermiso"  -> la página conecta, pero el token no tiene permiso de Instagram.
//   token con "sinig"       -> la página no tiene Instagram vinculado.
//   cualquier otro          -> la página tiene un Instagram vinculado (se ofrece agregarlo).
import { mapaDemo } from './demoDb.js'
const espera = (ms) => new Promise((r) => setTimeout(r, ms))
const falla = (mensaje, extra = {}) => Object.assign(new Error(mensaje), extra)
const usuarioDe = (nombre) => String(nombre || 'pagina').toLowerCase().normalize('NFD').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 30) || 'pagina'

export function crearMetaDemo() {
  const cuentas = mapaDemo('facebook.cuentas', ({ _t, ...resto }) => resto) // grupoId -> cuenta de Facebook pública (sin token)
  const detecciones = mapaDemo('facebook.detecciones') // grupoId -> { estado, usuario, id } del Instagram vinculado a la página
  const instagram = mapaDemo('facebook.instagram') // grupoId -> cuenta de Instagram agregada

  const ahora = () => new Date().toISOString()

  function detectar(t, nombre, paginaId) {
    const k = t.toLowerCase()
    if (k.includes('sinig')) return { estado: 'ninguno', usuario: null, id: null }
    if (k.includes('sinpermiso')) return { estado: 'sin_permiso', usuario: usuarioDe(nombre), id: 'ig' + paginaId }
    return { estado: 'vinculado', usuario: usuarioDe(nombre), id: 'ig' + paginaId }
  }

  function lecturas(t) {
    const rotas = t.toLowerCase().includes('sinlecturas')
    return [
      { clave: 'pagina', nombre: 'Leer la página', ok: true, detalle: null },
      { clave: 'publicaciones', nombre: 'Leer publicaciones', ok: !rotas, detalle: rotas ? 'Al token le falta un permiso para esto.' : null },
      { clave: 'estadisticas', nombre: 'Ver estadísticas', ok: !rotas, detalle: rotas ? 'Al token le falta un permiso para esto.' : null },
    ]
  }

  // Lo que ve el navegador de la búsqueda de Instagram: estado, usuario y si ya está agregado al grupo.
  function publica(grupoId) {
    const d = detecciones.get(grupoId)
    if (!d) return { estado: 'no_leido', usuario: null, agregado: false }
    const ig = instagram.get(grupoId)
    return { estado: d.estado, usuario: d.usuario, agregado: !!(ig && d.id && ig.ig_id === d.id) }
  }

  // Si el grupo ya tiene Instagram agregado, probar lo vuelve a revisar.
  function revisarAgregado(grupoId) {
    const ig = instagram.get(grupoId)
    const d = detecciones.get(grupoId)
    if (!ig || !d) return
    if (d.estado === 'vinculado' && d.id === ig.ig_id) instagram.set(grupoId, { ...ig, estado: 'conectado', verificado: ahora() })
    else instagram.set(grupoId, { ...ig, estado: 'reautorizar' })
  }

  function soltarInstagram(grupoId) {
    instagram.delete(grupoId)
    detecciones.delete(grupoId)
  }

  const facebook = {
    cuentas: async () => [...cuentas.values()].map(sinSecreto),

    async conectar(grupoId, { nombre, pagina_id: paginaId, token }) {
      await espera(600)
      if (!String(nombre || '').trim()) throw falla('Escribe el nombre de la página.')
      if (!/^\d{5,25}$/.test(String(paginaId || '').trim())) throw falla('El ID de la página son solo números (entre 5 y 25 dígitos).')
      const t = String(token || '').trim()
      if (t.length < 20 || t.length > 1000 || /\s/.test(t)) throw falla('Pega el token de la página completo, sin espacios.')
      for (const c of cuentas.values()) {
        if (c.pagina_id === paginaId.trim() && c.grupo_id !== grupoId) throw falla('Esa página ya está conectada a otro grupo. Cada grupo necesita su propia página.')
      }
      if (t.toLowerCase().includes('malo')) throw falla('Facebook no aceptó el token: venció, se revocó o está incompleto. Genera uno nuevo y pégalo completo.')
      const previa = cuentas.get(grupoId)
      const c = {
        grupo_id: grupoId, conectado: true, nombre: nombre.trim(), pagina_id: paginaId.trim(), nombre_fb: nombre.trim(),
        token_ultimos4: t.slice(-4), estado: 'conectado', conectado_en: ahora(), verificado: ahora(),
      }
      cuentas.set(grupoId, c)
      if (previa && previa.pagina_id !== c.pagina_id) soltarInstagram(grupoId) // el Instagram era de la página anterior
      detecciones.set(grupoId, detectar(t, c.nombre, c.pagina_id))
      // La prueba recuerda el token solo para repetir los mismos casos en "Probar"; nunca se devuelve.
      c._t = t
      return { cuenta: sinSecreto(c), lecturas: lecturas(t), instagram: publica(grupoId) }
    },

    async conectarOAuth(grupoId) {
      await espera(300)
      return this.conectar(grupoId, { nombre: 'Página de prueba', pagina_id: '10987654321', token: 'EAAB_PRUEBA_TOKEN_1234' })
    },

    async paginasOAuth() {
      return [
        { id: '10987654321', nombre: 'Página de prueba', instagram: 'paginaprueba', foto: null },
        { id: '10987654322', nombre: 'Segunda página de prueba', instagram: null, foto: null },
      ]
    },

    async elegirOAuth(grupoId, paginaId) {
      return this.conectar(grupoId, { nombre: 'Página de prueba', pagina_id: paginaId, token: 'EAAB_PRUEBA_TOKEN_1234' })
    },

    async probar(grupoId) {
      await espera(500)
      const c = cuentas.get(grupoId)
      if (!c) throw falla('Este grupo todavía no tiene Facebook conectado.')
      const ok = { ...c, estado: 'conectado', verificado: ahora() }
      cuentas.set(grupoId, ok)
      detecciones.set(grupoId, detectar(c._t || '', c.nombre, c.pagina_id))
      revisarAgregado(grupoId)
      return { cuenta: sinSecreto(ok), lecturas: lecturas(c._t || ''), instagram: publica(grupoId) }
    },

    async desconectar(grupoId) {
      cuentas.delete(grupoId)
      soltarInstagram(grupoId) // Instagram cuelga de la página: se va con ella
      return { grupo_id: grupoId, conectado: false }
    },
  }

  const ig = {
    cuentas: async () => [...instagram.values()],

    async detectar(grupoId) {
      await espera(400)
      const c = cuentas.get(grupoId)
      if (!c) throw falla('Primero conecta Facebook en este grupo: Instagram usa el token de la página.')
      detecciones.set(grupoId, detectar(c._t || '', c.nombre, c.pagina_id))
      return publica(grupoId)
    },

    async agregar(grupoId) {
      await espera(500)
      const c = cuentas.get(grupoId)
      if (!c) throw falla('Primero conecta Facebook en este grupo: Instagram usa el token de la página.')
      const d = detectar(c._t || '', c.nombre, c.pagina_id)
      detecciones.set(grupoId, d)
      if (d.estado === 'ninguno') throw falla('Esta página de Facebook no tiene un Instagram vinculado.')
      if (d.estado === 'sin_permiso') {
        throw falla('El token de la página no tiene permiso para usar Instagram. Genera uno con instagram_basic e instagram_content_publish, cámbialo en Facebook y vuelve a intentarlo.')
      }
      for (const x of instagram.values()) {
        if (x.ig_id === d.id && x.grupo_id !== grupoId) throw falla('Ese Instagram ya está en otro grupo. Una cuenta de Instagram solo puede estar en un grupo.')
      }
      const cuenta = { grupo_id: grupoId, conectado: true, usuario: d.usuario, ig_id: d.id, estado: 'conectado', conectado_en: ahora(), verificado: ahora() }
      instagram.set(grupoId, cuenta)
      return cuenta
    },

    async quitar(grupoId) {
      instagram.delete(grupoId)
      return { grupo_id: grupoId, conectado: false }
    },
  }

  return { facebook, instagram: ig }
}

function sinSecreto(c) {
  const { _t, ...publica } = c // eslint-disable-line no-unused-vars
  return publica
}

// Compatibilidad: solo la parte de Facebook.
export const crearFacebookDemo = () => crearMetaDemo().facebook
