// Julgados históricos: refiltra a linha do tempo sem recarregar e abre o caso do endereço.
(() => {
  'use strict';

  const raiz = document.getElementById('historicos');
  if (!raiz) return;
  const form = raiz.querySelector('form');
  const { fio, q, materia } = form.elements;
  const cartoes = [...raiz.querySelectorAll('.tl-card')];
  const chips = [...raiz.querySelectorAll('.chip-filtro')];
  const resumo = document.getElementById('hist-resumo');
  const normalizar = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

  function aplicar({ historico = 'replace' } = {}) {
    const termo = normalizar(q.value);
    let total = 0;
    cartoes.forEach((c) => {
      const visivel =
        (!fio.value || c.dataset.fios.split(' ').includes(fio.value)) &&
        (!materia.value || c.dataset.materia === materia.value) &&
        (!termo || c.dataset.corpus.includes(termo));
      c.hidden = !visivel;
      if (visivel) total += 1;
    });
    raiz.querySelectorAll('.tl-grupo-ano').forEach((g) => {
      g.hidden = !g.querySelector('.tl-card:not([hidden])');
    });
    chips.forEach((chip) => {
      if (chip.dataset.fio === fio.value) chip.setAttribute('aria-current', 'true');
      else chip.removeAttribute('aria-current');
    });
    resumo.textContent = chips.find((c) => c.dataset.fio === fio.value)?.dataset.resumo || '';
    resumo.hidden = !resumo.textContent;
    document.getElementById('hist-contador').textContent = `${total} ${total === 1 ? 'julgado' : 'julgados'}`;
    document.getElementById('hist-vazio').hidden = total > 0;

    if (!historico) return;
    const params = new URLSearchParams();
    for (const campo of [fio, q, materia]) if (campo.value.trim()) params.set(campo.name, campo.value.trim());
    const busca = params.size ? `?${params}` : '';
    window.history[`${historico}State`](null, '', location.pathname + busca);
  }

  function abrirDoEndereco() {
    const alvo = cartoes.find((c) => c.id === decodeURIComponent(location.hash.slice(1)));
    if (!alvo) return;
    if (alvo.hidden) {
      form.reset();
      fio.value = q.value = materia.value = '';
      aplicar({ historico: null });
    }
    alvo.open = true;
    alvo.scrollIntoView({ block: 'start' });
  }

  raiz.addEventListener('click', (ev) => {
    const link = ev.target.closest('a[data-fio]');
    if (!link || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return;
    ev.preventDefault();
    fio.value = link.dataset.fio;
    // O fio mostra a sequência inteira; outros filtros esconderiam parte dela.
    q.value = materia.value = '';
    aplicar({ historico: 'push' });
    if (!link.classList.contains('chip-filtro')) {
      const chip = chips.find((c) => c.dataset.fio === fio.value);
      chip.focus();
      chip.scrollIntoView({ block: 'center' });
    }
  });
  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    aplicar();
  });
  q.addEventListener('input', () => aplicar());
  materia.addEventListener('change', () => aplicar());
  window.addEventListener('popstate', () => {
    const params = new URLSearchParams(location.search);
    for (const campo of [fio, q, materia]) campo.value = params.get(campo.name) || '';
    aplicar({ historico: null });
  });
  window.addEventListener('hashchange', abrirDoEndereco);

  form.querySelector('button').hidden = true;
  abrirDoEndereco();
})();
