# ADR-0005: Camada Auxiliar "Entenda melhor com IA" (Vertex AI `gemini-4-hydrogen`) preservando a ADR-0002

- **Status:** Aprovado
- **Data:** 2026-12-14
- **Relacionado:** [ADR-0002](0002-vigilancia-deterministica-sem-triagem-ia.md), [ADR-0004](0004-arquitetura-comercial-plano-pro-e-monetizacao.md), [PLANO_SAAS_PRO.md](../PLANO_SAAS_PRO.md)

## Contexto

A [ADR-0002](0002-vigilancia-deterministica-sem-triagem-ia.md) estabeleceu uma regra inegociável: a coleta, ingestão, classificação e publicação de decisões oficiais do STF nas linhas do tempo constitucionais são **100% determinísticas e 0% IA**, sempre condicionadas à aprovação humana auditável.

Ao mesmo tempo, estudantes, concurseiros e operadores do Direito demandam explicações didáticas diretas e padronizadas sobre julgados densos do STF — trazendo tanto os dados técnicos essenciais do estudo (tribunal, classe, órgão, relatoria, datas e força vinculante) quanto a tradução prática da controvérsia e da tese firmada, sem comprometer a integridade jurídica da base oficial nem estourar o orçamento mensal em nuvem (créditos Google Cloud de US$ 10/mês).

## Decisão

1. **Fronteira estrita com a ADR-0002:**
   - Nenhuma rotina de coleta, ingestão ou revisão editorial usa IA.
   - A explicação didática existe **exclusivamente como camada auxiliar sob demanda**, acionada pelo usuário autenticado no botão **`Entenda melhor com IA`**, exibida em bloco visualmente separado com selo `IA · Auxiliar` e rodapé fixo de transparência.

2. **Modelo e faturamento oficiais:**
   - Uso oficial da **Vertex AI (`google-genai`, `vertexai=True`, `location="global"`)** autenticada pela Service Account do Cloud Run (`constituicao-run`, zero chaves de API expostas em produção), consumindo os créditos mensais Google Cloud.
   - O modelo padrão `gemini-4-hydrogen` usa `thinking_level=LOW`, saída estruturada por schema Pydantic e até 6.144 tokens de saída, incluindo raciocínio. O [guia do Hydrogen](https://docs.cloud.google.com/gemini/platform/models/guides/gemini-4-hydrogen) documenta a incompatibilidade de `thinking_budget`. A variável `IA_MODELO_GEMINI` permite selecionar outro modelo.

3. **Separação entre fatos determinísticos (SQLite) e síntese didática (IA):**
   - A **Ficha Técnica** (Tribunal STF, Classe/Processo, Tema RG, Órgão julgador, Relatoria, Datas oficiais, Força do Precedente e Dispositivo da CF/88) é montada **100% deterministicamente pelo backend** a partir do SQLite (`0` tokens, `0%` chance de alucinação).
   - O modelo gera exclusivamente as **6 seções didáticas estruturadas** ancoradas apenas na entrada fornecida:
     1. *O que foi decidido*
     2. *Controvérsia constitucional*
     3. *Tese firmada e fundamentos centrais*
     4. *Impacto neste dispositivo da CF/88*
     5. *Na prática e em provas*
     6. *Pontos de atenção*
   - Um validador determinístico pós-geração bloqueia contradições sobre força vinculante (ex.: atribuir efeito *erga omnes* a precedente não vinculante) e injeta avisos factuais (decisão pré-EC, decisão de Turma, divergência de data na captura) + rodapé fixo `limites_da_fonte`.

4. **Controle de custo, cache compartilhado e transparência de cota:**
   - **Cache compartilhado (`explicacoes_ia`):** chave `dispositivo_id__julgado_id__v1`, invalidada automaticamente sempre que `hash_fonte` (SHA-256 do texto do dispositivo, marcos de EC, categoria, síntese oficial e divergências) mudar. Acessos subsequentes têm custo incremental **US$ 0,00**.
   - **Cota mensal atômica por conta (`usuarios/{uid}/uso_ia/{YYYY-MM}`):** `5` (Gratuito), `150` (Pro) e `300` (B2B), mais eventual cota extra concedida em `/admin`. Reabrir julgado já desbloqueado no mesmo mês **não** consome novo crédito; falha na Vertex AI estorna o crédito atomicamente.
   - **Visibilidade total ao usuário:** `/api/conta/me`, leitor e `/conta` exibem sempre consumidos, restantes, data exata do próximo reset (`01/MM/AAAA às 00:00 UTC`) e julgados já desbloqueados.
   - **Circuit breaker global mensal (`IA_LIMITE_GLOBAL_GERACOES_MES=800`):** limita apenas gerações inéditas na Vertex AI; explicações já cacheadas continuam disponíveis normalmente mesmo se o teto for atingido.

## Alternativas descartadas

- **Usar credenciais de chat pessoal Google AI Pro:** descartado por violar termos de licenciamento para SaaS comercial.
- **Usar `GEMINI_API_KEY` do AI Studio em produção:** descartado como padrão por não consumir os créditos Google Cloud vinculados ao projeto e por exigir segredo estático adicional.
- **Deixar a IA inferir força vinculante ou metadados processuais:** descartado pelo risco de alucinação sobre efeito vinculante ou relatoria/órgão.

## Consequências

- Preserva integralmente a confiabilidade jurídica do SQLite oficial e da ADR-0002.
- O teto limita a quantidade de gerações. O consumo depende dos tokens de entrada, resposta e raciocínio e deve ser conferido no faturamento.
- Mantém testes de CI 100% determinísticos e offline via `ClienteGeminiMemoria`.
