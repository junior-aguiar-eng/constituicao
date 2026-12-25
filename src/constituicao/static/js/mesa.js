// Mesa de estudo: a casca única das ferramentas de cada dispositivo (ações rápidas e abas).
// O conteúdo das abas vem dos outros módulos, avisados pelos eventos cf:mesa-*.
(() => {
  'use strict';

  const arvore = document.getElementById('cf-arvore');
  if (!arvore) return;

  const CONTAS_ATIVAS = arvore.dataset.contas === '1';
  const ABAS = [
    { id: 'julgados', rotulo: 'Julgados', icone: 'balanca' },
    { id: 'treinar', rotulo: 'Treinar', icone: 'alvo', conta: true },
    { id: 'notas', rotulo: 'Notas', icone: 'nota', conta: true },
    { id: 'relacoes', rotulo: 'Relações', icone: 'rede' },
  ].filter((aba) => CONTAS_ATIVAS || !aba.conta);
  const ACOES = [
    { id: 'estudado', rotulo: 'Estudado', icone: 'visto', conta: true },
    { id: 'salvar', rotulo: 'Salvar', icone: 'marcador', conta: true },
    { id: 'grifar', rotulo: 'Grifar', icone: 'grifo', conta: true },
    { id: 'copiar', rotulo: 'Copiar', icone: 'copiar' },
  ].filter((acao) => CONTAS_ATIVAS || !acao.conta);

  function el(tag, attrs = {}, ...filhos) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? '' : String(v));
    }
    node.append(...filhos.filter((f) => f !== null && f !== undefined && f !== false));
    return node;
  }

  function icone(nome) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'icone');
    svg.setAttribute('aria-hidden', 'true');
    const uso = document.createElementNS(ns, 'use');
    uso.setAttribute('href', `#i-${nome}`);
    svg.append(uso);
    return svg;
  }

  const mesaDe = (bloco) => bloco?.querySelector('.mesa') || null;
  const painelDe = (bloco, aba) => bloco?.querySelector(`#mesa-painel-${aba}`) || null;
  const blocoAberto = () => arvore.querySelector('.cf-bloco.aberto');

  function emitir(nome, detail) {
    document.dispatchEvent(new CustomEvent(nome, { detail }));
  }

  function temPartes(bloco) {
    return (
      bloco.dataset.dispositivoTipo === 'artigo' &&
      Boolean(arvore.querySelector(`[data-dispositivo-pai="${CSS.escape(bloco.id)}"]`))
    );
  }

  function montar(bloco, { painelJulgados, abaInicial, aoRecolher, aoMudarEscopo }) {
    const rotulo = bloco.dataset.rotuloCompleto || '';
    const total = Number(bloco.dataset.totalJulgados || '0');

    const acoes = el('div', { class: 'mesa-acoes', role: 'group', 'aria-label': 'Ações rápidas' });
    for (const acao of ACOES) {
      acoes.append(
        el(
          'button',
          {
            type: 'button',
            class: 'mesa-acao',
            'data-mesa-acao': acao.id,
            'aria-pressed': acao.id === 'copiar' ? null : 'false',
            'aria-expanded': acao.id === 'salvar' ? 'false' : null,
          },
          icone(acao.icone),
          el('span', { text: acao.rotulo }),
        ),
      );
    }

    const cabeca = el(
      'div',
      { class: 'mesa-cabeca' },
      acoes,
      el('p', { class: 'mesa-dica', role: 'status' }),
      el('div', { class: 'mesa-gaveta' }),
    );
    if (temPartes(bloco)) {
      const botoes = [
        ['dispositivo', 'Só o caput'],
        ['artigo', 'Estudar artigo completo'],
      ].map(([id, texto]) =>
        el('button', {
          type: 'button',
          class: 'mesa-escopo-opcao',
          'data-escopo': id,
          'aria-pressed': String(id === 'dispositivo'),
          text: texto,
          onclick: () => mudarEscopo(bloco, id, aoMudarEscopo),
        }),
      );
      cabeca.append(
        el('div', { class: 'mesa-escopo', role: 'group', 'aria-label': 'O que estudar' }, ...botoes),
      );
    }

    const lista = el('div', {
      class: 'mesa-abas-lista',
      role: 'tablist',
      'aria-label': `Ferramentas de ${rotulo}`,
    });
    for (const aba of ABAS) {
      const contagem = el('small', { class: 'mesa-aba-contagem' });
      if (aba.id === 'julgados' && total) contagem.textContent = String(total);
      lista.append(
        el(
          'button',
          {
            type: 'button',
            role: 'tab',
            class: 'mesa-aba',
            id: `mesa-aba-${aba.id}`,
            'data-aba': aba.id,
            'aria-selected': String(aba.id === abaInicial),
            tabindex: aba.id === abaInicial ? '0' : '-1',
          },
          icone(aba.icone),
          el('span', { class: 'mesa-aba-nome' }, aba.rotulo, ' ', contagem),
        ),
      );
    }
    lista.addEventListener('click', (ev) => {
      const aba = ev.target.closest('[role="tab"]');
      if (aba) ativarAba(bloco, aba.dataset.aba);
    });
    lista.addEventListener('keydown', (ev) => {
      const atual = ABAS.findIndex((a) => a.id === ev.target.closest('[role="tab"]')?.dataset.aba);
      const destino = {
        ArrowRight: (atual + 1) % ABAS.length,
        ArrowLeft: (atual - 1 + ABAS.length) % ABAS.length,
        Home: 0,
        End: ABAS.length - 1,
      }[ev.key];
      if (atual < 0 || destino === undefined) return;
      ev.preventDefault();
      ativarAba(bloco, ABAS[destino].id, { foco: true });
    });

    const recolher = (extra) =>
      el('button', { type: 'button', class: `btn-recolher ${extra}`, onclick: aoRecolher });
    const recolherTopo = recolher('mesa-recolher');
    recolherTopo.setAttribute('aria-label', `Recolher ${rotulo}`);
    recolherTopo.setAttribute('title', 'Recolher');
    recolherTopo.append(icone('recolher'));
    const recolherFim = recolher('mesa-recolher-fim');
    recolherFim.append(icone('recolher'), 'Recolher');

    const paineis = ABAS.map((aba) => {
      const painel = el('div', {
        class: 'mesa-painel',
        role: 'tabpanel',
        id: `mesa-painel-${aba.id}`,
        'aria-labelledby': `mesa-aba-${aba.id}`,
        tabindex: '-1',
        hidden: aba.id !== abaInicial,
      });
      if (aba.id === 'julgados') painel.append(...painelJulgados);
      return painel;
    });

    const mesa = el(
      'div',
      { class: 'inline-tl mesa', role: 'region', 'aria-label': `Mesa de estudo: ${rotulo}` },
      cabeca,
      el('div', { class: 'mesa-abas' }, lista, recolherTopo),
      ...paineis,
      el('div', { class: 'mesa-rodape' }, recolherFim),
    );
    mesa.dataset.aba = abaInicial;
    mesa.dataset.escopo = 'dispositivo';
    return mesa;
  }

  function mudarEscopo(bloco, escopo, aoMudar) {
    const mesa = mesaDe(bloco);
    if (!mesa || mesa.dataset.escopo === escopo) return;
    mesa.dataset.escopo = escopo;
    mesa.querySelectorAll('[data-escopo]').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.escopo === escopo));
    });
    aoMudar(escopo);
    emitir('cf:mesa-escopo', { bloco, escopo });
    emitir('cf:mesa-aba', { bloco, aba: mesa.dataset.aba });
  }

  function ativarAba(bloco, id, { foco = false } = {}) {
    const mesa = mesaDe(bloco);
    if (!mesa || !ABAS.some((a) => a.id === id)) return;
    const mudou = mesa.dataset.aba !== id;
    mesa.dataset.aba = id;
    for (const aba of ABAS) {
      const botao = mesa.querySelector(`#mesa-aba-${aba.id}`);
      const ativa = aba.id === id;
      botao.setAttribute('aria-selected', String(ativa));
      botao.tabIndex = ativa ? 0 : -1;
      painelDe(bloco, aba.id).hidden = !ativa;
      if (ativa && foco) botao.focus({ preventScroll: true });
    }
    if (mudou) {
      // Trocar de aba com a página rolada não pode deixar a pessoa no meio de outro texto.
      const abas = mesa.querySelector('.mesa-abas');
      const cabecaVisivel = mesa.querySelector('.mesa-cabeca').getBoundingClientRect().bottom;
      if (cabecaVisivel < abas.getBoundingClientRect().top - 1) {
        painelDe(bloco, id).scrollIntoView({ behavior: 'instant', block: 'start' });
      }
      emitir('cf:mesa-aba', { bloco, aba: id });
    }
  }

  // A linha da dica tem altura reservada: o aviso aparece sem empurrar as ações.
  function avisar(bloco, texto, link = null) {
    const dica = mesaDe(bloco)?.querySelector('.mesa-dica');
    if (!dica) return;
    dica.replaceChildren(texto || '');
    if (link) dica.append(' ', el('a', { href: link.href, text: link.texto }));
  }

  function ligarAcao(bloco, acao, ligada) {
    mesaDe(bloco)
      ?.querySelector(`[data-mesa-acao="${acao}"]`)
      ?.setAttribute('aria-pressed', String(Boolean(ligada)));
  }

  function contagem(bloco, aba, total) {
    const alvo = mesaDe(bloco)?.querySelector(`#mesa-aba-${aba} .mesa-aba-contagem`);
    if (alvo) alvo.textContent = total ? String(total) : '';
  }

  // No artigo completo cada julgado pertence a um dispositivo diferente do caput.
  function origemDoCartao(no) {
    const card = no.closest('.tl-card');
    const bloco = no.closest('.cf-bloco');
    return {
      id: card?.dataset.origemId || bloco?.dataset.dispositivoId || '',
      slug: card?.dataset.origemSlug || bloco?.dataset.dispositivoSlug || '',
      rotulo: card?.dataset.origemRotulo || bloco?.dataset.rotuloCompleto || '',
    };
  }

  function textoDaNorma(bloco) {
    const p = bloco.querySelector('.cf-texto').cloneNode(true);
    p.querySelectorAll('.cf-ec-badge, .treino-marca').forEach((n) => n.remove());
    return p.textContent.replace(/\s+/g, ' ').trim();
  }

  arvore.addEventListener('click', async (ev) => {
    const botao = ev.target.closest('[data-mesa-acao="copiar"]');
    if (!botao) return;
    const bloco = botao.closest('.cf-bloco');
    const rotulo = bloco.dataset.rotuloCompleto;
    try {
      await navigator.clipboard.writeText(`${rotulo} (CF/88) — ${textoDaNorma(bloco)}`);
      avisar(bloco, 'Texto copiado com a referência.');
    } catch {
      avisar(bloco, 'O navegador não permitiu copiar.');
    }
  });

  window.CFMesa = {
    CONTAS_ATIVAS,
    el,
    icone,
    montar,
    mesaDe,
    painelDe,
    blocoAberto,
    ativarAba,
    avisar,
    ligarAcao,
    contagem,
    origemDoCartao,
    emitir,
  };
})();
