"""Rotas públicas: capa editorial, SEO, índices orgânicos, institucionais e saúde."""

from __future__ import annotations

import os
from xml.sax.saxutils import escape as xml_escape

from flask import (
    Flask,
    Response,
    jsonify,
    make_response,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from .. import SCHEMA_VERSION
from ..consultas import (
    listar_atualizacoes_editoriais,
    listar_constituicoes,
    listar_dispositivos_destaque,
    listar_historicos,
    listar_secoes,
    listar_slugs_para_sitemap,
    listar_sumulas_vinculantes,
    listar_temas_repercussao_geral,
    numero_sumula_consultado,
    obter_estatisticas_gerais,
)
from ..hoje.pagina import registrar_hoje
from ..sumulas_vinculantes import SUMULAS_SEM_EFEITO
from .contexto import ContextoWeb
from .seguranca import _url_https_segura
from .ssr import _parse_int_param


def registrar_rotas_publicas(app: Flask, web: ContextoWeb) -> None:
    """Registra capa, SEO, índices orgânicos, páginas institucionais e `/saude`."""

    registrar_hoje(app, web)

    @app.get('/favicon.ico')
    def favicon_ico() -> Response:
        return send_from_directory(
            web.static_dir / 'img',
            'favicon.ico',
            mimetype='image/x-icon',
        )

    @app.get('/')
    def inicio() -> Response:
        secoes = listar_secoes(caminho_banco=web.db_path())
        stats = obter_estatisticas_gerais(caminho_banco=web.db_path())
        destaques = listar_dispositivos_destaque(limite=6, caminho_banco=web.db_path())
        novidades = listar_atualizacoes_editoriais(limite=5, caminho_banco=web.db_path())
        base = web.base_url_publica()
        canonical_url = f'{base}/'
        og_image_url = f'{base}{web.asset_url("img/og-card.png")}'
        newsletter_segura = _url_https_segura(str(app.config.get('NEWSLETTER_ACTION') or '')) or ''
        website_ld = {
            '@context': 'https://schema.org',
            '@type': 'WebSite',
            'name': 'Constituição e o Supremo',
            'url': canonical_url,
            'inLanguage': 'pt-BR',
            'potentialAction': {
                '@type': 'SearchAction',
                'target': f'{base}/titulo/titulo-1?q={{search_term_string}}',
                'query-input': 'required name=search_term_string',
            },
        }
        estado_inicial = {
            'secaoId': None,
            'modoCapa': True,
            'secoesMapa': {s['id']: s['rotulo_curto'] for s in secoes},
        }
        return make_response(
            render_template(
                'inicio.html',
                secoes=secoes,
                stats=stats,
                destaques=destaques,
                novidades=novidades,
                newsletter_action=newsletter_segura,
                estado_inicial=estado_inicial,
                canonical_url=canonical_url,
                seo_titulo='Constituição e o Supremo · CF/88 com linhas do tempo do STF',
                seo_descricao=(
                    'Estude a Constituição Federal de 1988 com linhas do tempo '
                    'jurisprudenciais oficiais do STF por artigo, parágrafo, inciso e alínea.'
                ),
                og_image_url=og_image_url,
                seo_jsonld=[website_ld],
            )
        )

    @app.get('/robots.txt')
    def robots_txt() -> Response:
        base = web.base_url_publica()
        conteudo = (
            'User-agent: *\n'
            'Allow: /\n'
            'Disallow: /revisao\n'
            'Disallow: /conta/\n'
            'Disallow: /admin/\n'
            'Disallow: /entrar\n'
            'Disallow: /criar-conta\n'
            'Disallow: /recuperar-senha\n'
            'Disallow: /api/\n'
            'Disallow: /saude\n'
            f'Sitemap: {base}/sitemap.xml\n'
        )
        return Response(conteudo, mimetype='text/plain')

    @app.get('/sitemap.xml')
    def sitemap_xml() -> Response:
        base = web.base_url_publica()
        linhas = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
            f'  <url><loc>{xml_escape(f"{base}/")}</loc><priority>1.0</priority></url>',
        ]
        slugs = listar_slugs_para_sitemap(caminho_banco=web.db_path())
        for rota_hub, prio in (
            ('/sumulas-vinculantes', '0.9'),
            ('/repercussao-geral', '0.9'),
            ('/julgados-historicos', '0.9'),
            ('/constituicoes-do-brasil', '0.9'),
            ('/hoje', '0.8'),
            ('/hoje/mensal', '0.7'),
            ('/atualizacoes', '0.8'),
            ('/planos', '0.8'),
            ('/sobre', '0.6'),
            ('/privacidade', '0.4'),
            ('/termos', '0.4'),
            ('/contato', '0.5'),
        ):
            loc = xml_escape(f'{base}{rota_hub}')
            linhas.append(f'  <url><loc>{loc}</loc><priority>{prio}</priority></url>')
        for sec_id in slugs['secoes']:
            loc = xml_escape(f'{base}/titulo/{sec_id}')
            linhas.append(f'  <url><loc>{loc}</loc><priority>0.9</priority></url>')
        for disp_slug in slugs['dispositivos']:
            loc = xml_escape(f'{base}/cf/{disp_slug}')
            linhas.append(f'  <url><loc>{loc}</loc><priority>0.8</priority></url>')
        linhas.append('</urlset>')
        return Response('\n'.join(linhas) + '\n', mimetype='application/xml; charset=utf-8')

    @app.get('/sumulas-vinculantes')
    def indice_sumulas_vinculantes() -> Response:
        q = (request.args.get('q') or '').strip()[:200]
        itens = listar_sumulas_vinculantes(q=q, caminho_banco=web.db_path())
        numero_sumula = numero_sumula_consultado(q)
        seo = web.seo_pagina_simples(
            '/sumulas-vinculantes',
            'Súmulas Vinculantes do STF na CF/88',
            'Índice das Súmulas Vinculantes do STF vinculadas aos artigos, '
            'parágrafos, incisos e alíneas da Constituição Federal de 1988.',
        )
        return make_response(
            render_template(
                'indices.html',
                tipo_indice='sv',
                numero_sumula=numero_sumula,
                sumula_sem_efeito=SUMULAS_SEM_EFEITO.get(numero_sumula or 0),
                kicker='Precedentes Vinculantes · STF',
                titulo_pagina='Súmulas Vinculantes na Constituição de 1988',
                subtitulo=(
                    'Consulte as Súmulas Vinculantes catalogadas nesta base e salte diretamente '
                    'para os dispositivos da CF/88 em que cada enunciado incide.'
                ),
                placeholder_busca='Filtrar por número, tema ou artigo (ex.: algemas, Art. 5º)…',
                termo_busca=q,
                itens=itens,
                total_itens=len(itens),
                pagina_anterior_url=None,
                pagina_proxima_url=None,
                **seo,
            )
        )

    @app.get('/repercussao-geral')
    def indice_repercussao_geral() -> Response:
        q = (request.args.get('q') or '').strip()[:200]
        try:
            offset = _parse_int_param('offset', 0, minimo=0, maximo=10000)
        except ValueError:
            offset = 0
        limite = 60
        dados = listar_temas_repercussao_geral(
            q=q, limite=limite, offset=offset, caminho_banco=web.db_path()
        )
        pagina_anterior_url = (
            url_for('indice_repercussao_geral', q=q or None, offset=max(0, offset - limite))
            if offset > 0
            else None
        )
        pagina_proxima_url = (
            url_for('indice_repercussao_geral', q=q or None, offset=offset + limite)
            if dados['restantes'] > 0
            else None
        )
        seo = web.seo_pagina_simples(
            '/repercussao-geral',
            'Temas de Repercussão Geral do STF na CF/88',
            'Índice pesquisável de Temas de Repercussão Geral do STF vinculados aos '
            'dispositivos da Constituição Federal de 1988.',
        )
        return make_response(
            render_template(
                'indices.html',
                tipo_indice='rg',
                kicker='Teses Qualificadas · STF',
                titulo_pagina='Temas de Repercussão Geral na CF/88',
                subtitulo=(
                    'Pesquise Temas de Repercussão Geral por número, relator ou matéria e '
                    'abra a linha do tempo do dispositivo constitucional correspondente.'
                ),
                placeholder_busca='Filtrar por Tema, relator ou matéria (ex.: Tema 1375, ICMS)…',
                termo_busca=q,
                itens=dados['temas'],
                total_itens=dados['total'],
                pagina_anterior_url=pagina_anterior_url,
                pagina_proxima_url=pagina_proxima_url,
                **seo,
            )
        )

    @app.get('/julgados-historicos')
    def pagina_julgados_historicos() -> Response:
        q = (request.args.get('q') or '').strip()[:200]
        dados = listar_historicos(
            q=q,
            fio=request.args.get('fio') or '',
            materia=request.args.get('materia') or '',
            caminho_banco=web.db_path(),
        )
        seo = web.seo_pagina_simples(
            '/julgados-historicos',
            'Julgados históricos do STF',
            f'Linha do tempo com {dados["total_geral"]} julgados que marcaram a Constituição de '
            '1988: o que o STF decidiu, por que é histórico e o que mudou depois.',
        )
        return make_response(
            render_template(
                'historicos.html',
                termo_busca=q,
                historicos=dados,
                **seo,
            )
        )

    @app.get('/constituicoes-do-brasil')
    def pagina_constituicoes() -> Response:
        seo = web.seo_pagina_simples(
            '/constituicoes-do-brasil',
            'Constituições do Brasil, de 1824 a 1988',
            'As constituições brasileiras do Império à Constituição Cidadã: origem, o que mudou, '
            'comparação por tema, treino e a voz de Ulysses Guimarães na promulgação de 1988.',
        )
        return make_response(
            render_template('constituicoes.html', constituicoes=listar_constituicoes(), **seo)
        )

    @app.get('/atualizacoes')
    def pagina_atualizacoes() -> Response:
        itens = listar_atualizacoes_editoriais(limite=50, caminho_banco=web.db_path())
        seo = web.seo_pagina_simples(
            '/atualizacoes',
            'Atualizações editoriais da jurisprudência do STF',
            'Histórico público das decisões oficiais do STF revisadas e incorporadas '
            'às linhas do tempo da Constituição Federal de 1988.',
        )
        return make_response(
            render_template(
                'indices.html',
                tipo_indice='atualizacoes',
                kicker='Vigilância Jurisprudencial · Trilha Pública',
                titulo_pagina='Atualizações editoriais',
                subtitulo=(
                    'Decisões do STF acrescentadas às linhas do tempo depois da revisão humana, '
                    'da mais recente para a mais antiga.'
                ),
                placeholder_busca='',
                termo_busca='',
                itens=itens,
                total_itens=len(itens),
                pagina_anterior_url=None,
                pagina_proxima_url=None,
                **seo,
            )
        )

    @app.get('/sobre')
    def pagina_sobre() -> Response:
        stats = obter_estatisticas_gerais(caminho_banco=web.db_path())
        seo = web.seo_pagina_simples(
            '/sobre',
            'Sobre e metodologia',
            'Conheça o propósito, as fontes públicas oficiais do STF e a metodologia '
            'editorial independente do projeto Constituição e o Supremo.',
        )
        secoes_texto = [
            {
                'titulo': 'Propósito e independência editorial',
                'paragrafos': [
                    'Constituição e o Supremo é um projeto independente de estudo e consulta '
                    'da Constituição Federal de 1988, estruturado exclusivamente sobre dados '
                    'públicos oficiais do Supremo Tribunal Federal, sem vínculo institucional '
                    'com o Tribunal.',
                    f'A base atual reúne {stats["secoes"]} seções constitucionais, '
                    f'{stats["dispositivos"]} dispositivos da CF/88 e {stats["julgados"]} '
                    'precedentes oficiais catalogados com links verificáveis.',
                ],
            },
            {
                'titulo': 'Metodologia de organização e atualização',
                'paragrafos': [
                    'Os precedentes são organizados em linhas do tempo diretamente abaixo do '
                    'artigo, parágrafo, inciso ou alínea correspondente, com marcos históricos '
                    'de Emendas Constitucionais e conexões cruzadas entre dispositivos.',
                ],
                'itens': [
                    '100% dados públicos oficiais: nenhuma obra doutrinária comercial integra '
                    'a base.',
                    'Coleta determinística: o monitoramento de novos julgados do STF não usa '
                    'triagem automatizada por IA para publicar conteúdo.',
                    'Aprovação humana auditável: nenhuma decisão nova entra nas linhas do tempo '
                    'públicas sem conferência humana registrada em trilha de auditoria.',
                    'Ordem cronológica não implica superação automática de precedentes.',
                ],
            },
        ]
        return make_response(
            render_template(
                'pagina_editorial.html',
                kicker='Transparência e Metodologia',
                titulo_pagina='Sobre o Constituição e o Supremo',
                subtitulo=(
                    'Como estruturamos a Constituição Federal de 1988 com linhas do tempo '
                    'jurisprudenciais verificáveis do STF.'
                ),
                secoes_texto=secoes_texto,
                **seo,
            )
        )

    @app.get('/privacidade')
    def pagina_privacidade() -> Response:
        seo = web.seo_pagina_simples(
            '/privacidade',
            'Política de Privacidade (LGPD)',
            'Política de Privacidade e proteção de dados pessoais (Lei nº 13.709/2018 — LGPD) '
            'do site Constituição e o Supremo.',
        )
        secoes_texto = [
            {
                'titulo': 'Compromisso com a LGPD (Lei nº 13.709/2018)',
                'paragrafos': [
                    'A leitura pública da Constituição Federal de 1988 e das linhas do tempo '
                    'jurisprudenciais não exige cadastro nem emite cookies de rastreamento ou '
                    'publicidade comportamental.',
                ],
            },
            {
                'titulo': 'Dados armazenados localmente no navegador',
                'paragrafos': [
                    'Para melhorar a experiência de leitura, o site utiliza apenas o '
                    'armazenamento local do seu navegador (localStorage) para lembrar se o '
                    'sumário lateral estava aberto ou em modo de leitura focada e qual foi o '
                    'último título consultado. Esses dados permanecem exclusivamente no seu '
                    'dispositivo.',
                ],
            },
            {
                'titulo': 'Registros técnicos e direitos do titular',
                'paragrafos': [
                    'Servidores de borda e hospedagem podem registrar logs técnicos mínimos de '
                    'segurança e disponibilidade (como endereço IP, data/hora e rota acessada) '
                    'para prevenção de abusos e estabilidade do serviço.',
                    'Caso futuros recursos opcionais coletem e-mail (como boletins de '
                    'atualizações), o tratamento ocorrerá mediante consentimento expresso, com '
                    'cancelamento imediato a qualquer momento e atendimento aos direitos previstos '
                    'no art. 18 da LGPD pela página de Contato.',
                ],
            },
        ]
        return make_response(
            render_template(
                'pagina_editorial.html',
                kicker='Proteção de Dados · LGPD',
                titulo_pagina='Política de Privacidade',
                subtitulo='Leitura pública sem cookies de rastreamento e transparência total.',
                secoes_texto=secoes_texto,
                **seo,
            )
        )

    @app.get('/termos')
    def pagina_termos() -> Response:
        seo = web.seo_pagina_simples(
            '/termos',
            'Termos de Uso',
            'Condições de uso, natureza informativa e ausência de vínculo institucional com '
            'o Supremo Tribunal Federal.',
        )
        secoes_texto = [
            {
                'titulo': 'Natureza informativa e ausência de vínculo institucional',
                'paragrafos': [
                    'Constituição e o Supremo é uma plataforma independente de estudo, pesquisa '
                    'e organização de dados públicos oficiais, sem vínculo institucional com o '
                    'Supremo Tribunal Federal ou qualquer órgão do Poder Público.',
                    'O conteúdo disponibilizado tem caráter exclusivamente informativo e '
                    'educacional e não substitui a consulta direta aos repositórios oficiais do '
                    'STF, do Diário da Justiça Eletrônico (DJe) nem a orientação jurídica '
                    'profissional em casos concretos.',
                ],
            },
            {
                'titulo': 'Uso adequado e integridade da consulta',
                'paragrafos': [
                    'Cada cartão jurisprudencial exibe os metadados disponíveis na fonte oficial '
                    'e links diretos para conferência no portal do STF. A simples ordem '
                    'cronológica na linha do tempo não equivale à declaração de superação '
                    '(overruling) de entendimento anterior.',
                    'É vedado o uso automatizado abusivo que comprometa a disponibilidade do '
                    'serviço para os demais leitores.',
                ],
            },
        ]
        return make_response(
            render_template(
                'pagina_editorial.html',
                kicker='Condições Gerais',
                titulo_pagina='Termos de Uso',
                subtitulo='Regras de utilização e limites de responsabilidade editorial.',
                secoes_texto=secoes_texto,
                **seo,
            )
        )

    @app.get('/contato')
    def pagina_contato() -> Response:
        email_contato = (
            os.environ.get('CONSTITUICAO_CONTACT_EMAIL') or 'contato@constituicaoeosupremo.com.br'
        ).strip()
        seo = web.seo_pagina_simples(
            '/contato',
            'Contato e reporte de correções',
            'Canal para reportar imprecisões jurídicas, links quebrados do STF, sugestões '
            'e contato institucional ou comercial.',
        )
        secoes_texto = [
            {
                'titulo': 'Reportar imprecisão jurídica ou link quebrado',
                'paragrafos': [
                    'Encontrou algum precedente vinculado a inciso incorreto, divergência de '
                    'data ou link oficial do STF indisponível? Envie o endereço da página '
                    '(/cf/...) e a referência do julgado para análise editorial.',
                ],
                'itens': [
                    f'E-mail editorial e institucional: {email_contato}',
                    'Informe a URL do dispositivo (ex.: /cf/art-5-inc-lv) e o número do processo '
                    'ou Tema de Repercussão Geral.',
                ],
            },
            {
                'titulo': 'Parcerias, licenciamento institucional e LGPD',
                'paragrafos': [
                    'Para dúvidas relacionadas à LGPD, parcerias educacionais, licenciamento '
                    f'para equipes jurídicas ou imprensa, escreva para {email_contato}.',
                ],
            },
        ]
        return make_response(
            render_template(
                'pagina_editorial.html',
                kicker='Fale Conosco',
                titulo_pagina='Contato e reporte de correções',
                subtitulo='Canal direto com a curadoria editorial e solicitações institucionais.',
                secoes_texto=secoes_texto,
                **seo,
            )
        )

    @app.get('/saude')
    def saude() -> Response:
        stats = obter_estatisticas_gerais(caminho_banco=web.db_path())
        return jsonify({'status': 'ok', 'schema_version': SCHEMA_VERSION, **stats})
