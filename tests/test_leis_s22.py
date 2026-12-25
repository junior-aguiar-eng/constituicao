"""Testes S22/S24 — leis que regulamentam a Constituição, vínculos e API."""

from __future__ import annotations

import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from constituicao.ingestao import ingerir_dados
from constituicao.leis import IDS_LEIS, carregar_leis, leis_do_dispositivo, obter_lei
from constituicao.web import criar_app
from test_consultas import _payload_denso

TOTAL_ARTIGOS = {
    'lei-4717': 22,
    'lei-9507': 23,
    'lei-9868': 39,
    'lei-9882': 14,
    'lei-11417': 11,
    'lei-12016': 29,
    'lei-12562': 13,
    'lei-13300': 15,
}


def _artigo(id_lei: str, numero: str) -> dict:
    return next(a for a in obter_lei(id_lei)['artigos'] if a['numero'] == numero)


def _parte(id_lei: str, numero: str, rotulo: str) -> dict:
    return next(p for p in _artigo(id_lei, numero)['partes'] if p['rotulo'] == rotulo)


class DadosDasLeisTest(unittest.TestCase):
    def test_lista_fechada_com_as_oito_leis_completas(self) -> None:
        self.assertEqual(set(IDS_LEIS), set(TOTAL_ARTIGOS))
        for id_lei, total in TOTAL_ARTIGOS.items():
            with self.subTest(lei=id_lei):
                numeros = [a['numero'] for a in obter_lei(id_lei)['artigos']]
                self.assertEqual(len(numeros), total)
                self.assertEqual(len(set(numeros)), total)
                inteiros = [int(n) for n in numeros if n.isdigit()]
                self.assertEqual(inteiros, list(range(1, len(inteiros) + 1)))

    def test_cada_artigo_tem_texto_ou_veto_e_data_de_conferencia(self) -> None:
        for lei in carregar_leis().values():
            self.assertTrue(lei['fonte'].startswith('https://www.planalto.gov.br/'))
            self.assertTrue(lei['segunda_fonte'].startswith('https://normas.leg.br/'))
            for artigo in lei['artigos']:
                with self.subTest(lei=lei['id'], artigo=artigo['numero']):
                    date.fromisoformat(artigo['conferido_em'])
                    self.assertEqual(artigo['partes'][0]['tipo'], 'caput')
                    for parte in artigo['partes']:
                        self.assertNotEqual(bool(parte['texto']), bool(parte.get('vetado')))
                        # Sobras de marcação da fonte ou nota de alteração presa ao texto
                        self.assertIsNone(
                            re.search(r'[⟦⟧]|\(Vide|\(Inclu|\(Reda|VETADO|\s{2}', parte['texto'])
                        )

    def test_vinculos_apontam_para_artigos_existentes(self) -> None:
        for lei in carregar_leis().values():
            numeros = {a['numero'] for a in lei['artigos']}
            for vinculo in lei['vinculos']:
                with self.subTest(lei=lei['id'], dispositivo=vinculo['dispositivo']):
                    self.assertTrue(vinculo['artigos'])
                    self.assertLessEqual(set(vinculo['artigos']), numeros)

    def test_decisoes_do_stf_sobre_a_lei_do_mandado_de_seguranca(self) -> None:
        inconstitucionais = {
            (a['numero'], p['rotulo'])
            for lei in carregar_leis().values()
            for a in lei['artigos']
            for p in a['partes']
            if p.get('decisao', {}).get('situacao') == 'inconstitucional'
        }
        self.assertEqual(inconstitucionais, {('7', '§ 2º'), ('22', '§ 2º')})
        for numero, rotulo in (('1', '§ 2º'), ('7', 'III'), ('23', 'Art. 23'), ('25', 'Art. 25')):
            with self.subTest(artigo=numero):
                decisao = _parte('lei-12016', numero, rotulo)['decisao']
                self.assertEqual(
                    (decisao['titulo'], decisao['situacao']), ('ADI 4.296', 'constitucional')
                )

    def test_alteracoes_guardam_a_redacao_anterior(self) -> None:
        caput = _parte('lei-12016', '16', 'Art. 16')
        self.assertIn('13.676', caput['alteracao'])
        self.assertIn('do mérito ou do pedido liminar', caput['texto'])
        self.assertNotIn('pedido liminar', caput['redacao_anterior'])
        self.assertIn('12.063', _parte('lei-9868', '12-A', 'Art. 12-A')['alteracao'])

    def test_rol_antigo_da_adc_traz_aviso(self) -> None:
        self.assertIn('EC 45/2004', _artigo('lei-9868', '13')['observacao'])


class VinculosTest(unittest.TestCase):
    def _ids(self, slug: str) -> set[str]:
        return {lei['id'] for lei in leis_do_dispositivo(slug)}

    def test_dispositivo_recebe_so_as_leis_ligadas_a_ele(self) -> None:
        self.assertEqual(self._ids('art-102-par-1'), {'lei-9882'})
        self.assertEqual(self._ids('art-5-inc-lxix'), {'lei-12016'})
        self.assertEqual(self._ids('art-36-inc-iii'), {'lei-12562'})
        self.assertEqual(self._ids('art-1'), set())

    def test_caput_reune_as_leis_das_partes_sem_misturar_artigos(self) -> None:
        self.assertEqual(
            self._ids('art-5'),
            {'lei-12016', 'lei-13300', 'lei-9507', 'lei-4717'},
        )
        self.assertEqual(self._ids('art-103'), {'lei-9868', 'lei-9882'})
        self.assertEqual(self._ids('art-103-a'), {'lei-11417'})
        self.assertEqual(self._ids('art-10'), set())

    def test_artigos_ligados_seguem_a_ordem_da_lei(self) -> None:
        ado = leis_do_dispositivo('art-103-par-2')[0]
        self.assertEqual(ado['artigos'], [f'12-{letra}' for letra in 'ABCDEFGH'])
        self.assertEqual(ado['ligada_a'], ['art. 103, § 2º'])


class ApiLeisTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        banco = Path(tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(2), banco, ano_maximo=2026)
        self.client = criar_app({'TESTING': True, 'DB_PATH': banco}).test_client()

    def test_lei_inteira_e_lei_fora_da_lista(self) -> None:
        r = self.client.get('/api/leis/lei-9882')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()['artigos']), 14)
        self.assertEqual(self.client.get('/api/leis/lei-8112').status_code, 404)

    def test_remissoes_trazem_as_leis_do_dispositivo(self) -> None:
        dados = self.client.get('/api/dispositivos/art-1/remissoes').get_json()
        self.assertEqual(dados['leis'], [])


if __name__ == '__main__':
    unittest.main()
