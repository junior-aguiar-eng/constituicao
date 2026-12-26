"""Mede a associação do dicionário contra o gabarito manual (S23.1).

Uso: uv run python docs/s23/medir.py BANCO PASTA_DOS_EDITAIS [edital ...]
A pasta tem um .txt por edital, com o bloco de Direito Constitucional.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

from constituicao.editais.associacao import associar_item
from constituicao.editais.texto import ler_conteudo

GABARITO = Path(__file__).with_name('gabarito.txt')


def ler_gabarito() -> dict[str, dict[str, tuple[str, list[str], list[str]]]]:
    dados: dict[str, dict[str, tuple[str, list[str], list[str]]]] = {}
    edital = ''
    for linha in GABARITO.read_text('utf-8').splitlines():
        if not linha.strip() or linha.startswith('#'):
            continue
        if linha.startswith('['):
            edital = linha.strip('[]')
            dados[edital] = {}
            continue
        for parte in linha.split(';'):
            chave, valor = parte.split('=')
            nucleo, _, extra = valor[1:].partition('+')
            dados[edital][chave] = (valor[0], nucleo.split(), extra.split())
    return dados


def chaves(slug: str) -> set[str]:
    """Slug da base nas notações do gabarito, da mais precisa à mais ampla."""
    if slug in {'preambulo', 'adct'}:
        return {slug}
    if slug.startswith('adct-art-'):
        return {'a' + slug.split('-')[2]}
    artigo = re.split(r'-(?:inc|par|al)-', slug)[0].removeprefix('art-')
    artigo = '167-e' if artigo == 'e' else artigo
    if artigo != '5':
        return {artigo}
    inciso = re.search(r'-inc-([a-z]+)', slug)
    paragrafo = re.search(r'-par-(\d+)', slug)
    if inciso:
        return {f'5:{inciso.group(1)}', '5*'}
    return {f'5:p{paragrafo.group(1)}', '5*'} if paragrafo else {'5', '5*'}


def aceito(chave: str, notacoes: list[str]) -> bool:
    numero = re.match(r'(\d+)(?:-[a-g])?$', chave)
    for notacao in notacoes:
        faixa = re.match(r'(\d+)-(\d+)(-[a-g])?$', notacao)
        if notacao == chave:
            return True
        if faixa and numero and int(faixa[1]) <= int(numero[1]) <= int(faixa[2]):
            return True
    return False


def avaliar(gabarito: tuple[str, list[str], list[str]], slugs: tuple[str, ...]) -> str:
    classe, nucleo, extra = gabarito
    obtidas = [chaves(s) for s in slugs]
    if any(not any(aceito(c, nucleo + extra) for c in o) for o in obtidas):
        return 'forçado' if classe != 'D' else 'artigo errado'
    if classe != 'D':
        return 'certo'
    if not slugs:
        return 'não ligado'
    planas = {c for o in obtidas for c in o}
    falta = [n for n in nucleo if not any(aceito(c, [n]) for c in planas)]
    return 'incompleto' if falta else 'certo'


def main() -> None:
    banco, pasta, *escolhidos = sys.argv[1:]
    with sqlite3.connect(banco) as db:
        ordem = dict(db.execute('SELECT slug, ordem FROM dispositivos ORDER BY ordem').fetchall())
    for edital, respostas in ler_gabarito().items():
        if escolhidos and edital not in escolhidos:
            continue
        itens = ler_conteudo((Path(pasta) / f'{edital}.txt').read_text('utf-8'))
        contagem: dict[str, int] = {}
        vistos, slugs_trilha = set(), set()
        for item in itens:
            for i, assunto in enumerate(associar_item(item, ordem)):
                chave = f'{item.numero}.{i}'
                vistos.add(chave)
                slugs_trilha.update(assunto.dispositivos)
                veredito = avaliar(respostas[chave], assunto.dispositivos)
                contagem[veredito] = contagem.get(veredito, 0) + 1
                if veredito != 'certo':
                    temas = ', '.join(t.id for t in assunto.temas) or '-'
                    print(f'  {chave} {veredito}: {assunto.texto[:80]} [{temas}]')
        assert vistos == set(respostas), vistos ^ set(respostas)
        total = sum(contagem.values())
        acerto = contagem.get('certo', 0) / total
        print(f'{edital}: {acerto:.1%} de {total} {contagem}; trilha: {len(slugs_trilha)}')


if __name__ == '__main__':
    main()
