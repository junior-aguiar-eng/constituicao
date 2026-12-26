"""Rotas do leitor constitucional (`/titulo`, `/cf`) e APIs públicas de timeline, busca e leis."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from ..consultas import (
    buscar_global,
    fios_do_dispositivo,
    listar_secoes,
    obter_dispositivo_por_slug,
    obter_previa_dispositivo,
    obter_remissoes_dispositivo,
    obter_timeline_dispositivo,
    obter_titulo,
)
from ..contas.auth_firebase import sincronizar_usuario_login
from ..contas.modelos import calcular_direitos_plano
from ..db import conectar
from ..editorial.redacoes import mudancas_do_dispositivo
from ..embeddings import IndiceVetorialReadOnly, ProvedorEmbeddingVertex, fundir_rrf
from ..leis import leis_do_dispositivo, obter_lei
from ..numeracao import localizar_por_endereco
from .contexto import ContextoWeb
from .ssr import TIPOS_COM_MESA_DE_ESTUDO, _agrupar_timeline_ssr, _parse_int_param


def registrar_rotas_leitor(app: Flask, web: ContextoWeb) -> None:
    """Registra `/titulo`, `/cf`, `/api/dispositivos/*`, `/api/leis/*` e `/api/busca`."""

    def _renderizar_leitor(
        secao_id: str,
        *,
        dispositivo_alvo: dict[str, Any] | None = None,
        julgado_destaque: str | None = None,
    ) -> Response:
        dados_titulo = obter_titulo(secao_id, caminho_banco=web.db_path())
        if dados_titulo is None:
            abort(404)

        # Todo dispositivo com texto próprio abre a mesa de estudo, com ou sem julgados.
        alvo_abre_mesa = bool(
            dispositivo_alvo and dispositivo_alvo['tipo_no'] in TIPOS_COM_MESA_DE_ESTUDO
        )
        alvo_tem_partes = bool(
            alvo_abre_mesa
            and dispositivo_alvo['tipo_no'] == 'artigo'
            and any(d['pai_id'] == dispositivo_alvo['id'] for d in dados_titulo['dispositivos'])
        )
        timeline_inicial: dict[str, Any] | None = None
        if dispositivo_alvo and dispositivo_alvo['total_julgados'] > 0:
            timeline_inicial = obter_timeline_dispositivo(
                dispositivo_alvo['id'],
                categoria='inicial',
                offset=0,
                limit=6,
                ordem='desc',
                destaque=julgado_destaque,
                caminho_banco=web.db_path(),
            )

        estado_inicial = {
            'secaoId': dados_titulo['secao']['id'],
            'secaoRotulo': dados_titulo['secao']['rotulo'],
            'secaoRotuloCurto': dados_titulo['secao']['rotulo_curto'],
            'abertoId': dispositivo_alvo['id'] if alvo_abre_mesa else None,
            'abertoSlug': dispositivo_alvo['slug'] if dispositivo_alvo else None,
            'rolarParaId': dispositivo_alvo['id'] if dispositivo_alvo else None,
            'destaqueJulgado': julgado_destaque,
            'timelineInicial': timeline_inicial,
        }
        timeline_grupos_ssr = _agrupar_timeline_ssr(timeline_inicial, julgado_destaque)

        base = web.base_url_publica()
        og_image_url = f'{base}{web.asset_url("img/og-card.png")}'
        website_ld: dict[str, Any] = {
            '@context': 'https://schema.org',
            '@type': 'WebSite',
            'name': 'Constituição e o Supremo',
            'url': f'{base}/',
            'inLanguage': 'pt-BR',
            'potentialAction': {
                '@type': 'SearchAction',
                'target': f'{base}/titulo/titulo-1?q={{search_term_string}}',
                'query-input': 'required name=search_term_string',
            },
        }
        breadcrumb_itens: list[dict[str, Any]] = [
            {
                '@type': 'ListItem',
                'position': 1,
                'name': 'Constituição e o Supremo',
                'item': f'{base}/',
            },
            {
                '@type': 'ListItem',
                'position': 2,
                'name': dados_titulo['secao']['rotulo'],
                'item': f'{base}/titulo/{dados_titulo["secao"]["id"]}',
            },
        ]

        if dispositivo_alvo:
            canonical_url = f'{base}/cf/{dispositivo_alvo["slug"]}'
            seo_titulo = (
                f'{dispositivo_alvo["rotulo_completo"]} · '
                f'{dados_titulo["secao"]["rotulo_curto"]} · Constituição e o Supremo'
            )
            trecho_desc = dispositivo_alvo['texto'][:155].rstrip(' ,;:')
            seo_descricao = (
                f'{dispositivo_alvo["rotulo_completo"]} da CF/88 com '
                f'{dispositivo_alvo["total_julgados"]} decisões oficiais do STF: {trecho_desc}.'
            )
            breadcrumb_itens.append(
                {
                    '@type': 'ListItem',
                    'position': 3,
                    'name': dispositivo_alvo['rotulo_completo'],
                    'item': canonical_url,
                }
            )
            legislation_ld: dict[str, Any] = {
                '@context': 'https://schema.org',
                '@type': 'Legislation',
                'name': f'{dispositivo_alvo["rotulo_completo"]} — Constituição Federal de 1988',
                'legislationIdentifier': dispositivo_alvo['slug'],
                'inLanguage': 'pt-BR',
                'url': canonical_url,
                'description': seo_descricao,
                'isPartOf': {
                    '@type': 'Legislation',
                    'name': 'Constituição da República Federativa do Brasil de 1988',
                    'url': f'{base}/titulo/{dados_titulo["secao"]["id"]}',
                },
            }
        else:
            canonical_url = f'{base}/titulo/{dados_titulo["secao"]["id"]}'
            seo_titulo = f'{dados_titulo["secao"]["rotulo"]} · Constituição e o Supremo'
            seo_descricao = (
                f'{dados_titulo["secao"]["rotulo"]} da Constituição Federal de 1988 '
                f'com {dados_titulo["secao"]["total_julgados"]} decisões oficiais do STF '
                'organizadas em linha do tempo por dispositivo.'
            )
            legislation_ld = {
                '@context': 'https://schema.org',
                '@type': 'Legislation',
                'name': f'{dados_titulo["secao"]["rotulo"]} — Constituição Federal de 1988',
                'legislationIdentifier': dados_titulo['secao']['id'],
                'inLanguage': 'pt-BR',
                'url': canonical_url,
                'description': seo_descricao,
            }

        breadcrumb_ld: dict[str, Any] = {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            'itemListElement': breadcrumb_itens,
        }
        seo_jsonld = [website_ld, breadcrumb_ld, legislation_ld]

        html = render_template(
            'leitor.html',
            secoes=dados_titulo['secoes'],
            secao=dados_titulo['secao'],
            anterior=dados_titulo['anterior'],
            proximo=dados_titulo['proximo'],
            dispositivos=dados_titulo['dispositivos'],
            sumario_itens=dados_titulo['sumario_itens'],
            dispositivo_alvo=dispositivo_alvo,
            timeline_inicial=timeline_inicial,
            timeline_grupos_ssr=timeline_grupos_ssr,
            alvo_abre_mesa=alvo_abre_mesa,
            alvo_tem_partes=alvo_tem_partes,
            tipos_com_mesa=TIPOS_COM_MESA_DE_ESTUDO,
            contas_ativas=web.gerenciador_auth.auth_habilitado(),
            estado_inicial=estado_inicial,
            canonical_url=canonical_url,
            seo_titulo=seo_titulo,
            seo_descricao=seo_descricao,
            og_image_url=og_image_url,
            seo_jsonld=seo_jsonld,
        )
        return make_response(html)

    @app.get('/titulo/<slug>')
    def ver_titulo(slug: str) -> Response:
        return _renderizar_leitor(slug)

    @app.get('/cf/<slug_dispositivo>')
    def ver_dispositivo(slug_dispositivo: str) -> Response:
        dispositivo = obter_dispositivo_por_slug(slug_dispositivo, caminho_banco=web.db_path())
        if dispositivo is None:
            with conectar(web.db_path(), somente_leitura=True) as db:
                slug = localizar_por_endereco(db, slug_dispositivo)
            if slug is None:
                abort(404)
            julgado = (request.args.get('julgado') or '').strip() or None
            return redirect(url_for('ver_dispositivo', slug_dispositivo=slug, julgado=julgado))
        julgado_destaque = (request.args.get('julgado') or '').strip() or None
        return _renderizar_leitor(
            dispositivo['secao_id'],
            dispositivo_alvo=dispositivo,
            julgado_destaque=julgado_destaque,
        )

    @app.get('/api/secoes')
    def api_secoes() -> Response:
        return jsonify({'secoes': listar_secoes(caminho_banco=web.db_path())})

    @app.get('/api/dispositivos/<identificador>/previa')
    def api_previa_dispositivo(identificador: str) -> tuple[Response, int] | Response:
        dados = obter_previa_dispositivo(identificador.strip(), caminho_banco=web.db_path())
        if dados is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        return jsonify(dados)

    @app.get('/api/dispositivos/<identificador>/remissoes')
    def api_remissoes_dispositivo(identificador: str) -> tuple[Response, int] | Response:
        dados = obter_remissoes_dispositivo(identificador.strip(), caminho_banco=web.db_path())
        if dados is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        dados['leis'] = leis_do_dispositivo(dados['dispositivo']['slug'])
        dados['total'] += len(dados['leis'])
        dados['redacoes'] = mudancas_do_dispositivo(
            dados['dispositivo']['slug'], dados['dispositivo']['texto']
        )
        dados['total'] += len((dados['redacoes'] or {}).get('mudancas', ()))
        dados['fios'] = fios_do_dispositivo(
            dados['dispositivo']['slug'], caminho_banco=web.db_path()
        )
        dados['total'] += len(dados['fios'])
        return jsonify(dados)

    @app.get('/api/leis/<id_lei>')
    def api_lei(id_lei: str) -> tuple[Response, int] | Response:
        lei = obter_lei(id_lei)
        if lei is None:
            return jsonify({'erro': 'Lei não encontrada.', 'codigo': 404}), 404
        return jsonify(lei)

    @app.get('/api/dispositivos/<identificador>/timeline')
    def api_timeline(identificador: str) -> tuple[Response, int] | Response:
        categoria = (request.args.get('categoria') or 'todas').strip() or 'todas'
        q = (request.args.get('q') or '').strip()
        ordem = (request.args.get('ordem') or 'desc').strip().lower()
        destaque = (request.args.get('destaque') or '').strip() or None
        relator = (request.args.get('relator') or '').strip()
        orgao = (request.args.get('orgao') or '').strip()
        ano_min_raw = (request.args.get('ano_min') or '').strip()
        ano_max_raw = (request.args.get('ano_max') or '').strip()
        pos_ec = (request.args.get('pos_ec') or '').strip().lower() in {'1', 'true', 'sim'}
        foco_prova = (request.args.get('foco_prova') or '').strip().lower() in {'1', 'true', 'sim'}

        usa_filtro_pro = bool(relator or orgao or ano_min_raw or ano_max_raw or pos_ec)
        if usa_filtro_pro:
            ident = web.gerenciador_auth.obter_identidade_atual()
            if ident is None:
                resp_401 = jsonify(
                    {
                        'erro': 'Filtros avançados exigem conta com Plano Pro.',
                        'codigo': 401,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                )
                resp_401.headers['Cache-Control'] = 'private, no-store'
                return resp_401, 401
            repo = web.gerenciador_auth.obter_repositorio()
            if repo is None:
                return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503
            usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
            c_free, c_pro, c_b2b = web.gerenciador_auth.cotas_ia_config()
            direitos = calcular_direitos_plano(
                usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
            )
            if not direitos.pode_filtros_avancados:
                resp_403 = jsonify(
                    {
                        'erro': 'Filtros avançados (Relator, Órgão, período e pós-EC) disponíveis '
                        'no Plano Pro.',
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                )
                resp_403.headers['Cache-Control'] = 'private, no-store'
                return resp_403, 403

        if len(q) > 200 or len(relator) > 120 or len(orgao) > 120:
            return jsonify(
                {'erro': 'Parâmetro de filtro excede o limite de caracteres.', 'codigo': 400}
            ), 400

        try:
            offset = _parse_int_param('offset', 0, minimo=0, maximo=10000)
            limit = _parse_int_param('limit', 6, minimo=1, maximo=100)
            ano_min = (
                _parse_int_param('ano_min', 1988, minimo=1988, maximo=2100) if ano_min_raw else None
            )
            ano_max = (
                _parse_int_param('ano_max', 2100, minimo=1988, maximo=2100) if ano_max_raw else None
            )
            resultado = obter_timeline_dispositivo(
                identificador,
                categoria=categoria,
                q=q,
                ordem=ordem,
                offset=offset,
                limit=limit,
                destaque=destaque,
                relator=relator,
                orgao=orgao,
                ano_min=ano_min,
                ano_max=ano_max,
                pos_ec=pos_ec,
                foco_prova=foco_prova,
                escopo=(request.args.get('escopo') or 'dispositivo').strip().lower(),
                caminho_banco=web.db_path(),
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        if resultado is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        resp = jsonify(resultado)
        if usa_filtro_pro:
            resp.headers['Cache-Control'] = 'private, no-store'
        return resp

    _indice_vetorial_cache: dict[str, IndiceVetorialReadOnly | None] = {}
    _provedor_embedding_cache: dict[str, ProvedorEmbeddingVertex] = {}

    def _obter_provedor_embedding_vertex(project: str) -> ProvedorEmbeddingVertex:
        # Um cliente por projeto: recriá-lo a cada busca refazia a conexão com a Vertex AI.
        if project not in _provedor_embedding_cache:
            _provedor_embedding_cache[project] = ProvedorEmbeddingVertex(project=project)
        return _provedor_embedding_cache[project]

    def _obter_indice_vetorial() -> IndiceVetorialReadOnly | None:
        injetado = app.config.get('EMBEDDINGS_INDICE')
        if injetado is not None:
            return injetado
        caminho_cfg = app.config.get('EMBEDDINGS_PATH') or os.environ.get(
            'CONSTITUICAO_EMBEDDINGS_PATH', ''
        )
        if not caminho_cfg:
            return None
        chave = str(caminho_cfg)
        if chave not in _indice_vetorial_cache:
            arq = Path(chave)
            _indice_vetorial_cache[chave] = IndiceVetorialReadOnly(arq) if arq.is_file() else None
        return _indice_vetorial_cache[chave]

    @app.get('/api/busca')
    def api_busca() -> tuple[Response, int] | Response:
        q = (request.args.get('q') or '').strip()
        modo = (request.args.get('modo') or 'fts5').strip().lower()
        if len(q) > 200:
            return jsonify(
                {'erro': "Parâmetro 'q' excede o limite de 200 caracteres.", 'codigo': 400}
            ), 400
        try:
            lim_disp = _parse_int_param('limite_dispositivos', 8, minimo=1, maximo=30)
            lim_julg = _parse_int_param('limite_julgados', 12, minimo=1, maximo=40)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        if modo != 'hibrido' or len(q.split()) < 3:
            resultado = buscar_global(
                q,
                limite_dispositivos=lim_disp,
                limite_julgados=lim_julg,
                caminho_banco=web.db_path(),
            )
            return jsonify(resultado)

        ident = web.gerenciador_auth.obter_identidade_atual()
        if ident is None:
            resp_401 = jsonify(
                {
                    'erro': 'A busca semântica por caso concreto exige conta autenticada.',
                    'codigo': 401,
                    'requer_login': True,
                    'url_entrar': '/entrar',
                }
            )
            resp_401.headers['Cache-Control'] = 'private, no-store'
            return resp_401, 401

        repo = web.gerenciador_auth.obter_repositorio()
        if repo is None:
            return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = web.gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        from ..contas.modelos import competencia_utc
        from ..contas.repositorio import CotaIAEsgotadaError

        comp = competencia_utc()
        limite = direitos.cota_busca_semantica_mensal
        resultado = buscar_global(
            q, limite_dispositivos=30, limite_julgados=lim_julg, caminho_banco=web.db_path()
        )
        try:
            indice = _obter_indice_vetorial()
            provedor = app.config.get('EMBEDDINGS_PROVEDOR')
            if provedor is None and indice is not None and app.config.get('IA_VERTEX_PROJECT'):
                provedor = _obter_provedor_embedding_vertex(str(app.config['IA_VERTEX_PROJECT']))
            disponivel = (
                indice is not None
                and bool(indice.itens)
                and provedor is not None
                and indice.dimensao == provedor.dimensao
                and indice.modelo == provedor.modelo
            )
        except Exception:
            app.logger.warning('Índice semântico indisponível. Mantida a busca textual.')
            disponivel = False
        resultado['modo_efetivo'] = 'fts5_fallback'
        if disponivel:
            chave_q = 'q-' + hashlib.sha256(q.casefold().encode()).hexdigest()
            try:
                uso_sem, ja_debitada = repo.reservar_cota_ia_tipo(
                    usuario.uid, comp, chave_q, 'busca_semantica', limite=limite
                )
            except CotaIAEsgotadaError as exc:
                resp_429 = jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 429,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                    }
                )
                resp_429.headers['Cache-Control'] = 'private, no-store'
                return resp_429, 429
            try:
                vetoriais = indice.buscar(q, provedor=provedor, top_k=30)
                resultado['dispositivos'] = fundir_rrf(
                    resultado['dispositivos'], vetoriais, k=60, limite=lim_disp
                )
                resultado['modo_efetivo'] = 'hibrido'
            except Exception:
                app.logger.warning('Falha na busca semântica. Mantida a busca textual.')
                if not ja_debitada:
                    uso_sem = repo.estornar_cota_ia_tipo(
                        usuario.uid, comp, chave_q, 'busca_semantica', limite=limite
                    )
        else:
            uso_sem = repo.obter_uso_ia_tipo(usuario.uid, comp, 'busca_semantica', limite=limite)
        resultado['dispositivos'] = resultado['dispositivos'][:lim_disp]
        resultado['uso_busca_semantica'] = uso_sem.to_dict()
        resp = jsonify(resultado)
        resp.headers['Cache-Control'] = 'private, no-store'
        return resp
