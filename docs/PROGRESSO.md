# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/e1-ingestao-cf`

## Concluído

- **E0 — Fundação e governança do repositório:**
  - Estrutura `src/constituicao` + `tests/`, `pyproject.toml`, `uv.lock`, governança (`AGENTS.md`, `CLAUDE.md`, ADRs `0001` e `0002`), CI e proteção da branch `main`.
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:**
  - `src/constituicao/db.py` implementado com schema versionado (`PRAGMA user_version = 1`), conexões somente leitura (`mode=ro`) para rotas `GET`, tabelas normativas (`secoes`, `dispositivos`, `julgados`, `vinculos`, `fontes_julgado`, `anomalias_ingestao`), índices `FTS5` (`fts_dispositivos`, `fts_julgados`) e tabelas de vigilância (`vigilancia_execucoes`, `vigilancia_hashes`, `vigilancia_candidatos`, `vigilancia_revisoes`).
  - `src/constituicao/ingestao.py` implementado com CLI (`python -m constituicao.ingestao`), normalização completa dos 3.581 nós em 11 seções (0 nós `outro`), desdobramento de súmulas concatenadas (+128), deduplicação canônica (7.048 julgados únicos, 1.759 com conexões cruzadas), quarentena explícita das anomalias (`j. 7-3-2108` como `data_futura` e `j. 26-6-7-2023` como `data_invalida`), registro de `vigilancia_hashes` e reingestão idempotente preservando revisões humanas.
  - Banco local `instance/cf-stf.sqlite3` gerado (ignorado pelo Git) a partir de `data/bruto/constituicao-stf.json`.
  - `tests/test_ingestao.py` cobrindo schema/read-only/versionamento, pipeline sintético completo, CLI, quarentena, FTS5, idempotência e validação integral da base local.

## Próximo passo

- **Abrir PR da E1 (`feat/e1-ingestao-cf` → `main`)** após revisão/commit e, em seguida, **iniciar E2 — Aplicação Web (`consultas.py`, `web.py`, templates/CSS/JS fiéis ao protótipo aprovado, `test_web.py` e validação Playwright em 1440, 768 e 360 px)**.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico. A base local `instance/cf-stf.sqlite3` está pronta para alimentar a E2.
