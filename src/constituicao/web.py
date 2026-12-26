"""Aplicação Web Flask (leitura read-only + painel editorial protegido /revisao)."""

from __future__ import annotations

import argparse
import mimetypes
import os
import secrets
from pathlib import Path
from typing import Any

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from .admin.rotas_admin import registrar_rotas_admin
from .billing.rotas_billing import GerenciadorBillingStripe, registrar_rotas_billing
from .contas.rotas_conta import GerenciadorSessaoFirebase, registrar_rotas_auth
from .contas.rotas_painel_conta import registrar_rotas_painel_conta
from .db import caminho_banco_padrao
from .ia.rotas_ia import GerenciadorIAExplicacao, registrar_rotas_ia
from .ia.schema_explicacao import LOCATION_VERTEX_PADRAO, MODELO_GEMINI_PADRAO
from .ia.servico_explicacao import LIMITE_GLOBAL_IA_PADRAO
from .persistencia_gcs import sincronizar_se_configurado
from .web_modulos import (
    ContextoWeb,
    _montar_csp,
    _origem_https_segura,
    _partir_texto_dispositivo,
    _url_https_segura,
    registrar_rotas_leitor,
    registrar_rotas_publicas,
    registrar_rotas_revisao,
    registrar_seguranca_e_erros,
)

__all__ = [
    '_montar_csp',
    '_origem_https_segura',
    '_url_https_segura',
    'criar_app',
    'main',
    'sincronizar_se_configurado',
]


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

    static_dir = Path(app.static_folder or (Path(__file__).resolve().parent / 'static'))
    web = ContextoWeb(
        app=app,
        gerenciador_auth=gerenciador_auth,
        gerenciador_billing=gerenciador_billing,
        gerenciador_ia=gerenciador_ia,
        static_dir=static_dir,
    )

    app.jinja_env.globals['partir_texto_dispositivo'] = _partir_texto_dispositivo
    app.jinja_env.globals['asset_url'] = web.asset_url

    @app.context_processor
    def injetar_telemetria_opcional() -> dict[str, str]:
        src_seguro = _url_https_segura(str(app.config.get('ANALYTICS_SCRIPT_SRC') or '')) or ''
        return {
            'analytics_script_src': src_seguro,
            'analytics_domain': str(app.config.get('ANALYTICS_DOMAIN') or '').strip(),
        }

    registrar_seguranca_e_erros(app, web)
    registrar_rotas_auth(app, gerenciador_auth, web.seo_pagina_simples)
    registrar_rotas_billing(
        app,
        gerenciador_auth,
        gerenciador_billing,
        web.seo_pagina_simples,
        web.base_url_publica,
    )
    registrar_rotas_painel_conta(
        app,
        gerenciador_auth,
        gerenciador_billing,
        db_path=web.db_path,
        base_url_publica=web.base_url_publica,
        seo_pagina_simples=web.seo_pagina_simples,
    )
    registrar_rotas_admin(
        app,
        gerenciador_auth,
        gerenciador_billing,
        db_path=web.db_path,
        seo_pagina_simples=web.seo_pagina_simples,
    )
    registrar_rotas_ia(
        app,
        gerenciador_auth,
        gerenciador_ia,
        db_path=web.db_path,
    )
    registrar_rotas_publicas(app, web)
    registrar_rotas_leitor(app, web)
    registrar_rotas_revisao(app, web)

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.web',
        description='Inicia o servidor web local de Constituição e o Supremo.',
    )
    parser.add_argument('--db', type=Path, default=None, help='Caminho do banco SQLite.')
    parser.add_argument('--host', default='127.0.0.1', help='Host de escuta (padrão: 127.0.0.1).')
    parser.add_argument('--port', type=int, default=5000, help='Porta (padrão: 5000).')
    args = parser.parse_args(argv)

    cfg = {'DB_PATH': args.db} if args.db else None
    app = criar_app(cfg)
    app.run(host=args.host, port=args.port, debug=False)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
