"""Testes S21 — artigo completo, tese transcrita pela fonte e erros do dispositivo."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.consultas import extrair_tese, obter_timeline_dispositivo, slugs_do_artigo
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import ErroTreino, Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


class TeseTranscritaTest(unittest.TestCase):
    def test_recorta_so_a_tese_fixada_no_proprio_julgado(self) -> None:
        self.assertEqual(
            extrair_tese('RE 1.234', 'Recurso provido. Tese fixada: "É vedada a cobrança." [Fim]'),
            'É vedada a cobrança.',
        )

    def test_nao_apresenta_tese_proposta_alheia_ou_ausente(self) -> None:
        casos = (
            ('RE 1.234', 'Proposta de tese fixada: "É vedada a cobrança."'),
            ('Rcl 99 AgR', 'Tese fixada: "É vedada a cobrança."'),
            ('ADI 10', 'No julgamento do RE 5, a tese fixada: "É vedada a cobrança."'),
            ('ADI 10', 'A norma é inconstitucional por vício formal.'),
        )
        for titulo, sintese in casos:
            with self.subTest(sintese=sintese):
                self.assertIsNone(extrair_tese(titulo, sintese))


class ArtigoCompletoTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(8), self.banco, ano_maximo=2026)
        self.repo = RepositorioMemoria()
        auth = ProvedorAuthMemoria()
        auth.registrar_token('tok', IdentidadeFirebase(uid='u', email='u@teste.com', nome='U'))
        self.repo.salvar_usuario(Usuario(uid='u', email='u@teste.com'))
        self.client = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': auth,
            }
        ).test_client()

    def test_escopo_artigo_reune_as_partes_sem_repetir_e_com_origem(self) -> None:
        so_caput = obter_timeline_dispositivo('art-1', caminho_banco=self.banco, limit=50)
        artigo = obter_timeline_dispositivo(
            'art-1', caminho_banco=self.banco, limit=50, escopo='artigo'
        )
        self.assertGreater(artigo['total_dispositivo'], so_caput['total_dispositivo'])
        julgados = [j['julgado_id'] for j in artigo['julgados']]
        self.assertEqual(len(julgados), len(set(julgados)))
        partes = slugs_do_artigo('art-1', caminho_banco=self.banco)
        self.assertIn('art-1-inc-iii', partes)
        self.assertLessEqual({j['origem']['slug'] for j in artigo['julgados']}, partes)

        resp = self.client.get('/api/dispositivos/art-1/timeline?escopo=artigo&limit=50')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['total_dispositivo'], artigo['total_dispositivo'])

    def test_slug_inexistente_nao_tem_partes(self) -> None:
        self.assertEqual(slugs_do_artigo('art-999', caminho_banco=self.banco), set())

    def test_erros_do_dispositivo_exigem_login_e_respeitam_o_escopo(self) -> None:
        rota = '/api/conta/treino/erros'
        self.assertEqual(self.client.get(f'{rota}?dispositivo_slug=art-1').status_code, 401)
        entrou = self.client.post(
            '/api/auth/sessao', json={'idToken': 'tok'}, headers={'X-Requested-With': 'fetch'}
        )
        self.assertEqual(entrou.status_code, 200)
        self.assertEqual(self.client.get(rota).status_code, 400)

        self.repo.salvar_erro_treino(
            'u',
            ErroTreino(
                id='err-1',
                dispositivo_slug='art-1-inc-iii',
                dispositivo_rotulo='Art. 1º · Inciso III',
                secao_id='titulo-1',
                banca='cebraspe',
                questao_hash='h1',
                enunciado='Item de teste.',
                resposta_usuario='C',
                gabarito='E',
                comentario='Comentário.',
            ),
        )
        so_caput = self.client.get(f'{rota}?dispositivo_slug=art-1').get_json()
        self.assertEqual(so_caput['total'], 0)
        artigo = self.client.get(f'{rota}?dispositivo_slug=art-1&escopo=artigo').get_json()
        self.assertEqual([e['dispositivo_slug'] for e in artigo['erros']], ['art-1-inc-iii'])


if __name__ == '__main__':
    unittest.main()
