// Simulado por título e banca (S25): correção só no fim; os erros vão para o Caderno de Erros.
(() => {
  'use strict';

  const raiz = document.getElementById('conteudo-conta');
  const secao = document.getElementById('simulado');
  const form = document.getElementById('simulado-form');
  if (!raiz || !secao || !form) return;

  const aviso = document.getElementById('simulado-aviso');
  const prova = document.getElementById('simulado-prova');
  const titulo = document.getElementById('simulado-titulo');
  const lista = document.getElementById('simulado-questoes');
  const pendencia = document.getElementById('simulado-pendencia');
  const resultado = document.getElementById('simulado-resultado');
  const btnMontar = form.querySelector('button');
  const btnCorrigir = prova.querySelector('button[type="submit"]');
  const disponivel = JSON.parse(secao.dataset.disponivel);
  const CHAVE = 'cf_simulado_em_curso';
  const CERTO_ERRADO = [{ letra: 'C', texto: 'Certo' }, { letra: 'E', texto: 'Errado' }];
  let atual = null; // { banca, questoes, respostas }
  let confirmou = false;

  function el(nome, classe, texto) {
    const no = document.createElement(nome);
    if (classe) no.className = classe;
    if (texto !== undefined) no.textContent = texto;
    return no;
  }

  async function enviar(url, corpo) {
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': raiz.dataset.csrf || '' },
      body: JSON.stringify(corpo),
    });
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(dados.erro || 'Não foi possível concluir. Tente de novo.');
    return dados;
  }

  // Recarregar a página não pode custar outro treino da cota.
  function guardar() {
    try {
      if (atual) sessionStorage.setItem(CHAVE, JSON.stringify(atual));
      else sessionStorage.removeItem(CHAVE);
    } catch {
      // Sem armazenamento, a prova segue só nesta página.
    }
  }

  function conjuntos() {
    const { secao_id: s, banca } = form.elements;
    return Object.entries(disponivel)
      .filter(([id]) => !s.value || id === s.value)
      .reduce((n, [, bancas]) => n + (bancas[banca.value] || 0), 0);
  }

  function atualizarAviso() {
    const n = conjuntos();
    btnMontar.disabled = !n;
    if (!n) aviso.textContent = 'Ainda não há questões prontas para essa escolha. Tente outra banca ou outro título.';
    else aviso.textContent = `${n} ${n === 1 ? 'dispositivo ou julgado tem' : 'dispositivos e julgados têm'} questões prontas nessa escolha.`;
  }

  const opcoesDe = (q) => (q.tipo === 'certo_errado' ? CERTO_ERRADO : q.alternativas || []);

  function mostrarProva() {
    resultado.hidden = true;
    confirmou = false;
    pendencia.textContent = '';
    btnCorrigir.hidden = false;
    btnCorrigir.textContent = 'Encerrar e corrigir';
    const n = atual.questoes.length;
    titulo.textContent = `${n} ${n === 1 ? 'questão' : 'questões'}`;
    lista.replaceChildren(...atual.questoes.map((q, i) => {
      const item = el('li', 'treino-questao-item');
      const grupo = el('fieldset', 'simulado-questao');
      grupo.append(el('legend', 'treino-questao-enunciado', `${i + 1}. ${q.enunciado}`));
      for (const op of opcoesDe(q)) {
        const rotulo = el('label', 'simulado-opcao');
        const radio = el('input');
        radio.type = 'radio';
        radio.name = `q${i}`;
        radio.value = op.letra;
        radio.checked = atual.respostas[i] === op.letra;
        radio.addEventListener('change', () => {
          atual.respostas[i] = op.letra;
          pendencia.textContent = '';
          confirmou = false;
          btnCorrigir.textContent = 'Encerrar e corrigir';
          guardar();
        });
        rotulo.append(radio, el('span', '', q.tipo === 'certo_errado' ? op.texto : `${op.letra}) ${op.texto}`));
        grupo.append(rotulo);
      }
      item.append(grupo);
      return item;
    }));
    prova.hidden = false;
  }

  function corrigirQuestao(q, i, resposta) {
    const item = lista.children[i];
    item.querySelectorAll('.simulado-opcao').forEach((rotulo) => {
      const radio = rotulo.querySelector('input');
      radio.disabled = true;
      const certa = radio.value === q.gabarito;
      if (certa) rotulo.classList.add('correta');
      else if (radio.value === resposta) rotulo.classList.add('incorreta');
      if (certa || radio.value === resposta) {
        rotulo.append(el('strong', 'simulado-marca', certa ? 'Gabarito' : 'Sua resposta'));
      }
      const alt = (q.alternativas || []).find((a) => a.letra === radio.value);
      if (alt?.justificativa_curta) rotulo.append(el('span', 'simulado-justificativa', alt.justificativa_curta));
    });
    const caixa = el('div', 'treino-feedback');
    caixa.dataset.status = !resposta ? 'branco' : resposta === q.gabarito ? 'acerto' : 'erro';
    const link = el('a', '', `Estudar ${q.dispositivo_rotulo}`);
    link.href = `/cf/${encodeURIComponent(q.dispositivo_slug)}${q.julgado_id ? `?julgado=${encodeURIComponent(q.julgado_id)}` : ''}`;
    caixa.append(
      el('p', 'treino-fb-status', !resposta ? 'Sem resposta' : resposta === q.gabarito ? 'Acerto' : 'Erro'),
      el('p', 'treino-fb-texto', q.comentario_gabarito || ''),
      el('p', 'treino-fb-meta', `Fundamento: ${q.fundamento_oficial || ''}`),
      link,
    );
    item.append(caixa);
  }

  async function salvarRespostas(itens) {
    let falhas = 0;
    for (const { q, resposta } of itens) {
      try {
        await enviar('/api/conta/treino/responder', {
          tentativa_id: `${atual.id}-${q.questao_hash}`,
          chave_cache: q.chave_cache || '',
          dispositivo_slug: q.dispositivo_slug,
          julgado_id: q.julgado_id,
          banca: atual.banca,
          questao_hash: q.questao_hash,
          enunciado: q.enunciado,
          alternativas: q.alternativas || [],
          resposta_usuario: resposta,
          gabarito: q.gabarito,
          comentario: q.comentario_gabarito,
          pegadinha: q.pegadinha_explorada,
          erro_causal: q.erro_causal_tipico || 'regra_desconhecida',
        });
      } catch {
        falhas += 1;
      }
    }
    return falhas;
  }

  async function guardarErros(erradas, linha, certasItens = []) {
    linha.textContent = 'Guardando os erros no Caderno de Erros…';
    if (certasItens.length) await salvarRespostas(certasItens);
    const falhas = await salvarRespostas(erradas);
    if (!falhas) {
      linha.textContent = erradas.length === 1 ? 'O erro foi para o Caderno de Erros.' : `Os ${erradas.length} erros foram para o Caderno de Erros.`;
      atual = null;
      guardar();
      return;
    }
    linha.textContent = `${falhas} de ${erradas.length} erros não foram guardados. `;
    const repetir = el('button', 'btn-acao-discreta', 'Tentar de novo');
    repetir.type = 'button';
    repetir.addEventListener('click', () => guardarErros(erradas, linha));
    linha.append(repetir);
  }

  function corrigir() {
    const { questoes, respostas, banca } = atual;
    const certasItens = questoes.map((q, i) => ({ q, resposta: respostas[i] }))
      .filter(({ q, resposta }) => resposta === q.gabarito);
    const certas = certasItens.length;
    const erradas = questoes.map((q, i) => ({ q, resposta: respostas[i] }))
      .filter(({ q, resposta }) => resposta && resposta !== q.gabarito);
    questoes.forEach((q, i) => corrigirQuestao(q, i, respostas[i]));
    const brancos = questoes.length - certas - erradas.length;
    const linha = el('p');
    linha.setAttribute('role', 'status');
    resultado.replaceChildren(
      el('h3', '', `${certas} de ${questoes.length} certas (${Math.round((certas / questoes.length) * 100)}%)`),
      el('p', '', `${erradas.length} ${erradas.length === 1 ? 'errada' : 'erradas'}, ${brancos} sem resposta.${
        banca === 'cebraspe' ? ` Saldo líquido, com uma errada anulando uma certa: ${certas - erradas.length}.` : ''}`),
      linha,
    );
    resultado.hidden = false;
    btnCorrigir.hidden = true;
    aviso.textContent = '';
    pendencia.textContent = '';
    resultado.focus();
    if (erradas.length) guardarErros(erradas, linha, certasItens);
    else {
      if (certasItens.length) {
        salvarRespostas(certasItens).finally(() => {
          atual = null;
          guardar();
        });
      } else {
        atual = null;
        guardar();
      }
    }
  }

  form.addEventListener('change', atualizarAviso);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    btnMontar.disabled = true;
    try {
      const { secao_id: s, banca, quantidade } = form.elements;
      const dados = await enviar('/api/conta/simulado', {
        secao_id: s.value, banca: banca.value, quantidade: Number(quantidade.value),
      });
      atual = { id: crypto.randomUUID(), banca: dados.banca, questoes: dados.questoes, respostas: {} };
      guardar();
      mostrarProva();
      const pedidas = Number(quantidade.value);
      aviso.textContent = `${dados.questoes.length < pedidas ? `Só havia ${dados.questoes.length} questões prontas. ` : ''}Restam ${dados.uso_treino.restantes} treinos neste mês.`;
      titulo.focus();
    } catch (erro) {
      aviso.textContent = erro.message;
    } finally {
      btnMontar.disabled = false;
    }
  });

  prova.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (!atual) return;
    const faltam = atual.questoes.filter((_, i) => !atual.respostas[i]).length;
    if (faltam && !confirmou) {
      confirmou = true;
      pendencia.textContent = `${faltam} ${faltam === 1 ? 'questão está' : 'questões estão'} sem resposta.`;
      btnCorrigir.textContent = 'Corrigir assim mesmo';
      return;
    }
    corrigir();
  });

  atualizarAviso();
  try {
    atual = JSON.parse(sessionStorage.getItem(CHAVE));
  } catch {
    atual = null;
  }
  if (atual) {
    mostrarProva();
    aviso.textContent = 'Você tem um simulado em andamento logo abaixo.';
  }
})();
