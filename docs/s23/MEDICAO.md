# S23.1 — Medição dos editais

**Data:** 25/12/2026. Cinco editais recentes foram separados em 500 assuntos e classificados à mão
([gabarito.txt](gabarito.txt)). Os textos estão em `tests/editais/`.

| Edital | Assuntos | Com artigo na CF | Lei ou tratado | Só teoria |
|---|---:|---:|---:|---:|
| ENAM 2026.2 (FGV) | 131 | 90 | 0 | 41 |
| TJSC 2026 (FGV) | 90 | 66 | 4 | 20 |
| TJGO 2025 (FGV) | 108 | 77 | 2 | 29 |
| TRF2, XIX concurso | 112 | 92 | 1 | 19 |
| TJRS 2026 | 59 | 48 | 0 | 11 |
| **Total** | **500** | **373 (75%)** | **7** | **120** |

O que sobra é quase todo doutrina. Por isso a entrega usa só o dicionário, sem IA.

## Acerto

- **Primeira versão do dicionário, nos cinco editais:** de 91,6% (ENAM) a 100% (TJRS).
- **Versão atual, nos mesmos cinco:** 499 de 500. O erro conhecido é "Administração pública e o controle de
  constitucionalidade" (TJGO), ligado a artigos quando o gabarito o trata como teoria.
- **Editais que o dicionário não conhecia, lidos depois:** TJPA, cerca de 92% de 120 assuntos; DPE/RN (Cebraspe),
  cerca de 88% de 234, com 5 ligações erradas e 24 assuntos com artigo deixados sem ligação. Os erros do TJPA e os
  casos claros da DPE/RN foram corrigidos em seguida.
- TRF6 e TJCE repetem, quase por inteiro, o texto do TRF2 e do TJSC, e não valem como teste independente.

**Limites.** Gabarito e dicionário têm a mesma autoria, e o dicionário foi ajustado com os cinco editais. O número que
antecipa o comportamento em edital novo é o do segundo grupo, avaliado por leitura e não por gabarito.

## Meta

- Editais medidos: pelo menos 95% em cada um e no máximo 1% de ligação forçada. O teste
  `tests/test_trilhas_s23.py` impede piora.
- Edital novo de magistratura ou da FGV: pelo menos 95% na primeira leitura. **Ainda não alcançada** no TJPA.
- Edital novo de outras bancas: no máximo 2% de ligação errada. Deixar sem artigo é preferível a ligar errado,
  porque o aluno completa na conferência.

Para repetir: `uv run --locked python docs/s23/medir.py BANCO tests/editais`.
