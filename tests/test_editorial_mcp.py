"""Testes E2E da Camada 2 — Revisão Editorial (/revisao) e Conector MCP (E4)."""

from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from constituicao.db import conectar
from constituicao.ingestao import ingerir_dados
from constituicao.vigilancia import (
    FERRAMENTAS_MCP,
    ConflitoEditorialError,
    decidir_candidato,
    executar_sentinela_stf,
)
from constituicao.vigilancia.mcp_revisao import servir_stdio
from constituicao.web import criar_app
from test_vigilancia import _payload_para_vigilancia

RE_CSRF = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


def _transporte_com_dois_acordaos(_payload: dict) -> dict:
    return {
        'total': 2,
        'documentos': [
            {
                'id': 'sjur950001',
                'titulo': 'ADI 8.888',
                'classe': 'ADI',
                'numero': '8888',
                'orgao_julgador': 'Tribunal Pleno',
                'relator': 'Min. Edson Fachin',
                'julgamento_data': '2026-11-20',
                'publicacao_data': '2026-11-28',
                'ementa': (
                    'Proteção constitucional de comunidade quilombola e dignidade '
                    'da pessoa humana na ADI 8.888.'
                ),
                'legislacao_citada_texto': 'CF-1988 ART-00001',
            },
            {
                'id': 'sjur950002',
                'titulo': 'ADPF 1.555',
                'classe': 'ADPF',
                'numero': '1555',
                'orgao_julgador': 'Plenário',
                'relator': 'Min. Cármen Lúcia',
                'julgamento_data': '2026-11-22',
                'publicacao_data': '2026-11-29',
                'ementa': 'Tese sobre autonomia federativa e transparência orçamentária.',
                'legislacao_citada_texto': 'CF-1988 ART-00001 PAR-UNICO',
            },
        ],
    }


class RevisaoEditorialE2ETest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        self.dados_base = _payload_para_vigilancia()
        ingerir_dados(self.dados_base, self.banco, ano_maximo=2026)

    def tearDown(self):
        self._tmp.cleanup()

    def test_remover_julgado_publicado_recalcula_contadores_fts_e_auditoria(self):
        app = criar_app(
            {'TESTING': True, 'DB_PATH': self.banco, 'REVISAO_TOKEN': 'segredo-teste-e4'}
        )
        client = app.test_client()
        headers = {'Authorization': 'Bearer segredo-teste-e4'}

        # Descobre um vínculo publicado existente no banco sintético
        tl_ini = client.get('/api/dispositivos/item-4/timeline').get_json()
        self.assertGreater(len(tl_ini['julgados']), 0)
        julgado_alvo = tl_ini['julgados'][0]['julgado_id']

        # Sem motivo suficiente -> 400
        r_bad = client.post(
            '/api/revisao/publicados/remover',
            json={'dispositivo_id': 'item-4', 'julgado_id': julgado_alvo, 'motivo': 'oi'},
            headers=headers,
        )
        self.assertEqual(r_bad.status_code, 400)

        # Remoção válida via API editorial
        r_ok = client.post(
            '/api/revisao/publicados/remover',
            json={
                'dispositivo_id': 'item-4',
                'julgado_id': julgado_alvo,
                'motivo': 'Remoção de teste editorial auditado',
            },
            headers=headers,
        )
        self.assertEqual(r_ok.status_code, 200)
        dados = r_ok.get_json()
        self.assertTrue(dados['removido'])

        # Timeline do dispositivo não exibe mais o julgado removido
        tl = client.get('/api/dispositivos/item-4/timeline').get_json()
        ids_tl = [j['julgado_id'] for j in tl['julgados']]
        self.assertNotIn(julgado_alvo, ids_tl)

        # Busca no painel /revisao?q_pub= também não encontra o vínculo removido
        r_login = client.post(
            '/revisao/entrar',
            data={'token': 'segredo-teste-e4', 'revisor': 'Revisor Teste'},
            follow_redirects=False,
        )
        self.assertEqual(r_login.status_code, 302)
        html_busca = client.get(f'/revisao?q_pub={julgado_alvo}').get_data(as_text=True)
        self.assertIn('Nenhum julgado publicado encontrado', html_busca)

    def test_protecao_fail_closed_sem_token(self):
        app = criar_app({'TESTING': True, 'DB_PATH': self.banco, 'REVISAO_TOKEN': ''})
        client = app.test_client()

        self.assertEqual(client.get('/revisao').status_code, 503)
        self.assertEqual(client.get('/revisao/entrar').status_code, 503)
        r_api = client.get('/api/revisao/candidatos')
        self.assertEqual(r_api.status_code, 503)
        self.assertEqual(r_api.get_json()['codigo'], 503)
        self.assertEqual(r_api.headers.get('Cache-Control'), 'private, no-store')

    def test_ciclo_e2e_sentinela_revisao_web_timeline_fts_e_reingestao(self):
        # 1. Camada 1: sentinela descobre 2 candidatos (ADI 8.888 cai em art-1)
        res_sent, _ = executar_sentinela_stf(self.banco, transporte=_transporte_com_dois_acordaos)
        self.assertEqual(res_sent.estado, 'ok')
        self.assertEqual(res_sent.novos, 2)

        token = 'token-editorial-seguro-teste-123'
        app = criar_app({'TESTING': True, 'DB_PATH': self.banco, 'REVISAO_TOKEN': token})
        client = app.test_client()

        # 2. Antes da aprovação: ADI 8.888 NÃO aparece na timeline nem na busca FTS5
        tl_antes = client.get('/api/dispositivos/art-1-inc-iii/timeline').get_json()
        self.assertFalse(any(j['julgado_id'] == 'adi-8888' for j in tl_antes['julgados']))
        busca_antes = client.get('/api/busca?q=quilombola').get_json()
        self.assertEqual(busca_antes['julgados'], [])

        # 3. Proteção de acesso sem login / Bearer
        self.assertEqual(client.get('/revisao').status_code, 302)
        self.assertEqual(client.get('/api/revisao/candidatos').status_code, 401)
        self.assertEqual(
            client.post('/revisao/entrar', data={'revisor': 'Boni', 'token': 'errado'}).status_code,
            401,
        )

        # 4. Login válido no navegador -> acessa painel /revisao
        r_login = client.post(
            '/revisao/entrar',
            data={'revisor': 'Boni', 'token': token},
            follow_redirects=False,
        )
        self.assertEqual(r_login.status_code, 302)
        r_painel = client.get('/revisao')
        self.assertEqual(r_painel.status_code, 200)
        self.assertEqual(r_painel.headers.get('Cache-Control'), 'private, no-store')
        html_painel = r_painel.get_data(as_text=True)
        self.assertIn('ADI 8.888', html_painel)
        self.assertIn('Definir inciso/alínea', html_painel)

        m_csrf = RE_CSRF.search(html_painel)
        self.assertIsNotNone(m_csrf)
        csrf = m_csrf.group(1)

        # Localiza chave da ADI 8.888 via API autenticada por Bearer
        headers_bearer = {'Authorization': f'Bearer {token}'}
        lista_api = client.get('/api/revisao/candidatos', headers=headers_bearer).get_json()
        cand_adi = next(c for c in lista_api['candidatos'] if c['processo_chave'] == 'adi-8888')
        cand_adpf = next(c for c in lista_api['candidatos'] if c['processo_chave'] == 'adpf-1555')
        self.assertTrue(cand_adi['precisa_granularidade'])

        # POST sem CSRF válido retorna 403
        self.assertEqual(
            client.post(
                '/revisao/decidir',
                data={'chave': cand_adi['chave'], 'decisao': 'aprovar', 'csrf_token': 'invalido'},
            ).status_code,
            403,
        )

        # 5. Revisor ajusta dispositivo para art-1-inc-iii (item-7) e aprova via formulário HTML
        r_aprova = client.post(
            '/revisao/decidir',
            data={
                'csrf_token': csrf,
                'chave': cand_adi['chave'],
                'decisao': 'aprovar',
                'dispositivo_id_select': 'item-7',
                'categoria_stf': 'Controle concentrado de constitucionalidade',
                'motivo': 'Inciso III confirmado no inteiro teor.',
            },
            follow_redirects=True,
        )
        self.assertEqual(r_aprova.status_code, 200)
        self.assertIn('/cf/art-1-inc-iii', r_aprova.get_data(as_text=True))

        # 6. Aparição imediata na linha do tempo inline do dispositivo correto + busca FTS5!
        tl_depois = client.get('/api/dispositivos/art-1-inc-iii/timeline').get_json()
        self.assertEqual(tl_depois['julgados'][0]['julgado_id'], 'adi-8888')
        self.assertEqual(tl_depois['julgados'][0]['ano'], 2026)
        self.assertTrue(tl_depois['julgados'][0]['links'])

        busca_depois = client.get('/api/busca?q=quilombola').get_json()
        self.assertEqual(len(busca_depois['julgados']), 1)
        self.assertEqual(busca_depois['julgados'][0]['julgado_id'], 'adi-8888')
        self.assertEqual(busca_depois['julgados'][0]['dispositivo_slug'], 'art-1-inc-iii')

        # 7. Trilha imutável gravada + proteção idempotente contra segunda decisão (409)
        det = client.get(
            f'/api/revisao/candidatos/{cand_adi["chave"]}', headers=headers_bearer
        ).get_json()
        self.assertEqual(det['estado'], 'aprovado')
        self.assertEqual(len(det['revisoes']), 1)
        self.assertEqual(det['revisoes'][0]['decisao'], 'ajustar_e_aprovar')
        self.assertEqual(det['revisoes'][0]['dispositivo_id_final'], 'item-7')
        self.assertEqual(det['revisoes'][0]['revisor'], 'Boni')

        r_dup = client.post(
            f'/api/revisao/candidatos/{cand_adi["chave"]}/decisao',
            headers=headers_bearer,
            json={'decisao': 'rejeitar', 'revisor': 'Boni', 'motivo': 'Duplicado'},
        )
        self.assertEqual(r_dup.status_code, 409)

        # 8. Rejeição via API exige motivo e não publica nada em vinculos
        r_sem_motivo = client.post(
            f'/api/revisao/candidatos/{cand_adpf["chave"]}/decisao',
            headers=headers_bearer,
            json={'decisao': 'rejeitar', 'revisor': 'Boni'},
        )
        self.assertEqual(r_sem_motivo.status_code, 400)

        r_rej = client.post(
            f'/api/revisao/candidatos/{cand_adpf["chave"]}/decisao',
            headers=headers_bearer,
            json={'decisao': 'rejeitar', 'revisor': 'Boni', 'motivo': 'Fora de recorte'},
        )
        self.assertEqual(r_rej.status_code, 200)
        self.assertEqual(r_rej.get_json()['estado_final'], 'rejeitado')
        tl_par = client.get('/api/dispositivos/art-1-par-unico/timeline').get_json()
        self.assertEqual(tl_par['total_dispositivo'], 0)

        # 9. Reingestão idempotente da captura original preserva julgado aprovado (revisao_humana)
        ingerir_dados(self.dados_base, self.banco, ano_maximo=2026)
        tl_pos_reing = client.get('/api/dispositivos/art-1-inc-iii/timeline').get_json()
        self.assertTrue(any(j['julgado_id'] == 'adi-8888' for j in tl_pos_reing['julgados']))

    def test_conector_mcp_stdio_briefing_e_human_in_the_loop(self):
        executar_sentinela_stf(self.banco, transporte=_transporte_com_dois_acordaos)

        # Primeiro turno MCP: initialize, tools/list, resumo, listar_fila_semanal
        req1 = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
            {
                'jsonrpc': '2.0',
                'id': 3,
                'method': 'tools/call',
                'params': {'name': 'resumo_execucoes_vigilancia', 'arguments': {}},
            },
            {
                'jsonrpc': '2.0',
                'id': 4,
                'method': 'tools/call',
                'params': {'name': 'listar_fila_semanal', 'arguments': {'prioridade': 'alta'}},
            },
        ]
        entrada = io.StringIO('\n'.join(json.dumps(r) for r in req1) + '\n')
        saida = io.StringIO()
        self.assertEqual(servir_stdio(entrada=entrada, saida=saida, caminho_banco=self.banco), 0)

        respostas = [json.loads(linha) for linha in saida.getvalue().splitlines() if linha.strip()]
        self.assertEqual(len(respostas), 4)
        self.assertEqual(
            respostas[0]['result']['serverInfo']['name'], 'constituicao-e-o-supremo-revisao'
        )
        nomes_tools = [t['name'] for t in respostas[1]['result']['tools']]
        self.assertEqual(nomes_tools, [t['name'] for t in FERRAMENTAS_MCP])

        fila_mcp = respostas[3]['result']['structuredContent']
        self.assertEqual(fila_mcp['total_retornado'], 2)
        chave_adi = next(
            c['chave'] for c in fila_mcp['candidatos'] if c['processo_chave'] == 'adi-8888'
        )

        # Segundo turno MCP: detalhar, bloqueio sem confirmacao_humana, e aprovação com confirmação
        req2 = [
            {
                'jsonrpc': '2.0',
                'id': 5,
                'method': 'tools/call',
                'params': {'name': 'detalhar_candidato', 'arguments': {'chave': chave_adi}},
            },
            {
                'jsonrpc': '2.0',
                'id': 6,
                'method': 'tools/call',
                'params': {
                    'name': 'registrar_decisao_editorial',
                    'arguments': {
                        'chave': chave_adi,
                        'decisao': 'ajustar_e_aprovar',
                        'revisor': 'Boni (via Claude Duet)',
                        'confirmacao_humana': False,
                        'dispositivo_id_final': 'art-1-inc-iii',
                    },
                },
            },
            {
                'jsonrpc': '2.0',
                'id': 7,
                'method': 'tools/call',
                'params': {
                    'name': 'registrar_decisao_editorial',
                    'arguments': {
                        'chave': chave_adi,
                        'decisao': 'ajustar_e_aprovar',
                        'revisor': 'Boni (via Claude Duet)',
                        'confirmacao_humana': True,
                        'dispositivo_id_final': 'art-1-inc-iii',
                    },
                },
            },
        ]
        entrada2 = io.StringIO('\n'.join(json.dumps(r) for r in req2) + '\n')
        saida2 = io.StringIO()
        servir_stdio(entrada=entrada2, saida=saida2, caminho_banco=self.banco)
        resps2 = [json.loads(linha) for linha in saida2.getvalue().splitlines() if linha.strip()]

        # Detalhar trouxe os subdispositivos do Art. 1º
        det = resps2[0]['result']['structuredContent']
        self.assertTrue(any(s['slug'] == 'art-1-inc-iii' for s in det['subdispositivos_sugeridos']))

        # confirmacao_humana=False foi bloqueado!
        self.assertTrue(resps2[1]['result']['isError'])
        self.assertIn('confirmacao_humana=true', resps2[1]['result']['content'][0]['text'])

        # confirmacao_humana=True publicou imediatamente!
        self.assertFalse(resps2[2]['result']['isError'])
        recibo = resps2[2]['result']['structuredContent']
        self.assertEqual(recibo['estado_final'], 'aprovado')
        self.assertEqual(recibo['dispositivo_slug'], 'art-1-inc-iii')

        # Confirma publicação direta no SQLite + FTS5 + proteção idempotente
        with conectar(self.banco, somente_leitura=True) as db:
            hit = db.execute(
                "SELECT julgado_id FROM fts_julgados WHERE fts_julgados MATCH 'quilombola'"
            ).fetchone()
            self.assertIsNotNone(hit)
            self.assertEqual(hit['julgado_id'], 'adi-8888')

        with self.assertRaises(ConflitoEditorialError):
            decidir_candidato(
                chave_adi, decisao='aprovar', revisor='Outro', caminho_banco=self.banco
            )

    def test_aviso_explicito_falha_gcs_e_isolamento_temporarios(self):
        import concurrent.futures
        import time
        from unittest.mock import patch

        from constituicao.persistencia_gcs import PersistenciaGCSError, enviar_snapshot_gcs

        executar_sentinela_stf(self.banco, transporte=_transporte_com_dois_acordaos)

        app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'REVISAO_TOKEN': 'tok-gcs-123',
            }
        )
        client = app.test_client()
        client.post('/revisao/entrar', data={'revisor': 'Boni', 'token': 'tok-gcs-123'})
        html_painel = client.get('/revisao').get_data(as_text=True)
        m_csrf = re.search(r'name="csrf_token" value="([^"]+)"', html_painel)
        assert m_csrf is not None
        csrf = m_csrf.group(1)

        headers_bearer = {'Authorization': 'Bearer tok-gcs-123'}
        cands = client.get('/api/revisao/candidatos', headers=headers_bearer).get_json()[
            'candidatos'
        ]
        cand_1, cand_2 = cands[0], cands[1]

        with patch(
            'constituicao.web.sincronizar_se_configurado',
            side_effect=PersistenciaGCSError('falha simulada GCS'),
        ):
            r_form = client.post(
                '/revisao/decidir',
                data={
                    'csrf_token': csrf,
                    'chave': cand_1['chave'],
                    'decisao': 'rejeitar',
                    'motivo': 'Teste falha GCS form',
                },
                follow_redirects=True,
            )
            self.assertEqual(r_form.status_code, 200)
            corpo_form = r_form.get_data(as_text=True)
            self.assertIn('GCS', corpo_form)
            self.assertIn('revisao-alerta erro', corpo_form)

            r_api = client.post(
                f'/api/revisao/candidatos/{cand_2["chave"]}/decisao',
                headers=headers_bearer,
                json={'decisao': 'rejeitar', 'revisor': 'Boni', 'motivo': 'Teste falha GCS api'},
            )
            self.assertEqual(r_api.status_code, 200)
            payload_api = r_api.get_json()
            self.assertIs(payload_api['sincronizado_gcs'], False)
            self.assertIn('falha simulada GCS', payload_api['aviso_gcs'])

        # Falha de I/O durante backup/sync GCS também não deve devolver HTTP 500
        executar_sentinela_stf(
            self.banco,
            transporte=lambda _payload: {
                'total': 1,
                'documentos': [
                    {
                        'id': 'sjur950099',
                        'titulo': 'ADI 9.999',
                        'classe': 'ADI',
                        'numero': '9999',
                        'orgao_julgador': 'Plenário',
                        'relator': 'Min. Teste',
                        'julgamento_data': '2026-11-25',
                        'publicacao_data': '2026-12-01',
                        'ementa': 'Teste de resiliência OSError no sync.',
                        'legislacao_citada_texto': 'CF-1988 ART-00001',
                    }
                ],
            },
        )
        cand_3 = client.get('/api/revisao/candidatos', headers=headers_bearer).get_json()[
            'candidatos'
        ][0]
        with patch(
            'constituicao.web.sincronizar_se_configurado',
            side_effect=OSError('disco cheio simulado'),
        ):
            r_io = client.post(
                f'/api/revisao/candidatos/{cand_3["chave"]}/decisao',
                headers=headers_bearer,
                json={'decisao': 'rejeitar', 'revisor': 'Boni', 'motivo': 'Teste OSError'},
            )
            self.assertEqual(r_io.status_code, 200)
            self.assertIs(r_io.get_json()['sincronizado_gcs'], False)

        # Uploads concorrentes ao GCS não colidem em arquivo temporário fixo
        enviados: list[str] = []

        def _enviar_lento(url: str, dados: bytes, headers: dict[str, str], timeout: float) -> None:
            time.sleep(0.05)
            enviados.append(url)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futs = [
                pool.submit(
                    enviar_snapshot_gcs,
                    bucket='meu-bucket',
                    origem=self.banco,
                    obter_token=lambda: 'tok',
                    enviar=_enviar_lento,
                )
                for _ in range(2)
            ]
            shas = [f.result() for f in futs]
        self.assertEqual(len(shas), 2)
        self.assertEqual(shas[0], shas[1])
        self.assertEqual(len(enviados), 4)


if __name__ == '__main__':
    unittest.main()
