(() => {
  'use strict';

  const btnImprimir = document.getElementById('btn-imprimir-dossie');
  if (btnImprimir) {
    btnImprimir.addEventListener('click', () => window.print());
  }

  const root = document.getElementById('conteudo-conta');
  if (!root) return;

  const csrfToken = root.dataset.csrf || '';

  // Celular: as seções da conta ficam recolhidas atrás do nome da seção atual.
  const btnSecoes = document.getElementById('btn-secoes-conta');
  const navSecoes = document.getElementById('secoes-conta');
  if (btnSecoes && navSecoes) {
    btnSecoes.addEventListener('click', () => {
      const abrir = btnSecoes.getAttribute('aria-expanded') !== 'true';
      btnSecoes.setAttribute('aria-expanded', String(abrir));
      navSecoes.classList.toggle('aberto', abrir);
    });
  }
  const elErro = document.getElementById('conta-erro');
  const elOk = document.getElementById('conta-ok');

  function mostrarErro(msg) {
    if (elOk) elOk.hidden = true;
    if (!elErro) return;
    elErro.textContent = msg;
    elErro.hidden = false;
  }

  function mostrarOk(msg) {
    if (elErro) elErro.hidden = true;
    if (!elOk) return;
    elOk.textContent = msg;
    elOk.hidden = false;
  }

  async function apiJson(url, metodo, corpo = null) {
    const headers = { 'X-CSRF-Token': csrfToken };
    const opts = { method: metodo, credentials: 'same-origin', headers };
    if (corpo !== null) {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(corpo);
    }
    const resp = await fetch(url, opts);
    const dados = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(dados.erro || 'Não foi possível concluir a operação.');
      err.dados = dados;
      throw err;
    }
    return dados;
  }

  const btnSair = document.getElementById('btn-sair-conta');
  if (btnSair) {
    btnSair.addEventListener('click', async () => {
      try {
        await apiJson('/api/auth/sair', 'POST', {});
        try {
          window.sessionStorage.setItem('cf_nav_conta_estado', 'anonimo');
        } catch {
          // Ignora indisponibilidade de sessionStorage
        }
        window.location.replace('/entrar?saiu=1');
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  const btnPortal = document.getElementById('btn-portal-stripe');
  if (btnPortal) {
    btnPortal.addEventListener('click', async () => {
      btnPortal.disabled = true;
      try {
        const dados = await apiJson('/api/billing/portal', 'POST', {});
        if (dados.portal_url) {
          window.location.assign(dados.portal_url);
        }
      } catch (err) {
        btnPortal.disabled = false;
        mostrarErro(err.message);
      }
    });
  }

  const formFav = document.getElementById('form-novo-favorito');
  if (formFav) {
    formFav.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formFav);
      try {
        await apiJson('/api/conta/favoritos', 'POST', {
          dispositivo_slug: String(fd.get('dispositivo_slug') || '').trim(),
          etiquetas: String(fd.get('etiquetas') || '').trim(),
        });
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  const filtroFav = document.getElementById('filtro-favoritos');
  if (filtroFav) {
    filtroFav.addEventListener('input', () => {
      const q = filtroFav.value.trim().toLowerCase();
      document.querySelectorAll('#lista-favoritos .conta-item-card').forEach((item) => {
        const texto = item.dataset.busca || '';
        item.hidden = Boolean(q && !texto.includes(q));
      });
    });
  }

  document.querySelectorAll('[data-remover-favorito]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const slug = btn.dataset.removerFavorito;
      try {
        await apiJson(`/api/conta/favoritos/${encodeURIComponent(slug)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  const formNota = document.getElementById('form-nova-nota');
  if (formNota) {
    formNota.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formNota);
      const slug = String(fd.get('dispositivo_slug') || '').trim();
      const conteudo = String(fd.get('conteudo_md') || '').trim();
      try {
        await apiJson(`/api/conta/notas/${encodeURIComponent(slug)}`, 'PUT', {
          conteudo_md: conteudo,
        });
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  document.querySelectorAll('[data-remover-nota]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const slug = btn.dataset.removerNota;
      try {
        await apiJson(`/api/conta/notas/${encodeURIComponent(slug)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  const formAlerta = document.getElementById('form-novo-alerta');
  if (formAlerta) {
    formAlerta.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formAlerta);
      try {
        await apiJson('/api/conta/alertas', 'POST', {
          tipo: String(fd.get('tipo') || 'dispositivo'),
          alvo: String(fd.get('alvo') || '').trim(),
          rotulo: String(fd.get('rotulo') || '').trim(),
        });
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  document.querySelectorAll('[data-toggle-alerta]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.toggleAlerta;
      const ativo = btn.dataset.ativo === 'true';
      try {
        await apiJson(`/api/conta/alertas/${encodeURIComponent(id)}`, 'PATCH', { ativo });
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-remover-alerta]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.removerAlerta;
      try {
        await apiJson(`/api/conta/alertas/${encodeURIComponent(id)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  const formNovoCaderno = document.getElementById('form-novo-caderno');
  if (formNovoCaderno) {
    formNovoCaderno.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formNovoCaderno);
      try {
        await apiJson('/api/conta/cadernos', 'POST', {
          titulo: String(fd.get('titulo') || '').trim(),
        });
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  document.querySelectorAll('[data-remover-caderno]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.removerCaderno;
      try {
        await apiJson(`/api/conta/cadernos/${encodeURIComponent(id)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-remover-item-caderno]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const cadId = btn.dataset.removerItemCaderno;
      const slug = btn.dataset.slug || '';
      try {
        await apiJson(
          `/api/conta/cadernos/${encodeURIComponent(cadId)}/itens/${encodeURIComponent(slug)}`,
          'DELETE',
        );
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-desmarcar-estudado]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const slug = btn.dataset.desmarcarEstudado;
      try {
        await apiJson(`/api/conta/estudados/${encodeURIComponent(slug)}`, 'POST', {});
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-remover-marcacao]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.removerMarcacao;
      try {
        await apiJson(`/api/conta/marcacoes/${encodeURIComponent(id)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  const formMetaEstudo = document.getElementById('form-meta-estudo');
  if (formMetaEstudo) {
    formMetaEstudo.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formMetaEstudo);
      try {
        await apiJson('/api/conta/meta-estudo', 'PUT', {
          meta_diaria_minutos: Number(fd.get('meta_diaria_minutos')),
          meta_diaria_dispositivos: Number(fd.get('meta_diaria_dispositivos')),
        });
        mostrarOk('Meta diária de estudo atualizada.');
        window.setTimeout(() => window.location.reload(), 600);
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  const formPerfil = document.getElementById('form-perfil-lgpd');
  if (formPerfil) {
    formPerfil.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formPerfil);
      try {
        await apiJson('/api/conta/perfil', 'PATCH', {
          nome: String(fd.get('nome') || '').trim(),
          lgpd_radar_optin: formPerfil.querySelector('input[name="lgpd_radar_optin"]').checked,
        });
        mostrarOk('Preferências atualizadas com sucesso.');
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  const formExcluir = document.getElementById('form-excluir-conta');
  if (formExcluir) {
    formExcluir.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formExcluir);
      const confirmacao = String(fd.get('confirmacao') || '').trim();
      try {
        await apiJson('/api/conta/excluir', 'POST', { confirmacao });
        try {
          window.sessionStorage.setItem('cf_nav_conta_estado', 'anonimo');
        } catch {
          // Ignora indisponibilidade de sessionStorage
        }
        window.location.replace('/entrar?saiu=1');
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  }

  document.querySelectorAll('[data-clonar-trilha]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const trilhaId = btn.dataset.clonarTrilha;
      if (!trilhaId) return;
      btn.disabled = true;
      try {
        const dados = await apiJson(`/api/conta/trilhas/${encodeURIComponent(trilhaId)}/clonar`, 'POST', {});
        mostrarOk(`Trilha clonada como caderno "${dados.caderno?.titulo || ''}".`);
        window.location.reload();
      } catch (err) {
        btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  });

  const selErroBanca = document.getElementById('filtro-erros-banca');
  const selErroStatus = document.getElementById('filtro-erros-status');
  function filtrarErrosTreino() {
    const banca = selErroBanca ? selErroBanca.value : '';
    const st = selErroStatus ? selErroStatus.value : '';
    document.querySelectorAll('#lista-erros-treino .conta-erro-card').forEach((item) => {
      const okBanca = !banca || item.dataset.banca === banca;
      const okSt = !st || (st === 'hoje' ? item.dataset.devido === 'sim' : item.dataset.status === st);
      item.hidden = !(okBanca && okSt);
    });
  }
  if (selErroBanca) selErroBanca.addEventListener('change', filtrarErrosTreino);
  if (selErroStatus) {
    selErroStatus.addEventListener('change', filtrarErrosTreino);
    if (new URLSearchParams(window.location.search).get('fila') === 'hoje') {
      selErroStatus.value = 'hoje';
      filtrarErrosTreino();
    }
  }

  function revelarSolucaoErro(card, escolha) {
    const gabarito = card.dataset.gabarito || '';
    card.querySelectorAll('[data-refazer]').forEach((b) => {
      b.disabled = true;
      const valor = b.dataset.refazer;
      if (valor === gabarito) b.classList.add('correta');
      else if (valor === escolha) b.classList.add('incorreta');
      const just = b.querySelector('.treino-alt-justificativa');
      if (just) just.hidden = false;
    });
    const solucao = card.querySelector('.conta-erro-solucao');
    if (solucao) solucao.hidden = false;
    const btnVer = card.querySelector('[data-ver-gabarito]');
    if (btnVer) btnVer.hidden = true;
  }

  document.querySelectorAll('.conta-erro-card').forEach((card) => {
    card.querySelectorAll('[data-refazer]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const escolha = btn.dataset.refazer;
        const acertou = escolha === card.dataset.gabarito;
        revelarSolucaoErro(card, escolha);
        const status = card.querySelector('.conta-erro-refazer-status');
        if (status) {
          status.hidden = false;
          status.dataset.status = acertou ? 'acerto' : 'erro';
          status.textContent = acertou
            ? 'Acertou agora. Se a regra ficou clara, marque como revisada.'
            : 'Errou de novo. Indique a causa e agende uma nova revisão.';
        }
      });
    });
    const btnVer = card.querySelector('[data-ver-gabarito]');
    if (btnVer) btnVer.addEventListener('click', () => revelarSolucaoErro(card, ''));
  });

  document.querySelectorAll('[data-causa-erro]').forEach((sel) => {
    sel.addEventListener('change', async () => {
      const erroId = sel.dataset.causaErro;
      sel.disabled = true;
      try {
        await apiJson(`/api/conta/erros/${encodeURIComponent(erroId)}`, 'PATCH', {
          causa_aluno: sel.value,
        });
        const card = sel.closest('.conta-erro-card');
        const rotulo = card?.querySelector('[data-rotulo-causa]');
        if (rotulo) rotulo.textContent = sel.selectedOptions[0].textContent.replace(' (sugestão da IA)', '');
        card?.querySelector('.conta-erro-sugestao')?.remove();
        mostrarOk('Causa do erro registrada.');
      } catch (err) {
        mostrarErro(err.message);
      } finally {
        sel.disabled = false;
      }
    });
  });

  document.querySelectorAll('[data-adiar-erro]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const erroId = btn.dataset.adiarErro;
      btn.disabled = true;
      try {
        const dados = await apiJson(`/api/conta/erros/${encodeURIComponent(erroId)}`, 'PATCH', {
          adiar_dias: Number(btn.dataset.dias),
        });
        const data = dados.erro?.proxima_revisao_em || '';
        const card = btn.closest('.conta-erro-card');
        if (card) {
          card.dataset.devido = 'nao';
          card.dataset.status = 'pendente';
        }
        mostrarOk(data ? `Nova revisão agendada para ${data.slice(8, 10)}/${data.slice(5, 7)}.` : 'Revisão reagendada.');
      } catch (err) {
        mostrarErro(err.message);
      } finally {
        btn.disabled = false;
      }
    });
  });

  document.querySelectorAll('[data-erro-flashcard]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const dados = await apiJson(
          `/api/conta/erros/${encodeURIComponent(btn.dataset.erroFlashcard)}/flashcard`,
          'POST',
          {},
        );
        btn.textContent = dados.ja_existia ? 'Já está nos flashcards ✓' : 'Flashcard criado ✓';
      } catch (err) {
        btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-erro-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const erroId = btn.dataset.erroId;
      const novoStatus = btn.dataset.novoStatus;
      if (!erroId || !novoStatus) return;
      btn.disabled = true;
      try {
        await apiJson(`/api/conta/erros/${encodeURIComponent(erroId)}`, 'PATCH', {
          status: novoStatus,
        });
        window.location.reload();
      } catch (err) {
        btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-mostrar-verso]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.dataset.mostrarVerso;
      const box = document.querySelector(`[data-fc-verso="${CSS.escape(id)}"]`);
      if (box) {
        box.hidden = false;
        btn.hidden = true;
      }
    });
  });

  document.querySelectorAll('[data-revisar-fc]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.revisarFc;
      const qualidade = btn.dataset.qualidade;
      if (!id || !qualidade) return;
      btn.disabled = true;
      try {
        await apiJson(`/api/conta/flashcards/${encodeURIComponent(id)}/revisar`, 'POST', {
          qualidade,
        });
        window.location.reload();
      } catch (err) {
        btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-remover-flashcard]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.removerFlashcard;
      if (!id) return;
      try {
        await apiJson(`/api/conta/flashcards/${encodeURIComponent(id)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  document.querySelectorAll('[data-remover-lacunas]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiJson(`/api/conta/lacunas/${encodeURIComponent(btn.dataset.removerLacunas)}`, 'DELETE');
        window.location.reload();
      } catch (err) {
        mostrarErro(err.message);
      }
    });
  });

  const formGerarDisc = document.getElementById('form-gerar-discursiva');
  if (formGerarDisc) {
    const campo = formGerarDisc.elements.dispositivo_id;
    const opcoes = document.getElementById('opcoes-dispositivo');
    let temporizador;
    campo.addEventListener('input', () => {
      clearTimeout(temporizador);
      const termo = campo.value.trim();
      if (termo.length < 2) return opcoes.replaceChildren();
      temporizador = setTimeout(async () => {
        try {
          const r = await fetch('/api/busca?q=' + encodeURIComponent(termo));
          const dados = await r.json();
          if (termo !== campo.value.trim()) return;
          opcoes.replaceChildren(...(dados.dispositivos || []).map(d => {
            const opcao = document.createElement('option');
            opcao.value = d.slug;
            opcao.label = d.rotulo_completo;
            return opcao;
          }));
        } catch {
          if (campo.value.trim() === termo) opcoes.replaceChildren();
        }
      }, 250);
    });
    formGerarDisc.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(formGerarDisc);
      const btn = formGerarDisc.querySelector('button[type="submit"]');
      if (btn) btn.disabled = true;
      try {
        await apiJson('/api/ia/discursiva/gerar', 'POST', {
          dispositivo_id: String(fd.get('dispositivo_id') || '').trim(),
          banca: String(fd.get('banca') || 'fgv'),
          nivel: String(fd.get('nivel') || 'intermediario'),
        });
        mostrarOk('Questão discursiva gerada. Escreva sua resposta abaixo para correção.');
        window.location.reload();
      } catch (err) {
        if (btn) btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  }

  document.querySelectorAll('.form-corrigir-discursiva').forEach((form) => {
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const discId = form.dataset.discId;
      const fd = new FormData(form);
      const btn = form.querySelector('button[type="submit"]');
      if (btn) btn.disabled = true;
      try {
        await apiJson('/api/ia/discursiva/corrigir', 'POST', {
          discursiva_id: discId,
          resposta: String(fd.get('resposta') || '').trim(),
        });
        mostrarOk('Correção concluída com espelho verificável.');
        window.location.reload();
      } catch (err) {
        if (btn) btn.disabled = false;
        mostrarErro(err.message);
      }
    });
  });
})();