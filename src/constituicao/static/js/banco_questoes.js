// Banco de Questões e painel interativo de desempenho (/conta/questoes).
(() => {
  'use strict';

  const raiz = document.getElementById('conteudo-conta');
  const painel = document.getElementById('bq-painel');
  const scriptDados = document.getElementById('bq-dados-iniciais');
  if (!raiz || !painel || !scriptDados) return;

  let inicial;
  try {
    inicial = JSON.parse(scriptDados.textContent || '{}');
  } catch {
    return;
  }

  const RESPOSTA_BRANCO = 'BRANCO';
  const ROTULOS_SITUACAO = {
    inedita: 'Inédita',
    acerto: 'Dominada',
    erro: 'Para revisar',
    branco: 'Em branco',
  };
  const ROTULOS_NIVEL = {
    dominado: 'Dominado',
    evolucao: 'Em evolução',
    reforcar: 'Reforçar',
    inedito: 'Inédito',
  };
  const ROTULOS_CE = { C: 'Certo', E: 'Errado', BRANCO: 'Em branco' };

  let resumo = inicial.resumo || {};
  let questoes = Array.isArray(inicial.questoes) ? inicial.questoes : [];
  let filtradas = [...questoes];
  let modo = 'estudo';
  let indiceAtual = 0;
  const filtros = { q: '', secao_id: '', banca: '', situacao: '' };
  const respostasSessao = new Map();

  const statusLive = document.getElementById('bq-status-live');
  const inputBusca = document.getElementById('bq-filtro-q');
  const selectSecao = document.getElementById('bq-filtro-secao');
  const selectBanca = document.getElementById('bq-filtro-banca');
  const selectSituacao = document.getElementById('bq-filtro-situacao');
  const btnLimpar = document.getElementById('bq-limpar-filtros');
  const btnResetarVazio = document.getElementById('bq-resetar-vazio');
  const btnIniciarFoco = document.getElementById('bq-btn-iniciar-foco');
  const btnAtencao = document.getElementById('bq-atencao-acao');
  const btnModoEstudo = document.getElementById('bq-modo-estudo');
  const btnModoLista = document.getElementById('bq-modo-lista');
  const contadorEl = document.getElementById('bq-contador');
  const palcoEl = document.getElementById('bq-palco');
  const listaWrapEl = document.getElementById('bq-lista-wrap');
  const listaEl = document.getElementById('bq-lista');
  const semResultadoEl = document.getElementById('bq-sem-resultado');
  const exploradorEl = document.getElementById('bq-explorador');

  function el(tag, attrs = {}, ...filhos) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') node.textContent = String(v);
      else if (k === 'class') node.className = String(v);
      else if (k.startsWith('on') && typeof v === 'function') {
        node.addEventListener(k.slice(2).toLowerCase(), v);
      } else {
        node.setAttribute(k, v === true ? '' : String(v));
      }
    }
    for (const f of filhos.flat()) {
      if (f === null || f === undefined || f === false) continue;
      node.append(typeof f === 'string' ? document.createTextNode(f) : f);
    }
    return node;
  }

  function anunciar(texto) {
    if (!statusLive) return;
    statusLive.textContent = '';
    window.requestAnimationFrame(() => {
      statusLive.textContent = texto;
    });
  }

  function rotuloResposta(valor, tipo) {
    if (valor === RESPOSTA_BRANCO || tipo === 'certo_errado') return ROTULOS_CE[valor] || valor;
    return valor;
  }

  function nivelTaxa(taxa) {
    if (taxa === null || taxa === undefined) return 'inedito';
    if (taxa >= 80) return 'dominado';
    if (taxa >= 50) return 'evolucao';
    return 'reforcar';
  }

  async function postJson(url, corpo) {
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': raiz.dataset.csrf || '',
      },
      body: JSON.stringify(corpo),
    });
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(dados.erro || 'Não foi possível concluir a operação.');
    return dados;
  }

  function sincronizarControlesFiltro() {
    if (inputBusca && inputBusca.value !== filtros.q) inputBusca.value = filtros.q;
    if (selectSecao && selectSecao.value !== filtros.secao_id) selectSecao.value = filtros.secao_id;
    if (selectBanca && selectBanca.value !== filtros.banca) selectBanca.value = filtros.banca;
    if (selectSituacao && selectSituacao.value !== filtros.situacao) {
      selectSituacao.value = filtros.situacao;
    }
    const temFiltro = Boolean(filtros.q || filtros.secao_id || filtros.banca || filtros.situacao);
    if (btnLimpar) btnLimpar.hidden = !temFiltro;
    document.querySelectorAll('.bq-banca-item[data-bq-banca]').forEach((btn) => {
      const ativa = filtros.banca === btn.dataset.bqBanca;
      btn.setAttribute('aria-pressed', ativa ? 'true' : 'false');
    });
  }

  function atualizarModo(novoModo) {
    modo = novoModo;
    if (btnModoEstudo) btnModoEstudo.setAttribute('aria-pressed', modo === 'estudo' ? 'true' : 'false');
    if (btnModoLista) btnModoLista.setAttribute('aria-pressed', modo === 'lista' ? 'true' : 'false');
    renderizarExplorador();
  }

  function filtrarQuestoes() {
    const termo = filtros.q.trim().toLowerCase();
    filtradas = questoes.filter((q) => {
      if (filtros.banca && q.banca !== filtros.banca) return false;
      if (filtros.secao_id && q.secao_id !== filtros.secao_id) return false;
      if (filtros.situacao && q.situacao !== filtros.situacao) return false;
      if (termo) {
        const alvo = [
          q.enunciado,
          q.dispositivo_rotulo,
          q.secao_rotulo,
          q.fundamento_oficial,
          q.banca_rotulo,
        ]
          .join(' ')
          .toLowerCase();
        if (!alvo.includes(termo)) return false;
      }
      return true;
    });
    if (indiceAtual >= filtradas.length) indiceAtual = Math.max(0, filtradas.length - 1);
    sincronizarControlesFiltro();
    if (contadorEl) {
      const total = resumo.total_banco || questoes.length;
      contadorEl.textContent = `Mostrando ${filtradas.length} de ${total} ${total === 1 ? 'questão' : 'questões'}`;
    }
    renderizarExplorador();
  }

  function atualizarDashboard(r) {
    resumo = r || resumo;
    const ring = document.getElementById('bq-ring-acerto');
    const taxaEl = document.getElementById('bq-kpi-taxa');
    const taxaDet = document.getElementById('bq-kpi-taxa-detalhe');
    const niv = nivelTaxa(resumo.taxa_acerto);
    if (ring) {
      ring.value = resumo.taxa_acerto ?? 0;
      ring.setAttribute('value', String(resumo.taxa_acerto ?? 0));
      ring.dataset.nivel = niv;
      ring.setAttribute(
        'aria-valuetext',
        resumo.taxa_acerto !== null && resumo.taxa_acerto !== undefined
          ? `${resumo.taxa_acerto}% de acerto`
          : 'Sem questões avaliadas ainda',
      );
    }
    if (taxaEl) {
      taxaEl.textContent =
        resumo.taxa_acerto !== null && resumo.taxa_acerto !== undefined ? `${resumo.taxa_acerto}%` : '—';
    }
    if (taxaDet) {
      if (resumo.total_respostas) {
        const ac = `${resumo.acertos} ${resumo.acertos === 1 ? 'acerto' : 'acertos'}`;
        const er = `${resumo.erros} ${resumo.erros === 1 ? 'erro' : 'erros'}`;
        const br = resumo.brancos ? ` · ${resumo.brancos} em branco` : '';
        taxaDet.textContent = `${ac} · ${er}${br}`;
      } else {
        taxaDet.textContent = 'Responda sua primeira questão para medir seu aproveitamento.';
      }
    }

    const cobEl = document.getElementById('bq-kpi-cobertura');
    if (cobEl) {
      cobEl.replaceChildren(
        document.createTextNode(`${resumo.resolvidas} `),
        el('span', { class: 'bq-kpi-den', text: `de ${resumo.total_banco}` }),
      );
    }
    const barraCob = document.getElementById('bq-barra-cobertura');
    if (barraCob) barraCob.value = resumo.cobertura_pct || 0;
    const cobDet = document.getElementById('bq-kpi-cobertura-detalhe');
    if (cobDet) {
      cobDet.textContent = `${resumo.cobertura_pct}% explorado · ${resumo.ineditas} ${resumo.ineditas === 1 ? 'inédita' : 'inéditas'}`;
    }

    const domEl = document.getElementById('bq-kpi-dominadas');
    if (domEl) {
      domEl.replaceChildren(
        document.createTextNode(`${resumo.dominadas} `),
        el('span', {
          class: 'bq-kpi-den',
          text: resumo.dominadas === 1 ? 'dominada' : 'dominadas',
        }),
      );
    }
    const revEl = document.getElementById('bq-kpi-revisar');
    if (revEl) {
      revEl.textContent = resumo.para_revisar
        ? `${resumo.para_revisar} aguardando revisão`
        : 'Nenhum erro pendente no banco';
    }
    const cebWrap = document.getElementById('bq-kpi-cebraspe');
    const cebSaldo = document.getElementById('bq-kpi-saldo-ceb');
    if (cebWrap && cebSaldo) {
      cebWrap.hidden = !resumo.tem_cebraspe;
      const s = resumo.saldo_cebraspe || 0;
      cebSaldo.textContent = s > 0 ? `+${s}` : String(s);
    }

    const atTitulo = document.getElementById('bq-atencao-titulo');
    const atDet = document.getElementById('bq-atencao-detalhe');
    if (resumo.ponto_atencao && atTitulo && atDet && btnAtencao) {
      atTitulo.textContent = resumo.ponto_atencao.titulo;
      atDet.textContent = resumo.ponto_atencao.detalhe;
      btnAtencao.textContent = resumo.ponto_atencao.acao_rotulo;
      btnAtencao.dataset.filtroBanca = resumo.ponto_atencao.filtro_banca || '';
      btnAtencao.dataset.filtroSecao = resumo.ponto_atencao.filtro_secao || '';
      btnAtencao.dataset.filtroSituacao = resumo.ponto_atencao.filtro_situacao || '';
    }

    if (btnIniciarFoco) {
      if (resumo.para_revisar) btnIniciarFoco.textContent = `Revisar erros (${resumo.para_revisar})`;
      else if (resumo.ineditas) btnIniciarFoco.textContent = `Praticar inéditas (${resumo.ineditas})`;
      else btnIniciarFoco.textContent = 'Iniciar sessão focada';
    }

    // Atualiza lista de bancas
    const bancasLista = document.getElementById('bq-bancas-lista');
    if (bancasLista && Array.isArray(resumo.por_banca)) {
      bancasLista.replaceChildren(
        ...resumo.por_banca.map((b) => {
          const ativa = filtros.banca === b.banca;
          const btn = el(
            'button',
            {
              type: 'button',
              class: 'bq-banca-item',
              'data-bq-banca': b.banca,
              'aria-pressed': ativa ? 'true' : 'false',
              onclick: () => alternarFiltroBanca(b.banca),
            },
            el(
              'div',
              { class: 'bq-banca-cabeca' },
              el('strong', { class: 'bq-banca-nome', text: b.rotulo }),
              el('span', {
                class: 'bq-banca-taxa',
                'data-nivel': b.nivel,
                text: b.taxa_acerto !== null && b.taxa_acerto !== undefined ? `${b.taxa_acerto}%` : 'Inédita',
              }),
            ),
            el('progress', {
              class: 'bq-barra',
              value: b.taxa_acerto ?? 0,
              max: 100,
              'data-nivel': b.nivel,
              'aria-label': `Aproveitamento em ${b.rotulo}`,
            }),
            el(
              'div',
              { class: 'bq-banca-meta' },
              el('span', {
                text: `${b.disponiveis} ${b.disponiveis === 1 ? 'disponível' : 'disponíveis'} · ${b.resolvidas} ${b.resolvidas === 1 ? 'resolvida' : 'resolvidas'}`,
              }),
              b.acertos + b.erros
                ? el('span', { text: `${b.acertos}/${b.acertos + b.erros} certas` })
                : null,
            ),
          );
          return el('li', {}, btn);
        }),
      );
    }

    // Atualiza causas de erro
    const causasBox = document.getElementById('bq-causas-box');
    const causasLista = document.getElementById('bq-causas-lista');
    if (causasBox && causasLista && Array.isArray(resumo.por_causa)) {
      causasBox.hidden = resumo.por_causa.length === 0;
      causasLista.replaceChildren(
        ...resumo.por_causa.map((c) =>
          el('li', {}, el('span', { text: c.rotulo }), el('strong', { text: `${c.total}×` })),
        ),
      );
    }

    // Atualiza tabela de Títulos
    const secoesCorpo = document.getElementById('bq-secoes-corpo');
    if (secoesCorpo && Array.isArray(resumo.por_secao)) {
      secoesCorpo.replaceChildren(
        ...resumo.por_secao.map((s) =>
          el(
            'tr',
            {},
            el(
              'th',
              { scope: 'row' },
              el('span', { class: 'bq-sec-curto', text: s.rotulo_curto }),
              el('span', { class: 'bq-sec-nome', text: s.rotulo }),
            ),
            el('td', { 'data-rotulo': 'Progresso', text: `${s.resolvidas}/${s.disponiveis}` }),
            el('td', {
              'data-rotulo': 'Acerto',
              text: s.taxa_acerto !== null && s.taxa_acerto !== undefined ? `${s.taxa_acerto}%` : '—',
            }),
            el(
              'td',
              { 'data-rotulo': 'Situação' },
              el('span', {
                class: 'bq-selo-nivel',
                'data-nivel': s.nivel,
                text: ROTULOS_NIVEL[s.nivel] || s.nivel,
              }),
            ),
            el(
              'td',
              { 'data-rotulo': 'Ação' },
              el('button', {
                type: 'button',
                class: 'btn-acao-discreta bq-btn-praticar-secao',
                'data-bq-secao': s.secao_id,
                text: 'Praticar',
                onclick: () => praticarSecao(s.secao_id),
              }),
            ),
          ),
        ),
      );
    }

    // Atualiza contador na aba Banco de Questões
    const linkAba = document.querySelector('#secoes-conta a[href$="/conta/questoes"] .conta-aba-num');
    if (linkAba && typeof resumo.resolvidas === 'number') {
      linkAba.textContent = String(resumo.resolvidas);
    }
  }

  async function sincronizarComServidor() {
    try {
      const resp = await fetch('/api/conta/questoes', {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!resp.ok) return;
      const dados = await resp.json();
      if (Array.isArray(dados.questoes)) {
        const atualizadas = new Map(dados.questoes.map((q) => [q.questao_hash, q]));
        questoes = questoes.map((q) => atualizadas.get(q.questao_hash) || q);
        filtradas = filtradas.map((q) => atualizadas.get(q.questao_hash) || q);
      }
      if (dados.resumo) atualizarDashboard(dados.resumo);
    } catch {
      // Mantém estado local se houver falha transitória de rede.
    }
  }

  function montarFeedback(q, registro, onRefazer) {
    const { escolha, acertou, emBranco, salvoErro } = registro;
    const gabaritoTxt = rotuloResposta(q.gabarito, q.tipo);
    let statusTxt = acertou
      ? `Acerto · Gabarito: ${gabaritoTxt}`
      : emBranco
        ? `Em branco · Gabarito: ${gabaritoTxt}`
        : `Erro (você marcou ${rotuloResposta(escolha, q.tipo)}) · Gabarito: ${gabaritoTxt}`;
    if (!acertou && salvoErro) statusTxt += ' · Salva no Caderno de Erros';

    const urlDisp = `/cf/${encodeURIComponent(q.dispositivo_slug)}${
      q.julgado_id ? `?julgado=${encodeURIComponent(q.julgado_id)}` : ''
    }`;

    const motivoInput = el('input', {
      type: 'text',
      maxlength: '400',
      required: true,
      'aria-label': 'O que está errado na questão?',
      placeholder: 'Descreva brevemente o erro na questão…',
    });
    const btnEnviarReporte = el('button', { type: 'submit', class: 'btn-acao-discreta', text: 'Enviar' });
    const formReporte = el('form', { class: 'treino-reporte', hidden: true }, motivoInput, btnEnviarReporte);
    const btnReportar = el('button', {
      type: 'button',
      class: 'btn-acao-discreta',
      'aria-expanded': 'false',
      text: 'Reportar erro na questão',
      onclick: () => {
        formReporte.hidden = !formReporte.hidden;
        btnReportar.setAttribute('aria-expanded', String(!formReporte.hidden));
        if (!formReporte.hidden) motivoInput.focus();
      },
    });
    formReporte.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      if (!motivoInput.value.trim()) return;
      btnEnviarReporte.disabled = true;
      try {
        await postJson('/api/ia/treinar/reportar', {
          chave_cache: q.chave_cache,
          dispositivo_slug: q.dispositivo_slug,
          julgado_id: q.julgado_id,
          banca: q.banca,
          questao_indice: q.indice,
          motivo: motivoInput.value.trim(),
        });
        formReporte.replaceWith(el('p', { role: 'status', text: 'Reporte enviado. Obrigado.' }));
        btnReportar.hidden = true;
      } catch (erro) {
        btnEnviarReporte.disabled = false;
        motivoInput.setCustomValidity(erro.message);
        motivoInput.reportValidity();
        motivoInput.addEventListener('input', () => motivoInput.setCustomValidity(''), { once: true });
      }
    });

    const acoesFb = el(
      'div',
      { class: 'bq-fb-acoes' },
      indiceAtual < filtradas.length - 1
        ? el('button', {
            type: 'button',
            class: 'btn-proximo-titulo',
            text: 'Próxima questão →',
            onclick: () => {
              indiceAtual += 1;
              renderizarPalco();
            },
          })
        : null,
      el('a', { href: urlDisp, class: 'btn-acao-discreta', text: `Estudar ${q.dispositivo_rotulo} →` }),
      el('button', {
        type: 'button',
        class: 'btn-acao-discreta',
        text: 'Refazer questão',
        onclick: onRefazer,
      }),
      btnReportar,
    );

    return el(
      'div',
      {
        class: 'treino-feedback bq-feedback',
        'data-status': acertou ? 'acerto' : emBranco ? 'branco' : 'erro',
        tabindex: '-1',
      },
      el('p', { class: 'treino-fb-status', role: 'status', text: statusTxt }),
      q.comentario_gabarito ? el('p', { class: 'treino-fb-texto', text: q.comentario_gabarito }) : null,
      q.pegadinha_explorada
        ? el('p', { class: 'treino-fb-meta' }, el('strong', { text: 'Pegadinha: ' }), q.pegadinha_explorada)
        : null,
      q.fundamento_oficial
        ? el('p', { class: 'treino-fb-meta' }, el('strong', { text: 'Fundamento: ' }), q.fundamento_oficial)
        : null,
      acoesFb,
      formReporte,
    );
  }

  function renderizarPalco() {
    if (!palcoEl) return;
    if (!filtradas.length) {
      palcoEl.hidden = true;
      return;
    }
    palcoEl.hidden = false;
    const q = filtradas[indiceAtual];
    const jaRespondida = respostasSessao.get(q.questao_hash) || null;
    let escolhaAtual = jaRespondida ? jaRespondida.escolha : '';

    const barraProgresso = el('progress', {
      class: 'bq-barra bq-sessao-barra',
      value: indiceAtual + 1,
      max: filtradas.length,
      'aria-label': `Questão ${indiceAtual + 1} de ${filtradas.length}`,
    });

    const navTopo = el(
      'div',
      { class: 'bq-sessao-topo' },
      el(
        'div',
        { class: 'bq-sessao-passo' },
        el('strong', { text: `Questão ${indiceAtual + 1} de ${filtradas.length}` }),
        barraProgresso,
      ),
      el(
        'div',
        { class: 'bq-sessao-nav' },
        el('button', {
          type: 'button',
          class: 'btn-acao-discreta',
          disabled: indiceAtual <= 0,
          text: '← Anterior',
          onclick: () => {
            if (indiceAtual > 0) {
              indiceAtual -= 1;
              renderizarPalco();
            }
          },
        }),
        el('button', {
          type: 'button',
          class: 'btn-acao-discreta',
          disabled: indiceAtual >= filtradas.length - 1,
          text: 'Próxima →',
          onclick: () => {
            if (indiceAtual < filtradas.length - 1) {
              indiceAtual += 1;
              renderizarPalco();
            }
          },
        }),
      ),
    );

    const urlDisp = `/cf/${encodeURIComponent(q.dispositivo_slug)}${
      q.julgado_id ? `?julgado=${encodeURIComponent(q.julgado_id)}` : ''
    }`;
    const cabeca = el(
      'header',
      { class: 'bq-card-cabeca' },
      el(
        'div',
        { class: 'bq-card-tags' },
        el('span', { class: 'bq-tag-banca', text: q.banca_rotulo }),
        el('a', { class: 'bq-tag-disp', href: urlDisp, text: q.dispositivo_rotulo }),
        el('span', { class: 'bq-tag-secao', text: q.secao_curto }),
      ),
      el(
        'div',
        { class: 'bq-card-estado' },
        el('span', {
          class: 'bq-selo-situacao',
          'data-situacao': q.situacao,
          text: ROTULOS_SITUACAO[q.situacao] || q.situacao,
        }),
        q.total_tentativas
          ? el('span', {
              class: 'bq-tentativas-meta',
              text: `${q.total_tentativas} ${q.total_tentativas === 1 ? 'tentativa' : 'tentativas'}`,
            })
          : null,
      ),
    );

    const opcoesWrap = el('div', { class: 'treino-opcoes bq-opcoes' });
    const btnConfirmar = el('button', {
      type: 'button',
      class: 'btn-proximo-titulo bq-btn-confirmar',
      disabled: !escolhaAtual || Boolean(jaRespondida),
      hidden: Boolean(jaRespondida),
      text: 'Confirmar resposta',
    });

    const selecionar = (valor, btnClicado) => {
      if (jaRespondida) return;
      escolhaAtual = valor;
      btnConfirmar.disabled = false;
      opcoesWrap.querySelectorAll('.btn-treino-opcao').forEach((b) => {
        b.setAttribute('aria-pressed', b === btnClicado ? 'true' : 'false');
        b.classList.toggle('selecionada', b === btnClicado);
      });
    };

    const opcoesLista =
      q.tipo === 'certo_errado'
        ? [
            { valor: 'C', rotulo: 'Certo', texto: '' },
            { valor: 'E', rotulo: 'Errado', texto: '' },
            { valor: RESPOSTA_BRANCO, rotulo: 'Deixar em branco', texto: '' },
          ]
        : (q.alternativas || []).map((a) => ({
            valor: a.letra,
            rotulo: `${a.letra}) `,
            texto: a.texto,
            justificativa: a.justificativa_curta || '',
          }));

    opcoesLista.forEach((op) => {
      const ehBranco = op.valor === RESPOSTA_BRANCO;
      const classes =
        q.tipo === 'certo_errado'
          ? `btn-acao-discreta btn-treino-opcao${ehBranco ? ' btn-treino-branco' : ''}`
          : 'btn-treino-opcao btn-treino-alt';
      const btn = el(
        'button',
        {
          type: 'button',
          class: classes,
          'aria-pressed': escolhaAtual === op.valor ? 'true' : 'false',
          'data-valor': op.valor,
          disabled: Boolean(jaRespondida),
          onclick: (ev) => selecionar(op.valor, ev.currentTarget),
        },
        q.tipo === 'certo_errado'
          ? op.rotulo
          : [el('strong', { text: op.rotulo }), document.createTextNode(op.texto)],
      );
      if (jaRespondida) {
        if (op.valor === q.gabarito) {
          btn.classList.add('correta');
          btn.append(el('span', { class: 'treino-marca', text: ' ✓ Gabarito' }));
        } else if (op.valor === jaRespondida.escolha && op.valor !== RESPOSTA_BRANCO) {
          btn.classList.add('incorreta');
          btn.append(el('span', { class: 'treino-marca', text: ' ✗ Sua resposta' }));
        }
        if (op.justificativa) {
          btn.append(el('span', { class: 'treino-alt-justificativa', text: op.justificativa }));
        }
      }
      opcoesWrap.append(btn);
    });

    const feedbackSlot = el('div', { class: 'bq-feedback-slot' });
    const refazer = () => {
      respostasSessao.delete(q.questao_hash);
      renderizarPalco();
    };
    if (jaRespondida) {
      feedbackSlot.append(montarFeedback(q, jaRespondida, refazer));
    }

    btnConfirmar.addEventListener('click', async () => {
      if (!escolhaAtual) return;
      btnConfirmar.disabled = true;
      btnConfirmar.textContent = 'Registrando…';
      const emBranco = escolhaAtual === RESPOSTA_BRANCO;
      const acertou = escolhaAtual === q.gabarito;
      let salvoErro = false;
      try {
        const resp = await postJson('/api/conta/treino/responder', {
          tentativa_id: crypto.randomUUID(),
          chave_cache: q.chave_cache,
          dispositivo_slug: q.dispositivo_slug,
          julgado_id: q.julgado_id,
          banca: q.banca,
          questao_hash: q.questao_hash,
          enunciado: q.enunciado,
          alternativas: q.alternativas || [],
          resposta_usuario: escolhaAtual,
          gabarito: q.gabarito,
          comentario: q.comentario_gabarito,
          pegadinha: q.pegadinha_explorada,
          erro_causal: q.erro_causal_tipico || 'regra_desconhecida',
        });
        salvoErro = Boolean(resp.erro_registrado?.id);
        q.situacao = acertou ? 'acerto' : emBranco ? 'branco' : 'erro';
        q.total_tentativas = (q.total_tentativas || 0) + 1;
        respostasSessao.set(q.questao_hash, { escolha: escolhaAtual, acertou, emBranco, salvoErro });
        renderizarPalco();
        const fb = palcoEl.querySelector('.bq-feedback');
        if (fb) fb.focus({ preventScroll: true });
        anunciar(acertou ? 'Resposta correta registrada.' : 'Resposta registrada e enviada ao Caderno de Erros.');
        await sincronizarComServidor();
      } catch (erro) {
        btnConfirmar.disabled = false;
        btnConfirmar.textContent = 'Confirmar resposta';
        feedbackSlot.replaceChildren(
          el('p', { class: 'revisao-alerta erro', role: 'alert', text: erro.message }),
        );
      }
    });

    const cartao = el(
      'article',
      { class: 'bq-cartao', 'data-questao-hash': q.questao_hash },
      cabeca,
      el('p', { class: 'bq-enunciado', text: q.enunciado }),
      opcoesWrap,
      el('div', { class: 'bq-acoes-questao' }, btnConfirmar),
      feedbackSlot,
    );

    palcoEl.replaceChildren(navTopo, cartao);
  }

  function renderizarLista() {
    if (!listaWrapEl || !listaEl) return;
    if (!filtradas.length) {
      listaWrapEl.hidden = true;
      return;
    }
    listaWrapEl.hidden = false;
    listaEl.replaceChildren(
      ...filtradas.map((q, idx) =>
        el(
          'li',
          { class: 'bq-lista-item' },
          el(
            'div',
            { class: 'bq-lista-topo' },
            el('span', { class: 'bq-tag-banca', text: q.banca_rotulo }),
            el('span', { class: 'bq-tag-secao', text: `${q.secao_curto} · ${q.dispositivo_rotulo}` }),
            el('span', {
              class: 'bq-selo-situacao',
              'data-situacao': q.situacao,
              text: ROTULOS_SITUACAO[q.situacao] || q.situacao,
            }),
          ),
          el('p', { class: 'bq-lista-enunciado', text: q.enunciado }),
          el(
            'div',
            { class: 'bq-lista-rodape' },
            el('span', {
              class: 'bq-tentativas-meta',
              text: q.total_tentativas
                ? `${q.total_tentativas} ${q.total_tentativas === 1 ? 'tentativa' : 'tentativas'} · ${q.total_acertos} ${q.total_acertos === 1 ? 'acerto' : 'acertos'}`
                : 'Ainda não respondida',
            }),
            el('button', {
              type: 'button',
              class: 'btn-acao-discreta',
              text: q.situacao === 'inedita' ? 'Resolver agora' : 'Refazer questão',
              onclick: () => {
                indiceAtual = idx;
                respostasSessao.delete(q.questao_hash);
                atualizarModo('estudo');
                palcoEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
              },
            }),
          ),
        ),
      ),
    );
  }

  function renderizarExplorador() {
    const vazio = filtradas.length === 0;
    if (semResultadoEl) semResultadoEl.hidden = !vazio;
    if (vazio) {
      if (palcoEl) palcoEl.hidden = true;
      if (listaWrapEl) listaWrapEl.hidden = true;
      return;
    }
    if (modo === 'estudo') {
      if (listaWrapEl) listaWrapEl.hidden = true;
      renderizarPalco();
    } else {
      if (palcoEl) palcoEl.hidden = true;
      renderizarLista();
    }
  }

  function limparFiltros() {
    filtros.q = '';
    filtros.secao_id = '';
    filtros.banca = '';
    filtros.situacao = '';
    indiceAtual = 0;
    filtrarQuestoes();
    anunciar('Filtros limpos.');
  }

  function alternarFiltroBanca(banca) {
    filtros.banca = filtros.banca === banca ? '' : banca;
    indiceAtual = 0;
    filtrarQuestoes();
    if (exploradorEl) exploradorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function praticarSecao(secaoId) {
    filtros.secao_id = secaoId;
    filtros.banca = '';
    filtros.situacao = '';
    indiceAtual = 0;
    modo = 'estudo';
    if (btnModoEstudo) btnModoEstudo.setAttribute('aria-pressed', 'true');
    if (btnModoLista) btnModoLista.setAttribute('aria-pressed', 'false');
    filtrarQuestoes();
    if (exploradorEl) exploradorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  // Liga controles de filtro e dashboard
  if (inputBusca) {
    inputBusca.addEventListener('input', () => {
      filtros.q = inputBusca.value;
      indiceAtual = 0;
      filtrarQuestoes();
    });
  }
  if (selectSecao) {
    selectSecao.addEventListener('change', () => {
      filtros.secao_id = selectSecao.value;
      indiceAtual = 0;
      filtrarQuestoes();
    });
  }
  if (selectBanca) {
    selectBanca.addEventListener('change', () => {
      filtros.banca = selectBanca.value;
      indiceAtual = 0;
      filtrarQuestoes();
    });
  }
  if (selectSituacao) {
    selectSituacao.addEventListener('change', () => {
      filtros.situacao = selectSituacao.value;
      indiceAtual = 0;
      filtrarQuestoes();
    });
  }
  if (btnLimpar) btnLimpar.addEventListener('click', limparFiltros);
  if (btnResetarVazio) btnResetarVazio.addEventListener('click', limparFiltros);
  if (btnModoEstudo) btnModoEstudo.addEventListener('click', () => atualizarModo('estudo'));
  if (btnModoLista) btnModoLista.addEventListener('click', () => atualizarModo('lista'));

  if (btnIniciarFoco) {
    btnIniciarFoco.addEventListener('click', () => {
      filtros.q = '';
      filtros.banca = '';
      filtros.secao_id = '';
      filtros.situacao = resumo.para_revisar ? 'erro' : resumo.ineditas ? 'inedita' : '';
      indiceAtual = 0;
      modo = 'estudo';
      if (btnModoEstudo) btnModoEstudo.setAttribute('aria-pressed', 'true');
      if (btnModoLista) btnModoLista.setAttribute('aria-pressed', 'false');
      filtrarQuestoes();
      if (exploradorEl) exploradorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
  }

  if (btnAtencao) {
    btnAtencao.addEventListener('click', () => {
      filtros.q = '';
      filtros.banca = btnAtencao.dataset.filtroBanca || '';
      filtros.secao_id = btnAtencao.dataset.filtroSecao || '';
      filtros.situacao = btnAtencao.dataset.filtroSituacao || '';
      indiceAtual = 0;
      modo = 'estudo';
      if (btnModoEstudo) btnModoEstudo.setAttribute('aria-pressed', 'true');
      if (btnModoLista) btnModoLista.setAttribute('aria-pressed', 'false');
      filtrarQuestoes();
      if (exploradorEl) exploradorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
  }

  document.querySelectorAll('.bq-banca-item[data-bq-banca]').forEach((btn) => {
    btn.addEventListener('click', () => alternarFiltroBanca(btn.dataset.bqBanca));
  });
  document.querySelectorAll('.bq-btn-praticar-secao[data-bq-secao]').forEach((btn) => {
    btn.addEventListener('click', () => praticarSecao(btn.dataset.bqSecao));
  });

  // Renderização inicial
  filtrarQuestoes();
})();
