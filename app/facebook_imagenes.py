"""Imagenes de Facebook por grupo: carpeta IMAGENES del Drive del grupo -> publicacion de foto en la pagina.

Reglas del proyecto (las mismas de los Reels y las historias):
- Las imagenes SOLO van en Facebook. Salen de IMAGENES (carpeta dentro de DEDIKA APP; nace sola al conectar Drive y se repone si falta).
- La programacion SIEMPRE es local: se guarda en Postgres y la imagen NO sale de Drive hasta su hora. Nunca se usa scheduled_publish_time.
- Cuando la imagen se publica en Facebook pasa de IMAGENES a YA PUBLICADOS (no espera a ninguna otra red, porque no hay otra).
  Si no se pudo mover en Drive, la publicacion sigue como 'publicado' y se vuelve a intentar mover sola.
- Si la app estaba apagada a la hora (mas alla de la tolerancia) NO se publica sola: queda 'vencido'.
- Nunca se reintenta solo: un reintento podria duplicar la foto. Si no sabemos si Facebook la publico, queda 'sin_confirmar'.
- Antes de subirla, la imagen se AJUSTA a lo que Facebook acepta (ver `ajustar`): formato JPG o PNG, no mas de 10 MB, lado largo de
  hasta 2048 px, orientacion corregida y sin transparencia que se vea negra. La original en Drive no se toca.
"""
import shutil
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import cifrado, drive, facebook_publicar as fbp, tiktok_publicar as tp
from .db import ahora, nuevo_id

CARPETA = drive.IMAGENES
EXT_IMAGEN = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff")
MIMES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif"}
MAX_BYTES = 10 * 1024 * 1024     # tope de Facebook por foto
MAX_LADO = 2048                  # lado largo: Facebook no muestra mas que eso
MIN_LADO = 200                   # mas chica que esto Facebook la rechaza o se ve mal
OCUPAN = ("programado", "subiendo", "sin_confirmar", "vencido", "publicado")
HUERFANA_MIN = 20
_claim = threading.Lock()


class ImagenError(RuntimeError):
    """La imagen no se puede dejar como Facebook la pide. El mensaje es para la persona."""


# ---------------------------------------------------------------- la carpeta (Drive)
def es_imagen(f):
    nombre, mime = str(f.get("name") or "").lower(), str(f.get("mimeType") or "")
    return mime.startswith("image/") or nombre.endswith(EXT_IMAGEN)


def _cuenta(db, grupo_id):
    return db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (grupo_id,))


def carpeta(app, grupo_id, crear=False):
    """(imagenes, creada, error). imagenes = [{id, nombre}] de la carpeta IMAGENES; None si no existe y no se pidio crearla."""
    c = _cuenta(app.config["DB"], grupo_id)
    if not c:
        return None, False, "no tiene Drive conectado"
    try:
        with app.app_context():
            hijos = drive._hijos(c, c["root_id"])
            hallada = next((f for f in hijos if f.get("mimeType") == drive.CARPETA
                            and " ".join(str(f.get("name") or "").lower().split()) == CARPETA.lower()), None)
            if not hallada:
                if not crear:
                    return None, False, None
                drive._buscar_o_crear(drive._token(c), CARPETA, c["root_id"])
                return [], True, None
            fotos = [{"id": f["id"], "nombre": f.get("name", "")} for f in drive._hijos(c, hallada["id"])
                     if f.get("mimeType") != drive.CARPETA and es_imagen(f)]
        return sorted(fotos, key=lambda x: x["nombre"].lower()), False, None
    except drive.DriveError as e:
        return None, False, "no pude leer su Drive (%s)" % e.mensaje


def en_uso(db, grupo_id):
    """Ids de imagenes que ya tienen una publicacion activa o ya salieron (no se pueden programar otra vez)."""
    filas = db.run("SELECT archivo_id FROM facebook_imagenes WHERE grupo_id = %s AND estado IN (" + ",".join(["%s"] * len(OCUPAN)) + ")",
                   [grupo_id, *OCUPAN])
    return {f["archivo_id"] for f in filas}


def disponibles(db, grupo_id, imagenes):
    usadas = en_uso(db, grupo_id)
    return [i for i in (imagenes or []) if i["id"] not in usadas]


def mover_a_publicados(app, grupo_id, archivo_id):
    """Pasa la imagen de IMAGENES a YA PUBLICADOS. Devuelve 'movido' (o ya estaba alli) o 'error'."""
    c = _cuenta(app.config["DB"], grupo_id)
    if not c:
        return "error"
    try:
        with app.app_context():     # el reloj corre sin peticion: Drive necesita el contexto para leer su configuracion
            f = drive._api(c, "GET", "/files/" + drive._id(archivo_id), params={"fields": "id,parents,trashed"})
            padres = f.get("parents") or []
            if c["publicados_id"] in padres:
                return "movido"
            params = {"addParents": c["publicados_id"], "fields": "id"}
            if padres:
                params["removeParents"] = ",".join(padres)
            drive._api(c, "PATCH", "/files/" + drive._id(archivo_id), params=params)
            return "movido"
    except drive.DriveError:
        return "error"


# ---------------------------------------------------------------- ajustar la imagen a las reglas de Facebook
def ajustar(ruta):
    """Deja la imagen como Facebook la acepta. Devuelve (ruta a subir, mime, notas). Si ya cumple, devuelve la misma ruta.
    Reglas: JPG o PNG (WebP, BMP y TIFF se pasan a JPG), maximo 10 MB, lado largo de hasta 2048 px, orientacion de la camara
    aplicada y la transparencia sobre fondo blanco. Los GIF animados se dejan tal cual si caben en 10 MB."""
    ruta = Path(ruta)
    tam = ruta.stat().st_size
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError:        # sin Pillow no se puede ajustar: solo se sube lo que ya cumple
        mime = MIMES.get(ruta.suffix.lower())
        if mime and tam <= MAX_BYTES:
            return ruta, mime, []
        raise ImagenError("No pude preparar la imagen para Facebook (pesa más de 10 MB o no es JPG/PNG). Súbela como JPG o PNG de menos de 10 MB.")
    try:
        im = Image.open(ruta)
        im.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ImagenError("El archivo no es una imagen que pueda leer. Cámbialo por un JPG o PNG.")
    formato = (im.format or "").upper()
    if formato == "GIF" and getattr(im, "is_animated", False) and tam <= MAX_BYTES:
        return ruta, "image/gif", []
    if min(im.size) < MIN_LADO:
        raise ImagenError("La imagen es muy pequeña (%dx%d px): Facebook pide al menos %d px de cada lado." % (im.size[0], im.size[1], MIN_LADO))
    girada = im.getexif().get(0x0112, 1) not in (0, 1)
    im = ImageOps.exif_transpose(im)
    notas = []
    grande = max(im.size) > MAX_LADO
    if formato in ("JPEG", "PNG") and not grande and not girada and tam <= MAX_BYTES:
        return ruta, "image/jpeg" if formato == "JPEG" else "image/png", []
    if formato not in ("JPEG", "PNG"):
        notas.append("pasada de %s a JPG" % (formato or "otro formato"))
    if girada:
        notas.append("orientación corregida")
    if grande:
        im.thumbnail((MAX_LADO, MAX_LADO), Image.LANCZOS)
        notas.append("reducida a %d px de lado largo" % MAX_LADO)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        fondo = Image.new("RGB", im.size, (255, 255, 255))
        fondo.paste(im, mask=im.split()[-1])
        im = fondo
    else:
        im = im.convert("RGB")
    salida, calidad = ruta.with_name("ajustada.jpg"), 92
    while True:
        im.save(salida, "JPEG", quality=calidad, optimize=True)
        if salida.stat().st_size <= MAX_BYTES or calidad <= 60:
            break
        calidad -= 8
    if salida.stat().st_size > MAX_BYTES:
        raise ImagenError("La imagen sigue pesando más de 10 MB aun comprimida. Súbela más ligera.")
    if tam > MAX_BYTES:
        notas.append("comprimida a menos de 10 MB")
    return salida, "image/jpeg", notas


# ---------------------------------------------------------------- estado de cada publicacion
def _set(db, iid, **kw):
    kw["actualizada"] = ahora()
    db.run("UPDATE facebook_imagenes SET %s WHERE id = %%s" % ", ".join(k + " = %s" for k in kw), list(kw.values()) + [iid])


def _tomar(db, iid):
    """Marca la publicacion como 'subiendo'. Atomico en la base: aunque dos procesos lo intenten, solo uno lo consigue."""
    filas = db.run("UPDATE facebook_imagenes SET estado = 'subiendo', mensaje = %s, actualizada = %s WHERE id = %s "
                   "AND estado IN ('programado', 'vencido', 'fallido') RETURNING id", ("Subiendo la imagen a Facebook...", ahora(), iid))
    return bool(filas)


# ---------------------------------------------------------------- flujo de la foto
def _foto(pagina_id, token, ruta, mime, descripcion):
    """Una sola llamada: sube la foto y la publica con su texto. Un corte aqui es ambiguo (pudo salir): sin_confirmar.
    Devuelve (post_id, foto_id)."""
    with open(ruta, "rb") as fh:
        r = fbp._graph_post("%s/%s/photos" % (fbp.GRAPH, pagina_id), {"message": descripcion, "published": "true", "access_token": token},
                            180, "final", files={"source": (Path(ruta).name, fh, mime)})
    foto_id, post_id = r.get("id"), r.get("post_id")
    if not (foto_id or post_id):
        raise fbp.FBError("Facebook no confirmó la publicación de la imagen.", ambiguo=True)
    return post_id, foto_id


def _publicar(app, iid):
    """Baja la imagen de Drive, la ajusta y la publica en la pagina. Corre en un hilo aparte."""
    db, cfg = app.config["DB"], app.config["DK"]
    p = db.uno("SELECT * FROM facebook_imagenes WHERE id = %s", (iid,))
    if not p:
        return
    c = db.uno("SELECT * FROM facebook_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    if not c:
        _set(db, iid, estado="vencido", mensaje="Facebook no estaba conectado a su hora. Conéctalo y vuelve a programarla: la imagen sigue en IMAGENES.")
        return
    token = cifrado.descifrar(cfg, c["token_enc"])
    if not token:
        db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        _set(db, iid, estado="fallido", mensaje="Hay que volver a conectar la página de Facebook de este grupo.")
        return
    tmp = None
    try:
        tmp = tempfile.mkdtemp(prefix="dk_fbi_")
        with app.app_context():
            ruta, _nombre = tp._bajar(app, p["grupo_id"], p["archivo_id"], tmp)
        ruta, mime, notas = ajustar(ruta)
        post_id, foto_id = _foto(c["pagina_id"], token, ruta, mime, p["descripcion"] or "")
        enlace = "https://www.facebook.com/%s" % post_id if post_id else "https://www.facebook.com/photo/?fbid=%s" % foto_id
        _set(db, iid, estado="publicado", post_id=post_id or foto_id, url=enlace, publicada=ahora(),
             mensaje="Publicada en Facebook." + (" Ajustada: " + ", ".join(notas) + "." if notas else ""))
    except ImagenError as exc:
        _set(db, iid, estado="fallido", mensaje=str(exc)[:300])
        return
    except fbp.FBError as exc:
        if exc.reautorizar:
            db.run("UPDATE facebook_cuentas SET estado = 'reautorizar' WHERE grupo_id = %s", (p["grupo_id"],))
        if exc.ambiguo:
            _set(db, iid, estado="sin_confirmar",
                 mensaje="Se cortó al publicar: revisa Facebook antes de reintentar (podría haberse publicado).")
        else:
            _set(db, iid, estado="fallido", mensaje=str(exc)[:300])
        return
    except tp.BPError as exc:            # la descarga de Drive reutiliza el error de TikTok
        _set(db, iid, estado="fallido", mensaje=str(exc)[:300])
        return
    except Exception as exc:  # noqa: BLE001
        _set(db, iid, estado="fallido", mensaje=("Error: %s" % exc)[:300])
        return
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    # Ya salio en Facebook: pasa a YA PUBLICADOS. Si Drive falla, sigue 'publicado' y el reloj lo vuelve a intentar.
    nota = ("Ajustada: " + ", ".join(notas) + ". ") if notas else ""
    if mover_a_publicados(app, p["grupo_id"], p["archivo_id"]) == "movido":
        _set(db, iid, mensaje="Publicada en Facebook. " + nota + "Pasó a YA PUBLICADOS.")
    else:
        _set(db, iid, mensaje="Publicada en Facebook. " + nota + "No pude moverla a YA PUBLICADOS: se reintenta sola (o muévela a mano en Drive).")


def _lanzar(app, iid):
    threading.Thread(target=_publicar, args=(app, iid), daemon=True).start()


# ---------------------------------------------------------------- programar / cancelar
def programar(app, grupo_id, archivo_id, archivo, descripcion="", cuando=None, forzar=False):
    """Guarda una publicacion LOCAL. cuando=None -> sale ya. Devuelve (id, error)."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    if cuando:
        try:
            dt = tp._parse_cuando(cfg, cuando)
        except (TypeError, ValueError):
            return None, "La fecha de programación no es válida."
        if dt < ahora_local + timedelta(minutes=2):
            return None, "La hora ya pasó o está a menos de 2 minutos."
    else:
        dt = ahora_local
    with _claim:
        if not db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (grupo_id,)):
            return None, "Este grupo no tiene Facebook conectado."
        marcas = ",".join(["%s"] * len(OCUPAN))
        ocupada = db.uno("SELECT id FROM facebook_imagenes WHERE grupo_id = %%s AND archivo_id = %%s AND estado IN (%s)" % marcas,
                         [grupo_id, archivo_id, *OCUPAN])
        if ocupada and not forzar:
            return None, "«%s» ya salió o ya está programada en esta página de Facebook." % archivo
        iid, hora = nuevo_id(), ahora()
        db.run("INSERT INTO facebook_imagenes (id, grupo_id, archivo_id, archivo, descripcion, programada_para, estado, mensaje, creada, actualizada) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
               (iid, grupo_id, archivo_id, archivo, fbp.limpiar(descripcion), tp._iso(dt), "programado",
                "Imagen programada en la app para %s." % tp._iso(dt).replace("T", " ")[:16], hora, hora))
    if not cuando and _tomar(db, iid):
        _lanzar(app, iid)
    return iid, None


def cancelar(app, iid, grupo_id):
    """Solo las programadas o vencidas. La imagen sigue en IMAGENES. Devuelve True si cancelo."""
    filas = app.config["DB"].run(
        "UPDATE facebook_imagenes SET estado = 'cancelado', mensaje = %s, actualizada = %s WHERE id = %s AND grupo_id = %s "
        "AND estado IN ('programado', 'vencido') RETURNING id", ("Cancelada por el usuario.", ahora(), iid, grupo_id))
    return bool(filas)


# ---------------------------------------------------------------- reloj de las programadas
def tick(app):
    """Una vuelta del reloj: dispara las que ya toca, marca las vencidas, da por interrumpidas las que quedaron a medias y
    termina de mover a YA PUBLICADOS las que salieron pero no se pudieron mover."""
    db, cfg = app.config["DB"], app.config["DK"]
    ahora_local = tp._now(cfg)
    limite = tp._iso(ahora_local - timedelta(minutes=tp._tolerancia(cfg)))
    debidas = db.run("SELECT id FROM facebook_imagenes WHERE estado = 'programado' AND programada_para <= %s AND programada_para >= %s "
                     "ORDER BY programada_para", (tp._iso(ahora_local), limite))
    db.run("UPDATE facebook_imagenes SET estado = 'vencido', mensaje = %s, actualizada = %s WHERE estado = 'programado' AND programada_para < %s",
           ("No salió a su hora (la app estaba apagada). Publícala ahora o cancélala.", ahora(), limite))
    corte = (datetime.now(timezone.utc) - timedelta(minutes=HUERFANA_MIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.run("UPDATE facebook_imagenes SET estado = 'sin_confirmar', mensaje = %s, actualizada = %s WHERE estado = 'subiendo' AND actualizada < %s",
           ("Se interrumpió al subir. Revisa Facebook antes de reintentar (podría haberse publicado).", ahora(), corte))
    for r in debidas:
        if _tomar(db, r["id"]):
            _lanzar(app, r["id"])
    for p in db.run("SELECT id, grupo_id, archivo_id FROM facebook_imagenes WHERE estado = 'publicado' AND mensaje LIKE %s "
                    "ORDER BY actualizada LIMIT 5", ("%No pude moverla%",)):
        if mover_a_publicados(app, p["grupo_id"], p["archivo_id"]) == "movido":
            _set(db, p["id"], mensaje="Publicada en Facebook. Pasó a YA PUBLICADOS.")


def iniciar(app):
    """Arranca el reloj en un hilo. Solo lo llama create_app en produccion (las pruebas llaman a tick() a mano)."""
    def bucle():
        while True:
            try:
                tick(app)
            except Exception as exc:  # noqa: BLE001
                print("[facebook imagenes] error: %s" % exc)
            time.sleep(30)
    threading.Thread(target=bucle, daemon=True).start()
