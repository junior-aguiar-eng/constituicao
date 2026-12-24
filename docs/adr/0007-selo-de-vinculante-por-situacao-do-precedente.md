# ADR-0007 — Selo de vinculante pela situação do precedente

**Data:** 24/12/2026
**Status:** Proposto (S19)

## Contexto

A ingestão marcava como vinculante todo registro das categorias "Repercussão geral" e "Controle
concentrado". A categoria é editorial. Em 24/12/2026, dos 1.266 vínculos de repercussão geral do site
publicado, 85 tinham mérito pendente, 85 tinham repercussão geral negada e 30 não permitiam confirmar o
mérito. Todos exibiam o selo.

## Decisão

1. `src/constituicao/forca_precedente.py` é a regra única do selo público. A categoria e a citação da
   captura não mudam.
2. Em repercussão geral, só mérito julgado vincula. A fase expressa na citação prevalece. Sem ela,
   o acórdão do recurso paradigma, com tema e julgado pelo Plenário, conta como mérito. Ato com
   sufixo `RG`, `AgR` ou `QO` sem fase expressa fica como "mérito não confirmado".
3. Em controle concentrado, MS, RMS, HC, RHC, MI, AP e ACO não recebem o selo. RE e ARE mantêm o selo e vão
   para conferência humana, pois podem vir de ação direta estadual.
4. O comando `python -m constituicao.forca_precedente` corrige bancos já gravados, sem nova captura.
   A subida do container o executa. Se falhar, registra aviso e mantém o site no ar. `--listar` mostra os
   registros que pedem conferência humana.

## Alternativas descartadas

- **Coluna nova e schema v5:** a restauração do snapshot rejeita versão diferente da esperada. O deploy
  dependeria de migração prévia do banco de produção, sem ganho, pois a situação é derivada da citação.
- **Usar a qualificação da camada de IA:** ela também reclassifica agravos e recursos sem tema para o
  contexto dos prompts, o que é mais amplo do que o selo público precisa.

## Consequências

- Os contadores de vinculantes diminuem.
- "Pendente" reflete a captura. Mérito julgado depois dela exige atualização da fonte ou revisão humana.
- A camada de IA ainda trata como não confirmado o tema sem fase expressa. Alinhar as duas regras
  exige nova validação da S13.
