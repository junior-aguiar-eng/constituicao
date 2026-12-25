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
  let blocoContextualAtivo = null;
  // Uma sessão de leitura, sem gravar notas privadas no armazenamento do navegador.
  const rascunhos = new Map();
  function vincularRascunho(area, slug) {
    area.value = rascunhos.get(slug) ?? estadoConta.notas.get(slug) ?? '';
    area.addEventListener('input', () => rascunhos.set(slug, area.value));
  }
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
              aoAlterarContagem: (slug, total) => {
                if (!blocoContextualAtivo || blocoContextualAtivo.dataset.dispositivoSlug !== slug) {
                  return;
                }
                const btnG = blocoContextualAtivo.querySelector('.btn-estudo-grifar');
                if (btnG) atualizarRotuloGrifar(btnG, blocoContextualAtivo, slug, total);
              },
            });
          }
        }
      }
      hidratarTimelineAberta();
    } catch {
      // Falha silenciosa para nunca degradar a leitura pública da CF/88
    }
  }

  function aplicarLinkContaTopo(autenticado) {
    const barra = document.querySelector('.topo .barra');
    if (!barra) return;
    const href = autenticado ? '/conta' : '/entrar';
    const texto = autenticado ? 'Minha conta' : 'Entrar';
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
    const dispositivoId = bloco.dataset.dispositivoId || '';
    bloco.querySelectorAll('.tl-card[data-julgado-id]').forEach((card) => {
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
    const dispositivoId = bloco.dataset.dispositivoId || '';
    if (!dispositivoId) return;

    bloco.querySelectorAll('.tl-card[data-julgado-id]').forEach((card) => {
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

    if (!estadoConta.autenticado) return;
    const acoes = bloco.querySelector('.inline-tl-topo-acoes');
    if (!acoes || acoes.querySelector('.btn-salvar-fav')) return;

    const slug = bloco.dataset.dispositivoSlug || bloco.dataset.dispositivoId;
    if (!slug) return;

    const btnFav = el('button', {
      type: 'button',
      class: 'btn-acao-discreta btn-salvar-fav',
    });
    const atualizarRotuloFav = () => {
      const salvo = estadoConta.favoritos.has(slug);
      btnFav.textContent = salvo ? 'Salvo ✓' : 'Salvar';
      btnFav.setAttribute('aria-pressed', String(salvo));
    };
    atualizarRotuloFav();

    btnFav.addEventListener('click', async () => {
      const jaSalvo = estadoConta.favoritos.has(slug);
      btnFav.disabled = true;
      try {
        const resp = await fetch(
          jaSalvo ? `/api/conta/favoritos/${encodeURIComponent(slug)}` : '/api/conta/favoritos',
          {
            method: jaSalvo ? 'DELETE' : 'POST',
            credentials: 'same-origin',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRF-Token': estadoConta.csrfToken,
            },
            body: jaSalvo ? undefined : JSON.stringify({ dispositivo_slug: slug }),
          },
        );
        const dados = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          if (dados.requer_pro) window.location.assign('/planos');
          return;
        }
        if (jaSalvo) estadoConta.favoritos.delete(slug);
        else estadoConta.favoritos.add(slug);
        atualizarRotuloFav();
      } finally {
        btnFav.disabled = false;
      }
    });
    acoes.prepend(btnFav);

    if (estadoConta.ehPro) {
      const linkDossie = el('a', {
        class: 'btn-acao-discreta',
        href: `/api/conta/dossie/${encodeURIComponent(slug)}?formato=html`,
        target: '_blank',
        rel: 'noopener',
        text: 'Dossiê',
      });
      acoes.prepend(linkDossie);

      const btnNota = el('button', {
        type: 'button',
        class: 'btn-acao-discreta btn-abrir-nota',
        text: estadoConta.notas.has(slug) ? 'Nota ✓' : 'Anotar',
      });
      btnNota.addEventListener('click', () => alternarGavetaNota(bloco, slug, btnNota));
      acoes.prepend(btnNota);
    }
  }

  function alternarGavetaNota(bloco, slug, btnNota) {
    const existente = bloco.querySelector('.gaveta-nota-pro');
    if (existente) {
      existente.remove();
      return;
    }
    const topo = bloco.querySelector('.inline-tl-topo');
    if (!topo) return;

    const gaveta = el('form', { class: 'gaveta-nota-pro' });
    const area = el('textarea', {
      rows: '3',
      placeholder: 'Sua anotação privada (Markdown) para este dispositivo…',
    });
    vincularRascunho(area, slug);

    const barra = el('div', { class: 'gaveta-nota-acoes' });
    const status = el('span', { class: 'gaveta-nota-status' });
    const btnSalvar = el('button', {
      type: 'submit',
      class: 'btn-acao-discreta',
      text: 'Salvar nota',
    });
    barra.append(status, btnSalvar);
    gaveta.append(area, barra);

    gaveta.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const texto = area.value.trim();
      if (!texto) return;
      btnSalvar.disabled = true;
      try {
        const resp = await fetch(`/api/conta/notas/${encodeURIComponent(slug)}`, {
          method: 'PUT',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': estadoConta.csrfToken,
          },
          body: JSON.stringify({ conteudo_md: texto }),
        });
        if (resp.ok) {
          estadoConta.notas.set(slug, texto);
          if (rascunhos.get(slug)?.trim() === texto) rascunhos.delete(slug);
          btnNota.textContent = 'Nota ✓';
          status.textContent = 'Nota salva na nuvem.';
        } else {
          status.textContent = 'Erro ao salvar anotação.';
        }
      } catch {
        status.textContent = 'Não foi possível salvar. O rascunho continua nesta página.';
      } finally {
        btnSalvar.disabled = false;
      }
    });

    topo.insertAdjacentElement('afterend', gaveta);
  }

  const TIPOS_ESTUDAVEIS = new Set([
    'artigo',
    'paragrafo',
    'inciso',
    'alinea',
    'item',
    'item_num',
    'preambulo',
  ]);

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

  function injetarGatilhosEstudo() {
    if (!arvore || !estadoConta.autenticado) return;
    arvore.querySelectorAll('.cf-bloco[data-dispositivo-slug]').forEach((bloco) => {
      const tipo = bloco.dataset.dispositivoTipo || '';
      if (!TIPOS_ESTUDAVEIS.has(tipo)) return;
      const noDiv = bloco.querySelector('.cf-no');
      if (!noDiv || noDiv.querySelector('.btn-abrir-estudo')) return;
      const btn = el('button', {
        type: 'button',
        class: 'btn-abrir-estudo',
        'aria-label': `Abrir ferramentas de estudo de ${bloco.dataset.rotuloCompleto || ''}`,
        title: 'Estudado, Favorito, Grifar, Nota, Caderno e Remissões',
        text: 'Estudo',
      });
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        abrirBarraContextual(bloco);
      });
      const btnTl = noDiv.querySelector('.btn-timeline');
      if (btnTl) {
        const grp = el('div', { class: 'cf-no-acoes' });
        btnTl.insertAdjacentElement('beforebegin', grp);
        grp.append(btn, btnTl);
      } else {
        noDiv.append(btn);
      }
    });
  }

  function aplicarIndicadoresEstudo() {
    if (!arvore) return;
    arvore.querySelectorAll('.cf-bloco[data-dispositivo-slug]').forEach((bloco) => {
      const slug = bloco.dataset.dispositivoSlug || '';
      bloco.classList.toggle('dispositivo-estudado', estadoConta.estudados.has(slug));
    });
    atualizarProgressoLeitor();
    injetarGatilhosEstudo();
  }

  function fecharBarraContextual() {
    if (window.CFGrifos) window.CFGrifos.desativarModo();
    if (!blocoContextualAtivo) return;
    blocoContextualAtivo.querySelectorAll('.barra-estudo-wrap').forEach((n) => n.remove());
    blocoContextualAtivo.classList.remove('dispositivo-em-foco');
    blocoContextualAtivo = null;
  }

  function atualizarRotuloGrifar(btnGrifar, bloco, slug, totalOverride = null) {
    const ativo = Boolean(window.CFGrifos && window.CFGrifos.estaAtivoNoBloco(bloco));
    const total =
      totalOverride !== null
        ? totalOverride
        : window.CFGrifos
          ? window.CFGrifos.contarNoSlug(slug)
          : 0;
    btnGrifar.classList.toggle('ativo', ativo);
    btnGrifar.setAttribute('aria-pressed', String(ativo));
    if (ativo) {
      btnGrifar.textContent = total > 0 ? `Grifando (${total})` : 'Grifando · selecione o texto';
    } else {
      btnGrifar.textContent = total > 0 ? `Grifar (${total})` : 'Grifar (G)';
    }
  }

  function renderizarGavetaNotaContextual(slot, slug, btnNota) {
    slot.replaceChildren();
    if (!estadoConta.ehPro) {
      slot.append(
        el(
          'div',
          { class: 'gaveta-estudo-aviso', role: 'status' },
          el('span', { text: 'Anotações privadas por dispositivo fazem parte do Plano Pro.' }),
          el('a', { href: '/planos', class: 'btn-acao-discreta', text: 'Ver planos →' }),
        ),
      );
      return;
    }
    const form = el('form', { class: 'gaveta-nota-pro gaveta-estudo-painel' });
    const area = el('textarea', {
      rows: '3',
      placeholder: 'Sua anotação privada (Markdown) para este dispositivo…',
    });
    vincularRascunho(area, slug);
    const barra = el('div', { class: 'gaveta-nota-acoes' });
    const status = el('span', { class: 'gaveta-nota-status' });
    const btnSalvar = el('button', {
      type: 'submit',
      class: 'btn-acao-discreta',
      text: 'Salvar nota',
    });
    barra.append(status, btnSalvar);
    form.append(area, barra);

    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const texto = area.value.trim();
      if (!texto) return;
      btnSalvar.disabled = true;
      try {
        const resp = await fetch(`/api/conta/notas/${encodeURIComponent(slug)}`, {
          method: 'PUT',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': estadoConta.csrfToken,
          },
          body: JSON.stringify({ conteudo_md: texto }),
        });
        if (resp.ok) {
          estadoConta.notas.set(slug, texto);
          if (rascunhos.get(slug)?.trim() === texto) rascunhos.delete(slug);
          btnNota.textContent = 'Nota ✓';
          btnNota.setAttribute('aria-pressed', 'true');
          status.textContent = 'Nota salva na nuvem.';
        } else {
          status.textContent = 'Erro ao salvar anotação.';
        }
      } catch {
        status.textContent = 'Não foi possível salvar. O rascunho continua nesta página.';
      } finally {
        btnSalvar.disabled = false;
      }
    });
    slot.append(form);
  }

  function renderizarGavetaCadernos(slot, slug, btnCaderno) {
    slot.replaceChildren();
    const painel = el('div', { class: 'gaveta-cadernos gaveta-estudo-painel' });
    const status = el('p', { class: 'gaveta-cadernos-status', role: 'status' });
    const lista = el('div', { class: 'gaveta-cadernos-lista' });

    const atualizarBotaoCaderno = () => {
      const qtd = estadoConta.cadernos.filter((c) => (c.slugs || []).includes(slug)).length;
      btnCaderno.textContent = qtd > 0 ? `Cadernos (${qtd})` : 'Caderno';
      btnCaderno.setAttribute('aria-pressed', String(qtd > 0));
    };

    const desenharLista = () => {
      lista.replaceChildren();
      if (!estadoConta.cadernos.length) {
        lista.append(
          el('p', {
            class: 'gaveta-cadernos-vazio',
            text: 'Você ainda não tem cadernos. Crie o primeiro abaixo.',
          }),
        );
        return;
      }
      estadoConta.cadernos.forEach((cad) => {
        const vinculado = (cad.slugs || []).includes(slug);
        const chk = el('input', { type: 'checkbox' });
        chk.checked = vinculado;
        const lbl = el(
          'label',
          { class: 'caderno-opcao' },
          chk,
          el('span', { class: 'caderno-opcao-titulo', text: cad.titulo }),
          el('span', {
            class: 'caderno-opcao-meta',
            text: `${(cad.slugs || []).length} ${(cad.slugs || []).length === 1 ? 'item' : 'itens'}`,
          }),
        );
        chk.addEventListener('change', async () => {
          chk.disabled = true;
          status.textContent = '';
          const marcar = chk.checked;
          try {
            const url = marcar
              ? `/api/conta/cadernos/${encodeURIComponent(cad.id)}/itens`
              : `/api/conta/cadernos/${encodeURIComponent(cad.id)}/itens/${encodeURIComponent(slug)}`;
            const resp = await fetch(url, {
              method: marcar ? 'POST' : 'DELETE',
              credentials: 'same-origin',
              headers: {
                'Content-Type': 'application/json',
                'X-CSRF-Token': estadoConta.csrfToken,
              },
              body: marcar ? JSON.stringify({ dispositivo_slug: slug }) : undefined,
            });
            const dados = await resp.json().catch(() => ({}));
            if (!resp.ok) {
              chk.checked = !marcar;
              status.textContent = dados.erro || 'Não foi possível atualizar o caderno.';
              return;
            }
            if (marcar) {
              if (!cad.slugs.includes(slug)) cad.slugs.push(slug);
            } else {
              cad.slugs = cad.slugs.filter((s) => s !== slug);
            }
            atualizarBotaoCaderno();
            desenharLista();
          } finally {
            chk.disabled = false;
          }
        });
        lista.append(lbl);
      });
    };

    desenharLista();

    const formCriar = el('form', { class: 'gaveta-cadernos-form' });
    const inputTitulo = el('input', {
      type: 'text',
      maxlength: '80',
      placeholder: 'Novo caderno (ex.: Controle de Constitucionalidade)',
      required: true,
    });
    const btnCriar = el('button', {
      type: 'submit',
      class: 'btn-acao-discreta',
      text: 'Criar',
    });
    const linkGerenciar = el('a', {
      href: '/conta/cadernos',
      class: 'gaveta-cadernos-link',
      text: 'Gerenciar cadernos →',
    });
    formCriar.append(inputTitulo, btnCriar);
    formCriar.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const titulo = inputTitulo.value.trim();
      if (!titulo) return;
      btnCriar.disabled = true;
      status.textContent = '';
      try {
        const resp = await fetch('/api/conta/cadernos', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': estadoConta.csrfToken,
          },
          body: JSON.stringify({ titulo }),
        });
        const dados = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          status.textContent = dados.erro || 'Não foi possível criar o caderno.';
          return;
        }
        const novo = dados.caderno;
        if (novo) {
          estadoConta.cadernos.unshift({ id: novo.id, titulo: novo.titulo, slugs: [] });
          inputTitulo.value = '';
          desenharLista();
        }
      } finally {
        btnCriar.disabled = false;
      }
    });

    painel.append(lista, formCriar, status, linkGerenciar);
    slot.append(painel);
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

  async function renderizarGavetaRemissoes(slot, slug, btnRemissoes) {
    slot.replaceChildren(
      el('div', { class: 'gaveta-estudo-painel gaveta-remissoes' }, el('p', {
        class: 'gaveta-cadernos-status',
        text: 'Carregando remissões da CF/88 e conexões do STF…',
      })),
    );
    try {
      let dados = cacheRemissoes.get(slug);
      if (!dados) {
        const resp = await fetch(`/api/dispositivos/${encodeURIComponent(slug)}/remissoes`, {
          credentials: 'same-origin',
        });
        if (!resp.ok) {
          slot.replaceChildren(
            el('div', { class: 'gaveta-estudo-aviso', role: 'status' }, el('span', {
              text: 'Não foi possível carregar as remissões deste dispositivo.',
            })),
          );
          return;
        }
        dados = await resp.json();
        cacheRemissoes.set(slug, dados);
      }

      if (typeof dados.total === 'number' && dados.total > 0) {
        btnRemissoes.textContent = `Remissões (${dados.total})`;
      }

      const painel = el('div', { class: 'gaveta-estudo-painel gaveta-remissoes' });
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
        return el('div', { class: 'remissoes-grupo' }, el('h4', { text: titulo }), ul);
      };

      const g1 = criarGrupo('Dispositivos citados neste texto (CF/88)', dados.citados, 'cf');
      const g2 = criarGrupo('Citado por outros dispositivos da CF/88', dados.citado_por, 'cf');
      const g3 = criarGrupo(
        'Dispositivos conectados via jurisprudência do STF',
        dados.conexoes_stf,
        'stf',
      );
      if (!g1 && !g2 && !g3) {
        painel.append(
          el('p', {
            class: 'gaveta-cadernos-vazio',
            text: 'Nenhuma remissão interna ou conexão jurisprudencial registrada para este dispositivo.',
          }),
        );
      } else {
        if (g1) painel.append(g1);
        if (g2) painel.append(g2);
        if (g3) painel.append(g3);
      }
      slot.replaceChildren(painel);
    } catch {
      slot.replaceChildren(
        el('div', { class: 'gaveta-estudo-aviso', role: 'status' }, el('span', {
          text: 'Falha de conexão ao consultar remissões.',
        })),
      );
    }
  }

  function abrirBarraContextual(bloco) {
    if (!estadoConta.autenticado) return;
    if (blocoContextualAtivo === bloco) {
      fecharBarraContextual();
      return;
    }
    fecharBarraContextual();

    const slug = bloco.dataset.dispositivoSlug || '';
    const rotulo = bloco.dataset.rotuloCompleto || '';
    const noDiv = bloco.querySelector('.cf-no');
    if (!slug || !noDiv) return;

    const wrap = el('div', {
      class: 'barra-estudo-wrap',
      role: 'region',
      'aria-label': `Ferramentas de estudo para ${rotulo || slug}`,
    });
    const barra = el('div', { class: 'barra-estudo-contextual' });
    const slotGaveta = el('div', { class: 'barra-estudo-slot' });
    let painelAberto = null;

    // 1. Estudado
    const btnEstudado = el('button', { type: 'button', class: 'btn-estudo' });
    const syncEstudado = () => {
      const ok = estadoConta.estudados.has(slug);
      btnEstudado.textContent = ok ? '✓ Estudado' : 'Marcar estudado';
      btnEstudado.setAttribute('aria-pressed', String(ok));
      btnEstudado.classList.toggle('ativo', ok);
      bloco.classList.toggle('dispositivo-estudado', ok);
    };
    syncEstudado();
    btnEstudado.addEventListener('click', async () => {
      btnEstudado.disabled = true;
      try {
        const resp = await fetch(`/api/conta/estudados/${encodeURIComponent(slug)}`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': estadoConta.csrfToken,
          },
          body: '{}',
        });
        const dados = await resp.json().catch(() => ({}));
        if (resp.ok) {
          if (dados.estudado) estadoConta.estudados.add(slug);
          else estadoConta.estudados.delete(slug);
          syncEstudado();
          atualizarProgressoLeitor();
        }
      } finally {
        btnEstudado.disabled = false;
      }
    });

    // 2. Favorito
    const btnFav = el('button', { type: 'button', class: 'btn-estudo' });
    const syncFav = () => {
      const ok = estadoConta.favoritos.has(slug);
      btnFav.textContent = ok ? 'Salvo ✓' : 'Favoritar';
      btnFav.setAttribute('aria-pressed', String(ok));
      btnFav.classList.toggle('ativo', ok);
    };
    syncFav();
    btnFav.addEventListener('click', async () => {
      const jaSalvo = estadoConta.favoritos.has(slug);
      btnFav.disabled = true;
      try {
        const resp = await fetch(
          jaSalvo ? `/api/conta/favoritos/${encodeURIComponent(slug)}` : '/api/conta/favoritos',
          {
            method: jaSalvo ? 'DELETE' : 'POST',
            credentials: 'same-origin',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRF-Token': estadoConta.csrfToken,
            },
            body: jaSalvo ? undefined : JSON.stringify({ dispositivo_slug: slug }),
          },
        );
        const dados = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          if (dados.requer_pro) window.location.assign('/planos');
          return;
        }
        if (jaSalvo) estadoConta.favoritos.delete(slug);
        else estadoConta.favoritos.add(slug);
        syncFav();
      } finally {
        btnFav.disabled = false;
      }
    });

    // 2b. Grifar (S6.2)
    const btnGrifar = el('button', {
      type: 'button',
      class: 'btn-estudo btn-estudo-grifar',
      title: 'Ativar modo grifar (atalho G)',
    });
    atualizarRotuloGrifar(btnGrifar, bloco, slug);
    btnGrifar.addEventListener('click', () => {
      if (!window.CFGrifos) return;
      window.CFGrifos.ativarModo(bloco);
      atualizarRotuloGrifar(btnGrifar, bloco, slug);
    });

    // 3. Nota
    const btnNota = el('button', {
      type: 'button',
      class: 'btn-estudo',
      text: estadoConta.notas.has(slug) ? 'Nota ✓' : 'Anotar',
      'aria-pressed': String(estadoConta.notas.has(slug)),
    });
    btnNota.addEventListener('click', () => {
      if (painelAberto === 'nota') {
        slotGaveta.replaceChildren();
        painelAberto = null;
        return;
      }
      painelAberto = 'nota';
      renderizarGavetaNotaContextual(slotGaveta, slug, btnNota);
    });

    // 4. Caderno
    const qtdCad = estadoConta.cadernos.filter((c) => (c.slugs || []).includes(slug)).length;
    const btnCaderno = el('button', {
      type: 'button',
      class: 'btn-estudo',
      text: qtdCad > 0 ? `Cadernos (${qtdCad})` : 'Caderno',
      'aria-pressed': String(qtdCad > 0),
    });
    btnCaderno.addEventListener('click', () => {
      if (painelAberto === 'caderno') {
        slotGaveta.replaceChildren();
        painelAberto = null;
        return;
      }
      painelAberto = 'caderno';
      renderizarGavetaCadernos(slotGaveta, slug, btnCaderno);
    });

    // 4b. Remissões internas da CF/88 + conexões via STF (S6.3)
    const btnRemissoes = el('button', {
      type: 'button',
      class: 'btn-estudo btn-estudo-remissoes',
      text: 'Remissões',
      'aria-pressed': 'false',
    });
    btnRemissoes.addEventListener('click', () => {
      if (painelAberto === 'remissoes') {
        slotGaveta.replaceChildren();
        painelAberto = null;
        btnRemissoes.setAttribute('aria-pressed', 'false');
        return;
      }
      painelAberto = 'remissoes';
      btnRemissoes.setAttribute('aria-pressed', 'true');
      renderizarGavetaRemissoes(slotGaveta, slug, btnRemissoes);
    });

    // 5. Copiar texto
    const btnCopiar = el('button', {
      type: 'button',
      class: 'btn-estudo',
      text: 'Copiar texto',
    });
    btnCopiar.addEventListener('click', async () => {
      const pTexto = bloco.querySelector('.cf-texto');
      const texto = (pTexto && (pTexto.innerText || pTexto.textContent) || '')
        .replace(/\s+/g, ' ')
        .trim();
      const completo = rotulo ? `${rotulo} (CF/88) — ${texto}` : texto;
      try {
        await navigator.clipboard.writeText(completo);
        btnCopiar.textContent = 'Copiado ✓';
        setTimeout(() => {
          btnCopiar.textContent = 'Copiar texto';
        }, 1600);
      } catch {
        btnCopiar.textContent = 'Falha ao copiar';
      }
    });

    // 6. Fechar
    const btnFechar = el('button', {
      type: 'button',
      class: 'btn-estudo btn-estudo-fechar',
      'aria-label': 'Fechar barra de estudo',
      text: '×',
    });
    btnFechar.addEventListener('click', fecharBarraContextual);

    barra.append(
      btnEstudado,
      btnFav,
      btnGrifar,
      btnNota,
      btnCaderno,
      btnRemissoes,
      btnCopiar,
      btnFechar,
    );
    wrap.append(barra, slotGaveta);
    noDiv.insertAdjacentElement('afterend', wrap);
    bloco.classList.add('dispositivo-em-foco');
    blocoContextualAtivo = bloco;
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

    arvore.addEventListener('click', (ev) => {
      if (!estadoConta.autenticado) return;
      const textoAlvo = ev.target.closest('.cf-texto');
      if (!textoAlvo) return;
      const sel = window.getSelection();
      if (sel && !sel.isCollapsed && sel.toString().trim().length > 0) return;
      const bloco = textoAlvo.closest('.cf-bloco[data-dispositivo-slug]');
      if (!bloco) return;
      if (window.CFGrifos && window.CFGrifos.estaAtivoNoBloco(bloco)) return;
      const tipo = bloco.dataset.dispositivoTipo || '';
      if (!TIPOS_ESTUDAVEIS.has(tipo)) return;
      abrirBarraContextual(bloco);
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && blocoContextualAtivo) {
        if (window.CFGrifos && window.CFGrifos.estaAtivoNoBloco(blocoContextualAtivo)) {
          window.CFGrifos.desativarModo();
          const btnG = blocoContextualAtivo.querySelector('.btn-estudo-grifar');
          const slug = blocoContextualAtivo.dataset.dispositivoSlug || '';
          if (btnG) atualizarRotuloGrifar(btnG, blocoContextualAtivo, slug);
          return;
        }
        fecharBarraContextual();
        return;
      }
      if (
        (ev.key === 'g' || ev.key === 'G') &&
        !ev.ctrlKey &&
        !ev.metaKey &&
        !ev.altKey &&
        blocoContextualAtivo &&
        window.CFGrifos
      ) {
        const alvo = ev.target;
        if (alvo && alvo.closest && alvo.closest('input, textarea, select, [contenteditable="true"]')) {
          return;
        }
        ev.preventDefault();
        window.CFGrifos.ativarModo(blocoContextualAtivo);
        const btnG = blocoContextualAtivo.querySelector('.btn-estudo-grifar');
        const slug = blocoContextualAtivo.dataset.dispositivoSlug || '';
        if (btnG) atualizarRotuloGrifar(btnG, blocoContextualAtivo, slug);
      }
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
