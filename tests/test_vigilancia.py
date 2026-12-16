"""Testes da Camada 1 da Vigilância determinística do STF (E3)."""

from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from constituicao.db import conectar
from constituicao.ingestao import ingerir_dados
from constituicao.vigilancia import (
    TransporteSTFError,
    detectar_desdobramentos,
    executar_diff_oficial,
    executar_radar_processos,
    executar_sentinela_stf,
    extrair_referencias_cf,
    resolver_dispositivo_cf,
)
from constituicao.vigilancia.__main__ import main
from test_ingestao import _payload_sintetico

RAIZ = Path(__file__).resolve().parents[1]
BANCO_LOCAL = RAIZ / 'instance' / 'cf-stf.sqlite3'


def _payload_para_vigilancia() -> dict:
    """Base sintética enriquecida com alínea achatada, parágrafo único e ADI MC."""
    dados = _payload_sintetico()
    dados['itens'].extend(
        [
            {
                'id': 'item-10',
                'pai': 'item-4',
                'texto': 'Parágrafo único — Todo o poder emana do povo...',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-189',
                'pai': 'item-3',
                'texto': 'Art. 12 — São brasileiros:',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-190',
                'pai': 'item-189',
                'texto': 'I — natos:',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-193',
                'pai': 'item-189',
                'texto': 'c) os nascidos no estrangeiro de pai brasileiro...',
                'links': [],
                'grupos': [],
            },
        ]
    )
    # Adiciona uma ADI em medida cautelar no Art. 1º (item-4) para testar radar MC -> mérito
    dados['itens'][2]['grupos'] = [
        {
            'categoria': 'Controle concentrado de constitucionalidade',
            'registros': [
                {
                    'texto': (
                        'Pacto federativo e exoneração tributária de ICMS. '
                        '[ADI 1.247 MC, rel. min. Celso de Mello, j. 17-8-1995, P, DJ de 8-9-1995.]'
                    ),
                    'links': [],
                }
            ],
        }
    ]
    return dados


class ParserEResolucaoCFTest(unittest.TestCase):
    def test_parser_bloco_multilinha_real_api_stf_extrai_multiplas_referencias(self):
        blocos_reais = [
            (
                'LEG-FED   CF        ANO-1988\r\n'
                '          ART-00037 INC-00001 INC-00009 ART-00102\r\n'
                '          INC-00003 LET-A  \r\n'
                '                CF-1988 CONSTITUIÇÃO FEDERAL\r\n'
            ),
            ('LEG-FED   LEI-008745       ANO-1993\r\n          ART-00002 INC-00001\r\n'),
        ]
        refs = extrair_referencias_cf(blocos_reais)
        self.assertEqual(
            [(r.adct, r.artigo, r.paragrafo, r.inciso, r.alinea) for r in refs],
            [
                (False, '37', None, 'I', None),
                (False, '37', None, 'IX', None),
                (False, '102', None, 'III', 'a'),
            ],
        )

    def test_parser_e_resolucao_inciso_alinea_paragrafo_e_fallback(self):
        refs = extrair_referencias_cf(
            [
                'CF-1988 ART-00001 INC-00003',
                'CF-1988 ART-00001 PAR-UNICO',
                'CF-1988 ART-00012 INC-00001 LET-C',
                'CF-1988 ADCT ART-00001',
                'CF-1988 ART-00001',
                'CF-1988 ART-00001 INC-00099',
                'CP-1940 ART-00121',
            ]
        )
        self.assertEqual(len(refs), 6)
        self.assertEqual(refs[0].inciso, 'III')
        self.assertEqual(refs[1].paragrafo, 'unico')
        self.assertEqual((refs[2].artigo, refs[2].inciso, refs[2].alinea), ('12', 'I', 'c'))
        self.assertTrue(refs[3].adct)

        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            ingerir_dados(_payload_para_vigilancia(), banco, ano_maximo=2026)

            with conectar(banco, somente_leitura=True) as db:
                # Art. 1º, III exato
                self.assertEqual(resolver_dispositivo_cf(db, refs[0]), ('item-7', False))
                # Parágrafo único exato
                self.assertEqual(resolver_dispositivo_cf(db, refs[1]), ('item-10', False))
                # Alínea c sob Inciso I achatado no Art. 12
                self.assertEqual(resolver_dispositivo_cf(db, refs[2]), ('item-193', False))
                # ADCT Art. 1º exato
                self.assertEqual(resolver_dispositivo_cf(db, refs[3]), ('item-2106', False))
                # Somente Art. 1º (possui filhos) -> precisa_granularidade=True
                self.assertEqual(resolver_dispositivo_cf(db, refs[4]), ('item-4', True))
                # Inciso inexistente -> fallback para Art. 1º com precisa_granularidade=True
                self.assertEqual(resolver_dispositivo_cf(db, refs[5]), ('item-4', True))


class SentinelaDiffERadarTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        self.dados_base = _payload_para_vigilancia()
        ingerir_dados(self.dados_base, self.banco, ano_maximo=2026)

    def tearDown(self):
        self._tmp.cleanup()

    def _contar_publicados(self) -> tuple[int, int]:
        with conectar(self.banco, somente_leitura=True) as db:
            j = int(db.execute('SELECT COUNT(*) FROM julgados').fetchone()[0])
            v = int(db.execute('SELECT COUNT(*) FROM vinculos').fetchone()[0])
        return j, v

    def test_sentinela_lote_novo_repetido_parcial_e_indisponivel(self):
        antes_pub = self._contar_publicados()

        # 1. Lote novo: 1 ADI (Art. 1º, III), 1 HC sem CF-1988, 1 RE Turma (Art. 12, I, c)
        def transporte_ok(payload: dict) -> dict:
            self.assertEqual(payload['from'], 0)
            return {
                'hits': {
                    'total': {'value': 3},
                    'hits': [
                        {
                            '_source': {
                                'id': 'sjur900001',
                                'titulo': 'ADI 7.999',
                                'classe': 'ADI',
                                'numero': '7999',
                                'orgao_julgador': 'Tribunal Pleno',
                                'relator': 'Min. Edson Fachin',
                                'julgamento_data': '2026-10-05',
                                'publicacao_data': '2026-10-12',
                                'ementa': 'Ação direta sobre dignidade humana.',
                                'legislacao_citada_texto': 'CF-1988 ART-00001 INC-00003',
                            }
                        },
                        {
                            '_source': {
                                'id': 'sjur900002',
                                'titulo': 'HC 999.001',
                                'classe': 'HC',
                                'numero': '999001',
                                'orgao_julgador': '1ª Turma',
                                'julgamento_data': '2026-10-06',
                                'publicacao_data': '2026-10-13',
                                'ementa': 'Matéria puramente infraconstitucional.',
                                'legislacao_citada_texto': 'CP-1940 ART-00121',
                            }
                        },
                        {
                            '_source': {
                                'id': 'sjur900003',
                                'titulo': 'RE 1.999.100',
                                'classe': 'RE',
                                'numero': '1999100',
                                'orgao_julgador': '2ª Turma',
                                'julgamento_data': '2026-10-07',
                                'publicacao_data': '2026-10-15',
                                'ementa': 'Nacionalidade originária.',
                                'legislacao_citada_texto': 'CF-1988 ART-00012 INC-00001 LET-C',
                            }
                        },
                    ],
                }
            }

        res1, _docs1 = executar_sentinela_stf(self.banco, transporte=transporte_ok)
        self.assertEqual(res1.estado, 'ok')
        self.assertEqual(res1.coletados, 3)
        self.assertEqual(res1.novos, 2)
        self.assertEqual(res1.cursor_novo, '2026-10-15')

        # Marca 1 candidato como rejeitado para provar que reexecução não o reabre
        with conectar(self.banco, escrita=True) as db:
            db.execute(
                "UPDATE vigilancia_candidatos SET estado = 'rejeitado' "
                "WHERE processo_chave = 're-1999100'"
            )

        # 2. Lote repetido -> 0 novos e preservação do estado rejeitado
        res2, _docs2 = executar_sentinela_stf(self.banco, transporte=transporte_ok)
        self.assertEqual(res2.estado, 'ok')
        self.assertEqual(res2.novos, 0)
        self.assertEqual(res2.ignorados_existentes, 2)

        with conectar(self.banco, somente_leitura=True) as db:
            estado_rej = db.execute(
                "SELECT estado FROM vigilancia_candidatos WHERE processo_chave = 're-1999100'"
            ).fetchone()['estado']
            self.assertEqual(estado_rej, 'rejeitado')

        # 3. Lote parcial (página 1 ok, página 2 falha) -> preserva pág. 1 e CLI retorna código 2
        def transporte_parcial(payload: dict) -> dict:
            if payload['from'] == 0:
                return {
                    'total': 50,
                    'documentos': [
                        {
                            'id': 'sjur900010',
                            'titulo': 'ADPF 1.234',
                            'classe': 'ADPF',
                            'numero': '1234',
                            'orgao_julgador': 'Plenário',
                            'julgamento_data': '2026-11-01',
                            'publicacao_data': '2026-11-10',
                            'ementa': 'Arguição de descumprimento sobre soberania.',
                            'legislacao_citada_texto': 'CF-1988 ART-00001',
                        }
                    ],
                }
            raise TransporteSTFError('Timeout na página 2')

        buf = io.StringIO()
        with redirect_stdout(buf):
            cod_parcial = main(
                [
                    '--fonte',
                    'sentinela',
                    '--db',
                    str(self.banco),
                    '--tamanho-pagina',
                    '1',
                    '--max-paginas',
                    '2',
                    '--json',
                ],
                transporte=transporte_parcial,
            )
        self.assertEqual(cod_parcial, 2)
        payload_parcial = json.loads(buf.getvalue())
        res_parc = payload_parcial['resultados'][0]
        self.assertEqual(res_parc['estado'], 'parcial')
        self.assertEqual(res_parc['novos'], 1)
        self.assertIn('Timeout na página 2', res_parc['erro'] or '')
        self.assertEqual(res_parc['cursor_novo'], '2026-11-10')

        # Verifica fallback precisa_granularidade=1 no Art. 1º
        with conectar(self.banco, somente_leitura=True) as db:
            adpf = db.execute(
                'SELECT dispositivo_id_sugerido, precisa_granularidade, prioridade '
                "FROM vigilancia_candidatos WHERE processo_chave = 'adpf-1234'"
            ).fetchone()
            self.assertEqual(adpf['dispositivo_id_sugerido'], 'item-4')
            self.assertEqual(adpf['precisa_granularidade'], 1)
            self.assertEqual(adpf['prioridade'], 'alta')

        # 4. Transporte indisponível -> erro registrado, cursor preservado e CLI retorna código 1
        def transporte_fora(_payload: dict) -> dict:
            raise TransporteSTFError('Serviço STF temporariamente indisponível')

        buf_err = io.StringIO()
        with redirect_stdout(buf_err):
            cod_erro = main(
                ['--fonte', 'sentinela', '--db', str(self.banco), '--json'],
                transporte=transporte_fora,
            )
        self.assertEqual(cod_erro, 1)
        payload_erro = json.loads(buf_err.getvalue())
        self.assertEqual(payload_erro['resultados'][0]['estado'], 'erro')
        self.assertEqual(payload_erro['resultados'][0]['cursor_novo'], '2026-11-10')

        # Garantia inviolável: nenhum registro publicado foi tocado
        self.assertEqual(self._contar_publicados(), antes_pub)

    def test_diff_oficial_sem_sobrescrever_vinculos(self):
        antes_pub = self._contar_publicados()

        # Captura idêntica -> 0 alterados, 0 novos
        res_igual = executar_diff_oficial(self.dados_base, self.banco, ano_maximo=2026)
        self.assertEqual(res_igual.estado, 'ok')
        self.assertEqual(res_igual.coletados, 0)
        self.assertEqual(res_igual.novos, 0)

        # Captura nova adiciona ADI 8.001 no item-7 e altera texto do item-4
        captura_nova = copy.deepcopy(self.dados_base)
        captura_nova['itens'][2]['texto'] = 'Art. 1º — Redação atualizada na captura oficial.'
        captura_nova['itens'][3]['grupos'][1]['registros'].append(
            {
                'texto': (
                    'Novo precedente acrescentado pelo STF na página oficial. '
                    '[ADI 8.001, rel. min. Cármen Lúcia, j. 10-11-2026, P, DJE de 20-11-2026.]'
                ),
                'links': [],
            }
        )

        res_diff = executar_diff_oficial(captura_nova, self.banco, ano_maximo=2026)
        self.assertEqual(res_diff.estado, 'ok')
        self.assertEqual(res_diff.coletados, 2)
        self.assertEqual(res_diff.novos, 2)

        # Reexecutar mesmo diff é 100% idempotente
        res_diff2 = executar_diff_oficial(captura_nova, self.banco, ano_maximo=2026)
        self.assertEqual(res_diff2.novos, 0)

        # Nenhum vínculo publicado foi modificado
        self.assertEqual(self._contar_publicados(), antes_pub)

    def test_radar_detecta_merito_apos_mc_tese_rg_e_embargos_modulacao(self):
        antes_pub = self._contar_publicados()
        docs_recentes = [
            # Mérito sobre ADI 1.247 MC (catalogada em item-4)
            {
                'id': 'sjur910001',
                'titulo': 'ADI 1.247',
                'classe': 'ADI',
                'numero': '1247',
                'orgao_julgador': 'Plenário',
                'relator': 'Min. Dias Toffoli',
                'julgamento_data': '2026-09-10',
                'publicacao_data': '2026-09-20',
                'ementa': 'Julgamento definitivo de mérito da ADI 1.247.',
                'legislacao_citada_texto': 'CF-1988 ART-00001',
            },
            # Mérito julgado para Tema 1.375 (antes com mérito pendente em item-7)
            {
                'id': 'sjur910002',
                'titulo': 'ARE 1.058.822',
                'classe': 'ARE',
                'numero': '1058822',
                'orgao_julgador': 'Plenário',
                'relator': 'Min. Alexandre de Moraes',
                'julgamento_data': '2026-10-01',
                'publicacao_data': '2026-10-15',
                'tema_rg': '1.375',
                'ementa': 'Fixada a tese de repercussão geral com mérito julgado.',
                'legislacao_citada_texto': 'CF-1988 ART-00001 INC-00003',
            },
            # Embargos com modulação sobre ADI 2.649 (incide em item-2 e item-7)
            {
                'id': 'sjur910003',
                'titulo': 'ADI 2.649 ED',
                'classe': 'ADI',
                'numero': '2649',
                'orgao_julgador': 'Plenário',
                'relator': 'Min. Cármen Lúcia',
                'julgamento_data': '2026-11-05',
                'publicacao_data': '2026-11-18',
                'ementa': 'Embargos acolhidos parcialmente para modulação dos efeitos.',
                'legislacao_citada_texto': '',
            },
        ]

        cands = detectar_desdobramentos(docs_recentes, caminho_banco=self.banco)
        eventos = {(c.dados['tipo_evento'], c.dispositivo_id_sugerido, c.prioridade) for c in cands}
        self.assertIn(('merito_apos_mc', 'item-4', 'alta'), eventos)
        self.assertIn(('tese_rg_fixada', 'item-7', 'alta'), eventos)
        self.assertIn(('embargos_ou_modulacao', 'item-2', 'alta'), eventos)
        self.assertIn(('embargos_ou_modulacao', 'item-7', 'alta'), eventos)

        res_radar = executar_radar_processos(
            self.banco,
            documentos_recentes=docs_recentes,
        )
        self.assertEqual(res_radar.estado, 'ok')
        self.assertEqual(res_radar.novos, 4)

        # Idempotência do radar
        res_radar2 = executar_radar_processos(
            self.banco,
            documentos_recentes=docs_recentes,
        )
        self.assertEqual(res_radar2.novos, 0)

        # CLI com erro quando --fonte diff sem --captura-json
        with redirect_stderr(io.StringIO()):
            cod = main(['--fonte', 'diff', '--db', str(self.banco)])
        self.assertEqual(cod, 1)

        # Nenhum vínculo publicado foi modificado
        self.assertEqual(self._contar_publicados(), antes_pub)


@unittest.skipUnless(
    BANCO_LOCAL.is_file(),
    'Banco local instance/cf-stf.sqlite3 ausente (esperado no CI sem captura bruta).',
)
class ResolucaoBaseCompletaLocalTest(unittest.TestCase):
    def test_resolucao_deterministica_na_arvore_real_da_cf88(self):
        casos = [
            ('CF-1988 ART-00005 INC-00055', ('item-104', False)),
            ('CF-1988 ART-00012 INC-00001 LET-C', ('item-193', False)),
            ('CF-1988 ART-00001 PAR-UNICO', ('item-10', False)),
            ('CF-1988 ADCT ART-00001', ('item-2106', False)),
            ('CF-1988 ART-00166-A INC-00002', ('item-81120', False)),
            ('CF-1988 ART-00005', ('item-31', True)),
        ]
        with conectar(BANCO_LOCAL, somente_leitura=True) as db:
            for citacao, esperado in casos:
                with self.subTest(citacao=citacao):
                    refs = extrair_referencias_cf(citacao)
                    self.assertEqual(len(refs), 1)
                    self.assertEqual(resolver_dispositivo_cf(db, refs[0]), esperado)


if __name__ == '__main__':
    unittest.main()
