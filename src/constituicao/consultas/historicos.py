"""Linha do tempo dos julgados históricos, conferida com os julgados presentes na base."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from ..db import conectar
from ..editorial import ROTULOS_SITUACAO, situacoes_do_julgado
from ..editorial.historicos import CAMINHO, carregar_historicos
from .base import _formatar_data_br, _normalizar_busca

MESES = (
    *('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho'),
    *('julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'),
)


def _dia_e_mes(data_iso: str) -> str:
    _, mes, dia = map(int, data_iso.split('-'))
    return f'{"1º" if dia == 1 else dia} de {MESES[mes - 1]}'


def _normalizar(texto: str) -> str:
    """Sem ponto: quem digita "ADI 4277" encontra a ADI 4.277."""
    return _normalizar_busca(texto).replace('.', '')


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
    """Casos em salas e anos. O filtro só marca `visivel`: a página usa a lista inteira."""
    lista = carregar_historicos()
    fio = fio if fio in lista['fios'] else ''
    materia = materia if materia in lista['materias'] else ''
    termo = _normalizar(q)
    with conectar(caminho_banco, somente_leitura=True) as db:
        na_base = _dispositivos_na_base(db)

    salas = [
        {**sala, 'numero': n, 'anos': [], 'casos': 0, 'visivel': False}
        for n, sala in enumerate(lista['salas'], 1)
    ]
    total = 0
    for caso in lista['casos']:
        dispositivos = na_base.get(caso.get('julgado', ''), {})
        # Se o vínculo escolhido sair da base, vale o primeiro que restar.
        slug = caso.get('dispositivo', '')
        slug = slug if slug in dispositivos else next(iter(dispositivos), None)
        fios_rotulos = [(f, lista['fios'][f]['rotulo']) for f in caso['fios']]
        corpus = _normalizar(
            ' '.join(
                [caso[c] for c in ('caso', 'tema', 'decisao', 'motivo', 'relatoria')]
                + [rotulo for _, rotulo in fios_rotulos]
            )
        )
        visivel = (
            (not fio or fio in caso['fios'])
            and (not materia or materia == caso['materia'])
            and (not termo or termo in corpus)
        )
        total += visivel
        item = {
            **caso,
            'ano': caso['data'][:4],
            'dia_e_mes': _dia_e_mes(caso['data']),
            'materia_rotulo': lista['materias'][caso['materia']],
            'fios_rotulos': fios_rotulos,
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
        sala = next(s for s in salas if s['de'] <= int(item['ano']) <= s['ate'])
        # Os casos alternam de lado no eixo ao longo da sala inteira.
        item['lado'] = 'direita' if sala['casos'] % 2 else 'esquerda'
        sala['casos'] += 1
        if caso['id'] == sala['destaque']:
            sala['destaque'] = item
        if not sala['anos'] or sala['anos'][-1]['ano'] != item['ano']:
            sala['anos'].append({'ano': item['ano'], 'casos': [], 'visivel': False})
        sala['anos'][-1]['casos'].append(item)
        sala['anos'][-1]['visivel'] |= visivel
        sala['visivel'] |= visivel

    return {
        'salas': salas,
        'total': total,
        'total_geral': len(lista['casos']),
        'fio': fio,
        'materia': materia,
        'fios': {
            chave: {**f, 'total': sum(chave in c['fios'] for c in lista['casos'])}
            for chave, f in lista['fios'].items()
        },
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
