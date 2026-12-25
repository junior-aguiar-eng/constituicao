"""Testes da Etapa S19.4 — súmulas vinculantes ausentes da captura e datas impossíveis."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from constituicao.db import conectar
from constituicao.ingestao import ingerir_dados
from constituicao.sumulas_vinculantes import (
    SUMULAS_COMPLEMENTARES,
    SUMULAS_SEM_EFEITO,
    completar_sumulas,
    main,
)
from constituicao.web import criar_app


def _dados(*registros: dict) -> dict:
    return {
        'itens': [
            {'id': 'item-3', 'pai': None, 'texto': 'Título I — Princípios (art(s). 1º a 4º)'},
            {'id': 'item-4', 'pai': 'item-3', 'texto': 'Art. 62. Em caso de relevância.'},
            {'id': 'item-5', 'pai': 'item-3', 'texto': 'Art. 63. Não será admitido aumento.'},
            {
                'id': 'item-6',
                'pai': 'item-3',
                'texto': 'Art. 64. A discussão terá início.',
                'grupos': list(registros),
            },
        ]
    }


def _grupo(categoria: str, texto: str) -> dict:
    return {'categoria': categoria, 'registros': [{'texto': texto, 'links': []}]}


class TestSumulasAusentes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'teste.sqlite3'

    def _vinculos(self, julgado_id: str) -> list:
        with conectar(self.db_path, somente_leitura=True) as db:
            return db.execute(
                'SELECT d.slug, v.vinculante, d.total_vinculantes FROM vinculos v '
                'JOIN dispositivos d ON d.id = v.dispositivo_id WHERE v.julgado_id = ?',
                (julgado_id,),
            ).fetchall()

    def test_ingestao_inclui_sumula_e_e_idempotente(self) -> None:
        for _ in range(2):
            ingerir_dados(_dados(), self.db_path)
            self.assertEqual([tuple(r) for r in self._vinculos('sv-54')], [('art-62', 1, 1)])
        with conectar(self.db_path, escrita=True) as db:
            self.assertEqual(completar_sumulas(db), 0)

    def test_comando_corrige_banco_gravado_e_busca(self) -> None:
        ingerir_dados(_dados(), self.db_path)
        with conectar(self.db_path, escrita=True) as db:
            db.execute("DELETE FROM vinculos WHERE julgado_id = 'sv-54'")
            db.execute('DELETE FROM fts_julgados')
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--db', str(self.db_path)]), 0)
        self.assertEqual(len(self._vinculos('sv-54')), 1)
        cliente = criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)}).test_client()
        html = cliente.get('/sumulas-vinculantes?q=SV+54').get_data(as_text=True)
        self.assertIn('seq-sumula813', html)
        self.assertIn('reeditada', cliente.get('/api/busca?q=reeditada').get_data(as_text=True))

    def test_associacao_do_stf_prevalece(self) -> None:
        texto = 'Enunciado do STF. [Súmula Vinculante 54.]'
        ingerir_dados(_dados(_grupo('Súmula vinculante', texto)), self.db_path)
        self.assertEqual([r['slug'] for r in self._vinculos('sv-54')], ['art-64'])

    def test_cancelada_e_suspensa_nao_entram_e_sao_explicadas(self) -> None:
        ingerir_dados(_dados(), self.db_path)
        self.assertFalse(SUMULAS_SEM_EFEITO.keys() & {s.numero for s in SUMULAS_COMPLEMENTARES})
        cliente = criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)}).test_client()
        for numero, trecho in ((9, 'foi cancelada pelo STF'), (30, 'não chegou a ser publicada')):
            with self.subTest(numero):
                html = cliente.get(f'/sumulas-vinculantes?q=SV+{numero}').get_data(as_text=True)
                self.assertIn(trecho, html)

    def test_data_de_publicacao_e_julgamento_impossiveis(self) -> None:
        texto = 'Tese. [ADI 347, rel. min. X, j. 20-10-2006, P, DJ de 20-9-2006.]'
        grupo = _grupo('Controle concentrado de constitucionalidade', texto)
        ingerir_dados(_dados(grupo), self.db_path)
        with conectar(self.db_path, somente_leitura=True) as db:
            r = db.execute("SELECT * FROM julgados WHERE id_canonico = 'adi-347'").fetchone()
        self.assertEqual(
            (r['data_julgamento'], r['data_publicacao']), ('2006-09-20', 'DJ 20-10-2006')
        )
        cliente = criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)}).test_client()
        html = cliente.get('/cf/art-64').get_data(as_text=True)
        self.assertIn('índice STF 2006-09-20', html)
        self.assertIn('índice STF DJ 20-10-2006', html)

    def test_data_conferida_no_stf_corrige_ano_e_aparece_no_card(self) -> None:
        texto = 'Tese. [MI 472, rel. min. X, j. 6-9-2005, P, DJ de 2-3-2001.]'
        ingerir_dados(_dados(_grupo('Julgado correlato', texto)), self.db_path)
        with conectar(self.db_path, somente_leitura=True) as db:
            r = db.execute("SELECT * FROM julgados WHERE id_canonico = 'mi-472'").fetchone()
        self.assertEqual((r['data_julgamento'], r['ano']), ('1995-09-06', 1995))
        cliente = criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)}).test_client()
        html = cliente.get('/cf/art-64').get_data(as_text=True)
        self.assertIn('conferência no STF 1995-09-06', html)


if __name__ == '__main__':
    unittest.main()
