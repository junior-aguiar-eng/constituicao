"""Aplicação Web Flask (leitura read-only + painel editorial protegido /revisao)."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import mimetypes
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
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
from .admin.rotas_admin import registrar_rotas_admin
from .billing.rotas_billing import GerenciadorBillingStripe, registrar_rotas_billing
from .consultas import (
    buscar_global,
    listar_atualizacoes_editoriais,
    listar_dispositivos_destaque,
    listar_secoes,
    listar_slugs_para_sitemap,
    listar_sumulas_vinculantes,
    listar_temas_repercussao_geral,
    numero_sumula_consultado,
    obter_dispositivo_por_slug,
    obter_estatisticas_gerais,
    obter_previa_dispositivo,
    obter_remissoes_dispositivo,
    obter_timeline_dispositivo,
    obter_titulo,
)
from .contas.auth_firebase import sincronizar_usuario_login
from .contas.modelos import calcular_direitos_plano
from .contas.rotas_conta import GerenciadorSessaoFirebase, registrar_rotas_auth
from .contas.rotas_painel_conta import registrar_rotas_painel_conta
from .contas.servicos_conta import (
    avaliar_alertas_pos_revisao,
    obter_notificador_alertas_env,
)
from .db import SchemaIncompativelError, caminho_banco_padrao, conectar
from .editorial.redacoes import mudancas_do_dispositivo
from .embeddings import (
    IndiceVetorialReadOnly,
    ProvedorEmbeddingVertex,
    fundir_rrf,
)
from .ia.rotas_ia import GerenciadorIAExplicacao, registrar_rotas_ia
from .ia.schema_explicacao import LOCATION_VERTEX_PADRAO, MODELO_GEMINI_PADRAO
from .ia.servico_explicacao import LIMITE_GLOBAL_IA_PADRAO
from .ingestao import CATEGORIAS_MAPA
from .leis import leis_do_dispositivo, obter_lei
from .numeracao import localizar_por_endereco
from .persistencia_gcs import PersistenciaGCSError, sincronizar_se_configurado
from .sumulas_vinculantes import SUMULAS_SEM_EFEITO
from .vigilancia.editorial import (
    CandidatoNaoEncontradoError,
    ConflitoEditorialError,
    EditorialError,
    buscar_vinculos_publicados,
    decidir_candidato,
    detalhar_candidato,
    listar_candidatos,
    remover_vinculo_publicado,
    resumo_execucoes_vigilancia,
)

RE_HOST_SEGURO = re.compile(r'^[A-Za-z0-9.-]+(?::\d{1,5})?$')
RE_CARACTERES_PROIBIDOS_URL = re.compile(r'[\s;"\'<>\\]')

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


def criar_app(config: dict[str, Any] | None = None) -> Flask:
    """Factory principal da aplicação Flask (rotas GET estritamente read-only)."""
    mimetypes.add_type('font/woff2', '.woff2')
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
    newsletter_env = (os.environ.get('CONSTITUICAO_NEWSLETTER_ACTION') or '').strip()
    analytics_src_env = (os.environ.get('CONSTITUICAO_ANALYTICS_SCRIPT') or '').strip()
    analytics_dom_env = (os.environ.get('CONSTITUICAO_ANALYTICS_DOMAIN') or '').strip()
    fb_api_key_env = (os.environ.get('FIREBASE_WEB_API_KEY') or '').strip()
    fb_auth_dom_env = (os.environ.get('FIREBASE_AUTH_DOMAIN') or '').strip()
    fb_proj_env = (os.environ.get('FIREBASE_PROJECT_ID') or '').strip()
    app.config.update(
        SECRET_KEY=secret_env or secrets.token_hex(32),
        DB_PATH=caminho_banco_padrao(),
        REVISAO_TOKEN=revisao_token_env,
        PUBLIC_BASE_URL=public_url_env,
        NEWSLETTER_ACTION=newsletter_env,
        ANALYTICS_SCRIPT_SRC=analytics_src_env,
        ANALYTICS_DOMAIN=analytics_dom_env,
        FIREBASE_WEB_API_KEY=fb_api_key_env,
        FIREBASE_AUTH_DOMAIN=fb_auth_dom_env,
        FIREBASE_PROJECT_ID=fb_proj_env,
        IA_COTA_GRATUITO=int(os.environ.get('IA_COTA_GRATUITO') or 5),
        IA_COTA_PRO=int(os.environ.get('IA_COTA_PRO') or 150),
        IA_COTA_B2B=int(os.environ.get('IA_COTA_B2B') or 300),
        IA_VERTEX_PROJECT=(os.environ.get('IA_VERTEX_PROJECT') or '').strip(),
        IA_VERTEX_LOCATION=(os.environ.get('IA_VERTEX_LOCATION') or LOCATION_VERTEX_PADRAO).strip(),
        IA_MODELO_GEMINI=(os.environ.get('IA_MODELO_GEMINI') or MODELO_GEMINI_PADRAO).strip(),
        IA_THINKING_LEVEL=(os.environ.get('IA_THINKING_LEVEL') or 'LOW').strip().upper(),
        IA_MAX_OUTPUT_TOKENS=int(os.environ.get('IA_MAX_OUTPUT_TOKENS') or 6144),
        GEMINI_API_KEY=(os.environ.get('GEMINI_API_KEY') or '').strip(),
        IA_LIMITE_GLOBAL_GERACOES_MES=int(
            os.environ.get('IA_LIMITE_GLOBAL_GERACOES_MES') or LIMITE_GLOBAL_IA_PADRAO
        ),
        IA_LIMITE_GLOBAL_DEDICADA_MES=int(os.environ.get('IA_LIMITE_GLOBAL_DEDICADA_MES') or 2500),
        STRIPE_SECRET_KEY=(os.environ.get('STRIPE_SECRET_KEY') or '').strip(),
        STRIPE_WEBHOOK_SECRET=(os.environ.get('STRIPE_WEBHOOK_SECRET') or '').strip(),
        STRIPE_PRICE_PRO_MENSAL=(os.environ.get('STRIPE_PRICE_PRO_MENSAL') or '').strip(),
        STRIPE_PRICE_PRO_ANUAL=(os.environ.get('STRIPE_PRICE_PRO_ANUAL') or '').strip(),
        STRIPE_PRICE_PRO_PIX_ANUAL=(os.environ.get('STRIPE_PRICE_PRO_PIX_ANUAL') or '').strip(),
        STRIPE_PRICE_PRO_PLUS_MENSAL=(os.environ.get('STRIPE_PRICE_PRO_PLUS_MENSAL') or '').strip(),
        STRIPE_PRICE_PRO_PLUS_ANUAL=(os.environ.get('STRIPE_PRICE_PRO_PLUS_ANUAL') or '').strip(),
        STRIPE_PRICE_PRO_PLUS_PIX_ANUAL=(
            os.environ.get('STRIPE_PRICE_PRO_PLUS_PIX_ANUAL') or ''
        ).strip(),
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
        JSON_SORT_KEYS=False,
        SESSION_COOKIE_NAME='__session',
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=eh_producao,
    )
    if os.environ.get('IA_LIMITE_GLOBAL_COMPARTILHADA_MES'):
        app.config['IA_LIMITE_GLOBAL_COMPARTILHADA_MES'] = int(
            os.environ['IA_LIMITE_GLOBAL_COMPARTILHADA_MES']
        )
    if config:
        app.config.update(config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    gerenciador_auth = GerenciadorSessaoFirebase(app)
    gerenciador_billing = GerenciadorBillingStripe(app, gerenciador_auth)
    gerenciador_ia = GerenciadorIAExplicacao(app)
    app.extensions['auth_firebase'] = gerenciador_auth
    app.extensions['billing_stripe'] = gerenciador_billing
    app.extensions['ia_explicacao'] = gerenciador_ia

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

    @app.context_processor
    def injetar_telemetria_opcional() -> dict[str, str]:
        src_seguro = _url_https_segura(str(app.config.get('ANALYTICS_SCRIPT_SRC') or '')) or ''
        return {
            'analytics_script_src': src_seguro,
            'analytics_domain': str(app.config.get('ANALYTICS_DOMAIN') or '').strip(),
        }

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

    def _revisor_editorial_atual() -> tuple[str, str] | None:
        """Retorna `(nome_revisor, origem)` para contas `editor`/`owner` ou sessão token."""
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is not None and ident.role in {'editor', 'owner'}:
            return (ident.nome or ident.email, f'firebase:{ident.role}')
        if session.get('revisao_autenticado') is True:
            return (str(session.get('revisor') or 'Editor'), 'token')
        return None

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

    def base_url_publica() -> str:
        configurada = str(app.config.get('PUBLIC_BASE_URL') or '').strip().rstrip('/')
        if configurada:
            return configurada
        return request.url_root.rstrip('/')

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

    def _renderizar_leitor(
        secao_id: str,
        *,
        dispositivo_alvo: dict[str, Any] | None = None,
        julgado_destaque: str | None = None,
    ) -> Response:
        dados_titulo = obter_titulo(secao_id, caminho_banco=db_path())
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
                caminho_banco=db_path(),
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
            alvo_abre_mesa=alvo_abre_mesa,
            alvo_tem_partes=alvo_tem_partes,
            tipos_com_mesa=TIPOS_COM_MESA_DE_ESTUDO,
            contas_ativas=gerenciador_auth.auth_habilitado(),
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
        stats = obter_estatisticas_gerais(caminho_banco=db_path())
        destaques = listar_dispositivos_destaque(limite=6, caminho_banco=db_path())
        novidades = listar_atualizacoes_editoriais(limite=5, caminho_banco=db_path())
        base = base_url_publica()
        canonical_url = f'{base}/'
        og_image_url = f'{base}{asset_url("img/og-card.png")}'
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
        base = base_url_publica()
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
        base = base_url_publica()
        linhas = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
            f'  <url><loc>{xml_escape(f"{base}/")}</loc><priority>1.0</priority></url>',
        ]
        slugs = listar_slugs_para_sitemap(caminho_banco=db_path())
        for rota_hub, prio in (
            ('/sumulas-vinculantes', '0.9'),
            ('/repercussao-geral', '0.9'),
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

    def _seo_pagina_simples(
        rota: str,
        titulo_curto: str,
        descricao: str,
    ) -> dict[str, Any]:
        base = base_url_publica()
        canonical_url = f'{base}{rota}'
        og_image_url = f'{base}{asset_url("img/og-card.png")}'
        breadcrumb_ld = {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {
                    '@type': 'ListItem',
                    'position': 1,
                    'name': 'Constituição e o Supremo',
                    'item': f'{base}/',
                },
                {
                    '@type': 'ListItem',
                    'position': 2,
                    'name': titulo_curto,
                    'item': canonical_url,
                },
            ],
        }
        return {
            'canonical_url': canonical_url,
            'seo_titulo': f'{titulo_curto} · Constituição e o Supremo',
            'seo_descricao': descricao,
            'og_image_url': og_image_url,
            'seo_jsonld': [breadcrumb_ld],
        }

    registrar_rotas_auth(app, gerenciador_auth, _seo_pagina_simples)
    registrar_rotas_billing(
        app,
        gerenciador_auth,
        gerenciador_billing,
        _seo_pagina_simples,
        base_url_publica,
    )
    registrar_rotas_painel_conta(
        app,
        gerenciador_auth,
        gerenciador_billing,
        db_path=db_path,
        base_url_publica=base_url_publica,
        seo_pagina_simples=_seo_pagina_simples,
    )
    registrar_rotas_admin(
        app,
        gerenciador_auth,
        gerenciador_billing,
        db_path=db_path,
        seo_pagina_simples=_seo_pagina_simples,
    )
    registrar_rotas_ia(
        app,
        gerenciador_auth,
        gerenciador_ia,
        db_path=db_path,
    )

    @app.get('/sumulas-vinculantes')
    def indice_sumulas_vinculantes() -> Response:
        q = (request.args.get('q') or '').strip()[:200]
        itens = listar_sumulas_vinculantes(q=q, caminho_banco=db_path())
        numero_sumula = numero_sumula_consultado(q)
        seo = _seo_pagina_simples(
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
            q=q, limite=limite, offset=offset, caminho_banco=db_path()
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
        seo = _seo_pagina_simples(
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

    @app.get('/atualizacoes')
    def pagina_atualizacoes() -> Response:
        itens = listar_atualizacoes_editoriais(limite=50, caminho_banco=db_path())
        seo = _seo_pagina_simples(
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
        stats = obter_estatisticas_gerais(caminho_banco=db_path())
        seo = _seo_pagina_simples(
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
        seo = _seo_pagina_simples(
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
        seo = _seo_pagina_simples(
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
        seo = _seo_pagina_simples(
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

    @app.get('/titulo/<slug>')
    def ver_titulo(slug: str) -> Response:
        return _renderizar_leitor(slug)

    @app.get('/cf/<slug_dispositivo>')
    def ver_dispositivo(slug_dispositivo: str) -> Response:
        dispositivo = obter_dispositivo_por_slug(slug_dispositivo, caminho_banco=db_path())
        if dispositivo is None:
            with conectar(db_path(), somente_leitura=True) as db:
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

    @app.get('/saude')
    def saude() -> Response:
        stats = obter_estatisticas_gerais(caminho_banco=db_path())
        return jsonify({'status': 'ok', 'schema_version': SCHEMA_VERSION, **stats})

    @app.get('/api/secoes')
    def api_secoes() -> Response:
        return jsonify({'secoes': listar_secoes(caminho_banco=db_path())})

    @app.get('/api/dispositivos/<identificador>/previa')
    def api_previa_dispositivo(identificador: str) -> tuple[Response, int] | Response:
        dados = obter_previa_dispositivo(identificador.strip(), caminho_banco=db_path())
        if dados is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        return jsonify(dados)

    @app.get('/api/dispositivos/<identificador>/remissoes')
    def api_remissoes_dispositivo(identificador: str) -> tuple[Response, int] | Response:
        dados = obter_remissoes_dispositivo(identificador.strip(), caminho_banco=db_path())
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
            ident = gerenciador_auth.obter_identidade_atual()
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
            repo = gerenciador_auth.obter_repositorio()
            if repo is None:
                return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503
            usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
            c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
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
                caminho_banco=db_path(),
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
                caminho_banco=db_path(),
            )
            return jsonify(resultado)

        ident = gerenciador_auth.obter_identidade_atual()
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

        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        from .contas.modelos import competencia_utc
        from .contas.repositorio import CotaIAEsgotadaError

        comp = competencia_utc()
        limite = direitos.cota_busca_semantica_mensal
        resultado = buscar_global(
            q, limite_dispositivos=30, limite_julgados=lim_julg, caminho_banco=db_path()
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

    # --- Camada 2: Painel Editorial Protegido (/revisao e /api/revisao/*) ---

    def _painel_editorial_habilitado() -> bool:
        return bool(token_revisao_configurado() or gerenciador_auth.auth_habilitado())

    def _exigir_api_revisao() -> tuple[Response, int] | None:
        token_cfg = token_revisao_configurado()
        if not _painel_editorial_habilitado():
            return jsonify(
                {
                    'erro': (
                        'Painel editorial bloqueado: defina CONSTITUICAO_REVISAO_TOKEN '
                        'ou habilite o Firebase Auth antes de acessar a revisão.'
                    ),
                    'codigo': 503,
                }
            ), 503
        if token_cfg and _bearer_valido(token_cfg):
            return None
        if _revisor_editorial_atual() is not None:
            return None
        if gerenciador_auth.obter_identidade_atual() is not None:
            return jsonify(
                {'erro': 'Permissão editorial (editor ou owner) obrigatória.', 'codigo': 403}
            ), 403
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
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = _revisor_editorial_atual()
        if revisor_info is None:
            if gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
            if token_revisao_configurado():
                return redirect(url_for('revisao_entrar'), code=302)
            return redirect(url_for('pagina_entrar', proximo='/revisao'), code=302)

        estado_filtro = (request.args.get('estado') or 'pendente').strip()
        prioridade_filtro = (request.args.get('prioridade') or 'todas').strip()
        fonte_filtro = (request.args.get('fonte') or 'todas').strip()
        q_pub = (request.args.get('q_pub') or '').strip()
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
        vinculos_pub = (
            buscar_vinculos_publicados(q_pub, limite=30, caminho_banco=db_path()) if q_pub else []
        )

        return render_template(
            'revisao.html',
            revisor=revisor_info[0],
            csrf_token=_garantir_csrf(),
            estado_filtro=estado_filtro,
            prioridade_filtro=prioridade_filtro,
            fonte_filtro=fonte_filtro,
            q_pub=q_pub,
            vinculos_publicados=vinculos_pub,
            contagens=lista['contagens'],
            candidatos=lista['candidatos'],
            execucoes=resumo_exec['execucoes'],
            categorias_stf=list(CATEGORIAS_MAPA.keys()),
            aviso=aviso,
            erro=erro,
        )

    def _disparar_alertas_pos_aprovacao(res: Any) -> int:
        """Notifica assinantes Pro com alertas correspondentes sem bloquear a aprovação."""
        if getattr(res, 'decisao', None) != 'aprovado' or not getattr(
            res, 'dispositivo_slug', None
        ):
            return 0
        repo = gerenciador_auth.obter_repositorio()
        notificador = app.config.get('NOTIFICADOR_ALERTAS') or obter_notificador_alertas_env()
        if repo is None or notificador is None:
            return 0
        try:
            disp = obter_dispositivo_por_slug(str(res.dispositivo_slug), caminho_banco=db_path())
            if disp is None:
                return 0
            det = detalhar_candidato(str(res.candidato_chave), caminho_banco=db_path()) or {}
            cand = det.get('candidato') if isinstance(det.get('candidato'), dict) else {}
            titulo = str(cand.get('titulo') or res.julgado_id or res.candidato_chave)
            sintese = str(cand.get('sintese') or '')
            return avaliar_alertas_pos_revisao(
                repo=repo,
                notificador=notificador,
                base_url=base_url_publica(),
                dispositivo_slug=disp['slug'],
                dispositivo_rotulo=disp['rotulo_completo'],
                secao_id=disp['secao_id'],
                julgado_id=str(res.julgado_id or ''),
                julgado_titulo=titulo,
                sintese=sintese,
                vinculante=bool(cand.get('vinculante', True)),
            )
        except Exception as exc:
            app.logger.warning('Falha ao disparar alertas pós-revisão: %s', exc)
            return 0

    @app.post('/revisao/decidir')
    def revisao_decidir_form() -> Response:
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = _revisor_editorial_atual()
        if revisor_info is None:
            if gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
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
        revisor = revisor_info[0]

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
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                app.logger.warning('Falha ao sincronizar snapshot GCS após revisão: %s', exc_gcs)
                erro_gcs = (
                    'Decisão gravada localmente, mas a sincronização do snapshot com o GCS '
                    f'falhou ({exc_gcs}). Verifique os logs antes de reciclar a instância.'
                )
            msg = f'Decisão registrada ({res.decisao}) para {res.candidato_chave}' + (
                f' em /cf/{res.dispositivo_slug}.' if res.dispositivo_slug else '.'
            )
            _disparar_alertas_pos_aprovacao(res)
            if erro_gcs:
                return redirect(url_for('revisao_painel', aviso=msg, erro=erro_gcs), code=302)
            return redirect(url_for('revisao_painel', aviso=msg), code=302)
        except EditorialError as exc:
            return redirect(url_for('revisao_painel', erro=str(exc)), code=302)

    @app.post('/revisao/remover-publicado')
    def revisao_remover_publicado_form() -> Response:
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = _revisor_editorial_atual()
        if revisor_info is None:
            if gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
            return redirect(url_for('revisao_entrar'), code=302)
        if not _validar_csrf(request.form.get('csrf_token')):
            abort(403)

        disp_id = (request.form.get('dispositivo_id') or '').strip()
        julg_id = (request.form.get('julgado_id') or '').strip()
        motivo = (request.form.get('motivo') or '').strip()
        q_pub = (request.form.get('q_pub') or '').strip()

        try:
            res = remover_vinculo_publicado(
                dispositivo_id=disp_id,
                julgado_id=julg_id,
                revisor=revisor_info[0],
                motivo=motivo,
                caminho_banco=db_path(),
            )
            erro_gcs: str | None = None
            try:
                sincronizar_se_configurado(db_path())
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                app.logger.warning('Falha ao sincronizar snapshot GCS após remoção: %s', exc_gcs)
                erro_gcs = (
                    'Julgado removido localmente, mas a sincronização do snapshot com o GCS '
                    f'falhou ({exc_gcs}).'
                )
            aviso = f"Julgado '{res['julgado_titulo']}' removido de /cf/{res['dispositivo_slug']}."
            return redirect(
                url_for('revisao_painel', q_pub=q_pub, aviso=aviso, erro=erro_gcs),
                code=302,
            )
        except (ValueError, LookupError) as exc:
            return redirect(
                url_for('revisao_painel', q_pub=q_pub, erro=str(exc)),
                code=302,
            )

    @app.post('/api/revisao/publicados/remover')
    def api_revisao_remover_publicado() -> Response | tuple[Response, int]:
        erro_auth = _exigir_api_revisao()
        if erro_auth is not None:
            return erro_auth
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        revisor_info = _revisor_editorial_atual()
        revisor = str(
            corpo.get('revisor') or (revisor_info[0] if revisor_info else 'Editor')
        ).strip()
        try:
            res = remover_vinculo_publicado(
                dispositivo_id=str(corpo.get('dispositivo_id') or ''),
                julgado_id=str(corpo.get('julgado_id') or ''),
                revisor=revisor,
                motivo=str(corpo.get('motivo') or ''),
                caminho_banco=db_path(),
            )
            sincronizado = True
            aviso_gcs: str | None = None
            try:
                sincronizar_se_configurado(db_path())
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                sincronizado = False
                aviso_gcs = f'Falha ao sincronizar snapshot GCS: {exc_gcs}'
                app.logger.warning(
                    'Falha ao sincronizar snapshot GCS após remoção API: %s', exc_gcs
                )
            return jsonify({**res, 'gcs_sincronizado': sincronizado, 'aviso_gcs': aviso_gcs}), 200
        except LookupError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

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
        usou_bearer = bool(token_cfg and _bearer_valido(token_cfg))
        if not usou_bearer and not _validar_csrf(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        revisor_sessao = (_revisor_editorial_atual() or ('', ''))[0]
        revisor = str(corpo.get('revisor') or revisor_sessao or '').strip()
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
        payload['alertas_notificados'] = _disparar_alertas_pos_aprovacao(res)
        try:
            sha_gcs = sincronizar_se_configurado(db_path())
            payload['sincronizado_gcs'] = True
            if sha_gcs:
                payload['sha256_gcs'] = sha_gcs
        except (PersistenciaGCSError, OSError, sqlite3.Error, SchemaIncompativelError) as exc_gcs:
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
