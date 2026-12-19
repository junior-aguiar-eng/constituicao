"""Regressões de fidelidade sem API, com banco sintético e referências da S13."""

import tempfile
import unittest
from pathlib import Path

from constituicao.db import conectar
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.ia.schema_estudo_ia import montar_prompt_gerar_discursiva, montar_prompt_tutor
from constituicao.ia.schema_explicacao import (
    atribui_vinculacao,
    construir_ficha_tecnica,
    montar_prompt_usuario,
    validar_e_montar_explicacao,
)
from constituicao.ia.servico_explicacao import carregar_contexto_julgado
from constituicao.ia.servico_pro_plus import carregar_contexto_discursiva, carregar_contexto_tutor
from constituicao.ia.servico_treino import carregar_contexto_panorama, carregar_contexto_treino
from constituicao.ingestao import ingerir_dados
from test_concursos_s8 import _payload_s8


class FidelidadeS13(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / 'teste.sqlite3'
        ingerir_dados(_payload_s8(), self.banco, ano_maximo=2026)
        self.ctx = carregar_contexto_julgado('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        self.saida = ClienteGeminiMemoria().gerar_explicacao(self.ctx).saida

    def validar(self):
        return validar_e_montar_explicacao(self.ctx, self.saida, modelo='teste')

    def test_negacoes_nao_anulam_afirmacao_autonoma(self):
        for frase in (
            'Decisão sem eficácia erga omnes ou efeito vinculante.',
            'O acórdão é persuasivo, não possuindo efeito vinculante.',
            'Sem repercussão geral declarada ou efeito vinculante.',
            'Orienta, sem possuir efeito vinculante formal.',
            'O precedente não ostenta efeito vinculante nem eficácia erga omnes.',
            'A Resolução 20/CNJ possui eficácia erga omnes.',
        ):
            with self.subTest(frase=frase):
                self.assertFalse(atribui_vinculacao(frase))
        for frase in (
            'Sem efeito vinculante, mas o acórdão vincula todos os juízes.',
            'Não há dúvida de que possui efeito vinculante.',
            'O STF julgou a Resolução 20/CNJ. O acórdão é vinculante.',
            'O julgado obriga todos os juízes do país.',
            'Não só tem efeito vinculante como vincula todos.',
        ):
            with self.subTest(frase=frase):
                self.assertTrue(atribui_vinculacao(frase))

    def test_pegadinha_delimitada_e_neutra_fora_do_campo(self):
        self.saida.pegadinhas_de_banca = ['Afirmar que o HC possui efeito vinculante.']
        self.validar()
        self.saida.pegadinhas_de_banca = ['O HC possui efeito vinculante.']
        with self.assertRaises(ValueError):
            self.validar()
        self.saida.pegadinhas_de_banca = ['Confundir institutos. Este julgado é vinculante.']
        with self.assertRaises(ValueError):
            self.validar()
        self.saida.pegadinhas_de_banca = []
        self.saida.tese_e_fundamentos = ['Afirmar que este HC possui efeito vinculante.', 'Outro.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_texto_integral_apos_validacao(self):
        longo = 'Requisito cumulativo. ' * 12 + 'Incapacidade financeira.'
        self.saida.tese_e_fundamentos = [longo, 'Outro fundamento.']
        self.saida.pontos_de_atencao = [
            'Atenção. ' * 36 + 'Ressalva final.',
            'Segunda.',
            'Terceira.',
        ]
        self.ctx.marcos_emenda = [{'ano': 2030, 'rotulo': 'EC posterior'}]
        self.ctx.divergencia_data = {'datas': True}
        dados = self.validar()
        self.assertEqual(dados['tese_e_fundamentos'][0], longo)
        for ponto in self.saida.pontos_de_atencao:
            self.assertIn(ponto, dados['pontos_de_atencao'])

    def test_adpf_nao_perde_o_controle_por_mudar_de_vinculo(self):
        with conectar(self.banco, escrita=True) as con:
            con.execute(
                "UPDATE vinculos SET cat_curto='Outros',categoria_stf='Outros',vinculante=0 "
                "WHERE julgado_id='adpf-347'"
            )
        ctx = carregar_contexto_julgado('item-inc-iii', 'adpf-347', caminho_banco=self.banco)
        self.assertTrue(ctx.vinculante)
        self.assertIn('Controle', construir_ficha_tecnica(ctx)['forca_do_precedente'])
        tr = carregar_contexto_treino('item-inc-iii', 'adpf-347', caminho_banco=self.banco)
        self.assertTrue(tr.vinculante)
        self.ctx = ctx
        self.saida.pontos_de_atencao = ['Precedente persuasivo / caso concreto.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_ressalva_no_final_e_preservada(self):
        longo = (
            'A regra geral comporta exceções. ' * 16 + 'Salvo na hipótese expressamente prevista.'
        )
        with conectar(self.banco, escrita=True) as con:
            con.execute("UPDATE vinculos SET sintese=? WHERE julgado_id='adpf-347'", (longo,))
        t = carregar_contexto_tutor(
            'item-inc-iii', historico=[], pergunta='Regra?', caminho_banco=self.banco
        )
        d = carregar_contexto_discursiva(
            'item-inc-iii', banca='fgv', nivel='avancado', caminho_banco=self.banco
        )
        for txt in (montar_prompt_tutor(t), montar_prompt_gerar_discursiva(d)):
            self.assertIn(longo, txt)

    def test_tema_julgado_e_fases_sem_tese(self):
        with conectar(self.banco, escrita=True) as con:
            con.execute(
                "UPDATE julgados SET classe='RE',titulo='RE 999.999',"
                "tema_rg='Tema 999 (com mérito julgado)' "
                "WHERE id_canonico='hc-999999'"
            )
        ctx = carregar_contexto_julgado('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        self.assertTrue(ctx.vinculante)
        self.assertIn('Repercussão geral', montar_prompt_usuario(ctx))
        with conectar(self.banco, escrita=True) as con:
            con.execute(
                "UPDATE julgados SET tema_rg='Tema 999 (com mérito pendente)' "
                "WHERE id_canonico='hc-999999'"
            )
            con.execute(
                "UPDATE vinculos SET cat_curto='Repercussão geral',vinculante=1 "
                "WHERE julgado_id='hc-999999'"
            )
        ctx = carregar_contexto_julgado('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        self.assertFalse(ctx.vinculante)
        self.assertNotIn('Vinculante (Repercussão', montar_prompt_usuario(ctx))
        pan = carregar_contexto_panorama('item-inc-iii', caminho_banco=self.banco)
        self.assertFalse(
            next(j for j in pan.julgados if j['julgado_id'] == 'hc-999999')['vinculante']
        )
        self.ctx = ctx
        self.saida.o_que_decidiu = 'O STF declarou a constitucionalidade da norma.'
        with self.assertRaises(ValueError):
            self.validar()

    def test_cartao_rejeita_tese_persuasiva_e_sinaliza_pendencia(self):
        from constituicao.ia.schema_estudo_ia import (
            ContextoFlashcardsIA,
            montar_prompt_flashcards,
            validar_flashcards_ia,
        )

        fc = ContextoFlashcardsIA(
            'd', 'art-1', 'Art. 1º', 'Texto', 're-999', 'RE 999', 'Tema em exame', True
        )
        saida = ClienteGeminiMemoria().gerar_flashcards(fc).saida
        saida.cards[0].verso = 'Julgado persuasivo e sem força obrigatória.'
        with self.assertRaises(ValueError):
            validar_flashcards_ia(fc, saida)
        fc.vinculante = False
        fc.tema = 'Tema 999 (mérito pendente)'
        fc.cat_curto = 'Repercussão geral sem mérito confirmado'
        self.assertIn('mérito pendente', montar_prompt_flashcards(fc))
        saida.cards[0].verso = 'O STF declarou a constitucionalidade da norma.'
        with self.assertRaises(ValueError):
            validar_flashcards_ia(fc, saida)

    def test_premissa_hipotetica_nao_libera_assertiva_errada_no_gabarito(self):
        from constituicao.ia.schema_treino import validar_bateria_treino

        tr = carregar_contexto_treino('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        saida = ClienteGeminiMemoria().gerar_treino(tr, 'fgv').saida
        q = saida.questoes[0]
        q.enunciado = 'Helena sustentou que este HC possui efeito vinculante. A tese procede?'
        q.comentario_gabarito = 'A tese improcede, pois o julgado não ostenta efeito vinculante.'
        validar_bateria_treino(tr, saida, modelo='teste', banca='fgv')
        q.comentario_gabarito = 'A tese procede, pois o julgado possui efeito vinculante.'
        with self.assertRaises(ValueError):
            validar_bateria_treino(tr, saida, modelo='teste', banca='fgv')

    def test_tema_15_exige_delimitacao(self):
        self.ctx.julgado_id = 're-570177'
        self.saida.o_que_decidiu = 'Os militares podem receber menos de um salário mínimo.'
        with self.assertRaises(ValueError):
            self.validar()
        self.saida.o_que_decidiu = 'A tese limita-se às praças em serviço militar inicial.'
        self.validar()

    def test_tema_da_citacao_e_negativa_prevalecem(self):
        with conectar(self.banco, escrita=True) as con:
            con.execute(
                "UPDATE julgados SET classe='RE', titulo='RE 123 RG', "
                "tema_rg='Tema 123' WHERE id_canonico='hc-999999'"
            )
            con.execute(
                "UPDATE vinculos SET citacao='RE 123 RG, Tema 456, com repercussão geral "
                "negada.' WHERE julgado_id='hc-999999'"
            )
        ctx = carregar_contexto_julgado('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        self.assertIn('456', ctx.tema)
        self.assertIn('Ausência', ctx.cat_curto)
        self.assertFalse(ctx.vinculante)

    def test_negativa_composta_e_projecao_futura(self):
        self.assertFalse(atribui_vinculacao('Sem tese de repercussão geral ou efeito vinculante.'))
        self.assertFalse(atribui_vinculacao('A futura decisão de mérito terá efeito vinculante.'))
        self.assertTrue(atribui_vinculacao('O julgado vinculante já decide o tema.'))
        self.assertTrue(
            atribui_vinculacao('A Resolução 20/CNJ existe. O HC tem efeito vinculante.')
        )

    def test_erro_de_forca_nao_passa_como_pegadinha_se_houver_nova_frase(self):
        self.saida.pegadinhas_de_banca = ['Afirmar que é persuasivo. O HC tem efeito vinculante.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_tutor_separa_insuficiencia_de_detalhe(self):
        from constituicao.ia.schema_estudo_ia import SaidaTutorIA, disponibilidade_tutor

        ctx = carregar_contexto_tutor(
            'item-inc-iii', historico=[], pergunta='Qual voto?', caminho_banco=self.banco
        )
        s = SaidaTutorIA(
            resposta='No trecho da ADPF 347, há insuficiência de dados sobre o voto.',
            sem_precedente_na_base=True,
        )
        self.assertEqual(disponibilidade_tutor(ctx, s), (False, True))
        s.resposta = 'Não há precedente indexado na base para esse assunto.'
        self.assertEqual(disponibilidade_tutor(ctx, s), (True, False))

    def test_corretor_rejeita_desconto_repetido_por_ausencia_de_citacao(self):
        from constituicao.ia.schema_estudo_ia import consolidar_correcao_discursiva

        base = [
            dict(
                codigo=k,
                peso=5,
                criterio='Enquadrar corretamente a questão ' + k,
                fundamento_oficial='ADI 123',
            )
            for k in 'AB'
        ]
        s = (
            ClienteGeminiMemoria()
            .corrigir_discursiva(
                dispositivo_rotulo='Art. 1º',
                banca='fgv',
                enunciado='Teste',
                comandos=[],
                espelho=base,
                resposta_usuario='Trecho de controle.',
            )
            .saida
        )
        for item in s.itens:
            item.comentario = 'Acertou a tese, mas não citou a ADI 123.'
        with self.assertRaises(ValueError):
            consolidar_correcao_discursiva(s, base)
        s.itens[1].comentario = 'Faltou o requisito temporal.'
        self.assertEqual(consolidar_correcao_discursiva(s, base)['nota_obtida'], 5)

    def test_pegadinha_futura_nao_bloqueia_merito_pendente(self):
        self.saida.pegadinhas_de_banca = [
            'Ignorar que se trata de tema com futura eficácia vinculante.'
        ]
        self.validar()
        self.saida.pontos_de_atencao = ['Este julgado já tem eficácia vinculante.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_corretor_nao_rejeita_por_citacao_omitida_em_fontes_distintas(self):
        from constituicao.ia.schema_estudo_ia import consolidar_correcao_discursiva

        base = [
            dict(
                codigo=k, peso=5, criterio='Requisito distinto ' + k, fundamento_oficial='ADI ' + k
            )
            for k in ('123', '456')
        ]
        s = (
            ClienteGeminiMemoria()
            .corrigir_discursiva(
                dispositivo_rotulo='Art. 1º',
                banca='fgv',
                enunciado='Teste',
                comandos=[],
                espelho=base,
                resposta_usuario='Trecho de controle.',
            )
            .saida
        )
        for item in s.itens:
            item.comentario = 'Faltou a tese e não citou a ADI ' + item.codigo + '.'
        self.assertEqual(consolidar_correcao_discursiva(s, base)['nota_obtida'], 5)

    def test_merito_documentado_em_outro_vinculo_do_mesmo_ato(self):
        with conectar(self.banco, escrita=True) as con:
            con.execute(
                "UPDATE julgados SET classe='RE',titulo='RE 99',tema_rg='Tema 21.' "
                "WHERE id_canonico='hc-999999'"
            )
            con.execute(
                "UPDATE vinculos SET citacao='RE 99, j. 1-2-2020. Tema 21.' "
                "WHERE julgado_id='hc-999999'"
            )
            con.execute(
                "UPDATE vinculos SET julgado_id='hc-999999', "
                "citacao='RE 99, j. 01.02.2020, Tema 21, com mérito julgado.' "
                "WHERE julgado_id='sv-11' AND dispositivo_id='item-7'"
            )

        def buscar():
            return carregar_contexto_julgado('item-inc-iii', 'hc-999999', caminho_banco=self.banco)

        self.assertTrue(buscar().vinculante)
        for citacao in (
            'RE 99, j. 1-2-2021, Tema 21, com mérito julgado.',
            'RE 99, j. 1-2-2020, Tema 210, com mérito julgado.',
        ):
            with conectar(self.banco, escrita=True) as con:
                con.execute(
                    "UPDATE vinculos SET citacao=? WHERE dispositivo_id='item-7' "
                    "AND julgado_id='hc-999999'",
                    (citacao,),
                )
            self.assertFalse(buscar().vinculante)

    def test_nao_confunde_negacao_de_forca_persuasiva_com_rebaixamento(self):
        self.ctx = carregar_contexto_julgado('item-inc-iii', 'adpf-347', caminho_banco=self.banco)
        self.saida = ClienteGeminiMemoria().gerar_explicacao(self.ctx).saida
        self.saida.o_que_decidiu = 'Este não é um precedente meramente persuasivo.'
        self.validar()

    def test_tema_composto_e_escopo_do_regime_previdenciario(self):
        from constituicao.ia.precedentes import tema_do_ato

        self.assertEqual(
            tema_do_ato(
                'Tema 987 (com mérito julgado e RE 1)',
                'Tema 987, com mérito julgado e RE 1.057.258, Tema 533, com mérito julgado.',
            ),
            'Tema 987 (com mérito julgado)',
        )
        self.ctx.julgado_id = 're-1039644-rg'
        self.saida.pontos_de_atencao = ['O entendimento é aplicado ao art. 201, § 8º.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_atos_com_numero_de_tema_distinto_nao_herdam_o_merito(self):
        from constituicao.ia.precedentes import tema_do_ato

        self.assertEqual(tema_do_ato('Tema 17 (com mérito julgado)', 'RE 55, Tema 18.'), 'Tema 18')
        self.assertEqual(
            tema_do_ato('Tema 17 (com mérito julgado)', 'RE 55, Tema 17.'),
            'Tema 17 (com mérito julgado)',
        )

    def test_forca_nao_se_inverte_por_negacao(self):
        self.ctx = carregar_contexto_julgado('item-inc-iii', 'adpf-347', caminho_banco=self.banco)
        self.saida = ClienteGeminiMemoria().gerar_explicacao(self.ctx).saida
        self.saida.o_que_decidiu = 'A decisão do STF não é vinculante.'
        with self.assertRaises(ValueError):
            self.validar()
        self.saida.o_que_decidiu = 'A decisão do STF não é meramente persuasiva.'
        self.validar()

    def test_tese_ausente_nao_justifica_atribuir_resultado(self):
        self.ctx.cat_curto = 'Repercussão geral sem mérito confirmado'
        self.saida.o_que_decidiu = 'O STF não declarou a constitucionalidade da restrição.'
        self.validar()

    def test_citacao_tutor_exige_destino_do_contexto(self):
        from constituicao.ia.schema_estudo_ia import CitacaoTutorItem, citacoes_tutor

        t = carregar_contexto_tutor(
            'item-inc-iii', historico=[], pergunta='Tese?', caminho_banco=self.banco
        )
        s = ClienteGeminiMemoria().gerar_resposta_tutor(t).saida
        s.citacoes_oficiais = [CitacaoTutorItem(rotulo='Art. 999', url='/cf/art-999')]
        self.assertEqual(
            citacoes_tutor(t, s),
            [{'rotulo': t.dispositivo_rotulo, 'url': '/cf/' + t.dispositivo_slug}],
        )

    def test_agravo_que_aplica_tema_nao_e_controle_concentrado(self):
        from constituicao.ia.precedentes import qualificar

        cat, vinc, tema = qualificar(
            'RE', 'RE 123 AgR', 'Controle concentrado', True, None, 'Aplica o Tema 67.'
        )
        self.assertFalse(vinc)
        self.assertNotIn('Controle concentrado', cat)
        self.assertIsNone(tema)

    def test_refutacao_nao_descarta_afirmacao_independente(self):
        from constituicao.ia.schema_treino import validar_bateria_treino

        tr = carregar_contexto_treino('item-inc-iii', 'hc-999999', caminho_banco=self.banco)
        saida = ClienteGeminiMemoria().gerar_treino(tr, 'fgv').saida
        q = saida.questoes[0]
        q.enunciado = 'Helena sustentou que o prazo acabou. O julgado tem efeito vinculante.'
        q.comentario_gabarito = 'A tese de Helena improcede quanto ao prazo estabelecido.'
        with self.assertRaises(ValueError):
            validar_bateria_treino(tr, saida, modelo='teste', banca='fgv')

    def test_ato_processual_sem_exame_de_merito(self):
        from constituicao.ia.precedentes import qualificar

        cat, vinc, _ = qualificar(
            'ADI',
            'ADI 77',
            'Controle concentrado',
            True,
            None,
            'Ação direta não conhecida por falta de legitimidade ativa.',
        )
        self.assertFalse(vinc)
        self.assertIn('incidental', cat)

    def test_mencao_a_alegacao_nao_supera_merito_documentado(self):
        from constituicao.ia.precedentes import qualificar

        cat, vinc, _ = qualificar(
            'RE',
            'RE 89',
            'Repercussão geral',
            True,
            'Tema 89 (com mérito julgado)',
            'O Supremo rejeitou a alegação de ausência de repercussão geral e julgou o mérito.',
        )
        self.assertTrue(vinc)
        self.assertEqual(cat, 'Repercussão geral')

    def test_modulacao_documentada_nao_pode_ser_negada(self):
        self.ctx.julgado_id = 're-574706'
        self.saida.pontos_de_atencao = ['O trecho não detalha eventual modulação.']
        self.validar()
        self.saida.pontos_de_atencao = ['Não houve modulação de efeitos.']
        with self.assertRaises(ValueError):
            self.validar()

    def test_explicacao_nao_pode_inverter_tese_69(self):
        self.ctx.julgado_id = 're-574706'
        self.saida.o_que_decidiu = 'O ICMS integra a base de cálculo do PIS e da Cofins.'
        with self.assertRaises(ValueError):
            self.validar()
        self.saida.o_que_decidiu = 'O ICMS não integra a base de cálculo do PIS e da Cofins.'
        self.saida.pegadinhas_de_banca = ['Dizer que o ICMS integra a base de cálculo do PIS.']
        self.validar()

    def test_precedente_pendente_tem_orientacao_explicita_no_tutor(self):
        from constituicao.ia.precedentes import PENDENTE, referencia

        texto = referencia('re-999', PENDENTE, False, 'Tema 999 (mérito pendente)')
        self.assertIn('sem tese de mérito', texto)
        self.assertNotIn('Vinculante', texto)
