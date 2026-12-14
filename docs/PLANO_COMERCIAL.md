# Constituição e o Supremo — Plano de Prontidão Comercial, SEO e Crescimento (C1–C3)

**Data de aprovação e execução:** 14/12/2026
**Referências de escopo e governança:** [ESCOPO_APROVADO.md](ESCOPO_APROVADO.md), [PLANO.md](PLANO.md), [ARQUITETURA.md](ARQUITETURA.md), [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md), [GOVERNANCA.md](GOVERNANCA.md) e [AGENTS.md](../AGENTS.md).

**Objetivo:** corrigir lacunas técnicas e de SEO que limitam a indexação e a confiabilidade em produção no domínio `constituicaoeosupremo.com.br`, construir credibilidade institucional (LGPD/Termos/Metodologia), destravar aquisição orgânica (SSR em `/cf/<slug>`, OpenGraph, índices de Súmulas Vinculantes/RG/Atualizações, cópia de citação forense e impressão PDF) e estruturar a base de recorrência e monetização (*Radar Semanal* + [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md)).

---

## Restrições Globais (Invariantes Preservados)

1. **Leitura pública 100% read-only e cacheável:** rotas `GET` públicas abrem SQLite com `somente_leitura=True` (`mode=ro`) e nunca emitem `Set-Cookie`.
2. **Invariantes visuais preservados:** paleta linho/papel/verde/ocre/terracota, zero bolinhas/losangos decorativos, 1 Título por vez na página de leitura com pergunta final *"Quer seguir para o próximo título?"*, linha do tempo inline com as 3 travas de escala (`1 aberto por vez`, `6 + 10`, cabeçalho *sticky* + `Recolher ↑`) e Leitura Focada (`F`).
3. **100% dados públicos oficiais do STF/CF88:** zero doutrina comercial; nenhuma triagem por API de IA na vigilância; nenhuma decisão entra na linha do tempo pública sem aprovação humana auditável.
4. **CSP restritivo mantido:** zero `<script>` ou `<style>` executáveis inline; dados estruturados apenas em `<script type="application/ld+json">` e extensões opcionais de CSP limitadas a origens HTTPS validadas.
5. **Schema estável (`SCHEMA_VERSION = 2`):** nenhuma tabela de usuários ou leads misturada ao snapshot constitucional SQLite.

---

## Visão Geral das Frentes

| Frente | Entrega verificável | Altera schema SQLite? | Status |
|---|---|---|---|
| **C1** | SEO Técnico, SSR em `/cf/<slug>`, *cache busting*, favicon/OG/JSON-LD e hardening GCS/HSTS/login | Não (`v2`) | Concluída |
| **C2** | Páginas institucionais LGPD, hubs orgânicos (`/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`), cópia forense e `@media print` | Não (`v2`) | Concluída |
| **C3** | Job semanal de vigilância no Cloud Run, capa editorial na raiz `/`, suporte opcional ao *Radar Semanal*/telemetria e [ADR-0004](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md) | Não (`v2`) | Concluída |

---

## Detalhamento por Frente e Tarefas

### Frente C1 — Prontidão de Lançamento, SEO Técnico e Hardening de Produção

- [x] **Task 1 — Hardening de Persistência GCS, HSTS e Proteção de `/revisao/entrar`:**
  - Isolamento de arquivos temporários em `persistencia_gcs.py` com `TemporaryDirectory` + trava interprocesso (`fcntl.flock` em Linux / `threading.Lock`) para evitar colisão entre workers Gunicorn.
  - Aviso explícito na UI e na API (`sincronizado_gcs: false`) quando o backup ou envio ao GCS falhar (incluindo erros de I/O/SQLite).
  - Header `Strict-Transport-Security` em produção, remoção do nome da variável interna de `revisao_login.html` e rate-limit (`429`) contra força bruta em `POST /revisao/entrar`.
- [x] **Task 2 — Cache Busting, Favicon Real, OpenGraph (`og:image`) e JSON-LD:**
  - Helper `asset_url()` com hash SHA-256 curto para `/static/css/app.css`, `/static/js/app.js` e imagens.
  - Rota `GET /favicon.ico` e assets editoriais em `src/constituicao/static/img/` (`favicon.ico`, `icon-192.png`, `apple-touch-icon.png`, `og-card.png` 1200×630).
  - Metadados OpenGraph completos, Twitter Card (`summary_large_image`) e JSON-LD (`WebSite` + `SearchAction`, `BreadcrumbList`, `Legislation`).
- [x] **Task 3 — Renderização SSR da Timeline em `/cf/<slug>` + Histórico e Título no `app.js`:**
  - Parcial `_timeline_ssr.html` renderizando a linha do tempo inicial (incluindo marcos de EC e avisos de divergência de data) diretamente no HTML para o Googlebot.
  - Hidratação limpa no `app.js` sem duplicar `.inline-tl` nem disparar requisição redundante inicial, `history.pushState`/`popstate`, `document.title` dinâmico e suporte ao parâmetro `?q=`.

---

### Frente C2 — Credibilidade Institucional, Viralidade Jurídica e Índices Orgânicos

- [x] **Task 4 — Consultas Read-Only para Índices Temáticos e Changelog Público:**
  - `listar_sumulas_vinculantes`, `listar_temas_repercussao_geral`, `listar_atualizacoes_editoriais` (com resolução canônica em `vinculos`/`julgados` e fallback no snapshot) e `listar_dispositivos_destaque` em `src/constituicao/consultas.py`, 100% em `somente_leitura=True`.
- [x] **Task 5 — Páginas Institucionais (LGPD/Termos/Sobre/Contato) e Páginas-Índice Orgânicas:**
  - Rotas públicas `GET /sobre`, `/privacidade`, `/termos`, `/contato`, `/sumulas-vinculantes`, `/repercussao-geral` e `/atualizacoes` com zero `Set-Cookie`, canonical URL, OpenGraph, `BreadcrumbList` e inclusão no `sitemap.xml`.
  - Links integrados na navegação superior e no rodapé editorial.
- [x] **Task 6 — Viralidade Jurídica ("Copiar Citação Forense" + "Copiar Link") e Modo Impressão:**
  - Botões **"Copiar citação"** (padrão forense com URL permanente) e **"Copiar link"** no cabeçalho da timeline e nos cartões expandidos, com fallback completo via `textarea`/`execCommand('copy')`.
  - Regras `@media print` em `app.css` para impressão e exportação em PDF limpas.

---

### Frente C3 — Motor de Crescimento, Vigilância Viva e Base Comercial

- [x] **Task 7 — Automação Real da Vigilância Determinística no Google Cloud:**
  - Script `scripts/executar_vigilancia_cloud.sh` (LF, `set -eu`, fluxo `baixar → vigilancia → enviar` em `exit 0/2`) empacotado no `Dockerfile`.
  - Suporte a `-AtualizarJobVigilancia` em `scripts/publicar_gcp.ps1`, habilitação de `cloudscheduler.googleapis.com` em `scripts/setup_gcp.ps1` e runbook atualizado em [DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md).
- [x] **Task 8 — Capa Editorial na Raiz `/` + Radar Semanal + Telemetria Privacy-First:**
  - Template `inicio.html` servido em `GET /` (`200 OK`, zero `Set-Cookie`, prioridade `1.0` no `sitemap.xml`) com busca FTS5 em destaque, estatísticas vivas, grade dos 11 Títulos, dispositivos mais consultados, atalho *"Continuar de onde parou"* via `localStorage` e bloco do *Radar Semanal do Supremo*.
  - Suporte opcional via variáveis de ambiente (`CONSTITUICAO_NEWSLETTER_ACTION`, `CONSTITUICAO_ANALYTICS_SCRIPT`, `CONSTITUICAO_ANALYTICS_DOMAIN`, `CONSTITUICAO_CONTACT_EMAIL`) com validação estrita de URL/host HTTPS antes de compor o cabeçalho CSP.
- [x] **Task 9 — ADR-0004 de Arquitetura Comercial e Plano Pro:**
  - Decisão registrada em [docs/adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md) definindo fronteira Gratuito/Pro, separação de banco transacional LGPD e critérios objetivos de gatilho.

---

## Portões de Verificação Executados

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -X utf8 -m unittest discover -s tests -v
uv run --with playwright python -X utf8 tests/validar_navegador.py
```

Pós-deploy em `https://constituicaoeosupremo.com.br`:
1. Inspecionar `/cf/art-5-inc-lv` e submeter `sitemap.xml` no **Google Search Console**.
2. Validar prévia de compartilhamento (`og:image`, título e descrição) no WhatsApp / LinkedIn.
3. Confirmar headers de produção (`Strict-Transport-Security`, `Cache-Control: public...`, ausência de `Set-Cookie`) em `https://constituicaoeosupremo.com.br/titulo/titulo-1`.
