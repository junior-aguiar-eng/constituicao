"""Curadoria semanal reaproveita a edição do STF, sem nova coleta nem publicação na mesa."""

import unittest
from copy import deepcopy
from datetime import date

from constituicao.hoje.semana import agrupar, arquivar, artigos_cf, semanas

DIA = date(2026, 12, 27)


def nota(processo, assunto, **campos):
    return (
        dict(
            processo=processo,
            titulo=assunto,
            resumo='Resumo de ' + assunto,
            areas=['Constitucional'],
            julgamento='2026-12-01',
        )
        | campos
    )


def volume(numero, *notas):
    return dict(numero=numero, notas=list(notas))


class SemanaTest(unittest.TestCase):
    def test_agrupa_processos_preserva_incidente_e_correcao(self):
        notas = [
            nota('RE 12', 'Piso'),
            nota('ARE 13', 'Piso'),
            nota('RE 12', 'Piso'),
            nota('RE 12 ED', 'Piso', julgamento='2026-12-02'),
            nota('RE 12', 'Piso', resumo='Alterado'),
        ]
        grupos = agrupar(notas)
        self.assertEqual(len(grupos), 3)
        self.assertEqual(grupos[0]['processos'], ['RE 12', 'ARE 13'])
        self.assertEqual(len(notas), 5)

    def test_sem_preenchimento_ou_republicacao_e_com_modulacao(self):
        a = nota('ADI 123', 'Direitos')
        b = nota('ADI 123 ED', 'Modulação')
        dados = {
            'itens': [volume(1241, a, b), volume(1240, a), volume(1239, a)],
            'data': DIA.isoformat(),
        }
        edicoes = semanas(dados)
        self.assertEqual([s['inicio'] for s in edicoes], ['2026-12-14', '2026-11-30'])
        self.assertEqual(edicoes[0]['destaques'][0]['processo'], 'ADI 123 ED')
        self.assertEqual(len(edicoes[0]['destaques']), 1)
        self.assertEqual(semanas(deepcopy(dados)), edicoes)

    def test_ordem_estavel_prioriza_rg_e_controle_e_limita_a_cinco(self):
        notas = [nota(f'HC {i}', str(i)) for i in range(6)]
        notas.extend([nota('ADI 1', 'Controle'), nota('RE 2', 'Tema', rg=True)])

        def selecionar(ns):
            return semanas({'itens': [volume(1241, *ns)], 'data': DIA.isoformat()})[0]['destaques']

        destaques = selecionar(notas)
        self.assertEqual(len(destaques), 5)
        self.assertEqual(destaques, selecionar(notas[::-1]))
        self.assertEqual([n['processo'] for n in destaques[:2]], ['RE 2', 'ADI 1'])

    def test_arquivo_em_rotacao_sem_nova_semana_quando_nada_muda(self):
        originais = [volume(i, nota(f'ADI {i}', str(i))) for i in (1241, 1240, 1239)]
        antigos = {'data': DIA.isoformat(), 'itens': originais}
        novos = [volume(1242, nota('ADI 4', 'Outra')), *deepcopy(originais[:2])]
        dados = arquivar(antigos, novos, date(2027, 2, 2))
        self.assertEqual([v['numero'] for v in dados['arquivo']], [1239])
        proximo = arquivar(dados, deepcopy(novos), date(2027, 2, 11))
        self.assertEqual(semanas(proximo), semanas(dados))
        self.assertEqual(semanas(proximo)[0]['inicio'], '2027-02-01')
        self.assertEqual(len(semanas(dados)), 4)

    def test_cf_nao_confunde_incisos_paragrafos_adct_ou_outras_leis(self):
        self.assertEqual(
            artigos_cf(
                'CF/1988: arts. 1º, III; 20, XI; 215; 216; 231, caput e §§ 2° e 3º; 232\n'
                'Lei 1: art. 90'
            ),
            ['1', '20', '215', '216', '231', '232'],
        )
        self.assertEqual(
            artigos_cf(
                'CF/1988: 37, XIII; art. 169, § 1º; art. 206, V e VIII; e 212-A, inciso XII'
            ),
            ['37', '169', '206', '212-a'],
        )
        self.assertEqual(artigos_cf('CF/1988: art. 5º, §§ 1º, 2º, e 3º'), ['5'])
        self.assertEqual(
            artigos_cf('CF/1988: 37, II, 40, § 4º, 61, § 1º, e 63, I'), ['37', '40', '61', '63']
        )
        self.assertEqual(artigos_cf('CP: art. 5º\nADCT: art. 10'), [])
        self.assertEqual(artigos_cf('CF/1988: art. 5º, XXXVI, e 37, § 5º'), ['5', '37'])

    def test_mudanca_de_incidente_nao_se_confunde_com_repeticao(self):
        original = nota('RE 10', 'Incidência')
        embargos = nota('RE 10 ED', 'Incidência')
        self.assertEqual(len(agrupar([original, embargos])), 2)

    def test_republicacao_com_titulo_revisto_e_mesmo_evento(self):
        original = nota('RE 10', 'Incidência')
        repeticao = dict(original, titulo='Incidência do tributo')
        dados = {
            'itens': [volume(1240, original), volume(1241, repeticao)],
            'data': DIA.isoformat(),
        }
        self.assertEqual(len(semanas(dados)), 1)
