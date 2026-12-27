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
- [ADR-0005 — Camada auxiliar "Entenda melhor com IA" (Vertex AI `gemini-4-hydrogen`) preservando a ADR-0002](adr/0005-explicacao-didatica-ia-auxiliar-gemini.md)
- [ADR-0006 — Acesso aberto para leitura/SEO e autenticação em estudo ativo, conta e IA](adr/0006-acesso-hibrido-capa-aberta-e-leitor-autenticado.md)
- [ADR-0007 — Selo de vinculante pela situação do precedente, sem alterar a categoria do STF](adr/0007-selo-de-vinculante-por-situacao-do-precedente.md)
- [ADR-0008 — Numeração oficial da CF sem mudar endereços salvos](adr/0008-numeracao-oficial-sem-mudar-enderecos.md)
- [ADR-0009 — Súmulas vinculantes ausentes da captura, com dispositivo por escolha editorial](adr/0009-sumulas-vinculantes-ausentes-da-captura.md)
- [ADR-0010 — Deploy pelo GitHub Actions com aprovação e sem chave salva](adr/0010-deploy-pelo-github-com-aprovacao.md)
- [ADR-0011 — Mesa de estudo por dispositivo, escalas visuais curtas e tema escuro](adr/0011-mesa-de-estudo-e-padrao-visual.md)
- [ADR-0012 — Leis que regulamentam a Constituição, em lista fechada](adr/0012-leis-que-regulamentam-a-constituicao.md)
- [ADR-0013 — Trilhas por edital com dicionário revisado e conferência do aluno](adr/0013-trilhas-por-edital.md)
- [ADR-0014 — Julgados essenciais e situação do precedente com trecho oficial](adr/0014-essenciais-e-situacao-do-precedente.md)
- [ADR-0015 — Lacunas com revisão, simulado sem IA nova e redação anterior](adr/0015-lacunas-simulado-e-redacao-anterior.md)
- [ADR-0020 — Hoje na Constituição, coleta diária separada da timeline](adr/0020-hoje-na-constituicao.md)
- [ADR-0021 — Curadoria semanal da revista com o coletor existente](adr/0021-semana-constitucional.md)
