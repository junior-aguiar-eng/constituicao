# ADR-0021 — A Semana Constitucional

**Data** 27/12/2026

**Status** Proposto

## Decisão

A seção semanal integra `/hoje#semana`. A retrospectiva `/hoje/mensal` reúne o primeiro
destaque de cada semana editorial. Essa regra substitui o rodízio mensal da
[ADR-0020](0020-hoje-na-constituicao.md). A estante, o índice por tema e o PDF
continuam sendo os pontos de consulta. Clicar em um destaque ou conferir a resposta
de uma pergunta abre a ficha correspondente no índice.

O coletor diário do STF mantém as mesmas chamadas. Além de título, processo, resumo,
ramo e data do julgamento, aproveita a indicação de repercussão geral, a presença de
tese, o órgão e os números de artigos identificados nas linhas da CF/1988.
O leitor só oferece links para artigos existentes no acervo. Uma remissão ao artigo
não implica confirmação do inciso ou parágrafo.

A edição atual e o arquivo ficam no mesmo objeto da revista. Os três volumes mais
recentes aparecem na estante. Ao sair da estante, o volume passa para o arquivo, com
limite de 52 volumes anteriores. O HTML e os PDFs são montados sob demanda.
Não há novo agendamento, consulta a dados de conta, mudança no SQLite ou gravação na
fila de revisão. A vigilância de acórdãos, a aprovação de novas decisões e a linha do
tempo seguem a [ADR-0002](0002-vigilancia-deterministica-sem-triagem-ia.md).

## Critérios

- A semana vai de segunda a domingo em Brasília. Cada novo volume mantém como referência
  a primeira coleta no projeto. Para os volumes já disponíveis na implantação (1239 a
  1241), usamos as semanas do [calendário do STF](https://portal.stf.jus.br/textos/verTexto.asp?pagina=Calendario_publicacoes_Informativo&servico=informativoSTF).
  A data editorial não comprova o dia de publicação. Se uma semana atravessar o mês,
  vale o mês de referência do primeiro volume. Sem matéria nova, a última seleção
  permanece datada, inclusive no recesso.
- Título, resumo, data do julgamento e tipo de incidente iguais permitem reunir
  processos na mesma ficha. A curadoria também descarta republicações do mesmo
  processo com o mesmo resumo e data apesar de novo título. Uma nova data, incidente
  ou alteração no resumo pode aparecer novamente. Não há comparação semântica de
  teses ou inferência de superação. Uma correção na edição de origem atualiza a ficha.
- A seleção prioriza a indicação de repercussão geral, o controle concentrado, os
  artigos citados, a presença de tese e a matéria constitucional. Data, processo e
  título desempatam. Até cinco assuntos disponíveis, selecionar no máximo três.
  Acima disso, selecionar cinco. Não completar com repetições.
- As perguntas de revisão convidam o leitor a recuperar o entendimento antes de abrir
  o resumo do STF. Não são questões autorais com gabarito. Nenhum texto de tarefa
  privada ou de outro tribunal é transferido para o site.

## Operação

O leitor aceita o formato anterior da revista. Para alimentar o arquivo e as novas
referências, atualizar também a imagem do job existente e confirmar uma coleta.
Não criar outra tarefa no Scheduler. A coleta é limitada às três últimas edições.
Uma indisponibilidade superior à janela de coleta exige conferência das lacunas.
O arquivo não reconstrói automaticamente edições que nunca foram coletadas.
