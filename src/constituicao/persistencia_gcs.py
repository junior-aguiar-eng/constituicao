"""Sincronização atômica de snapshots SQLite com Google Cloud Storage (GCS).

Permite operar `/revisao` online no Cloud Run (`--max-instances 1`) sem perder decisões
editoriais entre reinicializações de container, usando apenas a biblioteca padrão Python
+ Metadata Server do Cloud Run (sem dependências extras).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .backup import criar_backup, restaurar_backup
from .db import caminho_banco_padrao

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

_LOCK_LOCAL_GCS = threading.Lock()


@contextmanager
def _trava_envio_gcs(diretorio: Path) -> Iterator[None]:
    """Serializa uploads ao GCS entre threads e workers Gunicorn na mesma instância."""
    with _LOCK_LOCAL_GCS:
        if fcntl is None:
            yield
            return
        diretorio.mkdir(parents=True, exist_ok=True)
        lock_path = diretorio / '.gcs-sync.lock'
        with lock_path.open('a+b') as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


METADATA_TOKEN_URL = (
    'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token'
)
GCS_API_BASE = 'https://storage.googleapis.com'

ProvedorToken = Callable[[], str]
BaixadorURL = Callable[[str, dict[str, str], float], bytes | None]
EnviadorURL = Callable[[str, bytes, dict[str, str], float], None]


class PersistenciaGCSError(RuntimeError):
    """Erro na sincronização do banco SQLite com o Google Cloud Storage."""


def obter_token_metadata_gcp(timeout: float = 5.0) -> str:
    """Obtém access token OAuth2 do Metadata Server do Cloud Run / GCE."""
    token_env = (os.environ.get('CONSTITUICAO_GCS_ACCESS_TOKEN') or '').strip()
    if token_env:
        return token_env
    req = urllib.request.Request(
        METADATA_TOKEN_URL,
        headers={'Metadata-Flavor': 'Google'},
        method='GET',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dados = json.loads(resp.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise PersistenciaGCSError(
            f'Não foi possível obter token OAuth2 do Metadata Server GCP: {exc}'
        ) from exc
    token = str(dados.get('access_token') or '').strip()
    if not token:
        raise PersistenciaGCSError('Resposta do Metadata Server sem access_token.')
    return token


def _baixar_http(url: str, headers: dict[str, str], timeout: float) -> bytes | None:
    req = urllib.request.Request(url, headers=headers, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise PersistenciaGCSError(f'Falha HTTP {exc.code} ao baixar snapshot do GCS.') from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PersistenciaGCSError(f'Falha de rede ao baixar snapshot do GCS: {exc}') from exc


def _enviar_http(url: str, dados: bytes, headers: dict[str, str], timeout: float) -> None:
    req = urllib.request.Request(url, data=dados, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, 'status', 200) >= 400:
                raise PersistenciaGCSError(f'Falha HTTP {resp.status} ao enviar snapshot ao GCS.')
    except urllib.error.HTTPError as exc:
        raise PersistenciaGCSError(f'Falha HTTP {exc.code} ao enviar snapshot ao GCS.') from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PersistenciaGCSError(f'Falha de rede ao enviar snapshot ao GCS: {exc}') from exc


def _url_download_gcs(bucket: str, objeto: str) -> str:
    obj_enc = urllib.parse.quote(objeto, safe='')
    return (
        f'{GCS_API_BASE}/storage/v1/b/{urllib.parse.quote(bucket, safe="")}/o/{obj_enc}?alt=media'
    )


def _url_upload_gcs(bucket: str, objeto: str) -> str:
    obj_enc = urllib.parse.quote(objeto, safe='')
    return (
        f'{GCS_API_BASE}/upload/storage/v1/b/{urllib.parse.quote(bucket, safe="")}/o'
        f'?uploadType=media&name={obj_enc}'
    )


def baixar_snapshot_gcs(
    *,
    bucket: str,
    objeto: str = 'producao/cf-stf.sqlite3',
    destino: Path | None = None,
    timeout: float = 30.0,
    obter_token: ProvedorToken = obter_token_metadata_gcp,
    baixar: BaixadorURL = _baixar_http,
) -> bool:
    """Baixa snapshot + `.sha256` do GCS e restaura atomicamente em `destino`.

    Retorna `True` se restaurou um snapshot existente no GCS, `False` se o objeto ainda não
    existia (caso de primeiro boot, mantendo o banco inicial da imagem).
    """
    alvo = Path(destino or caminho_banco_padrao())
    token = obter_token()
    headers = {'Authorization': f'Bearer {token}'}

    conteudo_db = baixar(_url_download_gcs(bucket, objeto), headers, timeout)
    if conteudo_db is None:
        return False

    conteudo_sha = baixar(_url_download_gcs(bucket, f'{objeto}.sha256'), headers, timeout)

    alvo.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cf-gcs-dl-', dir=alvo.parent) as tmp_dir:
        tmp_db = Path(tmp_dir) / 'cf-stf.sqlite3'
        tmp_sha = tmp_db.with_suffix('.sqlite3.sha256')
        tmp_db.write_bytes(conteudo_db)
        if conteudo_sha is not None:
            tmp_sha.write_bytes(conteudo_sha)
        restaurar_backup(tmp_db, alvo)
    return True


def enviar_snapshot_gcs(
    *,
    bucket: str,
    objeto: str = 'producao/cf-stf.sqlite3',
    origem: Path | None = None,
    timeout: float = 30.0,
    obter_token: ProvedorToken = obter_token_metadata_gcp,
    enviar: EnviadorURL = _enviar_http,
) -> str:
    """Gera backup consistente via `sqlite3.backup()` e envia `.sqlite3` + `.sha256` ao GCS."""
    src = Path(origem or caminho_banco_padrao())
    token = obter_token()
    with (
        _trava_envio_gcs(src.parent),
        tempfile.TemporaryDirectory(prefix='cf-gcs-ul-', dir=src.parent) as tmp_dir,
    ):
        tmp_backup = Path(tmp_dir) / 'cf-stf.sqlite3'
        tmp_sha = tmp_backup.with_suffix('.sqlite3.sha256')
        recibo = criar_backup(src, tmp_backup)
        enviar(
            _url_upload_gcs(bucket, objeto),
            tmp_backup.read_bytes(),
            {
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/vnd.sqlite3',
            },
            timeout,
        )
        enviar(
            _url_upload_gcs(bucket, f'{objeto}.sha256'),
            tmp_sha.read_bytes(),
            {
                'Authorization': f'Bearer {token}',
                'Content-Type': 'text/plain; charset=utf-8',
            },
            timeout,
        )
        return recibo.sha256


def sincronizar_se_configurado(origem: Path | None = None) -> str | None:
    """Envia snapshot ao GCS somente quando `CONSTITUICAO_GCS_BUCKET` estiver definido."""
    bucket = (os.environ.get('CONSTITUICAO_GCS_BUCKET') or '').strip()
    if not bucket:
        return None
    objeto = (os.environ.get('CONSTITUICAO_GCS_OBJECT') or 'producao/cf-stf.sqlite3').strip()
    return enviar_snapshot_gcs(bucket=bucket, objeto=objeto, origem=origem)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.persistencia_gcs',
        description='Sincroniza snapshots verificados do SQLite com o Google Cloud Storage.',
    )
    parser.add_argument('acao', choices=('baixar', 'enviar'))
    parser.add_argument('--bucket', default=os.environ.get('CONSTITUICAO_GCS_BUCKET', ''))
    parser.add_argument(
        '--objeto',
        default=os.environ.get('CONSTITUICAO_GCS_OBJECT', 'producao/cf-stf.sqlite3'),
    )
    parser.add_argument('--db', default=None)
    args = parser.parse_args(argv)

    bucket = (args.bucket or '').strip()
    if not bucket:
        print('CONSTITUICAO_GCS_BUCKET não configurado; nada a sincronizar.')
        return 0

    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    try:
        if args.acao == 'baixar':
            restaurou = baixar_snapshot_gcs(bucket=bucket, objeto=args.objeto, destino=caminho)
            print(
                'Snapshot restaurado do GCS.'
                if restaurou
                else 'Snapshot ainda ausente no GCS; mantendo banco local.'
            )
        else:
            sha = enviar_snapshot_gcs(bucket=bucket, objeto=args.objeto, origem=caminho)
            print(f'Snapshot enviado ao GCS (sha256={sha[:12]}…).')
    except (PersistenciaGCSError, FileNotFoundError, ValueError) as exc:
        print(f'Erro na persistência GCS: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
