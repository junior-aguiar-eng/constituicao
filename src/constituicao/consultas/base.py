"""Constantes e auxiliares compartilhados das consultas somente leitura."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from collections import defaultdict
from typing import Any

from ..forca_precedente import (
    MERITO_JULGADO,
    ROTULOS_SITUACAO,
    situacao_repercussao_geral,
)

ORDEM_CATEGORIAS: tuple[str, ...] = (
    'Súmula vinculante',
    'Controle concentrado',
    'Repercussão geral',
    'Súmula',
    'Correlato',
    'Outros',
)

RE_TOKENS_FTS = re.compile(r'[0-9A-Za-zÀ-ÖØ-öø-ÿ]+')
RE_NUM_INTEIRO = re.compile(r'(\d+(?:\.\d+)*)')
RE_SIGLA_SV = re.compile(r'\bSV\s*(?:n\s*[.º°]*\s*)?(?=\d)', re.IGNORECASE)
RE_CONSULTA_SV = re.compile(
    r'^(?:(?:SV|s[úu]mula(?:\s+vinculante)?)\s*)?(?:n\s*[.º°]*\s*)?(\d{1,3})$', re.IGNORECASE
)


def _normalizar_busca(texto: str) -> str:
    sem_acento = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii')
    return sem_acento.lower().strip()


def _formatar_data_br(data_iso: str | None) -> str | None:
    if not data_iso or len(data_iso) != 10:
        return None
    partes = data_iso.split('-')
    if len(partes) != 3:
        return None
    return f'{partes[2]}/{partes[1]}/{partes[0]}'


def _rotulo_situacao_rg(row: sqlite3.Row) -> str | None:
    """Rótulo da fase quando o tema de repercussão geral não tem mérito julgado."""
    situacao = situacao_repercussao_geral(
        categoria=row['cat_curto'],
        titulo=row['titulo'],
        tema=row['tema_rg'],
        citacao=row['citacao'],
        orgao=row['orgao'],
        julgado_id=row['julgado_id'],
    )
    if situacao is None or situacao == MERITO_JULGADO:
        return None
    return ROTULOS_SITUACAO[situacao]


def _montar_query_fts(termo: str) -> str:
    termo = RE_SIGLA_SV.sub('súmula vinculante ', termo)
    termo_norm = re.sub(r'(?<=\d)\.(?=\d{3}\b)', '', termo.replace('º', '').replace('°', ''))
    tokens = RE_TOKENS_FTS.findall(termo_norm)
    if not tokens:
        return ''
    partes: list[str] = []
    for tok in tokens[:8]:
        limpo = tok.replace('"', '')
        if limpo.isdigit() and len(limpo) >= 4:
            # Permite localizar tanto "2649" quanto "2.649" (grafia oficial do STF)
            grupos = f'{int(limpo):,}'.replace(',', ' ').split()
            frase_pontuada = ' '.join(f'"{g}"' for g in grupos)
            partes.append(f'("{limpo}"* OR ({frase_pontuada}))')
        elif limpo.isdigit() or len(limpo) >= 2:
            partes.append(f'"{limpo}"*')
        else:
            partes.append(f'"{limpo}"')
    return ' AND '.join(partes)


def _row_secao(row: sqlite3.Row) -> dict[str, Any]:
    return {
        'id': row['id'],
        'item_id': row['item_id'],
        'ordem': row['ordem'],
        'rotulo': row['rotulo'],
        'rotulo_curto': row['rotulo_curto'],
        'faixa': row['faixa'],
        'total_dispositivos': row['total_dispositivos'],
        'com_julgados': row['com_julgados'],
        'total_julgados': row['total_julgados'],
        'total_vinculantes': row['total_vinculantes'],
    }


def _row_dispositivo(row: sqlite3.Row) -> dict[str, Any]:
    return {
        'id': row['id'],
        'secao_id': row['secao_id'],
        'pai_id': row['pai_id'],
        'ordem': row['ordem'],
        'tipo_no': row['tipo_no'],
        'slug': row['slug'],
        'rotulo': row['rotulo'],
        'rotulo_completo': row['rotulo_completo'],
        'texto': row['texto'],
        'total_julgados': row['total_julgados'],
        'total_vinculantes': row['total_vinculantes'],
        'ano_min': row['ano_min'],
        'ano_max': row['ano_max'],
    }


def _extrair_numero(texto: str | None) -> int:
    if not texto:
        return 0
    m = RE_NUM_INTEIRO.search(texto)
    if not m:
        return 0
    return int(m.group(1).replace('.', ''))


def _buscar_fontes_por_julgados(
    db: sqlite3.Connection, julgado_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    fontes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if not julgado_ids:
        return fontes
    placeholders = ','.join('?' for _ in julgado_ids)
    for fr in db.execute(
        f"""
        SELECT f.julgado_id, f.texto, f.rotulo, f.tipo_destino, f.url, vl.estado AS status_link
        FROM fontes_julgado f
        LEFT JOIN verificacao_links vl ON vl.fonte_id = f.id
        WHERE f.julgado_id IN ({placeholders})
        ORDER BY f.id
        """,
        julgado_ids,
    ).fetchall():
        fontes[str(fr['julgado_id'])].append(
            {
                'texto': fr['texto'],
                'rotulo': fr['rotulo'],
                'tipo_destino': fr['tipo_destino'],
                'url': fr['url'],
                'status_link': fr['status_link'],
            }
        )
    return fontes
