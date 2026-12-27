# Constituição e o Supremo — Escopo Aprovado

**Data de aprovação:** 13/12/2026
**Nome do projeto:** **Constituição e o Supremo**
**Natureza:** Projeto independente de estudo da Constituição Federal de 1988 com linhas do tempo jurisprudenciais do STF por dispositivo (artigo, parágrafo, inciso e alínea), construído sobre dados públicos oficiais do Supremo Tribunal Federal.
**Ampliação de 25/12/2026:** oito leis que regulamentam diretamente a Constituição, em lista fechada, exibidas apenas a partir do dispositivo que disciplinam ([ADR-0012](adr/0012-leis-que-regulamentam-a-constituicao.md)). O conteúdo programático de edital entra como texto do próprio aluno, para montar trilha privada, e não como fonte do site ([ADR-0013](adr/0013-trilhas-por-edital.md)).
**Ampliação de 27/12/2026:** as constituições de 1824 a 1967 e a Emenda nº 1/1969, em lista fechada, como história e comparação em página própria, fora da leitura por dispositivo ([ADR-0019](adr/0019-constituicoes-do-brasil.md)).

> **Nota de transparência editorial:** A interface e a documentação pública devem informar de forma clara que o projeto é uma iniciativa independente de organização e estudo baseada em dados públicos oficiais do STF, sem vínculo institucional com o Tribunal.

---

## 1. Base de Dados Inicial (Inventário Real Conferido)

Origem inicial: extração auditada da captura HTML oficial do STF (`data/bruto/constituicao-stf.json`, arquivo local não versionado originado da captura oficial do STF):

- **11 seções raiz:** Preâmbulo, Títulos I a IX e ADCT.
- **3.581 dispositivos/nós** na árvore constitucional (`id` + `pai`).
- **1.388 dispositivos (38,8%) com julgados** e **2.193 (61,2%) em leitura limpa**.
- **9.480 registros jurisprudenciais** e **14.102 links** (mais de 9.900 já auditados com espelho, inteiro teor PDF/RTJ, registro de súmula ou página de tema).
- **Distribuição de densidade:** 70,0% têm 1–5 julgados (mediana = 3); 90,5% têm até 15 julgados; apenas 2,0% (28 dispositivos) ultrapassam 40 julgados (máx. 209 no Art. 5º, LV).
- **6 categorias oficiais do STF:** `Súmula vinculante`, `Controle concentrado de constitucionalidade`, `Repercussão geral`, `Súmula`, `Julgados correlatos` e `Outros`.
- **Saneamento obrigatório na ingestão:** tratar explicitamente anomalias da fonte (ex.: ano `2108` identificado na captura) e separar os ~4,2% de registros sem data `j.` em grupo próprio (`S/ data`), sem inventar datas.

---

## 2. Protótipo Visual e Regras de UX Aprovadas

**Referência visual aprovada:** [docs/prototipo/constituicao-timeline.html](prototipo/constituicao-timeline.html) (validado em Chrome nos viewports `1440×920`, `768×1024` e `360×800`).

### Invariantes obrigatórios de interface e leitura
1. **Identidade visual sóbria e editorial:**
   - Paleta linho/papel (`#f6f7f3` / `#ffffff`), verde institucional (`#174b3a`), ocre/palha (`#7d5225` / `#f8eee0`) para sinalizar precedentes vinculantes/qualificados, e terracota (`#b4532a`) como linha de foco ativo.
   - **Sem símbolos geométricos decorativos (bolinhas, losangos ou trapézios):** a hierarquia entre vinculante e correlato é comunicada apenas por cor tipográfica sóbria e badges claros; o eixo temporal usa linha vertical fina + traço horizontal conectando o ano aos cartões.
   - **Exceção:** a exposição `/julgados-historicos` tem linguagem visual própria, nos limites da [ADR-0018](adr/0018-exposicao-julgados-historicos.md) (proposta). A página `/constituicoes-do-brasil` segue os da [ADR-0019](adr/0019-constituicoes-do-brasil.md).
2. **Aproveitamento amplo da tela + Leitura Focada:**
   - Container amplo (`max-width: 116rem`), **Sumário recuado à esquerda** (`14rem`, retrátil via botão ou `[`), maximizando a largura da folha de leitura.
   - **Leitura focada** (botão no topo ou tecla `F`): retrai o sumário e expande o texto constitucional horizontalmente (até `92rem`), mantendo um seletor compacto de título no topo da folha.
3. **Navegação estritamente por Título (11 seções):**
   - Apenas **um título por vez** é renderizado na página (Preâmbulo, Títulos I–IX ou ADCT).
   - Ao escolher ou avançar para outro título, o título anterior **sai de cena completamente** e a leitura inicia no topo (`scrollY = 0`), eliminando a verticalização excessiva.
   - Ao final de cada título, bloco explícito perguntando: **“Quer seguir para o próximo título?”**, com ação de avançar (e retornar ao anterior quando aplicável).
   - O sumário esquerdo expande os capítulos/artigos **somente do título ativo**.
4. **Linha do tempo inline logo abaixo do dispositivo:**
   - Dispositivos sem julgados permanecem em leitura pura, sem ruído visual.
   - Dispositivos com julgados exibem pílula discreta (`QTD · ANO–ANO ▾`) que expande a linha do tempo **diretamente abaixo da cláusula** (conectada por barra lateral terracota contínua), sem 3ª coluna fixa.
   - **3 travas obrigatórias de escala:**
     1. Apenas **um dispositivo expandido por vez** (abrir outro recolhe o anterior).
     2. **Janela progressiva:** mostra inicialmente **6 julgados**, com botão `Mostrar mais 10 (restam X)` para dispositivos densos.
     3. **Saída sempre à mão:** cabeçalho *sticky* fino com `Recolher ↑` no topo do bloco e botão `Recolher ↑` no rodapé.
   - **Espinha cronológica:** cada ano aparece **uma única vez**, com cartões recolhidos por padrão (prévia de 2 linhas) que expandem no próprio cartão exibindo síntese oficial, metadados (`Julgamento`, `Publicação`, `Órgão`, `Relatoria`, `Tema RG`), precedentes *"No mesmo sentido"*, links oficiais verificados e conexões cruzadas (*"Este precedente também incide em..."*).
5. **Busca global (`/`) e saltos cruzados entre títulos:**
   - Busca instantânea por dispositivo (artigo/inciso/alínea/texto) e por precedente (classe, número, tema, súmula ou termo).
   - Clicar em um resultado ou vínculo cruzado de outro título troca de título automaticamente, posiciona no dispositivo alvo e expande o cartão correspondente.

---

## 3. Mecanismo de Vigilância Jurisprudencial Aprovado (2 Camadas — 100% Determinístico na Coleta)

Foco exclusivo em **julgados vinculados diretamente a artigos, parágrafos, incisos e alíneas da CF/88** (nunca coleta aleatória):

1. **Camada 1 — Sentinela Determinística (obrigatória, 0% IA, 100% auditável):**
   - **Fonte A (API de jurisprudência do STF):** consulta incremental por cursor de publicação filtrando `CF-1988` em `legislacao_citada_texto`, priorizando Plenário, Controle Concentrado (`ADI`/`ADC`/`ADPF`/`ADO`), Repercussão Geral e Súmula Vinculante, com parser determinístico de `ART / PAR / INC / LET`.
   - **Fonte B (Diff da fonte oficial):** verificação periódica por hash de alterações publicadas em *"A Constituição e o Supremo"*.
   - **Fonte C (Radar de desdobramento de processos catalogados):** monitora processos já presentes nas linhas do tempo (ex.: `MC` que julgou mérito, `Tema RG` que fixou tese, `ED` com modulação).
   - Grava diretamente na **fila de vigilância** (`vigilancia_candidatos`); jamais publica automaticamente na linha do tempo.
2. **Camada 2 — Revisão Humana Proativa (Painel `/revisao` + Conector MCP opcional):**
   - Aprovação, rejeição ou ajuste de dispositivo (`artigo`/`§`/`inciso`/`alínea`) registrados em trilha imutável (`vigilancia_revisoes`).
   - Exposição opcional de ferramentas MCP de leitura/aprovação da fila semanal para integração com **Claude Duet** (briefing editorial + aprovação humana) ou **ChatGPT Dots** (fluxo ligado a GitHub/PRs). **Meta Muse** descartado por desalinhamento de perfil.

> **Exclusão explícita aprovada:** Não haverá camada intermediária de triagem automatizada por API de IA (antiga E4 removida por decisão do usuário em 13/12/2026). O produto opera sem dependência nem custo recorrente de inferência LLM na ingestão ou vigilância.

---

## 4. Critérios Obrigatórios de Qualidade e Integridade Jurídica

- **100% dados públicos oficiais:** nenhuma obra doutrinária comercial entra no repositório, na ingestão ou na geração.
- **Rastreabilidade integral:** todo julgado conserva identidade canônica, datas de julgamento e publicação, fonte oficial verificada e registro de eventuais divergências de data.
- **Ordem cronológica ≠ superação:** a linha do tempo nunca infere *overruling* apenas pela data mais recente; mudança de entendimento, distinção ou modulação exigem base documental confirmada.
- **Princípio da aprovação humana:** descoberta automática pela vigilância nunca equivale à publicação na linha do tempo pública.
