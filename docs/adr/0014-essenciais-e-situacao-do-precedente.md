# ADR-0014 — Julgados essenciais e situação do precedente

**Data:** 26/12/2026
**Status:** Proposto

## Contexto

Os dispositivos mais densos chegam a dezenas de julgados, sem indicar por onde começar. A base também guarda
precedentes que o STF já superou, modulou ou limitou, e o cartão não avisava. O aluno podia decorar a execução
provisória da pena no ARE 964.246 sem saber das ADCs 43, 44 e 54.

## Decisão

1. As duas listas ficam em JSON versionado (`src/constituicao/editorial/`), com responsável, data da proposta e data da
   aprovação. O SQLite não muda.
2. **Essenciais:** cinco a dez julgados por dispositivo, cada um com o motivo em uma linha. A mesa abre nessa seleção e
   deixa "Todos" ao lado. Busca, link direto para julgado de fora e artigo completo abrem a lista inteira.
3. **Situação:** superado, superado em parte, alcance limitado, efeitos modulados ou mudou o entendimento. Cada registro
   cita trecho literal de um acórdão da base, com link para o STF. Sem esse acórdão na base, o aviso não aparece.
4. A data nunca basta. Quando o acórdão posterior não declara a superação, o registro leva a marca `inferida` e o aviso
   diz ao aluno que a conclusão é editorial.
5. Não existe selo "vigente". Ausência de aviso significa apenas que nada foi registrado.
6. `python -m constituicao.editorial.conferir` compara ids, dispositivos e trechos com a base completa e gera o
   documento de revisão ([CONFERENCIA_ESSENCIAIS.md](../s25/CONFERENCIA_ESSENCIAIS.md)). Deve ser executado sempre que a
   lista ou a base mudar.

## Alternativas descartadas

- **Escolher essenciais por contagem ou por selo vinculante:** daria peso igual a teses pontuais e a precedentes
  estruturais.
- **Classificar por IA:** a ADR-0002 mantém a triagem determinística, e o erro aqui ensinaria direito superado.
- **Alterar o selo de vinculante do precedente superado:** a ADR-0007 trata da força do acórdão quando julgado. O novo
  aviso aparece ao lado.

## Consequências

A lista exige manutenção quando o STF muda de entendimento. A aprovação de novo julgado na vigilância não cria nem
remove situação sozinha.
