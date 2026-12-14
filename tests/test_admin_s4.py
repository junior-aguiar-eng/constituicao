"""Testes TDD da Etapa S4 — Painel do Proprietário (/admin), B2B, Monitor Stripe e Auditoria."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import (
    ExplicacaoIACache,
    Usuario,
    calcular_direitos_plano,
    competencia_utc,
)
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


class PainelProprietarioAdminS4Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(6), self.banco, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth_fake = ProvedorAuthMemoria()
        self.auth_fake.registrar_token(
            'tok-leitor',
            IdentidadeFirebase(
                uid='uid-leitor',
                email='leitor@exemplo.com',
                nome='Leitor Comum',
                email_verified=True,
                role='leitor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-editor',
            IdentidadeFirebase(
                uid='uid-editor',
                email='editor@exemplo.com',
                nome='Editor STF',
                email_verified=True,
                role='editor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-owner',
            IdentidadeFirebase(
                uid='uid-owner',
                email='dono@constituicaoeosupremo.com.br',
                nome='Proprietário',
                email_verified=True,
                role='owner',
            ),
        )
        self.stripe_fake = ProvedorStripeMemoria(webhook_secret='whsec_test')

        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
                'STRIPE_PROVEDOR': self.stripe_fake,
                'STRIPE_WEBHOOK_SECRET': 'whsec_test',
                'STRIPE_PRICE_PRO_MENSAL': 'price_m',
                'STRIPE_PRICE_PRO_ANUAL': 'price_a',
                'STRIPE_PRICE_PRO_PIX_ANUAL': 'price_p',
                'IA_LIMITE_GLOBAL_GERACOES_MES': 4000,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def _logar(self, token: str) -> str:
        r = self.client.post(
            '/api/auth/sessao',
            json={'idToken': token, 'aceitouTermos': True},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r.status_code, 200)
        return str(r.get_json()['csrf_token'])

    def test_rbac_estrito_owner_bloqueia_anonimo_leitor_e_editor(self):
        rotas_html = (
            '/admin',
            '/admin/usuarios',
            '/admin/b2b',
            '/admin/pagamentos',
            '/admin/ia',
            '/admin/auditoria',
        )
        # 1. Anônimo -> 302 /entrar em HTML e 401 em API
        for rota in rotas_html:
            r = self.client.get(rota, follow_redirects=False)
            self.assertEqual(r.status_code, 302, f'Esperava 302 em {rota}')
            self.assertIn('/entrar', r.headers.get('Location', ''))
            self.assertEqual(r.headers.get('Cache-Control'), 'private, no-store')
        self.assertEqual(self.client.get('/api/admin/kpis').status_code, 401)

        # 2. Leitor -> 403 em tudo
        self._logar('tok-leitor')
        for rota in rotas_html:
            self.assertEqual(self.client.get(rota).status_code, 403, f'Leitor entrou em {rota}')
        self.assertEqual(self.client.get('/api/admin/kpis').status_code, 403)

        # 3. Editor -> 403 em tudo no /admin (editor só acessa /revisao)
        self._logar('tok-editor')
        for rota in rotas_html:
            self.assertEqual(self.client.get(rota).status_code, 403, f'Editor entrou em {rota}')
        self.assertEqual(self.client.get('/api/admin/kpis').status_code, 403)

        # 4. Owner -> 200 em todas as telas do /admin
        self._logar('tok-owner')
        for rota in rotas_html:
            ro = self.client.get(rota)
            self.assertEqual(ro.status_code, 200, f'Falha ao abrir {rota} como owner')
            self.assertEqual(ro.headers.get('Cache-Control'), 'private, no-store')

    def test_gestao_usuarios_acoes_auditadas_com_motivo_obrigatorio(self):
        csrf_owner = self._logar('tok-owner')
        self.repo.salvar_usuario(
            Usuario(
                uid='u-alvo',
                email='alvo@exemplo.com',
                nome='Usuário Alvo',
                papel='leitor',
                plano='gratuito',
                status_assinatura='inativo',
                stripe_customer_id='cus_reconciliar_1',
                stripe_subscription_id='sub_reconciliar_1',
            )
        )

        # Sem motivo -> 400; sem CSRF -> 403
        r_sem_csrf = self.client.post(
            '/api/admin/usuarios/u-alvo/cortesia',
            json={'pro_ate': '2027-06-01T00:00:00Z', 'motivo': 'Cortesia teste'},
        )
        self.assertEqual(r_sem_csrf.status_code, 403)

        r_sem_motivo = self.client.post(
            '/api/admin/usuarios/u-alvo/cortesia',
            json={'pro_ate': '2027-06-01T00:00:00Z', 'motivo': '   '},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_sem_motivo.status_code, 400)

        # 1. Conceder cortesia Pro
        r_cort = self.client.post(
            '/api/admin/usuarios/u-alvo/cortesia',
            json={'pro_ate': '2027-06-01T00:00:00Z', 'motivo': 'Parceria acadêmica USP'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_cort.status_code, 200)
        u_cort = self.repo.obter_usuario('u-alvo')
        assert u_cort is not None
        self.assertEqual(u_cort.status_assinatura, 'cortesia')
        self.assertTrue(calcular_direitos_plano(u_cort).eh_pro)

        # 2. Ajustar cota extra de IA no mês atual
        r_cota = self.client.post(
            '/api/admin/usuarios/u-alvo/cota-ia',
            json={'cota_extra': 25, 'motivo': 'Compensação suporte'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_cota.status_code, 200)
        u_cota = self.repo.obter_usuario('u-alvo')
        assert u_cota is not None
        self.assertEqual(calcular_direitos_plano(u_cota).cota_ia_mensal, 175)  # 150 + 25

        # 3. Alterar papel leitor -> editor (bloqueia promover owner pela web)
        r_owner_web = self.client.post(
            '/api/admin/usuarios/u-alvo/papel',
            json={'papel': 'owner', 'motivo': 'Tentativa indevida'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_owner_web.status_code, 400)

        r_papel = self.client.post(
            '/api/admin/usuarios/u-alvo/papel',
            json={'papel': 'editor', 'motivo': 'Novo curador editorial STF'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_papel.status_code, 200)
        self.assertEqual(self.repo.obter_usuario('u-alvo').papel, 'editor')
        self.assertEqual(self.auth_fake.claims_atualizadas.get('u-alvo'), 'editor')

        # 4. Revogar Pro manualmente
        r_rev = self.client.post(
            '/api/admin/usuarios/u-alvo/revogar-pro',
            json={'motivo': 'Fim do período de cortesia'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_rev.status_code, 200)
        u_rev = self.repo.obter_usuario('u-alvo')
        assert u_rev is not None
        self.assertEqual(u_rev.plano, 'gratuito')
        self.assertFalse(calcular_direitos_plano(u_rev).eh_pro)

        # 5. Reconciliar assinatura real via Stripe
        futuro_ts = int((dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).timestamp())
        self.stripe_fake.assinaturas_simuladas['sub_reconciliar_1'] = {
            'id': 'sub_reconciliar_1',
            'customer': 'cus_reconciliar_1',
            'status': 'active',
            'current_period_end': futuro_ts,
            'metadata': {'uid': 'u-alvo', 'plano': 'pro_mensal'},
            'items': {'data': [{'price': {'id': 'price_m'}}]},
        }
        r_sync = self.client.post(
            '/api/admin/usuarios/u-alvo/sincronizar-stripe',
            json={'motivo': 'Conferência de suporte Stripe'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_sync.status_code, 200)
        self.assertEqual(self.repo.obter_usuario('u-alvo').plano, 'pro_mensal')

        # Detalhe HTML do usuário e trilha de auditoria imutável com 5 ações registradas
        r_det = self.client.get('/admin/usuarios/u-alvo')
        self.assertEqual(r_det.status_code, 200)
        self.assertIn('alvo@exemplo.com', r_det.get_data(as_text=True))

        logs = self.repo.listar_auditoria_admin(limite=20)
        self.assertEqual(len(logs), 5)
        self.assertTrue(all(lg.ator_uid == 'uid-owner' and lg.motivo for lg in logs))

    def test_gestao_b2b_pagamentos_e_governanca_ia(self):
        csrf_owner = self._logar('tok-owner')

        # Cria dois usuários para testar limite de assentos B2B
        self.repo.salvar_usuario(Usuario(uid='u-b1', email='ana@escritorio.adv.br', nome='Ana'))
        self.repo.salvar_usuario(Usuario(uid='u-b2', email='bruno@escritorio.adv.br', nome='Bruno'))

        r_org = self.client.post(
            '/api/admin/b2b',
            json={
                'nome': 'Escritório Constitucional Ltda',
                'cnpj': '12.345.678/0001-99',
                'dominio_email': 'escritorio.adv.br',
                'limite_assentos': 1,
                'vigencia_ate': '2027-12-31T00:00:00Z',
                'motivo': 'Contrato anual assinado',
            },
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_org.status_code, 201)
        org_id = r_org.get_json()['organizacao']['org_id']

        # Vincula 1º membro (OK)
        r_m1 = self.client.post(
            f'/api/admin/b2b/{org_id}/membros',
            json={'email': 'ana@escritorio.adv.br', 'motivo': 'Onboarding equipe'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_m1.status_code, 200)
        u_ana = self.repo.obter_usuario('u-b1')
        assert u_ana is not None
        self.assertEqual(u_ana.plano, 'b2b')
        self.assertEqual(u_ana.org_id, org_id)

        # 2º membro ultrapassa limite_assentos=1 -> 409
        r_m2 = self.client.post(
            f'/api/admin/b2b/{org_id}/membros',
            json={'email': 'bruno@escritorio.adv.br', 'motivo': 'Extra'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_m2.status_code, 409)

        # Governança de IA: cache + métricas + invalidação auditada
        comp = competencia_utc()
        self.repo.salvar_explicacao_ia_cache(
            ExplicacaoIACache(
                chave_cache='item-7__sv-11__v1',
                dispositivo_id='item-7',
                julgado_id='sv-11',
                versao_template='v1',
                modelo='gemini-2.5-flash',
                hash_fonte='abc123',
                conteudo={'resumo_executivo': 'Teste'},
                tokens_entrada=800,
                tokens_saida=600,
            )
        )
        self.repo.registrar_geracao_ia_global(
            comp, limite_global=4000, tokens_entrada=800, tokens_saida=600
        )
        self.repo.registrar_cache_hit_ia_global(comp)

        r_ia = self.client.get('/admin/ia')
        self.assertEqual(r_ia.status_code, 200)
        self.assertIn('50%', r_ia.get_data(as_text=True))

        r_inv = self.client.post(
            '/api/admin/ia/invalidar-cache',
            json={'chave_cache': 'item-7__sv-11__v1', 'motivo': 'Atualização de tese'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_inv.status_code, 200)
        self.assertIsNone(self.repo.obter_explicacao_ia_cache('item-7__sv-11__v1'))

        # Monitor de pagamentos + KPIs executivos
        self.repo.reservar_evento_stripe('evt_fail_1', 'invoice.payment_failed')
        self.repo.concluir_evento_stripe('evt_fail_1', status='erro', erro='Timeout simulado')

        r_pag = self.client.get('/admin/pagamentos?status=erro')
        self.assertEqual(r_pag.status_code, 200)
        self.assertIn('evt_fail_1', r_pag.get_data(as_text=True))

        r_kpis = self.client.get('/api/admin/kpis')
        self.assertEqual(r_kpis.status_code, 200)
        kpis = r_kpis.get_json()
        self.assertGreaterEqual(kpis['total_contas'], 3)
        self.assertEqual(kpis['por_plano']['b2b'], 1)
        self.assertEqual(kpis['ia']['geracoes_novas'], 1)
        self.assertEqual(kpis['ia']['cache_hits'], 1)


if __name__ == '__main__':
    unittest.main()
