(() => {
  'use strict';

  const root = document.getElementById('conteudo-admin');
  if (!root) return;

  const csrfToken = root.dataset.csrf || '';
  const elErro = document.getElementById('admin-erro');
  const elOk = document.getElementById('admin-ok');

  function mostrarErro(msg) {
    if (elOk) elOk.hidden = true;
    if (!elErro) return;
    elErro.textContent = msg;
    elErro.hidden = false;
  }

  function mostrarOk(msg) {
    if (elErro) elErro.hidden = true;
    if (!elOk) return;
    elOk.textContent = msg;
    elOk.hidden = false;
  }

  document.querySelectorAll('form[data-admin-post]').forEach((form) => {
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const url = form.dataset.adminPost;
      const fd = new FormData(form);
      const payload = {};
      fd.forEach((valor, chave) => {
        const txt = String(valor).trim();
        const campo = form.elements.namedItem(chave);
        if (campo && campo.type === 'number' && txt !== '') {
          payload[chave] = Number(txt);
        } else {
          payload[chave] = txt;
        }
      });

      const btn = form.querySelector('button[type="submit"]');
      if (btn) btn.disabled = true;
      try {
        const resp = await fetch(url, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': csrfToken,
          },
          body: JSON.stringify(payload),
        });
        const dados = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          throw new Error(dados.erro || 'Falha ao executar ação administrativa.');
        }
        mostrarOk('Ação registrada e auditada com sucesso.');
        window.setTimeout(() => window.location.reload(), 450);
      } catch (err) {
        mostrarErro(err.message);
        if (btn) btn.disabled = false;
      }
    });
  });
})();
