#!/usr/bin/env sh
set -eu

# Se CONSTITUICAO_GCS_BUCKET estiver configurado (Cloud Run com /revisao online),
# restaura o snapshot mais recente validado antes de subir o servidor WSGI.
if [ -n "${CONSTITUICAO_GCS_BUCKET:-}" ]; then
  python -X utf8 -m constituicao.persistencia_gcs baixar
fi

exec gunicorn \
  --bind "0.0.0.0:${PORT:-8080}" \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-4}" \
  --timeout 60 \
  --access-logfile - \
  --error-logfile - \
  constituicao.wsgi:app
