# Guia de Deploy e Operação — Constituição e o Supremo

Referência arquitetural: [ADR-0003](adr/0003-estrategia-producao-sqlite-readonly.md) e [ARQUITETURA.md](ARQUITETURA.md).

## 1. Variáveis de ambiente obrigatórias em produção

Configure no servidor/provedor (nunca versione `.env` no Git):

| Variável | Obrigatória | Finalidade |
|---|---|---|
| `CONSTITUICAO_DB` | Recomendada | Caminho persistente do SQLite (ex.: `/var/lib/constituicao/cf-stf.sqlite3`) |
| `CONSTITUICAO_SECRET_KEY` | **Sim** | Assinatura das sessões Flask (mínimo 32 bytes aleatórios) |
| `CONSTITUICAO_REVISAO_TOKEN` | **Sim** (para `/revisao`) | Token longo e único que habilita `/revisao` e `/api/revisao/*` (*fail-closed* se ausente) |

## 2. Geração e migração do banco SQLite

```bash
# 1. Ingestão completa (a partir da captura oficial local do STF)
uv run --locked python -X utf8 -m constituicao.ingestao data/bruto/constituicao-stf.json

# 2. Caso exista um banco anterior na v1, migrar explicitamente para v2:
uv run --locked python -X utf8 -c "from pathlib import Path; from constituicao.db import migrar_banco; print(migrar_banco(Path('instance/cf-stf.sqlite3')))"
```

## 3. Execução WSGI em produção

O entrypoint WSGI oficial é `constituicao.wsgi:app`:

```bash
# Exemplo em Linux com Gunicorn (múltiplos workers seguros pois GET usa SQLite mode=ro)
uv run --with gunicorn gunicorn -w 4 -b 127.0.0.1:8000 constituicao.wsgi:app
```

A aplicação já envia em todas as respostas:
- `Content-Security-Policy` restritivo (sem JS/CSS inline)
- `X-Frame-Options: DENY`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Cache-Control: no-store` em `/revisao*` e `/api/revisao/*`

No proxy reverso (Nginx/Caddy), habilite HTTPS (TLS 1.2+), HSTS (`Strict-Transport-Security`) e verifique o healthcheck `GET /saude`.

## 4. Backup online e restauração verificada

```bash
# Criar backup consistente mesmo com WAL ativo (+ arquivo .sha256)
uv run --locked python -X utf8 -m constituicao.backup criar backups/cf-stf-$(date +%F).sqlite3

# Validar integridade, checksum e restaurar atomicamente
uv run --locked python -X utf8 -m constituicao.backup restaurar backups/cf-stf-2026-12-14.sqlite3
```

## 5. Rotinas periódicas (Camada 1 + Link Rot)

- **Vigilância determinística semanal (Camada 1):**
  ```bash
  uv run --locked python -X utf8 -m constituicao.vigilancia --fonte todas --json
  ```
  Códigos de saída: `0` (ok), `2` (parcial — parte válida preservada), `1` (falha). Também há workflow agendado em `.github/workflows/vigilancia.yml`.
- **Verificador periódico de links oficiais (com rate-limit respeitoso):**
  ```bash
  uv run --locked python -X utf8 -m constituicao.verificador_links --limite 100 --intervalo 0.5 --json
  ```
  Links quebrados são sinalizados discretamente sem jamais apagar a URL histórica oficial do STF.
- **Revisão humana (Camada 2):** acesse `/revisao` no navegador ou conecte o servidor MCP local (`uv run --locked python -X utf8 -m constituicao.vigilancia.mcp_revisao`).

## 6. Checklist de homologação pré-deploy

- [ ] `uv run --locked ruff check .` e `ruff format --check .` aprovados
- [ ] `uv run --locked python -X utf8 -m unittest discover -s tests -v` aprovado
- [ ] `uv run --with playwright python -X utf8 tests/validar_navegador.py` aprovado (`1440`, `768`, `360` px)
- [ ] `GET /saude` respondendo `200 OK` com `schema_version` esperado
- [ ] `CONSTITUICAO_SECRET_KEY` e `CONSTITUICAO_REVISAO_TOKEN` definidos no cofre do ambiente
- [ ] Rotina de backup + teste de restauração verificados
