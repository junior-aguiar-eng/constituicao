# Guia de Deploy e Operação — Constituição e o Supremo

Referência arquitetural: [ADR-0003](adr/0003-estrategia-producao-sqlite-readonly.md) e [ARQUITETURA.md](ARQUITETURA.md).

Domínio oficial: `https://constituicaoeosupremo.com.br` (Registro.br).

## 1. Arquitetura recomendada no Google Cloud (com benefícios Google AI Pro)

```text
Usuário / Googlebot
  └── https://constituicaoeosupremo.com.br (Registro.br DNS: TXT + A)
        └── Firebase Hosting (SSL gratuito + CDN global)
              ├── Páginas públicas (/, /titulo/*, /cf/*, /robots.txt, /sitemap.xml)
              │     └── Cache CDN s-maxage=3600 (zero Set-Cookie)
              ├── /revisao* e /api/revisao/*
              │     └── Cache-Control: private, no-store + cookie __session
              └── Rewrite → Cloud Run (southamerica-east1 · São Paulo)
                    ├── --max-instances 1 · --min-instances 0 · 1 GiB RAM · 1 vCPU
                    ├── Gunicorn (constituicao.wsgi:app) + SQLite mode=ro em GET
                    ├── Secret Manager (CONSTITUICAO_SECRET_KEY, CONSTITUICAO_REVISAO_TOKEN)
                    └── Bucket GCS versionado privado (snapshots .sqlite3 + .sha256)
```

**Por que Firebase Hosting na frente do Cloud Run em São Paulo:**
- O mapeamento nativo de domínio customizado do Cloud Run não está disponível em `southamerica-east1`; um Load Balancer HTTP(S) externo custaria ~US$ 18+/mês fixos.
- O Firebase Hosting oferece **SSL automático gratuito**, **CDN global**, suporte ao domínio raiz (`constituicaoeosupremo.com.br`) + `www` via registros `TXT`/`A` padrão no Registro.br e encaminha o cookie `__session` ao Cloud Run para manter `/revisao` funcionando pela internet.
- **Benefício Google AI Pro:** ative o benefício do **Google Developer Program** em [developers.google.com/program/my-benefits](https://developers.google.com/program/my-benefits) para receber **US$ 10/mês recorrentes em créditos Google Cloud**, somados às cotas *Always Free* (Cloud Run, Cloud Build, Secret Manager e Firebase Hosting). Com a arquitetura acima, o custo líquido mensal esperado fica em **US$ 0,00**.

## 2. Variáveis de ambiente e segredos de produção

Nunca versione `.env` ou segredos no Git. Em produção, os segredos ficam no **Google Secret Manager**:

| Variável | Origem | Obrigatória | Finalidade |
|---|---|---|---|
| `CONSTITUICAO_ENV` | Env Cloud Run | **Sim** | `production` (ativa `SESSION_COOKIE_SECURE=True` e hardening de produção) |
| `CONSTITUICAO_PUBLIC_URL` | Env Cloud Run | **Sim** | `https://constituicaoeosupremo.com.br` (usada em `<link rel="canonical">`, `robots.txt` e `sitemap.xml`) |
| `CONSTITUICAO_DB` | Env Dockerfile | Recomendada | `/app/instance/cf-stf.sqlite3` |
| `CONSTITUICAO_GCS_BUCKET` | Env Cloud Run | **Sim** (para `/revisao` online) | Bucket GCS privado onde o snapshot validado `.sqlite3` + `.sha256` é salvo |
| `CONSTITUICAO_GCS_OBJECT` | Env Cloud Run | Opcional | Chave do snapshot no bucket (padrão: `producao/cf-stf.sqlite3`) |
| `CONSTITUICAO_SECRET_KEY` | Secret Manager | **Sim** | Assinatura das sessões Flask (mínimo 32 bytes aleatórios) |
| `CONSTITUICAO_REVISAO_TOKEN` | Secret Manager | **Sim** (para `/revisao`) | Token longo e único para autenticar `/revisao` (*fail-closed* se ausente) |

## 3. Passo a passo de publicação (P2 → P5)

### Etapa P2 — Projeto GCP, créditos Google AI Pro e provisionamento

1. Ative os créditos mensais do Google AI Pro em [developers.google.com/program/my-benefits](https://developers.google.com/program/my-benefits) e verifique qual Conta de Faturamento (`Billing Account`) recebeu o crédito.
2. Crie um **Alerta de Orçamento** no Google Cloud Billing em **US$ 5** (50%) e **US$ 9** (90%) do crédito mensal.
3. Execute o provisionamento idempotente (cria projeto, habilita APIs, cria conta de serviço de menor privilégio `constituicao-run`, repositório Artifact Registry, bucket GCS versionado privado e segredos no Secret Manager):

```powershell
.\scripts\setup_gcp.ps1 -ProjectId constituicao-e-o-supremo -CriarProjeto -BillingAccountId "<SEU_BILLING_ACCOUNT_ID>"
```

4. Vincule o projeto ao Firebase Hosting (uma única vez):

```powershell
npx --yes firebase-tools login
npx --yes firebase-tools projects:addfirebase constituicao-e-o-supremo
```

### Etapa P3 — Build, envio inicial do banco e deploy (Cloud Run + Firebase Hosting)

Antes da primeira publicação, confirme que `instance/cf-stf.sqlite3` foi gerado localmente com a base oficial do STF:

```powershell
# (Apenas se o banco local ainda não existir)
uv run --locked python -X utf8 -m constituicao.ingestao data/bruto/constituicao-stf.json
```

Execute o script reproduzível de publicação (roda `ruff`, `unittest`, valida e envia o snapshot inicial ao GCS sem sobrescrever snapshots futuros, constrói a imagem no Cloud Build, publica no Cloud Run + Firebase Hosting e executa smoke checks HTTP):

```powershell
.\scripts\publicar_gcp.ps1 -ProjectId constituicao-e-o-supremo
```

> **Proteção contra sobrescrita:** após o primeiro deploy, `publicar_gcp.ps1` **preserva** o snapshot já existente no GCS (onde ficam as decisões aprovadas em `/revisao`). Passe `-EnviarBanco` **somente** quando quiser substituir explicitamente o snapshot de produção pelo banco local.

### Publicação automática pelo GitHub (uso normal)

Depois de cada merge na `main` com CI verde, `.github/workflows/deploy.yml` espera a aprovação no ambiente
`producao`. Aprovado, cria uma revisão sem tráfego, confere as páginas principais e só então direciona o site
para ela. Se a conferência falhar, o site continua na revisão anterior. Decisão na
[ADR-0010](adr/0010-deploy-pelo-github-com-aprovacao.md).

**Configuração única, antes do primeiro uso:**

1. No GitHub, em **Settings → Environments → New environment**, crie `producao`. Marque **Required reviewers**,
   inclua a sua conta e salve. Deixe **Prevent self-review** desmarcado.
2. No [Cloud Shell](https://shell.cloud.google.com/?project=constituicao-e-o-supremo), execute
   `scripts/setup_deploy_github.sh`.

**Para publicar:** abra a execução em **Actions → Deploy**, toque em **Review deployments**, marque `producao` e aprove.

**Limites:**

- As páginas públicas ficam até uma hora em cache no Firebase Hosting. O texto antigo pode aparecer nesse período.
- O fluxo não publica mudanças em `firebase.json`, `firebase-public/` ou `firestore.rules`, nem variáveis, segredos
  ou o job de vigilância. Para isso, use `publicar_gcp.ps1` ou o comando próprio.

**Para voltar à revisão anterior:**

```bash
gcloud run revisions list --service constituicao-e-o-supremo --region southamerica-east1
gcloud run services update-traffic constituicao-e-o-supremo --region southamerica-east1 --to-revisions NOME=100
```

### Etapa P4 — Domínio `constituicaoeosupremo.com.br` no Registro.br

1. No Console do Firebase (**Hosting → Adicionar domínio personalizado**), cadastre:
   - `constituicaoeosupremo.com.br` (domínio principal)
   - `www.constituicaoeosupremo.com.br` (redirecionamento 301 para `constituicaoeosupremo.com.br`)
2. No [Painel do Registro.br](https://registro.br/painel/dominios/?dominio=constituicaoeosupremo.com.br) (**DNS → Editar zona**), adicione exatamente os registros exibidos pelo Firebase Hosting:
   - Registro `TXT` de verificação de propriedade na raiz (`@`);
   - Registros `A` na raiz (`@`) e em `www` apontando para os IPs informados pelo Firebase Hosting (remova eventuais registros `A`/`AAAA` antigos conflitantes).
3. Aguarde a propagação DNS e o provisionamento automático do certificado SSL/TLS (geralmente entre 15 minutos e 2 horas).
4. Valide o domínio final em HTTPS:
   - `https://constituicaoeosupremo.com.br/saude` (`200 OK`, `schema_version: 2`)
   - `https://constituicaoeosupremo.com.br/robots.txt` (`200 OK`)
   - `https://constituicaoeosupremo.com.br/sitemap.xml` (`200 OK`)
   - `https://constituicaoeosupremo.com.br/revisao` (`302` para `/revisao/entrar`, cookie `__session` com `Secure; HttpOnly; SameSite=Lax`)

### Etapa P5 — Indexação e operação contínua

1. Cadastre `https://constituicaoeosupremo.com.br` no **Google Search Console** (validação via `TXT` no Registro.br) e envie o sitemap `https://constituicaoeosupremo.com.br/sitemap.xml`.
2. Para acessar o painel editorial `/revisao` em produção, consulte o token no Secret Manager (sem gravar em disco):

```powershell
gcloud secrets versions access latest --secret=CONSTITUICAO_REVISAO_TOKEN --project=constituicao-e-o-supremo
```

## 4. Execução WSGI local / alternativa em VM Linux

O entrypoint WSGI oficial é `constituicao.wsgi:app`:

```bash
uv run --with gunicorn gunicorn -w 4 -b 127.0.0.1:8000 constituicao.wsgi:app
```

A aplicação envia em todas as respostas:
- `Content-Security-Policy` restritivo (sem JS/CSS inline)
- `X-Frame-Options: DENY`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Cache-Control: private, no-store` em `/revisao*` e `/api/revisao/*`
- `Cache-Control: public, max-age=300, s-maxage=3600` em páginas públicas `GET` (sem `Set-Cookie`)

## 5. Backup online, sincronização GCS e restauração verificada

```powershell
# Criar backup local consistente mesmo com WAL ativo (+ arquivo .sha256)
uv run --locked python -X utf8 -m constituicao.backup criar backups/cf-stf-backup.sqlite3

# Validar integridade, checksum e restaurar atomicamente
uv run --locked python -X utf8 -m constituicao.backup restaurar backups/cf-stf-backup.sqlite3

# Baixar snapshot atual de produção do GCS para inspeção ou backup local
gcloud storage cp gs://constituicao-e-o-supremo-backups/producao/cf-stf.sqlite3 backups/prod-cf-stf.sqlite3
gcloud storage cp gs://constituicao-e-o-supremo-backups/producao/cf-stf.sqlite3.sha256 backups/prod-cf-stf.sqlite3.sha256
```

Como o bucket GCS é criado com **versionamento de objetos** (`--versioning`), qualquer decisão incorreta ou falha pode ser revertida restaurando uma geração anterior do objeto `producao/cf-stf.sqlite3` e reiniciando a revisão do Cloud Run.

## 6. Rotinas periódicas (Camada 1 + Link Rot)

- **Vigilância determinística semanal (Camada 1 — execução real em nuvem):**
  - Localmente:
    ```powershell
    uv run --locked python -X utf8 -m constituicao.vigilancia --fonte todas --json
    ```
  - Em produção (Cloud Run Job + Cloud Scheduler, usando a mesma imagem Docker via `/app/executar_vigilancia_cloud.sh`):
    ```powershell
    .\scripts\publicar_gcp.ps1 -ProjectId constituicao-e-o-supremo -AtualizarJobVigilancia
    ```
    O job baixa o snapshot atual do GCS, executa a sentinela determinística (`exit 0` ok, `exit 2` parcial preservando dados válidos) e reenvia o snapshot atualizado com os candidatos em fila (sem jamais publicar na linha do tempo pública antes da revisão humana). Para agendar toda segunda-feira às 06:00 BRT, crie um gatilho no **Cloud Scheduler** apontando para o Cloud Run Job `constituicao-e-o-supremo-vigilancia` (`0 6 * * 1`, fuso `America/Sao_Paulo`).
  - Observação: `.github/workflows/vigilancia.yml` é uma verificação semanal de CI (*dry-check* da suíte determinística) e não altera o banco de produção.
- **Verificador periódico de links oficiais (com rate-limit respeitoso):**
  ```powershell
  uv run --locked python -X utf8 -m constituicao.verificador_links --limite 100 --intervalo 0.5 --json
  ```
  Links quebrados são sinalizados discretamente sem jamais apagar a URL histórica oficial do STF.
- **Revisão humana (Camada 2):** acesse `https://constituicaoeosupremo.com.br/revisao` (cada decisão sincroniza automaticamente o snapshot verificado ao GCS) ou conecte o servidor MCP local (`uv run --locked python -X utf8 -m constituicao.vigilancia.mcp_revisao`).

## 7. Checklist de homologação pré-deploy

- [ ] `uv run --locked ruff check .` e `ruff format --check .` aprovados
- [ ] `uv run --locked python -X utf8 -m unittest discover -s tests -v` aprovado
- [ ] `uv run --with playwright python -X utf8 tests/validar_navegador.py` aprovado (`1440`, `768`, `360` px)
- [ ] `GET /saude` respondendo `200 OK` com `schema_version` esperado (`2`)
- [ ] `CONSTITUICAO_SECRET_KEY` e `CONSTITUICAO_REVISAO_TOKEN` definidos no Google Secret Manager
- [ ] Alerta de orçamento configurado no Google Cloud Billing (US$ 5 e US$ 9)
- [ ] Rotina de backup + teste de restauração verificados

## 8. Operação SaaS Pro (Firebase Auth, Firestore, Stripe e `/admin`)

> **Antes de publicar** — O script `publicar_gcp.ps1` atualiza as variáveis e os segredos editoriais com `--update-env-vars` e `--update-secrets`, preservando os demais parâmetros do serviço. Configure as variáveis SaaS no Cloud Run antes de habilitar cada integração. A homologação local não verifica as permissões da conta de serviço do Cloud Run.

1. **Provisionar APIs e permissões IAM SaaS:**
   ```powershell
   .\scripts\setup_gcp.ps1 -ProjectId constituicao-e-o-supremo -HabilitarSaaS
   ```
   O script não cria o banco. Confirmar que `(default)` existe em modo Native em `southamerica-east1`. Conferir o app web, os provedores de autenticação e o domínio autorizado no console do Firebase. Usar os valores do app em `FIREBASE_WEB_API_KEY`, `FIREBASE_AUTH_DOMAIN` e `FIREBASE_PROJECT_ID`. Para a Vertex AI, definir `IA_VERTEX_PROJECT` e `IA_VERTEX_LOCATION=global`.

   Publicar `firestore.rules` e `firestore.indexes.json` via Firebase CLI e aguardar os índices ficarem prontos:
   ```powershell
   firebase deploy --only firestore --project constituicao-e-o-supremo
   ```
2. **Segredos Stripe no Google Secret Manager (nunca no Git):**
   - `STRIPE_SECRET_KEY` (`sk_test_...` em homologação; `sk_live_...` em produção)
   - `STRIPE_WEBHOOK_SECRET` (`whsec_...` do endpoint `https://constituicaoeosupremo.com.br/api/billing/webhook`)
   - Variáveis de preço no Cloud Run: `STRIPE_PRICE_PRO_MENSAL`, `STRIPE_PRICE_PRO_ANUAL` e `STRIPE_PRICE_PRO_PIX_ANUAL`.
   - Habilite **Customer Portal** e **Pix** (Brasil) no painel Stripe.
3. **Promover o proprietário (`owner`) exclusivamente via CLI com credenciais GCP:**
   ```powershell
   uv run --locked python -X utf8 -m constituicao.contas promover-owner seu-email@dominio.com
   ```
   O papel `owner` é gravado como Custom Claim no Firebase Auth e espelhado em `usuarios/{uid}.papel`. Nenhum usuário pode ser promovido a `owner` pela interface web.
4. **Operação do Painel `/admin`:**
   - Acesse `/admin` com a conta `owner` para acompanhar KPIs (MRR estimado, assinantes por plano, carência, candidatos pendentes em `/revisao`, saúde e *circuit breaker* de IA).
   - Toda ação administrativa (cortesia Pro, revogação manual, cota extra de IA, alteração `leitor` ↔ `editor`, gestão B2B, reconciliação Stripe e invalidação de cache IA) exige `motivo` obrigatório e grava registro imutável em `admin_auditoria`.
   - Para delegar curadoria em `/revisao` sem compartilhar token fixo, atribua o papel `editor` em `/admin/usuarios/<uid>`.

### 8.1. Homologar webhooks da Stripe sem publicar o site

Use a [Stripe CLI](https://docs.stripe.com/cli/listen) autenticada na área restrita do projeto. Confira a conta e o ambiente com `stripe whoami --format json`. O vínculo do plugin e o login da CLI são independentes.

1. Execute a aplicação em loopback com repositório de contas descartável. Use apenas os preços da sandbox, identificados por `cf_pro_mensal`, `cf_pro_anual` e `cf_pro_pix_anual`. Para iniciar o Checkout pela aplicação, forneça uma chave restrita de teste em `STRIPE_SECRET_KEY`.
2. Use o segredo de assinatura do listener local em `STRIPE_WEBHOOK_SECRET` somente no processo de teste. Para obter o valor sem imprimi-lo no PowerShell, use `$env:STRIPE_WEBHOOK_SECRET = (stripe listen --print-secret).Trim()` antes de iniciar o Flask. Use o mesmo perfil da CLI nos dois terminais. Mantenha o segredo do endpoint publicado separado. Não registre chaves, assinaturas ou o corpo dos eventos nos logs.
3. Encaminhe os eventos para a porta local da aplicação. Exemplo para a porta 5000 no PowerShell:

   ```powershell
   $eventos = 'checkout.session.completed,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted,invoice.payment_succeeded,invoice.payment_failed'
   stripe listen --events-from '@self' --events $eventos --forward-to http://127.0.0.1:5000/api/billing/webhook
   ```

4. Gere os eventos na mesma sandbox, com uma conta de teste vinculada ao cliente Stripe. Verifique o HTTP 200, o status de processamento e o plano persistido. Um evento ignorado também pode retornar 200. O Pix confirmado deve acrescentar 365 dias uma única vez. A reentrega de uma confirmação deve retornar `duplicado`. Alterar o corpo mantendo a assinatura deve produzir HTTP 400.
5. Confira no Firestore as mudanças de plano, a vigência, a carência e o total de eventos. Uma falha de fatura pode ser gerada com `stripe trigger invoice.payment_failed` na sandbox. Vincule a fatura de teste ao usuário de homologação para conferir a carência de três dias. O Pix pode ser confirmado pelo botão **Simular digitalização** no Checkout da área restrita.
6. Interrompa o listener, remova a variável da sessão de teste com `Remove-Item Env:STRIPE_WEBHOOK_SECRET` e descarte somente os dados de homologação. O teste local não configura um destino permanente na Stripe. Antes do lançamento, valide separadamente a entrega HTTPS ao endpoint publicado com o segredo daquele destino.
