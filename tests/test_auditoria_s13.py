"""Regressões offline do protocolo de auditoria da S13."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.auditar_s13 import avaliar, conferir_fonte, custo_usd, ler_amostra, referencias

from constituicao.db import caminho_banco_padrao


class AuditoriaS13Test(unittest.TestCase):
    def test_cobertura_real_sem_duplicar_incidentes(self):
        amostra = ler_amostra()
        ativos = [c for c in amostra if c['op'] != 'controle']
        self.assertEqual(len(ativos), 200)
        self.assertEqual(len({(c['classe'].upper(), c['numero']) for c in ativos}), 200)
        self.assertEqual(len({c['secao_id'] for c in ativos}), 11)
        self.assertEqual(len(amostra) - len(ativos), 40)
        self.assertEqual(len({c['cat_curto'] for c in amostra}), 6)
        self.assertTrue(all(c['classe'] not in {'SV', 'Súmula'} for c in ativos))

    def test_recusa_duplicatas_e_fonte_externa(self):
        amostra = ler_amostra()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'casos.jsonl'
            for invalido in [
                dict(amostra[1], numero=amostra[0]['numero'], classe=amostra[0]['classe']),
                dict(amostra[1], fonte='https://fora.invalid/'),
                dict(amostra[1], julgado_id=amostra[0]['julgado_id']),
            ]:
                with self.subTest(invalido=invalido):
                    path.write_text(
                        '\n'.join(json.dumps(c) for c in [amostra[0], invalido]), encoding='utf8'
                    )
                    with self.assertRaises(ValueError):
                        ler_amostra(path)

    def test_referencias_normalizam_pontuacao_sem_confundir_numeros(self):
        self.assertEqual(
            referencias('Tema 1.031 / RE 1.017.365, SV 11 e ADI 7.231.'),
            {'TEMA 1031', 'RE 1017365', 'SV 11', 'ADI 7231'},
        )
        self.assertNotIn('RE 1', referencias('art. 1º, CF e 2026'))

    def test_orcamento_inclui_raciocinio_uma_vez(self):
        self.assertAlmostEqual(custo_usd(1000, 2000), 0.0165)

    def test_ausente_e_schema_invalido_nao_contam_como_aprovacao(self):
        c = ler_amostra()[0]
        self.assertEqual(avaliar(c, None)['estado'], 'ausente')
        ev = {
            'id': c['julgado_id'],
            'slug': c['slug'],
            'modelo': 'gemini-4-hydrogen',
            'op': c['op'],
            'status': 'schema',
            'texto': '{}',
            'prompt': 'teste',
            'entrada': 100,
            'saida': 10,
        }
        row = avaliar(c, ev)
        self.assertEqual(row['estado'], 'schema')
        self.assertIn('o_que_decidiu', row['falhas'])
        with self.assertRaises(ValueError):
            avaliar(c, dict(ev, id='outra-acao'))

    @unittest.skipUnless(caminho_banco_padrao().is_file(), 'Requer acervo local do STF.')
    def test_hash_fonte_mudou(self):
        c = ler_amostra()[0]
        conferir_fonte(c, caminho_banco_padrao())
        with self.assertRaises(ValueError):
            conferir_fonte(dict(c, hash_fonte='0' * 64), caminho_banco_padrao())

    def test_exige_sintese_e_citacao_no_mesmo_registro(self):
        from scripts.auditar_s13 import consta_na_captura

        item = {
            'grupos': [{'registros': [{'texto': 'Tese A [ADI 1.]'}, {'texto': 'Tese B [ADI 2.]'}]}]
        }
        self.assertTrue(consta_na_captura(item, 'Tese A', 'ADI 1.'))
        self.assertFalse(consta_na_captura(item, 'Tese A', 'ADI 2.'))

    def test_tema_rg_com_numero(self):
        self.assertEqual(referencias('Tema RG nº 395 e Tema nº 1.476'), {'TEMA 395', 'TEMA 1476'})

    def test_diagnostico_separa_pegadinha_e_corte_do_backend(self):
        from scripts.auditar_s13 import campos_cortados, campos_sinalizados

        antes = {
            'pegadinhas_de_banca': ['Atribuir efeito vinculante ao precedente.'],
            'tese_e_fundamentos': ['A incapacidade financeira.'],
        }
        depois = {**antes, 'tese_e_fundamentos': ['A incapacidade ']}
        self.assertEqual(campos_sinalizados(antes), ['pegadinhas_de_banca'])
        self.assertEqual(campos_cortados(antes, depois), ['tese_e_fundamentos'])
        self.assertEqual(campos_cortados(antes, antes), [])

    def test_comparacao_rejeita_falta_duplicata_e_troca_de_evidencia(self):
        import csv

        from scripts.auditar_s13 import comparar

        arquivo = Path(__file__).resolve().parents[1] / 'docs/s13/resultados.csv'
        with arquivo.open(encoding='utf-8-sig') as fp:
            referencia = list(csv.DictReader(fp, delimiter=';'))
        self.assertEqual(len(comparar(list(reversed(referencia)))), 200)
        for campo in ('sha256_prompt', 'sha256_resposta', 'modelo', 'operacao', 'slug', 'entrada'):
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                comparar([{**referencia[0], campo: 'alterado'}, *referencia[1:]])
        with self.assertRaises(ValueError):
            comparar(referencia[1:])
        with self.assertRaises(ValueError):
            comparar([*referencia, referencia[0]])
