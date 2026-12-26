"""Plano de ação didático: Caderno de Erros ativo, fila do dia e respostas em branco."""

from __future__ import annotations

import datetime as dt
import unittest
from unittest import mock

import test_ia_treino_s9 as base
from constituicao.contas.modelos import (
    ROTULOS_ERRO_CAUSAL,
    ErroTreino,
    FlashcardEstudo,
    aplicar_alteracoes_erro,
    flashcard_de_erro,
)
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.schema_treino import ERROS_CAUSAIS_VALIDOS

ALTERNATIVAS = [
    {
        'letra': letra,
        'texto': f'Alternativa {letra} com texto',
        'justificativa_curta': f'Porque {letra}',
    }
    for letra in 'ABCDE'
]


def _erro(**extra) -> ErroTreino:
    dados = {
        'id': 'err-1',
        'dispositivo_slug': 'inc-iii',
        'dispositivo_rotulo': 'Art. 5º, III',
        'secao_id': 'titulo-2',
        'banca': 'fgv',
        'questao_hash': 'h1',
        'enunciado': 'Enunciado de questão sobre tortura e tratamento degradante.',
        'resposta_usuario': 'B',
        'gabarito': 'D',
        'comentario': 'A alternativa D reflete o texto constitucional.',
        'erro_causal': 'excecao_ignorada',
    }
    dados.update(extra)
    return ErroTreino(**dados)


class ModeloErroTreinoTest(unittest.TestCase):
    def test_rotulos_cobrem_exatamente_as_causas_da_ia(self) -> None:
        self.assertEqual(set(ROTULOS_ERRO_CAUSAL), set(ERROS_CAUSAIS_VALIDOS))

    def test_alternativas_normalizadas_e_persistidas(self) -> None:
        sujas = [*ALTERNATIVAS, {'letra': 'F', 'texto': 'x'}, 'lixo']
        erro = _erro(alternativas=[{'letra': 'a', 'texto': ' Primeira '}, *sujas])
        self.assertEqual([a['letra'] for a in erro.alternativas], ['A', 'B', 'C', 'D'])
        self.assertEqual(erro.alternativas[0]['texto'], 'Primeira')
        copia = ErroTreino.from_dict(erro.to_dict())
        self.assertEqual(copia.alternativas, erro.alternativas)
        antigo = ErroTreino.from_dict(
            {k: v for k, v in _erro().to_dict().items() if k != 'alternativas'}
        )
        self.assertEqual(antigo.alternativas, [])

    def test_causa_do_aluno_prevalece_sobre_sugestao(self) -> None:
        erro = _erro()
        self.assertEqual(erro.rotulo_causa, 'Ignorei uma exceção')
        com_aluno = aplicar_alteracoes_erro(erro, {'causa_aluno': 'leitura_comando'})
        self.assertEqual(com_aluno.causa_efetiva, 'leitura_comando')
        self.assertEqual(com_aluno.rotulo_causa_sugerida, 'Ignorei uma exceção')
        self.assertIsNone(erro.causa_aluno, 'O original não pode ser mutado.')
        with self.assertRaises(ValueError):
            aplicar_alteracoes_erro(erro, {'causa_aluno': 'preguica'})
        with self.assertRaises(ValueError):
            _erro(causa_aluno='inexistente')

    def test_reagendamento_e_fila_do_dia(self) -> None:
        hoje = dt.date(2030, 1, 10)
        erro = _erro()
        self.assertTrue(erro.devido_em('2030-01-10'))
        adiado = aplicar_alteracoes_erro(erro, {'adiar_dias': 3}, hoje=hoje)
        self.assertEqual(adiado.proxima_revisao_em, '2030-01-13')
        self.assertFalse(adiado.devido_em('2030-01-12'))
        self.assertTrue(adiado.devido_em('2030-01-13'))
        revisado = aplicar_alteracoes_erro(adiado, {'status': 'revisado'})
        self.assertIsNone(revisado.proxima_revisao_em)
        self.assertFalse(revisado.devido_em('2030-02-01'))
        reaberto = aplicar_alteracoes_erro(revisado, {'adiar_dias': '1'}, hoje=hoje)
        self.assertEqual((reaberto.status, reaberto.proxima_revisao_em), ('pendente', '2030-01-11'))
        for invalido in ({'adiar_dias': 2}, {'adiar_dias': 'x'}, {'gabarito': 'A'}, {}):
            with self.subTest(invalido=invalido), self.assertRaises(ValueError):
                aplicar_alteracoes_erro(erro, invalido, hoje=hoje)

    def test_flashcard_de_erro_multipla_escolha_e_certo_errado(self) -> None:
        card = flashcard_de_erro(_erro(alternativas=ALTERNATIVAS), 'fc-err-1')
        self.assertIsInstance(card, FlashcardEstudo)
        self.assertIn('E) Alternativa E', card.frente)
        self.assertTrue(card.verso.startswith('Gabarito: D) Alternativa D com texto.'))
        ce = flashcard_de_erro(_erro(banca='cebraspe', gabarito='E', resposta_usuario='C'), 'fc-2')
        self.assertTrue(ce.frente.startswith('Certo ou errado?'))
        self.assertTrue(ce.verso.startswith('Gabarito: Errado.'))
        longo = flashcard_de_erro(_erro(enunciado='x' * 1200, alternativas=ALTERNATIVAS), 'fc-3')
        self.assertLessEqual(len(longo.frente), 600)

    def test_resumo_da_fila_no_repositorio_memoria(self) -> None:
        repo = RepositorioMemoria()
        repo.salvar_erro_treino('u', _erro(id='e1'))
        repo.salvar_erro_treino('u', _erro(id='e2', proxima_revisao_em='2999-01-01'))
        repo.salvar_erro_treino('u', _erro(id='e3', status='revisado'))
        repo.salvar_flashcards(
            'u',
            [
                FlashcardEstudo('c1', 'Frente', 'Verso', 'inc-iii', 'Art. 5º, III'),
                FlashcardEstudo(
                    'c2',
                    'Frente',
                    'Verso',
                    'inc-iii',
                    'Art. 5º, III',
                    proxima_revisao_em='2999-01-01',
                ),
            ],
            limite_ativos=None,
        )
        self.assertEqual(
            repo.resumir_fila_revisao('u', '2030-01-01'),
            {'flashcards': 1, 'erros': 1, 'lacunas': 0},
        )


class RotasPlanoAcaoTest(unittest.TestCase):
    setUp = base.IATreinoPanoramaS9Test.setUp
    tearDown = base.IATreinoPanoramaS9Test.tearDown
    _autenticar = base.IATreinoPanoramaS9Test._autenticar

    def _responder(self, csrf: str, **extra):
        corpo = {
            'dispositivo_slug': 'inc-iii',
            'banca': 'fgv',
            'questao_hash': 'h-rota',
            'enunciado': 'Enunciado de questão sobre tortura e tratamento degradante.',
            'resposta_usuario': 'B',
            'gabarito': 'D',
            'comentario': 'A alternativa D reflete o texto constitucional.',
            'erro_causal': 'excecao_ignorada',
            'alternativas': ALTERNATIVAS,
        }
        corpo.update(extra)
        return self.client.post(
            '/api/conta/treino/responder', json=corpo, headers={'X-CSRF-Token': csrf}
        )

    def test_caderno_de_erros_guarda_alternativas_e_aceita_diagnostico(self) -> None:
        csrf = self._autenticar(uid='u-plano', email='plano@teste.com')
        resp = self._responder(csrf, tentativa_id='t1')
        self.assertEqual(resp.status_code, 200)
        erro = resp.get_json()['erro_registrado']
        self.assertEqual(len(erro['alternativas']), 5)

        pagina = self.client.get('/conta/erros').get_data(as_text=True)
        self.assertIn('data-refazer="A"', pagina)
        self.assertIn('Ignorei uma exceção', pagina)
        self.assertIn('(sugestão da IA)', pagina)
        self.assertNotIn('<code>excecao_ignorada</code>', pagina)

        url = f'/api/conta/erros/{erro["id"]}'
        r = self.client.patch(
            url, json={'causa_aluno': 'prazo_quorum'}, headers={'X-CSRF-Token': csrf}
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['erro']['causa_aluno'], 'prazo_quorum')
        with mock.patch('constituicao.contas.modelos.data_hoje_iso', return_value='2030-01-01'):
            r = self.client.patch(url, json={'adiar_dias': 7}, headers={'X-CSRF-Token': csrf})
        self.assertEqual(r.get_json()['erro']['proxima_revisao_em'], '2030-01-08')
        for corpo in ({'causa_aluno': 'xyz'}, {'adiar_dias': 30}, {'enunciado': 'novo'}):
            with self.subTest(corpo=corpo):
                r = self.client.patch(url, json=corpo, headers={'X-CSRF-Token': csrf})
                self.assertEqual(r.status_code, 400)

        r1 = self.client.post(f'{url}/flashcard', headers={'X-CSRF-Token': csrf})
        self.assertEqual(r1.status_code, 201)
        r2 = self.client.post(f'{url}/flashcard', headers={'X-CSRF-Token': csrf})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.get_json()['ja_existia'])
        self.assertEqual(len(self.repo.listar_flashcards('u-plano')), 1)
        r404 = self.client.post('/api/conta/erros/err-x/flashcard', headers={'X-CSRF-Token': csrf})
        self.assertEqual(r404.status_code, 404)

    def test_resposta_em_branco_so_em_certo_errado(self) -> None:
        csrf = self._autenticar(uid='u-branco', email='branco@teste.com')
        r = self._responder(csrf, resposta_usuario='BRANCO')
        self.assertEqual(r.status_code, 400)
        r = self._responder(
            csrf,
            banca='cebraspe',
            resposta_usuario='BRANCO',
            gabarito='C',
            alternativas=ALTERNATIVAS,
        )
        self.assertEqual(r.status_code, 200)
        erro = r.get_json()['erro_registrado']
        self.assertEqual(erro['resposta_usuario'], 'BRANCO')
        self.assertEqual(erro['alternativas'], [], 'Itens C/E não guardam alternativas.')
        pagina = self.client.get('/conta/erros').get_data(as_text=True)
        self.assertIn('Em branco', pagina)
        self.assertIn('data-refazer="C"', pagina)

    def test_visao_geral_mostra_plano_de_hoje(self) -> None:
        csrf = self._autenticar(uid='u-hoje', email='hoje@teste.com')
        pagina = self.client.get('/conta').get_data(as_text=True)
        self.assertIn('id="plano-hoje"', pagina)
        self.assertIn('Continuar a leitura da CF/88', pagina)
        self.assertIn('Atualizações', pagina)
        self._responder(csrf, tentativa_id='t-hoje')
        pagina = self.client.get('/conta').get_data(as_text=True)
        self.assertIn('questão errada para refazer', pagina)
        self.assertIn('Começar pelos erros', pagina)

    def test_api_hoje_da_capa_exige_login_e_resume_a_fila(self) -> None:
        self.assertEqual(self.client.get('/api/conta/hoje').status_code, 401)
        csrf = self._autenticar(uid='u-capa', email='capa@teste.com')
        r = self.client.get('/api/conta/hoje')
        self.assertEqual(r.status_code, 200)
        self.assertIn('no-store', r.headers['Cache-Control'])
        dados = r.get_json()
        self.assertEqual(dados['erros'], 0)
        self.assertEqual(dados['flashcards'], 0)
        self.assertFalse(dados['meta_atingida'])
        self.assertGreater(dados['meta_minutos'], 0)
        self._responder(csrf, tentativa_id='t-capa')
        self.assertEqual(self.client.get('/api/conta/hoje').get_json()['erros'], 1)
        # A capa continua pública e sem dado pessoal no HTML.
        capa = self.client.get('/')
        self.assertNotIn('Set-Cookie', capa.headers)
        self.assertIn('id="capa-hoje"', capa.get_data(as_text=True))
        self.assertNotIn('capa@teste.com', capa.get_data(as_text=True))


class RepositorioFirestorePlanoAcaoTest(unittest.TestCase):
    def _repo(self):
        from constituicao.contas.repositorio_firestore import RepositorioFirestore

        db = mock.MagicMock()
        ref_usuario = db.collection.return_value.document.return_value
        return RepositorioFirestore(db), ref_usuario

    def test_atualizar_erro_grava_diagnostico_validado(self) -> None:
        repo, ref_usuario = self._repo()
        doc_ref = ref_usuario.collection.return_value.document.return_value
        doc_ref.get.return_value.exists = True
        doc_ref.get.return_value.to_dict.return_value = _erro().to_dict()

        salvo = repo.atualizar_erro_treino('u', 'err-1', {'causa_aluno': 'prazo_quorum'})

        self.assertEqual(salvo.causa_aluno, 'prazo_quorum')
        self.assertEqual(doc_ref.set.call_args.args[0]['causa_aluno'], 'prazo_quorum')
        with self.assertRaises(ValueError):
            repo.atualizar_erro_treino('u', 'err-1', {'causa_aluno': 'xyz'})

    def test_resumo_da_fila_usa_contagem_e_filtra_pendentes(self) -> None:
        repo, ref_usuario = self._repo()
        col_cards = mock.MagicMock()
        col_erros = mock.MagicMock()
        ref_usuario.collection.side_effect = lambda nome: (
            col_erros if nome == 'erros_treino' else col_cards
        )
        contagem = mock.MagicMock()
        contagem.value = 4
        col_cards.where.return_value.count.return_value.get.return_value = [[contagem]]
        docs = []
        for dados in (_erro(id='e1'), _erro(id='e2', proxima_revisao_em='2999-01-01')):
            doc = mock.MagicMock()
            doc.to_dict.return_value = dados.to_dict()
            docs.append(doc)
        col_erros.where.return_value.stream.return_value = docs

        self.assertEqual(
            repo.resumir_fila_revisao('u', '2030-01-01'),
            {'flashcards': 4, 'erros': 1, 'lacunas': 4},
        )
        filtro_cards = col_cards.where.call_args.kwargs['filter']
        self.assertEqual(
            (filtro_cards.field_path, filtro_cards.op_string, filtro_cards.value),
            ('proxima_revisao_em', '<=', '2030-01-01'),
        )
        filtro_erros = col_erros.where.call_args.kwargs['filter']
        self.assertEqual((filtro_erros.field_path, filtro_erros.value), ('status', 'pendente'))


if __name__ == '__main__':
    unittest.main()
