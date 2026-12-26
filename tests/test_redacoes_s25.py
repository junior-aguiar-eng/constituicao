"""Testes S25 — redação anterior e atual dos dispositivos emendados."""

from __future__ import annotations

import itertools
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from constituicao.editorial.redacoes import (
    carregar_redacoes,
    comparar,
    mudancas_do_dispositivo,
    texto_sem_rotulo,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso

ORIGEM = re.compile(r'(Texto de 1988|EC \d{1,3}/\d{4}|ECR \d/1994)')

# Texto antigo do art. 1º criado só para o teste: a base pequena não traz dispositivo emendado.
REDACOES_DE_TESTE = {
    'fontes': {'principal': 'https://normas.leg.br/', 'segunda': 'https://www.planalto.gov.br/'},
    'dispositivos': {
        'art-1': [
            {'origem': 'Texto de 1988', 'ate': 'EC 1/1992', 'texto': 'Norma inteiramente diversa.'},
            {
                'origem': 'EC 1/1992',
                'ate': 'EC 2/1992',
                'texto': 'A República dos Estados Unidos do Brasil...',
            },
        ]
    },
}


def _juntar(partes: list) -> str:
    return ''.join(trecho for trecho, _ in partes)


def _marcados(partes: list) -> list[str]:
    return [trecho for trecho, mudou in partes if mudou]


class DadosRedacoes(unittest.TestCase):
    def test_registros_encadeados_e_sem_marcacao(self):
        dados = carregar_redacoes()
        self.assertTrue(dados['responsavel'] and dados['capturado_em'])
        for slug, registros in dados['dispositivos'].items():
            with self.subTest(slug=slug):
                self.assertTrue(registros)
                for registro in registros:
                    self.assertRegex(registro['origem'], ORIGEM)
                    self.assertRegex(registro['ate'], ORIGEM)
                    self.assertNotRegex(registro['texto'], r'[<>⟦⟧]|\(Reda|\(Inclu|^\s|\s$')
                    self.assertEqual(texto_sem_rotulo(registro['texto']), registro['texto'])
                for antes, depois in itertools.pairwise(registros):
                    self.assertEqual(antes['ate'], depois['origem'])

    def test_artigo_renumerado_ou_reposicionado_fica_fora(self):
        slugs = carregar_redacoes()['dispositivos']
        for slug in ('art-134', 'art-144-par-1', 'art-53-par-1', 'art-29-inc-ix', 'art-42-par-3'):
            self.assertNotIn(slug, slugs)


class ComparacaoRedacoes(unittest.TestCase):
    def test_rotulo_e_nota_saem_do_texto(self):
        casos = {
            'Art. 82 — O mandato é de 4 anos. (Redação da EC 111/2021)': 'O mandato é de 4 anos.',
            '§ 1º — É vedado. (Vide EC 1/1992) (Redação da EC 2/1992)': 'É vedado.',
            'III) III - receber reclamações; (Redação da EC 103/2019)': 'receber reclamações;',
            'c) nascidos no estrangeiro;': 'nascidos no estrangeiro;',
            'Compete à União:': 'Compete à União:',
            'IX — (Revogado pela EC n. 20/1998)': '',
            '§ 2º — (Revogado). (Redação da EC 45/2004)': '',
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(texto_sem_rotulo(texto), esperado)

    def test_marca_so_o_que_mudou(self):
        antes, depois, integral = comparar(
            'o mandato é de cinco anos, vedada a reeleição', 'o mandato é de quatro anos'
        )
        self.assertFalse(integral)
        self.assertEqual(_marcados(antes), ['cinco', ', vedada a reeleição'])
        self.assertEqual(_marcados(depois), ['quatro'])

    def test_troca_integral_nao_marca_palavras_soltas(self):
        antes, depois, integral = comparar('dos trabalhadores;', 'contribuição de quem importa')
        self.assertTrue(integral)
        self.assertEqual(_marcados(antes) + _marcados(depois), [])

    def test_ec_90_incluiu_o_transporte(self):
        dados = mudancas_do_dispositivo(
            'art-6',
            'Art. 6º — São direitos sociais a educação, a saúde, a alimentação, o trabalho, a '
            'moradia, o transporte, o lazer, a segurança, a previdência social, a proteção à '
            'maternidade e à infância, a assistência aos desamparados, na forma desta '
            'Constituição. (Redação da EC 90/2015)',
        )
        self.assertEqual(
            [(m['origem_anterior'], m['emenda']) for m in dados['mudancas']],
            [
                ('EC 64/2010', 'EC 90/2015'),
                ('EC 26/2000', 'EC 64/2010'),
                ('Texto de 1988', 'EC 26/2000'),
            ],
        )
        acrescimos = [_marcados(m['depois']) for m in dados['mudancas']]
        self.assertEqual(acrescimos, [[', o transporte'], [', a alimentação'], [', a moradia']])

    def test_revogado_e_sem_registro(self):
        slug = next(iter(carregar_redacoes()['dispositivos']))
        dados = mudancas_do_dispositivo(slug, 'X — (Revogado pela EC n. 1/2030)')
        self.assertIsNone(dados['mudancas'][0]['depois'])
        self.assertIsNone(mudancas_do_dispositivo('preambulo', 'texto'))


class ApiRedacoes(unittest.TestCase):
    def test_remissoes_trazem_as_mudancas(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf.sqlite3'
            ingerir_dados(_payload_denso(3), banco, ano_maximo=2026)
            cliente = criar_app({'DB_PATH': banco}).test_client()
            sem = cliente.get('/api/dispositivos/art-1/remissoes').get_json()
            self.assertIsNone(sem['redacoes'])
            with patch(
                'constituicao.editorial.redacoes.carregar_redacoes', lambda: REDACOES_DE_TESTE
            ):
                com = cliente.get('/api/dispositivos/art-1/remissoes').get_json()
        self.assertEqual(com['total'], sem['total'] + 2)
        ultima, primeira = com['redacoes']['mudancas']
        self.assertTrue(primeira['troca_integral'])
        self.assertEqual(_juntar(ultima['depois']), 'A República Federativa do Brasil...')
        self.assertEqual(_marcados(ultima['depois']), ['Federativa'])
        self.assertEqual(_marcados(ultima['antes']), ['dos Estados Unidos'])


if __name__ == '__main__':
    unittest.main()
