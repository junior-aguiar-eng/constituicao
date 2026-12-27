"""Contrato da revista diária. Sem rede nem banco de produção."""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_essenciais_s25 import payload_com_essenciais


def pesquisa(q):
    filtros = q['query']['bool']['must']
    if filtros[0]['term']['base'] == 'decisoes':
        return {'documentos': [{'titulo': 'ADI 9000', 'externo_seq_objeto_incidente': 90}]}
    n = 1241 if len(filtros) == 1 else filtros[1]['term']['volume_informativo']
    return {
        'documentos': [
            {
                'id': str(n),
                'titulo': 'ADI 9000',
                'volume_informativo': n,
                'titulo_noticia': 'Proteção dos dados pessoais',
                'resumo_noticia': 'Um resumo <seguro> & fiel.',
                'ramo_noticia': ['Constitucional'],
                'julgamento_data': '2026-11-30',
                'informativo_url': f'https://www.stf.jus.br/arquivo/cms/informativoSTF/anexo/Informativo_PDF/Informativo_stf_{n}.pdf',
            }
        ]
    }


def votacao(chave, numero):
    if chave == 'oi':
        return [{'objetoIncidente': {'id': numero + 1}}]
    s = {
        'colegiado': {'descricao': 'Plenário'},
        'dataPrevistaInicio': '18/12/2026',
        'dataPrevistaFim': '05/02/2027',
        'dataInicio': '18/12/2026',
        'dataFim': '',
    }
    return [
        {
            'objetoIncidente': {
                'id': numero,
                'principal': numero - 1,
                'identificacao': 'ADI 9000 ED',
            },
            'listasJulgamento': [{'id': 66, 'sessao': s}],
        }
    ]


class RevistaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        banco = self.root / 'cf-stf.sqlite3'
        ingerir_dados(payload_com_essenciais(), banco, ano_maximo=2026)
        self.cli = criar_app(
            {'TESTING': True, 'DB_PATH': banco, 'HOJE_DIR': self.root}
        ).test_client()
        self.dia = date(2026, 12, 27)

    def test_sem_rede_ou_arquivo(self):
        self.assertIn('/hoje', self.cli.get('/').text)
        self.assertIn('/hoje', self.cli.get('/sitemap.xml').text)
        self.assertIn('Hoje na Constituição', self.cli.get('/hoje').text)
        self.assertIn('Leitura do dia', self.cli.get('/hoje').text)
        self.assertEqual(self.cli.get('/hoje/1241.pdf').status_code, 404)

    def test_coleta_e_rotas(self):
        from constituicao.hoje.coleta import atualizar

        atualizar(self.root, self.dia, pesquisa, votacao)
        with patch('constituicao.hoje.pagina.hoje_brasilia', return_value=self.dia):
            r = self.cli.get('/hoje')
            self.assertEqual(r.status_code, 200)
            self.assertIn('ADI 9000 ED', r.text)
            self.assertIn('05/02/2027', r.text)
            self.assertIn('Um resumo &lt;seguro&gt; &amp; fiel.', r.text)
            self.assertIn('Proteção dos dados', self.cli.get('/hoje/mensal').text)
            pdf = self.cli.get('/hoje/1241.pdf')
            self.assertTrue(pdf.data.startswith(b'%PDF'))
            self.assertIn('attachment', pdf.headers['Content-Disposition'])
        with patch(
            'constituicao.hoje.pagina.hoje_brasilia', return_value=self.dia + timedelta(days=3)
        ):
            self.assertNotIn('ADI 9000 ED', self.cli.get('/hoje').text)

    def test_preserva_coleta_e_rejeita_link_estranho(self):
        from constituicao.hoje.coleta import atualizar

        def ruim(q):
            res = pesquisa(q)
            res['documentos'][0]['informativo_url'] = 'https://site-invalido.example/teste'
            return res

        atualizar(self.root, self.dia, pesquisa, votacao)
        original = (self.root / 'informativos.json').read_bytes()
        self.assertTrue(atualizar(self.root, self.dia, ruim, votacao))
        self.assertEqual(original, (self.root / 'informativos.json').read_bytes())
        self.assertNotIn('site-invalido', self.cli.get('/hoje').text)

    def test_rotacao_e_calendario(self):
        from constituicao.hoje.pagina import calendario, leitura

        with patch('constituicao.hoje.pagina.hoje_brasilia', return_value=self.dia):
            meses = calendario(self.dia, [{'inicio': '2026-12-18', 'fim': '2027-02-05'}])
        self.assertEqual([len(m['marcados']) for m in meses], [14, 31, 5])
        pool = [{'slug': 'um'}, {'slug': 'dois'}]
        self.assertNotEqual(leitura(pool, self.dia), leitura(pool, self.dia + timedelta(days=1)))

    def test_falha_parcial_nao_perde_monitoramento_nem_simula_confirmacao(self):
        from constituicao.hoje import carregar
        from constituicao.hoje.coleta import atualizar

        atualizar(self.root, self.dia, pesquisa, votacao)

        def parcial(chave, numero):
            if numero == 91:
                raise TimeoutError
            return votacao(chave, numero)

        seguinte = self.dia + timedelta(days=1)
        self.assertIn('sessoes', atualizar(self.root, seguinte, pesquisa, parcial))
        dados = carregar(self.root, 'sessoes')
        self.assertFalse(any(s['incidente'] == 91 for s in dados['itens']))
        self.assertIn(91, dados['pendentes'])

        def vazia(q):
            if q['query']['bool']['must'][0]['term']['base'] == 'decisoes':
                return {'documentos': []}
            return pesquisa(q)

        atualizar(self.root, seguinte, vazia, votacao)
        self.assertTrue(any(s['incidente'] == 91 for s in carregar(self.root, 'sessoes')['itens']))

    def test_nao_regredir_ou_substituir_uma_edicao_por_recorte_incompleto(self):
        from constituicao.hoje.coleta import atualizar

        def completa(q):
            r = pesquisa(q)
            if 'volume_informativo' in r['documentos'][0]:
                r['documentos'].append(dict(r['documentos'][0], id='outro', titulo='RE 1'))
            return r

        atualizar(self.root, self.dia, completa, votacao)
        self.assertIn('informativos', atualizar(self.root, self.dia, pesquisa, votacao))
        self.assertIn('RE 1', self.cli.get('/hoje').text)

    def test_mesma_data_inicial_com_terminos_diferentes(self):
        from constituicao.hoje.coleta import atualizar

        def diferentes(chave, numero):
            itens = votacao(chave, numero)
            if chave == 'sessaoVirtual' and numero == 91:
                itens[0]['listasJulgamento'][0]['sessao']['dataPrevistaFim'] = '28/12/2026'
            return itens

        atualizar(self.root, self.dia, pesquisa, diferentes)
        with patch('constituicao.hoje.pagina.hoje_brasilia', return_value=self.dia):
            html = self.cli.get('/hoje').text.split('class="notaDia"')[1].split('</aside>')[0]
            for fim in ['05/02/2027', '28/12/2026']:
                self.assertIn(fim, html)

    def test_nuvem_condiciona_envio_e_reaproveita_ultima_edicao(self):
        from unittest.mock import Mock

        from google.api_core.exceptions import NotFound

        from constituicao.hoje.nuvem import Leitor, publicar

        blob = Mock()
        blob.reload.side_effect = NotFound('primeiro ciclo')

        def coletar(pasta, dia):
            from constituicao.hoje.coleta import atualizar

            return atualizar(pasta, dia, pesquisa, votacao)

        self.assertFalse(publicar(blob, self.dia, coletar))
        chamada = blob.upload_from_string.call_args
        self.assertEqual(chamada.kwargs['if_generation_match'], 0)
        blob.reload.side_effect = None
        blob.generation = 35
        blob.download_as_bytes.return_value = chamada.args[0]
        self.assertFalse(publicar(blob, self.dia, coletar))
        self.assertEqual(blob.upload_from_string.call_args.kwargs['if_generation_match'], 35)
        leitor = Leitor(lambda: blob)
        self.assertEqual(leitor.ler()['informativos']['itens'][0]['numero'], 1241)
        with patch('constituicao.hoje.nuvem.monotonic', return_value=10**12):
            blob.download_as_bytes.side_effect = TimeoutError()
            self.assertEqual(leitor.ler()['informativos']['itens'][0]['numero'], 1241)

    def test_nuvem_nao_publica_estreia_vazia(self):
        from unittest.mock import Mock

        from google.api_core.exceptions import NotFound

        from constituicao.hoje.nuvem import publicar

        blob = Mock()
        blob.reload.side_effect = NotFound('ausente')
        with self.assertRaises(ValueError):
            publicar(blob, self.dia, lambda p, d: ['sessoes', 'informativos'])
        blob.upload_from_string.assert_not_called()

    def test_semana_e_mes_reutilizam_fichas_sem_repetir_processos(self):
        from constituicao.hoje.coleta import atualizar

        def juntos(q):
            r = pesquisa(q)
            nota = r['documentos'][0]
            if 'volume_informativo' in nota:
                nota.update(
                    documental_legislacao_citada_texto='CF/1988: art. 1º', is_repercussao_geral=True
                )
                r['documentos'].append(dict(nota, id='outro', titulo='ARE 88'))
            return r

        atualizar(self.root, self.dia, juntos, votacao)
        html = self.cli.get('/hoje').text
        self.assertIn('A Semana Constitucional', html)
        self.assertIn('ADI 9000 · ARE 88', html)
        self.assertIn('/cf/art-1"', html)
        self.assertEqual(html.count('class="semana-chamada"'), 1)
        self.assertIn('Repercussão geral', html)
        mensal = self.cli.get('/hoje/mensal').text
        self.assertEqual(mensal.count('class="jornal catalogo mensal"'), 1)
        self.assertIn('Retrospectiva', mensal)
        self.assertEqual(self.cli.get('/hoje?semana=2024-02-33').status_code, 404)
        self.assertEqual(self.cli.get('/hoje/mensal?mes=2099-01').status_code, 404)

    def test_recupera_ficha_e_pdf_de_semana_que_saiu_da_estante(self):
        from constituicao.hoje.coleta import atualizar

        chamadas = []

        def fonte(ultima):
            def consultar(q):
                chamadas.append(q)
                resposta = pesquisa(q)
                item = resposta['documentos'][0]
                if 'volume_informativo' in item:
                    if q['size'] == 1:
                        item['volume_informativo'] = ultima
                    n = item['volume_informativo']
                    item['titulo'] = f'ADI {n}'
                    item['titulo_noticia'] = f'Direito à educação em {n}'
                return resposta

            return consultar

        atualizar(self.root, self.dia, fonte(1241), votacao)
        atualizar(self.root, date(2027, 2, 4), fonte(1242), votacao)
        self.assertEqual(len(chamadas), 10)
        with patch('constituicao.hoje.pagina.hoje_brasilia', return_value=date(2027, 2, 4)):
            atual = self.cli.get('/hoje').text
            self.assertNotIn('data-ed="1239"', atual)
            self.assertNotIn('Direito à educação em 1239', atual)
            antiga = self.cli.get('/hoje?semana=2026-11-30').text
            self.assertIn('Direito à educação em 1239', antiga)
            self.assertIn('data-n="1239"', antiga)
            self.assertEqual(self.cli.get('/hoje/1239.pdf').mimetype, 'application/pdf')
            self.assertIn(
                'Direito à educação em 1239', self.cli.get('/hoje/mensal?mes=2026-12').text
            )
            self.assertNotIn('Direito à educação em 1239', self.cli.get('/hoje/mensal').text)
