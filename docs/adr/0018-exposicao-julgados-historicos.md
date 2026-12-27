# ADR-0018 — Exposição visual dos julgados históricos

**Data:** 27/12/2026
**Status:** Proposto

## Contexto

A primeira versão de `/julgados-historicos` usava os cartões da mesa de estudo. O pedido seguinte foi uma visita em estilo
de museu: vertical, dramática, com datas grandes e casos dos dois lados do eixo, próxima da apresentação da obra do STF. O
escopo aprovado define uma identidade sóbria, feita para leitura longa do texto constitucional.

## Decisão

1. A página é uma exceção visual, com template e folha de estilo próprios (`historicos.html` e `css/historicos.css`). As
   demais páginas seguem a ADR-0011 e não reutilizam essas cores, letras ou ilustrações, salvo o cartão de entrada na capa.
2. Os casos ficam em **salas** por período, em `historicos.json`. As salas cobrem a linha do tempo sem lacuna, e cada uma
   tem texto, caso em destaque e ilustração. A divisão é editorial e não periodiza oficialmente o Tribunal.
3. Os fios da ADR-0017 aparecem ao público como **visitas guiadas**. O parâmetro continua `?fio=`.
4. O servidor escreve todo o conteúdo e filtra sem JavaScript. O script monta a apresentação, com um caso por tela, e a
   busca. Um endereço com `#caso` abre a apresentação naquele caso.
5. As ilustrações são próprias, em SVG estático. Não há foto, desenho nem diagramação da obra do STF.
6. A página tem cores fixas e não segue a escolha de tema claro ou escuro.
7. Movimento só aparece para quem não pediu redução de movimento. A regra do escopo contra símbolos decorativos continua:
   o eixo é uma linha fina, com um traço até cada caso.

## Alternativas descartadas

- **Manter os cartões e trocar as cores:** preserva a sobriedade, mas não produz a sensação de percurso.
- **Página separada, ao lado da linha do tempo anterior:** duplicaria endereço, testes e manutenção do mesmo conteúdo.

## Consequências

Uma sala nova exige texto, destaque, cor e ilustração. Seis salas têm cor definida na folha de estilo; a sétima pedirá a
sua. Mudanças gerais de identidade precisam ser conferidas também nesta página.
