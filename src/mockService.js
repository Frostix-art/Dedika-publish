// Servicio simulado interactivo para todas las rutas /api/* de Dedika Studio Publisher
// Persiste los cambios en localStorage para que la experiencia sea continua y realista.

const STORAGE_KEY = 'dedika_publisher_state_v1'

function getInitialState() {
  const now = new Date()
  const todayStr = now.toISOString().slice(0, 10)
  const dMinus1 = new Date(now.getTime() - 86400000).toISOString().slice(0, 10)
  const dMinus2 = new Date(now.getTime() - 2 * 86400000).toISOString().slice(0, 10)
  const dMinus3 = new Date(now.getTime() - 3 * 86400000).toISOString().slice(0, 10)
  const dPlus1 = new Date(now.getTime() + 86400000).toISOString().slice(0, 10)
  const dPlus2 = new Date(now.getTime() + 2 * 86400000).toISOString().slice(0, 10)
  const dPlus3 = new Date(now.getTime() + 3 * 86400000).toISOString().slice(0, 10)

  return {
    currentUser: {
      username: 'admin',
      display_name: 'Admin Dedika',
      role: 'admin',
    },
    users: [
      { id: 1, username: 'admin', display_name: 'Admin Dedika', role: 'admin', active: true, created_at: '2026-09-01' },
      { id: 2, username: 'editor1', display_name: 'Carlos Editor', role: 'editor', active: true, created_at: '2026-09-15' },
      { id: 3, username: 'creativo', display_name: 'Lucía Video', role: 'editor', active: true, created_at: '2026-10-01' },
    ],
    tokens: [
      { index: 1, name: 'Cine Express', ok: true },
      { index: 2, name: 'Así Se Hace', ok: true },
      { index: 3, name: 'ÉTER: K-Pop Mexicano', ok: true },
      { index: 4, name: 'Dedika Studio', ok: true },
      { index: 6, name: 'Donde Quedo La Bolita', ok: true },
      { index: 7, name: 'La Receta del Día', ok: true },
    ],
    pagesHealth: [
      { name: 'Así Se Hace', page_id: '101', days: 4, level: 'ok', label: 'Al día', last_date: dPlus3, covered_days: 4, pending_stock: 8, days_needed: 0 },
      { name: 'Cine Express', page_id: '102', days: 2, level: 'warn', label: 'Requiere atención', last_date: dPlus1, covered_days: 2, pending_stock: 3, days_needed: 3 },
      { name: 'ÉTER: K-Pop Mexicano', page_id: '103', days: 5, level: 'ok', label: 'Al día', last_date: dPlus3, covered_days: 5, pending_stock: 12, days_needed: 0 },
      { name: 'Dedika Studio', page_id: '104', days: 3, level: 'ok', label: 'Al día', last_date: dPlus2, covered_days: 3, pending_stock: 6, days_needed: 1 },
      { name: 'Donde Quedo La Bolita', page_id: '106', days: 1, level: 'danger', label: 'Crítico', last_date: dPlus1, covered_days: 1, pending_stock: 2, days_needed: 4 },
      { name: 'La Receta del Día', page_id: '107', days: 4, level: 'ok', label: 'Al día', last_date: dPlus3, covered_days: 4, pending_stock: 9, days_needed: 0 },
    ],
    accounts: [
      { id: '101', name: 'Así Se Hace', token: true, category: 'Creator', access_expires: 'Nunca (permanente)' },
      { id: '102', name: 'Cine Express', token: true, category: 'Entertainment', access_expires: 'Nunca (permanente)' },
      { id: '103', name: 'ÉTER: K-Pop Mexicano', token: true, category: 'Music', access_expires: 'Nunca (permanente)' },
      { id: '104', name: 'Dedika Studio', token: true, category: 'Agency', access_expires: 'Nunca (permanente)' },
      { id: '106', name: 'Donde Quedo La Bolita', token: true, category: 'Viral', access_expires: 'Nunca (permanente)' },
      { id: '107', name: 'La Receta del Día', token: true, category: 'Food & Cooking', access_expires: 'Nunca (permanente)' },
    ],
    paginas: [
      {
        clave: 'asi_se_hace',
        nombre: 'Así Se Hace',
        page_id: '101',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_101', nombre: 'Así Se Hace Oficial', seguidores: 94500, avatar: null, necesita_reconectar: false }, sugerido: false },
        tiktok: { cuenta: { open_id: 'tt_101', nombre: '@asisehace.diy', avatar: null, necesita_reconectar: false }, sugerido: false },
      },
      {
        clave: 'cine_express',
        nombre: 'Cine Express',
        page_id: '102',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_102', nombre: 'Cine Express Shorts', seguidores: 142000, avatar: null, necesita_reconectar: false }, sugerido: false },
        tiktok: { cuenta: { open_id: 'tt_102', nombre: '@cineexpress', avatar: null, necesita_reconectar: false }, sugerido: false },
      },
      {
        clave: 'eter_kpop',
        nombre: 'ÉTER: K-Pop Mexicano',
        page_id: '103',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_103', nombre: 'ÉTER K-Pop Music', seguidores: 48200, avatar: null, necesita_reconectar: false }, sugerido: false },
        tiktok: { cuenta: { open_id: 'tt_103', nombre: '@eter_kpop_mx', avatar: null, necesita_reconectar: false }, sugerido: false },
      },
      {
        clave: 'dedika_studio',
        nombre: 'Dedika Studio',
        page_id: '104',
        facebook: { conectado: true },
        youtube: { canal: null, sugerido: false },
        tiktok: { cuenta: null, sugerido: false },
      },
      {
        clave: 'donde_quedo',
        nombre: 'Donde Quedo La Bolita',
        page_id: '106',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_106', nombre: 'Donde Quedo La Bolita Shorts', seguidores: 21500, avatar: null, necesita_reconectar: false }, sugerido: false },
        tiktok: { cuenta: { open_id: 'tt_106', nombre: '@dondequedolabolita', avatar: null, necesita_reconectar: false }, sugerido: false },
      },
      {
        clave: 'receta_dia',
        nombre: 'La Receta del Día',
        page_id: '107',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_107', nombre: 'La Receta del Día TV', seguidores: 63100, avatar: null, necesita_reconectar: false }, sugerido: false },
        tiktok: { cuenta: { open_id: 'tt_107', nombre: '@larecetadeldia', avatar: null, necesita_reconectar: false }, sugerido: false },
      },
    ],
    libres: {
      youtube: [
        { id: 'yt_free_1', nombre: 'Studio Backup Clips', seguidores: 3200, avatar: null, necesita_reconectar: false },
      ],
      tiktok: [
        { open_id: 'tt_free_1', nombre: '@dedika_extra', avatar: null, necesita_reconectar: false },
      ],
    },
    collabNotifications: [
      {
        id: 91,
        page_name: 'Así Se Hace',
        collab_page_name: 'Dedika Studio',
        accepted: false,
        published_at: new Date(now.getTime() - 7200000).toISOString(),
        thumbnail_path: null,
        link: 'https://facebook.com/reel/101_collab_91',
      },
    ],
    overdueStories: [
      {
        id: 501,
        name: 'Avance rápido: Estreno del fin de semana',
        scheduled_at: new Date(now.getTime() - 2400000).toISOString(),
        page_name: 'Cine Express',
        minutes_late: 40,
        file_path: 'historias/cine_teaser.mp4',
      },
    ],
    overdueJob: { running: false, finished_at: null },
    publications: [
      {
        id: 1,
        page_id: '101',
        page_name: 'Así Se Hace',
        description: 'Cómo sellar juntas de madera sin que se cuarteen con el tiempo. El truco del adhesivo con viruta fina.',
        content_type: 'video',
        published_at: new Date(now.getTime() - 36000000).toISOString(),
        fb_post_id: '101_774921',
        metrics_reach: 68400,
        metrics_plays: 89200,
        metrics_reactions: 5410,
        metrics_comments: 420,
        metrics_shares: 890,
        collab_status: 'invited',
        collab_page_name: 'Dedika Studio',
      },
      {
        id: 2,
        page_id: '102',
        page_name: 'Cine Express',
        description: 'Los 3 detalles ocultos que casi nadie notó en el tráiler final. Fíjate en el reflejo a los 0:24.',
        content_type: 'video',
        published_at: new Date(now.getTime() - 86400000).toISOString(),
        fb_post_id: '102_994120',
        metrics_reach: 124500,
        metrics_plays: 167300,
        metrics_reactions: 12300,
        metrics_comments: 980,
        metrics_shares: 2150,
        collab_status: null,
      },
      {
        id: 3,
        page_id: '103',
        page_name: 'ÉTER: K-Pop Mexicano',
        description: 'Coreografía completa del nuevo single en versión urbana. ¿Qué calificación le das del 1 al 10?',
        content_type: 'video',
        published_at: new Date(now.getTime() - 172800000).toISOString(),
        fb_post_id: '103_331049',
        metrics_reach: 45200,
        metrics_plays: 58900,
        metrics_reactions: 6700,
        metrics_comments: 540,
        metrics_shares: 430,
        collab_status: null,
      },
      {
        id: 4,
        page_id: '107',
        page_name: 'La Receta del Día',
        description: 'Salsa verde cremosa taquera SIN crema ni aguacate: el secreto de los maestros taqueros revelado.',
        content_type: 'video',
        published_at: new Date(now.getTime() - 259200000).toISOString(),
        fb_post_id: '107_883210',
        metrics_reach: 198000,
        metrics_plays: 284000,
        metrics_reactions: 21400,
        metrics_comments: 1420,
        metrics_shares: 9800,
        collab_status: null,
      },
    ],
    library: [
      {
        id: 11,
        title: 'Guía rápida: Truco para afilar brocas en 30 segundos',
        description: 'Ángulo a 59 grados y uso de lima diamantada para perforar metal sin que patine.',
        file_name: 'brocas_59grados.mp4',
        status: 'pendiente',
        content_type: 'video',
        page_id: '101',
        page_name: 'Así Se Hace',
        scheduled_at: null,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 48,
        created_at: dMinus1,
      },
      {
        id: 12,
        title: 'Top 5 películas de ciencia ficción que predijeron la IA actual',
        description: 'Un análisis dinámico de clásicos de culto que acertaron punto por punto.',
        file_name: 'top5_scifi_ia.mp4',
        status: 'programado',
        content_type: 'video',
        page_id: '102',
        page_name: 'Cine Express',
        scheduled_at: `${dPlus1}T18:00:00Z`,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 58,
        created_at: dMinus2,
      },
      {
        id: 13,
        title: 'ÉTER: Práctica de armonías vocales y detrás de micro',
        description: 'Momentos espontáneos durante la grabación en cabina.',
        file_name: 'eter_detras_cabina.mp4',
        status: 'pendiente',
        content_type: 'video',
        page_id: '103',
        page_name: 'ÉTER: K-Pop Mexicano',
        scheduled_at: null,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 39,
        created_at: dMinus3,
      },
      {
        id: 14,
        title: 'Pan rústico de masa madre en sartén de hierro',
        description: 'Corteza crujiente y miga alveolada con fermentación de 24h.',
        file_name: 'pan_sarten_hierro.mp4',
        status: 'programado',
        content_type: 'video',
        page_id: '107',
        page_name: 'La Receta del Día',
        scheduled_at: `${dPlus2}T14:30:00Z`,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 54,
        created_at: dMinus1,
      },
    ],
    superHistory: [
      {
        role: 'assistant',
        text: 'Hola, soy Super Gema. Veo tus tres páginas y sus tres redes a la vez. Conozco el plan de actualización (TikTok 1 al día; Facebook y YouTube 2 al día) y redacto yo los textos de cada publicación. Puedo decirte qué falta publicar y dónde, y armar un plan para Facebook y YouTube (a la vez o una por una). TikTok es manual por ahora: te lo recuerdo y tú me avisas cuando lo subas. No publico nada yo sola: siempre te muestro el plan para que lo confirmes.',
      },
    ],
    assistantHistory: [
      {
        role: 'assistant',
        text: '¡Hola! Soy Gema. Monitoreo tus páginas de Facebook y tu biblioteca de contenido lista para programar. ¿En qué te puedo apoyar hoy?',
      },
    ],
    tiktokChat: [
      {
        role: 'assistant',
        text: '¡Hola! Soy Gema-TikTok. Te ayudo a revisar los clips pendientes para tus cuentas de TikTok.',
      },
    ],
    youtubeChat: [
      {
        role: 'assistant',
        text: '¡Hola! Soy Gema-YouTube. Te asisto en la programación y optimización de títulos, descripciones y tags para tus canales.',
      },
    ],
    tiktokPending: [
      { file_name: 'truco_carpinteria_viral.mp4', size: '18.4 MB', duration: 42, open_id: 'tt_101' },
      { file_name: 'cine_teaser_reaccion.mp4', size: '24.1 MB', duration: 55, open_id: 'tt_102' },
      { file_name: 'eter_challenge_clip2.mp4', size: '16.8 MB', duration: 32, open_id: 'tt_103' },
    ],
    tiktokManual: [
      { clave: 'asi_se_hace', nombre: 'Así Se Hace', archivo: 'truco_carpinteria_viral.mp4', estado: 'pendiente', fecha: todayStr },
      { clave: 'cine_express', nombre: 'Cine Express', archivo: 'cine_teaser_reaccion.mp4', estado: 'pendiente', fecha: todayStr },
      { clave: 'eter_kpop', nombre: 'ÉTER: K-Pop Mexicano', archivo: 'eter_challenge_clip2.mp4', estado: 'publicado', fecha: dMinus1 },
    ],
    youtubePending: [
      { file_name: 'tutorial_ensamble_cola_milano.mp4', title: 'Cómo hacer ensamble de cola de milano a mano', size: '84 MB', channel_id: 'yt_101' },
      { file_name: 'analisis_fotografia_interstellar.mp4', title: 'La maestría visual de Hoyte van Hoytema en Interstellar', size: '112 MB', channel_id: 'yt_102' },
    ],
    youtubeHistory: [
      { id: 'yh_1', title: 'Top 10 Herramientas indispensables para taller casero', channel_title: 'Así Se Hace Oficial', published_at: `${dMinus2}T19:00:00Z`, views: 18400, likes: 1420 },
      { id: 'yh_2', title: 'Dune Parte 2: Análisis sin spoilers', channel_title: 'Cine Express Shorts', published_at: `${dMinus3}T21:00:00Z`, views: 42100, likes: 3890 },
    ],
    tiktokHistory: [
      { id: 'th_1', caption: 'El acabado perfecto con cera de abeja natural 🐝 #diy #woodworking', open_id: 'tt_101', account_name: '@asisehace.diy', published_at: `${dMinus1}T20:00:00Z`, views: 64200, likes: 8900 },
      { id: 'th_2', caption: '¿Conocías este secreto de utilería en Hollywood? 🎬🍿 #cine #curiosidades', open_id: 'tt_102', account_name: '@cineexpress', published_at: `${dMinus2}T18:00:00Z`, views: 128400, likes: 16700 },
    ],
    jobs: {},
  }
}

class MockBackend {
  constructor() {
    this.state = this.load()
  }

  load() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY)
      if (raw) return JSON.parse(raw)
    } catch { /* ignore */ }
    const initial = getInitialState()
    this.save(initial)
    return initial
  }

  save(st = this.state) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(st))
    } catch { /* ignore */ }
  }

  handle(url, opts = {}) {
    const method = (opts.method || 'GET').toUpperCase()
    let parsed
    try {
      parsed = new URL(url, 'http://localhost')
    } catch {
      parsed = new URL(url, window.location.origin)
    }
    const path = parsed.pathname
    const params = parsed.searchParams

    let body = null
    if (opts.body) {
      if (typeof opts.body === 'string') {
        try { body = JSON.parse(opts.body) } catch { body = opts.body }
      } else {
        body = opts.body
      }
    }

    // Auth
    if (path === '/api/auth/me') {
      return { ok: true, data: { authenticated: true, needs_setup: false, user: this.state.currentUser } }
    }
    if (path === '/api/auth/login') {
      const u = this.state.users.find((x) => x.username === body?.username)
      if (u) {
        this.state.currentUser = { username: u.username, display_name: u.display_name, role: u.role }
        this.save()
        return { ok: true, data: { ok: true, user: this.state.currentUser } }
      }
      return { ok: true, data: { ok: true, user: { username: body?.username || 'admin', display_name: body?.username || 'Usuario', role: 'admin' } } }
    }
    if (path === '/api/auth/logout') {
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/auth/setup') {
      this.state.currentUser = { username: body.username, display_name: body.display_name || body.username, role: 'admin' }
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/auth/users') {
      if (method === 'GET') {
        return { ok: true, data: this.state.users }
      }
      if (method === 'POST') {
        const newUser = {
          id: Date.now(),
          username: body.username,
          display_name: body.display_name || body.username,
          role: body.role || 'editor',
          active: true,
          created_at: new Date().toISOString().slice(0, 10),
        }
        this.state.users.push(newUser)
        this.save()
        return { ok: true, data: { ok: true, user: newUser } }
      }
    }
    if (path.match(/\/api\/auth\/users\/\d+\/toggle/)) {
      const id = Number(path.split('/')[4])
      const u = this.state.users.find((x) => x.id === id)
      if (u) {
        u.active = !u.active
        this.save()
      }
      return { ok: true, data: { ok: true } }
    }
    if (path.match(/\/api\/auth\/users\/\d+\/reset-password/)) {
      return { ok: true, data: { ok: true, message: 'Contraseña restablecida con éxito.' } }
    }
    if (path === '/api/auth/password') {
      return { ok: true, data: { ok: true, message: 'Contraseña actualizada.' } }
    }

    // Tokens
    if (path === '/api/tokens/status') {
      return { ok: true, data: this.state.tokens }
    }

    // Accounts
    if (path === '/api/accounts') {
      return { ok: true, data: this.state.accounts }
    }

    // Pages Health
    if (path === '/api/pages/health') {
      return {
        ok: true,
        data: {
          today: new Date().toISOString().slice(0, 10),
          pages: this.state.pagesHealth,
        },
      }
    }

    // Paginas
    if (path === '/api/paginas') {
      return {
        ok: true,
        data: {
          pages: this.state.paginas,
          libres: this.state.libres,
        },
      }
    }
    if (path === '/api/paginas/enlace') {
      const { clave, red, id } = body || {}
      const p = this.state.paginas.find((x) => x.clave === clave)
      if (p) {
        if (red === 'youtube') {
          if (id) {
            const ch = this.state.libres.youtube.find((c) => c.id === id) || { id, nombre: 'Canal enlazado', seguidores: 12000 }
            p.youtube = { canal: ch, sugerido: false }
          } else {
            p.youtube = { canal: null, sugerido: false }
          }
        } else if (red === 'tiktok') {
          if (id) {
            const acc = this.state.libres.tiktok.find((c) => c.open_id === id) || { open_id: id, nombre: '@cuenta_enlazada' }
            p.tiktok = { cuenta: acc, sugerido: false }
          } else {
            p.tiktok = { cuenta: null, sugerido: false }
          }
        }
        this.save()
      }
      return { ok: true, data: { ok: true } }
    }

    // Collab notifications
    if (path === '/api/notifications/collab') {
      return { ok: true, data: this.state.collabNotifications }
    }
    if (path.match(/\/api\/publications\/\d+\/collab-accepted/)) {
      const id = Number(path.split('/')[3])
      const notif = this.state.collabNotifications.find((x) => x.id === id)
      if (notif) notif.accepted = true
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path.match(/\/api\/publications\/\d+\/collab-undo/)) {
      const id = Number(path.split('/')[3])
      const notif = this.state.collabNotifications.find((x) => x.id === id)
      if (notif) notif.accepted = false
      this.save()
      return { ok: true, data: { ok: true } }
    }

    // Overdue stories
    if (path === '/api/stories/overdue') {
      return {
        ok: true,
        data: {
          items: this.state.overdueStories,
          job: this.state.overdueJob,
        },
      }
    }
    if (path === '/api/stories/overdue/publish') {
      this.state.overdueJob = { running: true, finished_at: null }
      setTimeout(() => {
        this.state.overdueStories = []
        this.state.overdueJob = { running: false, finished_at: new Date().toISOString() }
        this.save()
      }, 2500)
      this.save()
      return { ok: true, data: { ok: true, message: 'Publicando historias en segundo plano…' } }
    }
    if (path === '/api/stories/overdue/discard') {
      this.state.overdueStories = []
      this.save()
      return { ok: true, data: { ok: true, message: 'Historias vencidas descartadas con éxito.' } }
    }

    // Publications
    if (path === '/api/publications') {
      return { ok: true, data: this.state.publications }
    }

    // Library
    if (path === '/api/library') {
      const pageIndex = params.get('page_index')
      if (pageIndex !== null && pageIndex !== undefined) {
        const pId = String(pageIndex)
        return { ok: true, data: this.state.library.filter((it) => it.page_id === pId) }
      }
      return { ok: true, data: this.state.library }
    }
    if (path.match(/\/api\/library\/\d+\/schedule/)) {
      const id = Number(path.split('/')[3])
      const item = this.state.library.find((x) => x.id === id)
      if (item) {
        item.status = 'programado'
        item.scheduled_at = body?.scheduled_at || new Date().toISOString()
        this.save()
      }
      return { ok: true, data: { ok: true, item } }
    }
    if (path.match(/\/api\/library\/\d+$/) && method === 'DELETE') {
      const id = Number(path.split('/')[3])
      this.state.library = this.state.library.filter((x) => x.id !== id)
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/library/apply-plan') {
      const plan = body?.plan || []
      plan.forEach((step) => {
        const item = this.state.library.find((x) => x.id === step.media_id)
        if (item) {
          item.status = 'programado'
          item.scheduled_at = step.scheduled_at || new Date().toISOString()
        }
      })
      this.save()
      return { ok: true, data: { ok: true, message: `Se aplicaron ${plan.length} publicaciones del plan.` } }
    }
    if (path === '/api/library/apply-mark-published') {
      const ids = body?.media_ids || []
      ids.forEach((id) => {
        const item = this.state.library.find((x) => x.id === id)
        if (item) item.status = 'publicado'
      })
      this.save()
      return { ok: true, data: { ok: true } }
    }

    // Super Gema
    if (path === '/api/super/library') {
      return { ok: true, data: this.state.library }
    }
    if (path === '/api/super/history') {
      return { ok: true, data: this.state.superHistory }
    }
    if (path === '/api/super/clear') {
      this.state.superHistory = [getInitialState().superHistory[0]]
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/super/chat') {
      const msg = (body?.message || '').trim().toLowerCase()
      let replyText = ''
      let planObj = null

      if (msg.includes('falta') || msg.includes('dónde') || msg.includes('donde') || msg.includes('hago hoy') || msg.includes('hoy')) {
        replyText = 'He revisado el semáforo y la cobertura de los próximos días:\n\n' +
          '• **Donde Quedo La Bolita** está en estado crítico (solo 1 día cubierto). Requiere al menos 2 videos para el fin de semana.\n' +
          '• **Cine Express** tiene 2 días cubiertos. Sugiero programar 1 Reel de análisis.\n' +
          '• **Así Se Hace** y **La Receta del Día** están al día (4 días cubiertos).\n\n' +
          '¿Deseas que prepare un plan para publicar hoy en Facebook y YouTube con colaboración?'
      } else if (msg.includes('mañana') || msg.includes('manana')) {
        replyText = 'Para mañana según el plan:\n\n' +
          '1. **Así Se Hace**: Reel de carpintería básica (15:00 hrs) en Facebook + Shorts en YouTube.\n' +
          '2. **Cine Express**: Review de estrenos (18:30 hrs) en YouTube.\n' +
          '3. **TikTok (manual)**: 1 video corto pendiente para la cuenta @asisehace.diy.'
      } else if (msg.includes('sube') || msg.includes('video') || msg.includes('plan') || msg.includes('así se hace') || msg.includes('asi se hace')) {
        const nowMs = Date.now()
        const jobId = `job_${nowMs}`
        planObj = {
          plan_id: `plan_${nowMs}`,
          summary: 'Plan propuesto: 1 publicación en Facebook y 1 en YouTube para Así Se Hace',
          steps: [
            {
              id: 'st_1',
              red: 'facebook',
              pagina: 'Así Se Hace',
              title: 'Guía rápida: Truco para afilar brocas en 30 segundos',
              description: 'Ángulo a 59 grados y uso de lima diamantada para perforar metal sin que patine. #herramientas #taller #diy',
              content_type: 'video',
              scheduled_at: new Date(nowMs + 7200000).toISOString(),
              state: 'pendiente',
            },
            {
              id: 'st_2',
              red: 'youtube',
              pagina: 'Así Se Hace Oficial',
              title: 'Afila tus brocas como un profesional (Paso a paso)',
              description: 'El método tradicional de taller explicado de forma directa y fácil.',
              privacy: 'public',
              tags: ['diy', 'taller', 'carpinteria', 'tutorial'],
              scheduled_at: new Date(nowMs + 10800000).toISOString(),
              state: 'pendiente',
            },
            {
              id: 'st_3',
              red: 'tiktok',
              pagina: '@asisehace.diy',
              archivo: 'truco_carpinteria_viral.mp4',
              state: 'pendiente',
            },
          ],
        }
        replyText = 'He preparado el siguiente plan con los textos listos. Revisa cada detalle y pulsa «Confirmar plan» cuando estés de acuerdo.'
      } else {
        replyText = `Entendido: "${body?.message}". He analizado el estado de tus 3 redes. En TikTok recuerda que la subida es manual; para Facebook y YouTube puedo programarte los contenidos directamente. ¿Te gustaría armar un lote para alguna página específica?`
      }

      const assistantMsg = {
        role: 'assistant',
        text: replyText,
        plan: planObj,
      }
      this.state.superHistory.push({ role: 'user', text: body?.message || '' })
      this.state.superHistory.push(assistantMsg)
      this.save()
      return { ok: true, data: { ok: true, response: assistantMsg } }
    }
    if (path === '/api/super/apply') {
      const jobId = `job_${Date.now()}`
      this.state.jobs[jobId] = { id: jobId, state: 'completado', progress: 100, message: 'Todas las publicaciones del plan fueron procesadas.' }
      this.save()
      return { ok: true, data: { ok: true, job_id: jobId } }
    }
    if (path.match(/\/api\/super\/jobs\/[a-zA-Z0-9_]+/)) {
      const jobId = path.split('/')[4]
      const job = this.state.jobs[jobId] || { id: jobId, state: 'completado', progress: 100 }
      return { ok: true, data: job }
    }
    if (path === '/api/super/tiktok-done') {
      const { clave, archivo } = body || {}
      const item = this.state.tiktokManual.find((x) => x.clave === clave && x.archivo === archivo)
      if (item) item.estado = 'publicado'
      this.save()
      return { ok: true, data: { ok: true } }
    }

    // Assistant (Facebook)
    if (path === '/api/assistant/history') {
      return { ok: true, data: this.state.assistantHistory }
    }
    if (path === '/api/assistant/clear-history') {
      this.state.assistantHistory = [getInitialState().assistantHistory[0]]
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/assistant/chat') {
      const msg = body?.message || ''
      const reply = `Gema: He recibido tu solicitud sobre "${msg}". Tus páginas de Facebook tienen 18 publicaciones en total este mes con un alcance conjunto de más de 380,000 personas. ¿Quieres que sugiera el siguiente bloque de Reels?`
      const assistantMsg = { role: 'assistant', text: reply }
      this.state.assistantHistory.push({ role: 'user', text: msg })
      this.state.assistantHistory.push(assistantMsg)
      this.save()
      return { ok: true, data: { ok: true, response: assistantMsg } }
    }

    // Calendar
    if (path === '/api/global/calendar' || path === '/api/calendar') {
      const nowMs = Date.now()
      const d1 = new Date(nowMs + 36000000).toISOString()
      const d2 = new Date(nowMs + 86400000).toISOString()
      const d3 = new Date(nowMs + 172800000).toISOString()
      const dPast = new Date(nowMs - 86400000).toISOString()

      return {
        ok: true,
        data: {
          items: [
            { id: 'cal_1', title: 'Top 5 películas de ciencia ficción', red: 'facebook', page_name: 'Cine Express', scheduled_at: d1, status: 'programado', content_type: 'video', description: 'Reel con recomendaciones' },
            { id: 'cal_2', title: 'Afilado de herramientas en taller', red: 'youtube', page_name: 'Así Se Hace Oficial', scheduled_at: d2, status: 'programado', content_type: 'video', description: 'Short didáctico' },
            { id: 'cal_3', title: 'Pan rústico en sartén de hierro', red: 'facebook', page_name: 'La Receta del Día', scheduled_at: d3, status: 'programado', content_type: 'video', description: 'Receta paso a paso' },
            { id: 'cal_4', title: 'Éter reto de baile urbano', red: 'tiktok', page_name: 'ÉTER: K-Pop Mexicano', scheduled_at: dPast, status: 'publicado', content_type: 'video', description: 'Video musical' },
          ],
        },
      }
    }

    // Global Overview
    if (path === '/api/global/overview') {
      return {
        ok: true,
        data: {
          period_days: 30,
          networks: {
            facebook: { views: 489300, reach: 382100, followers: 184500, followers_gain: 4120, engagement: 42300, posts_count: 54 },
            youtube: { views: 672000, reach: 590000, subscribers: 188400, subscribers_gain: 6850, watch_hours: 14200, videos_count: 48 },
            tiktok: { views: 943000, reach: 810000, followers: 231000, followers_gain: 12400, likes: 89400, posts_count: 62 },
          },
          top_content: [
            { title: 'Cine Express - Secretos de Producción', red: 'youtube', views: 89000, engagement: 6400, date: '2026-10-11' },
            { title: 'Así Se Hace - Restaurar Mesa Antigua', red: 'facebook', views: 76500, engagement: 5800, date: '2026-10-09' },
            { title: 'Éter Dance Challenge #4', red: 'tiktok', views: 142000, engagement: 18400, date: '2026-10-13' },
          ],
        },
      }
    }

    // Analytics & Compare
    if (path === '/api/analytics') {
      return {
        ok: true,
        data: {
          kpis: {
            total_reach: 382100,
            total_views: 489300,
            total_reactions: 32400,
            total_comments: 3120,
            total_shares: 4890,
          },
          rankings: this.state.publications.map((p, idx) => ({
            rank: idx + 1,
            title: p.description.slice(0, 45) + '…',
            page_name: p.page_name,
            plays: p.metrics_plays,
            reach: p.metrics_reach,
            reactions: p.metrics_reactions,
            shares: p.metrics_shares,
            published_at: p.published_at,
          })),
          stories: {
            items: [
              { id: 'st_1', page_name: 'Cine Express', reach: 3400, views: 4900, replies: 38, shares: 14, published_at: new Date(Date.now() - 36000000).toISOString() },
              { id: 'st_2', page_name: 'Así Se Hace', reach: 4100, views: 5600, replies: 52, shares: 20, published_at: new Date(Date.now() - 72000000).toISOString() },
            ],
          },
        },
      }
    }
    if (path === '/api/analytics/refresh') {
      return { ok: true, data: { ok: true, message: 'Estadísticas actualizadas con éxito.' } }
    }

    if (path === '/api/compare') {
      const days = Number(params.get('days')) || 28
      const series = []
      for (let i = days; i >= 0; i--) {
        const d = new Date(Date.now() - i * 86400000).toISOString().slice(0, 10)
        series.push({ day: d, followers: 82000 + (days - i) * 80 })
      }
      return {
        ok: true,
        data: {
          days,
          last_updated: new Date().toISOString(),
          pages: [
            {
              page_id: '101',
              page_name: 'Así Se Hace',
              followers: 84200,
              series,
              totals: { reach: 142000, views: 189000, new_followers: 1840, lost_followers: 210, engagements: 16800 },
              best_times: { hours: [14, 18, 20], days: ['Miércoles', 'Viernes', 'Domingo'] },
              audience: { top_cities: [{ city: 'Ciudad de México', percent: 28 }, { city: 'Guadalajara', percent: 14 }, { city: 'Monterrey', percent: 11 }] },
            },
            {
              page_id: '102',
              page_name: 'Cine Express',
              followers: 112000,
              series: series.map((s) => ({ ...s, followers: s.followers + 28000 })),
              totals: { reach: 210000, views: 275000, new_followers: 2450, lost_followers: 320, engagements: 28400 },
              best_times: { hours: [12, 17, 21], days: ['Jueves', 'Sábado', 'Domingo'] },
              audience: { top_cities: [{ city: 'Ciudad de México', percent: 32 }, { city: 'Bogotá', percent: 12 }, { city: 'Lima', percent: 10 }] },
            },
          ],
        },
      }
    }
    if (path === '/api/compare/refresh') {
      return { ok: true, data: { ok: true } }
    }

    // Evaluation
    if (path === '/api/evaluation' || path === '/api/global/evaluation') {
      return {
        ok: true,
        data: {
          headline: 'Crecimiento sostenido en Reels y Shorts; oportunidad clave en horarios vespertinos',
          summary: 'El ecosistema multirred muestra una tracción sólida en contenidos de formato corto (menos de 60s). Facebook destaca en retención y comentarios constructivos, mientras que TikTok y YouTube impulsan el descubrimiento masivo de nuevos seguidores.',
          kpis: [
            { label: 'Alcance acumulado', value: '1.88M', change: '+18.4%' },
            { label: 'Reproducciones totales', value: '2.1M', change: '+24.1%' },
            { label: 'Nuevos seguidores', value: '+23,370', change: '+12.6%' },
            { label: 'Tasa de interacción', value: '7.8%', change: '+0.9%' },
          ],
          sections: [
            {
              title: 'Rendimiento por formato',
              text: 'Los Reels de proceso y tutoriales prácticos superan en un 42% el promedio de vistas. Se recomienda priorizar ganchos visuales claros en los primeros 3 segundos.',
            },
            {
              title: 'Horarios óptimos de publicación',
              text: 'El mayor pico de audiencia se concentra de 18:00 a 21:00 horas (hora central), con un segundo pico secundario a las 13:00 horas.',
            },
            {
              title: 'Sinergia entre redes',
              text: 'Las publicaciones que enlazan Reels en Facebook con Shorts en YouTube logran un 28% más de retención promedio.',
            },
          ],
          recommendations: [
            'Aumentar frecuencia de historias interactivas (encuestas y preguntas) en Facebook para calentar el algoritmo antes de los Reels principales.',
            'Enlazar y sincronizar videos de YouTube Shorts con llamadas a la acción claras para suscribirse al canal.',
            'Mantener el ritmo mínimo de 1 video diario en TikTok y 2 publicaciones diarias en Facebook y YouTube.',
          ],
          caveats: 'Las métricas de historias tienen una ventana de medición de 24 horas y reflejan únicamente datos consolidados.',
        },
      }
    }

    // Tracking
    if (path === '/api/tracking') {
      return {
        ok: true,
        data: {
          active_plan: {
            page_id: '104',
            page_name: 'Dedika Studio',
            start_date: '2026-10-03',
            end_date: '2026-11-01',
            baseline: { followers: 14200, daily_reach: 4800, daily_views: 6200 },
            current: { followers: 15840, daily_reach: 7100, daily_views: 9400 },
            progress_days: 12,
            total_days: 30,
            target_growth: '+15%',
            achieved_growth: '+11.5%',
          },
        },
      }
    }

    // TikTok
    if (path === '/api/tiktok/status') {
      return {
        ok: true,
        data: {
          accounts: this.state.paginas.filter((p) => p.tiktok?.cuenta).map((p) => ({
            open_id: p.tiktok.cuenta.open_id,
            display_name: p.tiktok.cuenta.nombre,
            avatar_url: p.tiktok.cuenta.avatar,
            page_name: p.nombre,
            connected: true,
          })),
        },
      }
    }
    if (path === '/api/tiktok/library') {
      return { ok: true, data: this.state.library }
    }
    if (path === '/api/tiktok/history') {
      return { ok: true, data: this.state.tiktokHistory }
    }
    if (path === '/api/tiktok/analytics') {
      return {
        ok: true,
        data: {
          total_views: 943000,
          total_likes: 89400,
          total_comments: 4200,
          total_shares: 11200,
          follower_count: 231000,
          gain_30d: 12400,
        },
      }
    }
    if (path === '/api/tiktok/analytics/refresh') {
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/tiktok/manual') {
      return { ok: true, data: this.state.tiktokManual }
    }
    if (path === '/api/tiktok/manual/marcar') {
      const { clave, vid, estado } = body || {}
      const item = this.state.tiktokManual.find((x) => x.clave === clave && (x.archivo === vid || x.vid === vid))
      if (item) item.estado = estado
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/tiktok/manual/sync') {
      return { ok: true, data: { ok: true, message: 'Carpetas sincronizadas.' } }
    }
    if (path === '/api/tiktok/pending') {
      return { ok: true, data: this.state.tiktokPending }
    }
    if (path === '/api/tiktok/creator-info') {
      return {
        ok: true,
        data: {
          ok: true,
          creator_name: 'Dedika Creator',
          privacy_level_options: ['PUBLIC_TO_EVERYONE', 'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY'],
          comment_disabled: false,
          duet_disabled: false,
          stitch_disabled: false,
          max_video_post_duration_sec: 600,
        },
      }
    }
    if (path === '/api/tiktok/compare') {
      return {
        ok: true,
        data: {
          accounts: [
            { open_id: 'tt_101', name: '@asisehace.diy', followers: 84000, views: 320000, likes: 31000 },
            { open_id: 'tt_102', name: '@cineexpress', followers: 118000, views: 540000, likes: 48000 },
          ],
        },
      }
    }
    if (path === '/api/tiktok/evaluation') {
      return {
        ok: true,
        data: {
          headline: 'TikTok: Alto potencial de viralización en trends y ganchos de 2 segundos',
          summary: 'La cuenta @cineexpress mantiene la mayor tasa de interacción por video, mientras que @asisehace.diy tiene un crecimiento orgánico de seguidores acelerado.',
          kpis: [
            { label: 'Vistas totales', value: '943K', change: '+31.2%' },
            { label: 'Likes recibidos', value: '89.4K', change: '+22.0%' },
            { label: 'Nuevos seguidores', value: '+12.4K', change: '+18.5%' },
          ],
          recommendations: [
            'Aprovechar audios en tendencia en las primeras 48 horas de su lanzamiento.',
            'Mantener la edición ágil con cambios de toma cada 2.5 segundos.',
          ],
        },
      }
    }
    if (path === '/api/tiktok/upload-draft') {
      const jobId = `job_tt_${Date.now()}`
      return { ok: true, data: { ok: true, job_id: jobId } }
    }
    if (path.match(/\/api\/tiktok\/jobs\//)) {
      return { ok: true, data: { ok: true, state: 'SUCCESS', progress: 100 } }
    }
    if (path === '/api/tiktok/assistant/history') {
      return { ok: true, data: this.state.tiktokChat }
    }
    if (path === '/api/tiktok/assistant/clear') {
      this.state.tiktokChat = [getInitialState().tiktokChat[0]]
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/tiktok/assistant/chat') {
      const msg = body?.message || ''
      const reply = `Gema-TikTok: He examinado los clips pendientes. "${msg}". Te recomiendo publicar "truco_carpinteria_viral.mp4" hoy a las 19:30.`
      const assistantMsg = { role: 'assistant', text: reply }
      this.state.tiktokChat.push({ role: 'user', text: msg })
      this.state.tiktokChat.push(assistantMsg)
      this.save()
      return { ok: true, data: { ok: true, message: assistantMsg } }
    }

    // YouTube
    if (path === '/api/youtube/status') {
      return {
        ok: true,
        data: {
          channels: this.state.paginas.filter((p) => p.youtube?.canal).map((p) => p.youtube.canal),
        },
      }
    }
    if (path === '/api/youtube/history') {
      return { ok: true, data: this.state.youtubeHistory }
    }
    if (path === '/api/youtube/pending') {
      return { ok: true, data: this.state.youtubePending }
    }
    if (path === '/api/youtube/analytics') {
      return {
        ok: true,
        data: {
          total_views: 672000,
          total_subscribers: 188400,
          watch_hours: 14200,
          gains_subscribers: 6850,
        },
      }
    }
    if (path === '/api/youtube/analytics/refresh') {
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/youtube/assistant/history') {
      return { ok: true, data: this.state.youtubeChat }
    }
    if (path === '/api/youtube/assistant/clear') {
      this.state.youtubeChat = [getInitialState().youtubeChat[0]]
      this.save()
      return { ok: true, data: { ok: true } }
    }
    if (path === '/api/youtube/assistant/chat') {
      const msg = body?.message || ''
      const reply = `Gema-YouTube: Para optimizar tu próximo Short: Título con interrogación directa ("¿Sabías este truco?"), mini descripción de 2 líneas con enlaces al canal y etiquetas #Shorts #Tutorial.`
      const assistantMsg = { role: 'assistant', text: reply }
      this.state.youtubeChat.push({ role: 'user', text: msg })
      this.state.youtubeChat.push(assistantMsg)
      this.save()
      return { ok: true, data: { ok: true, response: assistantMsg } }
    }
    if (path === '/api/youtube/upload') {
      const jobId = `job_yt_${Date.now()}`
      return { ok: true, data: { ok: true, job_id: jobId } }
    }
    if (path.match(/\/api\/youtube\/jobs\//)) {
      return { ok: true, data: { ok: true, state: 'completado', progress: 100 } }
    }

    // Cache / Config
    if (path === '/api/cache/status') {
      return {
        ok: true,
        data: {
          configured: true,
          folder_name: 'YA PUBLICADOS',
          total_files: 24,
          total_size_bytes: 489201000,
        },
      }
    }
    if (path === '/api/cache/clear') {
      return { ok: true, data: { ok: true, message: 'Caché de Drive vaciado correctamente.' } }
    }

    // Publish form endpoint
    if (path === '/api/publish') {
      return {
        ok: true,
        data: {
          ok: true,
          message: 'Publicación enviada exitosamente a Facebook.',
          post_id: `pub_${Date.now()}`,
        },
      }
    }

    // Registro videos
    if (path === '/api/registro/videos') {
      return {
        ok: true,
        data: {
          total: this.state.publications.length,
          items: this.state.publications,
        },
      }
    }

    return null
  }
}

export const mockBackend = new MockBackend()

export function initMockFetchInterceptor() {
  const originalFetch = window.fetch
  window.fetch = async function (input, init) {
    const url = typeof input === 'string' ? input : input?.url || ''
    if (url.includes('/api/')) {
      const handled = mockBackend.handle(url, init)
      if (handled) {
        return new Response(JSON.stringify(handled.data), {
          status: handled.ok ? 200 : 400,
          headers: { 'Content-Type': 'application/json' },
        })
      }
    }
    return originalFetch.apply(this, arguments)
  }
}
