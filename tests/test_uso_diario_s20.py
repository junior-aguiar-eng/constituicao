"""S20: compressão das respostas, menu em todas as páginas e textos fiéis ao que existe."""

from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path

from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso

GZIP = {'Accept-Encoding': 'gzip, br'}


class UsoDiarioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.banco = Path(cls._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(18), cls.banco, ano_maximo=2026)

    def setUp(self):
        self.client = criar_app({'TESTING': True, 'DB_PATH': self.banco}).test_client()

    def test_html_css_js_e_json_saem_comprimidos_com_o_mesmo_conteudo(self):
        for rota in (
            '/titulo/titulo-1',
            '/static/css/app.css',
            '/static/js/app.js',
            '/api/dispositivos/art-1-inc-iii/timeline',
        ):
            with (
                self.subTest(rota=rota),
                self.client.get(rota) as puro,
                self.client.get(rota, headers=GZIP) as comprimido,
            ):
                self.assertEqual(comprimido.status_code, 200)
                self.assertNotIn('Content-Encoding', puro.headers)
                self.assertEqual(comprimido.headers['Content-Encoding'], 'gzip')
                self.assertIn('Accept-Encoding', comprimido.headers['Vary'])
                self.assertIn('Accept-Encoding', puro.headers['Vary'])
                self.assertEqual(int(comprimido.headers['Content-Length']), len(comprimido.data))
                self.assertLess(len(comprimido.data), len(puro.data))
                self.assertEqual(gzip.decompress(comprimido.data), puro.data)

    def test_recusa_de_gzip_e_formatos_ja_comprimidos_ficam_intactos(self):
        r = self.client.get('/titulo/titulo-1', headers={'Accept-Encoding': 'gzip;q=0'})
        self.assertNotIn('Content-Encoding', r.headers)
        with self.client.get('/static/fonts/inter-latin-wght.woff2', headers=GZIP) as r:
            self.assertEqual(r.status_code, 200)
            self.assertNotIn('Content-Encoding', r.headers)

    def test_rota_privada_com_csrf_nao_e_comprimida(self):
        r = self.client.get('/entrar', headers=GZIP)
        self.assertEqual(r.status_code, 200)
        self.assertGreater(len(r.data), 1024)
        self.assertNotIn('Content-Encoding', r.headers)

    def test_revalidacao_do_cache_funciona_com_a_resposta_comprimida(self):
        with self.client.get('/static/js/app.js', headers=GZIP) as r:
            etag = r.headers['ETag']
            self.assertTrue(etag.startswith('W/'))
        with self.client.get('/static/js/app.js', headers={**GZIP, 'If-None-Match': etag}) as r2:
            self.assertEqual(r2.status_code, 304)

    def test_menu_unico_em_todas_as_paginas_com_a_atual_marcada(self):
        paginas = {
            '/': None,
            '/titulo/titulo-1': 'CF/88',
            '/julgados-historicos': 'Julgados históricos',
            '/sumulas-vinculantes': 'Súmulas',
            '/repercussao-geral': 'Repercussão Geral',
            '/hoje': 'Hoje',
            '/hoje/mensal': 'Hoje',
            '/atualizacoes': 'Atualizações',
            '/planos': 'Planos',
            '/sobre': None,
            '/entrar': None,
            '/pagina-que-nao-existe': None,
        }
        for rota, atual in paginas.items():
            with self.subTest(rota=rota):
                html = self.client.get(rota).get_data(as_text=True)
                self.assertEqual(html.count('aria-label="Navegação principal"'), 1)
                self.assertEqual(html.count('popovertarget="menu-site"'), 1)
                nav = html.split('aria-label="Navegação principal"')[1].split('</nav>')[0]
                self.assertIn('/repercussao-geral', nav)
                self.assertEqual(nav.count('aria-current="page"'), 1 if atual else 0)
                if atual:
                    self.assertIn(f'aria-current="page">{atual}</a>', nav)

    def test_textos_nao_prometem_o_que_nao_existe(self):
        self.assertNotIn('Mais procurado', self.client.get('/planos').get_data(as_text=True))
        capa = self.client.get('/').get_data(as_text=True)
        self.assertNotIn('Radar Semanal', capa)
        self.assertNotIn('Base sincronizada', capa)
        self.assertNotIn('Ver todas →', capa)
        self.assertIn(
            'Ainda não há atualizações publicadas aqui',
            self.client.get('/atualizacoes').get_data(as_text=True),
        )
        com_conta = criar_app(
            {'TESTING': True, 'DB_PATH': self.banco, 'FIREBASE_WEB_API_KEY': 'chave-de-teste'}
        ).test_client()
        self.assertIn(
            'quando ele for lançado', com_conta.get('/criar-conta').get_data(as_text=True)
        )


if __name__ == '__main__':
    unittest.main()
