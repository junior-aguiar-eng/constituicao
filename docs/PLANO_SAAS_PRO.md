# Constituição e o Supremo — Plano Técnico SaaS Pro (Contas, Painel do Proprietário e Stripe)

**Data:** 14/12/2026
**Status:** Proposta técnica para revisão antes da implementação
**Stack aprovada:** **Firebase Auth** (E-mail/Senha + Login com Google) + **Cloud Firestore** (`southamerica-east1`) + **Stripe** (Checkout, Cartão Recorrente, Pix Anual, Customer Portal e Webhooks) + **Google Cloud Vertex AI / Gemini API** (`google-genai`, financiada pelos créditos mensais Google Cloud de US$ 10/mês) sobre a infraestrutura existente (**Flask + Cloud Run + Firebase Hosting + SQLite FTS5 read-only**).

**Referências obrigatórias:**
- [ADR-0002 — Vigilância determinística sem triagem intermediária por IA](adr/0002-vigilancia-deterministica-sem-triagem-ia.md) *(permanece 100% preservada: coleta/publicação oficial continua 0% IA)*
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
  - Até **5 explicações didáticas por IA / mês** (configurável via `IA_COTA_GRATUITO`, exigindo conta autenticada para evitar abuso anônimo);
  - Sem alertas automáticos personalizados, sem notas ilimitadas e sem exportação de dossiê.
- **Pro / B2B ativo (`status_assinatura in {'ativo', 'cortesia'}` ou `em_atraso` dentro de 3 dias de carência, e `pro_ate > agora`):**
  - Favoritos, cadernos e anotações **ilimitados** sincronizados na nuvem;
  - Até **150 explicações didáticas por IA / mês** no Pro (e **300/mês por assento** no B2B, configuráveis via env vars), com histórico salvo em `/conta`;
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
6. **`stripe_eventos/{chave}`** — usar o ID da sessão para confirmações de pagamento avulso e o ID do evento nos demais casos. Preservar `event_id` no documento para auditoria.
   - `event_id`, `tipo`, `status` (`processando` | `ok` | `ignorado` | `erro`), `uid_afetado`, `recebido_em`, `processado_em`, `erro`
7. **`admin_auditoria/{log_id}`** *(trilha imutável de ações do proprietário)*
   - `ator_uid`, `ator_email`, `acao`, `alvo_uid`, `motivo`, `antes`, `depois`, `realizada_em`
8. **`explicacoes_ia/{dispositivo_id}__{julgado_id}__v1`** *(cache compartilhado por dispositivo+julgado+versão)*
   - `dispositivo_id`, `julgado_id`, `versao_template` (`"v1"`), `modelo` (ex.: `"gemini-4-hydrogen"`), `hash_fonte` (SHA-256 da síntese oficial + texto do dispositivo + marcos de EC), `conteudo` (JSON validado conforme schema da Seção 6), `tokens_entrada`, `tokens_saida`, `gerado_em`
9. **`usuarios/{uid}/uso_ia/{YYYY-MM}`** *(controle atômico de cota mensal por usuário)*
   - `competencia` (`"2026-12"`), `consumidos` (`int`), `limite` (`int`), `desbloqueados` (`list[str]` de chaves `dispositivo_id__julgado_id` — reler o mesmo julgado no mês não desconta novamente), `atualizado_em`
10. **`ia_metricas_mensais/{YYYY-MM}`** *(circuit breaker de orçamento + dashboard `/admin/ia`)*
    - `geracoes_novas` (`int` — chamadas reais à Vertex AI), `cache_hits` (`int`), `tokens_entrada_total` (`int`), `tokens_saida_total` (`int`), `erros` (`int`), `atualizado_em`

**Índices compostos necessários (`firestore.indexes.json`):**
- `usuarios`: `(plano ASC, status_assinatura ASC, criado_em DESC)` e `(stripe_customer_id ASC)` e `(org_id ASC)`.
- `stripe_eventos`: `(status ASC, recebido_em DESC)`.
- `admin_auditoria`: `(realizada_em DESC)`.
- `explicacoes_ia`: `(dispositivo_id ASC, gerado_em DESC)`.

---

## 4. Integração Stripe (Pagamentos, Pix, Portal e Webhooks)

### 4.1. Catálogo de Planos (preços configuráveis via Secret Manager / Env)

| Oferta | Modo Stripe Checkout | Forma de pagamento | Renovação |
|---|---|---|---|
| **Pro Mensal** | `mode="subscription"` | Cartão de crédito | Automática mensal |
| **Pro Anual (Cartão)** | `mode="subscription"` | Cartão de crédito | Automática anual |
| **Pro Anual (Pix)** | `mode="payment"` (`payment_method_types=["pix"]`) | Pix (pagamento único pré-pago) | Acesso de 365 dias (`pro_ate = now + 365d`), com lembrete de renovação por e-mail 15 dias antes do vencimento |
| **Institucional / B2B** | Sob proposta ou Stripe Invoice/Checkout dedicado | Cartão, Pix ou faturamento | Gerenciado em `/admin/b2b` |

> O Pix anual usa `mode="payment"` e concede um passe pré-pago de 365 dias. O processamento aceita confirmação imediata ou assíncrona. O retorno do navegador não libera o plano.

### 4.2. Rotas de Faturamento

| Rota | Método | Autenticação / Segurança | Comportamento |
|---|---|---|---|
| `/planos` | `GET` | Pública (cache CDN) | Comparativo editorial sóbrio (Gratuito vs. Pro Mensal/Anual/Pix vs. B2B) com FAQ de cancelamento e LGPD |
| `/planos/sucesso` | `GET` | Sessão (`no-store`) | Página de confirmação pós-checkout; consulta status atualizado da conta e redireciona para `/conta` |
| `/planos/cancelado` | `GET` | Pública (`no-store`) | Retorno amigável caso o usuário desista no Checkout |
| `/api/billing/checkout` | `POST` | Sessão + CSRF | Cria/reutiliza `stripe_customer_id`, cria `stripe.checkout.Session` (`allow_promotion_codes=True`, `tax_id_collection={"enabled": True}`, `client_reference_id=uid`, `metadata={"uid": uid, "plano": plano}`) e devolve `{ "checkout_url": "..." }` |
| `/api/billing/portal` | `POST` | Sessão + CSRF | Cria `stripe.billing_portal.Session` apontando de volta para `/conta` (troca de cartão, histórico de faturas/recibos e cancelamento autônomo) |
| `/api/billing/webhook` | `POST` | Assinatura HMAC `Stripe-Signature` (`STRIPE_WEBHOOK_SECRET`), sem CSRF, `no-store` | Verifica a assinatura sobre o corpo bruto, reserva a chave em `stripe_eventos` via transação Firestore e atualiza `usuarios/{uid}` |

### 4.3. Matriz de Webhooks Stripe (100% Idempotentes)

| Evento Stripe | Ação transacional no Firestore |
|---|---|
| `checkout.session.completed` / `checkout.session.async_payment_succeeded` | Exige `payment_status` igual a `paid` ou `no_payment_required` e plano compatível. O Pix confirmado acrescenta 365 dias uma vez por sessão. A assinatura vincula `stripe_subscription_id` e ativa o plano. |
| `customer.subscription.created` / `updated` | Sincroniza plano, status e vigência. Usa `current_period_end` do item com o preço contratado e aceita o campo na raiz para eventos antigos. |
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

## 6. Explicação Didática de Julgados com IA (Vertex AI / Gemini API)

### 6.1. Licenciamento, Faturamento e Uso Correto dos Créditos Google AI Pro

> [!IMPORTANT]
> Em produção, autenticar a Vertex AI pela conta de serviço `constituicao-run`. Confirmar a disponibilidade e a elegibilidade dos créditos no faturamento antes de contar com o benefício mensal.

- **Modelo padrão adotado:** **`gemini-4-hydrogen`** na Vertex AI (`google-genai`, `genai.Client(vertexai=True, project=..., location="global")`), modelo geral recomendado da geração Gemini 4 (1M de contexto, alta precisão jurídica em português e obediência estrita a *Structured Outputs* em JSON Schema):
  - Na homologação de 14/12/2026, a resposta válida usou 1.318 tokens de entrada e 1.572 de saída, incluindo raciocínio. A amostra é insuficiente para prever o custo mensal. Conferir as [tarifas globais do modelo](https://cloud.google.com/model-garden/pricing) e medir uma amostra representativa antes de dimensionar o limite.
  - Uma reabertura com cache válido evita nova inferência. As operações do Firestore continuam sujeitas às condições do projeto.
  - **Fallback configurável por variável de ambiente (`IA_MODELO_GEMINI`):** `gemini-3.8-flash` ou `gemini-3.5-flash-lite` para cenários de altíssimo volume, permitindo alternar sem alterar código.
- **Conformidade estrita com a [ADR-0002](adr/0002-vigilancia-deterministica-sem-triagem-ia.md):**
  - A coleta, ingestão e publicação oficial na linha do tempo continuam **0% IA e 100% determinísticas**.
  - A explicação é uma **camada auxiliar sob demanda**, acionada pelo botão **`Entenda melhor com IA`** e visualmente separada da síntese oficial do STF com selo `IA · Auxiliar`.
  - Formalizar essa fronteira em uma nova **ADR-0005** no início da Etapa `S5`.

### 6.2. Padrão Visual e Estrutural da Explicação ("Entenda melhor com IA")

O backend valida seis seções com o schema `SaidaDidaticaModelo` e acrescenta o rodapé de transparência. Para Hydrogen, a configuração usa `response_mime_type="application/json"`, `thinking_level="LOW"` e `max_output_tokens=6144`.

| Ordem | Rótulo exibido na interface | Campo JSON | Regra de conteúdo e tamanho |
|---|---|---|---|
| **1** | **Em poucas palavras** | `resumo_executivo` | 2 a 3 frases em português claro (máx. 420 caracteres): o que o STF decidiu e o resultado prático, sem juridiquês. |
| **2** | **Qual foi a dúvida constitucional?** | `questao_constitucional` | 1 a 2 frases (máx. 320 caracteres): qual conflito ou problema jurídico em torno do dispositivo chegou ao STF. |
| **3** | **Tese e fundamentos centrais** | `tese_e_fundamentos` | Lista de 2 a 4 bullets objetivos (máx. 240 chars cada) com a *ratio decidendi* ancorada exclusivamente nos dados oficiais do registro. |
| **4** | **Como isso se aplica a este dispositivo** | `conexao_com_o_dispositivo` | 1 parágrafo curto (máx. 380 caracteres) ligando a decisão exatamente ao artigo/parágrafo/inciso/alínea aberto. |
| **5** | **Na prática e em provas** | `impacto_pratico_e_provas` | Lista de 2 a 3 pontos práticos (máx. 240 chars cada), destacando explicitamente a **força do precedente** (vinculante: SV/ADI/ADPF/RG vs. persuasivo/correlato). |
| **6** | **Pontos de atenção** | `pontos_de_atencao` | Lista de 1 a 2 cautelas obrigatórias geradas com apoio determinístico: se julgado antes de Emenda Constitucional que alterou o dispositivo, se decisão de Turma (não vinculante), se há divergência de data na captura ou necessidade de conferir modulação no inteiro teor. |
| **7** | *(Rodapé fixo do bloco)* | `limites_da_fonte` | Texto transparente padrão: explicação auxiliar gerada por IA exclusivamente a partir dos dados públicos oficiais do registro; consulte o inteiro teor no STF para aplicação em caso concreto. |

**Exemplo ilustrativo de renderização (ex.: `Art. 1º · Inciso III` — `Súmula Vinculante 11`):**
- **Em poucas palavras:** O STF fixou que o uso de algemas é medida excepcional e só pode ocorrer quando houver resistência, fundado receio de fuga ou perigo concreto à integridade física do preso ou de terceiros. A autoridade precisa justificar o uso por escrito, sob pena de responsabilidade e possível nulidade do ato.
- **Qual foi a dúvida constitucional?** Definir até onde a atuação policial e judicial pode restringir fisicamente um preso ou conduzido sem violar a dignidade da pessoa humana (Art. 1º, III).
- **Tese e fundamentos centrais:**
  - A regra geral é a não utilização de algemas, como decorrência direta da dignidade da pessoa humana.
  - Exceções exigem três hipóteses taxativas: resistência, fundado receio de fuga ou perigo à integridade física própria ou alheia.
  - A excepcionalidade deve ser justificada por escrito pela autoridade responsável.
- **Como isso se aplica a este dispositivo:** Concretiza o princípio da dignidade da pessoa humana (Art. 1º, III) como limite imediato à força estatal na condução e custódia de pessoas.
- **Na prática e em provas:**
  - **Força vinculante:** por ser Súmula Vinculante, obriga toda a Administração Pública e os demais órgãos do Poder Judiciário; seu descumprimento admite Reclamação direta ao STF.
  - Cobrança clássica em OAB e concursos: o uso imotivado gera responsabilidade disciplinar, civil e penal do agente e pode anular a prisão ou o ato processual.
- **Pontos de atenção:**
  - Confira no registro oficial da Súmula Vinculante 11 os precedentes que a originaram e eventuais hipóteses de nulidade relativa analisadas caso a caso no STF.

**Travas determinísticas contra alucinação (validação no backend Python):**
1. **Contexto fechado (grounding estrito):** o prompt recebe *somente* o texto do dispositivo da CF/88, seus marcos de EC (`marcos_emenda`), a síntese oficial do STF, a categoria (`Súmula vinculante`, `Controle concentrado`, `Repercussão geral`, `Súmula`, `Correlato`), órgão, relator, datas, `tema_rg` e eventuais divergências — proibindo inventar fatos, votos divergentes ou precedentes externos.
2. **Coerência de força vinculante:** se `vinculante == False`, o validador rejeita ou injeta aviso determinístico caso a saída use termos como *"efeito vinculante erga omnes"*.
3. **Invalidação automática por `hash_fonte`:** se uma revisão humana atualizar a síntese ou o texto do dispositivo (ex.: nova EC), o hash muda e a explicação antiga é regenerada sob demanda.

### 6.3. Economia via Cache Compartilhado + Cotas Mensais + Circuit Breaker

- **Cache compartilhado (`explicacoes_ia`):** a explicação de um par `(dispositivo_id, julgado_id, versao_template)` é gerada **uma única vez** na Vertex AI e servida do Firestore para todos os usuários seguintes em <50 ms (**custo incremental = US$ 0,00**).
- **Cota mensal por conta (`usuarios/{uid}/uso_ia/{YYYY-MM}`):**
  - **Visitante anônimo:** vê o botão **`Entenda melhor com IA`** com convite limpo para entrar ou criar conta gratuita (zero consumo anônimo de API).
  - **Gratuito:** **5 explicações/mês** (`IA_COTA_GRATUITO=5`) — reler um julgado já desbloqueado no mesmo mês **não** consome novo crédito.
  - **Pro:** **150 explicações/mês** (`IA_COTA_PRO=150`).
  - **B2B:** **300 explicações/mês por assento** (`IA_COTA_B2B=300`).
  - Transação Firestore garante atomicidade do débito de cota (sem *race condition* por cliques simultâneos) e devolve o crédito se a chamada à Vertex AI falhar.
- **Limite mensal de gerações** em `ia_metricas_mensais/{YYYY-MM}`. A configuração `IA_LIMITE_GLOBAL_GERACOES_MES=800` limita a quantidade de gerações, sem garantir um valor máximo de faturamento. Ao atingir o teto, o cache permanece disponível e novas gerações retornam `503`.

### 6.4. Fluxo de UX, Visibilidade de Saldo/Reset e Rotas da Camada de IA

- **Endpoints:**
  - `GET /api/conta/me` (`Cache-Control: private, no-store`): já retorna o resumo atualizado de `uso_ia` para que o usuário saiba seu saldo e data de renovação **antes mesmo de consumir crédito**:
    ```json
    "uso_ia": {
      "competencia": "2026-12",
      "consumidos": 3,
      "limite": 5,
      "restantes": 2,
      "percentual_uso": 60,
      "reseta_em": "2027-01-01T00:00:00Z",
      "reseta_em_br": "01/01/2027",
      "desbloqueados_mes": ["item-7__sv-11", "item-104__re-1387795"]
    }
    ```
  - `POST /api/ia/explicar` (autenticado via `__session` + CSRF, `Cache-Control: private, no-store`, body `{ "dispositivo_id": "...", "julgado_id": "..." }`): retorna o JSON da explicação + o objeto `uso_ia` atualizado + `ja_desbloqueado` (`bool`).
- **Controle e transparência para o usuário no leitor (`/titulo/*`, `/cf/*`):**
  - **Antes de clicar:** dentro de `.tl-ficha`, o botão **`Entenda melhor com IA`** exibe o contexto de uso de forma discreta:
    - se o julgado ainda não foi aberto no mês: `Entenda melhor com IA` + legenda `2 de 5 restantes · renova em 01/01/2027`;
    - se o julgado **já foi desbloqueado no mês**: `Entenda melhor com IA (já desbloqueado)` — reabrir não desconta novo crédito;
    - se a cota zerou (`restantes == 0`): exibe `5 de 5 usadas este mês · renova em 01/01/2027`, mantém reabertura livre dos julgados já desbloqueados no mês e apresenta CTA limpo para o Plano Pro (150/mês).
  - **Após abrir:** renderiza bloco visualmente distinto (borda lateral verde-sutil + selo `IA · Auxiliar`) com as 6 seções padronizadas, rodapé de transparência e barra compacta `Usadas X de Y · Restam Z · Renova em DD/MM/AAAA`.
- **Painel de controle do usuário em `/conta`:**
  - **Cartão "Uso de IA no mês":** barra de progresso visual (`consumidos / limite`), número exato de consultas usadas e disponíveis, data exata do próximo reset (`01/MM/AAAA às 00:00 UTC`) e contador regressivo em dias;
  - **Histórico do mês:** lista clicável de todos os julgados já desbloqueados na competência atual (com acesso imediato sem consumir novos créditos).

---

## 7. Painel de Conta do Proprietário (`/admin`)

Todas as rotas `/admin*` e `/api/admin/*` exigem sessão Firebase válida com Custom Claim `role == 'owner'`, proteção CSRF em mutações e `Cache-Control: private, no-store`. Acesso de qualquer outro usuário retorna `403`.

### Módulos do `/admin`
1. **Dashboard Executivo (`/admin`):**
   - KPIs comerciais em tempo real: total de contas, assinantes Pro ativos (quebrados por Mensal, Anual Cartão, Anual Pix, Cortesia e B2B), assinaturas `em_atraso`, cancelamentos nos últimos 30 dias, **MRR estimado**, consumo mensal de IA (gerações novas vs. *cache hit rate*) e candidatos pendentes em `/revisao`.
2. **Gestão de Usuários (`/admin/usuarios` e `/admin/usuarios/<uid>`):**
   - Busca por e-mail ou UID; filtro por plano (`gratuito`/`pro_*`/`b2b`) e status (`ativo`/`em_atraso`/`cancelado`/`cortesia`).
   - Ações do proprietário (todas exigem `motivo` obrigatório e gravam snapshot antes/depois em `admin_auditoria`):
     - **Conceder / estender cortesia Pro** (escolhendo data limite `pro_ate`);
     - **Revogar acesso Pro manual**;
     - **Ajustar cota extra de IA** no mês atual (suporte/cortesia);
     - **Alterar papel (`leitor` ↔ `editor`)** para delegar revisão jurisprudencial em `/revisao` sem compartilhar token fixo;
     - **Sincronizar com Stripe** (força leitura do estado real na API do Stripe para resolver divergências de suporte).
3. **Gestão B2B / Institucional (`/admin/b2b`):**
   - Criar e gerenciar organizações (escritórios, cursinhos, faculdades) com `limite_assentos`, `vigencia_ate`, vínculo automático por domínio de e-mail ou convite nominal de membros.
4. **Monitor de Pagamentos e Webhooks (`/admin/pagamentos`):**
   - Tabela dos últimos eventos em `stripe_eventos` filtráveis por `ok` / `erro`, exibição da mensagem de erro e ação de reconciliação segura por `stripe_customer_id`.
5. **Governança de IA (`/admin/ia`):**
   - Gerações novas vs. reaproveitadas do cache no mês, consumo de tokens, proximidade do *circuit breaker* mensal (`IA_LIMITE_GLOBAL_GERACOES_MES`), e botão para invalidar/regenerar explicação específica de um julgado quando necessário.
6. **Trilha de Auditoria (`/admin/auditoria`):**
   - Log cronológico imutável de todas as ações executadas no `/admin` (quem, quando, alvo, motivo, antes e depois).

---

## 8. Estrutura de Código Prevista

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
├── ia/
│   ├── __init__.py
│   ├── schema_explicacao.py       # JSON Schema determinístico + validador pós-geração + hash_fonte
│   ├── cliente_gemini.py          # Vertex AI / google-genai com Structured Outputs + mock determinístico
│   ├── servico_explicacao.py      # Cache Firestore + débito atômico de cota + circuit breaker mensal
│   └── rotas_ia.py                # Blueprint POST /api/ia/explicar + gestão de cache em /admin/ia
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
    └── conta_leitor.js            # Hidratação leve (GET /api/conta/me + botão Explicação IA) no leitor
```

**Segurança e CSP:**
- Rotas públicas de leitura (`/`, `/titulo/*`, `/cf/*`) mantêm CSP restrito a `'self'` (mais analytics opcional).
- Somente as rotas de autenticação (`/entrar`, `/criar-conta`, `/recuperar-senha`) ampliam `script-src`/`connect-src`/`frame-src` estritamente para as origens oficiais do Firebase Auth e Google Sign-In (`https://www.gstatic.com`, `https://identitytoolkit.googleapis.com`, `https://securetoken.googleapis.com`, `https://apis.google.com`, `https://constituicao-e-o-supremo.firebaseapp.com`).

---

## 9. Segredos, Variáveis de Ambiente e Provisionamento GCP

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
| `IA_VERTEX_PROJECT` / `IA_VERTEX_LOCATION` | Env Cloud Run | Projeto GCP (`constituicao-e-o-supremo`) e endpoint Vertex AI (`global` recomendado para `gemini-4-hydrogen`) |
| `IA_MODELO_GEMINI` | Env Cloud Run | Modelo padrão (`gemini-4-hydrogen`; fallback opcional `gemini-3.8-flash` / `gemini-3.5-flash-lite`) |
| `IA_COTA_GRATUITO` / `IA_COTA_PRO` / `IA_COTA_B2B` | Env Cloud Run | Limites mensais por conta (`5`, `150`, `300`) |
| `IA_LIMITE_GLOBAL_GERACOES_MES` | Env Cloud Run | *Circuit breaker* global mensal de novas gerações na Vertex AI (padrão `800`) |
| `CONSTITUICAO_ALERTAS_SMTP_*` (ou Resend/Postmark) | Secret Manager | Envio de e-mails transacionais de alertas do STF (Etapa S3) |

**APIs e permissões adicionais na Service Account `constituicao-run` (`scripts/setup_gcp.ps1`):**
- Habilitar API `aiplatform.googleapis.com` (Vertex AI) + `firestore.googleapis.com` + `identitytoolkit.googleapis.com`;
- `roles/datastore.user` (leitura/escrita no Cloud Firestore);
- `roles/firebaseauth.admin` (criação de Session Cookies e gestão de Custom Claims `owner`/`editor`);
- `roles/aiplatform.user` (chamadas Gemini via Vertex AI sem chave estática);
- `roles/secretmanager.secretAccessor` nos novos segredos Stripe.

---

## 10. Etapas de Implementação (`S0`–`S6`)

Cada etapa é entregue em branch própria a partir de `main`, com TDD (`unittest` usando `RepositorioMemoria` + mocks determinísticos de Firebase/Stripe/Gemini no CI, sem rede externa), `ruff`, revisão de segurança e Playwright (`1440`, `768`, `360` px).

| Etapa | Branch | Entregável verificável | Critério de aceite |
|---|---|---|---|
| **S0 — Fundação Firebase + Firestore + Stripe Teste** | `feat/s0-fundacao-saas-firebase-stripe` | Dependências (`firebase-admin`, `stripe`, `google-genai`) em `pyproject.toml`, modelos + `RepositorioContas` (`Memoria` e `Firestore`), `firestore.rules` (escrita via subagente `firestore-rules-author`), `firestore.indexes.json`, atualização de `setup_gcp.ps1`/`publicar_gcp.ps1` e CLI `promover-owner` | Testes unitários do repositório + regras validadas + provisionamento idempotente documentado |
| **S1 — Autenticação Firebase + Sessão `__session` + Unificação `/revisao`** | `feat/s1-auth-firebase-sessao` | `auth_firebase.py`, rotas `/entrar`, `/criar-conta`, `/recuperar-senha`, `/api/auth/sessao`, `/api/auth/sair`, `/api/conta/me`, unificação de `/revisao` com Custom Claims (`editor`/`owner`) e CSP escopado | Zero `Set-Cookie` nas páginas públicas; login/logout/RBAC cobertos por testes + Playwright |
| **S2 — Cobrança Stripe + Página `/planos`** | `feat/s2-billing-stripe-planos` | `stripe_client.py`, `/planos`, `/planos/sucesso`, `/planos/cancelado`, `/api/billing/checkout`, `/api/billing/portal`, `/api/billing/webhook` idempotente (Cartão Mensal/Anual + Pix Anual) | Testes HMAC válido/inválido, idempotência de webhook duplicado, carência de 3 dias em `payment_failed` e checkout end-to-end em Stripe Test Mode |
| **S3 — Painel do Usuário (`/conta`), Recursos Pro e LGPD** | `feat/s3-painel-usuario-pro-lgpd` | `/conta`, `/conta/favoritos`, `/conta/notas`, `/conta/alertas`, `/conta/privacidade`, botão discreto de salvar/anotar no leitor via hidratação JS, filtros avançados Pro, exportação de dossiê Markdown/PDF, disparo de alertas pós-revisão e exportação/exclusão LGPD | Limite de 10 favoritos no gratuito, recursos Pro bloqueados com upgrade limpo para não-assinantes, exclusão LGPD apagando Stripe + Firestore + Auth, Playwright 1440/768/360 |
| **S4 — Painel do Proprietário (`/admin`), B2B e Monitoramento** | `feat/s4-painel-proprietario-admin-b2b` | `/admin`, `/admin/usuarios`, `/admin/b2b`, `/admin/pagamentos`, `/admin/ia`, `/admin/auditoria`, trilha imutável `admin_auditoria` e atualização de [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md) | RBAC `403` para não-`owner`, todas as mutações auditadas com motivo obrigatório, reconciliação Stripe testada e validação Playwright completa |
| **S5 — "Entenda melhor com IA" (Vertex AI / Gemini) + Cotas + Cache** | `feat/s5-explicacao-didatica-gemini-ia` | `ADR-0005`, `src/constituicao/ia/` (JSON Schema determinístico de 6 seções + rodapé + validador anti-alucinação + cliente `google-genai` Vertex AI `gemini-4-hydrogen` + cache compartilhado Firestore + cota atômica 5/150/300 + *circuit breaker* mensal), botão **`Entenda melhor com IA`** no leitor, medidor em `/conta` e controles em `/admin/ia` | Validação de schema rigorosa, cache hit sem nova chamada Vertex AI, reler mesmo julgado no mês não consome cota, bloqueio 429 ao atingir limite mensal (com CTA Pro), circuit breaker testado e Playwright 1440/768/360 |
| **S6.1 — Bloco de Estudo Ativo: Base + Estudado + Cadernos + Barra Contextual** | `feat/s6-1-bloco-estudo-base` | Modelos (`Marcacao`, `Estudado`, `Caderno` + limites em `DireitosPlano`), `RepositorioMemoria` + `RepositorioFirestore` + LGPD, `firestore.rules` (via `firestore-rules-author`), `GET /api/conta/leitor-estado`, `/api/conta/estudados/<slug>`, `/api/conta/cadernos*`, `/conta/cadernos` e barra contextual sóbria no leitor | Limites de plano aplicados no backend, LGPD export/exclusão cobrindo novas subcoleções, `ruff`, `unittest` e Playwright 1440/768/360 |
| **S6.2 — Bloco de Estudo Ativo: Motor de Grifos (`grifos.js`) + `/conta/grifos`** | `feat/s6-2-grifos-marcacoes` | Rotas `/api/conta/marcacoes*`, motor client-side em JS puro (`TreeWalker` + offset/fallback + 5 cores editoriais + sobreposição + popover + atalho `G`/`Esc`) e listagem em `/conta/grifos` | Ancoragem preservando HTML interno, limites de plano e 200 palavras, `ruff`, `unittest` e Playwright E2E |
| **S6.3 — Bloco de Estudo Ativo: Remissões Internas da CF/88 (`SCHEMA_VERSION = 3`)** | `feat/s6-3-remissoes-internas-cf88` | Parser determinístico em `ingestao.py` populando `remissoes_internas` (SQLite v3), `GET /api/dispositivos/<slug>/remissoes` e painel inline unificado (*Remissões na CF/88* + *Conexões via STF*) | Schema v3 validado com erro explícito em banco incompatível, zero escrita em `GET`, salto entre Títulos testado no Playwright |
| **S7.1 — UX Barra Contextual + Prévia Inline de Remissões + Marcos de EC no Texto** | `feat/s7-1-ux-barra-remissoes-ec` | Descobrabilidade da barra (`cursor: pointer`, realce *hover*, botão discreto `Estudo`, `item_num`), `GET /api/dispositivos/<slug>/previa` com expansão inline nas remissões, badges de EC no texto e filtro *"Somente alterados por EC"* | Zero mudança de schema, `ruff`, `unittest` e Playwright 1440/768/360 |
| **S7.2 — Enriquecimento Oficial STF (`SCHEMA_VERSION = 4`)** | `feat/s7-2-enriquecimento-espelhos-stf` | Cruzamento determinístico com `busca-espelhos-ac-stf.json` + `alternativas-pdfs-confirmadas-stf.json` (`relator_acordao`, link *Acompanhamento Processual no STF*, datas/PDFs confirmados) + migração `v1/v2/v3 → v4` | Migração testada em banco descartável, `SchemaIncompativelError`, zero escrita em `GET` |
| **S7.3 — Progresso Inteligente de Estudo (Artigos + Dispositivos)** | `feat/s7-3-progresso-titulos-global` | Contagem oficial de artigos por Título/Global, barra de progresso no topo do Título e no Sumário esquerdo em tempo real, e painel de progresso global em `/conta/estudados` | Atualização imediata sem recarregar página, `ruff`, `unittest` e Playwright 1440/768/360 |
| **S7.4 — Meta Diária + Cronômetro / Pomodoro Persistente** | `feat/s7-4-meta-cronometro-pomodoro` | Subcoleção Firestore `estudo_diario/{YYYY-MM-DD}`, `firestore.rules` (via `firestore-rules-author`), LGPD, `/api/conta/ritmo-estudo`, `/meta-estudo`, `/sessoes-estudo`, `cronometro.js` persistente entre Títulos e card de ritmo/sequência em `/conta` | Limites e CSRF validados, persistência entre Títulos, `ruff`, `unittest` e Playwright 1440/768/360 |

---

## 11. Checklist de Virada para Produção (Go-Live Comercial)

1. Habilitar **Firebase Authentication** (E-mail/Senha + Google Sign-In) e cadastrar `constituicaoeosupremo.com.br` em *Authorized Domains*.
2. Criar banco **Cloud Firestore (Native)** em `southamerica-east1` e publicar `firestore.rules` + `firestore.indexes.json`.
3. Conferir a Vertex AI, os créditos e a moeda dos alertas no projeto `constituicao-e-o-supremo`. O orçamento observado na homologação estava em reais.
4. Criar produtos e preços no **Stripe** (primeiro em **Test Mode**, depois em **Live Mode**), habilitar **Customer Portal** e **Pix** (Brasil), e registrar o endpoint `https://constituicaoeosupremo.com.br/api/billing/webhook`.
5. Gravar `STRIPE_SECRET_KEY` e `STRIPE_WEBHOOK_SECRET` no **Google Secret Manager** e publicar via `publicar_gcp.ps1`.
6. Executar `python -m constituicao.contas promover-owner <seu-email>` para habilitar sua conta como proprietário em `/admin` e `/revisao`.
7. Realizar teste real de ponta a ponta (cartão + Pix, desbloqueio de explicação didática com IA verificando cache hit no 2º acesso, cancelamento no Portal Stripe e conferência em `/admin/pagamentos` e `/admin/ia`).
