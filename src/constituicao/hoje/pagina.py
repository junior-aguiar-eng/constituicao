"""Projeção somente leitura da edição de Brasília. Nenhum GET consulta o STF."""

import calendar
import os
from datetime import date, timedelta
from pathlib import Path

from flask import abort, make_response, render_template, request

from ..consultas.base import _formatar_data_br
from ..consultas.historicos import MESES
from ..db import conectar
from . import PDF_STF, carregar, diretorio, hoje_brasilia

DIAS = (
    'Segunda-feira',
    'Terça-feira',
    'Quarta-feira',
    'Quinta-feira',
    'Sexta-feira',
    'Sábado',
    'Domingo',
)
ARTES = ('palacio', 'congresso', 'rio')
NOTICIA = 'https://noticias.stf.jus.br/postsnoticias/confira-os-destaques-do-plenario-virtual-31/'
MANCHETES = {
    7706603: ('ADI 8022', 'Propaganda eleitoral nas redes sociais', 'telas'),
    7752871: ('RE 1362742 ED', 'Créditos de ICMS na venda de combustível', 'congresso'),
    7507953: ('ADI 7896 TPI-Ref', 'Dados pessoais e a privatização da Celepar', 'palacio'),
}


def leitura(pool, dia):
    return pool[(dia - date(2026, 1, 1)).days % len(pool)] if pool else None


def do_acervo(banco, dia):
    with conectar(banco, somente_leitura=True) as db:
        pool = db.execute("""
            SELECT id,slug,rotulo_completo AS rotulo,texto,total_julgados AS total
            FROM dispositivos WHERE slug LIKE 'art-%' AND length(texto) BETWEEN 55 AND 160
            AND texto NOT LIKE '%revog%' AND texto NOT LIKE '%vetad%' AND total_julgados>=1
            AND (texto LIKE '%.' OR texto LIKE '%;') AND texto LIKE '% — %' ORDER BY ordem
        """).fetchall()
        trecho = leitura(pool, dia)
        casos = []
        if trecho:
            casos = db.execute(
                """
                SELECT DISTINCT j.id_canonico, j.titulo, j.data_julgamento FROM julgados j
                JOIN vinculos v ON v.julgado_id=j.id_canonico
                WHERE v.dispositivo_id=? AND j.data_julgamento<=?
                ORDER BY j.data_julgamento DESC,j.titulo LIMIT 3
            """,
                (trecho['id'], dia.isoformat()),
            ).fetchall()
    return trecho, casos


def calendario(dia, sessoes):
    meses = []
    atual = dia.replace(day=1)
    for _ in range(3):
        dias = calendar.monthrange(atual.year, atual.month)[1]
        datas = [atual + timedelta(days=i) for i in range(dias)]
        marcados = {
            d.day for d in datas if any(s['inicio'] <= d.isoformat() <= s['fim'] for s in sessoes)
        }
        meses.append(
            dict(
                titulo=f'{MESES[atual.month - 1].capitalize()} {atual.year}',
                marcados=marcados,
                espacos=(atual.weekday() + 1) % 7,
                dias=datas,
            )
        )
        atual += timedelta(days=dias)
    return meses


def _agenda(dados, dia):
    if (
        not dados.get('data')
        or not (dia - timedelta(days=1)).isoformat() <= dados['data'] <= dia.isoformat()
    ):
        return [], {}
    registros = sorted(dados['itens'], key=lambda s: s['inicio'], reverse=True)
    ativas = [s for s in registros if not s['encerrada'] and s['fim'] >= dia.isoformat()]
    ativas.sort(key=lambda s: (s['inicio'], s['processo']))
    grupos = {}
    for s in ativas + registros:
        chave = s['principal']
        if chave not in grupos:
            grupos[chave] = [r for r in registros if r['principal'] == chave]
    return ativas, grupos


def _chamadas(ativas, edicoes, dia):
    chamadas = []
    for s in ativas:
        if s['incidente'] in MANCHETES and s['inicio'] == '2026-12-18':
            processo, titulo, arte = MANCHETES[s['incidente']]
            if processo != s['processo']:
                continue
            chamadas.append(
                dict(
                    titulo=titulo,
                    arte=arte,
                    link=NOTICIA,
                    etiqueta=f'{s["orgao"]} Virtual · {s["processo"]}',
                    acao='Ler no STF ↗',
                )
            )
    if chamadas:
        # Uma sessão pode atravessar vários meses. Variar a abertura sem inventar notícias.
        indice = dia.toordinal() % len(chamadas)
        return chamadas[indice:] + chamadas[:indice]
    for v in edicoes:
        nota = leitura(v['notas'], dia)
        chamadas.append(
            dict(
                titulo=nota['titulo'],
                arte=v['arte'],
                etiqueta=f'Informativo {v["numero"]} · {nota["processo"]}',
                link=f'#nota-{v["numero"]}-{v["notas"].index(nota)}',
                acao='Ler resumo →',
            )
        )
    return chamadas


def _edicoes(dados):
    for v, arte in zip(dados['itens'], ARTES, strict=False):
        v.update(arte=arte, pdf=f'{PDF_STF}{v["numero"]}.pdf')
    return dados


def registrar_hoje(app, web):
    bucket = os.environ.get('CONSTITUICAO_GCS_BUCKET')
    remoto = None
    if bucket and os.environ.get('K_SERVICE') and not app.testing:
        from .nuvem import Leitor, objeto

        remoto = Leitor(lambda: objeto(bucket))

    def edicao():
        if remoto:
            return remoto.ler()
        pasta = Path(app.config.get('HOJE_DIR') or diretorio(web.db_path()))
        return {nome: carregar(pasta, nome) for nome in ('informativos', 'sessoes')}

    @app.get('/hoje/<int:numero>.pdf')
    def resumo_hoje(numero):
        from .pdf import caderno

        for volume in _edicoes(edicao()['informativos'])['itens']:
            if volume['numero'] == numero:
                r = make_response(caderno(volume))
                r.mimetype = 'application/pdf'
                r.headers['Content-Disposition'] = f'attachment; filename="Leituras-{numero}.pdf"'
                return r
        abort(404)

    @app.get('/hoje/mensal')
    @app.get('/hoje')
    def pagina_hoje():
        mensal = request.path.endswith('/mensal')
        dia = hoje_brasilia()
        dados = edicao()
        info = _edicoes(dados['informativos'])
        edicoes = info['itens']
        agenda = dados['sessoes']
        ativas, grupos = _agenda(agenda, dia)
        trecho, casos = do_acervo(web.db_path(), dia)
        titulo = 'Seleção mensal' if mensal else 'Hoje na Constituição'
        seo = web.seo_pagina_simples(
            request.path,
            titulo,
            'Sessões acompanhadas, leitura constitucional e informativos do STF por tema.',
        )
        resp = make_response(
            render_template(
                'hoje.html',
                tipo_indice='hoje',
                mensal=mensal,
                dia=dia,
                data_extensa=(
                    f'{DIAS[dia.weekday()]}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}'
                ),
                chamadas=_chamadas(ativas, edicoes, dia),
                edicoes=edicoes,
                data_edicoes=_formatar_data_br(info.get('data')),
                data_agenda=_formatar_data_br(agenda.get('data')),
                parcial=agenda.get('parcial'),
                areas=sorted({a for v in edicoes for n in v['notas'] for a in n['areas']}),
                meses=calendario(dia, ativas),
                periodos=sorted({(s['inicio'], s['fim']) for s in ativas}),
                grupos=grupos,
                br=_formatar_data_br,
                trecho=trecho,
                casos=casos,
                mes=MESES[dia.month - 1].capitalize(),
                selecao=[(v, leitura(v['notas'], dia.replace(day=1))) for v in edicoes],
                **seo,
            )
        )
        resp.headers['Cache-Control'] = 'public, max-age=60, must-revalidate'
        return resp
