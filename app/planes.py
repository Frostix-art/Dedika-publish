"""Planes de Gema: publicar, cancelar y marcar como ya publicado. Portado de super_gema.py y gema_nueva.py de la app anterior.

Cómo funciona (igual que en la app anterior):
1. Gemini escribe, al final de su respuesta, un bloque <SUPER_PLAN>, <SUPER_HISTORIA>, <SUPER_CANCEL>, <SUPER_MARK> o <SUPER_MOVER> con JSON.
2. El servidor NO se fía de ese JSON: valida cada elemento contra lo real (el grupo es de la persona, el video está en DEDIKA APP,
   la red está conectada, la hora es futura, una publicación de TikTok por día...) y arma una tarjeta con un paso por red y video.
3. No ocurre nada hasta que la persona pulsa Confirmar. Entonces cada paso se ejecuta con las funciones reales de la app
   (tiktok_publicar.programar / cancelar, publicados.marcar) y queda ok o con su error, y se puede reintentar.
Gema nunca dice «ya publiqué»: solo propone.

Diferencias con la app anterior: ya no hay registro ni biblioteca de videos; la fuente de verdad es el Drive del grupo (los videos
sueltos en DEDIKA APP), tiktok_posts y video_publicado. Los videos se nombran por su archivo (no hay códigos). Los grupos
reemplazan a las tres páginas fijas, y la hora que escribe Gemini es la de la persona (se convierte a la hora de la app).

Para sumar una red (YouTube, Facebook...) basta registrar su validador y su ejecutor en REDES_PLAN.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request

from . import drive, facebook_historias as fbh, facebook_imagenes as fbi, facebook_publicar as fbp, gema, publicados, recordatorios, tiktok_publicar as tp, youtube_publicar as yt
from .auth import current_user
from .db import ahora, nuevo_id

bp = Blueprint("planes", __name__)

MAX_PUBLICAR, MAX_CANCELAR, MAX_MARCAR, MAX_MOVER = 30, 100, 50, 100
MAX_RUTA = 6                 # niveles de carpetas que Gemini puede nombrar en una ruta («A/B/C»)
ACTIVOS = ("programado", "vencido", "subiendo", "publicando")   # una publicación asi todavía necesita su archivo donde está
CADUCA_HORAS = 24            # un plan viejo no se confirma: el estado de las cuentas y los videos pudo cambiar
VIDEOS_EN_CONTEXTO = 40      # por grupo, en el estado que lee Gemini (cuida el cupo gratis)
GRUPOS_EN_CONTEXTO = 8
HISTORIAS_EN_CONTEXTO = 15   # clips libres del banco que se nombran en el estado
IMAGENES_EN_CONTEXTO = 15    # imagenes libres de IMAGENES que se nombran en el estado
MINUTOS_MIN = 2              # igual que tiktok_publicar.programar
RE_PLAN = re.compile(r"<SUPER_PLAN>(.*?)</SUPER_PLAN>", re.DOTALL)
RE_CANCEL = re.compile(r"<SUPER_CANCEL>(.*?)</SUPER_CANCEL>", re.DOTALL)
RE_MARK = re.compile(r"<SUPER_MARK>(.*?)</SUPER_MARK>", re.DOTALL)
RE_MOVER = re.compile(r"<SUPER_MOVER>(.*?)</SUPER_MOVER>", re.DOTALL)
RE_HIST = re.compile(r"<SUPER_HISTORIA>(.*?)</SUPER_HISTORIA>", re.DOTALL)
RE_IMAG = re.compile(r"<SUPER_IMAGEN>(.*?)</SUPER_IMAGEN>", re.DOTALL)
RE_REC = re.compile(r"<SUPER_RECORDATORIO>(.*?)</SUPER_RECORDATORIO>", re.DOTALL)
RE_BORRAR_REC = re.compile(r"<SUPER_BORRAR_RECORDATORIO>(.*?)</SUPER_BORRAR_RECORDATORIO>", re.DOTALL)
RE_SUELTA = re.compile(r"</?SUPER_(?:PLAN|CANCEL|MARK|MOVER|HISTORIA|IMAGEN|RECORDATORIO|BORRAR_RECORDATORIO)>")
NOMBRES = publicados.NOMBRES


# ---------------------------------------------------------------- utilidades
def _norm(s):
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(t.split())


def _corto(s, largo=60):
    return " ".join(str(s or "").split())[:largo]


def _sin_ext(nombre):
    n = str(nombre or "").replace("\\", "/").split("/")[-1].strip()
    for e in tp.EXT_VIDEO:
        if n.lower().endswith(e):
            return n[: -len(e)]
    return n


def _clave_arch(nombre):
    return _norm(_sin_ext(nombre))


def _clave_img(nombre):
    """Nombre de una imagen sin carpeta ni extension, normalizado: «Foto 1.JPG» y «foto 1» son la misma."""
    n = str(nombre or "").replace("\\", "/").split("/")[-1].strip()
    for e in fbi.EXT_IMAGEN:
        if n.lower().endswith(e):
            n = n[: -len(e)]
            break
    return _norm(n)


def _natural(texto):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", _norm(texto))]


def _hora(cfg, tz, valor):
    """Hora que escribió Gemini (sin zona = zona de la persona) -> (ISO con zona, fecha sin zona en hora de la app)."""
    t = str(valor or "").strip()
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    dt = datetime.fromisoformat(t)
    if dt.tzinfo is None and tz is not None:
        dt = dt.replace(tzinfo=tz)
    iso = dt.isoformat(timespec="seconds")
    return iso, tp._parse_cuando(cfg, iso)


def _a_zona(cfg, tz, iso_local):
    """Una hora guardada en hora de la app (sin zona) -> 'YYYY-MM-DDTHH:MM' en la zona de la persona."""
    try:
        base = tp._tz(cfg)
        dt = datetime.fromisoformat(str(iso_local))
        if base is not None and tz is not None:
            dt = dt.replace(tzinfo=base).astimezone(tz)
        return dt.strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return str(iso_local)[:16]


def _fecha(valor):
    if valor in (None, "", "null"):
        return None, None
    try:
        return datetime.strptime(str(valor)[:10], "%Y-%m-%d").strftime("%Y-%m-%d"), None
    except ValueError:
        return None, "la fecha «%s» no es válida (usa AAAA-MM-DD)" % _corto(valor, 20)


class _Ctx:
    """Todo lo que la validación necesita de una persona, leído una sola vez (grupos y videos de Drive por grupo)."""

    def __init__(self, app, usuario_id, zona=None):
        self.app, self.db, self.cfg = app, app.config["DB"], app.config["DK"]
        self.tz = gema.zona_de(zona)
        self.usuario_id = usuario_id
        self.grupos = self.db.run("SELECT id, nombre, redes FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id", (usuario_id,))
        self.problemas = []
        self._videos = {}
        self._bancos = {}
        self._imagenes = {}

    def grupo(self, nombre):
        """(grupo, None) o (None, motivo). Sin nombre solo vale si la persona tiene un único grupo."""
        n = _norm(nombre)
        if not n:
            return (self.grupos[0], None) if len(self.grupos) == 1 else (None, "falta decir de qué grupo")
        ok = [g for g in self.grupos if _norm(g["nombre"]) == n or g["id"] == str(nombre)]
        if len(ok) == 1:
            return ok[0], None
        if not ok:
            return None, "no encontré el grupo «%s»" % _corto(nombre)
        return None, "hay varios grupos llamados «%s»" % _corto(nombre)

    def videos(self, g):
        """([{id, nombre, ...}], None) con los videos sueltos en DEDIKA APP del grupo, o (None, motivo)."""
        if g["id"] not in self._videos:
            c = self.db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (g["id"],))
            if not c:
                self._videos[g["id"]] = (None, "no tiene Drive conectado")
            else:
                try:
                    lista = [drive._entrada(f) for f in drive._hijos(c, c["root_id"])
                             if f.get("mimeType") != drive.CARPETA and tp._es_video(f)]
                    self._videos[g["id"]] = (sorted(lista, key=lambda v: _natural(v["nombre"])), None)
                except drive.DriveError as e:
                    self._videos[g["id"]] = (None, "no pude leer su Drive (%s)" % e.mensaje)
        return self._videos[g["id"]]

    def video(self, lista, nombre):
        n = _clave_arch(nombre)
        return next((v for v in lista if n and _clave_arch(v["nombre"]) == n), None) if n else None

    def banco(self, g):
        """([{id, nombre, tipo}], None) con los clips de BANCO DE HISTORIAS del grupo, o (None, motivo)."""
        if g["id"] not in self._bancos:
            clips, _creada, falla = fbh.banco(self.app, g["id"])
            if falla:
                self._bancos[g["id"]] = (None, falla)
            elif clips is None:
                self._bancos[g["id"]] = (None, "no tiene la carpeta BANCO DE HISTORIAS en su Drive")
            elif not clips:
                self._bancos[g["id"]] = (None, "BANCO DE HISTORIAS está vacío")
            else:
                self._bancos[g["id"]] = (clips, None)
        return self._bancos[g["id"]]

    def imagenes(self, g):
        """([{id, nombre}], None) con las imagenes de la carpeta IMAGENES del grupo (en orden natural), o (None, motivo)."""
        if g["id"] not in self._imagenes:
            fotos, _creada, falla = fbi.carpeta(self.app, g["id"], crear=True)   # Drives conectados antes: se repone la carpeta
            if falla:
                self._imagenes[g["id"]] = (None, falla)
            elif fotos is None:
                self._imagenes[g["id"]] = (None, "no tiene la carpeta IMAGENES en su Drive")
            elif not fotos:
                self._imagenes[g["id"]] = (None, "IMAGENES está vacía")
            else:
                self._imagenes[g["id"]] = (sorted(fotos, key=lambda f: _natural(f["nombre"])), None)
        return self._imagenes[g["id"]]


# ---------------------------------------------------------------- publicar: un validador y un ejecutor por red
def _validar_tiktok(ctx, g, v, item, usadas):
    """(datos del paso, None) o (None, motivo). `usadas` = (grupo, dia) que este mismo plan ya ocupa en TikTok."""
    nombre = "«%s» en TikTok (%s)" % (_corto(v["nombre"]), _corto(g["nombre"]))
    t = item.get("tiktok") if isinstance(item.get("tiktok"), dict) else {}
    if not ctx.db.uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (g["id"],)):
        return None, "%s: el grupo no tiene TikTok conectado" % nombre
    caption = str(t.get("caption") or "").strip()
    if len(caption) > tp.CAPTION_MAX:
        return None, "%s: el texto pasa de %d caracteres" % (nombre, tp.CAPTION_MAX)
    forzar = bool(t.get("reintentar") or item.get("reintentar"))
    ahora_local = tp._now(ctx.cfg)
    if t.get("mode") == "now":
        iso, dt = None, ahora_local
    else:
        if not t.get("scheduled_at"):
            return None, "%s: falta la hora de publicación" % nombre
        try:
            iso, dt = _hora(ctx.cfg, ctx.tz, t.get("scheduled_at"))
        except (TypeError, ValueError):
            return None, "%s: la hora no es válida" % nombre
        if dt < ahora_local + timedelta(minutes=MINUTOS_MIN):
            return None, "%s: la hora ya pasó o está a menos de %d minutos" % (nombre, MINUTOS_MIN)
    dia = dt.strftime("%Y-%m-%d")
    if not forzar:
        if (g["id"], dia) in usadas or tp._usadas_dia(ctx.db, g["id"], dia):
            return None, "%s: esa cuenta ya tiene una publicación el %s (solo una por día)" % (nombre, dia)
        marcas = ",".join(["%s"] * len(tp.OCUPAN_DIA))
        if ctx.db.uno("SELECT id FROM tiktok_posts WHERE grupo_id = %s AND archivo_id = %s AND estado IN (" + marcas + ")",
                      [g["id"], v["id"], *tp.OCUPAN_DIA]):
            return None, "%s: ya salió o ya está programado (si quieres repetirlo, pídeme reintentar)" % nombre
    usadas.add((g["id"], dia))
    privacy = t.get("privacy") if t.get("privacy") in tp.PRIVACIES else tp.PRIVACIES[0]
    return {"texto": caption, "cuando": iso, "privacy": privacy, "forzar": forzar}, None


def _ejecutar_tiktok(app, p):
    pid, error = tp.programar(app, p["grupo_id"], p["archivo_id"], p["archivo"], p.get("texto") or "", p.get("privacy"),
                            p.get("cuando") or None, forzar=bool(p.get("forzar")))
    if error:
        return False, error
    p["post_id"] = pid
    if p.get("cuando"):
        return True, "Programado. Se publica solo a su hora (la app debe estar en línea)."
    return True, "Publicando ahora en TikTok."


def _validar_youtube(ctx, g, v, item, usadas):
    """(datos del paso, None) o (None, motivo). YouTube no tiene límite por día; solo la cuota diaria del proyecto."""
    nombre = "«%s» en YouTube (%s)" % (_corto(v["nombre"]), _corto(g["nombre"]))
    y = item.get("youtube") if isinstance(item.get("youtube"), dict) else {}
    c = ctx.db.uno("SELECT estado FROM youtube_cuentas WHERE grupo_id = %s", (g["id"],))
    if not c:
        return None, "%s: el grupo no tiene YouTube conectado" % nombre
    if c["estado"] != "conectado":
        return None, "%s: el canal necesita volver a autorizarse (pulsa Probar en la pantalla de YouTube)" % nombre
    titulo = str(y.get("titulo") or "").strip()
    if len(titulo) > yt.TITULO_MAX:
        return None, "%s: el título pasa de %d caracteres" % (nombre, yt.TITULO_MAX)
    desc = str(y.get("description") or y.get("descripcion") or "").strip()
    if len(desc) > yt.DESC_MAX:
        return None, "%s: la descripción pasa de %d caracteres" % (nombre, yt.DESC_MAX)
    forzar = bool(y.get("reintentar") or item.get("reintentar"))
    ahora_local = tp._now(ctx.cfg)
    if y.get("mode") == "now":
        iso, dt = None, ahora_local
    else:
        if not y.get("scheduled_at"):
            return None, "%s: falta la hora de publicación" % nombre
        try:
            iso, dt = _hora(ctx.cfg, ctx.tz, y.get("scheduled_at"))
        except (TypeError, ValueError):
            return None, "%s: la hora no es válida" % nombre
        if dt < ahora_local + timedelta(minutes=MINUTOS_MIN):
            return None, "%s: la hora ya pasó o está a menos de %d minutos" % (nombre, MINUTOS_MIN)
    if not forzar:
        marcas = ",".join(["%s"] * len(yt.OCUPAN))
        if ctx.db.uno("SELECT id FROM youtube_posts WHERE grupo_id = %s AND archivo_id = %s AND estado IN (" + marcas + ")",
                      [g["id"], v["id"], *yt.OCUPAN]):
            return None, "%s: ya salió o ya está programado (si quieres repetirlo, pídeme reintentar)" % nombre
    privacidad = y.get("privacidad") if y.get("privacidad") in yt.PRIVACIDADES else yt.PRIVACIDADES[0]
    return {"titulo": yt.limpiar(titulo, yt.TITULO_MAX), "texto": desc, "tags": yt.limpiar_tags(y.get("tags")),
            "cuando": iso, "privacy": privacidad, "forzar": forzar}, None


def _ejecutar_youtube(app, p):
    pid, error = yt.programar(app, p["grupo_id"], p["archivo_id"], p["archivo"], p.get("titulo") or "", p.get("texto") or "",
                            p.get("tags"), p.get("privacy"), p.get("cuando") or None, forzar=bool(p.get("forzar")))
    if error:
        return False, error
    p["post_id"] = pid
    if p.get("cuando"):
        return True, "Programado. Se publica solo a su hora (la app debe estar en línea)."
    return True, "Publicando ahora en YouTube."


def _validar_facebook(ctx, g, v, item, usadas):
    """(datos del paso, None) o (None, motivo). Facebook se publica como Reel; no hay límite por día en la app."""
    nombre = "«%s» en Facebook (%s)" % (_corto(v["nombre"]), _corto(g["nombre"]))
    f = item.get("facebook") if isinstance(item.get("facebook"), dict) else {}
    c = ctx.db.uno("SELECT estado FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],))
    if not c:
        return None, "%s: el grupo no tiene Facebook conectado" % nombre
    if c["estado"] != "conectado":
        return None, "%s: la página necesita volver a conectarse (pulsa Probar en la pantalla de Facebook)" % nombre
    desc = str(f.get("description") or f.get("descripcion") or f.get("caption") or "").strip()
    if len(desc) > fbp.DESC_MAX:
        return None, "%s: el texto pasa de %d caracteres" % (nombre, fbp.DESC_MAX)
    forzar = bool(f.get("reintentar") or item.get("reintentar"))
    ahora_local = tp._now(ctx.cfg)
    if f.get("mode") == "now":
        iso, dt = None, ahora_local
    else:
        if not f.get("scheduled_at"):
            return None, "%s: falta la hora de publicación" % nombre
        try:
            iso, dt = _hora(ctx.cfg, ctx.tz, f.get("scheduled_at"))
        except (TypeError, ValueError):
            return None, "%s: la hora no es válida" % nombre
        if dt < ahora_local + timedelta(minutes=MINUTOS_MIN):
            return None, "%s: la hora ya pasó o está a menos de %d minutos" % (nombre, MINUTOS_MIN)
    if not forzar:
        marcas = ",".join(["%s"] * len(fbp.OCUPAN))
        if ctx.db.uno("SELECT id FROM facebook_posts WHERE grupo_id = %s AND archivo_id = %s AND estado IN (" + marcas + ")",
                      [g["id"], v["id"], *fbp.OCUPAN]):
            return None, "%s: ya salió o ya está programado (si quieres repetirlo, pídeme reintentar)" % nombre
    return {"texto": desc, "cuando": iso, "forzar": forzar}, None


def _ejecutar_facebook(app, p):
    pid, error = fbp.programar(app, p["grupo_id"], p["archivo_id"], p["archivo"], p.get("texto") or "",
                             p.get("cuando") or None, forzar=bool(p.get("forzar")))
    if error:
        return False, error
    p["post_id"] = pid
    if p.get("cuando"):
        return True, "Programado. Se publica solo a su hora (la app debe estar en línea)."
    return True, "Publicando ahora en Facebook."


REDES_PLAN = {"tiktok": {"validar": _validar_tiktok, "ejecutar": _ejecutar_tiktok},
              "youtube": {"validar": _validar_youtube, "ejecutar": _ejecutar_youtube},
              "facebook": {"validar": _validar_facebook, "ejecutar": _ejecutar_facebook}}


def _plan_publicar(ctx, raw):
    if not isinstance(raw, list) or not raw:
        return None, None
    if len(raw) > MAX_PUBLICAR:
        return None, "⚠ Cancelé la propuesta: trae %d elementos y el máximo es %d. No se preparó nada. Pídela por partes." % (len(raw), MAX_PUBLICAR)
    pasos, vistos, usadas = [], set(), set()
    for it in raw:
        if not isinstance(it, dict):
            ctx.problemas.append("un elemento de la propuesta no es válido")
            continue
        g, motivo = ctx.grupo(it.get("grupo"))
        if not g:
            ctx.problemas.append(motivo)
            continue
        lista, motivo = ctx.videos(g)
        if lista is None:
            ctx.problemas.append("«%s» %s" % (_corto(g["nombre"]), motivo))
            continue
        v = ctx.video(lista, it.get("archivo"))
        if not v:
            ctx.problemas.append("«%s» no está en DEDIKA APP de %s (puede que ya esté en YA PUBLICADOS o que el nombre no coincida)"
                                 % (_corto(it.get("archivo")), _corto(g["nombre"])))
            continue
        redes = [r for r in dict.fromkeys(it.get("redes") or []) if r in publicados.REDES_VIDEO]
        if not redes:
            ctx.problemas.append("«%s» no trae redes" % _corto(v["nombre"]))
            continue
        for red in redes:
            if (g["id"], v["id"], red) in vistos:
                continue
            vistos.add((g["id"], v["id"], red))
            adaptador = REDES_PLAN.get(red)
            if not adaptador:
                ctx.problemas.append("«%s»: %s todavía no se publica desde la app" % (_corto(v["nombre"]), NOMBRES[red]))
                continue
            datos, motivo = adaptador["validar"](ctx, g, v, it, usadas)
            if motivo:
                ctx.problemas.append(motivo)
                continue
            pasos.append(dict(datos, id="p%d" % (len(pasos) + 1), accion="publicar", red=red, grupo_id=g["id"], grupo=g["nombre"],
                              archivo_id=v["id"], archivo=v["nombre"], estado="pendiente", mensaje=None))
    if not pasos:
        return None, _aviso(ctx, "No pude preparar ninguna publicación.")
    resumen = "%d publicación(es) en %d video(s)" % (len(pasos), len({(p["grupo_id"], p["archivo_id"]) for p in pasos}))
    return {"tipo": "publicar", "resumen": resumen, "pasos": pasos}, _aviso(ctx)


# ---------------------------------------------------------------- historias de Facebook (del BANCO DE HISTORIAS, sin texto)
def _plan_historia(ctx, raw):
    if not isinstance(raw, list) or not raw:
        return None, None
    if len(raw) > MAX_PUBLICAR:
        return None, "⚠ Cancelé la propuesta: trae %d historias y el máximo es %d. No se preparó nada. Pídela por partes." % (len(raw), MAX_PUBLICAR)
    pasos, tomadas = [], set()
    for it in raw:
        if not isinstance(it, dict):
            ctx.problemas.append("un elemento de la propuesta no es válido")
            continue
        g, motivo = ctx.grupo(it.get("grupo"))
        if not g:
            ctx.problemas.append(motivo)
            continue
        nombre = "historia de Facebook (%s)" % _corto(g["nombre"])
        c = ctx.db.uno("SELECT estado FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],))
        if not c:
            ctx.problemas.append("%s: el grupo no tiene Facebook conectado" % nombre)
            continue
        if c["estado"] != "conectado":
            ctx.problemas.append("%s: la página necesita volver a conectarse (pulsa Probar en la pantalla de Facebook)" % nombre)
            continue
        clips, motivo = ctx.banco(g)
        if clips is None:
            ctx.problemas.append("%s: %s" % (nombre, motivo))
            continue
        usados = fbh.en_uso(ctx.db, g["id"]) | {i for (gid, i) in tomadas if gid == g["id"]}
        pedido = it.get("archivo")
        if pedido:
            n = _clave_arch(pedido)
            clip = next((k for k in clips if n and _clave_arch(k["nombre"]) == n), None)
            if not clip:
                ctx.problemas.append("«%s» no está en BANCO DE HISTORIAS de %s" % (_corto(pedido), _corto(g["nombre"])))
                continue
            if clip["id"] in usados:
                ctx.problemas.append("«%s» ya tiene una historia programada o en curso" % _corto(clip["nombre"]))
                continue
        else:
            libres = [k for k in clips if k["id"] not in usados]
            if not libres:
                ctx.problemas.append("%s: no quedan clips libres en el banco (todos tienen una historia programada o en curso)" % nombre)
                continue
            clip = fbh.sortear(libres)[0]
        ahora_local = tp._now(ctx.cfg)
        if it.get("mode") == "now":
            iso, dt = None, ahora_local
        else:
            if not it.get("scheduled_at"):
                ctx.problemas.append("%s: falta la hora de publicación" % nombre)
                continue
            try:
                iso, dt = _hora(ctx.cfg, ctx.tz, it.get("scheduled_at"))
            except (TypeError, ValueError):
                ctx.problemas.append("%s: la hora no es válida" % nombre)
                continue
            if dt < ahora_local + timedelta(minutes=MINUTOS_MIN):
                ctx.problemas.append("%s: la hora ya pasó o está a menos de %d minutos" % (nombre, MINUTOS_MIN))
                continue
        tomadas.add((g["id"], clip["id"]))
        pasos.append(dict(id="p%d" % (len(pasos) + 1), accion="publicar", red="facebook", tipo="historia", clip_tipo=clip["tipo"],
                          texto="", cuando=iso, grupo_id=g["id"], grupo=g["nombre"], archivo_id=clip["id"], archivo=clip["nombre"],
                          estado="pendiente", mensaje=None))
    if not pasos:
        return None, _aviso(ctx, "No pude preparar ninguna historia.")
    return {"tipo": "publicar", "resumen": "%d historia(s) de Facebook, sin texto, del banco de historias" % len(pasos), "pasos": pasos}, _aviso(ctx)


def _ejecutar_historia(app, p):
    pid, error = fbh.programar(app, p["grupo_id"], p["archivo_id"], p["archivo"], p.get("clip_tipo") or "video", p.get("cuando") or None)
    if error:
        return False, error
    p["post_id"] = pid
    if p.get("cuando"):
        return True, "Programada. Sale sola a su hora (la app debe estar en línea)."
    return True, "Subiendo la historia a Facebook ahora."


def _cancelables_historias(ctx, grupos, desde, hasta, archivos):
    if not grupos:
        return []
    ids = [g["id"] for g in grupos]
    nombres = {g["id"]: g["nombre"] for g in grupos}
    filas = ctx.db.run("SELECT * FROM facebook_historias WHERE grupo_id IN (" + ",".join(["%s"] * len(ids)) + ") "
                       "AND estado IN ('programado', 'vencido') ORDER BY programada_para", ids)
    claves = {_clave_arch(a) for a in archivos}
    out = []
    for p in filas:
        dia = str(p["programada_para"])[:10]
        if (desde and dia < desde) or (hasta and dia > hasta) or (claves and _clave_arch(p["archivo"]) not in claves):
            continue
        out.append(dict(accion="cancelar", red="facebook", tipo="historia", grupo_id=p["grupo_id"], grupo=nombres[p["grupo_id"]],
                        archivo_id=p["archivo_id"], archivo=p["archivo"], post_id=p["id"],
                        cuando=_a_zona(ctx.cfg, ctx.tz, p["programada_para"]), estado="pendiente", mensaje=None))
    return out


# ---------------------------------------------------------------- imagenes de Facebook (de la carpeta IMAGENES, con texto)
def _plan_imagen(ctx, raw):
    if not isinstance(raw, list) or not raw:
        return None, None
    if len(raw) > MAX_PUBLICAR:
        return None, "⚠ Cancelé la propuesta: trae %d imágenes y el máximo es %d. No se preparó nada. Pídela por partes." % (len(raw), MAX_PUBLICAR)
    pasos, tomadas = [], set()
    for it in raw:
        if not isinstance(it, dict):
            ctx.problemas.append("un elemento de la propuesta no es válido")
            continue
        g, motivo = ctx.grupo(it.get("grupo"))
        if not g:
            ctx.problemas.append(motivo)
            continue
        nombre = "imagen de Facebook (%s)" % _corto(g["nombre"])
        c = ctx.db.uno("SELECT estado FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],))
        if not c:
            ctx.problemas.append("%s: el grupo no tiene Facebook conectado" % nombre)
            continue
        if c["estado"] != "conectado":
            ctx.problemas.append("%s: la página necesita volver a conectarse (pulsa Probar en la pantalla de Facebook)" % nombre)
            continue
        fotos, motivo = ctx.imagenes(g)
        if fotos is None:
            ctx.problemas.append("%s: %s" % (nombre, motivo))
            continue
        forzar = bool(it.get("reintentar"))
        usadas = fbi.en_uso(ctx.db, g["id"]) | {i for (gid, i) in tomadas if gid == g["id"]}
        pedido = it.get("archivo")
        if pedido:
            n = _clave_img(pedido)
            foto = next((k for k in fotos if n and _clave_img(k["nombre"]) == n), None)
            if not foto:
                ctx.problemas.append("«%s» no está en IMAGENES de %s (puede que ya esté en YA PUBLICADOS o que el nombre no coincida)"
                                     % (_corto(pedido), _corto(g["nombre"])))
                continue
            if foto["id"] in usadas and not forzar:
                ctx.problemas.append("«%s» ya salió o ya está programada en Facebook (si quieres repetirla, pídeme reintentar)" % _corto(foto["nombre"]))
                continue
        else:
            libres = [k for k in fotos if k["id"] not in usadas]
            if not libres:
                ctx.problemas.append("%s: no quedan imágenes libres en IMAGENES (todas están programadas o ya salieron)" % nombre)
                continue
            foto = libres[0]
        desc = str(it.get("description") or it.get("descripcion") or it.get("caption") or "").strip()
        if len(desc) > fbp.DESC_MAX:
            ctx.problemas.append("«%s»: el texto pasa de %d caracteres" % (_corto(foto["nombre"]), fbp.DESC_MAX))
            continue
        ahora_local = tp._now(ctx.cfg)
        if it.get("mode") == "now":
            iso, dt = None, ahora_local
        else:
            if not it.get("scheduled_at"):
                ctx.problemas.append("«%s»: falta la hora de publicación" % _corto(foto["nombre"]))
                continue
            try:
                iso, dt = _hora(ctx.cfg, ctx.tz, it.get("scheduled_at"))
            except (TypeError, ValueError):
                ctx.problemas.append("«%s»: la hora no es válida" % _corto(foto["nombre"]))
                continue
            if dt < ahora_local + timedelta(minutes=MINUTOS_MIN):
                ctx.problemas.append("«%s»: la hora ya pasó o está a menos de %d minutos" % (_corto(foto["nombre"]), MINUTOS_MIN))
                continue
        tomadas.add((g["id"], foto["id"]))
        pasos.append(dict(id="p%d" % (len(pasos) + 1), accion="publicar", red="facebook", tipo="imagen", texto=desc, cuando=iso,
                          forzar=forzar, grupo_id=g["id"], grupo=g["nombre"], archivo_id=foto["id"], archivo=foto["nombre"],
                          estado="pendiente", mensaje=None))
    if not pasos:
        return None, _aviso(ctx, "No pude preparar ninguna imagen.")
    return {"tipo": "publicar", "resumen": "%d imagen(es) de Facebook, de la carpeta IMAGENES (al salir pasan a YA PUBLICADOS)" % len(pasos),
            "pasos": pasos}, _aviso(ctx)


def _ejecutar_imagen(app, p):
    pid, error = fbi.programar(app, p["grupo_id"], p["archivo_id"], p["archivo"], p.get("texto") or "", p.get("cuando") or None,
                               forzar=bool(p.get("forzar")))
    if error:
        return False, error
    p["post_id"] = pid
    if p.get("cuando"):
        return True, "Programada. Sale sola a su hora (la app debe estar en línea) y entonces pasa a YA PUBLICADOS."
    return True, "Subiendo la imagen a Facebook ahora."


def _cancelables_imagenes(ctx, grupos, desde, hasta, archivos):
    if not grupos:
        return []
    ids = [g["id"] for g in grupos]
    nombres = {g["id"]: g["nombre"] for g in grupos}
    filas = ctx.db.run("SELECT * FROM facebook_imagenes WHERE grupo_id IN (" + ",".join(["%s"] * len(ids)) + ") "
                       "AND estado IN ('programado', 'vencido') ORDER BY programada_para", ids)
    claves = {_clave_img(a) for a in archivos}
    out = []
    for p in filas:
        dia = str(p["programada_para"])[:10]
        if (desde and dia < desde) or (hasta and dia > hasta) or (claves and _clave_img(p["archivo"]) not in claves):
            continue
        out.append(dict(accion="cancelar", red="facebook", tipo="imagen", grupo_id=p["grupo_id"], grupo=nombres[p["grupo_id"]],
                        archivo_id=p["archivo_id"], archivo=p["archivo"], post_id=p["id"],
                        cuando=_a_zona(ctx.cfg, ctx.tz, p["programada_para"]), estado="pendiente", mensaje=None))
    return out


# ---------------------------------------------------------------- recordatorios (se guardan y salen en la campanita)
MAX_RECORDAR = 20


def _plan_recordar(ctx, raw):
    if not isinstance(raw, list) or not raw:
        return None, None
    if len(raw) > MAX_RECORDAR:
        return None, "⚠ Cancelé la propuesta: trae %d recordatorios y el máximo es %d. No se preparó nada. Pídela por partes." % (len(raw), MAX_RECORDAR)
    pasos, ahora_local = [], tp._now(ctx.cfg)
    for it in raw:
        if not isinstance(it, dict):
            ctx.problemas.append("un elemento de la propuesta no es válido")
            continue
        texto = " ".join(str(it.get("texto") or "").split())
        if not texto:
            ctx.problemas.append("a un recordatorio le falta el texto")
            continue
        corto = "«%s»" % _corto(texto, 40)
        if len(texto) > recordatorios.MAX_TEXTO:
            ctx.problemas.append("%s: el texto pasa de %d caracteres" % (corto, recordatorios.MAX_TEXTO))
            continue
        ev_raw = str(it.get("evento") or "").strip() or None
        av_raw = str(it.get("avisar") or "").strip() or None
        evento = ev_dt = None
        if ev_raw:
            try:
                if len(ev_raw) == 10:
                    datetime.strptime(ev_raw, "%Y-%m-%d")
                    evento = ev_raw
                else:
                    evento, ev_dt = _hora(ctx.cfg, ctx.tz, ev_raw)
            except (TypeError, ValueError):
                ctx.problemas.append("%s: la fecha del evento no es válida" % corto)
                continue
        por_defecto = False
        try:
            if av_raw:
                if len(av_raw) == 10:                    # solo fecha: el aviso sale a la hora de costumbre
                    av_raw += "T%02d:00:00" % recordatorios.HORA_AVISO
                iso, dt = _hora(ctx.cfg, ctx.tz, av_raw)
            elif evento:                                 # no dijo cuándo avisar: un día antes
                por_defecto = True
                if ev_dt is not None:
                    iso, dt = _hora(ctx.cfg, ctx.tz, (datetime.fromisoformat(evento) - recordatorios.ANTES).isoformat(timespec="seconds"))
                else:
                    dia = datetime.strptime(evento, "%Y-%m-%d") - recordatorios.ANTES
                    iso, dt = _hora(ctx.cfg, ctx.tz, dia.strftime("%Y-%m-%dT") + "%02d:00:00" % recordatorios.HORA_AVISO)
            else:
                ctx.problemas.append("%s: falta la fecha del evento o cuándo avisar" % corto)
                continue
        except (TypeError, ValueError):
            ctx.problemas.append("%s: la hora del aviso no es válida" % corto)
            continue
        if dt < ahora_local + timedelta(minutes=1):
            ctx.problemas.append("%s: %s" % (corto, "el aviso de un día antes ya pasó; dime a qué hora quieres que te avise" if por_defecto
                                             else "la hora del aviso ya pasó"))
            continue
        pasos.append(dict(id="p%d" % (len(pasos) + 1), accion="recordar", tipo="recordatorio", texto=texto, evento=evento, cuando=iso,
                          por_defecto=por_defecto, usuario_id=ctx.usuario_id, grupo="", estado="pendiente", mensaje=None))
    if not pasos:
        return None, _aviso(ctx, "No pude preparar ningún recordatorio.")
    return {"tipo": "recordar", "resumen": "%d recordatorio(s) que saldrán en la campanita a su hora" % len(pasos), "pasos": pasos}, _aviso(ctx)


def _ejecutar_recordar(app, p):
    _rid, ya = recordatorios.guardar(app, p["usuario_id"], p["texto"], p.get("evento"), p["cuando"])
    return True, "Ya lo tenías guardado." if ya else "Guardado. Te aviso en la campanita a su hora."


# ---------------------------------------------------------------- cancelar
def _grupos_filtro(ctx, nombre):
    if nombre in (None, "", "null"):
        return ctx.grupos, None
    g, motivo = ctx.grupo(nombre)
    return ([g] if g else []), motivo


def _cancelables_tiktok(ctx, grupos, desde, hasta, archivos):
    if not grupos:
        return []
    ids = [g["id"] for g in grupos]
    nombres = {g["id"]: g["nombre"] for g in grupos}
    filas = ctx.db.run("SELECT * FROM tiktok_posts WHERE grupo_id IN (" + ",".join(["%s"] * len(ids)) + ") "
                       "AND estado IN ('programado', 'vencido') ORDER BY programada_para", ids)
    claves = {_clave_arch(a) for a in archivos}
    out = []
    for p in filas:
        dia = str(p["programada_para"])[:10]
        if (desde and dia < desde) or (hasta and dia > hasta) or (claves and _clave_arch(p["archivo"]) not in claves):
            continue
        out.append(dict(accion="cancelar", red="tiktok", grupo_id=p["grupo_id"], grupo=nombres[p["grupo_id"]], archivo_id=p["archivo_id"],
                        archivo=p["archivo"], post_id=p["id"], cuando=_a_zona(ctx.cfg, ctx.tz, p["programada_para"]),
                        estado="pendiente", mensaje=None))
    return out


def _cancelables_youtube(ctx, grupos, desde, hasta, archivos):
    if not grupos:
        return []
    ids = [g["id"] for g in grupos]
    nombres = {g["id"]: g["nombre"] for g in grupos}
    filas = ctx.db.run("SELECT * FROM youtube_posts WHERE grupo_id IN (" + ",".join(["%s"] * len(ids)) + ") "
                       "AND estado IN ('programado', 'vencido') ORDER BY programada_para", ids)
    claves = {_clave_arch(a) for a in archivos}
    out = []
    for p in filas:
        dia = str(p["programada_para"])[:10]
        if (desde and dia < desde) or (hasta and dia > hasta) or (claves and _clave_arch(p["archivo"]) not in claves):
            continue
        out.append(dict(accion="cancelar", red="youtube", grupo_id=p["grupo_id"], grupo=nombres[p["grupo_id"]], archivo_id=p["archivo_id"],
                        archivo=p["archivo"], post_id=p["id"], cuando=_a_zona(ctx.cfg, ctx.tz, p["programada_para"]),
                        estado="pendiente", mensaje=None))
    return out


def _cancelables_facebook(ctx, grupos, desde, hasta, archivos):
    if not grupos:
        return []
    ids = [g["id"] for g in grupos]
    nombres = {g["id"]: g["nombre"] for g in grupos}
    filas = ctx.db.run("SELECT * FROM facebook_posts WHERE grupo_id IN (" + ",".join(["%s"] * len(ids)) + ") "
                       "AND estado IN ('programado', 'vencido') ORDER BY programada_para", ids)
    claves = {_clave_arch(a) for a in archivos}
    out = []
    for p in filas:
        dia = str(p["programada_para"])[:10]
        if (desde and dia < desde) or (hasta and dia > hasta) or (claves and _clave_arch(p["archivo"]) not in claves):
            continue
        out.append(dict(accion="cancelar", red="facebook", grupo_id=p["grupo_id"], grupo=nombres[p["grupo_id"]], archivo_id=p["archivo_id"],
                        archivo=p["archivo"], post_id=p["id"], cuando=_a_zona(ctx.cfg, ctx.tz, p["programada_para"]),
                        estado="pendiente", mensaje=None))
    return out


CANCELABLES = {"tiktok": _cancelables_tiktok, "youtube": _cancelables_youtube, "facebook": _cancelables_facebook}
CANCELADORES = {"tiktok": tp.cancelar, "youtube": yt.cancelar, "facebook": fbp.cancelar}


def _plan_cancelar(ctx, raw):
    if not isinstance(raw, dict):
        return None, "⚠ No entendí qué cancelar. No cancelé nada."
    grupos, motivo = _grupos_filtro(ctx, raw.get("grupo"))
    if motivo:
        return None, "⚠ No cancelé nada: " + motivo + "."
    desde, e1 = _fecha(raw.get("desde"))
    hasta, e2 = _fecha(raw.get("hasta"))
    if e1 or e2:
        return None, "⚠ No cancelé nada: " + (e1 or e2) + "."
    quiere_hist = raw.get("historias") is True
    quiere_img = raw.get("imagenes") is True
    if (quiere_hist or quiere_img) and raw.get("redes") == []:
        redes = []      # solo historias o imagenes
    else:
        pedidas = [r for r in (raw.get("redes") or list(CANCELABLES)) if r in publicados.REDES_VIDEO]
        redes = [r for r in pedidas if r in CANCELABLES]
    if not redes and not (quiere_hist or quiere_img):
        return None, "⚠ Por ahora solo puedo cancelar programadas de TikTok, YouTube y Facebook. No cancelé nada."
    archivos = [a for a in (raw.get("archivos") or []) if isinstance(a, str)]
    items = [it for r in redes for it in CANCELABLES[r](ctx, grupos, desde, hasta, archivos)]
    if quiere_hist:
        items += _cancelables_historias(ctx, grupos, desde, hasta, archivos)
    if quiere_img:
        items += _cancelables_imagenes(ctx, grupos, desde, hasta, archivos)
    if not items:
        return None, "No encontré nada programado con ese filtro. No cancelé nada."
    if len(items) > MAX_CANCELAR:
        return None, "⚠ Eso son %d publicaciones y el máximo por vez es %d. No cancelé nada: pídelo por partes." % (len(items), MAX_CANCELAR)
    for i, it in enumerate(items, 1):
        it["id"] = "p%d" % i
    return {"tipo": "cancelar", "resumen": "%d publicación(es) programada(s) que se quitarían del calendario" % len(items),
            "pasos": items}, None


# ---------------------------------------------------------------- marcar como ya publicado
def _plan_marcar(ctx, raw):
    if not isinstance(raw, dict):
        return None, "⚠ No entendí qué marcar. No marqué nada."
    red = raw.get("red")
    if red not in publicados.REDES_VIDEO:
        return None, "⚠ No marqué nada: dime en qué red salió (Facebook, YouTube o TikTok)."
    g, motivo = ctx.grupo(raw.get("grupo"))
    if not g:
        return None, "⚠ No marqué nada: " + motivo + "."
    if red not in publicados.requeridas(ctx.db, g["id"]):
        return None, "⚠ No marqué nada: %s no usa %s." % (_corto(g["nombre"]), NOMBRES[red])
    lista, motivo = ctx.videos(g)
    if lista is None:
        return None, "⚠ No marqué nada: «%s» %s." % (_corto(g["nombre"]), motivo)
    ya = {v["id"] for v in lista if red in publicados.publicadas(ctx.db, g["id"], v["id"])}
    if raw.get("todos_pendientes"):
        elegidos = [v for v in lista if v["id"] not in ya]
    else:
        elegidos = []
        for nombre in [a for a in (raw.get("archivos") or []) if isinstance(a, str)]:
            v = ctx.video(lista, nombre)
            if not v:
                ctx.problemas.append("«%s» no está en DEDIKA APP de %s" % (_corto(nombre), _corto(g["nombre"])))
            elif v["id"] in ya:
                ctx.problemas.append("«%s» ya estaba marcado en %s" % (_corto(v["nombre"]), NOMBRES[red]))
            elif v not in elegidos:
                elegidos.append(v)
    if not elegidos:
        return None, _aviso(ctx, "No hay nada que marcar.")
    if len(elegidos) > MAX_MARCAR:
        return None, "⚠ Son %d videos y el máximo por vez es %d. No marqué nada: pídelo por partes." % (len(elegidos), MAX_MARCAR)
    pasos = [dict(id="p%d" % i, accion="marcar", red=red, grupo_id=g["id"], grupo=g["nombre"], archivo_id=v["id"], archivo=v["nombre"],
                  estado="pendiente", mensaje=None) for i, v in enumerate(elegidos, 1)]
    return {"tipo": "marcar", "resumen": "%d video(s) que se marcarían como ya publicados en %s (no se publica nada)"
            % (len(pasos), NOMBRES[red]), "pasos": pasos}, _aviso(ctx)


def _aviso(ctx, inicio=None):
    partes = [inicio] if inicio else []
    if ctx.problemas:
        partes.append("⚠ No incluí: " + "; ".join(ctx.problemas) + ".")
    return " ".join(partes) or None


# ---------------------------------------------------------------- mover archivos entre carpetas de Drive
def _quitar_ext(nombre):
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", str(nombre or "").strip())


def _en_uso(db, grupo_id, archivo_id):
    """True si ese archivo tiene una publicación programada o en curso en alguna red: no se mueve hasta cancelarla,
    porque los publicadores lo buscan por su id dentro de DEDIKA APP y la programación vive en la app."""
    marcas = ",".join(["%s"] * len(ACTIVOS))
    for tabla in ("tiktok_posts", "youtube_posts", "facebook_posts"):
        if db.uno("SELECT 1 AS hay FROM " + tabla + " WHERE grupo_id = %s AND archivo_id = %s AND estado IN (" + marcas + ")",
                  (grupo_id, archivo_id) + ACTIVOS):
            return True
    return False


def _carpeta_de(c, texto):
    """(id, nombre, motivo): la carpeta que nombró Gemini, siempre dentro de DEDIKA APP. Acepta «YA PUBLICADOS» o una ruta
    «YA PUBLICADOS/Temporada 1» (separada con / o >). Vacío o «DEDIKA APP» = la carpeta principal del grupo."""
    partes = [p.strip() for p in re.split(r"[\\/>]+", str(texto or "")) if p.strip()]
    if partes and _norm(partes[0]) == _norm(drive.RAIZ):
        partes = partes[1:]
    if len(partes) > MAX_RUTA:
        return None, None, "la ruta «%s» es demasiado larga" % _corto(texto, 80)
    actual, nombre = c["root_id"], drive.RAIZ
    for parte in partes:
        hijas = [h for h in drive._hijos(c, actual) if h.get("mimeType") == drive.CARPETA and _norm(h.get("name")) == _norm(parte)]
        if not hijas:
            return None, None, "no encontré la carpeta «%s» dentro de %s" % (_corto(parte), _corto(nombre))
        if len(hijas) > 1:
            return None, None, "hay varias carpetas llamadas «%s» dentro de %s" % (_corto(parte), _corto(nombre))
        actual, nombre = hijas[0]["id"], hijas[0].get("name") or parte
    return actual, nombre, None


def _hallar(hijos, nombre):
    """Elementos de una carpeta que se llaman como dijo Gemini (sin importar mayúsculas, acentos ni, si falta, la extensión)."""
    n = _norm(nombre)
    exactos = [h for h in hijos if _norm(h.get("name")) == n]
    if exactos:
        return exactos
    sin = _norm(_quitar_ext(nombre))
    return [h for h in hijos if sin and h.get("mimeType") != drive.CARPETA and _norm(_quitar_ext(h.get("name"))) == sin]


def _pasos_mover(ctx, raw):
    g, motivo = ctx.grupo(raw.get("grupo"))
    if not g:
        ctx.problemas.append(motivo)
        return []
    c = ctx.db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (g["id"],))
    if not c:
        ctx.problemas.append("«%s» no tiene Drive conectado" % _corto(g["nombre"]))
        return []
    if not str(raw.get("destino") or "").strip():
        ctx.problemas.append("falta decir a qué carpeta mover (grupo «%s»)" % _corto(g["nombre"]))
        return []
    try:
        origen_id, origen, motivo = _carpeta_de(c, raw.get("origen"))
        if not motivo:
            destino_id, destino, motivo = _carpeta_de(c, raw.get("destino"))
        if motivo:
            ctx.problemas.append(motivo)
            return []
        if origen_id == destino_id:
            ctx.problemas.append("el origen y el destino son la misma carpeta (%s)" % _corto(origen))
            return []
        ruta_destino = [x["id"] for x in drive._cadena(c, destino_id)]
        hijos = drive._hijos(c, origen_id)
        en_destino = {}
        for h in drive._hijos(c, destino_id):
            en_destino.setdefault(_norm(h.get("name")), []).append(h)
    except drive.DriveError as e:
        ctx.problemas.append("no pude leer el Drive de «%s» (%s)" % (_corto(g["nombre"]), e.mensaje))
        return []
    if raw.get("todos") is True:
        elegidos = [h for h in hijos if h.get("mimeType") != drive.CARPETA]    # las subcarpetas solo se mueven si se nombran
        if not elegidos:
            ctx.problemas.append("no hay archivos sueltos en %s" % _corto(origen))
    else:
        elegidos = []
        for nombre in [a for a in (raw.get("archivos") or []) if isinstance(a, str)]:
            hallados = _hallar(hijos, nombre)
            if not hallados:
                ctx.problemas.append("«%s» no está en %s" % (_corto(nombre), _corto(origen)))
            elif len(hallados) > 1:
                ctx.problemas.append("hay varios elementos llamados «%s» en %s" % (_corto(nombre), _corto(origen)))
            elif hallados[0] not in elegidos:
                elegidos.append(hallados[0])
    reemplazar = raw.get("reemplazar") is True
    pasos = []
    for h in elegidos:
        nombre = h.get("name", "")
        es_carpeta = h.get("mimeType") == drive.CARPETA
        if h["id"] in (c["root_id"], c["publicados_id"]):
            ctx.problemas.append("«%s» es parte de la estructura de la app y no se mueve" % _corto(nombre))
            continue
        if h["id"] in ruta_destino:
            ctx.problemas.append("«%s» no se puede meter dentro de sí misma" % _corto(nombre))
            continue
        if not es_carpeta and _en_uso(ctx.db, g["id"], h["id"]):
            ctx.problemas.append("«%s» tiene una publicación programada o en curso (cancélala primero)" % _corto(nombre))
            continue
        choques = [x for x in en_destino.get(_norm(nombre), []) if x["id"] != h["id"]]
        viejo = None
        if choques:
            if not reemplazar:
                ctx.problemas.append("«%s» ya existe en %s (pide «reemplazar» si quieres cambiarlo)" % (_corto(nombre), _corto(destino)))
                continue
            viejo = choques[0]
            if len(choques) > 1 or es_carpeta or viejo.get("mimeType") == drive.CARPETA:
                ctx.problemas.append("«%s» choca con varios elementos o con una carpeta de %s; no reemplazo carpetas" % (_corto(nombre), _corto(destino)))
                continue
            if _en_uso(ctx.db, g["id"], viejo["id"]):
                ctx.problemas.append("el «%s» que ya está en %s tiene una publicación programada o en curso" % (_corto(nombre), _corto(destino)))
                continue
        pasos.append(dict(accion="mover", grupo_id=g["id"], grupo=g["nombre"], archivo_id=h["id"], archivo=nombre, es_carpeta=es_carpeta,
                          origen=origen, destino=destino, destino_id=destino_id, reemplaza_id=viejo["id"] if viejo else None,
                          reemplaza=viejo.get("name") if viejo else None, estado="pendiente", mensaje=None))
    return pasos


def _plan_mover(ctx, raw):
    entradas = raw if isinstance(raw, list) else [raw]
    if not entradas or len(entradas) > 20 or not all(isinstance(e, dict) for e in entradas):
        return None, "⚠ No entendí qué mover. No moví nada."
    pasos = [p for e in entradas for p in _pasos_mover(ctx, e)]
    if not pasos:
        return None, _aviso(ctx, "No hay nada que mover.")
    if len(pasos) > MAX_MOVER:
        return None, "⚠ Son %d elementos y el máximo por vez es %d. No moví nada: pídelo por partes." % (len(pasos), MAX_MOVER)
    for i, p in enumerate(pasos, 1):
        p["id"] = "p%d" % i
    return {"tipo": "mover", "resumen": "%d elemento(s) que se moverían de carpeta en Drive (no se publica nada)" % len(pasos),
            "pasos": pasos}, _aviso(ctx)


# ---------------------------------------------------------------- de la respuesta de Gemini a una tarjeta
def _sacar(rx, texto):
    m = rx.search(texto)
    return ((texto[: m.start()] + texto[m.end():]).strip(), m.group(1).strip()) if m else (texto, None)


def interpretar(app, usuario_id, texto, zona=None):
    """(texto para la persona, plan o None). Quita los bloques de la respuesta; si no son válidos, no se prepara nada.
    Como en la app anterior, si vienen varios gana el plan, luego cancelar y por último marcar."""
    resp, crudo_plan = _sacar(RE_PLAN, texto)
    resp, crudo_hist = _sacar(RE_HIST, resp)
    resp, crudo_img = _sacar(RE_IMAG, resp)
    resp, crudo_rec = _sacar(RE_REC, resp)
    resp, crudo_borrar = _sacar(RE_BORRAR_REC, resp)
    resp, crudo_cancel = _sacar(RE_CANCEL, resp)
    resp, crudo_mark = _sacar(RE_MARK, resp)
    resp, crudo_mover = _sacar(RE_MOVER, resp)
    resp = RE_SUELTA.sub("", resp).strip()
    if crudo_borrar is not None:                 # borrar recordatorios no publica nada: se hace directo, sin tarjeta de aprobación
        resp = _borrar_recordatorios(app, usuario_id, resp, crudo_borrar)
    if crudo_plan is not None:
        tipo, crudo, hacer = "plan", crudo_plan, _plan_publicar
    elif crudo_hist is not None:
        tipo, crudo, hacer = "historia", crudo_hist, _plan_historia
    elif crudo_img is not None:
        tipo, crudo, hacer = "imagen", crudo_img, _plan_imagen
    elif crudo_rec is not None:
        tipo, crudo, hacer = "recordar", crudo_rec, _plan_recordar
    elif crudo_cancel is not None:
        tipo, crudo, hacer = "cancelar", crudo_cancel, _plan_cancelar
    elif crudo_mark is not None:
        tipo, crudo, hacer = "marcar", crudo_mark, _plan_marcar
    elif crudo_mover is not None:
        tipo, crudo, hacer = "mover", crudo_mover, _plan_mover
    else:
        return resp, None
    try:
        raw = json.loads(crudo)
    except ValueError:
        return (resp + "\n\n⚠ No entendí la propuesta, así que no preparé nada. Pídemela de nuevo.").strip(), None
    try:
        plan, aviso = hacer(_Ctx(app, usuario_id, zona), raw)
    except Exception:  # noqa: BLE001  (una propuesta rara nunca debe tumbar el chat)
        app.logger.exception("No pude preparar la propuesta de Gema")
        return (resp + "\n\n⚠ No pude preparar la propuesta ahora. No se hizo nada.").strip(), None
    if plan and plan["tipo"] == "recordar":      # un recordatorio no publica nada: se guarda directo, sin tarjeta de aprobación
        return _guardar_recordatorios(app, resp, plan, aviso), None
    return ((resp + "\n\n" + aviso).strip() if aviso else resp), plan


def _borrar_recordatorios(app, usuario_id, resp, crudo):
    """Borra de verdad (sin tarjeta) los recordatorios que Gemini pidió: todos, o los que contengan ciertos textos."""
    try:
        raw = json.loads(crudo)
        if not isinstance(raw, dict):
            raise ValueError("no es un objeto")
    except ValueError:
        return (resp + "\n\n⚠ No entendí qué recordatorio borrar, así que no borré nada. Pídemelo de nuevo.").strip()
    try:
        borrados = recordatorios.borrar(app, usuario_id, todos=raw.get("todos") is True, textos=raw.get("textos"))
    except Exception:  # noqa: BLE001  (borrar nunca debe tumbar el chat)
        app.logger.exception("No pude borrar recordatorios")
        return (resp + "\n\n⚠ No pude borrar los recordatorios ahora. No se borró nada.").strip()
    if not borrados:
        return (resp + "\n\nNo encontré ningún recordatorio que coincida, así que no borré nada.").strip()
    lista = "\n".join("✓ «%s»" % _corto(t, 60) for t in borrados[:30]) + ("\n… y %d más" % (len(borrados) - 30) if len(borrados) > 30 else "")
    return (resp + "\n\nRecordatorio(s) borrado(s):\n" + lista).strip()


def _guardar_recordatorios(app, resp, plan, aviso):
    hechos, fallos = [], 0
    for p in plan["pasos"]:
        try:
            _ejecutar_recordar(app, p)
            hechos.append("✓ «%s»: te aviso el %s" % (_corto(p["texto"], 60), p["cuando"][:16].replace("T", " a las ")))
        except Exception:  # noqa: BLE001  (un recordatorio que falla no debe tumbar el chat)
            app.logger.exception("No pude guardar un recordatorio")
            fallos += 1
    partes = [resp] if resp else []
    if hechos:
        partes.append("Recordatorio guardado. Sale en la campanita a su hora:\n" + "\n".join(hechos))
    if fallos:
        partes.append("⚠ No pude guardar %d recordatorio(s). Pídemelo de nuevo." % fallos)
    if aviso:
        partes.append(aviso)
    return "\n\n".join(partes).strip()


# ---------------------------------------------------------------- guardar y mostrar la tarjeta
def guardar(db, usuario_id, conversacion_id, mensaje_id, plan):
    """Guarda la propuesta ligada al mensaje de Gema que la trajo. Devuelve la tarjeta tal como la ve la persona."""
    pid, hora = nuevo_id(), ahora()
    db.run("INSERT INTO gema_planes (id, usuario_id, conversacion_id, mensaje_id, tipo, datos, estado, creado, actualizado) "
           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
           (pid, usuario_id, conversacion_id, mensaje_id, plan["tipo"],
            json.dumps({"resumen": plan["resumen"], "pasos": plan["pasos"]}, ensure_ascii=False), "pendiente", hora, hora))
    return _publico(db.uno("SELECT * FROM gema_planes WHERE id = %s", (pid,)), db)


def _caducado(f):
    try:
        creado = datetime.strptime(f["creado"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    return datetime.now(timezone.utc) - creado > timedelta(hours=CADUCA_HORAS)


TABLAS_VIVAS = {"tiktok": "tiktok_posts", "youtube": "youtube_posts", "facebook": "facebook_posts"}


def _vivo(db, p):
    """Estado real de lo que se encoló al confirmar. `ok` en un paso solo significa que el servidor lo recibió: la publicación
    corre en segundo plano y puede seguir subiendo, haber salido o haber fallado. Se lee de la tabla de cada red."""
    if p.get("accion") != "publicar" or p.get("estado") != "ok" or not p.get("post_id"):
        return None
    tabla = {"historia": "facebook_historias", "imagen": "facebook_imagenes"}.get(p.get("tipo")) or TABLAS_VIVAS.get(p.get("red"))
    if not tabla:
        return None
    try:
        f = db.uno("SELECT estado, mensaje FROM " + tabla + " WHERE id = %s AND grupo_id = %s", (p["post_id"], p["grupo_id"]))
    except Exception:  # noqa: BLE001  (si no se puede leer, la tarjeta sigue mostrando "en curso")
        return None
    return {"estado": f["estado"], "mensaje": f["mensaje"] or ""} if f else None


def _publico(f, db=None):
    d = json.loads(f["datos"])
    for p in d["pasos"]:
        p.pop("usuario_id", None)      # el paso lo necesita al confirmar, pero la tarjeta no lo muestra
    if db is not None:
        for p in d["pasos"]:
            v = _vivo(db, p)
            if v:
                p["vivo"] = v
    estado = "caducado" if f["estado"] in ("pendiente", "parcial") and _caducado(f) else f["estado"]
    return {"id": f["id"], "tipo": f["tipo"], "estado": estado, "resumen": d.get("resumen", ""), "pasos": d["pasos"]}


def de_conversacion(db, conversacion_id, usuario_id):
    """{mensaje_id: tarjeta} de una conversación, para volver a pintar las tarjetas al reabrirla."""
    filas = db.run("SELECT * FROM gema_planes WHERE conversacion_id = %s AND usuario_id = %s", (conversacion_id, usuario_id))
    return {f["mensaje_id"]: _publico(f, db) for f in filas}


def borrar_de_conversacion(db, conversacion_id):
    db.run("DELETE FROM gema_planes WHERE conversacion_id = %s", (conversacion_id,))


# ---------------------------------------------------------------- confirmar: cada paso con la función real de la app
def _ejecutar_publicar(app, p):
    if p.get("tipo") == "historia":
        return _ejecutar_historia(app, p)
    if p.get("tipo") == "imagen":
        return _ejecutar_imagen(app, p)
    adaptador = REDES_PLAN.get(p["red"])
    if not adaptador:
        return False, "%s todavía no se publica desde la app." % NOMBRES.get(p["red"], p["red"])
    return adaptador["ejecutar"](app, p)


def _ejecutar_cancelar(app, p):
    if p.get("tipo") == "historia":
        if fbh.cancelar(app, p["post_id"], p["grupo_id"]):
            return True, "Cancelada. El clip queda libre otra vez en el banco."
        return False, "Ya no se podía cancelar (puede que ya empezara a publicarse)."
    if p.get("tipo") == "imagen":
        if fbi.cancelar(app, p["post_id"], p["grupo_id"]):
            return True, "Cancelada. La imagen sigue en IMAGENES."
        return False, "Ya no se podía cancelar (puede que ya empezara a publicarse)."
    if CANCELADORES[p["red"]](app, p["post_id"], p["grupo_id"]):
        return True, "Cancelado. El video sigue en DEDIKA APP."
    return False, "Ya no se podía cancelar (puede que ya empezara a publicarse)."


def _ejecutar_marcar(app, p):
    db = app.config["DB"]
    publicados.marcar(db, p["grupo_id"], p["archivo_id"], p["red"])
    estado, pendientes = publicados.intentar_mover(app, p["grupo_id"], p["archivo_id"])
    return True, "Marcado como publicado en %s. %s" % (NOMBRES[p["red"]], publicados.frase(estado, pendientes))


EJECUTORES = {"publicar": _ejecutar_publicar, "cancelar": _ejecutar_cancelar, "marcar": _ejecutar_marcar, "recordar": _ejecutar_recordar,
              "mover": None}   # "mover" se asigna abajo, junto a su función


def _ejecutar_mover(app, p):
    """Mueve el archivo (o carpeta) dentro de DEDIKA APP. Con «reemplazar», el que estorbaba en el destino va a la papelera de Drive
    (recuperable) DESPUES de mover el nuevo: si algo falla a medias, no se pierde ninguno de los dos."""
    db = app.config["DB"]
    c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (p["grupo_id"],))
    if not c:
        return False, "Este grupo ya no tiene Drive conectado."
    try:
        if not p.get("es_carpeta") and _en_uso(db, p["grupo_id"], p["archivo_id"]):   # pudo programarse entre la propuesta y el Confirmar
            return False, "Ahora tiene una publicación programada o en curso. Cancélala primero."
        movido = drive.mover(c, p["archivo_id"], p["destino_id"])
        if p.get("reemplaza_id"):
            if _en_uso(db, p["grupo_id"], p["reemplaza_id"]):
                return False, "Lo moví, pero el anterior de %s tiene una publicación programada y no lo mandé a la papelera." % p["destino"]
            drive._cadena(c, p["reemplaza_id"])                                      # sigue dentro de DEDIKA APP
            drive._api(c, "PATCH", "/files/" + drive._id(p["reemplaza_id"]), json={"trashed": True})
            return True, "Movido a %s. El anterior quedó en la papelera de Drive (se puede recuperar)." % p["destino"]
    except drive.DriveError as e:
        return False, e.mensaje
    return True, ("Movido a %s." if movido else "Ya estaba en %s.") % p["destino"]


EJECUTORES["mover"] = _ejecutar_mover


def _editar(p, ed, cfg, tz):
    """Lo que la persona cambió en la tarjeta antes de confirmar (solo texto y hora de una publicación). Devuelve el error o None."""
    if not isinstance(ed, dict) or p["estado"] == "ok" or p["accion"] != "publicar":
        return None
    if "texto" in ed and p.get("tipo") != "historia":
        t = str(ed["texto"] or "").strip()
        tope = fbp.DESC_MAX if p.get("red") == "facebook" else tp.CAPTION_MAX
        if len(t) > tope:
            return "El texto pasa de %d caracteres." % tope
        p["texto"] = t
    if "titulo" in ed and p.get("red") == "youtube":
        t = str(ed["titulo"] or "").strip()
        if len(t) > yt.TITULO_MAX:
            return "El título pasa de %d caracteres." % yt.TITULO_MAX
        p["titulo"] = t
    if ed.get("cuando"):
        try:
            p["cuando"], _ = _hora(cfg, tz, ed["cuando"])
        except (TypeError, ValueError):
            return "La hora no es válida."
    return None


def _error(mensaje, estado):
    return jsonify({"error": mensaje}), estado


def _mia(db, plan_id):
    return db.uno("SELECT * FROM gema_planes WHERE id = %s AND usuario_id = %s", (plan_id, current_user()["id"]))


@bp.post("/api/gema/planes/<plan_id>/confirmar")
def confirmar(plan_id):
    """Ejecuta los pasos pendientes o fallidos. Con {"pasos": ["p2"]} solo esos (reintentar uno). Con {"ediciones": {"p1": {...}}}
    la persona corrige texto y hora antes. Es seguro pulsarlo dos veces: solo una petición toma el plan."""
    app = current_app._get_current_object()
    db, cfg = app.config["DB"], app.config["DK"]
    f = _mia(db, plan_id)
    if not f:
        return _error("Esa propuesta no existe.", 404)
    if f["estado"] in ("pendiente", "parcial") and _caducado(f):
        return _error("Esta propuesta caducó (pasaron más de %d horas). Pídele a Gema una nueva." % CADUCA_HORAS, 409)
    cuerpo = request.get_json(silent=True)
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    solo = {str(x) for x in cuerpo["pasos"]} if isinstance(cuerpo.get("pasos"), list) else None
    ediciones = cuerpo["ediciones"] if isinstance(cuerpo.get("ediciones"), dict) else {}
    tz = gema.zona_de(cuerpo.get("zona"))
    d = json.loads(f["datos"])
    for p in d["pasos"]:
        error = _editar(p, ediciones.get(p["id"]), cfg, tz)
        if error:
            return _error(error, 400)
    tomado = db.run("UPDATE gema_planes SET estado = 'ejecutando', actualizado = %s WHERE id = %s AND usuario_id = %s "
                    "AND estado IN ('pendiente', 'parcial') RETURNING id", (ahora(), plan_id, f["usuario_id"]))
    if not tomado:
        return _error("Esta propuesta ya se confirmó o se descartó.", 409)
    ejecutar = EJECUTORES[f["tipo"]]
    try:
        for p in d["pasos"]:
            if p["estado"] == "ok" or (solo is not None and p["id"] not in solo):
                continue
            try:
                ok, mensaje = ejecutar(app, p)
            except Exception:  # noqa: BLE001  (un paso que falla no debe frenar los demás)
                app.logger.exception("Falló un paso de un plan de Gema")
                ok, mensaje = False, "Algo falló al hacerlo. Puedes reintentar."
            p["estado"], p["mensaje"] = ("ok" if ok else "error"), str(mensaje)[:300]
    finally:
        listo = all(p["estado"] == "ok" for p in d["pasos"])
        db.run("UPDATE gema_planes SET datos = %s, estado = %s, actualizado = %s WHERE id = %s",
               (json.dumps(d, ensure_ascii=False), "terminado" if listo else "parcial", ahora(), plan_id))
    return jsonify({"plan": _publico(db.uno("SELECT * FROM gema_planes WHERE id = %s", (plan_id,)), db)})


@bp.get("/api/gema/planes/<plan_id>")
def ver(plan_id):
    """La tarjeta con el estado real de cada paso. La pantalla la consulta cada pocos segundos mientras algo sigue publicándose."""
    db = current_app.config["DB"]
    f = _mia(db, plan_id)
    if not f:
        return _error("Esa propuesta no existe.", 404)
    return jsonify({"plan": _publico(f, db)})


@bp.post("/api/gema/planes/<plan_id>/descartar")
def descartar(plan_id):
    db = current_app.config["DB"]
    if not _mia(db, plan_id):
        return _error("Esa propuesta no existe.", 404)
    hecho = db.run("UPDATE gema_planes SET estado = 'descartado', actualizado = %s WHERE id = %s AND usuario_id = %s "
                   "AND estado IN ('pendiente', 'parcial') RETURNING id", (ahora(), plan_id, current_user()["id"]))
    if not hecho:
        return _error("Esta propuesta ya no se puede descartar.", 409)
    return jsonify({"plan": _publico(_mia(db, plan_id), db)})


# ---------------------------------------------------------------- lo que Gemini ve: la cola de videos de cada grupo
def texto_cola(app, usuario_id, zona=None):
    """Texto para el estado que lee Gemini: por grupo con Drive, sus videos en DEDIKA APP (en qué redes ya salieron, cuáles
    faltan, cuáles están programados) y cómo va su TikTok. Sin esto Gemini no puede nombrar videos reales."""
    db, cfg = app.config["DB"], app.config["DK"]
    tz = gema.zona_de(zona)
    lineas = []
    for g in db.run("SELECT id, nombre FROM grupos WHERE usuario_id = %s AND interno = 0 ORDER BY creado, id LIMIT " + str(GRUPOS_EN_CONTEXTO), (usuario_id,)):
        c = db.uno("SELECT * FROM drive_cuentas WHERE grupo_id = %s", (g["id"],))
        if not c:
            continue
        lineas.append("\n=== COLA DE VIDEOS DE «%s» (videos sueltos en DEDIKA APP) ===" % _corto(g["nombre"], 80))
        try:
            hijos_raiz = drive._hijos(c, c["root_id"])
            videos = sorted([drive._entrada(f) for f in hijos_raiz
                             if f.get("mimeType") != drive.CARPETA and tp._es_video(f)], key=lambda v: _natural(v["nombre"]))
        except drive.DriveError:
            lineas.append("No pude leer la carpeta DEDIKA APP de este grupo ahora.")
            continue
        carpetas = [f.get("name", "") for f in hijos_raiz if f.get("mimeType") == drive.CARPETA]
        try:    # lo que hay dentro de YA PUBLICADOS: carpetas y cuántos archivos sueltos, para poder moverlos por nombre
            en_pub = drive._hijos(c, c["publicados_id"])
            sub_pub = [f.get("name", "") for f in en_pub if f.get("mimeType") == drive.CARPETA]
            n_pub = sum(1 for f in en_pub if f.get("mimeType") != drive.CARPETA)
            lineas.append("Carpetas dentro de DEDIKA APP: " + (", ".join(_corto(n, 40) for n in carpetas[:15]) or "ninguna")
                          + ". Dentro de YA PUBLICADOS: %d archivo(s) suelto(s)" % n_pub
                          + (" y las subcarpetas " + ", ".join(_corto(n, 40) for n in sub_pub[:10]) if sub_pub else "") + ". "
                          "(Se pueden mover archivos entre estas carpetas con <SUPER_MOVER>.)")
        except drive.DriveError:
            pass
        req = publicados.requeridas(db, g["id"])
        lineas.append("Redes de video del grupo (un video se mueve a YA PUBLICADOS cuando salió en todas): "
                      + (", ".join(NOMBRES[r] for r in req) or "ninguna elegida") + ".")
        ya = {}
        for f in db.run("SELECT archivo_id, red FROM video_publicado WHERE grupo_id = %s", (g["id"],)):
            ya.setdefault(f["archivo_id"], []).append(f["red"])
        activas = {p["archivo_id"]: p for p in db.run(
            "SELECT * FROM tiktok_posts WHERE grupo_id = %s AND estado IN ('programado', 'vencido') ORDER BY programada_para", (g["id"],))}
        activas_yt = {p["archivo_id"]: p for p in db.run(
            "SELECT * FROM youtube_posts WHERE grupo_id = %s AND estado IN ('programado', 'vencido') ORDER BY programada_para", (g["id"],))}
        activas_fb = {p["archivo_id"]: p for p in db.run(
            "SELECT * FROM facebook_posts WHERE grupo_id = %s AND estado IN ('programado', 'vencido') ORDER BY programada_para", (g["id"],))}
        if not videos:
            lineas.append("No hay videos sueltos en DEDIKA APP.")
        for v in videos[:VIDEOS_EN_CONTEXTO]:
            hechas = [r for r in req if r in ya.get(v["id"], [])]
            partes = []
            if hechas:
                partes.append("ya salió en " + ", ".join(NOMBRES[r] for r in hechas))
            if [r for r in req if r not in hechas]:
                partes.append("falta en " + ", ".join(NOMBRES[r] for r in req if r not in hechas))
            p = activas.get(v["id"])
            if p:
                partes.append("%s en TikTok para %s" % (p["estado"].upper(), _a_zona(cfg, tz, p["programada_para"]).replace("T", " ")))
            w = activas_fb.get(v["id"])
            if w:
                partes.append("%s en Facebook para %s" % (w["estado"].upper(), _a_zona(cfg, tz, w["programada_para"]).replace("T", " ")))
            q = activas_yt.get(v["id"])
            if q:
                partes.append("%s en YouTube para %s" % (q["estado"].upper(), _a_zona(cfg, tz, q["programada_para"]).replace("T", " ")))
            lineas.append("- " + _corto(v["nombre"], 80) + (" — " + "; ".join(partes) if partes else ""))
        if len(videos) > VIDEOS_EN_CONTEXTO:
            lineas.append("(y %d video(s) más que no se listan)" % (len(videos) - VIDEOS_EN_CONTEXTO))
        if db.uno("SELECT 1 AS hay FROM tiktok_cuentas WHERE grupo_id = %s", (g["id"],)):
            hoy = tp.estado_dia(app, g["id"])
            lineas.append("TikTok de este grupo: hoy (%s, día de la app) %s."
                          % (hoy["dia"], "está libre" if hoy["libre"] else "ya tiene su publicación del día (solo se permite una)"))
            for p in db.run("SELECT * FROM tiktok_posts WHERE grupo_id = %s AND estado IN ('subiendo', 'publicando', 'fallido', 'sin_confirmar', 'vencido') "
                            "ORDER BY actualizada DESC LIMIT 5", (g["id"],)):
                lineas.append("  · %s: %s. %s" % (_corto(p["archivo"], 60), p["estado"], _corto(p["mensaje"], 120)))
        if db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],)):
            lineas.append("Facebook de este grupo: se publica como Reel; no hay límite por día en la app.")
            for p in db.run("SELECT * FROM facebook_posts WHERE grupo_id = %s AND estado IN ('subiendo', 'publicando', 'fallido', 'sin_confirmar', 'vencido') "
                            "ORDER BY actualizada DESC LIMIT 5", (g["id"],)):
                lineas.append("  • Facebook, %s: %s. %s" % (_corto(p["archivo"], 60), p["estado"], _corto(p["mensaje"], 120)))
        if db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],)):
            clips, _creada, falla = fbh.banco(app, g["id"], crear=True)   # Drives conectados antes: se repone la carpeta
            if falla:
                lineas.append("Historias de Facebook de este grupo: " + falla + ".")
            elif clips is None:
                lineas.append("Historias de Facebook de este grupo: todavía no tiene la carpeta BANCO DE HISTORIAS en su Drive.")
            else:
                libres = fbh.disponibles(db, g["id"], clips)
                lineas.append("Historias de Facebook de este grupo (sin texto; salen de BANCO DE HISTORIAS y los clips se reutilizan): "
                              "%d clip(s) en el banco, %d libre(s)." % (len(clips), len(libres)))
                if libres:
                    lineas.append("  Libres: " + ", ".join(_corto(k["nombre"], 40) for k in libres[:HISTORIAS_EN_CONTEXTO])
                                  + (" (y %d más)" % (len(libres) - HISTORIAS_EN_CONTEXTO) if len(libres) > HISTORIAS_EN_CONTEXTO else ""))
            for h in db.run("SELECT * FROM facebook_historias WHERE grupo_id = %s AND estado IN ('programado', 'vencido', 'sin_confirmar', 'fallido') "
                            "ORDER BY programada_para LIMIT 10", (g["id"],)):
                lineas.append("  ◦ Historia %s, %s: %s%s" % (h["estado"].upper(), _corto(h["archivo"], 50),
                                                           _a_zona(cfg, tz, h["programada_para"]).replace("T", " "),
                                                           ". " + _corto(h["mensaje"], 100) if h["estado"] in ("vencido", "sin_confirmar", "fallido") else ""))
        if db.uno("SELECT 1 AS hay FROM facebook_cuentas WHERE grupo_id = %s", (g["id"],)):
            fotos, _creada, falla = fbi.carpeta(app, g["id"], crear=True)   # Drives conectados antes: se repone la carpeta
            if falla:
                lineas.append("Imágenes de Facebook de este grupo: " + falla + ".")
            elif fotos is None:
                lineas.append("Imágenes de Facebook de este grupo: todavía no tiene la carpeta IMAGENES en su Drive.")
            else:
                libres = sorted(fbi.disponibles(db, g["id"], fotos), key=lambda f: _natural(f["nombre"]))
                lineas.append("Imágenes de Facebook de este grupo (solo Facebook, con texto; salen de IMAGENES y al publicarse pasan a YA PUBLICADOS): "
                              "%d imagen(es) en la carpeta, %d libre(s)." % (len(fotos), len(libres)))
                if libres:
                    lineas.append("  Libres: " + ", ".join(_corto(k["nombre"], 40) for k in libres[:IMAGENES_EN_CONTEXTO])
                                  + (" (y %d más)" % (len(libres) - IMAGENES_EN_CONTEXTO) if len(libres) > IMAGENES_EN_CONTEXTO else ""))
            for h in db.run("SELECT * FROM facebook_imagenes WHERE grupo_id = %s AND estado IN ('programado', 'vencido', 'sin_confirmar', 'fallido') "
                            "ORDER BY programada_para LIMIT 10", (g["id"],)):
                lineas.append("  ◦ Imagen %s, %s: %s%s" % (h["estado"].upper(), _corto(h["archivo"], 50),
                                                          _a_zona(cfg, tz, h["programada_para"]).replace("T", " "),
                                                          ". " + _corto(h["mensaje"], 100) if h["estado"] in ("vencido", "sin_confirmar", "fallido") else ""))
        if db.uno("SELECT 1 AS hay FROM youtube_cuentas WHERE grupo_id = %s", (g["id"],)):
            cuota = yt.estado_cuota(app)
            lineas.append("YouTube de este grupo: sin límite por día en la cuenta; la cuota del proyecto hoy lleva %d de %d subidas." % (cuota["usadas"], cuota["max"]))
            for p in db.run("SELECT * FROM youtube_posts WHERE grupo_id = %s AND estado IN ('subiendo', 'publicando', 'fallido', 'sin_confirmar', 'vencido') "
                            "ORDER BY actualizada DESC LIMIT 5", (g["id"],)):
                lineas.append("  · YouTube, %s: %s. %s" % (_corto(p["archivo"], 60), p["estado"], _corto(p["mensaje"], 120)))
    lineas += recordatorios.lineas_estado(app, usuario_id, zona)
    return "\n".join(lineas)
