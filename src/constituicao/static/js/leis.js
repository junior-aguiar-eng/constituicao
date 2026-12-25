// Leis que regulamentam a Constituição: cartões da aba Relações, com os artigos ligados ao
// dispositivo primeiro e a lei inteira sob demanda. Usado por conta_leitor.js.
(() => {
  'use strict';

  if (!window.CFMesa) return;
  const { el } = window.CFMesa;
  const cache = new Map();
  const SITUACOES = {
    inconstitucional: 'Declarado inconstitucional pelo STF',
    constitucional: 'Constitucional, segundo o STF',
    veto: 'Veto examinado pelo STF',
  };

  const dataBr = (iso) => iso.split('-').reverse().join('/');
  const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

  function linkExterno(href, texto) {
    return el('a', { href, target: '_blank', rel: 'noopener noreferrer', text: texto });
  }

  async function buscarLei(id) {
    if (!cache.has(id)) {
      const resp = await fetch(`/api/leis/${encodeURIComponent(id)}`, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      cache.set(id, await resp.json());
    }
    return cache.get(id);
  }

  function montarDecisao(decisao) {
    return el(
      'div',
      { class: `lei-nota${decisao.situacao === 'inconstitucional' ? ' erro' : ''}` },
      el('strong', { text: `${SITUACOES[decisao.situacao]}.` }),
      ` ${decisao.resumo} `,
      linkExterno(decisao.fonte, `${decisao.titulo}, julgamento concluído em ${dataBr(decisao.data)}`),
    );
  }

  function rotuloDe(parte) {
    if (parte.tipo === 'inciso') return `${parte.rotulo} –`;
    if (parte.tipo === 'alinea') return `${parte.rotulo})`;
    return parte.rotulo;
  }

  function montarParte(parte, comRotulo) {
    const invalida = parte.decisao?.situacao === 'inconstitucional';
    const texto = parte.vetado ? '(Vetado)' : parte.texto;
    return el(
      'div',
      { class: `lei-parte ${parte.tipo}` },
      el(
        'p',
        { class: parte.vetado ? 'lei-vetado' : null },
        comRotulo && parte.rotulo ? el('strong', { text: rotuloDe(parte) }) : null,
        comRotulo && parte.rotulo ? ' ' : null,
        invalida ? el('s', { text: texto }) : texto,
        parte.alteracao ? el('small', { text: ` (${parte.alteracao})` }) : null,
      ),
      parte.decisao ? montarDecisao(parte.decisao) : null,
      parte.redacao_anterior
        ? el(
            'details',
            { class: 'lei-anterior' },
            el('summary', { text: 'Redação anterior' }),
            el('p', { text: parte.redacao_anterior }),
          )
        : null,
    );
  }

  function conteudoDoArtigo(lei, artigo) {
    return [
      ...artigo.partes.map((parte, i) => montarParte(parte, i > 0)),
      artigo.observacao
        ? el('p', { class: 'lei-nota' }, el('strong', { text: 'Atenção:' }), ` ${artigo.observacao}`)
        : null,
      el(
        'p',
        { class: 'lei-fonte' },
        'Fonte: ',
        linkExterno(lei.fonte, 'Planalto'),
        `. Texto conferido em ${dataBr(artigo.conferido_em)}.`,
      ),
    ].filter(Boolean);
  }

  function selosDo(artigo) {
    const selos = [];
    if (artigo.partes.every((p) => p.vetado)) selos.push(['Vetado', '']);
    if (artigo.partes.some((p) => p.decisao?.situacao === 'inconstitucional')) {
      selos.push([artigo.partes.length > 1 ? 'Parte inconstitucional' : 'Inconstitucional', ' alerta']);
    }
    return selos.map(([texto, classe]) => el('span', { class: `badge-cat${classe}`, text: texto }));
  }

  function artigoRecolhido(lei, artigo) {
    const caput = artigo.partes[0];
    const outra = artigo.partes.find((p) => p.texto);
    return el(
      'details',
      { class: 'lei-artigo' },
      el(
        'summary',
        {},
        el('span', { class: 'lei-artigo-topo' }, el('strong', { text: artigo.rotulo }), ...selosDo(artigo)),
        el('span', { class: 'lei-previa', text: caput.texto || outra?.texto || '(Vetado)' }),
      ),
      ...conteudoDoArtigo(lei, artigo),
    );
  }

  function leiInteira(lei, ligados) {
    const nos = [];
    let secaoAtual = [];
    lei.artigos.forEach((artigo) => {
      artigo.secao.forEach((nome, i) => {
        const mesma = artigo.secao.slice(0, i + 1).every((s, j) => s === secaoAtual[j]);
        if (!mesma) nos.push(el(i ? 'h5' : 'h4', { class: 'lei-secao', text: nome }));
      });
      secaoAtual = artigo.secao;
      nos.push(
        el(
          'section',
          { class: 'lei-artigo aberto', 'aria-label': `${artigo.rotulo} da ${lei.titulo}` },
          el(
            'p',
            { class: 'lei-artigo-topo' },
            el('strong', { text: artigo.rotulo }),
            ...selosDo(artigo),
            ligados.has(artigo.numero)
              ? el('span', { class: 'badge-cat', text: 'Ligado a este dispositivo' })
              : null,
          ),
          ...conteudoDoArtigo(lei, artigo),
        ),
      );
    });
    return nos;
  }

  function montarLei(corpo, lei, resumo) {
    const ligados = new Set(resumo.artigos);
    const lista = el('div', { class: 'lei-lista' });
    const topo = el('button', { type: 'button', class: 'btn-acao-discreta' });
    const fim = el('button', { type: 'button', class: 'btn-acao-discreta', text: 'Ver só os artigos ligados' });
    const mostrar = (inteira) => {
      lista.replaceChildren(
        ...(inteira
          ? leiInteira(lei, ligados)
          : lei.artigos.filter((a) => ligados.has(a.numero)).map((a) => artigoRecolhido(lei, a))),
      );
      topo.textContent = inteira
        ? 'Ver só os artigos ligados'
        : `Ler a lei inteira (${plural(lei.artigos.length, 'artigo', 'artigos')})`;
      topo.dataset.inteira = inteira ? '1' : '';
      fim.hidden = !inteira;
    };
    topo.addEventListener('click', () => mostrar(!topo.dataset.inteira));
    fim.addEventListener('click', () => {
      mostrar(false);
      topo.focus({ preventScroll: true });
      topo.scrollIntoView({ block: 'center' });
    });
    mostrar(false);
    corpo.replaceChildren(
      el('p', { class: 'lei-ementa', text: lei.ementa }),
      el(
        'p',
        { class: 'lei-fonte' },
        `${lei.publicacao}. ${lei.vigencia} Texto do `,
        linkExterno(lei.fonte, 'Planalto'),
        ', comparado com a ',
        linkExterno(lei.segunda_fonte, 'base do Congresso Nacional'),
        '.',
      ),
      ...(lei.decisao ? [montarDecisao(lei.decisao)] : []),
      topo,
      lista,
      fim,
    );
  }

  function cartao(resumo) {
    const corpo = el('div', { class: 'lei-corpo' });
    const carregar = async () => {
      if (!cartaoLei.open || corpo.dataset.pronto) return;
      corpo.dataset.pronto = '1';
      corpo.replaceChildren(el('p', { class: 'mesa-vazio', role: 'status', text: 'Carregando a lei…' }));
      try {
        montarLei(corpo, await buscarLei(resumo.id), resumo);
      } catch {
        delete corpo.dataset.pronto;
        corpo.replaceChildren(
          el('p', { role: 'status', text: 'Não foi possível carregar a lei.' }),
          el('button', { type: 'button', class: 'btn-acao-discreta', text: 'Tentar de novo', onclick: carregar }),
        );
      }
    };
    const cartaoLei = el(
      'details',
      { class: 'lei-cartao', 'data-lei': resumo.id, ontoggle: carregar },
      el(
        'summary',
        {},
        el('strong', { text: resumo.nome }),
        el('span', {
          class: 'lei-meta',
          text: `${resumo.titulo} · ${plural(resumo.artigos.length, 'artigo ligado', 'artigos ligados')} a: ${resumo.ligada_a.join('; ')}`,
        }),
      ),
      corpo,
    );
    return cartaoLei;
  }

  function criarGrupo(leis) {
    if (!leis?.length) return null;
    return el(
      'div',
      { class: 'remissoes-grupo' },
      el('h3', { class: 'mesa-rotulo', text: 'Leis que regulamentam a Constituição neste ponto' }),
      el('div', { class: 'leis-cartoes' }, ...leis.map(cartao)),
    );
  }

  window.CFLeis = { criarGrupo };
})();
