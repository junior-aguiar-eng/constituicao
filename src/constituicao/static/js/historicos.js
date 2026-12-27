// Exposição dos julgados históricos: apresentação com um caso por tela, visitas guiadas e busca.
// Tudo é montado com o que o servidor já escreveu na página.
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const tela = $('mu-tela');
  if (!tela) return;
  const busca = $('mu-busca');
  const quadro = $('mu-quadro');
  const { q, materia } = busca.querySelector('form').elements;
  const casos = [...document.querySelectorAll('.mu-caso')];
  const porId = new Map(casos.map((c) => [c.id, c]));
  const rotulos = new Map(
    [...document.querySelectorAll('.mu-visitas a')].map((a) => [a.dataset.fio, a.querySelector('b').textContent])
  );
  const doFio = (fio) => casos.filter((c) => c.dataset.fios.split(' ').includes(fio));

  function criar(tag, classe, texto) {
    const e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto) e.textContent = texto;
    return e;
  }

  // O servidor esconde o que não passa no filtro; aqui o filtro vira visita ou busca.
  document.querySelectorAll('#salas [hidden]').forEach((e) => { e.hidden = false; });
  $('mu-filtro')?.remove();

  // Apresentação
  let lista = casos;
  let n = 0;
  let fioAtual = '';
  let abertaDasVisitas = false;

  function mostrar() {
    const caso = lista[n];
    const texto = (seletor) => caso.querySelector(seletor).textContent;
    const data = criar('div', 'mu-muda');
    data.append(criar('p', 'mu-grande', caso.dataset.ano), criar('p', 'mu-dia', caso.dataset.dia));
    const corpo = criar('div', 'mu-muda');
    corpo.append(
      criar('h2', '', texto('h4')),
      criar('p', 'mu-processo', texto('.mu-numero')),
      criar('p', 'mu-decisao', texto('.mu-decisao')),
      ...[...caso.querySelectorAll('.mu-avisos, .mu-ficha > div > *')].map((e) => e.cloneNode(true))
    );
    quadro.replaceChildren(data, corpo);
    quadro.scrollTop = 0;
    tela.className = `mu-sala mu-tela mu-cor-${caso.dataset.cor}`;
    $('mu-conta').textContent = `${n + 1} de ${lista.length}`;
    $('mu-anda').style.transform = `scaleX(${(n + 1) / lista.length})`;
    $('mu-volta').disabled = n === 0;
    $('mu-vai').disabled = n === lista.length - 1;
  }

  const endereco = () => `${location.pathname}${fioAtual ? `?fio=${fioAtual}` : ''}#${lista[n].id}`;

  function apresentar(fio, id, { registrar = true } = {}) {
    fioAtual = rotulos.has(fio) ? fio : '';
    lista = fioAtual ? doFio(fioAtual) : casos;
    if (id && !lista.includes(porId.get(id))) {
      fioAtual = '';
      lista = casos;
    }
    n = Math.max(0, lista.indexOf(porId.get(id)));
    $('mu-visita').textContent = fioAtual ? `Visita guiada: ${rotulos.get(fioAtual)}` : 'Exposição completa';
    if (busca.open) busca.close();
    mostrar();
    if (registrar) window.history[tela.open ? 'replaceState' : 'pushState'](null, '', endereco());
    if (!tela.open) tela.showModal();
    quadro.focus({ preventScroll: true });
  }

  function passar(passo) {
    if (!lista[n + passo]) return;
    n += passo;
    mostrar();
    window.history.replaceState(null, '', endereco());
    // O botão que chegou ao fim fica desligado e perderia o foco.
    if (!tela.contains(document.activeElement) || document.activeElement.disabled) quadro.focus();
  }

  document.addEventListener('click', (ev) => {
    const link = ev.target.closest('a[data-caso], a[data-fio]');
    if (!link || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button) return;
    ev.preventDefault();
    abertaDasVisitas = Boolean(link.closest('.mu-visitas'));
    apresentar(link.dataset.fio, link.dataset.caso);
  });
  $('mu-apresentar').addEventListener('click', async () => {
    abertaDasVisitas = false;
    // A tela cheia vem antes: pedida depois, a página cobriria a apresentação.
    try {
      await document.documentElement.requestFullscreen?.();
    } catch {
      // Sem permissão ou suporte, a apresentação ocupa só a janela.
    }
    apresentar();
  });
  $('mu-volta').addEventListener('click', () => passar(-1));
  $('mu-vai').addEventListener('click', () => passar(1));
  $('mu-fechar').addEventListener('click', () => tela.close());
  tela.addEventListener('keydown', (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const passo = { ArrowRight: 1, PageDown: 1, ArrowLeft: -1, PageUp: -1 }[ev.key];
    if (!passo) return;
    ev.preventDefault();
    passar(passo);
  });
  tela.addEventListener('close', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    if (location.search || porId.has(location.hash.slice(1))) {
      window.history.replaceState(null, '', location.pathname);
    }
    if (busca.open || abertaDasVisitas) return;
    lista[n].scrollIntoView({ block: 'center', behavior: 'instant' });
    lista[n].querySelector('h4 a').focus({ preventScroll: true });
  });

  let toque = null;
  tela.addEventListener('touchstart', (ev) => {
    toque = ev.touches.length === 1 ? ev.touches[0] : null;
  }, { passive: true });
  tela.addEventListener('touchend', (ev) => {
    if (!toque) return;
    const x = ev.changedTouches[0].clientX - toque.clientX;
    const y = ev.changedTouches[0].clientY - toque.clientY;
    if (Math.abs(x) > 60 && Math.abs(x) > 2 * Math.abs(y)) passar(x < 0 ? 1 : -1);
  }, { passive: true });

  // Busca
  const normalizar = (s) => s.normalize('NFD').replace(/[\u0300-\u036f.]/g, '').toLowerCase().trim();

  function buscar() {
    const termo = normalizar(q.value);
    const achados = casos.filter(
      (c) => c.dataset.corpus.includes(termo) && (!materia.value || c.dataset.materia === materia.value)
    );
    $('mu-contador').textContent = achados.length
      ? `${achados.length} ${achados.length === 1 ? 'julgado' : 'julgados'}`
      : 'Nenhum julgado encontrado. Tente o número do processo ou outra palavra.';
    $('mu-resultados').replaceChildren(
      ...achados.map((c) => {
        const link = criar('a');
        link.href = `#${c.id}`;
        link.dataset.caso = c.id;
        link.append(
          criar('em', '', c.dataset.ano),
          criar('b', '', c.querySelector('h4').textContent),
          criar('small', '', c.querySelector('.mu-numero').textContent)
        );
        const item = criar('li');
        item.append(link);
        return item;
      })
    );
  }
  function abrirBusca() {
    buscar();
    if (!busca.open) busca.showModal();
    q.focus();
  }
  $('mu-abrir-busca').addEventListener('click', abrirBusca);
  $('mu-sair').addEventListener('click', () => busca.close());
  q.addEventListener('input', buscar);
  materia.addEventListener('change', buscar);
  busca.querySelector('form').addEventListener('submit', (ev) => ev.preventDefault());

  // O endereço decide o que abre: ?fio= é visita, #caso é o caso, ?q= e ?materia= são a busca.
  function abrirDoEndereco() {
    const params = new URLSearchParams(location.search);
    const id = location.hash.slice(1);
    if (porId.has(id) || rotulos.has(params.get('fio'))) {
      abertaDasVisitas = false;
      apresentar(params.get('fio'), porId.has(id) ? id : null, { registrar: false });
    } else {
      if (tela.open) tela.close();
      if (params.get('q') || params.get('materia')) abrirBusca();
    }
  }
  window.addEventListener('popstate', abrirDoEndereco);

  // Sala atual e progresso na barra
  const salas = [...document.querySelectorAll('#salas > .mu-sala')];
  let pedido = 0;
  function acompanhar() {
    pedido = 0;
    const meio = window.innerHeight / 2;
    const percurso = $('salas').getBoundingClientRect();
    const sala = salas.filter((s) => s.getBoundingClientRect().top < meio).at(-1);
    const nasVisitas = $('visitas').getBoundingClientRect().top < meio;
    $('mu-onde').textContent = nasVisitas ? 'Visitas guiadas' : sala?.dataset.titulo || 'Entrada';
    const andou = Math.min(1, Math.max(0, (meio - percurso.top) / percurso.height));
    $('mu-andou').style.transform = `scaleX(${andou})`;
  }
  window.addEventListener('scroll', () => { pedido ||= requestAnimationFrame(acompanhar); }, { passive: true });
  acompanhar();
  abrirDoEndereco();
})();
