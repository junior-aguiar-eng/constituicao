"""Julgados essenciais e situação do precedente, em lista editorial versionada (ADR-0014).

A lista é proposta com base no texto oficial já publicado e só entra no ar com aprovação humana.
Nenhuma situação é deduzida da data do julgado: cada uma cita trecho literal de um acórdão.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from typing import Any

SUPERADO = 'superado'
SUPERADO_EM_PARTE = 'superado_em_parte'
ALCANCE_LIMITADO = 'alcance_limitado'
MODULADO = 'modulado'
MUDA_ENTENDIMENTO = 'muda_entendimento'

# A ordem também define a sequência dos avisos no cartão.
ROTULOS_SITUACAO: dict[str, str] = {
    SUPERADO: 'Superado',
    SUPERADO_EM_PARTE: 'Superado em parte',
    ALCANCE_LIMITADO: 'Alcance limitado',
    MODULADO: 'Efeitos modulados',
    MUDA_ENTENDIMENTO: 'Mudou o entendimento',
}


@lru_cache(maxsize=1)
def carregar_essenciais() -> dict[str, Any]:
    return _ler('essenciais.json')


@lru_cache(maxsize=1)
def carregar_situacoes() -> dict[str, Any]:
    return _ler('situacoes.json')


def _ler(nome: str) -> dict[str, Any]:
    return json.loads((files(__package__) / nome).read_text(encoding='utf-8'))


def motivo_essencial(slug: str, julgado_id: str) -> str | None:
    """Motivo de o julgado ser essencial no dispositivo, ou `None`."""
    for item in carregar_essenciais()['dispositivos'].get(slug, []):
        if item['julgado'] == julgado_id:
            return item['motivo']
    return None


@lru_cache(maxsize=1)
def _situacoes_por_julgado() -> dict[str, list[dict[str, Any]]]:
    ordem = list(ROTULOS_SITUACAO)
    por_julgado: dict[str, list[dict[str, Any]]] = {}
    for item in sorted(
        carregar_situacoes()['situacoes'], key=lambda item: ordem.index(item['tipo'])
    ):
        por_julgado.setdefault(item['julgado'], []).append(item)
    return por_julgado


def situacoes_do_julgado(julgado_id: str, slug: str | None = None) -> list[dict[str, Any]]:
    """Situações registradas. Sem `slug`, só entram as que valem em qualquer dispositivo."""
    return [
        item
        for item in _situacoes_por_julgado().get(julgado_id, [])
        if 'dispositivos' not in item or slug in item['dispositivos']
    ]
