(() => {
  'use strict';

  const botoesCiclo = document.querySelectorAll('.btn-ciclo-plano');
  const paineisCiclo = document.querySelectorAll('[data-ciclo-painel]');
  const ctasCiclo = document.querySelectorAll('[data-ciclo-cta]');

  function selecionarCiclo(ciclo) {
    botoesCiclo.forEach((btn) => {
      const ativo = btn.dataset.ciclo === ciclo;
      btn.setAttribute('aria-pressed', ativo ? 'true' : 'false');
    });
    paineisCiclo.forEach((el) => {
      el.hidden = el.dataset.cicloPainel !== ciclo;
    });
    ctasCiclo.forEach((el) => {
      el.hidden = el.dataset.cicloCta !== ciclo;
    });
  }

  botoesCiclo.forEach((btn) => {
    btn.addEventListener('click', () => {
      const ciclo = btn.dataset.ciclo || 'anual';
      selecionarCiclo(ciclo);
    });
  });

  const botoes = document.querySelectorAll('.btn-assinar-plano');
  const elErro = document.getElementById('planos-erro');
  if (!botoes.length) return;

  function mostrarErro(msg) {
    if (!elErro) return;
    elErro.textContent = msg;
    elErro.hidden = false;
  }

  async function iniciarCheckout(plano, btn) {
    btn.disabled = true;
    if (elErro) elErro.hidden = true;
    try {
      const meResp = await window.fetch('/api/conta/me', {
        headers: { Accept: 'application/json' },
      });
      const me = await meResp.json().catch(() => ({}));
      if (!me.autenticado) {
        window.location.assign(`/entrar?proximo=${encodeURIComponent('/planos')}`);
        return;
      }
      const resp = await window.fetch('/api/billing/checkout', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': me.csrf_token || '',
        },
        body: JSON.stringify({ plano }),
      });
      const dados = await resp.json().catch(() => ({}));
      if (!resp.ok || !dados.checkout_url) {
        mostrarErro(dados.erro || 'Não foi possível iniciar o checkout agora.');
        return;
      }
      window.location.assign(dados.checkout_url);
    } catch {
      mostrarErro('Erro de comunicação ao iniciar o checkout.');
    } finally {
      btn.disabled = false;
    }
  }

  botoes.forEach((btn) => {
    btn.addEventListener('click', () => {
      const plano = btn.dataset.plano || '';
      if (plano) iniciarCheckout(plano, btn);
    });
  });
})();
