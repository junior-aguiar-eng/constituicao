// A edição vem do servidor. O navegador só alterna os recortes já disponíveis.
(() => {
  const id = (nome) => document.getElementById(nome);
  const mostrar = (el, visivel) => { el.hidden = !visivel; };
  const capas = [...document.querySelectorAll('[data-chamada]')];
  if (capas.length > 1) {
    let indice = 0;
    function trocar(passo) {
      mostrar(capas[indice], false);
      indice = (indice + passo + capas.length) % capas.length;
      mostrar(capas[indice], true);
      id('pos').textContent = (indice + 1) + ' / ' + capas.length;
    }
    mostrar(document.querySelector('.troca'), true);
    id('antes').onclick = () => trocar(-1);
    id('depois').onclick = () => trocar(1);
  }

  const meses = [...document.querySelectorAll('[data-mes]')];
  if (meses.length) {
    let mes = 0;
    function navegar(passo) {
      mes += passo;
      meses.forEach((el, i) => mostrar(el, i === mes));
      id('mes').textContent = meses[mes].dataset.mes;
      id('ant').disabled = mes === 0;
      id('prox').disabled = mes === meses.length - 1;
    }
    mostrar(id('ant'), true);
    mostrar(id('prox'), true);
    id('ant').onclick = () => navegar(-1);
    id('prox').onclick = () => navegar(1);
    navegar(0);
  }

  const volume = id('volume'), area = id('area'), mais = id('mais');
  if (volume) {
    const notas = [...document.querySelectorAll('.assuntos details')];
    function filtrar(expandir = false) {
      let total = 0;
      for (const nota of notas) {
        const atende = (!volume.value || volume.value === nota.dataset.n) &&
          (!area.value || JSON.parse(nota.dataset.area).includes(area.value));
        if (atende) total++;
        mostrar(nota, atende && (expandir || total <= 3));
        if (nota.hidden) nota.open = false;
      }
      mostrar(mais, total > 3);
      mais.textContent = expandir ? 'Mostrar menos' : 'Ver mais (' + (total - 3) + ')';
      mais.setAttribute('aria-expanded', String(expandir));
      id('qt').textContent = total ? total + (total === 1 ? ' ficha' : ' fichas') : 'Nenhum resultado';
    }
    mostrar(document.querySelector('.filtros'), true);
    volume.onchange = area.onchange = () => filtrar();
    mais.onclick = () => filtrar(mais.getAttribute('aria-expanded') !== 'true');
    document.querySelectorAll('[data-ed]').forEach((capa) => {
      capa.onclick = () => {
        volume.value = capa.dataset.ed;
        area.value = '';
        filtrar();
      };
    });
    function abrirNota(hash) {
      const nota = id(hash.slice(1))?.closest('.assuntos details');
      if (!notas.includes(nota)) return;
      volume.value = nota.dataset.n;
      area.value = '';
      filtrar(true);
      nota.open = true;
      nota.querySelector('summary').focus();
      nota.scrollIntoView();
    }
    filtrar();
    document.querySelectorAll('a[href^="#nota-"]').forEach((a) => {
      a.onclick = () => { if (a.hash === location.hash) abrirNota(a.hash); };
    });
    window.addEventListener('hashchange', () => abrirNota(location.hash));
    abrirNota(location.hash);
  }

  // Uma aba que ficou aberta na virada recebe a nova leitura e a agenda de Brasília.
  const dia = document.querySelector('[data-dia]').dataset.dia;
  const data = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' });
  const verificarDia = () => {
    if (!document.hidden && data.format(new Date()) !== dia) location.reload();
  };
  document.addEventListener('visibilitychange', verificarDia);
  setInterval(verificarDia, 60000);
})();
