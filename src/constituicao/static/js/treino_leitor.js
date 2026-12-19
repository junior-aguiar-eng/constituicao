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
      const feedbackEl = el('div', { class: 'treino-feedback', hidden: true });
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
        class: 'btn-acao-discreta btn-treino-confirmar',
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

          const btnReportar = el('button', {
            type: 'button',
            class: 'btn-acao-discreta btn-reportar-questao',
            text: 'Reportar erro na questão',
            onclick: async () => {
              const motivo = window.prompt('Descreva brevemente o possível erro jurídico ou de gabarito:');
              if (!motivo || !motivo.trim()) return;
              btnReportar.disabled = true;
              try {
                await postJson('/api/ia/treinar/reportar', {
                  chave_cache: chaveCache,
                  dispositivo_slug: dispositivoSlug,
                  julgado_id: julgadoId,
                  banca: bateria.banca,
                  questao_indice: idx,
                  motivo: motivo.trim(),
                });
                btnReportar.textContent = 'Reporte enviado ✓';
              } catch {
                btnReportar.disabled = false;
              }
            },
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
            el('div', { class: 'treino-fb-acoes' }, btnReportar),
          );

          marcarCorrecao();
          const resposta = {
              tentativa_id: crypto.randomUUID(),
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
      { class: 'treino-bloco-ia', 'aria-label': `Treino ${bateria.banca_rotulo}` },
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

  function injetarTreinoNasFichas() {
    leitor.querySelectorAll('.tl-card .tl-ficha').forEach((ficha) => {
      const acoes = ficha.querySelector('.tl-acoes-ficha');
      if (!acoes || acoes.querySelector('.btn-treinar-julgado')) return;
      const card = ficha.closest('.tl-card');
      const dispBloco = ficha.closest('[data-dispositivo-id]');
      if (!card || !dispBloco) return;

      const dispId = dispBloco.dataset.dispositivoId || '';
      const dispSlug = dispBloco.dataset.dispositivoSlug || dispId;
      const julgId = card.dataset.julgadoId || '';
      if (!dispId || !julgId) return;

      const areaTreino = el('div', { class: 'treino-area-inline', hidden: true });
      const seletorBanca = el(
        'div',
        { class: 'treino-seletor-banca', hidden: true },
        el('span', { class: 'treino-seletor-rotulo', text: 'Escolha a banca:' }),
        ...BANCAS.map((b) =>
          el('button', {
            type: 'button',
            class: 'btn-acao-discreta btn-banca-opcao',
            text: b.rotulo,
            onclick: async () => {
              areaTreino.hidden = false;
              renderizarAviso(areaTreino, `Gerando bateria ${b.rotulo}…`);
              try {
                const dados = await postJson('/api/ia/treinar', {
                  dispositivo_id: dispId,
                  julgado_id: julgId,
                  banca: b.id,
                });
                renderizarBateria(areaTreino, dados, {
                  dispositivoSlug: dispSlug,
                  julgadoId: julgId,
                });
              } catch (err) {
                if (err.requerLogin) {
                  renderizarAviso(areaTreino, err.message, {
                    linkHref: `/entrar?proximo=${encodeURIComponent(window.location.pathname)}`,
                    linkTexto: 'Entrar ou criar conta gratuita →',
                  });
                } else {
                  renderizarAviso(areaTreino, err.message, {
                    linkHref: err.dados?.requer_pro ? '/planos' : null,
                    linkTexto: 'Conhecer o Plano Pro →',
                  });
                }
              }
            },
          }),
        ),
      );

      const btnTreinar = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-treinar-julgado',
        text: 'Treinar este julgado',
        'aria-expanded': 'false',
        onclick: () => {
          const abrir = seletorBanca.hidden;
          seletorBanca.hidden = !abrir;
          btnTreinar.setAttribute('aria-expanded', abrir ? 'true' : 'false');
        },
      });

      const btnFlashcards = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-gerar-flashcards',
        text: 'Gerar Flashcards',
        onclick: async () => {
          areaTreino.hidden = false;
          renderizarAviso(areaTreino, 'Gerando flashcards a partir do julgado e dos seus grifos…');
          try {
            const dados = await postJson('/api/ia/flashcards', {
              dispositivo_id: dispId,
              julgado_id: julgId,
              usar_grifos: true,
            });
            const qtd = (dados.cards || []).length;
            renderizarAviso(
              areaTreino,
              `${qtd} flashcard${qtd === 1 ? '' : 's'} salvo${qtd === 1 ? '' : 's'} na sua fila de revisão espaçada (SM-2).`,
              { linkHref: '/conta/revisao-flashcards', linkTexto: 'Abrir fila de Flashcards →' },
            );
          } catch (err) {
            if (err.requerLogin) {
              renderizarAviso(areaTreino, err.message, {
                linkHref: `/entrar?proximo=${encodeURIComponent(window.location.pathname)}`,
                linkTexto: 'Entrar ou criar conta gratuita →',
              });
            } else {
              renderizarAviso(areaTreino, err.message, {
                linkHref: err.dados?.requer_pro ? '/planos' : null,
                linkTexto: 'Conhecer o Plano Pro →',
              });
            }
          }
        },
      });

      acoes.append(btnTreinar, btnFlashcards);
      ficha.append(seletorBanca, areaTreino);
    });
  }

  function injetarPanoramaNasTimelines() {
    leitor.querySelectorAll('.inline-tl').forEach((tl) => {
      const topoAcoes = tl.querySelector('.inline-tl-topo-acoes');
      if (!topoAcoes || topoAcoes.querySelector('.btn-panorama-stf')) return;
      const dispBloco = tl.closest('[data-dispositivo-id]');
      if (!dispBloco) return;
      const total = Number(dispBloco.dataset.totalJulgados || '0');
      if (total < 2) return;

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
            if (err.requerLogin) {
              renderizarAviso(areaPanorama, err.message, {
                linkHref: `/entrar?proximo=${encodeURIComponent(window.location.pathname)}`,
                linkTexto: 'Entrar ou criar conta gratuita →',
              });
            } else {
              renderizarAviso(areaPanorama, err.message, {
                linkHref: err.dados?.requer_pro ? '/planos' : null,
                linkTexto: 'Conhecer o Plano Pro →',
              });
            }
          }
        },
      });
      topoAcoes.prepend(btnPanorama);
    });
  }

  function hidratar() {
    injetarTreinoNasFichas();
    injetarPanoramaNasTimelines();
  }

  const obs = new MutationObserver(() => hidratar());
  obs.observe(leitor, { childList: true, subtree: true });
  hidratar();
})();
