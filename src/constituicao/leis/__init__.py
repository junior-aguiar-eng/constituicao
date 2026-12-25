"""Lista fechada de leis que regulamentam diretamente a Constituição (ADR-0012).

Cada lei é um arquivo JSON deste pacote, com texto oficial por artigo, fonte e data de
conferência. O vínculo entre artigo de lei e dispositivo da CF é escolha editorial.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib.resources import files
from typing import Any

IDS_LEIS = (
    'lei-9868',
    'lei-9882',
    'lei-11417',
    'lei-12562',
    'lei-12016',
    'lei-13300',
    'lei-9507',
    'lei-4717',
)

_CAPUT = re.compile(r'art-\d+(?:-[a-z])?(?=-(?:inc|al|par)-|$)')


@lru_cache(maxsize=1)
def carregar_leis() -> dict[str, dict[str, Any]]:
    """Lê as leis do pacote uma única vez, na ordem de exibição."""
    pasta = files(__package__)
    return {
        id_lei: json.loads((pasta / f'{id_lei}.json').read_text(encoding='utf-8'))
        for id_lei in IDS_LEIS
    }


def obter_lei(id_lei: str) -> dict[str, Any] | None:
    return carregar_leis().get(id_lei)


def _caput_de(slug: str) -> str | None:
    achado = _CAPUT.match(slug)
    return achado.group() if achado else None


def leis_do_dispositivo(slug: str) -> list[dict[str, Any]]:
    """Leis ligadas ao dispositivo. No caput entram também as ligadas às partes do artigo."""
    resultado = []
    for lei in carregar_leis().values():
        vinculos = [
            v
            for v in lei['vinculos']
            if v['dispositivo'] == slug or _caput_de(v['dispositivo']) == slug
        ]
        if not vinculos:
            continue
        ligados = {numero for v in vinculos for numero in v['artigos']}
        resultado.append(
            {
                'id': lei['id'],
                'titulo': lei['titulo'],
                'nome': lei['nome'],
                'ligada_a': [v['rotulo'] for v in vinculos],
                'artigos': [a['numero'] for a in lei['artigos'] if a['numero'] in ligados],
                'total_artigos': len(lei['artigos']),
            }
        )
    return resultado
