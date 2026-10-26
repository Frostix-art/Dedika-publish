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

ACTUALIZADO = "26 de octubre de 2026"

ESTILO = ("body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;"
          "line-height:1.6;color:#1f2937}h1{font-size:1.8rem}h2{font-size:1.2rem;margin-top:2rem}a{color:#c026d3}"
          "footer{margin-top:3rem;font-size:.85rem;color:#6b7280}")


def _contacto():
    correo = os.environ.get("CONTACTO_EMAIL", "").strip()
    return escape(correo) if correo else "a traves del formulario de la plataforma Dedika Studio"


def _pagina(titulo, cuerpo):
    html = (f'<!doctype html><html lang="es"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{titulo} - Dedika Studio</title>'
            f"<style>{ESTILO}</style></head><body><h1>{titulo}</h1><p><em>Ultima actualizacion: {ACTUALIZADO}</em></p>"
            f'{cuerpo}<footer><a href="/terminos">Terminos de Servicio</a> · <a href="/privacidad">Politica de Privacidad</a>'
            f" · Dedika Studio</footer></body></html>")
    resp = Response(html, mimetype="text/html")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.get("/terminos")
def terminos():
    c = _contacto()
    return _pagina("Terminos de Servicio", f"""
<p>Dedika Studio es una herramienta web independiente para organizar y programar publicaciones de video e imagen
en las redes sociales de cada usuario (por ejemplo TikTok, YouTube, Facebook e Instagram). Al usarla aceptas estos terminos.</p>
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
