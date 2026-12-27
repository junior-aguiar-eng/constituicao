"""Revista pública, independente da aprovação de jurisprudência na mesa."""

import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BRASILIA = ZoneInfo('America/Sao_Paulo')
PDF_STF = 'https://www.stf.jus.br/arquivo/cms/informativoSTF/anexo/Informativo_PDF/Informativo_stf_'


def diretorio(banco: Path) -> Path:
    return Path(os.environ.get('CONSTITUICAO_HOJE_DIR') or banco.parent / 'hoje')


def hoje_brasilia():
    return datetime.now(BRASILIA).date()


def carregar(pasta: Path, nome: str) -> dict:
    try:
        dados = json.loads((pasta / f'{nome}.json').read_text(encoding='utf-8'))
        if isinstance(dados, dict) and isinstance(dados.get('itens'), list):
            return dados
    except (ValueError, OSError):
        pass
    return {'itens': []}
