"""Consultas de busca global FTS5, índices de SV/RG, atualizações e destaques."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..db import conectar
from .base import (
    RE_CONSULTA_SV,
    RE_TOKENS_FTS,
    _buscar_fontes_por_julgados,
    _extrair_numero,
    _formatar_data_br,
    _montar_query_fts,
    _normalizar_busca,
    _rotulo_situacao_rg,
)
from .timeline import _situacoes_precedente


def buscar_global(
    q: str,
    *,
    limite_dispositivos: int = 8,
    limite_julgados: int = 12,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Executa busca instantânea via SQLite FTS5 em dispositivos e julgados."""
    termo = q.strip()
    if len(termo) < 2:
        return {'query': termo, 'dispositivos': [], 'julgados': []}

    fts_query = _montar_query_fts(termo)
    if not fts_query:
        return {'query': termo, 'dispositivos': [], 'julgados': []}

    with conectar(caminho_banco, somente_leitura=True) as db:
        disp_rows = db.execute(
            """
            SELECT
                d.id,
                d.slug,
                d.secao_id,
                d.rotulo_completo,
                d.texto,
                d.total_julgados,
                d.total_vinculantes,
                s.rotulo_curto AS secao_rotulo_curto
            FROM fts_dispositivos f
            JOIN dispositivos d ON d.id = f.dispositivo_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE fts_dispositivos MATCH ?
              AND d.tipo_no NOT IN ('titulo', 'adct')
            ORDER BY bm25(fts_dispositivos, 0.0, 0.0, 4.0, 1.0), length(d.rotulo_completo), d.ordem
            LIMIT ?
            """,
            (fts_query, max(limite_dispositivos * 3, 24)),
        ).fetchall()

        julg_rows = db.execute(
            """
            SELECT
                v.id AS vinculo_id,
                v.julgado_id,
                v.cat_curto,
                v.vinculante,
                v.sintese,
                j.titulo,
                j.ano,
                j.tema_rg,
                d.id AS dispositivo_id,
                d.slug AS dispositivo_slug,
                d.secao_id,
                d.rotulo_completo AS dispositivo_rotulo,
                s.rotulo_curto AS secao_rotulo_curto
            FROM fts_julgados f
            JOIN vinculos v ON v.id = f.vinculo_id
            JOIN julgados j ON j.id_canonico = v.julgado_id
            JOIN dispositivos d ON d.id = v.dispositivo_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE fts_julgados MATCH ?
            ORDER BY bm25(fts_julgados, 0.0, 0.0, 0.0, 0.0, 6.0, 4.0, 2.0, 1.0, 1.5),
                     v.vinculante DESC,
                     COALESCE(j.ano, 0) DESC
            LIMIT ?
            """,
            (fts_query, limite_julgados),
        ).fetchall()

    tokens_consulta = set(
        RE_TOKENS_FTS.findall(_normalizar_busca(termo.replace('º', '').replace('°', '')))
    )

    def _prioridade_rotulo(row: sqlite3.Row) -> tuple[int, int]:
        rot_norm = _normalizar_busca(row['rotulo_completo'].replace('º', '').replace('°', ''))
        tokens_rot = set(RE_TOKENS_FTS.findall(rot_norm))
        exato = 0 if (tokens_consulta and tokens_consulta.issubset(tokens_rot)) else 1
        return (exato, len(rot_norm))

    disp_rows_ordenados = sorted(disp_rows, key=_prioridade_rotulo)[:limite_dispositivos]

    dispositivos = [
        {
            'id': r['id'],
            'slug': r['slug'],
            'secao_id': r['secao_id'],
            'secao_rotulo': r['secao_rotulo_curto'],
            'rotulo_completo': r['rotulo_completo'],
            'texto': r['texto'],
            'total_julgados': r['total_julgados'],
            'total_vinculantes': r['total_vinculantes'],
        }
        for r in disp_rows_ordenados
    ]

    julgados = [
        {
            'vinculo_id': r['vinculo_id'],
            'julgado_id': r['julgado_id'],
            'titulo': r['titulo'],
            'cat_curto': r['cat_curto'],
            'vinculante': bool(r['vinculante']),
            'ano': r['ano'],
            'tema': r['tema_rg'],
            'sintese': r['sintese'],
            'dispositivo_id': r['dispositivo_id'],
            'dispositivo_slug': r['dispositivo_slug'],
            'dispositivo_rotulo': r['dispositivo_rotulo'],
            'secao_id': r['secao_id'],
            'secao_rotulo': r['secao_rotulo_curto'],
        }
        for r in julg_rows
    ]

    return {
        'query': termo,
        'dispositivos': dispositivos,
        'julgados': julgados,
    }


def numero_sumula_consultado(q: str) -> int | None:
    """Número pedido em buscas como `SV 11`, `Súmula Vinculante nº 11` ou `11`."""
    m = RE_CONSULTA_SV.match(q.strip())
    return int(m[1]) if m else None


def listar_sumulas_vinculantes(
    q: str = '',
    caminho_banco: Path | None = None,
) -> list[dict[str, Any]]:
    """Lista todas as Súmulas Vinculantes com os dispositivos da CF/88 onde incidem."""
    termo_norm = _normalizar_busca(q)
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                j.id_canonico,
                j.titulo,
                j.numero,
                j.data_julgamento,
                j.data_publicacao,
                j.ano,
                v.sintese,
                v.citacao,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                d.ordem AS dispositivo_ordem,
                s.rotulo_curto AS secao_rotulo
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            JOIN dispositivos d ON d.id = v.dispositivo_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE v.cat_curto = 'Súmula vinculante'
               OR j.tipo_ato = 'sumula_vinculante'
            ORDER BY d.ordem, v.ordem
            """
        ).fetchall()

        agrupados: dict[str, dict[str, Any]] = {}
        disps_vistos: dict[str, set[str]] = defaultdict(set)
        for r in rows:
            jid = str(r['id_canonico'])
            if jid not in agrupados:
                num_sv = _extrair_numero(r['numero'] or r['titulo'])
                agrupados[jid] = {
                    'julgado_id': jid,
                    'numero_sv': num_sv,
                    'titulo': r['titulo'],
                    'sintese': r['sintese'],
                    'citacao': r['citacao'],
                    'julgamento': _formatar_data_br(r['data_julgamento']),
                    'publicacao': r['data_publicacao'],
                    'ano': r['ano'],
                    'dispositivos': [],
                    'links': [],
                }
            slug_d = str(r['dispositivo_slug'])
            if slug_d not in disps_vistos[jid]:
                disps_vistos[jid].add(slug_d)
                agrupados[jid]['dispositivos'].append(
                    {
                        'slug': slug_d,
                        'rotulo': r['dispositivo_rotulo'],
                        'secao_rotulo': r['secao_rotulo'],
                    }
                )

        lista = list(agrupados.values())
        numero = numero_sumula_consultado(q)
        if numero is not None:
            lista = [item for item in lista if item['numero_sv'] == numero]
        elif termo_norm:
            filtrada: list[dict[str, Any]] = []
            for item in lista:
                corpus = _normalizar_busca(
                    ' '.join(
                        [
                            str(item['titulo'] or ''),
                            str(item['sintese'] or ''),
                            ' '.join(d['rotulo'] for d in item['dispositivos']),
                        ]
                    )
                )
                if termo_norm in corpus:
                    filtrada.append(item)
            lista = filtrada

        lista.sort(key=lambda x: (x['numero_sv'] or 99999, _normalizar_busca(x['titulo'])))
        fontes = _buscar_fontes_por_julgados(db, [item['julgado_id'] for item in lista])
        for item in lista:
            item['links'] = fontes.get(item['julgado_id'], [])
    return lista


def listar_temas_repercussao_geral(
    q: str = '',
    *,
    limite: int = 80,
    offset: int = 0,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Lista paginada de Temas de Repercussão Geral vinculados à CF/88."""
    if offset < 0:
        raise ValueError("Parâmetro 'offset' deve ser maior ou igual a zero.")
    if limite < 1 or limite > 200:
        raise ValueError("Parâmetro 'limite' deve estar entre 1 e 200.")

    termo_norm = _normalizar_busca(q)
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                j.id_canonico,
                v.julgado_id,
                v.cat_curto,
                v.vinculante,
                v.citacao,
                j.titulo,
                j.tema_rg,
                j.orgao,
                j.relator,
                j.relator_acordao,
                j.data_julgamento,
                j.data_publicacao,
                j.ano,
                v.sintese,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                d.ordem AS dispositivo_ordem,
                s.rotulo_curto AS secao_rotulo
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            JOIN dispositivos d ON d.id = v.dispositivo_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE j.tema_rg IS NOT NULL AND TRIM(j.tema_rg) != ''
            ORDER BY d.ordem, v.ordem
            """
        ).fetchall()

        agrupados: dict[str, dict[str, Any]] = {}
        disps_vistos: dict[str, set[str]] = defaultdict(set)
        for r in rows:
            jid = str(r['id_canonico'])
            if jid not in agrupados:
                tema_txt = str(r['tema_rg'])
                agrupados[jid] = {
                    'julgado_id': jid,
                    'tema_rg': tema_txt,
                    'numero_tema': _extrair_numero(tema_txt),
                    'titulo': r['titulo'],
                    'sintese': r['sintese'],
                    'orgao': r['orgao'],
                    'relator': r['relator'],
                    'julgamento': _formatar_data_br(r['data_julgamento']),
                    'publicacao': r['data_publicacao'],
                    'ano': r['ano'],
                    'vinculante': False,
                    'situacao_rg': None,
                    'dispositivos': [],
                    'links': [],
                }
            item_tema = agrupados[jid]
            item_tema['vinculante'] = item_tema['vinculante'] or bool(r['vinculante'])
            item_tema['situacao_rg'] = (
                None
                if item_tema['vinculante']
                else item_tema['situacao_rg'] or _rotulo_situacao_rg(r)
            )
            slug_d = str(r['dispositivo_slug'])
            if slug_d not in disps_vistos[jid]:
                disps_vistos[jid].add(slug_d)
                agrupados[jid]['dispositivos'].append(
                    {
                        'slug': slug_d,
                        'rotulo': r['dispositivo_rotulo'],
                        'secao_rotulo': r['secao_rotulo'],
                    }
                )

        lista = list(agrupados.values())
        if termo_norm:
            lista = [
                item
                for item in lista
                if termo_norm
                in _normalizar_busca(
                    ' '.join(
                        [
                            str(item['tema_rg'] or ''),
                            str(item['titulo'] or ''),
                            str(item['sintese'] or ''),
                            str(item['relator'] or ''),
                            ' '.join(d['rotulo'] for d in item['dispositivos']),
                        ]
                    )
                )
            ]

        lista.sort(key=lambda x: (-x['numero_tema'], -(x['ano'] or 0), x['titulo']))
        total = len(lista)
        pagina = lista[offset : offset + limite]
        fontes = _buscar_fontes_por_julgados(db, [item['julgado_id'] for item in pagina])
        situacoes = _situacoes_precedente(db, [(item['julgado_id'], None) for item in pagina])
        for item in pagina:
            item['links'] = fontes.get(item['julgado_id'], [])
            item['situacoes'] = situacoes.get(item['julgado_id'], [])

    return {
        'total': total,
        'offset': offset,
        'limite': limite,
        'restantes': max(0, total - (offset + len(pagina))),
        'temas': pagina,
    }


def listar_atualizacoes_editoriais(
    *,
    limite: int = 50,
    caminho_banco: Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna histórico público de decisões aprovadas em revisão humana."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                r.id,
                r.decisao,
                r.motivo,
                r.snapshot_json,
                r.realizada_em,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                s.rotulo_curto AS secao_rotulo
            FROM vigilancia_revisoes r
            LEFT JOIN dispositivos d ON d.id = r.dispositivo_id_final
            LEFT JOIN secoes s ON s.id = d.secao_id
            WHERE r.decisao IN ('aprovar', 'ajustar_e_aprovar')
            ORDER BY r.realizada_em DESC, r.id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()

        saida: list[dict[str, Any]] = []
        for r in rows:
            snap: dict[str, Any] = {}
            if r['snapshot_json']:
                try:
                    snap = json.loads(r['snapshot_json'])
                except json.JSONDecodeError:
                    snap = {}

            julgado_id = str(snap.get('julgado_id') or '').strip() or None
            vinculo_id = snap.get('vinculo_id')
            titulo = ''
            sintese = ''
            categoria = str(snap.get('categoria_stf') or '').strip()
            vinculante = False

            if vinculo_id is not None:
                vrow = db.execute(
                    """
                    SELECT j.titulo, v.sintese, v.categoria_stf, v.julgado_id, v.vinculante
                    FROM vinculos v
                    JOIN julgados j ON j.id_canonico = v.julgado_id
                    WHERE v.id = ?
                    """,
                    (vinculo_id,),
                ).fetchone()
                if vrow:
                    vinculante = bool(vrow['vinculante'])
                    titulo = str(vrow['titulo'] or '').strip()
                    sintese = str(vrow['sintese'] or '').strip()
                    categoria = categoria or str(vrow['categoria_stf'] or '').strip()
                    julgado_id = julgado_id or str(vrow['julgado_id'] or '').strip() or None

            if not titulo or not sintese:
                cand_snap = snap.get('candidato') if isinstance(snap.get('candidato'), dict) else {}
                dados_cand: dict[str, Any] = {}
                if isinstance(cand_snap.get('dados_json'), str):
                    try:
                        dados_cand = json.loads(cand_snap['dados_json'])
                    except json.JSONDecodeError:
                        dados_cand = {}
                doc = (
                    dados_cand.get('documento')
                    if isinstance(dados_cand.get('documento'), dict)
                    else (snap.get('documento') if isinstance(snap.get('documento'), dict) else {})
                )
                titulo = (
                    titulo
                    or str(
                        doc.get('titulo') or dados_cand.get('titulo') or snap.get('titulo') or ''
                    ).strip()
                )
                sintese = (
                    sintese
                    or str(
                        doc.get('ementa') or dados_cand.get('sintese') or snap.get('sintese') or ''
                    ).strip()
                )

            data_iso = str(r['realizada_em'] or '')[:10]
            saida.append(
                {
                    'id': int(r['id']),
                    'decisao': r['decisao'],
                    'titulo': titulo or 'Decisão oficial do STF',
                    'sintese': sintese,
                    'categoria': categoria or 'Atualização STF',
                    'vinculante': vinculante,
                    'julgado_id': julgado_id,
                    'motivo': r['motivo'],
                    'realizada_em': r['realizada_em'],
                    'data_br': _formatar_data_br(data_iso) or data_iso,
                    'dispositivo_slug': r['dispositivo_slug'],
                    'dispositivo_rotulo': r['dispositivo_rotulo'],
                    'secao_rotulo': r['secao_rotulo'],
                }
            )
    return saida


def listar_dispositivos_destaque(
    *,
    limite: int = 8,
    caminho_banco: Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna os dispositivos constitucionais com maior volume de jurisprudência do STF."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                d.slug,
                d.rotulo_completo,
                d.texto,
                d.total_julgados,
                d.total_vinculantes,
                d.ano_min,
                d.ano_max,
                s.rotulo_curto AS secao_rotulo
            FROM dispositivos d
            JOIN secoes s ON s.id = d.secao_id
            WHERE d.total_julgados > 0
              AND d.tipo_no NOT IN ('titulo', 'adct', 'capitulo', 'secao', 'subsecao')
            ORDER BY d.total_julgados DESC, d.ordem ASC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()
    return [
        {
            'slug': r['slug'],
            'rotulo_completo': r['rotulo_completo'],
            'texto': r['texto'],
            'total_julgados': int(r['total_julgados']),
            'total_vinculantes': int(r['total_vinculantes']),
            'ano_min': r['ano_min'],
            'ano_max': r['ano_max'],
            'secao_rotulo': r['secao_rotulo'],
        }
        for r in rows
    ]
