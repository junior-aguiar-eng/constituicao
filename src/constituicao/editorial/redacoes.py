"""Redações anteriores da CF/88 e do ADCT, comparadas com o texto em vigor (ADR-0015).

Os textos vêm da base do Congresso Nacional e do Planalto. Só entram dispositivos cujo número
continuou no mesmo lugar: em artigo renumerado, a comparação juntaria normas diferentes.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any

from . import _ler

_ROTULO = re.compile(
    r'^(?:Art\. ?[\d.]+(?:º|°|o)?(?:-[A-Z]+)?|§ ?\d+(?:º|°|o)?(?:-[A-Z]+)?|Parágrafo único'
    r'|[IVXLCDM]+(?:-[A-Z]+)?(?:\)|(?=\s*[—\u2013-]))|[a-z](?:-[A-Z])?\))[\s.]*(?:[—\u2013-]\s*)?'
)
_NOTA_FINAL = re.compile(
    r'\s*\((?:Reda|Inclu|Renumera|Alterad|Acrescid|Vide|Revogad|Suprimid)[^()]*\)\s*$'
)
_SEM_TEXTO = re.compile(r'\((?:Revogad|Suprimid)[oa]\)[.;]?', re.IGNORECASE)
_PALAVRA = re.compile(r'\w+|[^\w\s]')

# Abaixo disto a emenda trocou a norma inteira, e marcar palavras soltas só atrapalha.
_SEMELHANCA_MINIMA = 0.4


@lru_cache(maxsize=1)
def carregar_redacoes() -> dict[str, Any]:
    return _ler('redacoes.json')


def texto_sem_rotulo(texto: str) -> str:
    """Texto do dispositivo sem o rótulo inicial e sem a nota de emenda. Vazio se revogado."""
    limpo = texto.strip()
    for _ in range(2):  # a base repete o rótulo em alguns incisos: "III) III - receber..."
        limpo = _ROTULO.sub('', limpo, count=1)
    while (menor := _NOTA_FINAL.sub('', limpo)) != limpo:
        limpo = menor
    limpo = limpo.strip()
    return '' if _SEM_TEXTO.fullmatch(limpo) else limpo


def comparar(antes: str, depois: str) -> tuple[list[list[Any]], list[list[Any]], bool]:
    """Divide os dois textos em `[trecho, mudou]`. O último valor diz se houve troca integral."""
    a, b = list(_PALAVRA.finditer(antes)), list(_PALAVRA.finditer(depois))
    comparador = SequenceMatcher(
        None, [m[0].casefold() for m in a], [m[0].casefold() for m in b], autojunk=False
    )
    if comparador.ratio() < _SEMELHANCA_MINIMA:
        return [[antes, False]], [[depois, False]], True

    def montar(texto: str, marcas: list[re.Match[str]], lado: int) -> list[list[Any]]:
        partes: list[list[Any]] = []

        def anexar(trecho: str, mudou: bool) -> None:
            if partes and partes[-1][1] == mudou:
                partes[-1][0] += trecho
            elif trecho:
                partes.append([trecho, mudou])

        fim = 0
        for operacao, *limites in comparador.get_opcodes():
            inicio, final = limites[lado : lado + 2]
            if inicio < final:
                comeco = marcas[inicio].start()
                anexar(texto[fim:comeco], False)  # o espaço não faz parte da mudança
                fim = marcas[final - 1].end()
                anexar(texto[comeco:fim], operacao != 'equal')
        return partes

    return montar(antes, a, 0), montar(depois, b, 2), False


def mudancas_do_dispositivo(slug: str, texto_atual: str) -> dict[str, Any] | None:
    """Mudanças de redação do dispositivo, da mais recente para a mais antiga, ou `None`.

    Cada mudança traz o texto de antes e o de depois. Sem `depois`, a emenda revogou o texto.
    """
    dados = carregar_redacoes()
    registros = dados['dispositivos'].get(slug)
    if not registros:
        return None
    seguintes = [r['texto'] for r in registros[1:]] + [texto_sem_rotulo(texto_atual)]
    mudancas = []
    for registro, seguinte in zip(registros, seguintes, strict=True):
        antes: list[list[Any]] = [[registro['texto'], False]]
        depois: list[list[Any]] | None = None
        integral = False
        if seguinte:
            antes, depois, integral = comparar(registro['texto'], seguinte)
        mudancas.append(
            {
                'emenda': registro['ate'],
                'origem_anterior': registro['origem'],
                'antes': antes,
                'depois': depois,
                'troca_integral': integral,
            }
        )
    return {'mudancas': mudancas[::-1], 'fontes': dados['fontes']}
