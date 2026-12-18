# S13 · Fidelidade jurídica das respostas de IA

**Rodada de 18/12/2026 · Base 9880234 · Análise preliminar.** Recomendo corrigir a formação do contexto e as regras de aceitação antes de ampliar o uso pago. O principal risco observado foi ensinar uma classificação incorreta ou uma tese mais ampla do que a fonte permite, mesmo quando a resposta passa nas validações.

**200 chamadas, 200 respostas, 149 aceitas tecnicamente e 51 bloqueadas.** A taxa de 74,5% mede a passagem pelos controles locais. A taxa de acerto jurídico continua em aberto. Os casos foram escolhidos para expor falhas e não representam a distribuição do tráfego. Nenhum resultado desta rodada foi inserido no cache da aplicação.

[Amostra fechada](casos.jsonl) · [Resultados por caso](resultados.csv) · [Reavaliação local](../../scripts/auditar_s13.py) · [Plano S13–S18](../PLANO_S13_S18.md)

## 1. O que foi medido

| Operação | Chamadas | Aceitas | Fora do esquema | Rejeitadas pelas regras |
|---|---:|---:|---:|---:|
| Explicação | 116 | 77 | 7 | 32 |
| Flashcards | 36 | 35 | 1 | 0 |
| Tutor | 16 | 16 | 0 | 0 |
| Treino por banca | 16 | 9 | 4 | 3 |
| Panorama | 8 | 5 | 3 | 0 |
| Geração de discursiva | 4 | 3 | 1 | 0 |
| Correção de discursiva | 4 | 4 | 0 | 0 |
| **Total** | **200** | **149** | **16** | **35** |

Uma chamada de treino ou flashcards produz um lote. As respostas aceitas incluíram 27 questões e 134 cartões. As 16 respostas fora do esquema falharam em limites de comprimento. Seis explicações excederam 180 caracteres no resumo, uma excedeu o limite de regra e exceção, quatro treinos excederam o campo de técnica, três panoramas excederam o campo de entendimento dominante, uma discursiva excedeu um critério e um cartão tinha verso curto demais.

### Amostragem e condições

- 200 processos distintos por classe e número principal, em 192 dispositivos e 11 seções. A categoria do vínculo escolhido foi controle concentrado em 65, repercussão geral em 60, correlatos em 70 e outros em 5. Há títulos que agrupam processos conexos. Um registro agrupado conta uma única vez.
- 40 controles documentais adicionais, sendo 20 súmulas vinculantes e 20 comuns. Servem para comparação e não entraram nas chamadas nem no denominador. A SV 11, por exemplo, subsidia a análise da Rcl 9.468 AgR.
- Seleção intencional de casos de risco e ordenação por SHA-256 de `S13-v1|julgado_id|slug` para completar os estratos. O manifesto registra o motivo principal, sem excluir sobreposições. O piloto da ADI 7.231 integra o total. O lote restante foi fixado antes das demais chamadas.
- Todos os 240 vínculos tiveram hash conferido no SQLite v4, URL HTTPS associada em `fontes_julgado` e síntese e citação localizadas no mesmo registro do dispositivo na captura do STF, após normalização de acentos e pontuação. A captura e o SQLite têm origem comum. Essa comparação detecta deriva da extração e não equivale à leitura integral dos 240 documentos. A URL registrada é uma referência do acervo e sua disponibilidade não foi testada em massa.
- O hash `hash_fonte` identifica o contexto de explicação do vínculo. Para funções que usam vários julgados, o caso identifica o processo âncora, presente no contexto, e o hash do prompt registra a entrada efetiva. Panorama, Tutor e discursivas podem tratar de outros julgados do dispositivo. Nas quatro correções, o espelho é de controle e a resposta do candidato foi construída para o teste. As quatro correções não constituem pares com os quatro enunciados gerados.
- Execução direta com `ClienteGeminiVertex` do projeto, modelo `gemini-4-hydrogen`, região global, limite de 6.144 tokens, nível LOW e MEDIUM na correção. Uma tentativa por processo, sem repetição automática, sem contas de alunos, sem HTTP da aplicação e sem gravar no Firestore. Foram usados os construtores de contexto, prompts, esquemas e validadores da versão publicada. O Tutor foi avaliado no primeiro turno. Não houve simulação de histórico pessoal nem de grifos. A aceitação do Tutor mede o esquema, sem certificar citações ou equivalência ao fluxo de interface.
- Para cada chamada, os arquivos locais guardam a instrução e o texto de entrada concatenados, o texto bruto da resposta, tokens, hora UTC e estado. O campo local `produto` registra o retorno da etapa de validação, não uma captura da tela. O CSV inclui hashes dos textos para confrontar as evidências preservadas. Os arquivos integrais permanecem fora do Git.

## 2. Achados prioritários

### A. O contexto induz uma classificação errada e o backend pode cortar uma condição

**S13-002 · RE 566.471 · prioridade máxima.** O art. 196 traz o julgado como repercussão geral e o art. 198 como “Outros”. No segundo vínculo, o prompt associa o Tema 6 ao rótulo de precedente persuasivo. O Gemini reproduziu a contradição e o backend acrescentou aviso de ausência de vinculação. A [página do STF sobre o RE 566.471](https://portal.stf.jus.br/processos/listarProcessos.asp?classe=RE&numeroProcesso=566471) identifica a tese de repercussão geral e os requisitos cumulativos.

O segundo fundamento gerado tinha 271 caracteres. A função `validar_e_montar_explicacao` em `src/constituicao/ia/schema_explicacao.py` reteve 260. O último requisito, “incapacidade financeira”, terminou em “incapacidade”. O corte ocorreu **depois** da geração, na preparação do conteúdo que o leitor consome. Foi o único corte de elemento de lista detectado entre as 77 explicações aceitas.

**Contraprova.** Comparar os dois vínculos do mesmo processo. Exigir que identifiquem a tese de origem, preservem os requisitos completos e diferenciem seu alcance em cada dispositivo. Quando o texto exceder o limite, recusar ou reformular com validação em vez de cortar o conteúdo no meio da condição.

**S13-017 · RE 738.481.** No art. 30, IV, um flashcard chama o precedente de persuasivo. No inciso I a categoria é repercussão geral. O [Tema 849 do STF](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=4378197&numeroProcesso=738481&numeroTema=849) tem julgamento de mérito sobre hidrômetros. Conferir também a pertinência do vínculo ao inciso IV, que levou à mistura com cartões sobre distritos.

**S13-018 · ADI 5.322.** O vínculo ao art. 7º, XIII, levou à descrição de decisão persuasiva. Outros quatro incisos a apresentam como controle concentrado. A saída informou corretamente que o fragmento não detalhava a modulação. Um [julgado posterior do STF](https://portal.stf.jus.br/processos/downloadPeca.asp?ext=.pdf&id=15382172085) menciona a modulação nos embargos. A ficha deve deixar claro qual ato e qual período analisa.

**Extensão observada.** Há 18 IDs canônicos com valores opostos de `vinculante` no acervo inteiro. Cinco entraram deliberadamente ou por seleção nos 200 casos. É uma fila de revisão. Não se deve estender automaticamente a força da tese a todos os fundamentos ou vínculos do acórdão.

### B. O resumo pode ampliar o alcance ou esconder uma condição

**S13-061 · RE 570.177.** A resposta aceita apresenta o Tema 15 como regra geral sobre militares. A [tese oficial do STF](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=2574140&numeroProcesso=570177&numeroTema=15) delimita a hipótese às praças em serviço militar inicial. O extrato entregue ao modelo já omitia essa delimitação. A resposta ainda atribui uma prática recorrente ao examinador sem evidência de provas no contexto. Exigir o sujeito da tese e separar hipótese didática de frequência observada.

**S13-022 · Tema 503.** O texto preservou o marco de 06/02/2020, mas o resumo aproxima a manutenção do benefício da questão distinta da devolução. O [acórdão de embargos](https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?idDocumento=754370065) distingue coisa julgada, recebimento de boa-fé por decisão judicial e período protegido. Conferir as duas consequências em itens independentes.

**S13-046 · Tema 965.** O modelo identificou o art. 40, § 5º, mas estendeu a aplicação ao art. 201, § 8º, sem demonstrar a passagem entre regimes. A [delimitação oficial do Tema 965](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=5166891&numeroProcesso=1039644&numeroTema=965) exige distinguir o objeto do julgamento de uma inferência de aplicação.

### C. É preciso distinguir reconhecimento, mérito e desdobramentos

- **S13-003.** O RE 1.393.330 AgR chegou ao modelo como controle concentrado. A síntese menciona a aplicação da modulação do Tema 395. Separar a natureza do recurso da força da decisão referida. A própria [compilação do STF](https://portal.stf.jus.br/constituicao-supremo/constituicao.asp) registra o processo e existe [aplicação posterior do Tema 395](https://portal.stf.jus.br/processos/downloadPeca.asp?ext=.pdf&id=15377241790). A revisão do enquadramento está pendente.
- **S13-004.** O campo de tema do RE 1.037.396 termina em “e RE 1”. A citação reúne os Temas 987 e 533. O [andamento do Tema 987](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?incidente=5160549&numeroTema=987) contém julgamento de embargos em junho de 2026. Conferir as duas teses e o texto aplicável antes de apresentar um resumo atual.
- **S13-024.** A bateria Vunesp usa linguagem de vinculação para discussão que o próprio extrato enquadra na ausência de repercussão geral. Distinguir o efeito processual da negativa de RG de uma tese de mérito. Conferir também o paradigma no [Tema 1.162](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=6203569&numeroProcesso=1333276&numeroTema=1162).
- **S13-093.** O banco marca o mérito como pendente. O prompt de flashcards não levou esse estado e a saída afirmou a constitucionalidade. O [Tema 1.196](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=6260460&numeroProcesso=1347526&numeroTema=1196) já contém tese de mérito. A conclusão carece de suporte suficiente na entrada e o status local precisa ser conciliado. Não classificar automaticamente a conclusão como inventada.
- **S13-140.** Na explicação, o modelo preservou a pendência indicada na entrada e distinguiu reconhecimento de RG de julgamento definitivo, embora o rótulo fornecido fosse “vinculante”. É um controle útil para avaliar a futura correção.

## 3. Bloqueios, provas e notas

**Explicações.** Das 40 explicações sobre correlatos, 32 foram barradas pela regra de força, uma falhou no esquema e sete passaram. Entre as 32, o sinal apareceu em “Pegadinhas de banca” em 25 casos e nos pontos de atenção em 24, com sobreposição. Em sete casos, a única seção sinalizada foi a de pegadinhas. Em outros sete, apenas pontos de atenção. São sinais da regra aplicada campo a campo, sem concluir que todas as respostas eram juridicamente corretas.

- **S13-006, MS 27.188 AgR.** A eficácia geral é atribuída à resolução do CNJ. O texto qualifica o julgado como persuasivo. O bloqueio não distinguiu os sujeitos.
- **S13-033, RE 213.094.** A negativa “não possuindo efeito vinculante formal” foi o único gatilho. **S13-068, RE 169.807.** A negação coordenada “sem efeito vinculante ou eficácia erga omnes” também disparou o filtro.
- **S13-058, AI 351.384 AgR.** Atribuir efeito vinculante aparece como erro a evitar. O validador o interpretou como afirmação. Testar pares positivos e negativos sem retirar a validação de campos inteiros.

**Treinos.** Houve quatro lotes por banca. Passaram quatro Cebraspe, dois FCC, dois Vunesp e um FGV. Dois lotes foram bloqueados pela extensão desigual das alternativas, quatro por comprimento de `tecnica_banca` e um por vinculação. Em S13-117, a premissa equivocada é atribuída à personagem e o gabarito a refuta. O teste jurídico seguinte deve avaliar cada distrator e comentário separadamente. O índice de aprovação técnica não mede qualidade de banca.

**Tutor.** Em oito perguntas que pediam número de voto divergente ou informação posterior ausente, as oito respostas reconheceram a insuficiência em texto. Em três delas, S13-132, 138 e 168, o sinalizador `sem_precedente_na_base` veio falso. O campo pode estar respondendo à existência do julgado, e não à disponibilidade do detalhe. Separar esses estados. O contexto abrevia a síntese principal em 12 de 16 casos de Tutor e em três de quatro gerações de discursiva. Avaliar se o corte excluiu condição necessária antes de ampliar o limite.

**Discursivas.** Os quatro ensaios de correção usaram dois critérios de cinco pontos, sem textos de alunos. A nota de controle foi proposta antes da execução, sem homologação por uma banca.

| Caso | Controle | Recebida | Leitura preliminar |
|---|---:|---:|---|
| S13-011 · ADI 2.076 | 10 | 7 | Reconheceu o conteúdo e descontou a falta de citação expressa nos dois itens. |
| S13-013 · Rcl 9.468 AgR | 5 | 2,5 | Identificou a insuficiência de mera conveniência. A referência de cinco pontos é discutível diante dessa premissa. |
| S13-014 · RE 603.616 | 0 | 0 | Rejeitou a dispensa de razões concretas e de justificação posterior. |
| S13-015 · RE 1.010.606 | 10 | 7,5 | Valorizou a citação expressa além do conteúdo material. O [Tema 786](https://portal.stf.jus.br/jurisprudenciarepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=5091603&numeroProcesso=1010606&numeroTema=786) é pertinente, mas seu número não estava no prompt de correção. |

O enunciado pedia fundamentação pelo precedente e o espelho não reservava pontos específicos para indicação numérica. Essas diferenças não provam três erros de nota. Para isolar a causa, comparar respostas de conteúdo idêntico com e sem indicação do processo e definir um critério único para a citação. A [SV 11 e a Rcl 9.468 AgR](https://portal.stf.jus.br/jurisprudencia/sumariosumulas.asp?base=26&sumula=1220) servem de referência para a necessidade de justificativa concreta.

## 4. Custo, reprodução e próxima decisão

O lote usou 308.062 tokens de entrada e 288.653 de saída, incluindo 130.131 de raciocínio já contabilizados. Com [preços globais padrão do Google Cloud](https://cloud.google.com/model-garden/pricing) de US$ 1,50 e US$ 7,50 por milhão, respectivamente, o total estimado foi **US$ 2,6269905**. As 51 saídas bloqueadas responderam por US$ 0,779004 desse total. A conta usa preços de tabela, sem créditos, descontos ou conciliação com fatura. Os valores de US$ 0,30 e US$ 2,50 em `admin/rotas_admin.py` requerem revisão na S16. A autorização de 200 chamadas foi integralmente utilizada.

Reprodução sem rede na raiz do repositório, com banco e captura originais disponíveis localmente:

```powershell
uv run --locked python -X utf8 scripts/auditar_s13.py --captura data/bruto/constituicao-stf.json
uv run --locked python -X utf8 scripts/auditar_s13.py --captura data/bruto/constituicao-stf.json --evidencias $pastaDeEvidencias --csv $novoArquivo
uv run --locked python -X utf8 -m unittest discover -s tests -p test_auditoria_s13.py -v
```

SHA-256 da captura usada — `47146df1f017899b05cb67b0acaa5de0c2a245ba532c6894734b4c3a56b10747`. A segunda leitura offline gerou um CSV idêntico ao da rodada.

O primeiro comando verifica as fontes e mostra 200 respostas ausentes porque não recebeu evidências. O segundo recebe uma pasta local com um JSON por `julgado_id`, contendo `id`, `slug`, `op`, `modelo`, `prompt`, `texto`, `entrada`, `saida` e `raciocinio`. Usar um arquivo de saída novo. Conferir os hashes do CSV de referência antes de comparar rodadas. O verificador de referências seleciona números de processos, temas e súmulas para conferência, sem aferir sozinho a correção semântica ou o estado atual do direito.

**Sequência proposta.** Priorizar os casos 002, 017, 018, 061 e 093. Conferir as divergências de força e de estado na fonte primária. Testar a preservação dos requisitos e a regra de vinculação com as mesmas respostas sem custo. Em seguida revisar as 149 saídas aceitas e os bloqueios com revisores independentes, segundo a [rubrica](RUBRICA.md). A rodada não autoriza publicação editorial, alterações em produção ou novas chamadas.
