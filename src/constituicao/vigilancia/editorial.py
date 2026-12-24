"""Camada 2 — Fluxo editorial transacional e trilha de auditoria imutável (E4.1)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..db import conectar
from ..forca_precedente import eh_vinculante
from ..ingestao import CATEGORIAS_MAPA, _slugificar

DECISOES_VALIDAS: frozenset[str] = frozenset({'aprovar', 'ajustar_e_aprovar', 'rejeitar'})
PRIORIDADE_ORDEM_SQL = "CASE c.prioridade WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END"


class EditorialError(RuntimeError):
    """Erro base de validação no fluxo editorial."""


class CandidatoNaoEncontradoError(EditorialError):
    """Candidato não localizado em `vigilancia_candidatos`."""


class ConflitoEditorialError(EditorialError):
    """Candidato já decidido anteriormente (proteção idempotente)."""


@dataclasses.dataclass(slots=True)
class ResultadoDecisaoEditorial:
    """Recibo estruturado e auditável de uma decisão editorial."""

    candidato_chave: str
    decisao: str
    estado_final: str
    revisor: str
    revisao_id: int
    dispositivo_id: str | None = None
    dispositivo_slug: str | None = None
    julgado_id: str | None = None
    vinculo_id: int | None = None
    realizada_em: str = ''

    def como_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _formatar_candidato_row(row: sqlite3.Row) -> dict[str, Any]:
    dados = json.loads(row['dados_json']) if row['dados_json'] else {}
    resumo = _extrair_resumo_candidato(dados, row['fonte'])
    return {
        'chave': row['chave'],
        'fonte': row['fonte'],
        'processo_chave': row['processo_chave'],
        'dispositivo_id_sugerido': row['dispositivo_id_sugerido'],
        'dispositivo_slug': row['dispositivo_slug'],
        'dispositivo_rotulo': row['dispositivo_rotulo'],
        'secao_rotulo': row['secao_rotulo'],
        'precisa_granularidade': bool(row['precisa_granularidade']),
        'prioridade': row['prioridade'],
        'estado': row['estado'],
        'coletado_em': row['coletado_em'],
        'atualizado_em': row['atualizado_em'],
        'dados': dados,
        'resumo': resumo,
    }


def _extrair_resumo_candidato(dados: dict[str, Any], fonte: str) -> dict[str, Any]:
    """Normaliza apresentação de candidato de qualquer fonte (`sentinela`, `diff`, `radar`)."""
    doc = dados.get('documento') if isinstance(dados.get('documento'), dict) else None
    if doc:
        titulo = str(doc.get('titulo') or 'Decisão STF').strip()
        sintese = str(doc.get('ementa') or '').strip() or titulo
        data_julg = doc.get('data_julgamento')
        data_pub = doc.get('data_publicacao')
        relator = doc.get('relator')
        orgao = doc.get('orgao')
        tema_rg = doc.get('tema_rg')
        classe = doc.get('classe')
        numero = doc.get('numero')
        links = []
        if doc.get('url'):
            links.append(
                {
                    'texto': titulo,
                    'rotulo': 'Espelho no STF',
                    'tipo_destino': 'espelho_do_acordao',
                    'url': str(doc['url']),
                }
            )
        partes_cit = [titulo]
        if relator:
            partes_cit.append(str(relator))
        if data_julg:
            partes_cit.append(f'j. {data_julg}')
        if orgao:
            partes_cit.append(str(orgao))
        if data_pub:
            partes_cit.append(f'pub. {data_pub}')
        if tema_rg:
            partes_cit.append(str(tema_rg))
        citacao = ', '.join(partes_cit) + '.'
    else:
        titulo = str(dados.get('titulo') or f'Atualização oficial ({fonte})').strip()
        sintese = str(dados.get('sintese') or dados.get('texto_atual') or titulo).strip()
        citacao = str(dados.get('citacao') or titulo).strip()
        data_julg = dados.get('data_julgamento')
        data_pub = dados.get('data_publicacao')
        relator = dados.get('relator')
        orgao = dados.get('orgao')
        tema_rg = dados.get('tema_rg')
        classe = dados.get('classe')
        numero = dados.get('numero')
        links = []
        for lk in dados.get('links') or []:
            url = str(lk.get('url') or '').strip()
            if url:
                links.append(
                    {
                        'texto': str(lk.get('texto') or titulo),
                        'rotulo': str(lk.get('rotulo') or 'Fonte oficial STF'),
                        'tipo_destino': str(lk.get('tipo_destino') or 'fonte_oficial'),
                        'url': url,
                        'url_original': lk.get('url_original'),
                    }
                )

    ano: int | None = None
    if data_julg and re.match(r'^\d{4}-\d{2}-\d{2}$', str(data_julg)):
        ano = int(str(data_julg)[:4])
    elif isinstance(dados.get('ano'), int):
        ano = dados['ano']

    categoria_stf = str(dados.get('categoria_stf') or 'Julgados correlatos')
    if categoria_stf not in CATEGORIAS_MAPA:
        categoria_stf = 'Julgados correlatos'

    return {
        'tipo_evento': str(dados.get('tipo_evento') or fonte),
        'categoria_stf': categoria_stf,
        'titulo': titulo,
        'classe': classe,
        'numero': numero,
        'tema_rg': tema_rg,
        'orgao': orgao,
        'relator': relator,
        'data_julgamento': data_julg,
        'data_publicacao': data_pub,
        'ano': ano,
        'sintese': sintese,
        'citacao': citacao,
        'mesmo_sentido': dados.get('mesmo_sentido'),
        'referencia_cf': dados.get('referencia_cf'),
        'precedente_anterior': dados.get('precedente_anterior'),
        'links': links,
    }


def listar_candidatos(
    *,
    estado: str = 'pendente',
    prioridade: str | None = None,
    fonte: str | None = None,
    limite: int = 50,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Lista candidatos da fila de vigilância em modo estritamente somente leitura."""
    if limite < 1 or limite > 200:
        raise EditorialError("Parâmetro 'limite' deve estar entre 1 e 200.")

    filtros: list[str] = []
    params: list[Any] = []
    if estado and estado != 'todos':
        filtros.append('c.estado = ?')
        params.append(estado)
    if prioridade and prioridade != 'todas':
        filtros.append('c.prioridade = ?')
        params.append(prioridade)
    if fonte and fonte != 'todas':
        filtros.append('c.fonte = ?')
        params.append(fonte)

    where_sql = f'WHERE {" AND ".join(filtros)}' if filtros else ''

    with conectar(caminho_banco, somente_leitura=True) as db:
        contagens_rows = db.execute(
            'SELECT estado, COUNT(*) AS qtd FROM vigilancia_candidatos GROUP BY estado'
        ).fetchall()
        contagens = {'pendente': 0, 'aprovado': 0, 'rejeitado': 0}
        for cr in contagens_rows:
            contagens[str(cr['estado'])] = int(cr['qtd'])

        rows = db.execute(
            f"""
            SELECT
                c.*,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                s.rotulo_curto AS secao_rotulo
            FROM vigilancia_candidatos c
            LEFT JOIN dispositivos d ON d.id = c.dispositivo_id_sugerido
            LEFT JOIN secoes s ON s.id = d.secao_id
            {where_sql}
            ORDER BY {PRIORIDADE_ORDEM_SQL}, c.coletado_em DESC, c.chave ASC
            LIMIT ?
            """,
            [*params, limite],
        ).fetchall()

        candidatos = [_formatar_candidato_row(r) for r in rows]

        # Anexa subdispositivos sugeridos quando `precisa_granularidade` estiver ativo
        for cand in candidatos:
            if cand['precisa_granularidade'] and cand['dispositivo_id_sugerido']:
                filhos = db.execute(
                    """
                    SELECT id, slug, rotulo_completo
                    FROM dispositivos
                    WHERE pai_id = ?
                    ORDER BY ordem
                    LIMIT 120
                    """,
                    (cand['dispositivo_id_sugerido'],),
                ).fetchall()
                cand['subdispositivos_sugeridos'] = [
                    {
                        'id': str(f['id']),
                        'slug': str(f['slug']),
                        'rotulo_completo': str(f['rotulo_completo']),
                    }
                    for f in filhos
                ]
            else:
                cand['subdispositivos_sugeridos'] = []

    return {
        'contagens': contagens,
        'total_retornado': len(candidatos),
        'candidatos': candidatos,
    }


def detalhar_candidato(
    chave: str,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Retorna detalhes completos de um candidato, subdispositivos e trilha de revisões."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        row = db.execute(
            """
            SELECT
                c.*,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                s.rotulo_curto AS secao_rotulo
            FROM vigilancia_candidatos c
            LEFT JOIN dispositivos d ON d.id = c.dispositivo_id_sugerido
            LEFT JOIN secoes s ON s.id = d.secao_id
            WHERE c.chave = ?
            """,
            (chave,),
        ).fetchone()
        if row is None:
            return None

        cand = _formatar_candidato_row(row)
        if cand['dispositivo_id_sugerido']:
            filhos = db.execute(
                """
                SELECT id, slug, rotulo_completo
                FROM dispositivos
                WHERE pai_id = ?
                ORDER BY ordem
                LIMIT 120
                """,
                (cand['dispositivo_id_sugerido'],),
            ).fetchall()
            cand['subdispositivos_sugeridos'] = [
                {
                    'id': str(f['id']),
                    'slug': str(f['slug']),
                    'rotulo_completo': str(f['rotulo_completo']),
                }
                for f in filhos
            ]
        else:
            cand['subdispositivos_sugeridos'] = []

        revisoes = db.execute(
            """
            SELECT id, decisao, dispositivo_id_final, revisor, motivo, realizada_em
            FROM vigilancia_revisoes
            WHERE candidato_chave = ?
            ORDER BY id DESC
            """,
            (chave,),
        ).fetchall()
        cand['revisoes'] = [
            {
                'id': int(rv['id']),
                'decisao': str(rv['decisao']),
                'dispositivo_id_final': rv['dispositivo_id_final'],
                'revisor': str(rv['revisor']),
                'motivo': rv['motivo'],
                'realizada_em': str(rv['realizada_em']),
            }
            for rv in revisoes
        ]

    return cand


def resumo_execucoes_vigilancia(
    *,
    limite: int = 15,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Retorna histórico recente da Camada 1 e totais da fila editorial (somente leitura)."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        exec_rows = db.execute(
            """
            SELECT id, fonte, iniciada_em, concluida_em, estado, cursor, coletados, novos, erro
            FROM vigilancia_execucoes
            ORDER BY id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()

        fila_rows = db.execute(
            """
            SELECT estado, prioridade, COUNT(*) AS qtd
            FROM vigilancia_candidatos
            GROUP BY estado, prioridade
            """
        ).fetchall()

    por_estado = {'pendente': 0, 'aprovado': 0, 'rejeitado': 0}
    pendentes_por_prioridade = {'alta': 0, 'media': 0, 'baixa': 0}
    for fr in fila_rows:
        est = str(fr['estado'])
        pri = str(fr['prioridade'])
        qtd = int(fr['qtd'])
        por_estado[est] = por_estado.get(est, 0) + qtd
        if est == 'pendente':
            pendentes_por_prioridade[pri] = pendentes_por_prioridade.get(pri, 0) + qtd

    execucoes = [
        {
            'id': int(r['id']),
            'fonte': str(r['fonte']),
            'iniciada_em': str(r['iniciada_em']),
            'concluida_em': r['concluida_em'],
            'estado': str(r['estado']),
            'cursor': r['cursor'],
            'coletados': int(r['coletados']),
            'novos': int(r['novos']),
            'erro': r['erro'],
        }
        for r in exec_rows
    ]

    return {
        'fila': {
            **por_estado,
            'pendentes_por_prioridade': pendentes_por_prioridade,
        },
        'execucoes': execucoes,
    }


def _recalcular_contadores_dispositivo_e_secao(
    db: sqlite3.Connection,
    *,
    dispositivo_id: str,
    secao_id: str,
) -> None:
    """Recalcula contadores agregados do dispositivo e da seção."""
    db.execute(
        """
        UPDATE dispositivos
        SET total_julgados = COALESCE((
                SELECT COUNT(*) FROM vinculos v WHERE v.dispositivo_id = dispositivos.id
            ), 0),
            total_vinculantes = COALESCE((
                SELECT SUM(v.vinculante) FROM vinculos v WHERE v.dispositivo_id = dispositivos.id
            ), 0),
            ano_min = (
                SELECT MIN(j.ano)
                FROM vinculos v
                JOIN julgados j ON j.id_canonico = v.julgado_id
                WHERE v.dispositivo_id = dispositivos.id AND j.ano IS NOT NULL
            ),
            ano_max = (
                SELECT MAX(j.ano)
                FROM vinculos v
                JOIN julgados j ON j.id_canonico = v.julgado_id
                WHERE v.dispositivo_id = dispositivos.id AND j.ano IS NOT NULL
            )
        WHERE id = ?
        """,
        (dispositivo_id,),
    )

    db.execute(
        """
        UPDATE secoes
        SET com_julgados = COALESCE((
                SELECT COUNT(*)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id AND d.total_julgados > 0
            ), 0),
            total_julgados = COALESCE((
                SELECT SUM(d.total_julgados)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id
            ), 0),
            total_vinculantes = COALESCE((
                SELECT SUM(d.total_vinculantes)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id
            ), 0)
        WHERE id = ?
        """,
        (secao_id,),
    )


def _recalcular_dispositivo_secao_e_fts(
    db: sqlite3.Connection,
    *,
    dispositivo_id: str,
    secao_id: str,
    vinculo_id: int,
    julgado_id: str,
    titulo: str,
    tema_rg: str | None,
    relator: str | None,
    sintese: str,
    citacao: str,
) -> None:
    """Atualiza contadores do dispositivo/seção e reindexa FTS5 atomicamente."""
    _recalcular_contadores_dispositivo_e_secao(db, dispositivo_id=dispositivo_id, secao_id=secao_id)
    db.execute('DELETE FROM fts_julgados WHERE vinculo_id = ?', (vinculo_id,))
    db.execute(
        """
        INSERT INTO fts_julgados (
            vinculo_id, dispositivo_id, secao_id, julgado_id,
            titulo, tema_rg, relator, sintese, citacao
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            vinculo_id,
            dispositivo_id,
            secao_id,
            julgado_id,
            titulo,
            tema_rg or '',
            relator or '',
            sintese,
            citacao,
        ),
    )


def decidir_candidato(
    chave: str,
    *,
    decisao: str,
    revisor: str,
    dispositivo_id_final: str | None = None,
    motivo: str | None = None,
    categoria_stf: str | None = None,
    caminho_banco: Path | None = None,
) -> ResultadoDecisaoEditorial:
    """Executa aprovação, ajuste+aprovação ou rejeição transacional com trilha imutável."""
    decisao_norm = decisao.strip().lower()
    if decisao_norm not in DECISOES_VALIDAS:
        raise EditorialError(
            f"Decisão inválida: '{decisao}'. Use uma de: {', '.join(sorted(DECISOES_VALIDAS))}."
        )
    revisor_limpo = revisor.strip()
    if not revisor_limpo:
        raise EditorialError('Identificação do revisor humano é obrigatória.')

    motivo_limpo = (motivo or '').strip() or None
    if decisao_norm == 'rejeitar' and not motivo_limpo:
        raise EditorialError('Rejeição exige um motivo editorial registrado.')

    agora = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()

    with conectar(caminho_banco, escrita=True) as db:
        cand = db.execute(
            'SELECT * FROM vigilancia_candidatos WHERE chave = ?',
            (chave,),
        ).fetchone()
        if cand is None:
            raise CandidatoNaoEncontradoError(f'Candidato não encontrado: {chave}')
        if cand['estado'] != 'pendente':
            raise ConflitoEditorialError(
                f"Candidato '{chave}' já foi decidido anteriormente (estado='{cand['estado']}')."
            )

        dados = json.loads(cand['dados_json']) if cand['dados_json'] else {}
        resumo = _extrair_resumo_candidato(dados, str(cand['fonte']))

        if decisao_norm == 'rejeitar':
            db.execute(
                """
                UPDATE vigilancia_candidatos
                SET estado = 'rejeitado', atualizado_em = ?
                WHERE chave = ?
                """,
                (agora, chave),
            )
            snapshot = {
                'candidato': dict(cand),
                'decisao': 'rejeitar',
                'motivo': motivo_limpo,
            }
            cur_rev = db.execute(
                """
                INSERT INTO vigilancia_revisoes (
                    candidato_chave, decisao, dispositivo_id_final, revisor,
                    motivo, snapshot_json, realizada_em
                )
                VALUES (?, 'rejeitar', ?, ?, ?, ?, ?)
                """,
                (
                    chave,
                    cand['dispositivo_id_sugerido'],
                    revisor_limpo,
                    motivo_limpo,
                    json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
                    agora,
                ),
            )
            return ResultadoDecisaoEditorial(
                candidato_chave=chave,
                decisao='rejeitar',
                estado_final='rejeitado',
                revisor=revisor_limpo,
                revisao_id=int(cur_rev.lastrowid or 0),
                dispositivo_id=cand['dispositivo_id_sugerido'],
                realizada_em=agora,
            )

        alvo_ref = (dispositivo_id_final or cand['dispositivo_id_sugerido'] or '').strip()
        if not alvo_ref:
            raise EditorialError('Dispositivo constitucional final é obrigatório para aprovação.')

        disp = db.execute(
            'SELECT id, secao_id, slug, rotulo_completo FROM dispositivos WHERE id = ? OR slug = ?',
            (alvo_ref, alvo_ref),
        ).fetchone()
        if disp is None:
            raise EditorialError(f'Dispositivo constitucional não encontrado: {alvo_ref}')

        disp_id = str(disp['id'])
        secao_id = str(disp['secao_id'])
        disp_slug = str(disp['slug'])

        decisao_registrada = decisao_norm
        if disp_id != cand['dispositivo_id_sugerido'] and decisao_norm == 'aprovar':
            decisao_registrada = 'ajustar_e_aprovar'

        cat_final = (categoria_stf or resumo['categoria_stf']).strip()
        if cat_final not in CATEGORIAS_MAPA:
            cat_final = 'Julgados correlatos'
        cat_curto, _, tipo_ato = CATEGORIAS_MAPA[cat_final]

        titulo = resumo['titulo']
        julgado_id = _slugificar(titulo)
        if not julgado_id:
            julgado_id = _slugificar(chave)
        vinculante = int(
            eh_vinculante(
                categoria=cat_curto,
                classe=resumo['classe'],
                titulo=titulo,
                tema=resumo['tema_rg'],
                citacao=resumo['citacao'],
                orgao=resumo['orgao'],
                julgado_id=julgado_id,
            )
        )

        db.execute(
            """
            INSERT INTO julgados (
                id_canonico, titulo, classe, numero, tema_rg, orgao, relator,
                data_julgamento, data_publicacao, ano, tipo_ato
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id_canonico) DO UPDATE SET
                titulo = excluded.titulo,
                classe = COALESCE(excluded.classe, julgados.classe),
                numero = COALESCE(excluded.numero, julgados.numero),
                tema_rg = COALESCE(excluded.tema_rg, julgados.tema_rg),
                orgao = COALESCE(excluded.orgao, julgados.orgao),
                relator = COALESCE(excluded.relator, julgados.relator),
                data_julgamento = COALESCE(excluded.data_julgamento, julgados.data_julgamento),
                data_publicacao = COALESCE(excluded.data_publicacao, julgados.data_publicacao),
                ano = COALESCE(excluded.ano, julgados.ano),
                tipo_ato = excluded.tipo_ato
            """,
            (
                julgado_id,
                titulo,
                resumo['classe'],
                resumo['numero'],
                resumo['tema_rg'],
                resumo['orgao'],
                resumo['relator'],
                resumo['data_julgamento'],
                resumo['data_publicacao'],
                resumo['ano'],
                tipo_ato,
            ),
        )

        prox_ordem = int(
            db.execute(
                'SELECT COALESCE(MAX(ordem), -1) + 1 FROM vinculos WHERE dispositivo_id = ?',
                (disp_id,),
            ).fetchone()[0]
        )

        db.execute(
            """
            INSERT INTO vinculos (
                dispositivo_id, julgado_id, ordem, categoria_stf, cat_curto,
                vinculante, sintese, citacao, mesmo_sentido, divergencia_data, origem
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'revisao_humana')
            ON CONFLICT(dispositivo_id, julgado_id, categoria_stf) DO UPDATE SET
                cat_curto = excluded.cat_curto,
                vinculante = excluded.vinculante,
                sintese = excluded.sintese,
                citacao = excluded.citacao,
                mesmo_sentido = COALESCE(excluded.mesmo_sentido, vinculos.mesmo_sentido),
                origem = 'revisao_humana'
            """,
            (
                disp_id,
                julgado_id,
                prox_ordem,
                cat_final,
                cat_curto,
                vinculante,
                resumo['sintese'],
                resumo['citacao'],
                resumo['mesmo_sentido'],
            ),
        )

        vinculo_id = int(
            db.execute(
                """
                SELECT id FROM vinculos
                WHERE dispositivo_id = ? AND julgado_id = ? AND categoria_stf = ?
                """,
                (disp_id, julgado_id, cat_final),
            ).fetchone()['id']
        )

        for lk in resumo['links']:
            db.execute(
                """
                INSERT INTO fontes_julgado (
                    julgado_id, texto, rotulo, tipo_destino, url, url_original, conferencia_ata
                )
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT(julgado_id, url) DO UPDATE SET
                    texto = excluded.texto,
                    rotulo = excluded.rotulo,
                    tipo_destino = excluded.tipo_destino,
                    url_original = COALESCE(excluded.url_original, fontes_julgado.url_original)
                """,
                (
                    julgado_id,
                    lk['texto'],
                    lk['rotulo'],
                    lk['tipo_destino'],
                    lk['url'],
                    lk.get('url_original'),
                ),
            )

        _recalcular_dispositivo_secao_e_fts(
            db,
            dispositivo_id=disp_id,
            secao_id=secao_id,
            vinculo_id=vinculo_id,
            julgado_id=julgado_id,
            titulo=titulo,
            tema_rg=resumo['tema_rg'],
            relator=resumo['relator'],
            sintese=resumo['sintese'],
            citacao=resumo['citacao'],
        )

        db.execute(
            """
            UPDATE vigilancia_candidatos
            SET estado = 'aprovado',
                dispositivo_id_sugerido = ?,
                precisa_granularidade = 0,
                atualizado_em = ?
            WHERE chave = ?
            """,
            (disp_id, agora, chave),
        )

        snapshot = {
            'candidato': dict(cand),
            'decisao': decisao_registrada,
            'dispositivo_id_final': disp_id,
            'dispositivo_slug': disp_slug,
            'julgado_id': julgado_id,
            'vinculo_id': vinculo_id,
            'categoria_stf': cat_final,
            'motivo': motivo_limpo,
        }
        cur_rev = db.execute(
            """
            INSERT INTO vigilancia_revisoes (
                candidato_chave, decisao, dispositivo_id_final, revisor,
                motivo, snapshot_json, realizada_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chave,
                decisao_registrada,
                disp_id,
                revisor_limpo,
                motivo_limpo,
                json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
                agora,
            ),
        )

    return ResultadoDecisaoEditorial(
        candidato_chave=chave,
        decisao=decisao_registrada,
        estado_final='aprovado',
        revisor=revisor_limpo,
        revisao_id=int(cur_rev.lastrowid or 0),
        dispositivo_id=disp_id,
        dispositivo_slug=disp_slug,
        julgado_id=julgado_id,
        vinculo_id=vinculo_id,
        realizada_em=agora,
    )


def buscar_vinculos_publicados(
    termo: str,
    *,
    limite: int = 30,
    caminho_banco: Path | None = None,
) -> list[dict[str, Any]]:
    """Busca somente leitura em vínculos já publicados para gestão editorial."""
    q = termo.strip()
    if not q:
        return []
    like = f'%{q}%'
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                v.id AS vinculo_id,
                v.dispositivo_id,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                v.julgado_id,
                j.titulo AS julgado_titulo,
                j.data_julgamento,
                j.ano,
                v.categoria_stf,
                v.vinculante,
                v.sintese
            FROM vinculos v
            JOIN dispositivos d ON d.id = v.dispositivo_id
            JOIN julgados j ON j.id_canonico = v.julgado_id
            WHERE d.slug LIKE ?
               OR d.rotulo_completo LIKE ?
               OR j.titulo LIKE ?
               OR j.id_canonico LIKE ?
               OR v.sintese LIKE ?
            ORDER BY COALESCE(j.ano, 0) DESC, v.vinculante DESC, j.titulo ASC
            LIMIT ?
            """,
            (like, like, like, like, like, max(1, min(int(limite), 100))),
        ).fetchall()
    return [
        {
            'vinculo_id': int(r['vinculo_id']),
            'dispositivo_id': str(r['dispositivo_id']),
            'dispositivo_slug': str(r['dispositivo_slug']),
            'dispositivo_rotulo': str(r['dispositivo_rotulo']),
            'julgado_id': str(r['julgado_id']),
            'julgado_titulo': str(r['julgado_titulo']),
            'data_julgamento': r['data_julgamento'],
            'ano': int(r['ano']) if r['ano'] is not None else None,
            'categoria_stf': str(r['categoria_stf']),
            'vinculante': bool(r['vinculante']),
            'sintese': str(r['sintese'] or ''),
        }
        for r in rows
    ]


def remover_vinculo_publicado(
    *,
    dispositivo_id: str,
    julgado_id: str,
    revisor: str,
    motivo: str,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Remove um vínculo publicado da linha do tempo com auditoria imutável e reindexação FTS5."""
    revisor_limpo = revisor.strip()
    motivo_limpo = motivo.strip()
    if not revisor_limpo:
        raise ValueError('Revisor obrigatório para remover julgado publicado.')
    if len(motivo_limpo) < 5:
        raise ValueError('Informe um motivo editorial com pelo menos 5 caracteres.')

    disp_ident = dispositivo_id.strip()
    julg_ident = julgado_id.strip()
    if not disp_ident or not julg_ident:
        raise ValueError('Dispositivo e julgado são obrigatórios.')

    agora = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()

    with conectar(caminho_banco, somente_leitura=False) as db:
        row = db.execute(
            """
            SELECT
                v.id AS vinculo_id,
                v.dispositivo_id,
                d.secao_id,
                d.slug AS dispositivo_slug,
                d.rotulo_completo AS dispositivo_rotulo,
                v.julgado_id,
                j.titulo AS julgado_titulo,
                v.categoria_stf,
                v.sintese
            FROM vinculos v
            JOIN dispositivos d ON d.id = v.dispositivo_id
            JOIN julgados j ON j.id_canonico = v.julgado_id
            WHERE (v.dispositivo_id = ? OR d.slug = ?)
              AND v.julgado_id = ?
            LIMIT 1
            """,
            (disp_ident, disp_ident, julg_ident),
        ).fetchone()
        if row is None:
            raise LookupError(
                f"Vínculo não encontrado para dispositivo '{disp_ident}' e julgado '{julg_ident}'."
            )

        vinculo_id = int(row['vinculo_id'])
        disp_real = str(row['dispositivo_id'])
        secao_id = str(row['secao_id'])
        disp_slug = str(row['dispositivo_slug'])
        julg_titulo = str(row['julgado_titulo'])

        snapshot = {
            'acao': 'remover_publicado',
            'vinculo_id': vinculo_id,
            'dispositivo_id': disp_real,
            'dispositivo_slug': disp_slug,
            'dispositivo_rotulo': str(row['dispositivo_rotulo']),
            'julgado_id': julg_ident,
            'julgado_titulo': julg_titulo,
            'categoria_stf': str(row['categoria_stf']),
            'sintese': str(row['sintese'] or ''),
        }

        db.execute('DELETE FROM fts_julgados WHERE vinculo_id = ?', (vinculo_id,))
        db.execute('DELETE FROM vinculos WHERE id = ?', (vinculo_id,))

        restantes = int(
            db.execute(
                'SELECT COUNT(*) FROM vinculos WHERE julgado_id = ?',
                (julg_ident,),
            ).fetchone()[0]
        )
        julgado_removido = False
        if restantes == 0:
            db.execute('DELETE FROM fontes_julgado WHERE julgado_id = ?', (julg_ident,))
            db.execute('DELETE FROM julgados WHERE id_canonico = ?', (julg_ident,))
            julgado_removido = True

        _recalcular_contadores_dispositivo_e_secao(db, dispositivo_id=disp_real, secao_id=secao_id)

        chave_aud = f'remocao_manual|{disp_real}|{julg_ident}|{agora}'
        db.execute(
            """
            INSERT OR IGNORE INTO vigilancia_candidatos (
                chave, fonte, processo_chave, dispositivo_id_sugerido,
                precisa_granularidade, prioridade, estado, dados_json,
                coletado_em, atualizado_em
            )
            VALUES (?, 'remocao_manual', ?, ?, 0, 'alta', 'rejeitado', ?, ?, ?)
            """,
            (
                chave_aud,
                julg_ident,
                disp_real,
                json.dumps(snapshot, ensure_ascii=False),
                agora,
                agora,
            ),
        )
        db.execute(
            """
            INSERT INTO vigilancia_revisoes (
                candidato_chave, decisao, dispositivo_id_final,
                revisor, motivo, snapshot_json, realizada_em
            )
            VALUES (?, 'remover_publicado', ?, ?, ?, ?, ?)
            """,
            (
                chave_aud,
                disp_real,
                revisor_limpo,
                motivo_limpo,
                json.dumps(snapshot, ensure_ascii=False),
                agora,
            ),
        )

    return {
        'removido': True,
        'dispositivo_id': disp_real,
        'dispositivo_slug': disp_slug,
        'julgado_id': julg_ident,
        'julgado_titulo': julg_titulo,
        'julgado_orfao_removido': julgado_removido,
        'revisor': revisor_limpo,
        'motivo': motivo_limpo,
        'chave_auditoria': chave_aud,
    }
