"""S23: leitura do edital, dicionário de temas, trilha do estudante e plano de hoje."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Estudado, TrilhaEdital, Usuario
from constituicao.contas.repositorio import LimitePlanoExcedidoError, RepositorioMemoria
from constituicao.contas.repositorio_firestore import RepositorioFirestore
from constituicao.contas.trilhas_edital import (
    aplicar_revisoes,
    escolher_trilha_do_dia,
    reaproveitar_revisoes,
    resumir_trilha,
)
from constituicao.editais.associacao import (
    associar_assunto,
    associar_conteudo,
    carregar_dicionario,
)
from constituicao.editais.texto import ler_conteudo, palavras, recortar_bloco
from constituicao.ingestao import ingerir_dados
from constituicao.leis import IDS_LEIS
from constituicao.web import criar_app
from test_consultas import _payload_denso

EDITAIS = Path(__file__).with_name('editais')
ORDEM = {
    slug: i for i, slug in enumerate((EDITAIS / 'dispositivos.txt').read_text('utf-8').split())
}
_spec = importlib.util.spec_from_file_location(
    'medir_s23', Path(__file__).parents[1] / 'docs' / 's23' / 'medir.py'
)
medir = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(medir)

# Metas fixadas depois da medição (docs/s23/MEDICAO.md)
META_ACERTO = 0.95
META_FORCADO = 0.01


def _slugs(texto: str) -> list[str]:
    return list(associar_assunto(texto, ORDEM).dispositivos)


class LeituraDoEditalTest(unittest.TestCase):
    def test_isola_constitucional_quando_vem_o_edital_inteiro(self) -> None:
        texto = (
            'Quadro de provas\nDIREITO CONSTITUCIONAL\n10 questões\nDIREITO CIVIL\n12 questões\n'
            'II. DIREITO CONSTITUCIONAL\n1. Poder Legislativo.\n'
            'TRIBUNAL DE JUSTIÇA | CONCURSO PÚBLICO 2026  60\n2. Poder Executivo.\n'
            'III.DIREITO ADMINISTRATIVO\n1. Licitação.'
        )
        self.assertEqual(recortar_bloco(texto), '1. Poder Legislativo.\n2. Poder Executivo.')

    def test_numeracao_sem_ponto_do_cebraspe(self) -> None:
        itens = ler_conteudo(
            'DIREITO CONSTITUCIONAL: 1 Constituição. 1.1 Conceito e classificação. 2 Poder '
            'Judiciário: funções. 3 Mandado de injunção.\nDIREITO CIVIL: 1 Pessoas.'
        )
        self.assertEqual([i.numero for i in itens], ['1', '2', '3'])
        self.assertEqual(itens[2].assuntos, ('Mandado de injunção',))

    def test_termo_generico_acompanha_o_assunto_anterior(self) -> None:
        itens = ler_conteudo('1. Cláusulas pétreas. Natureza. Espécies. Iniciativa das leis.')
        self.assertEqual(
            itens[0].assuntos, ('Cláusulas pétreas; Natureza; Espécies', 'Iniciativa das leis')
        )

    def test_texto_sem_numeracao_vira_um_item(self) -> None:
        itens = ler_conteudo('Habeas corpus; habeas data (cabimento; legitimidade)')
        self.assertEqual(
            itens[0].assuntos, ('Habeas corpus', 'habeas data (cabimento; legitimidade)')
        )
        self.assertEqual(ler_conteudo(' \n '), [])

    def test_palavra_partida_pelo_pdf_ainda_e_reconhecida(self) -> None:
        self.assertEqual(_slugs('Sú mula Vinculante'), ['art-103-a'])
        self.assertEqual(_slugs('açã o popular'), ['art-5-inc-lxxiii'])


class DicionarioTest(unittest.TestCase):
    def test_referencias_existem_e_expressoes_nao_se_repetem(self) -> None:
        dicionario = carregar_dicionario()
        self.assertEqual(len({t.id for t in dicionario.temas}), len(dicionario.temas))
        donos: dict[str, str] = {}
        for expressao, tema in dicionario.expressoes:
            self.assertTrue(expressao, tema.id)
            self.assertEqual(donos.setdefault(expressao, tema.id), tema.id, expressao)
        for tema in dicionario.temas:
            with self.subTest(tema=tema.id):
                self.assertEqual(tema.tipo == 'dispositivo', bool(tema.dispositivos))
                self.assertEqual(tema.tipo != 'dispositivo', bool(tema.nota))
                self.assertLessEqual(set(tema.leis), set(IDS_LEIS))
                for referencia in tema.dispositivos:
                    for slug in referencia.split('..'):
                        self.assertIn(slug, ORDEM)

    def test_acerto_nos_cinco_editais_classificados_a_mao(self) -> None:
        total = certos = forcados = 0
        for edital, respostas in medir.ler_gabarito().items():
            itens = ler_conteudo((EDITAIS / f'{edital}.txt').read_text('utf-8'))
            vereditos = []
            for item, dados in zip(itens, associar_conteudo(itens, ORDEM), strict=True):
                for i, assunto in enumerate(dados['assuntos']):
                    vereditos.append(
                        medir.avaliar(respostas[f'{item.numero}.{i}'], assunto['dispositivos'])
                    )
            self.assertEqual(len(vereditos), len(respostas), edital)
            with self.subTest(edital=edital):
                self.assertGreaterEqual(vereditos.count('certo') / len(vereditos), META_ACERTO)
            total += len(vereditos)
            certos += vereditos.count('certo')
            forcados += vereditos.count('forçado')
        self.assertEqual(total, 500)
        self.assertGreaterEqual(certos / total, META_ACERTO)
        self.assertLessEqual(forcados / total, META_FORCADO)

    def test_doutrina_e_lei_de_fora_nao_recebem_artigo(self) -> None:
        for texto, situacao in (
            ('Neoconstitucionalismo', 'teoria'),
            ('Dimensão objetiva e subjetiva dos direitos fundamentais', 'teoria'),
            ('Lei Orgânica da Magistratura Nacional', 'lei'),
            ('Lei nº 14.701/2023 e jurisprudência pertinente', 'lei'),
            ('Emenda Constitucional nº 45/2004', 'sem_artigo'),
            ('Teorias da Justiça', 'sem_artigo'),
        ):
            with self.subTest(texto=texto):
                assunto = associar_assunto(texto, ORDEM)
                self.assertEqual((assunto.situacao, assunto.dispositivos), (situacao, ()))

    def test_constituicao_do_estado_deixa_o_item_fora_da_base(self) -> None:
        itens = ler_conteudo('1. Constituição do Estado de Goiás. Poder Legislativo. 2. Saúde.')
        dados = associar_conteudo(itens, ORDEM)
        self.assertTrue(all(not a['dispositivos'] for a in dados[0]['assuntos']))
        self.assertIn('art-196', dados[1]['assuntos'][0]['dispositivos'])

    def test_tema_especifico_dispensa_o_capitulo(self) -> None:
        self.assertEqual(_slugs('Autonomia administrativa e financeira do Judiciário'), ['art-99'])
        self.assertEqual(
            _slugs('Autonomia administrativa e financeira do Poder Judiciário'), ['art-99']
        )
        juntos = _slugs('Poder Executivo e medida provisória')
        self.assertIn('art-62', juntos)
        self.assertIn('art-84', juntos)

    def test_artigo_citado_so_vale_para_a_constituicao(self) -> None:
        self.assertEqual(_slugs('O art. 243 da CF/88'), ['art-243'])
        self.assertEqual(_slugs('Arts. 20 a 22 da Constituição Federal')[-1], 'art-22')
        self.assertEqual(_slugs('Crimes (arts. 290 a 354 do Código Eleitoral)'), [])

    def test_lei_da_lista_fechada_acompanha_o_tema(self) -> None:
        assunto = associar_assunto('Mandado de segurança (Lei nº 12.016/2009)', ORDEM)
        self.assertEqual(assunto.leis, ('lei-12016',))
        self.assertEqual(assunto.situacao, 'ligado')


def _item(*assuntos: tuple[str, list[str]], **extra) -> dict:
    return {
        'numero': '1',
        'texto': '',
        'assuntos': [
            {'texto': t, 'situacao': '', 'temas': [], 'dispositivos': d, 'leis': [], 'nota': ''}
            | extra
            for t, d in assuntos
        ],
    }


def _estudado(slug: str, quando: str) -> Estudado:
    return Estudado(slug, 'titulo-2', slug, estudado_em=quando)


class RitmoDaTrilhaTest(unittest.TestCase):
    SLUGS = ('art-5-inc-lxix', 'art-6', 'art-7', 'art-8', 'art-9', 'art-10', 'art-103-a')

    def _trilha(self, data: str = '', **k) -> TrilhaEdital:
        itens = [_item(('a', list(self.SLUGS)), ('b', ['art-6']))]
        return TrilhaEdital(id=k.pop('id', 't'), titulo='ENAM', data_prova=data, itens=itens)

    def _resumo(self, trilha, estudados=(), hoje='2027-01-10'):
        return resumir_trilha(trilha, estudados, hoje, meta_diaria=3)

    def test_divide_o_que_falta_ate_a_vespera(self) -> None:
        resumo = self._resumo(self._trilha('2027-01-13'))
        self.assertEqual(
            (resumo['total'], resumo['cota_hoje'], resumo['pendentes_hoje']), (7, 3, 3)
        )
        self.assertEqual(resumo['proximo'], 'art-5-inc-lxix')

    def test_cota_do_dia_nao_cresce_nem_encolhe_enquanto_se_estuda(self) -> None:
        # 01:30 UTC do dia 11 ainda é dia 10 em Brasília
        hoje = [_estudado('art-6', '2027-01-11T01:30:00Z')]
        resumo = self._resumo(self._trilha('2027-01-13'), hoje)
        self.assertEqual((resumo['cota_hoje'], resumo['pendentes_hoje']), (3, 2))

    def test_artigo_estudado_conclui_o_inciso_mas_nao_o_artigo_de_letra(self) -> None:
        antes = '2027-01-01T12:00:00Z'
        resumo = self._resumo(
            self._trilha(), [_estudado('art-5', antes), _estudado('art-103', antes)]
        )
        self.assertEqual(resumo['concluidos'], {'art-5-inc-lxix'})

    def test_dia_da_prova_e_depois_saem_do_plano(self) -> None:
        for data in ('2027-01-10', '2027-01-09'):
            resumo = self._resumo(self._trilha(data))
            self.assertEqual(resumo['pendentes_hoje'], 0)
            self.assertIsNone(escolher_trilha_do_dia([resumo]))

    def test_prova_mais_proxima_entra_no_plano(self) -> None:
        resumos = [
            self._resumo(self._trilha(data, id=str(i)))
            for i, data in enumerate(('', '2027-05-01', '2027-02-01'))
        ]
        self.assertEqual(escolher_trilha_do_dia(resumos)['id'], '2')
        self.assertEqual(escolher_trilha_do_dia(resumos[:1])['id'], '0')
        self.assertIsNone(escolher_trilha_do_dia([]))

    def test_revisao_anterior_vale_para_o_edital_repetido(self) -> None:
        dispositivos = {s: {'ordem': i, 'rotulo': s, 'indice': i} for s, i in ORDEM.items()}
        antigo = [_item(('Marco temporal indígena', ['art-231', 'art-232']))]
        aplicar_revisoes(antigo, {'0.0': ['art-231']}, dispositivos)
        trilha = TrilhaEdital(id='t', titulo='TJPE', itens=antigo)
        novo = [_item(('Marco temporal  indígena.', ['art-231', 'art-232']), ('x', ['art-6']))]
        self.assertEqual(reaproveitar_revisoes(novo, [trilha], dispositivos), 1)
        self.assertEqual(novo[0]['assuntos'][0]['dispositivos'], ['art-231'])
        self.assertTrue(novo[0]['assuntos'][0]['revisado'])
        self.assertNotIn('revisado', novo[0]['assuntos'][1])


class ApiTrilhasTest(unittest.TestCase):
    EDITAL = (
        'DIREITO CONSTITUCIONAL\n1. Neoconstitucionalismo. Fundamentos constitucionais.\n'
        '2. Dignidade da pessoa humana.\nDIREITO CIVIL\n1. Pessoas.'
    )

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(3), banco, ano_maximo=2026)
        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
            }
        )
        self.client = app.test_client()

    def _entrar(self, uid: str, plano: str = 'gratuito') -> None:
        self.repo.salvar_usuario(
            Usuario(
                uid=uid,
                email=f'{uid}@teste.local',
                plano=plano,
                status_assinatura='ativo' if plano != 'gratuito' else 'inativo',
            )
        )
        self.auth.registrar_token(uid, IdentidadeFirebase(uid=uid, email=f'{uid}@teste.local'))
        self.client.post(
            '/api/auth/sessao', json={'idToken': uid}, headers={'X-Requested-With': 'fetch'}
        )
        self.client.get('/conta/trilhas')
        with self.client.session_transaction() as sessao:
            self.csrf = {'X-CSRF-Token': sessao['csrf_token']}

    def _criar(self, **corpo):
        dados = {'titulo': 'ENAM', 'texto': self.EDITAL, 'data_prova': '2099-01-01'} | corpo
        return self.client.post('/api/conta/trilhas-edital', json=dados, headers=self.csrf)

    def test_exige_login_e_csrf(self) -> None:
        rota = '/api/conta/trilhas-edital'
        self.assertEqual(self.client.post(rota, json={}).status_code, 401)
        self.assertEqual(self.client.get(f'{rota}/x').status_code, 401)
        self.assertEqual(self.client.get('/conta/trilhas').status_code, 302)
        self._entrar('a')
        for metodo, caminho in (
            ('post', '/analisar'),
            ('post', ''),
            ('put', '/x'),
            ('delete', '/x'),
        ):
            with self.subTest(metodo=metodo, caminho=caminho):
                resp = getattr(self.client, metodo)(rota + caminho, json={})
                self.assertEqual(resp.status_code, 403)

    def test_percurso_analisar_ajustar_salvar_revisar_excluir(self) -> None:
        self._entrar('a')
        resp = self.client.post(
            '/api/conta/trilhas-edital/analisar', json={'texto': self.EDITAL}, headers=self.csrf
        )
        self.assertEqual(resp.status_code, 200)
        assuntos = [a for i in resp.json['itens'] for a in i['assuntos']]
        self.assertEqual([a['dispositivos'] for a in assuntos], [[], ['art-1'], ['art-1-inc-iii']])
        self.assertEqual(self.repo.listar_trilhas_edital('a'), [])

        criada = self._criar(revisoes={'1.0': ['art-1', 'art-1-inc-iii']})
        self.assertEqual(criada.status_code, 200, criada.json)
        trilha = self.repo.listar_trilhas_edital('a')[0]
        self.assertTrue(trilha.itens[1]['assuntos'][0]['revisado'])
        self.assertEqual(trilha.slugs(), ['art-1', 'art-1-inc-iii'])

        html = self.client.get('/conta/trilhas').get_data(as_text=True)
        self.assertIn('Prova em 01/01/2099', html)
        self.assertIn('O plano gratuito guarda uma trilha', html)
        self.assertIn('da trilha ENAM', self.client.get('/conta').get_data(as_text=True))
        hoje = self.client.get('/api/conta/hoje').json['trilha']
        self.assertEqual(hoje, {'titulo': 'ENAM', 'pendentes_hoje': 1, 'proximo': 'art-1'})

        rota = f'/api/conta/trilhas-edital/{trilha.id}'
        self.assertEqual(self.client.get(rota).json['titulo'], 'ENAM')
        novo = {'titulo': 'ENAM 2', 'data_prova': '', 'revisoes': {'1.0': ['art-1-inc-iii']}}
        self.assertEqual(self.client.put(rota, json=novo, headers=self.csrf).status_code, 200)
        salva = self.repo.obter_trilha_edital('a', trilha.id)
        self.assertEqual((salva.titulo, salva.data_prova), ('ENAM 2', ''))
        self.assertEqual(salva.criado_em, trilha.criado_em)

        lgpd = self.client.get('/api/conta/exportar-lgpd').json
        self.assertEqual(lgpd['trilhas_edital'][0]['titulo'], 'ENAM 2')
        self.assertEqual(self.client.delete(rota, headers=self.csrf).status_code, 200)
        self.assertEqual(self.client.get(rota).status_code, 404)

    def test_trilha_de_outra_pessoa_nao_aparece(self) -> None:
        self._entrar('a')
        id_a = self._criar().json['id']
        self._entrar('b')
        rota = f'/api/conta/trilhas-edital/{id_a}'
        self.assertEqual(self.client.get(rota).status_code, 404)
        resp = self.client.put(rota, json={'titulo': 'x'}, headers=self.csrf)
        self.assertEqual(resp.status_code, 404)
        self.client.delete(rota, headers=self.csrf)
        self.assertEqual(len(self.repo.listar_trilhas_edital('a')), 1)

    def test_limite_do_plano(self) -> None:
        self._entrar('a')
        self.assertEqual(self._criar().status_code, 200)
        segunda = self._criar()
        self.assertEqual(segunda.status_code, 403)
        self.assertTrue(segunda.json['limite_atingido'])
        self._entrar('p', plano='pro_mensal')
        self.assertEqual([self._criar().status_code for _ in range(2)], [200, 200])

    def test_recusa_conteudo_e_ajuste_invalidos(self) -> None:
        self._entrar('a')
        casos = (
            {'texto': ''},
            {'texto': 'Receita de bolo de fubá.'},
            {'texto': 'x' * 500_001},
            {'titulo': '  '},
            {'data_prova': '31/02/2027'},
            {'revisoes': {'0.0': ['art-999']}},
            {'revisoes': {'9.9': ['art-1']}},
            {'revisoes': {'0.0': 'art-1'}},
            {'revisoes': ['art-1']},
            {'revisoes': {'0.1': [], '1.0': []}},
        )
        for corpo in casos:
            with self.subTest(corpo=str(corpo)[:60]):
                self.assertEqual(self._criar(**corpo).status_code, 400)
        self.assertEqual(self.repo.listar_trilhas_edital('a'), [])

    def test_exclusao_da_conta_leva_as_trilhas(self) -> None:
        self._entrar('a')
        self._criar()
        self.repo.excluir_usuario_completo('a')
        self.assertEqual(self.repo.listar_trilhas_edital('a'), [])


class FirestoreTrilhasTest(unittest.TestCase):
    def _repo(self, existentes: int, existe: bool):
        db = mock.MagicMock()
        colecao = db.collection.return_value.document.return_value.collection.return_value
        colecao.limit.return_value.stream.return_value = [mock.Mock()] * existentes
        colecao.document.return_value.get.return_value.exists = existe
        return RepositorioFirestore(db), colecao

    def test_salvar_respeita_o_limite_e_permite_atualizar(self) -> None:
        trilha = TrilhaEdital(id='t', titulo='ENAM')
        repo, colecao = self._repo(1, existe=False)
        with self.assertRaises(LimitePlanoExcedidoError):
            repo.salvar_trilha_edital('u', trilha, limite=1)
        colecao.document.return_value.set.assert_not_called()
        repo, colecao = self._repo(1, existe=True)
        repo.salvar_trilha_edital('u', trilha, limite=1)
        gravado = colecao.document.return_value.set.call_args.args[0]
        self.assertEqual(TrilhaEdital.from_dict(gravado).titulo, 'ENAM')


class NormalizacaoTest(unittest.TestCase):
    def test_singular_e_plural_coincidem(self) -> None:
        for um, varios in (
            ('imunidade parlamentar', 'imunidades parlamentares'),
            ('ação constitucional', 'ações constitucionais'),
            ('juiz federal', 'juízes federais'),
        ):
            self.assertEqual(palavras(um), palavras(varios))


if __name__ == '__main__':
    unittest.main()
