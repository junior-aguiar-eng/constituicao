# ADR-0016 — Cronograma calculado, assunto sem artigo como meta e registro por sessão

**Data:** 26/12/2026
**Status:** Proposto

## Contexto

A trilha por edital ([ADR-0013](0013-trilhas-por-edital.md)) listava os assuntos, mas não dizia o que fazer nesta
semana. O cronômetro somava minutos do dia sem saber o que tinha sido estudado. O painel mostrava contadores soltos.

## Decisão

1. **O cronograma é calculado, não gravado.** Ele sai da trilha, das datas de conclusão e do dia de hoje. A trilha
   guarda só as escolhas do aluno: dias da semana, semanas finais de revisão e teoria concluída.
2. **Meta** é cada dispositivo do edital, uma vez, e cada assunto sem artigo. Isto altera a ADR-0013: a teoria continua
   sem artigo associado, mas passa a contar no progresso e pode ser marcada como feita.
3. **Semana de segunda a domingo.** A meta da semana é fixada com o que faltava na segunda-feira, ou no dia em que a
   trilha nasceu, e não muda enquanto a pessoa estuda.
4. **Atraso** é dividido por todos os dias que restam até a prova. **Adiantamento** fecha a semana e alivia as próximas.
5. Sem data de prova, vale a meta diária de dispositivos. A lista de semanas vai até 60.
6. **Sessão de estudo** fica em `usuarios/{uid}/sessoes_estudo`, com dia, duração, tipo de estudo e meta. A gravação é
   idempotente pelo id criado no navegador, e a exclusão devolve o tempo ao total do dia. Entra na exportação e na
   exclusão da conta. O SQLite não muda.
7. O bloco de 25 ou 50 minutos é gravado sozinho ao terminar, até a duração dele, mesmo que a página tenha sido fechada.
   Sem conexão, a sessão espera em fila no navegador.

## Compatibilidade

Trilha antiga vale com sete dias por semana e sem revisão final. Tempo registrado antes desta decisão continua nos
totais e aparece como "Sem detalhe".

## Alternativas descartadas

- **Gravar a agenda de cada dia:** qualquer atraso ou edição da trilha exigiria reescrever o plano.
- **Acumular o atraso no dia seguinte:** produz dias impossíveis de cumprir.
- **Estimar duração por assunto:** não há dado real que sustente a estimativa.

## Consequências

Todas as metas têm o mesmo peso, embora um artigo longo tome mais tempo que um inciso. O tempo por item do edital,
agora registrado, permite rever isso com dados.
