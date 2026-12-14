# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `main`

## Concluído

- **E0 — Fundação e governança do repositório:**
  - Estrutura `src/constituicao` + `tests/`, `pyproject.toml`, `uv.lock`, `.editorconfig`, `.gitignore` e `.env.example`.
  - Governança para crescimento: `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `LICENSE`, `docs/GOVERNANCA.md`, `docs/ARQUITETURA.md`, ADRs `0001` e `0002`, `.github/CODEOWNERS`, templates de PR/Issues e workflow de CI (`.github/workflows/ci.yml`).
  - Protótipo visual aprovado em [docs/prototipo/constituicao-timeline.html](prototipo/constituicao-timeline.html) e escopo/plano consolidados em [docs/ESCOPO_APROVADO.md](ESCOPO_APROVADO.md) e [docs/PLANO.md](PLANO.md) (`E0`–`E5`, sem triagem intermediária por IA).
  - Suíte inicial (`ruff check`, `ruff format --check` e `unittest`) aprovada.

## Próximo passo

- **Iniciar E1 — Normalizador da CF/88 + Banco SQLite + FTS5:**
  1. Implementar `src/constituicao/db.py` (`PRAGMA user_version = 1`) com tabelas de seções, dispositivos, julgados deduplicados, vínculos, fontes, FTS5, anomalias e fila de vigilância.
  2. Implementar `src/constituicao/ingestao.py` lendo `data/bruto/constituicao-stf.json` (arquivo local fora do Git), saneando o outlier `2108`, deduplicando conexões cruzadas entre os 11 títulos e gerando `instance/cf-stf.sqlite3`.
  3. Cobrir com `tests/test_ingestao.py` em banco descartável.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico para E1. Para rodar a ingestão local da CF/88 completa, colocar `constituicao-stf.json` em `data/bruto/constituicao-stf.json` (ignorado pelo `.gitignore`).
