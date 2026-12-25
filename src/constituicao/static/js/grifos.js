(() => {
  'use strict';

  const LIMITE_PALAVRAS = 200;
  const JANELA_FALLBACK = 300;
  const COR_PADRAO = 'palha';

  const CORES = [
    { id: 'palha', rotulo: 'Ocre palha' },
    { id: 'salvia', rotulo: 'Sálvia' },
    { id: 'nevoa', rotulo: 'Azul névoa' },
    { id: 'terracota', rotulo: 'Terracota claro' },
    { id: 'lavanda', rotulo: 'Lavanda suave' },
  ];

  const segmentador =
    typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function'
      ? new Intl.Segmenter('pt-BR', { granularity: 'word' })
      : null;

  function contarPalavras(texto) {
    const limpo = (texto || '').trim();
    if (!limpo) return 0;
    if (segmentador) {
      let n = 0;
      for (const seg of segmentador.segment(limpo)) {
        if (seg.isWordLike) n += 1;
      }
      return n;
    }
    return limpo.split(/\s+/).filter(Boolean).length;
  }

  function el(tag, attrs = {}, ...filhos) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else node.setAttribute(k, v === true ? '' : String(v));
    }
    for (const f of filhos) {
      if (f !== null && f !== undefined && f !== false) node.append(f);
    }
    return node;
  }

  function offsetNoContainer(container, node, offset) {
    const r = document.createRange();
    r.setStart(container, 0);
    r.setEnd(node, offset);
    return r.toString().length;
  }

  function limparMarks(container) {
    const marks = container.querySelectorAll('mark.cf-grifo');
    marks.forEach((mark) => {
      const pai = mark.parentNode;
      if (!pai) return;
      while (mark.firstChild) {
        pai.insertBefore(mark.firstChild, mark);
      }
      pai.removeChild(mark);
    });
    container.normalize();
  }

  function resolverIntervalo(textoPlano, inicio, fim, trecho) {
    if (trecho && textoPlano.slice(inicio, fim) === trecho) {
      return { inicio, fim };
    }
    if (trecho) {
      const janelaInicio = Math.max(0, inicio - JANELA_FALLBACK);
      let idx = textoPlano.indexOf(trecho, janelaInicio);
      if (idx === -1) idx = textoPlano.indexOf(trecho);
      if (idx !== -1) {
        return { inicio: idx, fim: idx + trecho.length };
      }
    }
    return { inicio, fim };
  }

  function envolverIntervalo(container, inicio, fim, id, cor) {
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
    const alvos = [];
    let pos = 0;
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const tam = (node.textContent || '').length;
      const iniNo = pos;
      const fimNo = pos + tam;
      if (fimNo > inicio && iniNo < fim) {
        alvos.push({
          node,
          corteInicio: Math.max(0, inicio - iniNo),
          corteFim: Math.min(tam, fim - iniNo),
        });
      }
      pos = fimNo;
    }

    for (let i = alvos.length - 1; i >= 0; i -= 1) {
      const { node, corteInicio, corteFim } = alvos[i];
      const txt = node.textContent || '';
      const antes = txt.slice(0, corteInicio);
      const meio = txt.slice(corteInicio, corteFim);
      const depois = txt.slice(corteFim);
      const frag = document.createDocumentFragment();
      if (antes) frag.append(document.createTextNode(antes));
      if (meio.trim() === '') {
        if (meio) frag.append(document.createTextNode(meio));
      } else {
        const mark = document.createElement('mark');
        mark.className = 'cf-grifo';
        mark.dataset.grifoId = String(id);
        mark.dataset.cor = cor || COR_PADRAO;
        mark.textContent = meio;
        frag.append(mark);
      }
      if (depois) frag.append(document.createTextNode(depois));
      if (node.parentNode) {
        node.parentNode.replaceChild(frag, node);
      }
    }
  }

  function aplicarMarcacoesNoContainer(container, marcacoes) {
    limparMarks(container);
    if (!marcacoes || !marcacoes.length) return;
    const textoPlano = container.textContent || '';
    const ordenadas = [...marcacoes].sort((a, b) => b.posicao_inicio - a.posicao_inicio);
    const ocupados = [];

    for (const m of ordenadas) {
      const { inicio, fim } = resolverIntervalo(
        textoPlano,
        m.posicao_inicio,
        m.posicao_fim,
        m.texto_selecionado,
      );
      if (inicio < 0 || fim <= inicio || inicio >= textoPlano.length) continue;
      if (ocupados.some((o) => o.inicio < fim && inicio < o.fim)) continue;
      envolverIntervalo(container, inicio, fim, m.id, m.cor || COR_PADRAO);
      ocupados.push({ inicio, fim });
    }
  }

  function coletarSobrepostos(container, range) {
    const ids = new Set();
    container.querySelectorAll('mark.cf-grifo[data-grifo-id]').forEach((m) => {
      try {
        if (range.intersectsNode(m)) {
          const gid = m.dataset.grifoId || '';
          if (gid && !gid.startsWith('tmp-')) ids.add(gid);
        }
      } catch {
        // Ignora range inválido
      }
    });
    return Array.from(ids);
  }

  function posicionarPopover(popover, rect) {
    const pRect = popover.getBoundingClientRect();
    let left = rect.left + rect.width / 2 - pRect.width / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - pRect.width - 8));
    let top = rect.top - pRect.height - 8;
    if (top < 8) top = rect.bottom + 8;
    popover.style.left = `${Math.round(left)}px`;
    popover.style.top = `${Math.round(top)}px`;
  }

  const estado = {
    arvore: null,
    csrfToken: '',
    coresPermitidas: [COR_PADRAO],
    porSlug: new Map(),
    blocoModoAtivo: null,
    popoverAtivo: null,
    selecaoPendente: null,
    aoAlterarContagem: null,
  };

  function fecharPopover() {
    if (estado.popoverAtivo) {
      estado.popoverAtivo.remove();
      estado.popoverAtivo = null;
    }
    estado.selecaoPendente = null;
  }

  function obterLista(slug) {
    return estado.porSlug.get(slug) || [];
  }

  function definirLista(slug, lista) {
    const ordenada = [...lista].sort((a, b) => a.posicao_inicio - b.posicao_inicio);
    estado.porSlug.set(slug, ordenada);
    if (typeof estado.aoAlterarContagem === 'function') {
      estado.aoAlterarContagem(slug, ordenada.length);
    }
  }

  function reaplicarBloco(bloco) {
    if (!bloco) return;
    const slug = bloco.dataset.dispositivoSlug || '';
    const container = bloco.querySelector('.cf-texto');
    if (!slug || !container) return;
    aplicarMarcacoesNoContainer(container, obterLista(slug));
    if (estado.blocoModoAtivo === bloco) {
      container.querySelectorAll('mark.cf-grifo').forEach((mark) => {
        mark.tabIndex = 0;
        mark.setAttribute('role', 'button');
      });
    }
  }

  // Trechos entre pontuação: alternativa à seleção com o mouse, por toque ou teclado.
  function trechos(bloco) {
    const container = bloco?.querySelector('.cf-texto');
    if (!container) return [];
    const inteiro = container.textContent || '';
    const lead = container.querySelector('.lead');
    const selo = container.querySelector('.cf-ec-badge');
    let inicio = lead ? lead.textContent.length : 0;
    let limite = inteiro.length;
    if (selo) {
      const r = document.createRange();
      r.setStart(container, 0);
      r.setEndBefore(selo);
      limite = r.toString().length;
    }
    const lista = obterLista(bloco.dataset.dispositivoSlug || '');
    const saida = [];
    const incluir = (fim) => {
      const bruto = inteiro.slice(inicio, fim);
      const texto = bruto.trim();
      const ini = inicio + bruto.indexOf(texto);
      if (texto) {
        const ids = lista
          .filter((m) => m.posicao_inicio < ini + texto.length && m.posicao_fim > ini)
          .map((m) => m.id);
        saida.push({
          inicio: ini,
          fim: ini + texto.length,
          texto,
          palavras: contarPalavras(texto),
          grifado: ids.length > 0,
          ids,
        });
      }
      inicio = fim;
    };
    for (const corte of inteiro.slice(0, limite).matchAll(/[;:]|[,.](?=\s)/g)) {
      const fim = corte.index + 1;
      if (fim > inicio && contarPalavras(inteiro.slice(inicio, fim)) >= 3) incluir(fim);
    }
    if (limite > inicio) incluir(limite);
    return saida;
  }

  async function alternarTrecho(bloco, trecho) {
    const slug = bloco.dataset.dispositivoSlug || '';
    if (trecho.grifado) {
      for (const id of trecho.ids) {
        if (!String(id).startsWith('tmp-')) await removerGrifo(bloco, slug, id);
      }
      return;
    }
    if (trecho.palavras > LIMITE_PALAVRAS) {
      mostrarAvisoFlutuante(`O grifo aceita até ${LIMITE_PALAVRAS} palavras.`);
      return;
    }
    await criarGrifo(bloco, { ...trecho, sobrepostos: [] });
  }

  function reaplicarTodos() {
    if (!estado.arvore) return;
    estado.arvore.querySelectorAll('.cf-bloco[data-dispositivo-slug]').forEach((bloco) => {
      const slug = bloco.dataset.dispositivoSlug || '';
      if (estado.porSlug.has(slug)) {
        reaplicarBloco(bloco);
      }
    });
  }

  function mostrarAvisoFlutuante(texto, linkPlanos = false) {
    fecharPopover();
    const box = el(
      'div',
      { class: 'cf-grifo-toast', role: 'status' },
      el('span', { text: texto }),
      linkPlanos ? el('a', { href: '/planos', class: 'btn-acao-discreta', text: 'Ver planos →' }) : null,
    );
    document.body.append(box);
    estado.popoverAtivo = box;
    setTimeout(() => {
      if (estado.popoverAtivo === box) fecharPopover();
    }, 3600);
  }

  async function criarGrifo(bloco, selecao) {
    const slug = bloco.dataset.dispositivoSlug || '';
    const secaoId = (estado.arvore && estado.arvore.dataset.secaoId) || '';
    const rotulo = bloco.dataset.rotuloCompleto || '';
    if (!slug) return;

    const listaAnterior = [...obterLista(slug)];
    const tempId = `tmp-${Date.now()}`;
    const otimista = {
      id: tempId,
      dispositivo_slug: slug,
      secao_id: secaoId,
      rotulo_completo: rotulo,
      posicao_inicio: selecao.inicio,
      posicao_fim: selecao.fim,
      texto_selecionado: selecao.texto,
      cor: COR_PADRAO,
    };

    const filtrada = listaAnterior.filter((m) => !selecao.sobrepostos.includes(m.id));
    definirLista(slug, [...filtrada, otimista]);
    reaplicarBloco(bloco);

    try {
      const resp = await fetch('/api/conta/marcacoes', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': estado.csrfToken,
        },
        body: JSON.stringify({
          dispositivo_slug: slug,
          posicao_inicio: selecao.inicio,
          posicao_fim: selecao.fim,
          texto_selecionado: selecao.texto,
          cor: COR_PADRAO,
          substituir_ids: selecao.sobrepostos,
        }),
      });
      const dados = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        definirLista(slug, listaAnterior);
        reaplicarBloco(bloco);
        mostrarAvisoFlutuante(
          dados.erro || 'Não foi possível salvar o grifo.',
          Boolean(dados.requer_pro),
        );
        return;
      }
      const real = dados.marcacao;
      if (real) {
        const atual = obterLista(slug).map((m) => (m.id === tempId ? real : m));
        definirLista(slug, atual);
        reaplicarBloco(bloco);
      }
    } catch {
      definirLista(slug, listaAnterior);
      reaplicarBloco(bloco);
      mostrarAvisoFlutuante('Falha de conexão ao salvar o grifo.');
    }
  }

  async function trocarCorGrifo(bloco, slug, marcacaoId, novaCor) {
    const listaAnterior = [...obterLista(slug)];
    definirLista(
      slug,
      listaAnterior.map((m) => (m.id === marcacaoId ? { ...m, cor: novaCor } : m)),
    );
    reaplicarBloco(bloco);
    fecharPopover();

    try {
      const resp = await fetch(`/api/conta/marcacoes/${encodeURIComponent(marcacaoId)}`, {
        method: 'PATCH',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': estado.csrfToken,
        },
        body: JSON.stringify({ cor: novaCor }),
      });
      const dados = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        definirLista(slug, listaAnterior);
        reaplicarBloco(bloco);
        mostrarAvisoFlutuante(
          dados.erro || 'Não foi possível alterar a cor do grifo.',
          Boolean(dados.requer_pro),
        );
      }
    } catch {
      definirLista(slug, listaAnterior);
      reaplicarBloco(bloco);
      mostrarAvisoFlutuante('Falha de conexão ao alterar a cor do grifo.');
    }
  }

  async function removerGrifo(bloco, slug, marcacaoId) {
    const listaAnterior = [...obterLista(slug)];
    definirLista(
      slug,
      listaAnterior.filter((m) => m.id !== marcacaoId),
    );
    reaplicarBloco(bloco);
    fecharPopover();

    try {
      const resp = await fetch(`/api/conta/marcacoes/${encodeURIComponent(marcacaoId)}`, {
        method: 'DELETE',
        credentials: 'same-origin',
        headers: { 'X-CSRF-Token': estado.csrfToken },
      });
      if (!resp.ok) {
        definirLista(slug, listaAnterior);
        reaplicarBloco(bloco);
        mostrarAvisoFlutuante('Não foi possível remover o grifo.');
      }
    } catch {
      definirLista(slug, listaAnterior);
      reaplicarBloco(bloco);
      mostrarAvisoFlutuante('Falha de conexão ao remover o grifo.');
    }
  }

  function abrirPopoverConfirmar(bloco, selecao, rect) {
    fecharPopover();
    estado.selecaoPendente = selecao;
    const acimaLimite = selecao.palavras > LIMITE_PALAVRAS;

    const btnConfirmar = el('button', {
      type: 'button',
      class: 'btn-acao-discreta btn-principal',
      disabled: acimaLimite,
      text: acimaLimite
        ? `Limite: ${LIMITE_PALAVRAS} palavras`
        : 'Grifar ✓',
    });
    const btnCancelar = el('button', {
      type: 'button',
      class: 'btn-acao-discreta',
      'aria-label': 'Descartar seleção',
      text: '×',
    });

    btnConfirmar.addEventListener('click', (ev) => {
      ev.stopPropagation();
      const pendente = estado.selecaoPendente;
      fecharPopover();
      const sel = window.getSelection();
      if (sel) sel.removeAllRanges();
      if (pendente) criarGrifo(bloco, pendente);
    });
    btnCancelar.addEventListener('click', (ev) => {
      ev.stopPropagation();
      fecharPopover();
      const sel = window.getSelection();
      if (sel) sel.removeAllRanges();
    });

    const pop = el(
      'div',
      {
        class: 'cf-grifo-popover',
        role: 'dialog',
        'aria-label': 'Confirmar grifo',
      },
      btnConfirmar,
      btnCancelar,
    );
    pop.addEventListener('mousedown', (ev) => ev.preventDefault());
    document.body.append(pop);
    posicionarPopover(pop, rect);
    estado.popoverAtivo = pop;
  }

  function abrirPopoverAcoes(bloco, markEl) {
    const slug = bloco.dataset.dispositivoSlug || '';
    const gid = markEl.dataset.grifoId || '';
    const corAtual = markEl.dataset.cor || COR_PADRAO;
    if (!slug || !gid || gid.startsWith('tmp-')) return;

    fecharPopover();
    const grupoCores = el('div', {
      class: 'cf-grifo-cores',
      role: 'group',
      'aria-label': 'Cor do grifo',
    });

    CORES.forEach((c) => {
      const permitida = estado.coresPermitidas.includes(c.id);
      const ativa = corAtual === c.id;
      const btn = el('button', {
        type: 'button',
        class: `cf-grifo-cor-btn${ativa ? ' ativa' : ''}${permitida ? '' : ' bloqueada'}`,
        'aria-label': permitida ? `Cor ${c.rotulo}` : `Cor ${c.rotulo} (Plano Pro)`,
        'aria-pressed': String(ativa),
        'data-cor': c.id,
        title: permitida ? c.rotulo : `${c.rotulo} · disponível no Plano Pro`,
      });
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        if (!permitida) {
          mostrarAvisoFlutuante(
            `A cor "${c.rotulo}" faz parte das 5 cores editoriais do Plano Pro.`,
            true,
          );
          return;
        }
        trocarCorGrifo(bloco, slug, gid, c.id);
      });
      grupoCores.append(btn);
    });

    const btnRemover = el('button', {
      type: 'button',
      class: 'btn-acao-discreta cf-grifo-remover',
      text: 'Remover',
    });
    btnRemover.addEventListener('click', (ev) => {
      ev.stopPropagation();
      removerGrifo(bloco, slug, gid);
    });

    const pop = el(
      'div',
      {
        class: 'cf-grifo-popover',
        role: 'dialog',
        'data-grifo': gid,
        'aria-label': 'Ações do grifo',
      },
      grupoCores,
      btnRemover,
    );
    document.body.append(pop);
    posicionarPopover(pop, markEl.getBoundingClientRect());
    estado.popoverAtivo = pop;
  }

  function capturarSelecaoNoBlocoAtivo() {
    const bloco = estado.blocoModoAtivo;
    if (!bloco) return;
    const container = bloco.querySelector('.cf-texto');
    if (!container) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || sel.rangeCount === 0) return;
    const range = sel.getRangeAt(0);
    if (!container.contains(range.commonAncestorContainer)) return;

    const texto = range.toString().trim();
    if (!texto) return;
    const inicio = offsetNoContainer(container, range.startContainer, range.startOffset);
    const fim = offsetNoContainer(container, range.endContainer, range.endOffset);
    if (fim <= inicio) return;

    const palavras = contarPalavras(texto);
    const sobrepostos = coletarSobrepostos(container, range);
    const rect = range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) return;
    abrirPopoverConfirmar(bloco, { inicio, fim, texto, palavras, sobrepostos }, rect);
  }

  function desativarModo() {
    fecharPopover();
    const bloco = estado.blocoModoAtivo;
    if (!bloco) return;
    bloco.classList.remove('modo-grifar-ativo');
    estado.blocoModoAtivo = null;
    reaplicarBloco(bloco);
    avisarModo(bloco);
  }

  function avisarModo(bloco) {
    document.dispatchEvent(new CustomEvent('cf:grifo-modo', { detail: { bloco } }));
  }

  function ativarModo(bloco) {
    if (!bloco) return false;
    if (estado.blocoModoAtivo === bloco) {
      desativarModo();
      return false;
    }
    desativarModo();
    estado.blocoModoAtivo = bloco;
    bloco.classList.add('modo-grifar-ativo');
    reaplicarBloco(bloco);
    avisarModo(bloco);
    return true;
  }

  function inicializar({ arvore, marcacoes, coresPermitidas, csrfToken, aoAlterarContagem }) {
    estado.arvore = arvore;
    estado.csrfToken = csrfToken || '';
    estado.coresPermitidas =
      Array.isArray(coresPermitidas) && coresPermitidas.length ? coresPermitidas : [COR_PADRAO];
    estado.aoAlterarContagem = aoAlterarContagem || null;
    estado.porSlug.clear();

    (marcacoes || []).forEach((m) => {
      const slug = m.dispositivo_slug;
      if (!slug) return;
      const arr = estado.porSlug.get(slug) || [];
      arr.push(m);
      estado.porSlug.set(slug, arr);
    });

    reaplicarTodos();

    if (arvore && !arvore.dataset.grifosVinculados) {
      arvore.dataset.grifosVinculados = '1';

      arvore.addEventListener('mouseup', () => {
        if (estado.blocoModoAtivo) {
          setTimeout(capturarSelecaoNoBlocoAtivo, 10);
        }
      });

      // No toque, a seleção termina sem mouseup: espera a pessoa parar de ajustar as alças.
      let ultimoPonteiro = 'mouse';
      let espera = null;
      document.addEventListener('pointerdown', (ev) => { ultimoPonteiro = ev.pointerType; }, true);
      document.addEventListener('selectionchange', () => {
        clearTimeout(espera);
        if (!estado.blocoModoAtivo || ultimoPonteiro === 'mouse') return;
        espera = setTimeout(capturarSelecaoNoBlocoAtivo, 450);
      });

      arvore.addEventListener('keydown', (ev) => {
        if (ev.key !== 'Enter' && ev.key !== ' ') return;
        const mark = ev.target.closest('mark.cf-grifo[role="button"]');
        if (!mark) return;
        ev.preventDefault();
        abrirPopoverAcoes(mark.closest('.cf-bloco'), mark);
        estado.popoverAtivo?.querySelector('button')?.focus();
      });

      arvore.addEventListener('click', (ev) => {
        const mark = ev.target.closest('mark.cf-grifo[data-grifo-id]');
        if (!mark) return;
        const bloco = mark.closest('.cf-bloco[data-dispositivo-slug]');
        if (!bloco) return;
        ev.stopPropagation();
        abrirPopoverAcoes(bloco, mark);
      });

      document.addEventListener('click', (ev) => {
        if (!estado.popoverAtivo) return;
        if (ev.target.closest('.cf-grifo-popover, mark.cf-grifo')) return;
        fecharPopover();
      });

      document.addEventListener('keydown', (ev) => {
        if (ev.key === 'Escape') {
          if (estado.popoverAtivo) {
            const comFoco = estado.popoverAtivo.contains(document.activeElement);
            const id = estado.popoverAtivo.dataset.grifo;
            fecharPopover();
            if (comFoco) arvore.querySelector(`mark[data-grifo-id="${CSS.escape(id || '')}"]`)?.focus();
          } else if (estado.blocoModoAtivo) {
            desativarModo();
          }
        }
      });
    }
  }

  window.CFGrifos = {
    CORES,
    inicializar,
    ativarModo,
    desativarModo,
    estaAtivoNoBloco: (bloco) => estado.blocoModoAtivo === bloco,
    contarNoSlug: (slug) => obterLista(slug).length,
    reaplicarBloco,
    reaplicarTodos,
    trechos,
    alternarTrecho,
  };
})();
