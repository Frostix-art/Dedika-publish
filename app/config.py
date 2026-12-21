"""Configuracion: TODO sale de variables de entorno (en Railway). Nada de rutas ni archivos de la PC.

Cada paso nuevo de la app agrega aqui sus variables y las documenta en .env.example.
"""
import os
import re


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
        # Agentes en pruebas: mientras sea true, solo un administrador puede ver, crear o cambiar agentes (la pantalla tambien es solo admin).
        # Se pone false en Railway (AGENTES_SOLO_ADMIN=false) cuando el dueño abra la funcion a los usuarios.
        "AGENTES_SOLO_ADMIN": _si("AGENTES_SOLO_ADMIN", True),
        # Cobro de Agentes (app/agentes_pago.py): encendido por defecto; AGENTES_COBRO=0 en Railway lo apaga (todos usan agentes sin pagar).
        "AGENTES_COBRO": _si("AGENTES_COBRO", True),
        "CONTACTO_ACCESO": _env("CONTACTO_ACCESO"),            # texto que ve quien no está en la lista (ej. un WhatsApp o correo)
        # Cuenta de prueba para quien revisa la app (TikTok, Meta...): entra con correo y contraseña, sin Google, y ve solo datos de ejemplo.
        # Si falta cualquiera de las dos, la entrada con correo queda apagada. Ver app/auth.py (/api/auth/demo).
        # Interruptor: oculta por defecto aunque las dos variables existan. Poner DEMO_LOGIN_ACTIVO=true solo para una revision de TikTok/Meta.
        # OAuth de Facebook con la app GLOBAL de Dedika (FACEBOOK_APP_ID/SECRET): apagado por defecto; cada persona usa su app propia.
        "FACEBOOK_OAUTH_GLOBAL": _si("FACEBOOK_OAUTH_GLOBAL", False),
        "DEMO_LOGIN_ACTIVO": _si("DEMO_LOGIN_ACTIVO", False),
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
        # --- Gemini de Dedika: llave DE LA EMPRESA para escribir descripciones (solo texto). Sin llave, la opcion queda apagada.
        # GEMINI_DEDIKA_TOPE_MES = tope global de descripciones por mes (freno de gasto).
        "GEMINI_DEDIKA_KEY": _env("GEMINI_DEDIKA_KEY"),
        "GEMINI_DEDIKA_TOPE_MES": max(0, int(_env("GEMINI_DEDIKA_TOPE_MES", "20000") or 20000)),
        # --- Cobro de Organizaciones con Stripe (app/organizaciones_pago.py). Sin STRIPE_SECRET_KEY no se puede pagar con tarjeta.
        # STRIPE_WEBHOOK_SECRET firma los avisos de Stripe a /api/pagos/webhook (whsec_...).
        # CODIGOS_ORGANIZACIONES = codigos de descuento del 100% separados por coma. SOLO valen los que esten aqui; uso ilimitado.
        "STRIPE_SECRET_KEY": _env("STRIPE_SECRET_KEY"),
        "STRIPE_WEBHOOK_SECRET": _env("STRIPE_WEBHOOK_SECRET"),
        "ORG_CODIGOS": [c.strip() for c in re.split(r"[,;\s]+", _env("CODIGOS_ORGANIZACIONES")) if c.strip()],
    }


def ruta_principal(cfg):
    """Donde vive la app principal (mis cuentas): '/cuenta'.
    La raiz '/' es la pagina publica de presentacion (la URL que TikTok tiene fija en el portal)."""
    return "/cuenta"


def faltantes(cfg):
    """Variables obligatorias que no estan puestas (para avisarlo claro, sin tumbar la app)."""
    pendientes = []
    for k in ("DATABASE_URL", "SECRET_KEY"):
        if not cfg.get(k):
            pendientes.append(k)
    return pendientes


def google_listo(cfg):
    return bool(cfg.get("GOOGLE_CLIENT_ID") and cfg.get("GOOGLE_CLIENT_SECRET"))
