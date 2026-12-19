"""Regressões da depuração de qualidade da IA e das ferramentas (19/12/2026)."""

from __future__ import annotations

import collections
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constituicao.contas.modelos import FlashcardEstudo, aplicar_revisao_sm2
from constituicao.ia.schema_estudo_ia import (
    ContextoTutorIA,
    ItemCorrecaoEspelho,
    SaidaCorrecaoDiscursiva,
    consolidar_correcao_discursiva,
    montar_prompt_tutor,
)
from constituicao.ia.schema_treino import (
    LETRAS_ALTERNATIVAS,
    AlternativaQuestao,
    ContextoTreinoIA,
    QuestaoMultiplaEscolha,
    SaidaBateriaMultiplaEscolha,
    redistribuir_gabarito,
    validar_bateria_treino,
)
from constituicao.ingestao import ingerir_dados
from constituicao.verificador_links import verificar_url_http
from constituicao.vigilancia import executar_sentinela_stf
from constituicao.vigilancia.sentinela_stf import montar_consulta_stf
from test_vigilancia import _payload_para_vigilancia

TEXTOS_ALTERNATIVAS = (
    'A competência é privativa da União no caso.',
    'A competência é comum entre União e estados.',
    'A competência é concorrente entre os entes.',
    'A competência é exclusiva do próprio município.',
    'A competência é residual dos estados-membros.',
)


def _alternativas(justificativa: str = 'Incorreta pelo critério de competência.'):
    return [
        {'letra': letra, 'texto': texto, 'justificativa_curta': justificativa}
        for letra, texto in zip(LETRAS_ALTERNATIVAS, TEXTOS_ALTERNATIVAS, strict=True)
    ]


class RedistribuicaoGabaritoTest(unittest.TestCase):
    def test_posicao_da_correta_se_distribui_e_conteudo_e_preservado(self):
        contagem: collections.Counter[str] = collections.Counter()
        for i in range(500):
            alts, gabarito = redistribuir_gabarito(_alternativas(), 'B', [], f'questao-{i}')
            contagem[gabarito] += 1
            correta = next(a for a in alts if a['letra'] == gabarito)
            self.assertEqual(correta['texto'], TEXTOS_ALTERNATIVAS[1])
            self.assertEqual([a['letra'] for a in alts], list(LETRAS_ALTERNATIVAS))
            self.assertEqual(sorted(a['texto'] for a in alts), sorted(TEXTOS_ALTERNATIVAS))
        self.assertEqual(set(contagem), set(LETRAS_ALTERNATIVAS))
        self.assertTrue(all(60 <= n <= 140 for n in contagem.values()), contagem)

    def test_mesma_semente_gera_mesma_ordem(self):
        um = redistribuir_gabarito(_alternativas(), 'C', [], 'semente-fixa')
        dois = redistribuir_gabarito(_alternativas(), 'C', [], 'semente-fixa')
        self.assertEqual(um, dois)

    def test_referencia_a_letra_preserva_ordem_original(self):
        for texto in (
            'A alternativa B confunde competência comum e privativa.',
            'Correta a letra C.',
            'O item (D) inverte a regra.',
            'E) está errada.',
        ):
            alts, gabarito = redistribuir_gabarito(_alternativas(), 'C', [texto], 'x')
            self.assertEqual((alts, gabarito), (_alternativas(), 'C'), texto)

    def test_validador_aplica_redistribuicao_na_bateria(self):
        ctx = ContextoTreinoIA(
            dispositivo_id='art-22',
            dispositivo_slug='art-22',
            dispositivo_rotulo='Art. 22',
            dispositivo_texto='Compete privativamente à União legislar sobre direito civil.',
            secao_id='titulo-3',
            marcos_emenda=[],
            julgado_id=None,
            titulo_julgado=None,
            categoria_stf='',
            cat_curto='',
            vinculante=True,
            orgao=None,
            relator=None,
            julgamento=None,
            ano=None,
            tema=None,
            sintese='',
        )
        questoes = [
            QuestaoMultiplaEscolha(
                tipo='multipla_escolha',
                enunciado=f'Caso {i}: lei estadual disciplina direito civil em seu território.',
                alternativas=[
                    AlternativaQuestao(
                        letra=letra, texto=texto, justificativa_curta='Critério de competência.'
                    )
                    for letra, texto in zip(LETRAS_ALTERNATIVAS, TEXTOS_ALTERNATIVAS, strict=True)
                ],
                gabarito='A',
                comentario_gabarito='Direito civil é matéria de competência privativa da União.',
                pegadinha_explorada='Confusão entre competência privativa e concorrente.',
                fundamento_oficial='Art. 22, I, da CF/88',
            )
            for i in range(3)
        ]
        bateria = validar_bateria_treino(
            ctx,
            SaidaBateriaMultiplaEscolha(
                banca='fgv', foco_resumido='Competência', questoes=questoes
            ),
            modelo='teste',
            banca='fgv',
        )
        for q in bateria['questoes']:
            correta = next(a for a in q['alternativas'] if a['letra'] == q['gabarito'])
            self.assertEqual(correta['texto'], TEXTOS_ALTERNATIVAS[0])
        self.assertNotEqual({q['gabarito'] for q in bateria['questoes']}, {'A'})


class RevisaoSm2DataBrasiliaTest(unittest.TestCase):
    def test_agendamento_usa_a_mesma_data_da_lista_de_pendentes(self):
        card = FlashcardEstudo(
            id='c1', frente='Frente', verso='Verso', dispositivo_slug='art-5', dispositivo_rotulo=''
        )
        # 23h em Brasília já é o dia seguinte em UTC.
        with mock.patch('constituicao.contas.modelos.data_hoje_iso', return_value='2030-01-01'):
            aplicar_revisao_sm2(card, 'errei')
        self.assertEqual(card.proxima_revisao_em, '2030-01-02')


class CorrecaoDiscursivaRotuloTest(unittest.TestCase):
    def test_rotulo_acompanha_a_nota_limitada_ao_peso(self):
        espelho = [
            {'codigo': 'a', 'criterio': 'Identifica a competência.', 'peso': 6.0},
            {'codigo': 'b', 'criterio': 'Aponta o precedente.', 'peso': 4.0},
        ]
        saida = SaidaCorrecaoDiscursiva(
            itens=[
                ItemCorrecaoEspelho(
                    codigo='a',
                    criterio='Competência',
                    peso=6.0,
                    nota_item=0.0,
                    atendido='integral',
                    comentario='Não enfrentou a competência.',
                ),
                ItemCorrecaoEspelho(
                    codigo='b',
                    criterio='Precedente',
                    peso=4.0,
                    nota_item=9.0,
                    atendido='parcial',
                    comentario='Indicou o precedente correto.',
                ),
            ],
            sintese_geral='Resposta com lacuna relevante na competência.',
            sugestao_melhoria='Enfrente a competência antes do precedente.',
        )
        resultado = consolidar_correcao_discursiva(saida, espelho)
        rotulos = {i['codigo']: (i['nota_item'], i['atendido']) for i in resultado['itens']}
        self.assertEqual(rotulos, {'a': (0.0, 'nao_atendido'), 'b': (4.0, 'integral')})
        self.assertEqual(resultado['nota_obtida'], 4.0)


class HistoricoTutorTest(unittest.TestCase):
    def test_resposta_do_tutor_entra_inteira_e_mensagem_do_aluno_e_limitada(self):
        resposta_longa = 'R' * 2300 + 'FIM_DA_RESPOSTA'
        ctx = ContextoTutorIA(
            dispositivo_id='art-5',
            dispositivo_slug='art-5',
            dispositivo_rotulo='Art. 5º',
            dispositivo_texto='Todos são iguais perante a lei.',
            marcos_emenda=(),
            precedentes=(),
            remissoes_internas=(),
            conexoes_stf=(),
            historico=(
                {'papel': 'usuario', 'texto': 'U' * 900},
                {'papel': 'tutor', 'texto': resposta_longa},
            ),
            pergunta_atual='E a parte final?',
        )
        prompt = montar_prompt_tutor(ctx)
        self.assertIn('FIM_DA_RESPOSTA', prompt)
        self.assertIn('Estudante: ' + 'U' * 800 + '\n', prompt)


class SentinelaPaginacaoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_para_vigilancia(), self.banco, ano_maximo=2026)

    def tearDown(self):
        self._tmp.cleanup()

    def test_ordenacao_tem_desempate_estavel(self):
        consulta = montar_consulta_stf(desde='2026-10-01', pagina=2, tamanho_pagina=25)
        self.assertEqual(
            consulta['sort'],
            [{'publicacao_data': {'order': 'asc'}}, {'id': {'order': 'asc'}}],
        )

    def test_data_acima_do_orcamento_sinaliza_cursor_travado(self):
        def transporte(payload: dict) -> dict:
            inicio = payload['from']
            return {
                'hits': {
                    'total': {'value': 300},
                    'hits': [
                        {
                            '_source': {
                                'id': f'sjur{inicio + i:06d}',
                                'titulo': f'RE {inicio + i}',
                                'classe': 'RE',
                                'numero': str(inicio + i),
                                'publicacao_data': '2026-10-12',
                                'legislacao_citada_texto': 'CP-1940 ART-00121',
                            }
                        }
                        for i in range(payload['size'])
                    ],
                }
            }

        res, docs = executar_sentinela_stf(
            self.banco, transporte=transporte, desde='2026-10-12', max_paginas=2, tamanho_pagina=5
        )
        self.assertEqual(len(docs), 10)
        self.assertEqual(res.estado, 'parcial')
        self.assertIn('não avançou', res.erro or '')


class VerificadorLinksTest(unittest.TestCase):
    def test_url_malformada_vira_erro_da_fonte_sem_interromper_o_lote(self):
        estado, status, erro = verificar_url_http('portal.stf.jus.br/sem-esquema', 1.0)
        self.assertEqual((estado, status), ('erro', None))
        self.assertIn('URL inválida', erro or '')


if __name__ == '__main__':
    unittest.main()
