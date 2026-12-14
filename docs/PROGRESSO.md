# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/e4-revisao-editorial-mcp`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância: Revisão Editorial (`/revisao`) + Conector MCP opcional:**
  - `src/constituicao/vigilancia/editorial.py`: operações transacionais (`aprovar`, `ajustar_e_aprovar`, `rejeitar`) com inserção/atualização atômica em `julgados`, `vinculos` (`origem='revisao_humana'`), `fontes_julgado`, recálculo de contadores, reindexação imediata de `fts_julgados`, proteção idempotente (`ConflitoEditorialError`) e trilha imutável em `vigilancia_revisoes`.
  - `src/constituicao/web.py`, `templates/revisao_login.html` e `templates/revisao.html`: painel `/revisao` e `/api/revisao/*` protegidos em modo *fail-closed* por `CONSTITUICAO_REVISAO_TOKEN` (`hmac.compare_digest`), sessão + CSRF no navegador, Bearer token na API e `Cache-Control: no-store`; rotas `GET` permanecem 100% somente leitura (`mode=ro`).
  - `src/constituicao/vigilancia/mcp_revisao.py`: servidor MCP (JSON-RPC 2.0 sobre `stdio`, zero dependências externas) expondo `listar_fila_semanal`, `detalhar_candidato`, `resumo_execucoes_vigilancia` e `registrar_decisao_editorial` (bloqueado sem `confirmacao_humana: true`).
  - `tests/test_editorial_mcp.py` e `tests/validar_navegador.py`: cobertura E2E do ciclo completo (descoberta determinística → ajuste/aprovação → aparição imediata na timeline inline e FTS5 → preservação em reingestão) + validação Playwright em `1440×920`, `768×1024` e `360×800`.

## Próximo passo

- Integrar `feat/e4-revisao-editorial-mcp` via PR #4 na `main`.
- **Iniciar E5 — Enriquecimento Jurídico e Publicação:**
  1. Marcos de Emendas Constitucionais (`── EC 103/2019 ──`) na espinha cronológica.
  2. Verificador periódico de links oficiais (*link rot*) com rate-limit respeitoso.
  3. Homologação de produção, backup/restauração, agendamento da Camada 1 e revisão final.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico.
