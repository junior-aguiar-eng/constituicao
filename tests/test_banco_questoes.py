"""Testes do Banco de Questões e painel de desempenho sobre `questoes_ia`."""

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
from test_simulado_s25 import guardar_bateria


class BancoQuestoesTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / 'c.sqlite3'
        ingerir_dados(_payload_denso(), caminho_banco=self.banco)
        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        self.repo.salvar_usuario(Usuario(uid='u1', email='u1@teste.local', nome='Estudante'))
        self.auth.registrar_token('u1', IdentidadeFirebase(uid='u1', email='u1@teste.local'))

        # Popula duas bancas no cache compartilhado `questoes_ia`
        self.chave_ceb = guardar_bateria(self.repo, self.banco, 'art-1', banca='cebraspe', n=1)
        self.chave_fgv = guardar_bateria(self.repo, self.banco, 'art-1', banca='fgv', n=10)

        self.app = criar_app(
            {
                'DB_PATH': self.banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
                'SECRET_KEY': 'segredo-teste-bq',
            }
        )
        self.client = self.app.test_client()

    def _entrar(self) -> str:
        resp = self.client.post(
            '/api/auth/sessao',
            json={'idToken': 'u1'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(resp.status_code, 200)
        me = self.client.get('/api/conta/me').get_json()
        return str(me['csrf_token'])

    def test_responder_registra_acerto_e_erro_e_evolucao_em_tentativas(self) -> None:
        csrf = self._entrar()

        # 1. Responde certo a primeira questão Cebraspe (h1)
        r1 = self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 'tent-1',
                'chave_cache': self.chave_ceb,
                'dispositivo_slug': 'art-1',
                'banca': 'cebraspe',
                'questao_hash': 'h1',
                'enunciado': 'À luz da Constituição, julgue a proposição de teste número 1.',
                'resposta_usuario': 'C',
                'gabarito': 'C',
                'comentario': 'Comentário.',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r1.status_code, 200)
        dados1 = r1.get_json()
        self.assertTrue(dados1['acertou'])
        self.assertIsNone(dados1['erro_registrado'])
        self.assertEqual(len(self.repo.listar_erros_treino('u1')), 0)

        tentativas = self.repo.listar_tentativas_questoes('u1')
        self.assertEqual(len(tentativas), 1)
        self.assertEqual(tentativas[0].questao_hash, 'h1')
        self.assertEqual(tentativas[0].ultimo_resultado, 'acerto')
        self.assertEqual(tentativas[0].total_acertos, 1)
        self.assertEqual(tentativas[0].total_erros, 0)

        # Idempotência: repetir o mesmo tentativa_id não duplica contagem
        r1_dup = self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 'tent-1',
                'chave_cache': self.chave_ceb,
                'dispositivo_slug': 'art-1',
                'banca': 'cebraspe',
                'questao_hash': 'h1',
                'enunciado': 'À luz da Constituição, julgue a proposição de teste número 1.',
                'resposta_usuario': 'C',
                'gabarito': 'C',
                'comentario': 'Comentário.',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r1_dup.status_code, 200)
        self.assertEqual(self.repo.listar_tentativas_questoes('u1')[0].total_tentativas, 1)

        # 2. Erra uma questão FGV (h10) e depois acerta na segunda tentativa
        r2 = self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 'tent-2',
                'chave_cache': self.chave_fgv,
                'dispositivo_slug': 'art-1',
                'banca': 'fgv',
                'questao_hash': 'h10',
                'enunciado': 'À luz da Constituição, julgue a proposição de teste número 10.',
                'resposta_usuario': 'A',
                'gabarito': 'C',
                'comentario': 'Comentário.',
                'erro_causal': 'excecao_esquecida',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(len(self.repo.listar_erros_treino('u1')), 1)

        r3 = self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 'tent-3',
                'chave_cache': self.chave_fgv,
                'dispositivo_slug': 'art-1',
                'banca': 'fgv',
                'questao_hash': 'h10',
                'enunciado': 'À luz da Constituição, julgue a proposição de teste número 10.',
                'resposta_usuario': 'C',
                'gabarito': 'C',
                'comentario': 'Comentário.',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(r3.status_code, 200)

        por_hash = {t.questao_hash: t for t in self.repo.listar_tentativas_questoes('u1')}
        self.assertEqual(por_hash['h10'].ultimo_resultado, 'acerto')
        self.assertEqual(por_hash['h10'].total_tentativas, 2)
        self.assertEqual(por_hash['h10'].total_acertos, 1)
        self.assertEqual(por_hash['h10'].total_erros, 1)

        # LGPD export inclui tentativas_questoes
        export = self.client.get('/api/conta/exportar-lgpd').get_json()
        self.assertEqual(len(export['tentativas_questoes']), 2)

        # Exclusão LGPD limpa tentativas_questoes
        self.repo.excluir_usuario_completo('u1')
        self.assertEqual(self.repo.listar_tentativas_questoes('u1'), [])

    def test_banco_vazio_e_resposta_em_branco_cebraspe(self) -> None:
        # Banco vazio renderiza estado vazio orientativo sem erro
        repo_vazio = RepositorioMemoria()
        auth_vazio = ProvedorAuthMemoria()
        repo_vazio.salvar_usuario(Usuario(uid='u2', email='u2@teste.local', nome='Nova'))
        auth_vazio.registrar_token('u2', IdentidadeFirebase(uid='u2', email='u2@teste.local'))
        app_vazio = criar_app(
            {
                'DB_PATH': self.banco,
                'CONTAS_REPO': repo_vazio,
                'AUTH_FIREBASE_PROVEDOR': auth_vazio,
                'SECRET_KEY': 'segredo-vazio',
            }
        )
        cli = app_vazio.test_client()
        cli.post('/api/auth/sessao', json={'idToken': 'u2'}, headers={'X-Requested-With': 'fetch'})
        html_vazio = cli.get('/conta/questoes').get_data(as_text=True)
        self.assertIn('O banco de questões ainda está começando', html_vazio)

        # Resposta em branco no Cebraspe conta como branco sem distorcer taxa de acerto
        csrf = self._entrar()
        resp = self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 't-branco',
                'chave_cache': self.chave_ceb,
                'dispositivo_slug': 'art-1',
                'banca': 'cebraspe',
                'questao_hash': 'h2',
                'enunciado': 'Enunciado 2',
                'resposta_usuario': 'BRANCO',
                'gabarito': 'C',
                'comentario': 'Comentário',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.assertEqual(resp.status_code, 200)
        dados = self.client.get('/api/conta/questoes').get_json()
        self.assertEqual(dados['resumo']['brancos'], 1)
        self.assertIsNone(dados['resumo']['taxa_acerto'])

    def test_pagina_e_api_banco_questoes_retornam_dashboard_e_filtros(self) -> None:
        # Sem login: redireciona HTML e retorna 401 na API
        self.assertEqual(self.client.get('/conta/questoes').status_code, 302)
        self.assertEqual(self.client.get('/api/conta/questoes').status_code, 401)

        csrf = self._entrar()
        # Registra 1 acerto Cebraspe (h1) e 1 erro FGV (h10)
        self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 't-ok',
                'chave_cache': self.chave_ceb,
                'dispositivo_slug': 'art-1',
                'banca': 'cebraspe',
                'questao_hash': 'h1',
                'enunciado': 'Enunciado 1',
                'resposta_usuario': 'C',
                'gabarito': 'C',
                'comentario': 'Ok',
            },
            headers={'X-CSRF-Token': csrf},
        )
        self.client.post(
            '/api/conta/treino/responder',
            json={
                'tentativa_id': 't-err',
                'chave_cache': self.chave_fgv,
                'dispositivo_slug': 'art-1',
                'banca': 'fgv',
                'questao_hash': 'h10',
                'enunciado': 'Enunciado 10',
                'resposta_usuario': 'A',
                'gabarito': 'C',
                'comentario': 'Err',
                'erro_causal': 'troca_competencia',
            },
            headers={'X-CSRF-Token': csrf},
        )

        # Página HTML do dashboard renderiza sem erro com seções do painel
        resp_html = self.client.get('/conta/questoes')
        self.assertEqual(resp_html.status_code, 200)
        html = resp_html.get_data(as_text=True)
        self.assertIn('Banco de Questões', html)
        self.assertIn('id="bq-painel"', html)
        self.assertIn('banco_questoes.js', html)

        # API JSON traz todas as 6 questões (3 Cebraspe + 3 FGV) + métricas
        resp_api = self.client.get('/api/conta/questoes')
        self.assertEqual(resp_api.status_code, 200)
        self.assertIn('no-store', resp_api.headers.get('Cache-Control', ''))
        dados = resp_api.get_json()
        self.assertEqual(dados['resumo']['total_banco'], 6)
        self.assertEqual(dados['resumo']['resolvidas'], 2)
        self.assertEqual(dados['resumo']['acertos'], 1)
        self.assertEqual(dados['resumo']['erros'], 1)
        self.assertEqual(dados['resumo']['taxa_acerto'], 50)
        self.assertEqual(dados['resumo']['saldo_cebraspe'], 1)
        self.assertEqual(len(dados['questoes']), 6)

        # Filtros por banca e situação
        so_fgv = self.client.get('/api/conta/questoes?banca=fgv').get_json()
        self.assertEqual(len(so_fgv['questoes']), 3)
        self.assertTrue(all(q['banca'] == 'fgv' for q in so_fgv['questoes']))

        so_erros = self.client.get('/api/conta/questoes?situacao=erro').get_json()
        self.assertEqual(len(so_erros['questoes']), 1)
        self.assertEqual(so_erros['questoes'][0]['questao_hash'], 'h10')

        so_ineditas = self.client.get('/api/conta/questoes?situacao=inedita').get_json()
        self.assertEqual(len(so_ineditas['questoes']), 4)

        # Diagnóstico didático aponta FGV (0% de acerto) ou causa de erro
        self.assertIsNotNone(dados['resumo']['ponto_atencao'])
        self.assertTrue(
            any(c['causa'] == 'troca_competencia' for c in dados['resumo']['por_causa'])
        )


if __name__ == '__main__':
    unittest.main()
