"""Testes da reorganização de UX: Trilha visível, Conta em 4 grupos e Flashcards editoriais."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import FlashcardEstudo, Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_concursos_s8 import _payload_s8


class UXNavegacaoContaFlashcardsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.db_path,
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _logar(self, uid: str = 'u-ux', plano: str = 'pro_mensal') -> None:
        self.repo.salvar_usuario(
            Usuario(
                uid=uid,
                email=f'{uid}@teste.local',
                nome='Estudante UX',
                plano=plano,
                status_assinatura='ativo' if plano != 'gratuito' else 'inativo',
                pro_ate='2099-01-01T00:00:00Z' if plano != 'gratuito' else None,
            )
        )
        self.auth.registrar_token(
            f'tok-{uid}',
            IdentidadeFirebase(
                uid=uid,
                email=f'{uid}@teste.local',
                nome='Estudante UX',
                email_verified=True,
                role='leitor',
            ),
        )
        r = self.client.post(
            '/api/auth/sessao',
            json={'idToken': f'tok-{uid}'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r.status_code, 200)

    def test_trilha_visivel_na_navegacao_na_capa_e_na_visao_geral_sem_trilha(self) -> None:
        capa = self.client.get('/').get_data(as_text=True)
        self.assertIn('href="/conta/trilhas"', capa)
        self.assertIn('Montar trilha por edital', capa)

        self._logar()
        conta = self.client.get('/conta').get_data(as_text=True)
        self.assertIn('href="/conta/trilhas"', conta)
        # Mesmo sem trilha criada, o Plano de hoje convida a montar a primeira.
        self.assertIn('Montar trilha do seu edital', conta)

        pg_trilhas = self.client.get('/conta/trilhas').get_data(as_text=True)
        self.assertIn('href="/conta/trilhas" aria-current="page"', pg_trilhas)

    def test_conta_organizada_em_quatro_grupos_editoriais(self) -> None:
        self._logar()
        html = self.client.get('/conta').get_data(as_text=True)
        for grupo in ('Hoje', 'Prática e revisão', 'Meu acervo na CF', 'Conta'):
            with self.subTest(grupo=grupo):
                self.assertIn(f'<span class="conta-abas-rotulo">{grupo}</span>', html)
        self.assertNotIn('<span class="conta-abas-rotulo">Meu estudo</span>', html)

    def test_flashcards_sem_jargao_com_sessao_focada_e_cloze_limpo(self) -> None:
        self._logar()
        self.repo.salvar_flashcards(
            'u-ux',
            [
                FlashcardEstudo(
                    id='fc-due-1',
                    frente='Segundo a SV 11, o uso de algemas exige {{c1::justificativa escrita}}.',
                    verso='A excepcionalidade deve ser justificada por escrito.',
                    tipo='omissao_cloze',
                    dispositivo_slug='art-1-inc-iii',
                    dispositivo_rotulo='Art. 1º · Inciso III',
                    julgado_id='sv-11',
                    proxima_revisao_em='2020-01-01',
                ),
                FlashcardEstudo(
                    id='fc-futuro-2',
                    frente='Qual o fundamento constitucional do Art. 1º, III?',
                    verso='A dignidade da pessoa humana.',
                    tipo='pergunta_resposta',
                    dispositivo_slug='art-1-inc-iii',
                    dispositivo_rotulo='Art. 1º · Inciso III',
                    proxima_revisao_em='2099-12-31',
                ),
            ],
            limite_ativos=None,
        )

        html = self.client.get('/conta/revisao-flashcards').get_data(as_text=True)
        # Mantém compatibilidade com título / exportação Anki
        self.assertIn('Flashcards e Exportação Anki', html)
        # Remove jargão técnico exposto na interface
        self.assertNotIn('Algoritmo SM-2', html)
        self.assertNotIn('<code>omissao_cloze</code>', html)
        self.assertNotIn('<code>pergunta_resposta</code>', html)
        # Exibe rótulos editoriais em português e não expõe sintaxe crua {{c1::...}} na frente
        self.assertIn('Lacuna', html)
        self.assertIn('Pergunta', html)
        self.assertNotIn('{{c1::justificativa escrita}}', html)
        # Estrutura de sessão focada + alternância para acervo completo
        self.assertIn('id="fc-sessao"', html)
        self.assertIn('id="fc-acervo"', html)
        self.assertIn('data-mostrar-verso="fc-due-1"', html)
        self.assertIn('data-qualidade="bom"', html)

    def test_flashcards_estado_vazio_orienta_pelos_caminhos_do_site(self) -> None:
        self._logar()
        html = self.client.get('/conta/revisao-flashcards').get_data(as_text=True)
        self.assertIn('Abrir leitor da CF/88', html)
        self.assertIn('Ir ao Caderno de Erros', html)


if __name__ == '__main__':
    unittest.main()
