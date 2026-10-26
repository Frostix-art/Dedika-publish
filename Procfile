web: gunicorn wsgi:app --workers 1 --worker-class gthread --threads 8 --timeout 900 --bind 0.0.0.0:${PORT:-8000} --access-logfile -
