"""Constituições do Brasil prontas para a página: duração de cada carta nas duas contagens."""

from __future__ import annotations

from datetime import date
from itertools import pairwise
from typing import Any

from ..editorial.constituicoes import carregar_constituicoes
from .base import _formatar_data_br

PROMULGACAO_VIGENTE = date(1988, 10, 5)


def _anos_completos(desde: date, ate: date) -> int:
    return ate.year - desde.year - ((ate.month, ate.day) < (desde.month, desde.day))


def listar_constituicoes(*, hoje: date | None = None) -> dict[str, Any]:
    """A faixa traz a duração até a carta seguinte, com 1969 como emenda (7) ou carta (8).

    Entre uma carta e outra, os anos são arredondados; a vigente conta só anos completos.
    """
    lista = carregar_constituicoes()
    cartas = [date.fromisoformat(c['data']) for c in lista['cartas']]
    emenda = date.fromisoformat(lista['emenda_1969']['data'])
    duracoes: dict[int, dict[int, int]] = {}
    for conta, marcos in ((7, cartas), (8, [*cartas, emenda])):
        for inicio, fim in pairwise([*marcos, PROMULGACAO_VIGENTE]):
            duracoes.setdefault(inicio.year, {})[conta] = round((fim - inicio).days / 365.25)
    vigente = _anos_completos(PROMULGACAO_VIGENTE, hoje or date.today())
    duracoes[PROMULGACAO_VIGENTE.year] = {7: vigente, 8: vigente}
    return {
        **lista,
        'faixa': [{'ano': ano, 'duracoes': d} for ano, d in sorted(duracoes.items())],
        'conferido_em': _formatar_data_br(lista['conferido_em']),
    }
