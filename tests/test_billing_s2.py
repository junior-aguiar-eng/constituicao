"""Testes TDD da Etapa S2 — Stripe Checkout, Pix Anual, Customer Portal, Webhooks e /planos."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import calcular_direitos_plano
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def _assinar_stripe(payload: bytes, segredo: str, timestamp: int = 1797260000) -> str:
    msg = f'{timestamp}.'.encode() + payload
    assinatura = hmac.new(segredo.encode('utf-8'), msg, hashlib.sha256).hexdigest()
    return f't={timestamp},v1={assinatura}'


class BillingStripeS2Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(8), self.banco, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth_fake = ProvedorAuthMemoria()
        self.auth_fake.registrar_token(
            'tok-leitor',
            IdentidadeFirebase(
                uid='uid-leitor',
                email='assinante@exemplo.com',
                nome='João Assinante',
                email_verified=True,
                role='leitor',
            ),
        )
        self.webhook_secret = 'whsec_teste_segredo_123'
        self.stripe_fake = ProvedorStripeMemoria(webhook_secret=self.webhook_secret)

        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
                'STRIPE_PROVEDOR': self.stripe_fake,
                'STRIPE_WEBHOOK_SECRET': self.webhook_secret,
                'STRIPE_PRICE_PRO_MENSAL': 'price_mensal_123',
                'STRIPE_PRICE_PRO_ANUAL': 'price_anual_456',
                'STRIPE_PRICE_PRO_PIX_ANUAL': 'price_pix_789',
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def _logar_leitor(self) -> str:
        resp = self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-leitor', 'aceitouTermos': True},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(resp.status_code, 200)
        return str(resp.get_json()['csrf_token'])

    def test_pagina_planos_publica_cacheavel_e_no_sitemap(self):
        r = self.client.get('/planos')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('Set-Cookie', r.headers)
        self.assertIn('public', r.headers.get('Cache-Control', ''))
        html = r.get_data(as_text=True)
        self.assertIn('Plano Gratuito', html)
        self.assertIn('Pro Mensal', html)
        self.assertIn('Pro Anual', html)
        self.assertIn('Pix', html)
        self.assertIn('Entenda melhor com IA', html)
        self.assertIn(
            '<link rel="canonical" href="https://constituicaoeosupremo.com.br/planos">', html
        )

        # Páginas de retorno pós-checkout nunca são cacheadas
        for rota_ret in ('/planos/sucesso', '/planos/cancelado'):
            rr = self.client.get(rota_ret)
            self.assertEqual(rr.status_code, 200)
            self.assertEqual(rr.headers.get('Cache-Control'), 'private, no-store')

        sm = self.client.get('/sitemap.xml').get_data(as_text=True)
        self.assertIn('<loc>https://constituicaoeosupremo.com.br/planos</loc>', sm)

    def test_checkout_mensal_pix_e_customer_portal_com_auth_e_csrf(self):
        # Anônimo não cria checkout (401)
        r_anon = self.client.post('/api/billing/checkout', json={'plano': 'pro_mensal'})
        self.assertEqual(r_anon.status_code, 401)

        csrf = self._logar_leitor()

        # Sem CSRF -> 403
        r_sem_csrf = self.client.post('/api/billing/checkout', json={'plano': 'pro_mensal'})
        self.assertEqual(r_sem_csrf.status_code, 403)

        # Plano inválido -> 400
        r_inv = self.client.post(
            '/api/billing/checkout',
            json={'plano': 'plano_inexistente'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_inv.status_code, 400)

        # Checkout Pro Mensal (subscription) cria customer_id e devolve checkout_url
        r_men = self.client.post(
            '/api/billing/checkout',
            json={'plano': 'pro_mensal'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_men.status_code, 200)
        url_men = r_men.get_json()['checkout_url']
        self.assertTrue(url_men.startswith('https://checkout.stripe.com/'))
        u_atual = self.repo.obter_usuario('uid-leitor')
        self.assertIsNotNone(u_atual.stripe_customer_id)
        self.assertEqual(self.stripe_fake.ultima_sessao_checkout['mode'], 'subscription')
        self.assertEqual(self.stripe_fake.ultima_sessao_checkout['price_id'], 'price_mensal_123')

        # Checkout Pro Anual Pix usa mode='payment' + payment_method_types=['pix']
        r_pix = self.client.post(
            '/api/billing/checkout',
            json={'plano': 'pro_pix_anual'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_pix.status_code, 200)
        self.assertEqual(self.stripe_fake.ultima_sessao_checkout['mode'], 'payment')
        self.assertEqual(self.stripe_fake.ultima_sessao_checkout['payment_method_types'], ['pix'])

        # Customer Portal retorna URL do portal Stripe
        r_portal = self.client.post('/api/billing/portal', headers={'X-CSRF-Token': csrf})
        self.assertEqual(r_portal.status_code, 200)
        self.assertTrue(r_portal.get_json()['portal_url'].startswith('https://billing.stripe.com/'))

    def test_webhooks_hmac_idempotencia_pix_assinatura_carencia_e_cancelamento(self):
        self._logar_leitor()
        u = self.repo.obter_usuario('uid-leitor')
        u.stripe_customer_id = 'cus_teste_99'
        self.repo.salvar_usuario(u)

        # 1. Assinatura HMAC inválida é rejeitada com HTTP 400
        corpo_inv = json.dumps({'id': 'evt_bad', 'type': 'checkout.session.completed'}).encode()
        r_bad = self.client.post(
            '/api/billing/webhook',
            data=corpo_inv,
            headers={'Stripe-Signature': 't=123,v1=assinatura_falsa'},
        )
        self.assertEqual(r_bad.status_code, 400)

        # 2. Checkout Pix Anual ativa pro_pix_anual por 365 dias
        ev_pix = {
            'id': 'evt_pix_001',
            'type': 'checkout.session.completed',
            'data': {
                'object': {
                    'mode': 'payment',
                    'payment_status': 'paid',
                    'customer': 'cus_teste_99',
                    'client_reference_id': 'uid-leitor',
                    'metadata': {'uid': 'uid-leitor', 'plano': 'pro_pix_anual'},
                }
            },
        }
        raw_pix = json.dumps(ev_pix).encode()
        r_pix = self.client.post(
            '/api/billing/webhook',
            data=raw_pix,
            headers={'Stripe-Signature': _assinar_stripe(raw_pix, self.webhook_secret)},
        )
        self.assertEqual(r_pix.status_code, 200)
        self.assertEqual(r_pix.get_json()['status'], 'ok')

        u_pos_pix = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(u_pos_pix.plano, 'pro_pix_anual')
        self.assertEqual(u_pos_pix.status_assinatura, 'ativo')
        self.assertTrue(calcular_direitos_plano(u_pos_pix).eh_pro)
        pro_ate_1 = u_pos_pix.pro_ate

        # 3. Reentrega do mesmo evento (idempotência) devolve 200 duplicado sem somar +365 dias!
        r_dup = self.client.post(
            '/api/billing/webhook',
            data=raw_pix,
            headers={'Stripe-Signature': _assinar_stripe(raw_pix, self.webhook_secret)},
        )
        self.assertEqual(r_dup.status_code, 200)
        self.assertEqual(r_dup.get_json()['status'], 'duplicado')
        self.assertEqual(self.repo.obter_usuario('uid-leitor').pro_ate, pro_ate_1)

        # 4. Atualização de assinatura (pro_anual) + falha de fatura ativa carência de 3 dias
        futuro_ts = int((dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).timestamp())
        ev_sub = {
            'id': 'evt_sub_002',
            'type': 'customer.subscription.updated',
            'data': {
                'object': {
                    'id': 'sub_abc',
                    'customer': 'cus_teste_99',
                    'status': 'active',
                    'current_period_end': futuro_ts,
                    'items': {'data': [{'price': {'id': 'price_anual_456'}}]},
                }
            },
        }
        raw_sub = json.dumps(ev_sub).encode()
        self.assertEqual(
            self.client.post(
                '/api/billing/webhook',
                data=raw_sub,
                headers={'Stripe-Signature': _assinar_stripe(raw_sub, self.webhook_secret)},
            ).status_code,
            200,
        )
        u_sub = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(u_sub.plano, 'pro_anual')
        self.assertEqual(u_sub.stripe_subscription_id, 'sub_abc')

        ev_fail = {
            'id': 'evt_fail_003',
            'type': 'invoice.payment_failed',
            'data': {'object': {'customer': 'cus_teste_99', 'subscription': 'sub_abc'}},
        }
        raw_fail = json.dumps(ev_fail).encode()
        self.assertEqual(
            self.client.post(
                '/api/billing/webhook',
                data=raw_fail,
                headers={'Stripe-Signature': _assinar_stripe(raw_fail, self.webhook_secret)},
            ).status_code,
            200,
        )
        u_fail = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(u_fail.status_assinatura, 'em_atraso')
        self.assertIsNotNone(u_fail.carencia_ate)
        self.assertTrue(calcular_direitos_plano(u_fail).em_carencia)

        # 5. Exclusão definitiva da assinatura encerra Pro quando período terminou
        passado_ts = int((dt.datetime.now(dt.UTC) - dt.timedelta(days=1)).timestamp())
        ev_del = {
            'id': 'evt_del_004',
            'type': 'customer.subscription.deleted',
            'data': {
                'object': {
                    'id': 'sub_abc',
                    'customer': 'cus_teste_99',
                    'status': 'canceled',
                    'current_period_end': passado_ts,
                }
            },
        }
        raw_del = json.dumps(ev_del).encode()
        self.assertEqual(
            self.client.post(
                '/api/billing/webhook',
                data=raw_del,
                headers={'Stripe-Signature': _assinar_stripe(raw_del, self.webhook_secret)},
            ).status_code,
            200,
        )
        u_del = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(u_del.status_assinatura, 'cancelado')
        self.assertFalse(calcular_direitos_plano(u_del).eh_pro)


if __name__ == '__main__':
    unittest.main()
