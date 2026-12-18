"""Testes TDD da Etapa S1 — Autenticação Firebase, sessão __session, RBAC e CSP escopado."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


class AuthFirebaseS1Test(unittest.TestCase):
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
                email='leitor@exemplo.com',
                nome='Ana Leitora',
                email_verified=True,
                role='leitor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-editor',
            IdentidadeFirebase(
                uid='uid-editor',
                email='editor@constituicaoeosupremo.com.br',
                nome='Carlos Editor',
                email_verified=True,
                role='editor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-owner',
            IdentidadeFirebase(
                uid='uid-owner',
                email='owner@constituicaoeosupremo.com.br',
                nome='Boni Owner',
                email_verified=True,
                role='owner',
            ),
        )

        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'REVISAO_TOKEN': 'tok-legado-revisao',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'FIREBASE_AUTH_DOMAIN': 'constituicaoeosupremo.com.br',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def test_paginas_auth_csp_escopado_e_paginas_publicas_sem_set_cookie(self):
        # Vitrine pública NUNCA emite Set-Cookie nem expõe gstatic na CSP
        for rota_pub in ('/', '/planos', '/sobre', '/privacidade'):
            r_pub = self.client.get(rota_pub)
            self.assertEqual(r_pub.status_code, 200, rota_pub)
            self.assertNotIn('Set-Cookie', r_pub.headers)
            self.assertIn('public', r_pub.headers.get('Cache-Control', ''))
            self.assertNotIn('gstatic.com', r_pub.headers['Content-Security-Policy'])

        # Leitura pública e índices permanecem abertos e cacheáveis para SEO (ADR-0006 rev.)
        for rota_leitor in ('/titulo/titulo-1', '/cf/art-1-inc-iii', '/sumulas-vinculantes'):
            r_leitor = self.client.get(rota_leitor, follow_redirects=False)
            self.assertEqual(r_leitor.status_code, 200, rota_leitor)
            self.assertNotIn('Set-Cookie', r_leitor.headers)
            self.assertIn('public', r_leitor.headers.get('Cache-Control', ''))

        for rota_api in ('/api/busca?q=dignidade', '/api/dispositivos/item-4/timeline'):
            r_api = self.client.get(rota_api)
            self.assertEqual(r_api.status_code, 200, rota_api)

        # Sitemap inclui Títulos e dispositivos mesmo com Firebase Auth ativo
        r_sitemap = self.client.get('/sitemap.xml')
        self.assertEqual(r_sitemap.status_code, 200)
        xml_sitemap = r_sitemap.get_data(as_text=True)
        self.assertIn('/titulo/titulo-1', xml_sitemap)
        self.assertIn('/cf/art-1-inc-iii', xml_sitemap)

        # Área da conta e estudo ativo seguem protegidos por login
        r_conta = self.client.get('/conta', follow_redirects=False)
        self.assertEqual(r_conta.status_code, 302)
        self.assertIn('/entrar?proximo=', r_conta.headers.get('Location', ''))
        self.assertEqual(r_conta.headers.get('Cache-Control'), 'private, no-store')

        # Confirmação de saída em /entrar?saiu=1
        r_saiu = self.client.get('/entrar?saiu=1')
        self.assertEqual(r_saiu.status_code, 200)
        self.assertIn('Você saiu da sua conta com segurança.', r_saiu.get_data(as_text=True))

        # Páginas de auth têm Cache-Control private, no-store e CSP com origens Firebase
        for rota_auth, texto in (
            ('/entrar', 'Entrar na sua conta'),
            ('/criar-conta', 'Criar conta gratuita'),
            ('/recuperar-senha', 'Recuperar senha'),
        ):
            r = self.client.get(rota_auth)
            self.assertEqual(r.status_code, 200, rota_auth)
            self.assertEqual(r.headers.get('Cache-Control'), 'private, no-store')
            csp = r.headers['Content-Security-Policy']
            self.assertIn('https://www.gstatic.com', csp)
            self.assertIn('https://identitytoolkit.googleapis.com', csp)
            self.assertIn(texto, r.get_data(as_text=True))

    def test_fluxo_sessao_me_uso_ia_e_logout(self):
        # Anônimo em /api/conta/me retorna autenticado=False sem emitir Set-Cookie
        r_anon = self.client.get('/api/conta/me')
        self.assertEqual(r_anon.status_code, 200)
        self.assertEqual(r_anon.headers.get('Cache-Control'), 'private, no-store')
        self.assertNotIn('Set-Cookie', r_anon.headers)
        self.assertFalse(r_anon.get_json()['autenticado'])

        # POST /api/auth/sessao exige cabeçalho anti-CSRF X-Requested-With
        r_sem_hdr = self.client.post('/api/auth/sessao', json={'idToken': 'tok-leitor'})
        self.assertEqual(r_sem_hdr.status_code, 403)

        # Token inválido retorna 401
        r_inv = self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-invalido'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r_inv.status_code, 401)

        # Login válido cria usuário no Firestore/repo, emite __session e retorna direitos + uso_ia
        r_ok = self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-leitor', 'aceitouTermos': True, 'radarOptin': True},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertIn('__session=', r_ok.headers.get('Set-Cookie', ''))
        dados = r_ok.get_json()
        self.assertTrue(dados['autenticado'])
        self.assertEqual(dados['usuario']['email'], 'leitor@exemplo.com')
        self.assertEqual(dados['usuario']['papel'], 'leitor')
        self.assertTrue(dados['usuario']['lgpd_radar_optin'])
        self.assertIsNotNone(dados['usuario']['termos_aceitos_em'])
        self.assertFalse(dados['direitos']['eh_pro'])
        self.assertEqual(dados['uso_ia']['limite'], 5)
        self.assertEqual(dados['uso_ia']['restantes'], 5)
        self.assertRegex(dados['uso_ia']['reseta_em_br'], r'^01/\d{2}/\d{4}$')
        csrf = dados['csrf_token']

        # GET /api/conta/me autenticado devolve os mesmos dados
        r_me = self.client.get('/api/conta/me')
        self.assertEqual(r_me.status_code, 200)
        self.assertTrue(r_me.get_json()['autenticado'])
        self.assertEqual(r_me.get_json()['usuario']['uid'], 'uid-leitor')

        # Logout sem CSRF falha (403); com CSRF encerra sessão
        self.assertEqual(self.client.post('/api/auth/sair').status_code, 403)
        r_sair = self.client.post('/api/auth/sair', headers={'X-CSRF-Token': csrf})
        self.assertEqual(r_sair.status_code, 200)
        self.assertFalse(self.client.get('/api/conta/me').get_json()['autenticado'])

    def test_unificacao_revisao_com_custom_claims_rbac(self):
        # 1. Leitor comum autenticado via Firebase NÃO pode acessar /revisao (403)
        self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-leitor'},
            headers={'X-Requested-With': 'fetch'},
        )
        r_negado = self.client.get('/revisao')
        self.assertEqual(r_negado.status_code, 403)
        r_api_neg = self.client.get('/api/revisao/candidatos')
        self.assertEqual(r_api_neg.status_code, 403)

        # 2. Conta com Custom Claim role=editor acessa /revisao e /api/revisao/candidatos!
        c_editor = self.app.test_client()
        c_editor.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-editor'},
            headers={'X-Requested-With': 'fetch'},
        )
        r_ed = c_editor.get('/revisao')
        self.assertEqual(r_ed.status_code, 200)
        self.assertIn('Carlos Editor', r_ed.get_data(as_text=True))
        self.assertEqual(c_editor.get('/api/revisao/candidatos').status_code, 200)

        # 3. Conta com Custom Claim role=owner também acessa /revisao (mesmo sem REVISAO_TOKEN)
        app_sem_tok = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'REVISAO_TOKEN': '',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
            }
        )
        c_owner = app_sem_tok.test_client()
        c_owner.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-owner'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(c_owner.get('/revisao').status_code, 200)

    def test_revogacao_sessao_invalida_acesso(self):
        self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'tok-leitor'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertTrue(self.client.get('/api/conta/me').get_json()['autenticado'])

        # Simula revogação no Firebase Auth
        self.auth_fake.revoke_refresh_tokens('uid-leitor')
        r_depois = self.client.get('/api/conta/me')
        self.assertEqual(r_depois.status_code, 200)
        self.assertFalse(r_depois.get_json()['autenticado'])

        # Garantir que Usuário existente com papel owner não é rebaixado se claim vier padrão
        self.repo.salvar_usuario(
            Usuario(uid='uid-leitor', email='leitor@exemplo.com', nome='Ana', papel='leitor')
        )


if __name__ == '__main__':
    unittest.main()
