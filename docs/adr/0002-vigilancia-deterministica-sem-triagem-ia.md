# ADR-0002 — Vigilância determinística em 2 camadas sem triagem intermediária por IA

- **Status:** Aprovado
- **Data:** 2026-12-13

## Contexto

O acervo constitucional precisa acompanhar novos julgados do STF vinculados diretamente a artigos, parágrafos, incisos e alíneas (além de desdobramentos de processos já catalogados, como mérito após medida cautelar e fixação de tese em Repercussão Geral). Avaliou-se usar agentes autônomos de navegação (Dots, Claude Duet, Muse) ou uma camada intermediária de triagem via API de LLM.

## Decisão

1. Adotar vigilância em **2 camadas**, excluindo explicitamente a triagem intermediária automatizada por API de IA:
   - **Camada 1 (Sentinela determinística):** coleta incremental na API oficial do STF (`CF-1988` + mapeamento `ART/PAR/INC/LET`), diff por hash da fonte oficial e radar de desdobramento de processos catalogados, gravando em `vigilancia_candidatos`.
   - **Camada 2 (Revisão humana proativa):** painel `/revisao` com trilha editorial imutável (`vigilancia_revisoes`) e conector MCP opcional de leitura/aprovação para **Claude Duet** ou **ChatGPT Dots**, sempre exigindo confirmação humana antes da publicação.
2. Descartar **Meta Muse** por desalinhamento de perfil (foco em consumidor/redes sociais).

## Consequências

- Zero custo recorrente de inferência LLM na ingestão e vigilância.
- Cobertura 100% determinística, reproduzível e auditável.
- A revisão editorial humana recebe candidatos já filtrados por dispositivo constitucional e prioridade colegiada, mantendo soberania total sobre o conteúdo publicado.
