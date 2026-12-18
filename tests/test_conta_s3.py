"""Testes TDD da Etapa S3 — Painel do Usuário (/conta), Recursos Pro, Alertas e LGPD."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Alerta, Usuario, competencia_utc
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.contas.servicos_conta import (
    NotificadorAlertasMemoria,
    avaliar_alertas_pos_revisao,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def _payload_s3() -> dict:
    """Base sintética com >= 12 dispositivos e marcos de EC para testar limites e filtros Pro."""
    dados = _payload_denso(12)
    # Adiciona marco de EC 90/2015 no Art. 1º (item-4) para testar filtro pos_ec
    dados['itens'][2]['texto'] = (
        'Art. 1º — A República Federativa do Brasil (Redação dada pela EC 90/2015).'
    )
    prox_ordem = len(dados['itens']) + 1
    for num in range(10, 22):
        dados['itens'].append(
            {
                'id': f'item-extra-{num}',
                'ordem': prox_ordem,
                'texto': f'Art. {num}º — Dispositivo sintético de teste número {num}.',
                'nivel': 1,
                'pai_id': 'item-3',
                'grupos': [],
            }
        )
        prox_ordem += 1
    return dados


class PainelContaProLGPDTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s3(), self.banco, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth_fake = ProvedorAuthMemoria()
        self.auth_fake.registrar_token(
            'tok-free',
            IdentidadeFirebase(
                uid='uid-free',
                email='free@exemplo.com',
                nome='Leitor Gratuito',
                email_verified=True,
                role='leitor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-pro',
            IdentidadeFirebase(
                uid='uid-pro',
                email='pro@exemplo.com',
                nome='Assinante Pro',
                email_verified=True,
                role='leitor',
            ),
        )
        self.stripe_fake = ProvedorStripeMemoria(webhook_secret='whsec_test')
        self.notificador = NotificadorAlertasMemoria()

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
                'NOTIFICADOR_ALERTAS': self.notificador,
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

    def _promover_para_pro(self, uid: str, *, sub_id: str | None = 'sub_ativa_99') -> None:
        u = self.repo.obter_usuario(uid)
        assert u is not None
        futuro = (
            (dt.datetime.now(dt.UTC) + dt.timedelta(days=30))
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
        u.plano = 'pro_mensal'
        u.status_assinatura = 'ativo'
        u.pro_ate = futuro
        u.stripe_customer_id = 'cus_pro_99'
        u.stripe_subscription_id = sub_id
        self.repo.salvar_usuario(u)

    def test_owner_recebe_plano_pro_e_paginas_publicas_carregam_nav_conta(self):
        for rota_pub in ('/', '/planos', '/sobre'):
            html_pub = self.client.get(rota_pub).get_data(as_text=True)
            self.assertIn('conta_leitor.js', html_pub, f'conta_leitor.js ausente em {rota_pub}')

        self.auth_fake.registrar_token(
            'tok-owner',
            IdentidadeFirebase(
                uid='uid-owner',
                email='owner@constituicao.br',
                nome='Proprietário',
                role='owner',
            ),
        )
        self._logar('tok-owner')
        resp_me = self.client.get('/api/conta/me').get_json()
        self.assertTrue(resp_me['direitos']['eh_pro'])
        self.assertEqual(resp_me['direitos']['cota_ia_mensal'], 150)

        html_conta = self.client.get('/conta').get_data(as_text=True)
        self.assertIn('Plano Pro (Proprietário)', html_conta)
        self.assertIn('Ativo (Proprietário)', html_conta)
        self.assertNotIn('Plano Gratuito', html_conta)

    def test_paginas_conta_exigem_sessao_e_exibem_uso_ia_e_assinatura(self):
        for rota in (
            '/conta',
            '/conta/favoritos',
            '/conta/notas',
            '/conta/alertas',
            '/conta/privacidade',
        ):
            r = self.client.get(rota, follow_redirects=False)
            self.assertEqual(r.status_code, 302, f'Esperava 302 em {rota}')
            self.assertIn('/entrar', r.headers.get('Location', ''))
            self.assertEqual(r.headers.get('Cache-Control'), 'private, no-store')

        self._logar('tok-free')
        comp = competencia_utc()
        self.repo.reservar_cota_ia('uid-free', comp, 'item-7__sv-11', limite=5)
        self.repo.reservar_cota_ia('uid-free', comp, 'item-4__adi-1001', limite=5)

        r_conta = self.client.get('/conta')
        self.assertEqual(r_conta.status_code, 200)
        self.assertEqual(r_conta.headers.get('Cache-Control'), 'private, no-store')
        html = r_conta.get_data(as_text=True)
        self.assertIn('Uso de IA no mês', html)
        self.assertIn('2 de 5', html)
        self.assertIn('3 restantes', html)
        self.assertIn('Assinar Plano Pro', html)
        self.assertIn('Súmula Vinculante 11', html)
        self.assertIn('/cf/art-1-inc-iii?julgado=sv-11', html)

        for aba in ('/conta/favoritos', '/conta/notas', '/conta/alertas', '/conta/privacidade'):
            ra = self.client.get(aba)
            self.assertEqual(ra.status_code, 200, f'Falha ao renderizar {aba}')
            self.assertEqual(ra.headers.get('Cache-Control'), 'private, no-store')

    def test_favoritos_limite_10_gratuito_e_ilimitado_pro(self):
        csrf_free = self._logar('tok-free')

        # Salva 10 favoritos (Art. 10º a Art. 19º)
        for num in range(10, 20):
            r = self.client.post(
                '/api/conta/favoritos',
                json={'dispositivo_slug': f'art-{num}', 'etiquetas': ['concurso', 'stf']},
                headers={'X-CSRF-Token': csrf_free},
            )
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

        # 11º favorito no Gratuito -> 403 com requer_pro
        r11 = self.client.post(
            '/api/conta/favoritos',
            json={'dispositivo_slug': 'art-20'},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r11.status_code, 403)
        self.assertTrue(r11.get_json().get('requer_pro'))

        # Atualizar etiqueta de um já existente dentro dos 10 continua permitido
        r_upd = self.client.post(
            '/api/conta/favoritos',
            json={'dispositivo_slug': 'art-10', 'etiquetas': ['revisar']},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_upd.status_code, 201)

        # Remover 1 libera vaga
        r_del = self.client.delete(
            '/api/conta/favoritos/art-19',
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_del.status_code, 200)
        r_ok = self.client.post(
            '/api/conta/favoritos',
            json={'dispositivo_slug': 'art-20'},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_ok.status_code, 201)

        # Promove para Pro -> 11º e 12º favoritos liberados
        self._promover_para_pro('uid-free')
        for slug in ('art-19', 'art-21'):
            r_pro = self.client.post(
                '/api/conta/favoritos',
                json={'dispositivo_slug': slug},
                headers={'X-CSRF-Token': csrf_free},
            )
            self.assertEqual(r_pro.status_code, 201)

        lista = self.client.get('/api/conta/favoritos').get_json()
        self.assertEqual(len(lista['favoritos']), 12)

    def test_recursos_pro_notas_alertas_dossie_e_filtros_avancados(self):
        # 1. Timeline básica permanece pública/cacheável (200); filtros Pro exigem login (401)
        r_anon = self.client.get('/api/dispositivos/item-4/timeline')
        self.assertEqual(r_anon.status_code, 200)
        self.assertIn('public', r_anon.headers.get('Cache-Control', ''))
        r_anon_pro = self.client.get('/api/dispositivos/item-4/timeline?orgao=Plenário')
        self.assertEqual(r_anon_pro.status_code, 401)

        # 2. Gratuito acessa timeline básica (200), mas recebe 403 requer_pro nos recursos Pro
        csrf_free = self._logar('tok-free')
        r_free_tl = self.client.get('/api/dispositivos/item-4/timeline')
        self.assertEqual(r_free_tl.status_code, 200)
        self.assertEqual(
            self.client.put(
                '/api/conta/notas/art-1',
                json={'conteudo_md': 'Minha nota'},
                headers={'X-CSRF-Token': csrf_free},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                '/api/conta/alertas',
                json={'tipo': 'dispositivo', 'alvo': 'art-1', 'rotulo': 'Art. 1º'},
                headers={'X-CSRF-Token': csrf_free},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get('/api/conta/dossie/art-1?formato=md').status_code,
            403,
        )
        self.assertEqual(
            self.client.get('/api/dispositivos/item-4/timeline?relator=Relator+12').status_code,
            403,
        )

        # 3. Usuário Pro tem acesso completo
        csrf_pro = self._logar('tok-pro')
        self._promover_para_pro('uid-pro')

        # Nota privada
        r_nota = self.client.put(
            '/api/conta/notas/art-1',
            json={'conteudo_md': '## Resumo pessoal\nPonto de prova sobre **Art. 1º**.'},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_nota.status_code, 200)
        self.assertIn('Resumo pessoal', r_nota.get_json()['nota']['conteudo_md'])

        # Alerta personalizado
        r_alerta = self.client.post(
            '/api/conta/alertas',
            json={'tipo': 'dispositivo', 'alvo': 'art-1', 'rotulo': 'Novidades no Art. 1º'},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_alerta.status_code, 201)
        alerta_id = r_alerta.get_json()['alerta']['alerta_id']

        r_toggle = self.client.patch(
            f'/api/conta/alertas/{alerta_id}',
            json={'ativo': False},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_toggle.status_code, 200)
        self.assertFalse(r_toggle.get_json()['alerta']['ativo'])

        # Filtros avançados Pro na timeline (Relator, intervalo de anos, pos_ec)
        r_rel = self.client.get('/api/dispositivos/item-4/timeline?relator=Relator+12')
        self.assertEqual(r_rel.status_code, 200)
        self.assertEqual(r_rel.headers.get('Cache-Control'), 'private, no-store')
        dados_rel = r_rel.get_json()
        self.assertEqual(dados_rel['total_filtrado'], 1)
        self.assertEqual(dados_rel['julgados'][0]['titulo'], 'ADI 1012')

        r_ec = self.client.get('/api/dispositivos/item-4/timeline?pos_ec=1&limit=50')
        self.assertEqual(r_ec.status_code, 200)
        anos_ec = [j['ano'] for j in r_ec.get_json()['julgados']]
        self.assertTrue(all(a is not None and a >= 2015 for a in anos_ec))
        self.assertEqual(len(anos_ec), 3)  # 2015, 2016, 2017

        # Exportação de dossiê Markdown e HTML (inclui nota pessoal do usuário)
        r_md = self.client.get('/api/conta/dossie/art-1?formato=md&ano_min=2016')
        self.assertEqual(r_md.status_code, 200)
        self.assertIn('text/markdown', r_md.headers.get('Content-Type', ''))
        md_txt = r_md.get_data(as_text=True)
        self.assertIn('Art. 1º', md_txt)
        self.assertIn('Resumo pessoal', md_txt)
        self.assertIn('ADI 1011', md_txt)
        self.assertIn('ADI 1012', md_txt)
        self.assertNotIn('ADI 1001', md_txt)

        r_html = self.client.get('/api/conta/dossie/art-1?formato=html&ano_min=2016')
        self.assertEqual(r_html.status_code, 200)
        self.assertIn('text/html', r_html.headers.get('Content-Type', ''))
        self.assertIn('ADI 1012', r_html.get_data(as_text=True))

    def test_disparo_alertas_pos_revisao_respeita_plano_e_criterios(self):
        futuro = (
            (dt.datetime.now(dt.UTC) + dt.timedelta(days=30))
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
        self.repo.salvar_usuario(
            Usuario(
                uid='u-pro',
                email='alerta.pro@exemplo.com',
                nome='Pro Alertas',
                plano='pro_anual',
                status_assinatura='ativo',
                pro_ate=futuro,
            )
        )
        self.repo.salvar_usuario(
            Usuario(
                uid='u-free',
                email='alerta.free@exemplo.com',
                nome='Free Sem Alerta',
                plano='gratuito',
                status_assinatura='inativo',
            )
        )
        self.repo.salvar_alerta(
            'u-pro',
            Alerta(
                alerta_id='al-1', tipo='dispositivo', alvo='art-1-inc-iii', rotulo='Art. 1º, III'
            ),
            limite=50,
        )
        self.repo.salvar_alerta(
            'u-pro',
            Alerta(alerta_id='al-2', tipo='termo', alvo='algemas', rotulo='Termo algemas'),
            limite=50,
        )
        self.repo.salvar_alerta(
            'u-pro',
            Alerta(
                alerta_id='al-inativo', tipo='secao', alvo='titulo-1', rotulo='Pausado', ativo=False
            ),
            limite=50,
        )
        self.repo.salvar_alerta(
            'u-free',
            Alerta(alerta_id='al-free', tipo='dispositivo', alvo='art-1-inc-iii', rotulo='Free'),
            limite=50,
        )

        enviados = avaliar_alertas_pos_revisao(
            repo=self.repo,
            notificador=self.notificador,
            base_url='https://constituicaoeosupremo.com.br',
            dispositivo_slug='art-1-inc-iii',
            dispositivo_rotulo='Art. 1º, III',
            secao_id='titulo-1',
            julgado_id='sv-11',
            julgado_titulo='Súmula Vinculante 11',
            sintese='Uso excepcional de algemas justificado por escrito.',
        )
        self.assertEqual(enviados, 1)  # 1 e-mail consolidado para u-pro (al-1 + al-2)
        self.assertEqual(len(self.notificador.enviados), 1)
        email_enviado = self.notificador.enviados[0]
        self.assertEqual(email_enviado['destinatario'], 'alerta.pro@exemplo.com')
        self.assertIn('/cf/art-1-inc-iii?julgado=sv-11', email_enviado['corpo'])

        alertas_apos = {a.alerta_id: a for a in self.repo.listar_alertas('u-pro')}
        self.assertIsNotNone(alertas_apos['al-1'].ultimo_envio_em)
        self.assertIsNotNone(alertas_apos['al-2'].ultimo_envio_em)
        self.assertIsNone(alertas_apos['al-inativo'].ultimo_envio_em)

    def test_lgpd_exportacao_perfil_e_exclusao_completa_stripe_firestore_auth(self):
        csrf = self._logar('tok-pro')
        self._promover_para_pro('uid-pro', sub_id='sub_cancelar_lgpd')

        # Popula favoritos, nota e alerta
        self.client.post(
            '/api/conta/favoritos',
            json={'dispositivo_slug': 'art-1', 'etiquetas': ['principal']},
            headers={'X-CSRF-Token': csrf},
        )
        self.client.put(
            '/api/conta/notas/art-1',
            json={'conteudo_md': 'Nota LGPD'},
            headers={'X-CSRF-Token': csrf},
        )
        self.client.post(
            '/api/conta/alertas',
            json={'tipo': 'termo', 'alvo': 'dignidade', 'rotulo': 'Dignidade'},
            headers={'X-CSRF-Token': csrf},
        )

        # Atualiza preferências de perfil
        r_perf = self.client.patch(
            '/api/conta/perfil',
            json={'nome': 'Assinante Atualizado', 'lgpd_radar_optin': True},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_perf.status_code, 200)
        self.assertEqual(r_perf.get_json()['usuario']['nome'], 'Assinante Atualizado')
        self.assertTrue(r_perf.get_json()['usuario']['lgpd_radar_optin'])

        # Exportação LGPD (art. 18, V)
        r_exp = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_exp.status_code, 200)
        self.assertEqual(r_exp.headers.get('Cache-Control'), 'private, no-store')
        self.assertIn('attachment;', r_exp.headers.get('Content-Disposition', ''))
        exp = r_exp.get_json()
        self.assertEqual(exp['usuario']['uid'], 'uid-pro')
        self.assertEqual(len(exp['favoritos']), 1)
        self.assertEqual(len(exp['notas']), 1)
        self.assertEqual(len(exp['alertas']), 1)
        self.assertIn('uso_ia_atual', exp)

        # Exclusão sem confirmação correta -> 400
        r_exc_err = self.client.post(
            '/api/conta/excluir',
            json={'confirmacao': 'errado'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_exc_err.status_code, 400)

        # Exclusão completa com confirmação explícita
        r_exc = self.client.post(
            '/api/conta/excluir',
            json={'confirmacao': 'EXCLUIR MINHA CONTA'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_exc.status_code, 200)
        self.assertTrue(r_exc.get_json()['ok'])
        self.assertIn('sub_cancelar_lgpd', self.stripe_fake.assinaturas_canceladas)
        self.assertIsNone(self.repo.obter_usuario('uid-pro'))
        self.assertEqual(self.repo.listar_favoritos('uid-pro'), [])
        self.assertEqual(self.repo.listar_notas('uid-pro'), [])
        self.assertEqual(self.repo.listar_alertas('uid-pro'), [])
        self.assertIn('uid-pro', self.auth_fake.usuarios_excluidos)

        # Sessão invalidada após exclusão
        me = self.client.get('/api/conta/me').get_json()
        self.assertFalse(me['autenticado'])


if __name__ == '__main__':
    unittest.main()
