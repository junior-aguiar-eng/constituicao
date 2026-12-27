# ADR-0020 — Hoje na Constituição

**Data:** 27/12/2026

**Status:** Proposto

## Contexto

O estudante quer acompanhar o Supremo sem precisar abrir uma linha do tempo. A página
`/atualizacoes` já registra incorporações editoriais ao acervo. O calendário geral do STF
respondeu HTTP 403 nos testes de acesso direto. A pesquisa de jurisprudência e a consulta
de sessões por incidente devolveram dados utilizáveis.

## Decisão

- Expor `/hoje` e `/hoje/mensal` na aplicação Flask, com as ilustrações de Julgados históricos.
  Cada dia civil de Brasília seleciona um dispositivo do SQLite e exemplos de julgados já
  vinculados. A seleção mensal escolhe uma leitura de cada uma das três edições disponíveis
  pelo primeiro dia do mês. Não há inscrição, envio por e-mail ou custo de inferência.
- Manter o coletor em processo separado. Um único escritor substitui os arquivos locais
  de informativos e sessões de forma independente e atômica. O servidor lê a última edição
  disponível sem consultar a rede. Não há alteração no schema, na fila ou na linha do tempo.
  A incorporação de jurisprudência continua sujeita à [ADR-0002](0002-vigilancia-deterministica-sem-triagem-ia.md).
- Consultar a base `novo_informativo` da [Pesquisa do STF](https://jurisprudencia.stf.jus.br/).
  Aceitar apenas o endereço HTTPS do PDF correspondente ao volume no domínio do STF.
  Preservar a edição anterior em caso de regressão, truncamento ou falha da fonte.
  O ReportLab (BSD) gera em memória o caderno independente com títulos e resumos da fonte.
  A [publicação do Tribunal](https://portal.stf.jus.br/textos/vertexto.asp?servico=informativostf)
  permanece acessível pelo link original. Capas e cadernos são do projeto.
- Consultar até dez decisões recentes de ADI, ADPF, ADC e ADO com a expressão “plenário virtual”.
  Usar `externo_seq_objeto_incidente`, resolver os incidentes relacionados (até seis por principal)
  e consultar [a sessão virtual por incidente](https://sistemas.stf.jus.br/repgeral/votacao?sessaoVirtual=7706603).
  Reconsultar até trinta incidentes acompanhados por ciclo antes de considerar novos.
  Manter apenas identificação pública, órgão e datas. Não guardar partes, manifestações ou votos.
- As três chamadas iniciais são uma seleção da [notícia de 18/12/2026](https://noticias.stf.jus.br/postsnoticias/confira-os-destaques-do-plenario-virtual-31/).
  Os títulos só entram com confirmação do processo, incidente e início dessa sessão. Sem eles,
  as chamadas usam títulos dos informativos em rodízio diário. Sem arquivos, a leitura e a
  exposição continuam acessíveis. Notícias gerais, pauta presencial e boletim abrem no STF.

## Limites e operação

Uma sessão pode ter vários processos e um processo pode aparecer em várias sessões. Datas
previstas não confirmam julgamento, retirada, resultado ou publicação. A agenda é uma seleção.
A consulta de um incidente desconhecido pode retornar 404. Falhas de reconfirmação de processos
acompanhados geram estado parcial e guardam o identificador para o próximo ciclo. Apenas sessões
consultadas hoje ou ontem aparecem. Uma falha completa mantém o arquivo anterior datado.

Na raiz do projeto, com o banco já ingerido e `uv sync --locked` executado, iniciar o coletor
separadamente do servidor web.

```powershell
uv run --locked python -X utf8 -m constituicao.hoje --continuo
```

Executa ao iniciar e às 06h de Brasília enquanto o processo estiver ativo. Para um agendador
externo, remover `--continuo` e executar uma vez por dia. O código 2 indica ciclo parcial ou
falha de uma fonte. Conferir os logs e as datas dos arquivos. O diretório padrão é `hoje/`
ao lado do SQLite. `CONSTITUICAO_HOJE_DIR` permite escolher um diretório compartilhado entre
o escritor e o servidor, com substituição atômica no mesmo sistema de arquivos.

## Execução em nuvem

O Cloud Scheduler aciona o Cloud Run Job `constituicao-hoje` às 06h em `America/Sao_Paulo`.
O comando do job é `python -X utf8 -m constituicao.hoje --nuvem`. Usar uma tarefa, sem o
entrypoint do site, com a variável `CONSTITUICAO_GCS_BUCKET` e uma identidade limitada ao
objeto privado `producao/hoje/edicao-v1.json`. A conta que aciona o job precisa de
`roles/run.invoker` no job. O agendador usa OAuth, sem chave em arquivo.

O job lê a geração atual e envia a próxima com precondição de geração. Em falha de uma fonte,
preserva o último conteúdo válido datado daquela fonte. Uma estreia sem as duas coleções falha.
O site no Cloud Run lê o objeto em memória por até dois minutos por worker e conserva a última
leitura íntegra em falha de rede. Não há dependência do disco do job ou de um computador ligado.

A publicação do site testa a revisão sem tráfego, incluindo uma sessão, o caderno mensal e um PDF.
Para atualizar a imagem do job, usar uma imagem validada do projeto e repetir a execução com
`gcloud run jobs execute constituicao-hoje --wait --region=southamerica-east1 --project=constituicao-e-o-supremo`.
Em falha, conferir os logs, a data das duas coleções e a última execução bem-sucedida. Pausar
`constituicao-hoje-diario` para interromper novas coletas sem excluir a edição ou alterar o banco.
Reverter o site direcionando o tráfego à revisão anterior e o job restaurando seu digest anterior.
