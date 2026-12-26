"""Segurança HTTP (CSP, HSTS, headers), compressão gzip e handlers de erro."""

from __future__ import annotations

import gzip
import re
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from ..db import SchemaIncompativelError

if TYPE_CHECKING:
    from .contexto import ContextoWeb

RE_HOST_SEGURO = re.compile(r'^[A-Za-z0-9.-]+(?::\d{1,5})?$')
RE_CARACTERES_PROIBIDOS_URL = re.compile(r'[\s;"\'<>\\]')


def _url_https_segura(url: str) -> str | None:
    """Valida URL HTTPS segura (sem quebras de linha, espaços ou delimitadores CSP/HTML)."""
    limpa = url.strip()
    if not limpa or RE_CARACTERES_PROIBIDOS_URL.search(limpa):
        return None
    parsed = urlparse(limpa)
    if parsed.scheme != 'https' or not parsed.netloc or '@' in parsed.netloc:
        return None
    if not RE_HOST_SEGURO.match(parsed.netloc):
        return None
    return limpa


def _origem_https_segura(url: str) -> str | None:
    """Extrai origem `https://host` validada para diretivas CSP (rejeita delimitadores)."""
    limpa = _url_https_segura(url)
    if not limpa:
        return None
    parsed = urlparse(limpa)
    return f'https://{parsed.netloc}'


MIMES_COMPRIMIVEIS: frozenset[str] = frozenset(
    {
        'text/html',
        'text/css',
        'text/plain',
        'text/xml',
        'text/javascript',
        'application/javascript',
        'application/json',
        'application/manifest+json',
        'application/xml',
        'image/svg+xml',
    }
)
TAMANHO_MINIMO_COMPRESSAO = 1024

ROTAS_AUTH_FIREBASE: frozenset[str] = frozenset({'/entrar', '/criar-conta', '/recuperar-senha'})


def _montar_csp(
    *,
    newsletter_action: str = '',
    analytics_script_src: str = '',
    incluir_firebase_auth: bool = False,
    firebase_auth_domain: str = '',
) -> str:
    form_actions = ["'self'"]
    script_srcs = ["'self'"]
    connect_srcs = ["'self'"]
    frame_srcs: list[str] = []

    origem_news = _origem_https_segura(newsletter_action)
    if origem_news:
        form_actions.append(origem_news)

    origem_analytics = _origem_https_segura(analytics_script_src)
    if origem_analytics:
        script_srcs.append(origem_analytics)
        connect_srcs.append(origem_analytics)

    if incluir_firebase_auth:
        script_srcs.extend(['https://www.gstatic.com', 'https://apis.google.com'])
        connect_srcs.extend(
            [
                'https://identitytoolkit.googleapis.com',
                'https://securetoken.googleapis.com',
                'https://www.googleapis.com',
            ]
        )
        frame_srcs.extend(['https://accounts.google.com', 'https://*.firebaseapp.com'])
        dom_limpo = firebase_auth_domain.strip()
        if dom_limpo and RE_HOST_SEGURO.match(dom_limpo):
            frame_srcs.append(f'https://{dom_limpo}')

    partes = [
        "default-src 'self'",
        "img-src 'self' data:",
        "style-src 'self'",
        f'script-src {" ".join(script_srcs)}',
        f'connect-src {" ".join(connect_srcs)}',
        "base-uri 'self'",
        "frame-ancestors 'none'",
        f'form-action {" ".join(form_actions)}',
    ]
    if frame_srcs:
        partes.append(f'frame-src {" ".join(frame_srcs)}')
    return '; '.join(partes)


def registrar_seguranca_e_erros(app: Flask, web: ContextoWeb) -> None:
    """Registra headers de segurança, compressão gzip e handlers padronizados de erro."""

    def _eh_rota_api() -> bool:
        return request.path.startswith('/api/')

    def _eh_rota_privada() -> bool:
        exatas = (
            *ROTAS_AUTH_FIREBASE,
            '/revisao',
            '/conta',
            '/admin',
            '/planos/sucesso',
            '/planos/cancelado',
        )
        prefixos = (
            '/revisao/',
            '/api/revisao',
            '/conta/',
            '/admin/',
            '/api/auth/',
            '/api/conta/',
            '/api/billing/',
            '/api/admin/',
            '/api/ia/',
        )
        return request.path in exatas or request.path.startswith(prefixos)

    @app.after_request
    def aplicar_headers_seguranca(resp: Response) -> Response:
        incluir_fb = request.path in ROTAS_AUTH_FIREBASE
        csp_dinamica = _montar_csp(
            newsletter_action=str(app.config.get('NEWSLETTER_ACTION') or ''),
            analytics_script_src=str(app.config.get('ANALYTICS_SCRIPT_SRC') or ''),
            incluir_firebase_auth=incluir_fb,
            firebase_auth_domain=str(app.config.get('FIREBASE_AUTH_DOMAIN') or ''),
        )
        resp.headers.setdefault('Content-Security-Policy', csp_dinamica)
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        if app.config.get('SESSION_COOKIE_SECURE'):
            resp.headers.setdefault(
                'Strict-Transport-Security', 'max-age=31536000; includeSubDomains'
            )
        if _eh_rota_privada():
            resp.headers['Cache-Control'] = 'private, no-store'
        elif request.path == '/saude':
            resp.headers['Cache-Control'] = 'no-store'
        elif (
            request.path.startswith('/static/') or request.path == '/favicon.ico'
        ) and resp.status_code == 200:
            resp.headers['Cache-Control'] = 'public, max-age=86400, s-maxage=86400'
        elif request.method == 'GET' and resp.status_code == 200:
            resp.headers.setdefault('Cache-Control', 'public, max-age=300, s-maxage=3600')
        return comprimir_resposta(resp)

    def comprimir_resposta(resp: Response) -> Response:
        """Comprime respostas públicas de texto com gzip.

        Rotas privadas ficam de fora: elas trazem o token CSRF, e comprimir segredo junto com
        texto controlado por terceiros permite inferi-lo pelo tamanho da resposta (BREACH).
        """
        if (
            request.method != 'GET'
            or resp.status_code != 200
            or resp.mimetype not in MIMES_COMPRIMIVEIS
            or resp.headers.get('Content-Encoding')
            or _eh_rota_privada()
        ):
            return resp
        resp.vary.add('Accept-Encoding')
        if not request.accept_encodings.quality('gzip'):
            return resp
        resp.direct_passthrough = False
        corpo = resp.get_data()
        if len(corpo) < TAMANHO_MINIMO_COMPRESSAO:
            return resp
        etag, _ = resp.get_etag()
        resp.set_data(gzip.compress(corpo, compresslevel=6, mtime=0))
        resp.headers['Content-Encoding'] = 'gzip'
        if etag:
            resp.set_etag(etag, weak=True)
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
