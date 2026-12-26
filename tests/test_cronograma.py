"""Cronograma do edital, registro de sessões e painel (ADR-0016)."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.cronograma import (
    duracao,
    listar_metas,
    resumir_semana_estudo,
    resumir_trilha,
)
from constituicao.contas.modelos import (
    Estudado,
    RegistroEstudoDiario,
    SessaoEstudo,
    TrilhaEdital,
    Usuario,
    data_hoje_iso,
)
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def _assunto(texto: str, *slugs: str) -> dict:
    return {'texto': texto, 'dispositivos': list(slugs), 'leis': [], 'nota': ''}


def _trilha(artigos: int = 20, **campos) -> TrilhaEdital:
    itens = [
        {'numero': '1', 'assuntos': [_assunto('Teoria'), _assunto('Poderes', 'art-2')]},
        {
            'numero': '2',
            'assuntos': [_assunto('Títulos', *(f'art-{n}' for n in range(1, artigos)))],
        },
    ]
    # 2027-01-04 é segunda-feira.
    base = {'data_prova': '2027-02-01', 'criado_em': '2027-01-04T12:00:00Z'}
    return TrilhaEdital(id='t', titulo='ENAM', itens=itens, **(base | campos))


def _feito(slug: str, dia: str) -> Estudado:
    return Estudado(slug, 's', slug, estudado_em=f'{dia}T12:00:00Z')


def _resumo(trilha, estudados=(), hoje='2027-01-04', **k):
    return resumir_trilha(trilha, estudados, hoje, meta_diaria=3, **k)


class CronogramaTest(unittest.TestCase):
    def test_assunto_sem_artigo_tambem_e_meta_e_dispositivo_nao_se_repete(self) -> None:
        ids = [m['id'] for m in listar_metas(_trilha(4))]
        self.assertEqual(ids, ['t:0.0', 'art-2', 'art-1', 'art-3'])

    def test_todo_o_edital_cabe_antes_da_prova_e_so_nos_dias_escolhidos(self) -> None:
        trilha = _trilha(dias_semana=[0, 2, 4], semanas_revisao=1)
        resumo = _resumo(trilha)
        futuras = sum(s['meta'] for s in resumo['semanas'])
        self.assertEqual(futuras, resumo['total'])
        for dia in resumo['semana']['dias']:
            if dia['rotulo'] not in ('Seg', 'Qua', 'Sex'):
                self.assertEqual((dia['livre'], dia['pendentes']), (True, 0))
        # Quatro semanas até a prova: três de conteúdo, uma de revisão e a da prova.
        self.assertEqual(
            [s['meta'] > 0 for s in resumo['semanas']], [True, True, True, False, False]
        )
        self.assertTrue(resumo['semanas'][3]['revisao'])
        self.assertTrue(resumo['semanas'][4]['prova'])

    def test_meta_da_semana_nao_muda_quando_se_estuda(self) -> None:
        trilha = _trilha()
        antes = _resumo(trilha)['semana']
        depois = _resumo(
            trilha, [_feito('art-1', '2027-01-04'), _feito('art-2', '2027-01-05')], '2027-01-06'
        )['semana']
        self.assertEqual(antes['meta'], depois['meta'])
        self.assertEqual(depois['feitas'], 2)

    def test_atraso_da_semana_e_redistribuido_sem_acumular_no_dia(self) -> None:
        resumo = _resumo(_trilha(), hoje='2027-01-10')
        self.assertGreater(resumo['semana']['atraso'], 0)
        self.assertLessEqual(resumo['cota_hoje'], 2)
        self.assertEqual(
            resumo['faltam'],
            resumo['pendentes_hoje']
            + sum(s['meta'] for s in resumo['semanas'] if s['quando'] == 'futura'),
        )

    def test_quem_adianta_a_semana_nao_recebe_meta_alem_dela(self) -> None:
        # 21 metas em 28 dias: 6 na primeira semana. Cumpridas até quarta, a semana fecha.
        trilha = _trilha(21)
        feitos = [_feito(f'art-{n}', '2027-01-05') for n in range(1, 7)]
        r = _resumo(trilha, feitos, hoje='2027-01-07')
        self.assertEqual((r['semana']['feitas'], r['semana']['meta']), (6, 6))
        self.assertEqual((r['cota_hoje'], r['pendentes_hoje']), (0, 0))
        self.assertEqual(sum(s['meta'] for s in r['semanas'] if s['quando'] == 'futura'), 15)

        # Com parte adiantada, sobra só o que falta para a meta da semana.
        r = _resumo(trilha, feitos[:5], hoje='2027-01-07')
        self.assertEqual(sum(d['pendentes'] for d in r['semana']['dias']), 1)
        self.assertEqual(sum(s['meta'] for s in r['semanas'] if s['quando'] == 'futura'), 15)

        # Estudar além da meta continua permitido e não deixa pendência perdida.
        r = _resumo(trilha, [*feitos, _feito('art-7', '2027-01-07')], hoje='2027-01-07')
        self.assertEqual(sum(s['meta'] for s in r['semanas'] if s['quando'] == 'futura'), 14)

    def test_dia_livre_nao_cobra_meta(self) -> None:
        resumo = _resumo(_trilha(dias_semana=[1, 2]))
        self.assertTrue(resumo['dia_livre'])
        self.assertEqual((resumo['cota_hoje'], resumo['metas_hoje']), (0, []))

    def test_pendencia_na_reta_final_continua_no_plano(self) -> None:
        resumo = _resumo(_trilha(semanas_revisao=2), hoje='2027-01-29')
        self.assertGreater(resumo['pendentes_hoje'], 0)

    def test_teoria_marcada_conta_no_dia(self) -> None:
        resumo = _resumo(_trilha(teoria_concluida={'0.0': '2027-01-04T12:00:00Z'}))
        self.assertEqual((resumo['feitos_hoje'], resumo['itens'][0]['feitas']), (1, 1))

    def test_sem_data_segue_a_meta_diaria(self) -> None:
        resumo = _resumo(_trilha(data_prova=''))
        self.assertEqual(resumo['semana']['meta'], 20)
        self.assertEqual([d['pendentes'] for d in resumo['semana']['dias']], [3] * 6 + [2])

    def test_prova_muito_distante_nao_gera_lista_sem_fim(self) -> None:
        self.assertLessEqual(len(_resumo(_trilha(data_prova='2099-01-01'))['semanas']), 61)

    def test_trilha_gravada_antes_do_cronograma_continua_valendo(self) -> None:
        dados = _trilha().to_dict()
        for campo in ('dias_semana', 'semanas_revisao', 'teoria_concluida'):
            del dados[campo]
        trilha = TrilhaEdital.from_dict(dados)
        self.assertEqual((trilha.dias_semana, trilha.semanas_revisao), (list(range(7)), 0))

    def test_tempo_por_item_e_por_atividade(self) -> None:
        def sessao(i, meta, trilha_id, atividade='leitura'):
            return SessaoEstudo(
                id=f'sessao-{i}',
                data='2027-01-04',
                segundos=1800,
                meta=meta,
                trilha_id=trilha_id,
                atividade=atividade,
            )

        sessoes = [
            sessao(1, 'art-2', ''),
            sessao(2, 't:0.0', 't', 'teoria'),
            sessao(3, 't:0.0', 'outra'),
        ]
        resumo = _resumo(_trilha(), sessoes=sessoes)
        self.assertEqual([i['tempo'] for i in resumo['itens']], ['1h', ''])
        # Meia hora gravada antes desta versão, só no resumo do dia, aparece como "Sem detalhe".
        semana = resumir_semana_estudo(
            [RegistroEstudoDiario(data='2027-01-04', segundos_estudados=7200)],
            sessoes,
            '2027-01-05',
            meta_diaria_minutos=60,
            dias_semana=[0, 1],
            trilha=resumo,
        )
        self.assertEqual((semana['tempo'], semana['meta_tempo']), ('2h', '2h'))
        self.assertEqual(
            {a['rotulo']: a['tempo'] for a in semana['atividades']},
            {
                'Leitura da CF e julgados': '1h',
                'Doutrina e teoria': '30 min',
                'Sem detalhe': '30 min',
            },
        )
        self.assertEqual(duracao(65), '1h05')


class ApiCronogramaTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        banco = Path(tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(3), banco, ano_maximo=2026)
        self.repo = RepositorioMemoria()
        auth = ProvedorAuthMemoria()
        app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': auth,
            }
        )
        self.client = app.test_client()
        self.repo.salvar_usuario(Usuario(uid='a', email='a@teste.local'))
        auth.registrar_token('a', IdentidadeFirebase(uid='a', email='a@teste.local'))
        self.client.post(
            '/api/auth/sessao', json={'idToken': 'a'}, headers={'X-Requested-With': 'fetch'}
        )
        self.client.get('/conta')
        with self.client.session_transaction() as sessao:
            self.csrf = {'X-CSRF-Token': sessao['csrf_token']}
        itens = [
            {'numero': '1', 'assuntos': [_assunto('Teoria'), _assunto('Fundamentos', 'art-1')]}
        ]
        self.repo.salvar_trilha_edital(
            'a', TrilhaEdital(id='t', titulo='ENAM', data_prova='2099-01-01', itens=itens), limite=1
        )
        self.hoje = data_hoje_iso()

    def _sessao(self, **corpo):
        base = {'id': 'sessao-0001', 'segundos': 1500}
        return self.client.post('/api/conta/sessoes-estudo', json=base | corpo, headers=self.csrf)

    def _segundos(self) -> int:
        return sum(r.segundos_estudados for r in self.repo.listar_estudo_diario('a'))

    def test_sessao_repetida_soma_uma_vez_e_exclusao_devolve_o_tempo(self) -> None:
        for _ in range(2):
            self.assertEqual(self._sessao(meta='art-1', atividade='leitura').status_code, 201)
        self.assertEqual(self._segundos(), 1500)
        sessao = self.repo.listar_sessoes_estudo('a')[0]
        self.assertEqual((sessao.meta, sessao.rotulo), ('art-1', 'Art. 1º'))
        pacote = self.client.get('/api/conta/exportar-lgpd').json
        self.assertEqual(len(pacote['sessoes_estudo']), 1)
        rota = '/api/conta/sessoes-estudo/sessao-0001'
        self.assertEqual(self.client.delete(rota).status_code, 403)
        self.assertEqual(self.client.delete(rota, headers=self.csrf).status_code, 200)
        self.assertEqual(self.client.delete(rota, headers=self.csrf).status_code, 404)
        self.assertEqual(self._segundos(), 0)

    def test_assunto_da_trilha_e_meta_inexistente(self) -> None:
        self._sessao(meta='t:0.0', trilha_id='t', atividade='teoria')
        self.assertEqual(self.repo.listar_sessoes_estudo('a')[0].rotulo, 'Teoria')
        # Trilha excluída com o cronômetro ligado: guarda o tempo sem o assunto.
        self.assertEqual(
            self._sessao(id='sessao-0002', meta='t:0.0', trilha_id='x').status_code, 201
        )
        self.assertEqual(self._segundos(), 3000)

    def test_data_futura(self) -> None:
        amanha = (dt.date.fromisoformat(self.hoje) + dt.timedelta(days=1)).isoformat()
        self.assertEqual(self._sessao(data=amanha, origem='manual').status_code, 400)
        self.assertEqual(self._sessao(data=amanha).status_code, 201)
        self.assertEqual(self.repo.listar_sessoes_estudo('a')[0].data, self.hoje)
        self.assertEqual(self._sessao(id='sessao-0003', atividade='x').status_code, 400)

    def test_ajustar_cronograma_e_revisar_trilha_preservam_o_que_foi_feito(self) -> None:
        rota = '/api/conta/trilhas-edital/t'
        marcar = self.client.put(f'{rota}/teoria/0.0', json={'estudado': True}, headers=self.csrf)
        self.assertEqual(marcar.status_code, 200)
        # Assunto com artigo se conclui pelo dispositivo.
        com_artigo = self.client.put(
            f'{rota}/teoria/0.1', json={'estudado': True}, headers=self.csrf
        )
        self.assertEqual(com_artigo.status_code, 404)
        ajuste = {'data_prova': '2098-01-01', 'dias_semana': [0, 1], 'semanas_revisao': 2}
        resp = self.client.put(f'{rota}/cronograma', json=ajuste, headers=self.csrf)
        self.assertEqual(resp.status_code, 200)
        for invalido in ({'dias_semana': []}, {'dias_semana': [9]}, {'semanas_revisao': 99}):
            resp = self.client.put(f'{rota}/cronograma', json=ajuste | invalido, headers=self.csrf)
            self.assertEqual(resp.status_code, 400, invalido)
        self.client.put(rota, json={'titulo': 'Novo', 'data_prova': ''}, headers=self.csrf)
        salva = self.repo.obter_trilha_edital('a', 't')
        self.assertEqual(
            (salva.titulo, salva.dias_semana, salva.semanas_revisao), ('Novo', [0, 1], 2)
        )
        self.assertIn('0.0', salva.teoria_concluida)

    def test_marcar_estudado_com_valor_explicito_nao_alterna(self) -> None:
        for _ in range(2):
            resp = self.client.post(
                '/api/conta/estudados/art-1', json={'estudado': True}, headers=self.csrf
            )
            self.assertTrue(resp.json['estudado'])
        self.assertEqual(len(self.repo.listar_estudados('a')), 1)

    def test_paginas_e_opcoes_do_cronometro(self) -> None:
        dados = self.client.get('/api/conta/cronometro').json
        self.assertEqual(dados['metas'][0]['rotulo'], 'Teoria')
        painel = self.client.get('/conta').get_data(as_text=True)
        for texto in ('Metas da semana', 'Edital: feito e pendente', 'Onde foi o tempo da semana'):
            self.assertIn(texto, painel)
        cronograma = self.client.get('/conta/trilhas').get_data(as_text=True)
        for texto in (
            'Esta semana',
            'Semana a semana',
            'Edital verticalizado',
            'Ajustar cronograma',
        ):
            self.assertIn(texto, cronograma)
        self.assertNotIn(' style=', cronograma + painel)


if __name__ == '__main__':
    unittest.main()
