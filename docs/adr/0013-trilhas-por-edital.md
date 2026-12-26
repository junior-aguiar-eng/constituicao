# ADR-0013 — Trilhas por edital com dicionário revisado e conferência do aluno

**Data:** 25/12/2026
**Status:** Aprovado (itens 2 e 6 ajustados pela proposta da [ADR-0016](0016-cronograma-e-registro-de-estudo.md))

## Contexto

O aluno quer transformar o conteúdo programático de Direito Constitucional em uma ordem de estudo. A medição de cinco
editais ([MEDICAO.md](../s23/MEDICAO.md)) mostrou que 75% dos assuntos têm artigo na CF e que o restante é quase todo
doutrina.

## Decisão

1. A associação é feita por um dicionário versionado (`src/constituicao/editais/temas.json`), sem IA. O vínculo entre
   tema e dispositivo é escolha editorial, revista por pessoa ([DICIONARIO.md](../s23/DICIONARIO.md)).
2. Assunto teórico, de lei fora da base ou de Constituição estadual aparece como "fora da base". Nenhum recebe artigo
   por aproximação.
3. A entrada é texto colado, até 500 mil caracteres. O sistema recorta o bloco de Direito Constitucional e descarta o
   restante. O edital não é guardado; a trilha guarda os assuntos e os dispositivos.
4. O aluno confere antes de salvar e pode corrigir depois. A correção vale para as próximas trilhas da mesma pessoa e
   nunca para as de outras.
5. A trilha fica em `usuarios/{uid}/trilhas_edital`, incluída na exportação e na exclusão da conta. O SQLite não muda.
6. O plano de hoje usa a trilha com a prova mais próxima e divide o que falta pelos dias até a véspera. Sem data, vale
   a meta diária de dispositivos.
7. Limites iniciais: 1 trilha no Gratuito e 10 no Pro.

## Alternativas descartadas

- **IA para o que sobra:** a sobra é doutrina, e a sugestão tenderia a forçar artigos. Pode voltar com selo próprio,
  conforme a ADR-0005, se editais novos mostrarem lacunas reais.
- **Envio de PDF agora:** exige limite de tamanho, leitura de arquivo não confiável e aviso para texto escaneado. Colar
  o texto resolve o caso principal.
- **Correções compartilhadas entre alunos:** um engano de uma pessoa alcançaria as demais sem revisão.

## Consequências

Edital com vocabulário novo deixa assuntos sem artigo até o dicionário crescer. Cada acréscimo passa pelo teste contra
os editais já medidos.
