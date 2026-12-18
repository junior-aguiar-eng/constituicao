"""Testes da camada de consultas somente leitura (E2.1)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.consultas import (
    buscar_global,
    listar_atualizacoes_editoriais,
    listar_dispositivos_destaque,
    listar_secoes,
    listar_sumulas_vinculantes,
    listar_temas_repercussao_geral,
    obter_dispositivo_por_slug,
    obter_timeline_dispositivo,
    obter_titulo,
    resolver_chaves_julgados_ia,
)
from constituicao.ingestao import ingerir_dados
from test_ingestao import _payload_sintetico


def _payload_denso(qtd_julgados: int = 18) -> dict:
    """Gera dispositivo denso para validar paginação 6 + 10 e destaque além da janela."""
    dados = _payload_sintetico()
    regs = []
    for i in range(1, qtd_julgados + 1):
        ano = 2005 + i
        regs.append(
            {
                'texto': (
                    f'Tese consolidada número {i} sobre devido processo legal. '
                    f'[ADI {1000 + i}, rel. min. Relator {i}, j. 10-5-{ano}, P, DJE de 20-5-{ano}.]'
                ),
                'links': [
                    {
                        'texto': f'ADI {1000 + i}',
                        'url': (
                            f'https://jurisprudencia.stf.jus.br/pages/search/sjur{1000 + i}/false'
                        ),
                        'tipo_destino': 'espelho_do_acordao',
                    }
                ],
            }
        )
    dados['itens'][2]['grupos'] = [
        {'categoria': 'Controle concentrado de constitucionalidade', 'registros': regs}
    ]
    return dados


class ConsultasReadOnlyTest(unittest.TestCase):
    def test_secoes_titulo_timeline_paginacao_e_fts(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            ingerir_dados(_payload_denso(18), banco, ano_maximo=2026)

            secoes = listar_secoes(banco)
            self.assertEqual([s['id'] for s in secoes], ['preambulo', 'titulo-1', 'adct'])

            tit1 = obter_titulo('titulo-1', banco)
            self.assertIsNotNone(tit1)
            self.assertEqual(tit1['secao']['indice'], 2)
            self.assertEqual(tit1['anterior']['id'], 'preambulo')
            self.assertEqual(tit1['proximo']['id'], 'adct')
            # Nenhum dispositivo de outro título entra no payload de titulo-1
            self.assertTrue(all(d['secao_id'] == 'titulo-1' for d in tit1['dispositivos']))

            self.assertIsNone(obter_titulo('titulo-inexistente', banco))

            # Slug permanente resolve dispositivo corretamente
            disp = obter_dispositivo_por_slug('art-1-inc-iii', banco)
            self.assertIsNotNone(disp)
            self.assertEqual(disp['id'], 'item-7')

            # Paginação progressiva 6 + 10 no dispositivo denso (item-4 com 18 julgados)
            p1 = obter_timeline_dispositivo('item-4', offset=0, limit=6, caminho_banco=banco)
            self.assertEqual(p1['total_dispositivo'], 18)
            self.assertEqual(p1['retornados'], 6)
            self.assertEqual(p1['restantes'], 12)
            # Ordem desc por padrão: anos decrescentes
            anos_p1 = [j['ano'] for j in p1['julgados']]
            self.assertEqual(anos_p1, sorted(anos_p1, reverse=True))

            p2 = obter_timeline_dispositivo('item-4', offset=6, limit=10, caminho_banco=banco)
            self.assertEqual(p2['retornados'], 10)
            self.assertEqual(p2['restantes'], 2)

            # Destaque para item além dos 6 iniciais expande a janela automaticamente
            p_dest = obter_timeline_dispositivo(
                'item-4',
                offset=0,
                limit=6,
                destaque='adi-1001',
                caminho_banco=banco,
            )
            ids_dest = [j['julgado_id'] for j in p_dest['julgados']]
            self.assertIn('adi-1001', ids_dest)
            self.assertEqual(len(ids_dest), 18)

            # Filtro por categoria, ordem ascendente e S/ data no final em item-7
            tl_inc = obter_timeline_dispositivo('item-7', ordem='asc', caminho_banco=banco)
            self.assertEqual(tl_inc['total_dispositivo'], 4)
            # Os 2 com data vêm primeiro (2019, 2025), depois as 2 Súmulas sem data
            self.assertEqual([j['ano'] for j in tl_inc['julgados']], [2019, 2025, None, None])

            tl_sv = obter_timeline_dispositivo(
                'item-7', categoria='Súmula vinculante', caminho_banco=banco
            )
            self.assertEqual(tl_sv['total_filtrado'], 2)

            # Conexões cruzadas de ADI 2.649 entre Preâmbulo e Título I
            tl_pre = obter_timeline_dispositivo('item-2', caminho_banco=banco)
            adi_pre = tl_pre['julgados'][0]
            self.assertEqual(adi_pre['julgado_id'], 'adi-2649')
            self.assertEqual(
                [o['slug'] for o in adi_pre['outros_dispositivos']],
                ['art-1-inc-iii'],
            )

            # FTS5: sem acento, com ponto e sem ponto em números processuais, e pontuação segura
            b_alg = buscar_global('algemas', caminho_banco=banco)
            self.assertEqual(b_alg['julgados'][0]['julgado_id'], 'sv-11')

            b_adi_sem_ponto = buscar_global('ADI 2649', caminho_banco=banco)
            b_adi_com_ponto = buscar_global('ADI 2.649', caminho_banco=banco)
            self.assertTrue(any(j['julgado_id'] == 'adi-2649' for j in b_adi_sem_ponto['julgados']))
            self.assertTrue(any(j['julgado_id'] == 'adi-2649' for j in b_adi_com_ponto['julgados']))

            b_tema = buscar_global('Tema 1375', caminho_banco=banco)
            self.assertEqual(b_tema['julgados'][0]['julgado_id'], 'are-1058822-rg')

            # Caracteres especiais de FTS5 não quebram a consulta
            b_seg = buscar_global('"(Art. 5º): *OR* -teste"', caminho_banco=banco)
            self.assertIn('dispositivos', b_seg)
            self.assertIn('julgados', b_seg)

            # Validação de parâmetros inválidos
            with self.assertRaises(ValueError):
                obter_timeline_dispositivo('item-7', ordem='invalida', caminho_banco=banco)
            with self.assertRaises(ValueError):
                obter_timeline_dispositivo('item-7', limit=200, caminho_banco=banco)
            with self.assertRaises(ValueError):
                obter_timeline_dispositivo('item-7', offset=-1, caminho_banco=banco)

    def test_indices_sumulas_vinculantes_rg_atualizacoes_e_destaques(self):
        from constituicao.vigilancia.editorial import decidir_candidato
        from constituicao.vigilancia.sentinela_stf import executar_sentinela_stf
        from test_editorial_mcp import _transporte_com_dois_acordaos

        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            ingerir_dados(_payload_denso(10), banco, ano_maximo=2026)

            # Súmulas vinculantes ordenadas numericamente e filtráveis
            svs = listar_sumulas_vinculantes(caminho_banco=banco)
            self.assertEqual(len(svs), 2)
            self.assertEqual([s['numero_sv'] for s in svs], [11, 56])
            self.assertEqual(svs[0]['dispositivos'][0]['slug'], 'art-1-inc-iii')
            svs_filtradas = listar_sumulas_vinculantes(q='algemas', caminho_banco=banco)
            self.assertEqual([s['numero_sv'] for s in svs_filtradas], [11])

            # Temas de Repercussão Geral com filtro e paginação
            rg = listar_temas_repercussao_geral(caminho_banco=banco)
            self.assertEqual(rg['total'], 1)
            self.assertEqual(rg['temas'][0]['numero_tema'], 1375)
            self.assertEqual(rg['temas'][0]['dispositivos'][0]['slug'], 'art-1-inc-iii')
            rg_vazio = listar_temas_repercussao_geral(q='termo-inexistente', caminho_banco=banco)
            self.assertEqual(rg_vazio['total'], 0)
            self.assertEqual(rg_vazio['temas'], [])

            # Atualizações editoriais: vazio inicialmente, populado após aprovação humana
            self.assertEqual(listar_atualizacoes_editoriais(caminho_banco=banco), [])
            executar_sentinela_stf(banco, transporte=_transporte_com_dois_acordaos)
            from constituicao.vigilancia.editorial import listar_candidatos

            cand = listar_candidatos(estado='pendente', caminho_banco=banco)['candidatos'][0]
            decidir_candidato(
                cand['chave'],
                decisao='aprovar',
                revisor='Editor',
                dispositivo_id_final='art-1-inc-iii',
                motivo='Confirmado no inteiro teor.',
                caminho_banco=banco,
            )
            atuls = listar_atualizacoes_editoriais(caminho_banco=banco)
            self.assertEqual(len(atuls), 1)
            self.assertEqual(atuls[0]['dispositivo_slug'], 'art-1-inc-iii')
            self.assertEqual(atuls[0]['motivo'], 'Confirmado no inteiro teor.')
            self.assertNotEqual(atuls[0]['titulo'], 'Decisão oficial do STF')
            self.assertIn(atuls[0]['titulo'], {'ADI 8.888', 'ADPF 1.555'})
            self.assertTrue(len(atuls[0]['sintese']) > 20)

            # Dispositivos destaque por volume de julgados
            destaques = listar_dispositivos_destaque(limite=3, caminho_banco=banco)
            self.assertGreaterEqual(len(destaques), 2)
            self.assertEqual(destaques[0]['slug'], 'art-1')

    def test_resolver_chaves_julgados_ia_retorna_rotulo_legivel_e_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-ia-chaves.sqlite3'
            ingerir_dados(_payload_sintetico(), banco)
            disp = obter_dispositivo_por_slug('art-1-inc-iii', banco)
            self.assertIsNotNone(disp)
            tl = obter_timeline_dispositivo(disp['id'], caminho_banco=banco)
            self.assertIsNotNone(tl)
            julgado = tl['julgados'][0]
            chave_valida = f'{disp["id"]}__{julgado["julgado_id"]}'
            itens = resolver_chaves_julgados_ia(
                [chave_valida, 'chave-invalida'],
                caminho_banco=banco,
            )
            self.assertEqual(len(itens), 2)
            self.assertIn(julgado['titulo'], itens[0]['rotulo'])
            self.assertEqual(
                itens[0]['url'],
                f'/cf/art-1-inc-iii?julgado={julgado["julgado_id"]}',
            )
            self.assertEqual(itens[1]['rotulo'], 'chave-invalida')
            self.assertIsNone(itens[1]['url'])


if __name__ == '__main__':
    unittest.main()
