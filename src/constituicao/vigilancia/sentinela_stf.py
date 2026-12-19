"""Camada 1A — Coletor incremental determinístico da API de jurisprudência do STF."""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..db import conectar
from ..ingestao import _slugificar
from .fila import (
    CandidatoVigilancia,
    ResultadoFonte,
    extrair_referencias_cf,
    gerar_chave_candidato,
    gravar_candidatos_e_execucao,
    normalizar_processo_chave,
    obter_ultimo_cursor,
    resolver_dispositivo_cf,
)

FONTE_SENTINELA = 'sentinela_stf'
STF_API_SEARCH_URL = 'https://jurisprudencia.stf.jus.br/api/search/search'

CLASSES_CONTROLE_CONCENTRADO: frozenset[str] = frozenset({'ADI', 'ADC', 'ADPF', 'ADO'})
CLASSES_SUMULA_VINCULANTE: frozenset[str] = frozenset({'SV', 'PSV'})

TransporteSTF = Callable[[dict[str, Any]], dict[str, Any]]


class TransporteSTFError(RuntimeError):
    """Erro de rede, HTTP ou payload inesperado na consulta ao STF."""


def transporte_http_stf(
    payload: dict[str, Any],
    *,
    url: str = STF_API_SEARCH_URL,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Transporte HTTP padrão (stdlib) para a API pública de jurisprudência do STF."""
    corpo = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=corpo,
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'constituicao-e-o-supremo/0.1 (projeto-independente-dados-publicos)',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            bruto = resp.read().decode('utf-8')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TransporteSTFError(f'Falha de comunicação com a API do STF: {exc}') from exc

    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError as exc:
        raise TransporteSTFError(f'Resposta JSON inválida da API do STF: {exc}') from exc
    if not isinstance(dados, dict):
        raise TransporteSTFError('Resposta inesperada da API do STF (esperava objeto JSON).')
    return dados


def montar_consulta_stf(
    *,
    desde: str | None,
    pagina: int,
    tamanho_pagina: int,
) -> dict[str, Any]:
    """Constrói payload Elasticsearch DSL determinístico com filtro rígido para CF-1988."""
    must: list[dict[str, Any]] = [
        {'term': {'base': 'acordaos'}},
        {'match_phrase': {'documental_legislacao_citada_texto': 'CF-1988'}},
    ]
    if desde:
        must.append({'range': {'publicacao_data': {'gte': desde}}})
    return {
        'query': {'bool': {'must': must}},
        'from': max(0, (pagina - 1) * tamanho_pagina),
        'size': tamanho_pagina,
        # O STF publica até ~120 acórdãos na mesma data. Sem desempate, a ordem dentro da
        # data muda entre páginas e a paginação repete ou omite documentos.
        'sort': [
            {'publicacao_data': {'order': 'asc' if desde else 'desc'}},
            {'id': {'order': 'asc'}},
        ],
    }


def _extrair_hits_es(bloco_hits: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    hits = bloco_hits.get('hits') or []
    total_raw = bloco_hits.get('total', len(hits))
    total = (
        int(total_raw.get('value', len(hits))) if isinstance(total_raw, dict) else int(total_raw)
    )
    docs = [h.get('_source', h) for h in hits if isinstance(h, dict)]
    return docs, total


def extrair_documentos_resposta(resposta: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Extrai lista de documentos e total de hits de respostas da API do STF."""
    result = resposta.get('result')
    if isinstance(result, dict) and isinstance(result.get('hits'), dict):
        return _extrair_hits_es(result['hits'])
    if 'hits' in resposta and isinstance(resposta['hits'], dict):
        return _extrair_hits_es(resposta['hits'])
    if isinstance(result, list):
        docs = [d for d in result if isinstance(d, dict)]
        total = int(resposta.get('total', len(docs)))
        return docs, total
    if 'documentos' in resposta and isinstance(resposta['documentos'], list):
        docs = [d for d in resposta['documentos'] if isinstance(d, dict)]
        total = int(resposta.get('total', len(docs)))
        return docs, total
    raise TransporteSTFError('Estrutura de resposta da API do STF não reconhecida.')


def _normalizar_data_iso(valor: str | None) -> str | None:
    if not valor:
        return None
    s = str(valor).strip()
    m_iso = re.match(r'^(\d{4})-(\d{2})-(\d{2})', s)
    if m_iso:
        return f'{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}'
    m_br = re.match(r'^(\d{2})[/-](\d{2})[/-](\d{4})', s)
    if m_br:
        return f'{m_br.group(3)}-{m_br.group(2)}-{m_br.group(1)}'
    return None


def _classificar_prioridade_e_categoria(doc: dict[str, Any]) -> tuple[str, str]:
    """Classifica prioridade editorial (`alta`/`media`/`baixa`) e categoria STF determinística."""
    classe = (
        str(doc.get('classe') or doc.get('processo_classe_processual_unificada_extenso') or '')
        .upper()
        .strip()
    )
    titulo = str(doc.get('titulo') or doc.get('processo_numero_unico') or '').strip()
    orgao = str(doc.get('orgao_julgador') or doc.get('orgao') or '').strip()
    tema_rg = doc.get('tema_rg') or doc.get('repercussao_geral_tema')
    is_rg = bool(tema_rg or doc.get('is_repercussao_geral') or re.search(r'\bRG\b', titulo))

    if classe in CLASSES_SUMULA_VINCULANTE or 'súmula vinculante' in titulo.lower():
        return 'alta', 'Súmula vinculante'
    if classe in CLASSES_CONTROLE_CONCENTRADO or re.match(r'^(?:ADI|ADC|ADPF|ADO)\b', titulo):
        return 'alta', 'Controle concentrado de constitucionalidade'
    if is_rg:
        return 'alta', 'Repercussão geral'
    if 'plenário' in orgao.lower() or 'tribunal pleno' in orgao.lower():
        return 'alta', 'Julgados correlatos'
    if 'turma' in orgao.lower():
        return 'media', 'Julgados correlatos'
    return 'baixa', 'Julgados correlatos'


def normalizar_documento_stf(doc: dict[str, Any]) -> dict[str, Any]:
    """Padroniza os campos de um documento devolvido pela API do STF."""
    classe = str(
        doc.get('classe') or doc.get('processo_classe_processual_unificada_classe_sigla') or ''
    ).strip()
    numero = str(doc.get('numero') or doc.get('processo_numero') or '').strip()
    titulo = str(doc.get('titulo') or '').strip()
    if not titulo and classe and numero:
        titulo = f'{classe} {numero}'
    elif not classe and titulo:
        m = re.match(r'^([A-Za-z]+)\s+([0-9.]+)', titulo)
        if m:
            classe = m.group(1).upper()
            numero = m.group(2).replace('.', '')

    data_julg = _normalizar_data_iso(doc.get('julgamento_data') or doc.get('data_julgamento'))
    data_pub = _normalizar_data_iso(doc.get('publicacao_data') or doc.get('data_publicacao'))
    tema_rg = doc.get('tema_rg') or doc.get('repercussao_geral_tema')
    tema_fmt = (
        f'Tema {tema_rg}'
        if tema_rg and not str(tema_rg).lower().startswith('tema')
        else (str(tema_rg) if tema_rg else None)
    )

    url = str(
        doc.get('url')
        or doc.get('inteiro_teor_url')
        or doc.get('acompanhamento_processual_url')
        or ''
    ).strip()
    if not url and doc.get('id'):
        url = f'https://jurisprudencia.stf.jus.br/pages/search/{doc["id"]}/false'

    leg_raw = doc.get('documental_legislacao_citada_texto') or doc.get('legislacao_citada_texto')
    if isinstance(leg_raw, list):
        leg_texto: str | list[str] = [str(item) for item in leg_raw if item]
    else:
        leg_texto = str(leg_raw or '')

    return {
        'id_stf': str(doc.get('id') or '').strip() or None,
        'titulo': titulo or 'Decisão STF',
        'classe': classe or None,
        'numero': re.sub(r'\D+', '', numero) or None,
        'orgao': str(doc.get('orgao_julgador') or doc.get('orgao') or '').strip() or None,
        'relator': str(doc.get('relator') or doc.get('relator_processo_nome') or '').strip()
        or None,
        'data_julgamento': data_julg,
        'data_publicacao': data_pub,
        'tema_rg': tema_fmt,
        'ementa': str(
            doc.get('ementa')
            or doc.get('ementa_texto')
            or doc.get('documental_tese_tema_texto')
            or ''
        ).strip(),
        'legislacao_citada_texto': leg_texto,
        'url': url or None,
    }


def executar_sentinela_stf(
    caminho_banco: Path | None = None,
    *,
    transporte: TransporteSTF = transporte_http_stf,
    desde: str | None = None,
    max_paginas: int = 5,
    tamanho_pagina: int = 25,
) -> tuple[ResultadoFonte, list[dict[str, Any]]]:
    """Executa coleta incremental paginada no STF e enfileira candidatos determinísticos.

    Retorna `(ResultadoFonte, documentos_normalizados)` para reaproveitamento pelo radar.
    """
    iniciada_em = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    cursor_anterior = (
        desde if desde is not None else obter_ultimo_cursor(FONTE_SENTINELA, caminho_banco)
    )

    docs_coletados: list[dict[str, Any]] = []
    erro_msg: str | None = None
    paginas_ok = 0
    orcamento_esgotado = False

    for pagina in range(1, max_paginas + 1):
        consulta = montar_consulta_stf(
            desde=cursor_anterior,
            pagina=pagina,
            tamanho_pagina=tamanho_pagina,
        )
        try:
            resposta = transporte(consulta)
            lote, total = extrair_documentos_resposta(resposta)
        except Exception as exc:
            erro_msg = str(exc)
            break

        paginas_ok += 1
        docs_coletados.extend(normalizar_documento_stf(d) for d in lote)
        if not lote or len(lote) < tamanho_pagina or (pagina * tamanho_pagina) >= total:
            break
    else:
        orcamento_esgotado = True

    if paginas_ok == 0 and erro_msg is not None:
        res = gravar_candidatos_e_execucao(
            fonte=FONTE_SENTINELA,
            candidatos=[],
            estado='erro',
            cursor_anterior=cursor_anterior,
            cursor_novo=None,
            coletados=0,
            erro=erro_msg,
            caminho_banco=caminho_banco,
            iniciada_em=iniciada_em,
        )
        return res, []

    estado = 'parcial' if erro_msg else 'ok'
    candidatos: list[CandidatoVigilancia] = []
    maior_data_pub = cursor_anterior

    with conectar(caminho_banco, somente_leitura=True) as db:
        for doc in docs_coletados:
            if doc['data_publicacao'] and (
                not maior_data_pub or doc['data_publicacao'] > maior_data_pub
            ):
                maior_data_pub = doc['data_publicacao']

            refs = extrair_referencias_cf(doc['legislacao_citada_texto'])
            if not refs:
                continue

            prioridade, categoria_stf = _classificar_prioridade_e_categoria(doc)
            proc_chave = normalizar_processo_chave(doc['classe'], doc['numero'], doc['titulo'])
            julgado_esperado = _slugificar(doc['titulo'])

            for ref in refs:
                disp_id, precisa_gran = resolver_dispositivo_cf(db, ref)
                if disp_id is None:
                    continue
                chave = gerar_chave_candidato(
                    FONTE_SENTINELA,
                    doc['id_stf'] or julgado_esperado,
                    disp_id,
                    doc['data_julgamento'] or doc['data_publicacao'] or 'sem-data',
                )
                candidatos.append(
                    CandidatoVigilancia(
                        chave=chave,
                        fonte=FONTE_SENTINELA,
                        processo_chave=proc_chave,
                        dispositivo_id_sugerido=disp_id,
                        precisa_granularidade=precisa_gran,
                        prioridade=prioridade,
                        julgado_id_esperado=julgado_esperado,
                        dados={
                            'tipo_evento': 'novo_acordao_stf',
                            'categoria_stf': categoria_stf,
                            'referencia_cf': ref.texto_bruto,
                            'documento': doc,
                        },
                    )
                )

    if orcamento_esgotado and cursor_anterior and maior_data_pub == cursor_anterior:
        # A próxima execução repetiria as mesmas páginas. Sinalizar em vez de travar em silêncio.
        estado = 'parcial'
        erro_msg = (
            f'Cursor {cursor_anterior} não avançou: a data tem mais de '
            f'{max_paginas * tamanho_pagina} acórdãos. Aumente max_paginas nesta execução.'
        )

    res = gravar_candidatos_e_execucao(
        fonte=FONTE_SENTINELA,
        candidatos=candidatos,
        estado=estado,
        cursor_anterior=cursor_anterior,
        cursor_novo=maior_data_pub,
        coletados=len(docs_coletados),
        erro=erro_msg,
        caminho_banco=caminho_banco,
        iniciada_em=iniciada_em,
    )
    return res, docs_coletados
