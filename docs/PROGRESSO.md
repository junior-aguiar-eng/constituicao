# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/e2-aplicacao-web`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`, CI e proteção de branch ativos).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`). Banco local `instance/cf-stf.sqlite3` gerado (11 seções, 3.581 dispositivos, 7.048 julgados canônicos, 9.584 vínculos, 10.935 fontes oficiais, 2 anomalias em quarentena).
- **E2 — Aplicação Web: Leitor por Título + Linha do Tempo Inline + Busca FTS5:**
  - `src/constituicao/consultas.py`: camada 100% somente leitura (`mode=ro`) com listagem das 11 seções, carregamento isolado por título, resolução de URL permanente `/cf/<slug>`, timeline inline paginada (`6 + 10`) com filtros, ordenação, destaque além da janela inicial e conexões cruzadas entre títulos, e busca global SQLite FTS5 tolerante a acentos, ordinais (`Art. 5º LV`) e pontuação de processos (`ADI 2.649` / `ADI 2649`, `Tema 1.375` / `Tema 1375`).
  - `src/constituicao/web.py`, `templates/` e `static/`: aplicação Flask read-only com `GET /`, `GET /titulo/<slug>`, `GET /cf/<slug_dispositivo>`, `GET /api/secoes`, `GET /api/dispositivos/<id>/timeline`, `GET /api/busca` e `GET /saude`; handlers JSON padronizados (`400`/`404`/`405`/`413`/`500`) em `/api/*`; headers `CSP` restritivo (zero JS/CSS inline), `X-Frame-Options: DENY` e `X-Content-Type-Options: nosniff`; interface fiel ao protótipo aprovado (**Constituição e o Supremo**, sumário retrátil `[`, Leitura focada `F`, 1 dispositivo aberto por vez, janela `6 + 10`, cabeçalho sticky + `Recolher ↑`, sem bolinhas/losangos decorativos, nota editorial de projeto independente no rodapé).
  - `tests/test_consultas.py`, `tests/test_web.py` e `tests/validar_navegador.py` (Playwright em `1440×920`, `768×1024` e `360×800`).

## Próximo passo

- Integrar `feat/e2-aplicacao-web` via PR na `main` (passando pelo CI protegido).
- **Iniciar E3 — Camada 1 da Vigilância: Sentinela Determinística do STF:**
  1. `src/constituicao/vigilancia/sentinela_stf.py`: coletor incremental da API do STF com filtro rígido `CF-1988` + parser determinístico `ART/PAR/INC/LET`.
  2. `src/constituicao/vigilancia/diff_oficial.py`: diff por hash contra `vigilancia_hashes`.
  3. `src/constituicao/vigilancia/radar_processos.py`: radar de desdobramentos (`MC -> mérito`, `Tema RG`, `ED`).
  4. CLI `python -m constituicao.vigilancia` gravando exclusivamente em `vigilancia_candidatos` + `tests/test_vigilancia.py`.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico.
