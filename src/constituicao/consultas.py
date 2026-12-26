"""Consultas somente leitura sobre o banco SQLite + FTS5 da CF/88 e STF."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .db import conectar
from .editorial import ROTULOS_SITUACAO as ROTULOS_PRECEDENTE
from .editorial import motivo_essencial, situacoes_do_julgado
from .forca_precedente import (
    MERITO_JULGADO,
    ROTULOS_SITUACAO,
    SUMULA_VINCULANTE,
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
