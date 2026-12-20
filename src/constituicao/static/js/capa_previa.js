(() => {
  'use strict';

  // Chips de exemplo: preenchem a busca da capa e disparam o mesmo fluxo da digitação.
  const busca = document.getElementById('busca-global');
  document.querySelectorAll('[data-busca-exemplo]').forEach((chip) => {
    chip.addEventListener('click', () => {
      if (!busca) return;
      busca.value = chip.dataset.buscaExemplo || '';
      busca.focus();
      busca.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });

  const btnExpandir = document.querySelector('.capa-previa-expandir');
  const svTexto = document.getElementById('capa-previa-sv-texto');
  if (btnExpandir && svTexto) {
    btnExpandir.addEventListener('click', () => {
      const aberto = svTexto.classList.toggle('expandido');
      btnExpandir.setAttribute('aria-expanded', aberto ? 'true' : 'false');
      btnExpandir.textContent = aberto ? 'Recolher' : 'Ler na íntegra';
    });
  }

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
