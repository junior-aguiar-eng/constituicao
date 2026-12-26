(() => {
  'use strict';

  function criarModuloBusca(deps) {
    const {
      elBuscaGlobal,
      elBuscaPainel,
      elLimparBusca,
      elAtalhoBusca,
      estado,
      criar,
      abrirDispositivo,
      mostrarBuscaMobile,
    } = deps;

  async function executarBuscaGlobal(termoBruto, hibrida = false) {
    const termo = termoBruto.trim();
    if (elLimparBusca) elLimparBusca.hidden = !termo;
    if (elAtalhoBusca) elAtalhoBusca.hidden = Boolean(termo);
    if (!elBuscaPainel) return;

    const seq = ++estado.buscaSeq;
    if (termo.length < 2) {
      elBuscaPainel.hidden = true;
      return;
    }

    const parametros = new URLSearchParams({ q: termo });
    if (hibrida) parametros.set('modo', 'hibrido');
    try {
      const resp = await window.fetch('/api/busca?' + parametros, {
        headers: { Accept: 'application/json' },
      });
      const dados = await resp.json();
      if (seq !== estado.buscaSeq) return;
      if (resp.status === 401 || resp.status === 429) {
        const entrar = resp.status === 401;
        const retorno = encodeURIComponent(window.location.pathname);
        elBuscaPainel.replaceChildren(criar('a', {
          class: 'busca-item',
          href: entrar ? '/entrar?proximo=' + retorno : '/planos',
          text: entrar ? 'Entre para usar a busca semântica' : 'Cota de busca esgotada. Ver planos',
        }));
        elBuscaPainel.hidden = false;
        return;
      }
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      elBuscaPainel.replaceChildren();
      elBuscaPainel.scrollTop = 0;
      if (hibrida) {
        const texto = dados.modo_efetivo === 'hibrido'
          ? 'Busca semântica · ' + dados.uso_busca_semantica.restantes + ' consultas restantes'
          : 'Exibindo busca textual · sem desconto de crédito';
        elBuscaPainel.append(criar('p', { class: 'busca-vazia', role: 'status', text: texto }));
      } else if (termo.split(/\s+/).length >= 3) {
        elBuscaPainel.append(criar('button', {
          type: 'button', class: 'btn-acao-discreta busca-semantica',
          text: 'Busca semântica · até 1 crédito',
          onclick: (ev) => {
            ev.currentTarget.disabled = true;
            executarBuscaGlobal(termo, true);
          },
        }));
      }
      const disps = dados.dispositivos || [];
      const julgs = dados.julgados || [];

      if (!disps.length && !julgs.length) {
        elBuscaPainel.append(
          criar('p', {
            class: 'busca-vazia',
            text: `Nenhum resultado para “${termo}” na CF/88.`,
          }),
        );
        elBuscaPainel.hidden = false;
        return;
      }

      if (disps.length) {
        elBuscaPainel.append(criar('div', { class: 'busca-grupo-titulo', text: 'Dispositivos da CF/88' }));
        for (const no of disps) {
          const href = `/cf/${encodeURIComponent(no.slug)}`;
          elBuscaPainel.append(
            criar(
              'a',
              {
                class: 'busca-item',
                href,
                onclick: (ev) => {
                  elBuscaPainel.hidden = true;
                  if (no.secao_id === estado.secaoId && document.getElementById(no.id)) {
                    ev.preventDefault();
                    abrirDispositivo(no.id, { rolar: true });
                  }
                },
              },
              criar('strong', {
                text: `${[no.rotulo_completo, no.secao_rotulo].filter(Boolean).join(' · ')}${no.total_julgados ? ` (${no.total_julgados} julgados)` : ''}`,
              }),
              criar('span', { text: no.texto }),
            ),
          );
        }
      }

      if (julgs.length) {
        elBuscaPainel.append(criar('div', { class: 'busca-grupo-titulo', text: 'Jurisprudência do STF' }));
        for (const j of julgs) {
          const href = `/cf/${encodeURIComponent(j.dispositivo_slug)}?julgado=${encodeURIComponent(j.julgado_id)}`;
          elBuscaPainel.append(
            criar(
              'a',
              {
                class: 'busca-item',
                href,
                onclick: (ev) => {
                  elBuscaPainel.hidden = true;
                  if (j.secao_id === estado.secaoId && document.getElementById(j.dispositivo_id)) {
                    ev.preventDefault();
                    abrirDispositivo(j.dispositivo_id, {
                      rolar: true,
                      destaqueJulgado: j.julgado_id,
                    });
                  }
                },
              },
              criar('strong', {
                text: `${j.titulo} · ${j.dispositivo_rotulo}${j.ano ? ` (${j.ano})` : ''}`,
              }),
              criar('span', { text: j.sintese }),
            ),
          );
        }
      }

      elBuscaPainel.hidden = false;
    } catch {
      if (seq !== estado.buscaSeq) return;
      elBuscaPainel.replaceChildren(
        criar('p', { class: 'busca-vazia', text: 'Não foi possível concluir a busca agora.' }),
      );
      elBuscaPainel.hidden = false;
    }
  }

    return { executarBuscaGlobal };
  }

  window.CFBusca = { criar: criarModuloBusca };
})();
