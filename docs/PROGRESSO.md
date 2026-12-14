# Progresso — Constituição e o Supremo

**Atualizado em:** 14/12/2026
**Branch de referência:** `feat/p1-deploy-google-cloud`

## Concluído

- **E0 — Fundação e governança do repositório:** publicada na `main` (`5f3d4de`).
- **E1 — Normalizador da CF/88 + Banco SQLite + FTS5:** integrada na `main` via PR #1 (`1609034`).
- **E2 — Aplicação Web (leitor por Título + linha do tempo inline + FTS5):** integrada na `main` via PR #2 (`b453bf6`).
- **E3 — Camada 1 da Vigilância (Sentinela determinística STF + diff oficial + radar):** integrada na `main` via PR #3 (`85ec3bd`).
- **E4 — Camada 2 da Vigilância (Revisão Editorial `/revisao` + Conector MCP):** integrada na `main` via PR #4 (`add8783`).
- **E5 — Enriquecimento Jurídico e Publicação (Marcos de EC + Link Rot + Backup + WSGI):** integrada na `main` via PR #5 (`d960437`).
- **Hardening pré-produção (SEO + CDN + ProxyFix + Persistência GCS):** integrada na `main` via PR #6 (`448e5b7`).
- **P1 — Empacotamento e automação de deploy Google Cloud + Firebase Hosting:**
  - `Dockerfile` desacoplado de `instance/` local (build limpo no Cloud Build via `.gcloudignore`) e `scripts/entrypoint_cloudrun.sh` com fail-fast caso o banco SQLite não esteja presente após sync com o GCS.
  - `scripts/setup_gcp.ps1`: provisionamento idempotente (APIs, conta de serviço de menor privilégio `constituicao-run`, Artifact Registry `southamerica-east1`, bucket GCS privado com versionamento e Secret Manager sem exposição de segredos).
  - `scripts/publicar_gcp.ps1`: pipeline reproduzível (validação `ruff`/`unittest`, envio seguro do snapshot inicial sem sobrescrever decisões de `/revisao`, Cloud Build, Cloud Run `--max-instances 1` + `1Gi`, Firebase Hosting e smoke checks HTTP pós-deploy).
  - `.firebaserc.example`, `.gcloudignore`, atualização completa de [docs/DEPLOY_E_OPERACAO.md](DEPLOY_E_OPERACAO.md) e cobertura automatizada em `tests/test_deploy_config.py`.

## Próximo passo

- Integrar `feat/p1-deploy-google-cloud` via PR #7 na `main`.
- **P2:** Ativar benefícios Google AI Pro (US$ 10/mês), definir alertas de orçamento (US$ 5 e US$ 9) e executar `scripts/setup_gcp.ps1` + vinculação Firebase.
- **P3:** Executar `scripts/publicar_gcp.ps1` para publicar Cloud Run (`southamerica-east1`) + Firebase Hosting e validar smoke checks.
- **P4/P5:** Configurar DNS (`TXT` + `A`) de `constituicaoeosupremo.com.br` no Registro.br, aguardar SSL automático e enviar `sitemap.xml` ao Google Search Console.

## Bloqueios ou decisões pendentes

- Decisão confirmada pelo responsável: manter `/revisao` acessível pela internet (autenticado via `CONSTITUICAO_REVISAO_TOKEN` no Secret Manager, cookie `__session`, `Cache-Control: private, no-store` e sincronização atômica de snapshots SQLite com GCS versionado).
- Nenhum bloqueio técnico no repositório; próximo passo depende apenas da criação/vinculação da conta de faturamento com os créditos Google AI Pro na etapa P2.
