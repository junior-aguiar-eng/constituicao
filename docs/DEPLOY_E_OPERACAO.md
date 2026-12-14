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

1. **Provisionar APIs, Firestore e permissões IAM SaaS:**
   ```powershell
   .\scripts\setup_gcp.ps1 -ProjectId constituicao-e-o-supremo -HabilitarSaaS
   ```
   Em seguida publique `firestore.rules` e `firestore.indexes.json` via Firebase CLI:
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
