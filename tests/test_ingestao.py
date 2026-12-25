"""Testes de schema, normalização, ingestão, quarentena e idempotência (E1)."""

from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from constituicao import SCHEMA_VERSION
from constituicao.db import SchemaIncompativelError, conectar, inicializar_banco
from constituicao.ingestao import ingerir_dados, main

RAIZ = Path(__file__).resolve().parents[1]
JSON_OFICIAL_LOCAL = RAIZ / 'data' / 'bruto' / 'constituicao-stf.json'


def _payload_sintetico() -> dict:
    """Fixture enxuta cobrindo todos os padrões reais e casos-limite do STF."""
    return {
        'titulo': 'A Constituição e o Supremo',
        'itens': [
            {
                'id': 'item-2',
                'pai': None,
                'texto': 'PREÂMBULO Nós, representantes do povo brasileiro...',
                'links': [],
                'grupos': [
                    {
                        'categoria': 'Controle concentrado de constitucionalidade',
                        'registros': [
                            {
                                'texto': (
                                    'Valores supremos do Estado Democrático. '
                                    '[ADI 2.649 voto da rel. min. Cármen Lúcia, '
                                    'j. 1º-7-2025, P, DJE de 17-10-2025.]'
                                ),
                                'links': [
                                    {
                                        'texto': 'ADI 2.649',
                                        'url': 'https://jurisprudencia.stf.jus.br/pages/search/sjur87237/false',
                                        'tipo_destino': 'espelho_do_acordao',
                                        'url_original': 'http://www.stf.jus.br/antigo',
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
            {
                'id': 'item-3',
                'pai': None,
                'texto': 'Título I — Dos Princípios Fundamentais (art(s). 1º a 4º)',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-4',
                'pai': 'item-3',
                'texto': 'Art. 1º — A República Federativa do Brasil...',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-7',
                'pai': 'item-4',
                'texto': 'III — a dignidade da pessoa humana;',
                'links': [],
                'grupos': [
                    {
                        'categoria': 'Súmula vinculante',
                        'registros': [
                            {
                                'texto': (
                                    'Só é lícito o uso de algemas em casos excepcionais. '
                                    '[Súmula Vinculante 11.] '
                                    'A falta de estabelecimento penal adequado não autoriza '
                                    'manutenção em regime mais gravoso. [Súmula Vinculante 56.]'
                                ),
                                'links': [
                                    {
                                        'texto': 'Súmula Vinculante 11',
                                        'url': 'https://jurisprudencia.stf.jus.br/pages/search/seq-sumula760/false',
                                        'tipo_destino': 'registro_de_sumula',
                                    },
                                    {
                                        'texto': 'Súmula Vinculante 56',
                                        'url': 'https://jurisprudencia.stf.jus.br/pages/search/seq-sumula815/false',
                                        'tipo_destino': 'registro_de_sumula',
                                    },
                                ],
                            }
                        ],
                    },
                    {
                        'categoria': 'Controle concentrado de constitucionalidade',
                        'registros': [
                            {
                                'texto': (
                                    'Mesmo precedente incidindo em outro título. '
                                    '[ADI 2.649, rel. min. Cármen Lúcia, '
                                    'j. 1º-7-2025, P, DJE de 17-10-2025.] '
                                    '= ADI 2.076, rel. min. Carlos Velloso, j. 15-8-2002, P.'
                                ),
                                'links': [
                                    {
                                        'texto': 'ADI 2.649',
                                        'url': 'https://jurisprudencia.stf.jus.br/pages/search/sjur87237/false',
                                        'tipo_destino': 'espelho_do_acordao',
                                        'divergencia_data_julgamento': {
                                            'captura': '2025-07-01',
                                            'indice_stf': '2025-07-02',
                                        },
                                        'conferencia_ata': {'resultado': 'coincide_indice'},
                                    }
                                ],
                            },
                            # Duplicata no mesmo dispositivo (Informativo vs DJE)
                            {
                                'texto': (
                                    'Resumo curto. '
                                    '[ADI 2.649, rel. min. Cármen Lúcia, '
                                    'j. 1º-7-2025, P, Informativo STF 1.100.]'
                                ),
                                'links': [],
                            },
                        ],
                    },
                    {
                        'categoria': 'Repercussão geral',
                        'registros': [
                            {
                                'texto': (
                                    'Análise da recepção da Lei de Anistia. '
                                    '[ARE 1.058.822 RG, rel. min. Alexandre de Moraes, '
                                    'j. 28 -2-2019, P, DJE de 28-2-2019, Tema 1.375, '
                                    'com mérito pendente.]'
                                ),
                                'links': [
                                    {
                                        'texto': 'Tema 1.375',
                                        'url': 'https://portal.stf.jus.br/jurisprudenciaRepercussao/tema.asp?num=1375',
                                    }
                                ],
                            }
                        ],
                    },
                ],
            },
            {
                'id': 'item-2105',
                'pai': None,
                'texto': 'ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS (art(s). 1º a 138)',
                'links': [],
                'grupos': [],
            },
            {
                'id': 'item-2106',
                'pai': 'item-2105',
                'texto': 'Art. 1º — O Presidente da República...',
                'links': [],
                'grupos': [
                    {
                        'categoria': 'Controle concentrado de constitucionalidade',
                        'registros': [
                            {
                                'texto': (
                                    'Outlier de data futura da captura oficial. '
                                    '[ADPF 167, rel. min. Luiz Fux, j. 7-3-2108, P, DJE de -2020.]'
                                ),
                                'links': [],
                            }
                        ],
                    },
                    {
                        'categoria': 'Julgados correlatos',
                        'registros': [
                            {
                                'texto': (
                                    'Data malformada na captura oficial. '
                                    '[MS 25.494, redator do acórdão min. Dias Toffoli, '
                                    'j. 26-6-7-2023, 1ª T, DJE de 30-8-2023.]'
                                ),
                                'links': [],
                            },
                            {
                                'texto': (
                                    'Data com "j. em" e 2ª Turma. '
                                    '(HC 155.363, rel. min. Dias Toffoli, '
                                    'j. em 08.05.2018, 2ª T, DJE de 24.07.2020.)'
                                ),
                                'links': [],
                            },
                        ],
                    },
                    {
                        'categoria': 'Outros',
                        'registros': [
                            {
                                'texto': 'Nota: Informações adicionais disponíveis no STF.',
                                'links': [],
                            }
                        ],
                    },
                ],
            },
        ],
    }


class SchemaEConexaoTest(unittest.TestCase):
    def test_versao_schema_e_modo_somente_leitura(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'teste.sqlite3'
            inicializar_banco(banco)

            with conectar(banco, somente_leitura=True) as db:
                versao = db.execute('PRAGMA user_version').fetchone()[0]
                self.assertEqual(versao, SCHEMA_VERSION)
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute(
                        'INSERT INTO secoes (id, item_id, ordem, rotulo, rotulo_curto, faixa) '
                        "VALUES ('x', 'item-x', 99, 'X', 'X', '')"
                    )

            with (
                self.assertRaises(ValueError),
                conectar(banco, somente_leitura=True, escrita=True),
            ):
                pass

            with (
                self.assertRaises(FileNotFoundError),
                conectar(Path(tmp) / 'inexistente.sqlite3', somente_leitura=True),
            ):
                pass

    def test_schema_incompativel_falha_explicitamente(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'antigo.sqlite3'
            inicializar_banco(banco)
            raw = sqlite3.connect(banco)
            try:
                raw.execute('PRAGMA user_version = 999')
                raw.commit()
            finally:
                raw.close()

            with self.assertRaises(SchemaIncompativelError):
                inicializar_banco(banco)

            with (
                self.assertRaises(SchemaIncompativelError),
                conectar(banco, somente_leitura=True),
            ):
                pass


class IngestaoSinteticaTest(unittest.TestCase):
    def test_pipeline_completo_quarentena_cruzados_fts_e_idempotencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            dados = _payload_sintetico()

            rel1 = ingerir_dados(dados, banco, ano_maximo=2026)

            self.assertEqual(rel1.secoes, 3)
            self.assertEqual(rel1.dispositivos, 6)
            self.assertEqual(rel1.dispositivos_com_julgados, 3)
            self.assertEqual(rel1.registros_brutos, 9)
            self.assertEqual(rel1.sumulas_desdobradas, 1)
            self.assertEqual(rel1.vinculos_deduplicados_mesmo_dispositivo, 1)
            self.assertEqual(rel1.julgados_cruzados, 1)
            self.assertEqual(rel1.anomalias, 3)
            # A amostra tem o inciso III sem os anteriores, o que é quebra de sequência.
            self.assertEqual(
                rel1.anomalias_por_tipo,
                {'data_futura': 1, 'data_invalida': 1, 'sequencia_numeracao': 1},
            )
            self.assertEqual(rel1.hashes_gravados, 6)

            with conectar(banco, somente_leitura=True) as db:
                # Slugs limpos e sem colisão entre CF Art. 1º e ADCT Art. 1º
                art1_cf = db.execute(
                    "SELECT slug, rotulo_completo FROM dispositivos WHERE id = 'item-4'"
                ).fetchone()
                art1_adct = db.execute(
                    "SELECT slug, rotulo_completo FROM dispositivos WHERE id = 'item-2106'"
                ).fetchone()
                self.assertEqual(art1_cf['slug'], 'art-1')
                self.assertEqual(art1_cf['rotulo_completo'], 'Art. 1º')
                self.assertEqual(art1_adct['slug'], 'adct-art-1')
                self.assertEqual(art1_adct['rotulo_completo'], 'ADCT · Art. 1º')

                # Súmulas desdobradas individualmente e sem data inventada
                svs = db.execute(
                    'SELECT id_canonico, titulo, ano FROM julgados '
                    "WHERE tipo_ato = 'sumula_vinculante' ORDER BY id_canonico"
                ).fetchall()
                self.assertEqual(
                    [(r['id_canonico'], r['titulo'], r['ano']) for r in svs],
                    [
                        ('sv-11', 'Súmula Vinculante 11', None),
                        ('sv-56', 'Súmula Vinculante 56', None),
                    ],
                )

                # Quarentena: zero anos futuros e ambos isolados sem data
                futuros = db.execute('SELECT COUNT(*) FROM julgados WHERE ano > 2026').fetchone()[0]
                self.assertEqual(futuros, 0)
                adpf167 = db.execute(
                    "SELECT ano, data_julgamento FROM julgados WHERE id_canonico = 'adpf-167'"
                ).fetchone()
                self.assertIsNone(adpf167['ano'])
                self.assertIsNone(adpf167['data_julgamento'])

                ms25494 = db.execute(
                    'SELECT titulo, relator, orgao, ano FROM julgados '
                    "WHERE id_canonico = 'ms-25494'"
                ).fetchone()
                self.assertEqual(ms25494['titulo'], 'MS 25.494')
                self.assertEqual(ms25494['relator'], 'Min. Dias Toffoli')
                self.assertEqual(ms25494['orgao'], '1ª Turma')
                self.assertIsNone(ms25494['ano'])

                # Data em parênteses com "j. em"
                hc = db.execute(
                    'SELECT data_julgamento, ano, orgao FROM julgados '
                    "WHERE id_canonico = 'hc-155363'"
                ).fetchone()
                self.assertEqual(hc['data_julgamento'], '2018-05-08')
                self.assertEqual(hc['ano'], 2018)
                self.assertEqual(hc['orgao'], '2ª Turma')

                # Tema RG e data com espaço antes do hífen
                rg = db.execute(
                    'SELECT tema_rg, data_julgamento FROM julgados '
                    "WHERE id_canonico = 'are-1058822-rg'"
                ).fetchone()
                self.assertEqual(rg['tema_rg'], 'Tema 1.375 (com mérito pendente)')
                self.assertEqual(rg['data_julgamento'], '2019-02-28')

                # Conexão cruzada entre Preâmbulo e Título I para ADI 2.649
                disps_adi = [
                    r['dispositivo_id']
                    for r in db.execute(
                        'SELECT dispositivo_id FROM vinculos '
                        "WHERE julgado_id = 'adi-2649' ORDER BY dispositivo_id"
                    ).fetchall()
                ]
                self.assertEqual(disps_adi, ['item-2', 'item-7'])

                # Divergência, mesmo_sentido e conferencia_ata preservados
                vinc = db.execute(
                    'SELECT mesmo_sentido, divergencia_data FROM vinculos '
                    "WHERE dispositivo_id = 'item-7' AND julgado_id = 'adi-2649'"
                ).fetchone()
                self.assertIn('ADI 2.076', vinc['mesmo_sentido'])
                self.assertIn('2025-07-02', vinc['divergencia_data'])

                fonte = db.execute(
                    'SELECT rotulo, conferencia_ata FROM fontes_julgado '
                    "WHERE julgado_id = 'adi-2649'"
                ).fetchone()
                self.assertEqual(fonte['rotulo'], 'Espelho no STF')
                self.assertIn('coincide_indice', fonte['conferencia_ata'])

                # FTS5 sem acento encontra "algemas" e "dignidade"
                hits_disp = db.execute(
                    'SELECT dispositivo_id FROM fts_dispositivos '
                    "WHERE fts_dispositivos MATCH 'dignidade'"
                ).fetchall()
                self.assertEqual([r['dispositivo_id'] for r in hits_disp], ['item-7'])

                hits_julg = db.execute(
                    "SELECT julgado_id FROM fts_julgados WHERE fts_julgados MATCH 'algemas'"
                ).fetchall()
                self.assertEqual([r['julgado_id'] for r in hits_julg], ['sv-11'])

            # Simula vínculo editorial manual que não pode ser apagado na reingestão
            with conectar(banco, escrita=True) as db:
                db.execute(
                    """
                    INSERT INTO julgados (id_canonico, titulo, tipo_ato, ano)
                    VALUES ('adi-manual-1', 'ADI Manual 1', 'controle_concentrado', 2026)
                    """
                )
                db.execute(
                    """
                    INSERT INTO vinculos (
                        dispositivo_id, julgado_id, ordem, categoria_stf, cat_curto,
                        vinculante, sintese, citacao, origem
                    )
                    VALUES (
                        'item-4', 'adi-manual-1', 0,
                        'Controle concentrado de constitucionalidade', 'Controle concentrado',
                        1, 'Aprovado na revisão humana.', 'ADI Manual 1', 'revisao_humana'
                    )
                    """
                )

            # Reingestão idempotente preserva revisão humana e não duplica captura_stf
            rel2 = ingerir_dados(dados, banco, ano_maximo=2026)
            self.assertEqual(rel2.dispositivos, rel1.dispositivos)
            self.assertEqual(rel2.vinculos, rel1.vinculos + 1)
            self.assertEqual(rel2.anomalias, rel1.anomalias)

            with conectar(banco, somente_leitura=True) as db:
                manual = db.execute(
                    "SELECT COUNT(*) FROM vinculos WHERE origem = 'revisao_humana'"
                ).fetchone()[0]
                self.assertEqual(manual, 1)

    def test_cli_json_e_erro_arquivo_inexistente(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho_json = Path(tmp) / 'captura.json'
            caminho_db = Path(tmp) / 'saida.sqlite3'
            caminho_json.write_text(
                json.dumps(_payload_sintetico(), ensure_ascii=False), encoding='utf-8'
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                codigo = main([str(caminho_json), '--db', str(caminho_db), '--json'])
            self.assertEqual(codigo, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload['secoes'], 3)
            self.assertEqual(payload['dispositivos'], 6)

            with redirect_stderr(io.StringIO()):
                codigo_erro = main([str(Path(tmp) / 'nao-existe.json'), '--db', str(caminho_db)])
            self.assertEqual(codigo_erro, 1)


@unittest.skipUnless(
    JSON_OFICIAL_LOCAL.is_file(),
    'Base bruta local data/bruto/constituicao-stf.json ausente (esperado no CI).',
)
class IngestaoBaseCompletaLocalTest(unittest.TestCase):
    def test_integridade_completa_da_cf88_e_idempotencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf-completo.sqlite3'
            dados = json.loads(JSON_OFICIAL_LOCAL.read_text(encoding='utf-8'))
            ano_atual = dt.date.today().year

            rel1 = ingerir_dados(dados, banco, ano_maximo=ano_atual)
            self.assertEqual(rel1.secoes, 11)
            self.assertEqual(rel1.dispositivos, 3581)
            self.assertEqual(rel1.dispositivos_com_julgados, 1388)
            self.assertEqual(rel1.registros_brutos, 9480)
            self.assertGreater(rel1.julgados_cruzados, 1500)
            self.assertGreaterEqual(rel1.anomalias, 2)

            with conectar(banco, somente_leitura=True) as db:
                outros = db.execute(
                    "SELECT COUNT(*) FROM dispositivos WHERE tipo_no = 'outro'"
                ).fetchone()[0]
                self.assertEqual(outros, 0)

                futuros = db.execute(
                    'SELECT COUNT(*) FROM julgados WHERE ano > ?', (ano_atual,)
                ).fetchone()[0]
                self.assertEqual(futuros, 0)

                anomalias = {
                    (r['dispositivo_id'], r['tipo'], r['valor_bruto'])
                    for r in db.execute(
                        'SELECT dispositivo_id, tipo, valor_bruto FROM anomalias_ingestao'
                    ).fetchall()
                }
                self.assertIn(('item-1224', 'data_futura', 'j. 7-3-2108'), anomalias)
                self.assertIn(('item-582', 'data_invalida', 'j. 26-6-7-2023'), anomalias)

                cruzados_entre_titulos = db.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT v.julgado_id
                        FROM vinculos v
                        JOIN dispositivos d ON d.id = v.dispositivo_id
                        GROUP BY v.julgado_id
                        HAVING COUNT(DISTINCT d.secao_id) >= 2
                    )
                    """
                ).fetchone()[0]
                self.assertGreater(cruzados_entre_titulos, 1000)

            rel2 = ingerir_dados(dados, banco, ano_maximo=ano_atual)
            self.assertEqual(rel2.secoes, rel1.secoes)
            self.assertEqual(rel2.dispositivos, rel1.dispositivos)
            self.assertEqual(rel2.julgados_unicos, rel1.julgados_unicos)
            self.assertEqual(rel2.vinculos, rel1.vinculos)
            self.assertEqual(rel2.fontes, rel1.fontes)
            self.assertEqual(rel2.anomalias, rel1.anomalias)


if __name__ == '__main__':
    unittest.main()
