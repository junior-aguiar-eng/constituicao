"""Testes TDD da Etapa S5 — "Entenda melhor com IA" (Vertex AI gemini-4-hydrogen, cache, cotas)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario, calcular_direitos_plano
from constituicao.contas.repositorio import CircuitBreakerIAError, RepositorioMemoria
from constituicao.ia.cliente_gemini import (
    ClienteGeminiError,
    ClienteGeminiMemoria,
    ClienteGeminiVertex,
)
from constituicao.ia.schema_explicacao import (
    ContextoJulgadoIA,
    SaidaDidaticaModelo,
    construir_ficha_tecnica,
    gerar_hash_fonte,
    validar_e_montar_explicacao,
)
from constituicao.ia.servico_explicacao import ServicoExplicacaoIA, carregar_contexto_julgado
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def _payload_s5() -> dict:
    dados = _payload_denso(8)
    dados['itens'][2]['texto'] = (
        'Art. 1º — A República Federativa do Brasil (Redação dada pela EC 90/2015).'
    )
    return dados


class ExplicacaoIAS5Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s5(), self.banco, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth_fake = ProvedorAuthMemoria()
        self.auth_fake.registrar_token(
            'tok-u1',
            IdentidadeFirebase(
                uid='uid-u1',
                email='estudante1@exemplo.com',
                nome='Estudante 1',
                email_verified=True,
                role='leitor',
            ),
        )
        self.auth_fake.registrar_token(
            'tok-u2',
            IdentidadeFirebase(
                uid='uid-u2',
                email='estudante2@exemplo.com',
                nome='Estudante 2',
                email_verified=True,
                role='leitor',
            ),
        )
        self.gemini_fake = ClienteGeminiMemoria(modelo='gemini-4-hydrogen')

        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_fake,
                'IA_CLIENTE_GEMINI': self.gemini_fake,
                'IA_MODELO_GEMINI': 'gemini-4-hydrogen',
                'IA_COTA_GRATUITO': 2,
                'IA_COTA_PRO': 150,
                'IA_LIMITE_GLOBAL_GERACOES_MES': 10,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def _logar(self, token: str) -> str:
        r = self.client.post(
            '/api/auth/sessao',
            json={'idToken': token, 'aceitouTermos': True},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r.status_code, 200)
        return str(r.get_json()['csrf_token'])

    def test_schema_ficha_tecnica_hash_e_validador_anti_alucinacao(self):
        ctx_nao_vinc = ContextoJulgadoIA(
            dispositivo_id='item-4',
            dispositivo_slug='art-1',
            dispositivo_rotulo='Art. 1º',
            dispositivo_texto='Art. 1º — A República Federativa do Brasil (EC 90/2015).',
            marcos_emenda=[{'rotulo': 'EC 90/2015', 'ano': 2015, 'acao': 'alterado'}],
            julgado_id='re-1234',
            titulo='RE 1.234',
            classe='RE',
            categoria_stf='Jurisprudência correlata',
            cat_curto='Correlato',
            vinculante=False,
            orgao='1ª Turma',
            relator='Min. Exemplo',
            julgamento='10/05/2010',
            publicacao='DJE 20/05/2010',
            ano=2010,
            tema=None,
            sintese='Interpretação em caso concreto.',
            citacao='RE 1.234, 1ª T, j. 10-5-2010.',
            divergencia_data={'julgamento': {'captura': '10/05/2010', 'indice_stf': '11/05/2010'}},
        )

        ficha = construir_ficha_tecnica(ctx_nao_vinc)
        self.assertEqual(ficha['tribunal'], 'Supremo Tribunal Federal (STF)')
        self.assertEqual(ficha['classe'], 'RE')
        self.assertEqual(ficha['orgao'], '1ª Turma')
        self.assertEqual(ficha['relator'], 'Min. Exemplo')
        self.assertIn('persuasivo', ficha['forca_do_precedente'].lower())

        # Hash muda quando texto do dispositivo muda (ex.: nova EC)
        h1 = gerar_hash_fonte(ctx_nao_vinc)
        ctx_alt = dataclasses.replace(ctx_nao_vinc, dispositivo_texto='Alterado')
        self.assertNotEqual(h1, gerar_hash_fonte(ctx_alt))

        # Validador rejeita alucinação de "efeito vinculante erga omnes" quando vinculante=False
        saida_alucinada = SaidaDidaticaModelo(
            o_que_decidiu='O STF fixou tese com efeito vinculante erga omnes neste recurso.',
            controversia_constitucional='Discutiu-se o alcance do Art. 1º.',
            tese_e_fundamentos=['Fundamento A.', 'Fundamento B.'],
            impacto_na_constituicao='Aplica o Art. 1º ao caso concreto.',
            na_pratica_e_provas=['Vale para o caso.', 'Cobrança sobre alcance do princípio.'],
            pontos_de_atencao=['Conferir inteiro teor.'],
        )
        with self.assertRaises(ValueError):
            validar_e_montar_explicacao(ctx_nao_vinc, saida_alucinada, modelo='gemini-4-hydrogen')

        # Saída válida recebe avisos determinísticos (pré-EC + Turma + divergência + rodapé fixo)
        saida_ok = SaidaDidaticaModelo(
            o_que_decidiu='A 1ª Turma interpretou o alcance do Art. 1º no caso concreto.',
            controversia_constitucional=(
                'Discutiu-se a aplicação do dispositivo à situação narrada.'
            ),
            tese_e_fundamentos=['Fundamento A.', 'Fundamento B.'],
            impacto_na_constituicao='Delimita o alcance do Art. 1º na hipótese examinada.',
            na_pratica_e_provas=[
                'Precedente persuasivo da 1ª Turma.',
                'Útil como referência argumentativa.',
            ],
            pontos_de_atencao=[],
        )
        montada = validar_e_montar_explicacao(ctx_nao_vinc, saida_ok, modelo='gemini-4-hydrogen')
        self.assertIn('ficha_tecnica', montada)
        self.assertIn('limites_da_fonte', montada)
        texto_atencao = ' '.join(montada['pontos_de_atencao'])
        self.assertIn('EC 90/2015', texto_atencao)
        self.assertIn('não vinculante', texto_atencao.lower())
        self.assertIn('divergência de data', texto_atencao.lower())

    def _explicar(self, ctx, *, limite=10):
        usuario = Usuario(uid='uid-u1', email='estudante1@exemplo.com')
        servico = ServicoExplicacaoIA(
            repo=self.repo, cliente_gemini=self.gemini_fake, limite_global_mes=limite
        )
        return servico.explicar(
            usuario=usuario,
            direitos=calcular_direitos_plano(usuario),
            ctx=ctx,
            competencia='2026-12',
        )

    def test_correcao_de_publicacao_atualiza_ficha_sem_novo_debito(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        self._explicar(ctx)
        corrigido = dataclasses.replace(ctx, publicacao='DJE 11/12/2026')
        resultado = self._explicar(corrigido)
        self.assertEqual(resultado['explicacao']['ficha_tecnica']['publicacao'], 'DJE 11/12/2026')
        self.assertEqual(resultado['uso_ia']['consumidos'], 1)

    def test_falha_ao_persistir_cache_estorna_apenas_debito_novo(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        with (
            patch.object(self.repo, 'salvar_explicacao_ia_cache', side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self._explicar(ctx)
        uso = self.repo.obter_uso_ia('uid-u1', '2026-12', limite=5)
        self.assertEqual(uso.consumidos, 0)
        self.assertEqual(uso.desbloqueados_mes, [])
        self._explicar(ctx)
        with (
            patch.object(self.repo, 'salvar_explicacao_ia_cache', side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self._explicar(dataclasses.replace(ctx, sintese='Texto corrigido.'))
        self.assertEqual(self.repo.obter_uso_ia('uid-u1', '2026-12', limite=5).consumidos, 1)

    def test_falha_na_metrica_de_cache_nao_deixa_debito_sem_resposta(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        self._explicar(ctx)
        csrf = self._logar('tok-u2')
        with (
            patch.object(self.repo, 'registrar_cache_hit_ia_global', side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.client.post(
                '/api/ia/explicar',
                json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
                headers={'X-CSRF-Token': csrf},
            )
        self.assertEqual(self.client.get('/api/conta/me').get_json()['uso_ia']['consumidos'], 0)

    def test_ultima_geracao_global_e_reservada_antes_de_chamar_provedor(self):
        primeiro = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        segundo = carregar_contexto_julgado('item-7', 'sv-56', caminho_banco=self.banco)
        gerar = self.gemini_fake.gerar_explicacao

        def gerar_com_requisicao_concorrente(ctx):
            if ctx == primeiro:
                # Intercala a segunda requisição enquanto a primeira ainda aguarda o provedor.
                with self.assertRaises(CircuitBreakerIAError):
                    self._explicar(segundo, limite=1)
            return gerar(ctx)

        with patch.object(self.gemini_fake, 'gerar_explicacao', gerar_com_requisicao_concorrente):
            self._explicar(primeiro, limite=1)
        self.assertEqual(self.gemini_fake.total_chamadas, 1)
        met = self.repo.obter_metricas_ia_mensal('2026-12')
        self.assertEqual(met['geracoes_novas'], 1)
        self.assertEqual(met['tokens_entrada_total'], 780)
        self.assertEqual(met['tokens_saida_total'], 420)
        self.assertEqual(self.repo.obter_uso_ia('uid-u1', '2026-12', limite=5).consumidos, 1)

    def test_validador_distingue_afirmacao_e_negacao(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        ctx = dataclasses.replace(ctx, vinculante=False, categoria_stf='Outros', cat_curto='Outros')
        saida = self.gemini_fake.gerar_explicacao(ctx).saida
        for frase in (
            'Este precedente não possui efeito vinculante.',
            'Sem força vinculante geral.',
            'Não se trata de precedente vinculante.',
            'Não vincula os demais órgãos.',
        ):
            with self.subTest(frase=frase):
                saida.o_que_decidiu = frase
                validar_e_montar_explicacao(ctx, saida, modelo='teste')
        for frase in (
            'Este precedente possui força vinculante para toda a Administração.',
            'O acórdão vincula todos os tribunais.',
            'O precedente é de observância obrigatória.',
            'Não há dúvida de que possui efeito vinculante.',
        ):
            with self.subTest(frase=frase), self.assertRaises(ValueError):
                saida.o_que_decidiu = frase
                validar_e_montar_explicacao(ctx, saida, modelo='teste')

    def test_validador_tambem_verifica_pontos_de_atencao(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        ctx = dataclasses.replace(ctx, vinculante=False, categoria_stf='Outros', cat_curto='Outros')
        saida = self.gemini_fake.gerar_explicacao(ctx).saida
        saida.pontos_de_atencao = ['A decisão tem efeito vinculante.']
        with self.assertRaises(ValueError):
            validar_e_montar_explicacao(ctx, saida, modelo=self.gemini_fake.modelo)

    def test_hydrogen_usa_nivel_low_e_contabiliza_raciocinio(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        resposta = self.gemini_fake.gerar_explicacao(ctx).saida.model_dump_json()
        with patch('google.genai.Client') as sdk:
            gerar = sdk.return_value.models.generate_content
            gerar.return_value = SimpleNamespace(
                text=resposta,
                usage_metadata=SimpleNamespace(
                    prompt_token_count=120, candidates_token_count=90, thoughts_token_count=22
                ),
            )
            resultado = ClienteGeminiVertex(project='demo-local').gerar_explicacao(ctx)
            config = gerar.call_args.kwargs['config']
            self.assertIsNone(config.thinking_config.thinking_budget)
            self.assertEqual(config.thinking_config.thinking_level, 'LOW')
            # A resposta de homologação usou 1.572 tokens, incluindo o raciocínio.
            self.assertGreaterEqual(config.max_output_tokens, 1572)
            self.assertEqual(resultado.tokens_saida, 112)

    def test_cliente_gemini_normaliza_path_modelo_respeita_config_e_reporta_finish_reason(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        with patch('google.genai.Client') as sdk:
            gerar = sdk.return_value.models.generate_content
            gerar.return_value = SimpleNamespace(
                text='{"truncado":',
                candidates=[SimpleNamespace(finish_reason='MAX_TOKENS')],
                usage_metadata=SimpleNamespace(
                    prompt_token_count=100, candidates_token_count=500, thoughts_token_count=300
                ),
            )
            cliente = ClienteGeminiVertex(
                project='demo-local',
                modelo='publishers/google/models/gemini-4-hydrogen',
                thinking_level='medium',
                max_output_tokens=4096,
            )
            with self.assertRaises(ClienteGeminiError) as exc_ctx:
                cliente.gerar_explicacao(ctx)
            config = gerar.call_args.kwargs['config']
            self.assertEqual(config.thinking_config.thinking_level, 'MEDIUM')
            self.assertEqual(config.max_output_tokens, 4096)
            self.assertIn('MAX_TOKENS', str(exc_ctx.exception))
            self.assertEqual(exc_ctx.exception.tokens_saida, 800)

    def test_resposta_invalida_com_tokens_preserva_teto_global_e_estorna_usuario(self):
        ctx = carregar_contexto_julgado('item-7', 'sv-11', caminho_banco=self.banco)
        with patch('google.genai.Client') as sdk:
            sdk.return_value.models.generate_content.return_value = SimpleNamespace(
                text='{"incompleto":',
                usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=10),
            )
            self.gemini_fake = ClienteGeminiVertex(project='demo-local')
            with self.assertRaises(ClienteGeminiError):
                self._explicar(ctx, limite=1)
            self.assertEqual(self.repo.obter_uso_ia('uid-u1', '2026-12', limite=5).consumidos, 0)
            met = self.repo.obter_metricas_ia_mensal('2026-12')
            self.assertEqual(met['geracoes_novas'], 1)
            self.assertEqual(met['tokens_entrada_total'], 120)
            self.assertEqual(met['tokens_saida_total'], 10)
            self.assertEqual(met['erros'], 1)
            with self.assertRaises(CircuitBreakerIAError):
                self._explicar(ctx, limite=1)

    def test_fluxo_api_cache_compartilhado_reabertura_gratuita_e_cota_429(self):
        # 1. Anônimo -> 401 com convite limpo
        r_anon = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
        )
        self.assertEqual(r_anon.status_code, 401)
        self.assertTrue(r_anon.get_json().get('requer_login'))
        self.assertEqual(r_anon.headers.get('Cache-Control'), 'private, no-store')

        # 2. Autenticado sem CSRF -> 403
        csrf1 = self._logar('tok-u1')
        self.assertEqual(
            self.client.post(
                '/api/ia/explicar',
                json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            ).status_code,
            403,
        )

        # 3. Primeira geração: chama Vertex AI, consome 1/2, grava cache
        r1 = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()
        self.assertEqual(d1['origem'], 'gerada')
        self.assertFalse(d1['ja_desbloqueado'])
        self.assertEqual(d1['modelo'], 'gemini-4-hydrogen')
        self.assertEqual(d1['uso_ia']['consumidos'], 1)
        self.assertEqual(d1['uso_ia']['restantes'], 1)
        self.assertEqual(self.gemini_fake.total_chamadas, 1)
        self.assertIn('ficha_tecnica', d1['explicacao'])
        self.assertIn('o_que_decidiu', d1['explicacao'])
        self.assertIn('controversia_constitucional', d1['explicacao'])
        self.assertIn('tese_e_fundamentos', d1['explicacao'])
        self.assertIn('impacto_na_constituicao', d1['explicacao'])
        self.assertIn('na_pratica_e_provas', d1['explicacao'])
        self.assertIn('pontos_de_atencao', d1['explicacao'])
        self.assertIn('limites_da_fonte', d1['explicacao'])

        # 4. Reabrir o mesmo julgado no mesmo mês NÃO desconta cota e NÃO chama Vertex AI
        r1_re = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r1_re.status_code, 200)
        d1_re = r1_re.get_json()
        self.assertTrue(d1_re['ja_desbloqueado'])
        self.assertEqual(d1_re['origem'], 'cache')
        self.assertEqual(d1_re['uso_ia']['consumidos'], 1)
        self.assertEqual(self.gemini_fake.total_chamadas, 1)

        # 5. Segundo julgado esgota cota gratuita (2/2)
        r2 = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-56'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json()['uso_ia']['restantes'], 0)
        self.assertEqual(self.gemini_fake.total_chamadas, 2)

        # 6. Terceiro julgado inédito -> 429 com CTA Pro e dados de reset
        r3 = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-4', 'julgado_id': 'adi-1001'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r3.status_code, 429)
        d3 = r3.get_json()
        self.assertTrue(d3['requer_pro'])
        self.assertEqual(d3['uso_ia']['consumidos'], 2)
        self.assertEqual(d3['uso_ia']['restantes'], 0)

        # 7. Mesmo com cota zerada, reabrir julgado já desbloqueado no mês continua funcionando!
        r_re_zero = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r_re_zero.status_code, 200)
        self.assertTrue(r_re_zero.get_json()['ja_desbloqueado'])

        # 8. Outro usuário (u2) aproveita cache compartilhado (0 nova chamada Vertex AI)
        csrf2 = self._logar('tok-u2')
        r_u2 = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf2},
        )
        self.assertEqual(r_u2.status_code, 200)
        self.assertEqual(r_u2.get_json()['origem'], 'cache')
        self.assertEqual(self.gemini_fake.total_chamadas, 2)

    def test_estorno_em_erro_vertex_e_circuit_breaker_preserva_cache(self):
        csrf1 = self._logar('tok-u1')

        # 1. Erro simulado na Vertex AI estorna o crédito do usuário atomicamente
        self.gemini_fake.falhar_proxima = True
        r_err = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r_err.status_code, 502)
        me = self.client.get('/api/conta/me').get_json()
        self.assertEqual(me['uso_ia']['consumidos'], 0)

        # 2. Circuit breaker = 1 geração inédita/mês
        self.app.config['IA_LIMITE_GLOBAL_GERACOES_MES'] = 1
        r_ok = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r_ok.status_code, 200)

        # Próxima geração INÉDITA é bloqueada pelo circuit breaker (503) e estorna crédito
        r_cb = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-56'},
            headers={'X-CSRF-Token': csrf1},
        )
        self.assertEqual(r_cb.status_code, 503)
        me2 = self.client.get('/api/conta/me').get_json()
        self.assertEqual(me2['uso_ia']['consumidos'], 1)

        # Mas outro usuário acessando julgado JÁ CACHEADO continua funcionando normalmente!
        csrf2 = self._logar('tok-u2')
        u2 = self.repo.obter_usuario('uid-u2')
        assert u2 is not None
        u2.plano = 'pro_mensal'
        u2.status_assinatura = 'ativo'
        u2.pro_ate = (
            (dt.datetime.now(dt.UTC) + dt.timedelta(days=30))
            .replace(microsecond=0)
            .isoformat()
            .replace('+00:00', 'Z')
        )
        self.repo.salvar_usuario(u2)
        r_cache_cb = self.client.post(
            '/api/ia/explicar',
            json={'dispositivo_id': 'item-7', 'julgado_id': 'sv-11'},
            headers={'X-CSRF-Token': csrf2},
        )
        self.assertEqual(r_cache_cb.status_code, 200)
        self.assertEqual(r_cache_cb.get_json()['origem'], 'cache')


if __name__ == '__main__':
    unittest.main()
