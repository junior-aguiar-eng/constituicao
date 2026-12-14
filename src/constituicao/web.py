"""Aplicação Web Flask (rotas GET somente leitura + API JSON) — Constituição e o Supremo."""

from __future__ import annotations

import argparse
import os
import re
import secrets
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
from werkzeug.exceptions import HTTPException

from . import SCHEMA_VERSION
from .consultas import (
    buscar_global,
    listar_secoes,
    obter_dispositivo_por_slug,
    obter_estatisticas_gerais,
    obter_timeline_dispositivo,
    obter_titulo,
)
from .db import SchemaIncompativelError, caminho_banco_padrao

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

COOKIE_ULTIMO_TITULO = 'cf_ultimo_titulo'
SECAO_PADRAO = 'titulo-1'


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
    """Factory principal da aplicação Flask com rotas GET estritamente read-only."""
    app = Flask(
        __name__,
        template_folder='templates',
        static_folder='static',
    )
    app.config.update(
        SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),
        DB_PATH=caminho_banco_padrao(),
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
        JSON_SORT_KEYS=False,
    )
    if config:
        app.config.update(config)

    app.jinja_env.globals['partir_texto_dispositivo'] = _partir_texto_dispositivo

    def db_path() -> Path:
        return Path(app.config['DB_PATH'])

    @app.after_request
    def aplicar_headers_seguranca(resp: Response) -> Response:
        resp.headers.setdefault('Content-Security-Policy', CSP_PADRAO)
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return resp

    def _eh_rota_api() -> bool:
        return request.path.startswith('/api/')

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    def erro_cliente(exc: HTTPException) -> tuple[Response | str, int]:
        codigo = exc.code or 400
        mensagens = {
            400: 'Parâmetros inválidos na requisição.',
            404: 'Recurso não encontrado.',
            405: 'Método HTTP não permitido para esta rota.',
            413: 'Corpo da requisição excede o limite permitido.',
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
            'secaoRotuloCurto': dados_titulo['secao']['rotulo_curto'],
            'abertoId': dispositivo_alvo['id']
            if (dispositivo_alvo and dispositivo_alvo['total_julgados'] > 0)
            else None,
            'abertoSlug': dispositivo_alvo['slug'] if dispositivo_alvo else None,
            'rolarParaId': dispositivo_alvo['id'] if dispositivo_alvo else None,
            'destaqueJulgado': julgado_destaque,
            'timelineInicial': timeline_inicial,
        }

        html = render_template(
            'leitor.html',
            secoes=dados_titulo['secoes'],
            secao=dados_titulo['secao'],
            anterior=dados_titulo['anterior'],
            proximo=dados_titulo['proximo'],
            dispositivos=dados_titulo['dispositivos'],
            sumario_itens=dados_titulo['sumario_itens'],
            dispositivo_alvo=dispositivo_alvo,
            estado_inicial=estado_inicial,
        )
        resp = make_response(html)
        resp.set_cookie(
            COOKIE_ULTIMO_TITULO,
            dados_titulo['secao']['id'],
            max_age=60 * 60 * 24 * 90,
            samesite='Lax',
            httponly=True,
        )
        return resp

    @app.get('/')
    def inicio() -> Response:
        secoes = listar_secoes(caminho_banco=db_path())
        ids_validos = {s['id'] for s in secoes}
        preferido = request.cookies.get(COOKIE_ULTIMO_TITULO)
        destino = (
            preferido
            if preferido in ids_validos
            else (SECAO_PADRAO if SECAO_PADRAO in ids_validos else secoes[0]['id'])
        )
        return redirect(url_for('ver_titulo', slug=destino), code=302)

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
