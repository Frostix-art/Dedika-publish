// Servicio simulado interactivo para todas las rutas /api/* de Dedika Studio Publisher
// Basado en el Plan de Mejora del 14/10/2026:
// - Fase 0: Red de seguridad y modo simulaciÃ³n DRY_RUN
// - Fase 1: Trabajos persistentes (jobs y job_steps) independientes y tolerantes a fallos
// - Fase 3 & 4: El cerebro de Gema y conversaciones mÃºltiples con memoria permanente
// - Fase 6: Centro de Salud y verificador de coherencia

const STORAGE_KEY = 'dedika_publisher_state_v4'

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
    dryRun: true, // Fase 0: Modo simulaciÃ³n activo por defecto para pruebas seguras
    currentUser: {
      username: 'tecate',
      display_name: 'Tecate',
      role: 'admin',
    },
    users: [
      { id: 1, username: 'tecate', display_name: 'Tecate', role: 'admin', active: true, created_at: '2026-10-14' },
      { id: 2, username: 'admin', display_name: 'Admin Dedika', password: 'admin', role: 'admin', active: true, created_at: '2026-09-01' },
      { id: 3, username: 'editor1', display_name: 'Carlos Editor', password: 'password', role: 'editor', active: true, created_at: '2026-09-15' },
    ],
    tokens: [
      { index: 1, name: 'Cine Express', ok: true, expires_in: 'Nunca (Token permanente)' },
      { index: 2, name: 'AsÃ­ Se Hace', ok: true, expires_in: 'Nunca (Token permanente)' },
      { index: 3, name: 'Ã‰TER: K-Pop Mexicano', ok: true, expires_in: 'Nunca (Token permanente)' },
      { index: 4, name: 'Dedika Studio', ok: true, expires_in: 'Nunca (Token permanente)' },
      { index: 6, name: 'Donde Quedo La Bolita', ok: true, expires_in: 'Nunca (Token permanente)' },
      { index: 7, name: 'La Receta del DÃ­a', ok: true, expires_in: 'Nunca (Token permanente)' },
    ],
    notes: [
      { id: 'n1', text: 'Las recetas de La Receta del DÃ­a se publican siempre en la tarde (14:30 a 16:30 hrs).', created_at: '2026-10-10' },
      { id: 'n2', text: 'AsÃ­ Se Hace mantiene 2 publicaciones diarias (1 Reel Facebook + 1 Short YouTube).', created_at: '2026-10-12' },
      { id: 'n3', text: 'TikTok se publica manualmente al mediodÃ­a (12:30 a 13:30 hrs).', created_at: '2026-10-13' },
      { id: 'n4', text: 'Minutos de publicaciÃ³n nunca redondos (ej. 14:37, 18:43) para mayor naturalidad.', created_at: '2026-10-14' },
    ],
    pagesHealth: [
      { name: 'AsÃ­ Se Hace', page_id: '101', days: 4, level: 'ok', label: 'Al dÃ­a', last_date: dPlus3, covered_days: 4, pending_stock: 8, days_needed: 0 },
      { name: 'Cine Express', page_id: '102', days: 2, level: 'warn', label: 'Requiere atenciÃ³n', last_date: dPlus1, covered_days: 2, pending_stock: 3, days_needed: 3 },
      { name: 'Ã‰TER: K-Pop Mexicano', page_id: '103', days: 5, level: 'ok', label: 'Al dÃ­a', last_date: dPlus3, covered_days: 5, pending_stock: 12, days_needed: 0 },
      { name: 'Dedika Studio', page_id: '104', days: 3, level: 'ok', label: 'Al dÃ­a', last_date: dPlus2, covered_days: 3, pending_stock: 6, days_needed: 1 },
      { name: 'Donde Quedo La Bolita', page_id: '106', days: 1, level: 'danger', label: 'CrÃ­tico', last_date: dPlus1, covered_days: 1, pending_stock: 2, days_needed: 4 },
      { name: 'La Receta del DÃ­a', page_id: '107', days: 4, level: 'ok', label: 'Al dÃ­a', last_date: dPlus3, covered_days: 4, pending_stock: 9, days_needed: 0 },
    ],
    accounts: [
      { id: '101', name: 'AsÃ­ Se Hace', token: true, category: 'Creator', access_expires: 'Nunca (permanente)' },
      { id: '102', name: 'Cine Express', token: true, category: 'Entertainment', access_expires: 'Nunca (permanente)' },
      { id: '103', name: 'Ã‰TER: K-Pop Mexicano', token: true, category: 'Music', access_expires: 'Nunca (permanente)' },
      { id: '104', name: 'Dedika Studio', token: true, category: 'Agency', access_expires: 'Nunca (permanente)' },
      { id: '106', name: 'Donde Quedo La Bolita', token: true, category: 'Viral', access_expires: 'Nunca (permanente)' },
      { id: '107', name: 'La Receta del DÃ­a', token: true, category: 'Food & Cooking', access_expires: 'Nunca (permanente)' },
    ],
    paginas: [
      {
        clave: 'asi_se_hace',
        nombre: 'AsÃ­ Se Hace',
        page_id: '101',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_101', nombre: 'AsÃ­ Se Hace Oficial', seguidores: 94500, avatar: null, necesita_reconectar: false }, sugerido: false },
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
        nombre: 'Ã‰TER: K-Pop Mexicano',
        page_id: '103',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_103', nombre: 'Ã‰TER K-Pop Music', seguidores: 48200, avatar: null, necesita_reconectar: false }, sugerido: false },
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
        nombre: 'La Receta del DÃ­a',
        page_id: '107',
        facebook: { conectado: true },
        youtube: { canal: { id: 'yt_107', nombre: 'La Receta del DÃ­a TV', seguidores: 63100, avatar: null, necesita_reconectar: false }, sugerido: false },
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
        page_name: 'AsÃ­ Se Hace',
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
        name: 'Avance rÃ¡pido: Estreno del fin de semana',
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
        page_name: 'AsÃ­ Se Hace',
        description: 'CÃ³mo sellar juntas de madera sin que se cuarteen con el tiempo. El truco del adhesivo con viruta fina.',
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
        description: 'Los 3 detalles ocultos que casi nadie notÃ³ en el trÃ¡iler final. FÃ­jate en el reflejo a los 0:24.',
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
        page_name: 'Ã‰TER: K-Pop Mexicano',
        description: 'CoreografÃ­a completa del nuevo single en versiÃ³n urbana. Â¿QuÃ© calificaciÃ³n le das del 1 al 10?',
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
        page_name: 'La Receta del DÃ­a',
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
        title: 'GuÃ­a rÃ¡pida: Truco para afilar brocas en 30 segundos',
        description: 'Ãngulo a 59 grados y uso de lima diamantada para perforar metal sin que patine.',
        file_name: 'brocas_59grados.mp4',
        status: 'pendiente',
        content_type: 'video',
        page_id: '101',
        page_name: 'AsÃ­ Se Hace',
        scheduled_at: null,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 48,
        created_at: dMinus1,
      },
      {
        id: 12,
        title: 'Top 5 pelÃ­culas de ciencia ficciÃ³n que predijeron la IA actual',
        description: 'Un anÃ¡lisis dinÃ¡mico de clÃ¡sicos de culto que acertaron punto por punto.',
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
        title: 'Ã‰TER: PrÃ¡ctica de armonÃ­as vocales y detrÃ¡s de micro',
        description: 'Momentos espontÃ¡neos durante la grabaciÃ³n en cabina.',
        file_name: 'eter_detras_cabina.mp4',
        status: 'pendiente',
        content_type: 'video',
        page_id: '103',
        page_name: 'Ã‰TER: K-Pop Mexicano',
        scheduled_at: null,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 39,
        created_at: dMinus3,
      },
      {
        id: 14,
        title: 'Pan rÃºstico de masa madre en sartÃ©n de hierro',
        description: 'Corteza crujiente y miga alveolada con fermentaciÃ³n de 24h.',
        file_name: 'pan_sarten_hierro.mp4',
        status: 'programado',
        content_type: 'video',
        page_id: '107',
        page_name: 'La Receta del DÃ­a',
        scheduled_at: `${dPlus2}T14:30:00Z`,
        archivo_local: true,
        en_otra_pc: false,
        duration_sec: 54,
        created_at: dMinus1,
      },
    ],
    // Fase 4: Nueva Gema con conversaciones guardadas estilo Gemini
    conversations: [
      {
        id: 'conv_default',
        title: 'Estrategia y plan multirred de hoy',
        created_at: new Date(now.getTime() - 7200000).toISOString(),
        updated_at: new Date(now.getTime() - 600000).toISOString(),
        messages: [
          {
            id: 'm_init',
            role: 'assistant',
            text: 'Â¡Hola! Soy **Gema**. Tu cerebro unificado para **Facebook**, **YouTube** y **TikTok**.\n\nHe analizado el semÃ¡foro de tus pÃ¡ginas, tus notas permanentes y el estado de la cola:\nâ€¢ **Donde Quedo La Bolita** estÃ¡ en estado crÃ­tico (solo 1 dÃ­a cubierto).\nâ€¢ **Cine Express** tiene 2 dÃ­as cubiertos.\nâ€¢ **AsÃ­ Se Hace** y **La Receta del DÃ­a** estÃ¡n al dÃ­a (4 dÃ­as cubiertos).\n\nÂ¿En quÃ© te apoyo hoy? Puedo proponerte un plan completo para hoy, revisar historias o armar la programaciÃ³n de maÃ±ana.',
            created_at: new Date(now.getTime() - 7200000).toISOString(),
          },
        ],
      },
      {
        id: 'conv_historias',
        title: 'RevisiÃ³n de historias y stock',
        created_at: new Date(now.getTime() - 86400000).toISOString(),
        updated_at: new Date(now.getTime() - 86400000).toISOString(),
        messages: [
          {
            id: 'm_hist_1',
            role: 'user',
            text: 'Â¿CÃ³mo estamos de historias para el fin de semana?',
            created_at: new Date(now.getTime() - 86400000).toISOString(),
          },
          {
            id: 'm_hist_2',
            role: 'assistant',
            text: 'Para el fin de semana tenemos 12 clips disponibles en el banco de historias reutilizables de Ã‰TER y 4 borradores de recetas listos. Recomiendo programar 2 por dÃ­a para mantener la audiencia activa antes de los Reels nocturnos.',
            created_at: new Date(now.getTime() - 86390000).toISOString(),
          },
        ],
      },
    ],
    currentConversationId: 'conv_default',

    // Fase 1: Trabajos en segundo plano persistentes
    jobs: [
      {
        id: 'job_hist_1',
        title: 'Lote de 3 videos: AsÃ­ Se Hace y Cine Express',
        type: 'plan_apply',
        status: 'completed',
        dry_run: true,
        created_at: new Date(now.getTime() - 14400000).toISOString(),
        updated_at: new Date(now.getTime() - 14300000).toISOString(),
        steps: [
          {
            id: 'step_1',
            video_title: 'GuÃ­a rÃ¡pida: Truco para afilar brocas en 30 segundos',
            red: 'facebook',
            pagina: 'AsÃ­ Se Hace',
            status: 'completed',
            message: 'Programado para 15:42 hrs (ID 101_88291)',
            attempts: 1,
          },
          {
            id: 'step_2',
            video_title: 'Afilado de brocas paso a paso (Shorts)',
            red: 'youtube',
            pagina: 'AsÃ­ Se Hace Oficial',
            status: 'completed',
            message: 'En cola de subida YouTube (ID yt_prog_99)',
            attempts: 1,
          },
          {
            id: 'step_3',
            video_title: 'Top 5 pelÃ­culas de ciencia ficciÃ³n',
            red: 'facebook',
            pagina: 'Cine Express',
            status: 'completed',
            message: 'Programado con Ã©xito para 18:43 hrs',
            attempts: 1,
          },
        ],
      },
    ],

    // Fase 0 & 6: BitÃ¡cora de salud y eventos recientes
    recentErrors: [
      {
        id: 'evt_1',
        timestamp: new Date(now.getTime() - 3600000).toISOString(),
        level: 'info',
        source: 'Verificador de Coherencia',
        message: 'AuditorÃ­a de integridad completada: 0 inconsistencias entre el registro maestro y las redes.',
      },
      {
        id: 'evt_2',
        timestamp: new Date(now.getTime() - 18000000).toISOString(),
        level: 'warning',
        source: 'Meta Graph API',
        message: 'Latencia temporal de respuesta en Facebook. El sistema esperÃ³ 10s y el reintento automÃ¡tico concluyÃ³ con Ã©xito.',
      },
      {
        id: 'evt_3',
        timestamp: new Date(now.getTime() - 86400000).toISOString(),
        level: 'info',
        source: 'Google Drive Almacenamiento',
        message: 'CachÃ© de descarga optimizada. Se depuraron 3 temporales antiguos (142 MB liberados).',
      },
    ],

    superHistory: [
      {
        role: 'assistant',
        text: 'Hola, soy Super Gema (ClÃ¡sica). Veo tus tres pÃ¡ginas y sus tres redes a la vez. Conozco el plan de actualizaciÃ³n (TikTok 1 al dÃ­a; Facebook y YouTube 2 al dÃ­a) y redacto yo los textos de cada publicaciÃ³n.',
      },
    ],
    assistantHistory: [
      {
        role: 'assistant',
        text: 'Â¡Hola! Soy Gema. Monitoreo tus pÃ¡ginas de Facebook y tu biblioteca de contenido lista para programar. Â¿En quÃ© te puedo apoyar hoy?',
      },
    ],
    tiktokChat: [
      {
        role: 'assistant',
        text: 'Â¡Hola! Soy Gema-TikTok. Te ayudo a revisar los clips pendientes para tus cuentas de TikTok.',
      },
    ],
    youtubeChat: [
      {
        role: 'assistant',
        text: 'Â¡Hola! Soy Gema-YouTube. Te asisto en la programaciÃ³n y optimizaciÃ³n de tÃ­tulos, descripciones y tags para tus canales.',
      },
    ],
    tiktokPending: [
      { file_name: 'truco_carpinteria_viral.mp4', size: '18.4 MB', duration: 42, open_id: 'tt_101' },
      { file_name: 'cine_teaser_reaccion.mp4', size: '24.1 MB', duration: 55, open_id: 'tt_102' },
      { file_name: 'eter_challenge_clip2.mp4', size: '16.8 MB', duration: 32, open_id: 'tt_103' },
    ],
    tiktokManual: [
      { clave: 'asi_se_hace', nombre: 'AsÃ­ Se Hace', archivo: 'truco_carpinteria_viral.mp4', estado: 'pendiente', fecha: todayStr },
      { clave: 'cine_express', nombre: 'Cine Express', archivo: 'cine_teaser_reaccion.mp4', estado: 'pendiente', fecha: todayStr },
      { clave: 'eter_kpop', nombre: 'Ã‰TER: K-Pop Mexicano', archivo: 'eter_challenge_clip2.mp4', estado: 'publicado', fecha: dMinus1 },
    ],
    youtubePending: [
      { file_name: 'tutorial_ensamble_cola_milano.mp4', title: 'CÃ³mo hacer ensamble de cola de milano a mano', size: '84 MB', channel_id: 'yt_101' },
      { file_name: 'analisis_fotografia_interstellar.mp4', title: 'La maestrÃ­a visual de Hoyte van Hoytema en Interstellar', size: '112 MB', channel_id: 'yt_102' },
    ],
    youtubeHistory: [
      { id: 'yh_1', title: 'Top 10 Herramientas indispensables para taller casero', channel_title: 'AsÃ­ Se Hace Oficial', published_at: `${dMinus2}T19:00:00Z`, views: 18400, likes: 1420 },
      { id: 'yh_2', title: 'Dune Parte 2: AnÃ¡lisis sin spoilers', channel_title: 'Cine Express Shorts', published_at: `${dMinus3}T21:00:00Z`, views: 42100, likes: 3890 },
    ],
    tiktokHistory: [
      { id: 'th_1', caption: 'El acabado perfecto con cera de abeja natural ðŸ #diy #woodworking', open_id: 'tt_101', account_name: '@asisehace.diy', published_at: `${dMinus1}T20:00:00Z`, views: 64200, likes: 8900 },
      { id: 'th_2', caption: 'Â¿ConocÃ­as este secreto de utilerÃ­a en Hollywood? ðŸŽ¬ðŸ¿ #cine #curiosidades', open_id: 'tt_102', account_name: '@cineexpress', published_at: `${dMinus2}T18:00:00Z`, views: 128400, likes: 16700 },
    ],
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

    // --- FASE 0 & 6: SALUD DEL SISTEMA Y RED DE SEGURIDAD ---
    if (path === '/api/salud') {
      return {
        ok: true,
        data: {
          dry_run: this.state.dryRun,
          status: this.state.tokens.every((t) => t.ok) ? 'ok' : 'alerta',
          tokens: this.state.tokens,
          drive: {
            connected: true,
            folder: 'YA PUBLICADOS (Drive)',
            cache_files: 24,
            cache_size_mb: 466.5,
            status: 'Saludable',
          },
          youtube: {
            connected_channels: this.state.paginas.filter((p) => p.youtube?.canal).length,
            quota_used: 1600,
            quota_total: 10000,
            quota_percent: 16,
            reset_in: '7h 14m',
          },
          tiktok: {
            connected_accounts: this.state.paginas.filter((p) => p.tiktok?.cuenta).length,
            pending_manual: this.state.tiktokManual.filter((t) => t.estado === 'pendiente').length,
          },
          jobs_summary: {
            total: this.state.jobs.length,
            running: this.state.jobs.filter((j) => j.status === 'running').length,
            completed: this.state.jobs.filter((j) => j.status === 'completed').length,
            failed: this.state.jobs.filter((j) => j.status === 'failed').length,
          },
          recent_events: this.state.recentErrors,
          coherence: {
            last_check: new Date().toISOString(),
            status: 'Sin discrepancias',
            checked_tables: ['reg_videos', 'media_library', 'publications', 'youtube_queue'],
            conflicts: 0,
          },
        },
      }
    }

    if (path === '/api/salud/toggle-dry-run') {
      this.state.dryRun = !this.state.dryRun
      this.state.recentErrors.unshift({
        id: `evt_${Date.now()}`,
        timestamp: new Date().toISOString(),
        level: this.state.dryRun ? 'info' : 'warning',
        source: 'ConfiguraciÃ³n',
        message: this.state.dryRun
          ? 'Modo simulaciÃ³n DRY_RUN ACTIVADO. Las acciones no tocarÃ¡n las redes en vivo.'
          : 'Modo simulaciÃ³n DRY_RUN DESACTIVADO. La app publicarÃ¡ en redes reales al confirmar.',
      })
      this.save()
      return { ok: true, data: { dry_run: this.state.dryRun } }
    }

    if (path === '/api/salud/run-coherence-check') {
      const entry = {
        id: `evt_${Date.now()}`,
        timestamp: new Date().toISOString(),
        level: 'info',
        source: 'Verificador de Coherencia',
        message: 'VerificaciÃ³n manual ejecutada: Estado sincronizado entre reg_videos, biblioteca y publicaciones.',
      }
      this.state.recentErrors.unshift(entry)
      this.save()
      return { ok: true, data: { ok: true, message: 'VerificaciÃ³n de coherencia completada: 0 conflictos.' } }
    }

    // --- FASE 3 & 4: NUEVA GEMA (CONVERSACIONES Y MEMORIA PERMANENTE) ---
    if (path === '/api/gema/conversations') {
      if (method === 'GET') {
        return {
          ok: true,
          data: {
            conversations: this.state.conversations.map((c) => ({
              id: c.id,
              title: c.title,
              created_at: c.created_at,
              updated_at: c.updated_at,
              message_count: c.messages.length,
            })),
            current_id: this.state.currentConversationId,
          },
        }
      }
      if (method === 'POST') {
        const id = `conv_${Date.now()}`
        const newConv = {
          id,
          title: body?.title || 'Nueva conversaciÃ³n',
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
          messages: [
            {
              id: `m_${Date.now()}`,
              role: 'assistant',
              text: 'Hola, soy **Gema**. Tengo presentes tus reglas de publicaciÃ³n y el estado en vivo de tus pÃ¡ginas. Â¿QuÃ© planeamos hoy?',
              created_at: new Date().toISOString(),
            },
          ],
        }
        this.state.conversations.unshift(newConv)
        this.state.currentConversationId = id
        this.save()
        return { ok: true, data: newConv }
      }
    }

    if (path.match(/\/api\/gema\/conversations\/[a-zA-Z0-9_-]+$/)) {
      const id = path.split('/')[4]
      const conv = this.state.conversations.find((c) => c.id === id)
      if (method === 'GET') {
        if (!conv) return { ok: false, data: { error: 'ConversaciÃ³n no encontrada' } }
        this.state.currentConversationId = id
        this.save()
        return { ok: true, data: conv }
      }
      if (method === 'DELETE') {
        this.state.conversations = this.state.conversations.filter((c) => c.id !== id)
        if (this.state.currentConversationId === id) {
          this.state.currentConversationId = this.state.conversations[0]?.id || null
        }
        this.save()
        return { ok: true, data: { ok: true } }
      }
    }

    if (path.match(/\/api\/gema\/conversations\/[a-zA-Z0-9_-]+\/rename/)) {
      const id = path.split('/')[4]
      const conv = this.state.conversations.find((c) => c.id === id)
      if (conv && body?.title) {
        conv.title = body.title
        this.save()
      }
      return { ok: true, data: { ok: true, title: conv?.title } }
    }

    // Enviar mensaje a la conversaciÃ³n de Gema
    if (path.match(/\/api\/gema\/conversations\/[a-zA-Z0-9_-]+\/message/)) {
      const convId = path.split('/')[4]
      const conv = this.state.conversations.find((c) => c.id === convId) || this.state.conversations[0]
      const userText = (body?.message || '').trim()
      const nowMs = Date.now()

      // Registrar mensaje del usuario
      conv.messages.push({
        id: `usr_${nowMs}`,
        role: 'user',
        text: userText,
        created_at: new Date().toISOString(),
      })

      // Generar tÃ­tulo automÃ¡tico si es el segundo mensaje
      if (conv.messages.length === 2) {
        conv.title = userText.slice(0, 36) + (userText.length > 36 ? 'â€¦' : '')
      }

      // Analizar intenciÃ³n y reglas
      let replyText = ''
      let planObj = null
      let cancelObj = null
      let noteLearned = null
      const lower = userText.toLowerCase()

      // 1. DetecciÃ³n de aprendizaje de notas permanentes (Fase 3.4)
      if (lower.startsWith('recuerda que') || lower.startsWith('aprende que') || lower.includes('siempre debes')) {
        const cleanNote = userText.replace(/^(recuerda que|aprende que|siempre debes)\s*/i, '').trim()
        noteLearned = { id: `n_${Date.now()}`, text: cleanNote, created_at: new Date().toISOString().slice(0, 10) }
        this.state.notes.push(noteLearned)
        replyText = `He guardado esta nueva regla en mi memoria permanente:\n\n> Â«${cleanNote}Â»\n\nA partir de ahora la tendrÃ© en cuenta en todas las sugerencias y planes de publicaciÃ³n.`
      }
      // 2. Â¿QuÃ© falta publicar o plan de hoy?
      else if (lower.includes('falta') || lower.includes('hago hoy') || lower.includes('donde') || lower.includes('dÃ³nde') || lower.includes('hoy') || lower.includes('plan')) {
        const nextTimeFb = new Date(nowMs + 7200000).toISOString().slice(11, 16)
        const nextTimeYt = new Date(nowMs + 10800000).toISOString().slice(11, 16)
        const nextDate = new Date(nowMs + 86400000).toISOString().slice(0, 10)

        planObj = {
          plan_id: `plan_${nowMs}`,
          summary: 'Plan multirred propuesto segÃºn tus reglas y el semÃ¡foro de dÃ­as cubiertos',
          dry_run: this.state.dryRun,
          steps: [
            {
              id: 'st_1',
              red: 'facebook',
              pagina: 'AsÃ­ Se Hace',
              page_id: '101',
              title: 'GuÃ­a rÃ¡pida: Truco para afilar brocas en 30 segundos',
              description: 'Ãngulo a 59 grados y uso de lima diamantada para perforar metal sin que patine. #herramientas #taller #diy',
              content_type: 'video',
              scheduled_at: `${new Date().toISOString().slice(0, 10)}T${nextTimeFb}:00Z`,
              collab_page_name: 'Dedika Studio',
            },
            {
              id: 'st_2',
              red: 'youtube',
              pagina: 'AsÃ­ Se Hace Oficial',
              page_id: 'yt_101',
              title: 'Afila tus brocas como profesional (TÃ©cnica tradicional)',
              description: 'El mÃ©todo rÃ¡pido de taller para no quemar el filo al taladrar hierro.',
              tags: ['diy', 'taller', 'carpinteria', 'herramientas'],
              privacy: 'public',
              scheduled_at: `${new Date().toISOString().slice(0, 10)}T${nextTimeYt}:00Z`,
            },
            {
              id: 'st_3',
              red: 'tiktok',
              pagina: '@asisehace.diy',
              title: 'Mini tutorial: Ã¡ngulo perfecto para brocas gastadas',
              archivo: 'truco_carpinteria_viral.mp4',
              manual_reminder: true,
              scheduled_at: `${new Date().toISOString().slice(0, 10)}T13:17:00Z`,
            },
            {
              id: 'st_4',
              red: 'facebook',
              pagina: 'La Receta del DÃ­a',
              page_id: '107',
              title: 'Salsa verde cremosa taquera SIN aguacate',
              description: 'El emulsionado secreto de calabacita y chile jalapeÃ±o que usan las mejores taquerÃ­as. #recetas #cocina #salsas',
              content_type: 'video',
              scheduled_at: `${new Date().toISOString().slice(0, 10)}T15:43:00Z`,
            },
          ],
        }

        replyText = `He elaborado una propuesta completa equilibrando tus pÃ¡ginas:\n\n` +
          `â€¢ **AsÃ­ Se Hace**: Reel con invitaciÃ³n de colaboraciÃ³n a *Dedika Studio* y su versiÃ³n en Shorts para YouTube.\n` +
          `â€¢ **TikTok**: Recordatorio manual para @asisehace.diy a las 13:17 hrs.\n` +
          `â€¢ **La Receta del DÃ­a**: Reel programado a las 15:43 hrs respetando tu regla de tarde.\n\n` +
          `Puedes **editar los tÃ­tulos y descripciones directamente en la tarjeta** antes de confirmar. Pulsa el botÃ³n cuando estÃ©s de acuerdo.`
      }
      // 3. Cancelar publicaciones programadas
      else if (lower.includes('cancela') || lower.includes('cancelar') || lower.includes('borra programado')) {
        cancelObj = {
          cancel_id: `canc_${nowMs}`,
          summary: 'Propuesta de cancelaciÃ³n de publicaciones agendadas',
          items: [
            {
              id: 'canc_1',
              title: 'Top 5 pelÃ­culas de ciencia ficciÃ³n',
              red: 'facebook',
              pagina: 'Cine Express',
              scheduled_at: 'MaÃ±ana a las 18:00 hrs',
            },
            {
              id: 'canc_2',
              title: 'Pan rÃºstico en sartÃ©n de hierro',
              red: 'facebook',
              pagina: 'La Receta del DÃ­a',
              scheduled_at: 'Pasado maÃ±ana a las 14:30 hrs',
            },
          ],
        }
        replyText = `He localizado 2 publicaciones programadas en cola. Revisa la lista y confirma la cancelaciÃ³n si deseas removerlas de la programaciÃ³n:`
      }
      // 4. Â¿QuÃ© fallÃ³? o reporte de salud
      else if (lower.includes('fallÃ³') || lower.includes('fallo') || lower.includes('error') || lower.includes('ayer')) {
        replyText = `RevisiÃ³n del registro de eventos recientes:\n\n` +
          `â€¢ **Ãšltimo lote (3 videos)**: Completado con 100% de Ã©xito en modo simulaciÃ³n.\n` +
          `â€¢ **Facebook Graph API**: Hubo una latencia leve hace unas horas, pero el reintento automÃ¡tico lo resolviÃ³ sin intervenciÃ³n.\n` +
          `â€¢ **Cuentas y tokens**: Las 6 pÃ¡ginas principales tienen tokens permanentes activos.\n` +
          `â€¢ **Cuota YouTube**: 16% consumida (8,400 unidades disponibles hoy).\n\n` +
          `El sistema se encuentra en estado Ã³ptimo.`
      }
      // 5. Respuesta conversacional general
      else {
        replyText = `Entendido: "${userText}". Veo que tienes ${this.state.notes.length} reglas permanentes activas y el modo ${this.state.dryRun ? 'SIMULACIÃ“N (DRY_RUN)' : 'PRODUCCIÃ“N EN VIVO'} configurado.\n\nÂ¿Quieres que preparemos un plan para alguna red en particular, o revisemos el stock de videos pendientes?`
      }

      const assistantMsg = {
        id: `asst_${Date.now()}`,
        role: 'assistant',
        text: replyText,
        plan: planObj,
        cancel: cancelObj,
        note_learned: noteLearned,
        created_at: new Date().toISOString(),
      }

      conv.messages.push(assistantMsg)
      conv.updated_at = new Date().toISOString()
      this.save()

      return {
        ok: true,
        data: {
          conversation_id: conv.id,
          message: assistantMsg,
        },
      }
    }

    // Notas permanentes de Gema (Fase 3.4)
    if (path === '/api/gema/notes') {
      if (method === 'GET') {
        return { ok: true, data: this.state.notes }
      }
      if (method === 'POST') {
        const newNote = {
          id: `n_${Date.now()}`,
          text: body?.text || '',
          created_at: new Date().toISOString().slice(0, 10),
        }
        this.state.notes.unshift(newNote)
        this.save()
        return { ok: true, data: newNote }
      }
    }
    if (path.match(/\/api\/gema\/notes\/[a-zA-Z0-9_-]+$/) && method === 'DELETE') {
      const id = path.split('/')[4]
      this.state.notes = this.state.notes.filter((n) => n.id !== id)
      this.save()
      return { ok: true, data: { ok: true } }
    }

    // --- FASE 1: TRABAJOS EN SEGUNDO PLANO (JOBS & JOB_STEPS PERSISTENTES) ---
    if (path === '/api/jobs') {
      return { ok: true, data: this.state.jobs }
    }

    if (path.match(/\/api\/jobs\/[a-zA-Z0-9_-]+$/)) {
      const id = path.split('/')[3]
      const job = this.state.jobs.find((j) => j.id === id)
      if (!job) return { ok: false, data: { error: 'Trabajo no encontrado' } }
      return { ok: true, data: job }
    }

    // Reintentar un paso individual que fallÃ³ (Fase 1.3: un fallo no tumba el lote)
    if (path.match(/\/api\/jobs\/[a-zA-Z0-9_-]+\/retry-step/)) {
      const jobId = path.split('/')[3]
      const stepId = body?.step_id
      const job = this.state.jobs.find((j) => j.id === jobId)
      if (job) {
        const step = job.steps.find((s) => s.id === stepId)
        if (step) {
          step.status = 'publishing'
          step.attempts = (step.attempts || 1) + 1
          step.error = null
          this.save()

          setTimeout(() => {
            step.status = 'completed'
            step.message = 'Reintento completado con Ã©xito.'
            if (job.steps.every((s) => s.status === 'completed')) {
              job.status = 'completed'
            }
            this.save()
          }, 1500)
        }
      }
      return { ok: true, data: { ok: true, job } }
    }

    // Confirmar y aplicar plan multirred de Gema en segundo plano (Fase 1.1)
    if (path === '/api/gema/apply-plan') {
      const plan = body?.plan
      const jobId = `job_${Date.now()}`
      const isDry = this.state.dryRun

      const steps = (plan?.steps || []).map((st, idx) => ({
        id: `step_${idx + 1}`,
        video_title: st.title || st.archivo || `Video #${idx + 1}`,
        red: st.red,
        pagina: st.pagina,
        status: idx === 0 ? 'validating' : 'pending',
        message: idx === 0 ? 'Descargando y verificando archivo de Driveâ€¦' : 'En cola de ejecuciÃ³n',
        attempts: 1,
        error: null,
      }))

      const newJob = {
        id: jobId,
        title: plan?.summary || 'EjecuciÃ³n de plan multirred',
        type: 'plan_apply',
        status: 'running',
        dry_run: isDry,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        steps,
      }

      this.state.jobs.unshift(newJob)
      this.save()

      // Simular progreso en segundo plano paso a paso
      // Incluso si la pestaÃ±a se refresca, el trabajo sigue vivo en state/localStorage
      let currentStepIdx = 0
      const runInterval = setInterval(() => {
        if (!newJob || currentStepIdx >= steps.length) {
          clearInterval(runInterval)
          if (newJob) {
            newJob.status = newJob.steps.some((s) => s.status === 'error') ? 'warning' : 'completed'
            newJob.updated_at = new Date().toISOString()
            this.save()
          }
          return
        }

        const step = steps[currentStepIdx]
        if (step.status === 'validating') {
          step.status = 'publishing'
          step.message = isDry
            ? `Simulando llamada a API de ${step.red} (DRY_RUN)...`
            : `Publicando video en ${step.red}...`
          this.save()
        } else if (step.status === 'publishing') {
          step.status = 'completed'
          step.message = isDry
            ? `Validado con Ã©xito [SimulaciÃ³n DRY_RUN]. Registro anotado.`
            : `Publicado y sincronizado con Ã©xito.`
          currentStepIdx++
          if (currentStepIdx < steps.length) {
            steps[currentStepIdx].status = 'validating'
            steps[currentStepIdx].message = 'Validando formato y duraciÃ³n...'
          }
          this.save()
        } else if (step.status === 'pending') {
          step.status = 'validating'
          step.message = 'Iniciando verificaciÃ³n de video...'
          this.save()
        }
      }, 1200)

      return {
        ok: true,
        data: {
          ok: true,
          job_id: jobId,
          message: isDry
            ? 'Trabajo iniciado en modo simulaciÃ³n (DRY_RUN).'
            : 'Trabajo iniciado en segundo plano.',
        },
      }
    }

    // Confirmar cancelaciÃ³n en segundo plano (Fase 1.2)
    if (path === '/api/gema/apply-cancel') {
      const cancelId = body?.cancel_id
      return {
        ok: true,
        data: {
          ok: true,
          message: 'Se cancelaron las publicaciones programadas y se actualizÃ³ el calendario.',
        },
      }
    }

    // --- RUTAS PREVIAS PRESERVADAS (COMPATIBILIDAD CON TODAS LAS PANTALLAS) ---

    // Auth
    if (path === '/api/auth/me') {
      return { ok: true, data: { authenticated: true, needs_setup: false, user: this.state.currentUser } }
    }
    if (path === '/api/auth/login') {
      const uname = (body?.username || '').trim().toLowerCase()
      const found = this.state.users.find((x) => x.username.toLowerCase() === uname)
      const u = found || {
        username: body?.username || 'tecate',
        display_name: body?.username === 'tecate' ? 'Tecate' : body?.username || 'Usuario',
        role: 'admin',
      }
      this.state.currentUser = { username: u.username, display_name: u.display_name, role: u.role }
      this.save()
      return { ok: true, data: { ok: true, authenticated: true, user: this.state.currentUser } }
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
      return { ok: true, data: { ok: true, message: 'ContraseÃ±a restablecida con Ã©xito.' } }
    }
    if (path === '/api/auth/password') {
      return { ok: true, data: { ok: true, message: 'ContraseÃ±a actualizada.' } }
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
      return { ok: true, data: { ok: true, message: 'Publicando historias en segundo planoâ€¦' } }
    }
    if (path === '/api/stories/overdue/discard') {
      this.state.overdueStories = []
      this.save()
      return { ok: true, data: { ok: true, message: 'Historias vencidas descartadas con Ã©xito.' } }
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

    // Super Gema ClÃ¡sica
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
      const msg = body?.message || ''
      const assistantMsg = {
        role: 'assistant',
        text: `Super Gema (ClÃ¡sica): ProcesÃ© tu consulta sobre "${msg}". Se recomienda dar prioridad a las pÃ¡ginas con menos de 3 dÃ­as de cobertura.`,
      }
      this.state.superHistory.push({ role: 'user', text: msg })
      this.state.superHistory.push(assistantMsg)
      this.save()
      return { ok: true, data: { ok: true, response: assistantMsg } }
    }
    if (path === '/api/super/tiktok-done') {
      const { clave, archivo } = body || {}
      const item = this.state.tiktokManual.find((x) => x.clave === clave && x.archivo === archivo)
      if (item) item.estado = 'publicado'
      this.save()
      return { ok: true, data: { ok: true } }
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
            { id: 'cal_1', title: 'Top 5 pelÃ­culas de ciencia ficciÃ³n', red: 'facebook', page_name: 'Cine Express', scheduled_at: d1, status: 'programado', content_type: 'video', description: 'Reel con recomendaciones' },
            { id: 'cal_2', title: 'Afilado de herramientas en taller', red: 'youtube', page_name: 'AsÃ­ Se Hace Oficial', scheduled_at: d2, status: 'programado', content_type: 'video', description: 'Short didÃ¡ctico' },
            { id: 'cal_3', title: 'Pan rÃºstico en sartÃ©n de hierro', red: 'facebook', page_name: 'La Receta del DÃ­a', scheduled_at: d3, status: 'programado', content_type: 'video', description: 'Receta paso a paso' },
            { id: 'cal_4', title: 'Ã‰ter reto de baile urbano', red: 'tiktok', page_name: 'Ã‰TER: K-Pop Mexicano', scheduled_at: dPast, status: 'publicado', content_type: 'video', description: 'Video musical' },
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
            { title: 'Cine Express - Secretos de ProducciÃ³n', red: 'youtube', views: 89000, engagement: 6400, date: '2026-10-11' },
            { title: 'AsÃ­ Se Hace - Restaurar Mesa Antigua', red: 'facebook', views: 76500, engagement: 5800, date: '2026-10-09' },
            { title: 'Ã‰ter Dance Challenge #4', red: 'tiktok', views: 142000, engagement: 18400, date: '2026-10-13' },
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
            title: p.description.slice(0, 45) + 'â€¦',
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
              { id: 'st_2', page_name: 'AsÃ­ Se Hace', reach: 4100, views: 5600, replies: 52, shares: 20, published_at: new Date(Date.now() - 72000000).toISOString() },
            ],
          },
        },
      }
    }
    if (path === '/api/analytics/refresh') {
      return { ok: true, data: { ok: true, message: 'EstadÃ­sticas actualizadas con Ã©xito.' } }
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
              page_name: 'AsÃ­ Se Hace',
              followers: 84200,
              series,
              totals: { reach: 142000, views: 189000, new_followers: 1840, lost_followers: 210, engagements: 16800 },
              best_times: { hours: [14, 18, 20], days: ['MiÃ©rcoles', 'Viernes', 'Domingo'] },
              audience: { top_cities: [{ city: 'Ciudad de MÃ©xico', percent: 28 }, { city: 'Guadalajara', percent: 14 }, { city: 'Monterrey', percent: 11 }] },
            },
            {
              page_id: '102',
              page_name: 'Cine Express',
              followers: 112000,
              series: series.map((s) => ({ ...s, followers: s.followers + 28000 })),
              totals: { reach: 210000, views: 275000, new_followers: 2450, lost_followers: 320, engagements: 28400 },
              best_times: { hours: [12, 17, 21], days: ['Jueves', 'SÃ¡bado', 'Domingo'] },
              audience: { top_cities: [{ city: 'Ciudad de MÃ©xico', percent: 32 }, { city: 'BogotÃ¡', percent: 12 }, { city: 'Lima', percent: 10 }] },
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
          summary: 'El ecosistema multirred muestra una tracciÃ³n sÃ³lida en contenidos de formato corto (menos de 60s). Facebook destaca en retenciÃ³n y comentarios constructivos, mientras que TikTok y YouTube impulsan el descubrimiento masivo de nuevos seguidores.',
          kpis: [
            { label: 'Alcance acumulado', value: '1.88M', change: '+18.4%' },
            { label: 'Reproducciones totales', value: '2.1M', change: '+24.1%' },
            { label: 'Nuevos seguidores', value: '+23,370', change: '+12.6%' },
            { label: 'Tasa de interacciÃ³n', value: '7.8%', change: '+0.9%' },
          ],
          sections: [
            {
              title: 'Rendimiento por formato',
              text: 'Los Reels de proceso y tutoriales prÃ¡cticos superan en un 42% el promedio de vistas. Se recomienda priorizar ganchos visuales claros en los primeros 3 segundos.',
            },
            {
              title: 'Horarios Ã³ptimos de publicaciÃ³n',
              text: 'El mayor pico de audiencia se concentra de 18:00 a 21:00 horas (hora central), con un segundo pico secundario a las 13:00 horas.',
            },
            {
              title: 'Sinergia entre redes',
              text: 'Las publicaciones que enlazan Reels en Facebook con Shorts en YouTube logran un 28% mÃ¡s de retenciÃ³n promedio.',
            },
          ],
          recommendations: [
            'Aumentar frecuencia de historias interactivas (encuestas y preguntas) en Facebook para calentar el algoritmo antes de los Reels principales.',
            'Enlazar y sincronizar videos de YouTube Shorts con llamadas a la acciÃ³n claras para suscribirse al canal.',
            'Mantener el ritmo mÃ­nimo de 1 video diario en TikTok y 2 publicaciones diarias en Facebook y YouTube.',
          ],
          caveats: 'Las mÃ©tricas de historias tienen una ventana de mediciÃ³n de 24 horas y reflejan Ãºnicamente datos consolidados.',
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
          headline: 'TikTok: Alto potencial de viralizaciÃ³n en trends y ganchos de 2 segundos',
          summary: 'La cuenta @cineexpress mantiene la mayor tasa de interacciÃ³n por video, mientras que @asisehace.diy tiene un crecimiento orgÃ¡nico de seguidores acelerado.',
          kpis: [
            { label: 'Vistas totales', value: '943K', change: '+31.2%' },
            { label: 'Likes recibidos', value: '89.4K', change: '+22.0%' },
            { label: 'Nuevos seguidores', value: '+12.4K', change: '+18.5%' },
          ],
          recommendations: [
            'Aprovechar audios en tendencia en las primeras 48 horas de su lanzamiento.',
            'Mantener la ediciÃ³n Ã¡gil con cambios de toma cada 2.5 segundos.',
          ],
        },
      }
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
      return { ok: true, data: { ok: true, message: 'CachÃ© de Drive vaciado correctamente.' } }
    }

    // Publish form endpoint
    if (path === '/api/publish') {
      return {
        ok: true,
        data: {
          ok: true,
          message: 'PublicaciÃ³n enviada exitosamente a Facebook.',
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

// Los datos simulados SOLO se usan si se compila con VITE_USE_MOCK=true.
// Por defecto (producciÃ³n y uso real) todo va al backend de verdad.
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'

export async function appFetch(input, init) {
  const url = typeof input === 'string' ? input : input?.url || ''
  if (USE_MOCK && url.includes('/api/')) {
    const handled = mockBackend.handle(url, init)
    if (handled) {
      return new Response(JSON.stringify(handled.data), {
        status: handled.ok ? 200 : 400,
        headers: { 'Content-Type': 'application/json' },
      })
    }
  }
  return window.fetch(input, init)
}

export function initMockFetchInterceptor() {
  if (!USE_MOCK) return
  try {
    Object.defineProperty(window, 'fetch', {
      value: appFetch,
      writable: true,
      configurable: true,
    })
  } catch {
    // If window.fetch has only a getter or is sealed by the iframe container,
    // appFetch is directly bound in modules.
  }
}

