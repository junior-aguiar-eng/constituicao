#!/usr/bin/env sh
set -eu

DB_PATH="${CONSTITUICAO_DB:-/app/instance/cf-stf.sqlite3}"

# Se CONSTITUICAO_GCS_BUCKET estiver configurado (Cloud Run com /revisao online),
# restaura o snapshot mais recente validado antes de subir o servidor WSGI.
if [ -n "${CONSTITUICAO_GCS_BUCKET:-}" ]; then
  python -X utf8 -m constituicao.persistencia_gcs baixar --db "${DB_PATH}"
fi

if [ ! -f "${DB_PATH}" ]; then
  echo "ERRO: banco SQLite ausente em ${DB_PATH}. Envie o snapshot inicial ao GCS ou monte /app/instance." >&2
  exit 1
fi

# Reaplica a regra de efeito vinculante e a numeração da CF
# (ADR-0007 e ADR-0008). É idempotente e não impede a subida do site.
python -X utf8 -m constituicao.forca_precedente --db "${DB_PATH}" \
  || echo "AVISO: selos de vinculante não foram requalificados." >&2
python -X utf8 -m constituicao.numeracao --db "${DB_PATH}" \
  || echo "AVISO: numeração da CF não foi corrigida." >&2

exec gunicorn \
  --bind "0.0.0.0:${PORT:-8080}" \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-4}" \
  --timeout 60 \
  --access-logfile - \
  --error-logfile - \
  constituicao.wsgi:app
