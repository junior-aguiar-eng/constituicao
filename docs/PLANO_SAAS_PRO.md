# Constituição e o Supremo — Plano Técnico SaaS Pro (Contas, Painel do Proprietário e Stripe)

**Data:** 14/12/2026
**Status:** Proposta técnica para revisão antes da implementação
**Stack aprovada:** **Firebase Auth** (E-mail/Senha + Login com Google) + **Cloud Firestore** (`southamerica-east1`) + **Stripe** (Checkout, Cartão Recorrente, Pix Anual, Customer Portal e Webhooks) sobre a infraestrutura existente (**Flask + Cloud Run + Firebase Hosting + SQLite FTS5 read-only**).

**Referências obrigatórias:**
- [ADR-0004 — Arquitetura comercial, fronteira Gratuito/Pro e separação de dados (LGPD)](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md)
- [ADR-0003 — Estratégia de produção SQLite somente leitura](adr/0003-estrategia-producao-sqlite-readonly.md)
- [ESCOPO_APROVADO.md](ESCOPO_APROVADO.md) · [PLANO_COMERCIAL.md](PLANO_COMERCIAL.md) · [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md) · [AGENTS.md](../AGENTS.md)

---

## 1. Objetivo e Fronteira Arquitetural

Transformar **Constituição e o Supremo** em um SaaS jurídico completo com **conta do usuário (`/conta`)**, **painel do proprietário (`/admin`)** e **cobrança recorrente via Stripe**, sem degradar nenhum dos ativos já conquistados:

1. **Zero perda de cache CDN nas páginas públicas:** `/`, `/titulo/*`, `/cf/*`, `/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`, `/sobre`, `/privacidade`, `/termos` e `/contato` continuam **100% read-only (`mode=ro`), sem `Set-Cookie` e cacheáveis (`s-maxage=3600`)**.
2. **Separação estrita de bancos (LGPD + escalabilidade):**
   - `instance/cf-stf.sqlite3` (`SCHEMA_VERSION = 2`) permanece exclusivamente constitucional/jurisprudencial (sem dados pessoais de assinantes).
   - **Cloud Firestore** armazena exclusivamente contas, assinaturas, favoritos, anotações, alertas, organizações B2B, eventos Stripe e trilha de auditoria administrativa.
3. **Sem poluição da leitura:** a folha constitucional mantém todos os invariantes de [ESCOPO_APROVADO.md](ESCOPO_APROVADO.md). Recursos Pro (salvar favorito, anotação privada, filtro avançado, exportar dossiê) entram de forma discreta e opt-in, hidratados via `GET /api/conta/me` (`Cache-Control: private, no-store`).
4. **Custo fixo inicial próximo de zero:** Firebase Auth (gratuito até 50 mil MAU), Firestore (free tier + créditos Google AI Pro) e Stripe (sem mensalidade fixa; taxa apenas sobre transações aprovadas).

---

## 2. Arquitetura de Autenticação, Sessão (`__session`) e RBAC

### 2.1. Como funciona o cookie `__session` no Firebase Hosting

O Firebase Hosting encaminha ao Cloud Run **exclusivamente um cookie chamado `__session`**. Hoje, `/revisao` utiliza `__session` para a sessão Flask. Para eliminar conflitos e elevar a segurança de toda a plataforma:

- **Fluxo de login do usuário (E-mail/Senha ou Google Sign-In):**
  1. O front-end (apenas nas rotas `/entrar`, `/criar-conta` e `/recuperar-senha`) autentica via **Firebase Auth Web SDK** e obtém um `idToken` (JWT de curta duração).
  2. O cliente envia `POST /api/auth/sessao` com `{ "idToken": "..." }` (protegido por verificação de origem + cabeçalho customizado).
  3. O backend valida o `idToken` via `firebase-admin` (`auth.verify_id_token`), verifica `email_verified` (quando exigido), gera um **Firebase Session Cookie** (`auth.create_session_cookie`, validade 7 dias) e devolve em `__session` com `HttpOnly`, `Secure` (em produção), `SameSite=Lax` e `Cache-Control: private, no-store`.
  4. Em rotas privadas (`/conta*`, `/admin*`, `/revisao*`, `/api/conta/*`, `/api/billing/*`, `/api/admin/*`), o middleware valida o cookie `__session` via `auth.verify_session_cookie(cookie, check_revoked=True)`.
  5. Logout (`POST /api/auth/sair`) limpa `__session` e opcionalmente revoga refresh tokens (`auth.revoke_refresh_tokens(uid)`).

### 2.2. Papéis (RBAC via Firebase Custom Claims)

Os papéis ficam em **Firebase Custom Claims** (assinados criptograficamente no token; o cliente jamais consegue alterá-los) e espelhados em `usuarios/{uid}.papel`:

| Papel (`role`) | Acesso liberado | Como é atribuído |
|---|---|---|
| `leitor` (padrão) | `/conta*`, favoritos/notas/alertas conforme plano (`gratuito` ou `pro`), checkout e portal Stripe | Automático no primeiro login |
| `editor` | Tudo do `leitor` + painel editorial `/revisao*` e `/api/revisao/*` | Atribuído por `owner` em `/admin/usuarios` |
| `owner` (proprietário) | Tudo do `editor` + painel comercial completo `/admin*` e `/api/admin/*` | Exclusivamente via CLI administrativa (`python -m constituicao.contas promover-owner <email>`) usando credenciais GCP |

> **Compatibilidade com `/revisao` e MCP:** `Authorization: Bearer <CONSTITUICAO_REVISAO_TOKEN>` continua aceito em `/api/revisao/*` para automações e conector MCP, mas o login web de `/revisao` passa a aceitar diretamente contas autenticadas com `role in ('editor', 'owner')`, com MFA da conta Google e revogação imediata.

### 2.3. Controle de Acesso por Plano (`entitlements`)

Uma função pura e centralizada `calcular_direitos_plano(usuario: dict) -> DireitosPlano` define o que cada conta pode usar:

- **Gratuito (`plano == 'gratuito'` ou assinatura expirada fora da carência):**
  - Leitura completa da CF/88, linhas do tempo, busca FTS5, cópia forense e impressão;
  - Até **10 favoritos** sincronizados na nuvem (para criar hábito e percepção de valor);
  - Sem alertas automáticos personalizados, sem notas ilimitadas e sem exportação de dossiê.
- **Pro / B2B ativo (`status_assinatura in {'ativo', 'cortesia'}` ou `em_atraso` dentro de 3 dias de carência, e `pro_ate > agora`):**
  - Favoritos, cadernos e anotações **ilimitados** sincronizados na nuvem;
  - Até **50 alertas personalizados** por dispositivo, Título ou termo;
  - Filtros avançados na timeline (Relator, Órgão, intervalo de anos, somente julgados pós-EC);
  - Exportação de dossiê jurisprudencial do dispositivo em **PDF limpo e Markdown**;
  - Acesso prioritário a novidades do *Radar Semanal*.

---

## 3. Modelagem de Dados no Cloud Firestore

Região: **`southamerica-east1`** (mesma região do Cloud Run, latência mínima).
Regra de segurança: **toda escrita em faturamento, plano, papéis e auditoria ocorre exclusivamente no backend (`firebase-admin`)**. A autoria de `firestore.rules` será delegada obrigatoriamente ao especialista `firestore-rules-author` (bloqueando escrita direta do cliente em coleções sensíveis e restringindo `favoritos`/`notas` ao próprio `request.auth.uid`, se houver leitura direta).

### Coleções e campos

1. **`usuarios/{uid}`**
   - `uid` (`string`), `email` (`string`), `nome` (`string`), `papel` (`leitor` | `editor` | `owner`)
   - `plano` (`gratuito` | `pro_mensal` | `pro_anual` | `pro_pix_anual` | `b2b`)
   - `status_assinatura` (`inativo` | `ativo` | `em_atraso` | `cancelado` | `cortesia`)
   - `pro_ate` (`timestamp | null`), `carencia_ate` (`timestamp | null`)
   - `stripe_customer_id` (`string | null`), `stripe_subscription_id` (`string | null`)
   - `org_id` (`string | null` — vínculo B2B)
   - `termos_aceitos_em` (`timestamp`), `lgpd_radar_optin` (`bool`), `criado_em` (`timestamp`), `atualizado_em` (`timestamp`)
2. **`usuarios/{uid}/favoritos/{dispositivo_slug}`**
   - `dispositivo_slug`, `dispositivo_id`, `rotulo_completo`, `secao_id`, `etiquetas` (`list[str]`, máx. 5), `criado_em`
3. **`usuarios/{uid}/notas/{dispositivo_slug}`**
   - `dispositivo_slug`, `rotulo_completo`, `conteudo_md` (máx. 10.000 chars), `atualizado_em`
4. **`usuarios/{uid}/alertas/{alerta_id}`**
   - `tipo` (`dispositivo` | `secao` | `termo`), `alvo` (slug ou termo normalizado), `rotulo`, `ativo` (`bool`), `ultimo_envio_em` (`timestamp | null`), `criado_em`
5. **`organizacoes_b2b/{org_id}`**
   - `nome`, `cnpj`, `dominio_email`, `limite_assentos` (`int`), `assentos_usados` (`int`), `status` (`ativo` | `suspenso` | `encerrado`), `stripe_customer_id`, `stripe_subscription_id`, `vigencia_ate`, `criado_em`
6. **`stripe_eventos/{event_id}`** *(garantia de idempotência de webhooks)*
   - `event_id`, `tipo`, `status` (`processando` | `ok` | `ignorado` | `erro`), `uid_afetado`, `recebido_em`, `processado_em`, `erro`
7. **`admin_auditoria/{log_id}`** *(trilha imutável de ações do proprietário)*
   - `ator_uid`, `ator_email`, `acao`, `alvo_uid`, `motivo`, `antes`, `depois`, `realizada_em`

**Índices compostos necessários (`firestore.indexes.json`):**
- `usuarios`: `(plano ASC, status_assinatura ASC, criado_em DESC)` e `(stripe_customer_id ASC)` e `(org_id ASC)`.
- `stripe_eventos`: `(status ASC, recebido_em DESC)`.
- `admin_auditoria`: `(realizada_em DESC)`.

---

## 4. Integração Stripe (Pagamentos, Pix, Portal e Webhooks)

### 4.1. Catálogo de Planos (preços configuráveis via Secret Manager / Env)

| Oferta | Modo Stripe Checkout | Forma de pagamento | Renovação |
|---|---|---|---|
| **Pro Mensal** | `mode="subscription"` | Cartão de crédito | Automática mensal |
| **Pro Anual (Cartão)** | `mode="subscription"` | Cartão de crédito | Automática anual |
| **Pro Anual (Pix)** | `mode="payment"` (`payment_method_types=["pix"]`) | Pix (pagamento único pré-pago) | Acesso de 365 dias (`pro_ate = now + 365d`), com lembrete de renovação por e-mail 15 dias antes do vencimento |
| **Institucional / B2B** | Sob proposta ou Stripe Invoice/Checkout dedicado | Cartão, Pix ou faturamento | Gerenciado em `/admin/b2b` |

> **Nota técnica importante sobre Pix no Stripe Brasil:** no Stripe, assinaturas recorrentes (`mode="subscription"`) operam nativamente com cartão de crédito, enquanto o **Pix** opera em `mode="payment"` (cobrança avulsa). Modelar o **Pro Anual via Pix** como passe pré-pago de 365 dias entregue pelo mesmo webhook `checkout.session.completed` permite oferecer Pix sem fricção e sem depender de outro gateway.

### 4.2. Rotas de Faturamento

| Rota | Método | Autenticação / Segurança | Comportamento |
|---|---|---|---|
| `/planos` | `GET` | Pública (cache CDN) | Comparativo editorial sóbrio (Gratuito vs. Pro Mensal/Anual/Pix vs. B2B) com FAQ de cancelamento e LGPD |
| `/planos/sucesso` | `GET` | Sessão (`no-store`) | Página de confirmação pós-checkout; consulta status atualizado da conta e redireciona para `/conta` |
| `/planos/cancelado` | `GET` | Pública (`no-store`) | Retorno amigável caso o usuário desista no Checkout |
| `/api/billing/checkout` | `POST` | Sessão + CSRF | Cria/reutiliza `stripe_customer_id`, cria `stripe.checkout.Session` (`allow_promotion_codes=True`, `tax_id_collection={"enabled": True}`, `client_reference_id=uid`, `metadata={"uid": uid, "plano": plano}`) e devolve `{ "checkout_url": "..." }` |
| `/api/billing/portal` | `POST` | Sessão + CSRF | Cria `stripe.billing_portal.Session` apontando de volta para `/conta` (troca de cartão, histórico de faturas/recibos e cancelamento autônomo) |
| `/api/billing/webhook` | `POST` | Assinatura HMAC `Stripe-Signature` (`STRIPE_WEBHOOK_SECRET`), sem CSRF, `no-store` | Verifica assinatura sobre o payload bruto (`request.get_data()`), aplica lock/idempotência em `stripe_eventos/{event_id}` via transação Firestore e atualiza `usuarios/{uid}` |

### 4.3. Matriz de Webhooks Stripe (100% Idempotentes)

| Evento Stripe | Ação transacional no Firestore |
|---|---|
| `checkout.session.completed` | Vincula `stripe_customer_id`; se `mode == 'payment'` (Pix anual), ativa `plano='pro_pix_anual'`, `status_assinatura='ativo'`, `pro_ate = max(pro_ate_atual, agora) + 365 dias`; se `mode == 'subscription'`, vincula `stripe_subscription_id` e ativa o plano |
| `customer.subscription.created` / `updated` | Sincroniza `plano`, `status_assinatura` (`active`/`trialing` → `ativo`; `past_due` → `em_atraso`; `canceled`/`unpaid` → `cancelado`) e `pro_ate = current_period_end` |
| `customer.subscription.deleted` | Marca `status_assinatura='cancelado'`; mantém acesso até `pro_ate` se ainda futuro, depois retorna a `gratuito` |
| `invoice.payment_succeeded` | Atualiza `status_assinatura='ativo'`, limpa `carencia_ate` e estende `pro_ate` |
| `invoice.payment_failed` | Marca `status_assinatura='em_atraso'`, define `carencia_ate = agora + 3 dias` e sinaliza alerta discreto no `/conta` para atualizar cartão no Portal Stripe |

---

## 5. Painel de Conta do Usuário (`/conta`)

Todas as rotas `/conta*` e `/api/conta/*` retornam `Cache-Control: private, no-store` e exigem sessão Firebase válida.

### Telas e funcionalidades
1. **Autenticação (`/entrar`, `/criar-conta`, `/recuperar-senha`):**
   - Login com Google (1 clique) e E-mail/Senha;
   - Aceite explícito dos Termos de Uso (`/termos`) e da Política de Privacidade (`/privacidade`) no cadastro (`termos_aceitos_em`);
   - Opção opt-in de receber o *Radar Semanal do Supremo*.
2. **Visão Geral (`/conta`):**
   - Cartão de assinatura: plano atual, status, data de renovação/expiração, alerta de pagamento pendente (se `em_atraso`);
   - CTA **"Assinar Plano Pro"** (se gratuito) ou **"Gerenciar assinatura e faturas"** (abre Stripe Customer Portal);
   - Resumo rápido: total de favoritos, notas, alertas ativos e últimos dispositivos salvos.
3. **Favoritos e Cadernos (`/conta/favoritos`):**
   - Lista de dispositivos salvos da CF/88 filtráveis por etiqueta/Título, com salto direto `/cf/<slug>` e botão de remover.
   - No leitor (`/titulo/*` e `/cf/*`), quando autenticado, exibe um botão discreto `Salvar` / `Salvo` junto à pílula do dispositivo (injetado via JS após `GET /api/conta/me`, preservando 100% o HTML cacheável da CDN).
4. **Anotações Privadas (`/conta/notas`):**
   - Notas em texto/Markdown por dispositivo sincronizadas no Firestore; edição direta em `/conta/notas` ou via gaveta discreta no dispositivo aberto (somente Pro).
5. **Alertas Personalizados do STF (`/conta/alertas`):**
   - Cadastro de alertas por **dispositivo** (ex.: `art-5-inc-lv`), **Título** (ex.: `titulo-2`) ou **termo** (ex.: `ICMS`).
   - Integrado ao ciclo editorial: rotina agendada (ou gatilho pós-aprovação em `/revisao`) cruza as decisões aprovadas em `vigilancia_revisoes` com os alertas ativos no Firestore e envia e-mail transacional consolidado com link direto `/cf/<slug>?julgado=...`.
6. **Exportação de Dossiê Jurisprudencial (`/api/conta/dossie/<slug>?formato=md|html`):**
   - Exclusivo Pro: gera dossiê completo do dispositivo + julgados filtrados (categoria, período, Relator, Órgão, pós-EC) + notas pessoais do usuário em Markdown ou HTML pronto para impressão/PDF.
7. **Privacidade e Direitos LGPD (`/conta/privacidade`):**
   - **Exportar meus dados (`GET /api/conta/exportar-lgpd`):** baixa JSON completo com perfil, favoritos, notas e alertas (art. 18, V da LGPD).
   - **Excluir minha conta (`POST /api/conta/excluir` com confirmação explícita):** cancela assinatura Stripe ativa (se houver), remove todas as subcoleções + documento no Firestore, exclui o usuário no Firebase Auth e invalida a sessão.

---

## 6. Painel de Conta do Proprietário (`/admin`)

Todas as rotas `/admin*` e `/api/admin/*` exigem sessão Firebase válida com Custom Claim `role == 'owner'`, proteção CSRF em mutações e `Cache-Control: private, no-store`. Acesso de qualquer outro usuário retorna `403`.

### Módulos do `/admin`
1. **Dashboard Executivo (`/admin`):**
   - KPIs comerciais em tempo real: total de contas, assinantes Pro ativos (quebrados por Mensal, Anual Cartão, Anual Pix, Cortesia e B2B), assinaturas `em_atraso`, cancelamentos nos últimos 30 dias e **MRR estimado**.
   - Atalho operacional integrado com contagem ao vivo de candidatos pendentes na fila editorial (`/revisao`).
2. **Gestão de Usuários (`/admin/usuarios` e `/admin/usuarios/<uid>`):**
   - Busca por e-mail ou UID; filtro por plano (`gratuito`/`pro_*`/`b2b`) e status (`ativo`/`em_atraso`/`cancelado`/`cortesia`).
   - Ações do proprietário (todas exigem `motivo` obrigatório e gravam snapshot antes/depois em `admin_auditoria`):
     - **Conceder / estender cortesia Pro** (escolhendo data limite `pro_ate`);
     - **Revogar acesso Pro manual**;
     - **Alterar papel (`leitor` ↔ `editor`)** para delegar revisão jurisprudencial em `/revisao` sem compartilhar token fixo;
     - **Sincronizar com Stripe** (força leitura do estado real na API do Stripe para resolver divergências de suporte).
3. **Gestão B2B / Institucional (`/admin/b2b`):**
   - Criar e gerenciar organizações (escritórios, cursinhos, faculdades) com `limite_assentos`, `vigencia_ate`, vínculo automático por domínio de e-mail ou convite nominal de membros.
4. **Monitor de Pagamentos e Webhooks (`/admin/pagamentos`):**
   - Tabela dos últimos eventos em `stripe_eventos` filtráveis por `ok` / `erro`, exibição da mensagem de erro e ação de reconciliação segura por `stripe_customer_id`.
5. **Trilha de Auditoria (`/admin/auditoria`):**
   - Log cronológico imutável de todas as ações executadas no `/admin` (quem, quando, alvo, motivo, antes e depois).

---

## 7. Estrutura de Código Prevista

```text
src/constituicao/
├── contas/
│   ├── __init__.py
│   ├── modelos.py                 # Dataclasses: Usuario, DireitosPlano, Favorito, Nota, Alerta, OrgB2B
│   ├── repositorio.py             # Protocolo RepositorioContas + RepositorioMemoria (testes CI)
│   ├── repositorio_firestore.py   # Implementação real Cloud Firestore (firebase-admin)
│   ├── auth_firebase.py           # Verificação idToken, Session Cookie __session, Custom Claims, CLI owner
│   └── rotas_conta.py             # Blueprint /entrar, /criar-conta, /conta*, /api/auth/*, /api/conta/*
├── billing/
│   ├── __init__.py
│   ├── stripe_client.py           # Checkout, Customer Portal, verificação HMAC webhook, reconciliação
│   └── rotas_billing.py           # Blueprint /planos*, /api/billing/*
├── admin/
│   ├── __init__.py
│   └── rotas_admin.py             # Blueprint /admin*, /api/admin/* (RBAC estrito role == 'owner')
├── templates/
│   ├── auth_entrar.html
│   ├── planos.html
│   ├── conta.html
│   └── admin.html
└── static/js/
    ├── auth.js                    # Carregado apenas em /entrar, /criar-conta, /recuperar-senha
    └── conta_leitor.js            # Hidratação leve (GET /api/conta/me) no leitor sem quebrar CDN
```

**Segurança e CSP:**
- Rotas públicas de leitura (`/`, `/titulo/*`, `/cf/*`) mantêm CSP restrito a `'self'` (mais analytics opcional).
- Somente as rotas de autenticação (`/entrar`, `/criar-conta`, `/recuperar-senha`) ampliam `script-src`/`connect-src`/`frame-src` estritamente para as origens oficiais do Firebase Auth e Google Sign-In (`https://www.gstatic.com`, `https://identitytoolkit.googleapis.com`, `https://securetoken.googleapis.com`, `https://apis.google.com`, `https://constituicao-e-o-supremo.firebaseapp.com`).

---

## 8. Segredos, Variáveis de Ambiente e Provisionamento GCP

Todos os segredos ficam exclusivamente no **Google Secret Manager** (nunca no Git nem em `.env` versionado):

| Variável / Segredo | Origem | Finalidade |
|---|---|---|
| `STRIPE_SECRET_KEY` | Secret Manager | Chave secreta da API Stripe (`sk_test_...` em homologação; `sk_live_...` em produção) |
| `STRIPE_WEBHOOK_SECRET` | Secret Manager | Segredo de assinatura HMAC dos webhooks (`whsec_...`) |
| `STRIPE_PRICE_PRO_MENSAL` | Env Cloud Run | Price ID da assinatura mensal |
| `STRIPE_PRICE_PRO_ANUAL` | Env Cloud Run | Price ID da assinatura anual cartão |
| `STRIPE_PRICE_PRO_PIX_ANUAL` | Env Cloud Run | Price ID do passe anual via Pix |
| `FIREBASE_WEB_API_KEY` | Env Cloud Run | Chave pública do Firebase Web SDK (não é segredo; usada só nas telas de login) |
| `FIREBASE_AUTH_DOMAIN` | Env Cloud Run | `constituicaoeosupremo.com.br` ou `constituicao-e-o-supremo.firebaseapp.com` |
| `CONSTITUICAO_ALERTAS_SMTP_*` (ou Resend/Postmark) | Secret Manager | Envio de e-mails transacionais de alertas do STF (Etapa S3) |

**Permissões adicionais na Service Account `constituicao-run` (`scripts/setup_gcp.ps1`):**
- `roles/datastore.user` (leitura/escrita no Cloud Firestore);
- `roles/firebaseauth.admin` (criação de Session Cookies e gestão de Custom Claims `owner`/`editor`);
- `roles/secretmanager.secretAccessor` nos novos segredos Stripe.

---

## 9. Etapas de Implementação (`S0`–`S4`)

Cada etapa é entregue em branch própria a partir de `main`, com TDD (`unittest` usando `RepositorioMemoria` + mocks determinísticos de Firebase/Stripe no CI, sem rede externa), `ruff`, revisão de segurança e Playwright (`1440`, `768`, `360` px).

| Etapa | Branch | Entregável verificável | Critério de aceite |
|---|---|---|---|
| **S0 — Fundação Firebase + Firestore + Stripe Teste** | `feat/s0-fundacao-saas-firebase-stripe` | Dependências (`firebase-admin`, `stripe`) em `pyproject.toml`, modelos + `RepositorioContas` (`Memoria` e `Firestore`), `firestore.rules` (escrita via subagente `firestore-rules-author`), `firestore.indexes.json`, atualização de `setup_gcp.ps1`/`publicar_gcp.ps1` e CLI `promover-owner` | Testes unitários do repositório + regras validadas + provisionamento idempotente documentado |
| **S1 — Autenticação Firebase + Sessão `__session` + Unificação `/revisao`** | `feat/s1-auth-firebase-sessao` | `auth_firebase.py`, rotas `/entrar`, `/criar-conta`, `/recuperar-senha`, `/api/auth/sessao`, `/api/auth/sair`, `/api/conta/me`, unificação de `/revisao` com Custom Claims (`editor`/`owner`) e CSP escopado | Zero `Set-Cookie` nas páginas públicas; login/logout/RBAC cobertos por testes + Playwright |
| **S2 — Cobrança Stripe + Página `/planos`** | `feat/s2-billing-stripe-planos` | `stripe_client.py`, `/planos`, `/planos/sucesso`, `/planos/cancelado`, `/api/billing/checkout`, `/api/billing/portal`, `/api/billing/webhook` idempotente (Cartão Mensal/Anual + Pix Anual) | Testes HMAC válido/inválido, idempotência de webhook duplicado, carência de 3 dias em `payment_failed` e checkout end-to-end em Stripe Test Mode |
| **S3 — Painel do Usuário (`/conta`), Recursos Pro e LGPD** | `feat/s3-painel-usuario-pro-lgpd` | `/conta`, `/conta/favoritos`, `/conta/notas`, `/conta/alertas`, `/conta/privacidade`, botão discreto de salvar/anotar no leitor via hidratação JS, filtros avançados Pro, exportação de dossiê Markdown/PDF, disparo de alertas pós-revisão e exportação/exclusão LGPD | Limite de 10 favoritos no gratuito, recursos Pro bloqueados com upgrade limpo para não-assinantes, exclusão LGPD apagando Stripe + Firestore + Auth, Playwright 1440/768/360 |
| **S4 — Painel do Proprietário (`/admin`), B2B e Go-Live** | `feat/s4-painel-proprietario-admin-b2b` | `/admin`, `/admin/usuarios`, `/admin/b2b`, `/admin/pagamentos`, `/admin/auditoria`, trilha imutável `admin_auditoria`, atualização de [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md) e checklist de virada Stripe Teste → Produção | RBAC `403` para não-`owner`, todas as mutações auditadas com motivo obrigatório, reconciliação Stripe testada e validação Playwright completa |

---

## 10. Checklist de Virada para Produção (Go-Live Comercial)

1. Habilitar **Firebase Authentication** (E-mail/Senha + Google Sign-In) e cadastrar `constituicaoeosupremo.com.br` em *Authorized Domains*.
2. Criar banco **Cloud Firestore (Native)** em `southamerica-east1` e publicar `firestore.rules` + `firestore.indexes.json`.
3. Criar produtos e preços no **Stripe** (primeiro em **Test Mode**, depois em **Live Mode**), habilitar **Customer Portal** e **Pix** (Brasil), e registrar o endpoint `https://constituicaoeosupremo.com.br/api/billing/webhook`.
4. Gravar `STRIPE_SECRET_KEY` e `STRIPE_WEBHOOK_SECRET` no **Google Secret Manager** e publicar via `publicar_gcp.ps1`.
5. Executar `python -m constituicao.contas promover-owner <seu-email>` para habilitar sua conta como proprietário em `/admin` e `/revisao`.
6. Realizar compra real de teste (cartão + Pix), verificar ativação instantânea em `/conta`, testar cancelamento no Portal Stripe e validar recebimento no `/admin/pagamentos`.
