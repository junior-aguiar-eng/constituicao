# S13.4 · Reavaliação das respostas do Hydrogen

**18/12/2026 · 200 casos pareados · 0 chamadas ao modelo · US$ 0 de custo novo de inferência**

O total de respostas aceitas pelos controles técnicos passou de **149 para 168** (74,5% → 84,0%, ganho líquido de 9,5 pontos percentuais). Em 33 casos o bloqueio anterior foi removido. Em 14 casos uma resposta anteriormente aceita passou a ser bloqueada. Esse resultado mede o comportamento da aplicação sobre respostas fixas. A precisão jurídica do Hydrogen permanece sem nota global.

[Comparação por caso](comparacao.csv) · [Resultados originais](resultados.csv) · [Relatório inicial](RELATORIO.md) · [Rubrica independente](RUBRICA.md)

## Resultado pareado

| Operação | Casos | Aceitas antes | Aceitas depois | Liberadas | Novos bloqueios |
|---|---:|---:|---:|---:|---:|
| Explicação | 116 | 77 | 101 | 32 | 8 |
| Flashcards | 36 | 35 | 32 | 0 | 3 |
| Tutor | 16 | 16 | 16 | 0 | 0 |
| Treino | 16 | 9 | 9 | 1 | 1 |
| Panorama | 8 | 5 | 5 | 0 | 0 |
| Geração de discursiva | 4 | 3 | 3 | 0 | 0 |
| Correção de discursiva | 4 | 4 | 2 | 0 | 2 |
| **Total** | **200** | **149** | **168** | **33** | **14** |

135 continuaram aceitas. As 16 rejeições de esquema permaneceram, assim como as duas baterias com alternativas desequilibradas (047 e 066). O limite de extensão dos campos, o mínimo do verso do cartão e a razão máxima de 1,45 entre alternativas não foram flexibilizados. Ajustes de instruções para concisão só podem ser medidos com novas gerações.

## O que mudou no tratamento das respostas

- **Força do precedente.** O validador distingue negativas coordenadas, atribuição de eficácia à resolução do CNJ, hipóteses refutadas e erros descritos na seção de pegadinhas. Uma afirmação independente ou endossada no gabarito continua sujeita à checagem. Foram liberadas 32 explicações antes bloqueadas e a bateria 117. O resultado ainda exige revisão de conteúdo, inclusive dos distratores.
- **Novos bloqueios.** 002, 017 e 018 rebaixavam a força do precedente. 003, 024, 065, 146, 154, 177 e 199 atribuíam vinculação sem respaldo suficiente no ato analisado. 046 extrapolava o regime previdenciário e 061 ampliava o sujeito de uma tese. 011 e 015 apresentavam possível penalização repetida pela mesma omissão de referência. O corretor recusa a saída suspeita em vez de inventar uma nota. 013 e 014 mantiveram as notas 2,5 e 0.
- **Preservação do texto.** O aplicativo não corta mais itens de tese, ressalvas ou listas depois da validação. Em ensaio separado, o segundo fundamento real do caso 002 foi mantido com os 271 caracteres, contra 260 na versão anterior. O teste usou um invólucro sintético para isolar a apresentação. Na comparação principal, o texto integral original de 002 foi barrado pela classificação como persuasivo. O campo de cortes vazio em uma saída barrada não prova que ela tenha sido exibida.
- **Tutor.** O indicador de detalhe ausente foi separado da inexistência do precedente. Nos oito pedidos sobre informações ausentes, o novo indicador ficou ativo nos oito. A filtragem de citações usa os caminhos fornecidos pelo contexto. A aceitação do Tutor continua sendo uma verificação estrutural.

## Contexto preparado para a próxima geração

A classificação da IA combina classe, natureza do ato, tema, estágio e citação do vínculo. A categoria editorial capturada permanece disponível separadamente. Para completar uma fase ausente a partir de outro vínculo, exige-se o mesmo ID, número de tema e data, sem divergência da fase entre as citações consideradas. As referências de mérito verificadas diretamente estão listadas abaixo.

A varredura local dos 9.584 vínculos (7.048 IDs) encontrou 18 IDs com indicadores divergentes na captura. A projeção para estudo resolveu essas divergências e distinguiu outro ID, a [ADI 3.599](https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?classe=ADI&numero=3599). O STF não conheceu do argumento do art. 169 e decidiu a parcela conhecida. Por isso, não se força a mesma conclusão sobre todos os fundamentos. Essa conferência é de consistência técnica, sem revisão humana dos 7.048 julgados.

O Tutor e o gerador de discursivas priorizam precedentes após a qualificação. Selecionam sínteses inteiras até 16 mil caracteres no conjunto, sem cortar o fim das condições. Um registro que não caiba é omitido, preservando os seguintes que caibam. A presença integral da síntese principal nos textos de entrada passou de 4/16 para 16/16 no Tutor e de 1/4 para 4/4 na geração de discursivas. A medição compara o prompt original arquivado com a montagem local corrigida. Nenhum novo texto foi enviado ao provedor.

A versão de validação 3 altera os hashes de cache das explicações, dos treinos e dos panoramas. Uma futura implantação pode ocasionar novas gerações sob demanda. A reavaliação local não lê nem grava o cache de produção, não altera cotas e não reescreve o SQLite ou a timeline editorial. Os complementos são notas de leitura derivadas de fontes oficiais e devem ser revistos se o STF atualizar os julgamentos.

## Referências para conferência editorial

| Recorte | Evidência e uso |
|---|---|
| 002 e 017 | [Tema 6](https://portal.stf.jus.br/jurisprudenciarepercussao/verandamentoprocesso.asp?classeprocesso=re&incidente=2565078&numeroprocesso=566471&numerotema=6) e [Tema 849](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=4378197&numeroProcesso=738481&numeroTema=849). Preservar condições cumulativas e distinguir o interesse local da organização de distritos. |
| 003 e 018 | [RE 1.393.330 AgR](https://jurisprudencia.stf.jus.br/pages/search/sjur537806/false) e [aplicação da modulação da ADI 5.322](https://portal.stf.jus.br/processos/downloadPeca.asp?ext=.pdf&id=15382172085). Separar o recurso que aplica a tese do paradigma e conferir efeitos temporais. |
| 004 e 005 | [Tema 987](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?incidente=5160549&numeroTema=987) e [embargos no RE 574.706](https://portal.stf.jus.br/processos/listarProcessos.asp?classe=RE&numeroProcesso=574706). O campo de tema não deve incorporar parte do número de outro processo. Distinguir a tese dos embargos. |
| 022 e 024 | [Embargos no Tema 503](https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?idDocumento=754370065) e [Tema 1.162](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=6203569&numeroProcesso=1333276&numeroTema=1162). Conferir separadamente coisa julgada, boa-fé e efeitos da negativa de RG. A identificação do paradigma do caso 024 requer conciliação editorial. |
| 046 e 061 | [Tema 965](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=5166891&numeroProcesso=1039644&numeroTema=965) e [Tema 15 e SV 6](https://portal.stf.jus.br/jurisprudencia/sumariosumulas.asp?base=26&sumula=1202). Exigir delimitação do regime e da categoria profissional. |
| 076, 093 e 179 | [Tema 761](https://portal.stf.jus.br/jurisprudenciarepercussao/verandamentoprocesso.asp?classeprocesso=re&incidente=4192182&numeroprocesso=670422&numerotema=761), [Tema 1.196](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=6260460&numeroProcesso=1347526&numeroTema=1196) e [Tema 793](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?incidente=4678356&numeroProcesso=855178&numeroTema=793). A nota de mérito posterior do Tema 1.196 não transforma a citação de 2022 em decisão de mérito nem prova que o modelo conhecia a decisão posterior. |

## Reprodução sem chamadas pagas

A referência foi reproduzida a partir do commit `129798d` e o CSV original foi conferido byte a byte antes da mudança. O comando abaixo usa os mesmos JSONs do Hydrogen, com os hashes da entrada, da resposta e do contexto bruto do manifesto. Verifica também os metadados das chamadas. O arquivo de destino deve ser novo. O valor de US$ 2,6269905 que o script identifica como custo original pertence exclusivamente à rodada anterior.

```powershell
uv run --offline --locked python -X utf8 scripts/auditar_s13.py --comparar --captura data/bruto/constituicao-stf.json --evidencias $pastaDeEvidencias --csv $arquivoNovo
```

As 40 súmulas de controle são verificadas à parte e não entram nas 200 comparações. As respostas originais ficam fora do Git. A coluna de aceitação avalia uma resposta histórica sob as regras de hoje. A amostra foi usada na elaboração das correções e não é uma amostra independente. Ainda cabe revisão jurídica dos 47 casos que mudaram de estado, dos resumos que exigem atualização e das respostas aceitas, conforme a [rubrica da S13](RUBRICA.md).
