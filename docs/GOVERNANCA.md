# Governança de Código e Dados — Constituição e o Supremo

Este documento estabelece as regras que sustentam o crescimento seguro do projeto com múltiplos módulos, sessões de agentes e contribuidores.

## 1. Fluxo de branches e integração

- `main` deve permanecer sempre verde (CI aprovado) e implantável.
- Toda entrega ocorre em branch temática (`feat/`, `fix/`, `docs/`, `chore/`) ligada a uma etapa de [PLANO.md](PLANO.md).
- Mudanças em áreas críticas (`db.py`, `ingestao.py`, `vigilancia/`, `docs/adr/`, `.github/`) exigem revisão conforme `.github/CODEOWNERS`.
- Recomendação no GitHub (Settings → Branches → Branch protection rules em `main`): exigir PR antes de merge, exigir status check `CI / Lint, formato e testes (Python 3.12)` e bloquear *force push*.

## 2. Portões automáticos de qualidade (CI)

Executados a cada push/PR via `.github/workflows/ci.yml`:
1. `uv sync --locked` — garante integridade do lockfile e reprodutibilidade.
2. `uv run --locked ruff check .` — lint estático (erros, imports, bugs comuns, simplificações).
3. `uv run --locked ruff format --check .` — estilo uniforme sem discussões de formatação.
4. `uv run --locked python -X utf8 -m unittest discover -s tests -v` — regressão funcional e integridade de links da documentação.

A partir da E2, alterações visuais exigem também execução de `tests/validar_navegador.py` (Playwright em 1440, 768 e 360 px) com inspeção visual.

## 3. Governança de dados e schema

- **Versionamento de schema:** qualquer alteração de tabelas/colunas incrementa `SCHEMA_VERSION` em `src/constituicao/__init__.py` e exige teste de migração em banco descartável antes de tocar dados locais.
- **Quarentena obrigatória:** anomalias na fonte oficial (ex.: data futura `2108`) jamais são silenciadas ou "chutadas"; vão para `anomalias_ingestao` com rastreabilidade.
- **Higiene de propriedade intelectual:** somente dados públicos oficiais da CF/88 e do STF, além das leis da lista fechada da [ADR-0012](adr/0012-leis-que-regulamentam-a-constituicao.md), entram no projeto. Obras comerciais, dumps de terceiros e arquivos brutos ficam permanentemente fora do repositório.

## 4. Governança da vigilância jurisprudencial

- Descoberta automática (`Camada 1`) grava apenas em `vigilancia_candidatos`.
- Publicação na linha do tempo pública só ocorre via decisão explícita na `Camada 2` (`/revisao` ou conector MCP com confirmação humana), gravando trilha imutável em `vigilancia_revisoes`.
- Mudança de entendimento, distinção ou modulação de efeitos nunca é deduzida automaticamente pela ordem cronológica.

## 5. Registro de decisões (ADRs) e releases

- Decisões estruturais duradouras são registradas em `docs/adr/NNNN-titulo.md` antes ou junto da implementação.
- Releases seguem versionamento semântico (`MAJOR.MINOR.PATCH`) alinhado às etapas concluídas (`0.1.0` = E0; `0.2.0` = E1+E2; `0.3.0` = E3+E4; `1.0.0` = E5 produção).
