"""Auxiliares de renderização SSR da linha do tempo e dispositivos."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from flask import request

ACAO_EC_ROTULO: dict[str, str] = {
    'alterado': 'Redação alterada',
    'incluido': 'Dispositivo incluído',
    'revogado': 'Dispositivo revogado',
    'referencia': 'Emenda Constitucional',
}

RE_LEAD_DISPOSITIVO = re.compile(
    r'^(Art\.\s*[0-9A-Z]+[º°]?(?:-[A-Z]+)?\s*[—\u2013-]|'
    r'Parágrafo\s+único\.?\s*[—\u2013-]?|'
    r'(?:\d+\)\s*)?§\s*(?:[0-9]+[º°]?(?:-[A-Z]+)?|[IVX]+)\s*[—\u2013-]?|'
    r'(?:[IVXLCDM]+(?:-[A-Z])?|ii|iii|iv|vi|vii|viii|ix|xi|xii)\s*[—\u2013\-\)]|'
    r'[a-z]\s*[—\u2013\-\)]|'
    r'PREÂMBULO)\s*',
    re.IGNORECASE,
)

SECAO_PADRAO = 'titulo-1'


def _normalizar_ssr(texto: str) -> str:
    return (
        unicodedata.normalize('NFKD', texto)
        .encode('ascii', 'ignore')
        .decode('ascii')
        .lower()
        .strip()
    )


def _data_conferida(divergencia: dict[str, Any]) -> str:
    if divergencia.get('inteiro_teor'):
        return f'inteiro teor {divergencia["inteiro_teor"]}'
    if divergencia.get('outra_citacao'):
        return f'outra citação do STF {divergencia["outra_citacao"]}'
    if divergencia.get('conferencia'):
        return f'conferência no STF {divergencia["conferencia"]}'
    return f'índice STF {divergencia.get("indice_stf") or "—"}'


def _formatar_divergencia_ssr(div: Any) -> str | None:
    if not isinstance(div, dict):
        return None
    partes: list[str] = []
    if isinstance(div.get('julgamento'), dict):
        j = div['julgamento']
        partes.append(
            f'Data de julgamento: captura {j.get("captura") or "—"} vs. {_data_conferida(j)}'
        )
    if isinstance(div.get('publicacao'), dict):
        p = div['publicacao']
        partes.append(f'Publicação: captura {p.get("captura") or "—"} vs. {_data_conferida(p)}')
    if not partes:
        return None
    return f'Divergência registrada na fonte oficial — {" · ".join(partes)}.'


TIPOS_COM_MESA_DE_ESTUDO = frozenset(
    {'preambulo', 'artigo', 'paragrafo', 'inciso', 'alinea', 'item_num'}
)


def _agrupar_timeline_ssr(
    timeline: dict[str, Any] | None,
    julgado_destaque: str | None,
) -> list[dict[str, Any]]:
    """Monta itens ordenados (grupos por ano + marcos de EC) idênticos à espinha do front-end."""
    if not timeline:
        return []
    destaque_norm = _normalizar_ssr(julgado_destaque) if julgado_destaque else ''
    grupos: list[dict[str, Any]] = []
    por_ano: dict[str, dict[str, Any]] = {}
    for j in timeline.get('julgados') or []:
        chave_ano = str(j['ano']) if j.get('ano') else 'S/ data'
        if chave_ano not in por_ano:
            g = {'tipo': 'grupo', 'ano': chave_ano, 'itens': [], 'tem_vinculante': False}
            por_ano[chave_ano] = g
            grupos.append(g)
        item = dict(j)
        item['eh_destaque'] = bool(
            destaque_norm
            and (
                _normalizar_ssr(str(j.get('julgado_id') or '')) == destaque_norm
                or _normalizar_ssr(str(j.get('titulo') or '')) == destaque_norm
            )
        )
        item['divergencia_texto'] = _formatar_divergencia_ssr(j.get('divergencia_data'))
        g = por_ano[chave_ano]
        g['itens'].append(item)
        if j.get('vinculante'):
            g['tem_vinculante'] = True

    marcos_ordenados = sorted(
        timeline.get('marcos_emenda') or [],
        key=lambda m: int(m.get('ano') or 0),
        reverse=True,
    )
    marcos_inseridos: set[str] = set()
    itens_eixo: list[dict[str, Any]] = []

    def _adicionar_marco(m: dict[str, Any]) -> None:
        rot = str(m.get('rotulo') or '')
        if not rot or rot in marcos_inseridos:
            return
        marcos_inseridos.add(rot)
        acao = str(m.get('acao') or 'referencia')
        itens_eixo.append(
            {
                'tipo': 'marco_ec',
                'rotulo': rot,
                'detalhe': ACAO_EC_ROTULO.get(acao, 'Emenda Constitucional'),
                'texto_original': str(m.get('texto_original') or rot),
            }
        )

    anos_num = [int(g['ano']) for g in grupos if g['ano'].isdigit()]
    min_ano_vis = min(anos_num) if anos_num else None

    for idx_g, grupo in enumerate(grupos):
        ano_atual = int(grupo['ano']) if grupo['ano'].isdigit() else None
        ano_ant = (
            int(grupos[idx_g - 1]['ano'])
            if idx_g > 0 and grupos[idx_g - 1]['ano'].isdigit()
            else None
        )
        if ano_atual is not None and ano_ant is not None:
            for m in marcos_ordenados:
                ano_m = int(m.get('ano') or 0)
                if ano_ant >= ano_m > ano_atual:
                    _adicionar_marco(m)
        itens_eixo.append(grupo)

    if min_ano_vis is not None:
        for m in marcos_ordenados:
            if int(m.get('ano') or 0) <= min_ano_vis:
                _adicionar_marco(m)

    return itens_eixo


def _partir_texto_dispositivo(texto: str, tipo_no: str) -> tuple[str, str]:
    """Separa o marcador inicial em negrito (`Art. 5º —`, `§ 1º —`, `I —`) do corpo."""
    if tipo_no in {'titulo', 'adct', 'capitulo', 'secao', 'subsecao'}:
        return '', texto
    m = RE_LEAD_DISPOSITIVO.match(texto)
    if not m:
        return '', texto
    return m.group(0), texto[m.end() :]


def _parse_int_param(nome: str, padrao: int, *, minimo: int, maximo: int) -> int:
    bruto = request.args.get(nome)
    if bruto is None or bruto == '':
        return padrao
    try:
        valor = int(bruto)
    except ValueError as exc:
        raise ValueError(f"Parâmetro '{nome}' deve ser um número inteiro.") from exc
    if valor < minimo or valor > maximo:
        raise ValueError(f"Parâmetro '{nome}' deve estar entre {minimo} e {maximo}.")
    return valor
