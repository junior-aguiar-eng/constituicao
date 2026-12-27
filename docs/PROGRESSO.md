# Progresso — Constituição e o Supremo

**Atualizado em:** 26/12/2026
**Branch de referência:** `refactor/onda3-frontend-css-js` (sobre `main` `7790487`, PR #66 integrado)

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância (Revisão Editorial `/revisao` + Conector MCP):** integrada na `main` via PR #4 (`add8783`).
- **E5 — Enriquecimento Jurídico e Publicação (Marcos de EC + Link Rot + Backup + WSGI):** integrada na `main` via PR #5 (`d960437`).
- **Hardening pré-produção (SEO + CDN + ProxyFix + Persistência GCS):** integrada na `main` via PR #6 (`448e5b7`).
- **P1 — Empacotamento e automação Google Cloud + Firebase Hosting:** integrada na `main` via PR #7 (`b3607a1`) + correção de `stderr`/pipeline no Windows PowerShell 5.1 integrada via PR #8 (`b133a09`).
- **P2 — Provisionamento Google Cloud concluído:**
  - Projeto dedicado `constituicao-e-o-supremo` (`128559612245`) vinculado à conta de faturamento e ao Firebase Hosting, com orçamento mensal configurado (`Constituicao e o Supremo - Alerta Mensal`, alertas em 50%, 90% e 100%).
  - Conta de serviço de menor privilégio `constituicao-run`, Artifact Registry (`southamerica-east1`), bucket GCS privado versionado (`gs://constituicao-e-o-supremo-backups`) e segredos `CONSTITUICAO_SECRET_KEY` e `CONSTITUICAO_REVISAO_TOKEN` no Secret Manager.
- **P3 — Primeira publicação no ar e verificada:**
  - Snapshot SQLite (`schema v2/2`, SHA-256 `f407c4057c9d…`) enviado ao GCS; imagem construída via Cloud Build (`southamerica-east1-docker.pkg.dev/constituicao-e-o-supremo/constituicao/constituicao-e-o-supremo:b3607a1-20261214160934`).
  - Cloud Run (`southamerica-east1`, revisão `constituicao-e-o-supremo-00001-vmf`) e Firebase Hosting (`https://constituicao-e-o-supremo.web.app`) publicados com **12/12 smoke checks aprovados** (`/saude`, `/robots.txt`, `/sitemap.xml`, `/titulo/titulo-1`, `/cf/art-5-inc-lv`, `/revisao` → `302 /revisao/entrar`).
- **P4 — Domínio personalizado e HTTPS ativos:** `constituicaoeosupremo.com.br` (`A 199.36.158.100`) e `www.constituicaoeosupremo.com.br` (`CNAME constituicao-e-o-supremo.web.app`) propagados e servindo TLS 1.3 com certificados válidos Google Trust Services WR3 (`14/12/2026` a `14/03/2027`), HSTS ativo (`max-age=31536000; includeSubDomains`) e zero conteúdo misto (`http://`).
- **Frentes C1–C3 — Prontidão comercial, SEO técnico e crescimento ([PLANO_COMERCIAL.md](PLANO_COMERCIAL.md)):**
  - **C1 (SEO Técnico, SSR e Hardening):** renderização SSR da linha do tempo inline em `/cf/<slug>` (com marcos de EC e divergências de data) hidratada sem duplicação, `history.pushState`/`popstate`, `document.title` dinâmico, *cache busting* SHA-256 para assets estáticos, `/favicon.ico` + ícones PNG + `og-card.png` (1200×630), JSON-LD (`WebSite`, `BreadcrumbList`, `Legislation`), HSTS em produção, proteção contra força bruta (`429`) em `/revisao/entrar`, trava/isolamento de temporários GCS e aviso explícito na UI/API em caso de falha de sync GCS.
  - **C2 (Institucional LGPD, Índices Orgânicos e Viralidade):** páginas institucionais (`/sobre`, `/privacidade`, `/termos`, `/contato`), hubs de busca orgânica (`/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`) integrados ao `sitemap.xml`, botões "Copiar citação" (padrão forense) e "Copiar link", além de `@media print` para impressão/PDF limpa.
  - **C3 (Vigilância Viva, Capa Editorial e Base Comercial):** `scripts/executar_vigilancia_cloud.sh` + suporte a Cloud Run Job (`-AtualizarJobVigilancia`), capa editorial na raiz `/` com busca FTS5, atalho *"Continuar de onde parou"*, grade dos 11 Títulos, dispositivos mais consultados, suporte opcional via env vars para o *Radar Semanal do Supremo* e telemetria *privacy-first* (com CSP dinâmico estrito), e [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md).
- **S0 — Fundação SaaS Pro (`Firebase Auth + Firestore + Stripe + Vertex AI`, ver [PLANO_SAAS_PRO.md](PLANO_SAAS_PRO.md)):**
  - Dependências congeladas em `pyproject.toml`/`uv.lock` (`firebase-admin`, `stripe`, `google-genai`).
  - Modelos de domínio e regras de negócio em `src/constituicao/contas/modelos.py` (`Usuario`, `DireitosPlano`, `ResumoUsoIA` com saldo/%/reset, `Favorito`, `Nota`, `Alerta`, `OrgB2B`, `EventoStripe`, `RegistroAuditoriaAdmin`, `ExplicacaoIACache`).
  - Repositório desacoplado (`RepositorioContas`) com `RepositorioMemoria` (testes CI determinísticos) e `RepositorioFirestore` (transações atômicas de cota IA, idempotência Stripe e *circuit breaker* mensal).
  - `firestore.rules` (autoria `firestore-rules-author`, default-deny + bloqueio total de escrita direta do cliente), `firestore.indexes.json`, bloco `firestore` no `firebase.json`, CLI `python -m constituicao.contas promover-owner` e suporte `-HabilitarSaaS` em `scripts/setup_gcp.ps1`.
- **S1 — Autenticação Firebase Auth, Sessão `__session`, CSP Escopado e Unificação `/revisao`:**
  - `src/constituicao/contas/auth_firebase.py`: verificação criptográfica de `idToken` e `Session Cookie` (`check_revoked=True`), `ProvedorAuthFirebaseReal` + `ProvedorAuthMemoria` (CI sem rede) e sincronização de contas no primeiro login (`termos_aceitos_em`, `lgpd_radar_optin`, preservação de papéis).
  - `src/constituicao/contas/rotas_conta.py`, `templates/auth_conta.html` e `static/js/auth.js`: rotas `/entrar`, `/criar-conta`, `/recuperar-senha`, `POST /api/auth/sessao` (com defesa anti-CSRF `X-Requested-With`), `POST /api/auth/sair` (CSRF + revogação opcional) e `GET /api/conta/me` (retornando `usuario`, `direitos` e `uso_ia` com saldo/%/reset, sem `Set-Cookie` quando anônimo).
  - Unificação RBAC de `/revisao` e `/api/revisao/*` aceitando contas Firebase com Custom Claim `role in ('editor', 'owner')` (bloqueando `leitor` com `403`, mantendo `Bearer` e token legado compatíveis) e CSP ampliado para Firebase Auth/Google Sign-In exclusivamente nas telas de autenticação.
- **S2 — Cobrança Stripe (Checkout Cartão/Pix Anual, Customer Portal, Webhooks HMAC e `/planos`):**
  - `src/constituicao/billing/stripe_client.py`: `ProvedorStripeReal` (SDK `stripe` v14) + `ProvedorStripeMemoria` (HMAC-SHA256 real em CI), `ConfigPlanosStripe` (`pro_mensal`, `pro_anual` via `subscription`, `pro_pix_anual` passe pré-pago 365 dias via `payment`/`pix`), `ServicoBillingStripe` com idempotência transacional em `stripe_eventos/{event_id}`, carência de 3 dias em `invoice.payment_failed` e `reconciliar_assinatura_usuario`.
  - `src/constituicao/billing/rotas_billing.py`, `templates/planos.html`, `templates/planos_retorno.html` e `static/js/planos.js`: `/planos` pública e cacheável (incluída no `sitemap.xml`), `/planos/sucesso`, `/planos/cancelado`, `POST /api/billing/checkout`, `POST /api/billing/portal` e `POST /api/billing/webhook`.
- **S3 — Painel do Usuário (`/conta`), Recursos Pro, Alertas e Direitos LGPD:**
  - `src/constituicao/contas/rotas_painel_conta.py`, `templates/conta.html`, `templates/dossie_impressao.html`, `static/js/conta.js` e `static/js/conta_leitor.js`: painel autenticado `/conta` (cartão de assinatura + **Uso de IA no mês** com saldo, barra de progresso, data exata de reset e histórico de julgados desbloqueados), `/conta/favoritos` (limite de 10 no Gratuito, ilimitado no Pro), `/conta/notas` (Markdown por dispositivo no Pro), `/conta/alertas` (até 50 alertas no Pro) e `/conta/privacidade` (preferências, exportação LGPD JSON e exclusão definitiva cancelando Stripe + Firestore + Firebase Auth).
  - Filtros avançados Pro na timeline (`relator`, `orgao`, `ano_min`, `ano_max`, `pos_ec`) mantendo `/api/dispositivos/<id>/timeline` 100% pública/cacheável quando chamada sem filtros Pro, exportação de dossiê em Markdown e HTML/PDF, hidratação discreta no leitor sem afetar cache CDN e disparo de alertas pós-aprovação editorial (`src/constituicao/contas/servicos_conta.py`).
- **S4 — Painel do Proprietário (`/admin`), Gestão B2B, Monitor Stripe, Governança de IA e Auditoria:**
  - `src/constituicao/admin/rotas_admin.py`, `templates/admin.html` e `static/js/admin.js`: RBAC estrito por Custom Claim `role == 'owner'` (bloqueando `leitor`/`editor` com `403` e anônimos com `302`/`401`), `Cache-Control: private, no-store` e CSRF obrigatório em mutações.
  - Módulos `/admin` (KPIs comerciais, MRR estimado, distribuição por plano, fila `/revisao` e *circuit breaker* de IA), `/admin/usuarios` e `/admin/usuarios/<uid>` (cortesia Pro, revogação manual, cota extra de IA por competência, alteração `leitor` ↔ `editor` com Custom Claims e reconciliação Stripe), `/admin/b2b` (organizações e controle de limite de assentos), `/admin/pagamentos` (eventos `stripe_eventos` + reconciliação por `stripe_customer_id`), `/admin/ia` (métricas e invalidação de cache) e `/admin/auditoria` (trilha imutável com `motivo` obrigatório e snapshots `antes`/`depois`).
  - Runbook operacional SaaS Pro documentado em [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md).
- **S5 — "Entenda melhor com IA" (Vertex AI `gemini-4-hydrogen`, Ficha Técnica Determinística, Cache e Cotas):**
  - [ADR-0005](adr/0005-explicacao-didatica-ia-auxiliar-gemini.md) formalizando a fronteira estrita com a [ADR-0002](adr/0002-vigilancia-deterministica-sem-triagem-ia.md).
  - `src/constituicao/ia/schema_explicacao.py`: ficha técnica 100% determinística vinda do SQLite (Tribunal STF, Classe, Órgão, Relatoria, Datas, Tema RG, Força do Precedente e Dispositivo), schema Pydantic de 6 seções didáticas (*O que foi decidido*, *Controvérsia constitucional*, *Tese firmada e fundamentos centrais*, *Impacto neste dispositivo da CF/88*, *Na prática e em provas* e *Pontos de atenção*), `gerar_hash_fonte` completo e validador anti-alucinação com avisos determinísticos (pré-EC, não vinculante, divergência de data) + rodapé fixo de transparência.
  - `src/constituicao/ia/cliente_gemini.py`, `servico_explicacao.py` e `rotas_ia.py`: cliente oficial Vertex AI (`google-genai`, `vertexai=True`, `location='global'`, `gemini-4-hydrogen`, *thinking* controlado e telemetria de tokens) + `ClienteGeminiMemoria` para CI, cache compartilhado em `explicacoes_ia`, débito atômico de cota (`5`/`150`/`300` + reabertura gratuita no mês + estorno em erro), *circuit breaker* mensal padrão `800` preservando *cache hits* e `POST /api/ia/explicar`.
  - Integração do botão **`Entenda melhor com IA`** em `.tl-ficha` via `conta_leitor.js` (exibindo saldo restante, data exata de reset `01/MM/AAAA`, reabertura gratuita e selo `IA · Auxiliar`) preservando 100% do HTML cacheável público.

## Depuração local da S5 em 14/12/2026

- A `main` local e a do GitHub apontavam para `3c1d445`. A S5 estava na branch local, sem PR aberta.
- A reserva global ocorre antes da chamada ao provedor. Respostas inválidas com consumo informado entram no total de tokens. Falhas na entrega estornam apenas o novo débito do usuário, inclusive quando falha a gravação do cache ou de suas métricas.
- O hash do cache considera todo o contexto da ficha. A validação também cobre os pontos de atenção. A grade da ficha se adapta ao espaço disponível em telas estreitas.
- A ficha usa o título oficial do cartão para evitar duplicação da classe processual.
- Ruff e 75 testes passaram no Python 3.12 e no 3.14. O Playwright validou a abertura da explicação em 1440, 768 e 360 px sem rolagem horizontal. A PR #18 foi integrada à `main` em `9d02003`.

## Homologação com serviços reais em 14/12/2026

- O app web foi registrado no projeto `constituicao-e-o-supremo`. Firebase Auth está ativo para e-mail/senha e Google, com o domínio principal autorizado. O login por e-mail no navegador abriu `/conta` na aplicação local. A autenticação interativa via Google continua pendente.
- Firestore Native foi criado em `southamerica-east1`. Os cinco índices estão prontos. As regras publicadas coincidem com `firestore.rules` e a leitura anônima de um documento de usuário retornou 403.
- A aplicação local usou Firebase Auth, Firestore e Vertex AI reais, com registros isolados e credenciais locais. A primeira geração truncou o JSON ao atingir 1.200 tokens e houve estorno. Com teto de 6.144 e nível `LOW`, a segunda gerou as seis seções e a reabertura usou o cache. Houve um único débito. As contas e os registros temporários foram removidos.
- Na área restrita da Stripe, foram criados o produto Pro e três preços em BRL, sem Stripe Tax. As chaves de consulta são `cf_pro_mensal`, `cf_pro_anual` e `cf_pro_pix_anual`. O Checkout aceitou as três modalidades após incluir a atualização de nome e endereço de cobrança para clientes existentes.
- As assinaturas criadas pela API com cartão de teste geraram faturas pagas de R$ 29,90 e R$ 249. A mensal foi cancelada pela API. O Portal confirmou o cancelamento da renovação anual, com vigência até 14/12/2027. O Checkout Pix de R$ 249 foi concluído pelo simulador da Stripe e voltou com `payment_status=paid`.
- A confirmação do webhook e a atualização da assinatura agora são gravadas na mesma transação Firestore. O teste de regressão reproduziu uma falha antes da confirmação e verificou que a reentrega libera somente um passe de 365 dias. A suíte passou com 81 testes no Python 3.12.

### Webhooks da Stripe em 14/12/2026

- A Stripe CLI 1.56.3, vinculada exclusivamente à área restrita, encaminhou eventos da sandbox a `POST /api/billing/webhook` na aplicação Flask local. A verificação usou o SDK Stripe com o segredo do listener. As contas e os eventos ficaram em uma subcoleção isolada de homologação no Firestore.
- Seis tipos receberam HTTP 200 e status `ok`. A assinatura mensal gerou `customer.subscription.created`, `invoice.payment_succeeded`, `customer.subscription.updated` e `customer.subscription.deleted`. O Pix de R$ 249 gerou `checkout.session.completed` e um passe de 365 dias. A simulação de `invoice.payment_failed` pela CLI registrou carência de três dias.
- Para cada tipo, o reenvio local do corpo e da assinatura originais retornou HTTP 200 com `duplicado`. A alteração do corpo com a mesma assinatura retornou HTTP 400. A coleção tinha seis eventos ao final. O listener foi encerrado e os registros temporários do Firestore foram removidos.
- O Pix do simulador confirmou o pagamento no evento de conclusão. Os eventos `checkout.session.async_payment_succeeded` e `checkout.session.async_payment_failed` tiveram cobertura local com assinatura de teste. O procedimento está na [seção 8.1 do guia de operação](DEPLOY_E_OPERACAO.md).
- Antes do deploy desta branch, o Cloud Run estava na revisão `constituicao-e-o-supremo-00001-vmf`. O domínio principal respondeu 200 em `/saude` e 404 em `/planos` e `/api/conta/me`.

### Preparação para publicação

- A publicação prevê Firebase Auth, Firestore e Vertex AI com o limite global de 800 gerações por mês. A Stripe permanece restrita à sandbox, sem credenciais de cobrança no serviço público.
- Sem Stripe configurada, a página de planos mantém o cadastro gratuito e informa a indisponibilidade das assinaturas. O painel aponta para os detalhes dos planos. A atualização do serviço preserva variáveis e segredos adicionais do Cloud Run.
- Com o teste de indisponibilidade do Checkout, a suíte local passou com 82 testes no Python 3.12.

### Hardening, publicação SaaS e ajustes pós-deploy em 15–16/12/2026

- **PR #20 (`f503f70` — Hardening pós-homologação):**
  - **Webhooks Stripe resilientes e sem *lost update*:** TTL de 5 minutos para locks `processando` em `stripe_eventos`, aplicação parcial apenas dos campos alterados na transação (com cálculo aditivo do passe Pix dentro da transação), prefixo `checkout:` restrito a `pro_pix_anual` e fallback de `current_period_end` no item da assinatura para preços legados na API Basil.
  - **UI/API granular de cobrança:** `planos_disponiveis()` condiciona cada botão de checkout em `/planos` ao respectivo `STRIPE_PRICE_PRO_*`, `tem_portal_stripe` permanece independente de preços de venda e `/api/conta/me` expõe `billing_habilitado`.
  - **Vertex AI e deploy:** `ClienteGeminiVertex` normaliza nomes de modelo com path completo, aceita `IA_THINKING_LEVEL` e `IA_MAX_OUTPUT_TOKENS` via ambiente e reporta `finish_reason` em falhas de schema; `scripts/publicar_gcp.ps1` usa `--update-env-vars` também no job de vigilância e inclui smoke checks para `/planos`, `/entrar` e `/api/conta/me`.
- **PR #21 (`f3b02fb` — Direitos `owner` e navegação global):**
  - `calcular_direitos_plano` concede acesso Pro automático (`eh_pro=True`, 150 consultas/mês de IA, notas, alertas e filtros avançados) para `papel == 'owner'`, com rótulo `Plano Pro (Proprietário)` / `Ativo (Proprietário)` em `/conta` quando sem assinatura paga.
  - `conta_leitor.js` incluído em `inicio.html`, `indices.html`, `planos.html` e `pagina_editorial.html`, mantendo o link `Minha conta` / `Entrar` em todas as páginas públicas sem quebrar o cache CDN do HTML.
- **PR #22 (`0aba1ef` — Navegação sem flicker):**
  - Hidratação imediata do link `Minha conta` / `Entrar` via `sessionStorage` (`cf_nav_conta_estado`) antes do `fetch('/api/conta/me')`, sincronizada no login (`auth.js`), logout e exclusão (`conta.js`).
- **PR #24 (`c277c34`) e PR #25 (`9bf40aa`) — Refinamento editorial do cabeçalho e hero arquitetônico no login:**
  - Cabeçalho `.topo` atualizado com filete superior de 3px em verde institucional, superfície branca translúcida, hover suave nos links e acabamento de botão editorial em `Minha conta` / `Entrar`.
  - Telas de autenticação (`/entrar`, `/criar-conta`, `/recuperar-senha`) em grade ampla (`max-width: 92rem`) sobre background full-bleed verde institucional com SVG vetorial sutil inspirado na colunata do STF (validado visualmente em Chrome DevTools em `1920×1080`, `1440×920` e `360×800`).
- **PR #27 (`bd43027`) e [ADR-0006](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md) — Modelo híbrido e expulsão no logout:**
  - Vitrine pública cacheável (`/`, `/planos`, `/sobre`, `/privacidade`, `/termos`, `/contato`, `/sitemap.xml`) e área do leitor (`/titulo/*`, `/cf/*`, índices e busca) protegida por conta gratuita quando o Firebase Auth está ativo (`302 /entrar?proximo=...` em HTML e `401` nas APIs).
  - Logout em `conta.js` redireciona via `window.location.replace('/entrar?saiu=1')` com confirmação explícita de saída.
- **PR #28 (`bd5dbeb`) — Redesign editorial e logo Colunata do STF:**
  - Fontes contemporâneas self-hosted em `static/fonts/` (**Inter** + **Source Serif 4**, `.woff2` variable), paleta mais luminosa (`#fafaf8` + `#0f4c3a` + `#9a6922`), novo símbolo jurídico da Colunata do STF centralizado em `templates/_marca.html` e CTA `Minha conta` / `Entrar` ancorado à extrema direita do cabeçalho (inclusive em mobile 360px).
- **PR #29 (`b8e5301`) — Vigilância semanal automática na nuvem ativa e validada:**
  - Consultas de `sentinela_stf.py` e `radar_processos.py` adaptadas ao Elasticsearch DSL real de `jurisprudencia.stf.jus.br/api/search/search` (`documental_legislacao_citada_texto`, `result.hits.hits`).
  - Cloud Run Job `constituicao-e-o-supremo-vigilancia` (`southamerica-east1`) e Cloud Scheduler `constituicao-vigilancia-semanal` (`0 6 * * 1`, `America/Sao_Paulo`, `ENABLED`) provisionados e validados com execução real (`constituicao-e-o-supremo-vigilancia-n9dgh`, `exit 0`, 75 acórdãos coletados, cursor `2026-12-04` e snapshot sincronizado ao GCS `sha256=7eef6579bd5e…`).
- **Publicação em produção concluída:**
  - Cloud Run revisão `constituicao-e-o-supremo-00011-s9f` (`southamerica-east1`) e Firebase Hosting publicados com **88 testes** (`unittest`), `ruff check`, `ruff format --check` e **22/22 smoke checks aprovados**.
  - Produção operando com Firebase Auth, Firestore, Vertex AI e vigilância semanal ativos (`auth_habilitado: true`), e cobrança Stripe oculta (`billing_habilitado: false`) até abertura comercial.
- **S6.1 — Bloco de Estudo Ativo: Base + Estudado + Cadernos + Barra Contextual (branch `feat/s6-1-bloco-estudo-base`):**
  - Modelos de domínio (`Marcacao`, `Estudado`, `ItemCaderno`, `Caderno` e limites em `DireitosPlano`), `RepositorioMemoria` e `RepositorioFirestore` (incluindo exclusão LGPD completa), e `firestore.rules` atualizada via subagente `firestore-rules-author`.
  - Rotas Flask `GET /api/conta/leitor-estado` (escopada ao Título ativo), `POST /api/conta/estudados/<slug>`, CRUD de `/api/conta/cadernos*`, páginas `/conta/cadernos` e `/conta/estudados`, e inclusão das 3 novas subcoleções na exportação LGPD (`/api/conta/exportar-lgpd`).
  - Barra contextual sóbria no leitor (`conta_leitor.js` + `app.css`) exibida sob demanda ao clicar no dispositivo (Estudado, Favorito, Nota inline, Cadernos inline + criação rápida e Copiar texto), além de correção de overflow horizontal em 360 px na timeline autenticada.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **96/96 testes `unittest`** e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.
- **S6.2 — Bloco de Estudo Ativo: Motor de Grifos (`grifos.js`) + `/conta/grifos` (branch `feat/s6-2-grifos-marcacoes`):**
  - Rotas Flask `GET/POST /api/conta/marcacoes`, `PATCH/DELETE /api/conta/marcacoes/<id>` (CSRF, validação SQLite, limite de 20 grifos + cor `palha` no Gratuito, ilimitado + 5 cores editoriais no Pro e consolidação de sobreposições via `substituir_ids`) e aba `/conta/grifos`.
  - Motor client-side em JS puro (`static/js/grifos.js`) com ancoragem por offset de `textContent` + fallback por `texto_selecionado` (±300 chars), `TreeWalker(NodeFilter.SHOW_TEXT)` envolvendo apenas nós de texto em `<mark class="cf-grifo">`, limite de 200 palavras (`Intl.Segmenter("pt-BR")`), UI otimista com rollback, popover flutuante de cores/remoção e atalho `G`/`Esc` na barra contextual.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **97/97 testes `unittest`** e **Playwright E2E criando e removendo grifos em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.
- **S6.3 — Bloco de Estudo Ativo: Remissões Internas da CF/88 (`SCHEMA_VERSION = 3`, branch `feat/s6-3-remissoes-internas-cf88`):**
  - Incremento de `SCHEMA_VERSION` (`2 → 3`), tabela somente leitura `remissoes_internas`, parser determinístico `extrair_remissoes_internas` (filtrando leis externas e auto-referências) e migração explícita `v1/v2 → v3` em `db.py` + `ingestao.py`.
  - Consulta read-only `obter_remissoes_dispositivo` e rota `GET /api/dispositivos/<slug>/remissoes` unificando remissões explícitas da CF/88 (`citados` + `citado_por`) e conexões cruzadas via STF (`conexoes_stf`).
  - Painel inline de **Remissões** integrado à barra contextual (`conta_leitor.js` + `app.css`) com salto direto `/cf/<slug>`.
  - Verificação local aprovada: banco local migrado (`v2 → v3`), `ruff check`, `ruff format --check`, **98/98 testes `unittest`** e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.
- **Publicação S6 em produção (PR #33, `055a8c9`):**
  - `firestore.rules` publicada com `marcacoes`, `estudados` e `cadernos`; banco de produção migrado `v2 → v3` preservando `/revisao` e enviado ao GCS (`sha256=e95d96a08fe9…`); Cloud Run (`constituicao-e-o-supremo-00015-vqf`), Cloud Run Job e Firebase Hosting publicados com **22/22 smoke checks aprovados**.
- **S7.1 — UX da Barra Contextual, Prévia Inline de Remissões e Badges/Filtro de Emendas Constitucionais (PR #34, `c2679ad`):**
  - Descoberta intuitiva da barra de estudo: botão discreto **`Estudar`** (`.btn-abrir-estudo`, agrupado em `.cf-no-acoes` com `.btn-timeline` quando existente) visível no hover/foco em desktop e sempre acessível em touch, além de `cursor: pointer`, destaque suave no hover e suporte completo ao `tipo_no = 'item_num'`.
  - Prévia inline de remissões: nova rota read-only `GET /api/dispositivos/<slug>/previa` (`obter_previa_dispositivo` em `consultas.py`) e botão **`Ver texto aqui`** na gaveta de Remissões para expandir o texto do artigo citado sem sair do lugar (com cache em memória e link direto `Ir ao dispositivo ↗`).
  - Marcos de Emenda Constitucional no texto da CF/88: `obter_titulo()` anexa `marcos_emenda` por dispositivo e `total_com_ec` por Título; cada dispositivo alterado exibe selo discreto (`EC 45/2004`, etc.) e o cabeçalho do Título traz o filtro **`Somente alterados por EC`** (`#btn-filtro-ec`).
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **99/99 testes `unittest`** e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** (incluindo expansão inline da prévia de remissão) sem erros nem overflow.
- **S7.2 — Enriquecimento com Espelhos Oficiais do STF (`SCHEMA_VERSION = 4`, branch `feat/s7-2-enriquecimento-espelhos-stf`):**
  - Incremento de `SCHEMA_VERSION` (`3 → 4`), coluna `julgados.relator_acordao` e migração explícita `v1/v2/v3 → v4` em `db.py`.
  - Novo módulo determinístico offline `src/constituicao/enriquecimento_stf.py` (100% idempotente, validação de domínio oficial `*.stf.jus.br`, formatação editorial `Min. ...`) cruzando `busca-espelhos-ac-stf.json`, `alternativas-pdfs-confirmadas-stf.json` e `acordaos-complementares-stf.json`.
  - Banco local `instance/cf-stf.sqlite3` migrado `v3 → v4` e enriquecido: **3.086 julgados casados**, **106 redatores para o acórdão**, **3.046 links oficiais de Acompanhamento processual** e **2.979 links de Inteiro teor (PDF)** adicionados (segunda execução com `0` alterações).
  - Exibição de **`Redator p/ o acórdão`** em `.tl-meta-grid` (SSR `_timeline_ssr.html` + cliente `app.js`), inclusão do redator no filtro `relator` e na busca textual da timeline, e links `Acompanhamento processual ↗` na ficha do julgado.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **99/99 testes `unittest`** e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.
- **S7.3 — Progresso Real por Título e Painel Global da CF/88 (branch `feat/s7-3-progresso-titulos-global`):**
  - `consultas.py`: `listar_secoes()` e `obter_titulo()` passam a expor `total_artigos` por seção (Preâmbulo + 276 artigos + 148 ADCT = 425 unidades principais), além de `obter_artigos_slugs_por_secao()` somente leitura.
  - `rotas_painel_conta.py`: `/api/conta/leitor-estado` retorna `progresso_secao` e `progresso_global`, e `/conta/estudados` calcula o progresso individual de todas as 11 seções.
  - Leitor (`leitor.html`, `conta_leitor.js`, `app.css`): barra sóbria de progresso em tempo real no topo do Título (`<progress>` nativo 100% compatível com CSP `style-src 'self'`, mostrando artigos estudados + subdivisões) e marcador discreto `✓` nos artigos já estudados no sumário lateral esquerdo (`#toc-sublista-ativa`).
  - `/conta/estudados` (`conta.html`): cartão de progresso global na CF/88 + grade responsiva dos 11 Títulos com barras nativas e link direto para continuar estudando cada Título.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, `test_progresso_por_titulo_e_global_s7_3` (99/99 testes rastreados aprovados; única falha local foi `test_fundacao.py` sobre o arquivo não rastreado `docs/PLANO_CONCURSO_IA.md`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros, violações de CSP nem overflow.
- **S7.4 — Meta Diária de Estudo, Cronômetro / Pomodoro Persistente e Ritmo de Estudo (branch `feat/s7-4-meta-cronometro-pomodoro`):**
  - Modelos e persistência (`modelos.py`, `repositorio.py`, `repositorio_firestore.py`): `meta_diaria_minutos` (`5..480`) e `meta_diaria_dispositivos` (`1..100`) em `Usuario`, dataclass `RegistroEstudoDiario` (`usuarios/{uid}/estudo_diario/{YYYY-MM-DD}`), função pura `calcular_ritmo_estudo()` (sequência consecutiva de dias + resumo 7/30 dias), transações Firestore + exclusão e exportação LGPD completas.
  - `firestore.rules` atualizada via subagente especialista `firestore-rules-author` com `match /estudo_diario/{data}` (`allow read: if isOwner(uid); allow write: if false;`).
  - Rotas Flask (`rotas_painel_conta.py`): `GET /api/conta/ritmo-estudo`, `PUT /api/conta/meta-estudo` (CSRF), `POST /api/conta/sessoes-estudo` (CSRF) e incremento automático de `dispositivos_estudados` ao marcar um dispositivo como estudado.
  - Cronômetro persistente (`static/js/cronometro.js`, `leitor.html`, `app.css`): botão discreto **`Estudar`** no cabeçalho do leitor com modos Livre, Pomodoro 25 min e Bloco 50 min, persistência em `localStorage` ao navegar entre Títulos, progresso diário nativo (`<progress>`) e salvamento na nuvem.
  - Painel `/conta` (`conta.html`, `conta.js`): cartão **Ritmo e meta diária** com progresso de hoje (minutos + dispositivos), histórico visual dos últimos 7 dias e formulário para ajustar metas.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, `test_meta_diaria_sessoes_cronometro_ritmo_e_lgpd_s7_4` (11/11 em `test_bloco_estudo_s6.py`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem violações de CSP, erros nem overflow.

- **P0 — Higiene UX, Revisão ADR-0006 (Leitura Aberta + SEO) e Plano Concursos/IA (branch `fix/p0-higiene-ux`):**
  - [ADR-0006](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md) revisada em 17/12/2026: leitura integral da CF/88, timelines básicas, índices orgânicos e busca FTS5 reabertos como públicos e cacheáveis (`sitemap.xml` completo), preservando autenticação em estudo ativo, `/conta`, `/api/ia/*`, filtros Pro, `/api/billing/*`, `/revisao*` e `/admin*`.
  - Melhorias de UX: link `Planos` integrado ao cabeçalho (com ajuste responsivo sem overflow em `1440×920`, `768×1024` e `360×800`), seletor Mensal/Anual em `/planos`, abas agrupadas em `/conta`, selo de explicação IA já desbloqueada no leitor e ajustes de smoke checks em `scripts/publicar_gcp.ps1`.
  - Revisão e versionamento de [PLANO_CONCURSO_IA.md](PLANO_CONCURSO_IA.md) (`S8–S11`, alinhado à ADR-0006, com cotas seguras de flashcards/busca semântica, schemas separados de treino e `Pro+` condicional à tração do Pro).
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **103/103 testes `unittest`** e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.
  - Estado verificado em produção antes do deploy da P0: Cloud Run `constituicao-e-o-supremo-00016-l5q` já servindo `schema_version = 4` (snapshot GCS de `2026-12-17T00:08:02Z`), preços Stripe e `STRIPE_WEBHOOK_SECRET` configurados, restando apenas `STRIPE_SECRET_KEY` (modo live) para abrir cobrança.

- **S8 — Quick Wins de Concursos (`Custo de IA = US$ 0,00`, branch `feat/s8-concursos-lacunas-trilhas`):**
  - **Prévia interativa na capa (`inicio.html` + `static/js/capa_previa.js`):** demonstração real sem login do `Art. 1º · Inciso III` com `Súmula Vinculante 11`, prévia `IA · Auxiliar` e questão clicável no estilo Cebraspe (Certo/Errado), 100% compatível com CSP `'self'` e sem `Set-Cookie`.
  - **Copy de concursos em `/planos` (`planos.html`):** destaque para Modo Lacunas, Foco Prova, Trilhas Prontas Clonáveis e Alerta *"O que você estudou mudou"*.
  - **Modo Lacunas (`static/js/lacunas.js` + `leitor.html`):** lei seca ativa 100% client-side (atalho `L`) via `TreeWalker(NodeFilter.SHOW_TEXT)` ocultando prazos/números, quóruns e operadores de exceção/competência com barra de contagem (`Reveladas X de Y`, `Revelar todas`, `Reiniciar`, `Sair`) preservando HTML e grifos intactos.
  - **Filtro "Foco Prova" e badges de EC (`consultas.py`, `web.py`, `_timeline_ssr.html`, `app.js`):** atalho `Foco Prova` (`?foco_prova=1`, público/cacheável, priorizando vinculantes recentes ou pós-EC com fallback seguro), badge `Anterior à EC X` em julgados anteriores à última emenda e divisor cronológico de EC com wrap limpo em `360px`.
  - **Trilhas prontas clonáveis (`contas/trilhas_curadas.py`, `modelos.py`, `rotas_painel_conta.py`, `conta.html`, `conta.js`):** 5 trilhas curadas com slugs reais verificados na CF/88, progresso cruzado com `estudados` em `/conta/cadernos` e clonagem como caderno via `POST /api/conta/trilhas/<trilha_id>/clonar` (CSRF + `pode_clonar_trilhas` exclusivo Pro).
  - **Alerta "O que você estudou mudou" (`servicos_conta.py`, `consultas.py`, `conta.html`):** disparo pós-revisão estendido para dispositivos estudados, grifados e favoritados de assinantes Pro + banner discreto de novidades em `/conta`.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **108/108 testes `unittest`** (incluindo `tests/test_concursos_s8.py`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.

- **S9 — IA Compartilhada: Treino por Banca (FGV/Cebraspe/FCC/Vunesp), Caderno de Erros, Explicação v2, Panorama STF e Batch (branch `feat/s9-ia-treino-bancas-panorama`):**
  - **Engenharia de banca destilada (`ia/schema_treino.py`):** schemas separados sem ambiguidade (`SaidaBateriaCertoErrado` para Cebraspe e `SaidaBateriaMultiplaEscolha` para FGV/FCC/Vunesp), *system instructions* calibradas com convenções reais das bancas (lente obrigatória, 12 técnicas Cebraspe, anti-heurística, casos concretos FGV em 2 passos, distratores *parcela plausível + vício fatal* e taxonomia de erro causal) e validador determinístico bloqueando Markdown/negrito (`EMPHASIS_RE`), falta de alternância C/E, desequilíbrio de extensão nas alternativas (`1.45` síncrono / `1.25` Batch) e alucinação vinculante (`RE_ALUCINACAO_VINCULANTE`).
  - **Explicação `v2` — Modo Prova (`ia/schema_explicacao.py`, `conta_leitor.js`):** adicionados `regra_e_excecao`, `pegadinhas_de_banca` e `resumo_vespera` com convivência limpa `v1`/`v2` e validação anti-alucinação estendida.
  - **Síntese Panorâmica do Dispositivo (`ia/schema_estudo_ia.py`, `POST /api/ia/panorama`):** panorama estruturado ancorado exclusivamente em julgados reais do SQLite, com cache compartilhado `panoramas_ia` e cota mensal atômica (`2`/`60`/`150`).
  - **Treino inline, Caderno de Erros e Curadoria (`ia/servico_treino.py`, `ia/rotas_ia.py`, `rotas_painel_conta.py`, `rotas_admin.py`, `static/js/treino_leitor.js`, `conta.html`, `admin.html`):** botão `Treinar este julgado` + seletor de banca + resolução anti-spoiler + `Panorama STF` no leitor; `POST /api/conta/treino/responder`, `/conta/erros` (filtros por banca/status e `PATCH /api/conta/erros/<id>`) com cobertura LGPD completa; botão `Reportar erro na questão` integrado à fila de invalidação de cache em `/admin/ia`; `firestore.rules` atualizada (`erros_treino`, `questoes_ia`, `panoramas_ia`, `questoes_ia_reportes`).
  - **Pré-aquecimento Batch (`ia/preaquecer_cache.py`):** CLI gerando JSONL para Vertex AI Batch Prediction (explicações v2 + treinos) e importador com validação estrita (`max_razao_extensao=1.25`).
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **111/111 testes `unittest`** (incluindo `tests/test_ia_treino_s9.py`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.

- **S10 — Flashcards IA (SM-2 / Anki) e Busca Semântica Híbrida (RRF) (branch `feat/s10-flashcards-anki-busca-hibrida`):**
  - **Flashcards com cota mensal atômica e SM-2 (`contas/modelos.py`, `repositorio*.py`, `ia/schema_estudo_ia.py`, `ia/servico_treino.py`, `ia/rotas_ia.py`, `firestore.rules`):** `FlashcardEstudo`, algoritmo determinístico `aplicar_revisao_sm2()` (`errei`/`dificil`/`bom`/`facil`), `cota_flashcards_mensal` (`2`/`40`/`100`) + `limite_flashcards_ativos` (`20` no Gratuito), `POST /api/ia/flashcards` (a partir de grifos + julgado/dispositivo com estorno em falha), `GET /conta/revisao-flashcards`, `POST /api/conta/flashcards/<id>/revisar`, `DELETE /api/conta/flashcards/<id>`, botão `Gerar Flashcards` em `treino_leitor.js` e cobertura LGPD completa + regra `flashcards` em `firestore.rules`.
  - **Exportação Anki (`GET /api/conta/flashcards/exportar-anki`):** exclusivo Pro (`pode_exportar_anki`), gerando `.csv` UTF-8 com BOM (`Frente;Verso;Tags`, separador `;`, preservando `{{c1::...}}`).
  - **Busca Semântica Híbrida (`src/constituicao/embeddings.py`, `web.py`):** pipeline 100% stdlib Python (zero dependência pesada no Docker) gerando índice `.npz` read-only com contexto hierárquico (`Título + Caput + Dispositivo`), modelo configurável via `IA_MODELO_EMBEDDING` (`gemini-embedding-001`), cache LRU de 1.000 queries e fusão *Reciprocal Rank Fusion (RRF)* em `GET /api/busca?q=...&modo=hibrido` (exigindo login + `cota_busca_semantica_mensal`), preservando `GET /api/busca` FTS5 100% pública, anônima e sem `Set-Cookie`.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **114/114 testes `unittest`** (incluindo `tests/test_s10_flashcards_busca.py`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.

- **S11 — Plano Pro+ Aprovação: Tutor Tira-Dúvidas Multi-turno, Corretor de Discursivas e Governança Dual (branch `feat/s11-pro-plus-tutor-discursivas`):**
  - **Tier Pro+ Aprovação (`contas/modelos.py`, `billing/stripe_client.py`, `billing/rotas_billing.py`, `templates/planos.html`):** suporte completo a `pro_plus_mensal`, `pro_plus_anual` e `pro_plus_pix_anual` em `DireitosPlano` (`eh_pro_plus`, `cota_tutor_mensal=40`, `cota_discursiva_mensal=10`), `ConfigPlanosStripe` (preços opcionais via `STRIPE_PRICE_PRO_PLUS_*`) e novo card **Pro+ Aprovação** em `/planos`.
  - **Tutor Tira-Dúvidas contextual (`ia/schema_estudo_ia.py`, `ia/cliente_gemini.py`, `ia/servico_pro_plus.py`, `ia/rotas_ia.py`, `static/js/tutor_leitor.js`):** `POST /api/ia/tutor` exclusivo Pro+ (`403 requer_pro_plus` para Gratuito/Pro), grounding fechado no SQLite v4 (dispositivo + `marcos_emenda` + precedentes STF + `remissoes_internas` + `conexoes_stf`), limite de 8 turnos por sessão e 800 caracteres/mensagem, cota mensal atômica de 40 sessões (estorno em falha) e drawer lateral editorial no leitor com 4 chips de perguntas rápidas.
  - **Corretor de Discursivas com Espelho Verificável (`ia/servico_pro_plus.py`, `ia/rotas_ia.py`, `contas/rotas_painel_conta.py`, `templates/conta.html`, `static/js/conta.js`):** `POST /api/ia/discursiva/gerar` (gera estudo de caso por banca ocultando o espelho oficial até a correção) e `POST /api/ia/discursiva/corrigir` (avalia resposta de até 4.500 caracteres com `thinking_level='MEDIUM'`, consolidação determinística de nota por critério e cota mensal de 10 correções) + aba `/conta/discursivas`.
  - **Governança Dual de Custos e LGPD (`contas/repositorio*.py`, `admin/rotas_admin.py`, `templates/admin.html`, `firestore.rules`):** circuit breakers independentes `IA_LIMITE_GLOBAL_COMPARTILHADA_MES` vs. `IA_LIMITE_GLOBAL_DEDICADA_MES`, telemetria por operação e custo estimado (US$/R$) em `/admin/ia`; subcoleções `sessoes_tutor` e `discursivas` protegidas em `firestore.rules` (`allow read: if isOwner(uid); allow write: if false;`) e incluídas em `/api/conta/exportar-lgpd` e `excluir_usuario_completo`.
  - Verificação local aprovada: `ruff check`, `ruff format --check`, **119/119 testes `unittest`** (incluindo `tests/test_s11_pro_plus.py`) e **Playwright E2E em `1440×920`, `768×1024` e `360×800`** sem erros nem overflow.

## S12 — Estabilização local em 18/12/2026

Branch `fix/s12-estabilizacao`, base `4d0ca54`. Escopo em [PLANO.md](PLANO.md#s12--estabilização-do-leitor-e-dos-planos-de-estudo).

- **S12.1** — Os seis planos usam o mesmo catálogo no checkout e na confirmação.
  O Pix Pro+ segue a mesma deduplicação por sessão do Pix Pro. Reservas mensais
  preservam cotas por tipo e distinguem gerações compartilhadas das dedicadas.
  O limite antigo é o padrão da categoria compartilhada. Métricas legadas usam
  o total menos as dedicadas identificáveis se faltar a contagem compartilhada.
  Valores anteriormente perdidos não são reconstruídos.
- **S12.2** — O Tutor usa a sessão do leitor e permite nova conversa. O Panorama
  permanece fora da lista paginada. Discursivas aceitam sugestões de dispositivos,
  rejeitam identificadores desconhecidos e mantêm uma correção por questão.
  Reenvio idêntico retorna a correção gravada. Outra resposta ou envio simultâneo
  retorna conflito. A reserva temporária expira em dez minutos se o processo cair.
- **S12.3** — A seleção de precedentes prioriza os vinculantes antes da paginação.
  O contexto distingue citações de remissões recebidas e usa a contagem de julgados
  compartilhados. A correção exige espelho de dez pontos e um resultado por código.
  A nova versão de validação altera os hashes do cache de explicações, treinos e
  panoramas. A primeira consulta após a troca pode precisar de nova geração.
  As verificações textuais de força do precedente são heurísticas.
- **S12.4** — As notas mantêm rascunhos em memória por dispositivo enquanto a página
  permanece aberta. O Caderno de Erros confirma persistência e permite repetir a
  tentativa sem duplicar. O exportador percorre sessões, discursivas e estudo diário
  até o fim. Os limites das listas de tela continuam independentes.
- **S12.5** — Topo e busca se adaptam ao espaço do leitor. A consulta semântica é
  explícita para termos com três ou mais palavras. Sem índice compatível ou em
  falha do provedor, a busca textual não gera débito novo. A conta usa contagens
  agregadas nas coleções que não precisam ser abertas na aba atual.
- **S12.6** — O novo roteiro `tests/validar_estudo.py` integra o CI com provedores
  locais e aceita base sintética. Comandos de navegador no [README](../README.md).
  Verificação adicional no emulador local do Firestore confirmou cotas intercaladas,
  reserva de correção, reenvio de erro revisado e exportação de 405 discursivas com
  o mesmo horário em três páginas, sem perda nem duplicação.

### Verificações locais da S12

- Ruff sem violações e 89 arquivos com formatação aprovada.
- 139 testes passaram no Python 3.12 e no 3.14, incluindo 20 novos testes.
- Os dois roteiros Playwright passaram em 1440 × 920, 768 × 1024 e 360 × 800.
  O roteiro de estudo também passou com banco sintético em Python 3.12.
  A execução remota do workflow ainda não foi verificada.
- A revisão adicional cobriu a preservação das cotas por tipo durante uma
  explicação, a confirmação perdida após salvar nota de discursiva, a leitura de
  cache indisponível e resultados exclusivos do índice vetorial.

### Limites da homologação

As verificações usam dados locais, exemplos de respostas simuladas e provedores
de teste. A homologação com usuários, Stripe, Vertex e Firestore de produção
permanece separada. Sem publicação, migração ou alteração de credenciais.

## S13 — Auditoria de fidelidade iniciada em 18/12/2026

- [Plano S13 a S18](PLANO_S13_S18.md) e [relatório da primeira rodada](s13/RELATORIO.md).
- Base avaliada `9880234`. 200 processos distintos, 40 súmulas de controle sem
  geração, 200 respostas reais do Gemini em sete operações e custo estimado de
  US$ 2,63. Todas as chamadas autorizadas foram utilizadas.
- 149 respostas passaram pelos critérios técnicos, 16 falharam no esquema e 35
  foram barradas por outras regras. A avaliação jurídica independente permanece
  aberta. A aceitação técnica não é uma medida de acurácia.
- O manifesto e os resultados resumidos ficam em `docs/s13/`. As respostas brutas
  e o material comparativo são locais. Não houve mudança de código da aplicação,
  acervo, dados de alunos, cache, cotas de produção ou deploy nesta etapa.
- Validação local — 148 testes em Python 3.14 passaram, incluindo nove da S13,
  além de Ruff e formatação. A segunda leitura offline das evidências reproduziu
  o CSV por inteiro. Caderno local verificado em 1440, 768 e 360 px.
- Próxima entrega da S13.3 — conferir as divergências do Tema 6 e do Tema 849, o
  alcance do Tema 15, cortes de condições e a validação de negativas e pegadinhas.
  Aplicar a [rubrica de revisão](s13/RUBRICA.md) e adjudicar antes de generalizar.
  S14–S18 estão planejadas.

## S13.4 — Correções e reavaliação offline em 18/12/2026

- Branch `feat/s13-auditoria-fidelidade`. Referência `129798d`. Modelo mantido em
  `gemini-4-hydrogen`. Nenhuma nova geração, alteração no SQLite ou escrita em produção.
- A camada de IA distingue estágio, classe e alcance. Preserva os itens completos,
  distingue falta de detalhe e falta de precedente e rejeita indícios de desconto
  repetido pela mesma omissão. A versão de validação do cache passou a 3.
- [Comparação](s13/comparacao.csv) de 200 pares com os mesmos hashes de entrada e saída.
  Aceitação técnica de 149 para 168. São 135 mantidas, 33 liberadas, 14 novos
  bloqueios, 16 falhas de esquema mantidas e duas outras rejeições mantidas.
- O [relatório](s13/REAVALIACAO.md) separa montagem de contexto e efeito sobre as
  respostas históricas. Permanecem pendentes a revisão jurídica independente, a
  confirmação em amostra nova e a medição dos novos prompts, sem autorização de gasto.
- Validação local com Ruff, 179 testes em Python 3.12 e 3.14 e roteiro de estudo
  em 1440, 768 e 360 px com provedores em memória.

## Depuração geral em 19/12/2026

- Branch `claude/gracious-rubin-r8i462` sobre `main` `de6a2e2`. Ruff, formatação,
  179 testes e `validar_estudo.py` já passavam. `validar_navegador.py`, que não
  roda no CI, falhava com overflow horizontal de 15 px a 360 px na linha do tempo
  aberta.
- Causa: `.tl-barra-busca` é item flex com `min-width: auto` e herdava a largura
  intrínseca do campo de busca, que não encolhia ao lado do botão de ordem. A barra
  passou a ter `min-width: 0` e, até 480 px, o campo também. Sem overflow em 320,
  360 e 390 px.
- LGPD: a exclusão de conta não alcançava `questoes_ia_reportes`, coleção de raiz
  que guarda `uid_autor`. Os dois repositórios passaram a desvincular o autor
  desses reportes, preservando o conteúdo para moderação. Dois testes novos falham
  sem a correção.
- Validação local: Ruff, 181 testes em Python 3.12 e 3.13 e os dois roteiros
  Playwright em 1440, 768 e 360 px com provedores em memória. Sem deploy.
- O CI passou a executar também `tests/validar_navegador.py`.

## Depuração de qualidade da IA e das ferramentas em 19/12/2026

- Base `main` `25f10aa`. Deploy não executado nesta sessão: o contêiner não tem
  credencial do Google Cloud nem PowerShell. Publicar com `scripts/publicar_gcp.ps1`.
- **Treino de múltipla escolha:** nada controlava a posição do gabarito. O validador
  passa a mover a correta para uma posição derivada do hash da questão, preservando
  conteúdo e ordem dos distratores. Se um comentário ou justificativa citar letra, a
  ordem original é mantida. O prompt pede referência ao conteúdo, não à letra. O cache
  existente não foi invalidado.
- **Flashcards (SM-2):** o agendamento usava a data UTC e a lista de pendentes, a de
  Brasília. Entre 21h e 24h, cada revisão ganhava um dia. Agora ambos usam Brasília.
- **Correção de discursiva:** o rótulo `atendido` passa a seguir a nota já limitada ao
  peso do critério. Antes, nota zero podia aparecer como atendimento integral.
- **Tutor:** o histórico cortava as respostas anteriores em 600 caracteres, embora
  admitam 2.400. A resposta do Tutor entra inteira; a mensagem do aluno segue em 800.
- **Sentinela STF:** a ordenação só por data permitia repetir ou omitir acórdãos entre
  páginas da mesma data (até 120 por data na API real). Foi incluído desempate por `id`,
  conferido na API pública com 120 IDs únicos em 26/05/2026. Se uma data ultrapassar o
  orçamento de páginas, a execução fica `parcial` com aviso, em vez de travar o cursor.
- **Verificador de links:** URL malformada derrubava o lote inteiro sem gravar nada.
  Agora vira erro daquela fonte.
- **Busca semântica:** produto interno com `math.sumprod` (cerca de 3 vezes mais rápido
  em 4.000 × 768) e cliente de embeddings da Vertex reaproveitado entre buscas.
- Validação local: Ruff, 191 testes em Python 3.12 e 3.13 (dez novos, que falham sem as
  correções) e os dois roteiros Playwright em 1440, 768 e 360 px.
- Recomendação sem implementação: gerar o índice com `task_type=RETRIEVAL_DOCUMENT` e as
  consultas com `RETRIEVAL_QUERY`. Exige reindexação paga e medição antes da troca.

## Plano de ação de UI/UX e didática em 19/12/2026

- Base `main` `37b89db`. Executa os itens 1 a 9 da análise de UI/UX e qualidade didática;
  o item 10 (revisão jurídica externa por amostragem) continua pendente e depende de pessoa.
- **Treino:** depois de confirmar, a alternativa correta fica verde e a marcada errada fica
  vermelha, com rótulo textual ("✓ Gabarito", "✗ Sua resposta"); cada alternativa exibe sua
  `justificativa_curta`. Itens Certo/Errado ganham "Deixar em branco" e placar de saldo
  líquido Cebraspe (+1/−1/0). Branco vai ao Caderno de Erros como `BRANCO`; a rota recusa
  branco fora de Certo/Errado.
- **Caderno de Erros:** `ErroTreino` passa a guardar `alternativas`, `causa_aluno` e
  `proxima_revisao_em` (campos opcionais; documentos antigos continuam legíveis). A página
  oferece "Refazer" antes do gabarito, seletor "Por que você errou?" com a sugestão da IA
  pré-marcada e rótulos legíveis, reagendamento em 1, 3, 7 ou 15 dias e "Transformar em
  flashcard" (idempotente, `fc-<id do erro>`, respeita o limite do plano). O `PATCH
  /api/conta/erros/<id>` aceita só `status`, `causa_aluno` e `adiar_dias`, validados em
  `aplicar_alteracoes_erro`.
- **Visão geral:** bloco "Plano de hoje" com erros devidos, flashcards vencidos e meta do
  dia, mais um botão "Começar". A contagem usa `resumir_fila_revisao` (no Firestore,
  agregação `count()` nos flashcards e leitura só dos erros pendentes).
- **Polimento:** plurais da capa, rótulos de nível, status e atendimento nas discursivas,
  resposta do aluno ao lado do espelho após a correção, campos da meta diária com altura
  normal (o `flex-basis` de 180 px virava altura), selects estilizados, "Atualizações" no
  cabeçalho da conta e botões `.btn-acao-discreta[hidden]` realmente ocultos ("Tentar
  novamente" aparecia mesmo após registro bem-sucedido).
- **Linha do tempo:** menu "Mais" agrupa ações secundárias. Na ficha: Copiar citação, Copiar
  link e Gerar Flashcards. No cabeçalho: Dossiê, Panorama STF e Copiar link. `Recolher ↑`
  continua sempre visível no cabeçalho sticky e no rodapé (invariante do ESCOPO).
- Validação local: Ruff, 202 testes em Python 3.12 e 3.13 (onze novos em
  `tests/test_plano_acao_estudo.py`), `validar_estudo.py` e `validar_navegador.py` em
  1440, 768 e 360 px, ambos estendidos para os novos fluxos. Firestore real não exercitado:
  os métodos novos têm teste com dublês; a consulta `proxima_revisao_em <= hoje` usa índice
  de campo único, criado automaticamente.

## Capa como tela de aplicação em 20/12/2026

- Base `main` `33e3b5d`. Etapas 1, 2 e 3 do redesenho da capa (`/`).
- **Etapa 1 (defeitos):** a busca da capa herdava `max-width: 17.5rem` de `.busca-topo` e
  aparecia com cerca de 280 px; "Continuar de onde parou" ficava sempre visível porque
  `.btn-titulo-anterior` sobrescrevia `[hidden]`; abaixo de 980 px a navegação sumia sem
  substituto (agora vira faixa rolável, só na capa, via `body.pg-capa`); rótulo da
  estatística corrigido para "vínculos norma–precedente".
- **Etapa 2 (hero):** container de 78 para 90rem; hero em duas colunas a partir de 1100 px,
  com a prévia interativa (Art. 1º, III + SV 11 + questão C/E) na coluna antes vazia. Busca
  em largura plena com chips de exemplo, números da base em linha discreta, texto da SV
  recolhido em três linhas com "Ler na íntegra" e resumo da IA exibido após a resposta.
  Com leitura salva, "Continuar em …" vira a ação principal.
- Validação local: Ruff, 204 testes, `validar_navegador.py` e `validar_estudo.py` em 1440,
  768 e 360 px, mais roteiros de interação (chips, expandir, feedback, troca do CTA) e de
  usuário logado com novidade aprovada (painel "Hoje", sem erro de console nem overflow).
- **Etapa 3 (painel):** abaixo do hero, faixa de três colunas (duas a 768 px, uma no celular):
  "Mapa da Constituição" com barra de densidade de decisões por título (níveis de 10% em
  `data-nivel`, porque a CSP proíbe `style` inline), "Novidades do STF" com as cinco últimas
  aprovações de `listar_atualizacoes_editoriais` e "Mais densos em jurisprudência" com
  atalhos para SV e RG. Substitui as grades "Navegue por Título" e "Dispositivos mais densos".
- **Painel "Hoje":** novo `GET /api/conta/hoje` (somente leitura, `Cache-Control: private,
  no-store`) com erros devidos, flashcards vencidos e meta diária. `conta_leitor.js` emite
  `cf:conta-carregada` após `/api/conta/me`; `capa_previa.js` busca o resumo só se o usuário
  estiver autenticado, troca a prévia pelo painel e rebaixa o botão do hero a secundário.
  Em coluna única o painel vem antes da apresentação. A capa segue pública, sem cookie e
  sem dado pessoal no HTML. Firestore real não exercitado: o endpoint reaproveita
  `resumir_fila_revisao`, já coberto por dublês.
- CI do PR #49 falhou no Ruff (RUF001, travessão literal em `tests/test_web.py`); corrigido.

## Avaliação do site e novo plano em 24/12/2026

- Avaliação de UI/UX, ergonomia, acessibilidade, didática e rigor jurídico sobre o site publicado e
  cópia local da área logada, sem alteração de código. Resultado em 17 reparos e 10 incrementos.
- Plano [S19 a S25](PLANO_S19_S25.md) criado, com a mesa de estudo por dispositivo, as remissões a
  leis que regulamentam a CF e as trilhas por edital. Mudança apenas documental.
- Não verificados: Safari, leitor de tela real, IA de produção e origem dos erros de numeração da CF,
  que depende do arquivo bruto do STF.

## S19 — Rigor jurídico, primeira parte (branch `claude/s19-rigor-juridico`)

- **S19.1 e S19.2:** selo de vinculante pela situação do precedente ([ADR-0007](adr/0007-selo-de-vinculante-por-situacao-do-precedente.md)).
  Aplicada aos 9.584 vínculos lidos do site publicado, a regra retira o selo de 208.
- **S19.4, parcial:** busca por "SV 11" no índice e na busca global, e aviso quando a súmula não está na
  base. Faltam os enunciados das 12 SV ausentes. O STF publica a SV 1 a 29 e 31 a 58 em documento
  oficial, o que confirma a ausência da SV 30.
- **S19.5:** Foco Prova deixa de excluir por data e mostra as súmulas vinculantes primeiro.

## S19 — Rigor jurídico, segunda parte (25/12/2026, mesma branch)

- **S19.3:** numeração oficial e endereço completo ([ADR-0008](adr/0008-numeracao-oficial-sem-mudar-enderecos.md)).
  No arquivo completo do STF, 25 marcadores corrigidos e 1.011 rótulos completados, com nenhum slug alterado.
  Resta uma quebra de sequência: o inciso II do § 2º do art. 149, repetido na fonte.
- **Mérito conferido em documento enviado por Boni:** RE 766.304, RE 610.523 e RE 656.558, ARE 773.765 RG
  (pelo resumo do STF) e ARE 639.496 RG recuperam o selo. O RE 610.221 RG (Tema 272) também, com base na
  conferência do responsável do projeto. O acórdão disponível só registra o reconhecimento da repercussão geral
  e a ratificação da jurisprudência.
- **Datas impossíveis:** das 22 citações com julgamento posterior à publicação, todas estão
  resolvidas, 13 delas por [conferência do responsável do projeto no STF](s19/DATAS_A_CONFERIR.md).
- **S19.4 concluída:** 11 súmulas vinculantes incluídas a partir da exportação oficial do STF de 25/12/2026
  ([ADR-0009](adr/0009-sumulas-vinculantes-ausentes-da-captura.md)). A SV 9 foi cancelada e a SV 30 não foi publicada. As duas
  ficam fora do índice, com aviso na busca. Os demais 50 enunciados conferem com a exportação, salvo abreviações.
- **Conferência posterior:** `python -m constituicao.forca_precedente --listar` ainda lista vínculos sem fase
  informada ou com classe atípica.

## Deploy pelo GitHub com aprovação (25/12/2026)

- Fluxo `deploy.yml`, script de acesso `setup_deploy_github.sh` e conferência `verificar_publicacao.sh`
  ([ADR-0010](adr/0010-deploy-pelo-github-com-aprovacao.md)). O acesso ao Google Cloud foi configurado pelo
  responsável do projeto, e a S19 foi publicada por esse caminho em 25/12/2026 (execução 51837059636).
- Conferido no site publicado: SV 9, 54 e 63, endereços dos arts. 92, I-A, 100, § 18, e 102, I, a, selo dos
  RE 610.221 e 610.523 e datas do RE 610.523 e do MI 472.

## S20 — Uso diário (25/12/2026)

- **S20.1:** o link direto posiciona sem animação e corrige quando a página muda de altura, até o primeiro
  gesto da pessoa ou 3 s depois do carregamento. Vale também para `?julgado=`.
- **S20.2:** o Modo Lacunas reconhece numerais por extenso até centenas, idades, percentuais e frações
  inteiras. O termo revelado passa a ser o nome do botão e é anunciado em região de status.
- **S20.3:** navegação única em `_nav.html`, com botão Menu abaixo de 980 px em todas as páginas. No celular, as
  seções da conta ficam atrás de um botão com o nome da seção atual.
- **S20.4:** gzip nas respostas públicas de texto. O Título IV cai de 1.051 KB para 92 KB. Rotas privadas não são
  comprimidas, porque trazem o token CSRF. "Mais procurado" saiu; o Radar só aparece na capa quando houver
  serviço de envio configurado; Atualizações informa que ainda não há publicações.
- **Validação:** `tests/test_uso_diario_s20.py` e `tests/validar_uso_diario.py`, este incluído no CI. O roteiro
  usa Chromium com a compensação automática de rolagem desligada; não houve teste em Safari ou aparelho real.

- **Publicação:** integrada pelo PR 53 e publicada em 25/12/2026 (execução 51853065848).

## S21 — Mesa de estudo (25/12/2026)

- **Mesa:** `static/js/mesa.js` monta uma casca única por dispositivo, com quatro ações e quatro abas, no lugar da
  barra "Estudo" e dos botões soltos da linha do tempo ([ADR-0011](adr/0011-mesa-de-estudo-e-padrao-visual.md)).
  Notas, grifos, favoritos e cadernos usam as mesmas rotas e os mesmos slugs; nada foi migrado.
- **Notas:** salvamento automático, com aviso de falha e nova tentativa.
- **Artigo completo:** `?escopo=artigo` na API da linha do tempo reúne caput, parágrafos, incisos e alíneas, sem
  repetir julgado e com a origem de cada um.
- **Tese no cartão:** só quando a fonte a transcreve. São 27 julgados na base completa. Teses propostas e teses de
  outros processos ficam de fora.
- **Visual:** 7 tamanhos de letra e 3 arredondamentos, cores em variáveis e tema claro, escuro ou do sistema.
- **Celular:** cabeçalho em uma linha e barra inferior com Sumário, Buscar e Conta, até 980 px.
- **Validação:** `tests/test_mesa_s21.py` e `tests/validar_mesa.py`, este no CI. O roteiro percorre a mesa só com o
  teclado e mede o contraste nos dois temas em 1440, 768 e 360 px. Safari, iPhone e leitor de tela reais não
  foram testados.
- **Publicação:** integrada pelo PR 54 e publicada em 25/12/2026 (execução 51857118501).

## S22 e S24 — Leis que regulamentam a Constituição (25/12/2026)

- **Junção:** as duas etapas viraram uma entrega, por decisão do responsável do projeto.
- **Escopo:** oito leis em lista fechada ([ADR-0012](adr/0012-leis-que-regulamentam-a-constituicao.md)), com texto
  integral em `src/constituicao/leis/`. Sem mudança de schema e sem reingestão.
- **Mesa:** a aba Relações abre com as leis ligadas ao dispositivo, os artigos pertinentes primeiro e a lei inteira sob
  demanda (`static/js/leis.js`, `/api/leis/<id>`). Vetos, alterações, redação anterior e decisões do STF aparecem no
  próprio dispositivo da lei.
- **Conferência:** Planalto comparado com a base do Congresso; diferenças em
  [CONFERENCIA_LEIS.md](s22/CONFERENCIA_LEIS.md). Vínculos e avisos
  aprovados pelo responsável do projeto em 25/12/2026.
- **Validação:** `tests/test_leis_s22.py` e `tests/validar_leis.py`, este no CI.
- **Publicação:** integrada pelo PR 55 e publicada em 25/12/2026 (execução 51860495494).

## S23 — Trilhas por edital (25/12/2026)

- **Medição:** cinco editais, 500 assuntos, 75% com artigo na CF; acerto, limites e meta em
  [MEDICAO.md](s23/MEDICAO.md).
- **Dicionário:** 242 temas em `src/constituicao/editais/temas.json`, sem IA
  ([ADR-0013](adr/0013-trilhas-por-edital.md)). Aprovado pelo responsável do projeto
  em 25/12/2026 ([DICIONARIO.md](s23/DICIONARIO.md)).
- **Conta:** aba Trilhas por edital, com colar, conferir, corrigir, salvar e revisar. A trilha com a prova mais próxima
  entra no plano de hoje, na conta e na capa. Fica no Firestore, com exportação e exclusão LGPD.
- **Limites:** 1 trilha no Gratuito e 10 no Pro.
- **Fora desta entrega:** envio de PDF e sugestão por IA.
- **Validação:** `tests/test_trilhas_s23.py` e `tests/validar_trilhas.py`, este no CI. Safari, iPhone e leitor de tela
  reais não foram testados.
- **Publicação:** integrada pelo PR 56 e publicada em 25/12/2026 (execução 51885378359). Falta criar uma trilha com
  login real no site.

## S25 — Avanço didático, primeira parte (26/12/2026)

- **Divisão:** S25.1 e S25.2 nesta entrega; S25.3 e S25.4 na seguinte.
- **Essenciais:** 179 escolhas em 23 dispositivos. A mesa abre nelas, com o motivo no cartão.
- **Situação do precedente:** 69 registros, cada um com trecho literal de acórdão da base. Seis superações vêm do
  contraste entre textos, e o aviso diz isso ao aluno.
- **Dados:** JSON em `src/constituicao/editorial/`, sem mudança de schema
  ([ADR-0014](adr/0014-essenciais-e-situacao-do-precedente.md)). Listas aprovadas pelo
  responsável do projeto em 26/12/2026 ([CONFERENCIA_ESSENCIAIS.md](s25/CONFERENCIA_ESSENCIAIS.md)).
- **Validação:** `tests/test_essenciais_s25.py` e `tests/validar_essenciais.py`, este no CI. Os trechos foram conferidos
  contra a base completa, que não vai para o Git.

## S25 — Avanço didático, segunda parte (26/12/2026)

- **Lacunas:** resposta digitada ou autoavaliada, acertos guardados e revisão espaçada, com fila em `/conta/lacunas` e no
  plano de hoje.
- **Simulado:** por título e banca em `/conta/simulado`, só com questões já geradas e sem consumir cota (decisão do
  responsável do projeto em 26/12/2026).
- **Redação anterior e atual:** 620 mudanças em 524 dispositivos na aba Relações. Textos aprovados pelo
  responsável do projeto em 26/12/2026 ([CONFERENCIA_REDACOES.md](s25/CONFERENCIA_REDACOES.md)).
- **Decisão:** [ADR-0015](adr/0015-lacunas-simulado-e-redacao-anterior.md). Sem mudança de schema e sem gasto de IA.
- **Validação:** `tests/test_{lacunas,simulado,redacoes}_s25.py` e `tests/validar_{lacunas,simulado,redacoes}.py`, estes
  no CI. Safari, iPhone e leitor de tela reais não foram testados.

## Estabilidade do treino FGV e múltipla escolha (26/12/2026)

- **Branch:** `fix/estabilidade-treino-fgv` sobre `main` `515dec0`.
- **Causas corrigidas (evidência de logs de produção e S13):**
  - `schema_treino.py`: normalização de `tecnica_banca` para até 80 caracteres (evitando falha de schema `string_too_long` em metadado interno), ampliação de tetos de texto FGV sem truncar conteúdo jurídico, aviso explícito no prompt para precedentes não vinculantes (sem invalidar `questoes_ia` em cache) e calibração do equilíbrio entre alternativas (`max_razao_extensao = 1.85`, mantendo bloqueio quando a alternativa correta é a maior e supera `1.55×` a mediana dos distratores).
  - `schema_explicacao.py` e `precedentes.py`: ampliação de negações jurídicas naturais e validação de `justificativa_curta` de distratores com `refutacao_erro=True` (evitando falsos positivos ao criticar afirmação de efeito vinculante ou de caráter persuasivo na mesma oração, preservando bloqueio a afirmações independentes).
  - `cliente_gemini.py`: teto mínimo de `8.192` tokens de saída em `gerar_treino` para múltipla escolha (`fgv`, `fcc`, `vunesp`).
- **Validação:** `tests/test_estabilidade_fgv.py` (6 testes TDD), `ruff check`, `ruff format --check` e suíte completa `unittest` em Python 3.12.

## Reorganização de UX — Trilha visível, Conta em 4 grupos e Flashcards editoriais (26/12/2026)

- **Branch:** `feat/ux-navegacao-trilha-flashcards` sobre `main` `515dec0` (atualizada com `main` `f42f5d2`).
- **Trilha por edital em primeiro plano:** link `Trilhas` na navegação principal (`_nav.html`), ação `Montar trilha por edital` no hero da capa (`inicio.html`) e convite explícito no *Plano de hoje* (capa e `/conta`) enquanto o aluno ainda não tiver trilha criada.
- **Minha conta em 4 blocos semânticos (`conta.html`, `app.css`):** abas reorganizadas em *Hoje*, *Prática e revisão*, *Meu acervo na CF* e *Conta*, com contadores tabulares e marcador de página ativa por forma + cor (WCAG 1.4.1), mantendo o menu recolhível no celular.
- **Flashcards editoriais (`_conta_flashcards.html`, `flashcards.js`, `rotas_painel_conta.py`):** sessão focada 1 cartão por vez sem reload (com progresso nativo e atalhos `Espaço` / `1–4`), lacunas `{{c1::...}}` mascaradas na frente e destacadas na resposta, rótulos em português sem jargão técnico (`Algoritmo SM-2` / `<code>`), modo *Todos os cartões* com busca instantânea e exclusão em dois cliques, e estado vazio conectado ao leitor e ao Caderno de Erros.
- **Validação:** `tests/test_ux_conta_trilha_flashcards.py`, `tests/validar_ux_conta.py` (incluído no CI) e roteiros Playwright existentes em 1440, 768 e 360 px (claro e escuro, contraste e zero overflow), além de `ruff` e `unittest`. Safari e iPhone reais não testados.

## Entrega B — Banco de Questões e Painel de Desempenho (26/12/2026)

- **Branch:** `feat/banco-questoes-dashboard` (sobre `feat/ux-navegacao-trilha-flashcards`).
- **Histórico completo de tentativas (`TentativaQuestao`):** `POST /api/conta/treino/responder` passou a registrar acertos, erros e respostas em branco de forma idempotente em `usuarios/{uid}/tentativas_questoes/{questao_hash}` (incluindo acertos de simulados em `simulado.js`, exportação e exclusão LGPD), mantendo o envio de erros ao Caderno de Erros.
- **Banco compartilhado sem consumo de cota (`servico_banco_questoes.py`, `/conta/questoes`, `GET /api/conta/questoes`):** materializa e filtra as questões válidas já cacheadas em `questoes_ia` (via `IndiceSimulado`, sem precedentes superados e sem novas chamadas à IA), anotando a situação de cada item para o aluno (`inedita`, `acerto`, `erro`, `branco`).
- **Dashboard editorial e didático (`_conta_questoes.html`, `banco_questoes.js`, `app.css`):** KPIs com anel de aproveitamento em `<progress>` nativo (compatível com CSP `style-src 'self'`), cobertura do banco, saldo líquido Cebraspe, diagnóstico didático acionável (ponto de atenção), barras clicáveis por banca, causas de erro mais frequentes, tabela responsiva de domínio por Título da CF/88 (com container query), filtros combináveis, modo estudo 1-por-vez com atualização ao vivo das métricas e lista completa.
- **Validação:** `tests/test_banco_questoes.py` e `tests/validar_banco_questoes.py` (incluído no CI) em 1440, 768 e 360 px (temas claro e escuro, contraste ≥ 4,5:1, zero overflow e zero violações de CSP), além de `ruff` e suíte completa de testes. Safari e iPhone reais não testados.

## Higiene técnica pós-S25 (26/12/2026)

- **Branch:** `chore/higiene-tecnica-docs-docker-rules` sobre `main` `b8a5149`.
- **`firestore.rules`:** adicionados os blocos explícitos `match /trilhas_edital/{trilhaId}` e `match /tentativas_questoes/{questaoHash}` sob `match /usuarios/{uid}` (alinhados às demais subcoleções e ao `repositorio_firestore.py`), com cobertura em `tests/test_deploy_config.py`.
- **`Dockerfile`:** build travado no `uv.lock` via `uv export --locked --no-dev --no-emit-project` e `uv pip install --system --no-cache --no-deps --require-hashes`, garantindo paridade exata entre CI e Cloud Run.
- **Versão e documentação:** versão unificada em `0.2.0` (`pyproject.toml`, `uv.lock` e `src/constituicao/__init__.py`); sincronizados `docs/PROGRESSO.md`, `docs/ARQUITETURA.md`, `docs/adr/README.md` (ADRs 0007–0015), `docs/PLANO.md`, `docs/PLANO_S19_S25.md` e `README.md`.
- **Testes:** fechamento explícito das respostas de assets estáticos em `tests/test_uso_diario_s20.py` (zerando os 6 `ResourceWarning: unclosed file`) e atualização do contador `dispositivos_com_julgados` (`1388 → 1389`) no teste local da base completa em `tests/test_ingestao.py` após a inclusão das SVs da ADR-0009.

## Cronograma, cronômetro e painel de estudo (26/12/2026)

- **Branch:** `claude/project-thread-lmda7s` sobre `main` `48de0ab`. PR em rascunho, sem merge e sem deploy.
- **Cronograma (`/conta/trilhas`):** quadro da semana, semanas até a prova e edital verticalizado. Dias de estudo,
  data e semanas de revisão são ajustáveis. O link "Trilhas" passou a "Cronograma"; os endereços não mudaram.
- **Cronômetro:** modos livre, 25 e 50 minutos, com assunto e tipo de estudo, gravação automática do bloco e fila sem
  conexão. No celular, passou a aparecer também no leitor.
- **Registro:** sessões em `usuarios/{uid}/sessoes_estudo`, lançamento manual e exclusão.
- **Painel (`/conta`):** hoje, cronômetro, semana, edital feito e pendente e tempo por tipo de estudo.
- **Decisão:** [ADR-0016](adr/0016-cronograma-e-registro-de-estudo.md), proposta. Sem mudança de schema e sem gasto de IA.
- **Validação:** `tests/test_cronograma.py` e `tests/validar_cronograma.py`, este no CI, além da suíte e dos roteiros
  existentes. Firestore real, login real, Safari, iPhone e leitor de tela não foram testados.

## Modularização — Onda 1 (`contas/modelos/` e `consultas/`, 26/12/2026)

- **Branch:** `refactor/onda1-modelos-e-consultas` sobre `main` `54049c7`.
- **`src/constituicao/contas/modelos/`:** módulo monolítico de 1.660 linhas dividido em `constantes.py`, `conta.py`, `acervo.py`, `estudo.py` e `treino.py`, com `__init__.py` preservando 100% dos re-exports existentes.
- **`src/constituicao/consultas/`:** módulo monolítico de 1.715 linhas dividido em `base.py`, `estrutura.py`, `timeline.py`, `busca.py` e `relacoes.py`, com `__init__.py` preservando 100% dos re-exports existentes.
- **Sem alteração de comportamento, schema ou contrato público:** `ruff check`, `ruff format --check` e suíte completa `unittest` aprovados.

## Modularização — Onda 2 (`contas/painel/` e `web_modulos/`, 26/12/2026)

- **Branch:** `refactor/onda2-rotas-flask` sobre `main` `f6b1ecb`.
- **`src/constituicao/contas/painel/` + `rotas_painel_conta.py` (1.998L → 75L):** rotas de `/conta*` e `/api/conta/*` divididas em `contexto.py`, `paginas.py`, `acervo.py`, `estudo.py` e `treino.py`, mantendo 100% dos endpoints Flask e re-exports.
- **`src/constituicao/web_modulos/` + `web.py` (1.959L → 195L):** `criar_app` dividido em `contexto.py`, `seguranca.py` (CSP/HSTS/gzip/erros), `ssr.py`, `rotas_publicas.py`, `rotas_leitor.py` e `rotas_revisao.py`, preservando endpoints, headers e `mock.patch` de `sincronizar_se_configurado`.
- **Sem alteração de comportamento, URLs ou contrato público:** `ruff check`, `ruff format --check` e suíte completa `unittest` aprovados.

## Modularização — Onda 3 (`static/css/` e `static/js/`, 26/12/2026)

- **Branch:** `refactor/onda3-frontend-css-js` sobre `main` `7790487`.
- **`src/constituicao/static/css/` (`app.css` 4.492L → 1.137L):** folha monolítica fatiada em 6 folhas temáticas na ordem exata da cascata (`app.css`, `conta_admin.css`, `estudo.css`, `treino_ia.css`, `mesa_trilhas.css` e `questoes_cronograma.css`), incluídas via `templates/_estilos.html` com cache-busting SHA-256 individual.
- **`src/constituicao/static/js/` (`app.js` 1.445L → 597L):** extraídos `leitor_timeline.js` (770L, renderização da linha do tempo + menu "Mais") e `leitor_busca.js` (150L, busca global FTS5/híbrida), carregados com `defer` em `inicio.html` e `leitor.html`.
- **Sem alteração visual ou de contrato:** `node --check`, `ruff`, `unittest` e validação Playwright em 1440, 768 e 360 px aprovados.

## Julgados históricos (26/12/2026)

- **Branch:** `claude/project-thread-0lhixo` sobre `main` `c8eb02a`. PR em rascunho, sem merge e sem deploy.
- **Página `/julgados-historicos`:** 66 casos por ano, 11 fios, filtro por matéria e busca. Está na capa, nos índices de
  súmulas e de repercussão geral e no sitemap. O menu não mudou.
- **Mesa:** marca "Histórico" no cartão e fios na aba Relações.
- **Decisão:** [ADR-0017](adr/0017-julgados-historicos.md), proposta. Sem mudança de schema e sem gasto de IA.
- **Dados:** 59 casos conferidos com a API pública em 26/12/2026 (vínculo e data). Os outros 7 não estão na base e apontam
  para o processo no STF. O comando `conferir` contra o SQLite completo não foi executado.
- **Pendente:** revisão dos [textos](historicos/CONFERENCIA_HISTORICOS.md) e preenchimento de `aprovado_em`.

## Exposição dos julgados históricos (27/12/2026)

- **Branch:** `claude/project-thread-0lhixo` sobre `main` `6039dd3` (PR #68 integrado). PR em rascunho, sem merge e sem deploy.
- **`/julgados-historicos`:** seis salas por período, eixo central, ilustrações próprias, apresentação com um caso por
  tela, visitas guiadas (os fios) e busca. Endereços com `?fio=` e `#caso` continuam válidos.
- **Acesso (PR seguinte ao #69):** item "Julgados históricos" no cabeçalho e cartão ilustrado na capa. "Súmulas
  Vinculantes" virou "Súmulas" no menu, que passa a abrir pelo botão até 1240 px; no leitor, até 1500 px, a marca fica só
  no ícone. O cabeçalho comporta mais um item curto.
- **Decisão:** [ADR-0018](adr/0018-exposicao-julgados-historicos.md), proposta. Sem mudança de schema, slug ou texto dos casos.
- **Pendente:** revisar os textos das salas junto com os dos casos, no mesmo [documento](historicos/CONFERENCIA_HISTORICOS.md).
  Safari, iPhone e leitor de tela não foram testados.

## Constituições do Brasil (27/12/2026)

- **Branch:** `claude/project-thread-d0s8sj` sobre `main` `d1c6755`. PR #70 integrado; deploy por aprovar.
- **`/constituicoes-do-brasil`:** uma cena por carta, contagem de 1969 com as duas leituras, filme de 1988 com a voz de
  Ulysses Guimarães, comparador de dez temas e treino. Está na capa, nos índices de súmulas e de repercussão geral e no
  sitemap.
- **Entrada:** item "Constituições" no menu do cabeçalho e cartão ilustrado na capa, em PR próprio, depois do #71.
- **Decisão:** [ADR-0019](adr/0019-constituicoes-do-brasil.md). Sem mudança de schema ou slug e sem gasto de IA.
- **Textos:** Boni aprovou o esboço em 26/12/2026. A lista está em [conferência](constituicoes/CONFERENCIA_CONSTITUICOES.md).
- **Pendente:** Safari, iPhone e leitor de tela não foram testados.

## Hoje na Constituição (27/12/2026)

- Implementação local em `feat/hoje-na-constituicao`, base `d1c6755`. [ADR-0020 e operação](adr/0020-hoje-na-constituicao.md).
  Aba pública `/hoje`, seleção `/hoje/mensal`, leitura do acervo, calendário de sessões acompanhadas,
  informativos por área e cadernos PDF. Sem alteração de schema ou publicação na linha do tempo.
- A coleta direta local registrou 20 participações em sessões, três processos com período aberto
  e 16 registros das edições 1241, 1240 e 1239. Os PDFs gerados preservaram os títulos, processos
  e resumos conferidos por extração de texto. O download externo depende do servidor do STF.
- Verificação local com Python 3.12, 365 testes aprovados. Ruff e Playwright passaram em 1440,
  768 e 360 px. A revista foi testada em claro e escuro, com fontes sintéticas e dados reais.
  O teste do leitor passou a conferir os oito essenciais do art. 5º, LV antes de testar 6+10 em Todos,
  conforme a ADR-0014. A suposição anterior de seis na abertura falhava também na base d1c6755.
- Integração sobre a base com as PRs #70 e #71. Coleta diária em Cloud Run Job com armazenamento
  privado e verificação da revisão candidata, conforme a ADR-0020. O registro de execução em
  produção fica no Cloud Scheduler, no histórico do job e no workflow Deploy.
  A cobertura da pauta geral e da redação de notícias permanece parcial.

## A Semana Constitucional (27/12/2026)

- Branch `feat/semana-constitucional` a partir de `59b62ad`. [ADR-0021](adr/0021-semana-constitucional.md).
- Curadoria do STF dentro de `/hoje`, arquivo de edições, revisão por pergunta, links aos artigos
  citados e retrospectiva mensal derivada dos destaques. Sem novo job ou alteração da timeline.
- Validação local com as edições 1239 a 1241. Os 16 registros resultaram em 14 fichas e nove
  destaques. Três PDFs conferidos por extração de texto. Navegação e filtros em 1440, 768
  e 360 px, em temas claro e escuro, com dados reais e sintéticos.
- Python 3.12 com 385 testes aprovados. Ruff, build, verificação de publicação local e Playwright do leitor e da revista aprovados.
- Para ativar em produção, publicar a aplicação e atualizar a imagem do coletor diário existente.

## Próximo passo

- **Julgados históricos:** revisar os textos, aprovar as ADRs 0017 e 0018 e corrigir na base a citação da ADPF 635 MC (traz 2022; o
  julgamento foi em 18/8/2020) e a das ADIs 7.925 a 7.930 ("Tema 966" pertence ao RE 1.059.466).

- **Cronograma:** revisar o PR e aprovar a ADR-0016. Depois do deploy, conferir uma trilha antiga com login real.

- **S25:** publicada em 26/12/2026 (PRs 57 e 58). Conferir quantas questões o simulado encontra em produção.
- **S21, S23 e S25:** testar em iPhone real.
- **P5 (SEO/Indexação):** enviar `https://constituicaoeosupremo.com.br/sitemap.xml` (novamente completo após a revisão da ADR-0006) ao Google Search Console e acompanhar indexação.
- **Lançamento comercial (Stripe live):** quando autorizado, atualizar `STRIPE_SECRET_KEY` (modo live) no Secret Manager e vinculá-lo ao Cloud Run, confirmar o webhook de produção `https://constituicaoeosupremo.com.br/api/billing/webhook` e validar uma assinatura real ponta a ponta (cartão + Pix).
- **Validações operacionais:** testar login interativo com Google no navegador e configurar `CONSTITUICAO_ALERTAS_SMTP_*` se desejar disparo de e-mails de alertas pós-`/revisao`.
- **S12** — Revisar e homologar os percursos do estudante e de cobrança antes de liberar o Pro+. A etapa de áudio continua opcional.

## Bloqueios ou decisões pendentes

- Orçamento GCP `Constituicao e o Supremo - Alerta Mensal` segue em **R$ 10** (`billingAccounts/01F613-01A496-ECFAFD`); confirmar elegibilidade dos créditos mensais de US$ 10 e ajustar o alerta antes de ampliar o consumo de Vertex AI.
