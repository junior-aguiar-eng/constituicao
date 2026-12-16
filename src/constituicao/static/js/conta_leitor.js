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
  };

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
      if (!arvore) return;

      if (estadoConta.autenticado) {
        const [rFav, rNot] = await Promise.all([
          fetch('/api/conta/favoritos', { credentials: 'same-origin' }),
          fetch('/api/conta/notas', { credentials: 'same-origin' }),
        ]);
        if (rFav.ok) {
          const dFav = await rFav.json();
          (dFav.favoritos || []).forEach((f) => estadoConta.favoritos.add(f.dispositivo_slug));
        }
        if (rNot.ok) {
          const dNot = await rNot.json();
          (dNot.notas || []).forEach((n) => estadoConta.notas.set(n.dispositivo_slug, n.conteudo_md));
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
    area.value = estadoConta.notas.get(slug) || '';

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
          btnNota.textContent = 'Nota ✓';
          status.textContent = 'Nota salva na nuvem.';
        } else {
          status.textContent = 'Erro ao salvar anotação.';
        }
      } finally {
        btnSalvar.disabled = false;
      }
    });

    topo.insertAdjacentElement('afterend', gaveta);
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
