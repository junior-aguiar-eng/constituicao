"""Testes automatizados da Etapa S11: Plano Pro+ Aprovação, Tutor, Discursivas e Governança Dual."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ConfigPlanosStripe
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario, calcular_direitos_plano
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_concursos_s8 import _payload_s8


class TesteEtapaS11ProPlus(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'cf-s11.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.gemini = ClienteGeminiMemoria()

        self.u_free = Usuario(uid='u-free', email='free@teste.local', plano='gratuito')
        self.u_pro = Usuario(
            uid='u-pro',
            email='pro@teste.local',
            plano='pro_anual',
            status_assinatura='ativo',
        )
        self.u_plus = Usuario(
            uid='u-plus',
            email='plus@teste.local',
            plano='pro_plus_mensal',
            status_assinatura='ativo',
        )
        self.u_owner = Usuario(
            uid='u-owner',
            email='owner@teste.local',
            papel='owner',
            plano='gratuito',
        )
        for u in (self.u_free, self.u_pro, self.u_plus, self.u_owner):
            self.repo.salvar_usuario(u)

        self.auth_stub = ProvedorAuthMemoria()
        self.auth_stub.registrar_token(
            'tok-free', IdentidadeFirebase(uid='u-free', email='free@teste.local', nome='Free')
        )
        self.auth_stub.registrar_token(
            'tok-pro', IdentidadeFirebase(uid='u-pro', email='pro@teste.local', nome='Pro')
        )
        self.auth_stub.registrar_token(
            'tok-plus', IdentidadeFirebase(uid='u-plus', email='plus@teste.local', nome='Plus')
        )
        self.auth_stub.registrar_token(
            'tok-owner',
            IdentidadeFirebase(
                uid='u-owner', email='owner@teste.local', nome='Owner', role='owner'
            ),
        )
        self.app = criar_app(
            config={
                'DB_PATH': self.db_path,
                'TESTING': True,
                'SECRET_KEY': 'chave-teste-s11',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_stub,
                'IA_CLIENTE_GEMINI': self.gemini,
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES': 50,
                'IA_LIMITE_GLOBAL_DEDICADA_MES': 20,
                'STRIPE_PRICE_PRO_PLUS_MENSAL': 'price_plus_m',
                'STRIPE_PRICE_PRO_PLUS_ANUAL': 'price_plus_a',
                'STRIPE_PRICE_PRO_PLUS_PIX_ANUAL': 'price_plus_pix',
            },
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _logar(self, token: str) -> str:
        r = self.client.post(
            '/api/auth/sessao',
            headers={'X-Requested-With': 'fetch'},
            json={'idToken': token},
        )
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        pg = self.client.get('/conta')
        html = pg.get_data(as_text=True)
        m = 'data-csrf="'
        i = html.index(m) + len(m)
        return html[i : html.index('"', i)]

    def test_direitos_pro_plus_e_config_stripe(self) -> None:
        d_free = calcular_direitos_plano(self.u_free)
        d_pro = calcular_direitos_plano(self.u_pro)
        d_plus = calcular_direitos_plano(self.u_plus)
        d_owner = calcular_direitos_plano(self.u_owner)

        self.assertFalse(d_free.eh_pro_plus)
        self.assertEqual(d_free.cota_tutor_mensal, 0)
        self.assertFalse(d_pro.eh_pro_plus)
        self.assertEqual(d_pro.cota_discursiva_mensal, 0)
        self.assertTrue(d_plus.eh_pro)
        self.assertTrue(d_plus.eh_pro_plus)
        self.assertEqual(d_plus.cota_tutor_mensal, 40)
        self.assertEqual(d_plus.cota_discursiva_mensal, 10)
        self.assertTrue(d_owner.eh_pro_plus)

        cfg = ConfigPlanosStripe(
            price_pro_plus_mensal='price_plus_m',
            price_pro_plus_anual='price_plus_a',
            price_pro_plus_pix_anual='price_plus_pix',
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_mensal'), ('price_plus_m', 'subscription', None)
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_anual'), ('price_plus_a', 'subscription', None)
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_pix_anual'), ('price_plus_pix', 'payment', ['pix'])
        )
        self.assertEqual(cfg.plano_por_price_id('price_plus_a'), 'pro_plus_anual')

    def test_rbac_bloqueia_free_e_pro_no_tutor_e_discursivas(self) -> None:
        for tok in ('tok-free', 'tok-pro'):
            csrf = self._logar(tok)
            r_tut = self.client.post(
                '/api/ia/tutor',
                headers={'X-CSRF-Token': csrf},
                json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'Qual o alcance da regra?'},
            )
            self.assertEqual(r_tut.status_code, 403)
            self.assertTrue(r_tut.get_json().get('requer_pro_plus'))

            r_disc = self.client.post(
                '/api/ia/discursiva/gerar',
                headers={'X-CSRF-Token': csrf},
                json={'dispositivo_id': 'item-inc-iii', 'banca': 'fgv', 'nivel': 'intermediario'},
            )
            self.assertEqual(r_disc.status_code, 403)
            self.assertTrue(r_disc.get_json().get('requer_pro_plus'))

    def test_tutor_multiturno_limite_8_turnos_e_800_chars(self) -> None:
        csrf = self._logar('tok-plus')

        # Mensagem acima de 800 chars rejeitada
        r_long = self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf},
            json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'A' * 805},
        )
        self.assertEqual(r_long.status_code, 400)

        # 8 turnos na mesma sessão debitam apenas 1 sessão na cota mensal
        sessao_id = None
        for turno in range(1, 9):
            r = self.client.post(
                '/api/ia/tutor',
                headers={'X-CSRF-Token': csrf},
                json={
                    'dispositivo_id': 'item-inc-iii',
                    'mensagem': f'Pergunta constitucional turno {turno}?',
                    'sessao_id': sessao_id,
                },
            )
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            dados = r.get_json()
            sessao_id = dados['sessao_id']
            self.assertEqual(dados['turnos_usuario'], turno)
            self.assertEqual(dados['uso_ia']['consumidos'], 1)
            self.assertTrue(dados['citacoes_oficiais'][0]['url'].startswith('/cf/'))

        # 9º turno na mesma sessão deve retornar 400
        r9 = self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf},
            json={
                'dispositivo_id': 'item-inc-iii',
                'mensagem': 'Nona pergunta na mesma sessão?',
                'sessao_id': sessao_id,
            },
        )
        self.assertEqual(r9.status_code, 400)

    def test_discursiva_gerar_oculta_espelho_e_corrigir_revela_nota(self) -> None:
        csrf = self._logar('tok-plus')
        r_gen = self.client.post(
            '/api/ia/discursiva/gerar',
            headers={'X-CSRF-Token': csrf},
            json={'dispositivo_id': 'item-inc-iii', 'banca': 'fgv', 'nivel': 'avancado'},
        )
        self.assertEqual(r_gen.status_code, 201, r_gen.get_data(as_text=True))
        disc = r_gen.get_json()['discursiva']
        self.assertEqual(disc['status'], 'aberta')
        self.assertEqual(disc['espelho'], [])
        self.assertGreaterEqual(len(disc['comandos']), 2)

        r_cor = self.client.post(
            '/api/ia/discursiva/corrigir',
            headers={'X-CSRF-Token': csrf},
            json={
                'discursiva_id': disc['id'],
                'resposta': (
                    'Conforme o Art. 5º da Constituição Federal de 1988 e a jurisprudência '
                    'consolidada do Supremo Tribunal Federal, o ato normativo viola diretamente '
                    'as garantias fundamentais e ultrapassa os limites constitucionais.'
                ),
            },
        )
        self.assertEqual(r_cor.status_code, 200, r_cor.get_data(as_text=True))
        res = r_cor.get_json()
        self.assertEqual(res['discursiva']['status'], 'corrigida')
        self.assertGreater(len(res['discursiva']['espelho']), 0)
        self.assertIsNotNone(res['discursiva']['nota_obtida'])
        self.assertEqual(res['uso_ia']['consumidos'], 1)

        # Página /conta/discursivas renderiza com sucesso
        r_pg = self.client.get('/conta/discursivas')
        self.assertEqual(r_pg.status_code, 200)
        self.assertIn('Corretor de Discursivas', r_pg.get_data(as_text=True))

    def test_governanca_dual_admin_e_lgpd_completo(self) -> None:
        csrf_plus = self._logar('tok-plus')
        self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf_plus},
            json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'Qual o efeito vinculante?'},
        )
        self.client.post(
            '/api/ia/discursiva/gerar',
            headers={'X-CSRF-Token': csrf_plus},
            json={'dispositivo_id': 'item-inc-iii', 'banca': 'cebraspe', 'nivel': 'intermediario'},
        )

        # Exportação LGPD inclui sessoes_tutor e discursivas
        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        pacote = r_lgpd.get_json()
        self.assertEqual(len(pacote['sessoes_tutor']), 1)
        self.assertEqual(len(pacote['discursivas']), 1)

        # Exclusão apaga tudo
        self.repo.excluir_usuario_completo('u-plus')
        self.assertEqual(self.repo.listar_sessoes_tutor('u-plus'), [])
        self.assertEqual(self.repo.listar_discursivas('u-plus'), [])

        # Admin enxerga circuit breaker dedicado e custo estimado
        self._logar('tok-owner')
        r_kpi = self.client.get('/api/admin/kpis')
        self.assertEqual(r_kpi.status_code, 200)
        ia = r_kpi.get_json()['ia']
        self.assertEqual(ia['geracoes_dedicadas'], 2)
        self.assertEqual(ia['limite_dedicada'], 20)
        self.assertGreater(ia['custo_estimado_usd'], 0)
        self.assertEqual(ia['operacoes'].get('tutor'), 1)
        self.assertEqual(ia['operacoes'].get('discursiva_gerar'), 1)

        r_adm_ia = self.client.get('/admin/ia')
        self.assertEqual(r_adm_ia.status_code, 200)
        self.assertIn('CB Dedicada Pro+', r_adm_ia.get_data(as_text=True))

        r_planos = self.client.get('/planos')
        self.assertEqual(r_planos.status_code, 200)
        self.assertIn('Pro+ Aprovação', r_planos.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
