"""Punto de entrada de produccion (Railway): gunicorn wsgi:app

Usa UN solo worker (ver Procfile): los programadores de fondo viven dentro del
proceso y con varios workers publicarian cada historia mas de una vez.
"""
import server

server.start_background()
app = server.app
