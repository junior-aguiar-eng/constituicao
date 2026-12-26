"""Consultas de estrutura da CF/88: seções, títulos, dispositivos, artigos e sitemap."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from ..db import conectar
from .base import _row_dispositivo, _row_secao


def listar_secoes(caminho_banco: Path | None = None) -> list[dict[str, Any]]:
    """Lista todas as 11 seções raiz da CF/88 ordenadas com suas contagens."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT id, item_id, ordem, rotulo, rotulo_curto, faixa,
                   total_dispositivos, com_julgados, total_julgados, total_vinculantes
            FROM secoes
            ORDER BY ordem
            """
        ).fetchall()
        artigos_rows = db.execute(
            """
            SELECT secao_id, COUNT(*) AS total_artigos
            FROM dispositivos
            WHERE tipo_no IN ('artigo', 'preambulo')
            GROUP BY secao_id
            """
        ).fetchall()
    totais_artigos = {str(r['secao_id']): int(r['total_artigos']) for r in artigos_rows}
    saida: list[dict[str, Any]] = []
    for r in rows:
        item = _row_secao(r)
        item['total_artigos'] = totais_artigos.get(str(item['id']), 0)
        saida.append(item)
    return saida


def obter_artigos_slugs_por_secao(
    caminho_banco: Path | None = None,
) -> dict[str, set[str]]:
    """Retorna os slugs de artigos (e preâmbulo) agrupados por `secao_id` (somente leitura)."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT secao_id, slug
            FROM dispositivos
            WHERE tipo_no IN ('artigo', 'preambulo')
            """
        ).fetchall()
    mapa: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        mapa[str(r['secao_id'])].add(str(r['slug']))
    return dict(mapa)


def obter_estatisticas_gerais(caminho_banco: Path | None = None) -> dict[str, int]:
    """Retorna métricas globais do banco para healthcheck e rodapé."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        secoes = int(db.execute('SELECT COUNT(*) FROM secoes').fetchone()[0])
        dispositivos = int(db.execute('SELECT COUNT(*) FROM dispositivos').fetchone()[0])
        julgados = int(db.execute('SELECT COUNT(*) FROM julgados').fetchone()[0])
        vinculos = int(db.execute('SELECT COUNT(*) FROM vinculos').fetchone()[0])
    return {
        'secoes': secoes,
        'dispositivos': dispositivos,
        'julgados': julgados,
        'vinculos': vinculos,
    }


def _calcular_sumario_secao(dispositivos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrai capítulos, seções, subseções e artigos com totais acumulados da árvore."""
    por_id = {d['id']: d for d in dispositivos}
    artigo_ancestral: dict[str, str] = {}
    totais_artigo: Counter[str] = Counter()

    for d in dispositivos:
        cursor: str | None = d['id']
        visitados: set[str] = set()
        art_id: str | None = None
        while cursor and cursor not in visitados:
            visitados.add(cursor)
            no = por_id.get(cursor)
            if no is None:
                break
            if no['tipo_no'] == 'artigo':
                art_id = no['id']
                break
            cursor = no['pai_id']
        if art_id:
            artigo_ancestral[d['id']] = art_id
            totais_artigo[art_id] += d['total_julgados']

    itens_sumario: list[dict[str, Any]] = []
    for d in dispositivos:
        tipo = d['tipo_no']
        if tipo in {'capitulo', 'secao', 'subsecao'}:
            rotulo_toc = d['texto'].split(' (', 1)[0].strip()
            itens_sumario.append(
                {
                    'id': d['id'],
                    'slug': d['slug'],
                    'tipo_no': tipo,
                    'rotulo': rotulo_toc,
                    'total_julgados': 0,
                }
            )
        elif tipo == 'artigo':
            itens_sumario.append(
                {
                    'id': d['id'],
                    'slug': d['slug'],
                    'tipo_no': tipo,
                    'rotulo': d['rotulo'],
                    'total_julgados': totais_artigo[d['id']],
                }
            )
    return itens_sumario


def obter_titulo(
    secao_id: str,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Carrega exclusivamente a seção solicitada, seus dispositivos e vizinhos."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        secoes_rows = db.execute(
            """
            SELECT id, item_id, ordem, rotulo, rotulo_curto, faixa,
                   total_dispositivos, com_julgados, total_julgados, total_vinculantes
            FROM secoes
            ORDER BY ordem
            """
        ).fetchall()
        secoes = [_row_secao(r) for r in secoes_rows]
        idx_alvo = next((i for i, s in enumerate(secoes) if s['id'] == secao_id), None)
        if idx_alvo is None:
            return None

        artigos_rows = db.execute(
            """
            SELECT secao_id, COUNT(*) AS total_artigos
            FROM dispositivos
            WHERE tipo_no IN ('artigo', 'preambulo')
            GROUP BY secao_id
            """
        ).fetchall()
        totais_artigos = {str(r['secao_id']): int(r['total_artigos']) for r in artigos_rows}
        for s in secoes:
            s['total_artigos'] = totais_artigos.get(str(s['id']), 0)

        disps_rows = db.execute(
            """
            SELECT id, secao_id, pai_id, ordem, tipo_no, slug, rotulo, rotulo_completo,
                   texto, total_julgados, total_vinculantes, ano_min, ano_max
            FROM dispositivos
            WHERE secao_id = ?
            ORDER BY ordem
            """,
            (secao_id,),
        ).fetchall()

        marcos_rows = db.execute(
            """
            SELECT m.dispositivo_id, m.rotulo, m.ano, m.numero, m.acao
            FROM marcos_emenda m
            JOIN dispositivos d ON d.id = m.dispositivo_id
            WHERE d.secao_id = ?
            ORDER BY m.ano ASC, m.numero ASC
            """,
            (secao_id,),
        ).fetchall()

    marcos_por_disp: dict[str, list[dict[str, Any]]] = {}
    for mr in marcos_rows:
        marcos_por_disp.setdefault(str(mr['dispositivo_id']), []).append(
            {
                'rotulo': mr['rotulo'],
                'ano': int(mr['ano']),
                'numero': int(mr['numero']),
                'acao': mr['acao'],
            }
        )

    dispositivos = []
    for r in disps_rows:
        item = _row_dispositivo(r)
        item['marcos_emenda'] = marcos_por_disp.get(item['id'], [])
        dispositivos.append(item)

    secao_atual = dict(secoes[idx_alvo])
    secao_atual['indice'] = idx_alvo + 1
    secao_atual['total_secoes'] = len(secoes)
    secao_atual['total_com_ec'] = sum(1 for d in dispositivos if d['marcos_emenda'])

    anterior = secoes[idx_alvo - 1] if idx_alvo > 0 else None
    proximo = secoes[idx_alvo + 1] if idx_alvo < len(secoes) - 1 else None

    return {
        'secoes': secoes,
        'secao': secao_atual,
        'anterior': anterior,
        'proximo': proximo,
        'dispositivos': dispositivos,
        'sumario_itens': _calcular_sumario_secao(dispositivos),
    }


def obter_dispositivo_por_slug(
    slug: str,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Resolve um dispositivo pelo slug permanente `/cf/<slug>` (ou fallback por `id`)."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        row = db.execute(
            """
            SELECT id, secao_id, pai_id, ordem, tipo_no, slug, rotulo, rotulo_completo,
                   texto, total_julgados, total_vinculantes, ano_min, ano_max
            FROM dispositivos
            WHERE slug = ? OR id = ?
            LIMIT 1
            """,
            (slug, slug),
        ).fetchone()
    return _row_dispositivo(row) if row else None


def ids_do_artigo(db: sqlite3.Connection, artigo_id: str) -> list[str]:
    """Ids do artigo e de todos os seus parágrafos, incisos, alíneas e itens."""
    return [
        linha['id']
        for linha in db.execute(
            """
            WITH RECURSIVE ramo(id) AS (
                SELECT ?
                UNION
                SELECT d.id FROM dispositivos d JOIN ramo ON d.pai_id = ramo.id
            )
            SELECT d.id FROM dispositivos d JOIN ramo ON ramo.id = d.id ORDER BY d.ordem
            """,
            (artigo_id,),
        )
    ]


def slugs_do_artigo(identificador: str, *, caminho_banco: Path | None = None) -> set[str]:
    """Slugs do dispositivo e de seus descendentes; vazio se ele não existir."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        raiz = db.execute(
            'SELECT id FROM dispositivos WHERE slug = ? OR id = ? LIMIT 1',
            (identificador, identificador),
        ).fetchone()
        if raiz is None:
            return set()
        ids = ids_do_artigo(db, raiz['id'])
        marcas = ','.join('?' for _ in ids)
        return {
            linha['slug']
            for linha in db.execute(f'SELECT slug FROM dispositivos WHERE id IN ({marcas})', ids)
        }


def listar_slugs_para_sitemap(caminho_banco: Path | None = None) -> dict[str, list[str]]:
    """Retorna slugs públicos (11 seções + dispositivos com julgados) para sitemap.xml."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        secoes = [
            str(r['id']) for r in db.execute('SELECT id FROM secoes ORDER BY ordem').fetchall()
        ]
        dispositivos = [
            str(r['slug'])
            for r in db.execute(
                """
                SELECT slug
                FROM dispositivos
                WHERE total_julgados > 0
                ORDER BY ordem
                """
            ).fetchall()
        ]
    return {'secoes': secoes, 'dispositivos': dispositivos}
