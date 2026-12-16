"""Testes TDD da Etapa S6.1 — Bloco de Estudo Ativo (Estudado, Cadernos e LGPD)."""

from __future__ import annotations

import datetime as dt
import sqlite3
import tempfile
import unittest
from pathlib import Path

from constituicao import SCHEMA_VERSION
from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import (
    CORES_MARCACAO_VALIDAS,
    LIMITE_CADERNOS_GRATUITO,
    LIMITE_MARCACOES_GRATUITO,
    LIMITE_PALAVRAS_MARCACAO,
    Caderno,
    Estudado,
    ItemCaderno,
    Marcacao,
    Usuario,
    calcular_direitos_plano,
)
from constituicao.contas.repositorio import (
    LimitePlanoExcedidoError,
    RecursoNaoEncontradoError,
    RepositorioMemoria,
)
from constituicao.db import (
    SchemaIncompativelError,
    conectar,
    extrair_remissoes_internas,
    migrar_banco,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_conta_s3 import _payload_s3


class ModelosERepositorioS6Test(unittest.TestCase):
    def test_direitos_plano_gratuito_vs_pro(self):
        free = Usuario(uid='u1', email='a@b.com')
        df = calcular_direitos_plano(free)
        self.assertEqual(df.limite_marcacoes, LIMITE_MARCACOES_GRATUITO)
        self.assertEqual(df.cores_marcacao_permitidas, ('palha',))
        self.assertEqual(df.limite_cadernos, LIMITE_CADERNOS_GRATUITO)

        futuro = (
            (dt.datetime.now(dt.UTC) + dt.timedelta(days=30))
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
        pro = Usuario(
            uid='u2',
            email='pro@b.com',
            plano='pro_mensal',
            status_assinatura='ativo',
            pro_ate=futuro,
        )
        dp = calcular_direitos_plano(pro)
        self.assertIsNone(dp.limite_marcacoes)
        self.assertEqual(dp.cores_marcacao_permitidas, CORES_MARCACAO_VALIDAS)
        self.assertGreater(dp.limite_cadernos, LIMITE_CADERNOS_GRATUITO)

    def test_validacoes_marcacao(self):
        with self.assertRaises(ValueError):
            Marcacao(
                id='m1',
                dispositivo_slug='art-1',
                secao_id='titulo-1',
                rotulo_completo='Art. 1º',
                posicao_inicio=10,
                posicao_fim=5,
                texto_selecionado='texto',
            )
        with self.assertRaises(ValueError):
            Marcacao(
                id='m2',
                dispositivo_slug='art-1',
                secao_id='titulo-1',
                rotulo_completo='Art. 1º',
                posicao_inicio=0,
                posicao_fim=10,
                texto_selecionado=' '.join(['palavra'] * (LIMITE_PALAVRAS_MARCACAO + 1)),
            )
        with self.assertRaises(ValueError):
            Marcacao(
                id='m3',
                dispositivo_slug='art-1',
                secao_id='titulo-1',
                rotulo_completo='Art. 1º',
                posicao_inicio=0,
                posicao_fim=10,
                texto_selecionado='soberania',
                cor='neon-invalida',
            )

    def test_repositorio_marcacoes_sobreposicao_e_limite(self):
        repo = RepositorioMemoria()
        m1 = Marcacao(
            id='m1',
            dispositivo_slug='art-1',
            secao_id='titulo-1',
            rotulo_completo='Art. 1º',
            posicao_inicio=0,
            posicao_fim=10,
            texto_selecionado='soberania',
        )
        repo.salvar_marcacao('u1', m1, limite=1)

        m2 = Marcacao(
            id='m2',
            dispositivo_slug='art-1',
            secao_id='titulo-1',
            rotulo_completo='Art. 1º',
            posicao_inicio=12,
            posicao_fim=22,
            texto_selecionado='cidadania',
        )
        with self.assertRaises(LimitePlanoExcedidoError):
            repo.salvar_marcacao('u1', m2, limite=1)

        # Substituindo m1 mantém contagem em 1 e respeita o limite
        salva = repo.salvar_marcacao('u1', m2, limite=1, substituir_ids=['m1'])
        self.assertEqual(salva.id, 'm2')
        lista = repo.listar_marcacoes('u1', secao_id='titulo-1')
        self.assertEqual([m.id for m in lista], ['m2'])

        atual = repo.atualizar_cor_marcacao('u1', 'm2', 'salvia')
        self.assertEqual(atual.cor, 'salvia')
        with self.assertRaises(RecursoNaoEncontradoError):
            repo.atualizar_cor_marcacao('u1', 'inexistente', 'salvia')

    def test_repositorio_estudados_cadernos_e_exclusao_completa(self):
        repo = RepositorioMemoria()
        est = Estudado(dispositivo_slug='art-1', secao_id='titulo-1', rotulo_completo='Art. 1º')
        self.assertTrue(repo.alternar_estudado('u1', est))
        self.assertEqual(len(repo.listar_estudados('u1', secao_id='titulo-1')), 1)
        self.assertFalse(repo.alternar_estudado('u1', est))
        self.assertEqual(len(repo.listar_estudados('u1')), 0)

        repo.alternar_estudado('u1', est)
        cad = repo.criar_caderno('u1', Caderno(id='c1', titulo='Constitucional'), limite_cadernos=1)
        self.assertEqual(cad.titulo, 'Constitucional')
        with self.assertRaises(LimitePlanoExcedidoError):
            repo.criar_caderno('u1', Caderno(id='c2', titulo='Outro'), limite_cadernos=1)

        item = ItemCaderno(dispositivo_slug='art-1', secao_id='titulo-1', rotulo_completo='Art. 1º')
        cad = repo.adicionar_item_caderno('u1', 'c1', item, limite_itens=1)
        self.assertEqual(len(cad.itens), 1)
        # Idempotente ao repetir o mesmo slug
        cad = repo.adicionar_item_caderno('u1', 'c1', item, limite_itens=1)
        self.assertEqual(len(cad.itens), 1)

        repo.excluir_usuario_completo('u1')
        self.assertEqual(repo.listar_estudados('u1'), [])
        self.assertEqual(repo.listar_cadernos('u1'), [])
        self.assertEqual(repo.listar_marcacoes('u1'), [])


class RotasBlocoEstudoS6Test(unittest.TestCase):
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
        futuro = (
            (dt.datetime.now(dt.UTC) + dt.timedelta(days=30))
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
        self.repo.salvar_usuario(
            Usuario(
                uid='uid-pro',
                email='pro@exemplo.com',
                nome='Assinante Pro',
                plano='pro_mensal',
                status_assinatura='ativo',
                pro_ate=futuro,
            )
        )
        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
                'STRIPE_PROVEDOR': ProvedorStripeMemoria(webhook_secret='whsec_test'),
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def _entrar(self, token: str) -> str:
        resp = self.client.post(
            '/api/auth/sessao',
            json={'idToken': token, 'aceitouTermos': True},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(resp.status_code, 200)
        return resp.get_json()['csrf_token']

    def test_leitor_estado_exige_autenticacao(self):
        resp = self.client.get('/api/conta/leitor-estado')
        self.assertEqual(resp.status_code, 401)

    def test_fluxo_estudado_cadernos_leitor_estado_e_lgpd(self):
        csrf = self._entrar('tok-free')

        # Estudado: exige CSRF
        self.assertEqual(self.client.post('/api/conta/estudados/art-1').status_code, 403)
        # Dispositivo inexistente -> 404
        self.assertEqual(
            self.client.post(
                '/api/conta/estudados/slug-que-nao-existe',
                headers={'X-CSRF-Token': csrf},
            ).status_code,
            404,
        )
        # Toggle on e off
        r1 = self.client.post(
            '/api/conta/estudados/art-1',
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.get_json()['estudado'])

        # Cadernos: gratuito cria 1, 2º bloqueado com 403 requer_pro
        rc1 = self.client.post(
            '/api/conta/cadernos',
            json={'titulo': 'Princípios Fundamentais'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(rc1.status_code, 201)
        cad_id = rc1.get_json()['caderno']['id']

        rc2 = self.client.post(
            '/api/conta/cadernos',
            json={'titulo': 'Segundo Caderno'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(rc2.status_code, 403)
        self.assertTrue(rc2.get_json()['requer_pro'])

        # Renomear e adicionar item
        r_ren = self.client.patch(
            f'/api/conta/cadernos/{cad_id}',
            json={'titulo': 'Princípios da CF/88'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_ren.status_code, 200)
        self.assertEqual(r_ren.get_json()['caderno']['titulo'], 'Princípios da CF/88')

        r_add = self.client.post(
            f'/api/conta/cadernos/{cad_id}/itens',
            json={'dispositivo_slug': 'art-1'},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_add.status_code, 200)
        self.assertEqual(len(r_add.get_json()['caderno']['itens']), 1)

        # Leitor estado retorna estudados e cadernos_resumo
        r_est = self.client.get('/api/conta/leitor-estado?secao_id=titulo-1')
        self.assertEqual(r_est.status_code, 200)
        dados = r_est.get_json()
        self.assertIn('art-1', dados['estudados'])
        self.assertEqual(len(dados['cadernos_resumo']), 1)
        self.assertIn('art-1', dados['cadernos_resumo'][0]['slugs'])

        # Páginas HTML /conta/cadernos e /conta/estudados
        self.assertEqual(self.client.get('/conta/cadernos').status_code, 200)
        self.assertEqual(self.client.get('/conta/estudados').status_code, 200)

        # Exportação LGPD inclui novas coleções
        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        pacote = r_lgpd.get_json()
        self.assertEqual(len(pacote['estudados']), 1)
        self.assertEqual(len(pacote['cadernos']), 1)
        self.assertIn('marcacoes', pacote)

        # Remover item e excluir caderno
        r_rem_item = self.client.delete(
            f'/api/conta/cadernos/{cad_id}/itens/art-1',
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_rem_item.status_code, 200)
        self.assertEqual(r_rem_item.get_json()['caderno']['itens'], [])

        r_del = self.client.delete(
            f'/api/conta/cadernos/{cad_id}',
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_del.status_code, 200)

    def test_fluxo_marcacoes_grifos_cores_limites_e_pagina_conta(self):
        # Anônimo bloqueado
        self.assertEqual(self.client.get('/api/conta/marcacoes').status_code, 401)

        csrf_free = self._entrar('tok-free')
        # CSRF obrigatório
        self.assertEqual(
            self.client.post(
                '/api/conta/marcacoes', json={'dispositivo_slug': 'art-1'}
            ).status_code,
            403,
        )
        # Cor Pro bloqueada no plano gratuito
        r_cor_pro = self.client.post(
            '/api/conta/marcacoes',
            json={
                'dispositivo_slug': 'art-1',
                'posicao_inicio': 0,
                'posicao_fim': 9,
                'texto_selecionado': 'República',
                'cor': 'salvia',
            },
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_cor_pro.status_code, 403)
        self.assertTrue(r_cor_pro.get_json()['requer_pro'])

        # Cor padrão 'palha' aceita no gratuito
        r_ok = self.client.post(
            '/api/conta/marcacoes',
            json={
                'dispositivo_slug': 'art-1',
                'posicao_inicio': 0,
                'posicao_fim': 9,
                'texto_selecionado': 'República',
                'cor': 'palha',
            },
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_ok.status_code, 201)
        grf_id = r_ok.get_json()['marcacao']['id']

        # Substituição de sobreposto funciona via substituir_ids
        r_sub = self.client.post(
            '/api/conta/marcacoes',
            json={
                'dispositivo_slug': 'art-1',
                'posicao_inicio': 0,
                'posicao_fim': 19,
                'texto_selecionado': 'República Federativa',
                'cor': 'palha',
                'substituir_ids': [grf_id],
            },
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_sub.status_code, 201)
        novo_id = r_sub.get_json()['marcacao']['id']

        r_list = self.client.get('/api/conta/marcacoes?secao_id=titulo-1')
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual([m['id'] for m in r_list.get_json()['marcacoes']], [novo_id])

        # Página HTML /conta/grifos exibe o grifo
        r_html = self.client.get('/conta/grifos')
        self.assertEqual(r_html.status_code, 200)
        self.assertIn('República Federativa', r_html.get_data(as_text=True))

        # Remover grifo
        r_del = self.client.delete(
            f'/api/conta/marcacoes/{novo_id}',
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_del.status_code, 200)

        # Usuário Pro pode criar e trocar para todas as 5 cores
        csrf_pro = self._entrar('tok-pro')
        r_pro = self.client.post(
            '/api/conta/marcacoes',
            json={
                'dispositivo_slug': 'art-1',
                'posicao_inicio': 0,
                'posicao_fim': 9,
                'texto_selecionado': 'República',
                'cor': 'salvia',
            },
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_pro.status_code, 201)
        pro_id = r_pro.get_json()['marcacao']['id']

        r_patch = self.client.patch(
            f'/api/conta/marcacoes/{pro_id}',
            json={'cor': 'lavanda'},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_patch.status_code, 200)
        self.assertEqual(r_patch.get_json()['marcacao']['cor'], 'lavanda')

    def test_remissoes_internas_parser_migracao_v2_v3_e_endpoint(self):
        disps = [
            {
                'id': 'a1',
                'secao_id': 'titulo-1',
                'tipo_no': 'artigo',
                'rotulo': 'Art. 1º',
                'texto': 'Art. 1º — Princípios fundamentais.',
            },
            {
                'id': 'a10',
                'secao_id': 'titulo-2',
                'tipo_no': 'artigo',
                'rotulo': 'Art. 10',
                'texto': (
                    'Art. 10 — Observado o art. 1º e o art. 11, sem prejuízo '
                    'do art. 12 da Lei nº 13.874.'
                ),
            },
            {
                'id': 'a11',
                'secao_id': 'titulo-2',
                'tipo_no': 'artigo',
                'rotulo': 'Art. 11',
                'texto': 'Art. 11 — Regra complementar.',
            },
            {
                'id': 'a12',
                'secao_id': 'titulo-2',
                'tipo_no': 'artigo',
                'rotulo': 'Art. 12',
                'texto': 'Art. 12 — Nacionalidade.',
            },
        ]
        rems = extrair_remissoes_internas(disps)
        pares = {(o, d) for o, d, _ in rems}
        self.assertIn(('a10', 'a1'), pares)
        self.assertIn(('a10', 'a11'), pares)
        # Art. 12 da Lei nº 13.874 é lei externa — não deve gerar falso positivo
        self.assertNotIn(('a10', 'a12'), pares)

        # Simula banco v2 descartável e valida migração explícita v2 -> v3
        with tempfile.TemporaryDirectory() as tmp:
            banco_v2 = Path(tmp) / 'v2.sqlite3'
            payload = _payload_s3()
            payload['itens'][2]['texto'] = 'Art. 1º — A República observa o disposto no art. 10.'
            ingerir_dados(payload, banco_v2, ano_maximo=2026)

            raw = sqlite3.connect(banco_v2)
            try:
                raw.execute('DROP TABLE remissoes_internas')
                raw.execute('PRAGMA user_version = 2')
                raw.commit()
            finally:
                raw.close()

            with (
                self.assertRaises(SchemaIncompativelError),
                conectar(banco_v2, somente_leitura=True),
            ):
                pass

            de_v, para_v = migrar_banco(banco_v2)
            self.assertEqual((de_v, para_v), (2, SCHEMA_VERSION))

        # Endpoint /api/dispositivos/<slug>/remissoes autenticado
        self._entrar('tok-free')
        r_rem = self.client.get('/api/dispositivos/art-1/remissoes')
        self.assertEqual(r_rem.status_code, 200)
        dados = r_rem.get_json()
        self.assertIn('citados', dados)
        self.assertIn('citado_por', dados)
        self.assertIn('conexoes_stf', dados)
        self.assertEqual(
            self.client.get('/api/dispositivos/slug-inexistente/remissoes').status_code,
            404,
        )

    def test_previa_dispositivo_e_marcos_ec_no_titulo_s7_1(self):
        self._entrar('tok-free')
        r_prev = self.client.get('/api/dispositivos/art-1/previa')
        self.assertEqual(r_prev.status_code, 200)
        dados = r_prev.get_json()
        self.assertEqual(dados['slug'], 'art-1')
        self.assertIn('República Federativa do Brasil', dados['texto'])
        self.assertEqual(len(dados['marcos_emenda']), 1)
        self.assertEqual(dados['marcos_emenda'][0]['rotulo'], 'EC 90/2015')

        self.assertEqual(
            self.client.get('/api/dispositivos/slug-inexistente/previa').status_code,
            404,
        )

        # Página do título exibe badge de EC e botão de filtro EC
        r_tit = self.client.get('/titulo/titulo-1')
        self.assertEqual(r_tit.status_code, 200)
        html = r_tit.get_data(as_text=True)
        self.assertIn('btn-filtro-ec', html)
        self.assertIn('EC 90/2015', html)

    def test_progresso_por_titulo_e_global_s7_3(self):
        from constituicao.consultas import listar_secoes, obter_titulo

        secoes = listar_secoes(caminho_banco=self.banco)
        self.assertTrue(all('total_artigos' in s for s in secoes))
        titulo1 = obter_titulo('titulo-1', caminho_banco=self.banco)
        self.assertIsNotNone(titulo1)
        self.assertGreaterEqual(titulo1['secao']['total_artigos'], 1)

        csrf = self._entrar('tok-free')

        # Marca art-1 como estudado
        r_est = self.client.post(
            '/api/conta/estudados/art-1',
            json={},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_est.status_code, 200)
        self.assertTrue(r_est.get_json()['estudado'])

        # /api/conta/leitor-estado devolve progresso da seção e global
        r_estado = self.client.get('/api/conta/leitor-estado?secao_id=titulo-1')
        self.assertEqual(r_estado.status_code, 200)
        estado = r_estado.get_json()
        self.assertIn('progresso_secao', estado)
        self.assertIn('progresso_global', estado)
        self.assertEqual(estado['progresso_secao']['artigos_estudados'], 1)
        self.assertEqual(estado['progresso_secao']['percentual'], 100)
        self.assertGreaterEqual(estado['progresso_global']['artigos_estudados'], 1)

        # Leitor renderiza barra #leitor-progresso e data-toc-slug
        r_leitor = self.client.get('/titulo/titulo-1')
        self.assertEqual(r_leitor.status_code, 200)
        html_leitor = r_leitor.get_data(as_text=True)
        self.assertIn('id="leitor-progresso"', html_leitor)
        self.assertIn('data-toc-slug="art-1"', html_leitor)

        # /conta/estudados renderiza progresso global e grade por Título
        r_conta = self.client.get('/conta/estudados')
        self.assertEqual(r_conta.status_code, 200)
        html_conta = r_conta.get_data(as_text=True)
        self.assertIn('Progresso na Constituição', html_conta)
        self.assertIn('conta-progresso-grid', html_conta)
        self.assertIn('100%', html_conta)

    def test_meta_diaria_sessoes_cronometro_ritmo_e_lgpd_s7_4(self):
        from constituicao.contas.modelos import RegistroEstudoDiario, calcular_ritmo_estudo

        # Teste unitário da sequência consecutiva
        regs = [
            RegistroEstudoDiario(
                data='2026-12-16', segundos_estudados=1800, pomodoros_concluidos=1
            ),
            RegistroEstudoDiario(
                data='2026-12-15', segundos_estudados=600, dispositivos_estudados=3
            ),
            RegistroEstudoDiario(data='2026-12-14', segundos_estudados=1800),
            RegistroEstudoDiario(data='2026-12-12', segundos_estudados=1800),
        ]
        ritmo_calc = calcular_ritmo_estudo(
            regs, meta_diaria_minutos=30, meta_diaria_dispositivos=3, hoje_iso='2026-12-16'
        )
        self.assertEqual(ritmo_calc['sequencia_atual'], 3)
        self.assertTrue(ritmo_calc['hoje']['meta_atingida'])
        self.assertEqual(ritmo_calc['total_minutos_7d'], 100)

        # Anônimo recebe 401
        self.assertEqual(self.client.get('/api/conta/ritmo-estudo').status_code, 401)

        csrf = self._entrar('tok-free')

        # Atualiza meta diária
        r_meta_bad = self.client.put(
            '/api/conta/meta-estudo',
            json={'meta_diaria_minutos': 2, 'meta_diaria_dispositivos': 3},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_meta_bad.status_code, 400)

        r_meta = self.client.put(
            '/api/conta/meta-estudo',
            json={'meta_diaria_minutos': 25, 'meta_diaria_dispositivos': 2},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_meta.status_code, 200)
        self.assertEqual(r_meta.get_json()['ritmo']['meta']['meta_diaria_minutos'], 25)

        # Registra sessão de 25 min (1500s) + 1 pomodoro
        self.assertEqual(
            self.client.post(
                '/api/conta/sessoes-estudo',
                json={'segundos': 5},
                headers={'X-CSRF-Token': csrf},
            ).status_code,
            400,
        )
        r_ses = self.client.post(
            '/api/conta/sessoes-estudo',
            json={'segundos': 1500, 'pomodoros': 1},
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r_ses.status_code, 201)
        dados_ses = r_ses.get_json()
        self.assertEqual(dados_ses['ritmo']['hoje']['minutos_estudados'], 25)
        self.assertEqual(dados_ses['ritmo']['hoje']['pomodoros_concluidos'], 1)
        self.assertTrue(dados_ses['ritmo']['hoje']['meta_atingida'])
        self.assertGreaterEqual(dados_ses['ritmo']['sequencia_atual'], 1)

        # Marcar estudado incrementa dispositivos_estudados do dia
        r_est = self.client.post(
            '/api/conta/estudados/art-1', json={}, headers={'X-CSRF-Token': csrf}
        )
        self.assertEqual(r_est.status_code, 200)
        r_ritmo = self.client.get('/api/conta/ritmo-estudo')
        self.assertEqual(r_ritmo.status_code, 200)
        self.assertGreaterEqual(r_ritmo.get_json()['hoje']['dispositivos_estudados'], 1)

        # Exportação LGPD inclui estudo_diario
        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        pacote = r_lgpd.get_json()
        self.assertIn('estudo_diario', pacote)
        self.assertEqual(len(pacote['estudo_diario']), 1)

        # Páginas /conta e /titulo/titulo-1 renderizam UI da S7.4
        html_conta = self.client.get('/conta').get_data(as_text=True)
        self.assertIn('Ritmo e meta diária', html_conta)
        self.assertIn('form-meta-estudo', html_conta)
        html_leitor = self.client.get('/titulo/titulo-1').get_data(as_text=True)
        self.assertIn('cronometro.js', html_leitor)


if __name__ == '__main__':
    unittest.main()
