"""Numeração oficial e endereço completo dos dispositivos da CF/88 (ADR-0008).

A captura do STF traz erros materiais de numeração e entrega incisos e alíneas soltos sob o
artigo. Este módulo corrige os erros conferidos nas emendas e monta o endereço completo pela
ordem do texto. O `slug` não muda, pois identifica notas, grifos e cadernos já salvos.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .db import caminho_banco_padrao, conectar

# item da captura -> (marcador errado, marcador oficial, fonte da conferência)
CORRECOES_MARCADOR: dict[str, tuple[str, str, str]] = {
    'item-8030': ('I', 'I-A', 'CF, art. 92, EC 45/2004'),
    'item-1070': ('§ 1º', '§ 1º-A', 'CF, art. 100, EC 30/2000, revogado pela EC 62/2009'),
    'item-74135': ('§ 2º', '§ 18', 'CF, art. 100, EC 94/2016'),
    'item-1143': ('Parágrafo único.', '§ 1º —', 'CF, art. 105, EC 125/2022'),
    'item-8433': ('V', 'V-A', 'CF, art. 109, EC 45/2004'),
    'item-68300': ('1', 'I', 'CF, art. 144, § 10, EC 82/2014'),
    'item-90298': ('§ 1º', '§ 2º', 'CF, art. 146, EC 132/2023'),
    'item-90433': ('§ 2º', '§ 3º', 'CF, art. 146, EC 132/2023'),
    'item-80757': ('§ 1º', '§ 1º-A', 'CF, art. 149, EC 103/2019'),
    'item-91146': ('a)', 'b)', 'CF, art. 156-A, § 6º, I, EC 132/2023'),
    'item-1557': ('Parágrafo único.', '§ 1º —', 'CF, art. 158, EC 132/2023'),
    'item-1572': ('Parágrafo único.', '§ 1º —', 'CF, art. 160, EC 113/2021'),
    'item-87012': ('III', 'I', 'CF, art. 167-A, § 5º, EC 109/2021'),
    'item-87018': ('§ II', '§ 6º', 'CF, art. 167-A, EC 109/2021'),
    'item-87037': ('Art. E', 'Art. 167-E', 'CF, EC 109/2021'),
    'item-1396': ('Parágrafo único.', '§ 1º —', 'CF, art. 146, EC 132/2023'),
    'item-2257': ('Parágrafo único.', '§ 1º —', 'ADCT, art. 38, EC 127/2022'),
    'item-2452': ('Parágrafo único.', '§ 1º —', 'ADCT, art. 89, EC 60/2009'),
    'item-74143': ('Parágrafo único.', '§ 1º —', 'ADCT, art. 102, EC 99/2017'),
    'item-74108': ('Parágrafo único.', '§ 1º —', 'ADCT, art. 105, EC 99/2017'),
    'item-86805': ('§ I —', 'Parágrafo único.', 'ADCT, art. 115, EC 113/2021'),
}

_RE_ORDINAL_DUPLO = re.compile(r'^(§\s*\d+)[º°]{2,}')
_RE_ARTIGO = re.compile(r'^Art\.\s*(\d+[º°]?(?:-[A-Z]+)?)(?![\w-])')
_RE_PARAGRAFO = re.compile(r'^(?:\d+\)\s*)?§\s*(\d+[º°]?(?:-[A-Z]+)?)(?![\w-])')
_RE_PARAGRAFO_UNICO = re.compile(r'^Parágrafo\s+único', re.IGNORECASE)
_RE_INCISO = re.compile(r'^([IVXLCDM]+(?:-[A-Z]+)?)(?![\w-])', re.IGNORECASE)
_RE_ALINEA = re.compile(r'^([a-z](?:-[A-Z])?)(?![\w-])')
_RE_ITEM = re.compile(r'^(\d+)\b')

_NIVEL = {'paragrafo': 1, 'inciso': 2, 'alinea': 3, 'item_num': 4}
_VALOR_ROMANO = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}


def corrigir_texto(item_id: str, texto: str) -> str:
    """Troca só o marcador inicial. Se a fonte já estiver certa, o texto não muda."""
    correcao = CORRECOES_MARCADOR.get(item_id)
    if correcao:
        errado, certo, _ = correcao
        ja_corrigido = re.match(rf'{re.escape(certo)}(?![\w-])', texto)
        if not ja_corrigido and re.match(rf'{re.escape(errado)}(?![\w-])', texto):
            texto = certo + texto[len(errado) :]
    return _RE_ORDINAL_DUPLO.sub(r'\1º', texto)


def tipo_e_rotulo(tipo_no: str, texto: str, rotulo_atual: str) -> tuple[str, str]:
    """Extrai o rótulo curto com o sufixo (`II-A`, `§ 5º-A`) que a leitura original perdia."""
    m = _RE_PARAGRAFO.match(texto)
    if m:
        return 'paragrafo', f'§ {m[1].replace("°", "º")}'
    if _RE_PARAGRAFO_UNICO.match(texto):
        return 'paragrafo', 'Parágrafo único'
    m = _RE_ARTIGO.match(texto)
    if m:
        return 'artigo', f'Art. {m[1].replace("°", "º")}'
    if tipo_no in {'inciso', 'item_num'} and (m := _RE_INCISO.match(texto)):
        return 'inciso', f'Inciso {m[1].upper()}'
    if tipo_no == 'alinea' and (m := _RE_ALINEA.match(texto)):
        return 'alinea', f'Alínea {m[1]}'
    if tipo_no == 'item_num' and (m := _RE_ITEM.match(texto)):
        return 'item_num', f'Item {m[1]}'
    return tipo_no, rotulo_atual


def calcular_enderecos(dispositivos: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """Calcula texto, tipo, rótulo e endereço completo na ordem do texto constitucional.

    No texto legal, um inciso pertence ao último parágrafo aberto e uma alínea ao último inciso.
    """
    saida: dict[str, dict[str, str]] = {}
    artigo = ''
    pilha: dict[int, str] = {}
    ultimo_caput = 0
    for d in dispositivos:
        texto = corrigir_texto(d['id'], d['texto'])
        tipo, rotulo = tipo_e_rotulo(d['tipo_no'], texto, d['rotulo'])
        completo = d['rotulo_completo']
        if tipo == 'artigo':
            artigo = rotulo
            pilha = {}
            ultimo_caput = 0
            completo = rotulo
        elif tipo in _NIVEL and artigo and d['tipo_pai'] == 'artigo':
            nivel = _NIVEL[tipo]
            if tipo == 'inciso':
                numero, sufixo = _posicao(tipo, rotulo)
                # A captura traz alguns incisos do caput depois dos parágrafos (arts. 22 e 167).
                if 1 in pilha and 2 not in pilha and numero > 1 and numero == ultimo_caput + 1:
                    pilha = {}
                if 1 not in pilha and not sufixo:
                    ultimo_caput = numero
            pilha = {n: r for n, r in pilha.items() if n < nivel}
            pilha[nivel] = rotulo
            completo = ' · '.join([artigo, *(pilha[n] for n in sorted(pilha))])
        elif tipo not in _NIVEL:
            artigo, pilha = ('', {}) if d['tipo_pai'] != 'artigo' else (artigo, pilha)
        if d['secao_id'] == 'adct' and (tipo == 'artigo' or tipo in _NIVEL):
            completo = f'ADCT · {completo.removeprefix("ADCT · ")}'
        saida[d['id']] = {
            'texto': texto,
            'tipo_no': tipo,
            'rotulo': rotulo,
            'rotulo_completo': completo,
        }
    return saida


def localizar_por_endereco(db: sqlite3.Connection, endereco: str) -> str | None:
    """Encontra o slug permanente de um endereço completo, como `art-102-inc-i-al-a`."""
    alvo = endereco.strip().lower()
    achados = [
        str(d['slug'])
        for d in db.execute(
            """
            SELECT slug, rotulo_completo FROM dispositivos
            WHERE tipo_no IN ('artigo', 'paragrafo', 'inciso', 'alinea', 'item_num')
            ORDER BY ordem
            """
        )
        if endereco_url(d['rotulo_completo']) == alvo
    ]
    return achados[0] if achados else None


def _ler_dispositivos(db: sqlite3.Connection) -> list[sqlite3.Row]:
    return db.execute(
        """
        SELECT d.id, d.secao_id, d.tipo_no, d.rotulo, d.rotulo_completo, d.texto,
               p.tipo_no AS tipo_pai
        FROM dispositivos d
        LEFT JOIN dispositivos p ON p.id = d.pai_id
        ORDER BY d.ordem
        """
    ).fetchall()


def corrigir_numeracao(db: sqlite3.Connection) -> int:
    """Grava rótulos e marcadores corrigidos e reindexa a busca. Retorna os itens alterados."""
    linhas = _ler_dispositivos(db)
    enderecos = calcular_enderecos(linhas)
    mudancas = [
        {'id': d['id'], **enderecos[d['id']]}
        for d in linhas
        if any(d[campo] != valor for campo, valor in enderecos[d['id']].items())
    ]
    if not mudancas:
        return 0
    db.executemany(
        """
        UPDATE dispositivos
        SET texto = :texto, tipo_no = :tipo_no, rotulo = :rotulo,
            rotulo_completo = :rotulo_completo
        WHERE id = :id
        """,
        mudancas,
    )
    db.execute('DELETE FROM fts_dispositivos')
    db.execute(
        """
        INSERT INTO fts_dispositivos (dispositivo_id, secao_id, rotulo_completo, texto)
        SELECT id, secao_id, rotulo_completo, texto FROM dispositivos ORDER BY ordem
        """
    )
    return len(mudancas)


def _romano(texto: str) -> int:
    total = 0
    valores = [_VALOR_ROMANO[c] for c in texto]
    for atual, proximo in zip(valores, [*valores[1:], 0], strict=True):
        total += -atual if proximo > atual else atual
    return total


def _posicao(tipo: str, rotulo: str) -> tuple[int, str]:
    numero, _, sufixo = rotulo.split()[-1].partition('-')
    if tipo == 'inciso':
        return _romano(numero), sufixo
    if tipo == 'alinea':
        return ord(numero) - 96, sufixo
    if rotulo == 'Parágrafo único':
        return 1, ''
    return int(re.sub(r'\D', '', numero)), sufixo


def verificar_sequencia(db: sqlite3.Connection) -> list[tuple[str, str]]:
    """Lista `(item, endereço)` em que a numeração salta, repete ou começa fora do primeiro."""
    quebras: list[tuple[str, str]] = []
    ultimo: dict[tuple[str, str], tuple[int, str]] = {}
    for d in _ler_dispositivos(db):
        if d['tipo_no'] not in _NIVEL:
            continue
        pai, _, _ = d['rotulo_completo'].rpartition(' · ')
        chave = (pai, d['tipo_no'])
        numero, sufixo = _posicao(d['tipo_no'], d['rotulo'])
        anterior, sufixo_anterior = ultimo.get(chave, (0, ''))
        if (d['tipo_no'], d['rotulo'], anterior) == ('alinea', 'Alínea l', 10):
            anterior = 11  # O art. 102, I, não tem alínea "k".
        segue = (numero == anterior + 1 and not sufixo) or (
            numero == anterior and sufixo > sufixo_anterior
        )
        if not segue:
            quebras.append((d['id'], d['rotulo_completo']))
        # Parágrafo único revogado pode ser seguido de § 1º.
        ultimo[chave] = (0, '') if d['rotulo'] == 'Parágrafo único' else (numero, sufixo)
    return quebras


def endereco_url(rotulo_completo: str) -> str:
    """Converte `Art. 100 · § 18` em `art-100-par-18`, formato aceito em `/cf/<endereço>`."""
    partes: list[str] = []
    for parte in rotulo_completo.lower().replace('º', '').split(' · '):
        if parte == 'parágrafo único':
            partes.append('par-unico')
            continue
        nome, _, valor = parte.partition(' ')
        prefixo = {'art.': 'art', '§': 'par', 'inciso': 'inc', 'alínea': 'al', 'item': 'item'}
        partes.append(f'{prefixo[nome]}-{valor}' if nome in prefixo else nome)
    return '-'.join(partes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.numeracao',
        description='Corrige a numeração da CF/88 em um banco SQLite já gravado.',
    )
    parser.add_argument('--db', default=None)
    parser.add_argument(
        '--verificar', action='store_true', help='Só lista quebras de sequência, sem gravar.'
    )
    args = parser.parse_args(argv)
    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    if not caminho.is_file():
        print(f'Banco SQLite não encontrado: {caminho}', file=sys.stderr)
        return 1
    if args.verificar:
        with conectar(caminho, somente_leitura=True) as db:
            quebras = verificar_sequencia(db)
        for item_id, endereco in quebras:
            print(f'{item_id} | {endereco}')
        print(f'Quebras de sequência: {len(quebras)}.')
        return 0
    with conectar(caminho, escrita=True) as db:
        total = corrigir_numeracao(db)
    print(f'Dispositivos com numeração ou endereço corrigido: {total}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
