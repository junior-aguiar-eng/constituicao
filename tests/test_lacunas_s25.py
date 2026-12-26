"""S25: acertos das lacunas, agenda de revisão, plano de hoje e direitos LGPD."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import RevisaoLacunas, Usuario, data_hoje_iso
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso

DIA = dt.date(2026, 3, 2)


def _nova() -> RevisaoLacunas:
    return RevisaoLacunas(
        dispositivo_slug='art-1',
        dispositivo_rotulo='Art. 1º',
        secao_id='titulo-1',
        proxima_revisao_em=DIA.isoformat(),
    )


class AgendaTest(unittest.TestCase):
    def test_acerto_no_prazo_aumenta_o_intervalo(self) -> None:
        r = _nova()
        dia = DIA
        intervalos = []
        for _ in range(3):
            r.registrar_rodada(total=3, acertos=3, hoje=dia)
            intervalos.append(r.intervalo_dias)
            dia = dt.date.fromisoformat(r.proxima_revisao_em)
        self.assertEqual(intervalos, [1, 6, 15])
        self.assertEqual(r.rodadas, 3)

    def test_repetir_no_mesmo_dia_guarda_o_resultado_sem_mexer_na_agenda(self) -> None:
        r = _nova()
        r.registrar_rodada(total=2, acertos=0, hoje=DIA)
        agenda = (r.proxima_revisao_em, r.facilidade, r.repeticoes)
        r.registrar_rodada(total=2, acertos=2, hoje=DIA)
        self.assertEqual((r.proxima_revisao_em, r.facilidade, r.repeticoes), agenda)
        self.assertEqual((r.acertos, r.rodadas), (2, 2))

    def test_antes_da_data_so_o_erro_reagenda(self) -> None:
        r = _nova()
        r.registrar_rodada(total=10, acertos=10, hoje=DIA)
        r.registrar_rodada(total=10, acertos=10, hoje=DIA + dt.timedelta(days=1))
        self.assertEqual(r.intervalo_dias, 6)
        cedo = DIA + dt.timedelta(days=3)
        for acertos in (10, 8):
            r.registrar_rodada(total=10, acertos=acertos, hoje=cedo)
            self.assertEqual(r.intervalo_dias, 6)
        r.registrar_rodada(total=10, acertos=7, hoje=cedo)
        self.assertEqual(r.proxima_revisao_em, (cedo + dt.timedelta(days=1)).isoformat())

    def test_resultado_impossivel_e_recusado(self) -> None:
        for total, acertos in ((0, 0), (2, 3), (2, -1), (999, 1)):
            with self.subTest(total=total, acertos=acertos), self.assertRaises(ValueError):
                _nova().registrar_rodada(total=total, acertos=acertos, hoje=DIA)

    def test_ida_e_volta_do_dicionario(self) -> None:
        r = _nova()
        self.assertEqual(RevisaoLacunas.from_dict({**r.to_dict(), 'campo_antigo': 1}), r)


class RotasLacunasTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        banco = Path(tmp.name) / 'c.sqlite3'
        ingerir_dados(_payload_denso(), caminho_banco=banco)
        self.repo = RepositorioMemoria()
        self.repo.salvar_usuario(Usuario(uid='u1', email='u1@teste.local'))
        auth = ProvedorAuthMemoria()
        auth.registrar_token('t', IdentidadeFirebase(uid='u1', email='u1@teste.local'))
        self.client = criar_app(
            {
                'TESTING': True,
                'DB_PATH': banco,
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': auth,
                'SECRET_KEY': 'x',
            }
        ).test_client()

    def _entrar(self) -> dict[str, str]:
        sessao = self.client.post(
            '/api/auth/sessao', json={'idToken': 't'}, headers={'X-Requested-With': 'fetch'}
        ).json
        return {'X-CSRF-Token': sessao['csrf_token']}

    def test_exige_conta_e_csrf(self) -> None:
        corpo = {'total': 1, 'acertos': 1}
        self.assertEqual(self.client.post('/api/conta/lacunas/art-1', json=corpo).status_code, 401)
        self._entrar()
        self.assertEqual(self.client.post('/api/conta/lacunas/art-1', json=corpo).status_code, 403)

    def test_guarda_agenda_mostra_no_plano_exporta_e_apaga(self) -> None:
        cab = self._entrar()
        url = '/api/conta/lacunas/art-1'
        self.assertEqual(
            self.client.post(
                '/api/conta/lacunas/nao-existe', json={'total': 1, 'acertos': 1}, headers=cab
            ).status_code,
            404,
        )
        for ruim in ({'total': 1}, {'total': '1', 'acertos': 1}, {'total': 1, 'acertos': True}):
            self.assertEqual(self.client.post(url, json=ruim, headers=cab).status_code, 400)
        r = self.client.post(url, json={'total': 2, 'acertos': 1}, headers=cab)
        self.assertEqual(r.status_code, 200)
        self.assertGreater(r.json['proxima_revisao_em'], data_hoje_iso())
        self.assertNotIn('proximo', r.json)
        self.assertEqual(self.client.get('/api/conta/hoje').json['lacunas'], 0)

        vencida = self.repo.obter_revisao_lacunas('u1', 'art-1')
        vencida.proxima_revisao_em = vencida.ultima_revisao_em = '2026-01-01'
        self.repo.salvar_revisao_lacunas('u1', vencida)
        self.assertEqual(self.client.get('/api/conta/hoje').json['lacunas'], 1)
        self.assertIn('Começar pelas lacunas', self.client.get('/conta').text)
        self.assertIn('Revisar 1 agora', self.client.get('/conta/lacunas').text)
        self.assertEqual(len(self.client.get('/api/conta/exportar-lgpd').json['lacunas']), 1)

        r = self.client.post(url, json={'total': 2, 'acertos': 2, 'fila': True}, headers=cab)
        self.assertEqual((r.json['proximo'], r.json['pendentes']), (None, 0))

        self.assertEqual(self.client.delete(url, headers=cab).status_code, 200)
        self.assertEqual(self.repo.listar_revisoes_lacunas('u1'), [])

    def test_excluir_a_conta_apaga_as_lacunas(self) -> None:
        cab = self._entrar()
        self.client.post('/api/conta/lacunas/art-1', json={'total': 1, 'acertos': 1}, headers=cab)
        self.repo.excluir_usuario_completo('u1')
        self.assertEqual(self.repo.listar_revisoes_lacunas('u1'), [])


if __name__ == '__main__':
    unittest.main()
