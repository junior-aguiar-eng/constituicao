import unittest
from unittest.mock import patch

from constituicao.contas.repositorio import CircuitBreakerIAError, RepositorioMemoria
from constituicao.contas.repositorio_firestore import RepositorioFirestore


class DocumentoMensal:
    exists = True

    def __init__(self, dados):
        self.dados = dados

    def collection(self, nome):
        return self

    def document(self, chave):
        return self

    def transaction(self):
        return self

    def get(self, transaction=None):
        return self

    def to_dict(self):
        return dict(self.dados)

    def set(self, ref, novo, merge=False):
        if not merge:
            self.dados.clear()
        self.dados.update(novo)


class MetricasIA(unittest.TestCase):
    @patch('constituicao.contas.repositorio_firestore.firestore.transactional', lambda fun: fun)
    def test_documento_legado_preserva_categorias(self):
        repo = RepositorioFirestore(DocumentoMensal({'geracoes_novas': 3}))
        repo.registrar_geracao_ia_categoria(
            'mes', categoria='dedicada', limite_global=1, operacao='tutor'
        )
        m = repo.obter_metricas_ia_mensal('mes')
        self.assertEqual(m['geracoes_compartilhadas'], 3)
        repo.registrar_geracao_ia_global('mes', limite_global=4, tokens_entrada=0, tokens_saida=0)
        m = repo.obter_metricas_ia_mensal('mes')
        self.assertEqual((m['geracoes_dedicadas'], m['geracoes_compartilhadas']), (1, 4))
        self.assertEqual(m['operacoes'], {'tutor': 1, 'explicacao': 1})
        with self.assertRaises(CircuitBreakerIAError):
            repo.registrar_geracao_ia_categoria('mes', categoria='dedicada', limite_global=1)

    def test_falha_so_libera_sem_consumo(self):
        repo = RepositorioMemoria()
        for tokens in (0, 10):
            repo.registrar_geracao_ia_categoria('mes', categoria='dedicada', limite_global=1)
            repo.concluir_geracao_ia_categoria(
                'mes', categoria='dedicada', falhou=True, tokens_entrada=tokens
            )
        self.assertEqual(repo.obter_metricas_ia_mensal('mes')['geracoes_dedicadas'], 1)

    @patch('constituicao.contas.repositorio_firestore.firestore.transactional', lambda fun: fun)
    def test_explicacao_preserva_cotas_de_estudo(self):
        from constituicao.contas.repositorio import CotaIAEsgotadaError

        repo = RepositorioFirestore(DocumentoMensal({}))
        repo.reservar_cota_ia_tipo('u', '2026-12', 'sessao', 'tutor', limite=1)
        repo.reservar_cota_ia('u', '2026-12', 'julgado', limite=5)
        with self.subTest(operacao='reserva'):
            self.assertEqual(
                repo.obter_uso_ia_tipo('u', '2026-12', 'tutor', limite=1).consumidos, 1
            )
        repo.reservar_cota_ia_tipo('u', '2026-12', 'fc', 'flashcards', limite=1)
        repo.estornar_cota_ia('u', '2026-12', 'julgado', limite=5)
        for tipo in ('tutor', 'flashcards'):
            with self.subTest(tipo=tipo), self.assertRaises(CotaIAEsgotadaError):
                repo.reservar_cota_ia_tipo('u', '2026-12', 'outra', tipo, limite=1)
