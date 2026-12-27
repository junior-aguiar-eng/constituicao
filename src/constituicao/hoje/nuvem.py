"""Um objeto privado por edição corrente. Apenas o job escreve, sem acesso ao SQLite."""

import json
import logging
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

from google.api_core.exceptions import GoogleAPIError, NotFound
from google.auth.exceptions import GoogleAuthError
from google.cloud import storage

from . import carregar

OBJETO = 'producao/hoje/edicao-v1.json'
FONTES = ('informativos', 'sessoes')
LOG = logging.getLogger(__name__)


def objeto(bucket):
    return storage.Client().bucket(bucket).blob(OBJETO)


def _validar(dados):
    for fonte in FONTES:
        if not isinstance(dados, dict) or not isinstance(dados.get(fonte), dict):
            raise ValueError('Fonte ausente na edição')
        parte = dados[fonte]
        if not parte.get('data') or not isinstance(parte.get('itens'), list) or not parte['itens']:
            raise ValueError(f'Coleção vazia: {fonte}')
    return dados


def publicar(blob, dia, coletar):
    try:
        blob.reload(timeout=15)
    except NotFound:
        anterior = {}
        geracao = 0
    else:
        geracao = blob.generation
        anterior = _validar(
            json.loads(blob.download_as_bytes(if_generation_match=geracao, timeout=15))
        )
    with TemporaryDirectory() as temp:
        pasta = Path(temp)
        for fonte, parte in anterior.items():
            if fonte in FONTES:
                (pasta / f'{fonte}.json').write_text(json.dumps(parte), encoding='utf8')
        falhas = coletar(pasta, dia)
        nova = _validar({fonte: carregar(pasta, fonte) for fonte in FONTES})
        if nova != anterior:
            blob.upload_from_string(
                json.dumps(nova, ensure_ascii=False).encode('utf8'),
                content_type='application/json',
                if_generation_match=geracao,
                timeout=30,
            )
            LOG.info('Edição salva no Cloud Storage. Geração %s', blob.generation)
        else:
            LOG.info('Conteúdo inalterado. Geração %s', geracao)
        return falhas


class Leitor:
    """Cache curto por worker. Uma falha de rede não apaga a última cópia íntegra."""

    def __init__(self, abrir):
        self.abrir = abrir
        self.trava = Lock()
        self.expira = 0.0
        self.dados = {nome: {'itens': []} for nome in FONTES}

    def ler(self):
        with self.trava:
            if monotonic() >= self.expira:
                try:
                    bruto = self.abrir().download_as_bytes(timeout=4, retry=None)
                    self.dados = _validar(json.loads(bruto))
                except (GoogleAPIError, GoogleAuthError, OSError, ValueError) as erro:
                    LOG.warning('Revista indisponível no GCS (%s)', type(erro).__name__)
                self.expira = monotonic() + 120
            return deepcopy(self.dados)
