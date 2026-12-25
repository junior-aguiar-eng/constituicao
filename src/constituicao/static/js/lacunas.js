(() => {
  'use strict';

  const btnToggle = document.getElementById('btn-modo-lacunas');
  const barra = document.getElementById('barra-lacunas');
  const elContador = document.getElementById('lacunas-contador');
  const btnRevelarTodas = document.getElementById('btn-lacunas-revelar');
  const btnReiniciar = document.getElementById('btn-lacunas-reiniciar');
  const btnSair = document.getElementById('btn-lacunas-sair');
  const leitor = document.getElementById('leitor-cf');
  const elAnuncio = document.getElementById('lacunas-anuncio');

  if (!btnToggle || !barra || !leitor) return;

  // Numerais por extenso até centenas, sempre inteiros: "vinte e um", "cento e oitenta".
  const UNIDADE = '(?:uma?|dois|duas|tr[êe]s|quatro|cinco|seis|sete|oito|nove)';
  const DEZENA = '(?:vinte|trinta|quarenta|cinq[uü]enta|sessenta|setenta|oitenta|noventa)';
  const ATE_NOVENTA_E_NOVE =
    `(?:${DEZENA}(?:\\s+e\\s+${UNIDADE})?|dezesseis|dezessete|dezoito|dezenove|` +
    `dez|onze|doze|treze|quatorze|catorze|quinze|${UNIDADE})`;
  const CENTENA = '(?:cento|duzent[oa]s|trezent[oa]s|quatrocent[oa]s|quinhent[oa]s)';
  const EXTENSO = `(?:cem|${CENTENA}(?:\\s+e\\s+${ATE_NOVENTA_E_NOVE})?|${ATE_NOVENTA_E_NOVE})`;
  const NUMERO = `(?:\\d+(?:[.,]\\d+)*(?:\\s*\\(${EXTENSO}\\))?|${EXTENSO})`;
  const FRACAO = '(?:décimos?|centésimos?|milésimos?)';
  // "cinco décimos", "dois inteiros", "dois inteiros e cinco décimos"
  const DECIMAL = `${NUMERO}\\s+(?:inteiros?(?:\\s+e\\s+${NUMERO}\\s+${FRACAO})?|${FRACAO})`;

  const RE_TERMOS_PROVA = new RegExp(
    '(?<![\\p{L}\\p{N}])(' +
      `${NUMERO}\\s+(?:dias?|mês|meses|horas?|anos?(?:\\s+de\\s+idade)?)|` +
      `(?:${DECIMAL}|${NUMERO})\\s+por\\s+cento|\\d+(?:,\\d+)?\\s?%|${DECIMAL}|` +
      `(?:${NUMERO}\\s+)?${NUMERO}\\s+avos|${NUMERO}\\s+(?:terços?|quintos?)|` +
      'maioria\\s+(?:absoluta|simples|relativa)|unanimidade|' +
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

  function anunciar(texto) {
    if (elAnuncio) elAnuncio.textContent = texto;
  }

  // Oculta: o leitor de tela ouve só o convite. Revelada: o nome do botão é o próprio termo.
  function definirRevelada(btn, revelada) {
    btn.dataset.revelada = revelada ? 'true' : 'false';
    if (revelada) btn.removeAttribute('aria-label');
    else btn.setAttribute('aria-label', `Lacuna ${btn.dataset.ordem}: revelar termo`);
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
        totalLacunas += 1;
        btn.dataset.ordem = String(totalLacunas);
        btn.textContent = termo;
        definirRevelada(btn, false);
        btn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          const revelar = btn.dataset.revelada !== 'true';
          definirRevelada(btn, revelar);
          atualizarContador();
          anunciar(revelar ? `Termo revelado: ${btn.textContent}` : 'Termo oculto novamente');
        });
        frag.append(btn);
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
    anunciar('');
  }

  btnToggle.addEventListener('click', () => {
    if (ativo) desativarModoLacunas();
    else ativarModoLacunas();
  });

  if (btnRevelarTodas) {
    btnRevelarTodas.addEventListener('click', () => {
      leitor.querySelectorAll('button.cf-lacuna').forEach((btn) => {
        definirRevelada(btn, true);
      });
      atualizarContador();
      anunciar(`${totalLacunas} termos revelados`);
    });
  }

  if (btnReiniciar) {
    btnReiniciar.addEventListener('click', () => {
      leitor.querySelectorAll('button.cf-lacuna').forEach((btn) => {
        definirRevelada(btn, false);
      });
      atualizarContador();
      anunciar('Todos os termos foram ocultados');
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
