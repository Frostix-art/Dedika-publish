"""Dedika Web: aplicacion Flask (API) que ademas sirve la pagina compilada (static_dist)."""
from pathlib import Path

from flask import Flask, Response, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from . import acceso, ajustes, auth, calendario, config, contexto, drive, estadisticas, facebook, facebook_historias, facebook_imagenes, facebook_publicar, gemini, grupos, instagram, legal, muse_publish, planes, publicados, recordatorios, tiktok, tiktok_oficial, tiktok_publicar, voz, youtube, youtube_publicar
from .db import Database

RAIZ = Path(__file__).resolve().parent.parent
DIST = RAIZ / "static_dist"

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data: https://*.googleusercontent.com https://*.ggpht.com https://graph.facebook.com https://*.fbcdn.net; media-src 'self' blob:; "
       "connect-src 'self' https://www.googleapis.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def create_app(extra=None, db=None):
    """`extra` y `db` solo los usan las pruebas; en Railway todo sale de las variables de entorno."""
    cfg = config.cargar()
    if extra:
        cfg.update(extra)
    pendientes = [k for k in config.faltantes(cfg) if not (db is not None and k == "DATABASE_URL")]
    if pendientes:
        raise RuntimeError("Faltan variables de entorno en Railway: " + ", ".join(pendientes))

    app = Flask(__name__, static_folder=None)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # Railway va detras de un proxy HTTPS
    app.secret_key = cfg["SECRET_KEY"]
    app.config["DK"] = cfg
    app.config["DB"] = db or Database(url=cfg["DATABASE_URL"])
    app.config["DB"].crear_esquema()
    app.register_blueprint(auth.bp)
    app.register_blueprint(acceso.bp)
    app.register_blueprint(grupos.bp)
    app.register_blueprint(drive.bp)
    app.register_blueprint(facebook.bp)
    app.register_blueprint(instagram.bp)
    app.register_blueprint(youtube.bp)
    app.register_blueprint(tiktok.bp)
    app.register_blueprint(tiktok_oficial.bp)
    app.register_blueprint(tiktok_publicar.bp)
    app.register_blueprint(publicados.bp)
    app.register_blueprint(planes.bp)
    app.register_blueprint(calendario.bp)
    app.register_blueprint(estadisticas.bp)
    app.register_blueprint(recordatorios.bp)
    app.register_blueprint(ajustes.bp)
    app.register_blueprint(contexto.bp)
    app.register_blueprint(gemini.bp)
    app.register_blueprint(voz.bp)
    app.register_blueprint(legal.bp)
    app.register_blueprint(muse_publish.bp)
    if db is None and cfg.get("PUBLICADOR"):   # solo en la app real (las pruebas pasan su propia base y llaman a tick() a mano)
        tiktok_publicar.iniciar(app)
        youtube_publicar.iniciar(app)
        facebook_publicar.iniciar(app)
        facebook_historias.iniciar(app)
        estadisticas.iniciar(app)
        facebook_imagenes.iniciar(app)
        muse_publish.iniciar(app)

    @app.get("/healthz")
    def salud():
        app.config["DB"].run("SELECT 1")
        return jsonify({"ok": True})

    @app.after_request
    def cabeceras(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Content-Security-Policy", CSP)
        return resp

    @app.get("/", defaults={"ruta": ""})
    @app.get("/<path:ruta>")
    def pagina(ruta):
        if ruta.startswith("api/"):
            return jsonify({"error": "No existe."}), 404
        if not (DIST / "index.html").is_file():
            return "La pagina todavia no esta compilada (npm run build).", 503
        if ruta and (DIST / ruta).resolve().is_relative_to(DIST) and (DIST / ruta).is_file():
            resp = send_from_directory(DIST, ruta)
            if ruta.startswith("assets/"):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return resp
        if app.config["DK"].get("RAIZ_ES_PUBLICADOR"):
            # TEMPORAL: avisa a la pagina que "/" es el publicador y "/publicador" la app principal (una etiqueta meta: la CSP
            # no deja scripts en linea). La pagina decide su modo con eso; el servidor aplica el candado con la misma regla.
            html = (DIST / "index.html").read_text(encoding="utf-8").replace("</head>", '<meta name="dk-raiz" content="publicador"></head>', 1)
            resp = Response(html, mimetype="text/html")
        else:
            resp = send_from_directory(DIST, "index.html")  # rutas de la pagina (React Router)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    return app
