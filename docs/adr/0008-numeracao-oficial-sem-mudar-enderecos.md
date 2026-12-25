# ADR-0008 — Numeração oficial da CF sem mudar endereços salvos

**Data:** 25/12/2026
**Status:** Proposto (S19)

## Contexto

O arquivo do STF tem erros materiais de numeração, como o CNJ no inciso I do art. 92, em vez do I-A.
Ele também entrega §§, incisos e alíneas no mesmo nível, sob o artigo. A ingestão perdia sufixos
(`II-A`, `§ 5º-A`) e exibia "Art. 102 · Alínea a", sem o inciso a que a alínea pertence.

## Decisão

1. `src/constituicao/numeracao.py` corrige só o marcador inicial dos itens listados em
   `CORRECOES_MARCADOR`, cada um com a emenda que comprova a numeração. O restante do texto não muda.
2. O endereço completo é montado pela ordem do texto: a alínea pertence ao último inciso, e o inciso,
   ao último parágrafo. Dois incisos do caput que a fonte traz depois dos parágrafos (art. 22, XXX,
   e art. 167, XII) são reconhecidos por continuarem a sequência do caput.
3. O `slug` não muda. Favoritos, notas, grifos, cadernos e trilhas dependem dele. O endereço oficial,
   como `/cf/art-100-par-18`, redireciona para o slug existente.
4. A ingestão registra em `anomalias_ingestao` toda quebra de sequência que restar. A subida do
   container corrige bancos já gravados. `python -m constituicao.numeracao --verificar` lista as quebras.

## Consequências

- No art. 146, `/cf/art-146-par-1` e `/cf/art-146-par-2` já existiam e continuam abrindo os atuais
  §§ 2º e 3º. Mudar isso deslocaria anotações para o parágrafo errado.
- Explicações de IA em cache dos dispositivos com rótulo alterado são geradas de novo quando pedidas.
- O inciso II do § 2º do art. 149 aparece duas vezes na fonte. Os dois ficam, pois podem ter julgados
  próprios, e a repetição fica registrada como anomalia.
