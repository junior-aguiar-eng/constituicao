"""Coleta fora do servidor web. Somente fatos públicos, sem partes, votos ou ementas."""

import json
import logging
import time
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ..vigilancia.sentinela_stf import (
    TransporteSTFError,
    extrair_documentos_resposta,
    transporte_http_stf,
)
from . import PDF_STF, carregar
from .semana import arquivar, artigos_cf

LOG = logging.getLogger(__name__)
FALHAS = (OSError, HTTPException, TransporteSTFError, KeyError, ValueError, TypeError, IndexError)
# Incidentes destacados pelo STF em 18/12/2026. As datas vêm sempre do serviço de votação.
DESTAQUES = {7706603, 7752871, 7507953}
URL_VOTOS = 'https://sistemas.stf.jus.br/repgeral/votacao?'


def _votacao(chave, numero):
    time.sleep(1)
    req = Request(
        f'{URL_VOTOS}{chave}={numero}',
        headers={
            'User-Agent': 'constituicao-e-o-supremo/0.2 (projeto-independente-dados-publicos)'
        },
    )
    with urlopen(req, timeout=15) as r:
        if r.headers.get_content_type() != 'application/json':
            raise ValueError('Resposta de votação inválida')
        dados = json.load(r)
        if not isinstance(dados, list):
            raise ValueError('Lista de votação inválida')
        return dados


def _buscar(transporte, filtros, ordem, limite):
    res = transporte({'query': {'bool': {'must': filtros}}, 'size': limite, 'sort': ordem})
    return extrair_documentos_resposta(res)[0]


def _texto(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError('Texto ausente na fonte')
    return s.strip()


def _id(n):
    if not isinstance(n, int) or n <= 0 or isinstance(n, bool):
        raise ValueError('Número inválido')
    return n


def informativos(transporte):
    base = {'term': {'base': 'novo_informativo'}}
    topo = _buscar(transporte, [base], [{'volume_informativo': 'desc'}, {'id': 'asc'}], 1)
    ultimo = _id(topo[0]['volume_informativo'])
    volumes = []
    for n in range(ultimo, ultimo - 3, -1):
        docs = _buscar(transporte, [base, {'term': {'volume_informativo': n}}], [{'id': 'asc'}], 75)
        if not docs or len(docs) >= 75:
            raise ValueError('Edição ausente ou truncada')
        notas = {}
        for d in docs:
            if d['volume_informativo'] != n or d['informativo_url'] != f'{PDF_STF}{n}.pdf':
                raise ValueError('Origem do PDF divergente')
            areas = d['ramo_noticia'] or []
            if not isinstance(areas, list):
                raise ValueError('Áreas inválidas')
            notas[_texto(d['id'])] = dict(
                processo=_texto(d['titulo']),
                titulo=_texto(d['titulo_noticia']),
                resumo=_texto(d['resumo_noticia']),
                areas=[_texto(a) for a in areas],
                rg=d.get('is_repercussao_geral') is True,
                tem_tese=bool(d.get('documental_tese_texto')),
                orgao=_texto(d['orgao_julgador']) if d.get('orgao_julgador') else '',
                artigos=artigos_cf(d.get('documental_legislacao_citada_texto')),
                julgamento=date.fromisoformat(d['julgamento_data'][:10]).isoformat(),
            )
        volumes.append({'numero': n, 'notas': list(notas.values())})
    return volumes


def _incidentes(transporte, votacao):
    docs = _buscar(
        transporte,
        [
            {'term': {'base': 'decisoes'}},
            {'match': {'processo_classe_processual_unificada_classe_sigla': 'ADI ADPF ADC ADO'}},
            {'match_phrase': {'decisao_texto': 'plenário virtual'}},
        ],
        [{'publicacao_data': 'desc'}, {'id': 'asc'}],
        10,
    )
    origens = {
        _id(d['externo_seq_objeto_incidente']): _texto(d['titulo'])
        for d in docs
        if d.get('externo_seq_objeto_incidente')
    }
    for principal, titulo in origens.items():
        if len(titulo.split()) > 2:
            yield principal
            continue
        try:
            objetos = votacao('oi', principal)
        except HTTPError as e:
            if e.code != 404:
                raise
            continue
        for item in objetos[:6]:
            yield _id(item['objetoIncidente']['id'])


def _iso(valor):
    return datetime.strptime(valor, '%d/%m/%Y').date().isoformat()


def _historico(incidente, votacao):
    registros = {}
    for item in votacao('sessaoVirtual', incidente):
        obj = item['objetoIncidente']
        if obj['id'] != incidente:
            raise ValueError('Incidente divergente')
        for lista in item['listasJulgamento']:
            s = lista['sessao']
            inicio = _iso(s.get('dataInicio') or s['dataPrevistaInicio'])
            fim = _iso(s.get('dataFim') or s['dataPrevistaFim'])
            if inicio > fim:
                raise ValueError('Sessão invertida')
            registros[_id(lista['id'])] = dict(
                incidente=incidente,
                principal=_id(obj['principal']),
                processo=_texto(obj['identificacao']),
                orgao=_texto(s['colegiado']['descricao']),
                inicio=inicio,
                fim=fim,
                encerrada=bool(s.get('dataFim')),
            )
    return list(registros.values())


def sessoes(dia, anterior, transporte, votacao):
    # Reconfirmar janelas em aberto, mesmo quando a decisão sai da primeira página.
    ativos = {
        _id(x['incidente'])
        for x in anterior['itens']
        if not x['encerrada'] and x['fim'] >= dia.isoformat()
    }
    ativos.update(_id(i) for i in anterior.get('pendentes', []))
    if date(2026, 12, 18) <= dia <= date(2027, 2, 5):
        ativos.update(DESTAQUES)
    ids = dict.fromkeys(sorted(ativos)[:30])
    parcial = len(ativos) > len(ids)
    pendentes = []
    try:
        ids.update(dict.fromkeys(_incidentes(transporte, votacao)))
    except FALHAS as e:
        if isinstance(e, HTTPError) and e.code in (403, 429):
            raise
        LOG.warning('Descoberta incompleta (%s)', type(e).__name__)
        parcial = True
    resultado = []
    for incidente in ids:
        try:
            itens = _historico(incidente, votacao)
            if not itens:
                raise ValueError('Sem dados')
            resultado.extend(itens)
        except FALHAS as e:
            if isinstance(e, HTTPError):
                if e.code in (403, 429):
                    raise
                if e.code == 404 and incidente not in ativos:
                    continue
            parcial = True
            if incidente in ativos:
                pendentes.append(incidente)
            # Itens não reconfirmados não podem ganhar a data da nova coleta.
            LOG.warning('Incidente %s sem confirmação (%s)', incidente, type(e).__name__)
    if not resultado:
        raise ValueError('Nenhuma sessão confirmada')
    return resultado, parcial, pendentes


def _gravar(pasta, nome, dados):
    with NamedTemporaryFile(dir=pasta, mode='w', encoding='utf-8', delete_on_close=False) as f:
        tmp = Path(f.name)
        json.dump(dados, f, ensure_ascii=False)
        f.close()
        tmp.replace(pasta / f'{nome}.json')


def atualizar(
    pasta: Path, dia: date, transporte=transporte_http_stf, votacao=_votacao
) -> list[str]:
    pasta.mkdir(parents=True, exist_ok=True)
    falhas = []
    for nome in ('informativos', 'sessoes'):
        anterior = carregar(pasta, nome)
        try:
            if nome == 'sessoes':
                itens, parcial, pendentes = sessoes(dia, anterior, transporte, votacao)
                dados = dict(
                    data=dia.isoformat(), itens=itens, parcial=parcial, pendentes=pendentes
                )
            else:
                itens = informativos(transporte)
                parcial = False
                if anterior['itens'] and anterior['itens'][0]['numero'] > itens[0]['numero']:
                    raise ValueError('Regressão de edição')
                anteriores = {v['numero']: len(v['notas']) for v in anterior['itens']}
                if any(len(v['notas']) < anteriores.get(v['numero'], 0) for v in itens):
                    raise ValueError('Edição recebida com menos registros')
                dados = arquivar(anterior, itens, dia)
            _gravar(pasta, nome, dados)
            LOG.info('%s: %d registros', nome, len(itens))
            if parcial:
                falhas.append(nome)
        except FALHAS as e:
            LOG.warning('%s: mantida versão anterior (%s)', nome, type(e).__name__)
            falhas.append(nome)
    return falhas
