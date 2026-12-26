# S19 a S25 · Rigor jurídico, mesa de estudo e trilhas por edital

**Base de trabalho** — `main` `2683376`. Plano de 24/12/2026, a partir da
[avaliação do site](https://claude.ai/artifact/YNGZcoFEnJ98gLoPiLF1B2) (reparos R1–R17 e
incrementos I1–I10) e do protótipo
[Mesa de estudo](https://claude.ai/artifact/6F3CU5yH9Uh1s1pCjtuNCx). Etapas S19 a S25 concluídas e integradas na `main` (PRs #51 a #58; S22 e S24 unificadas na entrega do PR #55).

## Sequência

| Etapa | Entrega | Itens | Depende de |
|---|---|---|---|
| S19 · Rigor jurídico | Força do precedente, numeração da CF, SV e Foco Prova corretos | R1, R2, R4, R5 | Arquivo `constituicao-stf.json` para R2 e R5 |
| S20 · Uso diário | Links, Modo Lacunas, menu, conta e carregamento sem falhas | R3, R6, R7, R8, R16, R17 | — |
| S21 · Mesa de estudo | Painel único por dispositivo, com padrão visual e acessibilidade | R9–R15, I3, I8, I9 | S19 para os rótulos dos julgados |
| S22 · Remissões legais, piloto | Leis 9.868/1999 e 9.882/1999 ligadas ao art. 102 | — | S21 e ADR de escopo |
| S23 · Trilhas por edital | Do conteúdo programático à trilha conferida pelo aluno | I7 | S19 e S22 |
| S24 · Remissões legais, demais leis | Seis leis restantes da lista fechada | — | S22 |
| S25 · Avanço didático | Essenciais, situação do precedente, lacunas, simulado e redação anterior | I1, I2, I4, I5, I6 | S19 e S21 |

I10 (leitura offline) fica fora desta sequência.

**Relação com S13–S18.** A revisão jurídica independente da S13 continua pendente e não é
substituída pela S19. A observação de estudantes da S14 deve ocorrer depois da S21, para não medir
uma interface prestes a mudar. O beta (S17) e a abertura comercial (S18) só avançam com S19 e S20
concluídas.

**Regras comuns.** Cada etapa tem branch e PR próprios. Mudança visual exige os roteiros Playwright
em 1440, 768 e 360 px. Permanecem as três travas da linha do tempo, a navegação por Título e a
revisão humana. Deploy, gasto de IA e reingestão da base publicada dependem de autorização.

## S19 · Rigor jurídico

1. **S19.1 — Situação da repercussão geral (R1).** Registrar na ingestão se o tema tem mérito
   julgado, mérito pendente ou repercussão geral negada, com o padrão de leitura que já existe em
   `ia/precedentes.py`. Só mérito julgado conta como vinculante em selos, contadores e filtros.
   Mudança de schema exige incremento de `PRAGMA user_version` e teste em banco descartável.
2. **S19.2 — Classes estranhas ao controle concentrado (R1).** Listar para conferência humana as
   decisões de outras classes sob esse rótulo. Não reclassificar RE ou ARE automaticamente, pois
   podem vir de ação direta estadual.
3. **S19.3 — Numeração da CF (R2).** Verificar a sequência de parágrafos e incisos na ingestão e
   enviar quebras à quarentena. Corrigir os arts. 92, 100, 105, 109 e 149, já conferidos nas
   emendas. Conferir em fonte oficial os arts. 40, 107, 158, 160, 167-A, 198 e 201 e o art. 115 do
   ADCT. Preservar os endereços atuais por redirecionamento.
4. **S19.4 — Súmulas vinculantes (R5).** Completar o índice com as SV 9, 17, 20, 36, 47, 48, 54,
   55, 57, 58, 59 e 63, a partir de fonte oficial. Confirmar a situação da SV 30. Aceitar "SV 11" na
   busca e avisar quando o número pedido não estiver na base.
5. **S19.5 — Foco Prova (R4).** Súmula vinculante e tese de mérito nunca saem por data. A recência
   passa a ordenar, sem excluir.

**Critério de saída.** Nenhum tema pendente ou negado com selo de vinculante. Sequência numérica da
CF sem quebra não justificada. SV 11 e 56 visíveis no Foco Prova do art. 1º, III. Um teste por erro
corrigido, que falhe sem a correção.

## S20 · Uso diário

1. **S20.1 — Links diretos (R3).** Posicionar sem animação e corrigir após o carregamento das fontes.
2. **S20.2 — Modo Lacunas (R6).** Reconhecer números compostos e idades. Anunciar o termo revelado
   ao leitor de tela.
3. **S20.3 — Navegação no celular (R7, R8).** Menu acessível em todas as páginas e conteúdo da conta
   visível na primeira tela.
4. **S20.4 — Carregamento e promessas (R16, R17).** Comprimir as respostas. Retirar "Mais procurado"
   e ajustar os textos do Radar e de Atualizações ao que existe.

**Critério de saída.** `/cf/art-102-par-2` abre no dispositivo na primeira visita, sem cache, nas três
larguras. "Vinte e um anos" vira uma lacuna só. Título IV transferido com compressão.

## S21 · Mesa de estudo

Uma mesa por dispositivo substitui a barra "Estudo" e as ações do cabeçalho da linha do tempo. Ela
abre logo abaixo da norma, com um dispositivo aberto por vez.

| Lugar | Conteúdo |
|---|---|
| Ações rápidas | Estudado, Salvar (favoritos e cadernos), Grifar e Copiar com referência |
| Aba Julgados | Linha do tempo, filtros, Panorama e dossiê |
| Aba Treinar | Questões por banca e erros do dispositivo |
| Aba Notas | Anotação com salvamento automático |
| Aba Relações | Remissões da CF, dispositivos com julgados em comum e, na S22, leis |
| Dentro do julgado | Treinar como ação principal; explicação por IA, Tutor e flashcards como secundárias |

1. **S21.1 — Padrão visual.** Definir escalas curtas de letra, espaço e arredondamento, contraste
   mínimo de 4,5:1 e tema escuro (R10, R15, I8). Hoje o CSS tem 57 tamanhos de letra e 34
   arredondamentos.
2. **S21.2 — Estrutura.** Implantar ações e abas com ícone e nome, "Recolher" sempre à mão e cor
   reservada a significado. Ligar uma ferramenta não pode deslocar as outras.
3. **S21.3 — Migração das ferramentas.** Levar cada função para o lugar da tabela, sem perda de
   notas, grifos, favoritos ou cadernos. A tese abre o cartão quando a fonte a trouxer (I3).
4. **S21.4 — Artigo completo.** No caput, "Estudar artigo completo" reúne julgados, notas e treino
   dos incisos e parágrafos.
5. **S21.5 — Acessibilidade e celular.** Artigos e capítulos como títulos, foco preservado após
   responder, Tutor com comportamento de diálogo, redução de movimento, barras fixas menores e barra
   inferior (R9, R11–R14, I9).

**Critério de saída.** Todas as funções atuais acessíveis na mesa. Percurso completo só com teclado.
Art. 5º, LV, com mais de 200 julgados, utilizável a 360 px. Conferência em Safari no iPhone.

## S22 · Remissões legais, piloto

**Decisão de 25/12/2026.** S22 e S24 são feitas em uma única entrega, com as oito leis. A ordem segue
com a S23.

A CF continua sendo o eixo. A lei aparece só onde regulamenta o dispositivo, na aba Relações.

1. **S22.1 — Escopo.** Registrar ADR e ajustar `ESCOPO_APROVADO.md` e `AGENTS.md`, que hoje limitam
   as fontes à CF e ao STF. A exceção vale para lista fechada de leis públicas que regulamentam
   diretamente a Constituição.
2. **S22.2 — Dados.** Guardar cada artigo de lei como registro próprio, com número, texto, vigência,
   fonte e data de conferência. O vínculo com a CF é escolhido por pessoa.
3. **S22.3 — Piloto.** Cadastrar integralmente as Leis 9.868/1999 e 9.882/1999. Mostrar primeiro os
   artigos pertinentes e permitir a leitura da lei inteira. Sinalizar alteração, revogação e
   declaração de inconstitucionalidade.

**Critério de saída.** ADI, ADC, ADO e ADPF estudáveis a partir dos arts. 102 e 103, com fonte e data
de conferência em cada artigo de lei. Sem leitor, linha do tempo ou treino próprios por lei.

## S23 · Trilhas por edital

Recorte inicial em Direito Constitucional e concursos jurídicos.

1. **S23.1 — Medir antes de programar.** Mapear à mão o conteúdo de Constitucional do ENAM e de dois
   editais de magistratura. Contar itens com dispositivo correto, itens de lei e itens só teóricos.
2. **S23.2 — Dicionário de temas.** Associar os temas recorrentes a dispositivos, com revisão humana.
3. **S23.3 — Entrada.** Começar por texto colado. PDF depois, com limite de tamanho próprio e aviso
   para arquivo escaneado. Não guardar o arquivo enviado.
4. **S23.4 — Associação.** O dicionário decide primeiro. A IA sugere apenas o restante e só entre
   dispositivos existentes, com selo próprio, conforme a ADR-0005.
5. **S23.5 — Conferência e estudo.** O aluno revisa antes de salvar. Itens teóricos aparecem como
   "fora da base". A trilha alimenta o plano de hoje até a data da prova.

**Critério de saída.** Meta de acerto fixada depois da S23.1. Nenhum item teórico associado à força a
um artigo. Edital repetido reaproveita o mapeamento já revisado.

## S24 · Remissões legais, demais leis

Incorporada à S22 em 25/12/2026.

| Dispositivo da CF | Lei |
|---|---|
| Art. 103-A | 11.417/2006 (súmula vinculante) |
| Art. 36, III | 12.562/2011 (representação interventiva) |
| Art. 5º, LXIX e LXX | 12.016/2009 (mandado de segurança) |
| Art. 5º, LXXI | 13.300/2016 (mandado de injunção) |
| Art. 5º, LXXII | 9.507/1997 (*habeas data*) |
| Art. 5º, LXXIII | 4.717/1965 (ação popular) |

**Critério de saída.** Mesmos requisitos da S22. Conferir em especial os dispositivos da Lei
12.016/2009 atingidos pela ADI 4.296.

## S25 · Avanço didático

1. **S25.1 — Essenciais por dispositivo (I1).** Cinco a dez julgados escolhidos por pessoa nos
   dispositivos mais densos.
2. **S25.2 — Situação do precedente (I2).** Vigente, superado, modulado ou distinguido, sempre com
   documento oficial e aprovação humana. A data nunca basta para inferir superação.
3. **S25.3 — Lacunas com revisão (I4).** Resposta digitada ou autoavaliada, com acertos guardados e
   repetição espaçada.
4. **S25.4 — Simulado por título e banca (I5)** e **redação anterior e atual (I6).**

**Critério de saída.** Cada essencial e cada situação com responsável, data e fonte registrados.
