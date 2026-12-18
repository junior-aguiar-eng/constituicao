"""Rotas `/planos*` e `/api/billing/*` (Stripe Checkout, Portal e Webhook — Etapa S2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from flask import Flask, Response, jsonify, make_response, render_template, request

from ..contas.rotas_conta import GerenciadorSessaoFirebase, _validar_csrf_sessao
from .stripe_client import (
    AssinaturaWebhookInvalidaError,
    BillingError,
    ConfigPlanosStripe,
    PlanoInvalidoError,
    ProvedorStripe,
    ProvedorStripeReal,
    ServicoBillingStripe,
)


class GerenciadorBillingStripe:
    """Resolve `ServicoBillingStripe` a partir da configuração do app (real ou injetado)."""

    def __init__(self, app: Flask, gerenciador_auth: GerenciadorSessaoFirebase) -> None:
        self._app = app
        self._auth = gerenciador_auth
        self._provedor_cache: ProvedorStripe | None = None

    def provedor_habilitado(self) -> bool:
        return bool(
            self._app.config.get('STRIPE_PROVEDOR')
            or str(self._app.config.get('STRIPE_SECRET_KEY') or '').strip()
        )

    def planos_disponiveis(self) -> dict[str, bool]:
        if not self.provedor_habilitado():
            return {
                'pro_mensal': False,
                'pro_anual': False,
                'pro_pix_anual': False,
                'pro_plus_mensal': False,
                'pro_plus_anual': False,
                'pro_plus_pix_anual': False,
            }
        return {
            'pro_mensal': bool(str(self._app.config.get('STRIPE_PRICE_PRO_MENSAL') or '').strip()),
            'pro_anual': bool(str(self._app.config.get('STRIPE_PRICE_PRO_ANUAL') or '').strip()),
            'pro_pix_anual': bool(
                str(self._app.config.get('STRIPE_PRICE_PRO_PIX_ANUAL') or '').strip()
            ),
            'pro_plus_mensal': bool(
                str(self._app.config.get('STRIPE_PRICE_PRO_PLUS_MENSAL') or '').strip()
            ),
            'pro_plus_anual': bool(
                str(self._app.config.get('STRIPE_PRICE_PRO_PLUS_ANUAL') or '').strip()
            ),
            'pro_plus_pix_anual': bool(
                str(self._app.config.get('STRIPE_PRICE_PRO_PLUS_PIX_ANUAL') or '').strip()
            ),
        }

    def billing_habilitado(self) -> bool:
        return any(self.planos_disponiveis().values())

    def _obter_provedor(self) -> ProvedorStripe | None:
        injetado = self._app.config.get('STRIPE_PROVEDOR')
        if injetado is not None:
            return injetado
        api_key = str(self._app.config.get('STRIPE_SECRET_KEY') or '').strip()
        if not api_key:
            return None
        if self._provedor_cache is None:
            self._provedor_cache = ProvedorStripeReal(api_key)
        return self._provedor_cache

    def obter_servico(self) -> ServicoBillingStripe | None:
        provedor = self._obter_provedor()
        repo = self._auth.obter_repositorio()
        if provedor is None or repo is None:
            return None
        cfg = ConfigPlanosStripe(
            price_pro_mensal=str(self._app.config.get('STRIPE_PRICE_PRO_MENSAL') or '').strip(),
            price_pro_anual=str(self._app.config.get('STRIPE_PRICE_PRO_ANUAL') or '').strip(),
            price_pro_pix_anual=str(
                self._app.config.get('STRIPE_PRICE_PRO_PIX_ANUAL') or ''
            ).strip(),
            price_pro_plus_mensal=str(
                self._app.config.get('STRIPE_PRICE_PRO_PLUS_MENSAL') or ''
            ).strip(),
            price_pro_plus_anual=str(
                self._app.config.get('STRIPE_PRICE_PRO_PLUS_ANUAL') or ''
            ).strip(),
            price_pro_plus_pix_anual=str(
                self._app.config.get('STRIPE_PRICE_PRO_PLUS_PIX_ANUAL') or ''
            ).strip(),
        )
        return ServicoBillingStripe(
            provedor=provedor,
            repo=repo,
            config_planos=cfg,
            webhook_secret=str(self._app.config.get('STRIPE_WEBHOOK_SECRET') or '').strip(),
        )


def registrar_rotas_billing(
    app: Flask,
    gerenciador_auth: GerenciadorSessaoFirebase,
    gerenciador_billing: GerenciadorBillingStripe,
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]],
    base_url_publica: Callable[[], str],
) -> None:
    """Registra `/planos`, `/planos/sucesso`, `/planos/cancelado` e `/api/billing/*`."""

    @app.get('/planos')
    def pagina_planos() -> Response:
        seo = seo_pagina_simples(
            '/planos',
            'Planos Gratuito, Pro e Institucional',
            'Compare o acesso gratuito à CF/88 com o Plano Pro: favoritos ilimitados, '
            'anotações na nuvem, alertas do STF, exportação de dossiês e Entenda melhor com IA.',
        )
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        return make_response(
            render_template(
                'planos.html',
                billing_habilitado=gerenciador_billing.billing_habilitado(),
                planos_disponiveis=gerenciador_billing.planos_disponiveis(),
                cota_ia_gratuito=c_free,
                cota_ia_pro=c_pro,
                cota_ia_b2b=c_b2b,
                **seo,
            )
        )

    @app.get('/planos/sucesso')
    def pagina_planos_sucesso() -> Response:
        seo = seo_pagina_simples(
            '/planos/sucesso',
            'Assinatura confirmada',
            'Confirmação do checkout no Plano Pro de Constituição e o Supremo.',
        )
        return make_response(
            render_template(
                'planos_retorno.html',
                sucesso=True,
                **seo,
            )
        )

    @app.get('/planos/cancelado')
    def pagina_planos_cancelado() -> Response:
        seo = seo_pagina_simples(
            '/planos/cancelado',
            'Checkout cancelado',
            'Retorno do checkout Stripe sem cobrança realizada.',
        )
        return make_response(
            render_template(
                'planos_retorno.html',
                sucesso=False,
                **seo,
            )
        )

    @app.post('/api/billing/checkout')
    def api_billing_checkout() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return jsonify({'erro': 'Autenticação obrigatória para assinar.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        servico = gerenciador_billing.obter_servico()
        repo = gerenciador_auth.obter_repositorio()
        if servico is None or repo is None:
            return jsonify(
                {'erro': 'Cobrança Stripe ainda não configurada neste ambiente.', 'codigo': 503}
            ), 503

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        plano = str(corpo.get('plano') or '').strip().lower()
        usuario = repo.obter_usuario(ident.uid)
        if usuario is None:
            return jsonify({'erro': 'Perfil da conta não encontrado.', 'codigo': 404}), 404

        try:
            checkout_url = servico.criar_sessao_checkout(
                usuario, plano, base_url=base_url_publica()
            )
        except PlanoInvalidoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except BillingError as exc:
            return jsonify({'erro': str(exc), 'codigo': 502}), 502

        return jsonify({'checkout_url': checkout_url}), 200

    @app.post('/api/billing/portal')
    def api_billing_portal() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        servico = gerenciador_billing.obter_servico()
        repo = gerenciador_auth.obter_repositorio()
        if servico is None or repo is None:
            return jsonify(
                {'erro': 'Portal Stripe indisponível neste ambiente.', 'codigo': 503}
            ), 503

        usuario = repo.obter_usuario(ident.uid)
        if usuario is None:
            return jsonify({'erro': 'Perfil da conta não encontrado.', 'codigo': 404}), 404

        try:
            portal_url = servico.criar_sessao_portal(usuario, base_url=base_url_publica())
        except BillingError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'portal_url': portal_url}), 200

    @app.post('/api/billing/webhook')
    def api_billing_webhook() -> tuple[Response, int]:
        servico = gerenciador_billing.obter_servico()
        if servico is None:
            return jsonify({'erro': 'Webhook Stripe não configurado.', 'codigo': 503}), 503

        sig_header = request.headers.get('Stripe-Signature', '')
        payload_bruto = request.get_data(cache=False)
        try:
            resultado = servico.processar_webhook(payload_bruto, sig_header)
        except AssinaturaWebhookInvalidaError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except BillingError as exc:
            return jsonify({'erro': str(exc), 'codigo': 503}), 503
        return jsonify(resultado), 200
