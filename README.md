# Constituição e o Supremo

Aplicação independente para estudar a **Constituição Federal de 1988** por **Título**, com **linhas do tempo jurisprudenciais inline do STF** para cada artigo, parágrafo, inciso e alínea que possua julgados vinculados.

> **Transparência editorial:** Projeto independente de organização e estudo construído exclusivamente sobre dados públicos oficiais do Supremo Tribunal Federal. Não possui vínculo institucional com o STF.

## Princípios do produto

- **Leitura focada por Título:** apenas um título por vez em cena (Preâmbulo, Títulos I–IX ou ADCT); ao avançar para o próximo título, o anterior sai de cena.
- **Linha do tempo inline sob demanda:** dispositivos sem julgados permanecem em leitura pura; dispositivos com julgados abrem sua espinha cronológica logo abaixo da cláusula, com janela progressiva (`6 + 10`), um aberto por vez e saída sempre acessível (`Recolher ↑`).
- **Busca global instantânea:** SQLite + FTS5 sobre toda a árvore constitucional (3.581 nós) e jurisprudência (9.480 registros oficiais).
- **Vigilância jurisprudencial determinística (sem triagem intermediária por IA):** coleta incremental oficial no STF + fila de revisão humana auditável + conector MCP opcional para briefing semanal (Claude Duet / ChatGPT Dots).

## Documentação e governança

| Documento | Finalidade |
|---|---|
| [docs/ESCOPO_APROVADO.md](docs/ESCOPO_APROVADO.md) | Requisitos visuais, funcionais, jurídicos e de vigilância aprovados |
| [docs/PLANO.md](docs/PLANO.md) | Plano de execução por etapas (`E0`–`E5`) e critérios de conclusão |
| [docs/PLANO_COMERCIAL.md](docs/PLANO_COMERCIAL.md) | Plano de prontidão comercial, SEO técnico e crescimento (`C1`–`C3`) |
| [docs/PLANO_SAAS_PRO.md](docs/PLANO_SAAS_PRO.md) | Plano técnico SaaS Pro: `/conta`, `/admin`, Firebase Auth + Firestore, Stripe e Explicação Didática IA (`S0`–`S5`) |
| [docs/PROGRESSO.md](docs/PROGRESSO.md) | Estado atual do projeto e próximo passo |
| [docs/ARQUITETURA.md](docs/ARQUITETURA.md) | Arquitetura de dados, leitura e vigilância |
| [docs/DEPLOY_E_OPERACAO.md](docs/DEPLOY_E_OPERACAO.md) | Deploy WSGI, backup/restauração, rotinas e homologação |
| [docs/GOVERNANCA.md](docs/GOVERNANCA.md) | Regras de branches, CI, schema, segurança e integridade jurídica |
| [docs/adr/README.md](docs/adr/README.md) | Registro de decisões arquiteturais (ADRs) |
| [docs/prototipo/constituicao-timeline.html](docs/prototipo/constituicao-timeline.html) | Protótipo navegável aprovado (Preâmbulo e Arts. 1º a 5º, XX) |
| [AGENTS.md](AGENTS.md) / [CONTRIBUTING.md](CONTRIBUTING.md) | Contrato operacional para agentes e contribuidores |

## Desenvolvimento local

Requer **Python 3.12+** e [`uv`](https://docs.astral.sh/uv/):

```powershell
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -X utf8 -m unittest discover -s tests -v
```

Para gerar o banco local (a partir de `data/bruto/constituicao-stf.json`, fora do Git) e iniciar a aplicação web:

```powershell
uv run --locked python -X utf8 -m constituicao.ingestao data/bruto/constituicao-stf.json
uv run --locked python -X utf8 -m constituicao.web
```

Abra `http://127.0.0.1:5000`. Para validação E2E em navegador real (`1440×920`, `768×1024` e `360×800`):

```powershell
uv run --with playwright python -X utf8 tests/validar_navegador.py
```

## Estado atual

- **E0 (Fundação e governança):** concluída.
- **E1 (Normalizador CF/88 + SQLite + FTS5):** concluída.
- **E2 (Aplicação Web: leitor por Título + linha do tempo inline + FTS5):** concluída.
- **E3 (Camada 1 da Vigilância — Sentinela determinística do STF):** concluída (`uv run --locked python -X utf8 -m constituicao.vigilancia`).
- **E4 (Camada 2 da Vigilância — Painel `/revisao` + Conector MCP):** concluída.
- **E5 (Enriquecimento Jurídico e Publicação):** marcos de EC na linha do tempo (`SCHEMA_VERSION = 2`), verificador periódico de links (`python -m constituicao.verificador_links`), backup/restauração (`python -m constituicao.backup`), WSGI (`constituicao.wsgi:app`), workflow semanal e [docs/DEPLOY_E_OPERACAO.md](docs/DEPLOY_E_OPERACAO.md).
