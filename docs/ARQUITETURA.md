# Arquitetura — Constituição e o Supremo

## Visão geral

O sistema separa rigidamente **ingestão offline**, **leitura web somente leitura** e **vigilância editorial com aprovação humana**:

```text
[Captura oficial STF (local)] ──► ingestao.py ──► cf-stf.sqlite3 (SQLite + FTS5)
                                                        │
                     ┌──────────────────────────────────┴──────────────────────────────────┐
                     ▼                                                                     ▼
       [App Web Flask · GET read-only]                                [Vigilância · 2 Camadas]
       • 1 Título por vez (11 seções)                                 • Camada 1: Sentinela determinística
       • Timeline inline sob demanda (6+10)                             (API STF + diff oficial + radar MC/RG)
       • Busca global FTS5 (<20 ms)                                   • Camada 2: Revisão humana (/revisao
       • Conexões cruzadas entre títulos                                e/ou MCP opcional para Duet / Dots)
```

## Princípios arquiteturais

1. **Separação leitura vs escrita:** rotas `GET` abrem SQLite em modo somente leitura (`mode=ro`), eliminando contenção de locks e prevenindo mutações acidentais.
2. **Schema versionado (`PRAGMA user_version`):** a aplicação valida `SCHEMA_VERSION` ao iniciar e falha de modo explícito caso o banco local pertença a uma versão incompatível.
3. **Deduplicação canônica de julgados:** um mesmo acórdão (ex.: ADI, ADPF, RE, SV) que incide em múltiplos artigos é gravado uma única vez em `julgados` e ligado por `vinculos` (N:N), gerando automaticamente a navegação cruzada entre dispositivos e títulos.
4. **Carregamento sob demanda:** o navegador nunca recebe os 3.581 dispositivos ou 9.480 julgados de uma vez. A página renderiza apenas o título ativo e carrega a linha do tempo do dispositivo clicado via endpoint JSON paginado.
5. **Portabilidade futura:** o SQL permanece compatível com evolução para PostgreSQL caso o tráfego ou a operação multiusuário exijam banco gerenciado na E5.

## Decisões registradas (ADRs)

- [ADR-0001 — SQLite + FTS5, leitura por Título e linha do tempo inline](adr/0001-sqlite-fts5-e-leitura-por-titulo.md)
- [ADR-0002 — Vigilância determinística sem triagem intermediária por IA](adr/0002-vigilancia-deterministica-sem-triagem-ia.md)
- [ADR-0003 — Estratégia de produção: SQLite somente leitura com deploy atômico e backup verificado](adr/0003-estrategia-producao-sqlite-readonly.md)
- [ADR-0004 — Arquitetura comercial, fronteira Gratuito/Pro e separação de dados (LGPD)](adr/0004-arquitetura-comercial-plano-pro-e-monetizacao.md)
