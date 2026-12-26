# ADR-0015 — Lacunas com revisão, simulado sem IA nova e redação anterior

**Data:** 26/12/2026
**Status:** Proposto

## Contexto

As lacunas escondiam termos do texto, mas não registravam acerto nem voltavam na data certa. As questões geradas por IA
ficavam presas ao dispositivo de origem. Dispositivos emendados mostravam a emenda, sem o texto que ela trocou.

## Decisão

1. **Lacunas:** o aluno digita ou se autoavalia. A rodada inteira de um dispositivo vira uma nota da revisão espaçada já
   usada nos flashcards. Repetir no mesmo dia não adianta a agenda; errar sempre reagenda. Dados na coleção `lacunas` do
   Firestore, com exportação e exclusão LGPD.
2. **Simulado:** monta a prova só com questões já guardadas no cache, por título e banca, sem chamar o modelo. Cada
   simulado consome um treino da cota mensal. Questão apoiada em precedente superado, no todo ou em parte (ADR-0014), fica
   fora. A correção sai no fim e os erros vão ao Caderno de Erros.
3. **Redação anterior:** textos em JSON versionado (`src/constituicao/editorial/redacoes.json`), sem mudança de schema. A
   aba Relações mostra uma mudança por emenda, com o que saiu e o que entrou marcados por comparação de palavras.
4. A fonte é a base do Congresso Nacional, comparada com o Planalto. Divergência se resolve pela publicação original
   (Câmara para 1988, Diário Oficial para as emendas), salvo erro material evidente. As escolhas estão em
   [CONFERENCIA_REDACOES.md](../s25/CONFERENCIA_REDACOES.md).
5. Dispositivo renumerado ou deslocado não entra: o mesmo número passou a abrigar outra norma.

## Alternativas descartadas

- **Gerar questões na hora para completar o simulado:** gasto de IA sem autorização e prova demorada.
- **Guardar redações no SQLite:** exigiria migração e reingestão da base publicada.
- **Marcar diferenças no navegador:** a comparação no servidor é testável e não pesa no celular.

## Consequências

O simulado pode vir menor que o pedido em títulos pouco treinados. Nova emenda exige acrescentar o texto substituído ao
JSON. O cartão não informa se o STF invalidou a redação anterior enquanto ela vigorava.
