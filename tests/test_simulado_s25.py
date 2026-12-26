"""S25: simulado só com questões em cache válidas, sem gerar nada e sem precedente superado."""

import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import CacheGenericoIA, Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.contas.repositorio_firestore import RepositorioFirestore
from constituicao.db import conectar
from constituicao.ia import servico_simulado
from constituicao.ia.schema_treino import chave_cache_treino, gerar_hash_treino
from constituicao.ia.servico_simulado import indexar_baterias, montar_questoes
from constituicao.ia.servico_treino import carregar_contexto_treino
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso


def questao(n: int, banca: str = 'cebraspe') -> dict:
    multipla = banca != 'cebraspe'
    return {
        'tipo': 'multipla_escolha' if multipla else 'certo_errado',
        'questao_hash': f'h{n}',
        'enunciado': f'À luz da Constituição, julgue a proposição de teste número {n}.',
        'alternativas': [
            {'letra': x, 'texto': f'Alternativa {x} de teste', 'justificativa_curta': f'Razão {x}'}
            for x in 'ABCDE'
        ]
        if multipla
        else [],
        'gabarito': 'C',
        'comentario_gabarito': 'Comentário da questão de teste.',
        'pegadinha_explorada': 'Pegadinha de teste',
        'fundamento_oficial': 'CF/88, art. 1º',
        'erro_causal_tipico': 'regra_desconhecida',
    }


def guardar_bateria(repo, banco, dispositivo, julgado=None, banca='cebraspe', n=0, **extra) -> str:
    ctx = carregar_contexto_treino(dispositivo, julgado, caminho_banco=banco)
    chave = chave_cache_treino(ctx.dispositivo_id, ctx.julgado_id, banca)
    repo.salvar_cache_ia_generico(
        'questoes_ia',
        CacheGenericoIA(
            chave_cache=chave,
            hash_fonte=extra.get('hash_fonte') or gerar_hash_treino(ctx, banca),
            versao_template=extra.get('versao', 'v1'),
            modelo='teste',
            conteudo={'questoes': [questao(n + i, banca) for i in range(3)]},
        ),
    )
    return chave


class SimuladoTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / 'c.sqlite3'
        ingerir_dados(_payload_denso(), caminho_banco=self.banco)
        with conectar(self.banco, somente_leitura=True) as db:
            self.vinculos = [
                (v['slug'], v['julgado_id'], v['secao_id'])
                for v in db.execute(
                    'SELECT d.slug, d.secao_id, v.julgado_id FROM vinculos v '
                    'JOIN dispositivos d ON d.id = v.dispositivo_id ORDER BY d.ordem, v.julgado_id'
                )
            ]
        self.repo = RepositorioMemoria()

    def _indice(self):
        return indexar_baterias(self.repo, caminho_banco=self.banco)

    def test_indice_ignora_fonte_alterada_template_antigo_e_chave_estranha(self) -> None:
        slug, julgado, secao = self.vinculos[0]
        boa = guardar_bateria(self.repo, self.banco, slug, julgado)
        guardar_bateria(self.repo, self.banco, slug, julgado, 'fgv', hash_fonte='outro')
        guardar_bateria(self.repo, self.banco, slug, julgado, 'fcc', versao='v0')
        for chave in ('x', 'nao-existe__dispositivo__fgv__v1', 'a__b__banca__v1'):
            self.repo.salvar_cache_ia_generico(
                'questoes_ia', CacheGenericoIA(chave, 'h', 'v1', 'm', {})
            )
        indice = self._indice()
        self.assertEqual([b.chave for b in indice], [boa])
        self.assertEqual((indice[0].secao_id, indice[0].julgado_id), (secao, julgado))

    def test_precedente_superado_fica_fora_tambem_quando_so_embasa_o_dispositivo(self) -> None:
        slug, julgado, _ = self.vinculos[0]
        guardar_bateria(self.repo, self.banco, slug, julgado)
        guardar_bateria(self.repo, self.banco, slug)
        embasam = {
            p['julgado_id']
            for p in carregar_contexto_treino(
                slug, caminho_banco=self.banco
            ).precedentes_vinculantes
        }
        for tipo, restam in (('modulado', 2), ('superado', 0), ('superado_em_parte', 0)):
            with (
                self.subTest(tipo=tipo),
                mock.patch.object(
                    servico_simulado,
                    'situacoes_do_julgado',
                    lambda jid, slug, tipo=tipo: (
                        [{'tipo': tipo}] if jid == julgado or jid in embasam else []
                    ),
                ),
            ):
                self.assertTrue(embasam)
                self.assertEqual(len(self._indice()), restam)

    def test_sorteio_varia_a_origem_antes_de_repetir(self) -> None:
        for i, (slug, julgado, _) in enumerate(self.vinculos[:3]):
            guardar_bateria(self.repo, self.banco, slug, julgado, n=i * 10)
        indice = self._indice()
        for semente in range(5):
            tres = montar_questoes(self.repo, indice, 3, sorteio=random.Random(semente))
            self.assertEqual(len({q['chave_cache'] for q in tres}), 3)
        todas = montar_questoes(self.repo, indice, 20)
        self.assertEqual(len({q['questao_hash'] for q in todas}), 9)
        # Bateria invalidada depois do índice não derruba o simulado
        self.repo.invalidar_cache_ia_generico('questoes_ia', indice[0].chave)
        self.assertEqual(len(montar_questoes(self.repo, indice, 20)), 6)

    def test_rota_cobra_um_treino_e_nao_chama_ia(self) -> None:
        slug, julgado, secao = self.vinculos[0]
        guardar_bateria(self.repo, self.banco, slug, julgado)
        self.repo.salvar_usuario(Usuario(uid='u1', email='u1@teste.local'))
        auth = ProvedorAuthMemoria()
        auth.registrar_token('t', IdentidadeFirebase(uid='u1', email='u1@teste.local'))
        gemini = mock.MagicMock()
        cliente = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': auth,
                'IA_CLIENTE_GEMINI': gemini,
                'SECRET_KEY': 'x',
            }
        ).test_client()
        url = '/api/conta/simulado'
        corpo = {'secao_id': secao, 'banca': 'cebraspe', 'quantidade': 5}
        self.assertEqual(cliente.post(url, json=corpo).status_code, 401)
        sessao = cliente.post(
            '/api/auth/sessao', json={'idToken': 't'}, headers={'X-Requested-With': 'fetch'}
        ).json
        self.assertEqual(cliente.post(url, json=corpo).status_code, 403)
        cab = {'X-CSRF-Token': sessao['csrf_token']}
        for ruim in ({'banca': 'x'}, {'quantidade': 7}, {'quantidade': '5'}):
            r = cliente.post(url, json={**corpo, **ruim}, headers=cab)
            self.assertEqual(r.status_code, 400)
        # Sem questão pronta: nada é descontado
        r = cliente.post(url, json={**corpo, 'banca': 'fgv'}, headers=cab)
        self.assertEqual(r.status_code, 404)

        restantes = []
        for _ in range(3):
            r = cliente.post(url, json=corpo, headers=cab)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.json['questoes']), 3)
            restantes.append(r.json['uso_treino']['restantes'])
        self.assertEqual(restantes, [2, 1, 0])
        self.assertEqual(cliente.post(url, json=corpo, headers=cab).status_code, 429)
        self.assertEqual(gemini.mock_calls, [])
        self.assertIn('Começar simulado', cliente.get('/conta/simulado').text)

    def test_pagina_sem_questoes_explica_de_onde_elas_vem(self) -> None:
        self.repo.salvar_usuario(Usuario(uid='u1', email='u1@teste.local'))
        auth = ProvedorAuthMemoria()
        auth.registrar_token('t', IdentidadeFirebase(uid='u1', email='u1@teste.local'))
        cliente = criar_app(
            {
                'DB_PATH': self.banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': auth,
                'SECRET_KEY': 'x',
            }
        ).test_client()
        cliente.post(
            '/api/auth/sessao', json={'idToken': 't'}, headers={'X-Requested-With': 'fetch'}
        )
        self.assertIn('Ainda não há questões prontas', cliente.get('/conta/simulado').text)

    def test_firestore_le_so_hash_e_versao(self) -> None:
        db = mock.MagicMock()
        doc = mock.MagicMock(id='chave')
        doc.to_dict.return_value = {'hash_fonte': 'h', 'versao_template': 'v1'}
        db.collection.return_value.select.return_value.stream.return_value = [doc]
        self.assertEqual(
            RepositorioFirestore(db).listar_resumo_cache_ia('questoes_ia'), [('chave', 'h', 'v1')]
        )
        db.collection.return_value.select.assert_called_once_with(['hash_fonte', 'versao_template'])


if __name__ == '__main__':
    unittest.main()
