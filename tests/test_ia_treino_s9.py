"""Testes S9 — Treino por Banca (FGV/Cebraspe), Caderno de Erros, v2, Panorama e Batch."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.ia.preaquecer_cache import gerar_jsonl_batch, importar_resultados_batch
from constituicao.ia.schema_estudo_ia import (
    PrecedentePanoramaItem,
    SaidaPanoramaDispositivo,
    validar_e_montar_panorama,
)
from constituicao.ia.schema_explicacao import (
    VERSAO_TEMPLATE_EXPLICACAO,
    SaidaDidaticaModelo,
    validar_e_montar_explicacao,
)
from constituicao.ia.schema_treino import (
    AlternativaQuestao,
    QuestaoCertoErrado,
    QuestaoMultiplaEscolha,
    SaidaBateriaCertoErrado,
    SaidaBateriaMultiplaEscolha,
    validar_bateria_treino,
)
from constituicao.ia.servico_explicacao import carregar_contexto_julgado
from constituicao.ia.servico_treino import (
    carregar_contexto_panorama,
    carregar_contexto_treino,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_concursos_s8 import _payload_s8


class IATreinoPanoramaS9Test(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        self.db_path = self.pasta / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        self.stripe = ProvedorStripeMemoria(webhook_secret='whsec_test')
        self.gemini = ClienteGeminiMemoria()
        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.db_path,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
                'STRIPE_PROVEDOR': self.stripe,
                'IA_CLIENTE_GEMINI': self.gemini,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _autenticar(
        self,
        *,
        uid: str,
        email: str,
        plano: str = 'pro_mensal',
        status: str = 'ativo',
        role: str = 'leitor',
    ) -> str:
        self.repo.salvar_usuario(
            Usuario(
                uid=uid,
                email=email,
                nome='Candidato S9',
                papel=role,
                plano=plano,
                status_assinatura=status,
                pro_ate='2099-01-01T00:00:00Z' if plano != 'gratuito' else None,
            )
        )
        self.auth.registrar_token(
            f'tok-{uid}',
            IdentidadeFirebase(
                uid=uid,
                email=email,
                nome='Candidato S9',
                email_verified=True,
                role=role,
            ),
        )
        resp = self.client.post(
            '/api/auth/sessao',
            json={'idToken': f'tok-{uid}'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(resp.status_code, 200)
        pg = self.client.get('/conta')
        html = pg.get_data(as_text=True)
        m = 'data-csrf="'
        i = html.index(m) + len(m)
        return html[i : html.index('"', i)]

    def test_validadores_fgv_cebraspe_v2_e_panorama(self) -> None:
        # 1. Explicação v2 bloqueia alucinação vinculante nos novos campos
        ctx_nao_vinc = carregar_contexto_julgado(
            'item-inc-iii', 'hc-999999', caminho_banco=self.db_path
        )
        self.assertIsNotNone(ctx_nao_vinc)
        self.assertFalse(ctx_nao_vinc.vinculante)
        self.assertEqual(VERSAO_TEMPLATE_EXPLICACAO, 'v2')
        saida_v2_ruim = SaidaDidaticaModelo(
            o_que_decidiu='A Turma examinou o caso concreto.',
            controversia_constitucional='Alcance da garantia no caso.',
            tese_e_fundamentos=['Orientação da Turma.', 'Aplicação concreta.'],
            impacto_na_constituicao='Interpreta o inciso no caso concreto.',
            na_pratica_e_provas=['Precedente persuasivo.', 'Atenção em provas.'],
            regra_e_excecao='Regra: tem efeito vinculante para toda a Administração.',
        )
        with self.assertRaises(ValueError):
            validar_e_montar_explicacao(ctx_nao_vinc, saida_v2_ruim, modelo='gemini-4-hydrogen')

        # 2. Cebraspe exige alternância C/E e bloqueia Markdown
        ctx_tr = carregar_contexto_treino('item-inc-iii', 'adpf-347', caminho_banco=self.db_path)
        self.assertIsNotNone(ctx_tr)
        q_c = QuestaoCertoErrado(
            tipo='certo_errado',
            enunciado='Segundo o STF na ADPF 347, há estado de coisas inconstitucional no país.',
            gabarito='C',
            comentario_gabarito='Correto conforme a decisão oficial registrada na base do STF.',
            pegadinha_explorada='Paráfrase direta da tese oficial.',
            fundamento_oficial='Art. 1º, III · ADPF 347',
        )
        with self.assertRaises(ValueError):
            validar_bateria_treino(
                ctx_tr,
                SaidaBateriaCertoErrado(
                    banca='cebraspe',
                    foco_resumido='Treino de teste sem alternância.',
                    questoes=[q_c, q_c, q_c],
                ),
                modelo='gemini-4-hydrogen',
                banca='cebraspe',
            )

        q_md = q_c.model_copy(
            update={
                'gabarito': 'E',
                'enunciado': 'Segundo o STF, é **proibido** aplicar a ADPF 347 ao caso.',
            }
        )
        with self.assertRaises(ValueError):
            validar_bateria_treino(
                ctx_tr,
                SaidaBateriaCertoErrado(
                    banca='cebraspe',
                    foco_resumido='Treino com negrito proibido.',
                    questoes=[q_c, q_md, q_c],
                ),
                modelo='gemini-4-hydrogen',
                banca='cebraspe',
            )

        # 3. FGV rejeita desequilíbrio de extensão nas alternativas
        alts_deseq = [
            AlternativaQuestao(
                letra='A',
                texto=(
                    'Aplica-se integralmente a orientação consolidada do STF na ADPF 347, '
                    'impondo providências estruturais coordenadas pelos Poderes Públicos '
                    'com fundamento direto na dignidade da pessoa humana prevista na CF/88.'
                ),
                justificativa_curta='Correta conforme precedente oficial.',
            ),
            AlternativaQuestao(
                letra='B',
                texto='Não se aplica ao caso concreto atual.',
                justificativa_curta='Incorreta por afastar o precedente.',
            ),
            AlternativaQuestao(
                letra='C',
                texto='Depende de decreto federal prévio.',
                justificativa_curta='Incorreta por criar requisito inexistente.',
            ),
            AlternativaQuestao(
                letra='D',
                texto='É competência exclusiva do município.',
                justificativa_curta='Incorreta por erro de competência.',
            ),
            AlternativaQuestao(
                letra='E',
                texto='Exige emenda constitucional nova.',
                justificativa_curta='Incorreta por exigir nova emenda.',
            ),
        ]
        q_fgv = QuestaoMultiplaEscolha(
            tipo='multipla_escolha',
            enunciado='João, defensor público, analisa situação prisional à luz da ADPF 347.',
            alternativas=alts_deseq,
            gabarito='A',
            comentario_gabarito='A alternativa A sintetiza corretamente a decisão da ADPF 347.',
            pegadinha_explorada='Desequilíbrio proposital de tamanho para testar o gate.',
            fundamento_oficial='Art. 1º, III · ADPF 347',
        )
        with self.assertRaises(ValueError):
            validar_bateria_treino(
                ctx_tr,
                SaidaBateriaMultiplaEscolha(
                    banca='fgv',
                    foco_resumido='Treino FGV com desequilíbrio.',
                    questoes=[q_fgv, q_fgv, q_fgv],
                ),
                modelo='gemini-4-hydrogen',
                banca='fgv',
            )

        # 4. Panorama rejeita julgado_id inventado fora da entrada
        ctx_pan = carregar_contexto_panorama('item-inc-iii', caminho_banco=self.db_path)
        self.assertIsNotNone(ctx_pan)
        saida_pan_ruim = SaidaPanoramaDispositivo(
            entendimento_atual_dominante='O STF consolidou parâmetros sobre dignidade humana.',
            evolucao_e_impacto_ec='Houve impacto da EC 45/2004 na leitura cronológica.',
            precedentes_obrigatorios=[
                PrecedentePanoramaItem(
                    julgado_id='adi-inventada-999',
                    titulo='ADI 999',
                    resumo_curto='Precedente inventado fora da base.',
                )
            ],
            pontos_mais_cobrados=['Dignidade humana.', 'Algemas e sistema prisional.'],
        )
        with self.assertRaises(ValueError):
            validar_e_montar_panorama(ctx_pan, saida_pan_ruim, modelo='gemini-4-hydrogen')

    def test_fluxo_treino_cache_caderno_erros_reporte_admin_e_panorama(self) -> None:
        csrf_1 = self._autenticar(uid='u-s9-1', email='u1@teste.com')

        # 1ª geração (Cebraspe) -> 1 chamada Vertex AI
        r1 = self.client.post(
            '/api/ia/treinar',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': 'adpf-347', 'banca': 'cebraspe'},
            headers={'X-CSRF-Token': csrf_1},
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()
        self.assertFalse(d1['cache_hit'])
        self.assertEqual(self.gemini.total_chamadas, 1)
        self.assertEqual(len(d1['bateria']['questoes']), 3)

        # 2º usuário pede a mesma bateria -> cache hit (0 novas chamadas)
        csrf_2 = self._autenticar(uid='u-s9-2', email='u2@teste.com')
        r2 = self.client.post(
            '/api/ia/treinar',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': 'adpf-347', 'banca': 'cebraspe'},
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.get_json()['cache_hit'])
        self.assertEqual(self.gemini.total_chamadas, 1)

        # Treino por dispositivo inteiro (julgado_id=None, FGV)
        r_disp = self.client.post(
            '/api/ia/treinar',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': None, 'banca': 'fgv'},
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_disp.status_code, 200)
        self.assertEqual(r_disp.get_json()['bateria']['banca'], 'fgv')
        self.assertEqual(self.gemini.total_chamadas, 2)

        # Responder errado -> salva no Caderno de Erros
        q0 = d1['bateria']['questoes'][0]
        resp_errada = 'E' if q0['gabarito'] == 'C' else 'C'
        r_resp = self.client.post(
            '/api/conta/treino/responder',
            json={
                'dispositivo_slug': 'inc-iii',
                'julgado_id': 'adpf-347',
                'banca': 'cebraspe',
                'questao_hash': q0['questao_hash'],
                'enunciado': q0['enunciado'],
                'resposta_usuario': resp_errada,
                'gabarito': q0['gabarito'],
                'comentario': q0['comentario_gabarito'],
                'pegadinha': q0['pegadinha_explorada'],
                'erro_causal': q0['erro_causal_tipico'],
            },
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_resp.status_code, 200)
        erro_id = r_resp.get_json()['erro_registrado']['id']

        pg_erros = self.client.get('/conta/erros')
        self.assertEqual(pg_erros.status_code, 200)
        self.assertIn('Caderno de Erros', pg_erros.get_data(as_text=True))

        r_patch = self.client.patch(
            f'/api/conta/erros/{erro_id}',
            json={'status': 'revisado'},
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_patch.status_code, 200)
        self.assertEqual(r_patch.get_json()['erro']['status'], 'revisado')

        # LGPD inclui erros_treino
        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        self.assertEqual(len(r_lgpd.get_json()['erros_treino']), 1)

        # Reportar erro na questão + resolver no /admin/ia invalidando cache
        r_rep = self.client.post(
            '/api/ia/treinar/reportar',
            json={
                'chave_cache': d1['chave_cache'],
                'dispositivo_slug': 'inc-iii',
                'julgado_id': 'adpf-347',
                'banca': 'cebraspe',
                'questao_indice': 0,
                'motivo': 'Redação ambígua no item 1.',
            },
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_rep.status_code, 201)
        rep_id = r_rep.get_json()['reporte']['id']

        # Panorama STF com cache compartilhado
        r_pan1 = self.client.post(
            '/api/ia/panorama',
            json={'dispositivo_id': 'item-inc-iii'},
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_pan1.status_code, 200)
        self.assertFalse(r_pan1.get_json()['cache_hit'])
        r_pan2 = self.client.post(
            '/api/ia/panorama',
            json={'dispositivo_id': 'item-inc-iii'},
            headers={'X-CSRF-Token': csrf_2},
        )
        self.assertEqual(r_pan2.status_code, 200)
        self.assertTrue(r_pan2.get_json()['cache_hit'])

        # Owner vê reporte em /admin/ia e invalida cache
        csrf_owner = self._autenticar(uid='u-owner', email='owner@teste.com', role='owner')
        pg_adm = self.client.get('/admin/ia')
        self.assertEqual(pg_adm.status_code, 200)
        self.assertIn('Redação ambígua no item 1.', pg_adm.get_data(as_text=True))

        r_res = self.client.post(
            f'/api/admin/ia/reportes/{rep_id}/resolver',
            json={'chave_cache': d1['chave_cache'], 'motivo': 'Cache invalidado após revisão'},
            headers={'X-CSRF-Token': csrf_owner},
        )
        self.assertEqual(r_res.status_code, 200)
        self.assertIsNone(self.repo.obter_cache_ia_generico('questoes_ia', d1['chave_cache']))

    def test_preaquecimento_batch_jsonl_e_importacao(self) -> None:
        jsonl_in = self.pasta / 'batch_in.jsonl'
        res_gen = gerar_jsonl_batch(
            caminho_saida=jsonl_in,
            bancas=('cebraspe', 'fgv'),
            limite=10,
            caminho_banco=self.db_path,
        )
        self.assertGreaterEqual(res_gen['pares'], 1)
        self.assertGreaterEqual(res_gen['explicacoes'], 1)
        self.assertGreaterEqual(res_gen['treinos'], 2)

        # Simula saída do Batch (1 explicação válida + 1 treino Cebraspe válido + 1 linha inválida)
        linhas_in = [json.loads(ln) for ln in jsonl_in.read_text(encoding='utf-8').splitlines()]
        exp_req = next(ln for ln in linhas_in if ln['custom_id'].startswith('exp|'))
        tr_req = next(ln for ln in linhas_in if ln['custom_id'].endswith('|cebraspe'))
        _, d_id, j_id = exp_req['custom_id'].split('|')
        ctx_exp = carregar_contexto_julgado(d_id, j_id, caminho_banco=self.db_path)
        ctx_tr = carregar_contexto_treino(d_id, j_id, caminho_banco=self.db_path)

        saida_exp = self.gemini.gerar_explicacao(ctx_exp).saida.model_dump_json()
        saida_tr = self.gemini.gerar_treino(ctx_tr, 'cebraspe').saida.model_dump_json()

        jsonl_out = self.pasta / 'batch_out.jsonl'
        jsonl_out.write_text(
            '\n'.join(
                [
                    json.dumps({'custom_id': exp_req['custom_id'], 'response_text': saida_exp}),
                    json.dumps({'custom_id': tr_req['custom_id'], 'response_text': saida_tr}),
                    json.dumps({'custom_id': 'treino|invalido', 'response_text': '{}'}),
                ]
            ),
            encoding='utf-8',
        )
        res_imp = importar_resultados_batch(
            caminho_jsonl_saida=jsonl_out,
            repo=self.repo,
            caminho_banco=self.db_path,
        )
        self.assertEqual(res_imp['explicacoes_importadas'], 1)
        self.assertEqual(res_imp['treinos_importados'], 1)
        self.assertEqual(res_imp['rejeitados'], 1)


if __name__ == '__main__':
    unittest.main()
