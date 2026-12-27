#!/usr/bin/env bash
# Confere se uma publicação responde como esperado. Uso: verificar_publicacao.sh https://endereco
set -euo pipefail

base="${1:?Informe o endereço, ex.: https://constituicaoeosupremo.com.br}"
base="${base%/}"
corpo="$(mktemp)"
trap 'rm -f "$corpo"' EXIT

verificar() {
  local caminho="$1" status_esperado="$2" trecho="${3:-}" status
  status="$(curl --silent --show-error --max-time 60 --retry 3 --retry-connrefused \
    --output "$corpo" --write-out '%{http_code} %{redirect_url}' "$base$caminho")"
  if [ "${status%% *}" != "$status_esperado" ]; then
    echo "FALHA: $caminho respondeu ${status%% *}, esperado $status_esperado." >&2
    exit 1
  fi
  # Em redirecionamento, o trecho é procurado no destino. Nos demais, no corpo.
  if [ "$status_esperado" = 302 ]; then
    printf '%s' "${status#* }" >"$corpo"
  fi
  if [ -n "$trecho" ] && ! grep --quiet --fixed-strings -- "$trecho" "$corpo"; then
    echo "FALHA: $caminho não contém '$trecho'." >&2
    exit 1
  fi
  echo "[OK] $caminho"
}

verificar /saude 200 '"ok"'
verificar /robots.txt 200 'Sitemap:'
verificar /sitemap.xml 200 '<urlset'
verificar / 200 'Constituição e o Supremo'
verificar /titulo/titulo-1 200 'Constituição'
verificar /cf/art-5-inc-lv 200 'Constituição'
verificar /planos 200 'Planos Constituição e o Supremo'
verificar /entrar 200 'Entrar'
verificar /api/conta/me 200 'autenticado'
verificar /conta 302 '/entrar'
verificar /revisao 302 '/revisao/entrar'

# Não direcionar tráfego se a revisão só exibir o estado sem dados.
verificar /hoje/mensal 200 'class="jornal catalogo mensal"'
grep -q 'Retrospectiva' "$corpo"
verificar /hoje 200 'class="livro"'
grep -q 'A Semana Constitucional' "$corpo"
grep -q 'class="semana-chamada"' "$corpo"
grep -q 'class="periodo"' "$corpo"
pdf=$(grep -Eo '/hoje/[0-9]+[.]pdf' "$corpo" | sed -n '1p')
test -n "$pdf"
verificar "$pdf" 200 '%PDF-'
