"""Associação determinística entre assuntos do edital e dispositivos da CF/88 (S23).

O dicionário `temas.json` decide sozinho: não há IA nesta etapa. O que ele não reconhece fica
sem artigo, para o estudante decidir. Regras em `docs/adr/0013-trilhas-por-edital.md`.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import re
from collections.abc import Mapping, Sequence
from importlib import resources
from typing import Any

from .texto import ItemEdital, palavras, palavras_com_ligacao, so_generico

SITUACAO_LIGADO = 'ligado'
SITUACAO_LEI = 'lei'
SITUACAO_TEORIA = 'teoria'
SITUACAO_SEM_ARTIGO = 'sem_artigo'

_LEI_CITADA = re.compile(
    r'\b(?:lei(?:\s+complementar)?|decreto(?:-lei)?)\s*(?:n[ºo°.]*\s*)?(\d{1,3}(?:\.\d{3})*|\d+)\s*/\s*\d{4}',
    re.IGNORECASE,
)
_ARTIGO_CITADO = re.compile(
    r'\barts?\.?\s*(\d{1,3})(?:\.?[ºo°])?(-[A-G])?(?:\s*(?:a|ao|até|\u2013|-)\s*(\d{1,3})(?:[ºo°])?)?',
    re.IGNORECASE,
)
_EMENDA_CITADA = re.compile(
    r'\bemenda constitucional n[ºo°.]*\s*\d+(?:\s*/\s*\d{4})?', re.IGNORECASE
)
_PREPOSICAO = re.compile(r'\s*(?:de|d[ao]s?|[aà]s?|aos?|n[ao]s?|em|pel[ao]s?)\s+', re.IGNORECASE)
_FRONTEIRA = re.compile(r'[();:.]')
_CITA_CONSTITUICAO = re.compile(r'\b(?:CF|CRFB|Constitui[çc][ãa]o Federal)\b')


@dataclasses.dataclass(frozen=True, slots=True)
class Tema:
    id: str
    titulo: str
    tipo: str
    dispositivos: tuple[str, ...]
    leis: tuple[str, ...]
    nota: str
    cobre_item: bool
    amplo: bool


@dataclasses.dataclass(frozen=True, slots=True)
class AssuntoAssociado:
    texto: str
    situacao: str
    temas: tuple[Tema, ...]
    dispositivos: tuple[str, ...]
    leis: tuple[str, ...]
    nota: str = ''


@dataclasses.dataclass(frozen=True, slots=True)
class _Dicionario:
    versao: str
    temas: tuple[Tema, ...]
    expressoes: tuple[tuple[str, Tema], ...]
    exatas: Mapping[str, Tema]


def _chave(expressao: str) -> str:
    """Expressão sem espaços, com `|` onde a pontuação separa ideias."""
    return ''.join(
        ('|' if _FRONTEIRA.search(ligacao) else '') + termo
        for termo, ligacao in palavras_com_ligacao(expressao)
    )


@functools.cache
def carregar_dicionario() -> _Dicionario:
    bruto = json.loads(
        resources.files('constituicao.editais').joinpath('temas.json').read_text('utf-8')
    )
    temas: list[Tema] = []
    expressoes: list[tuple[str, Tema]] = []
    exatas: dict[str, Tema] = {}
    for dado in bruto['temas']:
        tema = Tema(
            id=dado['id'],
            titulo=dado['titulo'],
            tipo=dado['tipo'],
            dispositivos=tuple(dado.get('dispositivos', ())),
            leis=tuple(dado.get('leis', ())),
            nota=dado.get('nota', ''),
            cobre_item=bool(dado.get('cobre_item')),
            amplo=bool(dado.get('amplo')),
        )
        temas.append(tema)
        expressoes.extend((_chave(e), tema) for e in dado['expressoes'])
        exatas.update({''.join(palavras(e)): tema for e in dado.get('exatas', ())})
    expressoes.sort(key=lambda par: len(par[0]), reverse=True)
    return _Dicionario(bruto['versao'], tuple(temas), tuple(expressoes), exatas)


def _reconhecer(texto: str) -> list[Tema]:
    """Temas citados no texto. A expressão mais longa vence e impede leituras menores.

    A comparação ignora espaços porque PDFs de edital costumam partir palavras ("le gitimidade"),
    mas exige começo e fim de palavra.
    """
    dicionario = carregar_dicionario()
    corrido = ''
    limites = {0}
    subordinados: set[int] = set()
    for termo, ligacao in palavras_com_ligacao(_EMENDA_CITADA.sub(' ', texto)):
        if _FRONTEIRA.search(ligacao):
            corrido += '|'
            limites.add(len(corrido))
        if corrido and _PREPOSICAO.fullmatch(ligacao):
            subordinados.add(len(corrido))
        corrido += termo
        limites.add(len(corrido))
    ocupado = [False] * len(corrido)
    achados: list[tuple[int, Tema]] = []
    for expressao, tema in dicionario.expressoes:
        inicio = corrido.find(expressao)
        while inicio >= 0:
            fim = inicio + len(expressao)
            if inicio in limites and fim in limites and not any(ocupado[inicio:fim]):
                ocupado[inicio:fim] = [True] * (fim - inicio)
                achados.append((inicio, tema))
            inicio = corrido.find(expressao, inicio + 1)
    # "Autonomia do Poder Judiciário": o tema específico dispensa o capítulo inteiro.
    if any(inicio not in subordinados or not tema.amplo for inicio, tema in achados):
        achados = [(i, tema) for i, tema in achados if not (tema.amplo and i in subordinados)]
    achados.sort(key=lambda par: par[0])

    # "União, Estados, Municípios": nomes curtos só valem quando o assunto é só a lista deles.
    if not achados:
        sem_parenteses = re.sub(r'\([^)]*\)', ' ', texto)
        partes = [
            p
            for p in re.split(r'[,;/]|\be\b', sem_parenteses)
            if palavras(p) and not so_generico(p)
        ]
        exatos = [dicionario.exatas.get(''.join(palavras(p))) for p in partes]
        if partes and all(exatos):
            achados = [(i, tema) for i, tema in enumerate(exatos) if tema]
    unicos: dict[str, Tema] = {}
    for _, tema in achados:
        unicos.setdefault(tema.id, tema)
    return list(unicos.values())


def _artigo_raiz(slug: str) -> str:
    return re.split(r'-(?:inc|par|al)-', slug, maxsplit=1)[0]


def expandir(referencias: Sequence[str], ordem: Mapping[str, int]) -> list[str]:
    """Troca faixas (`art-44..art-58`) pelos artigos existentes e descarta o que não existe."""
    artigos = [s for s in ordem if s.startswith('art-') and s == _artigo_raiz(s)]
    slugs: dict[str, None] = {}
    for referencia in referencias:
        inicio, separador, fim = referencia.partition('..')
        if not separador:
            if inicio in ordem:
                slugs[inicio] = None
        elif inicio in ordem and fim in ordem:
            faixa = [s for s in artigos if ordem[inicio] <= ordem[s] <= ordem[fim]]
            slugs.update(dict.fromkeys(faixa))
    return sorted(slugs, key=lambda s: ordem[s])


def _artigos_citados(texto: str) -> list[str]:
    if not _CITA_CONSTITUICAO.search(texto):
        return []
    referencias = []
    for m in _ARTIGO_CITADO.finditer(texto):
        inicio = f'art-{m.group(1)}{(m.group(2) or "").lower()}'
        referencias.append(f'{inicio}..art-{m.group(3)}' if m.group(3) else inicio)
    return referencias


def associar_assunto(texto: str, ordem: Mapping[str, int]) -> AssuntoAssociado:
    """Classifica um assunto e lista os dispositivos correspondentes que existem na base."""
    from ..leis import IDS_LEIS

    temas = _reconhecer(texto)
    referencias = [r for tema in temas for r in tema.dispositivos] + _artigos_citados(texto)
    leis = {lei: None for tema in temas for lei in tema.leis}
    fora = False
    for m in _LEI_CITADA.finditer(texto):
        lei_id = f'lei-{m.group(1).replace(".", "")}'
        if lei_id in IDS_LEIS:
            leis[lei_id] = None
        else:
            fora = True
    slugs = tuple(expandir(referencias, ordem))
    nota = next((t.nota for t in temas if t.nota), '')
    if slugs:
        situacao, nota = SITUACAO_LIGADO, ''
    elif fora or leis or any(t.tipo == 'lei' for t in temas):
        situacao = SITUACAO_LEI
        if fora:
            nota = 'Lei ou tratado que não está na base.'
    elif temas:
        situacao = SITUACAO_TEORIA
    else:
        situacao = SITUACAO_SEM_ARTIGO
    return AssuntoAssociado(texto, situacao, tuple(temas), slugs, tuple(leis), nota)


def associar_item(item: ItemEdital, ordem: Mapping[str, int]) -> list[AssuntoAssociado]:
    """Associa os assuntos de um item. Item sobre a Constituição do Estado fica fora da base."""
    if item.assuntos:
        abertura = next((t for t in _reconhecer(item.assuntos[0]) if t.cobre_item), None)
        if abertura is not None:
            return [
                AssuntoAssociado(a, SITUACAO_TEORIA, (abertura,), (), (), abertura.nota)
                for a in item.assuntos
            ]
    return [associar_assunto(a, ordem) for a in item.assuntos]


def associar_conteudo(
    itens: Sequence[ItemEdital], ordem: Mapping[str, int]
) -> list[dict[str, Any]]:
    """Resultado serializável para a tela de conferência."""
    resultado = []
    for item in itens:
        assuntos = associar_item(item, ordem)
        resultado.append(
            {
                'numero': item.numero,
                'texto': item.texto,
                'assuntos': [
                    {
                        'texto': a.texto,
                        'situacao': a.situacao,
                        'temas': [t.titulo for t in a.temas],
                        'dispositivos': list(a.dispositivos),
                        'leis': list(a.leis),
                        'nota': a.nota,
                    }
                    for a in assuntos
                ],
            }
        )
    return resultado
