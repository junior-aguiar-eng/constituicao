# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `fix/setup-gcp-invoke-return`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância (Revisão Editorial `/revisao` + Conector MCP):** integrada na `main` via PR #4 (`add8783`).
- **E5 — Enriquecimento Jurídico e Publicação (Marcos de EC + Link Rot + Backup + WSGI):** integrada na `main` via PR #5 (`d960437`).
- **Hardening pré-produção (SEO + CDN + ProxyFix + Persistência GCS):** integrada na `main` via PR #6 (`448e5b7`).
- **P1 — Empacotamento e automação Google Cloud + Firebase Hosting:** integrada na `main` via PR #7 (`b3607a1`) + correção de `stderr`/pipeline no Windows PowerShell 5.1 validada em produção real (`fix/setup-gcp-invoke-return`).
- **P2 — Provisionamento Google Cloud concluído:**
  - Projeto dedicado `constituicao-e-o-supremo` (`128559612245`) vinculado à conta de faturamento e ao Firebase Hosting, com orçamento mensal configurado (`Constituicao e o Supremo - Alerta Mensal`, alertas em 50%, 90% e 100%).
  - Conta de serviço de menor privilégio `constituicao-run`, Artifact Registry (`southamerica-east1`), bucket GCS privado versionado (`gs://constituicao-e-o-supremo-backups`) e segredos `CONSTITUICAO_SECRET_KEY` e `CONSTITUICAO_REVISAO_TOKEN` no Secret Manager.
- **P3 — Primeira publicação no ar e verificada:**
  - Snapshot SQLite (`schema v2/2`, SHA-256 `f407c4057c9d…`) enviado ao GCS; imagem construída via Cloud Build (`southamerica-east1-docker.pkg.dev/constituicao-e-o-supremo/constituicao/constituicao-e-o-supremo:b3607a1-20261214160934`).
  - Cloud Run (`southamerica-east1`, revisão `constituicao-e-o-supremo-00001-vmf`) e Firebase Hosting (`https://constituicao-e-o-supremo.web.app`) publicados com **12/12 smoke checks aprovados** (`/saude`, `/robots.txt`, `/sitemap.xml`, `/titulo/titulo-1`, `/cf/art-5-inc-lv`, `/revisao` → `302 /revisao/entrar`).
- **P4 (iniciada):** domínios `constituicaoeosupremo.com.br` e `www.constituicaoeosupremo.com.br` (redirecionamento 301) registrados no Firebase Hosting; aguardando inserção dos registros DNS (`A`, `TXT`, `CNAME`) no Registro.br.

## Próximo passo

- Integrar PR #8 (`fix/setup-gcp-invoke-return`) na `main`.
- **P4 (conclusão):** inserir os registros DNS no painel do Registro.br e validar HTTPS em `https://constituicaoeosupremo.com.br`.
- **P5:** verificar propriedade no Google Search Console e enviar `https://constituicaoeosupremo.com.br/sitemap.xml`.

## Bloqueios ou decisões pendentes

- Aguardando apenas a atualização da zona DNS no painel do Registro.br pelo titular do domínio.
