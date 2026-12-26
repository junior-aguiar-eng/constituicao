(() => {
  'use strict';

  function criarModuloTimeline(deps) {
    const {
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
      abrirDispositivo,
    } = deps;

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
              j.historico ? criar('span', { class: 'badge-cat historico', text: 'Histórico' }) : null,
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
          j.historico
            ? criar(
                'p',
                { class: 'tl-historico' },
                criar('strong', { text: 'Por que é histórico: ' }),
                `${j.historico.motivo} `,
                criar('a', { class: 'tl-fonte-link', href: j.historico.href, text: 'Ver na linha do tempo do STF →' }),
              )
            : null,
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

    return { construirMesa, aplicarDadosTimeline, carregarTimeline };
  }

  window.CFTimeline = { criar: criarModuloTimeline };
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
