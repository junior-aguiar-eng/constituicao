"""Testes da Etapa S19.3 — numeração oficial, endereço completo e links antigos."""

import tempfile
import unittest
from pathlib import Path

from constituicao.db import conectar
from constituicao.ingestao import ingerir_dados
from constituicao.numeracao import (
    corrigir_numeracao,
    corrigir_texto,
    endereco_url,
    localizar_por_endereco,
    main,
    verificar_sequencia,
)
from constituicao.web import criar_app


def _item(item_id: str, pai: str | None, texto: str, *citacoes: str) -> dict:
    item: dict = {'id': item_id, 'pai': pai, 'texto': texto}
    if citacoes:
        item['grupos'] = [
            {
                'categoria': 'Repercussão geral',
                'registros': [{'texto': c, 'links': []} for c in citacoes],
            }
        ]
    return item


def _dados() -> dict:
    return {
        'itens': [
            _item('item-3', None, 'Título I — Dos Princípios Fundamentais (art(s). 1º a 4º)'),
            _item('item-10', 'item-3', 'Art. 92. São órgãos do Poder Judiciário:'),
            _item('item-11', 'item-10', 'I — o Supremo Tribunal Federal;'),
            _item('item-8030', 'item-10', 'I — o Conselho Nacional de Justiça;'),
            _item('item-12', 'item-10', 'II — o Superior Tribunal de Justiça;'),
            _item('item-13', 'item-10', 'II-A — o Tribunal Superior do Trabalho;'),
            _item('item-20', 'item-3', 'Art. 102. Compete ao Supremo Tribunal Federal:'),
            _item('item-21', 'item-20', 'I — processar e julgar, originariamente:'),
            _item('item-22', 'item-20', 'a) a ação direta de inconstitucionalidade;'),
            _item('item-23', 'item-20', '§ 1º — A arguição será apreciada:'),
            _item('item-24', 'item-20', 'I — na forma da lei;'),
            _item('item-25', 'item-20', '§ 1ºº-A — Parágrafo com ordinal duplicado.'),
            _item('item-26', 'item-20', 'II — julgar, em recurso ordinário;'),
            _item('item-30', 'item-3', 'Art. 146. Cabe à lei complementar:'),
            _item('item-1396', 'item-30', 'Parágrafo único. A lei complementar poderá instituir.'),
            _item('item-90298', 'item-30', '§ 1º — É facultado ao optante.'),
            _item(
                'item-90433',
                'item-30',
                '§ 2º — Na hipótese de recolhimento.',
                'Tese. [RE 610.523 e RE 656.558, rel. min. X, j. 28-10-2025, P, '
                'DJE de 26-2-2025. Tema 309.]',
            ),
        ]
    }


class TestNumeracao(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'teste.sqlite3'
        ingerir_dados(_dados(), self.db_path)

    def _campo(self, item_id: str, campo: str) -> str:
        with conectar(self.db_path, somente_leitura=True) as db:
            linha = db.execute('SELECT * FROM dispositivos WHERE id = ?', (item_id,)).fetchone()
        return linha[campo]

    def test_corrige_marcador_errado_da_fonte(self) -> None:
        self.assertEqual(self._campo('item-8030', 'rotulo_completo'), 'Art. 92 · Inciso I-A')
        self.assertEqual(self._campo('item-8030', 'texto'), 'I-A — o Conselho Nacional de Justiça;')
        self.assertEqual(self._campo('item-1396', 'rotulo'), '§ 1º')
        self.assertEqual(self._campo('item-90298', 'rotulo'), '§ 2º')
        self.assertEqual(self._campo('item-90433', 'rotulo'), '§ 3º')

    def test_fonte_ja_corrigida_nao_muda(self) -> None:
        for item_id, texto in (
            ('item-8030', 'I-A — o Conselho Nacional de Justiça;'),
            ('item-74135', '§ 18 — Entende-se como receita;'),
            ('item-90298', '§ 2º — É facultado.'),
        ):
            with self.subTest(item_id):
                self.assertEqual(corrigir_texto(item_id, texto), texto)

    def test_endereco_inclui_inciso_e_paragrafo(self) -> None:
        esperado = {
            'item-13': 'Art. 92 · Inciso II-A',
            'item-22': 'Art. 102 · Inciso I · Alínea a',
            'item-24': 'Art. 102 · § 1º · Inciso I',
            'item-25': 'Art. 102 · § 1º-A',
            'item-26': 'Art. 102 · Inciso II',
        }
        for item_id, rotulo in esperado.items():
            with self.subTest(item_id):
                self.assertEqual(self._campo(item_id, 'rotulo_completo'), rotulo)

    def test_comando_e_idempotente_e_preserva_slug(self) -> None:
        with conectar(self.db_path, escrita=True) as db:
            antes = [r['slug'] for r in db.execute('SELECT slug FROM dispositivos ORDER BY ordem')]
            db.execute(
                "UPDATE dispositivos SET rotulo = 'Inciso I', "
                "rotulo_completo = 'Art. 92 · Inciso I', texto = 'I — o Conselho' "
                "WHERE id = 'item-8030'"
            )
        self.assertEqual(main(['--db', str(self.db_path)]), 0)
        with conectar(self.db_path, escrita=True) as db:
            self.assertEqual(corrigir_numeracao(db), 0)
            self.assertEqual(verificar_sequencia(db), [])
            depois = [r['slug'] for r in db.execute('SELECT slug FROM dispositivos ORDER BY ordem')]
            busca = db.execute(
                "SELECT rotulo_completo FROM fts_dispositivos WHERE dispositivo_id = 'item-8030'"
            ).fetchone()
        self.assertEqual(antes, depois)
        self.assertEqual(busca['rotulo_completo'], 'Art. 92 · Inciso I-A')

    def test_endereco_oficial_redireciona_para_slug_salvo(self) -> None:
        self.assertEqual(endereco_url('ADCT · Art. 5º · Parágrafo único'), 'adct-art-5-par-unico')
        with conectar(self.db_path, somente_leitura=True) as db:
            slug = localizar_por_endereco(db, 'art-92-inc-i-a')
        self.assertEqual(slug, self._campo('item-8030', 'slug'))
        cliente = criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)}).test_client()
        resposta = cliente.get('/cf/art-92-inc-i-a?julgado=re-1')
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(resposta.location.endswith(f'/cf/{slug}?julgado=re-1'))
        self.assertEqual(cliente.get(f'/cf/{slug}').status_code, 200)
        self.assertEqual(cliente.get('/cf/art-92-inc-xx').status_code, 404)

    def test_quebra_de_sequencia_vira_anomalia(self) -> None:
        dados = _dados()
        dados['itens'].append(_item('item-31', 'item-30', '§ 9º — Salto de numeração.'))
        ingerir_dados(dados, self.db_path)
        with conectar(self.db_path, somente_leitura=True) as db:
            linhas = db.execute(
                "SELECT dispositivo_id FROM anomalias_ingestao WHERE tipo = 'sequencia_numeracao'"
            ).fetchall()
        self.assertEqual([r['dispositivo_id'] for r in linhas], ['item-31'])

    def test_data_conferida_no_inteiro_teor(self) -> None:
        with conectar(self.db_path, somente_leitura=True) as db:
            r = db.execute(
                'SELECT j.data_julgamento, j.ano, v.vinculante, v.citacao, d.ano_max '
                'FROM julgados j JOIN vinculos v ON v.julgado_id = j.id_canonico '
                'JOIN dispositivos d ON d.id = v.dispositivo_id'
            ).fetchone()
        self.assertEqual(
            (r['data_julgamento'], r['ano'], r['vinculante'], r['ano_max']),
            ('2024-10-28', 2024, 1, 2024),
        )
        self.assertIn('28-10-2025', r['citacao'])
        html = (
            criar_app({'TESTING': True, 'DB_PATH': str(self.db_path)})
            .test_client()
            .get('/cf/art-146-par-2')
        )
        self.assertIn('inteiro teor 2024-10-28', html.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
