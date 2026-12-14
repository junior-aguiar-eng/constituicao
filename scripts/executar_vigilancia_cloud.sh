#!/usr/bin/env sh
set -eu

DB_PATH="${CONSTITUICAO_DB:-/app/instance/cf-stf.sqlite3}"
MAX_PAGINAS="${VIGILANCIA_MAX_PAGINAS:-3}"

if [ -z "${CONSTITUICAO_GCS_BUCKET:-}" ]; then
  echo "ERRO: CONSTITUICAO_GCS_BUCKET obrigatório para executar vigilância em nuvem." >&2
  exit 1
fi

echo "[vigilancia-cloud] Baixando snapshot mais recente do GCS..."
python -X utf8 -m constituicao.persistencia_gcs baixar --db "${DB_PATH}"

if [ ! -f "${DB_PATH}" ]; then
  echo "ERRO: banco SQLite ausente em ${DB_PATH} após download do GCS." >&2
  exit 1
fi

echo "[vigilancia-cloud] Executando Camada 1 determinística (max_paginas=${MAX_PAGINAS})..."
set +e
python -X utf8 -m constituicao.vigilancia --fonte todas --max-paginas "${MAX_PAGINAS}" --db "${DB_PATH}" --json
STATUS_VIG=$?
set -e

if [ "${STATUS_VIG}" -eq 0 ] || [ "${STATUS_VIG}" -eq 2 ]; then
  echo "[vigilancia-cloud] Vigilância concluída (exit=${STATUS_VIG}). Enviando snapshot ao GCS..."
  python -X utf8 -m constituicao.persistencia_gcs enviar --db "${DB_PATH}"
  echo "[vigilancia-cloud] Snapshot atualizado no GCS. Decisões aguardam revisão humana em /revisao."
  exit 0
fi

echo "[vigilancia-cloud] Falha na vigilância (exit=${STATUS_VIG}); snapshot remoto preservado." >&2
exit "${STATUS_VIG}"
