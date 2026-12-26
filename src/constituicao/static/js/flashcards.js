// Revisão editorial de flashcards (sessão focada 1-a-1 + acervo filtrável, sem reload).
(() => {
  'use strict';

  const root = document.getElementById('conteudo-conta');
  const secao = document.getElementById('secao-flashcards');
  if (!root || !secao) return;

  const csrfToken = root.dataset.csrf || '';
  const elErro = document.getElementById('conta-erro');
  const statusEl = document.getElementById('fc-status');
  const blocoSessao = document.getElementById('fc-sessao');
  const blocoAcervo = document.getElementById('fc-acervo');
  const btnModoSessao = document.getElementById('fc-btn-modo-sessao');
  const btnModoAcervo = document.getElementById('fc-btn-modo-acervo');
  const progressoWrap = document.getElementById('fc-progresso-wrap');
  const progressoEl = document.getElementById('fc-progresso');
  const progressoRotulo = document.getElementById('fc-progresso-rotulo');
  const palco = document.getElementById('fc-palco');
  const concluida = document.getElementById('fc-sessao-concluida');
  const pendentesNum = document.getElementById('fc-pendentes-num');
  const tabPendentesNum = document.getElementById('fc-tab-pendentes-num');
  const ativosNum = document.getElementById('fc-ativos-num');
  const tabTodosNum = document.getElementById('fc-tab-todos-num');

  function avisarErro(msg) {
    if (!elErro) return;
    elErro.textContent = msg;
    elErro.hidden = false;
  }

  function anunciar(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  async function apiJson(url, metodo, corpo = null) {
    const headers = { 'X-CSRF-Token': csrfToken };
    const opts = { method: metodo, credentials: 'same-origin', headers };
    if (corpo !== null) {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(corpo);
    }
    const resp = await fetch(url, opts);
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(dados.erro || 'Não foi possível concluir a operação.');
    }
    return dados;
  }

  function alternarModo(modo) {
    const ehSessao = modo === 'sessao';
    if (blocoSessao) blocoSessao.hidden = !ehSessao;
    if (blocoAcervo) blocoAcervo.hidden = ehSessao;
    if (btnModoSessao) btnModoSessao.setAttribute('aria-pressed', String(ehSessao));
    if (btnModoAcervo) btnModoAcervo.setAttribute('aria-pressed', String(!ehSessao));
  }

  btnModoSessao?.addEventListener('click', () => alternarModo('sessao'));
  btnModoAcervo?.addEventListener('click', () => alternarModo('acervo'));
  secao.querySelectorAll('[data-fc-ir-acervo]').forEach((btn) => {
    btn.addEventListener('click', () => alternarModo('acervo'));
  });

  // --- Sessão focada (1 cartão por vez) ---
  const fila = palco ? Array.from(palco.querySelectorAll('[data-fc-sessao-card]')) : [];
  const totalInicial = fila.length;
  let indiceAtual = 0;
  let revisadosNaSessao = 0;

  function atualizarContadoresPendentes() {
    const restantes = Math.max(0, totalInicial - revisadosNaSessao);
    if (pendentesNum) pendentesNum.textContent = String(restantes);
    if (tabPendentesNum) tabPendentesNum.textContent = String(restantes);
    if (progressoEl) progressoEl.value = revisadosNaSessao;
    if (progressoRotulo && restantes > 0) {
      progressoRotulo.textContent = `Cartão ${revisadosNaSessao + 1} de ${totalInicial} para hoje`;
    }
  }

  function cartaoVisivel() {
    if (!blocoSessao || blocoSessao.hidden) return null;
    return fila[indiceAtual] || null;
  }

  function revelarCartao(card) {
    if (!card) return;
    const id = card.dataset.fcSessaoCard;
    const verso = card.querySelector(`[data-fc-verso="${CSS.escape(id)}"]`);
    const btn = card.querySelector(`[data-mostrar-verso="${CSS.escape(id)}"]`);
    if (verso && verso.hidden) {
      verso.hidden = false;
      if (btn) btn.hidden = true;
      verso.querySelector('[data-qualidade="bom"]')?.focus({ preventScroll: true });
    }
  }

  function formatarProximaData(iso, dias) {
    if (!iso || iso.length < 10) return dias === 1 ? 'amanhã' : `em ${dias} dias`;
    if (dias === 1) return `amanhã (${iso.slice(8, 10)}/${iso.slice(5, 7)})`;
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)} (em ${dias} dias)`;
  }

  function atualizarCartaoNoAcervo(cardId, iso) {
    const item = document.querySelector(`#lista-flashcards [data-card-id="${CSS.escape(cardId)}"]`);
    const badge = item?.querySelector('.fc-badge-status');
    if (badge && iso && iso.length >= 10) {
      badge.dataset.estado = 'agendado';
      badge.textContent = `Em ${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
    }
  }

  function avancarFila() {
    if (fila[indiceAtual]) fila[indiceAtual].hidden = true;
    indiceAtual += 1;
    revisadosNaSessao += 1;
    atualizarContadoresPendentes();

    const proximo = fila[indiceAtual];
    if (proximo) {
      proximo.hidden = false;
      proximo.querySelector('[data-mostrar-verso]')?.focus({ preventScroll: true });
    } else {
      if (progressoWrap) progressoWrap.hidden = true;
      if (palco) palco.hidden = true;
      if (concluida) {
        concluida.hidden = false;
        concluida.querySelector('h3')?.focus?.({ preventScroll: true });
      }
    }
  }

  secao.querySelectorAll('[data-mostrar-verso]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const card = btn.closest('[data-fc-sessao-card]');
      if (card) {
        revelarCartao(card);
        return;
      }
      const id = btn.dataset.mostrarVerso;
      const box = secao.querySelector(`[data-fc-verso="${CSS.escape(id)}"]`);
      if (box) {
        box.hidden = false;
        btn.hidden = true;
      }
    });
  });

  secao.querySelectorAll('[data-revisar-fc]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const card = btn.closest('[data-fc-sessao-card]');
      const id = btn.dataset.revisarFc;
      const qualidade = btn.dataset.qualidade;
      if (!id || !qualidade) return;
      const botoes = card ? card.querySelectorAll('[data-revisar-fc]') : [btn];
      botoes.forEach((b) => {
        b.disabled = true;
      });
      try {
        const dados = await apiJson(`/api/conta/flashcards/${encodeURIComponent(id)}/revisar`, 'POST', {
          qualidade,
        });
        const fc = dados.flashcard || {};
        const prox = formatarProximaData(fc.proxima_revisao_em, Number(fc.intervalo_dias) || 1);
        atualizarCartaoNoAcervo(id, fc.proxima_revisao_em);
        anunciar(`Revisão salva · volta ${prox}.`);
        if (card) {
          avancarFila();
        } else {
          window.location.reload();
        }
      } catch (err) {
        botoes.forEach((b) => {
          b.disabled = false;
        });
        avisarErro(err.message);
      }
    });
  });

  // Atalhos de teclado na sessão focada: Espaço revela; 1-4 avaliam.
  const ATALHO_QUALIDADE = { '1': 'errei', '2': 'dificil', '3': 'bom', '4': 'facil' };
  document.addEventListener('keydown', (ev) => {
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const alvo = ev.target;
    if (alvo && /^(INPUT|TEXTAREA|SELECT)$/.test(alvo.tagName)) return;
    const card = cartaoVisivel();
    if (!card || card.hidden) return;
    const id = card.dataset.fcSessaoCard;
    const verso = card.querySelector(`[data-fc-verso="${CSS.escape(id)}"]`);
    if (ev.code === 'Space' && verso && verso.hidden) {
      ev.preventDefault();
      revelarCartao(card);
      return;
    }
    const q = ATALHO_QUALIDADE[ev.key];
    if (q && verso && !verso.hidden) {
      const botao = verso.querySelector(`[data-qualidade="${q}"]`);
      if (botao && !botao.disabled) {
        ev.preventDefault();
        botao.click();
      }
    }
  });

  // --- Filtro no acervo e exclusão com confirmação em dois cliques ---
  const campoBusca = document.getElementById('fc-busca');
  const vazioBusca = document.getElementById('fc-busca-vazio');
  if (campoBusca) {
    campoBusca.addEventListener('input', () => {
      const q = campoBusca.value.trim().toLowerCase();
      let visiveis = 0;
      document.querySelectorAll('#lista-flashcards .conta-fc-card').forEach((item) => {
        const ok = !q || (item.dataset.busca || '').includes(q);
        item.hidden = !ok;
        if (ok) visiveis += 1;
      });
      if (vazioBusca) vazioBusca.hidden = visiveis > 0;
    });
  }

  secao.querySelectorAll('[data-remover-flashcard]').forEach((btn) => {
    let temporizador = null;
    btn.addEventListener('click', async () => {
      const id = btn.dataset.removerFlashcard;
      if (!id) return;
      if (btn.dataset.confirmando !== '1') {
        btn.dataset.confirmando = '1';
        btn.textContent = 'Confirmar exclusão';
        temporizador = window.setTimeout(() => {
          btn.dataset.confirmando = '';
          btn.textContent = 'Excluir';
        }, 4000);
        return;
      }
      window.clearTimeout(temporizador);
      btn.disabled = true;
      try {
        await apiJson(`/api/conta/flashcards/${encodeURIComponent(id)}`, 'DELETE');
        const li = btn.closest('.conta-fc-card');
        li?.remove();
        const restantesAtivos = document.querySelectorAll('#lista-flashcards .conta-fc-card').length;
        if (ativosNum) ativosNum.textContent = String(restantesAtivos);
        if (tabTodosNum) tabTodosNum.textContent = String(restantesAtivos);
        anunciar('Cartão excluído.');
        if (restantesAtivos === 0) window.location.reload();
      } catch (err) {
        btn.disabled = false;
        btn.dataset.confirmando = '';
        btn.textContent = 'Excluir';
        avisarErro(err.message);
      }
    });
  });
})();
