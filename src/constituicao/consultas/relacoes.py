"""Consultas de remissões internas, prévias, chaves de IA e novidades por dispositivos."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..db import conectar


def obter_remissoes_dispositivo(
    identificador: str,
    *,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Retorna remissões internas da CF/88 (citados e citado_por) + conexões via STF."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        disp = db.execute(
            """
            SELECT id, slug, secao_id, rotulo_completo, texto
            FROM dispositivos
            WHERE id = ? OR slug = ?
            LIMIT 1
            """,
            (identificador, identificador),
        ).fetchone()
        if disp is None:
            return None
        disp_id = str(disp['id'])

        rows_citados = db.execute(
            """
            SELECT
                d.slug,
                d.secao_id,
                s.rotulo_curto AS secao_rotulo,
                d.rotulo_completo,
                d.texto,
                r.trecho_citado
            FROM remissoes_internas r
            JOIN dispositivos d ON d.id = r.destino_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE r.origem_id = ?
            ORDER BY d.ordem ASC
            LIMIT 25
            """,
            (disp_id,),
        ).fetchall()

        rows_citado_por = db.execute(
            """
            SELECT
                d.slug,
                d.secao_id,
                s.rotulo_curto AS secao_rotulo,
                d.rotulo_completo,
                d.texto,
                r.trecho_citado
            FROM remissoes_internas r
            JOIN dispositivos d ON d.id = r.origem_id
            JOIN secoes s ON s.id = d.secao_id
            WHERE r.destino_id = ?
            ORDER BY d.ordem ASC
            LIMIT 20
            """,
            (disp_id,),
        ).fetchall()

        rows_stf = db.execute(
            """
            SELECT
                d2.slug,
                d2.secao_id,
                s2.rotulo_curto AS secao_rotulo,
                d2.rotulo_completo,
                COUNT(DISTINCT v2.julgado_id) AS compartilhados
            FROM vinculos v1
            JOIN vinculos v2
              ON v2.julgado_id = v1.julgado_id
             AND v2.dispositivo_id != v1.dispositivo_id
            JOIN dispositivos d2 ON d2.id = v2.dispositivo_id
            JOIN secoes s2 ON s2.id = d2.secao_id
            WHERE v1.dispositivo_id = ?
            GROUP BY d2.id
            ORDER BY compartilhados DESC, d2.ordem ASC
            LIMIT 12
            """,
            (disp_id,),
        ).fetchall()

    def _previa(texto: str) -> str:
        limpo = ' '.join(str(texto or '').split())
        return limpo[:180] + ('…' if len(limpo) > 180 else '')

    citados = [
        {
            'slug': r['slug'],
            'secao_id': r['secao_id'],
            'secao_rotulo': r['secao_rotulo'],
            'rotulo_completo': r['rotulo_completo'],
            'trecho_citado': r['trecho_citado'],
            'previa': _previa(r['texto']),
        }
        for r in rows_citados
    ]
    citado_por = [
        {
            'slug': r['slug'],
            'secao_id': r['secao_id'],
            'secao_rotulo': r['secao_rotulo'],
            'rotulo_completo': r['rotulo_completo'],
            'trecho_citado': r['trecho_citado'],
            'previa': _previa(r['texto']),
        }
        for r in rows_citado_por
    ]
    conexoes_stf = [
        {
            'slug': r['slug'],
            'secao_id': r['secao_id'],
            'secao_rotulo': r['secao_rotulo'],
            'rotulo_completo': r['rotulo_completo'],
            'compartilhados': int(r['compartilhados']),
        }
        for r in rows_stf
    ]

    return {
        'dispositivo': {
            'id': disp_id,
            'slug': disp['slug'],
            'secao_id': disp['secao_id'],
            'rotulo_completo': disp['rotulo_completo'],
            'texto': disp['texto'],
        },
        'citados': citados,
        'citado_por': citado_por,
        'conexoes_stf': conexoes_stf,
        'total': len(citados) + len(citado_por) + len(conexoes_stf),
    }


def obter_previa_dispositivo(
    identificador: str,
    *,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Retorna texto integral e marcos de EC de um dispositivo para prévia inline (read-only)."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        row = db.execute(
            """
            SELECT
                d.id,
                d.slug,
                d.secao_id,
                s.rotulo_curto AS secao_rotulo,
                d.rotulo_completo,
                d.texto,
                d.total_julgados
            FROM dispositivos d
            JOIN secoes s ON s.id = d.secao_id
            WHERE d.id = ? OR d.slug = ?
            LIMIT 1
            """,
            (identificador, identificador),
        ).fetchone()
        if row is None:
            return None
        marcos = db.execute(
            """
            SELECT rotulo, ano, numero, acao
            FROM marcos_emenda
            WHERE dispositivo_id = ?
            ORDER BY ano ASC, numero ASC
            """,
            (row['id'],),
        ).fetchall()
    return {
        'id': row['id'],
        'slug': row['slug'],
        'secao_id': row['secao_id'],
        'secao_rotulo': row['secao_rotulo'],
        'rotulo_completo': row['rotulo_completo'],
        'texto': row['texto'],
        'total_julgados': int(row['total_julgados']),
        'marcos_emenda': [
            {
                'rotulo': m['rotulo'],
                'ano': int(m['ano']),
                'numero': int(m['numero']),
                'acao': m['acao'],
            }
            for m in marcos
        ],
    }


def resolver_chaves_julgados_ia(
    chaves: list[str],
    *,
    caminho_banco: Path | None = None,
) -> list[dict[str, str | None]]:
    """Resolve chaves `dispositivo_id__julgado_id` para rótulos legíveis e links (read-only)."""
    if not chaves:
        return []
    pares: list[tuple[str, str | None, str | None]] = []
    disp_ids: set[str] = set()
    julg_ids: set[str] = set()
    for chave in chaves:
        if '__' in chave:
            d_id, j_id = chave.split('__', 1)
            pares.append((chave, d_id, j_id))
            if d_id:
                disp_ids.add(d_id)
            if j_id:
                julg_ids.add(j_id)
        else:
            pares.append((chave, None, None))

    disps: dict[str, tuple[str, str]] = {}
    julgs: dict[str, str] = {}
    with conectar(caminho_banco, somente_leitura=True) as db:
        if disp_ids:
            placeholders = ','.join('?' for _ in disp_ids)
            rows_d = db.execute(
                f'SELECT id, slug, rotulo_completo FROM dispositivos WHERE id IN ({placeholders})',
                tuple(disp_ids),
            ).fetchall()
            disps = {r['id']: (r['slug'], r['rotulo_completo']) for r in rows_d}
        if julg_ids:
            placeholders = ','.join('?' for _ in julg_ids)
            rows_j = db.execute(
                f'SELECT id_canonico, titulo FROM julgados WHERE id_canonico IN ({placeholders})',
                tuple(julg_ids),
            ).fetchall()
            julgs = {r['id_canonico']: r['titulo'] for r in rows_j}

    resultado: list[dict[str, str | None]] = []
    for chave, d_id, j_id in pares:
        disp_info = disps.get(d_id) if d_id else None
        titulo_julg = julgs.get(j_id) if j_id else None
        if disp_info and titulo_julg:
            slug, rotulo_disp = disp_info
            resultado.append(
                {
                    'chave': chave,
                    'rotulo': f'{titulo_julg} — {rotulo_disp}',
                    'url': f'/cf/{slug}?julgado={j_id}',
                }
            )
        elif disp_info:
            slug, rotulo_disp = disp_info
            resultado.append(
                {
                    'chave': chave,
                    'rotulo': f'{rotulo_disp} ({j_id or chave})',
                    'url': f'/cf/{slug}',
                }
            )
        else:
            resultado.append({'chave': chave, 'rotulo': chave, 'url': None})
    return resultado


def listar_novidades_por_dispositivos(
    slugs: set[str] | list[str] | tuple[str, ...],
    *,
    limite: int = 6,
    caminho_banco: Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna aprovações editoriais recentes vinculadas a dispositivos estudados pelo usuário."""
    slugs_limpos = sorted({str(s).strip() for s in slugs if str(s).strip()})
    if not slugs_limpos:
        return []
    lim = max(1, min(20, int(limite)))
    placeholders = ','.join('?' for _ in slugs_limpos)
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            f"""
            SELECT
                r.id AS revisao_id,
                r.realizada_em,
                r.snapshot_json,
                c.dados_json,
                d.slug AS dispositivo_slug,
                d.rotulo_completo
            FROM vigilancia_revisoes r
            JOIN vigilancia_candidatos c ON c.chave = r.candidato_chave
            JOIN dispositivos d
              ON d.id = COALESCE(r.dispositivo_id_final, c.dispositivo_id_sugerido)
            WHERE r.decisao IN ('aprovar', 'ajustar_dispositivo', 'aprovado')
              AND d.slug IN ({placeholders})
            ORDER BY r.realizada_em DESC, r.id DESC
            LIMIT ?
            """,
            [*slugs_limpos, lim],
        ).fetchall()
    saida: list[dict[str, Any]] = []
    for r in rows:
        snap = json.loads(r['snapshot_json']) if r['snapshot_json'] else {}
        cand = json.loads(r['dados_json']) if r['dados_json'] else {}
        titulo = str(snap.get('titulo') or cand.get('titulo') or snap.get('julgado_id') or '')
        sintese = str(snap.get('sintese') or cand.get('sintese') or '')
        cat_curto = str(snap.get('cat_curto') or cand.get('cat_curto') or 'Correlato')
        julgado_id = str(snap.get('julgado_id') or '')
        saida.append(
            {
                'revisao_id': int(r['revisao_id']),
                'decidido_em': str(r['realizada_em'] or ''),
                'julgado_id': julgado_id,
                'titulo': titulo,
                'sintese': sintese,
                'cat_curto': cat_curto,
                'dispositivo_slug': str(r['dispositivo_slug']),
                'rotulo_completo': str(r['rotulo_completo']),
            }
        )
    return saida
