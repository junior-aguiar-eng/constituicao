(() => {
  'use strict';

  const box = document.getElementById('capa-previa-questao');
  if (!box) return;

  const gabarito = (box.dataset.gabarito || 'E').toUpperCase();
  const feedback = document.getElementById('capa-previa-feedback');
  const botoes = box.querySelectorAll('[data-resposta-previa]');

  botoes.forEach((btn) => {
    btn.addEventListener('click', () => {
      const escolha = (btn.dataset.respostaPrevia || '').toUpperCase();
      const acertou = escolha === gabarito;
      botoes.forEach((b) => {
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
        b.classList.remove('selecionada', 'correta', 'incorreta');
      });
      btn.classList.add('selecionada', acertou ? 'correta' : 'incorreta');
      if (feedback) {
        feedback.hidden = false;
        feedback.dataset.status = acertou ? 'acerto' : 'erro';
        const titulo = feedback.querySelector('.capa-previa-fb-status');
        if (titulo) {
          titulo.textContent = acertou
            ? 'Correto — Gabarito: Errado.'
            : 'Incorreto — Gabarito: Errado.';
        }
      }
    });
  });
})();
