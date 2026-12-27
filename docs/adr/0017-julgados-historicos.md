# ADR-0017 — Julgados históricos em linha do tempo da Corte

**Data:** 26/12/2026
**Status:** Proposto
**Revisão em 27/12/2026:** a página ganhou item próprio no menu e entrada ilustrada na capa. A primeira versão deixava o menu
de fora por falta de espaço, e a ferramenta ficou escondida.

## Contexto

O site organiza os julgados por dispositivo. Faltava ver a Corte ao longo do tempo e acompanhar o mesmo problema em
decisões ligadas a artigos diferentes. O STF publicou em 2025 a obra *Casos Relevantes*, com 50 casos até 2023.

## Decisão

1. A lista fica em `src/constituicao/editorial/historicos.json`, com responsável, datas da proposta, da aprovação e da
   conferência. O SQLite não muda.
2. **Critério:** inaugurar ou virar entendimento, produzir mudança institucional ampla ou criar técnica de decisão. Cada
   caso traz o motivo. A seleção e os textos são próprios; a obra do STF é citada como referência, com link.
3. **Histórico não é essencial nem vigente.** Essencial orienta o estudo de um dispositivo. A situação do precedente segue
   a ADR-0014. O campo `depois` informa desdobramentos com fonte oficial e não cria situação.
4. **Fio** é a sequência de casos sobre o mesmo problema. Ele não afirma que um julgado superou o anterior.
5. A página `/julgados-historicos` é pública e filtra no servidor; o JavaScript só evita recarregar. A mesa mostra a marca
   no cartão e os fios na aba Relações.
6. Caso fora da base aponta para o processo no STF. Ele entra na base somente pela vigilância, com aprovação humana.
7. A data segue a citação do acórdão na base. Quando o campo da base diverge da citação, `data_na_base` registra o valor.
8. Decisão do ano corrente não entra.

## Alternativas descartadas

- **Reproduzir os 50 casos do STF:** a seleção e os resumos podem ter proteção como compilação, e a lista exclui casos
  sobretudo penais e tributários.
- **Escolher por número de citações ou por IA:** nenhum dos dois explica por que o caso importa.

## Consequências

A lista pede revisão ao menos anual, e os desdobramentos podem envelhecer antes disso. `python -m
constituicao.editorial.conferir` acusa vínculo ausente e data divergente, mas não detecta mudança de entendimento.
