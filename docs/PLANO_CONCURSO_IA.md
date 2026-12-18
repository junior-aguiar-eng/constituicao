# Constituição e o Supremo — Plano Técnico: Plataforma de Concursos & IA Avançada (S8–S11)

**Data:** 17/12/2026 (revisado)  
**Status:** Proposta técnica revisada para execução por etapas (pós-`S7.4` e pós-go-live comercial `S0–S7.4`)  
**Base arquitetural:** Flask + SQLite FTS5 (`mode=ro`, `SCHEMA_VERSION = 4`) + Cloud Run (`southamerica-east1`) + Firebase Hosting + Firebase Auth + Cloud Firestore + Stripe + Google Cloud Vertex AI (`google-genai`) + GCS.  
**Referências:** [ESCOPO_APROVADO.md](ESCOPO_APROVADO.md) · [PLANO_SAAS_PRO.md](PLANO_SAAS_PRO.md) · [PROGRESSO.md](PROGRESSO.md) · [ADR-0002](adr/0002-vigilancia-deterministica-sem-triagem-ia.md) · [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md) · [ADR-0005](adr/0005-explicacao-didatica-ia-auxiliar-gemini.md) · [ADR-0006](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md)

---

## 0. Pré-requisitos Antes de Iniciar a S8

Antes de abrir a primeira branch deste plano, fechar as pendências do ciclo anterior (`S0–S7.4`) para evitar construir novos recursos sobre base não publicada e sem validação de receita:

1. **Integrar as alterações pendentes de higiene/UX e ADR-0006** via branch própria + PR (com `ruff`, `unittest` e Playwright).
2. **Publicar `S7.1–S7.4` em produção:** migrar o SQLite de produção (`v3 → v4`) com o enriquecimento oficial do STF (`S7.2`), atualizar `firestore.rules` (incluindo `estudo_diario` da `S7.4`) e publicar Cloud Run, Cloud Run Job e Firebase Hosting.
3. **Concluir P5 (SEO):** submeter `https://constituicaoeosupremo.com.br/sitemap.xml` atualizado (aberto conforme [ADR-0006](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md)) no Google Search Console.
4. **Confirmar orçamento/créditos GCP e ativar Stripe Live:** validar a elegibilidade dos créditos mensais no faturamento do projeto `constituicao-e-o-supremo`, habilitar os preços do **Plano Pro** em Live Mode (`STRIPE_SECRET_KEY` + webhook) e concluir um teste real ponta a ponta (cartão + Pix).

---

## 1. Visão Estratégica e Invariantes Preservados

Reposicionar **Constituição e o Supremo** como a principal plataforma de estudo ativo da CF/88 + jurisprudência do STF para **concursos públicos** (Tribunais, Área Fiscal, Carreiras Policiais, OAB, ENAM e Carreiras Jurídicas), ampliando o uso de IA para gerar diferenciais de conversão e retenção sem quebrar nenhum ativo já entregue:

1. **Integridade da base oficial ([ADR-0002](adr/0002-vigilancia-deterministica-sem-triagem-ia.md)):** a coleta, ingestão, classificação e publicação de decisões oficiais do STF na linha do tempo permanecem **100% determinísticas, 0% IA e sujeitas à revisão humana em `/revisao`**. Toda IA opera estritamente na camada auxiliar de estudo, com selo visual `IA · Auxiliar` e *grounding* fechado nos dados do SQLite.
2. **Acesso aberto para leitura e SEO ([ADR-0006](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md) revisada):** leitura integral da CF/88, timelines básicas, índices (`/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`) e busca FTS5 permanecem **100% públicos, `200 OK`, cacheáveis na CDN e sem `Set-Cookie`**. Autenticação é exigida apenas para estudo ativo, sincronização na nuvem, filtros avançados Pro e IA.
3. **Leitura limpa e agrupamento anti-poluição visual ([ESCOPO_APROVADO.md](ESCOPO_APROVADO.md)):** a folha constitucional mantém 1 Título por vez, linha do tempo inline sob demanda (`1 aberto por vez`, `6 + 10`, cabeçalho *sticky* + `Recolher ↑`) e Leitura Focada (`F`). Para evitar proliferação de botões em `360px`, ações de IA na ficha `.tl-ficha` e na barra contextual devem ser **agrupadas sob um único ponto de entrada contextual** (ex.: menu/abas compactas `IA · Estudar` → *Explicar* / *Treinar* / *Tutor*), nunca empilhadas como múltiplos botões primários lado a lado.
4. **Separação estrita de dados (LGPD / [ADR-0003](adr/0003-estrategia-producao-sqlite-readonly.md) / [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md)):** `cf-stf.sqlite3` continua exclusivamente constitucional/jurisprudencial e somente leitura em runtime; dados pessoais de treino, erros, flashcards, conversas e discursivas ficam isolados no Cloud Firestore, cobertos por `/api/conta/exportar-lgpd` e `/api/conta/excluir`.
5. **Segurança e CSP:** zero `<script>` ou `<style>` inline; todas as mutações exigem sessão `__session` válida + `X-CSRF-Token` + `Cache-Control: private, no-store`; nenhuma escrita direta do cliente em `firestore.rules`.
6. **Proteção de margem (IA Compartilhada vs. IA Dedicada):** recursos cujo resultado serve a qualquer candidato (explicações, questões por julgado/banca, sínteses panorâmicas, embeddings, áudios de Súmulas/Radar) usam **cache compartilhado no Firestore/GCS** (custo diluído). Recursos individualizados (geração de flashcards de grifos, tutor multi-turno, correção de discursivas) têm **cotas mensais explícitas e atômicas** — nunca "ilimitado" em endpoint de LLM dedicado.

---

## 2. Escada Comercial e Evolução de `DireitosPlano`

Nas etapas **S8–S10**, a oferta comercial permanece enxuta com **2 tiers principais (`Gratuito` e `Pro Concurseiro`)** + B2B, evitando fricção prematura. O 3º tier (**`Pro+ Aprovação`**) só é ativado na **S11**, condicionado à validação de conversão e medição real de custo por assinante ativo (COGS) em `/admin/ia`.

| Recurso | Gratuito (R$ 0) | Pro Concurseiro (R$ 29,90/mês · R$ 249/ano) | Pro+ Aprovação *(S11 condicional)* (R$ 59,90/mês · R$ 499/ano) |
|---|---|---|---|
| Leitura CF/88 + Timeline básica + Busca FTS5 + Modo Lacunas | Completo | Completo | Completo |
| Favoritos / Grifos / Cadernos | 10 / 20 (1 cor) / 1 | Ilimitados / Ilimitados (5 cores) / 30 | Ilimitados / Ilimitados (5 cores) / Ilimitados |
| Filtro "Foco Prova" + Linha de EC + Trilhas Prontas | Visualização | Completo (clonar trilhas + progresso) | Completo |
| **Entenda melhor com IA** (Modo Prova v2) | 5 / mês | 150 / mês | 300 / mês |
| **Treinar por Julgado/Dispositivo (Bancas)** | 3 baterias / mês | 100 baterias / mês + Caderno de Erros | 500 baterias / mês (uso justo) + Caderno de Erros |
| **Síntese Panorâmica do Dispositivo (IA)** | 2 / mês | 60 / mês | 150 / mês |
| **Flashcards IA (dos grifos) + SM-2 + Exportação Anki** | 2 gerações/mês (até 20 cards ativos) | 40 gerações IA/mês + SM-2 e Anki ilimitados | 100 gerações IA/mês + SM-2 e Anki ilimitados |
| **Busca Semântica por Caso Concreto** *(exige login)* | 20 / mês | 500 / mês (uso justo) | 500 / mês (uso justo) |
| **Alertas "O que você estudou mudou"** | Não | Até 50 alertas + radar automático S6 | Até 100 alertas + radar automático S6 |
| **Tutor Tira-Dúvidas Multi-turno no Leitor** *(S11)* | Não | Não | 40 sessões / mês (até 8 turnos/sessão) |
| **Corretor de Discursivas (Espelho de Banca)** *(S11)* | Não | Não | 10 correções / mês |
| **Áudios de Revisão (TTS)** *(S11.2 opcional)* | Amostra | Compartilhados (Radar + Súmulas) | Compartilhados + sob demanda (se validado) |

> **Regra de calibração de margem:** todas as cotas acima são configuráveis por variáveis de ambiente no Cloud Run. Antes de liberar a S11, registrar o COGS real (Vertex AI + Firestore + taxa Stripe + impostos) com base na telemetria de `ia_metricas_mensais` para confirmar margem bruta saudável inclusive no plano anual (`R$ 249/ano` e `R$ 499/ano`).

### Extensão de `DireitosPlano` (`src/constituicao/contas/modelos.py`)
- Na **S8–S10:**
  - `cota_treino_mensal: int` (`3` / `100` / `500`)
  - `cota_panorama_mensal: int` (`2` / `60` / `150`)
  - `cota_flashcards_mensal: int` (`2` / `40` / `100`)
  - `limite_flashcards_ativos: int | None` (`20` / `None` / `None`)
  - `cota_busca_semantica_mensal: int` (`20` / `500` / `500`)
  - `pode_exportar_anki: bool`
  - `pode_clonar_trilhas: bool`
- Na **S11 (quando ativada):**
  - Adicionar valores a `PLANOS_VALIDOS`: `pro_plus_mensal`, `pro_plus_anual`, `pro_plus_pix_anual`.
  - `eh_pro_plus: bool`
  - `cota_tutor_mensal: int` (`0` / `0` / `40`)
  - `cota_discursiva_mensal: int` (`0` / `0` / `10`)
  - `cota_audio_caderno_mensal: int` (`0` / `0` / `5`)
  - `pode_audio_compartilhado: bool`

---

## 3. Etapa S8 — Quick Wins de Concursos (Custo de IA = US$ 0,00)

Entregar o posicionamento para concursos e recursos de altíssimo valor percebido sem custo variável de inferência:

### 3.1. Capa Interativa e Copy de Concursos (alinhada à ADR-0006)
- **Leitura e SEO 100% preservados:** nenhuma restrição nova em `/cf/<slug>`, `/titulo/*` ou índices (sem portão de 3 julgados).
- **Prévia interativa na capa (`inicio.html`):** bloco demonstrativo real do `Art. 1º, III` (com a `Súmula Vinculante 11` expandida, prévia estática curada da explicação `IA · Auxiliar` e 1 questão-exemplo Cebraspe clicável sem precisar de login).
- **Atualização de `planos.html`:** alinhar toda a copy ao público de concursos, destacando os recursos já entregues (`S6`–`S7.4`: Grifos, Cadernos, Estudados, Progresso por Título, Cronômetro/Pomodoro, Remissões) e as novidades `S8–S10`.

### 3.2. Modo Lacunas (Lei Seca Ativa — 100% client-side)
Novo módulo `src/constituicao/static/js/lacunas.js` acionado por botão discreto **`Modo Lacunas`** no topo do leitor (atalho `L`):
- Usa `TreeWalker(NodeFilter.SHOW_TEXT)` (mesma técnica limpa e não destrutiva de `grifos.js`) para envolver em `<button class="cf-lacuna" data-revelada="false">` padrões de alta incidência em provas:
  - **Prazos e números:** `(\d+\s+(?:dias?|meses|anos?|horas?)|trinta dias|sessenta dias|noventa dias|cinco anos|dois anos)`
  - **Quóruns:** `(maioria absoluta|maioria simples|dois terços|três quintos|um terço|unanimidade)`
  - **Operadores de exceção e competência:** `(salvo|exceto|vedad[oa]s?|privativamente|exclusivamente|concorrentemente|imprescritível|inafiançável|insuscetível de graça ou anistia)`
- Clicar na lacuna revela o termo com transição suave; barra compacta exibe contador `Reveladas X de Y` e botões `Revelar todas` / `Reiniciar`.

### 3.3. Filtro "Foco Prova", Linha Divisória de EC, Trilhas Clonáveis e Alerta S6
- **Filtro "Foco Prova" (`app.js` + `consultas.py`):** atalho de 1 clique na timeline que aplica `somente_vinculantes=1` + `ano_min=(ano_atual - 5)` (ou `pos_ec=1` quando o dispositivo tem emenda recente), separando imediatamente o que mais cai em prova.
- **Linha divisória visual de ECs (`_timeline_ssr.html` + `app.js`):** exibir separador cronológico explícito `── Emenda Constitucional nº X/AAAA (alteração de redação) ──` entre julgados pré-EC e pós-EC, com badge discreto `Anterior à EC X` nos cartões precedentes.
- **Trilhas Prontas Clonáveis (`src/constituicao/contas/trilhas_curadas.py`):** catálogo estático versionado no repositório mapeando slugs reais da CF/88 para 5 trilhas iniciais:
  1. *Direitos Fundamentais e Remédios Constitucionais* (Carreiras Policiais e Tribunais)
  2. *Organização do Estado e Administração Pública* (Arts. 18 a 41)
  3. *Poder Judiciário e Funções Essenciais* (ENAM / Magistratura / MP)
  4. *Sistema Tributário Nacional* (Área Fiscal)
  5. *Súmulas Vinculantes Essenciais*
  - Rota `POST /api/conta/trilhas/<trilha_id>/clonar`: cria um `Caderno` na conta do usuário (respeitando limites do plano) e reutiliza `estudados` (`S7.3`) para exibir o percentual de conclusão da trilha.
- **Alerta "O que você estudou mudou" (`servicos_conta.py`):** estender o disparo pós-aprovação de `/revisao` para cruzar novos acórdãos vinculantes não só com `alertas`, mas também com dispositivos presentes em `estudados`, `marcacoes` e `favoritos` do assinante Pro, exibindo banner discreto em `/conta` (`Novidades no STF nos artigos que você já estudou`).

---

## 4. Etapa S9 — IA Compartilhada (Alta Margem): Treino por Banca, Explicação v2, Panorama e Batch

Concentrar aqui todos os recursos de **IA com cache compartilhado**, garantindo margem elevada e resposta instantânea via pré-aquecimento Batch.

### 4.1. Botão "Treinar" Integrado aos Dispositivos e Julgados + Caderno de Erros
1. **No cartão expandido do julgado (`.tl-ficha`):** dentro do agrupamento `IA · Estudar`, opção **`Treinar este julgado`** com seletor compacto de banca: **Cebraspe (Certo/Errado)**, **FGV (Caso Concreto)**, **FCC (Lei Seca + STF)** ou **Vunesp (Objetiva Direta)**. Gera/carrega inline (borda editorial sutil e selo `IA · Treino`) bateria de **3 questões** focadas exclusivamente naquele julgado e dispositivo.
2. **Na barra contextual do dispositivo (`S6.1`):** ação **`Treinar dispositivo`** (disponível com ou sem julgados), gerando 3 questões que combinam letra seca + precedentes vinculantes (quando existirem).
3. **Resolução interativa (UX anti-spoiler):** o candidato marca a resposta e clica em **Confirmar**; recebe status (Acerto/Erro), justificativa ancorada no dispositivo/julgado, destaque da pegadinha e link para a timeline. Erros entram automaticamente no **Caderno de Erros** (`/conta/erros`).
4. **Controle de qualidade jurídica (Reportar erro):** cada questão exibe botão discreto **`Reportar erro`**, registrando ocorrência em `questoes_ia_reportes` para revisão/invalidação rápida no painel `/admin/ia` (curadoria contínua do cache compartilhado).

### 4.2. Schema Pydantic sem Ambiguidade (`src/constituicao/ia/schema_treino.py`)
Usar modelos separados (ou *discriminated union*) por formato de banca, evitando códigos artificiais no gabarito:

```python
BANCAS_VALIDAS = ('cebraspe', 'fgv', 'fcc', 'vunesp')
VERSAO_TEMPLATE_TREINO = 'v1'


class AlternativaQuestao(BaseModel):
    letra: Literal['A', 'B', 'C', 'D', 'E']
    texto: str = Field(min_length=8, max_length=320)
    justificativa_curta: str = Field(min_length=10, max_length=220)


class QuestaoCertoErrado(BaseModel):
    tipo: Literal['certo_errado']
    enunciado: str = Field(min_length=30, max_length=900)
    gabarito: Literal['C', 'E']
    comentario_gabarito: str = Field(min_length=30, max_length=600)
    pegadinha_explorada: str = Field(min_length=10, max_length=220)
    fundamento_oficial: str = Field(min_length=8, max_length=180)


class QuestaoMultiplaEscolha(BaseModel):
    tipo: Literal['multipla_escolha']
    enunciado: str = Field(min_length=30, max_length=900)
    alternativas: list[AlternativaQuestao] = Field(min_length=5, max_length=5)
    gabarito: Literal['A', 'B', 'C', 'D', 'E']
    comentario_gabarito: str = Field(min_length=30, max_length=600)
    pegadinha_explorada: str = Field(min_length=10, max_length=220)
    fundamento_oficial: str = Field(min_length=8, max_length=180)


class SaidaBateriaCertoErrado(BaseModel):
    banca: Literal['cebraspe']
    foco_resumido: str = Field(min_length=10, max_length=200)
    questoes: list[QuestaoCertoErrado] = Field(min_length=3, max_length=5)


class SaidaBateriaMultiplaEscolha(BaseModel):
    banca: Literal['fgv', 'fcc', 'vunesp']
    foco_resumido: str = Field(min_length=10, max_length=200)
    questoes: list[QuestaoMultiplaEscolha] = Field(min_length=3, max_length=5)
```

**Validador determinístico pós-geração (`validar_bateria_treino`):**
1. Em `SaidaBateriaMultiplaEscolha`, valida que as 5 letras `A`–`E` são únicas e em ordem.
2. Reaplica `RE_ALUCINACAO_VINCULANTE` da S5: se `ctx.vinculante == False`, bloqueia qualquer questão/comentário que afirme efeito vinculante *erga omnes*.
3. Se houver `marcos_emenda` posteriores ao julgado, injeta aviso determinístico de atenção sobre Emenda Constitucional.
4. Anexa rodapé fixo de transparência (`Questões inéditas geradas por IA para treino exclusivamente a partir do registro oficial`).

**Cache, cotas e rotas:**
- **Cache compartilhado Firestore:** `questoes_ia/{dispositivo_id}__{julgado_id}__{banca}__v1` (ou `{dispositivo_id}__dispositivo__{banca}__v1`), com `hash_fonte`. Reabrir bateria já desbloqueada no mês não consome nova cota; o 2º candidato recebe do cache em `< 50 ms` (**US$ 0,00** de inferência).
- **Subcoleção privada LGPD:** `usuarios/{uid}/erros_treino/{erro_id}`.
- **Rotas:** `POST /api/ia/treinar`, `POST /api/ia/treinar/reportar`, `POST /api/conta/treino/responder`, `GET /conta/erros` e `PATCH /api/conta/erros/<erro_id>`.

### 4.3. Evolução de "Entenda melhor com IA" (`v2` — Modo Prova) e Síntese Panorâmica
- **Explicação `v2` (`schema_explicacao.py`):** adicionar `regra_e_excecao` (máx. 320 chars), `pegadinhas_de_banca` (1 a 3 itens, máx. 200 chars cada) e `resumo_vespera` (máx. 160 chars), mantendo convivência limpa de cache `v1` → `v2`.
- **Síntese Panorâmica do Dispositivo (`POST /api/ia/panorama`):** acionada no topo da timeline quando houver 2+ julgados, gerando `SaidaPanoramaDispositivo` (*Entendimento atual dominante*, *Evolução jurisprudencial e impacto de ECs*, *Principais precedentes obrigatórios* citando apenas IDs reais recebidos e *Pontos mais cobrados em prova*), com cache compartilhado em `panoramas_ia/{dispositivo_id}__v1`.

### 4.4. Pré-aquecimento via Vertex AI Batch API (antecipado para a S9)
- Script administrativo `python -m constituicao.ia.preaquecer_cache --escopo vinculantes --bancas cebraspe,fgv`:
  - Gera JSONL para todos os dispositivos com Súmula Vinculante ou Tema de Repercussão Geral;
  - Executa via **Batch Prediction da Vertex AI** (~50% de desconto por token);
  - Para baterias de questões pré-aquecidas, executa **passada de verificação crítica** (conferindo coerência entre enunciado, gabarito e texto oficial) + validadores determinísticos antes de popular `explicacoes_ia` e `questoes_ia`.

---

## 5. Etapa S10 — Retenção e Descoberta: Flashcards SM-2/Anki e Busca Semântica Híbrida

### 5.1. Flashcards dos Grifos/Dispositivos + SM-2 + Exportação Anki
- **Geração (`POST /api/ia/flashcards`):** acionável a partir de dispositivo, julgado ou **grifos (`marcacoes`)** da S6.2, gerando 3 a 5 cards (`frente`, `verso`, `tipo`: `pergunta_resposta` | `omissao_cloze`). **Sujeita à cota mensal atômica `cota_flashcards_mensal`** em `usuarios/{uid}/uso_ia/{YYYY-MM}` (e estorno em caso de falha).
- **Persistência (`usuarios/{uid}/flashcards/{card_id}`):** parâmetros SM-2 (`facilidade=2.5`, `intervalo_dias=0`, `repeticoes=0`, `proxima_revisao_em`), `dispositivo_slug`, `julgado_id`, `caderno_id`.
- **Fila de revisão (`/conta/revisao-flashcards`):** botões `Errei (1d)`, `Difícil`, `Bom`, `Fácil` aplicando **SM-2** puro em Python (`POST /api/conta/flashcards/<id>/revisar`), sem custo de IA.
- **Exportação Anki (`GET /api/conta/flashcards/exportar-anki?caderno_id=...`):** CSV UTF-8 (com BOM opcional) pronto para Anki (`Frente;Verso;Tags`), preservando sintaxe `{{c1::...}}` em omissões.

### 5.2. Busca Semântica Híbrida (Casos Concretos + FTS5)
A base possui ~13.061 textos curtos (`3.581 dispositivos + 9.480 registros jurisprudenciais`), dispensando banco vetorial externo caro:
1. **Geração offline de embeddings (`src/constituicao/embeddings.py`):**
   - Modelo configurável via `IA_MODELO_EMBEDDING` (verificar modelo vigente da Vertex AI no momento da implementação, ex.: `gemini-embedding-001` com `output_dimensionality=768`), normalizados L2 em `float16`.
   - **Contexto hierárquico obrigatório:** o texto embeddado de incisos, parágrafos e alíneas **deve concatenar `Título + Capítulo + Caput do Artigo + Texto do Dispositivo`** para evitar perda semântica em trechos curtos.
   - Empacotado em `cf-stf-embeddings.npz` (~20 MB, read-only, versionado no GCS) e carregado com `preload_app` no Gunicorn após validação de memória RAM e *cold start* no Cloud Run.
2. **Busca Híbrida com *Reciprocal Rank Fusion (RRF)*:**
   - Busca FTS5 em `GET /api/busca` continua **100% pública, anônima e ilimitada** (latência local, zero chamada externa).
   - O parâmetro `modo=hibrido` (para consultas em linguagem natural / caso concreto com 3+ palavras) **exige conta autenticada** e consome `cota_busca_semantica_mensal` em `uso_ia/{YYYY-MM}` (com cache LRU em memória de 1.000 queries recentes).
   - Combina Top 30 FTS5 + Top 30 vetorial (`numpy` em `< 5 ms`) via `score = 1/(60 + rank_fts) + 1/(60 + rank_vec)`.

---

## 6. Etapa S11 (Condicional) — Camada `Pro+ Aprovação` (Tutor, Discursivas, Governança Dual e Áudio)

> **Gatilho objetivo para iniciar a S11:** só iniciar desenvolvimento após o **Pro Concurseiro** estar em produção com Stripe Live, base pagante validada e custo unitário médio das operações da S9–S10 medido em `/admin/ia`.

### 6.1. Tutor Tira-Dúvidas Multi-turno no Leitor (`POST /api/ia/tutor`)
- **UX:** gaveta lateral discreta aberta dentro do menu `IA · Estudar`, com 4 chips de prompt rápido (*"Dê um exemplo prático"*, *"Qual a pegadinha aqui?"*, *"Compare com o artigo remetido"*, *"Resumo em 3 tópicos"*).
- **Contexto fechado (Grounding):** injeta no *system context* texto do dispositivo, `marcos_emenda`, julgados vinculantes, `remissoes_internas` e `conexoes_stf` (SQLite v4). Proibido citar julgados fora do contexto; referências internas sempre no formato `/cf/<slug>`.
- **Limites de proteção de margem:** `usuarios/{uid}/sessoes_tutor/{sessao_id}` (TTL de 30 dias), máximo de **8 turnos por sessão**, entrada de até `800 caracteres` por turno, janela controlada de histórico e cota mensal `cota_tutor_mensal` (padrão `40/mês` no Pro+).

### 6.2. Corretor de Discursivas com Espelho Verificável (`POST /api/ia/discursiva/*`)
1. `POST /api/ia/discursiva/gerar`: a partir de um dispositivo ou Caderno + banca (`cebraspe`, `fgv`, `fcc`, `magistratura_enam`), gera caso prático com 2 a 3 subitens (`a`, `b`, `c`) e grava **espelho estruturado em itens verificáveis com pesos** em `usuarios/{uid}/discursivas/{disc_id}`.
2. `POST /api/ia/discursiva/corrigir`: recebe resposta dissertativa (até `4.500 caracteres`) e avalia contra o checklist do espelho + contexto SQLite (`gemini-4-hydrogen`, `thinking_level="MEDIUM"`), retornando `SaidaCorrecaoDiscursiva` (`nota_total`, detalhamento por item do espelho, `pontos_acertados`, `lacunas_ou_erros`, `sugestoes_de_melhoria` e `resposta_modelo`). Cota padrão: `10/mês` no Pro+.

### 6.3. Governança Dual de Custos em `/admin/ia`
Dois *circuit breakers* independentes configuráveis via env vars no Cloud Run:
1. `IA_LIMITE_GLOBAL_COMPARTILHADA_MES` (ex.: `5000` gerações inéditas/mês — *cache hits* nunca são bloqueados).
2. `IA_LIMITE_GLOBAL_DEDICADA_MES` (ex.: `1500` operações/mês para flashcards de grifos, tutor, discursivas e áudios privados).
3. Telemetria em `ia_metricas_mensais/{YYYY-MM}` discriminada por `tipo_operacao` (`explicacao`, `treino`, `panorama`, `flashcards`, `tutor`, `discursiva`, `embedding`, `tts`), exibindo **custo estimado em BRL/USD**, taxa de *cache hit* e consumo médio por assinante ativo.

### 6.4. Subetapa Opcional `S11.2` — Áudios Curtos de Revisão (TTS Neural + GCS Isolado)
- **Fase 1 (compartilhada — Pro e Pro+):** CLI/Job gera roteiro enxuto (350–600 palavras, ~3–4 min) e MP3 via **Google Cloud Text-to-Speech (`pt-BR`)** para Súmulas Vinculantes e **Radar Semanal do Supremo**, com player `<audio>` nativo (`1.0×`–`2.0×`) 100% compatível com CSP.
- **Fase 2 (personalizada — somente se validada demanda):** `POST /api/ia/audio-caderno` (cota `5/mês` no Pro+).
- **Isolamento de storage (LGPD):** áudios privados **não devem ser gravados no bucket de backups do SQLite** (`gs://constituicao-e-o-supremo-backups`). Usar bucket dedicado de mídia com regra de *lifecycle* (ex.: expiração automática em 90 dias), remoção imediata em `POST /api/conta/excluir` e entrega via *Signed URL* curta ou proxy autenticado.

---

## 7. Modelagem de Dados (Firestore) e Conformidade LGPD

| Caminho | Tipo | Finalidade |
|---|---|---|
| `questoes_ia/{disp}__{julg}__{banca}__v1` | Cache global | Baterias de questões por banca invalidadas por `hash_fonte` |
| `questoes_ia_reportes/{reporte_id}` | Moderação | Reportes de possível erro em questões para fila `/admin/ia` |
| `panoramas_ia/{disp}__v1` | Cache global | Síntese panorâmica da jurisprudência do dispositivo |
| `audios_ia/{chave}` | Cache global | Metadados + caminho GCS de áudios compartilhados *(S11.2)* |
| `usuarios/{uid}/erros_treino/{erro_id}` | Privado LGPD | Caderno de Erros automático das questões erradas |
| `usuarios/{uid}/flashcards/{card_id}` | Privado LGPD | Flashcards gerados + parâmetros SM-2 (`proxima_revisao_em`) |
| `usuarios/{uid}/sessoes_tutor/{sessao_id}` | Privado LGPD | Histórico multi-turno do Tutor no leitor *(S11)* |
| `usuarios/{uid}/discursivas/{disc_id}` | Privado LGPD | Enunciados, respostas do aluno, espelhos e notas *(S11)* |
| `usuarios/{uid}/uso_ia/{YYYY-MM}` | Privado | Contadores atômicos separados (`explicacoes`, `treinos`, `panoramas`, `flashcards`, `busca_semantica`, `tutor`, `discursivas`, `audios`) |

- **`firestore.rules`:** manter **default-deny** para escrita direta do cliente em todas as novas coleções (toda escrita exclusivamente via backend `firebase-admin`).
- **LGPD:** atualizar `GET /api/conta/exportar-lgpd` e `POST /api/conta/excluir` a cada etapa para incluir as novas subcoleções e eventuais arquivos privados no GCS.

---

## 8. Estrutura de Arquivos Prevista

```text
src/constituicao/
├── ia/
│   ├── schema_explicacao.py      # Evolução v2 (regra_e_excecao, pegadinhas_de_banca, resumo_vespera) (S9)
│   ├── schema_treino.py          # Schemas separados C/E e Múltipla Escolha + validador determinístico (S9)
│   ├── servico_treino.py         # Cache questoes_ia + débito atômico + erros + reportes (S9)
│   ├── schema_estudo_ia.py       # Schemas de Panorama (S9), Flashcards (S10) e Discursiva (S11)
│   ├── servico_estudo_ia.py      # Panorama (S9), Flashcards SM-2/Anki (S10), Tutor e Discursiva (S11)
│   ├── preaquecer_cache.py       # CLI Batch API Vertex AI + verificação crítica (S9)
│   ├── servico_audio.py          # Roteiro Gemini + Cloud TTS + GCS dedicado (S11.2)
│   └── rotas_ia.py               # Endpoints /api/ia/treinar, /panorama, /flashcards, /tutor, /discursiva/*
├── embeddings.py                 # Geração offline (com caput/hierarquia) + RRF híbrido com FTS5 (S10)
├── contas/
│   └── trilhas_curadas.py        # Catálogo curado de trilhas por área de concurso (S8)
└── static/js/
    ├── lacunas.js                # Modo Lacunas determinístico client-side (S8)
    ├── treino_leitor.js          # UI inline "Treinar" por banca + feedback + Caderno de Erros + Reportar (S9)
    └── tutor_leitor.js           # Gaveta lateral do Tutor multi-turno e player de áudio (S11)
```

---

## 9. Roadmap de Execução e Critérios de Aceite (`S8`–`S11`)

Cada etapa segue a governança do projeto ([AGENTS.md](../AGENTS.md)): branch própria a partir de `main`, TDD offline (`RepositorioMemoria` + mocks determinísticos de Vertex AI/Stripe), `ruff check`, `ruff format --check` e Playwright E2E em `1440×920`, `768×1024` e `360×800`.

| Etapa | Branch sugerida | Entregáveis verificáveis | Critério de aceite principal |
|---|---|---|---|
| **S8 — Quick Wins Concursos (IA = US$ 0)** | `feat/s8-concursos-lacunas-trilhas` | Prévia interativa na capa `/`, `planos.html` alinhado a concursos, `lacunas.js`, filtro *Foco Prova*, linha divisória de EC, trilhas clonáveis e alerta pós-revisão S6 | `/cf/<slug>` segue `200 OK` sem `Set-Cookie` (ADR-0006); Modo Lacunas preserva HTML interno; clonagem respeita limites de plano; Playwright sem overflow em `360px` |
| **S9 — IA Compartilhada (Treino + v2 + Panorama + Batch)** | `feat/s9-ia-treino-bancas-panorama` | Menu agrupado `IA · Estudar`, `schema_treino.py` (C/E e Múltipla Escolha separados), cache `questoes_ia`, `/conta/erros`, botão *Reportar erro*, Explicação `v2`, `POST /api/ia/panorama` e CLI `preaquecer_cache.py` (Batch) | Validador rejeita alucinação vinculante e gabarito/alternativas inválidas; 2º acesso usa cache (`0` chamadas Vertex AI); reporte visível em `/admin/ia`; convivência `v1`/`v2` limpa |
| **S10 — Flashcards SM-2/Anki + Busca Semântica Híbrida** | `feat/s10-flashcards-anki-busca-hibrida` | Geração de flashcards com cota mensal atômica, `/conta/revisao-flashcards` (SM-2), exportação CSV Anki, pipeline `embeddings.py` (com contexto de caput) + `.npz` + fusão RRF autenticada em `/api/busca` | Cota `cota_flashcards_mensal` bloqueia excesso com estorno em falha; SM-2 testado deterministicamente; CSV Anki abre com acentuação UTF-8; FTS5 anônima mantém latência local sem chamada externa |
| **S11 — Tier `Pro+` (condicional à tração do Pro)** | `feat/s11-pro-plus-tutor-discursivas` | Preços `pro_plus_*` no Stripe, Tutor contextual (`40/mês`, `8 turnos`), Corretor de Discursivas (`10/mês`, checklist verificável), governança dual em `/admin/ia` e opcional `S11.2` (TTS em bucket isolado) | RBAC bloqueia Pro+ para Gratuito/Pro; exclusão LGPD apaga sessões, discursivas e mídia privada; *circuit breakers* compartilhado e dedicado testados separadamente |
