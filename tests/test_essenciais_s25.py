"""Testes S25 — julgados essenciais e situação do precedente."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from constituicao.consultas import listar_temas_repercussao_geral, obter_timeline_dispositivo
from constituicao.editorial import (
    MODULADO,
    ROTULOS_SITUACAO,
    SUPERADO,
    carregar_essenciais,
    carregar_situacoes,
    motivo_essencial,
    situacoes_do_julgado,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def payload_com_essenciais() -> dict:
    """Art. 1º, III, com três essenciais, um precedente superado e o acórdão que o superou."""
    dados = _payload_denso(18)
    inciso = next(i for i in dados['itens'] if i['id'] == 'item-7')

    def registro(sintese: str, titulo: str, citacao: str) -> dict:
        url = f'https://jurisprudencia.stf.jus.br/pages/search/{len(titulo)}{len(sintese)}/false'
        return {
            'texto': f'{sintese} [{titulo}, {citacao}]',
            'links': [{'texto': titulo, 'url': url, 'tipo_destino': 'espelho_do_acordao'}],
        }

    inciso['grupos'].append(
        {
            'categoria': 'Repercussão geral',
            'registros': [
                registro(
                    'A execução provisória de acórdão penal condenatório não compromete a '
                    'presunção de inocência.',
                    'ARE 964.246 RG',
                    'rel. min. Teori Zavascki, j. 10-11-2016, P, DJE de 25-11-2016, Tema 925, '
                    'com mérito julgado.',
                )
            ],
        }
    )
    inciso['grupos'].append(
        {
            'categoria': 'Controle concentrado de constitucionalidade',
            'registros': [
                registro(
                    'Surge constitucional o artigo 283 do CPP, a condicionar o início do '
                    'cumprimento da pena ao trânsito em julgado da sentença penal condenatória.',
                    'ADC 43, ADC 44 e ADC 54',
                    'rel. min. Marco Aurélio, j. 7-11-2019, P, DJE de 12-11-2020.',
                ),
                registro(
                    'A tese da legítima defesa da honra viola a dignidade da pessoa humana.',
                    'ADPF 779',
                    'rel. min. Dias Toffoli, j. 1º-8-2023, P, DJE de 6-10-2023.',
                ),
            ],
        }
    )
    return dados


class ListasEditoriaisTest(unittest.TestCase):
    def test_responsavel_e_data_da_proposta(self) -> None:
        for lista in (carregar_essenciais(), carregar_situacoes()):
            self.assertTrue(lista['responsavel'])
            self.assertRegex(lista['proposto_em'], r'^\d{4}-\d{2}-\d{2}$')
            self.assertRegex(lista['aprovado_em'], r'^\d{4}-\d{2}-\d{2}$')

    def test_cinco_a_dez_essenciais_por_dispositivo_sem_repetir(self) -> None:
        for slug, itens in carregar_essenciais()['dispositivos'].items():
            with self.subTest(dispositivo=slug):
                self.assertTrue(5 <= len(itens) <= 10)
                self.assertEqual(len({i['julgado'] for i in itens}), len(itens))
                for item in itens:
                    self.assertRegex(item['motivo'], r'^.{10,90}\.$')

    def test_essencial_nunca_esta_superado(self) -> None:
        for slug, itens in carregar_essenciais()['dispositivos'].items():
            for item in itens:
                tipos = {s['tipo'] for s in situacoes_do_julgado(item['julgado'], slug)}
                self.assertNotIn(SUPERADO, tipos, item['julgado'])

    def test_situacao_tem_tipo_nota_e_trecho(self) -> None:
        vistos = set()
        for item in carregar_situacoes()['situacoes']:
            with self.subTest(julgado=item['julgado'], tipo=item['tipo']):
                self.assertIn(item['tipo'], ROTULOS_SITUACAO)
                self.assertTrue(item['nota'].endswith('.'))
                self.assertGreaterEqual(len(item['evidencia']['trecho']), 20)
                chave = (item['julgado'], item['tipo'], tuple(item.get('dispositivos', [])))
                self.assertNotIn(chave, vistos)
                vistos.add(chave)
                # Superação sempre aponta para outro julgado; a data sozinha nunca basta.
                if item['tipo'].startswith(SUPERADO):
                    self.assertNotEqual(item['evidencia']['julgado'], item['julgado'])
                # Fora da lista de contrastes, o próprio trecho precisa indicar a mudança.
                elif item['tipo'] != MODULADO:
                    self.assertNotIn('inferida', item)

    def test_situacao_restrita_a_um_dispositivo(self) -> None:
        self.assertTrue(situacoes_do_julgado('rcl-2138', 'art-37-par-4'))
        self.assertEqual(situacoes_do_julgado('rcl-2138', 'art-102-al-c'), [])
        self.assertEqual(situacoes_do_julgado('rcl-2138'), [])
        self.assertIsNone(motivo_essencial('art-1-inc-iii', 'are-964246-rg'))


class LinhaDoTempoComEssenciaisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.banco = Path(cls.tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(payload_com_essenciais(), cls.banco, ano_maximo=2026)
        cls.cliente = criar_app({'TESTING': True, 'DB_PATH': cls.banco}).test_client()

    def _timeline(self, **kwargs) -> dict:
        return obter_timeline_dispositivo('art-1-inc-iii', caminho_banco=self.banco, **kwargs)

    def test_abre_nos_essenciais_com_motivo(self) -> None:
        dados = self._timeline(categoria='inicial', limit=1)
        self.assertEqual(dados['categoria'], 'essenciais')
        self.assertEqual(
            {j['julgado_id'] for j in dados['julgados']}, {'sv-11', 'sv-56', 'adpf-779'}
        )
        self.assertTrue(all(j['essencial'] for j in dados['julgados']))
        self.assertEqual(dados['restantes'], 0)
        self.assertEqual(dados['categorias'][0]['rotulo'], 'Essenciais (3)')
        self.assertGreater(dados['total_dispositivo'], 3)

    def test_link_direto_fora_da_selecao_abre_todos(self) -> None:
        fora = self._timeline(categoria='inicial', destaque='are-964246-rg')
        self.assertEqual(fora['categoria'], 'todas')
        self.assertIn('are-964246-rg', {j['julgado_id'] for j in fora['julgados']})
        for dentro in ('adpf-779', 'ADPF 779'):
            self.assertEqual(
                self._timeline(categoria='inicial', destaque=dentro)['categoria'], 'essenciais'
            )

    def test_sem_selecao_ou_no_artigo_completo_abre_todos(self) -> None:
        for alvo, escopo in (('art-1', 'dispositivo'), ('art-1', 'artigo')):
            dados = obter_timeline_dispositivo(
                alvo, categoria='inicial', escopo=escopo, caminho_banco=self.banco
            )
            self.assertEqual(dados['categoria'], 'todas')
            self.assertNotIn('essenciais', {c['chave'] for c in dados['categorias']})

    def test_situacao_traz_acordao_trecho_e_fonte(self) -> None:
        julgados = {j['julgado_id']: j for j in self._timeline(limit=50)['julgados']}
        (aviso,) = julgados['are-964246-rg']['situacoes']
        self.assertEqual(aviso['rotulo'], 'Superado')
        self.assertTrue(aviso['inferida'])
        self.assertEqual(aviso['titulo'], 'ADC 43, ADC 44 e ADC 54')
        self.assertEqual(aviso['julgamento'], '07/11/2019')
        self.assertEqual(aviso['href'], '/cf/art-1-inc-iii?julgado=adc-43-adc-44-e-adc-54')
        self.assertTrue(aviso['fonte_url'].startswith('https://jurisprudencia.stf.jus.br/'))
        self.assertEqual(julgados['adc-43-adc-44-e-adc-54']['situacoes'], [])

    def test_sem_o_acordao_que_comprova_o_aviso_nao_aparece(self) -> None:
        dados = payload_com_essenciais()
        inciso = next(i for i in dados['itens'] if i['id'] == 'item-7')
        inciso['grupos'].pop()
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            ingerir_dados(dados, banco, ano_maximo=2026)
            julgados = obter_timeline_dispositivo('art-1-inc-iii', limit=50, caminho_banco=banco)[
                'julgados'
            ]
        superado = next(j for j in julgados if j['julgado_id'] == 'are-964246-rg')
        self.assertEqual(superado['situacoes'], [])

    def test_html_inicial_e_indice_mostram_a_situacao(self) -> None:
        html = self.cliente.get('/cf/art-1-inc-iii').get_data(as_text=True)
        self.assertIn('Essenciais (3)', html)
        self.assertIn('Afasta a tese da legítima defesa da honra.', html)
        html = self.cliente.get('/cf/art-1-inc-iii?julgado=are-964246-rg').get_data(as_text=True)
        self.assertRegex(re.sub(r'\s+', ' ', html), r'badge-cat situacao superado">Superado<')
        temas = listar_temas_repercussao_geral('925', caminho_banco=self.banco)['temas']
        self.assertEqual(temas[0]['situacoes'][0]['tipo'], SUPERADO)
        self.assertIn('Superado', self.cliente.get('/repercussao-geral').get_data(as_text=True))

    def test_api_publica_continua_abrindo_em_todos(self) -> None:
        dados = self.cliente.get('/api/dispositivos/art-1-inc-iii/timeline').get_json()
        self.assertEqual(dados['categoria'], 'todas')


if __name__ == '__main__':
    unittest.main()
