"""Linha do tempo dos julgados históricos, conferida com os julgados presentes na base."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from ..db import conectar
from ..editorial import ROTULOS_SITUACAO, situacoes_do_julgado
from ..editorial.historicos import CAMINHO, carregar_historicos
from .base import _formatar_data_br, _normalizar_busca


def _dispositivos_na_base(db: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Rótulo de cada dispositivo ligado ao julgado, na ordem da Constituição."""
    ids = [c['julgado'] for c in carregar_historicos()['casos'] if 'julgado' in c]
    saida: dict[str, dict[str, str]] = {}
    for r in db.execute(
        f"""
        SELECT v.julgado_id, d.slug, d.rotulo_completo
        FROM vinculos v
        JOIN dispositivos d ON d.id = v.dispositivo_id
        WHERE v.julgado_id IN ({','.join('?' for _ in ids)})
        ORDER BY d.ordem
        """,
        ids,
    ):
        saida.setdefault(r['julgado_id'], {})[r['slug']] = r['rotulo_completo']
    return saida


def listar_historicos(
    *, q: str = '', fio: str = '', materia: str = '', caminho_banco: Path | None = None
) -> dict[str, Any]:
    """Todos os casos por ano; o filtro só marca `visivel`, e a página refiltra sem recarregar."""
    lista = carregar_historicos()
    fio = fio if fio in lista['fios'] else ''
    materia = materia if materia in lista['materias'] else ''
    termo = _normalizar_busca(q)
    with conectar(caminho_banco, somente_leitura=True) as db:
        na_base = _dispositivos_na_base(db)

    anos: list[dict[str, Any]] = []
    total = 0
    for caso in lista['casos']:
        dispositivos = na_base.get(caso.get('julgado', ''), {})
        # Se o vínculo escolhido sair da base, vale o primeiro que restar.
        slug = caso.get('dispositivo', '')
        slug = slug if slug in dispositivos else next(iter(dispositivos), None)
        corpus = _normalizar_busca(
            f'{caso["caso"]} {caso["tema"]} {caso["decisao"]} {caso["motivo"]} {caso["relatoria"]}'
        )
        visivel = (
            (not fio or fio in caso['fios'])
            and (not materia or materia == caso['materia'])
            and (not termo or termo in corpus)
        )
        total += visivel
        item = {
            **caso,
            'data_br': _formatar_data_br(caso['data']),
            'materia_rotulo': lista['materias'][caso['materia']],
            'fios_rotulos': [(f, lista['fios'][f]['rotulo']) for f in caso['fios']],
            'corpus': corpus,
            'visivel': visivel,
            # Fora da base, o cartão aponta só para o STF.
            'href': f'/cf/{slug}?julgado={caso["julgado"]}' if slug else None,
            'dispositivo_rotulo': dispositivos.get(slug),
            'situacoes': [
                {'tipo': s['tipo'], 'rotulo': ROTULOS_SITUACAO[s['tipo']]}
                for s in situacoes_do_julgado(caso.get('julgado', ''), slug)
            ],
        }
        ano = caso['data'][:4]
        if not anos or anos[-1]['ano'] != ano:
            anos.append({'ano': ano, 'casos': [], 'visivel': False})
        anos[-1]['casos'].append(item)
        anos[-1]['visivel'] |= visivel

    return {
        'anos': anos,
        'total': total,
        'total_geral': len(lista['casos']),
        'fio': fio,
        'materia': materia,
        'fios': lista['fios'],
        'materias': lista['materias'],
        'conferido_em': _formatar_data_br(lista['conferido_em']),
    }


def fios_do_dispositivo(slug: str, *, caminho_banco: Path | None = None) -> list[dict[str, Any]]:
    """Fios que passam por julgados do dispositivo, cada um com a sequência inteira de casos."""
    lista = carregar_historicos()
    with conectar(caminho_banco, somente_leitura=True) as db:
        na_base = _dispositivos_na_base(db)
    daqui = {julgado for julgado, dispositivos in na_base.items() if slug in dispositivos}
    saida = []
    for chave, fio in lista['fios'].items():
        casos = [c for c in lista['casos'] if chave in c['fios']]
        if not any(c.get('julgado') in daqui for c in casos):
            continue
        saida.append(
            {
                'rotulo': fio['rotulo'],
                'resumo': fio['resumo'],
                'href': f'{CAMINHO}?fio={chave}',
                'casos': [
                    {
                        'caso': c['caso'],
                        'tema': c['tema'],
                        'ano': c['data'][:4],
                        'aqui': c.get('julgado') in daqui,
                        'href': f'{CAMINHO}?fio={chave}#{c["id"]}',
                    }
                    for c in casos
                ],
            }
        )
    return saida
