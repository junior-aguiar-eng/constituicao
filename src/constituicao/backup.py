"""Backup online seguro (SQLite WAL) e restauração validada por checksum e schema (E5.3)."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION
from .db import SchemaIncompativelError, caminho_banco_padrao, validar_versao_schema


@dataclasses.dataclass(slots=True)
class ReciboBackup:
    """Metadados auditáveis de um backup gerado ou restaurado."""

    arquivo: str
    sha256: str
    bytes: int
    schema_version: int

    def como_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def calcular_sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with Path(caminho).open('rb') as fp:
        for bloco in iter(lambda: fp.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


def validar_integridade_sqlite(caminho: Path) -> int:
    """Valida `PRAGMA integrity_check` e `PRAGMA user_version` do arquivo SQLite."""
    alvo = Path(caminho)
    if not alvo.is_file():
        raise FileNotFoundError(f'Banco SQLite não encontrado: {alvo}')
    db = sqlite3.connect(alvo, timeout=15)
    try:
        versao = validar_versao_schema(db)
        integridade = str(db.execute('PRAGMA integrity_check').fetchone()[0])
        if integridade.lower() != 'ok':
            raise sqlite3.DatabaseError(f'Falha de integridade SQLite: {integridade}')
        return versao
    finally:
        db.close()


def criar_backup(origem: Path, destino: Path) -> ReciboBackup:
    """Cria cópia consistente via API nativa `sqlite3.Connection.backup()` + `.sha256`."""
    src = Path(origem)
    dst = Path(destino)
    if not src.is_file():
        raise FileNotFoundError(f'Banco de origem não encontrado: {src}')
    dst.parent.mkdir(parents=True, exist_ok=True)

    tmp_dst = dst.with_suffix(dst.suffix + '.tmp')
    if tmp_dst.exists():
        tmp_dst.unlink()

    con_src = sqlite3.connect(src, timeout=15)
    con_dst = sqlite3.connect(tmp_dst, timeout=15)
    try:
        versao = validar_versao_schema(con_src)
        con_src.backup(con_dst)
    finally:
        con_dst.close()
        con_src.close()

    validar_integridade_sqlite(tmp_dst)
    tmp_dst.replace(dst)

    digest = calcular_sha256(dst)
    dst.with_suffix(dst.suffix + '.sha256').write_text(
        f'{digest}  {dst.name}\n',
        encoding='utf-8',
        newline='\n',
    )
    return ReciboBackup(
        arquivo=str(dst),
        sha256=digest,
        bytes=dst.stat().st_size,
        schema_version=versao,
    )


def restaurar_backup(arquivo_backup: Path, destino: Path) -> ReciboBackup:
    """Valida checksum (quando presente), integridade e schema antes de restaurar atomicamente."""
    src = Path(arquivo_backup)
    dst = Path(destino)
    if not src.is_file():
        raise FileNotFoundError(f'Arquivo de backup não encontrado: {src}')

    digest = calcular_sha256(src)
    arq_hash = src.with_suffix(src.suffix + '.sha256')
    if arq_hash.is_file():
        esperado = arq_hash.read_text(encoding='utf-8').strip().split()[0]
        if esperado != digest:
            raise ValueError(
                f'Checksum SHA-256 divergente para {src.name}: '
                f'esperado {esperado}, obtido {digest}.'
            )

    versao = validar_integridade_sqlite(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst.with_suffix(dst.suffix + '.restore.tmp')
    shutil.copy2(src, tmp_dst)
    tmp_dst.replace(dst)
    # Remove arquivos WAL/SHM residuais da instância anterior se existirem
    for suf in ('-wal', '-shm'):
        residuo = Path(f'{dst}{suf}')
        if residuo.exists():
            residuo.unlink()

    return ReciboBackup(
        arquivo=str(dst),
        sha256=digest,
        bytes=dst.stat().st_size,
        schema_version=versao,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.backup',
        description='Backup consistente e restauração auditável do banco SQLite.',
    )
    sub = parser.add_subparsers(dest='comando', required=True)

    p_criar = sub.add_parser('criar', help='Cria backup online consistente + arquivo .sha256.')
    p_criar.add_argument('destino', help='Caminho do arquivo .sqlite3 de backup.')
    p_criar.add_argument('--db', default=None, help='Banco de origem (padrão: CONSTITUICAO_DB).')
    p_criar.add_argument('--json', action='store_true')

    p_rest = sub.add_parser('restaurar', help='Valida e restaura um arquivo de backup.')
    p_rest.add_argument('backup', help='Caminho do arquivo de backup .sqlite3.')
    p_rest.add_argument('--db', default=None, help='Banco de destino (padrão: CONSTITUICAO_DB).')
    p_rest.add_argument('--json', action='store_true')

    args = parser.parse_args(argv)
    alvo_db = Path(args.db) if args.db else caminho_banco_padrao()

    try:
        if args.comando == 'criar':
            recibo = criar_backup(alvo_db, Path(args.destino))
        else:
            recibo = restaurar_backup(Path(args.backup), alvo_db)
    except (FileNotFoundError, ValueError, SchemaIncompativelError, sqlite3.Error) as exc:
        print(f'Erro no backup/restauração: {exc}', file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(recibo.como_dict(), ensure_ascii=False, indent=2))
    else:
        print(
            f'OK (schema v{recibo.schema_version}/{SCHEMA_VERSION}): '
            f'{recibo.arquivo} ({recibo.bytes} bytes, sha256={recibo.sha256[:12]}…)'
        )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
