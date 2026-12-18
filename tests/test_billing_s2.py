"""Testes TDD da Etapa S2 — Stripe Checkout, Pix Anual, Customer Portal, Webhooks e /planos."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from constituicao.billing.stripe_client import ProvedorStripeMemoria, ProvedorStripeReal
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
        self.assertIn('btn-ciclo-plano', html)
        self.assertIn('grifos (5 cores)', html)
        self.assertEqual(html.count('btn-assinar-plano'), 3)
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

    def test_sem_stripe_preserva_plano_gratuito_sem_oferecer_checkout(self):
        self.app.config.update(STRIPE_PROVEDOR=None, STRIPE_SECRET_KEY='')
        html = self.client.get('/planos').get_data(as_text=True)
        self.assertIn('/criar-conta', html)
        self.assertEqual(html.count('btn-assinar-plano'), 0)
        self.assertIn('As assinaturas Pro ainda não estão disponíveis', html)
        self._logar_leitor()
        for rota in ('/conta', '/conta/alertas'):
            pagina = self.client.get(rota).get_data(as_text=True)
            self.assertNotIn('Assinar Plano Pro', pagina)
            self.assertIn('/planos', pagina)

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

    def test_checkout_com_cliente_existente_permite_nome_e_endereco_fiscal(self):
        with patch('stripe.StripeClient') as sdk:
            cliente = sdk.return_value
            criar = cliente.v1.checkout.sessions.create
            criar.return_value = SimpleNamespace(url='https://checkout.stripe.com/test')
            provedor = ProvedorStripeReal('teste')
            provedor.criar_sessao_checkout(
                customer_id='cus_teste',
                price_id='price_mensal_123',
                mode='subscription',
                payment_method_types=None,
                uid='uid-leitor',
                plano='pro_mensal',
                success_url='https://example.com/sucesso',
                cancel_url='https://example.com/cancelado',
            )
            params = criar.call_args.kwargs['params']
            self.assertTrue(params['tax_id_collection']['enabled'])
            self.assertEqual(params.get('customer_update', {}).get('name'), 'auto')
            self.assertEqual(params.get('customer_update', {}).get('address'), 'auto')

    def test_seis_planos_confirmados_e_pix_uma_vez(self):
        self.app.config.update(
            STRIPE_PRICE_PRO_PLUS_MENSAL='price_pm',
            STRIPE_PRICE_PRO_PLUS_ANUAL='price_pa',
            STRIPE_PRICE_PRO_PLUS_PIX_ANUAL='price_pp',
        )
        csrf = self._logar_leitor()
        for plano in (
            'pro_mensal',
            'pro_anual',
            'pro_plus_mensal',
            'pro_plus_anual',
            'pro_pix_anual',
            'pro_plus_pix_anual',
        ):
            with self.subTest(plano=plano):
                checkout = self.client.post(
                    '/api/billing/checkout', json={'plano': plano}, headers={'X-CSRF-Token': csrf}
                )
                self.assertEqual(checkout.status_code, 200)
                sessao = {
                    'id': 'cs_' + plano,
                    'mode': self.stripe_fake.ultima_sessao_checkout['mode'],
                    'metadata': {'uid': 'uid-leitor', 'plano': plano},
                    'payment_status': 'paid',
                }
                fim = None
                eventos = ['completed']
                if 'pix' in plano:
                    eventos = ['async_payment_succeeded', 'completed']
                for idx, evento in enumerate(eventos):
                    corpo = json.dumps(
                        {
                            'id': f'evt_{evento}_{plano}',
                            'type': f'checkout.session.{evento}',
                            'data': {'object': sessao},
                        }
                    ).encode()
                    r = self.client.post(
                        '/api/billing/webhook',
                        data=corpo,
                        headers={'Stripe-Signature': _assinar_stripe(corpo, self.webhook_secret)},
                    )
                    self.assertEqual(r.get_json()['status'], 'duplicado' if idx else 'ok')
                    u = self.repo.obter_usuario('uid-leitor')
                    self.assertEqual(u.plano, plano)
                    self.assertEqual(calcular_direitos_plano(u).eh_pro_plus, 'plus' in plano)
                    if idx:
                        self.assertEqual(u.pro_ate, fim)
                    else:
                        fim = u.pro_ate

    def _checkout_assinado(self, evento, status, plano):
        pix = plano == 'pro_pix_anual'
        sessao = {
            'object': 'checkout.session',
            'id': 'cs_test_checkout',
            'customer': 'cus_teste',
            'mode': 'payment' if pix else 'subscription',
            'payment_status': status,
            'metadata': {'uid': 'uid-leitor', 'plano': plano},
        }
        corpo = json.dumps(
            {
                'object': 'event',
                'id': f'evt_{evento}_{status}',
                'type': f'checkout.session.{evento}',
                'data': {'object': sessao},
            }
        ).encode()
        assinatura = _assinar_stripe(corpo, self.webhook_secret, int(time.time()))
        resposta = self.client.post(
            '/api/billing/webhook', data=corpo, headers={'Stripe-Signature': assinatura}
        )
        self.assertEqual(resposta.status_code, 200)
        return self.repo.obter_usuario('uid-leitor')

    def test_checkout_sem_pagamento_nao_libera_assinatura(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        for evento in ('completed', 'async_payment_failed'):
            usuario = self._checkout_assinado(evento, 'unpaid', 'pro_mensal')
            self.assertFalse(calcular_direitos_plano(usuario).eh_pro)

    def test_pagamento_pix_assincrono_ativa_uma_vez_por_sessao(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        pendente = self._checkout_assinado('completed', 'unpaid', 'pro_pix_anual')
        self.assertFalse(calcular_direitos_plano(pendente).eh_pro)
        pago = self._checkout_assinado('async_payment_succeeded', 'paid', 'pro_pix_anual')
        self.assertTrue(calcular_direitos_plano(pago).eh_pro)
        self.assertIsNotNone(pago.pro_ate)
        repetido = self._checkout_assinado('completed', 'paid', 'pro_pix_anual')
        self.assertEqual(repetido.pro_ate, pago.pro_ate)

    def test_pix_reentrega_apos_falha_ao_concluir_evento_nao_duplica_passe(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        concluir = self.repo.concluir_evento_stripe

        def falhar_ao_confirmar(*args, **kwargs):
            if kwargs['status'] == 'ok':
                raise OSError('Falha simulada na confirmação')
            return concluir(*args, **kwargs)

        with (
            patch.object(self.repo, 'concluir_evento_stripe', falhar_ao_confirmar),
            self.assertRaises(OSError),
        ):
            self._checkout_assinado('completed', 'paid', 'pro_pix_anual')
        self.assertIsNone(self.repo.obter_usuario('uid-leitor').pro_ate)
        pago = self._checkout_assinado('completed', 'paid', 'pro_pix_anual')
        self.assertEqual(pago.plano, 'pro_pix_anual')
        vencimento = dt.datetime.fromisoformat(pago.pro_ate)
        self.assertLess(
            abs(vencimento - dt.datetime.now(dt.UTC) - dt.timedelta(days=365)),
            dt.timedelta(seconds=10),
        )

    def test_webhook_sdk_stripe_periodo_no_item_da_assinatura(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        for acao, status in [('updated', 'active'), ('deleted', 'canceled')]:
            with self.subTest(acao=acao):
                item = {'price': {'id': 'price_anual_456'}, 'current_period_end': 1893456000}
                evento = {
                    'object': 'event',
                    'id': f'evt_{acao}',
                    'type': f'customer.subscription.{acao}',
                    'data': {
                        'object': {
                            'object': 'subscription',
                            'id': 'sub_teste',
                            'customer': 'cus_teste',
                            'metadata': {'uid': 'uid-leitor'},
                            'status': status,
                            'items': {'object': 'list', 'data': [item]},
                        }
                    },
                }
                corpo = json.dumps(evento).encode()
                assinatura = _assinar_stripe(corpo, self.webhook_secret, int(time.time()))
                resp = self.client.post(
                    '/api/billing/webhook', data=corpo, headers={'Stripe-Signature': assinatura}
                )
                self.assertEqual(resp.status_code, 200)
                usuario = self.repo.obter_usuario('uid-leitor')
                self.assertEqual(usuario.plano, 'pro_anual')
                self.assertEqual(usuario.pro_ate, '2030-01-01T00:00:00Z')
                usuario.pro_ate = None
                self.repo.salvar_usuario(usuario)

    def test_lock_processando_expirado_permite_reentrega_webhook(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        chave = 'checkout:cs_test_checkout'
        self.assertTrue(
            self.repo.reservar_evento_stripe(
                'evt_travado', 'checkout.session.completed', checkout_id=chave
            )
        )
        # Lock recente continua bloqueando reentrega simultânea
        self.assertFalse(
            self.repo.reservar_evento_stripe(
                'evt_travado', 'checkout.session.completed', checkout_id=chave
            )
        )
        # Simula queda do processo: lock envelhecido (> TTL de 5 min) libera reentrega
        self.repo._eventos_stripe[chave].recebido_em = '2020-01-01T00:00:00Z'
        pago = self._checkout_assinado('completed', 'paid', 'pro_pix_anual')
        self.assertEqual(pago.plano, 'pro_pix_anual')
        self.assertTrue(calcular_direitos_plano(pago).eh_pro)

    def test_invoice_payment_succeeded_nao_sobrescreve_plano_nem_subscription_id(self):
        self._logar_leitor()
        u = self.repo.obter_usuario('uid-leitor')
        u.stripe_customer_id = 'cus_corrida'
        self.repo.salvar_usuario(u)

        servico = self.app.extensions['billing_stripe'].obter_servico()
        ev_fatura = {
            'customer': 'cus_corrida',
            'lines': {'data': [{'period': {'end': 1893456000}}]},
        }
        # Fatura lê o usuário ainda como gratuito antes de subscription.created commitar
        status, uid_af, campos, estender = servico._preparar_evento(
            'invoice.payment_succeeded', ev_fatura, agora=dt.datetime.now(dt.UTC)
        )
        self.assertEqual(status, 'ok')
        self.assertNotIn('plano', campos)
        self.assertNotIn('stripe_subscription_id', campos)

        # Enquanto isso, subscription.created commita plano e subscription_id
        u_atual = self.repo.obter_usuario('uid-leitor')
        u_atual.plano = 'pro_mensal'
        u_atual.stripe_subscription_id = 'sub_corrida_1'
        self.repo.salvar_usuario(u_atual)

        # Agora a fatura conclui sua transação: não deve apagar plano nem subscription_id
        self.repo.reservar_evento_stripe('evt_inv_corrida', 'invoice.payment_succeeded')
        self.repo.concluir_evento_stripe(
            'evt_inv_corrida',
            status=status,
            uid_afetado=uid_af,
            campos_usuario=campos,
            estender_pro_dias=estender,
        )
        final = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(final.plano, 'pro_mensal')
        self.assertEqual(final.stripe_subscription_id, 'sub_corrida_1')
        self.assertEqual(final.status_assinatura, 'ativo')
        self.assertEqual(final.pro_ate, '2030-01-01T00:00:00Z')

    def test_item_assinatura_basil_com_preco_legado_preserva_vigencia(self):
        self._logar_leitor()
        self.app.config['STRIPE_PROVEDOR'] = ProvedorStripeReal('teste')
        evento = {
            'object': 'event',
            'id': 'evt_basil_legado',
            'type': 'customer.subscription.updated',
            'data': {
                'object': {
                    'object': 'subscription',
                    'id': 'sub_legado',
                    'customer': 'cus_teste',
                    'metadata': {'uid': 'uid-leitor'},
                    'status': 'active',
                    'items': {
                        'object': 'list',
                        'data': [
                            {
                                'price': {'id': 'price_antigo_reajustado'},
                                'current_period_end': 1893456000,
                            }
                        ],
                    },
                }
            },
        }
        corpo = json.dumps(evento).encode()
        assinatura = _assinar_stripe(corpo, self.webhook_secret, int(time.time()))
        resp = self.client.post(
            '/api/billing/webhook', data=corpo, headers={'Stripe-Signature': assinatura}
        )
        self.assertEqual(resp.status_code, 200)
        usuario = self.repo.obter_usuario('uid-leitor')
        self.assertEqual(usuario.pro_ate, '2030-01-01T00:00:00Z')

    def test_planos_exibe_botoes_apenas_para_precos_configurados_e_expoe_no_me(self):
        self.app.config.update(
            STRIPE_PRICE_PRO_MENSAL='price_mensal_123',
            STRIPE_PRICE_PRO_ANUAL='',
            STRIPE_PRICE_PRO_PIX_ANUAL='',
        )
        html_parcial = self.client.get('/planos').get_data(as_text=True)
        self.assertEqual(html_parcial.count('btn-assinar-plano'), 1)
        self.assertIn('data-plano="pro_mensal"', html_parcial)
        self.assertNotIn('data-plano="pro_anual"', html_parcial)
        self.assertNotIn('data-plano="pro_pix_anual"', html_parcial)
        self.assertTrue(self.client.get('/api/conta/me').get_json()['billing_habilitado'])

        # Sem nenhum preço configurado, mesmo com provedor/chave, desabilita oferta de compra
        self.app.config.update(STRIPE_PRICE_PRO_MENSAL='')
        html_vazio = self.client.get('/planos').get_data(as_text=True)
        self.assertEqual(html_vazio.count('btn-assinar-plano'), 0)
        self.assertFalse(self.client.get('/api/conta/me').get_json()['billing_habilitado'])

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
