/**
 * Cronômetro de Estudo & Pomodoro persistente no leitor (Etapa S7.4).
 *
 * - Modos: Livre (crescente), Pomodoro 25 min e Bloco 50 min.
 * - Persiste em `localStorage` (`cf_cronometro_v1`) ao navegar entre Títulos.
 * - Registra sessões concluídas em `POST /api/conta/sessoes-estudo` (com CSRF).
 * - 100% compatível com CSP `style-src 'self'` (usa `<progress>` nativo).
 */
(() => {
  'use strict';

  const CHAVE_STORAGE = 'cf_cronometro_v1';
  const MODOS = {
    livre: { rotulo: 'Livre', alvoSeg: 0 },
    pomodoro25: { rotulo: 'Pomodoro 25m', alvoSeg: 25 * 60 },
    bloco50: { rotulo: 'Bloco 50m', alvoSeg: 50 * 60 },
  };

  const controlesVista = document.querySelector('.controles-vista');
  if (!controlesVista) return;

  let csrfToken = '';
  let autenticado = false;
  let ritmoAtual = null;
  let intervaloId = null;
  let popoverEl = null;
  let btnTopo = null;
  let labelTopo = null;
  let avisoConclusaoDisparado = false;

  const estado = carregarEstado();

  function carregarEstado() {
    const padrao = {
      modo: 'pomodoro25',
      rodando: false,
      inicioMs: 0,
      acumuladoMs: 0,
    };
    try {
      const bruto = window.localStorage.getItem(CHAVE_STORAGE);
      if (!bruto) return padrao;
      const obj = JSON.parse(bruto);
      if (!obj || typeof obj !== 'object') return padrao;
      const modo = MODOS[obj.modo] ? obj.modo : 'pomodoro25';
      return {
        modo,
        rodando: Boolean(obj.rodando),
        inicioMs: Number(obj.inicioMs) || 0,
        acumuladoMs: Math.max(0, Number(obj.acumuladoMs) || 0),
      };
    } catch {
      return padrao;
    }
  }

  function salvarEstado() {
    try {
      window.localStorage.setItem(CHAVE_STORAGE, JSON.stringify(estado));
    } catch {
      // Storage indisponível (modo privado)
    }
  }

  function el(tag, attrs = {}, ...filhos) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') node.textContent = String(v);
      else if (k === 'class') node.className = String(v);
      else if (k === 'hidden') node.hidden = Boolean(v);
      else node.setAttribute(k, String(v));
    }
    for (const f of filhos) {
      if (f !== null && f !== undefined && f !== false) node.append(f);
    }
    return node;
  }

  function segundosDecorridos() {
    let ms = estado.acumuladoMs;
    if (estado.rodando && estado.inicioMs > 0) {
      ms += Math.max(0, Date.now() - estado.inicioMs);
    }
    return Math.floor(ms / 1000);
  }

  function formatarRelogio(totalSeg) {
    const s = Math.max(0, Math.floor(totalSeg));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const seg = s % 60;
    const mm = String(m).padStart(2, '0');
    const ss = String(seg).padStart(2, '0');
    return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  }

  function textoDisplayAtual() {
    const dec = segundosDecorridos();
    const alvo = MODOS[estado.modo].alvoSeg;
    if (alvo > 0) {
      const rest = Math.max(0, alvo - dec);
      return formatarRelogio(rest);
    }
    return formatarRelogio(dec);
  }

  function atualizarVisuais() {
    if (!btnTopo || !labelTopo) return;
    const dec = segundosDecorridos();
    const alvo = MODOS[estado.modo].alvoSeg;
    const display = textoDisplayAtual();

    if (estado.rodando || dec > 0) {
      labelTopo.textContent = display;
    } else {
      labelTopo.textContent = 'Cronômetro';
    }
    btnTopo.classList.toggle('cronometro-rodando', estado.rodando);

    if (alvo > 0 && dec >= alvo && estado.rodando && !avisoConclusaoDisparado) {
      avisoConclusaoDisparado = true;
      pausar();
      definirStatus('Ciclo concluído. Clique em "Encerrar e salvar" para registrar seu bloco.');
      return;
    }

    if (!popoverEl) return;
    const visor = popoverEl.querySelector('.cronometro-visor');
    if (visor) visor.textContent = display;

    const btnToggle = popoverEl.querySelector('[data-acao="toggle"]');
    if (btnToggle) {
      btnToggle.textContent = estado.rodando ? 'Pausar' : dec > 0 ? 'Retomar' : 'Iniciar';
    }

    const btnSalvar = popoverEl.querySelector('[data-acao="salvar"]');
    if (btnSalvar) {
      btnSalvar.disabled = dec < 10;
    }

    const btnZerar = popoverEl.querySelector('[data-acao="zerar"]');
    if (btnZerar) {
      btnZerar.disabled = dec === 0 && !estado.rodando;
    }
  }

  function definirStatus(msg) {
    if (!popoverEl) return;
    const st = popoverEl.querySelector('.cronometro-status');
    if (st) st.textContent = msg;
  }

  function renderizarResumoRitmo() {
    if (!popoverEl || !ritmoAtual) return;
    const resumoEl = popoverEl.querySelector('.cronometro-meta-texto');
    const progEl = popoverEl.querySelector('.cronometro-meta-prog');
    if (!resumoEl || !progEl) return;
    const minHoje = ritmoAtual.hoje.minutos_estudados || 0;
    const metaMin = ritmoAtual.meta.meta_diaria_minutos || 30;
    const seq = ritmoAtual.sequencia_atual || 0;
    const seqTxt = seq > 0 ? ` · ${seq} dia${seq === 1 ? '' : 's'} seguidos` : '';
    resumoEl.textContent = `Hoje: ${minHoje} de ${metaMin} min${seqTxt}`;
    progEl.value = ritmoAtual.hoje.percentual_minutos || 0;
    progEl.textContent = `${ritmoAtual.hoje.percentual_minutos || 0}%`;
  }

  function iniciar() {
    if (estado.rodando) return;
    avisoConclusaoDisparado = false;
    estado.rodando = true;
    estado.inicioMs = Date.now();
    salvarEstado();
    garantirIntervalo();
    atualizarVisuais();
  }

  function pausar() {
    if (!estado.rodando) return;
    estado.acumuladoMs += Math.max(0, Date.now() - estado.inicioMs);
    estado.inicioMs = 0;
    estado.rodando = false;
    salvarEstado();
    pararIntervalo();
    atualizarVisuais();
  }

  function zerar() {
    estado.rodando = false;
    estado.inicioMs = 0;
    estado.acumuladoMs = 0;
    avisoConclusaoDisparado = false;
    salvarEstado();
    pararIntervalo();
    atualizarVisuais();
    definirStatus('');
  }

  function trocarModo(novoModo) {
    if (!MODOS[novoModo] || novoModo === estado.modo) return;
    zerar();
    estado.modo = novoModo;
    salvarEstado();
    if (popoverEl) {
      popoverEl.querySelectorAll('.cronometro-modo-btn').forEach((b) => {
        const ativo = b.dataset.modo === novoModo;
        b.classList.toggle('ativo', ativo);
        b.setAttribute('aria-pressed', String(ativo));
      });
    }
    atualizarVisuais();
  }

  async function encerrarESalvar() {
    const dec = segundosDecorridos();
    if (dec < 10) {
      definirStatus('Estude pelo menos 10 segundos antes de salvar a sessão.');
      return;
    }
    pausar();
    const alvo = MODOS[estado.modo].alvoSeg;
    const pomodoros = alvo > 0 && dec >= alvo ? 1 : 0;
    const btnSalvar = popoverEl ? popoverEl.querySelector('[data-acao="salvar"]') : null;
    if (btnSalvar) btnSalvar.disabled = true;
    definirStatus('Salvando sessão na sua conta…');

    try {
      const resp = await fetch('/api/conta/sessoes-estudo', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrfToken,
        },
        body: JSON.stringify({
          segundos: Math.min(14400, dec),
          pomodoros,
        }),
      });
      const dados = await resp.json().catch(() => ({}));
      if (resp.ok && dados.ritmo) {
        ritmoAtual = dados.ritmo;
        zerar();
        renderizarResumoRitmo();
        const mins = Math.max(1, Math.round(dec / 60));
        definirStatus(`Sessão registrada (+${mins} min).`);
      } else {
        definirStatus(dados.erro || 'Não foi possível salvar a sessão.');
      }
    } catch {
      definirStatus('Falha de conexão ao salvar a sessão.');
    } finally {
      atualizarVisuais();
    }
  }

  function garantirIntervalo() {
    if (intervaloId !== null) return;
    intervaloId = window.setInterval(atualizarVisuais, 1000);
  }

  function pararIntervalo() {
    if (intervaloId === null) return;
    window.clearInterval(intervaloId);
    intervaloId = null;
  }

  function construirUI() {
    const wrap = el('div', { class: 'cronometro-wrap' });

    const icone = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    icone.setAttribute('width', '14');
    icone.setAttribute('height', '14');
    icone.setAttribute('viewBox', '0 0 16 16');
    icone.setAttribute('fill', 'none');
    icone.setAttribute('stroke', 'currentColor');
    icone.setAttribute('stroke-width', '1.5');
    icone.setAttribute('aria-hidden', 'true');
    const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    c.setAttribute('cx', '8');
    c.setAttribute('cy', '8.5');
    c.setAttribute('r', '5.5');
    const p1 = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p1.setAttribute('d', 'M8 5.5V8.5L10.2 9.8M6 1.8H10');
    icone.append(c, p1);

    labelTopo = el('span', { text: 'Cronômetro' });
    btnTopo = el(
      'button',
      {
        type: 'button',
        class: 'btn-vista btn-cronometro-topo',
        id: 'btn-cronometro-topo',
        'aria-expanded': 'false',
        'aria-controls': 'popover-cronometro',
        title: 'Cronômetro de estudo e Pomodoro',
      },
      icone,
      labelTopo,
    );

    popoverEl = el('div', {
      class: 'cronometro-popover',
      id: 'popover-cronometro',
      role: 'dialog',
      'aria-label': 'Cronômetro de estudo',
      hidden: true,
    });

    const barraModos = el('div', { class: 'cronometro-modos', role: 'group', 'aria-label': 'Modo' });
    for (const [chave, cfg] of Object.entries(MODOS)) {
      const ativo = chave === estado.modo;
      const b = el('button', {
        type: 'button',
        class: `cronometro-modo-btn${ativo ? ' ativo' : ''}`,
        'data-modo': chave,
        'aria-pressed': String(ativo),
        text: cfg.rotulo,
      });
      b.addEventListener('click', () => trocarModo(chave));
      barraModos.append(b);
    }

    const visor = el('div', { class: 'cronometro-visor', text: textoDisplayAtual() });
    const acoes = el(
      'div',
      { class: 'cronometro-acoes' },
      el('button', {
        type: 'button',
        class: 'btn-cronometro-primario',
        'data-acao': 'toggle',
        text: 'Iniciar',
      }),
      el('button', {
        type: 'button',
        class: 'btn-acao-discreta',
        'data-acao': 'salvar',
        text: 'Encerrar e salvar',
      }),
      el('button', {
        type: 'button',
        class: 'btn-acao-discreta',
        'data-acao': 'zerar',
        text: 'Zerar',
      }),
    );

    acoes.querySelector('[data-acao="toggle"]').addEventListener('click', () => {
      if (estado.rodando) pausar();
      else iniciar();
    });
    acoes.querySelector('[data-acao="salvar"]').addEventListener('click', encerrarESalvar);
    acoes.querySelector('[data-acao="zerar"]').addEventListener('click', zerar);

    const status = el('p', { class: 'cronometro-status', role: 'status' });
    const metaBox = el(
      'div',
      { class: 'cronometro-meta-box' },
      el('span', { class: 'cronometro-meta-texto', text: 'Carregando ritmo de hoje…' }),
      el('progress', {
        class: 'leitor-progresso-nativa cronometro-meta-prog',
        value: '0',
        max: '100',
        'aria-label': 'Meta diária de estudo',
      }),
      el('a', {
        href: '/conta#ritmo-estudo',
        class: 'leitor-progresso-link',
        text: 'Ajustar meta diária →',
      }),
    );

    popoverEl.append(barraModos, visor, acoes, status, metaBox);
    wrap.append(btnTopo, popoverEl);
    controlesVista.append(wrap);

    btnTopo.addEventListener('click', (ev) => {
      ev.stopPropagation();
      const abrir = popoverEl.hidden;
      popoverEl.hidden = !abrir;
      btnTopo.setAttribute('aria-expanded', String(abrir));
      if (abrir) {
        atualizarVisuais();
        carregarRitmo();
      }
    });

    document.addEventListener('click', (ev) => {
      if (!popoverEl.hidden && !wrap.contains(ev.target)) {
        popoverEl.hidden = true;
        btnTopo.setAttribute('aria-expanded', 'false');
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && !popoverEl.hidden) {
        popoverEl.hidden = true;
        btnTopo.setAttribute('aria-expanded', 'false');
      }
    });

    if (estado.rodando) garantirIntervalo();
    atualizarVisuais();
  }

  async function carregarRitmo() {
    if (!autenticado) return;
    try {
      const resp = await fetch('/api/conta/ritmo-estudo', { credentials: 'same-origin' });
      if (!resp.ok) return;
      ritmoAtual = await resp.json();
      renderizarResumoRitmo();
    } catch {
      // Silencioso
    }
  }

  async function inicializar() {
    try {
      const resp = await fetch('/api/conta/me', { credentials: 'same-origin' });
      if (!resp.ok) return;
      const dados = await resp.json();
      if (!dados.autenticado) return;
      autenticado = true;
      csrfToken = dados.csrf_token || '';
      construirUI();
      carregarRitmo();
    } catch {
      // Silencioso
    }
  }

  inicializar();
})();
