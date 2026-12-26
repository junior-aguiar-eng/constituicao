(() => {
  'use strict';

  const LOTE_INICIAL = 6;
  const LOTE_INCREMENTO = 10;
  const STORAGE_SUMARIO = 'cf_sumario_aberto';
  const STORAGE_ULTIMO_TITULO = 'cf_ultimo_titulo';

  const Mesa = window.CFMesa;

  const elEstado = document.getElementById('estado-inicial');
  const INICIAL = elEstado ? JSON.parse(elEstado.textContent || '{}') : {};

  const elWorkspace = document.querySelector('.workspace');
  const topo = document.querySelector('.topo');
  if (topo && elWorkspace) {
    const ajustarTopo = () => {
      elWorkspace.style.setProperty('--topo-h', Math.ceil(topo.getBoundingClientRect().height) + 'px');
    };
    ajustarTopo();
    new ResizeObserver(ajustarTopo).observe(topo);
  }
  const elArvore = document.getElementById('cf-arvore');
  const elSumario = document.getElementById('sumario-cf');
  const elBackdrop = document.getElementById('backdrop');
  const elSeletorTitulo = document.getElementById('seletor-titulo');
  const elBuscaGlobal = document.getElementById('busca-global');
  const elBuscaPainel = document.getElementById('busca-painel');
  const elLimparBusca = document.getElementById('btn-limpar-busca');
  const elAtalhoBusca = document.getElementById('atalho-busca');
  const btnToggleSumario = document.getElementById('btn-toggle-sumario');
  const btnLeituraFocada = document.getElementById('btn-leitura-focada');
  const btnTocMobile = document.getElementById('btn-toc-mobile');
  const btnBuscaMobile = document.getElementById('btn-busca-mobile');
  const btnRetrairToc = document.getElementById('btn-retrair-toc');
  const btnFecharToc = document.getElementById('btn-fechar-toc');
  const toggleSoJulgados = document.getElementById('toggle-so-julgados');

  const estado = {
    secaoId: INICIAL.secaoId || 'titulo-1',
    secaoRotulo: INICIAL.secaoRotulo || '',
    secaoRotuloCurto: INICIAL.secaoRotuloCurto || '',
    abertoId: null,
    filtroCategoria: 'todas',
    focoProva: false,
    buscaLocal: '',
    ordem: 'desc',
    destaqueJulgado: INICIAL.destaqueJulgado || null,
    escopo: 'dispositivo',
    julgadosCarregados: [],
    marcosEmendaAtuais: [],
    categoriasAtuais: [],
    totalDispositivo: 0,
    totalFiltrado: 0,
    restantes: 0,
    carregando: false,
    sumarioAberto: lerPreferenciaSumario(),
    soComJulgados: false,
    reqSeq: 0,
    buscaSeq: 0,
    timerBuscaGlobal: null,
    timerBuscaLocal: null,
  };

  function lerPreferenciaSumario() {
    try {
      const salvo = window.localStorage.getItem(STORAGE_SUMARIO);
      return salvo === null ? true : salvo !== 'false';
    } catch {
      return true;
    }
  }

  function salvarPreferenciaSumario(aberto) {
    try {
      window.localStorage.setItem(STORAGE_SUMARIO, String(aberto));
    } catch {
      // Ignora ambientes sem storage persistente
    }
  }

  function normalizar(str) {
    return (str || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function criar(tag, attrs = {}, ...filhos) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const f of filhos) {
      if (f !== null && f !== undefined && f !== false) el.append(f);
    }
    return el;
  }

  const menosMovimento = window.matchMedia('(prefers-reduced-motion: reduce)');
  function rolarAte(alvo, block) {
    alvo?.scrollIntoView({ behavior: menosMovimento.matches ? 'instant' : 'smooth', block });
  }

  function atualizarLayoutSumario() {
    if (!elWorkspace) return;
    elWorkspace.classList.toggle('sem-sumario', !estado.sumarioAberto);
    if (btnToggleSumario) btnToggleSumario.setAttribute('aria-pressed', String(estado.sumarioAberto));
    if (btnLeituraFocada) btnLeituraFocada.setAttribute('aria-pressed', String(!estado.sumarioAberto));
    salvarPreferenciaSumario(estado.sumarioAberto);
  }

  function fecharDrawerMobile() {
    if (!elSumario) return;
    elSumario.classList.remove('aberto');
    if (elBackdrop) elBackdrop.classList.remove('visivel');
    if (btnTocMobile?.getAttribute('aria-expanded') !== 'true') return;
    btnTocMobile.setAttribute('aria-expanded', 'false');
    if (elSumario.contains(document.activeElement)) btnTocMobile.focus({ preventScroll: true });
  }

  function mostrarBuscaMobile(aberta) {
    topo.classList.toggle('busca-aberta', aberta);
    btnBuscaMobile?.setAttribute('aria-expanded', String(aberta));
    if (aberta) elBuscaGlobal.focus();
  }

  function marcarArtigoAtivoNoSumario(dispositivoId) {
    const links = document.querySelectorAll('[data-toc-artigo]');
    links.forEach(a => a.classList.remove('ativo'));
    if (!dispositivoId) return;

    let cursor = document.getElementById(dispositivoId);
    while (cursor) {
      const tipo = cursor.dataset.dispositivoTipo;
      if (tipo === 'artigo') {
        const alvo = document.querySelector(`[data-toc-artigo="${cursor.id}"]`);
        if (alvo) alvo.classList.add('ativo');
        return;
      }
      const paiId = cursor.dataset.dispositivoPai;
      cursor = paiId ? document.getElementById(paiId) : null;
    }
  }

  function atualizarBotaoDispositivo(bloco, aberto) {
    const btn = bloco.querySelector('[data-acao="alternar-timeline"]');
    if (!btn) return;
    const rotulo = bloco.dataset.rotuloCompleto || '';
    const total = Number(bloco.dataset.totalJulgados || '0');
    btn.setAttribute('aria-expanded', String(aberto));
    btn.setAttribute(
      'aria-label',
      `${aberto ? 'Recolher' : 'Estudar'} ${rotulo}${total ? `: ${total} julgado${total > 1 ? 's' : ''}` : ''}`,
    );
    const seta = btn.querySelector('.seta');
    if (seta) seta.textContent = aberto ? '▴' : '▾';
  }

  function limparBlocoAberto() {
    if (!estado.abertoId) return;
    const anterior = document.getElementById(estado.abertoId);
    if (anterior) {
      Mesa.emitir('cf:mesa-fechada', { bloco: anterior });
      anterior.classList.remove('aberto');
      anterior.querySelector('.inline-tl')?.remove();
      atualizarBotaoDispositivo(anterior, false);
    }
  }

  function atualizarTituloDocumento(rotuloDispositivo = null) {
    if (rotuloDispositivo) {
      const sufixoSecao = estado.secaoRotuloCurto ? ` · ${estado.secaoRotuloCurto}` : '';
      document.title = `${rotuloDispositivo}${sufixoSecao} · Constituição e o Supremo`;
    } else if (estado.secaoRotulo) {
      document.title = `${estado.secaoRotulo} · Constituição e o Supremo`;
    }
  }

  function recolherTimeline(id, { rolar = true, registrarHistorico = true } = {}) {
    limparBlocoAberto();
    estado.abertoId = null;
    estado.destaqueJulgado = null;
    estado.julgadosCarregados = [];
    marcarArtigoAtivoNoSumario(null);
    atualizarTituloDocumento(null);
    if (registrarHistorico && window.history && window.history.pushState) {
      const destino = `/titulo/${encodeURIComponent(estado.secaoId)}`;
      if (window.location.pathname !== destino) {
        window.history.pushState({ abertoId: null, destaqueJulgado: null }, '', destino);
      }
    }
    if (rolar && id) {
      const bloco = document.getElementById(id);
      bloco?.querySelector('[data-acao="alternar-timeline"]')?.focus({ preventScroll: true });
      rolarAte(bloco, 'nearest');
    }
  }

  function copiarTextoComFeedback(texto, btn, rotuloPadrao) {
    const finalizar = () => {
      btn.textContent = 'Copiado ✓';
      btn.classList.add('copiado');
      window.setTimeout(() => {
        btn.textContent = rotuloPadrao;
        btn.classList.remove('copiado');
      }, 1800);
    };
    const copiarViaTextarea = () => {
      const area = document.createElement('textarea');
      area.value = texto;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.append(area);
      area.select();
      try { document.execCommand('copy'); } catch { /* noop */ }
      area.remove();
      finalizar();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(texto).then(finalizar).catch(copiarViaTextarea);
      return;
    }
    copiarViaTextarea();
  }

  function formatarCitacaoForense(j, rotuloDispositivo, urlPermanente) {
    const partes = ['STF', j.titulo];
    if (j.orgao) partes.push(j.orgao);
    if (j.relator) partes.push(j.relator);
    if (j.julgamento) partes.push(`j. ${j.julgamento}`);
    if (j.publicacao) partes.push(j.publicacao);
    if (j.tema) partes.push(j.tema);
    const ref = `${partes.filter(Boolean).join(', ')} (${rotuloDispositivo} da CF/88).`;
    return `${ref} Disponível em: ${urlPermanente}`;
  }


  const { construirMesa, aplicarDadosTimeline, carregarTimeline } = window.CFTimeline.criar({
    LOTE_INICIAL,
    LOTE_INCREMENTO,
    Mesa,
    elArvore,
    estado,
    criar,
    normalizar,
    rolarAte,
    copiarTextoComFeedback,
    formatarCitacaoForense,
    recolherTimeline,
    abrirDispositivo: (...args) => abrirDispositivo(...args),
  });

  const { executarBuscaGlobal } = window.CFBusca.criar({
    elBuscaGlobal,
    elBuscaPainel,
    elLimparBusca,
    elAtalhoBusca,
    estado,
    criar,
    abrirDispositivo: (...args) => abrirDispositivo(...args),
    mostrarBuscaMobile,
  });

  // Link direto: posiciona sem animação e corrige enquanto fontes e blocos tardios mudam a
  // altura da página. Para no primeiro gesto da pessoa, ou 3 s depois do carregamento.
  function fixarPosicaoInicial(obterAlvo) {
    const gestos = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
    const opcoes = { capture: true, passive: true };
    let ativo = true;
    const aplicar = () => {
      if (!ativo) return;
      const alvo = obterAlvo();
      if (!alvo) return;
      // Ficha de julgado fica no centro; se não couber na tela, começa pelo topo dela.
      const centralizar =
        alvo.classList.contains('tl-card') && alvo.offsetHeight < window.innerHeight * 0.6;
      alvo.scrollIntoView({ behavior: 'instant', block: centralizar ? 'center' : 'start' });
    };
    const observador = new ResizeObserver(aplicar);
    const parar = () => {
      ativo = false;
      observador.disconnect();
      gestos.forEach((g) => window.removeEventListener(g, parar, opcoes));
    };
    const encerrar = () => {
      aplicar();
      window.setTimeout(parar, 3000);
    };

    gestos.forEach((g) => window.addEventListener(g, parar, opcoes));
    aplicar();
    observador.observe(document.body);
    if (topo) observador.observe(topo);
    document.fonts?.ready.then(aplicar);
    if (document.readyState === 'complete') encerrar();
    else window.addEventListener('load', encerrar, { once: true });
  }

  function abrirDispositivo(
    dispositivoId,
    { rolar = false, destaqueJulgado = null, dadosIniciais = null, atualizarUrl = true } = {},
  ) {
    const bloco = document.getElementById(dispositivoId);
    if (!bloco) return;
    if (!bloco.querySelector('[data-acao="alternar-timeline"]')) {
      if (rolar) rolarAte(bloco, 'center');
      return;
    }

    limparBlocoAberto();
    bloco.querySelector('.inline-tl')?.remove();

    estado.abertoId = dispositivoId;
    estado.filtroCategoria = 'inicial';
    estado.focoProva = false;
    estado.buscaLocal = '';
    estado.ordem = 'desc';
    estado.escopo = 'dispositivo';
    estado.destaqueJulgado = destaqueJulgado;
    estado.julgadosCarregados = [];

    bloco.classList.add('aberto');
    atualizarBotaoDispositivo(bloco, true);
    bloco.append(construirMesa(bloco));
    marcarArtigoAtivoNoSumario(dispositivoId);
    atualizarTituloDocumento(bloco.dataset.rotuloCompleto || null);

    const slug = bloco.dataset.dispositivoSlug;
    if (atualizarUrl && slug && window.history && window.history.pushState) {
      const destino = destaqueJulgado
        ? `/cf/${encodeURIComponent(slug)}?julgado=${encodeURIComponent(destaqueJulgado)}`
        : `/cf/${encodeURIComponent(slug)}`;
      const atual = window.location.pathname + window.location.search;
      if (atual !== destino) {
        window.history.pushState({ abertoId: dispositivoId, destaqueJulgado }, '', destino);
      }
    }

    if (dadosIniciais) {
      aplicarDadosTimeline(bloco, dadosIniciais, { anexar: false });
    } else {
      carregarTimeline(dispositivoId, { anexar: false, limit: LOTE_INICIAL });
    }
    Mesa.emitir('cf:mesa-aberta', { bloco });
    Mesa.emitir('cf:mesa-aba', { bloco, aba: Mesa.mesaDe(bloco).dataset.aba });

    if (rolar) rolarAte(bloco, 'start');
  }

  function alternarDispositivo(dispositivoId) {
    if (estado.abertoId === dispositivoId) {
      recolherTimeline(dispositivoId);
      return;
    }
    abrirDispositivo(dispositivoId, { rolar: false });
  }

  function aplicarFiltroSoComJulgados() {
    if (!elArvore) return;
    const blocos = elArvore.querySelectorAll('.cf-bloco');
    for (const bloco of blocos) {
      const tipo = bloco.dataset.dispositivoTipo;
      const total = Number(bloco.dataset.totalJulgados || '0');
      const ocultar =
        estado.soComJulgados &&
        total === 0 &&
        !['capitulo', 'secao', 'subsecao'].includes(tipo);
      bloco.classList.toggle('oculto-filtro', ocultar);
    }
  }


  // Delegação de clique nos botões de linha do tempo
  if (elArvore) {
    elArvore.addEventListener('click', (ev) => {
      const btn = ev.target.closest('[data-acao="alternar-timeline"]');
      if (btn) {
        alternarDispositivo(btn.dataset.id);
        return;
      }
      // Tocar no texto da norma também abre a mesa, mas nunca a fecha.
      const texto = ev.target.closest('.cf-texto');
      const bloco = texto?.closest('.cf-bloco');
      if (!bloco || bloco.classList.contains('aberto') || ev.target.closest('button, a, mark')) return;
      if (!window.getSelection()?.isCollapsed) return;
      if (bloco.querySelector('[data-acao="alternar-timeline"]')) abrirDispositivo(bloco.id);
    });
  }

  if (toggleSoJulgados) {
    toggleSoJulgados.addEventListener('change', (e) => {
      estado.soComJulgados = e.target.checked;
      aplicarFiltroSoComJulgados();
    });
  }

  if (elSeletorTitulo) {
    elSeletorTitulo.addEventListener('change', (e) => {
      if (e.target.value) window.location.assign(e.target.value);
    });
  }

  if (elBuscaGlobal) {
    elBuscaGlobal.addEventListener('input', (e) => {
      estado.buscaSeq++;
      if (elBuscaPainel) elBuscaPainel.hidden = true;
      clearTimeout(estado.timerBuscaGlobal);
      const valor = e.target.value;
      estado.timerBuscaGlobal = setTimeout(() => executarBuscaGlobal(valor), 140);
    });
  }

  if (elLimparBusca) {
    elLimparBusca.addEventListener('click', () => {
      if (!elBuscaGlobal) return;
      clearTimeout(estado.timerBuscaGlobal);
      elBuscaGlobal.value = '';
      executarBuscaGlobal('');
      elBuscaGlobal.focus();
    });
  }

  document.addEventListener('click', (e) => {
    if (elBuscaPainel && !e.target.closest('.busca-topo')) {
      elBuscaPainel.hidden = true;
    }
  });

  if (btnTocMobile) {
    btnTocMobile.addEventListener('click', () => {
      const abriu = elSumario.classList.toggle('aberto');
      if (elBackdrop) elBackdrop.classList.toggle('visivel', abriu);
      btnTocMobile.setAttribute('aria-expanded', String(abriu));
      if (abriu) btnFecharToc?.focus({ preventScroll: true });
    });
  }
  if (btnBuscaMobile && elBuscaGlobal) {
    btnBuscaMobile.addEventListener('click', () => {
      mostrarBuscaMobile(!topo.classList.contains('busca-aberta'));
    });
  }
  if (btnFecharToc) btnFecharToc.addEventListener('click', fecharDrawerMobile);
  if (elBackdrop) elBackdrop.addEventListener('click', fecharDrawerMobile);

  const btnSecaoAtiva = document.querySelector('.toc-secao-btn[aria-current="true"][aria-controls]');
  const sublistaAtiva = document.getElementById('toc-sublista-ativa');
  if (btnSecaoAtiva && sublistaAtiva) {
    btnSecaoAtiva.addEventListener('click', (ev) => {
      ev.preventDefault();
      const expandido = btnSecaoAtiva.getAttribute('aria-expanded') === 'true';
      const proximoEstado = !expandido;
      sublistaAtiva.hidden = !proximoEstado;
      btnSecaoAtiva.setAttribute('aria-expanded', String(proximoEstado));
      btnSecaoAtiva.setAttribute(
        'title',
        proximoEstado ? 'Recolher artigos deste título' : 'Expandir artigos deste título',
      );
      const seta = btnSecaoAtiva.querySelector('.toc-seta');
      if (seta) seta.textContent = proximoEstado ? '▴' : '▾';
    });
  }

  document.querySelectorAll('.toc-sublista a').forEach((link) => {
    link.addEventListener('click', fecharDrawerMobile);
  });

  if (btnToggleSumario) {
    btnToggleSumario.addEventListener('click', () => {
      estado.sumarioAberto = !estado.sumarioAberto;
      atualizarLayoutSumario();
    });
  }
  if (btnRetrairToc) {
    btnRetrairToc.addEventListener('click', () => {
      estado.sumarioAberto = false;
      atualizarLayoutSumario();
    });
  }
  if (btnLeituraFocada) {
    btnLeituraFocada.addEventListener('click', () => {
      estado.sumarioAberto = !estado.sumarioAberto;
      atualizarLayoutSumario();
    });
  }

  document.addEventListener('keydown', (e) => {
    const tag = document.activeElement ? document.activeElement.tagName : '';
    const emCampo = ['INPUT', 'TEXTAREA', 'SELECT'].includes(tag);
    if (e.key === '/' && !emCampo && elBuscaGlobal) {
      e.preventDefault();
      mostrarBuscaMobile(true);
    } else if (
      !emCampo &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.altKey &&
      (e.key === 'f' || e.key === 'F' || e.key === '[')
    ) {
      e.preventDefault();
      estado.sumarioAberto = !estado.sumarioAberto;
      atualizarLayoutSumario();
    } else if (e.key === 'Escape') {
      estado.buscaSeq++;
      clearTimeout(estado.timerBuscaGlobal);
      if (elBuscaPainel) elBuscaPainel.hidden = true;
      if (topo?.classList.contains('busca-aberta')) {
        const focoNaBusca = document.activeElement === elBuscaGlobal;
        mostrarBuscaMobile(false);
        if (focoNaBusca) btnBuscaMobile?.focus({ preventScroll: true });
      }
      fecharDrawerMobile();
    }
  });

  window.addEventListener('popstate', (ev) => {
    const st = ev.state;
    if (st && st.abertoId && document.getElementById(st.abertoId)) {
      abrirDispositivo(st.abertoId, {
        rolar: true,
        destaqueJulgado: st.destaqueJulgado || null,
        atualizarUrl: false,
      });
    } else if (window.location.pathname.startsWith('/cf/')) {
      const slug = decodeURIComponent(window.location.pathname.slice(4));
      const alvo = document.querySelector(`[data-dispositivo-slug="${CSS.escape(slug)}"]`);
      if (alvo) {
        const params = new URLSearchParams(window.location.search);
        abrirDispositivo(alvo.id, {
          rolar: true,
          destaqueJulgado: params.get('julgado'),
          atualizarUrl: false,
        });
      }
    } else if (estado.abertoId) {
      recolherTimeline(estado.abertoId, { rolar: false, registrarHistorico: false });
    }
  });

  // Inicialização
  if (INICIAL.modoCapa) {
    const linkContinuar = document.getElementById('link-continuar-leitura');
    if (linkContinuar) {
      try {
        const ultimo = window.localStorage.getItem(STORAGE_ULTIMO_TITULO);
        const mapa = INICIAL.secoesMapa || {};
        if (ultimo && mapa[ultimo]) {
          linkContinuar.href = `/titulo/${encodeURIComponent(ultimo)}`;
          linkContinuar.textContent = `Continuar em ${mapa[ultimo]} →`;
          linkContinuar.hidden = false;
          // Quem já leu algo tem "Continuar" como ação principal; "Começar" vira secundária.
          const linkComecar = document.getElementById('link-comecar-leitura');
          if (linkComecar) {
            linkComecar.className = 'btn-titulo-anterior';
            linkContinuar.className = 'btn-proximo-titulo';
            linkContinuar.after(linkComecar);
          }
        }
      } catch { /* noop */ }
    }
  } else {
    try { window.localStorage.setItem(STORAGE_ULTIMO_TITULO, estado.secaoId); } catch { /* noop */ }
    atualizarLayoutSumario();
    if (window.history && window.history.replaceState) {
      window.history.replaceState(
        { abertoId: INICIAL.abertoId || null, destaqueJulgado: INICIAL.destaqueJulgado || null },
        '',
        window.location.pathname + window.location.search,
      );
    }
    if (INICIAL.abertoId) {
      estado.abrindoLinkDireto = true;
      abrirDispositivo(INICIAL.abertoId, {
        rolar: false,
        destaqueJulgado: INICIAL.destaqueJulgado || null,
        dadosIniciais: INICIAL.timelineInicial || null,
        atualizarUrl: false,
      });
      estado.abrindoLinkDireto = false;
      fixarPosicaoInicial(() => {
        const bloco = document.getElementById(INICIAL.abertoId);
        return bloco?.querySelector('.tl-card.destaque-salto') || bloco;
      });
    } else if (INICIAL.rolarParaId) {
      fixarPosicaoInicial(() => document.getElementById(INICIAL.rolarParaId));
    }
  }

  // Suporte ao parâmetro ?q= (SearchAction do Google)
  const termoUrl = new URLSearchParams(window.location.search).get('q');
  if (termoUrl && elBuscaGlobal) {
    elBuscaGlobal.value = termoUrl;
    executarBuscaGlobal(termoUrl);
  }
})();
