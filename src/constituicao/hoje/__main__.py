"""Atualiza a revista uma vez ou executa ciclos diários em processo local separado."""

import argparse
import logging
import os
import time
from datetime import datetime, timedelta

from ..db import caminho_banco_padrao
from . import BRASILIA, diretorio
from .coleta import atualizar


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument(
        '--nuvem', action='store_true', help='Atualizar o objeto privado da revista no GCS.'
    )
    modo.add_argument(
        '--continuo', action='store_true', help='Também atualizar todo dia às 6h de Brasília.'
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    if args.nuvem:
        from .nuvem import objeto, publicar

        blob = objeto(os.environ['CONSTITUICAO_GCS_BUCKET'])
        return 2 if publicar(blob, datetime.now(BRASILIA).date(), atualizar) else 0
    pasta = diretorio(caminho_banco_padrao())
    while True:
        agora = datetime.now(BRASILIA)
        falhas = atualizar(pasta, agora.date())
        if not args.continuo:
            return 2 if falhas else 0
        proxima = agora.replace(hour=6, minute=0, second=0, microsecond=0)
        if proxima <= agora:
            proxima += timedelta(days=1)
        while (restante := (proxima - datetime.now(BRASILIA)).total_seconds()) > 0:
            time.sleep(min(60, restante))


if __name__ == '__main__':
    raise SystemExit(main())
