// Trilhas por edital (S23): colar o conteúdo, conferir a associação e salvar.
(() => {
  'use strict';

  const raiz = document.getElementById('conteudo-conta');
  const secao = document.getElementById('trilhas-edital');
  if (!raiz || !secao) return;

  const formColar = document.getElementById('trilha-colar');
  const formConferir = document.getElementById('trilha-conferir');
  const titulo = document.getElementById('trilha-conferir-titulo');
  const lista = document.getElementById('trilha-conferencia');
  const resumo = document.getElementById('trilha-resumo');
  const aviso = document.getElementById('trilha-aviso');
  const API = '/api/conta/trilhas-edital';

  let dados = null; // resposta da análise ou da trilha salva
  let trilhaId = null; // preenchido ao revisar uma trilha já salva
  let origem = null; // elemento que recebe o foco ao voltar
  let textoAnalisado = '';
  const revisoes = new Map(); // "item.assunto" -> slugs

  async function api(url, metodo, corpo) {
    const resp = await fetch(url, {
      method: metodo,
      credentials: 'same-origin',
      headers: { 'X-CSRF-Token': raiz.dataset.csrf || '', 'Content-Type': 'application/json' },
      body: metodo === 'GET' ? undefined : JSON.stringify(corpo || {}),
    });
    const json = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(json.erro || 'Não foi possível concluir. Tente de novo.');
    return json;
  }

  function el(nome, classe, texto) {
    const no = document.createElement(nome);
    if (classe) no.className = classe;
    if (texto !== undefined) no.textContent = texto;
    return no;
  }

  function erro(id, mensagem) {
    const alvo = document.getElementById(id);
    if (!alvo) return;
    alvo.textContent = mensagem || '';
    alvo.hidden = !mensagem;
  }

  const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
  const slugsDe = (chave, assunto) => revisoes.get(chave) || assunto.dispositivos;

  // Artigos seguidos viram um só bloco: "Arts. 44 a 58".
  function agrupar(slugs) {
    const grupos = [];
    slugs.forEach((slug) => {
      const info = dados.dispositivos[slug] || { rotulo: slug, indice: null };
      const ultimo = grupos[grupos.length - 1];
      if (ultimo && info.indice !== null && ultimo.fim === info.indice - 1) {
        ultimo.fim = info.indice;
        ultimo.slugs.push(slug);
      } else {
        grupos.push({ fim: info.indice === null ? -2 : info.indice, slugs: [slug] });
      }
    });
    return grupos.map((g) => {
      const rotulo = (s) => (dados.dispositivos[s] || { rotulo: s }).rotulo;
      const primeiro = rotulo(g.slugs[0]);
      const ultimo = rotulo(g.slugs[g.slugs.length - 1]).replace(/^Art\. /, '');
      const nome = g.slugs.length === 1 ? primeiro : `${primeiro.replace(/^Art\. /, 'Arts. ')} a ${ultimo}`;
      return { nome, slugs: g.slugs };
    });
  }

  function situacaoTexto(chave, assunto) {
    if (revisoes.has(chave) || assunto.revisado) return 'Ajustado por você';
    if (assunto.dispositivos.length) return '';
    if (assunto.nota) return assunto.nota;
    return 'Sem artigo reconhecido. Se houver um, acrescente.';
  }

  // "37", "art. 5º", "103-A" ou "44 a 58" -> slugs de artigos existentes
  function lerArtigos(texto) {
    const m = texto.trim().toLowerCase().replace(/[ºo°.]/g, '').replace(/^arts?\s*/, '')
      .match(/^(\d{1,3}(?:-?[a-h])?)(?:\s*(?:a|até|ate|-|–)\s*(\d{1,3}(?:-?[a-h])?))?$/);
    if (!m) return [];
    const slug = (n) => {
      const alvo = `art-${n.replace(/^(\d+)-?([a-h])$/, '$1-$2')}`;
      return dados.dispositivos[alvo] ? alvo : null;
    };
    const inicio = slug(m[1]);
    if (!inicio) return [];
    if (!m[2]) return [inicio];
    const fim = slug(m[2]);
    if (!fim) return [];
    const [de, ate] = [dados.dispositivos[inicio].indice, dados.dispositivos[fim].indice];
    return Object.keys(dados.dispositivos).filter((s) => {
      const i = dados.dispositivos[s].indice;
      return i !== null && i >= de && i <= ate;
    });
  }

  const ordem = (a, b) => ordemDos.get(a) - ordemDos.get(b);
  let ordemDos = new Map();

  function atualizarResumo() {
    let com = 0;
    let sem = 0;
    const todos = new Set();
    dados.itens.forEach((item, i) => item.assuntos.forEach((assunto, j) => {
      const slugs = slugsDe(`${i}.${j}`, assunto);
      if (slugs.length) com += 1; else sem += 1;
      slugs.forEach((s) => todos.add(s));
    }));
    const partes = [
      `${plural(com, 'assunto tem', 'assuntos têm')} artigo na Constituição e ${plural(sem, 'ficou', 'ficaram')} fora da base, por ser doutrina, lei ou título sem artigo próprio.`,
      `A trilha soma ${plural(todos.size, 'dispositivo', 'dispositivos')}.`,
    ];
    if (dados.reaproveitados) {
      partes.push(`${plural(dados.reaproveitados, 'ajuste seu foi reaproveitado', 'ajustes seus foram reaproveitados')} de outra trilha.`);
    }
    resumo.textContent = partes.join(' ');
  }

  function desenharAssunto(linha, i, j) {
    const chave = `${i}.${j}`;
    const assunto = dados.itens[i].assuntos[j];
    const slugs = slugsDe(chave, assunto);
    linha.replaceChildren();
    linha.dataset.vazio = slugs.length ? 'nao' : 'sim';
    linha.append(el('p', '', assunto.texto));

    const blocos = el('div', 'trilha-blocos');
    agrupar(slugs).forEach((grupo) => {
      const bloco = el('span', 'trilha-bloco');
      bloco.append(el('span', '', grupo.nome));
      const tirar = el('button', 'trilha-tirar', '×');
      tirar.type = 'button';
      tirar.setAttribute('aria-label', `Tirar ${grupo.nome} de “${assunto.texto}”`);
      tirar.addEventListener('click', () => {
        mudar(linha, i, j, slugs.filter((s) => !grupo.slugs.includes(s)));
        aviso.textContent = `${grupo.nome} retirado.`;
      });
      bloco.append(tirar);
      blocos.append(bloco);
    });
    const abrir = el('button', 'btn-acao-discreta trilha-abrir', '+ Artigo');
    abrir.type = 'button';
    abrir.setAttribute('aria-label', `Acrescentar artigo a “${assunto.texto}”`);
    abrir.addEventListener('click', () => abrirCampo(linha, i, j, abrir));
    blocos.append(abrir);
    linha.append(blocos);

    const nota = situacaoTexto(chave, assunto);
    if (nota) linha.append(el('p', 'trilha-fora', nota));
    if (assunto.leis.length) {
      const nomes = assunto.leis.map((id) => dados.leis[id] || id).join(', ');
      linha.append(el('p', 'trilha-lei', `${nomes}: texto na aba Relações do artigo.`));
    }
  }

  function mudar(linha, i, j, slugs) {
    revisoes.set(`${i}.${j}`, slugs);
    desenharAssunto(linha, i, j);
    atualizarResumo();
    linha.querySelector('.trilha-abrir').focus();
  }

  function abrirCampo(linha, i, j, botao) {
    const caixa = el('div', 'trilha-acrescentar');
    const id = `trilha-artigo-${i}-${j}`;
    const rotulo = el('label', '', 'Artigo ou intervalo');
    rotulo.htmlFor = id;
    const campo = el('input');
    Object.assign(campo, { id, type: 'text', autocomplete: 'off', placeholder: '37 ou 44 a 58', maxLength: 20 });
    campo.setAttribute('enterkeyhint', 'done');
    const ok = el('button', 'btn-acao-discreta', 'Acrescentar');
    ok.type = 'button';
    const falha = el('p', 'trilha-falha');
    falha.id = `${id}-erro`;
    falha.setAttribute('role', 'alert');
    const incluir = () => {
      const novos = lerArtigos(campo.value);
      if (!novos.length) {
        falha.textContent = 'Não achei esse artigo na Constituição. Use só o número, como 37 ou 103-A.';
        campo.setAttribute('aria-invalid', 'true');
        campo.setAttribute('aria-describedby', falha.id);
        campo.focus();
        return;
      }
      const atuais = slugsDe(`${i}.${j}`, dados.itens[i].assuntos[j]);
      mudar(linha, i, j, [...new Set([...atuais, ...novos])].sort(ordem));
      aviso.textContent = 'Artigo acrescentado.';
    };
    campo.addEventListener('input', () => {
      falha.textContent = '';
      campo.removeAttribute('aria-invalid');
    });
    campo.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' && !ev.isComposing) {
        ev.preventDefault();
        incluir();
      } else if (ev.key === 'Escape') {
        caixa.remove();
        botao.hidden = false;
        botao.focus();
      }
    });
    ok.addEventListener('click', incluir);
    caixa.append(rotulo, campo, ok, falha);
    botao.hidden = true;
    linha.append(caixa);
    campo.focus();
  }

  function filtrar() {
    const soVazios = formConferir.elements.filtro.value === 'sem';
    lista.querySelectorAll('.trilha-assuntos > li').forEach((li) => {
      li.hidden = soVazios && li.dataset.vazio !== 'sim';
    });
    lista.querySelectorAll(':scope > li').forEach((li) => {
      li.hidden = !li.querySelector('.trilha-assuntos > li:not([hidden])');
    });
  }

  function mostrarConferencia(resposta, valores) {
    dados = resposta;
    revisoes.clear();
    // O servidor devolve os dispositivos já na ordem da Constituição.
    ordemDos = new Map(resposta.ordem.map((s, i) => [s, i]));
    lista.replaceChildren(...dados.itens.map((item, i) => {
      const li = el('li');
      li.append(el('h4', '', item.numero ? `Item ${item.numero}` : 'Início do conteúdo'));
      const ul = el('ul', 'trilha-assuntos');
      item.assuntos.forEach((_, j) => {
        const linha = el('li');
        desenharAssunto(linha, i, j);
        ul.append(linha);
      });
      li.append(ul);
      return li;
    }));
    formConferir.elements.titulo.value = valores.titulo || '';
    formConferir.elements.data_prova.value = valores.data_prova || '';
    formConferir.elements.filtro.value = 'todos';
    erro('trilha-conferir-erro', '');
    atualizarResumo();
    if (formColar) formColar.hidden = true;
    secao.querySelector('.trilha-lista')?.setAttribute('hidden', '');
    formConferir.hidden = false;
    titulo.focus();
    titulo.scrollIntoView({ block: 'start' });
  }

  function voltar() {
    formConferir.hidden = true;
    if (formColar) formColar.hidden = false;
    secao.querySelector('.trilha-lista')?.removeAttribute('hidden');
    trilhaId = null;
    if (origem) origem.focus();
  }

  async function comBotao(botao, rotulo, tarefa) {
    const antes = botao.textContent;
    botao.disabled = true;
    botao.textContent = rotulo;
    try {
      return await tarefa();
    } finally {
      botao.disabled = false;
      botao.textContent = antes;
    }
  }

  if (formColar) {
    formColar.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const campo = formColar.elements.texto;
      erro('trilha-colar-erro', '');
      try {
        await comBotao(ev.submitter || formColar.querySelector('[type="submit"]'), 'Lendo o conteúdo…', async () => {
          textoAnalisado = campo.value;
          const resposta = await api(`${API}/analisar`, 'POST', { texto: textoAnalisado });
          trilhaId = null;
          origem = campo;
          mostrarConferencia(resposta, {});
        });
      } catch (err) {
        erro('trilha-colar-erro', err.message);
        campo.focus();
      }
    });
  }

  secao.querySelectorAll('[data-trilha-editar]').forEach((botao) => {
    botao.addEventListener('click', async () => {
      const id = botao.closest('[data-trilha]').dataset.trilha;
      try {
        await comBotao(botao, 'Abrindo…', async () => {
          const resposta = await api(`${API}/${encodeURIComponent(id)}`, 'GET');
          trilhaId = id;
          origem = botao;
          mostrarConferencia(resposta, resposta);
        });
      } catch (err) {
        aviso.textContent = err.message;
      }
    });
  });

  // Excluir pede um segundo toque no mesmo botão, que muda de texto.
  secao.querySelectorAll('[data-trilha-excluir]').forEach((botao) => {
    botao.addEventListener('click', async () => {
      if (botao.dataset.confirmar !== 'sim') {
        botao.dataset.confirmar = 'sim';
        botao.textContent = 'Confirmar exclusão';
        aviso.textContent = 'Toque de novo para excluir a trilha. O que você já estudou continua marcado.';
        return;
      }
      try {
        await api(`${API}/${encodeURIComponent(botao.closest('[data-trilha]').dataset.trilha)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        aviso.textContent = err.message;
      }
    });
    botao.addEventListener('blur', () => {
      delete botao.dataset.confirmar;
      botao.textContent = 'Excluir trilha';
    });
  });

  formConferir.addEventListener('change', (ev) => {
    if (ev.target.name === 'filtro') filtrar();
  });
  document.getElementById('trilha-voltar').addEventListener('click', voltar);
  formConferir.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    erro('trilha-conferir-erro', '');
    const corpo = {
      titulo: formConferir.elements.titulo.value,
      data_prova: formConferir.elements.data_prova.value,
      revisoes: Object.fromEntries(revisoes),
    };
    if (!trilhaId) corpo.texto = textoAnalisado;
    try {
      await comBotao(formConferir.querySelector('[type="submit"]'), 'Salvando…', async () => {
        if (trilhaId) await api(`${API}/${encodeURIComponent(trilhaId)}`, 'PUT', corpo);
        else await api(API, 'POST', corpo);
        window.location.assign('/conta/trilhas');
      });
    } catch (err) {
      erro('trilha-conferir-erro', err.message);
    }
  });
})();
