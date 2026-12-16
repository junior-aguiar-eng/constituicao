"""Camada 1C — Radar determinístico de desdobramentos (MC -> mérito, Tema RG, ED)."""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..db import conectar
from ..ingestao import _slugificar
from .fila import (
    CandidatoVigilancia,
    ResultadoFonte,
    gerar_chave_candidato,
    gravar_candidatos_e_execucao,
    normalizar_processo_chave,
    obter_ultimo_cursor,
)
from .sentinela_stf import (
    TransporteSTF,
    extrair_documentos_resposta,
    normalizar_documento_stf,
    transporte_http_stf,
)

FONTE_RADAR = 'radar_processos'

RE_CAUTELAR = re.compile(r'\bMC(?:-REF|-AgR|-segundos?|-terceiros?)?\b', re.IGNORECASE)
RE_EMBARGOS = re.compile(r'\b(?:ED|EDv|QO)(?:-segundos?|-terceiros?|-AgR)?\b', re.IGNORECASE)
RE_MODULACAO = re.compile(r'\bmodula[cç][aã]o\b|\befeitos\s+ex\s+nunc\b|\bacolh', re.IGNORECASE)
RE_NUM_TEMA = re.compile(r'\bTema\s+([0-9.]+)', re.IGNORECASE)


def _numero_tema_canonico(tema: str | None) -> str | None:
    if not tema:
        return None
    m = RE_NUM_TEMA.search(str(tema))
    if not m:
        return None
    return re.sub(r'\D+', '', m.group(1)) or None


def _eh_cautelar(titulo: str) -> bool:
    return bool(RE_CAUTELAR.search(titulo))


def _eh_embargos_ou_qo(titulo: str) -> bool:
    return bool(RE_EMBARGOS.search(titulo))


def _carregar_mapa_catalogados(
    caminho_banco: Path | None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Indexa julgados já publicados por `processo_chave` e por número de `Tema RG`."""
    por_processo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    por_tema: dict[str, list[dict[str, Any]]] = defaultdict(list)

    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT
                j.id_canonico,
                j.titulo,
                j.classe,
                j.numero,
                j.tema_rg,
                j.data_julgamento,
                v.dispositivo_id,
                v.categoria_stf
            FROM julgados j
            JOIN vinculos v ON v.julgado_id = j.id_canonico
            """
        ).fetchall()

    for r in rows:
        item = {
            'id_canonico': str(r['id_canonico']),
            'titulo': str(r['titulo']),
            'classe': r['classe'],
            'numero': r['numero'],
            'tema_rg': r['tema_rg'],
            'data_julgamento': r['data_julgamento'],
            'dispositivo_id': str(r['dispositivo_id']),
            'categoria_stf': str(r['categoria_stf']),
        }
        chave_proc = normalizar_processo_chave(r['classe'], r['numero'], str(r['titulo']))
        por_processo[chave_proc].append(item)

        num_tema = _numero_tema_canonico(r['tema_rg'])
        if num_tema:
            por_tema[num_tema].append(item)

    return por_processo, por_tema


def detectar_desdobramentos(
    documentos_recentes: list[dict[str, Any]],
    caminho_banco: Path | None = None,
) -> list[CandidatoVigilancia]:
    """Cruza documentos recém-publicados contra a base publicada e identifica desdobramentos."""
    por_processo, por_tema = _carregar_mapa_catalogados(caminho_banco)
    candidatos: list[CandidatoVigilancia] = []
    chaves_geradas: set[str] = set()

    for bruto in documentos_recentes:
        doc = (
            bruto
            if 'id_stf' in bruto and 'ementa' in bruto and 'data_julgamento' in bruto
            else normalizar_documento_stf(bruto)
        )
        titulo_novo = doc['titulo']
        proc_chave = normalizar_processo_chave(doc['classe'], doc['numero'], titulo_novo)
        julgado_novo_id = _slugificar(titulo_novo)
        data_nova = doc['data_julgamento'] or doc['data_publicacao'] or ''

        # 1. Cruzamento por chave do processo (MC -> mérito ou ED/QO relevante)
        correspondencias = por_processo.get(proc_chave, [])
        disps_mc: dict[str, dict[str, Any]] = {}
        disps_base: dict[str, dict[str, Any]] = {}

        for cat in correspondencias:
            if _eh_cautelar(cat['titulo']):
                disps_mc[cat['dispositivo_id']] = cat
            disps_base[cat['dispositivo_id']] = cat

        # Caso 1A: Mérito julgado após MC catalogada
        if disps_mc and not _eh_cautelar(titulo_novo) and not _eh_embargos_ou_qo(titulo_novo):
            for disp_id, origem in disps_mc.items():
                if (
                    origem['data_julgamento']
                    and data_nova
                    and data_nova < origem['data_julgamento']
                ):
                    continue
                chave = gerar_chave_candidato(
                    FONTE_RADAR, 'merito_apos_mc', proc_chave, disp_id, data_nova or julgado_novo_id
                )
                if chave in chaves_geradas:
                    continue
                chaves_geradas.add(chave)
                candidatos.append(
                    CandidatoVigilancia(
                        chave=chave,
                        fonte=FONTE_RADAR,
                        processo_chave=proc_chave,
                        dispositivo_id_sugerido=disp_id,
                        precisa_granularidade=False,
                        prioridade='alta',
                        julgado_id_esperado=julgado_novo_id,
                        dados={
                            'tipo_evento': 'merito_apos_mc',
                            'categoria_stf': origem['categoria_stf'],
                            'precedente_anterior': {
                                'id_canonico': origem['id_canonico'],
                                'titulo': origem['titulo'],
                                'data_julgamento': origem['data_julgamento'],
                            },
                            'documento': doc,
                        },
                    )
                )

        # Caso 1B: Embargos de Declaração / Questão de Ordem sobre processo já catalogado
        if disps_base and _eh_embargos_ou_qo(titulo_novo):
            tem_modulacao = bool(RE_MODULACAO.search(doc['ementa']))
            eh_plenario = 'plenário' in (doc['orgao'] or '').lower()
            if tem_modulacao or eh_plenario:
                for disp_id, origem in disps_base.items():
                    chave = gerar_chave_candidato(
                        FONTE_RADAR,
                        'embargos_ou_modulacao',
                        julgado_novo_id,
                        disp_id,
                        data_nova or 'sem-data',
                    )
                    if chave in chaves_geradas:
                        continue
                    chaves_geradas.add(chave)
                    candidatos.append(
                        CandidatoVigilancia(
                            chave=chave,
                            fonte=FONTE_RADAR,
                            processo_chave=proc_chave,
                            dispositivo_id_sugerido=disp_id,
                            precisa_granularidade=False,
                            prioridade='alta' if tem_modulacao else 'media',
                            julgado_id_esperado=julgado_novo_id,
                            dados={
                                'tipo_evento': 'embargos_ou_modulacao',
                                'categoria_stf': origem['categoria_stf'],
                                'indicio_modulacao': tem_modulacao,
                                'precedente_anterior': {
                                    'id_canonico': origem['id_canonico'],
                                    'titulo': origem['titulo'],
                                    'data_julgamento': origem['data_julgamento'],
                                },
                                'documento': doc,
                            },
                        )
                    )

        # Caso 2: Tema RG anteriormente com mérito pendente que recebeu fixação de tese/mérito
        num_tema = _numero_tema_canonico(doc['tema_rg'])
        if num_tema and num_tema in por_tema:
            pendentes = [
                cat
                for cat in por_tema[num_tema]
                if cat['tema_rg'] and 'pendente' in str(cat['tema_rg']).lower()
            ]
            eh_so_reconhecimento_rg = bool(re.search(r'\bRG\b', titulo_novo)) and (
                'mérito julgado' not in doc['ementa'].lower()
                and 'tese' not in doc['ementa'].lower()
            )
            if pendentes and not eh_so_reconhecimento_rg:
                vistos_disp: set[str] = set()
                for origem in pendentes:
                    disp_id = origem['dispositivo_id']
                    if disp_id in vistos_disp:
                        continue
                    vistos_disp.add(disp_id)
                    chave = gerar_chave_candidato(
                        FONTE_RADAR,
                        'tese_rg_fixada',
                        f'tema-{num_tema}',
                        disp_id,
                        data_nova or julgado_novo_id,
                    )
                    if chave in chaves_geradas:
                        continue
                    chaves_geradas.add(chave)
                    candidatos.append(
                        CandidatoVigilancia(
                            chave=chave,
                            fonte=FONTE_RADAR,
                            processo_chave=proc_chave,
                            dispositivo_id_sugerido=disp_id,
                            precisa_granularidade=False,
                            prioridade='alta',
                            julgado_id_esperado=julgado_novo_id,
                            dados={
                                'tipo_evento': 'tese_rg_fixada',
                                'categoria_stf': 'Repercussão geral',
                                'tema_numero': num_tema,
                                'precedente_anterior': {
                                    'id_canonico': origem['id_canonico'],
                                    'titulo': origem['titulo'],
                                    'tema_rg': origem['tema_rg'],
                                },
                                'documento': doc,
                            },
                        )
                    )

    return candidatos


def executar_radar_processos(
    caminho_banco: Path | None = None,
    *,
    documentos_recentes: list[dict[str, Any]] | None = None,
    transporte: TransporteSTF = transporte_http_stf,
    desde: str | None = None,
    tamanho_pagina: int = 50,
) -> ResultadoFonte:
    """Executa o radar sobre documentos já coletados ou consulta incrementalmente a API STF."""
    iniciada_em = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    cursor_anterior = (
        desde if desde is not None else obter_ultimo_cursor(FONTE_RADAR, caminho_banco)
    )

    docs: list[dict[str, Any]]
    if documentos_recentes is not None:
        docs = documentos_recentes
    else:
        must: list[dict[str, Any]] = [
            {'term': {'base': 'acordaos'}},
            {
                'bool': {
                    'should': [
                        {'match_phrase': {'orgao_julgador': 'Tribunal Pleno'}},
                        {'term': {'is_repercussao_geral': True}},
                    ],
                    'minimum_should_match': 1,
                }
            },
        ]
        if cursor_anterior:
            must.append({'range': {'publicacao_data': {'gte': cursor_anterior}}})
        payload = {
            'query': {'bool': {'must': must}},
            'from': 0,
            'size': tamanho_pagina,
            'sort': [{'publicacao_data': {'order': 'asc' if cursor_anterior else 'desc'}}],
        }
        try:
            resposta = transporte(payload)
            brutos, _total = extrair_documentos_resposta(resposta)
            docs = [normalizar_documento_stf(d) for d in brutos]
        except Exception as exc:
            return gravar_candidatos_e_execucao(
                fonte=FONTE_RADAR,
                candidatos=[],
                estado='erro',
                cursor_anterior=cursor_anterior,
                cursor_novo=None,
                coletados=0,
                erro=str(exc),
                caminho_banco=caminho_banco,
                iniciada_em=iniciada_em,
            )

    candidatos = detectar_desdobramentos(docs, caminho_banco=caminho_banco)
    maior_data_pub = cursor_anterior
    for doc in docs:
        pub = doc.get('data_publicacao')
        if pub and (not maior_data_pub or pub > maior_data_pub):
            maior_data_pub = pub

    return gravar_candidatos_e_execucao(
        fonte=FONTE_RADAR,
        candidatos=candidatos,
        estado='ok',
        cursor_anterior=cursor_anterior,
        cursor_novo=maior_data_pub,
        coletados=len(docs),
        caminho_banco=caminho_banco,
        iniciada_em=iniciada_em,
    )
