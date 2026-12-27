"""Julgados históricos: lista editorial, página pública, marca no cartão e fios (ADR-0017)."""

from __future__ import annotations

import re
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path

from constituicao.consultas import fios_do_dispositivo, listar_historicos
from constituicao.db import conectar
from constituicao.editorial.conferir import (
    gerar_documento_historicos,
    listar_problemas_historicos,
)
from constituicao.editorial.historicos import carregar_historicos, marca_historica
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_essenciais_s25 import payload_com_essenciais

IMAGENS = Path(__file__).resolve().parents[1] / 'src/constituicao/static/img/museu'


def todos(dados: dict) -> list[dict]:
    return [c for s in dados['salas'] for g in s['anos'] for c in g['casos']]


class ListaHistoricosTest(unittest.TestCase):
    def test_cada_caso_tem_motivo_materia_e_caminho_ate_a_fonte(self) -> None:
        lista = carregar_historicos()
        casos = lista['casos']
        self.assertEqual(len(casos), 66)
        self.assertEqual(len({c['id'] for c in casos}), len(casos))
        self.assertEqual([c['data'] for c in casos], sorted(c['data'] for c in casos))
        for caso in casos:
            with self.subTest(caso=caso['id']):
                self.assertRegex(caso['id'], r'^[a-z0-9-]+$')
                self.assertRegex(caso['data'], r'^\d{4}-\d{2}-\d{2}$')
                self.assertLess(caso['data'][:4], lista['proposto_em'][:4])
                self.assertIn(caso['materia'], lista['materias'])
                self.assertLessEqual(set(caso['fios']), set(lista['fios']))
                for campo in ('decisao', 'motivo'):
                    self.assertRegex(caso[campo], r'^.{30,200}\.$')
                self.assertEqual('julgado' in caso, 'dispositivo' in caso)
                if 'julgado' not in caso:
                    self.assertTrue(caso['fonte'].startswith('https://portal.stf.jus.br/'))
                if 'depois' in caso:
                    self.assertRegex(
                        caso['depois']['fonte'],
                        r'^(/cf/|https://([a-z]+\.)?(stf\.jus|planalto\.gov|camara\.leg)\.br/'
                        r'|https://(portal|noticias)\.stf\.jus\.br/)',
                    )

    def test_todo_fio_tem_sequencia(self) -> None:
        lista = carregar_historicos()
        for chave in lista['fios']:
            with self.subTest(fio=chave):
                self.assertGreaterEqual(sum(chave in c['fios'] for c in lista['casos']), 3)

    def test_salas_cobrem_a_linha_do_tempo_sem_lacuna(self) -> None:
        lista = carregar_historicos()
        salas = lista['salas']
        self.assertEqual(salas[0]['de'], int(lista['casos'][0]['data'][:4]))
        self.assertEqual(salas[-1]['ate'], int(lista['casos'][-1]['data'][:4]))
        for anterior, seguinte in pairwise(salas):
            self.assertEqual(anterior['ate'] + 1, seguinte['de'])
        anos = {c['id']: int(c['data'][:4]) for c in lista['casos']}
        for sala in salas:
            with self.subTest(sala=sala['titulo']):
                self.assertTrue(sala['de'] <= anos[sala['destaque']] <= sala['ate'])
                self.assertTrue((IMAGENS / f'{sala["desenho"]}.svg').is_file())

    def test_marca_leva_ao_caso_na_pagina(self) -> None:
        self.assertEqual(marca_historica('adpf-779')['href'], '/julgados-historicos#adpf-779')
        self.assertIsNone(marca_historica('sv-11'))

    def test_documento_de_revisao_esta_atualizado(self) -> None:
        documento = Path(__file__).resolve().parents[1] / 'docs/historicos'
        documento /= 'CONFERENCIA_HISTORICOS.md'
        self.assertEqual(documento.read_text(encoding='utf-8'), gerar_documento_historicos())


class PaginaHistoricosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.banco = Path(cls.tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(payload_com_essenciais(), cls.banco, ano_maximo=2026)
        cls.cliente = criar_app({'TESTING': True, 'DB_PATH': cls.banco}).test_client()

    def _html(self, url: str) -> str:
        resp = self.cliente.get(url)
        self.assertEqual(resp.status_code, 200)
        return re.sub(r'\s+', ' ', resp.get_data(as_text=True))

    def test_filtros_combinam_e_valor_desconhecido_e_ignorado(self) -> None:
        def ids(**kwargs) -> list[str]:
            dados = listar_historicos(caminho_banco=self.banco, **kwargs)
            return [c['id'] for c in todos(dados) if c['visivel']]

        self.assertEqual(len(ids()), 66)
        self.assertEqual(len(ids(fio='nao-existe', materia='nada')), 66)
        self.assertIn('adc-19', ids(fio='mulheres'))
        self.assertNotIn('adpf-130', ids(fio='mulheres'))
        self.assertEqual(ids(q='FAMÍLIA', materia='penal'), [])
        self.assertIn('adpf-779', ids(q='legitima defesa'))
        self.assertEqual(ids(q='adi 4277'), ['adi-4277-e-adpf-132'])
        self.assertIn('adc-19', ids(q='Proteção da mulher'))

    def test_link_so_quando_o_julgado_esta_na_base(self) -> None:
        dados = listar_historicos(caminho_banco=self.banco)
        casos = {c['id']: c for c in todos(dados)}
        self.assertEqual(casos['adpf-779']['href'], '/cf/art-1-inc-iii?julgado=adpf-779')
        self.assertIsNone(casos['adpf-130']['href'])
        html = self._html('/julgados-historicos')
        self.assertIn('href="/cf/art-1-inc-iii?julgado=adpf-779"', html)
        self.assertIn('detalhe.asp?incidente=4271057', html)

    def test_pagina_filtrada_canonica_e_sitemap(self) -> None:
        html = self._html('/julgados-historicos?fio=indigenas')
        self.assertRegex(html, r'id="mu-filtro">5 julgados na visita “Povos indígenas”')
        self.assertRegex(html, r'id="adpf-130"[^>]* hidden>')
        self.assertNotRegex(html, r'id="re-1017365"[^>]* hidden>')
        self.assertRegex(html, r'rel="canonical" href="[^"?]+/julgados-historicos"')
        self.assertIn('/julgados-historicos</loc>', self._html('/sitemap.xml'))
        for origem in ('/', '/sumulas-vinculantes', '/repercussao-geral'):
            self.assertIn('href="/julgados-historicos"', self._html(origem))

    def test_visita_completa_vem_do_servidor(self) -> None:
        html = self._html('/julgados-historicos')
        self.assertEqual(html.count('class="mu-caso '), 66)
        self.assertEqual(html.count('<dt>Por que é histórico</dt>'), 66)
        self.assertNotIn('id="mu-filtro"', html)
        # A política de segurança do site recusa estilo escrito na página.
        self.assertNotRegex(html, r'<style|\sstyle=')

    def test_busca_e_escapada(self) -> None:
        html = self._html('/julgados-historicos?q=%22%3E%3Cscript%3Ealert(1)')
        self.assertNotIn('<script>alert(1)', html)
        self.assertIn('0 julgados', html)

    def test_marca_no_cartao_e_fios_nas_relacoes(self) -> None:
        html = self._html('/cf/art-1-inc-iii?julgado=adpf-779')
        self.assertIn('badge-cat historico">Histórico<', html)
        self.assertIn('href="/julgados-historicos#adpf-779"', html)
        dados = self.cliente.get('/api/dispositivos/art-1-inc-iii/remissoes').get_json()
        fio = next(f for f in dados['fios'] if f['rotulo'] == 'Proteção da mulher')
        self.assertEqual([c['caso'] for c in fio['casos'] if c['aqui']], ['ADPF 779'])
        self.assertEqual(fio['casos'][0]['caso'], 'ADC 19')
        self.assertEqual(fios_do_dispositivo('art-2', caminho_banco=self.banco), [])

    def test_conferencia_acusa_vinculo_ausente(self) -> None:
        with conectar(self.banco, somente_leitura=True) as db:
            problemas = listar_problemas_historicos(db)
        self.assertIn('adpf-130: adpf-130 não está em art-5-inc-iv', problemas)


if __name__ == '__main__':
    unittest.main()
