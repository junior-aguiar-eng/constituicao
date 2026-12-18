(() => {
  'use strict';

  const btnToggle = document.getElementById('btn-modo-lacunas');
  const barra = document.getElementById('barra-lacunas');
  const elContador = document.getElementById('lacunas-contador');
  const btnRevelarTodas = document.getElementById('btn-lacunas-revelar');
  const btnReiniciar = document.getElementById('btn-lacunas-reiniciar');
  const btnSair = document.getElementById('btn-lacunas-sair');
  const leitor = document.getElementById('leitor-cf');

  if (!btnToggle || !barra || !leitor) return;

  const RE_TERMOS_PROVA = new RegExp(
    '(?<![\\p{L}\\p{N}])(' +
      '\\d+\\s+(?:dias?|meses|anos?|horas?)|' +
      '(?:vinte\\s+e\\s+quatro|quarenta\\s+e\\s+oito)\\s+horas|' +
      '(?:cinco|dez|quinze|vinte|trinta|quarenta\\s+e\\s+cinco|sessenta|noventa|cento\\s+e\\s+vinte|cento\\s+e\\s+oitenta)\\s+dias|' +
      '(?:um|dois|três|quatro|cinco|seis|oito|dez)\\s+anos?|' +
      'maioria\\s+(?:absoluta|simples|relativa)|dois\\s+terços|três\\s+quintos|um\\s+terço|um\\s+quinto|unanimidade|' +
      'lei\\s+complementar|lei\\s+ordinária|medida\\s+provisória|emenda\\s+constitucional|decreto\\s+legislativo|súmula\\s+vinculante|' +
      'salvo|exceto|ressalvad[oa]s?|vedad[oa]s?|proibid[oa]s?|privativamente|exclusivamente|concorrentemente|' +
      'somente|apenas|obrigat[oó]ri[oa]s?|facultativ[oa]s?|independentemente|' +
      'imprescritível|inafiançável|insuscetível\\s+de\\s+graça\\s+ou\\s+anistia|' +
      'soberania|cidadania|dignidade\\s+da\\s+pessoa\\s+humana|pluralismo\\s+político|' +
      'independentes\\s+e\\s+harmônicos|erradicar|autodeterminação|não-intervenção|asilo\\s+político' +
    ')(?![\\p{L}\\p{N}])',
    'giu',
  );

  let ativo = false;
  let totalLacunas = 0;

  function atualizarContador() {
    if (!elContador) return;
    const reveladas = leitor.querySelectorAll('button.cf-lacuna[data-revelada="true"]').length;
    elContador.textContent = totalLacunas
      ? `Reveladas ${reveladas} de ${totalLacunas}`
      : 'Nenhuma lacuna automática nesta seção';
  }

  function deveIgnorarNoTexto(noTexto) {
    const pai = noTexto.parentElement;
    if (!pai) return true;
    if (
      pai.closest(
        'button, a, mark, .lead, .cf-lead, .cf-no-acoes, .cf-ec-badge, .badge-ec, .pilula-tl, .barra-estudo, .inline-tl, .leitor-cabecalho, .nav-rodape-titulo, .rodape-editorial',
      )
    ) {
      return true;
    }
    return false;
  }

  function ativarModoLacunas() {
    if (ativo) return;
    const blocos = leitor.querySelectorAll('.cf-texto, .cf-no-texto');
    const nosTexto = [];

    for (const bloco of blocos) {
      const walker = document.createTreeWalker(bloco, NodeFilter.SHOW_TEXT);
      let atual = walker.nextNode();
      while (atual) {
        if (atual.nodeValue && atual.nodeValue.trim() && !deveIgnorarNoTexto(atual)) {
          nosTexto.push(atual);
        }
        atual = walker.nextNode();
      }
    }

    totalLacunas = 0;
    for (const no of nosTexto) {
      const texto = no.nodeValue || '';
      RE_TERMOS_PROVA.lastIndex = 0;
      if (!RE_TERMOS_PROVA.test(texto)) continue;
      RE_TERMOS_PROVA.lastIndex = 0;

      const frag = document.createDocumentFragment();
      let ultimoIdx = 0;
      let match = RE_TERMOS_PROVA.exec(texto);
      while (match) {
        const inicio = match.index;
        const termo = match[0];
        if (inicio > ultimoIdx) {
          frag.append(document.createTextNode(texto.slice(ultimoIdx, inicio)));
        }
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'cf-lacuna';
        btn.dataset.revelada = 'false';
        btn.setAttribute('aria-pressed', 'false');
        btn.setAttribute('aria-label', 'Revelar termo oculto');
        btn.textContent = termo;
        btn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          const estaRevelada = btn.dataset.revelada === 'true';
          btn.dataset.revelada = estaRevelada ? 'false' : 'true';
          btn.setAttribute('aria-pressed', estaRevelada ? 'false' : 'true');
          atualizarContador();
        });
        frag.append(btn);
        totalLacunas += 1;
        ultimoIdx = inicio + termo.length;
        match = RE_TERMOS_PROVA.exec(texto);
      }
      if (ultimoIdx < texto.length) {
        frag.append(document.createTextNode(texto.slice(ultimoIdx)));
      }
      no.parentNode?.replaceChild(frag, no);
    }

    ativo = true;
    leitor.classList.add('modo-lacunas-ativo');
    btnToggle.setAttribute('aria-pressed', 'true');
    barra.hidden = false;
    atualizarContador();
  }

  function desativarModoLacunas() {
    if (!ativo) return;
    const lacunas = leitor.querySelectorAll('button.cf-lacuna');
    const pais = new Set();
    for (const btn of lacunas) {
      const pai = btn.parentNode;
      if (!pai) continue;
      pais.add(pai);
      pai.replaceChild(document.createTextNode(btn.textContent || ''), btn);
    }
    for (const pai of pais) {
      if (typeof pai.normalize === 'function') pai.normalize();
    }
    ativo = false;
    totalLacunas = 0;
    leitor.classList.remove('modo-lacunas-ativo');
    btnToggle.setAttribute('aria-pressed', 'false');
    barra.hidden = true;
  }

  btnToggle.addEventListener('click', () => {
    if (ativo) desativarModoLacunas();
    else ativarModoLacunas();
  });

  if (btnRevelarTodas) {
    btnRevelarTodas.addEventListener('click', () => {
      leitor.querySelectorAll('button.cf-lacuna').forEach((btn) => {
        btn.dataset.revelada = 'true';
        btn.setAttribute('aria-pressed', 'true');
      });
      atualizarContador();
    });
  }

  if (btnReiniciar) {
    btnReiniciar.addEventListener('click', () => {
      leitor.querySelectorAll('button.cf-lacuna').forEach((btn) => {
        btn.dataset.revelada = 'false';
        btn.setAttribute('aria-pressed', 'false');
      });
      atualizarContador();
    });
  }

  if (btnSair) {
    btnSair.addEventListener('click', () => desativarModoLacunas());
  }

  document.addEventListener('keydown', (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const alvo = ev.target;
    if (
      alvo &&
      (alvo.tagName === 'INPUT' ||
        alvo.tagName === 'TEXTAREA' ||
        alvo.tagName === 'SELECT' ||
        alvo.isContentEditable)
    ) {
      return;
    }
    if (ev.key === 'l' || ev.key === 'L') {
      ev.preventDefault();
      if (ativo) desativarModoLacunas();
      else ativarModoLacunas();
    }
  });
})();
