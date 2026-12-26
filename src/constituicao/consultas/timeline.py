"""Consultas de linha do tempo jurisprudencial, teses e situação do precedente."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from ..db import conectar
from ..editorial import ROTULOS_SITUACAO as ROTULOS_PRECEDENTE
from ..editorial import motivo_essencial, situacoes_do_julgado
from ..editorial.historicos import marca_historica
from ..forca_precedente import SUMULA_VINCULANTE
from .base import (
    ORDEM_CATEGORIAS,
    _buscar_fontes_por_julgados,
    _formatar_data_br,
    _normalizar_busca,
    _rotulo_situacao_rg,
    _row_dispositivo,
)
from .estrutura import ids_do_artigo

RE_TESE_FIXADA = re.compile(
    r'(?:seguintes?\s+teses?|teses?\s+de\s+julgamento|\btese\s+fixada'
    r'|\btese\b[^:“"”.;]{0,60}(?:seguinte\s+reda[çc][ãa]o|[ée]\s+a\s+seguinte))'
    r'[^:“"”;]{0,90}:\s*(?P<tese>\S.+)$',
    re.IGNORECASE | re.DOTALL,
)
RE_TESE_ALHEIA = re.compile(
    r'propost|prop[õo]e|\bjulgamento\s+do\s+(?:RE|ARE)\b|\bDJe\b|\bcuja\s+tese\b', re.IGNORECASE
)
RE_CLASSE_SEM_TESE_PROPRIA = re.compile(r'\b(?:AgR|ED|EDv|REF|Rcl)\b')
ASPAS_FECHAMENTO = {'"': '"', '“': '”', "'": "'", '\u2018': '\u2019'}


def extrair_tese(titulo: str, sintese: str) -> str | None:
    """Recorta a tese quando a própria fonte a transcreve; nunca resume nem completa.

    Fica de fora a tese apenas proposta e a de outro processo citada no julgado (agravos,
    embargos e reclamações), porque o cartão a apresentaria como tese deste precedente.
    """
    achado = RE_TESE_FIXADA.search(sintese)
    if achado is None or RE_CLASSE_SEM_TESE_PROPRIA.search(titulo):
        return None
    if RE_TESE_ALHEIA.search(sintese[max(0, achado.start() - 160) : achado.start('tese')]):
        return None
    tese = achado['tese'].strip()
    fecha = ASPAS_FECHAMENTO.get(tese[0])
    if fecha:
        fim = tese.rfind(fecha) if tese.rstrip(' .').endswith(fecha) else tese.find(fecha, 1)
        if fim > 0:
            tese = tese[1:fim].strip()
    return tese or None


def _situacoes_precedente(
    db: sqlite3.Connection, pares: list[tuple[str, str | None]]
) -> dict[str, list[dict[str, Any]]]:
    """Avisos de situação por julgado, com o acórdão que os comprova e a fonte oficial."""
    registros = {julgado: situacoes_do_julgado(julgado, slug) for julgado, slug in pares}
    ids = list({s['evidencia']['julgado'] for itens in registros.values() for s in itens})
    if not ids:
        return {}
    acordaos: dict[str, sqlite3.Row] = {}
    for r in db.execute(
        f"""
        SELECT j.id_canonico, j.titulo, j.data_julgamento, d.slug
        FROM julgados j
        JOIN vinculos v ON v.julgado_id = j.id_canonico
        JOIN dispositivos d ON d.id = v.dispositivo_id
        WHERE j.id_canonico IN ({','.join('?' for _ in ids)})
        ORDER BY d.ordem
        """,
        ids,
    ):
        acordaos.setdefault(r['id_canonico'], r)
    fontes = _buscar_fontes_por_julgados(db, ids)
    saida: dict[str, list[dict[str, Any]]] = {}
    for julgado, itens in registros.items():
        avisos = []
        for item in itens:
            evidencia = acordaos.get(item['evidencia']['julgado'])
            # Sem o acórdão que comprova, o aviso não aparece.
            if evidencia is None:
                continue
            links = fontes.get(evidencia['id_canonico'], [])
            avisos.append(
                {
                    'tipo': item['tipo'],
                    'rotulo': ROTULOS_PRECEDENTE[item['tipo']],
                    'nota': item['nota'],
                    'trecho': item['evidencia']['trecho'],
                    'inferida': bool(item.get('inferida')),
                    'mesmo_julgado': evidencia['id_canonico'] == julgado,
                    'titulo': evidencia['titulo'],
                    'julgamento': _formatar_data_br(evidencia['data_julgamento']),
                    'href': f'/cf/{evidencia["slug"]}?julgado={evidencia["id_canonico"]}',
                    'fonte_url': links[0]['url'] if links else None,
                }
            )
        if avisos:
            saida[julgado] = avisos
    return saida


def obter_timeline_dispositivo(
    identificador: str,
    *,
    categoria: str = 'todas',
    q: str = '',
    ordem: str = 'desc',
    offset: int = 0,
    limit: int = 6,
    destaque: str | None = None,
    relator: str = '',
    orgao: str = '',
    ano_min: int | None = None,
    ano_max: int | None = None,
    pos_ec: bool = False,
    foco_prova: bool = False,
    priorizar_vinculantes: bool = False,
    escopo: str = 'dispositivo',
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Retorna a linha do tempo paginada (janela progressiva 6+10) de um dispositivo.

    Com `escopo='artigo'`, reúne os julgados do caput e de todos os seus descendentes, cada
    julgado uma só vez, no primeiro dispositivo do artigo em que ele incide.

    `categoria='inicial'` abre nos essenciais do dispositivo quando existem, salvo se o destaque
    pedido estiver fora deles.
    """
    if escopo not in {'dispositivo', 'artigo'}:
        raise ValueError("Parâmetro 'escopo' deve ser 'dispositivo' ou 'artigo'.")
    if ordem not in {'desc', 'asc'}:
        raise ValueError("Parâmetro 'ordem' deve ser 'desc' ou 'asc'.")
    if offset < 0:
        raise ValueError("Parâmetro 'offset' deve ser maior ou igual a zero.")
    if limit < 1 or limit > 100:
        raise ValueError("Parâmetro 'limit' deve estar entre 1 e 100.")
    if ano_min is not None and ano_max is not None and ano_min > ano_max:
        raise ValueError("Parâmetro 'ano_min' não pode ser maior que 'ano_max'.")

    with conectar(caminho_banco, somente_leitura=True) as db:
        disp_row = db.execute(
            """
            SELECT id, secao_id, pai_id, ordem, tipo_no, slug, rotulo, rotulo_completo,
                   texto, total_julgados, total_vinculantes, ano_min, ano_max
            FROM dispositivos
            WHERE id = ? OR slug = ?
            LIMIT 1
            """,
            (identificador, identificador),
        ).fetchone()
        if disp_row is None:
            return None

        dispositivo = _row_dispositivo(disp_row)
        disp_id = dispositivo['id']
        ids_escopo = ids_do_artigo(db, disp_id) if escopo == 'artigo' else [disp_id]
        marcas_escopo = ','.join('?' for _ in ids_escopo)

        rows = db.execute(
            f"""
            SELECT
                v.id AS vinculo_id,
                v.julgado_id,
                v.dispositivo_id,
                d.slug AS origem_slug,
                d.rotulo_completo AS origem_rotulo,
                v.ordem,
                v.categoria_stf,
                v.cat_curto,
                v.vinculante,
                v.sintese,
                v.citacao,
                v.mesmo_sentido,
                v.divergencia_data,
                j.titulo,
                j.classe,
                j.numero,
                j.tema_rg,
                j.orgao,
                j.relator,
                j.relator_acordao,
                j.data_julgamento,
                j.data_publicacao,
                j.ano,
                j.tipo_ato
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            JOIN dispositivos d ON d.id = v.dispositivo_id
            WHERE v.dispositivo_id IN ({marcas_escopo})
            ORDER BY d.ordem, v.ordem
            """,
            ids_escopo,
        ).fetchall()
        if escopo == 'artigo':
            primeiros: dict[str, sqlite3.Row] = {}
            for r in rows:
                primeiros.setdefault(r['julgado_id'], r)
            rows = list(primeiros.values())

        # No artigo completo a seleção cobriria só parte dos incisos; por isso fica de fora.
        essenciais = (
            {
                r['julgado_id']: motivo
                for r in rows
                if (motivo := motivo_essencial(r['origem_slug'], r['julgado_id']))
            }
            if escopo == 'dispositivo'
            else {}
        )
        if categoria == 'inicial':
            alvo = _normalizar_busca(destaque or '')
            titulos = {
                _normalizar_busca(r['titulo']) for r in rows if r['julgado_id'] in essenciais
            }
            abre_nos_essenciais = essenciais and (
                not alvo or alvo in titulos or alvo in {_normalizar_busca(j) for j in essenciais}
            )
            categoria = 'essenciais' if abre_nos_essenciais else 'todas'

        contagens_cat: Counter[str] = Counter()
        categorias_vinculantes: set[str] = set()
        total_vinculantes = 0
        for r in rows:
            contagens_cat[r['cat_curto']] += 1
            if r['vinculante']:
                total_vinculantes += 1
                categorias_vinculantes.add(r['cat_curto'])

        categorias: list[dict[str, Any]] = [
            {'chave': 'todas', 'rotulo': f'Todos ({len(rows)})', 'vinculante': False}
        ]
        if essenciais:
            categorias.insert(
                0,
                {
                    'chave': 'essenciais',
                    'rotulo': f'Essenciais ({len(essenciais)})',
                    'vinculante': False,
                },
            )
        if 0 < total_vinculantes < len(rows):
            categorias.append(
                {
                    'chave': 'vinculantes',
                    'rotulo': f'Só vinculantes ({total_vinculantes})',
                    'vinculante': True,
                }
            )
        for cat_nome in ORDEM_CATEGORIAS:
            if contagens_cat[cat_nome]:
                categorias.append(
                    {
                        'chave': cat_nome,
                        'rotulo': f'{cat_nome} ({contagens_cat[cat_nome]})',
                        'vinculante': cat_nome in categorias_vinculantes,
                    }
                )

        marcos_rows = db.execute(
            f"""
            SELECT dispositivo_id, numero, ano, rotulo, acao, texto_original
            FROM marcos_emenda
            WHERE dispositivo_id IN ({marcas_escopo})
            ORDER BY ano, numero
            """,
            ids_escopo,
        ).fetchall()
        # A ordem crescente deixa em cada dispositivo o seu marco mais recente.
        ultimo_marco = {mr['dispositivo_id']: mr for mr in marcos_rows}
        if escopo == 'artigo':
            # Emenda de um inciso não divide os julgados dos demais.
            marcos_rows = []

        termo_norm = _normalizar_busca(q)
        relator_norm = _normalizar_busca(relator)
        orgao_norm = _normalizar_busca(orgao)
        filtrados: list[sqlite3.Row] = []
        for r in rows:
            if (categoria == 'vinculantes' or foco_prova) and not r['vinculante']:
                continue
            if categoria == 'essenciais' and r['julgado_id'] not in essenciais:
                continue
            if (
                categoria not in {'todas', 'vinculantes', 'essenciais', ''}
                and r['cat_curto'] != categoria
            ):
                continue
            if relator_norm and (
                relator_norm not in _normalizar_busca(r['relator'] or '')
                and relator_norm not in _normalizar_busca(r['relator_acordao'] or '')
            ):
                continue
            if orgao_norm and orgao_norm not in _normalizar_busca(r['orgao'] or ''):
                continue
            ano_item = int(r['ano']) if r['ano'] is not None else None
            if ano_min is not None and (ano_item is None or ano_item < ano_min):
                continue
            if ano_max is not None and (ano_item is None or ano_item > ano_max):
                continue
            marco_item = ultimo_marco.get(r['dispositivo_id'])
            if (
                pos_ec
                and marco_item is not None
                and (ano_item is None or ano_item < int(marco_item['ano']))
            ):
                continue
            if termo_norm:
                corpus = _normalizar_busca(
                    ' '.join(
                        [
                            r['titulo'] or '',
                            r['sintese'] or '',
                            r['citacao'] or '',
                            r['tema_rg'] or '',
                            r['relator'] or '',
                            r['relator_acordao'] or '',
                            r['mesmo_sentido'] or '',
                        ]
                    )
                )
                if termo_norm not in corpus:
                    continue
            filtrados.append(r)

        com_data = [r for r in filtrados if r['data_julgamento']]
        sem_data = [r for r in filtrados if not r['data_julgamento']]
        com_data.sort(
            key=lambda r: (r['data_julgamento'], -r['ordem'] if ordem == 'desc' else r['ordem']),
            reverse=(ordem == 'desc'),
        )
        sem_data.sort(key=lambda r: (_normalizar_busca(r['titulo']), r['ordem']))
        ordenados = [*com_data, *sem_data]
        if priorizar_vinculantes:
            ordenados.sort(key=lambda r: not r['vinculante'])
        if foco_prova:
            # Súmulas vinculantes não trazem data na captura e ficariam no fim da janela.
            ordenados.sort(key=lambda r: r['cat_curto'] != SUMULA_VINCULANTE)

        destaque_norm = _normalizar_busca(destaque) if destaque else ''
        if categoria == 'essenciais' and offset == 0:
            # A seleção é curta e aparece inteira, sem "Mostrar mais".
            limit = max(limit, len(essenciais))
        fim_fatia = offset + limit
        if destaque_norm and offset == 0:
            for idx_item, r in enumerate(ordenados):
                if (
                    _normalizar_busca(r['julgado_id']) == destaque_norm
                    or _normalizar_busca(r['titulo']) == destaque_norm
                ):
                    if idx_item >= fim_fatia:
                        fim_fatia = min(idx_item + 1, len(ordenados))
                    break

        pagina = ordenados[offset:fim_fatia]
        julgado_ids = list({r['julgado_id'] for r in pagina})

        situacoes = _situacoes_precedente(db, [(r['julgado_id'], r['origem_slug']) for r in pagina])

        fontes_por_julgado: dict[str, list[dict[str, Any]]] = defaultdict(list)
        cruzados_por_julgado: dict[str, list[dict[str, Any]]] = defaultdict(list)

        if julgado_ids:
            placeholders = ','.join('?' for _ in julgado_ids)
            for fr in db.execute(
                f"""
                SELECT
                    f.julgado_id,
                    f.texto,
                    f.rotulo,
                    f.tipo_destino,
                    f.url,
                    f.conferencia_ata,
                    vl.estado AS status_link,
                    vl.verificado_em AS link_verificado_em
                FROM fontes_julgado f
                LEFT JOIN verificacao_links vl ON vl.fonte_id = f.id
                WHERE f.julgado_id IN ({placeholders})
                ORDER BY f.id
                """,
                julgado_ids,
            ).fetchall():
                fontes_por_julgado[fr['julgado_id']].append(
                    {
                        'texto': fr['texto'],
                        'rotulo': fr['rotulo'],
                        'tipo_destino': fr['tipo_destino'],
                        'url': fr['url'],
                        'status_link': fr['status_link'],
                        'verificado_em': fr['link_verificado_em'],
                        'conferencia_ata': (
                            json.loads(fr['conferencia_ata']) if fr['conferencia_ata'] else None
                        ),
                    }
                )

            for cr in db.execute(
                f"""
                SELECT DISTINCT
                    v.julgado_id,
                    d.id AS dispositivo_id,
                    d.slug AS dispositivo_slug,
                    d.secao_id,
                    d.rotulo_completo,
                    d.ordem AS dispositivo_ordem,
                    s.rotulo_curto AS secao_rotulo_curto
                FROM vinculos v
                JOIN dispositivos d ON d.id = v.dispositivo_id
                JOIN secoes s ON s.id = d.secao_id
                WHERE v.julgado_id IN ({placeholders})
                ORDER BY d.ordem
                """,
                julgado_ids,
            ).fetchall():
                cruzados_por_julgado[cr['julgado_id']].append(
                    {
                        'id': cr['dispositivo_id'],
                        'slug': cr['dispositivo_slug'],
                        'secao_id': cr['secao_id'],
                        'rotulo': cr['rotulo_completo'],
                        'secao_rotulo': cr['secao_rotulo_curto'],
                    }
                )

    marcos_emenda = [
        {
            'numero': int(mr['numero']),
            'ano': int(mr['ano']),
            'rotulo': str(mr['rotulo']),
            'acao': str(mr['acao']),
            'texto_original': str(mr['texto_original']),
        }
        for mr in marcos_rows
    ]

    julgados_saida: list[dict[str, Any]] = []
    for r in pagina:
        divergencia = json.loads(r['divergencia_data']) if r['divergencia_data'] else None
        marco_item = ultimo_marco.get(r['dispositivo_id'])
        julgados_saida.append(
            {
                'vinculo_id': r['vinculo_id'],
                'julgado_id': r['julgado_id'],
                'origem': {
                    'id': r['dispositivo_id'],
                    'slug': r['origem_slug'],
                    'rotulo': r['origem_rotulo'],
                },
                'categoria': r['categoria_stf'],
                'cat_curto': r['cat_curto'],
                'vinculante': bool(r['vinculante']),
                'titulo': r['titulo'],
                'sintese': r['sintese'],
                'tese': extrair_tese(r['titulo'] or '', r['sintese'] or ''),
                'citacao': r['citacao'],
                'mesmo_sentido': r['mesmo_sentido'],
                'divergencia_data': divergencia,
                'iso': r['data_julgamento'],
                'julgamento': _formatar_data_br(r['data_julgamento']),
                'ano': r['ano'],
                'publicacao': r['data_publicacao'],
                'relator': r['relator'],
                'relator_acordao': r['relator_acordao'],
                'orgao': r['orgao'],
                'tema': r['tema_rg'],
                'situacao_rg': _rotulo_situacao_rg(r),
                'tipo_ato': r['tipo_ato'],
                'essencial': essenciais.get(r['julgado_id']),
                'historico': marca_historica(r['julgado_id']),
                'situacoes': situacoes.get(r['julgado_id'], []),
                'anterior_ec': (
                    f'Anterior à {marco_item["rotulo"]}'
                    if (
                        marco_item is not None
                        and r['ano'] is not None
                        and int(r['ano']) < int(marco_item['ano'])
                    )
                    else None
                ),
                'links': fontes_por_julgado.get(r['julgado_id'], []),
                'outros_dispositivos': [
                    c
                    for c in cruzados_por_julgado.get(r['julgado_id'], [])
                    if c['id'] != r['dispositivo_id']
                ],
            }
        )

    restantes = max(0, len(ordenados) - (offset + len(julgados_saida)))
    return {
        'dispositivo': dispositivo,
        'categoria': categoria,
        'categorias': categorias,
        'total_dispositivo': len(rows),
        'total_filtrado': len(ordenados),
        'offset': offset,
        'limit': limit,
        'retornados': len(julgados_saida),
        'restantes': restantes,
        'ordem': ordem,
        'foco_prova': foco_prova,
        'escopo': escopo,
        'marcos_emenda': marcos_emenda,
        'julgados': julgados_saida,
    }
