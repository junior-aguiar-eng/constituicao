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
        'button, a, mark, .lead, .cf-lead, .cf-no-acoes, .cf-ec-badge, .badge-ec, .pilula-tl, .inline-tl, .leitor-cabecalho, .nav-rodape-titulo, .rodape-editorial',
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
          if (treino.aberto()) {
            treino.irPara(btn);
            return;
          }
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
    treino.fechar();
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

  // Resposta digitada ou autoavaliada, uma lacuna por vez (S25). Quando todas as lacunas de um
  // dispositivo têm resposta, o resultado vai para a conta e entra na revisão espaçada.
  const treino = (() => {
    const id = (nome) => document.getElementById(nome);
    const painel = id('painel-lacuna');
    const btnResponder = id('btn-lacunas-responder');
    const titulo = id('painel-lacuna-titulo');
    const form = id('painel-lacuna-form');
    const campo = id('painel-lacuna-campo');
    const correcao = id('painel-lacuna-correcao');
    const resultado = id('painel-lacuna-resultado');
    const acoes = id('painel-lacuna-acoes');
    const placar = id('painel-lacuna-placar');
    // ?lacunas=<slug> retoma a revisão nesse dispositivo; ?lacunas=inicio só abre o treino.
    const pedido = new URLSearchParams(window.location.search).get('lacunas');
    const blocoFila = pedido
      ? leitor.querySelector(`.cf-bloco[data-dispositivo-slug="${CSS.escape(pedido)}"]`)
      : null;
    let atual = null;
    let sessao = null;

    const PALAVRAS = {
      um: 1, uma: 1, dois: 2, duas: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, sete: 7, oito: 8,
      nove: 9, dez: 10, onze: 11, doze: 12, treze: 13, quatorze: 14, catorze: 14, quinze: 15,
      dezesseis: 16, dezessete: 17, dezoito: 18, dezenove: 19, vinte: 20, trinta: 30, quarenta: 40,
      cinquenta: 50, sessenta: 60, setenta: 70, oitenta: 80, noventa: 90, cem: 100, cento: 100,
      duzentos: 200, duzentas: 200, trezentos: 300, trezentas: 300, quatrocentos: 400,
      quatrocentas: 400, quinhentos: 500, quinhentas: 500,
    };

    // "Trinta (30) dias", "30 dias" e "trinta dias" contam como a mesma resposta.
    function normalizar(texto) {
      const limpo = texto.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .replace(/(\d+)\s*\([^)]*\)/g, '$1').replace(/%/g, ' por cento ').replace(/[-.;:()"]/g, ' ')
        .split(/\s+/).filter(Boolean);
      const saida = [];
      for (let i = 0; i < limpo.length; i += 1) {
        const valor = PALAVRAS[limpo[i]];
        if (!valor) {
          saida.push(limpo[i]);
          continue;
        }
        let soma = valor;
        while (limpo[i + 1] === 'e' && PALAVRAS[limpo[i + 2]] < 100 && soma % 10 === 0) {
          soma += PALAVRAS[limpo[i + 2]];
          i += 2;
        }
        saida.push(String(soma));
      }
      return saida.join(' ');
    }

    const lacunasDe = (bloco) => [...bloco.querySelectorAll('button.cf-lacuna')]
      .filter((b) => b.closest('.cf-bloco') === bloco);
    const visivel = (b) => b.getClientRects().length > 0;

    function botao(texto, acao, principal) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `btn-acao-discreta${principal ? ' btn-principal' : ''}`;
      b.textContent = texto;
      b.addEventListener('click', acao);
      return b;
    }

    function irPara(btn) {
      if (atual) atual.classList.remove('atual');
      atual = btn;
      btn.classList.add('atual');
      definirRevelada(btn, false);
      atualizarContador();
      const bloco = btn.closest('.cf-bloco');
      const grupo = lacunasDe(bloco);
      titulo.textContent = `${bloco.dataset.rotuloCompleto}: lacuna ${grupo.indexOf(btn) + 1} de ${grupo.length}`;
      form.hidden = false;
      correcao.hidden = true;
      campo.value = '';
      placar.textContent = '';
      bloco.scrollIntoView({ block: 'center' });
      campo.focus({ preventScroll: true });
    }

    function proxima() {
      const todas = [...leitor.querySelectorAll('button.cf-lacuna')].filter(visivel);
      const depois = todas.slice(todas.indexOf(atual) + 1);
      const alvo = depois.find((b) => !b.dataset.resposta);
      if (alvo) irPara(alvo);
      else {
        const fim = 'Não há mais lacunas adiante nesta seção.';
        resultado.textContent = fim;
        correcao.dataset.status = 'neutro';
        acoes.replaceChildren(botao('Voltar ao início', () => irPara(todas[0]), true), botao('Fechar', fecharComFoco));
        anunciar(fim);
        acoes.firstChild.focus({ preventScroll: true });
      }
    }

    function mostrarCorrecao(texto, situacao, botoes) {
      definirRevelada(atual, true);
      atualizarContador();
      form.hidden = true;
      correcao.hidden = false;
      correcao.dataset.status = situacao;
      resultado.textContent = texto;
      acoes.replaceChildren(...botoes);
      anunciar(texto);
      acoes.firstChild.focus({ preventScroll: true });
    }

    // Devolve true quando fechou o dispositivo: o resultado fica na tela até a pessoa seguir.
    function pontuar(acertou) {
      const bloco = atual.closest('.cf-bloco');
      const grupo = lacunasDe(bloco);
      atual.dataset.resposta = acertou ? 'certa' : 'errada';
      if (!grupo.every((b) => b.dataset.resposta)) return false;
      concluir(bloco, grupo);
      return true;
    }

    function avaliar(acertou) {
      if (!pontuar(acertou)) {
        proxima();
        return;
      }
      acoes.replaceChildren(btnProxima());
      acoes.firstChild.focus({ preventScroll: true });
    }

    const btnProxima = () => botao('Próxima lacuna', proxima, true);

    function conferir() {
      const termo = atual.textContent;
      if (normalizar(campo.value) === normalizar(termo)) {
        mostrarCorrecao(`Certo: ${termo}.`, 'acerto', [btnProxima()]);
        pontuar(true);
        return;
      }
      // Só depois de ver o texto a pessoa sabe se a diferença era de forma ou de conteúdo.
      mostrarCorrecao(`Você escreveu “${campo.value.trim()}”. O texto diz “${termo}”.`, 'erro', [
        botao('Errei', () => avaliar(false), true),
        botao('Disse o mesmo', () => avaliar(true)),
      ]);
    }

    function mostrar() {
      mostrarCorrecao(`O termo é “${atual.textContent}”. Você lembrava?`, 'neutro', [
        botao('Lembrava', () => avaliar(true), true),
        botao('Não lembrava', () => avaliar(false)),
      ]);
    }

    async function obterSessao() {
      if (sessao) return sessao;
      const resp = await fetch('/api/conta/me', { credentials: 'same-origin' });
      sessao = resp.ok ? await resp.json() : { autenticado: false };
      return sessao;
    }

    async function concluir(bloco, grupo) {
      const acertos = grupo.filter((b) => b.dataset.resposta === 'certa').length;
      const parcial = `${bloco.dataset.rotuloCompleto}: ${acertos} de ${grupo.length} ${grupo.length === 1 ? 'certa' : 'certas'}.`;
      grupo.forEach((b) => delete b.dataset.resposta);
      placar.textContent = parcial;
      if (document.getElementById('cf-arvore')?.dataset.contas !== '1') return;
      try {
        const s = await obterSessao();
        if (!s.autenticado) {
          placar.textContent = `${parcial} Entre na sua conta para guardar os acertos e agendar a revisão.`;
          return;
        }
        const resp = await fetch(`/api/conta/lacunas/${encodeURIComponent(bloco.dataset.dispositivoSlug)}`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': s.csrf_token || '' },
          body: JSON.stringify({ total: grupo.length, acertos, fila: Boolean(blocoFila) }),
        });
        if (!resp.ok) throw new Error('falha');
        const dados = await resp.json();
        const [, mes, dia] = dados.proxima_revisao_em.split('-');
        placar.textContent = `${parcial} Guardado. Próxima revisão em ${dia}/${mes}.`;
        if (blocoFila) seguirFila(dados);
      } catch {
        placar.textContent = `${parcial} Não foi possível guardar. Responda de novo mais tarde.`;
      }
    }

    function seguirFila({ proximo, pendentes }) {
      const link = document.createElement('a');
      link.className = 'btn-acao-discreta btn-principal';
      link.href = proximo
        ? `/titulo/${encodeURIComponent(proximo.secao_id)}?lacunas=${encodeURIComponent(proximo.slug)}`
        : '/conta/lacunas';
      link.textContent = proximo ? `Próximo da revisão: ${proximo.rotulo} (${pendentes})` : 'Revisão de hoje concluída';
      acoes.replaceChildren(link);
      link.focus();
    }

    function abrir(inicial) {
      const todas = [...leitor.querySelectorAll('button.cf-lacuna')].filter(visivel);
      const topo = barra.getBoundingClientRect().bottom;
      const alvo = inicial || todas.find((b) => b.getBoundingClientRect().top > Math.max(topo, 0)) || todas[0];
      if (!alvo) return;
      painel.hidden = false;
      document.body.classList.add('com-painel-lacuna');
      btnResponder.setAttribute('aria-expanded', 'true');
      irPara(alvo);
    }

    function fechar() {
      if (painel.hidden) return;
      painel.hidden = true;
      document.body.classList.remove('com-painel-lacuna');
      btnResponder.setAttribute('aria-expanded', 'false');
      if (atual) atual.classList.remove('atual');
      atual = null;
    }

    function fecharComFoco() {
      const volta = atual;
      fechar();
      (volta || btnResponder).focus({ preventScroll: true });
    }

    btnResponder.addEventListener('click', () => (painel.hidden ? abrir() : fechar()));
    id('painel-lacuna-fechar').addEventListener('click', fecharComFoco);
    id('painel-lacuna-mostrar').addEventListener('click', mostrar);
    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      if (campo.value.trim()) conferir();
      else campo.focus();
    });
    painel.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') fecharComFoco();
    });

    return {
      aberto: () => !painel.hidden,
      irPara,
      fechar,
      retomarFila() {
        if (!pedido) return;
        ativarModoLacunas();
        abrir(blocoFila ? lacunasDe(blocoFila)[0] : undefined);
      },
    };
  })();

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
        delete btn.dataset.resposta;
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

  treino.retomarFila();
})();
