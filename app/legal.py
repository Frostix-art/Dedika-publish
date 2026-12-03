"""Paginas publicas de Terminos de Servicio y Politica de Privacidad (las piden TikTok, Google y Meta)."""
import os
from html import escape

from pathlib import Path

from flask import Blueprint, Response, abort, send_from_directory

bp = Blueprint("legal", __name__)

VERIFICACION = Path(__file__).resolve().parent / "verificacion"


@bp.get("/tiktok<codigo>.txt")
def verificacion_tiktok(codigo):
    """Archivo de firma que TikTok pide para verificar la URL (carpeta app/verificacion)."""
    nombre = f"tiktok{codigo}.txt"
    if not codigo.isalnum() or not (VERIFICACION / nombre).is_file():
        abort(404)
    return send_from_directory(VERIFICACION, nombre, mimetype="text/plain")


@bp.get("/google<codigo>.html")
def verificacion_google(codigo):
    """Archivo de propiedad que pide Google Search Console (carpeta app/verificacion). NO borrar: Google lo revisa de vez en cuando."""
    nombre = f"google{codigo}.html"
    if not codigo.isalnum() or not (VERIFICACION / nombre).is_file():
        abort(404)
    return send_from_directory(VERIFICACION, nombre, mimetype="text/html")

ACTUALIZADO = "26 de octubre de 2026"

ESTILO = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;"
          "line-height:1.6;color:#1f2937}h1{font-size:1.8rem}h2{font-size:1.2rem;margin-top:2rem}a{color:#c026d3}"
          "footer{margin-top:3rem;font-size:.85rem;color:#6b7280}")


CORREO_DEFECTO = "dedikastudio@gmail.com"  # correo público de contacto; CONTACTO_EMAIL (Railway) lo reemplaza si se define


def _correo():
    return os.environ.get("CONTACTO_EMAIL", "").strip() or CORREO_DEFECTO


def _contacto():
    return escape(_correo())


def _pagina(titulo, cuerpo, en=False):
    lang = "en" if en else "es"
    actualizado = f"Last updated: {ACTUALIZADO_EN}" if en else f"Ultima actualizacion: {ACTUALIZADO}"
    html = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{titulo} - Dedika Studio</title>'
            f"<style>{ESTILO}</style></head><body><h1>{titulo}</h1><p><em>{actualizado}</em></p>"
            f'{cuerpo}<footer><a href="/terminos">Terminos de Servicio</a> · <a href="/privacidad">Politica de Privacidad</a>'
            f' · <a href="/terms">Terms of Service</a> · <a href="/privacy">Privacy Policy</a>'
            f" · Dedika Studio</footer></body></html>")
    resp = Response(html, mimetype="text/html")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.get("/terminos")
def terminos():
    c = _contacto()
    return _pagina("Terminos de Servicio", f"""
<p>Dedika Studio es una plataforma web independiente para que cada creador organice y programe publicaciones de video e imagen
en sus propias redes sociales (por ejemplo TikTok, YouTube, Facebook e Instagram). Al usarla aceptas estos terminos.</p>
<h2>1. Quien puede usarla</h2>
<p>Debes tener al menos 18 anios (o la mayoria de edad en tu pais) y ser el titular, o tener autorizacion, de las cuentas que conectes.</p>
<h2>2. Que hace el servicio</h2>
<p>Con tu autorizacion, Dedika Studio se conecta a tus cuentas y publica o programa contenido <strong>solo cuando tu lo indicas</strong>.
No publica nada por su cuenta ni en nombre de otras personas.</p>
<h2>3. Tus responsabilidades</h2>
<ul><li>Eres responsable del contenido que publicas y de que tengas derecho a usarlo (videos, musica, imagenes).</li>
<li>Debes cumplir las normas de cada red social (TikTok, YouTube, Meta) y la ley aplicable.</li>
<li>No puedes usar el servicio para spam, suplantacion, contenido ilegal o danino.</li></ul>
<h2>4. Cuentas conectadas</h2>
<p>Puedes desconectar cualquier cuenta en cualquier momento desde la plataforma o desde la configuracion de seguridad de la propia red social.</p>
<h2>5. Disponibilidad</h2>
<p>El servicio se ofrece "tal cual", sin garantia de funcionamiento continuo. Una publicacion puede fallar por limites o cambios de las redes sociales.
Dedika Studio no se hace responsable por perdidas derivadas de publicaciones no realizadas o realizadas con retraso.</p>
<h2>6. Suspension</h2>
<p>Podemos suspender cuentas que incumplan estos terminos. Tu puedes dejar de usar el servicio y pedir la eliminacion de tus datos cuando quieras.</p>
<h2>7. Cambios</h2>
<p>Podemos actualizar estos terminos; la fecha de arriba indica la ultima version.</p>
<h2>8. Contacto</h2>
<p>Dudas: {c}.</p>
""")


@bp.get("/privacidad")
def privacidad():
    c = _contacto()
    return _pagina("Politica de Privacidad", f"""
<p>Esta politica explica que datos usa Dedika Studio y para que. Es un proyecto independiente en fase de lanzamiento.</p>
<h2>1. Datos que recibimos</h2>
<ul><li><strong>Inicio de sesion con Google:</strong> tu nombre, correo y foto de perfil.</li>
<li><strong>Cuentas de redes sociales que conectes</strong> (TikTok, YouTube, Facebook, Instagram): identificador y nombre de la cuenta,
y las credenciales (tokens) que la red social nos entrega para publicar en tu nombre.</li>
<li><strong>Contenido que programas:</strong> videos, imagenes, titulos, descripciones y horarios. Los archivos pueden leerse desde tu Google Drive,
solo los que tu elijas.</li>
<li><strong>Claves que pegues tu</strong> (por ejemplo la API key de Gemini), para usar funciones de IA con tu propia cuenta.</li></ul>
<h2>2. Para que los usamos</h2>
<p>Unicamente para operar el servicio: iniciar tu sesion, mostrar tus cuentas, y publicar o programar el contenido que tu indiques.
No vendemos tus datos ni los usamos para publicidad.</p>
<h2>3. Como los protegemos</h2>
<p>Los tokens y claves se guardan cifrados en nuestra base de datos. La conexion usa HTTPS. Solo tu cuenta puede ver y usar tus conexiones.</p>
<h2>4. Con quien se comparten</h2>
<p>Solo con los servicios necesarios para lo que pides: Google (inicio de sesion, Drive, YouTube), Meta (Facebook, Instagram),
TikTok, y Gemini si usas funciones de IA. Tambien usamos proveedores de alojamiento (Railway) para ejecutar la aplicacion.
Cada servicio tiene su propia politica de privacidad.</p>
<h2>5. Datos de TikTok</h2>
<p>Si conectas TikTok, usamos el permiso que otorgas solo para publicar el contenido que tu elijas. No leemos tus mensajes ni vendemos tu informacion.
Puedes revocar el acceso en TikTok (Configuracion y privacidad &gt; Seguridad y permisos &gt; Aplicaciones y servicios).</p>
<h2>6. Conservacion y eliminacion</h2>
<p>Conservamos tus datos mientras tengas cuenta. Puedes desconectar redes en la plataforma y pedir que eliminemos tu cuenta y tus datos escribiendo a: {c}.</p>
<h2>7. Tus derechos</h2>
<p>Puedes pedir acceso, correccion o eliminacion de tus datos en cualquier momento.</p>
<h2>8. Menores</h2>
<p>El servicio no esta dirigido a menores de 18 anios.</p>
<h2>9. Cambios y contacto</h2>
<p>Si cambiamos esta politica actualizaremos la fecha de arriba. Contacto: {c}.</p>
""")


ACTUALIZADO_EN = "October 26, 2026"


def _contacto_en():
    return escape(_correo())


@bp.get("/terms")
def terms():
    c = _contacto_en()
    return _pagina("Terms of Service", f"""
<p>Dedika Studio is an independent web platform that lets each creator organize and schedule video and image posts on their own social media
accounts (for example TikTok, YouTube, Facebook and Instagram). By using it you accept these terms.</p>
<h2>1. Who can use it</h2>
<p>You must be at least 18 years old (or the age of majority in your country) and be the owner of, or be authorized to use, the accounts you connect.</p>
<h2>2. What the service does</h2>
<p>With your authorization, Dedika Studio connects to your accounts and publishes or schedules content <strong>only when you tell it to</strong>.
It does not post anything on its own or on behalf of other people.</p>
<h2>3. Your responsibilities</h2>
<ul><li>You are responsible for the content you post and for having the right to use it (videos, music, images).</li>
<li>You must follow the rules of each social network (TikTok, YouTube, Meta) and applicable law.</li>
<li>You may not use the service for spam, impersonation, or illegal or harmful content.</li></ul>
<h2>4. Connected accounts</h2>
<p>You can disconnect any account at any time from the platform or from the security settings of the social network itself.</p>
<h2>5. Availability</h2>
<p>The service is provided "as is", with no guarantee of continuous operation. A post may fail because of limits or changes on the social networks.
Dedika Studio is not liable for losses arising from posts that were not made or were made late.</p>
<h2>6. Suspension</h2>
<p>We may suspend accounts that violate these terms. You may stop using the service and ask for your data to be deleted at any time.</p>
<h2>7. Changes</h2>
<p>We may update these terms; the date above shows the latest version.</p>
<h2>8. Contact</h2>
<p>Questions: {c}.</p>
""", en=True)


@bp.get("/privacy")
def privacy():
    c = _contacto_en()
    return _pagina("Privacy Policy", f"""
<p>This policy explains what data Dedika Studio uses and why. It is an independent project in its launch phase.</p>
<h2>1. Data we receive</h2>
<ul><li><strong>Sign-in with Google:</strong> your name, email and profile photo.</li>
<li><strong>Social media accounts you connect</strong> (TikTok, YouTube, Facebook, Instagram): the account identifier and name,
and the credentials (tokens) the social network gives us to post on your behalf.</li>
<li><strong>Content you schedule:</strong> videos, images, titles, descriptions and schedules. Files may be read from your Google Drive,
only the ones you choose.</li>
<li><strong>Keys you paste</strong> (for example a Gemini API key), to use AI features with your own account.</li></ul>
<h2>2. What we use it for</h2>
<p>Only to run the service: sign you in, show your accounts, and publish or schedule the content you tell us to.
We do not sell your data or use it for advertising.</p>
<h2>3. How we protect it</h2>
<p>Tokens and keys are stored encrypted in our database. Connections use HTTPS. Only your account can see and use your connections.</p>
<h2>4. Who it is shared with</h2>
<p>Only with the services needed for what you ask: Google (sign-in, Drive, YouTube), Meta (Facebook, Instagram),
TikTok, and Gemini if you use AI features. We also use a hosting provider (Railway) to run the application.
Each service has its own privacy policy.</p>
<h2>5. TikTok data</h2>
<p>If you connect TikTok, we use the permission you grant only to publish the content you choose. We do not read your messages or sell your information.
You can revoke access in TikTok (Settings and privacy &gt; Security &amp; permissions &gt; Apps and services).</p>
<h2>6. Retention and deletion</h2>
<p>We keep your data while you have an account. You can disconnect networks in the platform and ask us to delete your account and data by writing to: {c}.</p>
<h2>7. Your rights</h2>
<p>You can request access to, correction of, or deletion of your data at any time.</p>
<h2>8. Minors</h2>
<p>The service is not directed to people under 18.</p>
<h2>9. Changes and contact</h2>
<p>If we change this policy we will update the date above. Contact: {c}.</p>
""", en=True)


@bp.get("/privacidad-apps-propias")
def privacidad_apps_propias():
    """Politica y borrado de datos para la app de Meta que una persona crea para conectar SUS paginas con Dedika."""
    c = _contacto()
    return _pagina("Privacidad de apps propias conectadas a Dedika", f"""
<p>Esta pagina aplica a la app de Meta que una persona crea para conectar sus propias paginas de Facebook (y su Instagram vinculado)
con Dedika Studio. La app es de esa persona y solo la usa para sus propias paginas.</p>
<h2>Que guarda Dedika</h2>
<p>El identificador de la app, su clave secreta (cifrada), el token de cada pagina conectada (cifrado), el identificador y el nombre de la
pagina y, si se agrega, el identificador y usuario de Instagram. No se guarda la contrasena de Facebook.</p>
<h2>Para que se usa</h2>
<p>Para publicar y programar el contenido que la persona o su agente indiquen y para mostrarle las estadisticas de sus paginas.
No se venden ni se comparten estos datos con terceros.</p>
<h2>Como borrar los datos</h2>
<p>En Dedika, desconecta Facebook en cada grupo (borra el token) y quita tu app en Agentes &gt; Tu app de Meta (borra la clave secreta).
Tambien puedes pedir el borrado escribiendo a <a href="mailto:{c}">{c}</a>. Desde Facebook puedes eliminar la app o quitarle el acceso cuando quieras.</p>
<p>El resto del servicio se rige por la <a href="/privacidad">Politica de Privacidad</a> de Dedika.</p>""")
