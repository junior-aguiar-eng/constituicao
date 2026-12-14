# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/e3-vigilancia-sentinela`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância: Sentinela Determinística do STF (0% IA):**
  - `src/constituicao/vigilancia/fila.py`: parser determinístico `CF-1988 ART/PAR/INC/LET` (com conversão de incisos arábicos para romanos, `PAR-UNICO`, `ADCT`, resolução de alíneas achatadas na árvore e fallback `precisa_granularidade = 1`) e gravação idempotente restrita a `vigilancia_candidatos` e `vigilancia_execucoes` (jamais altera `vinculos` publicados).
  - `src/constituicao/vigilancia/sentinela_stf.py`: coletor incremental paginado da API do STF com filtro rígido `CF-1988`, priorização colegiada (`alta`/`media`/`baixa`) e resiliência a falhas parciais/totais.
  - `src/constituicao/vigilancia/diff_oficial.py`: diff estrutural por hash SHA-256 contra `vigilancia_hashes` sem sobrescrever revisões locais.
  - `src/constituicao/vigilancia/radar_processos.py`: radar determinístico detectando `merito_apos_mc`, `tese_rg_fixada` e `embargos_ou_modulacao` sobre processos catalogados.
  - `src/constituicao/vigilancia/__main__.py`: CLI `python -m constituicao.vigilancia` com códigos de saída claros (`0` ok, `2` parcial, `1` falha).
  - `tests/test_vigilancia.py`: testes com transportes simulados (lote novo, repetido, parcial, indisponível, diff oficial, radar MC/RG/ED) e validação de resolução contra a árvore real de 3.581 dispositivos.

## Próximo passo

- Integrar `feat/e3-vigilancia-sentinela` via PR #3 na `main`.
- **Iniciar E4 — Camada 2 da Vigilância: Revisão Editorial (`/revisao`) + Conector MCP opcional (Claude Duet / ChatGPT Dots):**
  1. `src/constituicao/vigilancia/editorial.py` + rotas protegidas `/revisao` com aprovação/rejeição/ajuste transacionais, reindexação FTS5 e trilha imutável em `vigilancia_revisoes`.
  2. `src/constituicao/vigilancia/mcp_revisao.py` expondo leitura semanal e decisão com confirmação humana explícita.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico.
