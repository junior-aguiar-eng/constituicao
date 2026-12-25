(function () {
  'use strict';

  const CHIPS_RAPIDOS = [
    'Qual a exceção à regra neste dispositivo?',
    'O que mudou após a última Emenda Constitucional?',
    'Como a FGV costuma cobrar este dispositivo?',
    'Qual a relação com outros artigos e precedentes do STF?',
  ];

  let sessaoAtual = null;
  let dispAtual = null;
  let rotuloAtual = '';
  let drawerEl = null;

  let versao = 0;
  let origemFoco = null;

  function foraDoPainel(painel, ev) {
    const caixa = painel.getBoundingClientRect();
    return ev.clientX < caixa.left || ev.clientX > caixa.right;
  }

  function criarDrawer() {
    if (drawerEl) return drawerEl;
    const painel = document.createElement('dialog');
    painel.id = 'tutor-drawer';
    painel.className = 'tutor-drawer';
    painel.setAttribute('aria-labelledby', 'tutor-drawer-titulo');
    painel.addEventListener('click', (ev) => {
      if (ev.target === painel && foraDoPainel(painel, ev)) painel.close();
    });
    // O botão que abriu o Tutor fica em um menu já fechado: o foco volta para o menu.
    painel.addEventListener('close', () => {
      const menu = origemFoco?.closest('.acoes-mais')?.querySelector('summary');
      (menu || origemFoco)?.focus({ preventScroll: true });
    });

    const topo = document.createElement('div');
    topo.className = 'tutor-drawer-topo';
    const tituloWrap = document.createElement('div');
    const kicker = document.createElement('p');
    kicker.className = 'leitor-kicker';
    kicker.textContent = 'Tutor Tira-Dúvidas · Pro+';
    const titulo = document.createElement('h2');
    titulo.id = 'tutor-drawer-titulo';
    titulo.textContent = 'Dispositivo constitucional';
    tituloWrap.append(kicker, titulo);

    const btnFechar = document.createElement('button');
    btnFechar.type = 'button';
    btnFechar.className = 'btn-acao-discreta';
    btnFechar.textContent = 'Fechar';
    btnFechar.addEventListener('click', () => {
      painel.close();
    });
    const novo = document.createElement('button');
    novo.type = 'button';
    novo.className = 'btn-acao-discreta';
    novo.textContent = 'Nova sessão';
    novo.addEventListener('click', () => abrirTutorPara(dispAtual, rotuloAtual, true));
    topo.append(tituloWrap, novo, btnFechar);

    const chips = document.createElement('div');
    chips.className = 'tutor-chips';
    CHIPS_RAPIDOS.forEach((texto) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'tutor-chip';
      b.textContent = texto;
      b.addEventListener('click', () => {
        const inp = painel.querySelector('#tutor-input');
        if (inp) {
          inp.value = texto;
          inp.focus();
        }
      });
      chips.appendChild(b);
    });

    const hist = document.createElement('div');
    hist.id = 'tutor-historico';
    hist.className = 'tutor-historico';
    hist.setAttribute('aria-live', 'polite');

    const alerta = document.createElement('p');
    alerta.id = 'tutor-alerta';
    alerta.className = 'revisao-alerta erro';
    alerta.hidden = true;

    const form = document.createElement('form');
    form.id = 'tutor-form';
    form.className = 'tutor-form';
    const inp = document.createElement('textarea');
    inp.id = 'tutor-input';
    inp.rows = 2;
    inp.maxLength = 800;
    inp.required = true;
    inp.setAttribute('aria-label', 'Sua pergunta ao Tutor');
    inp.placeholder = 'Pergunte sobre este dispositivo ou seus precedentes do STF (máx. 800 caracteres)...';

    const rodapeForm = document.createElement('div');
    rodapeForm.className = 'tutor-form-rodape';
    const statusTurnos = document.createElement('span');
    statusTurnos.id = 'tutor-turnos';
    statusTurnos.className = 'conta-item-meta';
    statusTurnos.textContent = 'Até 8 turnos por sessão';
    const btnEnviar = document.createElement('button');
    btnEnviar.type = 'submit';
    btnEnviar.className = 'btn-proximo-titulo';
    btnEnviar.textContent = 'Enviar →';
    rodapeForm.append(statusTurnos, btnEnviar);
    form.append(inp, rodapeForm);

    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const msg = inp.value.trim();
      if (!msg || !dispAtual) return;
      alerta.hidden = true;
      const envio = versao;
      btnEnviar.disabled = true;
      try {
        const me = await fetch('/api/conta/me', { credentials: 'same-origin' });
        const usuario = await me.json();
        if (envio !== versao) return;
        if (!usuario.autenticado) {
          alerta.textContent = 'Entre na sua conta para consultar o Tutor.';
          alerta.hidden = false;
          return;
        }
        const resp = await fetch('/api/ia/tutor', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': usuario.csrf_token,
          },
          body: JSON.stringify({
            dispositivo_id: dispAtual,
            mensagem: msg,
            sessao_id: sessaoAtual,
          }),
        });
        const dados = await resp.json().catch(() => ({}));
        if (envio !== versao) return;
        if (!resp.ok) {
          alerta.textContent = dados.erro || 'Não foi possível consultar o Tutor.';
          if (dados.requer_pro_plus && dados.url_planos) {
            const link = document.createElement('a');
            link.href = dados.url_planos;
            link.textContent = ' Conhecer Pro+ Aprovação →';
            alerta.appendChild(link);
          }
          alerta.hidden = false;
          return;
        }
        sessaoAtual = dados.sessao_id || sessaoAtual;
        statusTurnos.dataset.esgotado = dados.turnos_usuario >= dados.limite_turnos ? '1' : '0';
        inp.value = '';
        renderizarMensagens(dados.mensagens || []);
        statusTurnos.textContent = `Turno ${dados.turnos_usuario || 1} de ${dados.limite_turnos || 8}`;
      } catch (_err) {
        if (envio !== versao) return;
        alerta.textContent = 'Erro de conexão ao consultar o Tutor.';
        alerta.hidden = false;
      } finally {
        if (envio === versao) btnEnviar.disabled = statusTurnos.dataset.esgotado === '1';
      }
    });

    painel.append(topo, chips, hist, alerta, form);
    document.body.appendChild(painel);
    drawerEl = painel;
    return painel;
  }

  function renderizarMensagens(mensagens) {
    const hist = document.getElementById('tutor-historico');
    if (!hist) return;
    hist.replaceChildren();
    mensagens.forEach((m) => {
      const box = document.createElement('div');
      box.className = m.papel === 'usuario' ? 'tutor-msg usuario' : 'tutor-msg tutor';
      const p = document.createElement('p');
      p.textContent = String(m.texto || '');
      box.appendChild(p);
      if (Array.isArray(m.citacoes_oficiais) && m.citacoes_oficiais.length) {
        const cits = document.createElement('div');
        cits.className = 'tutor-citacoes';
        m.citacoes_oficiais.forEach((c) => {
          const a = document.createElement('a');
          a.href = String(c.url || '#');
          a.textContent = String(c.rotulo || 'Fonte oficial');
          cits.appendChild(a);
        });
        box.appendChild(cits);
      }
      hist.appendChild(box);
    });
    hist.scrollTop = hist.scrollHeight;
  }

  function abrirTutorPara(dispositivoId, rotulo, nova = false) {
    const drawer = criarDrawer();
    if (nova || dispAtual !== dispositivoId) {
      versao++;
      drawer.querySelector('#tutor-input').value = '';
      drawer.querySelector('#tutor-turnos').dataset.esgotado = '0';
      drawer.querySelector('button[type="submit"]').disabled = false;
      dispAtual = dispositivoId;
      rotuloAtual = rotulo || dispositivoId;
      sessaoAtual = null;
      const hist = document.getElementById('tutor-historico');
      if (hist) hist.replaceChildren();
      const turnos = document.getElementById('tutor-turnos');
      if (turnos) turnos.textContent = 'Até 8 turnos por sessão';
    }
    const tit = document.getElementById('tutor-drawer-titulo');
    if (tit) tit.textContent = rotuloAtual;
    const alerta = document.getElementById('tutor-alerta');
    if (alerta) alerta.hidden = true;
    if (!drawer.open) drawer.showModal();
    const inp = document.getElementById('tutor-input');
    if (inp) inp.focus();
  }

  function injetarBotoesTutor() {
    document.querySelectorAll('.tl-acoes-ficha').forEach((barra) => {
      if (barra.querySelector('.btn-abrir-tutor')) return;
      const origem = window.CFMesa.origemDoCartao(barra);
      if (!origem.id) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn-acao-discreta btn-abrir-tutor';
      btn.textContent = 'Tutor IA (Pro+)';
      btn.addEventListener('click', () => {
        origemFoco = btn;
        abrirTutorPara(origem.id, origem.rotulo);
      });
      barra.appendChild(btn);
    });
  }

  const obs = new MutationObserver(() => injetarBotoesTutor());
  if (window.CFMesa?.CONTAS_ATIVAS) {
    obs.observe(document.body, { childList: true, subtree: true });
    injetarBotoesTutor();
  }
})();
