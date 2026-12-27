// Constituições do Brasil: contagem de 1969, filme de 1988, comparador por tema e treino.
// O conteúdo já está na página; aqui ele ganha controle e movimento.
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const todos = (seletor, raiz = document) => [...raiz.querySelectorAll(seletor)];
  const filme = $('ct-filme');
  if (!filme) return;

  function criar(tag, classe, texto) {
    const e = document.createElement(tag);
    e.className = classe;
    if (texto) e.textContent = texto;
    return e;
  }

  // Faixa do tempo e contagem: 1969 como emenda (7) ou como carta (8)
  const faixas = todos('#ct-faixa a');
  function contar(conta) {
    faixas.forEach((a) => {
      const anos = a.getAttribute(`data-anos-${conta}`);
      a.hidden = anos === null;
      if (anos === null) return;
      a.style.setProperty('--n', anos);
      a.classList.toggle('fina', Number(anos) < 8);
      a.querySelector('span').textContent = `${anos} anos`;
    });
    todos('[data-se-conta]').forEach((p) => { p.hidden = p.dataset.seConta !== String(conta); });
    todos('.ct-lados button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.conta === String(conta)));
  }
  contar(7);
  todos('.ct-lados button').forEach((b) => b.addEventListener('click', () => contar(b.dataset.conta)));

  // Seção atual na barra
  const barra = $('ct-barra');
  const atalhos = todos('a', barra);
  const observador = new IntersectionObserver((entradas) => {
    entradas.filter((e) => e.isIntersecting).forEach(({ target }) => {
      atalhos.forEach((a) => {
        const aqui = a.hash === `#${target.id}`;
        a.classList.toggle('aqui', aqui);
        if (aqui) {
          a.setAttribute('aria-current', 'location');
          barra.scrollLeft = a.offsetLeft - (barra.clientWidth - a.offsetWidth) / 2;
        } else a.removeAttribute('aria-current');
      });
    });
  }, { rootMargin: '-45% 0px -54%' });
  todos('main > section').forEach((s) => observador.observe(s));

  // Comparador
  const abas = todos('#ct-temas button');
  const paineis = todos('.ct-tema');
  function comparar(n) {
    abas.forEach((b, i) => b.setAttribute('aria-pressed', i === n));
    paineis.forEach((p, i) => { p.hidden = i !== n; });
  }
  abas.forEach((b, i) => b.addEventListener('click', () => comparar(i)));
  $('ct-temas').hidden = false;
  comparar(Math.max(0, abas.findIndex((b) => b.textContent === 'Controle de constitucionalidade')));

  // Treino: um trecho por vez
  const questoes = todos('.ct-questao');
  const resultado = $('ct-resultado');
  const proximo = $('ct-proximo');
  let atual = 0;
  let acertos = 0;
  function perguntar(n) {
    atual = n;
    if (!n) acertos = 0;
    questoes.forEach((q, i) => { q.hidden = i !== n; });
    todos('button', questoes[n]).forEach((b) => {
      b.disabled = false;
      b.classList.remove('certa', 'errada');
    });
    resultado.textContent = '';
    proximo.hidden = true;
  }
  questoes.forEach((questao) => {
    questao.querySelector('details').hidden = true;
    todos('button', questao).forEach((b) => b.addEventListener('click', () => {
      const { resposta } = questao.dataset;
      const acertou = b.value === resposta;
      const fim = atual === questoes.length - 1;
      acertos += acertou;
      todos('button', questao).forEach((outro) => {
        outro.disabled = true;
        if (outro.value === resposta) outro.classList.add('certa');
        else if (outro === b) outro.classList.add('errada');
      });
      resultado.textContent = `${acertou ? 'Certo.' : `É a de ${resposta}.`} ${questao.querySelector('details span').textContent}${fim ? ` Resultado: ${acertos} de ${questoes.length}.` : ''}`;
      proximo.textContent = fim ? 'Recomeçar' : 'Próximo trecho';
      proximo.hidden = false;
      proximo.focus({ preventScroll: true });
    }));
  });
  $('treino').classList.add('ct-interativo');
  proximo.addEventListener('click', () => {
    perguntar((atual + 1) % questoes.length);
    questoes[atual].querySelector('button').focus({ preventScroll: true });
  });
  perguntar(0);

  // Filme
  const { filme: cenas, falas } = JSON.parse($('ct-dados').textContent);
  const audios = todos('audio[data-fala]');
  const legenda = $('ct-legenda');
  const ceu = filme.querySelector('svg');
  const CENA_SEM_VOZ = 8.5;
  const ESPERA_DA_VOZ = 0.8;
  const RESPIRO = 1.6;
  let cena = 0;
  let linha = -1;
  let decorrido = 0;
  let marca = 0;
  let quadro = 0;
  let andando = false;

  // Som: acorde gerado na hora, que abre com a luz, e a gravação por cima
  let audio = null;
  let volume;
  let filtro;
  let voz = null;
  let comSom = false;
  const gravacoes = new Map();

  const duracao = (n) => (cenas[n].fala
    ? falas[cenas[n].fala].duracao + ESPERA_DA_VOZ + RESPIRO
    : CENA_SEM_VOZ);

  function montarSom() {
    audio = new AudioContext();
    volume = audio.createGain();
    volume.gain.value = 0;
    filtro = audio.createBiquadFilter();
    filtro.connect(volume).connect(audio.destination);
    [73.42, 110, 146.83, 185, 220, 293.66, 369.99].forEach((nota, i) => [-3, 3].forEach((desvio) => {
      const oscilador = audio.createOscillator();
      const ganho = audio.createGain();
      oscilador.type = 'sawtooth';
      oscilador.frequency.value = nota;
      oscilador.detune.value = desvio;
      ganho.gain.value = 0.05 / (1 + i * 0.25);
      oscilador.connect(ganho).connect(filtro);
      oscilador.start();
    }));
    audios.forEach((a) => gravacoes.set(a.dataset.fala, fetch(a.src)
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
      .then((dados) => audio.decodeAudioData(dados))
      .catch(() => null)));
  }

  function calar() {
    if (voz) voz.stop();
    voz = null;
    if (audio) volume.gain.setTargetAtTime(comSom ? 0.5 : 0, audio.currentTime, 0.8);
  }

  async function falar() {
    const n = cena;
    const { fala } = cenas[n];
    if (!fala || !comSom || !audio) return;
    const gravacao = await gravacoes.get(fala);
    if (!gravacao || voz || n !== cena || !andando || !comSom) return;
    const em = decorrido - ESPERA_DA_VOZ;
    if (em >= gravacao.duration) return;
    voz = audio.createBufferSource();
    voz.buffer = gravacao;
    voz.connect(audio.destination);
    voz.start(audio.currentTime + Math.max(0, -em), Math.max(0, em));
    volume.gain.setTargetAtTime(0.1, audio.currentTime, 0.5);
  }

  function ligarSom(ligar) {
    comSom = ligar;
    if (ligar && !audio) montarSom();
    if (audio) {
      if (ligar && andando) audio.resume();
      calar();
      if (andando) falar();
    }
    $('ct-som').setAttribute('aria-pressed', ligar);
    $('ct-som').textContent = ligar ? 'Sem som' : 'Ligar som';
  }

  function iluminar([entardecer, dia, luz, sol, papeis = 0]) {
    const opacidade = (seletor, valor) => todos(seletor, ceu).forEach((e) => { e.style.opacity = valor; });
    opacidade('.r', entardecer);
    opacidade('.d', dia);
    opacidade('.luz', luz);
    opacidade('.pap', papeis);
    opacidade('.sol', sol > 280 ? 0 : 1);
    ceu.querySelector('.sol').style.transform = `translateY(${sol}px)`;
  }

  function legendar() {
    const { fala } = cenas[cena];
    if (!fala) return;
    const { legendas, credito } = falas[fala];
    const n = Math.max(0, legendas.findLastIndex((l) => decorrido - ESPERA_DA_VOZ >= l.em));
    if (n === linha) return;
    linha = n;
    legenda.replaceChildren(criar('p', 'fala', `“${legendas[n].texto}”`), criar('p', 'texto', credito));
  }

  function medir() {
    const parte = (cena + Math.min(1, decorrido / duracao(cena))) / cenas.length;
    $('ct-andou').style.transform = `scaleX(${parte})`;
  }

  function parar(fim = false) {
    andando = false;
    cancelAnimationFrame(quadro);
    if (audio && fim) volume.gain.setTargetAtTime(0, audio.currentTime, 1.2);
    else if (audio) audio.suspend();
    $('ct-pausa').textContent = 'Continuar';
  }

  function passar(agora) {
    if (!andando) return;
    decorrido += Math.min(1, (agora - marca) / 1000);
    marca = agora;
    legendar();
    if (decorrido >= duracao(cena)) {
      if (cena < cenas.length - 1) return ir(cena + 1);
      parar(true);
    }
    medir();
    quadro = requestAnimationFrame(passar);
  }

  function seguir() {
    cancelAnimationFrame(quadro);
    marca = performance.now();
    quadro = requestAnimationFrame(passar);
  }

  function tocar() {
    andando = true;
    $('ct-pausa').textContent = 'Pausar';
    filme.classList.add('andando');
    if (audio && comSom) audio.resume();
    if (!voz) falar();
    seguir();
  }

  function ir(n) {
    cena = Math.max(0, Math.min(cenas.length - 1, n));
    decorrido = 0;
    linha = -1;
    const { luz, numero, titulo, texto, fala } = cenas[cena];
    if (fala) legendar();
    else {
      legenda.replaceChildren(...Object.entries({ numero, titulo, texto })
        .filter(([, valor]) => valor)
        .map(([classe, valor]) => criar('p', classe, valor)));
    }
    const ultima = cena === cenas.length - 1;
    if (ultima) {
      const acoes = criar('div', 'ct-acoes');
      const ler = criar('a', 'ct-botao cheio', 'Ler a Constituição');
      ler.href = filme.dataset.leitura;
      const rever = criar('button', 'ct-botao', 'Rever');
      rever.type = 'button';
      rever.addEventListener('click', () => { ir(0); calar(); tocar(); legenda.focus(); });
      acoes.append(ler, rever);
      legenda.append(acoes);
    }
    iluminar(luz);
    $('ct-conta').textContent = `${cena + 1} de ${cenas.length}`;
    $('ct-volta').disabled = !cena;
    $('ct-vai').disabled = ultima;
    medir();
    if (audio) filtro.frequency.linearRampToValueAtTime(240 + cena * 300, audio.currentTime + 4);
    calar();
    if (andando) {
      falar();
      seguir();
    }
  }

  function abrir() {
    audios.forEach((a) => a.pause());
    filme.showModal();
    filme.requestFullscreen?.().catch(() => {});
    andando = false;
    ligarSom(true);
    ir(0);
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) parar();
    else tocar();
    legenda.focus();
  }

  todos('[data-filme]').forEach((b) => {
    b.hidden = false;
    b.addEventListener('click', abrir);
  });
  $('ct-pausa').addEventListener('click', () => {
    if (andando) return parar();
    if (cena === cenas.length - 1 && decorrido >= duracao(cena)) ir(0);
    calar();
    tocar();
  });
  $('ct-vai').addEventListener('click', () => ir(cena + 1));
  $('ct-volta').addEventListener('click', () => ir(cena - 1));
  $('ct-som').addEventListener('click', () => ligarSom(!comSom));
  $('ct-sai').addEventListener('click', () => filme.close());
  filme.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight') ir(cena + 1);
    if (e.key === 'ArrowLeft') ir(cena - 1);
  });
  filme.addEventListener('close', () => {
    parar();
    ligarSom(false);
    filme.classList.remove('andando');
    if (document.fullscreenElement) document.exitFullscreen();
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden && andando) parar(); });
  audios.forEach((a) => a.addEventListener('play', () => {
    audios.filter((outro) => outro !== a).forEach((outro) => outro.pause());
  }));
})();
