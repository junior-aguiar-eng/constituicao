"""Integração Stripe: Checkout (Cartão + Pix Anual), Customer Portal e Webhooks idempotentes."""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import hmac
import json
import secrets
from typing import Any, Protocol

from ..contas.modelos import Usuario, agora_utc_iso
from ..contas.repositorio import RepositorioContas

EVENTOS_CHECKOUT = {'checkout.session.completed', 'checkout.session.async_payment_succeeded'}

MAPA_STATUS_STRIPE: dict[str, str] = {
    'active': 'ativo',
    'trialing': 'ativo',
    'past_due': 'em_atraso',
    'canceled': 'cancelado',
    'unpaid': 'cancelado',
    'incomplete_expired': 'cancelado',
}


class BillingError(RuntimeError):
    """Erro base da camada de faturamento Stripe."""


class PlanoInvalidoError(BillingError):
    """Plano solicitado para checkout não é válido ou não possui Price ID configurado."""


class AssinaturaWebhookInvalidaError(BillingError):
    """Cabeçalho Stripe-Signature ausente ou assinatura HMAC inválida."""


@dataclasses.dataclass(slots=True, frozen=True)
class ConfigPlanosStripe:
    price_pro_mensal: str = ''
    price_pro_anual: str = ''
    price_pro_pix_anual: str = ''
    price_pro_plus_mensal: str = ''
    price_pro_plus_anual: str = ''
    price_pro_plus_pix_anual: str = ''
    dias_carencia: int = 3
    dias_passe_pix: int = 365

    def resolver_checkout(self, plano: str) -> tuple[str, str, list[str] | None]:
        """Retorna `(price_id, mode, payment_method_types)` para o plano escolhido."""
        chave = plano.strip().lower()
        if chave == 'pro_mensal':
            if not self.price_pro_mensal:
                raise PlanoInvalidoError('Preço do Plano Pro Mensal não configurado.')
            return self.price_pro_mensal, 'subscription', None
        if chave == 'pro_anual':
            if not self.price_pro_anual:
                raise PlanoInvalidoError('Preço do Plano Pro Anual não configurado.')
            return self.price_pro_anual, 'subscription', None
        if chave == 'pro_pix_anual':
            if not self.price_pro_pix_anual:
                raise PlanoInvalidoError('Preço do Plano Pro Anual via Pix não configurado.')
            return self.price_pro_pix_anual, 'payment', ['pix']
        if chave == 'pro_plus_mensal':
            if not self.price_pro_plus_mensal:
                raise PlanoInvalidoError('Preço do Plano Pro+ Mensal não configurado.')
            return self.price_pro_plus_mensal, 'subscription', None
        if chave == 'pro_plus_anual':
            if not self.price_pro_plus_anual:
                raise PlanoInvalidoError('Preço do Plano Pro+ Anual não configurado.')
            return self.price_pro_plus_anual, 'subscription', None
        if chave == 'pro_plus_pix_anual':
            if not self.price_pro_plus_pix_anual:
                raise PlanoInvalidoError('Preço do Plano Pro+ Anual via Pix não configurado.')
            return self.price_pro_plus_pix_anual, 'payment', ['pix']
        raise PlanoInvalidoError(f"Plano de checkout inválido: '{plano}'.")

    def plano_por_price_id(self, price_id: str | None) -> str | None:
        if not price_id:
            return None
        if price_id == self.price_pro_mensal:
            return 'pro_mensal'
        if price_id == self.price_pro_anual:
            return 'pro_anual'
        if price_id == self.price_pro_pix_anual:
            return 'pro_pix_anual'
        if price_id == self.price_pro_plus_mensal:
            return 'pro_plus_mensal'
        if price_id == self.price_pro_plus_anual:
            return 'pro_plus_anual'
        if price_id == self.price_pro_plus_pix_anual:
            return 'pro_plus_pix_anual'
        return None


class ProvedorStripe(Protocol):
    """Abstração testável do SDK Stripe."""

    def criar_cliente(self, *, email: str, nome: str, uid: str) -> str: ...

    def criar_sessao_checkout(
        self,
        *,
        customer_id: str,
        price_id: str,
        mode: str,
        payment_method_types: list[str] | None,
        uid: str,
        plano: str,
        success_url: str,
        cancel_url: str,
    ) -> str: ...

    def criar_sessao_portal(self, *, customer_id: str, return_url: str) -> str: ...

    def construir_evento_webhook(
        self, payload: bytes, sig_header: str, webhook_secret: str
    ) -> dict[str, Any]: ...

    def cancelar_assinatura(self, subscription_id: str) -> None: ...

    def obter_assinatura(self, subscription_id: str) -> dict[str, Any] | None: ...


class ProvedorStripeReal:
    """Implementação oficial usando o SDK `stripe`."""

    def __init__(self, api_key: str) -> None:
        import stripe

        self._stripe = stripe
        cliente = stripe.StripeClient(api_key)
        self._client = getattr(cliente, 'v1', cliente)

    def criar_cliente(self, *, email: str, nome: str, uid: str) -> str:
        cli = self._client.customers.create(
            params={'email': email, 'name': nome or email, 'metadata': {'uid': uid}}
        )
        return str(cli.id)

    def criar_sessao_checkout(
        self,
        *,
        customer_id: str,
        price_id: str,
        mode: str,
        payment_method_types: list[str] | None,
        uid: str,
        plano: str,
        success_url: str,
        cancel_url: str,
    ) -> str:
        params: dict[str, Any] = {
            'customer': customer_id,
            'mode': mode,
            'line_items': [{'price': price_id, 'quantity': 1}],
            'allow_promotion_codes': True,
            'tax_id_collection': {'enabled': True},
            'customer_update': {'name': 'auto', 'address': 'auto'},
            'client_reference_id': uid,
            'metadata': {'uid': uid, 'plano': plano},
            'success_url': success_url,
            'cancel_url': cancel_url,
        }
        if payment_method_types:
            params['payment_method_types'] = payment_method_types
        if mode == 'subscription':
            params['subscription_data'] = {'metadata': {'uid': uid, 'plano': plano}}
        sess = self._client.checkout.sessions.create(params=params)
        return str(sess.url)

    def criar_sessao_portal(self, *, customer_id: str, return_url: str) -> str:
        sess = self._client.billing_portal.sessions.create(
            params={'customer': customer_id, 'return_url': return_url}
        )
        return str(sess.url)

    def construir_evento_webhook(
        self, payload: bytes, sig_header: str, webhook_secret: str
    ) -> dict[str, Any]:
        try:
            ev = self._stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
        except Exception as exc:
            raise AssinaturaWebhookInvalidaError('Assinatura Stripe-Signature inválida.') from exc
        return dict(ev)

    def cancelar_assinatura(self, subscription_id: str) -> None:
        self._client.subscriptions.cancel(subscription_id)

    def obter_assinatura(self, subscription_id: str) -> dict[str, Any] | None:
        try:
            sub = self._client.subscriptions.retrieve(subscription_id)
            return dict(sub)
        except Exception:
            return None


def _verificar_hmac_stripe_local(payload: bytes, sig_header: str, secret: str) -> None:
    partes: dict[str, str] = {}
    for trecho in sig_header.split(','):
        if '=' in trecho:
            k, v = trecho.split('=', 1)
            partes[k.strip()] = v.strip()
    ts = partes.get('t')
    v1 = partes.get('v1')
    if not ts or not v1:
        raise AssinaturaWebhookInvalidaError('Cabeçalho Stripe-Signature malformado.')
    esperado = hmac.new(
        secret.encode('utf-8'),
        f'{ts}.'.encode() + payload,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(esperado, v1):
        raise AssinaturaWebhookInvalidaError('Assinatura HMAC do webhook Stripe inválida.')


class ProvedorStripeMemoria:
    """Provedor determinístico em memória para testes CI (valida HMAC real sem rede)."""

    def __init__(self, *, webhook_secret: str = 'whsec_test') -> None:
        self.webhook_secret = webhook_secret
        self.clientes: dict[str, dict[str, Any]] = {}
        self.ultima_sessao_checkout: dict[str, Any] = {}
        self.ultima_sessao_portal: dict[str, Any] = {}
        self.assinaturas_canceladas: list[str] = []
        self.assinaturas_simuladas: dict[str, dict[str, Any]] = {}

    def criar_cliente(self, *, email: str, nome: str, uid: str) -> str:
        cid = f'cus_{secrets.token_hex(6)}'
        self.clientes[cid] = {'email': email, 'nome': nome, 'uid': uid}
        return cid

    def criar_sessao_checkout(
        self,
        *,
        customer_id: str,
        price_id: str,
        mode: str,
        payment_method_types: list[str] | None,
        uid: str,
        plano: str,
        success_url: str,
        cancel_url: str,
    ) -> str:
        self.ultima_sessao_checkout = {
            'customer_id': customer_id,
            'price_id': price_id,
            'mode': mode,
            'payment_method_types': payment_method_types,
            'uid': uid,
            'plano': plano,
            'success_url': success_url,
            'cancel_url': cancel_url,
        }
        return f'https://checkout.stripe.com/c/pay/cs_test_{secrets.token_hex(8)}'

    def criar_sessao_portal(self, *, customer_id: str, return_url: str) -> str:
        self.ultima_sessao_portal = {'customer_id': customer_id, 'return_url': return_url}
        return f'https://billing.stripe.com/p/session/bps_test_{secrets.token_hex(8)}'

    def construir_evento_webhook(
        self, payload: bytes, sig_header: str, webhook_secret: str
    ) -> dict[str, Any]:
        _verificar_hmac_stripe_local(payload, sig_header, webhook_secret)
        try:
            return dict(json.loads(payload.decode('utf-8')))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AssinaturaWebhookInvalidaError('Payload JSON de webhook inválido.') from exc

    def cancelar_assinatura(self, subscription_id: str) -> None:
        self.assinaturas_canceladas.append(subscription_id)

    def obter_assinatura(self, subscription_id: str) -> dict[str, Any] | None:
        return self.assinaturas_simuladas.get(subscription_id)


def _ts_para_iso(ts: Any) -> str | None:
    if ts is None:
        return None
    try:
        return (
            dt.datetime.fromtimestamp(int(ts), tz=dt.UTC)
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
    except (TypeError, ValueError, OSError):
        return None


class ServicoBillingStripe:
    """Orquestra checkout, Customer Portal, webhooks idempotentes e reconciliação."""

    def __init__(
        self,
        *,
        provedor: ProvedorStripe,
        repo: RepositorioContas,
        config_planos: ConfigPlanosStripe,
        webhook_secret: str,
    ) -> None:
        self._stripe = provedor
        self._repo = repo
        self._planos = config_planos
        self._webhook_secret = webhook_secret.strip()

    def criar_sessao_checkout(self, usuario: Usuario, plano: str, *, base_url: str) -> str:
        price_id, mode, payment_methods = self._planos.resolver_checkout(plano)
        customer_id = usuario.stripe_customer_id
        if not customer_id:
            customer_id = self._stripe.criar_cliente(
                email=usuario.email,
                nome=usuario.nome,
                uid=usuario.uid,
            )
            usuario.stripe_customer_id = customer_id
            self._repo.salvar_usuario(usuario)

        base = base_url.rstrip('/')
        return self._stripe.criar_sessao_checkout(
            customer_id=customer_id,
            price_id=price_id,
            mode=mode,
            payment_method_types=payment_methods,
            uid=usuario.uid,
            plano=plano.strip().lower(),
            success_url=f'{base}/planos/sucesso?session_id={{CHECKOUT_SESSION_ID}}',
            cancel_url=f'{base}/planos/cancelado',
        )

    def criar_sessao_portal(self, usuario: Usuario, *, base_url: str) -> str:
        if not usuario.stripe_customer_id:
            raise BillingError('Esta conta ainda não possui assinatura ou cadastro de faturamento.')
        base = base_url.rstrip('/')
        return self._stripe.criar_sessao_portal(
            customer_id=usuario.stripe_customer_id,
            return_url=f'{base}/conta',
        )

    def _localizar_usuario_evento(self, obj: dict[str, Any]) -> Usuario | None:
        meta = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}
        uid = str(meta.get('uid') or obj.get('client_reference_id') or '').strip()
        if uid:
            u = self._repo.obter_usuario(uid)
            if u is not None:
                return u
        customer = str(obj.get('customer') or '').strip()
        if customer:
            return self._repo.obter_usuario_por_stripe_customer(customer)
        return None

    def _item_assinatura(self, obj: dict[str, Any]) -> tuple[str | None, str | None]:
        """Usa o período do preço contratado e aceita webhooks anteriores à API Basil."""
        fim_legado = _ts_para_iso(obj.get('current_period_end'))
        fim_fallback: str | None = None
        for item in (obj.get('items') or {}).get('data') or []:
            if not isinstance(item, dict):
                continue
            fim_item = _ts_para_iso(item.get('current_period_end'))
            if fim_fallback is None and fim_item:
                fim_fallback = fim_item
            price = item.get('price') if isinstance(item.get('price'), dict) else {}
            plano = self._planos.plano_por_price_id(price.get('id'))
            if plano:
                return plano, fim_item or fim_legado
        return None, fim_fallback or fim_legado

    def _preparar_evento(
        self, tipo: str, obj: dict[str, Any], *, agora: dt.datetime
    ) -> tuple[str, str | None, dict[str, Any], int | None]:
        """Calcula apenas os campos alterados pelo evento sem persistir antes da confirmação."""
        usuario = self._localizar_usuario_evento(obj)
        if usuario is None:
            return 'ignorado', None, {}, None

        campos: dict[str, Any] = {}
        customer = str(obj.get('customer') or '').strip()
        if customer and not usuario.stripe_customer_id:
            campos['stripe_customer_id'] = customer

        if tipo in EVENTOS_CHECKOUT:
            mode = str(obj.get('mode') or '').strip()
            meta = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}
            plano_meta = str(meta.get('plano') or '').strip()
            if obj.get('payment_status') not in {'paid', 'no_payment_required'}:
                return 'ignorado', usuario.uid, {}, None
            estender_dias: int | None = None
            if mode == 'payment' and plano_meta == 'pro_pix_anual':
                campos['plano'] = 'pro_pix_anual'
                estender_dias = self._planos.dias_passe_pix
            elif mode == 'subscription' and plano_meta in {'pro_mensal', 'pro_anual'}:
                sub_id = str(obj.get('subscription') or '').strip()
                if sub_id:
                    campos['stripe_subscription_id'] = sub_id
                campos['plano'] = plano_meta
            else:
                return 'ignorado', usuario.uid, {}, None
            campos['status_assinatura'] = 'ativo'
            campos['carencia_ate'] = None
            return 'ok', usuario.uid, campos, estender_dias

        if tipo in {'customer.subscription.created', 'customer.subscription.updated'}:
            sub_id = str(obj.get('id') or '').strip()
            if sub_id:
                campos['stripe_subscription_id'] = sub_id
            status_stripe = str(obj.get('status') or '').strip()
            status_interno = MAPA_STATUS_STRIPE.get(status_stripe, 'inativo')
            campos['status_assinatura'] = status_interno
            plano_res, fim_iso = self._item_assinatura(obj)
            if plano_res:
                campos['plano'] = plano_res
            if fim_iso:
                campos['pro_ate'] = fim_iso
            if status_interno == 'ativo':
                campos['carencia_ate'] = None
            return 'ok', usuario.uid, campos, None

        if tipo == 'customer.subscription.deleted':
            campos['status_assinatura'] = 'cancelado'
            campos['carencia_ate'] = None
            _, fim_iso = self._item_assinatura(obj)
            if fim_iso:
                campos['pro_ate'] = fim_iso
            return 'ok', usuario.uid, campos, None

        if tipo == 'invoice.payment_succeeded':
            campos['status_assinatura'] = 'ativo'
            campos['carencia_ate'] = None
            lines = obj.get('lines')
            if isinstance(lines, dict) and lines.get('data'):
                periodo = lines['data'][0].get('period') or {}
                fim_iso = _ts_para_iso(periodo.get('end'))
                if fim_iso:
                    campos['pro_ate'] = fim_iso
            return 'ok', usuario.uid, campos, None

        if tipo == 'invoice.payment_failed':
            campos['status_assinatura'] = 'em_atraso'
            carencia = agora + dt.timedelta(days=self._planos.dias_carencia)
            campos['carencia_ate'] = (
                carencia.replace(microsecond=0).isoformat().replace('+00:00', 'Z')
            )
            return 'ok', usuario.uid, campos, None

        return 'ignorado', usuario.uid, {}, None

    def processar_webhook(
        self,
        payload: bytes,
        sig_header: str,
        *,
        agora: dt.datetime | None = None,
    ) -> dict[str, Any]:
        if not self._webhook_secret:
            raise BillingError('STRIPE_WEBHOOK_SECRET não configurado.')
        evento = self._stripe.construir_evento_webhook(payload, sig_header, self._webhook_secret)
        event_id = str(evento.get('id') or '').strip()
        tipo = str(evento.get('type') or '').strip()
        if not event_id or not tipo:
            raise AssinaturaWebhookInvalidaError('Evento Stripe sem id ou type.')

        obj = (
            evento.get('data', {}).get('object', {}) if isinstance(evento.get('data'), dict) else {}
        )
        meta = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}
        plano_meta = str(meta.get('plano') or '').strip()
        # Confirmações distintas do mesmo Checkout Pix não podem somar dois passes.
        checkout_id = None
        if (
            tipo in EVENTOS_CHECKOUT
            and obj.get('mode') == 'payment'
            and plano_meta == 'pro_pix_anual'
            and obj.get('payment_status') in {'paid', 'no_payment_required'}
            and obj.get('id')
        ):
            checkout_id = f'checkout:{str(obj["id"]).strip()}'
        reservado = self._repo.reservar_evento_stripe(event_id, tipo, checkout_id=checkout_id)
        if not reservado:
            return {'status': 'duplicado', 'event_id': event_id, 'tipo': tipo}

        ref_agora = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
        try:
            status_final, uid_afetado, campos, estender_dias = self._preparar_evento(
                tipo, obj, agora=ref_agora
            )
            self._repo.concluir_evento_stripe(
                event_id,
                status=status_final,
                uid_afetado=uid_afetado,
                checkout_id=checkout_id,
                campos_usuario=campos if status_final == 'ok' else None,
                estender_pro_dias=estender_dias if status_final == 'ok' else None,
            )
            return {
                'status': status_final,
                'event_id': event_id,
                'tipo': tipo,
                'uid_afetado': uid_afetado,
            }
        except Exception as exc:
            self._repo.concluir_evento_stripe(
                event_id, status='erro', erro=str(exc), checkout_id=checkout_id
            )
            raise

    def reconciliar_assinatura_usuario(self, uid: str) -> Usuario | None:
        """Sincroniza assinatura diretamente com a API Stripe (suporte/admin)."""
        usuario = self._repo.obter_usuario(uid)
        if usuario is None or not usuario.stripe_subscription_id:
            return usuario
        sub = self._stripe.obter_assinatura(usuario.stripe_subscription_id)
        if not sub:
            return usuario
        status, uid_afetado, campos, _ = self._preparar_evento(
            'customer.subscription.updated', sub, agora=dt.datetime.now(dt.UTC)
        )
        if status == 'ok' and uid_afetado == uid and campos:
            for campo, valor in campos.items():
                setattr(usuario, campo, valor)
            self._repo.salvar_usuario(usuario)
        return self._repo.obter_usuario(uid)

    def cancelar_assinatura_usuario(self, usuario: Usuario) -> bool:
        """Cancela assinatura Stripe ativa do usuário (usado na exclusão LGPD)."""
        if not usuario.stripe_subscription_id:
            return False
        self._stripe.cancelar_assinatura(usuario.stripe_subscription_id)
        return True


__all__ = [
    'AssinaturaWebhookInvalidaError',
    'BillingError',
    'ConfigPlanosStripe',
    'PlanoInvalidoError',
    'ProvedorStripe',
    'ProvedorStripeMemoria',
    'ProvedorStripeReal',
    'ServicoBillingStripe',
    'agora_utc_iso',
]
