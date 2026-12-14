"""Aplicação Web Flask (leitura read-only + painel editorial protegido /revisao)."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import re
import secrets
import time
import unicodedata
from collections import deque
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import SCHEMA_VERSION
from .consultas import (
    buscar_global,
    listar_secoes,
    listar_slugs_para_sitemap,
    obter_dispositivo_por_slug,
    obter_estatisticas_gerais,
    obter_timeline_dispositivo,
    obter_titulo,
)
from .db import SchemaIncompativelError, caminho_banco_padrao
from .ingestao import CATEGORIAS_MAPA
from .persistencia_gcs import PersistenciaGCSError, sincronizar_se_configurado
from .vigilancia.editorial import (
    CandidatoNaoEncontradoError,
    ConflitoEditorialError,
    EditorialError,
    decidir_candidato,
    detalhar_candidato,
    listar_candidatos,
    resumo_execucoes_vigilancia,
)

CSP_PADRAO = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self'; "
    "script-src 'self'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)

RE_LEAD_DISPOSITIVO = re.compile(
    r'^(Art\.\s*[0-9A-Z]+[º°]?(?:-[A-Z]+)?\s*[—\u2013-]|'
    r'Parágrafo\s+único\.?\s*[—\u2013-]?|'
    r'(?:\d+\)\s*)?§\s*(?:[0-9]+[º°]?(?:-[A-Z]+)?|[IVX]+)\s*[—\u2013-]?|'
    r'(?:[IVXLCDM]+|ii|iii|iv|vi|vii|viii|ix|xi|xii)\s*[—\u2013\-\)]|'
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


def _agrupar_timeline_ssr(
    timeline: dict[str, Any] | None,
    julgado_destaque: str | None,
) -> list[dict[str, Any]]:
    if not timeline:
        return []
    destaque_norm = _normalizar_ssr(julgado_destaque) if julgado_destaque else ''
    grupos: list[dict[str, Any]] = []
    por_ano: dict[str, dict[str, Any]] = {}
    for j in timeline.get('julgados') or []:
        chave_ano = str(j['ano']) if j.get('ano') else 'S/ data'
        if chave_ano not in por_ano:
            g = {'ano': chave_ano, 'itens': [], 'tem_vinculante': False}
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
        g = por_ano[chave_ano]
        g['itens'].append(item)
        if j.get('vinculante'):
            g['tem_vinculante'] = True
    return grupos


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


def criar_app(config: dict[str, Any] | None = None) -> Flask:
    """Factory principal da aplicação Flask (rotas GET estritamente read-only)."""
    app = Flask(
        __name__,
        template_folder='templates',
        static_folder='static',
    )
    secret_env = os.environ.get('CONSTITUICAO_SECRET_KEY') or os.environ.get('SECRET_KEY')
    revisao_token_env = (os.environ.get('CONSTITUICAO_REVISAO_TOKEN') or '').strip()
    env_atual = (os.environ.get('CONSTITUICAO_ENV') or 'development').strip().lower()
    eh_producao = env_atual == 'production'
    public_url_env = (os.environ.get('CONSTITUICAO_PUBLIC_URL') or '').strip().rstrip('/')
    app.config.update(
        SECRET_KEY=secret_env or secrets.token_hex(32),
        DB_PATH=caminho_banco_padrao(),
        REVISAO_TOKEN=revisao_token_env,
        PUBLIC_BASE_URL=public_url_env,
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
        JSON_SORT_KEYS=False,
        SESSION_COOKIE_NAME='__session',
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=eh_producao,
    )
    if config:
        app.config.update(config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    app.jinja_env.globals['partir_texto_dispositivo'] = _partir_texto_dispositivo

    static_dir = Path(app.static_folder or (Path(__file__).resolve().parent / 'static'))
    cache_hashes_static: dict[str, str] = {}

    def _hash_asset(filename: str) -> str:
        if filename in cache_hashes_static:
            return cache_hashes_static[filename]
        alvo = static_dir / filename
        if alvo.is_file():
            digest = hashlib.sha256(alvo.read_bytes()).hexdigest()[:10]
            cache_hashes_static[filename] = digest
            return digest
        return ''

    def asset_url(filename: str) -> str:
        base_static = url_for('static', filename=filename)
        v = _hash_asset(filename)
        return f'{base_static}?v={v}' if v else base_static

    app.jinja_env.globals['asset_url'] = asset_url

    # Rate-limit em memória para tentativas falhas de login editorial (por IP)
    max_tentativas_login = 10
    janela_login_seg = 15 * 60
    falhas_login_por_ip: dict[str, deque[float]] = {}

    def _ip_cliente() -> str:
        return (request.remote_addr or 'desconhecido').strip()

    def _login_bloqueado(ip: str) -> bool:
        agora = time.monotonic()
        hist = falhas_login_por_ip.get(ip)
        if not hist:
            return False
        while hist and (agora - hist[0]) > janela_login_seg:
            hist.popleft()
        return len(hist) >= max_tentativas_login

    def _registrar_falha_login(ip: str) -> None:
        agora = time.monotonic()
        hist = falhas_login_por_ip.setdefault(ip, deque())
        while hist and (agora - hist[0]) > janela_login_seg:
            hist.popleft()
        hist.append(agora)

    def _limpar_falhas_login(ip: str) -> None:
        falhas_login_por_ip.pop(ip, None)

    def db_path() -> Path:
        return Path(app.config['DB_PATH'])

    def token_revisao_configurado() -> str:
        return str(app.config.get('REVISAO_TOKEN') or '').strip()

    def _garantir_csrf() -> str:
        tok = session.get('csrf_token')
        if not tok:
            tok = secrets.token_urlsafe(32)
            session['csrf_token'] = tok
        return str(tok)

    def _validar_csrf(recebido: str | None) -> bool:
        esperado = str(session.get('csrf_token') or '')
        return bool(esperado and recebido and hmac.compare_digest(esperado, recebido))

    def _bearer_valido(token_config: str) -> bool:
        auth = request.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            return False
        fornecido = auth.removeprefix('Bearer ').strip()
        return bool(fornecido and hmac.compare_digest(token_config, fornecido))

    def _sessao_editorial_valida() -> bool:
        return bool(session.get('revisao_autenticado') is True)

    def _eh_rota_api() -> bool:
        return request.path.startswith('/api/')

    def _eh_rota_revisao() -> bool:
        return request.path.startswith('/revisao') or request.path.startswith('/api/revisao')

    def base_url_publica() -> str:
        configurada = str(app.config.get('PUBLIC_BASE_URL') or '').strip().rstrip('/')
        if configurada:
            return configurada
        return request.url_root.rstrip('/')

    @app.after_request
    def aplicar_headers_seguranca(resp: Response) -> Response:
        resp.headers.setdefault('Content-Security-Policy', CSP_PADRAO)
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        if app.config.get('SESSION_COOKIE_SECURE'):
            resp.headers.setdefault(
                'Strict-Transport-Security', 'max-age=31536000; includeSubDomains'
            )
        if _eh_rota_revisao():
            resp.headers['Cache-Control'] = 'private, no-store'
        elif request.path == '/saude':
            resp.headers['Cache-Control'] = 'no-store'
        elif (
            request.path.startswith('/static/') or request.path == '/favicon.ico'
        ) and resp.status_code == 200:
            resp.headers['Cache-Control'] = 'public, max-age=86400, s-maxage=86400'
        elif request.method == 'GET' and resp.status_code == 200:
            resp.headers.setdefault('Cache-Control', 'public, max-age=300, s-maxage=3600')
        return resp

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(409)
    @app.errorhandler(413)
    @app.errorhandler(429)
    @app.errorhandler(503)
    def erro_cliente(exc: HTTPException) -> tuple[Response | str, int]:
        codigo = exc.code or 400
        mensagens = {
            400: 'Parâmetros inválidos na requisição.',
            401: 'Autenticação editorial obrigatória.',
            403: 'Acesso ou token CSRF inválido.',
            404: 'Recurso não encontrado.',
            405: 'Método HTTP não permitido para esta rota.',
            409: 'Conflito: operação já executada anteriormente.',
            413: 'Corpo da requisição excede o limite permitido.',
            429: 'Muitas tentativas de acesso. Aguarde alguns minutos e tente novamente.',
            503: 'Serviço editorial indisponível: configure CONSTITUICAO_REVISAO_TOKEN.',
        }
        mensagem = (
            exc.description
            if isinstance(exc.description, str) and _eh_rota_api()
            else mensagens.get(codigo, 'Erro na requisição.')
        )
        if _eh_rota_api():
            return jsonify({'erro': mensagem, 'codigo': codigo}), codigo
        return render_template('erro.html', codigo=codigo, mensagem=mensagem), codigo

    @app.errorhandler(SchemaIncompativelError)
    @app.errorhandler(FileNotFoundError)
    def erro_banco_indisponivel(exc: Exception) -> tuple[Response | str, int]:
        mensagem = str(exc)
        if _eh_rota_api():
            return jsonify({'erro': mensagem, 'codigo': 500}), 500
        return render_template('erro.html', codigo=500, mensagem=mensagem), 500

    @app.errorhandler(500)
    def erro_interno(_exc: Exception) -> tuple[Response | str, int]:
        mensagem = 'Erro interno inesperado ao consultar a base constitucional.'
        if _eh_rota_api():
            return jsonify({'erro': mensagem, 'codigo': 500}), 500
        return render_template('erro.html', codigo=500, mensagem=mensagem), 500

    def _renderizar_leitor(
        secao_id: str,
        *,
        dispositivo_alvo: dict[str, Any] | None = None,
        julgado_destaque: str | None = None,
    ) -> Response:
        dados_titulo = obter_titulo(secao_id, caminho_banco=db_path())
        if dados_titulo is None:
            abort(404)

        timeline_inicial: dict[str, Any] | None = None
        if dispositivo_alvo and dispositivo_alvo['total_julgados'] > 0:
            timeline_inicial = obter_timeline_dispositivo(
                dispositivo_alvo['id'],
                offset=0,
                limit=6,
                ordem='desc',
                destaque=julgado_destaque,
                caminho_banco=db_path(),
            )

        estado_inicial = {
            'secaoId': dados_titulo['secao']['id'],
            'secaoRotulo': dados_titulo['secao']['rotulo'],
            'secaoRotuloCurto': dados_titulo['secao']['rotulo_curto'],
            'abertoId': (
                dispositivo_alvo['id']
                if (dispositivo_alvo and dispositivo_alvo['total_julgados'] > 0)
                else None
            ),
            'abertoSlug': dispositivo_alvo['slug'] if dispositivo_alvo else None,
            'rolarParaId': dispositivo_alvo['id'] if dispositivo_alvo else None,
            'destaqueJulgado': julgado_destaque,
            'timelineInicial': timeline_inicial,
        }
        timeline_grupos_ssr = _agrupar_timeline_ssr(timeline_inicial, julgado_destaque)

        base = base_url_publica()
        og_image_url = f'{base}{asset_url("img/og-card.png")}'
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
            estado_inicial=estado_inicial,
            canonical_url=canonical_url,
            seo_titulo=seo_titulo,
            seo_descricao=seo_descricao,
            og_image_url=og_image_url,
            seo_jsonld=seo_jsonld,
        )
        return make_response(html)

    # --- Rotas públicas de leitura (100% read-only) ---

    @app.get('/favicon.ico')
    def favicon_ico() -> Response:
        return send_from_directory(
            static_dir / 'img',
            'favicon.ico',
            mimetype='image/x-icon',
        )

    @app.get('/')
    def inicio() -> Response:
        secoes = listar_secoes(caminho_banco=db_path())
        ids_validos = {s['id'] for s in secoes}
        destino = SECAO_PADRAO if SECAO_PADRAO in ids_validos else secoes[0]['id']
        return redirect(url_for('ver_titulo', slug=destino), code=302)

    @app.get('/robots.txt')
    def robots_txt() -> Response:
        base = base_url_publica()
        conteudo = (
            'User-agent: *\n'
            'Allow: /\n'
            'Disallow: /revisao\n'
            'Disallow: /api/\n'
            'Disallow: /saude\n'
            f'Sitemap: {base}/sitemap.xml\n'
        )
        return Response(conteudo, mimetype='text/plain; charset=utf-8')

    @app.get('/sitemap.xml')
    def sitemap_xml() -> Response:
        base = base_url_publica()
        slugs = listar_slugs_para_sitemap(caminho_banco=db_path())
        linhas = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        ]
        for sec_id in slugs['secoes']:
            loc = xml_escape(f'{base}/titulo/{sec_id}')
            linhas.append(f'  <url><loc>{loc}</loc><priority>0.9</priority></url>')
        for disp_slug in slugs['dispositivos']:
            loc = xml_escape(f'{base}/cf/{disp_slug}')
            linhas.append(f'  <url><loc>{loc}</loc><priority>0.8</priority></url>')
        linhas.append('</urlset>')
        return Response('\n'.join(linhas) + '\n', mimetype='application/xml; charset=utf-8')

    @app.get('/titulo/<slug>')
    def ver_titulo(slug: str) -> Response:
        return _renderizar_leitor(slug)

    @app.get('/cf/<slug_dispositivo>')
    def ver_dispositivo(slug_dispositivo: str) -> Response:
        dispositivo = obter_dispositivo_por_slug(slug_dispositivo, caminho_banco=db_path())
        if dispositivo is None:
            abort(404)
        julgado_destaque = (request.args.get('julgado') or '').strip() or None
        return _renderizar_leitor(
            dispositivo['secao_id'],
            dispositivo_alvo=dispositivo,
            julgado_destaque=julgado_destaque,
        )

    @app.get('/saude')
    def saude() -> Response:
        stats = obter_estatisticas_gerais(caminho_banco=db_path())
        return jsonify({'status': 'ok', 'schema_version': SCHEMA_VERSION, **stats})

    @app.get('/api/secoes')
    def api_secoes() -> Response:
        return jsonify({'secoes': listar_secoes(caminho_banco=db_path())})

    @app.get('/api/dispositivos/<identificador>/timeline')
    def api_timeline(identificador: str) -> tuple[Response, int] | Response:
        categoria = (request.args.get('categoria') or 'todas').strip() or 'todas'
        q = (request.args.get('q') or '').strip()
        ordem = (request.args.get('ordem') or 'desc').strip().lower()
        destaque = (request.args.get('destaque') or '').strip() or None

        if len(q) > 200:
            return jsonify(
                {'erro': "Parâmetro 'q' excede o limite de 200 caracteres.", 'codigo': 400}
            ), 400

        try:
            offset = _parse_int_param('offset', 0, minimo=0, maximo=10000)
            limit = _parse_int_param('limit', 6, minimo=1, maximo=100)
            resultado = obter_timeline_dispositivo(
                identificador,
                categoria=categoria,
                q=q,
                ordem=ordem,
                offset=offset,
                limit=limit,
                destaque=destaque,
                caminho_banco=db_path(),
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        if resultado is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        return jsonify(resultado)

    @app.get('/api/busca')
    def api_busca() -> tuple[Response, int] | Response:
        q = (request.args.get('q') or '').strip()
        if len(q) > 200:
            return jsonify(
                {'erro': "Parâmetro 'q' excede o limite de 200 caracteres.", 'codigo': 400}
            ), 400
        try:
            lim_disp = _parse_int_param('limite_dispositivos', 8, minimo=1, maximo=30)
            lim_julg = _parse_int_param('limite_julgados', 12, minimo=1, maximo=40)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        resultado = buscar_global(
            q,
            limite_dispositivos=lim_disp,
            limite_julgados=lim_julg,
            caminho_banco=db_path(),
        )
        return jsonify(resultado)

    # --- Camada 2: Painel Editorial Protegido (/revisao e /api/revisao/*) ---

    def _exigir_api_revisao() -> tuple[Response, int] | None:
        token_cfg = token_revisao_configurado()
        if not token_cfg:
            return jsonify(
                {
                    'erro': (
                        'Painel editorial bloqueado: defina CONSTITUICAO_REVISAO_TOKEN '
                        'no ambiente antes de habilitar a revisão.'
                    ),
                    'codigo': 503,
                }
            ), 503
        if _bearer_valido(token_cfg) or _sessao_editorial_valida():
            return None
        return jsonify({'erro': 'Autenticação editorial obrigatória.', 'codigo': 401}), 401

    @app.route('/revisao/entrar', methods=['GET', 'POST'])
    def revisao_entrar() -> Response | tuple[str, int] | str:
        token_cfg = token_revisao_configurado()
        if not token_cfg:
            abort(503)

        erro_login: str | None = None
        status_code = 200
        if request.method == 'POST':
            ip = _ip_cliente()
            if _login_bloqueado(ip):
                erro_login = (
                    'Muitas tentativas inválidas consecutivas. '
                    'Aguarde 15 minutos antes de tentar novamente.'
                )
                status_code = 429
            else:
                token_enviado = (request.form.get('token') or '').strip()
                revisor = (request.form.get('revisor') or '').strip() or 'Editor'
                if token_enviado and hmac.compare_digest(token_cfg, token_enviado):
                    _limpar_falhas_login(ip)
                    session['revisao_autenticado'] = True
                    session['revisor'] = revisor[:80]
                    session['csrf_token'] = secrets.token_urlsafe(32)
                    return redirect(url_for('revisao_painel'), code=302)
                _registrar_falha_login(ip)
                erro_login = 'Token editorial inválido.'
                status_code = 401

        return render_template('revisao_login.html', erro=erro_login), status_code

    @app.post('/revisao/sair')
    def revisao_sair() -> Response:
        if not _validar_csrf(request.form.get('csrf_token')):
            abort(403)
        session.pop('revisao_autenticado', None)
        session.pop('revisor', None)
        session.pop('csrf_token', None)
        return redirect(url_for('revisao_entrar'), code=302)

    @app.get('/revisao')
    def revisao_painel() -> Response | str:
        token_cfg = token_revisao_configurado()
        if not token_cfg:
            abort(503)
        if not _sessao_editorial_valida():
            return redirect(url_for('revisao_entrar'), code=302)

        estado_filtro = (request.args.get('estado') or 'pendente').strip()
        prioridade_filtro = (request.args.get('prioridade') or 'todas').strip()
        fonte_filtro = (request.args.get('fonte') or 'todas').strip()
        aviso = (request.args.get('aviso') or '').strip() or None
        erro = (request.args.get('erro') or '').strip() or None

        lista = listar_candidatos(
            estado=estado_filtro,
            prioridade=prioridade_filtro,
            fonte=fonte_filtro,
            limite=60,
            caminho_banco=db_path(),
        )
        resumo_exec = resumo_execucoes_vigilancia(limite=8, caminho_banco=db_path())

        return render_template(
            'revisao.html',
            revisor=session.get('revisor', 'Editor'),
            csrf_token=_garantir_csrf(),
            estado_filtro=estado_filtro,
            prioridade_filtro=prioridade_filtro,
            fonte_filtro=fonte_filtro,
            contagens=lista['contagens'],
            candidatos=lista['candidatos'],
            execucoes=resumo_exec['execucoes'],
            categorias_stf=list(CATEGORIAS_MAPA.keys()),
            aviso=aviso,
            erro=erro,
        )

    @app.post('/revisao/decidir')
    def revisao_decidir_form() -> Response:
        token_cfg = token_revisao_configurado()
        if not token_cfg:
            abort(503)
        if not _sessao_editorial_valida():
            return redirect(url_for('revisao_entrar'), code=302)
        if not _validar_csrf(request.form.get('csrf_token')):
            abort(403)

        chave = (request.form.get('chave') or '').strip()
        decisao = (request.form.get('decisao') or '').strip()
        disp_select = (request.form.get('dispositivo_id_select') or '').strip()
        disp_manual = (request.form.get('dispositivo_id_final') or '').strip()
        disp_final = disp_manual or disp_select or None
        motivo = (request.form.get('motivo') or '').strip() or None
        categoria_stf = (request.form.get('categoria_stf') or '').strip() or None
        revisor = str(session.get('revisor') or 'Editor')

        try:
            res = decidir_candidato(
                chave,
                decisao=decisao,
                revisor=revisor,
                dispositivo_id_final=disp_final,
                motivo=motivo,
                categoria_stf=categoria_stf,
                caminho_banco=db_path(),
            )
            erro_gcs: str | None = None
            try:
                sincronizar_se_configurado(db_path())
            except PersistenciaGCSError as exc_gcs:
                app.logger.warning('Falha ao sincronizar snapshot GCS após revisão: %s', exc_gcs)
                erro_gcs = (
                    'Decisão gravada localmente, mas a sincronização do snapshot com o GCS '
                    f'falhou ({exc_gcs}). Verifique os logs antes de reciclar a instância.'
                )
            msg = f'Decisão registrada ({res.decisao}) para {res.candidato_chave}' + (
                f' em /cf/{res.dispositivo_slug}.' if res.dispositivo_slug else '.'
            )
            if erro_gcs:
                return redirect(url_for('revisao_painel', aviso=msg, erro=erro_gcs), code=302)
            return redirect(url_for('revisao_painel', aviso=msg), code=302)
        except EditorialError as exc:
            return redirect(url_for('revisao_painel', erro=str(exc)), code=302)

    @app.get('/api/revisao/candidatos')
    def api_revisao_listar() -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        try:
            limite = _parse_int_param('limite', 50, minimo=1, maximo=200)
            dados = listar_candidatos(
                estado=(request.args.get('estado') or 'pendente').strip(),
                prioridade=(request.args.get('prioridade') or 'todas').strip(),
                fonte=(request.args.get('fonte') or 'todas').strip(),
                limite=limite,
                caminho_banco=db_path(),
            )
        except (ValueError, EditorialError) as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify(dados)

    @app.get('/api/revisao/candidatos/<path:chave>')
    def api_revisao_detalhar(chave: str) -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        det = detalhar_candidato(chave, caminho_banco=db_path())
        if det is None:
            return jsonify({'erro': 'Candidato não encontrado.', 'codigo': 404}), 404
        return jsonify(det)

    @app.get('/api/revisao/execucoes')
    def api_revisao_execucoes() -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        try:
            limite = _parse_int_param('limite', 15, minimo=1, maximo=50)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify(resumo_execucoes_vigilancia(limite=limite, caminho_banco=db_path()))

    @app.post('/api/revisao/candidatos/<path:chave>/decisao')
    def api_revisao_decidir(chave: str) -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio

        token_cfg = token_revisao_configurado()
        usou_bearer = _bearer_valido(token_cfg)
        if not usou_bearer and not _validar_csrf(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        revisor = str(corpo.get('revisor') or session.get('revisor') or '').strip()
        try:
            res = decidir_candidato(
                chave,
                decisao=str(corpo.get('decisao') or ''),
                revisor=revisor,
                dispositivo_id_final=corpo.get('dispositivo_id_final'),
                motivo=corpo.get('motivo'),
                categoria_stf=corpo.get('categoria_stf'),
                caminho_banco=db_path(),
            )
        except CandidatoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ConflitoEditorialError as exc:
            return jsonify({'erro': str(exc), 'codigo': 409}), 409
        except EditorialError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        payload = res.como_dict()
        try:
            sha_gcs = sincronizar_se_configurado(db_path())
            payload['sincronizado_gcs'] = True
            if sha_gcs:
                payload['sha256_gcs'] = sha_gcs
        except PersistenciaGCSError as exc_gcs:
            app.logger.warning('Falha ao sincronizar snapshot GCS após revisão API: %s', exc_gcs)
            payload['sincronizado_gcs'] = False
            payload['aviso_gcs'] = f'Falha ao sincronizar snapshot com o GCS: {exc_gcs}'
        return jsonify(payload), 200

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.web',
        description='Inicia o servidor web local de Constituição e o Supremo.',
    )
    parser.add_argument('--host', default='127.0.0.1', help='Host de escuta (padrão: 127.0.0.1).')
    parser.add_argument('--port', type=int, default=5000, help='Porta HTTP (padrão: 5000).')
    parser.add_argument('--db', default=None, help='Caminho alternativo do banco SQLite.')
    parser.add_argument('--debug', action='store_true', help='Ativa modo debug do Flask.')
    args = parser.parse_args(argv)

    cfg: dict[str, Any] = {}
    if args.db:
        cfg['DB_PATH'] = Path(args.db)
    app = criar_app(cfg)
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
