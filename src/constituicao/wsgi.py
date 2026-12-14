"""Entrypoint WSGI para produção (Gunicorn / Waitress / containers)."""

from .web import criar_app

app = criar_app()
