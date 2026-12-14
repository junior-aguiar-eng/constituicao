# ADR-0003 — Estratégia de produção: SQLite somente leitura com deploy atômico e backup verificado

- **Status:** Aprovado
- **Data:** 2026-12-14

## Contexto

Na etapa E5.3 é preciso definir a estratégia de operação pública estável para o **Constituição e o Supremo**, equilibrando simplicidade operacional, custo previsível, latência sub-20 ms na busca FTS5 e integridade dos dados editoriais.

## Decisão

1. **Padrão inicial de produção (Google Cloud):** operar com **Firebase Hosting** (borda CDN + SSL gratuito para `constituicaoeosupremo.com.br`) redirecionando para **Cloud Run (`southamerica-east1`, São Paulo, `--max-instances 1`)** com `constituicao.wsgi:app` e **SQLite + FTS5**, mantendo:
   - todas as rotas públicas `GET` em conexão **`mode=ro`** (zero contenção de escrita);
   - escritas restritas à rotina agendada da Camada 1 (`python -m constituicao.vigilancia`) e às decisões humanas autenticadas em `/revisao` (ou conector MCP);
   - cookie de sessão nomeado `__session` (requisito do Firebase Hosting) com `Secure`, `HttpOnly`, `SameSite=Lax` e `Cache-Control: private, no-store` em `/revisao*`;
   - sincronização automática de snapshots verificados (`.sqlite3` + `.sha256`) com **Google Cloud Storage** (`CONSTITUICAO_GCS_BUCKET`) no boot do container e após cada decisão em `/revisao`, além de backups manuais via `python -m constituicao.backup criar`.
2. **Critério objetivo de migração para PostgreSQL gerenciado:** migrar para PostgreSQL apenas se houver necessidade futura de múltiplos editores simultâneos em escala ou réplicas horizontais com escrita concorrente — preservando o mesmo contrato de domínio e as mesmas rotas HTTP/API.

## Consequências

- Custo fixo mínimo de infraestrutura e latência local <20 ms em FTS5 sem rede extra para o banco.
- Restauração determinística e verificável por checksum em segundos.
- Separação rígida entre tráfego público somente leitura e operações administrativas protegidas por `CONSTITUICAO_REVISAO_TOKEN`.
