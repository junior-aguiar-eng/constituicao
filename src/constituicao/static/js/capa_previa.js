(() => {
  'use strict';

  // Chips de exemplo: preenchem a busca da capa e disparam o mesmo fluxo da digitação.
  const busca = document.getElementById('busca-global');
  document.querySelectorAll('[data-busca-exemplo]').forEach((chip) => {
    chip.addEventListener('click', () => {
      if (!busca) return;
      busca.value = chip.dataset.buscaExemplo || '';
      busca.focus();
      busca.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });

  // Painel "Hoje": só para usuário autenticado, hidratado após /api/conta/me.
  // A página continua pública e cacheável; nada pessoal vem do servidor no HTML.
  const painelHoje = document.getElementById('capa-hoje');
  const previa = document.querySelector('.capa-previa');

  function plural(n, um, varios) {
    return n === 1 ? um : varios;
  }

  function preencherHoje(dados) {
    const campo = (nome) => painelHoje.querySelector(`[data-hoje="${nome}"]`);
    const item = (nome) => painelHoje.querySelector(`[data-hoje-item="${nome}"]`);
    const erros = Number(dados.erros) || 0;
    const cards = Number(dados.flashcards) || 0;
    const minutos = Number(dados.minutos_hoje) || 0;
    const meta = Math.max(Number(dados.meta_minutos) || 0, 1);
    const metaOk = Boolean(dados.meta_atingida);

    campo('erros').textContent = String(erros);
    campo('erros-rotulo').textContent = plural(erros, 'questão errada para refazer', 'questões erradas para refazer');
    item('erros').dataset.pendente = erros ? 'sim' : 'nao';
    campo('flashcards').textContent = String(cards);
    campo('flashcards-rotulo').textContent = plural(cards, 'flashcard para revisar', 'flashcards para revisar');
    item('flashcards').dataset.pendente = cards ? 'sim' : 'nao';
    const lacunas = Number(dados.lacunas) || 0;
    campo('lacunas').textContent = String(lacunas);
    campo('lacunas-rotulo').textContent = plural(lacunas, 'dispositivo com lacunas para rever', 'dispositivos com lacunas para rever');
    item('lacunas').dataset.pendente = 'sim';
    item('lacunas').hidden = !lacunas;
    const trilha = dados.trilha;
    const naTrilha = trilha ? Number(trilha.pendentes_hoje) || 0 : 0;
    if (trilha) {
      campo('trilha').textContent = String(naTrilha);
      campo('trilha-rotulo').textContent = `${plural(naTrilha, 'dispositivo', 'dispositivos')} da trilha ${trilha.titulo}`;
      item('trilha').dataset.pendente = naTrilha ? 'sim' : 'nao';
      item('trilha').hidden = false;
    } else {
      campo('trilha').textContent = 'Edital';
      campo('trilha-rotulo').textContent = 'Montar trilha do seu edital →';
      item('trilha').dataset.pendente = 'nao';
      item('trilha').hidden = false;
    }
    campo('meta').textContent = `${minutos} de ${meta} min`;
    campo('meta-rotulo').textContent = metaOk ? 'meta diária cumprida' : 'da meta diária de leitura';
    item('meta').dataset.pendente = metaOk ? 'nao' : 'sim';
    campo('barra').style.width = `${Math.min(100, Math.round((minutos / meta) * 100))}%`;
    campo('titulo').textContent = erros || cards || lacunas || naTrilha || !metaOk ? 'Sua próxima sessão de estudo' : 'Tudo em dia hoje';

    const comecar = campo('comecar');
    const continuar = document.getElementById('link-continuar-leitura');
    if (erros) {
      comecar.href = item('erros').querySelector('a').getAttribute('href');
      comecar.textContent = 'Começar pelos erros →';
    } else if (cards) {
      comecar.href = item('flashcards').querySelector('a').getAttribute('href');
      comecar.textContent = 'Começar pelos flashcards →';
    } else if (lacunas) {
      comecar.href = item('lacunas').querySelector('a').getAttribute('href');
      comecar.textContent = 'Começar pelas lacunas →';
    } else if (naTrilha && trilha.proximo) {
      comecar.href = `/cf/${encodeURIComponent(trilha.proximo)}`;
      comecar.textContent = 'Continuar a trilha →';
    } else if (!metaOk) {
      comecar.href = continuar && !continuar.hidden ? continuar.getAttribute('href') : '/titulo/titulo-1';
      comecar.textContent = 'Continuar a leitura da CF/88 →';
    }
    // O painel passa a ter a ação principal; o botão do hero vira secundário.
    document.querySelectorAll('.capa-acoes .btn-proximo-titulo').forEach((b) => {
      b.className = 'btn-titulo-anterior';
    });
    painelHoje.hidden = false;
    if (previa) previa.hidden = true;
  }

  if (painelHoje) {
    document.addEventListener('cf:conta-carregada', async (ev) => {
      if (!ev.detail || !ev.detail.autenticado) return;
      try {
        const resp = await fetch('/api/conta/hoje', { credentials: 'same-origin' });
        if (!resp.ok) return;
        preencherHoje(await resp.json());
      } catch {
        // Sem o painel, a capa segue com a prévia pública.
      }
    });
  }

  const btnExpandir = document.querySelector('.capa-previa-expandir');
  const svTexto = document.getElementById('capa-previa-sv-texto');
  if (btnExpandir && svTexto) {
    btnExpandir.addEventListener('click', () => {
      const aberto = svTexto.classList.toggle('expandido');
      btnExpandir.setAttribute('aria-expanded', aberto ? 'true' : 'false');
      btnExpandir.textContent = aberto ? 'Recolher' : 'Ler na íntegra';
    });
  }

  const box = document.getElementById('capa-previa-questao');
  if (!box) return;

  const gabarito = (box.dataset.gabarito || 'E').toUpperCase();
  const feedback = document.getElementById('capa-previa-feedback');
  const botoes = box.querySelectorAll('[data-resposta-previa]');

  botoes.forEach((btn) => {
    btn.addEventListener('click', () => {
      const escolha = (btn.dataset.respostaPrevia || '').toUpperCase();
      const acertou = escolha === gabarito;
      botoes.forEach((b) => {
        b.setAttribute('aria-pressed', b === btn ? 'true' : 'false');
        b.classList.remove('selecionada', 'correta', 'incorreta');
      });
      btn.classList.add('selecionada', acertou ? 'correta' : 'incorreta');
      if (feedback) {
        feedback.hidden = false;
        feedback.dataset.status = acertou ? 'acerto' : 'erro';
        const titulo = feedback.querySelector('.capa-previa-fb-status');
        if (titulo) {
          titulo.textContent = acertou
            ? 'Correto — Gabarito: Errado.'
            : 'Incorreto — Gabarito: Errado.';
        }
      }
    });
  });
})();
