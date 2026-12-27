"""Constituições do Brasil: lista editorial, contagem de 1969 e página pública (ADR-0019)."""

from __future__ import annotations

import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from constituicao.consultas import listar_constituicoes
from constituicao.editorial.conferir import gerar_documento_constituicoes
from constituicao.editorial.constituicoes import carregar_constituicoes
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_essenciais_s25 import payload_com_essenciais

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / 'src/constituicao/static'
CARTAS = [1824, 1891, 1934, 1937, 1946, 1967]
TODAS = [*CARTAS, 1969, 1988]


class ListaConstituicoesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lista = carregar_constituicoes()

    def test_cada_carta_tem_texto_fonte_oficial_e_ilustracao(self) -> None:
        self.assertEqual([c['ano'] for c in self.lista['cartas']], CARTAS)
        for carta in self.lista['cartas']:
            with self.subTest(carta=carta['ano']):
                self.assertIn(str(carta['ano']), carta['origem'])
                self.assertEqual(len(carta['marcas']), 4)
                self.assertTrue(carta['planalto'].startswith('https://www.planalto.gov.br/'))
                # A Câmara não publica a Carta de 1937 no endereço dos demais textos.
                self.assertEqual('camara' in carta, carta['ano'] != 1937)
                self.assertTrue((ESTATICOS / f'img/constituicoes/{carta["ano"]}.svg').is_file())

    def test_comparacao_cobre_todas_as_cartas_com_artigo(self) -> None:
        self.assertEqual(len(self.lista['temas']), 10)
        for tema in self.lista['temas']:
            with self.subTest(tema=tema['titulo']):
                self.assertEqual([c['ano'] for c in tema['cartas']], TODAS)
                self.assertTrue(all(c['texto'] and c['artigos'] for c in tema['cartas']))

    def test_treino_tem_resposta_entre_as_opcoes(self) -> None:
        for item in self.lista['treino']:
            with self.subTest(trecho=item['trecho'][:40]):
                self.assertIn(item['resposta'], item['opcoes'])
                self.assertLessEqual(set(item['opcoes']), set(TODAS))
                self.assertEqual(len(set(item['opcoes'])), 4)

    def test_filme_usa_todas_as_falas_e_termina_em_1988(self) -> None:
        falas = [c['fala'] for c in self.lista['filme'] if 'fala' in c]
        self.assertEqual(sorted(falas), sorted(self.lista['falas']))
        self.assertEqual(self.lista['filme'][-1]['numero'], '1988')
        for chave, fala in self.lista['falas'].items():
            with self.subTest(fala=chave):
                self.assertTrue((ESTATICOS / f'audio/constituicoes/{chave}.mp3').is_file())
                tempos = [x['em'] for x in fala['legendas']]
                self.assertEqual(tempos, sorted(tempos))
                self.assertEqual(tempos[0], 0)
                self.assertLess(tempos[-1], fala['duracao'])

    def test_duracao_nas_duas_contagens(self) -> None:
        def faixa(hoje: date) -> dict[int, dict[int, int]]:
            return {f['ano']: f['duracoes'] for f in listar_constituicoes(hoje=hoje)['faixa']}

        antes, depois = faixa(date(2027, 10, 4)), faixa(date(2027, 10, 5))
        self.assertEqual(antes[1824], {7: 67, 8: 67})
        self.assertEqual(antes[1967], {7: 22, 8: 3})
        self.assertEqual(antes[1969], {8: 19})
        self.assertEqual((antes[1988][7], depois[1988][7]), (38, 39))
        self.assertEqual(list(antes), TODAS)

    def test_documento_de_revisao_esta_atualizado(self) -> None:
        documento = RAIZ / 'docs/constituicoes/CONFERENCIA_CONSTITUICOES.md'
        self.assertEqual(documento.read_text(encoding='utf-8'), gerar_documento_constituicoes())


class PaginaConstituicoesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        banco = Path(cls.tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(payload_com_essenciais(), banco, ano_maximo=2026)
        cls.cliente = criar_app({'TESTING': True, 'DB_PATH': banco}).test_client()

    def _html(self, url: str) -> str:
        resp = self.cliente.get(url)
        self.assertEqual(resp.status_code, 200)
        return re.sub(r'\s+', ' ', resp.get_data(as_text=True))

    def test_conteudo_vem_do_servidor_sem_estilo_na_pagina(self) -> None:
        html = self._html('/constituicoes-do-brasil')
        for ano in TODAS:
            self.assertEqual(html.count(f' id="c{ano}"'), 1)
        self.assertEqual(html.count('class="ct-tema"'), 10)
        self.assertEqual(html.count('class="ct-questao"'), 7)
        self.assertEqual(html.count('<audio '), 4)
        self.assertIn('Arquivo da Câmara dos Deputados', html)
        # A política de segurança do site recusa estilo escrito na página.
        self.assertNotRegex(html, r'<style|\sstyle=')

    def test_entradas_canonica_e_sitemap(self) -> None:
        html = self._html('/constituicoes-do-brasil')
        self.assertRegex(html, r'rel="canonical" href="[^"?]+/constituicoes-do-brasil"')
        self.assertIn('/constituicoes-do-brasil</loc>', self._html('/sitemap.xml'))
        for origem in ('/', '/sumulas-vinculantes', '/repercussao-geral'):
            self.assertIn('href="/constituicoes-do-brasil"', self._html(origem))
        self.assertIn(
            '<a href="/constituicoes-do-brasil" aria-current="page">Constituições</a>',
            self._html('/constituicoes-do-brasil'),
        )
        self.assertIn('class="capa-exposicao capa-exposicao-cartas"', self._html('/'))

    def test_audio_aceita_leitura_por_partes(self) -> None:
        resp = self.cliente.get(
            '/static/audio/constituicoes/aurora.mp3', headers={'Range': 'bytes=0-99'}
        )
        self.assertEqual((resp.status_code, resp.mimetype), (206, 'audio/mpeg'))
        self.assertEqual(len(resp.get_data()), 100)
        resp.close()


if __name__ == '__main__':
    unittest.main()
