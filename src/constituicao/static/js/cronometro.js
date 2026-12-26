/**
 * Cronômetro de estudo (S7.4, ADR-0016): mede o tempo de uma meta e o guarda no registro.
 *
 * - Modos: Livre, 25 min com pausa de 5 e 50 min com pausa de 10.
 * - O estado fica em `localStorage` (`cf_cronometro_v1`) e vale para todas as páginas e abas.
 * - Bloco completo é salvo sozinho, com a duração do bloco, mesmo se a página estava fechada.
 * - Sem conexão, a sessão espera em `cf_cronometro_fila_v1` e segue na próxima abertura. O id da
 *   sessão impede que o mesmo tempo seja somado duas vezes.
 * - Sem estilo em linha: a CSP só aceita `style-src 'self'`.
 */
(() => {
  'use strict';

  const CHAVE = 'cf_cronometro_v1';
  const CHAVE_FILA = 'cf_cronometro_fila_v1';
  const MODOS = {
    livre: { rotulo: 'Livre', alvo: 0, pausa: 0 },
    pomodoro25: { rotulo: '25 min', alvo: 25 * 60, pausa: 5 * 60 },
    bloco50: { rotulo: '50 min', alvo: 50 * 60, pausa: 10 * 60 },
  };
  const ATIVIDADES = {
    leitura: 'Leitura da CF e julgados',
    questoes: 'Questões',
    revisao: 'Revisão',
    teoria: 'Doutrina e teoria',
    outro: 'Outro estudo',
  };
  const MINIMO_SEG = 10;
  const MAXIMO_SEG = 4 * 60 * 60;
  const PADRAO = {
    modo: 'pomodoro25', rodando: false, inicioMs: 0, acumuladoMs: 0,
    id: '', fase: 'foco', meta: null, atividade: '', conta: '', som: true,
  };

  const leitor = document.querySelector('.controles-vista');
  const lugar = document.querySelector('[data-cronometro]');
  if (!leitor && !lugar) return;
  const emPainel = !leitor && lugar.dataset.cronometro === 'painel';
  const atividadeDaPagina = (lugar && lugar.dataset.atividade) || 'leitura';
  const tituloOriginal = document.title;

  let csrf = '';
  let conta = '';
  let metasHoje = [];
  let raiz = null; // conteúdo do cronômetro
  let botao = null; // abre o painel suspenso, quando houver
  let encerrando = false;
  let estado = carregar();

  function ler(chave, padrao) {
    try {
      return JSON.parse(window.localStorage.getItem(chave)) || padrao;
    } catch {
      return padrao;
    }
  }

  function gravar(chave, valor) {
    try {
      window.localStorage.setItem(chave, JSON.stringify(valor));
    } catch {
      // Navegador sem armazenamento: o cronômetro vale só nesta página.
    }
  }

  function carregar() {
    const bruto = ler(CHAVE, {});
    const lido = { ...PADRAO, ...bruto };
    if (!MODOS[lido.modo]) lido.modo = PADRAO.modo;
    if (!ATIVIDADES[lido.atividade]) lido.atividade = '';
    lido.inicioMs = Number(lido.inicioMs) || 0;
    lido.acumuladoMs = Math.max(0, Number(lido.acumuladoMs) || 0);
    return lido;
  }

  function salvar(mudancas) {
    estado = { ...estado, ...mudancas };
    gravar(CHAVE, estado);
  }

  const novoId = () => Array.from(
    window.crypto.getRandomValues(new Uint8Array(12)),
    (b) => b.toString(16).padStart(2, '0'),
  ).join('');

  const diaDeBrasilia = (ms) => new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date(ms));

  function el(nome, attrs = {}, ...filhos) {
    const no = document.createElement(nome);
    Object.entries(attrs).forEach(([k, v]) => {
      if (v === null || v === undefined || v === false) return;
      if (k === 'text') no.textContent = v;
      else if (k === 'class') no.className = v;
      else if (v === true) no.setAttribute(k, '');
      else no.setAttribute(k, v);
    });
    no.append(...filhos.filter(Boolean));
    return no;
  }

  const parte = (nome) => raiz.querySelector(`[data-parte="${nome}"]`);

  function decorridos() {
    const ms = estado.acumuladoMs + (estado.rodando ? Math.max(0, Date.now() - estado.inicioMs) : 0);
    return Math.floor(ms / 1000);
  }

  const alvoDaFase = () => MODOS[estado.modo][estado.fase === 'pausa' ? 'pausa' : 'alvo'];

  function relogio(total) {
    const h = Math.floor(total / 3600);
    const resto = [Math.floor((total % 3600) / 60), total % 60].map((n) => String(n).padStart(2, '0'));
    return (h ? [h, ...resto] : resto).join(':');
  }

  const visor = () => {
    const alvo = alvoDaFase();
    return relogio(alvo ? Math.max(0, alvo - decorridos()) : decorridos());
  };

  function avisar(mensagem) {
    if (raiz) parte('aviso').textContent = mensagem || '';
  }

  function tocar() {
    if (!estado.som) return;
    try {
      const audio = new window.AudioContext();
      const onda = audio.createOscillator();
      const volume = audio.createGain();
      volume.gain.setValueAtTime(0.12, audio.currentTime);
      volume.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.9);
      onda.frequency.value = 660;
      onda.connect(volume).connect(audio.destination);
      onda.start();
      onda.stop(audio.currentTime + 0.9);
      onda.onended = () => audio.close();
    } catch {
      // Sem áudio, o título da página e o aviso já mostram o fim do bloco.
    }
  }

  // --- Registro -----------------------------------------------------------

  function enfileirar(segundos, fimMs, pomodoros) {
    const meta = estado.meta || {};
    const corpo = {
      id: estado.id || novoId(),
      segundos: Math.min(MAXIMO_SEG, Math.floor(segundos)),
      pomodoros,
      data: diaDeBrasilia(fimMs),
      atividade: estado.atividade || atividadeDaPagina,
      meta: meta.id || '',
      trilha_id: meta.trilha_id || '',
    };
    gravar(CHAVE_FILA, [...ler(CHAVE_FILA, []), { conta, corpo }]);
  }

  /** Envia o que está na fila. Devolve a mensagem de erro, ou vazio quando tudo foi salvo. */
  async function enviarFila() {
    let falha = '';
    for (const item of ler(CHAVE_FILA, []).filter((i) => i.conta === conta)) {
      let descartar = true;
      try {
        const resp = await fetch('/api/conta/sessoes-estudo', {
          method: 'POST',
          credentials: 'same-origin',
          keepalive: true,
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
          body: JSON.stringify(item.corpo),
        });
        const dados = await resp.json().catch(() => ({}));
        if (resp.ok) {
          mostrarHoje(dados.ritmo);
          document.dispatchEvent(new CustomEvent('cf:estudo-registrado'));
        } else {
          falha = dados.erro || 'Não foi possível salvar o tempo agora.';
          descartar = resp.status === 400;
        }
      } catch {
        falha = 'Sem conexão. O tempo está guardado e será enviado quando ela voltar.';
        descartar = false;
      }
      if (descartar) {
        gravar(CHAVE_FILA, ler(CHAVE_FILA, []).filter((i) => i.corpo.id !== item.corpo.id));
      }
    }
    return falha;
  }

  async function marcarEstudado(meta) {
    const url = meta.id.startsWith('t:')
      ? `/api/conta/trilhas-edital/${encodeURIComponent(meta.trilha_id)}/teoria/${meta.id.slice(2)}`
      : `/api/conta/estudados/${encodeURIComponent(meta.id)}`;
    const resp = await fetch(url, {
      method: meta.id.startsWith('t:') ? 'PUT' : 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ estudado: true }),
    });
    if (!resp.ok) throw new Error('O tempo foi salvo, mas não consegui marcar como estudado.');
    document.dispatchEvent(new CustomEvent('cf:dispositivo-estudado', { detail: { slug: meta.id } }));
  }

  // --- Comandos -----------------------------------------------------------

  function iniciar() {
    const novo = !estado.id;
    const meta = estado.meta || (novo ? metaAberta() : null);
    salvar({
      rodando: true,
      inicioMs: Date.now(),
      id: estado.id || novoId(),
      conta,
      meta,
      atividade: estado.atividade || atividadeDaPagina,
    });
    encerrando = false;
    avisar('');
    desenhar();
  }

  function pausar() {
    salvar({
      acumuladoMs: estado.acumuladoMs + Math.max(0, Date.now() - estado.inicioMs),
      inicioMs: 0,
      rodando: false,
    });
    desenhar();
  }

  const zerado = { rodando: false, inicioMs: 0, acumuladoMs: 0, id: '', fase: 'foco' };

  function descartar() {
    salvar({ ...zerado, meta: null, atividade: '' });
    encerrando = false;
    avisar('Tempo descartado.');
    desenhar();
  }

  function terminarFase() {
    const alvo = alvoDaFase();
    const fimMs = estado.inicioMs + alvo * 1000 - estado.acumuladoMs;
    const agora = Date.now() - fimMs < 90 * 1000; // a página estava aberta no fim do bloco
    if (estado.fase === 'pausa') {
      salvar(zerado);
      if (agora) tocar();
      desenhar();
      avisar(agora ? 'A pausa terminou. Inicie o próximo bloco.' : '');
      return;
    }
    enfileirar(alvo, fimMs, 1);
    salvar(agora
      ? { ...zerado, fase: 'pausa', rodando: true, inicioMs: fimMs }
      : zerado);
    if (agora) tocar();
    encerrando = false;
    desenhar();
    enviarFila().then((falha) => avisar(falha || (agora
      ? `Bloco de ${alvo / 60} min salvo. Descanse um pouco.`
      : `O bloco de ${alvo / 60} min terminou com a página fechada e foi salvo.`)));
  }

  async function concluir(ev) {
    ev.preventDefault();
    const campo = parte('minutos');
    const exatos = decorridos();
    const minutos = Number(campo.value);
    // Sem mudança no campo, vale o tempo medido, com os segundos.
    const segundos = campo.value === campo.defaultValue ? Math.min(exatos, MAXIMO_SEG) : minutos * 60;
    const marcar = parte('marcar').checked && estado.meta;
    enfileirar(segundos, Date.now(), 0);
    salvar({ ...zerado, meta: marcar ? null : estado.meta });
    encerrando = false;
    desenhar();
    parte('alternar').focus();
    avisar('Salvando…');
    let falha = await enviarFila();
    if (marcar) {
      try {
        await marcarEstudado(marcar);
        metasHoje = metasHoje.map((m) => (m.id === marcar.id ? { ...m, feita: true } : m));
      } catch (err) {
        falha = falha || err.message;
      }
      desenhar();
    }
    avisar(falha || `${Math.max(1, Math.round(segundos / 60))} min registrados${marcar ? ' e meta concluída' : ''}.`);
  }

  /** Começa a medir uma meta. O que estava em andamento é salvo antes. */
  function estudar(meta) {
    estado = carregar();
    const mesma = estado.meta && estado.meta.id === meta.id && estado.fase === 'foco';
    if (!mesma) {
      if (estado.fase === 'foco' && estado.id && decorridos() >= MINIMO_SEG) {
        enfileirar(decorridos(), Date.now(), 0);
        enviarFila();
      }
      salvar({ ...zerado, meta, atividade: meta.id.startsWith('t:') ? 'teoria' : 'leitura' });
    }
    if (!estado.rodando) iniciar();
    desenhar();
  }

  // --- Tela ---------------------------------------------------------------

  function metaAberta() {
    const bloco = document.querySelector('.cf-bloco.aberto[data-dispositivo-slug]');
    if (!bloco) return null;
    const id = bloco.dataset.dispositivoSlug;
    const conhecida = metasHoje.find((m) => m.id === id);
    if (conhecida) return conhecida;
    const rotulo = bloco.dataset.rotuloCompleto || bloco.dataset.rotulo || id;
    return { id, rotulo, trilha_id: '' };
  }

  function desenharAssuntos() {
    const seletor = parte('assunto');
    const opcoes = new Map();
    const juntar = (m) => { if (m && !opcoes.has(m.id)) opcoes.set(m.id, m); };
    juntar(estado.meta);
    juntar(metaAberta());
    metasHoje.filter((m) => !m.feita).forEach(juntar);
    seletor.replaceChildren(
      el('option', { value: '', text: 'Sem assunto' }),
      ...[...opcoes.values()].map((m) => el('option', { value: m.id, text: m.rotulo })),
    );
    seletor.opcoes = opcoes;
    seletor.value = estado.meta ? estado.meta.id : '';
  }

  function mostrarHoje(ritmo) {
    if (!raiz || !ritmo) return;
    parte('hoje').textContent = `Hoje: ${ritmo.hoje.minutos_estudados} de ${ritmo.meta.meta_diaria_minutos} min`;
    parte('hoje-barra').value = ritmo.hoje.percentual_minutos;
  }

  function atualizarRelogio() {
    const texto = visor();
    const ativo = Boolean(estado.id) || estado.fase === 'pausa';
    parte('visor').textContent = texto;
    if (botao) {
      botao.lastElementChild.textContent = ativo ? texto : 'Cronômetro';
      botao.classList.toggle('cronometro-rodando', estado.rodando);
    }
    document.title = estado.rodando
      ? `${texto} ${estado.fase === 'pausa' ? 'pausa' : 'estudando'} · ${tituloOriginal}`
      : tituloOriginal;
  }

  function desenhar() {
    if (!raiz) return;
    const pausa = estado.fase === 'pausa';
    const dec = decorridos();
    raiz.dataset.fase = pausa ? 'pausa' : estado.rodando ? 'rodando' : 'parado';
    parte('fase').textContent = pausa ? 'Pausa' : estado.rodando ? 'Estudando' : estado.id ? 'Pausado' : 'Pronto para começar';
    parte('campos').hidden = pausa;
    parte('modos').hidden = pausa || Boolean(estado.id);
    parte('modos').querySelectorAll('input').forEach((i) => { i.checked = i.value === estado.modo; });
    desenharAssuntos();
    parte('atividade').value = estado.atividade || atividadeDaPagina;
    parte('som').checked = estado.som;

    parte('alternar').textContent = pausa ? 'Encerrar pausa' : estado.rodando ? 'Pausar' : estado.id ? 'Retomar' : 'Iniciar';
    parte('alternar').hidden = encerrando;
    parte('encerrar').hidden = encerrando || pausa || !estado.id;
    const fim = parte('fim');
    const abrindo = encerrando && fim.hidden;
    fim.hidden = !encerrando;
    if (abrindo) {
      const campo = parte('minutos');
      campo.defaultValue = String(Math.min(240, Math.max(1, Math.round(dec / 60))));
      campo.value = campo.defaultValue;
      parte('longo').hidden = dec < 3 * 60 * 60;
      parte('longo').textContent = `O cronômetro ficou ligado por ${relogio(dec)}. Confira o tempo antes de salvar.`;
      const meta = estado.meta;
      parte('marcar').checked = false;
      parte('marcar-linha').hidden = !meta;
      parte('marcar-rotulo').textContent = meta ? `Concluí ${meta.rotulo}` : '';
      campo.focus();
    }
    atualizarRelogio();
  }

  function tique() {
    estado = carregar();
    const alvo = alvoDaFase();
    if (estado.rodando && alvo && decorridos() >= alvo) {
      terminarFase();
      return;
    }
    atualizarRelogio();
  }

  function montar() {
    raiz = el('div', { class: 'cronometro' });
    const modos = el('fieldset', { class: 'cronometro-modos', 'data-parte': 'modos' },
      el('legend', { class: 'sr-only', text: 'Duração' }),
      ...Object.entries(MODOS).map(([k, m]) => el('label', {},
        el('input', { type: 'radio', name: 'cronometro-modo', value: k }),
        el('span', { text: m.rotulo }))));
    const campos = el('div', { class: 'cronometro-campos', 'data-parte': 'campos' },
      el('label', {}, el('span', { text: 'Assunto' }), el('select', { 'data-parte': 'assunto' })),
      el('label', {}, el('span', { text: 'Tipo de estudo' }),
        el('select', { 'data-parte': 'atividade' },
          ...Object.entries(ATIVIDADES).map(([k, v]) => el('option', { value: k, text: v })))));
    const fim = el('form', { class: 'cronometro-fim', 'data-parte': 'fim', hidden: true },
      el('label', { class: 'cronometro-minutos' }, el('span', { text: 'Minutos estudados' }),
        el('input', { type: 'number', min: 1, max: 240, required: true, inputmode: 'numeric', 'data-parte': 'minutos' })),
      el('p', { class: 'cronometro-longo', 'data-parte': 'longo', hidden: true }),
      el('label', { class: 'cronometro-marcar', 'data-parte': 'marcar-linha' },
        el('input', { type: 'checkbox', 'data-parte': 'marcar' }), el('span', { 'data-parte': 'marcar-rotulo' })),
      el('div', { class: 'cronometro-acoes' },
        el('button', { type: 'submit', class: 'btn-proximo-titulo', text: 'Salvar tempo' }),
        el('button', { type: 'button', class: 'btn-acao-discreta', 'data-parte': 'voltar', text: 'Continuar' }),
        el('button', { type: 'button', class: 'btn-acao-discreta', 'data-parte': 'descartar', text: 'Descartar' })));
    raiz.append(
      el('p', { class: 'cronometro-fase', 'data-parte': 'fase' }),
      el('p', { class: 'cronometro-visor', 'data-parte': 'visor', role: 'timer' }),
      modos,
      campos,
      el('div', { class: 'cronometro-acoes' },
        el('button', { type: 'button', class: 'btn-proximo-titulo', 'data-parte': 'alternar' }),
        el('button', { type: 'button', class: 'btn-titulo-anterior', 'data-parte': 'encerrar', text: 'Encerrar' })),
      fim,
      el('p', { class: 'cronometro-status', role: 'status', 'data-parte': 'aviso' }),
      el('div', { class: 'cronometro-pe' },
        el('span', { 'data-parte': 'hoje', text: 'Hoje' }),
        el('progress', { class: 'leitor-progresso-nativa', value: 0, max: 100, 'aria-label': 'Meta diária de estudo', 'data-parte': 'hoje-barra' }),
        el('label', {}, el('input', { type: 'checkbox', 'data-parte': 'som' }), el('span', { text: 'Som no fim do bloco' })),
        emPainel ? null : el('a', { href: '/conta', text: 'Ver plano de hoje →' })),
    );

    parte('alternar').addEventListener('click', () => {
      if (estado.fase === 'pausa') {
        salvar(zerado);
        avisar('');
        desenhar();
      } else if (estado.rodando) pausar();
      else iniciar();
    });
    parte('encerrar').addEventListener('click', () => {
      if (decorridos() < MINIMO_SEG) {
        descartar();
        return;
      }
      if (estado.rodando) pausar();
      encerrando = true;
      desenhar();
    });
    parte('voltar').addEventListener('click', () => {
      iniciar();
      parte('alternar').focus();
    });
    parte('descartar').addEventListener('click', () => {
      descartar();
      parte('alternar').focus();
    });
    fim.addEventListener('submit', concluir);
    modos.addEventListener('change', (ev) => {
      salvar({ modo: ev.target.value });
      desenhar();
    });
    parte('assunto').addEventListener('change', (ev) => {
      const meta = ev.target.opcoes.get(ev.target.value) || null;
      salvar({ meta, atividade: meta && meta.id.startsWith('t:') ? 'teoria' : estado.atividade });
      desenhar();
    });
    parte('atividade').addEventListener('change', (ev) => salvar({ atividade: ev.target.value }));
    parte('som').addEventListener('change', (ev) => salvar({ som: ev.target.checked }));

    if (emPainel) lugar.append(raiz);
    else montarBotao();
  }

  function montarBotao() {
    const NS = 'http://www.w3.org/2000/svg';
    const icone = document.createElementNS(NS, 'svg');
    Object.entries({ width: 14, height: 14, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.5, 'aria-hidden': 'true' })
      .forEach(([k, v]) => icone.setAttribute(k, v));
    const circulo = document.createElementNS(NS, 'circle');
    Object.entries({ cx: 8, cy: 8.5, r: 5.5 }).forEach(([k, v]) => circulo.setAttribute(k, v));
    const ponteiros = document.createElementNS(NS, 'path');
    ponteiros.setAttribute('d', 'M8 5.5V8.5L10.2 9.8M6 1.8H10');
    icone.append(circulo, ponteiros);

    botao = el('button', {
      type: 'button', class: 'btn-vista btn-cronometro-topo', id: 'btn-cronometro-topo',
      'aria-expanded': 'false', 'aria-controls': 'popover-cronometro', title: 'Cronômetro de estudo',
    }, icone, el('span', { text: 'Cronômetro' }));
    const caixa = el('div', {
      class: 'cronometro-popover', id: 'popover-cronometro', role: 'dialog', 'aria-label': 'Cronômetro de estudo', hidden: true,
    }, raiz);
    const wrap = el('div', { class: 'cronometro-wrap' }, botao, caixa);
    // No celular o topo do leitor esconde os controles: o cronômetro vai para a barra inferior.
    const barra = leitor && document.querySelector('.barra-inferior');
    if (barra) {
      const estreita = window.matchMedia('(max-width: 980px)');
      const situar = () => (estreita.matches ? barra : leitor).append(wrap);
      estreita.addEventListener('change', situar);
      situar();
    } else (leitor || lugar).append(wrap);

    const alternar = (abrir) => {
      caixa.hidden = !abrir;
      botao.setAttribute('aria-expanded', String(abrir));
      if (abrir) {
        desenhar();
        buscarMetas();
      }
    };
    botao.addEventListener('click', () => alternar(caixa.hidden));
    document.addEventListener('click', (ev) => {
      if (!caixa.hidden && !ev.composedPath().includes(wrap)) alternar(false);
    });
    wrap.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && !caixa.hidden) {
        ev.stopPropagation();
        alternar(false);
        botao.focus();
      }
    });
  }

  async function buscarMetas() {
    try {
      const resp = await fetch('/api/conta/cronometro', { credentials: 'same-origin' });
      if (!resp.ok) return;
      const dados = await resp.json();
      metasHoje = dados.metas;
      mostrarHoje(dados.ritmo);
      if (document.activeElement !== parte('assunto')) desenharAssuntos();
    } catch {
      // Sem a lista, o cronômetro segue com o assunto atual.
    }
  }

  async function inicializar() {
    try {
      const resp = await fetch('/api/conta/me', { credentials: 'same-origin' });
      const dados = resp.ok ? await resp.json() : {};
      if (!dados.autenticado) return;
      csrf = dados.csrf_token || '';
      conta = dados.usuario.uid;
    } catch {
      return;
    }
    // Aparelho compartilhado: o tempo em andamento de outra conta não passa para esta.
    if (estado.conta && estado.conta !== conta) salvar({ ...PADRAO, modo: estado.modo, som: estado.som });
    // Cronômetro ligado antes desta versão não tinha identificador.
    if (!estado.id && estado.fase === 'foco' && (estado.rodando || estado.acumuladoMs > 0)) {
      salvar({ id: novoId(), conta });
    }
    montar();
    desenhar();
    tique();
    window.setInterval(tique, 1000);
    window.addEventListener('storage', (ev) => {
      if (ev.key !== CHAVE) return;
      estado = carregar();
      desenhar();
    });
    window.addEventListener('online', () => enviarFila().then(avisar));
    document.addEventListener('cf:metas-mudaram', buscarMetas);
    await buscarMetas();
    if (ler(CHAVE_FILA, []).length) await enviarFila();
    window.CFCronometro = { estudar };
    document.dispatchEvent(new CustomEvent('cf:cronometro-pronto'));
  }

  inicializar();
})();
