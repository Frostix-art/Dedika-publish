"""Configuracion: TODO sale de variables de entorno (en Railway). Nada de rutas ni archivos de la PC.

Cada paso nuevo de la app agrega aqui sus variables y las documenta en .env.example.
"""
import os


def _env(nombre, defecto=""):
    return (os.environ.get(nombre) or defecto).strip()


def _lista(nombre):
    return {x.strip().lower() for x in _env(nombre).replace(";", ",").split(",") if x.strip()}


def _si(nombre, defecto):
    v = _env(nombre).lower()
    if not v:
        return defecto
    return v in ("1", "true", "si", "sí", "yes", "on")


def cargar():
    """Lee las variables en el momento de arrancar. Devuelve un dict simple."""
    url = _env("DATABASE_URL")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    app_url = _env("APP_URL").rstrip("/")
    if not app_url and _env("RAILWAY_PUBLIC_DOMAIN"):
        app_url = "https://" + _env("RAILWAY_PUBLIC_DOMAIN")
    return {
        # --- Paso 1: inicio de sesion con Google
        "DATABASE_URL": url,
        "SECRET_KEY": _env("SECRET_KEY"),
        "APP_URL": app_url,
        "GOOGLE_CLIENT_ID": _env("GOOGLE_CLIENT_ID"),
        "GOOGLE_CLIENT_SECRET": _env("GOOGLE_CLIENT_SECRET"),
        # --- YouTube: cliente OAuth propio (el de la app anterior). Si no se ponen, se usan los de Google de arriba.
        "YOUTUBE_CLIENT_ID": _env("YOUTUBE_CLIENT_ID") or _env("GOOGLE_CLIENT_ID"),
        "YOUTUBE_CLIENT_SECRET": _env("YOUTUBE_CLIENT_SECRET") or _env("GOOGLE_CLIENT_SECRET"),
        # --- Facebook: app propia de Meta para «Conectar con Facebook» (OAuth).
        "FACEBOOK_APP_ID": _env("FACEBOOK_APP_ID"),
        "FACEBOOK_APP_SECRET": _env("FACEBOOK_APP_SECRET"),
        "ADMIN_EMAILS": _lista("ADMIN_EMAILS"),
        "REGISTRO_ABIERTO": _si("REGISTRO_ABIERTO", True),    # abierto: cualquier cuenta de Google crea su propia cuenta (rol miembro). Pon false en Railway para cerrarlo a la lista de acceso.
        "CONTACTO_ACCESO": _env("CONTACTO_ACCESO"),            # texto que ve quien no está en la lista (ej. un WhatsApp o correo)
        # Cuenta de prueba para quien revisa la app (TikTok, Meta...): entra con correo y contraseña, sin Google, y ve solo datos de ejemplo.
        # Si falta cualquiera de las dos, la entrada con correo queda apagada. Ver app/auth.py (/api/auth/demo).
        "DEMO_EMAIL": _env("DEMO_EMAIL").lower(),
        "DEMO_PASSWORD": _env("DEMO_PASSWORD"),
        "SESION_DIAS": int(_env("SESION_DIAS", "30") or 30),
        # --- Paso 2: claves guardadas cifradas (API key de Gemini del usuario). Opcional: si falta, se deriva de SECRET_KEY.
        "CLAVE_CIFRADO": _env("CLAVE_CIFRADO"),
        # --- Publicar: zona horaria de las programaciones, tolerancia y si este proceso publica (el reloj de las programadas).
        "APP_TZ": _env("APP_TZ", "America/Ciudad_Juarez"),
        "TIKTOK_TOLERANCIA_MIN": max(1, int(_env("TIKTOK_TOLERANCIA_MIN", "30") or 30)),
        "VIDEO_MAX_MB": max(100, int(_env("VIDEO_MAX_MB", "1024") or 1024)),
        "TIKTOK_MAX_MB": _env("TIKTOK_RECOMPRIMIR_MB", "0"),   # 0 = nunca recomprimir (>90 MB va por partes). Se renombro para ignorar el TIKTOK_MAX_MB viejo de Railway
        "YOUTUBE_CUOTA_DIA": max(1, int(_env("YOUTUBE_CUOTA_DIA", "100") or 100)),
        # --- TikTok oficial (Login Kit + Direct Post). Si estan TIKTOK_CLIENT_KEY y TIKTOK_CLIENT_SECRET (app Live, produccion) se usan esas;
        # si no, caen a las de Sandbox. Si no hay ninguna, TikTok responde "no configurado".
        "TIKTOK_CLIENT_KEY": _env("TIKTOK_CLIENT_KEY"),
        "TIKTOK_CLIENT_SECRET": _env("TIKTOK_CLIENT_SECRET"),
        "TIKTOK_SANDBOX_CLIENT_KEY": _env("TIKTOK_SANDBOX_CLIENT_KEY"),
        "TIKTOK_SANDBOX_CLIENT_SECRET": _env("TIKTOK_SANDBOX_CLIENT_SECRET"),
        "PUBLICADOR": _si("PUBLICADOR_ACTIVO", True),
        # TEMPORAL (grabacion del demo de TikTok): intercambia las rutas. Con RAIZ_ES_PUBLICADOR=true en Railway, la pagina del
        # publicador (demo) se sirve en "/" y la app principal en "/publicador". Apagada por defecto: sin la variable no cambia nada.
        "RAIZ_ES_PUBLICADOR": _si("RAIZ_ES_PUBLICADOR", False),
    }


def ruta_publicador(cfg):
    """Donde vive la pagina del publicador (demo): '/publicador', o '/' mientras RAIZ_ES_PUBLICADOR este activa."""
    return "/" if cfg.get("RAIZ_ES_PUBLICADOR") else "/publicador"


def ruta_principal(cfg):
    """Donde vive la app principal (mis cuentas): '/cuenta', o '/publicador' mientras RAIZ_ES_PUBLICADOR este activa.
    La raiz '/' es la pagina publica de presentacion (la URL que TikTok tiene fija en el portal)."""
    return "/publicador" if cfg.get("RAIZ_ES_PUBLICADOR") else "/cuenta"


def faltantes(cfg):
    """Variables obligatorias que no estan puestas (para avisarlo claro, sin tumbar la app)."""
    pendientes = []
    for k in ("DATABASE_URL", "SECRET_KEY"):
        if not cfg.get(k):
            pendientes.append(k)
    return pendientes


def google_listo(cfg):
    return bool(cfg.get("GOOGLE_CLIENT_ID") and cfg.get("GOOGLE_CLIENT_SECRET"))
