// Redação anterior e atual: um cartão por emenda na aba Relações. Usado por conta_leitor.js.
(() => {
  'use strict';

  if (!window.CFMesa) return;
  const { el } = window.CFMesa;

  function trechos(partes, marca) {
    return partes.map(([texto, mudou]) => (mudou ? el(marca, { text: texto }) : texto));
  }

  function coluna(titulo, origem, conteudo) {
    return el(
      'div',
      { class: 'redacao-lado' },
      el('h4', { class: 'redacao-titulo' }, titulo, el('span', { text: origem })),
      el('p', { class: 'redacao-texto' }, ...conteudo),
    );
  }

  function avisoDe(mudanca) {
    if (!mudanca.depois) return null;
    if (mudanca.troca_integral) return 'A emenda trocou o texto inteiro, por isso não há trechos marcados.';
    return 'Riscado: o que saiu. Sublinhado: o que entrou.';
  }

  function cartao(mudanca, indice) {
    const atual = indice === 0;
    const aviso = avisoDe(mudanca);
    const acao = mudanca.depois ? 'Mudou' : 'Revogou';
    const alvo = mudanca.origem_anterior === 'Texto de 1988' ? 'o texto de 1988' : `a redação da ${mudanca.origem_anterior}`;
    return el(
      'details',
      { class: 'lei-cartao redacao-cartao', open: atual ? '' : null },
      el(
        'summary',
        {},
        el('strong', { text: mudanca.emenda }),
        el('span', { class: 'lei-meta', text: `${acao} ${alvo}` }),
      ),
      el(
        'div',
        { class: 'lei-corpo' },
        el(
          'div',
          { class: 'redacao-lados' },
          coluna('Antes', mudanca.origem_anterior, trechos(mudanca.antes, 'del')),
          coluna(
            atual ? 'Hoje' : 'Depois',
            mudanca.emenda,
            mudanca.depois ? trechos(mudanca.depois, 'ins') : ['Texto revogado.'],
          ),
        ),
        aviso ? el('p', { class: 'lei-fonte', text: aviso }) : null,
      ),
    );
  }

  function criarGrupo(redacoes) {
    if (!redacoes?.mudancas.length) return null;
    const link = (href, text) => el('a', { href, target: '_blank', rel: 'noopener noreferrer', text });
    return el(
      'div',
      { class: 'remissoes-grupo' },
      el('h3', { class: 'mesa-rotulo', text: 'Redação anterior e atual' }),
      el('div', { class: 'leis-cartoes' }, ...redacoes.mudancas.map(cartao)),
      el(
        'p',
        { class: 'lei-fonte' },
        'Textos anteriores da ',
        link(redacoes.fontes.principal, 'base do Congresso Nacional'),
        ', comparados com o ',
        link(redacoes.fontes.segunda, 'Planalto'),
        '.',
      ),
    );
  }

  window.CFRedacoes = { criarGrupo };
})();
