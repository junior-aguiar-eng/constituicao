(() => {
  'use strict';

  const arvore = document.getElementById('cf-arvore');
  if (!arvore) return;

  const estadoConta = {
    carregado: false,
    autenticado: false,
    authHabilitado: false,
    csrfToken: '',
    ehPro: false,
    favoritos: new Set(),
    notas: new Map(),
  };

  async function inicializarConta() {
    try {
      const resp = await fetch('/api/conta/me', { credentials: 'same-origin' });
      if (!resp.ok) return;
      const dados = await resp.json();
      estadoConta.carregado = true;
      estadoConta.autenticado = Boolean(dados.autenticado);
      estadoConta.authHabilitado = Boolean(dados.auth_habilitado);
      estadoConta.csrfToken = dados.csrf_token || '';
      estadoConta.ehPro = Boolean(dados.direitos && dados.direitos.eh_pro);
      injetarLinkContaTopo();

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
        hidratarTimelineAberta();
      }
    } catch {
      // Falha silenciosa para nunca degradar a leitura pública da CF/88
    }
  }

  function injetarLinkContaTopo() {
    if (!estadoConta.authHabilitado) return;
    const nav = document.querySelector('.nav-principal');
    if (!nav || nav.querySelector('.nav-conta-link')) return;
    const link = document.createElement('a');
    link.className = 'nav-conta-link';
    link.href = estadoConta.autenticado ? '/conta' : '/entrar';
    link.textContent = estadoConta.autenticado ? 'Minha conta' : 'Entrar';
    nav.append(link);
  }

  function hidratarTimelineAberta() {
    if (!estadoConta.autenticado) return;
    const bloco = arvore.querySelector('.cf-bloco.aberto');
    if (!bloco) return;
    const acoes = bloco.querySelector('.inline-tl-topo-acoes');
    if (!acoes || acoes.querySelector('.btn-salvar-fav')) return;

    const slug = bloco.dataset.dispositivoSlug || bloco.dataset.dispositivoId;
    if (!slug) return;

    const btnFav = document.createElement('button');
    btnFav.type = 'button';
    btnFav.className = 'btn-acao-discreta btn-salvar-fav';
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
          if (dados.requer_pro) {
            window.location.assign('/planos');
          }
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
      const linkDossie = document.createElement('a');
      linkDossie.className = 'btn-acao-discreta';
      linkDossie.href = `/api/conta/dossie/${encodeURIComponent(slug)}?formato=html`;
      linkDossie.target = '_blank';
      linkDossie.rel = 'noopener';
      linkDossie.textContent = 'Dossiê';
      acoes.prepend(linkDossie);

      const btnNota = document.createElement('button');
      btnNota.type = 'button';
      btnNota.className = 'btn-acao-discreta btn-abrir-nota';
      btnNota.textContent = estadoConta.notas.has(slug) ? 'Nota ✓' : 'Anotar';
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

    const gaveta = document.createElement('form');
    gaveta.className = 'gaveta-nota-pro';
    const area = document.createElement('textarea');
    area.rows = 3;
    area.placeholder = 'Sua anotação privada (Markdown) para este dispositivo…';
    area.value = estadoConta.notas.get(slug) || '';

    const barra = document.createElement('div');
    barra.className = 'gaveta-nota-acoes';
    const status = document.createElement('span');
    status.className = 'gaveta-nota-status';
    const btnSalvar = document.createElement('button');
    btnSalvar.type = 'submit';
    btnSalvar.className = 'btn-acao-discreta';
    btnSalvar.textContent = 'Salvar nota';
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

  const obs = new MutationObserver(() => {
    if (estadoConta.autenticado) hidratarTimelineAberta();
  });
  obs.observe(arvore, { childList: true, subtree: true });

  inicializarConta();
})();
