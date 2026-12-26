(() => {
  'use strict';

  const CHAVE_NAV_CONTA = 'cf_nav_conta_estado';
  const arvore = document.getElementById('cf-arvore');

  function lerEstadoNavCache() {
    try {
      return window.sessionStorage.getItem(CHAVE_NAV_CONTA);
    } catch {
      return null;
    }
  }

  function salvarEstadoNavCache(valor) {
    try {
      if (valor) window.sessionStorage.setItem(CHAVE_NAV_CONTA, valor);
      else window.sessionStorage.removeItem(CHAVE_NAV_CONTA);
    } catch {
      // Ignora indisponibilidade de sessionStorage
    }
  }

  const estadoConta = {
    carregado: false,
    autenticado: false,
    authHabilitado: false,
    billingHabilitado: false,
    csrfToken: '',
    ehPro: false,
    usoIa: null,
    favoritos: new Set(),
    notas: new Map(),
    estudados: new Set(),
    cadernos: [],
  };
  const Mesa = window.CFMesa;
  // Uma sessão de leitura, sem gravar notas privadas no armazenamento do navegador.
  const rascunhos = new Map();
  window.addEventListener('pageshow', (ev) => {
    if (ev.persisted && estadoConta.autenticado) window.location.reload();
  });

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

  async function inicializarConta() {
    try {
      const resp = await fetch('/api/conta/me', { credentials: 'same-origin' });
      if (!resp.ok) return;
      const dados = await resp.json();
      estadoConta.carregado = true;
      estadoConta.autenticado = Boolean(dados.autenticado);
      estadoConta.authHabilitado = Boolean(dados.auth_habilitado);
      estadoConta.billingHabilitado = Boolean(dados.billing_habilitado);
      estadoConta.csrfToken = dados.csrf_token || '';
      estadoConta.ehPro = Boolean(dados.direitos && dados.direitos.eh_pro);
      estadoConta.usoIa = dados.uso_ia || null;
      injetarLinkContaTopo();
      document.dispatchEvent(
        new CustomEvent('cf:conta-carregada', {
          detail: { autenticado: estadoConta.autenticado, authHabilitado: estadoConta.authHabilitado },
        })
      );
      if (!arvore) return;

      if (estadoConta.autenticado) {
        const secaoId = arvore.dataset.secaoId || '';
        const urlEstado = secaoId
          ? `/api/conta/leitor-estado?secao_id=${encodeURIComponent(secaoId)}`
          : '/api/conta/leitor-estado';
        const rEstado = await fetch(urlEstado, { credentials: 'same-origin' });
        if (rEstado.ok) {
          const dEstado = await rEstado.json();
          (dEstado.favoritos || []).forEach((s) => estadoConta.favoritos.add(s));
          Object.entries(dEstado.notas || {}).forEach(([k, v]) => estadoConta.notas.set(k, v));
          (dEstado.estudados || []).forEach((s) => estadoConta.estudados.add(s));
          estadoConta.cadernos = Array.isArray(dEstado.cadernos_resumo)
            ? dEstado.cadernos_resumo
            : [];
          aplicarIndicadoresEstudo();
          if (window.CFGrifos) {
            window.CFGrifos.inicializar({
              arvore,
              marcacoes: dEstado.marcacoes || [],
              coresPermitidas:
                (dEstado.direitos && dEstado.direitos.cores_marcacao_permitidas) || ['palha'],
              csrfToken: estadoConta.csrfToken,
              aoAlterarContagem: (slug) => {
                const bloco = Mesa?.blocoAberto();
                if (bloco?.dataset.dispositivoSlug === slug) sincronizarGrifo(bloco);
              },
            });
          }
        }
      }
      hidratarTimelineAberta();
      const aberto = Mesa?.blocoAberto();
      if (aberto) {
        equiparMesa(aberto);
        preencherAba(aberto, Mesa.mesaDe(aberto)?.dataset.aba);
      }
    } catch {
      // Falha silenciosa para nunca degradar a leitura pública da CF/88
    }
  }

  function aplicarLinkContaTopo(autenticado) {
    const barra = document.querySelector('.topo .barra');
    if (!barra) return;
    const href = autenticado ? '/conta' : '/entrar';
    const texto = autenticado ? 'Minha conta' : 'Entrar';
    const atalho = document.getElementById('link-conta-mobile');
    if (atalho) {
      atalho.setAttribute('href', href);
      atalho.querySelector('span').textContent = autenticado ? 'Conta' : 'Entrar';
    }
    const lista = barra.querySelector('.nav-lista');
    if (lista) {
      let noMenu = lista.querySelector('.nav-conta-item a');
      if (!noMenu) {
        noMenu = el('a', { href });
        const item = el('li', { class: 'nav-conta-item' });
        item.append(noMenu);
        lista.append(item);
      }
      noMenu.setAttribute('href', href);
      noMenu.textContent = texto;
    }
    const existente = barra.querySelector('.nav-conta-link');
    if (existente) {
      existente.setAttribute('href', href);
      existente.textContent = texto;
      return;
    }
    barra.append(el('a', { class: 'nav-conta-link', href, text: texto }));
  }

  function injetarLinkContaTopo() {
    if (!estadoConta.authHabilitado) {
      salvarEstadoNavCache(null);
      const barra = document.querySelector('.topo .barra');
      const existente = barra && barra.querySelector('.nav-conta-link');
      if (existente) existente.remove();
      barra?.querySelector('.nav-conta-item')?.remove();
      return;
    }
    salvarEstadoNavCache(estadoConta.autenticado ? 'autenticado' : 'anonimo');
    aplicarLinkContaTopo(estadoConta.autenticado);
  }

  function chaveJulgado(dispositivoId, julgadoId) {
    return `${dispositivoId}__${julgadoId}`;
  }

  function julgadoJaDesbloqueado(chave) {
    const lista = (estadoConta.usoIa && estadoConta.usoIa.desbloqueados_mes) || [];
    return lista.includes(chave);
  }

  function atualizarBotoesIA() {
    const bloco = arvore.querySelector('.cf-bloco.aberto');
    if (!bloco) return;
    bloco.querySelectorAll('.tl-card[data-julgado-id]').forEach((card) => {
      const dispositivoId = Mesa.origemDoCartao(card).id;
      const julgadoId = card.dataset.julgadoId || '';
      const chave = chaveJulgado(dispositivoId, julgadoId);
      const btn = card.querySelector('.btn-ia-explicar');
      const legenda = card.querySelector('.ia-legenda-cota');
      if (!btn || !legenda) return;

      if (!estadoConta.autenticado) {
        const novoBtn = 'Entenda melhor com IA';
        const novaLeg = 'Crie sua conta gratuita (5 consultas/mês)';
        if (btn.textContent !== novoBtn) btn.textContent = novoBtn;
        if (legenda.textContent !== novaLeg) legenda.textContent = novaLeg;
        return;
      }

      const uso = estadoConta.usoIa;
      const ja = julgadoJaDesbloqueado(chave);
      const topoCard = card.querySelector('.tl-card-topo');
      if (topoCard) {
        const seloExistente = topoCard.querySelector('.badge-cat.ia-desbloqueada');
        if (ja && !seloExistente) {
          const selo = el('span', {
            class: 'badge-cat ia-desbloqueada',
            text: 'IA desbloqueada',
            title: 'Explicação por IA já desbloqueada neste mês — reabertura livre',
          });
          topoCard.append(selo);
        } else if (!ja && seloExistente) {
          seloExistente.remove();
        }
      }
      let novoBtn = 'Entenda melhor com IA';
      let novaLeg = '';
      if (ja) {
        novoBtn = 'Entenda melhor com IA (já desbloqueado)';
        novaLeg = 'Reabertura livre este mês · não consome novo crédito';
      } else if (uso && uso.restantes > 0) {
        novaLeg = `${uso.restantes} de ${uso.limite} restantes · renova em ${uso.reseta_em_br}`;
      } else if (uso) {
        novaLeg = `${uso.consumidos} de ${uso.limite} usadas este mês · renova em ${uso.reseta_em_br}`;
      }
      if (btn.textContent !== novoBtn) btn.textContent = novoBtn;
      if (legenda.textContent !== novaLeg) legenda.textContent = novaLeg;
    });
  }

  function renderizarBlocoExplicacao(container, dados) {
    const exp = dados.explicacao || {};
    const ft = exp.ficha_tecnica || {};
    const uso = dados.uso_ia || estadoConta.usoIa;

    const dlFicha = el(
      'dl',
      { class: 'ia-ficha-tecnica' },
      el('div', {}, el('dt', { text: 'Tribunal' }), el('dd', { text: ft.tribunal || 'STF' })),
      el('div', {}, el('dt', { text: 'Classe / Processo' }), el('dd', { text: ft.titulo || ft.classe || '—' })),
      el('div', {}, el('dt', { text: 'Órgão julgador' }), el('dd', { text: ft.orgao || 'STF' })),
      el('div', {}, el('dt', { text: 'Relatoria' }), el('dd', { text: ft.relator || '—' })),
      el('div', {}, el('dt', { text: 'Julgamento' }), el('dd', { text: ft.julgamento || '—' })),
      el('div', {}, el('dt', { text: 'Força do precedente' }), el('dd', { text: ft.forca_do_precedente || '—' })),
      ft.tema ? el('div', {}, el('dt', { text: 'Repercussão geral' }), el('dd', { text: ft.tema })) : null,
    );

    const criarLista = (itens) => {
      const ul = el('ul', { class: 'ia-lista' });
      (itens || []).forEach((item) => ul.append(el('li', { text: item })));
      return ul;
    };

    const saldoTxt = uso
      ? `Usadas ${uso.consumidos} de ${uso.limite} · Restam ${uso.restantes} · Renova em ${uso.reseta_em_br}`
      : '';

    const box = el(
      'section',
      { class: 'ia-bloco-explicacao', 'aria-label': 'Explicação auxiliar gerada por IA' },
      el(
        'header',
        { class: 'ia-bloco-topo' },
        el('span', { class: 'ia-badge-auxiliar', text: 'IA · Auxiliar' }),
        el('span', {
          class: 'ia-modelo-meta',
          text: `${dados.modelo || exp.modelo || 'gemini-4-hydrogen'}${dados.origem === 'cache' ? ' · cache compartilhado' : ''}`,
        }),
      ),
      dlFicha,
      el('div', { class: 'ia-secao' }, el('h4', { text: '1. O que foi decidido' }), el('p', { text: exp.o_que_decidiu || '' })),
      el('div', { class: 'ia-secao' }, el('h4', { text: '2. Controvérsia constitucional' }), el('p', { text: exp.controversia_constitucional || '' })),
      el('div', { class: 'ia-secao' }, el('h4', { text: '3. Tese firmada e fundamentos centrais' }), criarLista(exp.tese_e_fundamentos)),
      el('div', { class: 'ia-secao' }, el('h4', { text: '4. Impacto neste dispositivo da CF/88' }), el('p', { text: exp.impacto_na_constituicao || '' })),
      el('div', { class: 'ia-secao' }, el('h4', { text: '5. Na prática e em provas' }), criarLista(exp.na_pratica_e_provas)),
      el('div', { class: 'ia-secao' }, el('h4', { text: '6. Pontos de atenção' }), criarLista(exp.pontos_de_atencao)),
      exp.regra_e_excecao
        ? el('div', { class: 'ia-secao ia-modo-prova' }, el('h4', { text: 'Regra e exceção (Modo Prova)' }), el('p', { text: exp.regra_e_excecao }))
        : null,
      Array.isArray(exp.pegadinhas_de_banca) && exp.pegadinhas_de_banca.length
        ? el('div', { class: 'ia-secao ia-modo-prova' }, el('h4', { text: 'Pegadinhas de banca' }), criarLista(exp.pegadinhas_de_banca))
        : null,
      exp.resumo_vespera
        ? el('div', { class: 'ia-secao ia-modo-prova' }, el('h4', { text: 'Resumo de véspera' }), el('p', { text: exp.resumo_vespera }))
        : null,
      el(
        'footer',
        { class: 'ia-rodape-transparencia' },
        el('p', { text: exp.limites_da_fonte || '' }),
        saldoTxt ? el('p', { class: 'ia-barra-saldo', text: saldoTxt }) : null,
      ),
    );
    container.replaceChildren(box);
  }

  function renderizarAvisoIA(container, mensagem, { linkHref = null, linkTexto = null } = {}) {
    const aviso = el(
      'div',
      { class: 'ia-bloco-explicacao ia-aviso-box', role: 'status' },
      el('p', { text: mensagem }),
      linkHref && linkTexto ? el('a', { href: linkHref, class: 'btn-acao-discreta', text: linkTexto }) : null,
    );
    container.replaceChildren(aviso);
  }

  function hidratarBotoesIANosCards(bloco) {
    if (!estadoConta.authHabilitado) return;
    bloco.querySelectorAll('.tl-card[data-julgado-id]').forEach((card) => {
      const dispositivoId = Mesa.origemDoCartao(card).id;
      const ficha = card.querySelector('.tl-ficha');
      const acoesFicha = card.querySelector('.tl-acoes-ficha');
      const julgadoId = card.dataset.julgadoId || '';
      if (!ficha || !acoesFicha || !julgadoId || acoesFicha.querySelector('.btn-ia-explicar')) {
        return;
      }

      const areaIA = el('div', { class: 'ia-slot-explicacao' });
      const wrapIA = el('div', { class: 'ia-cta-wrap' });
      const btnIA = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-ia-explicar',
        text: 'Entenda melhor com IA',
      });
      const legenda = el('span', { class: 'ia-legenda-cota' });
      wrapIA.append(btnIA, legenda);
      acoesFicha.append(wrapIA);
      acoesFicha.insertAdjacentElement('afterend', areaIA);

      btnIA.addEventListener('click', async () => {
        if (!estadoConta.autenticado) {
          const destino = encodeURIComponent(window.location.pathname + window.location.search);
          renderizarAvisoIA(
            areaIA,
            'Entre ou crie sua conta gratuita para usar Entenda melhor com IA (5 consultas/mês no Gratuito e 150/mês no Pro).',
            { linkHref: `/entrar?proximo=${destino}`, linkTexto: 'Entrar ou criar conta →' },
          );
          return;
        }

        const chave = chaveJulgado(dispositivoId, julgadoId);
        const ja = julgadoJaDesbloqueado(chave);
        if (!ja && estadoConta.usoIa && estadoConta.usoIa.restantes <= 0) {
          const msgCota = estadoConta.billingHabilitado
            ? `Você usou ${estadoConta.usoIa.consumidos} de ${estadoConta.usoIa.limite} consultas este mês (renova em ${estadoConta.usoIa.reseta_em_br}). Julgados já desbloqueados seguem livres ou assine o Pro para 150/mês.`
            : `Você usou ${estadoConta.usoIa.consumidos} de ${estadoConta.usoIa.limite} consultas este mês (renova em ${estadoConta.usoIa.reseta_em_br}). Julgados já desbloqueados seguem livres para reabertura.`;
          renderizarAvisoIA(areaIA, msgCota, {
            linkHref: '/planos',
            linkTexto: estadoConta.billingHabilitado ? 'Ver Plano Pro →' : 'Ver detalhes dos planos →',
          });
          return;
        }

        btnIA.disabled = true;
        renderizarAvisoIA(areaIA, 'Gerando explicação estruturada a partir dos dados oficiais do STF…');
        try {
          const resp = await fetch('/api/ia/explicar', {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRF-Token': estadoConta.csrfToken,
            },
            body: JSON.stringify({ dispositivo_id: dispositivoId, julgado_id: julgadoId }),
          });
          const dados = await resp.json().catch(() => ({}));
          if (!resp.ok) {
            if (dados.uso_ia) {
              estadoConta.usoIa = dados.uso_ia;
              atualizarBotoesIA();
            }
            if (resp.status === 429) {
              renderizarAvisoIA(areaIA, dados.erro || 'Cota mensal de IA esgotada.', {
                linkHref: dados.url_planos || '/planos',
                linkTexto: estadoConta.billingHabilitado
                  ? 'Ampliar cota no Plano Pro →'
                  : 'Ver detalhes dos planos →',
              });
            } else {
              renderizarAvisoIA(areaIA, dados.erro || 'Não foi possível gerar a explicação agora.');
            }
            return;
          }
          if (dados.uso_ia) {
            estadoConta.usoIa = dados.uso_ia;
          }
          renderizarBlocoExplicacao(areaIA, dados);
          atualizarBotoesIA();
        } catch {
          renderizarAvisoIA(areaIA, 'Falha de conexão ao consultar Entenda melhor com IA.');
        } finally {
          btnIA.disabled = false;
        }
      });
    });

    atualizarBotoesIA();
  }

  function hidratarTimelineAberta() {
    const bloco = arvore.querySelector('.cf-bloco.aberto');
    if (!bloco) return;

    hidratarBotoesIANosCards(bloco);

    const acoes = bloco.querySelector('.inline-tl-topo-acoes');
    if (!estadoConta.ehPro || !acoes || acoes.querySelector('.btn-dossie')) return;
    const slug = bloco.dataset.dispositivoSlug || bloco.dataset.dispositivoId;
    acoes.prepend(
      el('a', {
        class: 'btn-acao-discreta btn-dossie',
        href: `/api/conta/dossie/${encodeURIComponent(slug)}?formato=html`,
        target: '_blank',
        rel: 'noopener',
        text: 'Dossiê',
      }),
    );
  }

  // --- Mesa de estudo: ações rápidas ---

  async function chamarApi(url, metodo, corpo, opcoes = {}) {
    const resp = await fetch(url, {
      method: metodo,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': estadoConta.csrfToken },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
      ...opcoes,
    });
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const erro = new Error(dados.erro || 'Não foi possível concluir. Tente de novo.');
      erro.requerPro = Boolean(dados.requer_pro);
      throw erro;
    }
    return dados;
  }

  function linkEntrar(texto = 'Entrar ou criar conta gratuita') {
    const proximo = encodeURIComponent(window.location.pathname + window.location.search);
    return { href: `/entrar?proximo=${proximo}`, texto };
  }

  function avisarErro(bloco, erro) {
    const semConexao = erro instanceof TypeError;
    Mesa.avisar(
      bloco,
      semConexao ? 'Sem conexão. Nada foi alterado.' : erro.message,
      erro.requerPro ? { href: '/planos', texto: 'Ver planos' } : null,
    );
  }

  const cadernosDo = (slug) => estadoConta.cadernos.filter((c) => (c.slugs || []).includes(slug));

  function sincronizarSalvar(bloco) {
    const slug = bloco.dataset.dispositivoSlug || '';
    Mesa.ligarAcao(
      bloco,
      'salvar',
      estadoConta.favoritos.has(slug) || cadernosDo(slug).length > 0,
    );
  }

  function sincronizarGrifo(bloco) {
    Mesa.ligarAcao(bloco, 'grifar', window.CFGrifos?.estaAtivoNoBloco(bloco));
    desenharTrechos(bloco);
  }

  function equiparMesa(bloco) {
    if (!Mesa.mesaDe(bloco) || !estadoConta.carregado) return;
    const slug = bloco.dataset.dispositivoSlug || '';
    Mesa.ligarAcao(bloco, 'estudado', estadoConta.estudados.has(slug));
    sincronizarSalvar(bloco);
    sincronizarGrifo(bloco);
    Mesa.contagem(bloco, 'notas', estadoConta.notas.has(slug) ? 1 : 0);
  }

  function fecharGaveta(bloco) {
    const mesa = Mesa.mesaDe(bloco);
    mesa?.querySelector('.mesa-gaveta').replaceChildren();
    mesa?.querySelector('[data-mesa-acao="salvar"]')?.setAttribute('aria-expanded', 'false');
  }

  async function alternarEstudado(bloco) {
    const slug = bloco.dataset.dispositivoSlug || '';
    const dados = await chamarApi(
      `/api/conta/estudados/${encodeURIComponent(slug)}`,
      'POST',
      {},
    );
    if (dados.estudado) estadoConta.estudados.add(slug);
    else estadoConta.estudados.delete(slug);
    bloco.classList.toggle('dispositivo-estudado', Boolean(dados.estudado));
    Mesa.ligarAcao(bloco, 'estudado', dados.estudado);
    Mesa.avisar(bloco, dados.estudado ? 'Marcado como estudado.' : 'Marca de estudado retirada.');
    atualizarProgressoLeitor();
  }

  // O cronômetro também conclui dispositivos.
  document.addEventListener('cf:dispositivo-estudado', (ev) => {
    const slug = ev.detail.slug;
    estadoConta.estudados.add(slug);
    const bloco = document.querySelector(`.cf-bloco[data-dispositivo-slug="${CSS.escape(slug)}"]`);
    bloco?.classList.add('dispositivo-estudado');
    if (bloco && Mesa.mesaDe(bloco)) Mesa.ligarAcao(bloco, 'estudado', true);
    atualizarProgressoLeitor();
  });

  async function definirFavorito(slug, salvar) {
    if (salvar) {
      await chamarApi('/api/conta/favoritos', 'POST', { dispositivo_slug: slug });
      estadoConta.favoritos.add(slug);
    } else {
      await chamarApi(`/api/conta/favoritos/${encodeURIComponent(slug)}`, 'DELETE');
      estadoConta.favoritos.delete(slug);
    }
  }

  // Um toque salva nos favoritos e já mostra os cadernos; tocar de novo só fecha a lista.
  async function abrirSalvar(bloco, botao) {
    const slug = bloco.dataset.dispositivoSlug || '';
    if (botao.getAttribute('aria-expanded') === 'true') {
      fecharGaveta(bloco);
      Mesa.avisar(bloco, '');
      return;
    }
    let aviso = 'Já está salvo. Escolha onde manter.';
    if (!estadoConta.favoritos.has(slug) && !cadernosDo(slug).length) {
      await definirFavorito(slug, true);
      aviso = 'Salvo nos favoritos. Inclua também em cadernos.';
    }
    window.CFGrifos?.desativarModo();
    sincronizarGrifo(bloco);
    sincronizarSalvar(bloco);
    botao.setAttribute('aria-expanded', 'true');
    desenharSalvar(bloco, slug);
    Mesa.avisar(bloco, aviso);
  }

  function alternarGrifar(bloco) {
    if (!window.CFGrifos) return;
    fecharGaveta(bloco);
    const ligado = window.CFGrifos.ativarModo(bloco);
    sincronizarGrifo(bloco);
    Mesa.avisar(
      bloco,
      ligado ? 'Selecione o trecho no texto ou escolha abaixo.' : '',
    );
  }

  function desenharTrechos(bloco) {
    const gaveta = Mesa.mesaDe(bloco)?.querySelector('.mesa-gaveta');
    if (!gaveta) return;
    const existente = gaveta.querySelector('.grifo-trechos');
    if (!window.CFGrifos?.estaAtivoNoBloco(bloco)) {
      existente?.remove();
      return;
    }
    const trechos = window.CFGrifos.trechos(bloco);
    const focado = Array.from(existente?.children || []).indexOf(document.activeElement);
    const lista = el('div', {
      class: 'grifo-trechos',
      role: 'group',
      'aria-label': 'Trechos do dispositivo',
    });
    trechos.forEach((trecho) => {
      const botao = el('button', {
        type: 'button',
        class: 'grifo-trecho',
        'aria-pressed': String(trecho.grifado),
        text: trecho.texto,
      });
      botao.addEventListener('click', () => window.CFGrifos.alternarTrecho(bloco, trecho));
      lista.append(botao);
    });
    if (existente) existente.replaceWith(lista);
    else gaveta.replaceChildren(lista);
    if (focado >= 0) lista.children[focado]?.focus({ preventScroll: true });
  }

  function opcaoSalvar(rotulo, meta, marcado, aoMudar) {
    const caixa = el('input', { type: 'checkbox' });
    caixa.checked = marcado;
    caixa.addEventListener('change', () => aoMudar(caixa.checked, caixa));
    return el(
      'label',
      { class: 'caderno-opcao' },
      caixa,
      el('span', { class: 'caderno-opcao-titulo', text: rotulo }),
      meta ? el('span', { class: 'caderno-opcao-meta', text: meta }) : null,
    );
  }

  function desenharSalvar(bloco, slug) {
    const gaveta = Mesa.mesaDe(bloco)?.querySelector('.mesa-gaveta');
    if (!gaveta) return;
    const lista = el('div', { class: 'gaveta-cadernos-lista', role: 'group', 'aria-label': 'Salvar em' });

    const mudar = async (caixa, operacao, aviso) => {
      caixa.disabled = true;
      try {
        await operacao();
        Mesa.avisar(bloco, aviso);
      } catch (erro) {
        caixa.checked = !caixa.checked;
        avisarErro(bloco, erro);
      } finally {
        caixa.disabled = false;
        caixa.focus({ preventScroll: true });
        sincronizarSalvar(bloco);
      }
    };

    lista.append(
      opcaoSalvar('Favoritos', null, estadoConta.favoritos.has(slug), (marcar, caixa) =>
        mudar(
          caixa,
          () => definirFavorito(slug, marcar),
          marcar ? 'Salvo nos favoritos.' : 'Retirado dos favoritos.',
        ),
      ),
    );
    for (const cad of estadoConta.cadernos) {
      const total = (cad.slugs || []).length;
      const meta = `${total} ${total === 1 ? 'item' : 'itens'}`;
      lista.append(
        opcaoSalvar(cad.titulo, meta, (cad.slugs || []).includes(slug), (marcar, caixa) =>
          mudar(
            caixa,
            async () => {
              const base = `/api/conta/cadernos/${encodeURIComponent(cad.id)}/itens`;
              if (marcar) {
                await chamarApi(base, 'POST', { dispositivo_slug: slug });
                cad.slugs = [...(cad.slugs || []), slug];
              } else {
                await chamarApi(`${base}/${encodeURIComponent(slug)}`, 'DELETE');
                cad.slugs = cad.slugs.filter((s) => s !== slug);
              }
              const n = cad.slugs.length;
              caixa.closest('label').querySelector('.caderno-opcao-meta').textContent =
                `${n} ${n === 1 ? 'item' : 'itens'}`;
            },
            marcar ? `Incluído em “${cad.titulo}”.` : `Retirado de “${cad.titulo}”.`,
          ),
        ),
      );
    }

    const titulo = el('input', {
      type: 'text',
      maxlength: '80',
      placeholder: 'Nome do novo caderno',
      'aria-label': 'Nome do novo caderno',
      required: true,
    });
    const criarBtn = el('button', { type: 'submit', class: 'btn-acao-discreta', text: 'Criar' });
    const form = el('form', { class: 'gaveta-cadernos-form' }, titulo, criarBtn);
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const nome = titulo.value.trim();
      if (!nome) return;
      criarBtn.disabled = true;
      try {
        const { caderno } = await chamarApi('/api/conta/cadernos', 'POST', { titulo: nome });
        estadoConta.cadernos.unshift({ id: caderno.id, titulo: caderno.titulo, slugs: [] });
        desenharSalvar(bloco, slug);
        gaveta.querySelectorAll('input[type="checkbox"]')[1]?.focus();
        Mesa.avisar(bloco, `Caderno “${caderno.titulo}” criado. Marque para incluir.`);
      } catch (erro) {
        avisarErro(bloco, erro);
        criarBtn.disabled = false;
      }
    });
    gaveta.replaceChildren(
      el(
        'div',
        { class: 'gaveta-cadernos' },
        lista,
        form,
        el('a', { href: '/conta/cadernos', class: 'gaveta-cadernos-link', text: 'Gerenciar cadernos' }),
      ),
    );
  }

  // --- Mesa de estudo: Notas, com salvamento automático ---

  const ESPERA_SALVAR_NOTA = 900;
  const gravacoes = new Map(); // slug -> { timer, emVoo }

  function gravacaoDe(slug) {
    if (!gravacoes.has(slug)) gravacoes.set(slug, { timer: null, emVoo: false });
    return gravacoes.get(slug);
  }

  function mostrarEstadoNota(slug, situacao, texto = '') {
    const bloco = Mesa.blocoAberto();
    if (!bloco || bloco.dataset.dispositivoSlug !== slug) return;
    const alvo = bloco.querySelector('.nota-estado');
    if (!alvo) return;
    alvo.dataset.estado = situacao;
    const textos = {
      inicial: 'Salva automaticamente na sua conta.',
      pendente: 'Salvando…',
      salva: 'Nota salva.',
      apagada: 'Nota apagada.',
      vazia: 'A nota vazia não substitui a última versão salva. Para apagar, use “Apagar nota”.',
      falha: `${texto || 'Não foi possível salvar.'} O texto continua nesta página.`,
    };
    alvo.textContent = textos[situacao];
    // Quem usa leitor de tela ouve só o primeiro salvamento e as falhas, não cada pausa.
    const voz = bloco.querySelector('.nota-voz');
    if (['salva', 'apagada', 'falha'].includes(situacao)) voz.textContent = textos[situacao];
    bloco.querySelector('.nota-tentar').hidden = situacao !== 'falha';
    bloco.querySelector('.nota-apagar').hidden = !estadoConta.notas.has(slug);
    Mesa.contagem(bloco, 'notas', estadoConta.notas.has(slug) ? 1 : 0);
  }

  async function gravarNota(slug, { aoSair = false } = {}) {
    const g = gravacaoDe(slug);
    clearTimeout(g.timer);
    g.timer = null;
    if (g.emVoo || !rascunhos.has(slug)) return;
    const texto = rascunhos.get(slug).trim();
    if (texto === (estadoConta.notas.get(slug) ?? '').trim()) {
      rascunhos.delete(slug);
      mostrarEstadoNota(slug, estadoConta.notas.has(slug) ? 'salva' : 'inicial');
      return;
    }
    if (!texto) {
      mostrarEstadoNota(slug, estadoConta.notas.has(slug) ? 'vazia' : 'inicial');
      return;
    }
    g.emVoo = true;
    let falha = null;
    try {
      await chamarApi(
        `/api/conta/notas/${encodeURIComponent(slug)}`,
        'PUT',
        { conteudo_md: texto },
        { keepalive: aoSair },
      );
      estadoConta.notas.set(slug, texto);
      if (rascunhos.get(slug)?.trim() === texto) rascunhos.delete(slug);
    } catch (erro) {
      falha = erro instanceof TypeError ? 'Sem conexão para salvar.' : erro.message;
    } finally {
      g.emVoo = false;
    }
    if (falha) mostrarEstadoNota(slug, 'falha', falha);
    else if (rascunhos.has(slug)) agendarNota(slug, 0);
    else mostrarEstadoNota(slug, 'salva');
  }

  function agendarNota(slug, espera = ESPERA_SALVAR_NOTA) {
    const g = gravacaoDe(slug);
    clearTimeout(g.timer);
    g.timer = setTimeout(() => gravarNota(slug), espera);
  }

  async function apagarNota(slug, area, desfazer) {
    const g = gravacaoDe(slug);
    clearTimeout(g.timer);
    if (g.emVoo) return;
    const anterior = estadoConta.notas.get(slug);
    try {
      await chamarApi(`/api/conta/notas/${encodeURIComponent(slug)}`, 'DELETE');
    } catch (erro) {
      mostrarEstadoNota(slug, 'falha', erro instanceof TypeError ? 'Sem conexão para apagar.' : erro.message);
      return;
    }
    estadoConta.notas.delete(slug);
    rascunhos.delete(slug);
    area.value = '';
    mostrarEstadoNota(slug, 'apagada');
    desfazer.hidden = false;
    desfazer.onclick = () => {
      desfazer.hidden = true;
      area.value = anterior;
      rascunhos.set(slug, anterior);
      area.focus();
      gravarNota(slug);
    };
    desfazer.focus();
  }

  function convite(texto, link) {
    return el(
      'div',
      { class: 'mesa-convite' },
      el('p', { text: texto }),
      el('a', { href: link.href, class: 'btn-acao-discreta', text: link.texto }),
    );
  }

  function preencherNotas(bloco) {
    const painel = Mesa.painelDe(bloco, 'notas');
    if (!painel) return;
    const slug = bloco.dataset.dispositivoSlug || '';
    const rotulo = bloco.dataset.rotuloCompleto || '';
    if (!estadoConta.carregado) {
      painel.replaceChildren(el('p', { class: 'mesa-vazio', text: 'Carregando sua conta…' }));
      return;
    }
    if (!estadoConta.autenticado) {
      painel.replaceChildren(
        convite('Entre na sua conta para escrever notas e encontrá-las em qualquer aparelho.', linkEntrar()),
      );
      return;
    }

    const partes = [];
    const salva = estadoConta.notas.get(slug);
    if (estadoConta.ehPro) {
      const area = el('textarea', {
        id: 'mesa-nota',
        rows: '6',
        placeholder: 'O que você quer lembrar na véspera da prova?',
        'aria-describedby': 'mesa-nota-estado',
      });
      area.value = rascunhos.get(slug) ?? salva ?? '';
      const desfazer = el('button', {
        type: 'button',
        class: 'btn-acao-discreta nota-desfazer',
        hidden: true,
        text: 'Desfazer',
      });
      area.addEventListener('input', () => {
        desfazer.hidden = true;
        rascunhos.set(slug, area.value);
        mostrarEstadoNota(slug, 'pendente');
        agendarNota(slug);
      });
      area.addEventListener('blur', () => gravarNota(slug));
      const tentar = el('button', {
        type: 'button',
        class: 'btn-acao-discreta nota-tentar',
        hidden: true,
        text: 'Tentar de novo',
      });
      tentar.addEventListener('click', () => gravarNota(slug));
      const apagar = el('button', {
        type: 'button',
        class: 'btn-acao-discreta nota-apagar',
        hidden: salva === undefined,
        text: 'Apagar nota',
      });
      apagar.addEventListener('click', () => apagarNota(slug, area, desfazer));
      partes.push(
        el('label', { class: 'mesa-rotulo', for: 'mesa-nota', text: `Sua nota sobre ${rotulo}` }),
        area,
        el(
          'div',
          { class: 'nota-rodape' },
          el('p', {
            class: 'nota-estado',
            id: 'mesa-nota-estado',
            'data-estado': 'inicial',
            text: 'Salva automaticamente na sua conta.',
          }),
          el('p', { class: 'sr-only nota-voz', role: 'status' }),
          tentar,
          desfazer,
          apagar,
        ),
      );
    } else {
      if (salva !== undefined) {
        partes.push(
          el('h3', { class: 'mesa-rotulo', text: `Sua nota sobre ${rotulo}` }),
          el('p', { class: 'nota-leitura', text: salva }),
        );
      }
      partes.push(
        convite(
          salva === undefined
            ? 'Notas por dispositivo fazem parte do Plano Pro.'
            : 'Suas notas continuam disponíveis para leitura. Para editar, é preciso o Plano Pro.',
          { href: '/planos', texto: 'Ver planos' },
        ),
      );
    }

    if (Mesa.mesaDe(bloco).dataset.escopo === 'artigo') {
      const doArtigo = descendentes(bloco).filter((b) =>
        estadoConta.notas.has(b.dataset.dispositivoSlug),
      );
      partes.push(
        el('h3', { class: 'mesa-rotulo', text: 'Notas nos incisos e parágrafos deste artigo' }),
        doArtigo.length
          ? el(
              'ul',
              { class: 'notas-artigo' },
              ...doArtigo.map((b) =>
                el(
                  'li',
                  {},
                  el('a', {
                    href: `/cf/${encodeURIComponent(b.dataset.dispositivoSlug)}`,
                    text: b.dataset.rotuloCompleto,
                  }),
                  el('p', { class: 'nota-leitura', text: estadoConta.notas.get(b.dataset.dispositivoSlug) }),
                ),
              ),
            )
          : el('p', { class: 'mesa-vazio', text: 'Nenhuma nota nos incisos e parágrafos.' }),
      );
    }
    painel.replaceChildren(...partes);
    if (rascunhos.has(slug)) gravarNota(slug);
  }

  function descendentes(bloco) {
    const filhos = Array.from(
      arvore.querySelectorAll(`[data-dispositivo-pai="${CSS.escape(bloco.id)}"]`),
    );
    return filhos.flatMap((f) => [f, ...descendentes(f)]);
  }

  function preencherAba(bloco, aba) {
    if (aba === 'notas') preencherNotas(bloco);
    if (aba === 'relacoes') preencherRelacoes(bloco);
  }

  function atualizarProgressoLeitor() {
    if (!arvore || !estadoConta.autenticado) return;
    const blocosArtigos = arvore.querySelectorAll(
      '.cf-bloco[data-dispositivo-tipo="artigo"][data-dispositivo-slug], .cf-bloco[data-dispositivo-tipo="preambulo"][data-dispositivo-slug]',
    );
    const totalArtigos = blocosArtigos.length;
    let artigosEstudados = 0;
    blocosArtigos.forEach((b) => {
      if (estadoConta.estudados.has(b.dataset.dispositivoSlug || '')) artigosEstudados += 1;
    });

    let totalDispsEstudados = 0;
    arvore.querySelectorAll('.cf-bloco[data-dispositivo-slug]').forEach((b) => {
      if (estadoConta.estudados.has(b.dataset.dispositivoSlug || '')) totalDispsEstudados += 1;
    });

    const pct = totalArtigos > 0 ? Math.round((artigosEstudados / totalArtigos) * 100) : 0;
    const box = document.getElementById('leitor-progresso');
    const txt = document.getElementById('leitor-progresso-texto');
    const barra = document.getElementById('leitor-progresso-barra');
    if (box && txt && barra && totalArtigos > 0) {
      const unidade = totalArtigos === 1 ? 'artigo' : 'artigos';
      const subdiv = totalDispsEstudados - artigosEstudados;
      const extraSub = subdiv > 0 ? ` (+${subdiv} subdivis${subdiv === 1 ? 'ão' : 'ões'})` : '';
      txt.textContent = `${artigosEstudados} de ${totalArtigos} ${unidade} estudados · ${pct}%${extraSub}`;
      barra.value = pct;
      barra.textContent = `${pct}%`;
      box.hidden = false;
    }

    document.querySelectorAll('#toc-sublista-ativa a[data-toc-slug]').forEach((link) => {
      const slugToc = link.dataset.tocSlug || '';
      const est = estadoConta.estudados.has(slugToc);
      link.classList.toggle('toc-estudado', est);
      if (est) link.setAttribute('data-estudado', 'true');
      else link.removeAttribute('data-estudado');
    });
  }

  function aplicarIndicadoresEstudo() {
    if (!arvore) return;
    arvore.querySelectorAll('.cf-bloco[data-dispositivo-slug]').forEach((bloco) => {
      const slug = bloco.dataset.dispositivoSlug || '';
      bloco.classList.toggle('dispositivo-estudado', estadoConta.estudados.has(slug));
    });
    atualizarProgressoLeitor();
  }

  const cacheRemissoes = new Map();
  const cachePrevias = new Map();

  async function alternarPreviaRemissao(slotPrevia, slug, btnPrevia) {
    if (slotPrevia.childElementCount > 0) {
      slotPrevia.replaceChildren();
      btnPrevia.textContent = 'Ver texto aqui';
      btnPrevia.setAttribute('aria-expanded', 'false');
      return;
    }
    btnPrevia.disabled = true;
    btnPrevia.textContent = 'Carregando…';
    try {
      let dados = cachePrevias.get(slug);
      if (!dados) {
        const resp = await fetch(`/api/dispositivos/${encodeURIComponent(slug)}/previa`, {
          credentials: 'same-origin',
        });
        if (!resp.ok) {
          btnPrevia.textContent = 'Indisponível';
          return;
        }
        dados = await resp.json();
        cachePrevias.set(slug, dados);
      }
      const box = el(
        'div',
        { class: 'remissao-previa-expandida' },
        el('p', { class: 'remissao-previa-texto', text: dados.texto || '' }),
        dados.marcos_emenda && dados.marcos_emenda.length
          ? el('p', {
              class: 'remissao-previa-ecs',
              text: `Emendas: ${dados.marcos_emenda.map((m) => m.rotulo).join(' · ')}`,
            })
          : null,
      );
      slotPrevia.replaceChildren(box);
      btnPrevia.textContent = 'Ocultar texto';
      btnPrevia.setAttribute('aria-expanded', 'true');
    } catch {
      btnPrevia.textContent = 'Erro ao carregar';
    } finally {
      btnPrevia.disabled = false;
    }
  }

  // Fios de julgados históricos que passam por este dispositivo (ADR-0017).
  function criarGrupoFios(fios) {
    if (!fios?.length) return null;
    const cartao = (fio) =>
      el(
        'details',
        { class: 'lei-cartao' },
        el(
          'summary',
          {},
          el('strong', { text: fio.rotulo }),
          el('span', { class: 'lei-meta', text: `${fio.casos.length} julgados, de ${fio.casos[0].ano} a ${fio.casos.at(-1).ano}` }),
        ),
        el(
          'div',
          { class: 'lei-corpo' },
          el('p', { class: 'lei-ementa', text: fio.resumo }),
          el(
            'ol',
            { class: 'fio-casos' },
            ...fio.casos.map((c) =>
              el(
                'li',
                {},
                el('span', { class: 'fio-ano', text: c.ano }),
                el(
                  'span',
                  {},
                  el('a', { href: c.href, text: c.tema }),
                  ` ${c.caso}`,
                  c.aqui ? el('strong', { class: 'fio-aqui', text: ' (neste dispositivo)' }) : null,
                ),
              ),
            ),
          ),
          el('a', { class: 'btn-acao-discreta', href: fio.href, text: 'Abrir na linha do tempo →' }),
        ),
      );
    return el(
      'div',
      { class: 'remissoes-grupo' },
      el('h3', { class: 'mesa-rotulo', text: 'Fios de julgados históricos' }),
      el('div', { class: 'leis-cartoes' }, ...fios.map(cartao)),
    );
  }

  async function preencherRelacoes(bloco) {
    const painel = Mesa.painelDe(bloco, 'relacoes');
    const slug = bloco.dataset.dispositivoSlug || '';
    if (!painel || painel.dataset.preenchido === slug) return;
    painel.dataset.preenchido = slug;
    painel.replaceChildren(el('p', { class: 'mesa-vazio', role: 'status', text: 'Carregando relações…' }));
    try {
      let dados = cacheRemissoes.get(slug);
      if (!dados) {
        const resp = await fetch(`/api/dispositivos/${encodeURIComponent(slug)}/remissoes`, {
          credentials: 'same-origin',
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        dados = await resp.json();
        cacheRemissoes.set(slug, dados);
      }
      Mesa.contagem(bloco, 'relacoes', dados.total);
      const criarGrupo = (titulo, itens, tipo) => {
        if (!itens || !itens.length) return null;
        const ul = el('ul', { class: 'remissoes-lista' });
        itens.forEach((it) => {
          const meta =
            tipo === 'stf'
              ? `${it.secao_rotulo} · ${it.compartilhados} ${it.compartilhados === 1 ? 'julgado' : 'julgados'} em comum`
              : `${it.secao_rotulo}${it.trecho_citado ? ` · ${it.trecho_citado}` : ''}`;
          const slotPrevia = el('div', { class: 'remissao-previa-slot' });
          const btnPrevia = el('button', {
            type: 'button',
            class: 'btn-acao-discreta btn-previa-remissao',
            'aria-expanded': 'false',
            text: 'Ver texto aqui',
          });
          btnPrevia.addEventListener('click', () =>
            alternarPreviaRemissao(slotPrevia, it.slug, btnPrevia),
          );
          const linkAbrir = el('a', {
            href: `/cf/${encodeURIComponent(it.slug)}`,
            class: 'btn-acao-discreta',
            text: 'Abrir na CF/88 →',
          });
          ul.append(
            el(
              'li',
              { class: 'remissao-item-card' },
              el(
                'div',
                { class: 'remissao-item-topo' },
                el(
                  'div',
                  { class: 'remissao-item-info' },
                  el('strong', { text: it.rotulo_completo }),
                  el('span', { class: 'remissao-item-meta', text: meta }),
                ),
                el('div', { class: 'remissao-item-acoes' }, btnPrevia, linkAbrir),
              ),
              slotPrevia,
            ),
          );
        });
        return el('div', { class: 'remissoes-grupo' }, el('h3', { class: 'mesa-rotulo', text: titulo }), ul);
      };

      const g1 = criarGrupo('Dispositivos citados neste texto', dados.citados, 'cf');
      const g2 = criarGrupo('Dispositivos que citam este', dados.citado_por, 'cf');
      const g3 = criarGrupo(
        'Dispositivos com julgados em comum no STF',
        dados.conexoes_stf,
        'stf',
      );
      const grupos = [
        window.CFRedacoes?.criarGrupo(dados.redacoes),
        criarGrupoFios(dados.fios),
        window.CFLeis?.criarGrupo(dados.leis),
        g1,
        g2,
        g3,
      ].filter(Boolean);
      if (!grupos.length) {
        grupos.push(
          el('p', {
            class: 'mesa-vazio',
            text: 'Nenhuma redação anterior, lei, remissão, fio histórico ou julgado em comum registrado para este dispositivo.',
          }),
        );
      }
      painel.replaceChildren(...grupos);
    } catch {
      delete painel.dataset.preenchido;
      const tentar = el('button', { type: 'button', class: 'btn-acao-discreta', text: 'Tentar de novo' });
      tentar.addEventListener('click', () => preencherRelacoes(bloco));
      painel.replaceChildren(
        el(
          'div',
          { class: 'mesa-convite', role: 'status' },
          el('p', { text: 'Não foi possível carregar as relações deste dispositivo.' }),
          tentar,
        ),
      );
    }
  }

  if (arvore) {
    const btnFiltroEc = document.getElementById('btn-filtro-ec');
    if (btnFiltroEc) {
      btnFiltroEc.addEventListener('click', () => {
        const ativo = arvore.classList.toggle('filtro-somente-ec');
        btnFiltroEc.setAttribute('aria-pressed', String(ativo));
        btnFiltroEc.classList.toggle('ativo', ativo);
      });
    }

    const executar = {
      estudado: alternarEstudado,
      salvar: abrirSalvar,
      grifar: alternarGrifar,
    };
    arvore.addEventListener('click', async (ev) => {
      const botao = ev.target.closest('[data-mesa-acao]');
      const acao = executar[botao?.dataset.mesaAcao];
      if (!acao) return;
      const bloco = botao.closest('.cf-bloco');
      if (!estadoConta.carregado) {
        Mesa.avisar(bloco, 'Carregando sua conta…');
        return;
      }
      if (!estadoConta.autenticado) {
        Mesa.avisar(bloco, 'Esta ação fica na sua conta.', linkEntrar());
        return;
      }
      if (botao.dataset.ocupado) return;
      botao.dataset.ocupado = '1';
      try {
        await acao(bloco, botao);
      } catch (erro) {
        avisarErro(bloco, erro);
      } finally {
        delete botao.dataset.ocupado;
      }
    });

    document.addEventListener('cf:mesa-aberta', (ev) => equiparMesa(ev.detail.bloco));
    document.addEventListener('cf:grifo-modo', (ev) => sincronizarGrifo(ev.detail.bloco));
    document.addEventListener('cf:mesa-aba', (ev) => preencherAba(ev.detail.bloco, ev.detail.aba));
    document.addEventListener('cf:mesa-fechada', (ev) => {
      if (window.CFGrifos?.estaAtivoNoBloco(ev.detail.bloco)) window.CFGrifos.desativarModo();
      gravarNota(ev.detail.bloco.dataset.dispositivoSlug || '');
    });
    window.addEventListener('pagehide', () => {
      for (const slug of rascunhos.keys()) gravarNota(slug, { aoSair: true });
    });

    document.addEventListener('keydown', (ev) => {
      const bloco = Mesa.blocoAberto();
      if (!bloco) return;
      if (ev.key === 'Escape') {
        const salvar = bloco.querySelector('[data-mesa-acao="salvar"][aria-expanded="true"]');
        if (salvar && Mesa.mesaDe(bloco).querySelector('.mesa-cabeca').contains(ev.target)) {
          fecharGaveta(bloco);
          Mesa.avisar(bloco, '');
          salvar.focus({ preventScroll: true });
        }
        return;
      }
      if (ev.key.toLowerCase() !== 'g' || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.target.closest?.('input, textarea, select, dialog, [contenteditable="true"]')) return;
      if (!estadoConta.autenticado) return;
      ev.preventDefault();
      alternarGrifar(bloco);
    });
  }

  if (arvore) {
    let hidratando = false;
    const obs = new MutationObserver(() => {
      if (!estadoConta.carregado || hidratando) return;
      hidratando = true;
      obs.disconnect();
      try {
        hidratarTimelineAberta();
      } finally {
        obs.observe(arvore, { childList: true, subtree: true });
        hidratando = false;
      }
    });
    obs.observe(arvore, { childList: true, subtree: true });
  }

  const navCache = lerEstadoNavCache();
  if (navCache === 'autenticado' || navCache === 'anonimo') {
    aplicarLinkContaTopo(navCache === 'autenticado');
  }

  inicializarConta();
})();
