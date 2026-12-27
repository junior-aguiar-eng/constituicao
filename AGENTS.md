# AGENTS.md — Constituição e o Supremo

Contrato operacional compartilhado para agentes (Codex, Claude, Gemini) e contribuidores.

## Objetivo

**Constituição e o Supremo** é uma aplicação independente para estudar a Constituição Federal de 1988 com linhas do tempo jurisprudenciais do STF por dispositivo (artigo, parágrafo, inciso e alínea), construída sobre dados públicos oficiais do STF e, em lista fechada, as leis que regulamentam diretamente a Constituição.

Leia antes de propor ou executar alterações:
- [Escopo aprovado](docs/ESCOPO_APROVADO.md)
- [Plano de execução por etapas](docs/PLANO.md)
- [Progresso atual (bastão)](docs/PROGRESSO.md)
- [Arquitetura](docs/ARQUITETURA.md) e [Governança](docs/GOVERNANCA.md)

## Comandos verificados

Requer Python 3.12+ e `uv`:

```powershell
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -X utf8 -m unittest discover -s tests -v
```

Os mesmos comandos rodam no CI (`.github/workflows/ci.yml`, Ubuntu + Python 3.12). A partir da E2, mudanças visuais exigem também verificação em navegador (Playwright em 1440, 768 e 360 px).

## Módulos sensíveis e restrições

- **`src/constituicao/db.py` e `ingestao.py`:** toda mudança de schema exige incremento de `PRAGMA user_version`, tratamento explícito de versão incompatível e teste em banco descartável. Rotas `GET` nunca abrem transação de escrita no SQLite.
- **`src/constituicao/vigilancia/`:** coleta 100% determinística (zero triagem intermediária por API de IA — ver [ADR-0002](docs/adr/0002-vigilancia-deterministica-sem-triagem-ia.md)). Descoberta automática grava apenas em fila de candidatos; nenhuma decisão entra na linha do tempo pública sem aprovação humana auditável.
- **Interface (`templates/`, `static/`):** preservar integralmente os invariantes aprovados em [docs/ESCOPO_APROVADO.md](docs/ESCOPO_APROVADO.md) — navegação por Título com saída de cena do anterior e pergunta final, linha do tempo inline com as 3 travas de escala, leitura focada ampla e ausência de bolinhas/losangos decorativos.
- **Integridade de fontes e segurança:** apenas dados públicos oficiais do STF/CF88 e as oito leis da lista fechada da [ADR-0012](docs/adr/0012-leis-que-regulamentam-a-constituicao.md) (nunca incorporar doutrina comercial). A página de constituições históricas tem lista própria de textos e fontes oficiais, na [ADR-0019](docs/adr/0019-constituicoes-do-brasil.md). Nunca versionar `.env*`, bancos `.sqlite3`, capturas brutas (`data/bruto/`) ou credenciais. Nunca afirmar teste ou verificação não executados.

## Critérios de aceite por entrega

1. Escopo alinhado a uma etapa de `docs/PLANO.md` (branch própria a partir de `main`).
2. `ruff check`, `ruff format --check` e `unittest` aprovados sem regressão.
3. Novos comportamentos ou correções cobertos por testes automatizados.
4. Decisões arquiteturais permanentes registradas em `docs/adr/` e estado atualizado em `docs/PROGRESSO.md`.
