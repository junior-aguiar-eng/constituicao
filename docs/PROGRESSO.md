# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/e5-enriquecimento-producao`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância (Revisão Editorial `/revisao` + Conector MCP):** integrada na `main` via PR #4 (`add8783`).
- **E5 — Enriquecimento Jurídico e Publicação:**
  - **E5.1 — Marcos de Emendas Constitucionais (`SCHEMA_VERSION = 2`):** tabela `marcos_emenda`, migração explícita e idempotente `migrar_banco` (`v1 -> v2`) em `src/constituicao/db.py`, extração automática de >1.800 marcos de EC na CF/88 (`ingestao.py`) e divisores discretos (`── EC 90/2015 · Redação alterada ──`) na espinha cronológica inline (`consultas.py`, `app.js`, `app.css`).
  - **E5.2 — Verificador periódico de links oficiais (*link rot*):** `src/constituicao/verificador_links.py` com rate-limit respeitoso, tabela `verificacao_links` preservando todas as URLs históricas em `fontes_julgado` e sinalização discreta na interface quando um link estiver quebrado.
  - **E5.3 — Prontidão de produção:** `src/constituicao/wsgi.py` (`constituicao.wsgi:app`), `src/constituicao/backup.py` (backup online seguro com WAL + SHA-256 + restauração verificada), `.github/workflows/vigilancia.yml` (agendamento semanal da Camada 1), [ADR-0003](adr/0003-estrategia-producao-sqlite-readonly.md) e [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md).
  - Cobertura automatizada em `tests/test_enriquecimento.py` + validação Playwright em `1440×920`, `768×1024` e `360×800` (incluindo divisores de EC em `Art. 6º`).

## Próximo passo

- Integrar `feat/e5-enriquecimento-producao` via PR #5 na `main` (concluindo todas as etapas `E0`–`E5` do plano aprovado) e provisionar o ambiente de produção escolhido conforme [docs/DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md).

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico. A decisão de infraestrutura (`SQLite mode=ro` com deploy atômico e backup verificado) foi registrada no [ADR-0003](adr/0003-estrategia-producao-sqlite-readonly.md).
