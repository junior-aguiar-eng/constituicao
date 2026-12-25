"""Testes da Etapa S19 — força do precedente, Foco Prova e busca de súmulas vinculantes."""

import tempfile
import unittest
from pathlib import Path

from constituicao.consultas import (
    buscar_global,
    listar_sumulas_vinculantes,
    listar_temas_repercussao_geral,
    numero_sumula_consultado,
    obter_timeline_dispositivo,
)
from constituicao.db import conectar
from constituicao.forca_precedente import (
    MERITO_JULGADO,
    MERITO_PENDENTE,
    NAO_INFORMADA,
    RG_NEGADA,
    eh_vinculante,
    listar_para_conferencia,
    main,
    situacao_repercussao_geral,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app

RG = 'Repercussão geral'
CC = 'Controle concentrado'


def _dados() -> dict:
    def grupo(categoria: str, *textos: str) -> dict:
        return {'categoria': categoria, 'registros': [{'texto': t, 'links': []} for t in textos]}

    return {
        'itens': [
            {
                'id': 'item-3',
                'pai': None,
                'texto': 'Título I — Dos Princípios Fundamentais (art(s). 1º a 4º)',
            },
            {'id': 'item-4', 'pai': 'item-3', 'texto': 'Art. 1º — A República Federativa...'},
            {
                'id': 'item-7',
                'pai': 'item-4',
                'texto': 'III — a dignidade da pessoa humana;',
                'grupos': [
                    grupo('Súmula vinculante', 'Uso de algemas. [Súmula Vinculante 11.]'),
                    grupo(
                        'Controle concentrado de constitucionalidade',
                        'Decisão recente. [ADI 7.000, rel. min. X, j. 1º-7-2025, P, '
                        'DJE de 2-7-2025.]',
                        'Ação penal. [AP 2.668, rel. min. Y, j. 11-9-2025, 1ª T, '
                        'DJE de 22-10-2025.]',
                    ),
                    grupo(
                        RG,
                        'Tese antiga. [RE 641.320, rel. min. Z, j. 11-5-2016, P, '
                        'DJE de 1º-8-2016. Tema 423.]',
                        'Só reconhecida. [ARE 1.058.822 RG, rel. min. W, j. 28-2-2019, P, '
                        'DJE de 28-2-2019, Tema 1.375, com mérito pendente.]',
                        'Sem questão constitucional. [ARE 700.000 RG, rel. min. W, j. 1-2-2013, P, '
                        'DJE de 5-3-2013, Tema 600, com repercussão geral negada.]',
                    ),
                ],
            },
        ]
    }


class TestRegraForcaPrecedente(unittest.TestCase):
    def _situacao(self, titulo, citacao, *, tema=None, orgao='Plenário', categoria=RG, jid=None):
        return situacao_repercussao_geral(
            categoria=categoria,
            titulo=titulo,
            tema=tema,
            citacao=citacao,
            orgao=orgao,
            julgado_id=jid,
        )

    def test_fase_expressa_na_citacao(self) -> None:
        casos = {
            'RE 1, P, Tema 10, com mérito julgado.': MERITO_JULGADO,
            'RE 1, P, Tema 10, com mérito em julgado.': MERITO_JULGADO,
            'RE 1, P, Tema 377 e Tema 384, com mérito julgado.': MERITO_JULGADO,
            'RE 1, P, Tema 833, com merito julgado.': MERITO_JULGADO,
            'RE 1 RG, P, Tema 10, com mérito pendente.': MERITO_PENDENTE,
            'RE 1 RG, P, Tema 10, com repercussão geral negada.': RG_NEGADA,
        }
        for citacao, esperado in casos.items():
            with self.subTest(citacao=citacao):
                self.assertEqual(self._situacao('RE 1', citacao), esperado)

    def test_sem_fase_expressa(self) -> None:
        self.assertEqual(self._situacao('RE 958.252', 'P, Tema 725.'), MERITO_JULGADO)
        for titulo, citacao, orgao in (
            ('ARE 773.765 RG', 'P, Tema 713.', 'Plenário'),
            ('RE 1.058.429 AgR', 'j. 20-2-2018, 1ª T', '1ª Turma'),
            ('RE 376.846', 'j. 24-9-2003, P', 'Plenário'),
        ):
            with self.subTest(titulo=titulo):
                self.assertEqual(self._situacao(titulo, citacao, orgao=orgao), NAO_INFORMADA)

    def test_fase_conferida_na_s13_prevalece_e_outra_categoria_nao_tem_fase(self) -> None:
        citacao = 'RE 1.347.526 RG, P, Tema 1.196, com mérito pendente.'
        self.assertEqual(
            self._situacao('RE 1.347.526 RG', citacao, jid='re-1347526-rg'), MERITO_JULGADO
        )
        self.assertIsNone(self._situacao('ADI 1', 'P', categoria=CC))

    def test_controle_concentrado_por_classe(self) -> None:
        for classe, esperado in {
            'ADI': True,
            'RE': True,
            'ARE': True,
            'MS': False,
            'AP': False,
        }.items():
            with self.subTest(classe=classe):
                self.assertIs(
                    eh_vinculante(
                        categoria=CC,
                        classe=classe,
                        titulo=f'{classe} 1',
                        tema=None,
                        citacao='',
                        orgao='Plenário',
                    ),
                    esperado,
                )


class TestRigorNaBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / 'cf.sqlite3'
        ingerir_dados(_dados(), self.banco, ano_maximo=2026)

    def _timeline(self, **kw) -> dict:
        tl = obter_timeline_dispositivo('item-7', caminho_banco=self.banco, **kw)
        assert tl is not None
        return tl

    def test_selo_e_contadores_so_com_merito_julgado(self) -> None:
        tl = self._timeline()
        selos = {j['titulo']: (j['vinculante'], j['situacao_rg']) for j in tl['julgados']}
        self.assertEqual(
            selos,
            {
                'Súmula Vinculante 11': (True, None),
                'ADI 7.000': (True, None),
                'AP 2.668': (False, None),
                'RE 641.320': (True, None),
                'ARE 1.058.822 RG': (False, 'mérito pendente'),
                'ARE 700.000 RG': (False, 'repercussão geral negada'),
            },
        )
        self.assertEqual(tl['dispositivo']['total_vinculantes'], 3)
        with conectar(self.banco, somente_leitura=True) as db:
            total = db.execute("SELECT total_vinculantes FROM secoes WHERE id='titulo-1'")
            self.assertEqual(total.fetchone()[0], 3)

    def test_foco_prova_nao_descarta_por_data(self) -> None:
        titulos = [j['titulo'] for j in self._timeline(foco_prova=True)['julgados']]
        self.assertEqual(titulos, ['Súmula Vinculante 11', 'ADI 7.000', 'RE 641.320'])

    def test_requalifica_banco_gravado_e_repete_sem_efeito(self) -> None:
        with conectar(self.banco, escrita=True) as db:
            db.execute("UPDATE vinculos SET vinculante=1 WHERE cat_curto != 'Correlato'")
            db.execute('UPDATE dispositivos SET total_vinculantes=6 WHERE id=?', ('item-7',))
        self.assertEqual(main(['--db', str(self.banco)]), 0)
        self.assertEqual(self._timeline()['dispositivo']['total_vinculantes'], 3)
        antes = self.banco.read_bytes()
        self.assertEqual(main(['--db', str(self.banco)]), 0)
        self.assertEqual(self.banco.read_bytes(), antes)

    def test_lista_para_conferencia_humana(self) -> None:
        with conectar(self.banco, somente_leitura=True) as db:
            itens = listar_para_conferencia(db)
        self.assertEqual([i['titulo'] for i in itens], ['AP 2.668'])

    def test_indice_de_temas_distingue_situacao(self) -> None:
        temas = {
            t['numero_tema']: (t['vinculante'], t['situacao_rg'])
            for t in listar_temas_repercussao_geral(caminho_banco=self.banco)['temas']
        }
        self.assertEqual(temas[423], (True, None))
        self.assertEqual(temas[1375], (False, 'mérito pendente'))
        self.assertEqual(temas[600], (False, 'repercussão geral negada'))

    def test_busca_por_sigla_sv(self) -> None:
        for consulta in ('SV 11', 'sv11', 'SV nº 11', 'Súmula Vinculante 11', '11'):
            with self.subTest(consulta=consulta):
                self.assertEqual(numero_sumula_consultado(consulta), 11)
                achadas = listar_sumulas_vinculantes(q=consulta, caminho_banco=self.banco)
                self.assertEqual([s['numero_sv'] for s in achadas], [11])
        self.assertIsNone(numero_sumula_consultado('algemas'))
        self.assertEqual(listar_sumulas_vinculantes(q='SV 1', caminho_banco=self.banco), [])
        achados = buscar_global('SV 11', caminho_banco=self.banco)['julgados']
        self.assertEqual([j['titulo'] for j in achados], ['Súmula Vinculante 11'])

    def test_paginas_publicas_mostram_situacao_e_aviso(self) -> None:
        app = criar_app({'TESTING': True, 'DB_PATH': str(self.banco)})
        cliente = app.test_client()
        html = cliente.get('/sumulas-vinculantes?q=SV+99').get_data(as_text=True)
        self.assertIn('A Súmula Vinculante 99 não está neste índice', html)
        html = cliente.get('/repercussao-geral').get_data(as_text=True)
        self.assertIn('<span class="badge-cat">Tema 1.375 (com mérito pendente)</span>', html)


if __name__ == '__main__':
    unittest.main()
