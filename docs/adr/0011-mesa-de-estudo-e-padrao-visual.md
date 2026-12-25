# ADR-0011 — Mesa de estudo por dispositivo e padrão visual

**Data:** 25/12/2026
**Status:** Proposto

## Contexto

As ferramentas de estudo foram acrescentadas uma a uma e apareciam em três lugares: uma barra ao tocar no texto, o
cabeçalho da linha do tempo e cada cartão de julgado. O CSS acumulou 57 tamanhos de letra e 34 arredondamentos, com
cores escritas direto nas regras, o que impedia um tema escuro.

## Decisão

1. Cada dispositivo tem uma única mesa. As ações rápidas (Estudado, Salvar, Grifar, Copiar) ficam no topo, e o
   conteúdo se divide em Julgados, Treinar, Notas e Relações. Ferramenta nova entra em uma dessas abas.
2. `mesa.js` é dono da casca. Os outros módulos preenchem as abas e reagem aos eventos `cf:mesa-*`, sem criar
   barras próprias.
3. O caput pode reunir o artigo inteiro. Cada julgado guarda o dispositivo de origem, usado por treino, Tutor e
   explicação.
4. Letra, arredondamento e cor saem das variáveis de `:root`. Verde indica ação e seleção, ocre indica precedente
   vinculante e terracota indica erro.
5. O tema usa `light-dark()`. A escolha fica em `localStorage`, por aparelho, e é aplicada por `tema.js` antes da
   primeira pintura. Navegador sem suporte permanece no tema claro.
6. O contraste mínimo de 4,5:1 é verificado por `tests/validar_mesa.py`.

## Alternativas descartadas

- **Painel lateral fixo:** separa a ferramenta da norma e não cabe no celular.
- **Tema salvo na conta:** exigiria mudar o cadastro e não valeria para quem lê sem entrar.

## Consequências

`tema.js` bloqueia a renderização por ser carregado no início; é pequeno e fica em cache. O visual do iPhone depende de
teste em aparelho real.
