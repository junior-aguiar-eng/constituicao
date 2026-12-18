# S13 a S18 · Da fidelidade jurídica à abertura comercial

**Base de trabalho** — S12, commit `9880234`. Plano de 18/12/2026. Somente a S13 foi iniciada. Os prazos, tamanhos de piloto e critérios de avanço abaixo são propostas de planejamento. O registro dos resultados fica em [PROGRESSO.md](PROGRESSO.md).

## Sequência e responsabilidades

A estimativa supõe uma frente de engenharia e disponibilidade de revisores jurídicos. Contar a partir da alocação das pessoas. Reservar de 13 a 17 semanas se as etapas seguirem em série, sem incluir retrabalho ou espera por autorização. A medição básica de custos começa na S13. S14 pode iniciar o diagnóstico enquanto a revisão jurídica estiver em andamento. As mudanças de produto só avançam após decisão sobre os achados que afetam o fluxo.

| Etapa | Janela proposta | Responsável pela entrega | Evidência para decisão |
|---|---|---|---|
| S13 · Fidelidade | 2–3 semanas | Engenharia e revisão jurídica | Matriz por caso, divergências resolvidas, regressão |
| S14 · Experiência | 1–2 semanas | Produto e acessibilidade | Percursos observados, falhas por tarefa e dispositivo |
| S15 · Rotina de estudos | 2–3 semanas | Produto e engenharia | Piloto de sessão diária, retomada e desistência |
| S16 · Operação | 2 semanas | Engenharia e responsável pelo orçamento | Medição por operação, restauração e alertas testados |
| S17 · Beta | 5 semanas | Produto, suporte e revisão jurídica | Coortes de uso, erros e custos, com pelo menos 30 dias observados |
| S18 · Abertura controlada | 1–2 semanas | Responsável comercial e operação | Homologação financeira e decisão de ampliar ou pausar |

A cada entrega, atualizar o progresso, vincular a evidência ao commit e revisar o diff antes da PR. Usar dados sintéticos no CI. Alterações visuais exigem os roteiros Playwright em 1440, 768 e 360 px. Novos gastos, divulgação, convites, alteração de preços, cobranças, migrações e deploy dependem de decisão específica. Preservar as ADRs 0002, 0004, 0005 e 0006, a leitura pública e a revisão editorial humana.

## S13 · Verificar se a IA ensina o que a fonte sustenta

1. **S13.1 — Congelar a amostra.** Separar 200 processos por classe e número, com um vínculo principal por processo. Reservar controles de súmulas à parte. Registrar fonte, seção, dispositivo, categoria, hash, motivo de seleção e operação. Rejeitar duplicatas ou fonte sem rastreabilidade. Incluir exceções, datas divergentes, EC posterior, modulação, relatoria para acórdão e casos de informação insuficiente.
2. **S13.2 — Medir o comportamento entregue.** Executar os prompts do produto com o modelo configurado e apenas conteúdo público. Isolar provas de controle, contas, caches e telemetria comercial. Guardar resposta, prompt, versão, uso de tokens, latência e desfecho técnico por caso. Não repetir resposta rejeitada para melhorar o índice. Ver [protocolo e resultados](s13/RELATORIO.md).
3. **S13.3 — Julgar o conteúdo.** Dois revisores avaliam separadamente cada resposta e registram o trecho problemático, a prova oficial e a correção mínima. Primeiro examinam a fonte e registram o esperado sem ver a resposta. Depois examinam a resposta sem ver a nota do outro. Um terceiro resolve divergências materiais. Separar erro da fonte, montagem do contexto, geração, validação e apresentação. Em treinos, conferir cada alternativa, gabarito e comentário. Em discursivas, conferir critério, fundamento, peso, nota e consistência. Conferir no inteiro teor e nos atos posteriores qualquer conclusão sobre modulação, superação ou distinção.
4. **S13.4 — Corrigir e reavaliar.** Transformar achados comprovados em testes antes de mexer nos prompts ou nas regras. Reexecutar as evidências preservadas sem custo para mudanças de validação. Mudanças no modelo ou no prompt exigem nova medição autorizada. Para testar generalização, usar novos processos que não orientaram os ajustes. Não promover saídas de auditoria ao cache público.

**Critério proposto.** Registrar o desfecho das 200 tentativas. Concluir a revisão dos casos entregáveis, sem erro crítico ou grave pendente. Analisar à parte o conteúdo rejeitado para medir bloqueios indevidos. Exigir nova rodada para qualquer modalidade sem evidência suficiente. Informar quantos casos ficaram inconclusivos e por quê. Uma média global não libera um recurso com falha material.

## S14 · Examinar o percurso real do estudante

- Observar de 6 a 8 pessoas, incluindo iniciantes e candidatos em revisão avançada, em computador e celular. Em sessão consentida, pedir tarefas sem demonstrar os botões. Evitar coletar anotações pessoais.
- Medir tempo, conclusão sem ajuda, erros e recuperação em cinco percursos. Localizar artigo e precedente, conferir fonte, anotar e retomar, responder e revisar erro, entender cota e limite da IA. Testar também teclado, foco, zoom de 200%, leitor de tela e toque físico.
- Registrar a primeira barreira de cada participante, ordenar por impacto e frequência e testar novamente as mudanças com pessoas que não viram o protótipo. Preservar leitura por Título e as três travas da linha do tempo.

**Saída proposta.** Matriz por tarefa e ambiente, sem perda de trabalho ou barreira que impeça conclusão. Alvo de 80% de conclusão autônoma em cada tarefa, com numerador e denominador. Falha de compreensão de uma ressalva jurídica volta à S13.

## S15 · Integrar estudo e revisão

- Prototipar na conta uma sessão opcional de 15, 30 ou 45 minutos. Usar flashcards vencidos, erros pendentes, progresso por Título e marcador de leitura. Explicar a escolha e permitir substituir, adiar ou retomar um item.
- Começar com ordenação determinística por vencimento, erro pendente e sequência da trilha. Para conta vazia, oferecer um ponto de partida escolhido pelo candidato. Não disparar IA ao abrir a rotina.
- Registrar uma única conclusão por atividade. Testar troca de dispositivo, perda de rede, fechamento durante etapa, ausência de pendências, plano gratuito e mudança de dia no fuso do estudante. Separar minutos cronometrados de itens concluídos.

**Saída proposta.** Retomada no ponto correto sem duplicar progresso ou cota. Comparar o tempo até a primeira atividade com a linha de base da S14. Manter a leitura livre se a rotina não melhorar a experiência.

## S16 · Medir custo, disponibilidade e atualização

- Medir por operação, modelo e versão os tokens de entrada, geração e raciocínio, falhas, reutilização, estornos e latência p50/p95. Reconciliar estimativa com faturamento por SKU e período. Não registrar perguntas privadas ou respostas de alunos nos logs. Distinguir cota de estudante, custo do provedor e alerta de orçamento.
- Testar em ambiente descartável a concorrência, o último crédito, a indisponibilidade do provedor e o funcionamento da leitura durante falha da IA. Medir carregamento das abas com históricos longos. Ensaiar restauração de snapshot e reversão de revisão com registro de tempos.
- Acompanhar último ciclo de vigilância, idade do candidato mais antigo, links oficiais sem resposta e decisões aprovadas ainda não refletidas no leitor. Simular falha e registrar responsável e procedimento de resposta.

**Saída proposta.** Sem débito duplicado, restauração conferida, limites mensais e alertas exercitados e custo por estudante ativo documentado. Definir limites de latência e margem com base no uso medido. A divergência entre custo calculado e fatura precisa ser explicada antes de escalar.

## S17 · Beta com 20 a 50 estudantes

- Após autorização, convidar em duas ondas. Começar com 10 pessoas e ampliar até 20–50 após uma semana sem incidente crítico. Apresentar limites da IA, privacidade, canal de reporte e saída voluntária. Não cobrar no beta.
- Definir ativação como leitura de dispositivo e conclusão de uma ação de estudo na primeira semana. Medir retorno em D7 e D30 por coorte, considerando apenas participantes que já alcançaram a janela. Registrar conclusão de sessões, erros por 100 respostas entregues, relatos confirmados e custo por ativo. Separar uso espontâneo de tarefa orientada.
- Revisar semanalmente os reportes e entrevistar também quem abandonou. Suspender a função afetada se houver erro jurídico grave, perda de dados ou consumo fora do limite. Manter as funções públicas independentes.

**Saída proposta.** Relatório de adesão e desistência, incidentes resolvidos e custo observado. Definir antes dos convites metas de retenção e margem com o responsável pelo produto. Com base pequena, relatar tendências e contagens, sem extrapolar para o mercado.

## S18 · Homologar e abrir vendas em lotes

- Conferir preços, benefícios e restrições por plano. Em ambiente de teste, percorrer cartão mensal e anual, Pix, pagamento pendente, falha, renovação, cancelamento, reembolso, mudança de plano e eventos repetidos ou fora de ordem. Conferir o acesso na conta e no painel em cada transição.
- Com autorização comercial própria, homologar compras reais controladas, reconciliar pagamentos, acesso e suporte. Registrar evidências sem dados pessoais. Não liberar Pro+ enquanto Tutor e Discursivas não cumprirem os critérios específicos das etapas anteriores.
- Liberar um lote limitado com monitoramento em 24 horas, 72 horas e sete dias. Em cobrança indevida, acesso pago ausente ou erro crítico de IA, suspender novas vendas do recurso, preservar direitos existentes, reconciliar manualmente e documentar o incidente.

**Saída proposta.** Decisão explícita de ampliar, repetir ou interromper, com relatório de reconciliação, retenção, margem, suporte e pendências. A conclusão do beta não ativa cobranças automaticamente.
