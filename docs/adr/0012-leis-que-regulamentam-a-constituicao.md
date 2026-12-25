# ADR-0012 — Leis que regulamentam a Constituição, em lista fechada

**Data:** 25/12/2026
**Status:** Proposto

## Contexto

Ação direta, ADPF, mandado de segurança e os demais institutos dos arts. 5º, 36, 102, 103 e 103-A só se estudam por
inteiro com a lei que os disciplina. O escopo aprovado limitava as fontes à CF e ao STF.

## Decisão

1. Entram oito leis, e só elas: 9.868/1999, 9.882/1999, 11.417/2006, 12.562/2011, 12.016/2009, 13.300/2016,
   9.507/1997 e 4.717/1965. Incluir outra lei exige novo registro de decisão.
2. A CF continua sendo o eixo. A lei aparece na aba Relações do dispositivo que ela disciplina, com os artigos ligados
   primeiro e a leitura integral sob demanda. Não há busca, linha do tempo, treino ou endereço próprios por lei.
3. Cada lei é um arquivo JSON versionado em `src/constituicao/leis/`. Cada artigo guarda texto por partes, veto,
   alteração, redação anterior quando a fonte a traz, decisão do STF e data de conferência.
4. O texto vem do Planalto e é comparado com a base do Congresso Nacional (normas.leg.br). Decisões do STF sobre a lei
   exigem acórdão ou decisão publicada no Diário Oficial da União. Divergências ficam em
   [CONFERENCIA_LEIS.md](../s22/CONFERENCIA_LEIS.md).
5. O vínculo entre artigo de lei e dispositivo da CF é escolha editorial, revista por pessoa. No caput aparecem também
   as leis ligadas às partes do artigo.
6. A mesa não anuncia superação por conta própria. O aviso editorial cobre só o que decorre de texto normativo ou de
   decisão citada, como o rol de legitimados da ação declaratória anterior à EC 45/2004.

## Alternativas descartadas

- **Tabelas novas no SQLite:** exigiriam mudar o schema e migrar o banco publicado, sem ganho para oito textos estáveis.
- **Repositórios de terceiros com leis compiladas:** o avaliado trazia lei incompleta e não registrava artigo a artigo.
- **Só um link para o Planalto:** tira a pessoa do estudo e não mostra o que o STF invalidou.

## Consequências

Atualizar uma lei é editar o arquivo, refazer a comparação e trocar a data de conferência, por PR. Não há vigilância
automática de alterações legislativas: a data exibida indica até quando o texto foi conferido.
