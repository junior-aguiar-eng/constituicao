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

  function temPartesComJulgados(bloco) {
    return Array.from(
      elArvore.querySelectorAll(`[data-dispositivo-pai="${CSS.escape(bloco.id)}"]`),
    ).some((parte) => Number(parte.dataset.totalJulgados || '0') > 0 || temPartesComJulgados(parte));
  }

  function construirMesa(bloco) {
    const total = Number(bloco.dataset.totalJulgados || '0');
    return Mesa.montar(bloco, {
      painelJulgados: construirPainelJulgados(bloco),
      abaInicial: total > 0 || temPartesComJulgados(bloco) ? 'julgados' : 'relacoes',
      aoRecolher: () => recolherTimeline(bloco.id),
      aoMudarEscopo: (escopo) => trocarEscopo(bloco, escopo),
    });
  }

  function trocarEscopo(bloco, escopo) {
    estado.escopo = escopo;
    estado.filtroCategoria = 'inicial';
    estado.focoProva = false;
    estado.buscaLocal = '';
    estado.destaqueJulgado = null;
    estado.julgadosCarregados = [];
    Mesa.painelDe(bloco, 'julgados').replaceChildren(...construirPainelJulgados(bloco));
    carregarTimeline(bloco.id);
  }

  function construirPainelJulgados(bloco) {
    const id = bloco.dataset.dispositivoId;
    const slug = bloco.dataset.dispositivoSlug || id;
    const artigo = estado.escopo === 'artigo';
    const total = Number(bloco.dataset.totalJulgados || '0');
    if (!artigo && total === 0) {
      return [
        criar('p', {
          class: 'mesa-vazio',
          text: temPartesComJulgados(bloco)
            ? 'Nenhum julgado do STF organizado no caput. Use “Estudar artigo completo” para ver os dos incisos e parágrafos.'
            : 'Nenhum julgado do STF organizado neste dispositivo.',
        }),
      ];
    }

    const topo = criar(
      'div',
      { class: 'inline-tl-topo' },
      criar('p', { class: 'inline-tl-stats', text: artigo ? 'Reunindo o artigo…' : resumoDoBloco(bloco) }),
      criar(
        'div',
        { class: 'inline-tl-topo-acoes' },
        criar('button', {
          type: 'button',
          class: 'btn-acao-discreta btn-copiar-link',
          text: 'Copiar link',
          onclick: (ev) => {
            const url = `${window.location.origin}/cf/${encodeURIComponent(slug)}`;
            copiarTextoComFeedback(url, ev.currentTarget, 'Copiar link');
          },
        }),
      ),
    );

    // Chips de categoria, busca local quando há mais de 3 julgados e ordem.
    const controles = criar('div', { class: 'inline-tl-controles' });
    const filtrosEl = criar('div', {
      class: 'tl-filtros',
      role: 'group',
      'aria-label': 'Filtrar por categoria',
    });
    const barraBusca = criar('div', { class: 'tl-barra-busca' });

    if (artigo || total > 3) {
      const inputLocal = criar('input', {
        type: 'search',
        value: estado.buscaLocal,
        placeholder: artigo ? 'Filtrar neste artigo…' : 'Filtrar neste dispositivo…',
        'aria-label': artigo ? 'Filtrar julgados deste artigo' : 'Filtrar julgados deste dispositivo',
        oninput: (e) => {
          estado.buscaLocal = e.target.value;
          // Quem busca quer o dispositivo inteiro, não só a seleção.
          if (estado.filtroCategoria === 'essenciais') estado.filtroCategoria = 'todas';
          estado.destaqueJulgado = null;
          clearTimeout(estado.timerBuscaLocal);
          estado.timerBuscaLocal = setTimeout(() => {
            carregarTimeline(id, { anexar: false, limit: LOTE_INICIAL });
          }, 160);
        },
      });
      barraBusca.append(inputLocal);
    }

    if (artigo || total > 1) {
      const btnOrdem = criar('button', {
        type: 'button',
        class: 'btn-ordem',
        text: estado.ordem === 'desc' ? 'Mais recentes ↓' : 'Cronológica ↑',
        onclick: () => {
          estado.ordem = estado.ordem === 'desc' ? 'asc' : 'desc';
          btnOrdem.textContent = estado.ordem === 'desc' ? 'Mais recentes ↓' : 'Cronológica ↑';
          carregarTimeline(id, { anexar: false, limit: LOTE_INICIAL });
        },
      });
      barraBusca.append(btnOrdem);
    }

    controles.append(filtrosEl);
    if (barraBusca.hasChildNodes()) controles.append(barraBusca);
    controles.append(criar('p', { class: 'tl-selecao', role: 'status', hidden: true }));

    const corpoEl = criar('div', { class: 'inline-tl-corpo' });
    const rodapeEl = criar('div', { class: 'inline-tl-rodape', hidden: true });

    return [topo, controles, corpoEl, rodapeEl];
  }

  function resumoDoBloco(bloco) {
    const total = Number(bloco.dataset.totalJulgados || '0');
    const vinculantes = Number(bloco.dataset.totalVinculantes || '0');
    const { anoMin, anoMax } = bloco.dataset;
    let periodo = 'sem data identificada';
    if (anoMin && anoMax) periodo = anoMin === anoMax ? anoMin : `${anoMin} a ${anoMax}`;
    return [
      `${total} julgado${total > 1 ? 's' : ''}`,
      vinculantes ? `${vinculantes} vinculante${vinculantes > 1 ? 's' : ''}` : null,
      periodo,
    ]
      .filter(Boolean)
      .join(' · ');
  }

  function renderChipsCategorias(bloco) {
    const filtrosEl = bloco.querySelector('.tl-filtros');
    if (!filtrosEl) return;
    const id = bloco.dataset.dispositivoId;
    filtrosEl.replaceChildren();
    const chipCategoria = (op) =>
      criar('button', {
        type: 'button',
        class: `chip-filtro${op.vinculante ? ' vinc' : ''}`,
        'aria-pressed': !estado.focoProva && estado.filtroCategoria === op.chave ? 'true' : 'false',
        text: op.rotulo,
        onclick: () => {
          estado.focoProva = false;
          estado.filtroCategoria = op.chave;
          estado.destaqueJulgado = null;
          carregarTimeline(id, { anexar: false, limit: LOTE_INICIAL });
        },
      });

    const [primeira, ...demais] = estado.categoriasAtuais;
    if (primeira?.chave === 'essenciais') filtrosEl.append(chipCategoria(primeira));

    if (estado.categoriasAtuais.some((op) => op.vinculante)) {
      filtrosEl.append(
        criar('button', {
          type: 'button',
          class: 'chip-filtro foco-prova',
          'aria-pressed': estado.focoProva ? 'true' : 'false',
          title: 'Mostra só precedentes vinculantes: súmulas vinculantes primeiro, depois os demais por data',
          text: 'Foco Prova',
          onclick: () => {
            estado.focoProva = !estado.focoProva;
            if (estado.focoProva) estado.filtroCategoria = 'todas';
            estado.destaqueJulgado = null;
            carregarTimeline(id, { anexar: false, limit: LOTE_INICIAL });
          },
        }),
      );
    }

    for (const op of primeira?.chave === 'essenciais' ? demais : estado.categoriasAtuais) {
      filtrosEl.append(chipCategoria(op));
    }
  }

  function renderAvisoSelecao(bloco) {
    const aviso = bloco.querySelector('.tl-selecao');
    if (!aviso) return;
    const ativo = estado.filtroCategoria === 'essenciais' && !estado.focoProva;
    aviso.hidden = !ativo;
    aviso.textContent = ativo
      ? `Comece por estes ${estado.totalFiltrado} de ${estado.totalDispositivo} julgados. Seleção editorial do site.`
      : '';
  }

  // Situação do precedente com o trecho oficial que a comprova (ADR-0014).
  function construirSituacao(s) {
    const alerta = s.tipo === 'superado' || s.tipo === 'superado_em_parte';
    const origem = criar('p', { class: 'tl-situacao-origem' });
    if (s.mesmo_julgado) {
      origem.append('Trecho deste julgado.');
    } else {
      origem.append(
        criar('a', { class: 'tl-fonte-link', href: s.href, text: [s.titulo, s.julgamento && `j. ${s.julgamento}`].filter(Boolean).join(', ') }),
      );
      if (s.fonte_url) {
        origem.append(
          criar('a', {
            class: 'tl-fonte-link',
            href: s.fonte_url,
            target: '_blank',
            rel: 'noopener noreferrer',
            'aria-label': `${s.titulo} no site do STF`,
            text: 'Ver no STF ↗',
          }),
        );
      }
    }
    return criar(
      'div',
      { class: `tl-situacao${alerta ? ' alerta' : ''}` },
      criar('p', {}, criar('strong', { text: `${s.rotulo}. ` }), s.nota),
      criar('blockquote', { text: `“${s.trecho}”` }),
      s.inferida
        ? criar('p', { text: 'O acórdão citado não declara a superação. A conclusão é da revisão editorial, pelo contraste entre os dois textos.' })
        : null,
      origem,
    );
  }

  function dataConferida(d) {
    if (d.inteiro_teor) return `inteiro teor ${d.inteiro_teor}`;
    if (d.outra_citacao) return `outra citação do STF ${d.outra_citacao}`;
    if (d.conferencia) return `conferência no STF ${d.conferencia}`;
    return `índice STF ${d.indice_stf || '—'}`;
  }

  function formatarDivergencia(div) {
    if (!div || typeof div !== 'object') return null;
    const partes = [];
    if (div.julgamento) {
      partes.push(
        `Data de julgamento: captura ${div.julgamento.captura || '—'} vs. ${dataConferida(div.julgamento)}`,
      );
    }
    if (div.publicacao) {
      partes.push(
        `Publicação: captura ${div.publicacao.captura || '—'} vs. ${dataConferida(div.publicacao)}`,
      );
    }
    return partes.length ? `Divergência registrada na fonte oficial — ${partes.join(' · ')}.` : null;
  }

  function renderListaTimeline(bloco, { anexar = false } = {}) {
    const corpoEl = bloco.querySelector('.inline-tl-corpo');
    const rodapeEl = bloco.querySelector('.inline-tl-rodape');
    if (!corpoEl || !rodapeEl) return;
    const id = bloco.dataset.dispositivoId;

    // Cartões já exibidos são reaproveitados: abertos, com treino ou explicação, assim ficam.
    const exibidosAntes = new Map(
      anexar ? Array.from(corpoEl.querySelectorAll('.tl-card'), (c) => [c.dataset.julgadoId, c]) : [],
    );
    corpoEl.replaceChildren();
    rodapeEl.replaceChildren();

    if (!estado.julgadosCarregados.length) {
      corpoEl.append(
        criar('p', {
          class: 'tl-aviso-vazio',
          text: 'Nenhum julgado corresponde aos filtros selecionados.',
        }),
      );
      rodapeEl.hidden = true;
      return;
    }

    // Agrupa por ano (cada ano aparece uma única vez na espinha vertical)
    const grupos = [];
    const mapaAno = new Map();
    for (const j of estado.julgadosCarregados) {
      const chaveAno = j.ano ? String(j.ano) : 'S/ data';
      if (!mapaAno.has(chaveAno)) {
        const g = { ano: chaveAno, itens: [], temVinculante: false };
        mapaAno.set(chaveAno, g);
        grupos.push(g);
      }
      const g = mapaAno.get(chaveAno);
      g.itens.push(j);
      if (j.vinculante) g.temVinculante = true;
    }

    const destaqueNorm = normalizar(estado.destaqueJulgado || '');
    const listaEixo = criar('ol', { class: 'tl-eixo' });
    let cardDestacado = null;

    const acaoLabel = {
      alterado: 'Redação alterada',
      incluido: 'Dispositivo incluído',
      revogado: 'Dispositivo revogado',
      referencia: 'Emenda Constitucional',
    };
    const marcosOrdenados = [...(estado.marcosEmendaAtuais || [])].sort((a, b) =>
      estado.ordem === 'desc' ? b.ano - a.ano : a.ano - b.ano,
    );
    const marcosInseridos = new Set();

    function inserirMarcoEC(marco) {
      if (marcosInseridos.has(marco.rotulo)) return;
      marcosInseridos.add(marco.rotulo);
      const detalhe = acaoLabel[marco.acao] || 'Emenda Constitucional';
      listaEixo.append(
        criar(
          'li',
          {
            class: 'tl-marco-ec',
            'aria-label': `Marco constitucional: ${marco.rotulo} (${detalhe})`,
            title: marco.texto_original || marco.rotulo,
          },
          criar('span', { class: 'tl-marco-ec-linha', 'aria-hidden': 'true' }),
          criar('span', { class: 'tl-marco-ec-texto', text: `Emenda Constitucional · ${marco.rotulo} (${detalhe})` }),
          criar('span', { class: 'tl-marco-ec-linha', 'aria-hidden': 'true' }),
        ),
      );
    }

    const anosNumericos = grupos
      .map(g => Number(g.ano))
      .filter(n => Number.isFinite(n));
    const minAnoVis = anosNumericos.length ? Math.min(...anosNumericos) : null;
    const maxAnoVis = anosNumericos.length ? Math.max(...anosNumericos) : null;

    for (let idxG = 0; idxG < grupos.length; idxG++) {
      const grupo = grupos[idxG];
      const anoAtual = Number(grupo.ano);
      const anoAnterior = idxG > 0 ? Number(grupos[idxG - 1].ano) : null;

      if (Number.isFinite(anoAtual) && Number.isFinite(anoAnterior)) {
        for (const marco of marcosOrdenados) {
          const separaDesc = estado.ordem === 'desc' && anoAnterior >= marco.ano && anoAtual < marco.ano;
          const separaAsc = estado.ordem === 'asc' && anoAnterior < marco.ano && anoAtual >= marco.ano;
          if (separaDesc || separaAsc) inserirMarcoEC(marco);
        }
      } else if (
        idxG === 0 &&
        Number.isFinite(anoAtual) &&
        minAnoVis !== null &&
        maxAnoVis !== null &&
        estado.ordem === 'asc'
      ) {
        for (const marco of marcosOrdenados) {
          if (marco.ano <= minAnoVis) inserirMarcoEC(marco);
        }
      }

      const li = criar('li', {
        class: `tl-grupo-ano${grupo.temVinculante ? ' tem-vinculante' : ''}`,
      });
      li.append(
        criar(
          'div',
          { class: 'tl-ano-col' },
          criar('span', {
            class: `tl-ano-label${grupo.ano === 'S/ data' ? ' sem-data' : ''}`,
            text: grupo.ano,
          }),
        ),
      );
      const colCards = criar('div', { class: 'tl-cards-ano' });

      for (const j of grupo.itens) {
        if (exibidosAntes.has(j.julgado_id)) {
          colCards.append(exibidosAntes.get(j.julgado_id));
          continue;
        }
        const ehDestaque = Boolean(
          destaqueNorm &&
            (normalizar(j.julgado_id) === destaqueNorm || normalizar(j.titulo) === destaqueNorm),
        );
        const details = criar('details', {
          class: `tl-card${ehDestaque ? ' destaque-salto' : ''}`,
          'data-julgado-id': j.julgado_id,
          'data-origem-id': j.origem?.id,
          'data-origem-slug': j.origem?.slug,
          'data-origem-rotulo': j.origem?.rotulo,
          open: ehDestaque,
        });
        if (ehDestaque) cardDestacado = details;

        const rotuloBadge = [j.cat_curto, j.tema ? j.tema.split(' (')[0].replace(/\.$/, '') : null, j.situacao_rg]
          .filter(Boolean)
          .join(' · ');
        const metaTopo = [j.julgamento, j.orgao].filter(Boolean).join(' · ');

        details.append(
          criar(
            'summary',
            {},
            criar(
              'div',
              { class: 'tl-card-topo' },
              criar('span', { class: `badge-cat${j.vinculante ? ' vinc' : ''}`, text: rotuloBadge }),
              j.anterior_ec ? criar('span', { class: 'badge-cat anterior-ec', text: j.anterior_ec }) : null,
              ...(j.situacoes || []).map((s) =>
                criar('span', { class: `badge-cat situacao ${s.tipo}`, text: s.rotulo }),
              ),
              metaTopo ? criar('span', { class: 'tl-card-data', text: metaTopo }) : null,
              estado.escopo === 'artigo' && j.origem
                ? criar('span', { class: 'badge-cat origem', text: j.origem.rotulo })
                : null,
            ),
            criar('span', { class: 'tl-card-titulo', text: j.titulo }),
            j.essencial
              ? criar('span', { class: 'tl-card-motivo' }, criar('strong', { text: 'Essencial: ' }), j.essencial)
              : null,
            criar('span', { class: 'tl-card-preview', text: j.tese || j.sintese }),
            criar('span', { class: 'tl-expandir', 'aria-hidden': 'true', text: '+' }),
          ),
        );

        const ficha = criar(
          'div',
          { class: 'tl-ficha' },
          ...(j.situacoes || []).map(construirSituacao),
          j.tese
            ? criar('blockquote', { class: 'tl-tese' }, criar('strong', { text: 'Tese' }), j.tese)
            : null,
          criar('p', { class: 'tl-sintese', text: j.sintese }),
        );

        const metaItens = [
          ['Julgamento', j.julgamento || 'Não informada na captura'],
          ['Publicação', j.publicacao || '—'],
          ['Órgão julgador', j.orgao || 'STF'],
          ['Relatoria', j.relator || '—'],
        ];
        if (j.relator_acordao) metaItens.push(['Redator p/ o acórdão', j.relator_acordao]);
        if (j.tema) metaItens.push(['Repercussão geral', j.tema]);
        const dl = criar('dl', { class: 'tl-meta-grid' });
        for (const [dtLabel, ddVal] of metaItens) {
          dl.append(criar('div', {}, criar('dt', { text: dtLabel }), criar('dd', { text: ddVal })));
        }
        ficha.append(dl);

        const textoDiv = formatarDivergencia(j.divergencia_data);
        if (textoDiv) {
          ficha.append(criar('div', { class: 'tl-divergencia', text: textoDiv }));
        }

        if (j.mesmo_sentido) {
          ficha.append(
            criar(
              'div',
              { class: 'tl-mesmo-sentido' },
              criar('strong', { text: 'No mesmo sentido: ' }),
              j.mesmo_sentido,
            ),
          );
        }

        if (j.links && j.links.length) {
          const fontes = criar('div', { class: 'tl-fontes' });
          for (const lk of j.links) {
            const avisoQuebrado = lk.status_link === 'quebrado' ? ' · link em verificação' : '';
            fontes.append(
              criar('a', {
                class: `tl-fonte-link${lk.status_link === 'quebrado' ? ' link-quebrado' : ''}`,
                href: lk.url,
                target: '_blank',
                rel: 'noopener noreferrer',
                text: `${lk.rotulo} (${lk.texto})${avisoQuebrado} ↗`,
              }),
            );
          }
          ficha.append(fontes);
        }

        const slugDisp = j.origem?.slug || bloco.dataset.dispositivoSlug || id;
        const rotuloDisp = j.origem?.rotulo || bloco.dataset.rotuloCompleto || '';
        const urlJulgado = `${window.location.origin}/cf/${encodeURIComponent(slugDisp)}?julgado=${encodeURIComponent(j.julgado_id)}`;
        ficha.append(
          criar(
            'div',
            { class: 'tl-acoes-ficha' },
            criar('button', {
              type: 'button',
              class: 'btn-acao-discreta btn-copiar-citacao',
              text: 'Copiar citação',
              onclick: (ev) => {
                const cit = formatarCitacaoForense(j, rotuloDisp, urlJulgado);
                copiarTextoComFeedback(cit, ev.currentTarget, 'Copiar citação');
              },
            }),
            criar('button', {
              type: 'button',
              class: 'btn-acao-discreta btn-copiar-link',
              text: 'Copiar link',
              onclick: (ev) => {
                copiarTextoComFeedback(urlJulgado, ev.currentTarget, 'Copiar link');
              },
            }),
          ),
        );

        if (j.outros_dispositivos && j.outros_dispositivos.length) {
          const cruzados = criar(
            'div',
            { class: 'tl-cruzados' },
            criar('span', { class: 'tl-cruzados-rotulo', text: 'Este precedente também incide em' }),
          );
          const listaCruz = criar('div', { class: 'tl-cruzados-lista' });
          for (const outro of j.outros_dispositivos) {
            const href = `/cf/${encodeURIComponent(outro.slug)}?julgado=${encodeURIComponent(j.julgado_id)}`;
            const rotuloBtn =
              outro.secao_id !== estado.secaoId
                ? `${outro.rotulo} (${outro.secao_rotulo}) →`
                : `${outro.rotulo} →`;
            listaCruz.append(
              criar('a', {
                class: 'btn-cruzado',
                href,
                text: rotuloBtn,
                onclick: (ev) => {
                  if (outro.secao_id === estado.secaoId && document.getElementById(outro.id)) {
                    ev.preventDefault();
                    abrirDispositivo(outro.id, { rolar: true, destaqueJulgado: j.julgado_id });
                  }
                },
              }),
            );
          }
          cruzados.append(listaCruz);
          ficha.append(cruzados);
        }

        details.append(ficha);
        colCards.append(details);
      }

      li.append(colCards);
      listaEixo.append(li);
    }

    if (estado.ordem === 'desc' && minAnoVis !== null) {
      for (const marco of marcosOrdenados) {
        if (marco.ano <= minAnoVis) inserirMarcoEC(marco);
      }
    }

    corpoEl.append(listaEixo);

    const exibidos = estado.julgadosCarregados.length;
    if (estado.restantes > 0 || exibidos >= 4) {
      rodapeEl.hidden = false;
      rodapeEl.append(
        criar('span', {
          text: `Mostrando ${exibidos} de ${estado.totalFiltrado} julgado${estado.totalFiltrado > 1 ? 's' : ''}`,
        }),
      );
      const acoes = criar('div', { class: 'inline-tl-rodape-acoes' });
      if (estado.restantes > 0) {
        const prox = Math.min(LOTE_INCREMENTO, estado.restantes);
        acoes.append(
          criar('button', {
            type: 'button',
            class: 'btn-ver-mais',
            text: `Mostrar mais ${prox} (restam ${estado.restantes})`,
            onclick: () => carregarTimeline(id, { anexar: true, limit: LOTE_INCREMENTO }),
          }),
        );
      }
      rodapeEl.append(acoes);
    } else {
      rodapeEl.hidden = true;
    }

    // Na abertura por link direto, quem posiciona é fixarPosicaoInicial().
    if (cardDestacado && !estado.abrindoLinkDireto) {
      window.requestAnimationFrame(() => rolarAte(cardDestacado, 'center'));
    }
  }

  function aplicarDadosTimeline(bloco, dados, { anexar = false } = {}) {
    estado.filtroCategoria = dados.categoria || estado.filtroCategoria;
    estado.categoriasAtuais = dados.categorias || [];
    estado.marcosEmendaAtuais = dados.marcos_emenda || [];
    estado.totalDispositivo = dados.total_dispositivo || 0;
    estado.totalFiltrado = dados.total_filtrado || 0;
    estado.restantes = dados.restantes || 0;
    if (anexar) {
      estado.julgadosCarregados = [...estado.julgadosCarregados, ...(dados.julgados || [])];
    } else {
      estado.julgadosCarregados = [...(dados.julgados || [])];
    }
    if (estado.escopo === 'artigo') {
      const n = estado.totalDispositivo;
      const resumo = bloco.querySelector('.inline-tl-stats');
      if (resumo) {
        resumo.textContent = `${n} julgado${n === 1 ? '' : 's'} no artigo completo, sem repetição`;
      }
    }
    Mesa.contagem(bloco, 'julgados', estado.totalDispositivo);
    renderChipsCategorias(bloco);
    renderAvisoSelecao(bloco);
    renderListaTimeline(bloco, { anexar });
    Mesa.emitir('cf:timeline-carregada', { bloco });
  }

  async function carregarTimeline(dispositivoId, { anexar = false, limit = LOTE_INICIAL } = {}) {
    const bloco = document.getElementById(dispositivoId);
    if (!bloco) return;

    const seq = ++estado.reqSeq;
    if (estado.escopo === 'dispositivo' && !Number(bloco.dataset.totalJulgados || '0')) {
      Mesa.contagem(bloco, 'julgados', 0);
      return;
    }
    // Ao anexar, o botão "Mostrar mais" é recriado: o foco vai para o primeiro cartão novo.
    const focarNovos = anexar && bloco.querySelector('.btn-ver-mais') === document.activeElement;
    const jaExibidos = estado.julgadosCarregados.length;
    const offset = anexar ? estado.julgadosCarregados.length : 0;
    const corpoEl = bloco.querySelector('.inline-tl-corpo');

    if (!anexar && corpoEl) {
      corpoEl.replaceChildren(
        criar('p', { class: 'tl-carregando', text: 'Carregando linha do tempo do STF…' }),
      );
    }

    const params = new URLSearchParams({
      categoria: estado.filtroCategoria,
      q: estado.buscaLocal,
      ordem: estado.ordem,
      offset: String(offset),
      limit: String(limit),
    });
    if (estado.escopo === 'artigo') params.set('escopo', 'artigo');
    if (estado.focoProva) {
      params.set('foco_prova', '1');
    }
    if (!anexar && estado.destaqueJulgado) {
      params.set('destaque', estado.destaqueJulgado);
    }

    try {
      const resp = await window.fetch(
        `/api/dispositivos/${encodeURIComponent(dispositivoId)}/timeline?${params.toString()}`,
        { headers: { Accept: 'application/json' } },
      );
      if (seq !== estado.reqSeq) return;
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const dados = await resp.json();
      aplicarDadosTimeline(bloco, dados, { anexar });
      if (focarNovos) {
        const novo = bloco.querySelectorAll('.tl-card')[jaExibidos];
        novo?.querySelector('summary').focus({ preventScroll: true });
      }
    } catch {
      if (seq !== estado.reqSeq) return;
      if (corpoEl) {
        corpoEl.replaceChildren(
          criar('p', {
            class: 'tl-aviso-vazio',
            text: 'Não foi possível carregar a linha do tempo deste dispositivo.',
          }),
        );
      }
    }
  }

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

  async function executarBuscaGlobal(termoBruto, hibrida = false) {
    const termo = termoBruto.trim();
    if (elLimparBusca) elLimparBusca.hidden = !termo;
    if (elAtalhoBusca) elAtalhoBusca.hidden = Boolean(termo);
    if (!elBuscaPainel) return;

    const seq = ++estado.buscaSeq;
    if (termo.length < 2) {
      elBuscaPainel.hidden = true;
      return;
    }

    const parametros = new URLSearchParams({ q: termo });
    if (hibrida) parametros.set('modo', 'hibrido');
    try {
      const resp = await window.fetch('/api/busca?' + parametros, {
        headers: { Accept: 'application/json' },
      });
      const dados = await resp.json();
      if (seq !== estado.buscaSeq) return;
      if (resp.status === 401 || resp.status === 429) {
        const entrar = resp.status === 401;
        const retorno = encodeURIComponent(window.location.pathname);
        elBuscaPainel.replaceChildren(criar('a', {
          class: 'busca-item',
          href: entrar ? '/entrar?proximo=' + retorno : '/planos',
          text: entrar ? 'Entre para usar a busca semântica' : 'Cota de busca esgotada. Ver planos',
        }));
        elBuscaPainel.hidden = false;
        return;
      }
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      elBuscaPainel.replaceChildren();
      elBuscaPainel.scrollTop = 0;
      if (hibrida) {
        const texto = dados.modo_efetivo === 'hibrido'
          ? 'Busca semântica · ' + dados.uso_busca_semantica.restantes + ' consultas restantes'
          : 'Exibindo busca textual · sem desconto de crédito';
        elBuscaPainel.append(criar('p', { class: 'busca-vazia', role: 'status', text: texto }));
      } else if (termo.split(/\s+/).length >= 3) {
        elBuscaPainel.append(criar('button', {
          type: 'button', class: 'btn-acao-discreta busca-semantica',
          text: 'Busca semântica · até 1 crédito',
          onclick: (ev) => {
            ev.currentTarget.disabled = true;
            executarBuscaGlobal(termo, true);
          },
        }));
      }
      const disps = dados.dispositivos || [];
      const julgs = dados.julgados || [];

      if (!disps.length && !julgs.length) {
        elBuscaPainel.append(
          criar('p', {
            class: 'busca-vazia',
            text: `Nenhum resultado para “${termo}” na CF/88.`,
          }),
        );
        elBuscaPainel.hidden = false;
        return;
      }

      if (disps.length) {
        elBuscaPainel.append(criar('div', { class: 'busca-grupo-titulo', text: 'Dispositivos da CF/88' }));
        for (const no of disps) {
          const href = `/cf/${encodeURIComponent(no.slug)}`;
          elBuscaPainel.append(
            criar(
              'a',
              {
                class: 'busca-item',
                href,
                onclick: (ev) => {
                  elBuscaPainel.hidden = true;
                  if (no.secao_id === estado.secaoId && document.getElementById(no.id)) {
                    ev.preventDefault();
                    abrirDispositivo(no.id, { rolar: true });
                  }
                },
              },
              criar('strong', {
                text: `${[no.rotulo_completo, no.secao_rotulo].filter(Boolean).join(' · ')}${no.total_julgados ? ` (${no.total_julgados} julgados)` : ''}`,
              }),
              criar('span', { text: no.texto }),
            ),
          );
        }
      }

      if (julgs.length) {
        elBuscaPainel.append(criar('div', { class: 'busca-grupo-titulo', text: 'Jurisprudência do STF' }));
        for (const j of julgs) {
          const href = `/cf/${encodeURIComponent(j.dispositivo_slug)}?julgado=${encodeURIComponent(j.julgado_id)}`;
          elBuscaPainel.append(
            criar(
              'a',
              {
                class: 'busca-item',
                href,
                onclick: (ev) => {
                  elBuscaPainel.hidden = true;
                  if (j.secao_id === estado.secaoId && document.getElementById(j.dispositivo_id)) {
                    ev.preventDefault();
                    abrirDispositivo(j.dispositivo_id, {
                      rolar: true,
                      destaqueJulgado: j.julgado_id,
                    });
                  }
                },
              },
              criar('strong', {
                text: `${j.titulo} · ${j.dispositivo_rotulo}${j.ano ? ` (${j.ano})` : ''}`,
              }),
              criar('span', { text: j.sintese }),
            ),
          );
        }
      }

      elBuscaPainel.hidden = false;
    } catch {
      if (seq !== estado.buscaSeq) return;
      elBuscaPainel.replaceChildren(
        criar('p', { class: 'busca-vazia', text: 'Não foi possível concluir a busca agora.' }),
      );
      elBuscaPainel.hidden = false;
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

// Ações secundárias dos julgados agrupadas em "Mais".
(() => {
  'use strict';

  const leitor = document.getElementById('leitor-cf');
  if (!leitor) return;

  const GRUPOS = [
    {
      barra: '.tl-acoes-ficha',
      secundarias: ['.btn-abrir-tutor', '.btn-gerar-flashcards', '.btn-copiar-citacao', '.btn-copiar-link'],
      minimo: 2,
    },
    {
      barra: '.inline-tl-topo-acoes',
      secundarias: ['a[href*="/api/conta/dossie/"]', '.btn-copiar-link'],
      minimo: 2,
    },
  ];

  function criarMenu() {
    const det = document.createElement('details');
    det.className = 'acoes-mais';
    const sum = document.createElement('summary');
    sum.className = 'btn-acao-discreta acoes-mais-botao';
    sum.textContent = 'Mais';
    const menu = document.createElement('div');
    menu.className = 'acoes-mais-menu';
    menu.setAttribute('role', 'group');
    menu.setAttribute('aria-label', 'Mais ações');
    det.append(sum, menu);
    det.addEventListener('toggle', () => {
      if (!det.open) return;
      menu.classList.remove('alinhar-esquerda');
      if (menu.getBoundingClientRect().left < 8) menu.classList.add('alinhar-esquerda');
    });
    return det;
  }

  function agrupar(barra, grupo) {
    let det = barra.querySelector(':scope > .acoes-mais');
    const soltos = grupo.secundarias.flatMap((sel) =>
      Array.from(barra.querySelectorAll(`:scope > ${sel}`)),
    );
    if (!det && soltos.length < grupo.minimo) return;
    if (!det) det = criarMenu();
    const menu = det.querySelector('.acoes-mais-menu');
    for (const sel of grupo.secundarias) {
      for (const item of barra.querySelectorAll(`:scope > ${sel}`)) menu.append(item);
    }
    if (barra.lastElementChild !== det) {
      barra.append(det);
    }
  }

  function organizar() {
    for (const grupo of GRUPOS) {
      leitor.querySelectorAll(grupo.barra).forEach((barra) => agrupar(barra, grupo));
    }
  }

  document.addEventListener('click', (ev) => {
    document.querySelectorAll('details.acoes-mais[open]').forEach((det) => {
      const acao = ev.target.closest('.acoes-mais-menu button, .acoes-mais-menu a');
      if (!det.contains(ev.target)) det.open = false;
      else if (acao?.matches('.btn-copiar-citacao, .btn-copiar-link')) {
        // Mantém o "Copiado" visível antes de fechar o menu.
        setTimeout(() => { det.open = false; }, 1200);
      } else if (acao) det.open = false;
    });
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape') return;
    const aberto = document.activeElement?.closest?.('details.acoes-mais[open]');
    if (aberto) {
      aberto.open = false;
      aberto.querySelector('summary')?.focus();
    }
  });

  new MutationObserver(organizar).observe(leitor, { childList: true, subtree: true });
  organizar();
})();
