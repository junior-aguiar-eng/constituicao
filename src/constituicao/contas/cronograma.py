"""Cronograma do edital: metas por dia e por semana até a prova (ADR-0016).

Nada aqui é gravado. O plano sai da trilha, das datas de conclusão e do dia de hoje, e por isso se
refaz sozinho quando a pessoa atrasa, adianta ou muda a data da prova.
"""

from __future__ import annotations

import datetime as dt
import itertools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .modelos import (
    ATIVIDADES_ESTUDO,
    Estudado,
    RegistroEstudoDiario,
    SessaoEstudo,
    TrilhaEdital,
    data_hoje_iso,
    parse_iso_utc,
)

DIAS_CURTOS = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')
DIAS_LONGOS = ('segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo')
MESES = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')
LIMITE_SEMANAS = 60
_SUBDIVISAO = re.compile(r'-(?:inc|par|al)-')
_UM_DIA = dt.timedelta(days=1)


def dia_local(instante_iso: str) -> str:
    """Dia de Brasília do instante; vazio, que ordena antes de tudo, quando não há data."""
    instante = parse_iso_utc(instante_iso)
    return data_hoje_iso(instante) if instante else ''


def data_br(data_iso: str) -> str:
    return '/'.join(reversed(data_iso.split('-'))) if data_iso else ''


def segunda_da_semana(dia: dt.date) -> dt.date:
    return dia - dt.timedelta(days=dia.weekday())


def periodo_semana(segunda: dt.date) -> str:
    domingo = segunda + dt.timedelta(days=6)
    if segunda.month == domingo.month:
        return f'{segunda.day} a {domingo.day} {MESES[domingo.month - 1]}'
    return f'{segunda.day} {MESES[segunda.month - 1]} a {domingo.day} {MESES[domingo.month - 1]}'


def duracao(minutos: int) -> str:
    horas, resto = divmod(max(0, int(minutos)), 60)
    if not horas:
        return f'{resto} min'
    return f'{horas}h{resto:02d}' if resto else f'{horas}h'


def listar_metas(trilha: TrilhaEdital) -> list[dict[str, Any]]:
    """Metas na ordem do edital: cada dispositivo uma vez e cada assunto sem artigo."""
    metas: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for i, item in enumerate(trilha.itens):
        for j, assunto in enumerate(item['assuntos']):
            base = {'item': i, 'posicao': f'{i}.{j}', 'assunto': assunto['texto']}
            if not assunto['dispositivos']:
                metas.append(base | {'id': f't:{i}.{j}', 'slug': None})
            for slug in assunto['dispositivos']:
                if slug not in vistos:
                    vistos.add(slug)
                    metas.append(base | {'id': slug, 'slug': slug})
    return metas


def _dias_de_estudo(trilha: TrilhaEdital, de: dt.date) -> list[dt.date]:
    """Dias da semana escolhidos, de `de` até a véspera, sem a reta final de revisão."""
    if not trilha.data_prova:
        return []
    prova = dt.date.fromisoformat(trilha.data_prova)
    fim = prova - dt.timedelta(weeks=trilha.semanas_revisao)
    for limite in (fim, prova):
        dias = [
            de + dt.timedelta(days=n)
            for n in range((limite - de).days)
            if (de + dt.timedelta(days=n)).weekday() in trilha.dias_semana
        ]
        if dias:
            return dias
    # Só restam dias que a pessoa não reservou: valem todos, para não sumir com o que falta.
    return [de + dt.timedelta(days=n) for n in range((prova - de).days)]


def _meta_da_semana(
    trilha: TrilhaEdital, datas: Mapping[str, str], total: int, de: dt.date, meta_diaria: int
) -> int:
    """Metas previstas para a semana de `de`, com o que faltava naquele dia."""
    fim = segunda_da_semana(de) + dt.timedelta(days=7)
    faltavam = total - sum(1 for d in datas.values() if d < de.isoformat())
    if not trilha.data_prova:
        n = sum(
            1 for k in range((fim - de).days) if (de + k * _UM_DIA).weekday() in trilha.dias_semana
        )
        return min(faltavam, n * meta_diaria)
    dias = _dias_de_estudo(trilha, de)
    na_semana = sum(1 for d in dias if d < fim)
    return -(-faltavam * na_semana // len(dias)) if dias else 0


def resumir_trilha(
    trilha: TrilhaEdital,
    estudados: Sequence[Estudado],
    hoje_iso: str,
    *,
    meta_diaria: int,
    sessoes: Sequence[SessaoEstudo] = (),
) -> dict[str, Any]:
    """Progresso, metas de hoje, semana e semanas seguintes.

    Marcar o artigo conclui também os incisos e parágrafos dele.
    """
    hoje = dt.date.fromisoformat(hoje_iso)
    metas = listar_metas(trilha)
    marcados = {e.dispositivo_slug: dia_local(e.estudado_em) for e in estudados}
    datas: dict[str, str] = {}
    for meta in metas:
        slug = meta['slug']
        if slug is None:
            if meta['posicao'] in trilha.teoria_concluida:
                datas[meta['id']] = dia_local(trilha.teoria_concluida[meta['posicao']])
            continue
        for alvo in (slug, _SUBDIVISAO.split(slug, maxsplit=1)[0]):
            if alvo in marcados:
                datas[slug] = marcados[alvo]
                break
    faltam = [m for m in metas if m['id'] not in datas]
    feitas_hoje = [m for m in metas if datas.get(m['id']) == hoje_iso]

    prova = dt.date.fromisoformat(trilha.data_prova) if trilha.data_prova else None
    dias_para_prova = (prova - hoje).days if prova else None
    encerrada = dias_para_prova is not None and dias_para_prova <= 0

    # Agenda do que falta. A cota de hoje conta o que já foi feito hoje, para não crescer nem
    # encolher enquanto a pessoa estuda.
    agenda: dict[dt.date, list[dict[str, Any]]] = {}
    cota = 0
    if not encerrada and prova:
        # Mesma conta de `_meta_da_semana`: o corte acumulado de cada dia, menos o que já foi feito.
        dias = _dias_de_estudo(trilha, hoje)
        feitas = len(feitas_hoje) if dias[0] == hoje else 0
        total = len(faltam) + feitas
        cortes = [-(-total * k // len(dias)) for k in range(len(dias) + 1)]
        # Quem adiantou não recebe meta além da semana: o resto fica para as próximas.
        segunda = segunda_da_semana(hoje)
        inicio = _inicio_na_semana(trilha, segunda)
        proxima = segunda + 7 * _UM_DIA
        nesta = sum(1 for d in dias if d < proxima)
        sobra = max(
            0,
            _meta_da_semana(trilha, datas, len(metas), inicio, meta_diaria)
            - _feitas_entre(datas, inicio, hoje),
        )
        if 0 < nesta < len(dias) and cortes[nesta] > sobra:
            depois = len(dias) - nesta
            resto = total - sobra
            cortes = [-(-sobra * k // nesta) for k in range(nesta + 1)] + [
                sobra - (-resto * k // depois) for k in range(1, depois + 1)
            ]
        if dias[0] == hoje:
            cota = cortes[1]
        for dia, (de, ate) in zip(dias, itertools.pairwise(cortes), strict=True):
            if parte := faltam[max(0, de - feitas) : max(0, ate - feitas)]:
                agenda[dia] = parte
    elif not encerrada:
        resto, dia = list(faltam), hoje
        while resto and (dia - hoje).days < LIMITE_SEMANAS * 7:
            if dia.weekday() in trilha.dias_semana:
                n = meta_diaria
                if dia == hoje:
                    cota = meta_diaria
                    n = max(0, cota - len(feitas_hoje))
                agenda[dia], resto = resto[:n], resto[n:]
            dia += _UM_DIA
    if not faltam and not feitas_hoje:
        cota = 0
    pendentes_hoje = agenda.get(hoje, [])

    resumo = {
        'id': trilha.id,
        'titulo': trilha.titulo,
        'total': len(metas),
        'concluidos': set(datas),
        'faltam': len(faltam),
        'percentual': int(len(datas) * 100 / len(metas)) if metas else 0,
        'dias_para_prova': dias_para_prova,
        'data_prova_br': data_br(trilha.data_prova),
        'cota_hoje': cota,
        'feitos_hoje': len(feitas_hoje),
        'pendentes_hoje': len(pendentes_hoje),
        'proximo': next(
            (m['slug'] for m in [*pendentes_hoje, *faltam] if m['slug']),
            None,
        ),
        'metas_hoje': [m | {'feita': False} for m in pendentes_hoje]
        + [m | {'feita': True} for m in feitas_hoje],
        'dia_livre': not encerrada and hoje.weekday() not in trilha.dias_semana,
    }
    resumo['semana'] = _montar_semana(trilha, metas, datas, agenda, hoje, meta_diaria, encerrada)
    resumo['semanas'] = _montar_semanas(trilha, metas, datas, agenda, hoje, meta_diaria, encerrada)
    resumo['itens'] = _montar_itens(trilha, metas, datas, sessoes)
    return resumo


def _agrupar(metas: Sequence[dict[str, Any]], *, feita: bool) -> list[dict[str, Any]]:
    grupos: list[dict[str, Any]] = []
    for meta in metas:
        if not grupos or grupos[-1]['posicao'] != meta['posicao']:
            grupos.append({'posicao': meta['posicao'], 'assunto': meta['assunto'], 'metas': []})
        grupos[-1]['metas'].append(meta | {'feita': feita})
    return grupos


def _inicio_na_semana(trilha: TrilhaEdital, segunda: dt.date) -> dt.date:
    """Trilha criada no meio da semana começa a contar no dia em que nasceu."""
    criada = dt.date.fromisoformat(dia_local(trilha.criado_em) or segunda.isoformat())
    return criada if segunda < criada < segunda + dt.timedelta(days=7) else segunda


def _feitas_entre(datas: Mapping[str, str], de: dt.date, ate: dt.date) -> int:
    return sum(1 for d in datas.values() if de.isoformat() <= d < ate.isoformat())


def _montar_semana(
    trilha: TrilhaEdital,
    metas: Sequence[dict[str, Any]],
    datas: Mapping[str, str],
    agenda: Mapping[dt.date, list[dict[str, Any]]],
    hoje: dt.date,
    meta_diaria: int,
    encerrada: bool,
) -> dict[str, Any]:
    segunda = segunda_da_semana(hoje)
    inicio = _inicio_na_semana(trilha, segunda)
    fim = segunda + dt.timedelta(days=7)
    dias = []
    for n in range(7):
        dia = segunda + dt.timedelta(days=n)
        feitas = [m for m in metas if datas.get(m['id']) == dia.isoformat()]
        pendentes = agenda.get(dia, [])
        dias.append(
            {
                'data': dia.isoformat(),
                'rotulo': DIAS_CURTOS[n],
                'nome': DIAS_LONGOS[n],
                'numero': dia.day,
                'quando': 'hoje' if dia == hoje else 'passado' if dia < hoje else 'futuro',
                'livre': n not in trilha.dias_semana,
                'prova': dia.isoformat() == trilha.data_prova,
                'feitas': len(feitas),
                'pendentes': len(pendentes),
                'grupos': _agrupar(feitas, feita=True) + _agrupar(pendentes, feita=False),
            }
        )
    meta = 0 if encerrada else _meta_da_semana(trilha, datas, len(metas), inicio, meta_diaria)
    feitas = _feitas_entre(datas, inicio, fim)
    # Ritmo: o esperado até ontem, na mesma proporção dos dias de estudo da semana.
    uteis = [
        d
        for k in range((fim - inicio).days)
        if (d := inicio + k * _UM_DIA).weekday() in trilha.dias_semana
    ]
    passados = sum(1 for d in uteis if d < hoje)
    esperado = meta * passados // len(uteis) if uteis else 0
    return {
        'periodo': periodo_semana(segunda),
        'dias': dias,
        'meta': meta,
        'feitas': feitas,
        'percentual': min(100, feitas * 100 // meta) if meta else (100 if feitas else 0),
        'atraso': max(0, esperado - feitas),
        'dias_estudo': len(trilha.dias_semana),
        'revisao': _em_revisao(trilha, hoje),
    }


def _em_revisao(trilha: TrilhaEdital, dia: dt.date) -> bool:
    if not trilha.data_prova or not trilha.semanas_revisao:
        return False
    prova = dt.date.fromisoformat(trilha.data_prova)
    return prova - dt.timedelta(weeks=trilha.semanas_revisao) <= dia < prova


def _montar_semanas(
    trilha: TrilhaEdital,
    metas: Sequence[dict[str, Any]],
    datas: Mapping[str, str],
    agenda: Mapping[dt.date, list[dict[str, Any]]],
    hoje: dt.date,
    meta_diaria: int,
    encerrada: bool,
) -> list[dict[str, Any]]:
    """Semanas da criação da trilha até a prova, no máximo LIMITE_SEMANAS depois desta."""
    por_semana: dict[dt.date, list[dict[str, Any]]] = {}
    for dia in sorted(agenda):
        por_semana.setdefault(segunda_da_semana(dia), []).extend(agenda[dia])
    atual = segunda_da_semana(hoje)
    criada = dt.date.fromisoformat(dia_local(trilha.criado_em) or hoje.isoformat())
    primeira = min(segunda_da_semana(criada), atual)
    if trilha.data_prova:
        ultima = segunda_da_semana(dt.date.fromisoformat(trilha.data_prova))
    else:
        ultima = segunda_da_semana(max(agenda, default=hoje))
    ultima = min(ultima, atual + dt.timedelta(weeks=LIMITE_SEMANAS))
    semanas = []
    segunda, numero = primeira, 1
    while segunda <= ultima:
        fim = segunda + dt.timedelta(days=7)
        inicio = _inicio_na_semana(trilha, segunda)
        previstas = por_semana.get(segunda, [])
        feitas = _feitas_entre(datas, inicio, fim)
        if segunda > atual:
            quando, meta = 'futura', len(previstas)
        else:
            quando = 'atual' if segunda == atual else 'passada'
            meta = (
                0
                if encerrada and quando == 'atual'
                else _meta_da_semana(trilha, datas, len(metas), inicio, meta_diaria)
            )
        # O que foi feito e, desta semana em diante, o que está previsto.
        tocadas = [
            m for m in metas if inicio.isoformat() <= datas.get(m['id'], '') < fim.isoformat()
        ] + previstas
        semanas.append(
            {
                'numero': numero,
                'periodo': periodo_semana(segunda),
                'quando': quando,
                'meta': meta,
                'feitas': feitas,
                'percentual': min(100, feitas * 100 // meta) if meta else 0,
                'itens': sorted({m['item'] for m in tocadas}),
                'revisao': not previstas and _em_revisao(trilha, max(segunda, hoje)),
                'prova': bool(trilha.data_prova)
                and segunda <= dt.date.fromisoformat(trilha.data_prova) < fim,
            }
        )
        segunda, numero = fim, numero + 1
    return semanas


def _montar_itens(
    trilha: TrilhaEdital,
    metas: Sequence[dict[str, Any]],
    datas: Mapping[str, str],
    sessoes: Sequence[SessaoEstudo],
) -> list[dict[str, Any]]:
    """Feito, pendente e tempo por item do edital."""
    item_da_meta = {m['id']: m['item'] for m in metas}
    segundos: dict[int, int] = {}
    for sessao in sessoes:
        # Assunto sem artigo só vale na trilha em que foi estudado; dispositivo vale em qualquer.
        if sessao.meta.startswith('t:') and sessao.trilha_id != trilha.id:
            continue
        indice = item_da_meta.get(sessao.meta)
        if indice is not None:
            segundos[indice] = segundos.get(indice, 0) + sessao.segundos
    itens = []
    for i, item in enumerate(trilha.itens):
        ids = [m['id'] for m in metas if m['item'] == i]
        feitas = sum(1 for m in ids if m in datas)
        itens.append(
            {
                'indice': i,
                'numero': item.get('numero') or '',
                'titulo': item['assuntos'][0]['texto'] if item['assuntos'] else '',
                'total': len(ids),
                'feitas': feitas,
                'percentual': feitas * 100 // len(ids) if ids else 100,
                'tempo': duracao(segundos[i] // 60) if segundos.get(i, 0) >= 60 else '',
            }
        )
    return itens


def escolher_trilha_do_dia(resumos: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Trilha que entra no plano de hoje: a da prova mais próxima; sem data, a mais recente."""
    ativas = [
        r
        for r in resumos
        if r['total'] and (r['dias_para_prova'] is None or r['dias_para_prova'] > 0)
    ]
    com_data = [r for r in ativas if r['dias_para_prova'] is not None]
    if com_data:
        return min(com_data, key=lambda r: r['dias_para_prova'])
    return ativas[0] if ativas else None


def resumir_semana_estudo(
    registros: Sequence[RegistroEstudoDiario],
    sessoes: Sequence[SessaoEstudo],
    hoje_iso: str,
    *,
    meta_diaria_minutos: int,
    dias_semana: Sequence[int] = tuple(range(7)),
    trilha: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Tempo da semana, de segunda a domingo, por dia e por atividade."""
    hoje = dt.date.fromisoformat(hoje_iso)
    segunda = segunda_da_semana(hoje)
    por_data = {r.data: r for r in registros}
    metas_dia = {d['data']: d for d in trilha['semana']['dias']} if trilha else {}
    dias = []
    segundos_semana = 0
    for n in range(7):
        dia = segunda + dt.timedelta(days=n)
        registro = por_data.get(dia.isoformat())
        segundos = registro.segundos_estudados if registro else 0
        segundos_semana += segundos
        minutos = segundos // 60
        meta_dia = metas_dia.get(dia.isoformat())
        dias.append(
            {
                'rotulo': DIAS_CURTOS[n],
                'nome': DIAS_LONGOS[n],
                'numero': dia.day,
                'quando': 'hoje' if dia == hoje else 'passado' if dia < hoje else 'futuro',
                'livre': n not in dias_semana,
                'minutos': minutos,
                'tempo': f'{minutos // 60}h{minutos % 60:02d}',
                'feitas': (
                    meta_dia['feitas']
                    if meta_dia
                    else registro.dispositivos_estudados
                    if registro
                    else 0
                ),
                'pendentes': meta_dia['pendentes'] if meta_dia else 0,
            }
        )
    # A barra cheia é o maior dia, ou a meta diária quando nenhum dia passou dela.
    escala = max(meta_diaria_minutos, *(d['minutos'] for d in dias))
    for dia in dias:
        dia['percentual'] = dia['minutos'] * 100 // escala
    da_semana = [s for s in sessoes if s.data >= segunda.isoformat()]
    por_atividade: dict[str, int] = {}
    for sessao in da_semana:
        por_atividade[sessao.atividade] = por_atividade.get(sessao.atividade, 0) + sessao.segundos
    # Tempo gravado antes desta versão, ou sem detalhe, continua somando no total.
    sem_detalhe = segundos_semana - sum(por_atividade.values())
    atividades = [
        {'rotulo': ATIVIDADES_ESTUDO[k], 'segundos': v}
        for k, v in sorted(por_atividade.items(), key=lambda par: -par[1])
    ]
    if sem_detalhe >= 60:
        atividades.append({'rotulo': 'Sem detalhe', 'segundos': sem_detalhe})
    maior = max((a['segundos'] for a in atividades), default=0)
    for atividade in atividades:
        atividade['tempo'] = duracao(atividade['segundos'] // 60)
        atividade['percentual'] = atividade['segundos'] * 100 // maior if maior else 0
    minutos_semana = segundos_semana // 60
    meta_semana = meta_diaria_minutos * len(dias_semana)
    return {
        'periodo': periodo_semana(segunda),
        'dias': dias,
        'minutos': minutos_semana,
        'tempo': duracao(minutos_semana),
        'meta_tempo': duracao(meta_semana),
        'percentual': min(100, minutos_semana * 100 // meta_semana) if meta_semana else 0,
        'atividades': atividades,
    }
