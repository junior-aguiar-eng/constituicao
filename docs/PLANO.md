# Constituição e o Supremo — Plano de Implementação por Etapas

**Referência de escopo:** [ESCOPO_APROVADO.md](ESCOPO_APROVADO.md)
**Referência visual:** [docs/prototipo/constituicao-timeline.html](prototipo/constituicao-timeline.html)
**Stack inicial recomendada:** Python 3.12+, `uv`, Flask 3.1+, SQLite + FTS5 (schema portável para PostgreSQL), Jinja2, CSS e JavaScript próprios (sem build complexo), `ruff` para lint e Playwright para validação visual E2E.

> **Lições arquiteturais incorporadas desde o dia 1:**
> - Controle explícito de versão de schema (`PRAGMA user_version`) com erro claro em incompatibilidade.
> - Conexões **somente leitura** em todas as rotas `GET` (zero lock de escrita em leitura).
> - Handlers JSON padronizados para erros `400`/`404`/`413`/`500` em `/api/*`.
> - `SECRET_KEY` configurável por variável de ambiente, headers `CSP`, `X-Frame-Options: DENY` e `X-Content-Type-Options: nosniff`.
> - Capturas HTML brutas, bancos gerados e `.env*` sempre fora do Git.

---

## Estrutura recomendada para o novo repositório

```text
constituicao-e-o-supremo/
├── AGENTS.md                        # Regras de trabalho, integridade jurídica e comandos
├── README.md                        # Execução local, ingestão, vigilância e testes
├── pyproject.toml                   # Dependências (flask, tzdata; dev: ruff, playwright)
├── uv.lock
├── .gitignore                       # Ignora instance/, data/bruto/, .env*, *.sqlite3
├── docs/
│   ├── ESCOPO_APROVADO.md           # Copiado desta especificação
│   ├── PLANO.md       # Este plano
│   └── prototipo/
│       └── constituicao-timeline.html
├── src/constituicao/
│   ├── __init__.py
│   ├── db.py                        # Schema SQLite + FTS5 + PRAGMA user_version
│   ├── ingestao.py                  # Normalizador de constituicao-stf.json + quarentena
│   ├── consultas.py                 # Consultas read-only: títulos, timelines, FTS5, cruzados
│   ├── web.py                       # App Flask, rotas HTML/API, erro JSON, segurança
│   ├── vigilancia/
│   │   ├── sentinela_stf.py         # Camada 1A: API STF (filtro CF-1988 + ART/PAR/INC/LET)
│   │   ├── diff_oficial.py          # Camada 1B: diff por hash de A Constituição e o Supremo
│   │   ├── radar_processos.py       # Camada 1C: desdobramentos (MC -> mérito, RG, ED)
│   │   ├── editorial.py             # Camada 2: fila, aprovação/rejeição imutável
│   │   └── mcp_revisao.py           # Camada 2 (opcional): MCP server p/ Claude Duet / Dots
│   ├── templates/
│   └── static/
└── tests/
    ├── test_ingestao.py
    ├── test_consultas.py
    ├── test_web.py
    ├── test_vigilancia.py
    └── validar_navegador.py         # Playwright 1440, 768 e 360 px
```

---

## Visão geral das etapas

| Etapa | Entrega verificável | Dependências |
|---|---|---|
| **E0** | Fundação do repositório, configuração `uv` + `ruff`, `.gitignore` e docs aprovados | Criação do repositório |
| **E1** | Normalizador completo da CF/88 (3.581 nós, 11 seções, 9.480 julgados) → `cf-stf.sqlite3` + FTS5 + quarentena | E0 + `constituicao-stf.json` |
| **E2** | Aplicação Web completa (leitor por Título + linha do tempo inline + busca FTS5 + URLs estáveis) | E1 |
| **E3** | Camada 1 da Vigilância: Sentinela determinística do STF (API + diff + radar de desdobramento) → fila SQLite | E1 |
| **E4** | Camada 2 da Vigilância: Painel `/revisao` + conector MCP opcional para Claude Duet / ChatGPT Dots | E3 |
| **E5** | Enriquecimento jurídico (marcos de Emendas Constitucionais, verificador de links) e homologação para deploy | E2 + E3 + E4 |

> **Status do plano:** **Aprovado em 13/12/2026** (com exclusão explícita da antiga etapa de triagem intermediária por IA; etapas consolidadas de `E0` a `E5`).

---

## Detalhamento por etapa

### E0 — Fundação do Repositório
**Objetivo:** preparar o repositório limpo, reproduzível e protegido contra vazamento de dados locais ou credenciais.

- [x] **E0.1** — Criar repositório Git com `.gitignore` bloqueando `instance/`, `data/bruto/`, `*.sqlite3*`, `.env*`, `.venv/` e `__pycache__/`.
- [x] **E0.2** — Configurar `pyproject.toml` + `uv.lock` (`python>=3.12`, `flask>=3.1`, `tzdata`; grupo `dev` com `ruff`).
- [x] **E0.3** — Copiar `ESCOPO_APROVADO.md`, `PLANO.md` e o protótipo aprovado para `docs/`, e escrever `README.md` e `AGENTS.md` próprios do projeto.
- [x] **E0.4** — Validar `uv sync --locked` e `uv run ruff check`.

**Critério de saída:** repositório versionado, limpo e pronto para desenvolvimento sem mistura com o acervo comercial do workspace antigo.

---

### E1 — Normalizador da CF/88 + Banco SQLite + FTS5
**Objetivo:** transformar toda a extração oficial (`data/bruto/constituicao-stf.json`) em um banco relacional normalizado, deduplicado, indexado e saneado.

- [x] **E1.1 — Schema versionado (`db.py`, `PRAGMA user_version = 1`):**
  - `secoes` (11 seções raiz: `preambulo`, `titulo-1` … `titulo-9`, `adct`, ordem, faixa de artigos, contadores).
  - `dispositivos` (`id`, `secao_id`, `pai_id`, `ordem`, `tipo_no`, `slug`, `rotulo`, `rotulo_completo`, `texto`, `total_julgados`, `total_vinculantes`, `ano_min`, `ano_max`).
  - `julgados` (`id_canonico` deduplicado, `classe`, `numero`, `tema_rg`, `orgao`, `relator`, `data_julgamento`, `data_publicacao`, `tipo_ato`).
  - `vinculos` (`dispositivo_id`, `julgado_id`, `categoria_stf`, `vinculante`, `sintese`, `citacao`, `mesmo_sentido`, `divergencia_data`).
  - `fontes_julgado` (`julgado_id`, `rotulo`, `tipo_destino`, `url`, `url_original`, `conferencia_ata`).
  - `fts_dispositivos` e `fts_julgados` (tabelas virtuais **SQLite FTS5** com tokenizador `unicode61 remove_diacritics 2`).
  - `anomalias_ingestao` (quarentena explícita de datas inválidas, como `2108`, e registros sem `j.`).
  - Tabelas de vigilância já previstas no schema: `vigilancia_execucoes`, `vigilancia_candidatos`, `vigilancia_revisoes` e `vigilancia_hashes`.
- [x] **E1.2 — Pipeline de ingestão (`python -m constituicao.ingestao <constituicao-stf.json>`):**
  - Carregar todos os **3.581 nós** e **9.480 registros** de forma idempotente (reexecutar não duplica registros).
  - Extrair datas (`j. 1º-7-2025`, `DD/MM/AAAA`, `DD.MM.AAAA`), publicação (`DJE`/`DJ`/`RTJ`), relator, órgão (`Plenário`, `1ª Turma`, `2ª Turma`), `Tema RG` e `= no mesmo sentido`.
  - Deduplicar julgados compartilhados entre artigos/títulos para gerar o grafo de conexões cruzadas em toda a CF/88.
  - Gerar relatório objetivo da ingestão (totais, deduplicações, conexões cruzadas e lista de anomalias em quarentena).
- [x] **E1.3 — Testes automatizados (`test_ingestao.py`):**
  - Confirmar contagem das 11 seções, 3.581 dispositivos, ausência de datas futuras (`> ano atual`, bloqueando `2108`), isolamento de registros `S/ data`, idempotência na reingestão e precisão das conexões cruzadas.

**Critério de saída:** banco `instance/cf-stf.sqlite3` gerado em segundos com toda a CF/88 saneada e testes de integridade 100% aprovados.

---

### E2 — Aplicação Web: Leitor por Título + Linha do Tempo Inline + Busca FTS5
**Objetivo:** levar o protótipo visual aprovado para a Constituição inteira, com carregamento sob demanda (rápido e escalável).

- [x] **E2.1 — Rotas e API somente leitura (`consultas.py`, `web.py`):**
  - `GET /` → redireciona para `/titulo/titulo-1` (ou último título estudado).
  - `GET /titulo/<slug>` → renderiza **exclusivamente** o título escolhido + metadados de contagem dos dispositivos + pergunta final *"Quer seguir para o próximo título?"*.
  - `GET /cf/<slug_dispositivo>` → URL permanente e compartilhável que abre o título correspondente, posiciona no dispositivo e já expande sua linha do tempo inline.
  - `GET /api/dispositivos/<id>/timeline?categoria=&q=&ordem=&offset=&limit=` → retorna a janela progressiva (6 iniciais + lotes de 10), categorias disponíveis, conexões cruzadas e fontes oficiais.
  - `GET /api/busca?q=` → busca FTS5 instantânea (<20 ms) em todos os 3.581 dispositivos e 9.480 julgados.
  - Handlers JSON padronizados para erros em `/api/*` e headers de segurança (`CSP`, `X-Frame-Options`, `X-Content-Type-Options`).
- [x] **E2.2 — Fidelidade total ao protótipo aprovado:**
  - Marca **Constituição e o Supremo**, sem bolinhas/losangos/trapézios, eixo vertical limpo (linha + traço), sumário recuado à esquerda (`14rem`), container amplo (`116rem`), *Leitura focada* (`F`) até `92rem`, 1 dispositivo aberto por vez, janela progressiva `6 + 10`, cabeçalho *sticky* + `Recolher ↑`, nota discreta de projeto independente no rodapé.
- [x] **E2.3 — Verificação funcional e visual E2E:**
  - `test_web.py` cobrindo todas as 11 seções (incluindo ADCT e dispositivos densos como `Art. 5º, LV` com 209 julgados), busca FTS5, paginação progressiva e conexões cruzadas entre títulos.
  - `validar_navegador.py` (Playwright) em `1440×920`, `768×1024` e `360×800`: troca de título (saída de cena + `scrollY = 0`), linha do tempo inline, *Leitura focada*, busca global e zero overflow/console errors.

**Critério de saída:** produto completo e navegável sobre toda a CF/88, sem custo recorrente de API, validado visual e funcionalmente.

---

### E3 — Camada 1 da Vigilância: Sentinela Determinística do STF
**Objetivo:** monitorar automaticamente novos acórdãos do STF vinculados a artigos, parágrafos, incisos e alíneas — sem ruído aleatório e sem IA.

- [x] **E3.1 — Coletor incremental da API do STF (`sentinela_stf.py`):**
  - Consulta paginada por data de publicação desde o último cursor salvo em `vigilancia_execucoes`.
  - Filtro rígido por `CF-1988` em `legislacao_citada_texto`, priorizando Plenário, Controle Concentrado (`ADI`/`ADC`/`ADPF`/`ADO`), Repercussão Geral e Súmula Vinculante.
  - Parser determinístico `CF-1988 ART-XXXXX [PAR-XXXXX] [INC-XXXXX] [LET-X]` → resolução direta para o `dispositivo_id` na tabela `dispositivos` (com fallback marcado como `precisa_granularidade` quando o STF indexar apenas o artigo).
- [x] **E3.2 — Diff estrutural da fonte oficial (`diff_oficial.py`):**
  - Compara hashes por `item-id` contra capturas futuras de *"A Constituição e o Supremo"*, identificando novos registros e alterações oficiais sem sobrescrever revisões locais.
- [x] **E3.3 — Radar de desdobramentos (`radar_processos.py`):**
  - Cruza processos recém-publicados contra a tabela `julgados` para detectar automaticamente julgamentos de mérito de `MC` anteriores, fixação de tese em `Tema RG` antes pendente ou embargos (`ED`) relevantes.
- [x] **E3.4 — Fila idempotente + CLI (`python -m constituicao.vigilancia`):**
  - Grava apenas candidatos inéditos em `vigilancia_candidatos` (nunca altera `vinculos` publicados).
  - Resiliência: falha de rede preserva dados válidos, registra erro em `vigilancia_execucoes` e devolve código de saída claro (`0` ok, `2` parcial, `1` falha).
  - Testes com transportes simulados (`test_vigilancia.py`): lote novo, repetido, parcial, indisponível, mapeamento de inciso/alínea e detecção de mérito sobre MC.

**Critério de saída:** sentinela executável via CLI/cron (ex.: Agendador de Tarefas ou GitHub Actions semanal) populando a fila de candidatos de forma idempotente e auditável.

---

### E4 — Camada 2 da Vigilância: Revisão Editorial + Conector Proativo (Duet / Dots)
**Objetivo:** permitir que você aprove ou rejeite as atualizações da semana em poucos minutos, seja no navegador ou via agente proativo.

- [x] **E4.1 — Fluxo editorial auditável (`editorial.py` + `/revisao`):**
  - Operações transacionais: `aprovar` (insere/atualiza `julgados`, `vinculos`, `fontes_julgado` e reindexa FTS5), `ajustar_dispositivo` (corrige inciso/alínea antes de aprovar) e `rejeitar` (com motivo).
  - Trilha imutável em `vigilancia_revisoes` (`candidato_id`, `decisao`, `revisor`, `motivo`, `timestamp`, `snapshot`).
  - Proteção de acesso administrativo (token/login real antes de qualquer exposição pública).
- [x] **E4.2 — Conector MCP enxuto (`mcp_revisao.py`) para Claude Duet / ChatGPT Dots:**
  - Ferramentas de leitura (`listar_fila_semanal`, `detalhar_candidato`, `resumo_execucoes_vigilancia`) para gerar o briefing proativo semanal.
  - Ferramenta de escrita (`registrar_decisao_editorial`) protegida por confirmação explícita do usuário (human-in-the-loop) e validação idempotente no servidor.
- [x] **E4.3 — Testes E2E do ciclo completo:** descoberta determinística → revisão/ajuste → aprovação → aparição imediata na linha do tempo inline do dispositivo correto + busca FTS5 atualizada.

**Critério de saída:** ciclo de atualização contínua fechado de ponta a ponta, com governança editorial 100% sob controle humano.

---

### E5 — Enriquecimento Jurídico e Publicação
**Objetivo:** elevar o rigor histórico-constitucional e preparar operação pública estável.

- [x] **E5.1 — Marcos de Emendas Constitucionais (EC) na linha do tempo:**
  - Identificar dispositivos alterados por EC e inserir divisores visuais discretos (`── EC 103/2019 ──`) na espinha cronológica, separando julgados proferidos sob redação anterior dos posteriores.
- [x] **E5.2 — Verificador periódico de links oficiais (*link rot*):**
  - Rotina separada que testa periodicamente (com rate-limit respeitoso) os endereços do STF e marca links quebrados para saneamento sem remover a referência histórica.
- [x] **E5.3 — Prontidão de produção:**
  - Decidir hospedagem e banco (SQLite read-only com deploy atômico por build ou PostgreSQL gerenciado), configurar backups/restauração, agendamento persistente da Camada 1, observabilidade básica e revisão final de acessibilidade e performance.

---

## Ordem prática sugerida assim que criar o repositório

1. **Criar o repositório** (`constituicao-e-o-supremo`) e copiar estes dois documentos (`ESCOPO_APROVADO.md` e `PLANO.md`) + o protótipo aprovado (`constituicao-timeline.html`).
2. **Executar E0 + E1 + E2 juntos no primeiro marco:** em poucos dias você já terá a **Constituição inteira (3.581 dispositivos, 11 seções, 9.480 julgados e busca instantânea)** rodando com o visual exato que aprovou.
3. **Executar E3 + E4.1 (Sentinela determinística + revisão `/revisao`):** garante que a base nunca envelheça, com custo zero de IA.
4. **Ativar E4.2 (Conector MCP para Claude Duet / ChatGPT Dots)** quando quiser o briefing semanal proativo sobre a fila determinística.
5. **Fechar E5** (marcos de Emendas Constitucionais, verificador de links e homologação para deploy).

## S12 — Estabilização do leitor e dos planos de estudo

A partir da revisão de 18/12/2026, executar em ordem. Para cada etapa, reproduzir a
falha com teste, corrigir e repetir a verificação. Preservar o acervo SQLite e usar
provedores simulados. O acompanhamento fica em [PROGRESSO.md](PROGRESSO.md).

1. **S12.1** — Cobrir os seis planos no webhook, inclusive Pix assíncrono e repetido.
   Unificar as reservas de IA por categoria e conferir contadores legados, falhas
   e chamadas intercaladas no painel e nos repositórios.
2. **S12.2** — Exercitar Tutor e Panorama no leitor e validar seleção, reenvio e
   concorrência de discursivas. Corrigir o acesso e manter uma correção por questão.
3. **S12.3** — Validar remissões, seleção de julgados antes do limite, força do
   precedente e integridade do espelho, incluindo saídas simuladas inconsistentes.
4. **S12.4** — Testar rascunhos, falha e repetição do registro de erros e
   exportação de históricos acima dos limites de tela.
5. **S12.5** — Ajustar topo, área de leitura e busca. Testar a cota sem índice e
   em falhas e verificar o carregamento de cada aba da conta.
6. **S12.6** — Rodar Ruff, unittest e Playwright em 1440, 768 e 360 px, revisar o
   diff e distinguir os testes locais da homologação dos serviços externos.

## S13 a S18 — Avaliação e abertura comercial

O [plano de execução](PLANO_S13_S18.md) detalha responsáveis, dependências,
evidências, decisões e critérios de saída. S13 começou com 200 processos
distintos e controles de súmulas. S14 a S18 permanecem propostas.

### S13.4 — Correção e replay offline do Hydrogen

Manter a referência bruta, qualificar os precedentes para estudo e validar cada
resposta preservada antes de qualquer geração adicional. A [reavaliação](s13/REAVALIACAO.md)
documenta os critérios, os efeitos dos novos filtros e os limites da comparação.

## S19 a S25 — Rigor jurídico, mesa de estudo e trilhas por edital

O [plano de execução](PLANO_S19_S25.md) reúne os achados da avaliação de 24/12/2026 e os
ajustes definidos em seguida. A ordem é rigor jurídico, uso diário, mesa de estudo, remissões
legais em piloto, trilhas por edital, demais leis e avanço didático. S19 e S20 antecedem o beta e
a abertura comercial (S17 e S18). Etapas S19 a S25 concluídas e integradas na `main` (PRs #51 a #58); acompanhamento em [PROGRESSO.md](PROGRESSO.md).

## Julgados históricos

Página pública com a linha do tempo da Corte, fios temáticos e marca na mesa de estudo, autorizada em 26/12/2026.
Critérios e limites na [ADR-0017](adr/0017-julgados-historicos.md); apresentação em estilo de museu na
[ADR-0018](adr/0018-exposicao-julgados-historicos.md), autorizada em 27/12/2026.

**Critério de saída.** Textos aprovados por pessoa, vínculos conferidos com a base e página testada em 1440, 768 e 360 px.

## Constituições do Brasil

Página pública com as cartas de 1824 a 1988, comparador, treino e filme da promulgação, autorizada em 26/12/2026.
Critérios e limites na [ADR-0019](adr/0019-constituicoes-do-brasil.md).

**Critério de saída.** Artigos conferidos em fonte oficial, licença do áudio registrada e página testada em 1440, 768 e 360 px.

## Hoje na Constituição

Aba diária independente, conforme a [ADR-0020](adr/0020-hoje-na-constituicao.md).

1. Validar a coleta de edições e a consulta de sessões por incidente, com falhas isoladas.
2. Integrar leitura diária, destaques, calendário, PDFs, filtros e seleção mensal ao Flask.
3. Conferir navegação, downloads, temas e três larguras com Playwright. Revalidar o leitor.

Critério de saída local: fontes oficiais rastreáveis, edição acessível sem rede no GET,
testes de coleta parcial e navegação sem regressão. Operação em nuvem conforme a ADR-0020.

## A Semana Constitucional

1. Ampliar os campos aproveitados na consulta existente dos Informativos STF.
2. Reunir processos com texto e julgamento comuns e manter os incidentes distintos.
3. Ligar os destaques semanais às fichas por tema e usar uma seleção por semana no mês.
4. Validar o arquivo, a rotação das edições, links, PDFs e telas clara e escura.

Critérios e limites na [ADR-0021](adr/0021-semana-constitucional.md).
