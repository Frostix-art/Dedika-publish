"""Base de datos: Postgres (Railway). SQL simple y portable, con %s como marca de parametro.

En produccion siempre es Postgres (DATABASE_URL). Para las pruebas automaticas se puede pasar
sqlite_path=... a Database(); la app nunca lo usa por su cuenta.
Los ids son texto (uuid) generados aqui: no hay seriales ni SQL propio de un motor.
Las fechas son texto ISO en UTC (se comparan bien como texto).
"""
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

ESQUEMA = (
    """CREATE TABLE IF NOT EXISTS usuarios (
        id TEXT PRIMARY KEY,
        google_sub TEXT NOT NULL UNIQUE,
        email TEXT NOT NULL UNIQUE,
        nombre TEXT,
        foto TEXT,
        rol TEXT NOT NULL DEFAULT 'miembro',
        estado TEXT NOT NULL DEFAULT 'activo',
        creado TEXT NOT NULL,
        ultimo_acceso TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS sesiones (
        token_hash TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        creada TEXT NOT NULL,
        vence TEXT NOT NULL,
        ip TEXT,
        agente TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS sesiones_usuario ON sesiones (usuario_id)",
    """CREATE TABLE IF NOT EXISTS grupos (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        nombre TEXT NOT NULL,
        redes TEXT NOT NULL,
        creado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS grupos_usuario ON grupos (usuario_id)",
    """CREATE TABLE IF NOT EXISTS claves (
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        servicio TEXT NOT NULL,
        valor_enc TEXT NOT NULL,
        ultimos4 TEXT NOT NULL,
        actualizado TEXT NOT NULL,
        PRIMARY KEY (usuario_id, servicio)
    )""",
    # Preferencias simples por usuario (por ejemplo, si la voz esta activa).
    """CREATE TABLE IF NOT EXISTS preferencias (
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        clave TEXT NOT NULL,
        valor TEXT NOT NULL,
        PRIMARY KEY (usuario_id, clave)
    )""",
    # Memoria permanente de Gema: reglas que cada usuario le pidio recordar ("recuerda que ...").
    """CREATE TABLE IF NOT EXISTS gema_notas (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        texto TEXT NOT NULL,
        creada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS gema_notas_usuario ON gema_notas (usuario_id, creada)",
    # Conversaciones con Gemini (historial por usuario).
    """CREATE TABLE IF NOT EXISTS conversaciones (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        titulo TEXT NOT NULL,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS conversaciones_usuario ON conversaciones (usuario_id, actualizada)",
    """CREATE TABLE IF NOT EXISTS mensajes (
        id TEXT PRIMARY KEY,
        conversacion_id TEXT NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
        rol TEXT NOT NULL,
        texto TEXT NOT NULL,
        creado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS mensajes_conversacion ON mensajes (conversacion_id, creado)",
    # Drive de cada grupo: una cuenta de Google por grupo. El permiso de renovacion va cifrado; solo se guardan ids, no archivos.
    """CREATE TABLE IF NOT EXISTS drive_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        email TEXT NOT NULL,
        refresh_enc TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'conectado',
        root_id TEXT NOT NULL,
        publicados_id TEXT NOT NULL,
        conectado TEXT NOT NULL,
        verificado TEXT
    )""",
    # Pagina de Facebook de cada grupo: ID + token de la pagina. El token va cifrado; nunca se devuelve completo.
    """CREATE TABLE IF NOT EXISTS facebook_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        pagina_id TEXT NOT NULL,
        nombre TEXT NOT NULL,
        nombre_fb TEXT,
        token_enc TEXT NOT NULL,
        ultimos4 TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'conectado',
        conectado TEXT NOT NULL,
        verificado TEXT
    )""",
    # YouTube de cada grupo: un canal por grupo. El permiso de renovacion va cifrado; solo se guardan ids y datos publicos del canal.
    """CREATE TABLE IF NOT EXISTS youtube_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        canal_id TEXT NOT NULL,
        titulo TEXT NOT NULL,
        usuario TEXT,
        refresh_enc TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'conectado',
        conectado TEXT NOT NULL,
        verificado TEXT
    )""",
    # TikTok de cada grupo: una cuenta por grupo, con la API key de BulkPublish cifrada (y su huella para no repetirla).
    # La foto de perfil la pone la persona (BulkPublish no la entrega): data URL pequeno.
    """CREATE TABLE IF NOT EXISTS tiktok_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        canal_id TEXT NOT NULL,
        usuario TEXT,
        key_enc TEXT NOT NULL,
        key_hash TEXT NOT NULL,
        ultimos4 TEXT NOT NULL,
        foto TEXT,
        estado TEXT NOT NULL DEFAULT 'conectado',
        conectado TEXT NOT NULL,
        verificado TEXT
    )""",
    # Publicaciones de TikTok por grupo. La programacion es LOCAL: solo vive aqui hasta su hora; recien entonces se baja el
    # video de Drive y se sube a BulkPublish. programada_para y dia van en hora local (APP_TZ); creada/actualizada en UTC.
    """CREATE TABLE IF NOT EXISTS tiktok_posts (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        caption TEXT NOT NULL DEFAULT '',
        privacy TEXT NOT NULL,
        programada_para TEXT NOT NULL,
        dia TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        bp_post_id TEXT,
        url TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL,
        publicada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS tiktok_posts_grupo ON tiktok_posts (grupo_id, programada_para)",
    "CREATE INDEX IF NOT EXISTS tiktok_posts_estado ON tiktok_posts (estado, programada_para)",
    # Publicaciones de YouTube por grupo. Igual que TikTok, la programacion es LOCAL: el video solo sale de Drive a su hora.
    # No hay limite de una por dia (eso es de TikTok); YouTube solo tiene la cuota diaria del proyecto.
    """CREATE TABLE IF NOT EXISTS youtube_posts (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        titulo TEXT NOT NULL,
        descripcion TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '',
        privacidad TEXT NOT NULL,
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        video_id TEXT,
        url TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL,
        publicada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS youtube_posts_grupo ON youtube_posts (grupo_id, programada_para)",
    "CREATE INDEX IF NOT EXISTS youtube_posts_estado ON youtube_posts (estado, programada_para)",
    # Reels de Facebook programados o publicados desde la app (misma logica que youtube_posts).
    """CREATE TABLE IF NOT EXISTS facebook_posts (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        descripcion TEXT NOT NULL DEFAULT '',
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        video_id TEXT,
        url TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL,
        publicada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS facebook_posts_grupo ON facebook_posts (grupo_id, programada_para)",
    "CREATE INDEX IF NOT EXISTS facebook_posts_estado ON facebook_posts (estado, programada_para)",
    # Publicaciones hechas con TikTok OFICIAL (Direct Post): se guarda el publish_id para poder consultar despues su estado.
    # Se borran al desconectar la cuenta.
    """CREATE TABLE IF NOT EXISTS tiktok_oficial_posts (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        open_id TEXT NOT NULL,
        publish_id TEXT NOT NULL,
        archivo_id TEXT NOT NULL DEFAULT '',
        archivo TEXT NOT NULL DEFAULT '',
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        video_id TEXT,
        creada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS tiktok_oficial_posts_grupo ON tiktok_oficial_posts (grupo_id, programada_para)",
    # Historias de Facebook (foto o video) del BANCO DE HISTORIAS. El clip no se mueve ni se marca: solo no se repite mientras tenga una
    # historia activa. estado: programado | subiendo | publicado | fallido | sin_confirmar | vencido | cancelado
    """CREATE TABLE IF NOT EXISTS facebook_historias (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        tipo TEXT NOT NULL,
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        post_id TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL,
        publicada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS facebook_historias_grupo ON facebook_historias (grupo_id, programada_para)",
    "CREATE INDEX IF NOT EXISTS facebook_historias_estado ON facebook_historias (estado, programada_para)",
    # Imagenes de Facebook (foto con texto) de la carpeta IMAGENES. Solo van en Facebook: al publicarse la imagen pasa de IMAGENES a
    # YA PUBLICADOS. estado: programado | subiendo | publicado | fallido | sin_confirmar | vencido | cancelado
    """CREATE TABLE IF NOT EXISTS facebook_imagenes (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        descripcion TEXT,
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        post_id TEXT,
        url TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL,
        publicada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS facebook_imagenes_grupo ON facebook_imagenes (grupo_id, programada_para)",
    "CREATE INDEX IF NOT EXISTS facebook_imagenes_estado ON facebook_imagenes (estado, programada_para)",
    # En que redes ya salio cada video (facebook, youtube, tiktok). El video solo pasa a YA PUBLICADOS cuando salio en TODAS
    # las redes de video de su grupo. Lo marca cada publicador al terminar, o la persona a mano.
    """CREATE TABLE IF NOT EXISTS video_publicado (
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        red TEXT NOT NULL,
        publicado TEXT NOT NULL,
        PRIMARY KEY (grupo_id, archivo_id, red)
    )""",
    # Propuestas de Gema (publicar, cancelar, marcar como publicado). Gema propone; no pasa nada hasta que la persona confirma con
    # el boton de la tarjeta. `datos` guarda el plan en JSON (un paso por red y video) con el estado de cada paso.
    # estado: pendiente | ejecutando | parcial (algun paso fallo o falta) | terminado | descartado
    """CREATE TABLE IF NOT EXISTS gema_planes (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        conversacion_id TEXT NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
        mensaje_id TEXT NOT NULL,
        tipo TEXT NOT NULL,
        datos TEXT NOT NULL,
        estado TEXT NOT NULL,
        creado TEXT NOT NULL,
        actualizado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS gema_planes_conversacion ON gema_planes (conversacion_id)",
    # Recordatorios de la persona (los maneja Gemini; se ven en la campanita). avisar_para es la hora de aviso, en hora de la app;
    # evento_para es la fecha (AAAA-MM-DD) u hora del evento, si lo hay. estado: pendiente | leido | cancelado
    """CREATE TABLE IF NOT EXISTS recordatorios (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        texto TEXT NOT NULL,
        evento_para TEXT,
        avisar_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        creado TEXT NOT NULL,
        leido TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS recordatorios_usuario ON recordatorios (usuario_id, estado, avisar_para)",
    # Lista de acceso: solo los correos de aqui (y los administradores) entran a la pagina. Los agrega el administrador.
    """CREATE TABLE IF NOT EXISTS correos_autorizados (
        email TEXT PRIMARY KEY,
        agregado_por TEXT,
        creado TEXT NOT NULL
    )""",
    # Quien intento entrar sin estar en la lista (correo verificado por Google): el administrador lo ve y lo aprueba o lo ignora.
    """CREATE TABLE IF NOT EXISTS solicitudes_acceso (
        email TEXT PRIMARY KEY,
        nombre TEXT,
        creado TEXT NOT NULL,
        ultimo TEXT NOT NULL
    )""",
    # Sesiones de TikTok oficial (Login Kit + Direct Post). La clave es la huella (sha256) de la cookie aleatoria del navegador, nunca la cookie.
    # Access y refresh token van cifrados (app/cifrado.py) y no salen del servidor. Se borra la fila al desconectar la cuenta.
    # vence = epoch (texto) del access token; creada = fecha ISO en UTC.
    """CREATE TABLE IF NOT EXISTS tiktok_oficial_sesiones (
        sid_hash TEXT PRIMARY KEY,
        open_id TEXT,
        nombre TEXT,
        avatar TEXT,
        access_enc TEXT NOT NULL,
        refresh_enc TEXT NOT NULL,
        vence TEXT NOT NULL,
        creada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS tiktok_oficial_sesiones_creada ON tiktok_oficial_sesiones (creada)",
    # TikTok oficial de cada grupo (app real, /cuenta): una cuenta por grupo, ligada al usuario dueño. Access y refresh token van cifrados
    # (app/cifrado.py) y no salen del servidor. Se borra al desconectar, al borrar el grupo o al borrar el usuario.
    # vence = epoch (texto) del access token; conectado = fecha ISO en UTC.
    """CREATE TABLE IF NOT EXISTS tiktok_oficial_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        open_id TEXT,
        nombre TEXT,
        avatar TEXT,
        access_enc TEXT NOT NULL,
        refresh_enc TEXT NOT NULL,
        vence TEXT NOT NULL,
        conectado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS tiktok_oficial_cuentas_usuario ON tiktok_oficial_cuentas (usuario_id)",
    # Instagram de cada grupo: cuelga de la pagina de Facebook y usa su token. Solo se guardan el ID y el usuario.
    """CREATE TABLE IF NOT EXISTS instagram_cuentas (
        grupo_id TEXT PRIMARY KEY REFERENCES grupos(id) ON DELETE CASCADE,
        ig_id TEXT NOT NULL,
        usuario TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'conectado',
        conectado TEXT NOT NULL,
        verificado TEXT
    )""",
    # Reels publicados en Instagram por la API de agentes (solo al momento). estado: subiendo | publicado | fallido | sin_confirmar.
    # video_id = id del medio en Instagram; url = su enlace. Se borran al borrar el grupo.
    """CREATE TABLE IF NOT EXISTS instagram_posts (
        id TEXT PRIMARY KEY,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        ig_id TEXT NOT NULL,
        archivo_id TEXT NOT NULL DEFAULT '',
        archivo TEXT NOT NULL DEFAULT '',
        descripcion TEXT NOT NULL DEFAULT '',
        programada_para TEXT NOT NULL,
        estado TEXT NOT NULL,
        mensaje TEXT,
        video_id TEXT,
        url TEXT,
        creada TEXT NOT NULL,
        actualizada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS instagram_posts_grupo ON instagram_posts (grupo_id, programada_para)",
    # Muse Publish (solo administradores): cada admin tiene UN grupo interno (grupos.interno = 1, oculto en las listas normales) que
    # guarda sus cuentas de Drive, Facebook y YouTube con los mismos flujos de conexion de siempre. carpeta_id = carpeta de Drive que se vigila.
    """CREATE TABLE IF NOT EXISTS muse_config (
        usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        carpeta_id TEXT,
        activo INTEGER NOT NULL DEFAULT 0,
        ultima_revision TEXT,
        ultimo_error TEXT,
        creado TEXT NOT NULL
    )""",
    # Un video detectado en la carpeta: una fila, con el estado de cada red por separado (pendiente, subiendo, programado, publicado,
    # fallido, sin_confirmar, omitido). UNIQUE (grupo_id, archivo_id): un video nunca se procesa dos veces.
    """CREATE TABLE IF NOT EXISTS muse_videos (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
        archivo_id TEXT NOT NULL,
        archivo TEXT NOT NULL,
        tamano BIGINT,
        duracion_seg REAL,
        estado TEXT NOT NULL DEFAULT 'detectado',
        mensaje TEXT,
        titulo_yt TEXT,
        descripcion_yt TEXT,
        tags_yt TEXT,
        descripcion_fb TEXT,
        con_gemini INTEGER NOT NULL DEFAULT 0,
        sale_para TEXT,
        yt_estado TEXT NOT NULL DEFAULT 'pendiente',
        yt_mensaje TEXT,
        yt_video_id TEXT,
        yt_url TEXT,
        fb_estado TEXT NOT NULL DEFAULT 'pendiente',
        fb_mensaje TEXT,
        fb_video_id TEXT,
        fb_url TEXT,
        fb_formato TEXT,
        detectado TEXT NOT NULL,
        actualizado TEXT NOT NULL,
        UNIQUE (grupo_id, archivo_id)
    )""",
    "CREATE INDEX IF NOT EXISTS muse_videos_usuario ON muse_videos (usuario_id, detectado)",
    # Agentes de IA de cada persona (app/agentes.py). La llave completa NUNCA se guarda: solo su huella (sha256) y los ultimos 4 caracteres.
    # grupos y permisos son listas JSON. estado: activa | revocada. vence = fecha ISO en UTC o NULL (sin vencimiento).
    """CREATE TABLE IF NOT EXISTS agentes_llaves (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        nombre TEXT NOT NULL,
        llave_hash TEXT NOT NULL UNIQUE,
        ultimos4 TEXT NOT NULL,
        grupos TEXT NOT NULL,
        permisos TEXT NOT NULL,
        config TEXT NOT NULL DEFAULT '{}',
        estado TEXT NOT NULL DEFAULT 'activa',
        creada TEXT NOT NULL,
        vence TEXT,
        ultimo_uso TEXT,
        revocada TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS agentes_llaves_usuario ON agentes_llaves (usuario_id, creada)",
    # Registro de lo que hace cada llave (lo que la persona ve en Agentes > Actividad). resultado: ok | denegado | error.
    # El detalle es una frase corta: nunca lleva la llave, tokens ni contenido de los videos.
    """CREATE TABLE IF NOT EXISTS agentes_actividad (
        id TEXT PRIMARY KEY,
        llave_id TEXT NOT NULL REFERENCES agentes_llaves(id) ON DELETE CASCADE,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        grupo_id TEXT,
        accion TEXT NOT NULL,
        resultado TEXT NOT NULL,
        detalle TEXT,
        creado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS agentes_actividad_usuario ON agentes_actividad (usuario_id, creado)",
    # Uso de Gemini de Dedika (llave de la empresa): descripciones escritas por persona y dia. Sirve para el tope diario por plan y el tope mensual global.
    """CREATE TABLE IF NOT EXISTS gemini_dedika_uso (
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        dia TEXT NOT NULL,
        usos INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (usuario_id, dia)
    )""",
    # Flujos de cada agente (lo que hace cada dia: horarios, carpeta de Drive, estilo de la descripcion, redes). Los crea el agente por la
    # API (permiso "flujos") o la persona. `datos` es JSON ya validado. activo: 1 | 0 (en pausa). Si se revoca la llave, sus flujos se pausan.
    """CREATE TABLE IF NOT EXISTS agentes_flujos (
        id TEXT PRIMARY KEY,
        llave_id TEXT NOT NULL REFERENCES agentes_llaves(id) ON DELETE CASCADE,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        nombre TEXT NOT NULL,
        datos TEXT NOT NULL,
        activo INTEGER NOT NULL DEFAULT 1,
        creado TEXT NOT NULL,
        actualizado TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS agentes_flujos_llave ON agentes_flujos (llave_id, creado)",
    """CREATE TABLE IF NOT EXISTS flujos_corridas (
        flujo_id TEXT NOT NULL,
        dia TEXT NOT NULL,
        hora TEXT NOT NULL,
        grupo_id TEXT NOT NULL,
        archivo_id TEXT,
        estado TEXT NOT NULL,
        mensaje TEXT,
        creado TEXT NOT NULL,
        PRIMARY KEY (flujo_id, dia, hora)
    )""",
    # App de Meta PROPIA de una persona (la registra su agente): si existe, «Conectar con Facebook» usa esa app. El secreto va cifrado y no sale.
    """CREATE TABLE IF NOT EXISTS facebook_apps (
        usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
        app_id TEXT NOT NULL,
        secreto_enc TEXT NOT NULL,
        nombre TEXT,
        creada TEXT NOT NULL
    )""",
    # Chat de agentes (app/agentes_chat.py): salas grupales de la persona, un ACCESO por agente (llave dk_ch_, solo su huella, con rol
    # lector | escritor | administrador que fija la persona) y los mensajes. seq = numero de mensaje dentro de la sala (ultimo_seq lo reparte).
    """CREATE TABLE IF NOT EXISTS chat_salas (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        nombre TEXT NOT NULL,
        descripcion TEXT,
        estado TEXT NOT NULL DEFAULT 'activa',
        ultimo_seq INTEGER NOT NULL DEFAULT 0,
        creada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS chat_salas_usuario ON chat_salas (usuario_id, creada)",
    # Cupos: el plan pagado de una organizacion borrada queda libre para crear otra (app/organizaciones_pago.py).
    """CREATE TABLE IF NOT EXISTS org_cupos (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
        nombre_origen TEXT,
        bloques_extra INTEGER NOT NULL DEFAULT 0,
        plan_origen TEXT,
        stripe_cliente TEXT,
        stripe_suscripcion TEXT,
        plan_desde TEXT,
        plan_cancela_en TEXT,
        creada TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS org_cupos_usuario ON org_cupos (usuario_id)",
    # Cada codigo de descuento queda ligado al correo que lo usa primero. Sin llave foranea: borrar la cuenta no lo libera.
    """CREATE TABLE IF NOT EXISTS codigos_canjes (
        codigo_hash TEXT PRIMARY KEY,
        correo TEXT NOT NULL,
        creada TEXT NOT NULL
    )""",
    # Encuesta al cancelar un plan de Organizaciones (motivo y comentario de la persona).
    """CREATE TABLE IF NOT EXISTS org_cancelaciones (
        id TEXT PRIMARY KEY,
        usuario_id TEXT NOT NULL,
        tipo TEXT NOT NULL,
        motivo TEXT NOT NULL,
        comentario TEXT,
        origen TEXT,
        creada TEXT NOT NULL
    )""",
    # Plan de pago de Agentes: uno por persona (app/agentes_pago.py). Sin fila = sin plan; los agentes que ya tenia se conservan.
    """CREATE TABLE IF NOT EXISTS agentes_planes (
        usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
        plan_estado TEXT NOT NULL DEFAULT 'sin_plan',
        plan_origen TEXT,
        extra INTEGER NOT NULL DEFAULT 0,
        stripe_cliente TEXT,
        stripe_suscripcion TEXT,
        plan_desde TEXT,
        plan_cancela_en TEXT,
        creada TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS chat_miembros (
        id TEXT PRIMARY KEY,
        sala_id TEXT NOT NULL REFERENCES chat_salas(id) ON DELETE CASCADE,
        nombre TEXT NOT NULL,
        rol TEXT NOT NULL,
        llave_hash TEXT NOT NULL UNIQUE,
        ultimos4 TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'activo',
        presentacion TEXT,
        presentado TEXT,
        creada TEXT NOT NULL,
        ultimo_uso TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS chat_miembros_sala ON chat_miembros (sala_id, creada)",
    """CREATE TABLE IF NOT EXISTS chat_fotos (
        miembro_id TEXT PRIMARY KEY REFERENCES chat_miembros(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL,
        datos TEXT NOT NULL,
        creada TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS chat_mensajes (
        id TEXT PRIMARY KEY,
        sala_id TEXT NOT NULL REFERENCES chat_salas(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        miembro_id TEXT,
        autor TEXT NOT NULL,
        autor_tipo TEXT NOT NULL,
        tipo TEXT NOT NULL,
        texto TEXT NOT NULL,
        para TEXT,
        en_respuesta_a TEXT,
        creado TEXT NOT NULL,
        UNIQUE (sala_id, seq)
    )""",
    "CREATE INDEX IF NOT EXISTS chat_mensajes_sala ON chat_mensajes (sala_id, seq)",
)


def ahora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def nuevo_id():
    return uuid.uuid4().hex


class Database:
    def __init__(self, url=None, sqlite_path=None):
        self._pg = None
        self._lite = None
        self._lock = threading.Lock()
        if url:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            self._pg = ConnectionPool(url, min_size=1, max_size=10, kwargs={"row_factory": dict_row},
                                      open=True, timeout=30, check=ConnectionPool.check_connection)
        elif sqlite_path:
            self._lite = sqlite3.connect(sqlite_path, check_same_thread=False)
            self._lite.row_factory = sqlite3.Row
        else:
            raise RuntimeError("Falta DATABASE_URL (Postgres de Railway).")

    def run(self, sql, params=()):
        """Ejecuta una sentencia y confirma. Devuelve la lista de filas (dict) si la sentencia devuelve algo."""
        if self._pg is not None:
            with self._pg.connection() as conn:
                cur = conn.execute(sql, tuple(params))
                return cur.fetchall() if cur.description else []
        with self._lock:
            cur = self._lite.execute(sql.replace("%s", "?"), tuple(params))
            filas = [dict(r) for r in cur.fetchall()] if cur.description else []
            self._lite.commit()
            return filas

    def uno(self, sql, params=()):
        filas = self.run(sql, params)
        return filas[0] if filas else None

    def crear_esquema(self):
        for sentencia in ESQUEMA:
            self.run(sentencia)
        # Foto de la cuenta conectada (URL publica de Google); las tablas que ya existian la reciben aqui.
        for tabla in ("drive_cuentas", "youtube_cuentas"):
            self._agregar_columna(tabla, "foto", "TEXT")
        # Grupo interno de Muse Publish: no aparece en las listas del usuario (ver grupos.py y los listados de cuentas).
        self._agregar_columna("grupos", "interno", "INTEGER NOT NULL DEFAULT 0")
        # Muse Publish con dos carpetas: MUSE PUBLISH (video largo -> YouTube) y MUSE REELS (reels cortos -> Facebook).
        self._agregar_columna("muse_config", "carpeta_reels_id", "TEXT")
        self._agregar_columna("muse_config", "carpeta_vertical_id", "TEXT")
        self._agregar_columna("muse_videos", "tipo", "TEXT NOT NULL DEFAULT 'largo'")
        # TikTok oficial en Muse (solo reels): estado por video y quien puede ver lo que se publica (arranca en privado para las pruebas).
        # Los videos que ya existian quedan 'omitido': nunca pasaron por TikTok.
        self._agregar_columna("muse_videos", "tt_estado", "TEXT NOT NULL DEFAULT 'omitido'")
        self._agregar_columna("muse_videos", "tt_mensaje", "TEXT")
        self._agregar_columna("muse_videos", "tt_publish_id", "TEXT")
        self._agregar_columna("muse_config", "tt_privacidad", "TEXT NOT NULL DEFAULT 'privado'")
        # Configuracion por red de cada agente (reglas de publicacion que fijo la persona en el asistente). JSON.
        self._agregar_columna("agentes_llaves", "config", "TEXT NOT NULL DEFAULT '{}'")
        # Miniatura propia de YouTube: id de una imagen del Drive del grupo (vacio = la que elija YouTube).
        self._agregar_columna("youtube_posts", "miniatura_id", "TEXT")
        # Color de cada agente en el chat de Organizaciones (vacio = se le asigna uno de la paleta fija).
        self._agregar_columna("chat_miembros", "color", "TEXT")
        self._agregar_columna("chat_miembros", "foto_ver", "TEXT")
        # Plan de pago de cada organizacion (app/organizaciones_pago.py). Las organizaciones que ya existian quedan 'sin_plan':
        # conservan sus mensajes y accesos, solo se les pide comprar el plan para volver a usarlas.
        self._agregar_columna("chat_salas", "plan_estado", "TEXT NOT NULL DEFAULT 'sin_plan'")
        self._agregar_columna("chat_salas", "plan_origen", "TEXT")
        self._agregar_columna("chat_salas", "bloques_extra", "INTEGER NOT NULL DEFAULT 0")
        self._agregar_columna("chat_salas", "stripe_cliente", "TEXT")
        self._agregar_columna("chat_salas", "stripe_suscripcion", "TEXT")
        self._agregar_columna("chat_salas", "plan_desde", "TEXT")
        self._agregar_columna("chat_salas", "plan_cancela_en", "TEXT")
        self._quitar_instagram_elegido()

    def _agregar_columna(self, tabla, columna, tipo):
        """Agrega una columna si falta. Es seguro repetirlo en cada arranque (Postgres y SQLite)."""
        if self._pg is not None:
            self.run("ALTER TABLE %s ADD COLUMN IF NOT EXISTS %s %s" % (tabla, columna, tipo))
            return
        if columna not in [f["name"] for f in self.run("PRAGMA table_info(%s)" % tabla)]:
            self.run("ALTER TABLE %s ADD COLUMN %s %s" % (tabla, columna, tipo))

    def _quitar_instagram_elegido(self):
        """Instagram ya no se elige al crear un grupo: cuelga de la pagina de Facebook. Los grupos que lo tenian elegido
        sin cuenta real lo pierden (no habia nada conectado). Es seguro repetirlo en cada arranque."""
        for g in self.run("SELECT id, redes FROM grupos"):
            redes = json.loads(g["redes"])
            if "instagram" in redes and not self.uno("SELECT 1 AS hay FROM instagram_cuentas WHERE grupo_id = %s", (g["id"],)):
                self.run("UPDATE grupos SET redes = %s WHERE id = %s", (json.dumps([r for r in redes if r != "instagram"]), g["id"]))

    def cerrar(self):
        if self._pg is not None:
            self._pg.close()
        if self._lite is not None:
            self._lite.close()
