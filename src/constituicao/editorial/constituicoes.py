"""Constituições do Brasil, de 1824 a 1988, em lista editorial versionada (ADR-0019).

Os textos anteriores a 1988 entram só como história e comparação. A leitura por dispositivo
continua restrita à Constituição vigente.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import _ler

CAMINHO = '/constituicoes-do-brasil'


@lru_cache(maxsize=1)
def carregar_constituicoes() -> dict[str, Any]:
    return _ler('constituicoes.json')
