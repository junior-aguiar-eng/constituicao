# ADR-0004 — Arquitetura Comercial, Fronteira Gratuito/Pro e Separação de Dados (LGPD)

- **Status:** Aprovado
- **Data:** 2026-12-14

## Contexto

Com a publicação do domínio oficial `constituicaoeosupremo.com.br` e o amadurecimento técnico da base (3.581 dispositivos da CF/88, 9.480 julgados oficiais do STF, vigilância determinística semanal e índices orgânicos de Súmulas Vinculantes e Repercussão Geral), o projeto precisa estabelecer uma arquitetura comercial sustentável sem comprometer:

1. a velocidade e a indexação orgânica (CDN cacheável sem `Set-Cookie` nas páginas públicas);
2. a simplicidade operacional do banco constitucional (`cf-stf.sqlite3` somente leitura em `GET`);
3. a conformidade estrita com a LGPD (Lei nº 13.709/2018) e a independência editorial em relação ao STF.

## Decisão

### 1. Fronteira clara entre camada gratuita e futuro Plano Pro

- **Camada Gratuita (sempre aberta para SEO e adoção em massa):**
  - leitura integral dos 11 Títulos da CF/88, busca global FTS5, linhas do tempo inline completas (com marcos de EC e links oficiais), páginas-índice (`/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`), cópia de citação forense e impressão limpa em PDF.
- **Camada de Audiência (Meio de Funil — gratuita com consentimento LGPD):**
  - **Radar Semanal do Supremo** (newsletter semanal alimentada pelas aprovações humanas de `/revisao`), inicialmente via provedor externo configurável (`CONSTITUICAO_NEWSLETTER_ACTION`), sem persistir e-mails no SQLite constitucional.
- **Camada Paga — Plano Pro (B2C) e Licenciamento Institucional (B2B):**
  - **Pro (assinatura recorrente):** alertas personalizados por dispositivo/título/tema quando o STF julgar novo precedente; favoritos, cadernos e anotações sincronizadas na nuvem; filtros avançados (Relator, Órgão, intervalo de anos, pré/pós-EC); exportação estruturada de dossiês jurisprudenciais (PDF/DOCX/Markdown).
  - **B2B / Institucional:** acesso multiusuário para escritórios, cursinhos e faculdades + API estruturada autenticada por chave com limites dedicados.
  - **Complementar:** patrocínio editorial único e discreto no boletim/atualizações (sem banners intrusivos na folha de leitura) e edições semestrais digitais compiladas a partir dos dados oficiais saneados.

### 2. Separação rígida entre banco constitucional e banco transacional de usuários

- O arquivo `cf-stf.sqlite3` (e seus snapshots versionados no GCS) **nunca** armazenará senhas, dados de pagamento, tokens de clientes ou informações pessoais de assinantes.
- Quando o Plano Pro for implementado, contas, preferências sincronizadas, alertas e assinaturas ficarão em um **banco transacional gerenciado separado** (ex.: PostgreSQL/Supabase ou Cloud Firestore), com autenticação isolada e cobrança via gateway aderente ao mercado brasileiro (Stripe ou Asaas com Pix e cartão recorrente).

### 3. Critérios objetivos de gatilho para iniciar a implementação do Plano Pro

Evitar engenharia prematura de billing/auth antes de validar demanda orgânica. O desenvolvimento do backend transacional do Plano Pro deve ser iniciado quando ao menos um dos marcos abaixo for alcançado:

- tráfego orgânico sustentado acima de **10.000 sessões/mês** no Google Search Console; ou
- base ativa acima de **500 assinantes** no *Radar Semanal do Supremo*; ou
- demanda explícita de licenciamento B2B (escritório, cursinho ou instituição de ensino).

## Alternativas descartadas

- **Inserir tabelas de usuários/leads dentro de `cf-stf.sqlite3`:** descartada por misturar dados pessoais sujeitos à LGPD (direito de exclusão/portabilidade) com snapshots públicos replicados e versionados do acervo constitucional, além de introduzir contenção de escrita no SQLite.
- **Monetização via anúncios programáticos intrusivos (AdSense no meio do texto da CF/88):** descartada por degradar a proposta de valor editorial (*Leitura focada*), prejudicar Core Web Vitals (CLS) e reduzir percepção de valor para assinaturas Pro/B2B.
- **Incorporar resumos gerados por IA paga na linha do tempo gratuita:** descartada em alinhamento à [ADR-0002](0002-vigilancia-deterministica-sem-triagem-ia.md), mantendo margem operacional elevada e rigor documental 100% oficial.

## Consequências

- A camada pública permanece ultrarrápida, cacheável na CDN do Firebase Hosting e com custo fixo próximo de zero durante a fase de tração orgânica.
- A captura de audiência e a telemetria *privacy-first* podem ser ativadas por variáveis de ambiente (`CONSTITUICAO_NEWSLETTER_ACTION`, `CONSTITUICAO_ANALYTICS_SCRIPT`) sem alterar schema nem exigir redeploy estrutural.
- Quando a tração justificar o Plano Pro, a arquitetura já prevê fronteira limpa de dados, LGPD e cobrança sem reescrever o núcleo de leitura da CF/88.
