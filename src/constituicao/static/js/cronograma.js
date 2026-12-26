// Painel e cronograma (ADR-0016): marcar metas, ajustar o plano e registrar estudo de fora.
(() => {
  'use strict';

  const raiz = document.getElementById('conteudo-conta');
  if (!raiz) return;
  const avisar = (texto) => {
    const aviso = document.getElementById('cronograma-aviso');
    if (aviso) aviso.textContent = texto;
  };
  const erroGeral = (texto) => {
    const alvo = document.getElementById('conta-erro');
    alvo.textContent = texto;
    alvo.hidden = !texto;
    if (texto) alvo.scrollIntoView({ block: 'center' });
  };

  async function api(url, metodo, corpo) {
    const resp = await fetch(url, {
      method: metodo,
      credentials: 'same-origin',
      headers: { 'X-CSRF-Token': raiz.dataset.csrf || '', 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo || {}),
    });
    const json = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(json.erro || 'Não foi possível concluir. Tente de novo.');
    return json;
  }

  // Troca só as partes que mudam, sem recarregar: o cronômetro e a rolagem ficam onde estão.
  let pedido = 0;
  async function atualizar() {
    pedido += 1;
    const meu = pedido;
    const resp = await fetch(window.location.pathname, { credentials: 'same-origin' });
    if (!resp.ok) throw new Error('Não foi possível atualizar a página.');
    const novo = new DOMParser().parseFromString(await resp.text(), 'text/html');
    if (meu !== pedido) return;
    const foco = document.activeElement?.dataset?.metaVisto;
    const abertos = [...document.querySelectorAll('[data-vivo] details[open][id]')].map((d) => d.id);
    const expandidas = [...document.querySelectorAll('.crono-semanas[data-todas]')].map((l) => l.id);
    document.querySelectorAll('[data-vivo]').forEach((antigo) => {
      const troca = novo.getElementById(antigo.id);
      if (troca) antigo.replaceChildren(...troca.childNodes);
    });
    abertos.forEach((id) => document.getElementById(id)?.setAttribute('open', ''));
    expandidas.forEach((id) => mostrarSemanas(document.getElementById(id)));
    if (foco) document.querySelector(`[data-meta-visto="${CSS.escape(foco)}"]`)?.focus();
    document.dispatchEvent(new CustomEvent('cf:metas-mudaram'));
  }

  function mostrarSemanas(lista) {
    if (!lista) return;
    lista.dataset.todas = 'sim';
    lista.querySelectorAll('[data-extra]').forEach((li) => { li.hidden = false; });
    const botao = document.querySelector(`[data-ver-semanas][aria-controls="${lista.id}"]`);
    if (botao) botao.hidden = true;
  }

  async function marcar(botao) {
    const { metaVisto: meta, trilha } = botao.dataset;
    const estudado = botao.getAttribute('aria-pressed') !== 'true';
    botao.setAttribute('aria-pressed', String(estudado));
    try {
      if (meta.startsWith('t:')) {
        await api(`/api/conta/trilhas-edital/${encodeURIComponent(trilha)}/teoria/${meta.slice(2)}`, 'PUT', { estudado });
      } else {
        await api(`/api/conta/estudados/${encodeURIComponent(meta)}`, 'POST', { estudado });
      }
      erroGeral('');
      await atualizar();
      avisar(estudado ? 'Meta concluída.' : 'Meta reaberta.');
    } catch (err) {
      botao.setAttribute('aria-pressed', String(!estudado));
      erroGeral(err.message);
    }
  }

  async function excluirSessao(botao) {
    if (botao.dataset.confirmar !== 'sim') {
      botao.dataset.confirmar = 'sim';
      botao.textContent = 'Confirmar';
      avisar('Toque de novo para excluir este registro.');
      return;
    }
    try {
      await api(`/api/conta/sessoes-estudo/${encodeURIComponent(botao.dataset.removerSessao)}`, 'DELETE');
      await atualizar();
      avisar('Registro excluído.');
    } catch (err) {
      erroGeral(err.message);
    }
  }

  document.addEventListener('click', (ev) => {
    const alvo = ev.target.closest('button');
    if (!alvo) return;
    if (alvo.dataset.metaVisto) marcar(alvo);
    else if (alvo.dataset.removerSessao) excluirSessao(alvo);
    else if ('verSemanas' in alvo.dataset) {
      mostrarSemanas(document.getElementById(alvo.getAttribute('aria-controls')));
    } else if ('abrirAjuste' in alvo.dataset) {
      const form = document.getElementById(alvo.getAttribute('aria-controls'));
      form.hidden = !form.hidden;
      alvo.setAttribute('aria-expanded', String(!form.hidden));
      if (!form.hidden) form.elements.data_prova.focus();
    } else if (alvo.dataset.estudar) {
      const { estudar: id, trilha, rotulo, url } = alvo.dataset;
      window.CFCronometro?.estudar({ id, rotulo, trilha_id: trilha });
      if (url) window.location.assign(url);
      else document.querySelector('.painel-cronometro')?.scrollIntoView({ block: 'center' });
    }
  });
  document.addEventListener('focusout', (ev) => {
    if (ev.target.dataset?.confirmar && ev.target.dataset.removerSessao) {
      delete ev.target.dataset.confirmar;
      ev.target.textContent = 'Excluir';
    }
  });

  document.addEventListener('submit', async (ev) => {
    const form = ev.target;
    if ('ajuste' in form.dataset) {
      ev.preventDefault();
      const erro = form.querySelector('[role="alert"]');
      const dias = [...form.querySelectorAll('[name="dia"]:checked')].map((c) => Number(c.value));
      try {
        await api(`/api/conta/trilhas-edital/${encodeURIComponent(form.closest('[data-trilha]').dataset.trilha)}/cronograma`, 'PUT', {
          data_prova: form.elements.data_prova.value,
          dias_semana: dias,
          semanas_revisao: Number(form.elements.semanas_revisao.value),
        });
        await atualizar();
        avisar('Cronograma refeito.');
      } catch (err) {
        erro.textContent = err.message;
        erro.hidden = false;
      }
    } else if (form.id === 'form-registro-manual') {
      ev.preventDefault();
      const dados = new FormData(form);
      const meta = form.elements.meta;
      const botao = form.querySelector('[type="submit"]');
      botao.disabled = true;
      try {
        await api('/api/conta/sessoes-estudo', 'POST', {
          segundos: Number(dados.get('minutos')) * 60,
          data: dados.get('data'),
          atividade: dados.get('atividade'),
          meta: meta ? meta.value : '',
          trilha_id: meta && meta.value ? meta.dataset.trilha : '',
          origem: 'manual',
        });
        form.elements.minutos.value = '';
        erroGeral('');
        await atualizar();
        avisar('Estudo registrado.');
      } catch (err) {
        erroGeral(err.message);
      } finally {
        botao.disabled = false;
      }
    }
  });

  document.addEventListener('cf:estudo-registrado', () => atualizar().catch(() => {}));
  document.addEventListener('cf:dispositivo-estudado', () => atualizar().catch(() => {}));

  // Link do painel para um item do edital abre o item.
  const abrirItem = () => {
    const item = window.location.hash.startsWith('#item-')
      && document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
    if (item) {
      item.open = true;
      item.scrollIntoView({ block: 'start' });
    }
  };
  window.addEventListener('hashchange', abrirItem);
  abrirItem();
})();
