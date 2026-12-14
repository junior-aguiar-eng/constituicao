"""CLI da Camada 1 da Vigilância (`python -m constituicao.vigilancia`).

Códigos de saída:
    0 — todas as fontes selecionadas concluíram com sucesso
    2 — execução parcial (pelo menos uma fonte/página falhou, preservando dados válidos)
    1 — falha total ou parâmetros inválidos
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from .diff_oficial import executar_diff_oficial
from .fila import ResultadoFonte
from .radar_processos import executar_radar_processos
from .sentinela_stf import TransporteSTF, executar_sentinela_stf, transporte_http_stf


def calcular_codigo_saida(resultados: list[ResultadoFonte]) -> int:
    """Mapeia os estados das fontes executadas para código de saída `0`, `2` ou `1`."""
    if not resultados:
        return 1
    estados = {r.estado for r in resultados}
    if estados == {'ok'}:
        return 0
    if estados == {'erro'}:
        return 1
    return 2


def executar_ciclo_vigilancia(
    *,
    fonte: str = 'todas',
    caminho_banco: Path | None = None,
    captura_json: Path | None = None,
    desde: str | None = None,
    max_paginas: int = 5,
    tamanho_pagina: int = 25,
    transporte: TransporteSTF = transporte_http_stf,
) -> tuple[int, list[ResultadoFonte]]:
    """Executa uma ou todas as fontes determinísticas da Camada 1."""
    resultados: list[ResultadoFonte] = []
    docs_sentinela: list[dict[str, Any]] | None = None

    if fonte in {'sentinela', 'todas'}:
        res_sent, docs = executar_sentinela_stf(
            caminho_banco=caminho_banco,
            transporte=transporte,
            desde=desde,
            max_paginas=max_paginas,
            tamanho_pagina=tamanho_pagina,
        )
        resultados.append(res_sent)
        if res_sent.estado in {'ok', 'parcial'}:
            docs_sentinela = docs

    if fonte in {'radar', 'todas'}:
        res_radar = executar_radar_processos(
            caminho_banco=caminho_banco,
            documentos_recentes=docs_sentinela if fonte == 'todas' else None,
            transporte=transporte,
            desde=desde,
        )
        resultados.append(res_radar)

    if fonte == 'diff' or (fonte == 'todas' and captura_json is not None):
        if captura_json is None:
            raise ValueError("A fonte 'diff' exige o parâmetro --captura-json.")
        res_diff = executar_diff_oficial(captura_json, caminho_banco=caminho_banco)
        resultados.append(res_diff)

    return calcular_codigo_saida(resultados), resultados


def _construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.vigilancia',
        description='Sentinela determinística do STF (Camada 1) -> fila vigilancia_candidatos.',
    )
    parser.add_argument(
        '--fonte',
        choices=('sentinela', 'diff', 'radar', 'todas'),
        default='todas',
        help='Fonte a executar (padrão: todas).',
    )
    parser.add_argument(
        '--db',
        dest='caminho_db',
        default=None,
        help='Caminho do banco SQLite (padrão: instance/cf-stf.sqlite3).',
    )
    parser.add_argument(
        '--captura-json',
        dest='captura_json',
        default=None,
        help='Caminho de captura oficial JSON para a fonte diff.',
    )
    parser.add_argument(
        '--desde',
        default=None,
        help='Sobrescreve o cursor inicial de publicação (YYYY-MM-DD).',
    )
    parser.add_argument(
        '--max-paginas',
        type=int,
        default=5,
        help='Máximo de páginas consultadas na API STF por execução (padrão: 5).',
    )
    parser.add_argument(
        '--tamanho-pagina',
        type=int,
        default=25,
        help='Quantidade de registros por página na API do STF (padrão: 25).',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Emite o resumo da execução em JSON.',
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    transporte: TransporteSTF = transporte_http_stf,
) -> int:
    parser = _construir_parser()
    args = parser.parse_args(argv)
    try:
        codigo, resultados = executar_ciclo_vigilancia(
            fonte=args.fonte,
            caminho_banco=Path(args.caminho_db) if args.caminho_db else None,
            captura_json=Path(args.captura_json) if args.captura_json else None,
            desde=args.desde,
            max_paginas=args.max_paginas,
            tamanho_pagina=args.tamanho_pagina,
            transporte=transporte,
        )
    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        print(f'Erro na vigilância: {exc}', file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    'codigo_saida': codigo,
                    'resultados': [r.como_dict() for r in resultados],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for r in resultados:
            sufixo_erro = f' · erro={r.erro}' if r.erro else ''
            print(
                f'[{r.fonte}] estado={r.estado} · coletados={r.coletados} · '
                f'novos={r.novos} · ignorados={r.ignorados_existentes} · '
                f'cursor={r.cursor_novo or "-"}{sufixo_erro}'
            )
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())
