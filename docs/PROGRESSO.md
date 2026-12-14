# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/c1-c3-prontidao-comercial`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância (Revisão Editorial `/revisao` + Conector MCP):** integrada na `main` via PR #4 (`add8783`).
- **E5 — Enriquecimento Jurídico e Publicação (Marcos de EC + Link Rot + Backup + WSGI):** integrada na `main` via PR #5 (`d960437`).
- **Hardening pré-produção (SEO + CDN + ProxyFix + Persistência GCS):** integrada na `main` via PR #6 (`448e5b7`).
- **P1 — Empacotamento e automação de deploy Google Cloud + Firebase Hosting:** integrada na `main` via PR #7 (`b3607a1`).
- **Frentes C1–C3 — Prontidão comercial, SEO técnico e crescimento:**
  - **C1 (SEO Técnico, SSR e Hardening):** renderização SSR da linha do tempo inline em `/cf/<slug>` com hidratação sem duplicação, `history.pushState`/`popstate`, `document.title` dinâmico, *cache busting* SHA-256 para assets estáticos, `/favicon.ico` + ícones PNG + `og-card.png` (1200×630), JSON-LD (`WebSite`, `BreadcrumbList`, `Legislation`), HSTS em produção, proteção contra força bruta (`429`) em `/revisao/entrar`, isolamento de arquivos temporários GCS (`TemporaryDirectory`) e aviso explícito na UI/API em caso de falha de sync GCS.
  - **C2 (Institucional LGPD, Índices Orgânicos e Viralidade):** páginas institucionais (`/sobre`, `/privacidade`, `/termos`, `/contato`), hubs de busca orgânica (`/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`) integrados ao `sitemap.xml`, botões "Copiar citação" (padrão forense) e "Copiar link", além de `@media print` para impressão/PDF limpa.
  - **C3 (Vigilância Viva, Capa Editorial e Base Comercial):** `scripts/executar_vigilancia_cloud.sh` + suporte a Cloud Run Job (`-AtualizarJobVigilancia`), capa editorial na raiz `/` com busca FTS5, atalho *"Continuar de onde parou"*, grade dos 11 Títulos, dispositivos mais consultados, suporte opcional via env vars para o *Radar Semanal do Supremo* e telemetria *privacy-first* (com CSP dinâmico estrito), e [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md).

## Próximo passo

- Integrar `feat/c1-c3-prontidao-comercial` na `main` via PR e republicar a revisão no Cloud Run (`.\scripts\publicar_gcp.ps1 -ProjectId constituicao-e-o-supremo -AtualizarJobVigilancia`).
- Concluir a verificação DNS/SSL de `constituicaoeosupremo.com.br` no Registro.br + Firebase Hosting e submeter `https://constituicaoeosupremo.com.br/sitemap.xml` ao Google Search Console.
- Opcionalmente configurar `CONSTITUICAO_NEWSLETTER_ACTION` (provedor de newsletter) e `CONSTITUICAO_ANALYTICS_SCRIPT` (Plausible/Cloudflare) nas env vars do Cloud Run.

## Bloqueios ou decisões pendentes

- Nenhum bloqueio técnico no repositório; propagação DNS em andamento no Registro.br.
