# ADR-0009 — Súmulas vinculantes ausentes da captura

**Data:** 25/12/2026
**Status:** Proposto (S19)

## Contexto

A Constituição anotada do STF não associa a nenhum dispositivo as SV 9, 17, 20, 36, 47, 48, 54, 55, 57,
58, 59 e 63. O site só mostra súmula ligada a dispositivo, então elas não apareciam.

## Decisão

1. `src/constituicao/sumulas_vinculantes.py` guarda o enunciado literal, o registro no STF e os
   dispositivos de 11 súmulas. A fonte é a exportação oficial da pesquisa do STF, de 25/12/2026.
2. O dispositivo é escolha editorial, com o motivo ao lado de cada súmula, e é revisado no pull request.
   Se o STF passar a associar a súmula, prevalece a associação do STF.
3. A SV 9, cancelada (PSV 60 e PSV 64), e a SV 30, com publicação suspensa (PSV 41), ficam fora do índice. A
   busca pelo número explica o motivo e leva ao registro oficial.
4. A ingestão e a subida do container incluem as súmulas. O comando é idempotente.

## Consequências

Súmula nova ou cancelada depois de 25/12/2026 exige nova exportação e edição do módulo.
