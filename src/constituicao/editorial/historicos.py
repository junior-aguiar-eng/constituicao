"""Julgados históricos e fios temáticos, em lista editorial versionada (ADR-0017).

O critério é próprio do site: inaugurar ou virar entendimento, produzir mudança institucional ampla
ou criar técnica de decisão. Ser histórico não significa que o precedente continue valendo.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import _ler

CAMINHO = '/julgados-historicos'


@lru_cache(maxsize=1)
def carregar_historicos() -> dict[str, Any]:
    return _ler('historicos.json')


@lru_cache(maxsize=1)
def _por_julgado() -> dict[str, dict[str, Any]]:
    return {c['julgado']: c for c in carregar_historicos()['casos'] if 'julgado' in c}


def marca_historica(julgado_id: str) -> dict[str, str] | None:
    """Motivo e endereço do julgado na linha do tempo da Corte, ou `None`."""
    caso = _por_julgado().get(julgado_id)
    if caso is None:
        return None
    return {'motivo': caso['motivo'], 'href': f'{CAMINHO}#{caso["id"]}'}
