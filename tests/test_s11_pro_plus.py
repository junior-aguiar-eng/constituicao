"""Testes automatizados da Etapa S11: Plano Pro+ Aprovação, Tutor, Discursivas e Governança Dual."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ConfigPlanosStripe
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario, calcular_direitos_plano
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_concursos_s8 import _payload_s8


class TesteEtapaS11ProPlus(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'cf-s11.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.gemini = ClienteGeminiMemoria()

        self.u_free = Usuario(uid='u-free', email='free@teste.local', plano='gratuito')
        self.u_pro = Usuario(
            uid='u-pro',
            email='pro@teste.local',
            plano='pro_anual',
            status_assinatura='ativo',
        )
        self.u_plus = Usuario(
            uid='u-plus',
            email='plus@teste.local',
            plano='pro_plus_mensal',
            status_assinatura='ativo',
        )
        self.u_owner = Usuario(
            uid='u-owner',
            email='owner@teste.local',
            papel='owner',
            plano='gratuito',
        )
        for u in (self.u_free, self.u_pro, self.u_plus, self.u_owner):
            self.repo.salvar_usuario(u)

        self.auth_stub = ProvedorAuthMemoria()
        self.auth_stub.registrar_token(
            'tok-free', IdentidadeFirebase(uid='u-free', email='free@teste.local', nome='Free')
        )
        self.auth_stub.registrar_token(
            'tok-pro', IdentidadeFirebase(uid='u-pro', email='pro@teste.local', nome='Pro')
        )
        self.auth_stub.registrar_token(
            'tok-plus', IdentidadeFirebase(uid='u-plus', email='plus@teste.local', nome='Plus')
        )
        self.auth_stub.registrar_token(
            'tok-owner',
            IdentidadeFirebase(
                uid='u-owner', email='owner@teste.local', nome='Owner', role='owner'
            ),
        )
        self.app = criar_app(
            config={
                'DB_PATH': self.db_path,
                'TESTING': True,
                'SECRET_KEY': 'chave-teste-s11',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth_stub,
                'IA_CLIENTE_GEMINI': self.gemini,
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES': 50,
                'IA_LIMITE_GLOBAL_DEDICADA_MES': 20,
                'STRIPE_PRICE_PRO_PLUS_MENSAL': 'price_plus_m',
                'STRIPE_PRICE_PRO_PLUS_ANUAL': 'price_plus_a',
                'STRIPE_PRICE_PRO_PLUS_PIX_ANUAL': 'price_plus_pix',
            },
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _logar(self, token: str) -> str:
        r = self.client.post(
            '/api/auth/sessao',
            headers={'X-Requested-With': 'fetch'},
            json={'idToken': token},
        )
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        pg = self.client.get('/conta')
        html = pg.get_data(as_text=True)
        m = 'data-csrf="'
        i = html.index(m) + len(m)
        return html[i : html.index('"', i)]

    def test_tetos_independentes_intercalados(self):
        self.app.config.update(
            IA_LIMITE_GLOBAL_COMPARTILHADA_MES=1, IA_LIMITE_GLOBAL_DEDICADA_MES=1
        )
        h = {'X-CSRF-Token': self._logar('tok-plus')}
        for rota, status in [
            ('tutor', 200),
            ('flashcards', 201),
            ('flashcards', 503),
            ('tutor', 503),
        ]:
            r = self.client.post(
                '/api/ia/' + rota,
                headers=h,
                json={
                    'dispositivo_id': 'item-inc-iii',
                    'mensagem': 'Qual o alcance da regra?',
                    'julgado_id': 'adpf-347',
                },
            )
            self.assertEqual(r.status_code, status, r.get_json())

    def test_dispositivo_invalido_retorna_404(self):
        self.app.config['PROPAGATE_EXCEPTIONS'] = False
        h = {'X-CSRF-Token': self._logar('tok-plus')}
        for path in ('tutor', 'discursiva/gerar'):
            with self.subTest(path=path):
                r = self.client.post(
                    '/api/ia/' + path,
                    headers=h,
                    json={'dispositivo_id': 'nao-existe', 'mensagem': 'Minha dúvida'},
                )
                self.assertEqual(r.status_code, 404)

    def test_correcao_idempotente_e_concorrente(self):
        from unittest.mock import patch

        h = {'X-CSRF-Token': self._logar('tok-plus')}
        d = self.client.post(
            '/api/ia/discursiva/gerar', headers=h, json={'dispositivo_id': 'item-inc-iii'}
        ).get_json()['discursiva']

        def enviar(texto='Minha resposta com mais de trinta caracteres.'):
            return self.client.post(
                '/api/ia/discursiva/corrigir',
                headers=h,
                json={'discursiva_id': d['id'], 'resposta': texto},
            )

        real = self.gemini.corrigir_discursiva
        paralela = []

        def durante(**kw):
            if not paralela:
                paralela.append(None)
                paralela[0] = enviar().status_code
            return real(**kw)

        with patch.object(self.gemini, 'corrigir_discursiva', side_effect=durante):
            primeira = enviar()
        self.assertEqual(primeira.status_code, 200)
        self.assertEqual(paralela, [409])
        chamadas = self.gemini.total_chamadas
        self.assertEqual(enviar().get_json(), primeira.get_json())
        self.assertEqual(enviar('Outra resposta para a questão já corrigida.').status_code, 409)
        self.assertEqual(chamadas, self.gemini.total_chamadas)

    def test_contexto_prioriza_antes_de_paginar(self):
        from constituicao.db import conectar
        from constituicao.ia.servico_pro_plus import (
            carregar_contexto_discursiva,
            carregar_contexto_tutor,
        )
        from test_consultas import _payload_denso

        banco = Path(self._tmp.name) / 'denso.sqlite3'
        dados = _payload_denso(18)
        dados['itens'][2]['grupos'].append(
            {
                'categoria': 'Julgados correlatos',
                'registros': [
                    {
                        'texto': (
                            f'Decisão correlata [HC {998100 + i}, rel. min. Teste, '
                            'j. 15-3-2025, 1ª T, DJE de 25-3-2025.]'
                        ),
                        'links': [],
                    }
                    for i in range(12)
                ],
            }
        )
        ingerir_dados(dados, banco, ano_maximo=2026)
        with conectar(banco) as db:
            db.execute(
                'INSERT OR IGNORE INTO remissoes_internas'
                "(origem_id,destino_id,trecho_citado) VALUES ('item-4','item-7','inciso III')"
            )
            db.commit()
        tutor = carregar_contexto_tutor(
            'art-1', historico=[], pergunta='Teste', caminho_banco=banco
        )
        disc = carregar_contexto_discursiva(
            'art-1', banca='fgv', nivel='avancado', caminho_banco=banco
        )
        self.assertEqual(len(tutor.precedentes), 10)
        self.assertTrue(all('ADI' in p for p in tutor.precedentes))
        self.assertEqual(len(disc.precedentes), 8)
        self.assertTrue(all('ADI' in p for p in disc.precedentes))
        self.assertIn('/cf/art-1-inc-iii', str(tutor.remissoes_internas))
        citado = carregar_contexto_tutor(
            'item-7', historico=[], pergunta='Teste', caminho_banco=banco
        )
        self.assertIn('Citado por', str(citado.remissoes_internas))
        outro = carregar_contexto_tutor(
            'item-inc-iii', historico=[], pergunta='Teste', caminho_banco=self.db_path
        )
        self.assertTrue(outro.conexoes_stf)
        self.assertNotIn(' - 0 julgado', str(outro.conexoes_stf))

    def test_correcao_invalida_estorna_e_permite_nova_tentativa(self):
        from unittest.mock import patch

        h = {'X-CSRF-Token': self._logar('tok-plus')}
        d = self.client.post(
            '/api/ia/discursiva/gerar', headers=h, json={'dispositivo_id': 'item-inc-iii'}
        ).get_json()['discursiva']
        real = self.gemini.corrigir_discursiva

        def invalida(**kw):
            resultado = real(**kw)
            resultado.saida.itens[1].codigo = 'E1'
            return resultado

        def enviar():
            return self.client.post(
                '/api/ia/discursiva/corrigir',
                headers=h,
                json={
                    'discursiva_id': d['id'],
                    'resposta': 'Resposta com mais de trinta caracteres.',
                },
            )

        with patch.object(self.gemini, 'corrigir_discursiva', side_effect=invalida):
            self.assertEqual(enviar().status_code, 502)
        self.assertEqual(self.repo.obter_discursiva('u-plus', d['id']).status, 'aberta')
        from constituicao.contas.modelos import competencia_utc

        self.assertEqual(
            self.repo.obter_uso_ia_tipo(
                'u-plus', competencia_utc(), 'discursiva', limite=10
            ).consumidos,
            0,
        )
        self.assertEqual(enviar().status_code, 200)

    def test_espelho_exige_correspondencia_e_pesos(self):
        from constituicao.ia.schema_estudo_ia import consolidar_correcao_discursiva

        base = [
            {'codigo': 'A', 'criterio': 'Primeiro requisito', 'peso': 5},
            {'codigo': 'B', 'criterio': 'Outro requisito', 'peso': 5},
        ]
        saida = self.gemini.corrigir_discursiva(
            dispositivo_rotulo='Art. 1º',
            banca='fgv',
            enunciado='Teste',
            comandos=[],
            espelho=base,
            resposta_usuario='Texto',
        ).saida
        a, b = saida.itens
        for itens in ([a], [a, a], [a, b.model_copy(update={'codigo': 'X'})]):
            with self.subTest(itens=itens), self.assertRaises(ValueError):
                consolidar_correcao_discursiva(saida.model_copy(update={'itens': itens}), base)
        for invalido in ([base[0], base[0]], [base[0], dict(base[1], peso=3)]):
            with self.assertRaises(ValueError):
                consolidar_correcao_discursiva(saida, invalido)
        a.criterio = 'Texto trocado'
        self.assertEqual(
            consolidar_correcao_discursiva(saida, base)['itens'][0]['criterio'],
            'Primeiro requisito',
        )

    def test_item_falso_pode_conter_distrator_sobre_vinculacao(self):
        from constituicao.ia.schema_treino import validar_bateria_treino
        from constituicao.ia.servico_treino import carregar_contexto_treino

        ctx = carregar_contexto_treino('item-inc-iii', 'hc-999999', caminho_banco=self.db_path)
        self.assertFalse(ctx.vinculante)
        saida = self.gemini.gerar_treino(ctx, 'cebraspe').saida
        texto = 'Este precedente possui força vinculante para toda a Administração.'
        saida.questoes[1].enunciado = texto
        validar_bateria_treino(ctx, saida, modelo='teste', banca='cebraspe')
        saida.questoes[0].enunciado = texto
        with self.assertRaises(ValueError):
            validar_bateria_treino(ctx, saida, modelo='teste', banca='cebraspe')

    def test_exporta_historico_sem_limites_de_tela(self):
        from datetime import date, timedelta

        from constituicao.contas.modelos import DiscursivaEstudo, SessaoTutorIA

        self._logar('tok-plus')
        for i in range(205):
            self.repo.salvar_discursiva(
                'u-plus',
                DiscursivaEstudo(str(i), 'art-1', 'Art. 1º', 'FGV', 'avancado', 'Estudo', [], []),
            )
            self.repo.salvar_sessao_tutor('u-plus', SessaoTutorIA(str(i), 'art-1', 'Art. 1º'))
        for i in range(370):
            self.repo.registrar_sessao_estudo(
                'u-plus', data_iso=(date(2025, 1, 1) + timedelta(days=i)).isoformat()
            )
        dados = self.client.get('/api/conta/exportar-lgpd').get_json()
        for colecao in ('discursivas', 'sessoes_tutor'):
            self.assertEqual({d['id'] for d in dados[colecao]}, set(map(str, range(205))))
        self.assertEqual(len(dados['estudo_diario']), 370)

    def test_repetir_registro_preserva_erro_revisado(self):
        h = {'X-CSRF-Token': self._logar('tok-plus')}

        def enviar():
            return self.client.post(
                '/api/conta/treino/responder',
                headers=h,
                json={
                    'dispositivo_slug': 'art-1',
                    'enunciado': 'Questão para testar reenvio',
                    'resposta_usuario': 'E',
                    'gabarito': 'C',
                    'tentativa_id': 'mesma-tentativa',
                },
            ).get_json()['erro_registrado']

        erro = enviar()
        self.repo.atualizar_status_erro_treino('u-plus', erro['id'], 'revisado')
        self.assertEqual(enviar()['id'], erro['id'])
        self.assertEqual(len(self.repo.listar_erros_treino('u-plus')), 1)
        self.assertEqual(enviar()['status'], 'revisado')

    def test_validacao_rejeitada_conserva_tokens_e_estorna_cota(self):
        from unittest.mock import patch

        from constituicao.contas.modelos import competencia_utc

        h = {'X-CSRF-Token': self._logar('tok-plus')}
        for operacao, validar, tipo in [
            ('treinar', 'validar_bateria_treino', 'treinos'),
            ('panorama', 'validar_e_montar_panorama', 'panoramas'),
            ('flashcards', 'validar_flashcards_ia', 'flashcards'),
        ]:
            with self.subTest(operacao=operacao):
                comp = competencia_utc()
                antes = self.repo.obter_metricas_ia_mensal(comp)
                with patch(
                    'constituicao.ia.servico_treino.' + validar, side_effect=ValueError('simulação')
                ):
                    r = self.client.post(
                        '/api/ia/' + operacao,
                        headers=h,
                        json={
                            'dispositivo_id': 'item-inc-iii',
                            'julgado_id': 'adpf-347',
                            'banca': 'fgv',
                        },
                    )
                    self.assertEqual(r.status_code, 502)
                depois = self.repo.obter_metricas_ia_mensal(comp)
                self.assertEqual(
                    depois['geracoes_compartilhadas'], antes['geracoes_compartilhadas'] + 1
                )
                self.assertGreater(depois['tokens_entrada_total'], antes['tokens_entrada_total'])
                self.assertEqual(
                    self.repo.obter_uso_ia_tipo('u-plus', comp, tipo, limite=10).consumidos, 0
                )

    def test_falha_de_confirmacao_apos_gravacao_preserva_nota_e_cota(self):
        from unittest.mock import patch

        h = {'X-CSRF-Token': self._logar('tok-plus')}
        d = self.client.post(
            '/api/ia/discursiva/gerar', headers=h, json={'dispositivo_id': 'item-inc-iii'}
        ).get_json()['discursiva']

        def enviar():
            return self.client.post(
                '/api/ia/discursiva/corrigir',
                headers=h,
                json={
                    'discursiva_id': d['id'],
                    'resposta': 'Resposta com mais de trinta caracteres.',
                },
            )

        salvar = self.repo.finalizar_correcao

        def confirmar(*args):
            salvar(*args)
            raise TimeoutError('Confirmação perdida após persistência')

        with patch.object(self.repo, 'finalizar_correcao', side_effect=confirmar):
            r = enviar()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['uso_ia']['consumidos'], 1)
        self.assertEqual(enviar().get_json(), r.get_json())

    def test_panorama_misto_respeita_forca_individual(self):
        from constituicao.ia.schema_estudo_ia import validar_e_montar_panorama
        from constituicao.ia.servico_treino import carregar_contexto_panorama

        ctx = carregar_contexto_panorama('item-inc-iii', caminho_banco=self.db_path)
        self.assertTrue(ctx.tem_vinculantes)
        saida = self.gemini.gerar_panorama(ctx).saida
        item = next(p for p in saida.precedentes_obrigatorios if p.julgado_id == 'hc-999999')
        item.resumo_curto = 'O precedente tem força vinculante para a Administração.'
        with self.assertRaises(ValueError):
            validar_e_montar_panorama(ctx, saida, modelo='teste')

    def test_falha_na_leitura_de_cache_nao_consume(self):
        from unittest.mock import patch

        from constituicao.contas.modelos import competencia_utc

        h = {'X-CSRF-Token': self._logar('tok-plus')}
        with patch.object(self.repo, 'obter_cache_ia_generico', side_effect=TimeoutError()):
            for rota, tipo in [('treinar', 'treinos'), ('panorama', 'panoramas')]:
                with self.subTest(rota=rota):
                    resposta = self.client.post(
                        '/api/ia/' + rota,
                        headers=h,
                        json={
                            'dispositivo_id': 'item-inc-iii',
                            'julgado_id': 'adpf-347',
                            'banca': 'fgv',
                        },
                    )
                    self.assertEqual(resposta.status_code, 503)
                    uso = self.repo.obter_uso_ia_tipo('u-plus', competencia_utc(), tipo, limite=10)
                    self.assertEqual(uso.consumidos, 0)

    def test_direitos_pro_plus_e_config_stripe(self) -> None:
        d_free = calcular_direitos_plano(self.u_free)
        d_pro = calcular_direitos_plano(self.u_pro)
        d_plus = calcular_direitos_plano(self.u_plus)
        d_owner = calcular_direitos_plano(self.u_owner)

        self.assertFalse(d_free.eh_pro_plus)
        self.assertEqual(d_free.cota_tutor_mensal, 0)
        self.assertFalse(d_pro.eh_pro_plus)
        self.assertEqual(d_pro.cota_discursiva_mensal, 0)
        self.assertTrue(d_plus.eh_pro)
        self.assertTrue(d_plus.eh_pro_plus)
        self.assertEqual(d_plus.cota_tutor_mensal, 40)
        self.assertEqual(d_plus.cota_discursiva_mensal, 10)
        self.assertTrue(d_owner.eh_pro_plus)

        cfg = ConfigPlanosStripe(
            price_pro_plus_mensal='price_plus_m',
            price_pro_plus_anual='price_plus_a',
            price_pro_plus_pix_anual='price_plus_pix',
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_mensal'), ('price_plus_m', 'subscription', None)
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_anual'), ('price_plus_a', 'subscription', None)
        )
        self.assertEqual(
            cfg.resolver_checkout('pro_plus_pix_anual'), ('price_plus_pix', 'payment', ['pix'])
        )
        self.assertEqual(cfg.plano_por_price_id('price_plus_a'), 'pro_plus_anual')

    def test_rbac_bloqueia_free_e_pro_no_tutor_e_discursivas(self) -> None:
        for tok in ('tok-free', 'tok-pro'):
            csrf = self._logar(tok)
            r_tut = self.client.post(
                '/api/ia/tutor',
                headers={'X-CSRF-Token': csrf},
                json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'Qual o alcance da regra?'},
            )
            self.assertEqual(r_tut.status_code, 403)
            self.assertTrue(r_tut.get_json().get('requer_pro_plus'))

            r_disc = self.client.post(
                '/api/ia/discursiva/gerar',
                headers={'X-CSRF-Token': csrf},
                json={'dispositivo_id': 'item-inc-iii', 'banca': 'fgv', 'nivel': 'intermediario'},
            )
            self.assertEqual(r_disc.status_code, 403)
            self.assertTrue(r_disc.get_json().get('requer_pro_plus'))

    def test_tutor_multiturno_limite_8_turnos_e_800_chars(self) -> None:
        csrf = self._logar('tok-plus')

        # Mensagem acima de 800 chars rejeitada
        r_long = self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf},
            json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'A' * 805},
        )
        self.assertEqual(r_long.status_code, 400)

        # 8 turnos na mesma sessão debitam apenas 1 sessão na cota mensal
        sessao_id = None
        for turno in range(1, 9):
            r = self.client.post(
                '/api/ia/tutor',
                headers={'X-CSRF-Token': csrf},
                json={
                    'dispositivo_id': 'item-inc-iii',
                    'mensagem': f'Pergunta constitucional turno {turno}?',
                    'sessao_id': sessao_id,
                },
            )
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            dados = r.get_json()
            sessao_id = dados['sessao_id']
            self.assertEqual(dados['turnos_usuario'], turno)
            self.assertEqual(dados['uso_ia']['consumidos'], 1)
            self.assertTrue(dados['citacoes_oficiais'][0]['url'].startswith('/cf/'))

        # 9º turno na mesma sessão deve retornar 400
        r9 = self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf},
            json={
                'dispositivo_id': 'item-inc-iii',
                'mensagem': 'Nona pergunta na mesma sessão?',
                'sessao_id': sessao_id,
            },
        )
        self.assertEqual(r9.status_code, 400)

    def test_discursiva_gerar_oculta_espelho_e_corrigir_revela_nota(self) -> None:
        csrf = self._logar('tok-plus')
        r_gen = self.client.post(
            '/api/ia/discursiva/gerar',
            headers={'X-CSRF-Token': csrf},
            json={'dispositivo_id': 'item-inc-iii', 'banca': 'fgv', 'nivel': 'avancado'},
        )
        self.assertEqual(r_gen.status_code, 201, r_gen.get_data(as_text=True))
        disc = r_gen.get_json()['discursiva']
        self.assertEqual(disc['status'], 'aberta')
        self.assertEqual(disc['espelho'], [])
        self.assertGreaterEqual(len(disc['comandos']), 2)

        r_cor = self.client.post(
            '/api/ia/discursiva/corrigir',
            headers={'X-CSRF-Token': csrf},
            json={
                'discursiva_id': disc['id'],
                'resposta': (
                    'Conforme o Art. 5º da Constituição Federal de 1988 e a jurisprudência '
                    'consolidada do Supremo Tribunal Federal, o ato normativo viola diretamente '
                    'as garantias fundamentais e ultrapassa os limites constitucionais.'
                ),
            },
        )
        self.assertEqual(r_cor.status_code, 200, r_cor.get_data(as_text=True))
        res = r_cor.get_json()
        self.assertEqual(res['discursiva']['status'], 'corrigida')
        self.assertGreater(len(res['discursiva']['espelho']), 0)
        self.assertIsNotNone(res['discursiva']['nota_obtida'])
        self.assertEqual(res['uso_ia']['consumidos'], 1)

        # Página /conta/discursivas renderiza com sucesso
        r_pg = self.client.get('/conta/discursivas')
        self.assertEqual(r_pg.status_code, 200)
        self.assertIn('Corretor de Discursivas', r_pg.get_data(as_text=True))

    def test_governanca_dual_admin_e_lgpd_completo(self) -> None:
        csrf_plus = self._logar('tok-plus')
        self.client.post(
            '/api/ia/tutor',
            headers={'X-CSRF-Token': csrf_plus},
            json={'dispositivo_id': 'item-inc-iii', 'mensagem': 'Qual o efeito vinculante?'},
        )
        self.client.post(
            '/api/ia/discursiva/gerar',
            headers={'X-CSRF-Token': csrf_plus},
            json={'dispositivo_id': 'item-inc-iii', 'banca': 'cebraspe', 'nivel': 'intermediario'},
        )

        # Exportação LGPD inclui sessoes_tutor e discursivas
        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        pacote = r_lgpd.get_json()
        self.assertEqual(len(pacote['sessoes_tutor']), 1)
        self.assertEqual(len(pacote['discursivas']), 1)

        # Exclusão apaga tudo
        self.repo.excluir_usuario_completo('u-plus')
        self.assertEqual(self.repo.listar_sessoes_tutor('u-plus'), [])
        self.assertEqual(self.repo.listar_discursivas('u-plus'), [])

        # Admin enxerga circuit breaker dedicado e custo estimado
        self._logar('tok-owner')
        r_kpi = self.client.get('/api/admin/kpis')
        self.assertEqual(r_kpi.status_code, 200)
        ia = r_kpi.get_json()['ia']
        self.assertEqual(ia['geracoes_dedicadas'], 2)
        self.assertEqual(ia['limite_dedicada'], 20)
        self.assertGreater(ia['custo_estimado_usd'], 0)
        self.assertEqual(ia['operacoes'].get('tutor'), 1)
        self.assertEqual(ia['operacoes'].get('discursiva_gerar'), 1)

        r_adm_ia = self.client.get('/admin/ia')
        self.assertEqual(r_adm_ia.status_code, 200)
        self.assertIn('CB Dedicada Pro+', r_adm_ia.get_data(as_text=True))

        r_planos = self.client.get('/planos')
        self.assertEqual(r_planos.status_code, 200)
        self.assertIn('Pro+ Aprovação', r_planos.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
