(() => {
  'use strict';

  const leitor = document.getElementById('leitor-cf');
  if (!leitor) return;

  const BANCAS = [
    { id: 'cebraspe', rotulo: 'Cebraspe (C/E)' },
    { id: 'fgv', rotulo: 'FGV (Caso)' },
    { id: 'fcc', rotulo: 'FCC' },
    { id: 'vunesp', rotulo: 'Vunesp' },
  ];

  const CHAVE_BANCA = 'cf_banca_treino';
  const Mesa = window.CFMesa;

  let sessaoCache = null;

  async function obterSessao() {
    if (sessaoCache !== null) return sessaoCache;
    try {
      const resp = await fetch('/api/conta/me', {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!resp.ok) return { autenticado: false, csrf_token: '' };
      sessaoCache = await resp.json();
      return sessaoCache;
    } catch {
      return { autenticado: false, csrf_token: '' };
    }
  }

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

  async function postJson(url, corpo) {
    const sessao = await obterSessao();
    if (!sessao.autenticado) {
      const err = new Error('Entre ou crie sua conta gratuita para usar este recurso de IA.');
      err.requerLogin = true;
      throw err;
    }
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': sessao.csrf_token || '',
      },
      body: JSON.stringify(corpo),
    });
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(dados.erro || 'Não foi possível concluir a operação.');
      err.dados = dados;
      throw err;
    }
    return dados;
  }

  function renderizarAviso(container, msg, { linkHref = null, linkTexto = null } = {}) {
    container.replaceChildren(
      el(
        'div',
        { class: 'ia-bloco-aviso', role: 'status' },
        el('p', { text: msg }),
        linkHref ? el('a', { href: linkHref, class: 'btn-acao-discreta', text: linkTexto || 'Ver planos →' }) : null,
      ),
    );
  }

  const RESPOSTA_BRANCO = 'BRANCO';
  const ROTULOS_RESPOSTA = { C: 'Certo', E: 'Errado', BRANCO: 'Em branco' };

  function rotuloResposta(valor, tipo) {
    if (valor === RESPOSTA_BRANCO || tipo === 'certo_errado') return ROTULOS_RESPOSTA[valor] || valor;
    return valor;
  }

  function textoPlacar({ certas, erradas, brancos }) {
    const liquido = certas - erradas;
    const sinal = liquido > 0 ? '+' : '';
    return `Saldo líquido (Cebraspe): ${sinal}${liquido} · ${certas} certa(s), ${erradas} errada(s), ${brancos} em branco`;
  }

  function renderizarBateria(container, dados, { dispositivoSlug, julgadoId }) {
    const bateria = dados.bateria;
    const chaveCache = dados.chave_cache || '';
    const uso = dados.uso_treino;
    const saldoTxt = uso
      ? `Treinos no mês: ${uso.consumidos} de ${uso.limite} · Restam ${uso.restantes} · Renova em ${uso.reseta_em_br}`
      : '';

    const ehCebraspe = (bateria.questoes || []).some((q) => q.tipo === 'certo_errado');
    const placar = { certas: 0, erradas: 0, brancos: 0 };
    const placarEl = ehCebraspe
      ? el('p', { class: 'treino-placar', 'aria-live': 'polite', text: textoPlacar(placar) })
      : null;

    const lista = el('ol', { class: 'treino-lista-questoes' });
    (bateria.questoes || []).forEach((q, idx) => {
      let escolhaAtual = '';
      const feedbackEl = el('div', { class: 'treino-feedback', tabindex: '-1', hidden: true });
      const opcoesWrap = el('div', { class: 'treino-opcoes' });

      const selecionar = (valor, btnClicado) => {
        escolhaAtual = valor;
        opcoesWrap.querySelectorAll('.btn-treino-opcao').forEach((b) => {
          b.setAttribute('aria-pressed', b === btnClicado ? 'true' : 'false');
          b.classList.toggle('selecionada', b === btnClicado);
        });
      };

      if (q.tipo === 'certo_errado') {
        for (const [val, rot] of [['C', 'Certo'], ['E', 'Errado'], [RESPOSTA_BRANCO, 'Deixar em branco']]) {
          const btn = el('button', {
            type: 'button',
            class: `btn-acao-discreta btn-treino-opcao${val === RESPOSTA_BRANCO ? ' btn-treino-branco' : ''}`,
            'aria-pressed': 'false',
            'data-valor': val,
            text: rot,
            onclick: (ev) => selecionar(val, ev.currentTarget),
          });
          opcoesWrap.append(btn);
        }
      } else {
        for (const alt of q.alternativas || []) {
          const btn = el('button', {
            type: 'button',
            class: 'btn-treino-opcao btn-treino-alt',
            'aria-pressed': 'false',
            'data-valor': alt.letra,
            onclick: (ev) => selecionar(alt.letra, ev.currentTarget),
          }, el('strong', { text: `${alt.letra}) ` }), alt.texto);
          opcoesWrap.append(btn);
        }
      }

      const marcarCorrecao = () => {
        opcoesWrap.querySelectorAll('.btn-treino-opcao').forEach((b) => {
          const valor = b.dataset.valor;
          b.disabled = true;
          if (valor === q.gabarito) {
            b.classList.add('correta');
            b.append(el('span', { class: 'treino-marca', text: ' ✓ Gabarito' }));
          } else if (valor === escolhaAtual && valor !== RESPOSTA_BRANCO) {
            b.classList.add('incorreta');
            b.append(el('span', { class: 'treino-marca', text: ' ✗ Sua resposta' }));
          }
          const alt = (q.alternativas || []).find((a) => a.letra === valor);
          if (alt?.justificativa_curta) {
            b.append(el('span', { class: 'treino-alt-justificativa', text: alt.justificativa_curta }));
          }
        });
      };

      const btnConfirmar = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-principal btn-treino-confirmar',
        text: 'Confirmar resposta',
        onclick: async () => {
          if (!escolhaAtual) return;
          btnConfirmar.disabled = true;
          const emBranco = escolhaAtual === RESPOSTA_BRANCO;
          const acertou = escolhaAtual === q.gabarito;
          feedbackEl.hidden = false;
          feedbackEl.dataset.status = acertou ? 'acerto' : emBranco ? 'branco' : 'erro';
          if (placarEl) {
            if (acertou) placar.certas += 1;
            else if (emBranco) placar.brancos += 1;
            else placar.erradas += 1;
            placarEl.textContent = textoPlacar(placar);
          }

          const gabaritoTxt = rotuloResposta(q.gabarito, q.tipo);
          const statusTxt = acertou
            ? `Acerto · Gabarito: ${gabaritoTxt}`
            : emBranco
              ? `Em branco · Gabarito: ${gabaritoTxt}`
              : `Erro (você marcou ${rotuloResposta(escolhaAtual, q.tipo)}) · Gabarito: ${gabaritoTxt}`;

          const motivo = el('input', {
            type: 'text',
            maxlength: '400',
            required: true,
            'aria-label': 'O que está errado na questão?',
            placeholder: 'O que está errado na questão?',
          });
          const enviarReporte = el('button', {
            type: 'submit',
            class: 'btn-acao-discreta',
            text: 'Enviar',
          });
          const formReporte = el('form', { class: 'treino-reporte', hidden: true }, motivo, enviarReporte);
          const btnReportar = el('button', {
            type: 'button',
            class: 'btn-acao-discreta btn-reportar-questao',
            'aria-expanded': 'false',
            text: 'Reportar erro na questão',
            onclick: () => {
              formReporte.hidden = !formReporte.hidden;
              btnReportar.setAttribute('aria-expanded', String(!formReporte.hidden));
              if (!formReporte.hidden) motivo.focus();
            },
          });
          formReporte.addEventListener('submit', async (ev) => {
            ev.preventDefault();
            if (!motivo.value.trim()) return;
            enviarReporte.disabled = true;
            try {
              await postJson('/api/ia/treinar/reportar', {
                chave_cache: chaveCache,
                dispositivo_slug: dispositivoSlug,
                julgado_id: julgadoId,
                banca: bateria.banca,
                questao_indice: idx,
                motivo: motivo.value.trim(),
              });
              formReporte.replaceWith(el('p', { role: 'status', text: 'Reporte enviado. Obrigado.' }));
              btnReportar.hidden = true;
            } catch (erro) {
              enviarReporte.disabled = false;
              enviarReporte.textContent = 'Tentar de novo';
              motivo.setCustomValidity(erro.message);
              motivo.reportValidity();
              motivo.addEventListener('input', () => motivo.setCustomValidity(''), { once: true });
            }
          });

          feedbackEl.replaceChildren(
            el('p', { class: 'treino-fb-status', text: statusTxt }),
            el('p', { class: 'treino-fb-texto', text: q.comentario_gabarito || '' }),
            q.pegadinha_explorada
              ? el('p', { class: 'treino-fb-meta' }, el('strong', { text: 'Pegadinha: ' }), q.pegadinha_explorada)
              : null,
            q.fundamento_oficial
              ? el('p', { class: 'treino-fb-meta' }, el('strong', { text: 'Fundamento: ' }), q.fundamento_oficial)
              : null,
            el('div', { class: 'treino-fb-acoes' }, btnReportar, formReporte),
          );

          marcarCorrecao();
          // Os botões da questão foram desligados: o foco segue para a correção, não para o topo.
          feedbackEl.focus({ preventScroll: true });
          feedbackEl.scrollIntoView({ behavior: 'instant', block: 'nearest' });
          const resposta = {
              tentativa_id: crypto.randomUUID(),
              chave_cache: chaveCache,
              dispositivo_slug: dispositivoSlug,
              julgado_id: julgadoId,
              banca: bateria.banca,
              questao_hash: q.questao_hash,
              enunciado: q.enunciado,
              alternativas: q.alternativas || [],
              resposta_usuario: escolhaAtual,
              gabarito: q.gabarito,
              comentario: q.comentario_gabarito,
              pegadinha: q.pegadinha_explorada,
              erro_causal: q.erro_causal_tipico || 'regra_desconhecida',
          };
          const status = feedbackEl.querySelector('.treino-fb-status');
          status.setAttribute('role', 'status');
          const repetir = el('button', {
            type: 'button', class: 'btn-acao-discreta', text: 'Tentar novamente',
            onclick: registrar, hidden: true,
          });
          feedbackEl.append(repetir);
          async function registrar() {
            repetir.hidden = true;
            status.textContent = statusTxt;
            try {
              const dados = await postJson('/api/conta/treino/responder', resposta);
              if (!acertou) {
                if (!dados.erro_registrado?.id) throw new Error('Sem confirmação');
                status.textContent += ' · Salva no Caderno de Erros';
              }
            } catch {
              status.textContent += ' · Não foi possível confirmar o registro.';
              repetir.hidden = false;
            }
          }
          await registrar();
        },
      });

      lista.append(
        el(
          'li',
          { class: 'treino-questao-item' },
          el('p', { class: 'treino-questao-enunciado', text: `${idx + 1}. ${q.enunciado}` }),
          opcoesWrap,
          el('div', { class: 'treino-questao-acoes' }, btnConfirmar),
          feedbackEl,
        ),
      );
    });

    const box = el(
      'section',
      { class: 'treino-bloco-ia', tabindex: '-1', 'aria-label': `Treino ${bateria.banca_rotulo}` },
      el(
        'header',
        { class: 'treino-bloco-topo' },
        el('span', { class: 'badge-cat ia-desbloqueada', text: `IA · Treino · ${bateria.banca_rotulo}` }),
        el('p', { class: 'treino-foco-resumo', text: bateria.foco_resumido || '' }),
        placarEl,
      ),
      ...(bateria.avisos || []).map((av) => el('p', { class: 'tl-divergencia', text: av })),
      lista,
      el(
        'footer',
        { class: 'ia-rodape-transparencia' },
        el('p', { text: bateria.limites_da_fonte || '' }),
        saldoTxt ? el('p', { class: 'ia-barra-saldo', text: saldoTxt }) : null,
      ),
    );
    container.replaceChildren(box);
  }

  function renderizarPanorama(container, dados) {
    const pan = dados.panorama;
    const uso = dados.uso_panorama;
    const saldoTxt = uso
      ? `Panoramas no mês: ${uso.consumidos} de ${uso.limite} · Restam ${uso.restantes}`
      : '';
    const listaPrec = el(
      'ul',
      { class: 'panorama-lista' },
      ...(pan.precedentes_obrigatorios || []).map((p) =>
        el('li', {}, el('strong', { text: `${p.titulo}: ` }), p.resumo_curto),
      ),
    );
    const listaCobrados = el(
      'ul',
      { class: 'panorama-lista' },
      ...(pan.pontos_mais_cobrados || []).map((pt) => el('li', { text: pt })),
    );
    container.replaceChildren(
      el(
        'section',
        { class: 'panorama-bloco-ia', 'aria-label': `Panorama STF de ${pan.dispositivo_rotulo}` },
        el(
          'header',
          { class: 'treino-bloco-topo' },
          el('span', { class: 'badge-cat ia-desbloqueada', text: 'IA · Panorama STF' }),
          el('strong', { text: `${pan.dispositivo_rotulo} (${pan.total_julgados_analisados} precedentes)` }),
        ),
        el('div', { class: 'ia-secao' }, el('h4', { text: 'Entendimento atual dominante' }), el('p', { text: pan.entendimento_atual_dominante })),
        el('div', { class: 'ia-secao' }, el('h4', { text: 'Evolução e impacto de Emendas Constitucionais' }), el('p', { text: pan.evolucao_e_impacto_ec })),
        el('div', { class: 'ia-secao' }, el('h4', { text: 'Precedentes obrigatórios' }), listaPrec),
        el('div', { class: 'ia-secao' }, el('h4', { text: 'Pontos mais cobrados em prova' }), listaCobrados),
        el(
          'footer',
          { class: 'ia-rodape-transparencia' },
          el('p', { text: pan.limites_da_fonte || '' }),
          saldoTxt ? el('p', { class: 'ia-barra-saldo', text: saldoTxt }) : null,
        ),
      ),
    );
  }

  function avisarErro(container, err) {
    if (err.requerLogin) {
      renderizarAviso(container, err.message, {
        linkHref: `/entrar?proximo=${encodeURIComponent(window.location.pathname + window.location.search)}`,
        linkTexto: 'Entrar ou criar conta gratuita →',
      });
    } else {
      renderizarAviso(container, err.message, {
        linkHref: err.dados?.requer_pro ? '/planos' : null,
        linkTexto: 'Conhecer o Plano Pro →',
      });
    }
  }

  function bancaPreferida() {
    try {
      return window.localStorage.getItem(CHAVE_BANCA);
    } catch {
      return null;
    }
  }

  // --- Aba Treinar da mesa de estudo ---

  function opcoesDeJulgado(bloco) {
    return Array.from(bloco.querySelectorAll('.tl-card[data-julgado-id]'), (card) => ({
      valor: card.dataset.julgadoId,
      titulo: card.querySelector('.tl-card-titulo')?.textContent || card.dataset.julgadoId,
      ano: card.closest('.tl-grupo-ano')?.querySelector('.tl-ano-label')?.textContent || '',
      origem: Mesa.origemDoCartao(card),
    }));
  }

  function atualizarSeletor(bloco, escolhido = null) {
    const seletor = bloco.querySelector('.treino-julgado');
    if (!seletor) return;
    const opcoes = opcoesDeJulgado(bloco);
    const atual = escolhido || seletor.value;
    seletor.replaceChildren(
      ...opcoes.map((o) =>
        el('option', { value: o.valor, text: `${o.titulo}${o.ano ? ` · ${o.ano}` : ''}` }),
      ),
    );
    if (opcoes.some((o) => o.valor === atual)) seletor.value = atual;
    bloco.querySelector('.treino-escolha').hidden = !opcoes.length;
    const vazio = bloco.querySelector('.treino-sem-julgado');
    vazio.hidden = opcoes.length > 0;
    vazio.textContent = bloco.querySelector('.tl-carregando')
      ? 'Carregando os julgados…'
      : 'As questões partem de um julgado, e não há nenhum na lista atual deste dispositivo.';
  }

  async function gerarBateria(bloco, banca) {
    const seletor = bloco.querySelector('.treino-julgado');
    const area = bloco.querySelector('.mesa-treino > .treino-area-inline');
    const opcao = opcoesDeJulgado(bloco).find((o) => o.valor === seletor.value);
    if (!opcao || area.getAttribute('aria-busy') === 'true') return;
    try {
      window.localStorage.setItem(CHAVE_BANCA, banca.id);
    } catch { /* noop */ }
    bloco.querySelectorAll('.btn-banca-opcao').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.banca === banca.id));
    });
    area.hidden = false;
    area.setAttribute('aria-busy', 'true');
    renderizarAviso(area, `Preparando questões no estilo ${banca.rotulo}…`);
    try {
      const dados = await postJson('/api/ia/treinar', {
        dispositivo_id: opcao.origem.id,
        julgado_id: opcao.valor,
        banca: banca.id,
      });
      renderizarBateria(area, dados, {
        dispositivoSlug: opcao.origem.slug,
        julgadoId: opcao.valor,
      });
      if (bloco.querySelector('.btn-banca-opcao') && bloco.contains(document.activeElement)) {
        area.querySelector('.treino-bloco-ia')?.focus({ preventScroll: true });
      }
    } catch (err) {
      avisarErro(area, err);
    } finally {
      area.removeAttribute('aria-busy');
    }
  }

  async function carregarErros(bloco) {
    const secao = bloco.querySelector('.treino-erros');
    const slug = bloco.dataset.dispositivoSlug || '';
    const escopo = Mesa.mesaDe(bloco).dataset.escopo;
    const sessao = await obterSessao();
    if (!sessao.autenticado) return;
    try {
      const params = new URLSearchParams({ dispositivo_slug: slug, escopo });
      const resp = await fetch(`/api/conta/treino/erros?${params}`, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const { erros } = await resp.json();
      if (!secao.isConnected || Mesa.mesaDe(bloco)?.dataset.escopo !== escopo) return;
      const titulo = escopo === 'artigo' ? 'Questões que você errou neste artigo' : 'Questões que você errou aqui';
      const pendentes = erros.filter((e) => e.status === 'pendente');
      secao.replaceChildren(
        el('h3', { class: 'mesa-rotulo', text: titulo }),
        pendentes.length
          ? el(
              'ul',
              { class: 'treino-erros-lista' },
              ...pendentes.map((e) =>
                el(
                  'li',
                  {},
                  el('p', { class: 'treino-erro-enunciado', text: e.enunciado }),
                  el('p', {
                    class: 'treino-erro-meta',
                    text: [e.banca.toUpperCase(), escopo === 'artigo' ? e.dispositivo_rotulo : null, e.causa]
                      .filter(Boolean)
                      .join(' · '),
                  }),
                  el('a', {
                    class: 'btn-acao-discreta',
                    href: `/conta/erros#${encodeURIComponent(e.id)}`,
                    text: 'Refazer',
                    'aria-label': `Refazer: ${e.enunciado.slice(0, 80)}`,
                  }),
                ),
              ),
            )
          : el('p', { class: 'mesa-vazio', text: 'Nenhuma questão pendente no Caderno de Erros.' }),
      );
      Mesa.contagem(bloco, 'treinar', pendentes.length);
    } catch {
      secao.replaceChildren(
        el('p', { class: 'mesa-vazio', text: 'Não foi possível carregar os seus erros agora.' }),
      );
    }
  }

  function prepararTreinar(bloco) {
    const painel = Mesa.painelDe(bloco, 'treinar');
    if (!painel) return;
    if (!painel.querySelector('.mesa-treino')) {
      const preferida = bancaPreferida();
      painel.replaceChildren(
        el(
          'div',
          { class: 'mesa-treino' },
          el('p', { class: 'mesa-vazio treino-sem-julgado', hidden: true }),
          el(
            'div',
            { class: 'treino-escolha' },
            el(
              'label',
              { class: 'treino-campo' },
              el('span', { class: 'mesa-rotulo', text: 'Julgado' }),
              el('select', { class: 'treino-julgado' }),
            ),
            el(
              'div',
              { class: 'treino-seletor-banca', role: 'group', 'aria-label': 'Gerar questões no estilo da banca' },
              el('span', { class: 'mesa-rotulo', 'aria-hidden': 'true', text: 'Gerar questões no estilo' }),
              ...BANCAS.map((b) =>
                el('button', {
                  type: 'button',
                  class: 'btn-banca-opcao',
                  'data-banca': b.id,
                  'aria-pressed': String(b.id === preferida),
                  text: b.rotulo,
                  onclick: () => gerarBateria(bloco, b),
                }),
              ),
            ),
          ),
          el('div', { class: 'treino-area-inline', hidden: true }),
          el('section', { class: 'treino-erros' }),
        ),
      );
    }
    atualizarSeletor(bloco);
    carregarErros(bloco);
  }

  function treinarJulgado(card) {
    const bloco = card.closest('.cf-bloco');
    Mesa.ativarAba(bloco, 'treinar');
    atualizarSeletor(bloco, card.dataset.julgadoId);
    // Questões de outro julgado não podem ficar sob o nome deste.
    const area = bloco.querySelector('.mesa-treino > .treino-area-inline');
    area.replaceChildren();
    area.hidden = true;
    Mesa.painelDe(bloco, 'treinar').scrollIntoView({ behavior: 'instant', block: 'nearest' });
    const alvo = bloco.querySelector('.btn-banca-opcao[aria-pressed="true"], .btn-banca-opcao');
    alvo?.focus({ preventScroll: true });
  }

  function injetarTreinoNasFichas() {
    leitor.querySelectorAll('.tl-card .tl-ficha').forEach((ficha) => {
      const acoes = ficha.querySelector('.tl-acoes-ficha');
      const card = ficha.closest('.tl-card');
      const julgId = card?.dataset.julgadoId || '';
      if (!acoes || !julgId || acoes.querySelector('.btn-treinar-julgado')) return;
      const origem = Mesa.origemDoCartao(card);
      const areaFlashcards = el('div', { class: 'treino-area-inline', hidden: true });

      const btnFlashcards = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-gerar-flashcards',
        text: 'Gerar flashcards',
        onclick: async () => {
          areaFlashcards.hidden = false;
          renderizarAviso(areaFlashcards, 'Gerando flashcards a partir do julgado e dos seus grifos…');
          try {
            const dados = await postJson('/api/ia/flashcards', {
              dispositivo_id: origem.id,
              julgado_id: julgId,
              usar_grifos: true,
            });
            const qtd = (dados.cards || []).length;
            renderizarAviso(
              areaFlashcards,
              `${qtd} flashcard${qtd === 1 ? '' : 's'} salvo${qtd === 1 ? '' : 's'} na sua fila de revisão espaçada.`,
              { linkHref: '/conta/revisao-flashcards', linkTexto: 'Abrir fila de flashcards →' },
            );
          } catch (err) {
            avisarErro(areaFlashcards, err);
          }
        },
      });
      acoes.prepend(
        el('button', {
          type: 'button',
          class: 'btn-acao-discreta btn-principal btn-treinar-julgado',
          text: 'Treinar',
          onclick: () => treinarJulgado(card),
        }),
      );
      acoes.append(btnFlashcards);
      ficha.append(areaFlashcards);
    });
  }

  function injetarPanoramaNasTimelines() {
    leitor.querySelectorAll('.inline-tl').forEach((tl) => {
      const topoAcoes = tl.querySelector('.inline-tl-topo-acoes');
      if (!topoAcoes || topoAcoes.querySelector('.btn-panorama-stf')) return;
      const dispBloco = tl.closest('[data-dispositivo-id]');
      if (!dispBloco) return;
      const total = Number(dispBloco.dataset.totalJulgados || '0');
      // O panorama é gerado por dispositivo; no artigo completo ele não corresponderia à lista.
      if (total < 2 || tl.dataset.escopo === 'artigo') return;

      const dispId = dispBloco.dataset.dispositivoId || '';
      const areaPanorama = el('div', { class: 'panorama-area-inline', hidden: true });
      const corpo = tl.querySelector('.inline-tl-corpo');
      if (corpo) corpo.before(areaPanorama);

      const btnPanorama = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-panorama-stf',
        text: 'Panorama STF',
        onclick: async () => {
          if (!areaPanorama.hidden && areaPanorama.dataset.carregado === '1') {
            areaPanorama.hidden = true;
            return;
          }
          areaPanorama.hidden = false;
          renderizarAviso(areaPanorama, 'Gerando síntese panorâmica do dispositivo…');
          try {
            const dados = await postJson('/api/ia/panorama', { dispositivo_id: dispId });
            renderizarPanorama(areaPanorama, dados);
            areaPanorama.dataset.carregado = '1';
          } catch (err) {
            avisarErro(areaPanorama, err);
          }
        },
      });
      topoAcoes.prepend(btnPanorama);
    });
  }

  function hidratar() {
    if (!Mesa?.CONTAS_ATIVAS) return;
    injetarTreinoNasFichas();
    injetarPanoramaNasTimelines();
  }

  document.addEventListener('cf:mesa-aba', (ev) => {
    if (ev.detail.aba === 'treinar') prepararTreinar(ev.detail.bloco);
  });
  document.addEventListener('cf:mesa-escopo', (ev) => {
    Mesa.painelDe(ev.detail.bloco, 'treinar')?.replaceChildren();
  });
  document.addEventListener('cf:timeline-carregada', (ev) => atualizarSeletor(ev.detail.bloco));

  const obs = new MutationObserver(() => hidratar());
  obs.observe(leitor, { childList: true, subtree: true });
  hidratar();
})();
