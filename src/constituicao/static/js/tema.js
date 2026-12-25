// Tema claro, escuro ou do sistema. Carregado sem defer, no <head>, para a página já nascer na cor certa.
(() => {
  'use strict';

  const CHAVE = 'cf_tema';
  const ESQUEMAS = { sistema: 'light dark', claro: 'light', escuro: 'dark' };
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (!meta) return;

  function ler() {
    try {
      const salvo = localStorage.getItem(CHAVE);
      return Object.hasOwn(ESQUEMAS, salvo) ? salvo : 'sistema';
    } catch {
      return 'sistema';
    }
  }

  function aplicar(tema) {
    meta.setAttribute('content', ESQUEMAS[tema]);
    document.querySelectorAll('.seletor-tema input').forEach((opcao) => {
      opcao.checked = opcao.value === tema;
    });
  }

  aplicar(ler());

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.seletor-tema').forEach((seletor) => {
      seletor.hidden = false;
    });
    aplicar(ler());
  });

  document.addEventListener('change', (ev) => {
    const opcao = ev.target.closest('.seletor-tema input');
    if (!opcao) return;
    try {
      if (opcao.value === 'sistema') localStorage.removeItem(CHAVE);
      else localStorage.setItem(CHAVE, opcao.value);
    } catch {
      // Sem armazenamento, a escolha vale só para esta página.
    }
    aplicar(opcao.value);
  });

  // A troca feita em uma aba vale para as outras abertas.
  window.addEventListener('storage', (ev) => {
    if (ev.key === CHAVE || ev.key === null) aplicar(ler());
  });
})();
