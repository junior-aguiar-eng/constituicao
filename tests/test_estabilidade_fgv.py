"""Regressões de estabilidade das questões FGV / múltipla escolha (26/12/2026)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from constituicao.ia.cliente_gemini import ClienteGeminiVertex
from constituicao.ia.schema_treino import (
    AlternativaQuestao,
    ContextoTreinoIA,
    QuestaoMultiplaEscolha,
    SaidaBateriaMultiplaEscolha,
    gerar_hash_treino,
    montar_prompt_treino,
    validar_bateria_treino,
)


def _ctx(*, vinculante: bool) -> ContextoTreinoIA:
    return ContextoTreinoIA(
        dispositivo_id='item-629',
        dispositivo_slug='art-44',
        dispositivo_rotulo='Art. 44',
        dispositivo_texto=(
            'O Poder Legislativo é exercido pelo Congresso Nacional, que se compõe da '
            'Câmara dos Deputados e do Senado Federal.'
        ),
        secao_id='titulo-4',
        marcos_emenda=[],
        julgado_id='re-123456' if not vinculante else 'adi-1234',
        titulo_julgado='RE 123.456' if not vinculante else 'ADI 1.234',
        categoria_stf='Julgados correlatos' if not vinculante else 'Controle concentrado',
        cat_curto='Correlato' if not vinculante else 'Controle concentrado',
        vinculante=vinculante,
        orgao='1ª Turma' if not vinculante else 'Plenário',
        relator='Min. Exemplo',
        julgamento='10/05/2022',
        ano=2022,
        tema=None,
        sintese='O STF examinou o alcance da atuação do Congresso Nacional no caso concreto.',
    )


def _bateria_base(
    *,
    enunciado: str = (
        'João, consultor legislativo, analisou situação concreta sobre deliberação no '
        'Congresso Nacional à luz do precedente do STF citado no art. 44.'
    ),
    alternativas: list[AlternativaQuestao] | None = None,
    gabarito: str = 'A',
    comentario: str = (
        'A solução segue a orientação registrada no precedente do STF, respeitando seus limites.'
    ),
) -> SaidaBateriaMultiplaEscolha:
    alts = alternativas or [
        AlternativaQuestao(
            letra='A',
            texto=(
                'A deliberação deve observar o bicameralismo previsto no art. 44 da Constituição.'
            ),
            justificativa_curta='Correta conforme o texto constitucional e o precedente.',
        ),
        AlternativaQuestao(
            letra='B',
            texto=(
                'A deliberação dispensa participação do Senado Federal em qualquer matéria legal.'
            ),
            justificativa_curta='Incorreta por afastar a estrutura bicameral prevista na CF/88.',
        ),
        AlternativaQuestao(
            letra='C',
            texto='A deliberação cabe exclusivamente ao Poder Executivo mediante decreto autônomo.',
            justificativa_curta='Incorreta por invadir a função típica do Poder Legislativo.',
        ),
        AlternativaQuestao(
            letra='D',
            texto='A deliberação exige aprovação prévia das Assembleias Legislativas estaduais.',
            justificativa_curta='Incorreta por criar requisito não previsto na Constituição.',
        ),
        AlternativaQuestao(
            letra='E',
            texto='A deliberação pode ser substituída por resolução interna da Mesa Diretora.',
            justificativa_curta='Incorreta porque resolução interna não substitui o Congresso.',
        ),
    ]
    questoes = [
        QuestaoMultiplaEscolha(
            tipo='multipla_escolha',
            enunciado=f'{enunciado} (caso {i + 1})',
            alternativas=alts,
            gabarito=gabarito,
            comentario_gabarito=comentario,
            pegadinha_explorada='Confusão sobre o alcance do precedente e a estrutura bicameral.',
            fundamento_oficial='Art. 44 da CF/88',
        )
        for i in range(3)
    ]
    return SaidaBateriaMultiplaEscolha(
        banca='fgv',
        foco_resumido='Aplicação do art. 44 e do precedente do STF em casos concretos.',
        questoes=questoes,
    )


class EstabilidadeFGVTest(unittest.TestCase):
    def test_tecnica_banca_longa_e_campos_fgv_extensos_nao_derrubam_schema(self) -> None:
        base = _bateria_base().model_dump()
        base['questoes'][0]['tecnica_banca'] = (
            'Subsunção de caso concreto combinada com distinção entre regra constitucional '
            'geral, exceção e alcance persuasivo do julgado'
        )
        base['questoes'][0]['enunciado'] = 'João, servidor público federal, ' + ('contexto ' * 120)
        base['questoes'][0]['alternativas'][0]['justificativa_curta'] = (
            'Correta porque aplica integralmente a disciplina constitucional do art. 44 e '
            'observa o entendimento firmado pelo STF no precedente citado, sem extrapolar os '
            'limites fáticos ou atribuir consequência jurídica indevida ao caso examinado pelo '
            'órgão colegiado.'
        )
        base['questoes'][0]['comentario_gabarito'] = 'Fundamentação jurídica completa. ' * 24

        saida = SaidaBateriaMultiplaEscolha.model_validate_json(json.dumps(base))
        self.assertLessEqual(len(saida.questoes[0].tecnica_banca), 80)
        self.assertTrue(saida.questoes[0].tecnica_banca)

    def test_nao_vinculante_aceita_refutacoes_naturais_e_bloqueia_alucinacao_real(self) -> None:
        ctx = _ctx(vinculante=False)
        alts = [
            AlternativaQuestao(
                letra='A',
                texto='A orientação do julgado tem valor persuasivo e não vincula automaticamente.',
                justificativa_curta='Correta: o acórdão não se reveste de efeito vinculante.',
            ),
            AlternativaQuestao(
                letra='B',
                texto='A decisão vincula todos os juízes e tribunais com eficácia erga omnes.',
                justificativa_curta=(
                    'Incorreta ao atribuir efeito vinculante a precedente persuasivo.'
                ),
            ),
            AlternativaQuestao(
                letra='C',
                texto='O precedente obriga toda a Administração Pública de forma imediata.',
                justificativa_curta=(
                    'Errada por afirmar que o acórdão obriga todos os órgãos administrativos.'
                ),
            ),
            AlternativaQuestao(
                letra='D',
                texto='Trata-se de tese vinculante que impede qualquer distinção fática.',
                justificativa_curta=(
                    'Incorreta: trata-se de julgado isolado, e não de precedente vinculante.'
                ),
            ),
            AlternativaQuestao(
                letra='E',
                texto='A decisão goza de força vinculante formal equivalente a súmula vinculante.',
                justificativa_curta=(
                    'Equivocada, pois inexiste efeito vinculante neste caso concreto.'
                ),
            ),
        ]
        saida = _bateria_base(
            enunciado=(
                'Maria argumentou que o RE 123.456 possui efeito vinculante para impedir a '
                'decisão judicial. À luz da CF/88 e do STF, assinale a correta.'
            ),
            alternativas=alts,
            gabarito='A',
            comentario=(
                'Não assiste razão a Maria, pois o julgado é persuasivo e carece de efeito '
                'vinculante formal.'
            ),
        )
        res = validar_bateria_treino(ctx, saida, modelo='gemini-4-hydrogen', banca='fgv')
        self.assertEqual(len(res['questoes']), 3)

        # Limite de segurança 1: justificativa de distrator endossando vinculação continua barrada
        saida_ruim_1 = saida.model_copy(deep=True)
        saida_ruim_1.questoes[0].alternativas[
            1
        ].justificativa_curta = (
            'Incorreta quanto ao prazo, pois o acórdão possui efeito vinculante.'
        )
        with self.assertRaises(ValueError):
            validar_bateria_treino(ctx, saida_ruim_1, modelo='gemini-4-hydrogen', banca='fgv')

        # Limite de segurança 2: nova frase após crítica continua barrada
        saida_ruim_2 = saida.model_copy(deep=True)
        saida_ruim_2.questoes[0].alternativas[
            1
        ].justificativa_curta = (
            'Incorreta ao confundir prazo. Este julgado possui efeito vinculante.'
        )
        with self.assertRaises(ValueError):
            validar_bateria_treino(ctx, saida_ruim_2, modelo='gemini-4-hydrogen', banca='fgv')

        # Limite de segurança 3: alternativa correta atribuindo vinculação continua barrada
        saida_ruim_3 = saida.model_copy(deep=True)
        saida_ruim_3.questoes[0].alternativas[
            0
        ].texto = 'A orientação do julgado possui efeito vinculante e obriga todos os juízes.'
        with self.assertRaises(ValueError):
            validar_bateria_treino(ctx, saida_ruim_3, modelo='gemini-4-hydrogen', banca='fgv')

    def test_vinculante_aceita_critica_a_distrator_persuasivo_e_bloqueia_rebaixamento(
        self,
    ) -> None:
        ctx = _ctx(vinculante=True)
        alts = [
            AlternativaQuestao(
                letra='A',
                texto='A decisão em controle concentrado tem efeito vinculante nos seus limites.',
                justificativa_curta='Correta conforme a natureza da ADI julgada pelo Plenário.',
            ),
            AlternativaQuestao(
                letra='B',
                texto='O acórdão atua como precedente meramente persuasivo para os juízes.',
                justificativa_curta=(
                    'Incorreta ao tratar a decisão em ADI como meramente persuasiva.'
                ),
            ),
            AlternativaQuestao(
                letra='C',
                texto='O julgado não tem efeito vinculante para a Administração Pública.',
                justificativa_curta=('Errada por afirmar que o julgado não tem efeito vinculante.'),
            ),
            AlternativaQuestao(
                letra='D',
                texto='A deliberação só produz efeitos entre as partes formais do processo.',
                justificativa_curta='Incorreta por restringir indevidamente os efeitos da ADI.',
            ),
            AlternativaQuestao(
                letra='E',
                texto='A decisão depende de resolução do Senado para adquirir eficácia geral.',
                justificativa_curta='Incorreta por confundir controle difuso com concentrado.',
            ),
        ]
        saida = _bateria_base(alternativas=alts, gabarito='A')
        res = validar_bateria_treino(ctx, saida, modelo='gemini-4-hydrogen', banca='fgv')
        self.assertEqual(len(res['questoes']), 3)

        # Limite de segurança: rebaixamento fora de refutação continua bloqueado
        saida_rebaixada = saida.model_copy(deep=True)
        saida_rebaixada.questoes[0].alternativas[
            1
        ].justificativa_curta = 'Incorreta quanto ao rito. O julgado não tem efeito vinculante.'
        with self.assertRaises(ValueError):
            validar_bateria_treino(ctx, saida_rebaixada, modelo='gemini-4-hydrogen', banca='fgv')

    def test_equilibrio_alternativas_aceita_variacao_fgv_e_bloqueia_correta_discrepante(
        self,
    ) -> None:
        ctx = _ctx(vinculante=True)
        # Reproduz S13-047 (132/90 = 1.47) e S13-066 (183/120 = 1.525): variação natural
        alts_naturais = [
            AlternativaQuestao(
                letra='A',
                texto='A' * 130,
                justificativa_curta='Correta conforme o entendimento oficial.',
            ),
            AlternativaQuestao(
                letra='B',
                texto='B' * 120,
                justificativa_curta='Incorreta por erro de competência.',
            ),
            AlternativaQuestao(
                letra='C',
                texto='C' * 180,
                justificativa_curta='Incorreta por ampliar indevidamente a exceção.',
            ),
            AlternativaQuestao(
                letra='D',
                texto='D' * 145,
                justificativa_curta='Incorreta por inverter o pressuposto legal.',
            ),
            AlternativaQuestao(
                letra='E',
                texto='E' * 125,
                justificativa_curta='Incorreta por exigir requisito inexistente.',
            ),
        ]
        res = validar_bateria_treino(
            ctx, _bateria_base(alternativas=alts_naturais), modelo='gemini-4-hydrogen', banca='fgv'
        )
        self.assertEqual(len(res['questoes']), 3)

        # Pista visual: correta sendo nitidamente a única longa (180 vs mediana 100 -> 1.80)
        alts_pista = [
            AlternativaQuestao(
                letra='A',
                texto='A' * 180,
                justificativa_curta='Correta conforme o entendimento oficial.',
            ),
            AlternativaQuestao(
                letra='B',
                texto='B' * 100,
                justificativa_curta='Incorreta por erro de competência.',
            ),
            AlternativaQuestao(
                letra='C',
                texto='C' * 102,
                justificativa_curta='Incorreta por erro de pressuposto.',
            ),
            AlternativaQuestao(
                letra='D',
                texto='D' * 98,
                justificativa_curta='Incorreta por erro de legitimidade.',
            ),
            AlternativaQuestao(
                letra='E',
                texto='E' * 104,
                justificativa_curta='Incorreta por erro de procedimento.',
            ),
        ]
        with self.assertRaises(ValueError):
            validar_bateria_treino(
                ctx, _bateria_base(alternativas=alts_pista), modelo='gemini-4-hydrogen', banca='fgv'
            )

    def test_cliente_gemini_usa_teto_maior_de_tokens_na_multipla_escolha(self) -> None:
        capturado: list[int] = []
        fake_response = SimpleNamespace(
            text=_bateria_base().model_dump_json(),
            usage_metadata=SimpleNamespace(
                prompt_token_count=100, candidates_token_count=200, thoughts_token_count=50
            ),
            candidates=[SimpleNamespace(finish_reason='STOP')],
        )

        def fake_generate(*, model, contents, config):
            capturado.append(config.max_output_tokens)
            return fake_response

        cliente = object.__new__(ClienteGeminiVertex)
        cliente._modelo = 'gemini-4-hydrogen'
        cliente._thinking_budget = 256
        cliente._thinking_level = 'LOW'
        cliente._max_output_tokens = 6144
        cliente._client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate))

        cliente.gerar_treino(_ctx(vinculante=True), 'fgv')
        self.assertGreaterEqual(capturado[-1], 8192)

    def test_prompt_nao_vinculante_orienta_modelo_sem_alterar_hash_cache(self) -> None:
        ctx = _ctx(vinculante=False)
        hash_antes = gerar_hash_treino(ctx, 'fgv')
        prompt = montar_prompt_treino(ctx, 'fgv')
        self.assertIn('NÃO é vinculante', prompt)
        self.assertEqual(gerar_hash_treino(ctx, 'fgv'), hash_antes)


if __name__ == '__main__':
    unittest.main()
