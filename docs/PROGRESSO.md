# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `chore/modelo-gemini-4-hydrogen`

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
- **P4 (em propagação):** domínios `constituicaoeosupremo.com.br` e `www.constituicaoeosupremo.com.br` (redirecionamento 301) registrados no Firebase Hosting e configurados no Registro.br; aguardando propagação DNS e SSL automático.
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

## Próximo passo

- Integrar PR da Etapa **S4** (`feat/s4-painel-proprietario-admin-b2b`) na `main`.
- **Etapa S5:** Camada auxiliar **"Entenda melhor com IA"** (`ADR-0005`, Vertex AI `gemini-4-hydrogen` no endpoint `global` com Structured Outputs, 6 seções + rodapé, validador anti-alucinação, cache compartilhado, cota atômica 5/150/300, *circuit breaker* padrão `800`/mês e botão **`Entenda melhor com IA`** no leitor).
- **P4/P5:** concluir validação HTTPS em `https://constituicaoeosupremo.com.br` e enviar `sitemap.xml` ao Google Search Console.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico no repositório; propagação DNS em andamento no Registro.br.
