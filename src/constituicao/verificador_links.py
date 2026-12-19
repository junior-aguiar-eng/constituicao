"""Verificador periódico de links oficiais do STF (E5.2 — prevenção de link rot).

Testa periodicamente com rate-limit respeitoso os endereços em `fontes_julgado`
e grava o estado em `verificacao_links` sem jamais remover a referência histórica.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .db import caminho_banco_padrao, conectar

VerificadorHTTP = Callable[[str, float], tuple[str, int | None, str | None]]


@dataclasses.dataclass(slots=True)
class RelatorioVerificacaoLinks:
    """Resumo da rotina de verificação de links oficiais."""

    verificados: int
    ok: int
    quebrados: int
    erros_transporte: int

    def como_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def verificar_url_http(url: str, timeout: float = 10.0) -> tuple[str, int | None, str | None]:
    """Executa HEAD (com fallback para GET em 405/403) e classifica `ok`/`quebrado`/`erro`."""
    headers = {
        'User-Agent': 'constituicao-e-o-supremo/0.2 (verificador-links-dados-publicos)',
        'Accept': 'text/html,application/pdf,*/*;q=0.8',
    }
    for metodo in ('HEAD', 'GET'):
        try:
            req = urllib.request.Request(url, headers=headers, method=metodo)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, 'status', 200))
                if 200 <= status < 400:
                    return 'ok', status, None
                if status in {404, 410}:
                    return 'quebrado', status, f'HTTP {status}'
                return 'erro', status, f'HTTP {status}'
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            if metodo == 'HEAD' and status in {403, 405, 501}:
                continue
            if status in {404, 410}:
                return 'quebrado', status, f'HTTP {status}'
            return 'erro', status, f'HTTP {status}'
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return 'erro', None, str(exc)
        except ValueError as exc:
            # URL malformada (ex.: espaço ou esquema ausente) é falha desta fonte, não do lote.
            return 'erro', None, f'URL inválida: {exc}'
    return 'erro', None, 'Falha inesperada na verificação HTTP.'


def verificar_links_oficiais(
    caminho_banco: Path | None = None,
    *,
    limite: int = 50,
    intervalo_segundos: float = 0.5,
    timeout: float = 10.0,
    somente_pendentes: bool = False,
    verificador: VerificadorHTTP = verificar_url_http,
    dormir: Callable[[float], None] = time.sleep,
) -> RelatorioVerificacaoLinks:
    """Verifica um lote de fontes oficiais e persiste o diagnóstico em `verificacao_links`."""
    if limite < 1 or limite > 2000:
        raise ValueError("Parâmetro 'limite' deve estar entre 1 e 2000.")
    if intervalo_segundos < 0:
        raise ValueError("Parâmetro 'intervalo_segundos' não pode ser negativo.")

    with conectar(caminho_banco, somente_leitura=True) as db:
        if somente_pendentes:
            rows = db.execute(
                """
                SELECT f.id, f.url
                FROM fontes_julgado f
                LEFT JOIN verificacao_links vl ON vl.fonte_id = f.id
                WHERE vl.fonte_id IS NULL
                ORDER BY f.id
                LIMIT ?
                """,
                (limite,),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT f.id, f.url
                FROM fontes_julgado f
                LEFT JOIN verificacao_links vl ON vl.fonte_id = f.id
                ORDER BY COALESCE(vl.verificado_em, ''), f.id
                LIMIT ?
                """,
                (limite,),
            ).fetchall()

    resultados: list[tuple[int, str, int | None, str, str | None]] = []
    cont_ok = 0
    cont_quebrados = 0
    cont_erros = 0

    for idx, r in enumerate(rows):
        if idx > 0 and intervalo_segundos > 0:
            dormir(intervalo_segundos)
        estado, status_http, erro = verificador(str(r['url']), timeout)
        agora = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
        resultados.append((int(r['id']), estado, status_http, agora, erro))
        if estado == 'ok':
            cont_ok += 1
        elif estado == 'quebrado':
            cont_quebrados += 1
        else:
            cont_erros += 1

    if resultados:
        with conectar(caminho_banco, escrita=True) as db:
            db.executemany(
                """
                INSERT INTO verificacao_links (fonte_id, estado, status_http, verificado_em, erro)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(fonte_id) DO UPDATE SET
                    estado = excluded.estado,
                    status_http = excluded.status_http,
                    verificado_em = excluded.verificado_em,
                    erro = excluded.erro
                """,
                resultados,
            )

    return RelatorioVerificacaoLinks(
        verificados=len(resultados),
        ok=cont_ok,
        quebrados=cont_quebrados,
        erros_transporte=cont_erros,
    )


def _construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.verificador_links',
        description='Verifica periodicamente links oficiais do STF com rate-limit respeitoso.',
    )
    parser.add_argument('--db', dest='caminho_db', default=None, help='Caminho do banco SQLite.')
    parser.add_argument('--limite', type=int, default=50, help='Quantidade de links por execução.')
    parser.add_argument(
        '--intervalo',
        type=float,
        default=0.5,
        help='Pausa em segundos entre requisições (padrão: 0.5s).',
    )
    parser.add_argument('--timeout', type=float, default=10.0, help='Timeout HTTP em segundos.')
    parser.add_argument(
        '--somente-pendentes',
        action='store_true',
        help='Verifica apenas links ainda sem registro em verificacao_links.',
    )
    parser.add_argument('--json', action='store_true', help='Emite relatório em JSON.')
    return parser


def main(
    argv: list[str] | None = None,
    *,
    verificador: VerificadorHTTP = verificar_url_http,
) -> int:
    parser = _construir_parser()
    args = parser.parse_args(argv)
    try:
        rel = verificar_links_oficiais(
            Path(args.caminho_db) if args.caminho_db else caminho_banco_padrao(),
            limite=args.limite,
            intervalo_segundos=args.intervalo,
            timeout=args.timeout,
            somente_pendentes=args.somente_pendentes,
            verificador=verificador,
        )
    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        print(f'Erro na verificação de links: {exc}', file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(rel.como_dict(), ensure_ascii=False, indent=2))
    else:
        print(
            f'Links verificados: {rel.verificados} · ok={rel.ok} · '
            f'quebrados={rel.quebrados} · erros={rel.erros_transporte}'
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
