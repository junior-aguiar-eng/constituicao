"""Testes da Etapa S8 — Quick Wins Concursos (Lacunas, Foco Prova, Trilhas e Novidades)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.consultas import listar_novidades_por_dispositivos, obter_timeline_dispositivo
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import (
    Estudado,
    Favorito,
    Marcacao,
    Usuario,
    calcular_direitos_plano,
)
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.contas.servicos_conta import (
    NotificadorAlertasMemoria,
    avaliar_alertas_pos_revisao,
)
from constituicao.contas.trilhas_curadas import (
    TRILHAS_CURADAS,
    obter_trilha_curada,
    resumir_trilhas_com_progresso,
)
from constituicao.db import caminho_banco_padrao, conectar
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_conta_s3 import _payload_s3


def _payload_s8() -> dict:
    dados = _payload_s3()
    # Garante inciso III do Art. 1º (art-1-inc-iii) com marco de EC e julgados pré/pós-EC
    prox_ordem = len(dados['itens']) + 1
    dados['itens'].append(
        {
            'id': 'item-inc-iii',
            'ordem': prox_ordem,
            'texto': 'III — a dignidade da pessoa humana; (Redação dada pela EC 45/2004)',
            'nivel': 2,
            'pai_id': 'item-4',
            'grupos': [
                {
                    'categoria': 'Súmula vinculante',
                    'registros': [
                        {
                            'texto': (
                                'Uso excepcional de algemas exige justificativa escrita. '
                                '[Súmula Vinculante 11, P, j. 13-8-2002, DJE de 22-8-2002.]'
                            ),
                            'links': [],
                        }
                    ],
                },
                {
                    'categoria': 'Controle concentrado de constitucionalidade',
                    'registros': [
                        {
                            'texto': (
                                'Estado de coisas inconstitucional prisional. '
                                '[ADPF 347, rel. min. Marco Aurélio, j. 4-10-2023, '
                                'P, DJE de 19-12-2023.]'
                            ),
                            'links': [],
                        }
                    ],
                },
                {
                    'categoria': 'Julgados correlatos',
                    'registros': [
                        {
                            'texto': (
                                'Decisão de Turma correlata. '
                                '[HC 999999, rel. min. Teste, j. 15-3-2024, '
                                '1ª T, DJE de 25-3-2024.]'
                            ),
                            'links': [],
                        }
                    ],
                },
            ],
        }
    )
    return dados


class ConcursosS8Test(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        self.stripe = ProvedorStripeMemoria(webhook_secret='whsec_test')
        self.notificador = NotificadorAlertasMemoria()
        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.db_path,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
                'STRIPE_PROVEDOR': self.stripe,
                'ALERTAS_NOTIFICADOR': self.notificador,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _autenticar(
        self, *, uid: str, email: str, plano: str = 'gratuito', status: str = 'inativo'
    ) -> str:
        self.repo.salvar_usuario(
            Usuario(
                uid=uid,
                email=email,
                nome='Candidato Teste',
                plano=plano,
                status_assinatura=status,
                pro_ate='2099-01-01T00:00:00Z' if plano != 'gratuito' else None,
            )
        )
        self.auth.registrar_token(
            f'tok-{uid}',
            IdentidadeFirebase(
                uid=uid,
                email=email,
                nome='Candidato Teste',
                email_verified=True,
                role='leitor',
            ),
        )
        resp = self.client.post(
            '/api/auth/sessao',
            json={'idToken': f'tok-{uid}'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(resp.status_code, 200)
        conta = self.client.get('/conta')
        self.assertEqual(conta.status_code, 200)
        html = conta.get_data(as_text=True)
        marcador = 'data-csrf="'
        ini = html.index(marcador) + len(marcador)
        fim = html.index('"', ini)
        return html[ini:fim]

    def test_trilhas_curadas_progresso_e_slugs_reais(self) -> None:
        self.assertEqual(len(TRILHAS_CURADAS), 5)
        resumo = resumir_trilhas_com_progresso({'art-1-inc-iii', 'art-5'})
        primeira = next(t for t in resumo if t['trilha_id'] == 'direitos-fundamentais-remedios')
        self.assertEqual(primeira['concluidos'], 2)
        self.assertGreater(primeira['percentual'], 0)

        banco_real = caminho_banco_padrao()
        if banco_real.is_file():
            with conectar(banco_real, somente_leitura=True) as db:
                for trilha in TRILHAS_CURADAS:
                    for slug in trilha.dispositivos_slugs:
                        row = db.execute(
                            'SELECT 1 FROM dispositivos WHERE slug = ?', (slug,)
                        ).fetchone()
                        self.assertIsNotNone(
                            row, f'Slug inexistente na base real: {slug} ({trilha.trilha_id})'
                        )

    def test_clonar_trilha_respeita_plano_csrf_e_cria_caderno(self) -> None:
        csrf_free = self._autenticar(uid='u-free', email='free@teste.com')
        resp_free = self.client.post(
            '/api/conta/trilhas/direitos-fundamentais-remedios/clonar',
            json={},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(resp_free.status_code, 403)
        self.assertTrue(resp_free.get_json()['requer_pro'])

        csrf_pro = self._autenticar(
            uid='u-pro', email='pro@teste.com', plano='pro_mensal', status='ativo'
        )
        resp_sem_csrf = self.client.post(
            '/api/conta/trilhas/direitos-fundamentais-remedios/clonar',
            json={},
        )
        self.assertEqual(resp_sem_csrf.status_code, 403)

        resp_ok = self.client.post(
            '/api/conta/trilhas/direitos-fundamentais-remedios/clonar',
            json={},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(resp_ok.status_code, 201)
        dados = resp_ok.get_json()
        self.assertTrue(dados['ok'])
        self.assertEqual(
            dados['caderno']['titulo'],
            obter_trilha_curada('direitos-fundamentais-remedios').titulo,
        )
        self.assertGreaterEqual(len(dados['caderno']['itens']), 1)

        pg = self.client.get('/conta/cadernos')
        self.assertEqual(pg.status_code, 200)
        html = pg.get_data(as_text=True)
        self.assertIn('Trilhas prontas para concursos', html)
        self.assertIn('Clonar como caderno', html)

    def test_filtro_foco_prova_e_badge_anterior_ec_publicos_sem_cookie(self) -> None:
        tl = obter_timeline_dispositivo('item-inc-iii', foco_prova=True, caminho_banco=self.db_path)
        self.assertIsNotNone(tl)
        self.assertTrue(tl['foco_prova'])
        self.assertTrue(all(j['vinculante'] for j in tl['julgados']))
        # S19.5: súmula vinculante antiga continua no filtro e vem antes dos demais.
        self.assertEqual(
            [j['titulo'] for j in tl['julgados']], ['Súmula Vinculante 11', 'ADPF 347']
        )

        tl_full = obter_timeline_dispositivo('item-inc-iii', caminho_banco=self.db_path)
        por_titulo = {j['titulo']: j for j in tl_full['julgados']}
        self.assertEqual(por_titulo['Súmula Vinculante 11']['anterior_ec'], 'Anterior à EC 45/2004')
        self.assertIsNone(por_titulo['ADPF 347']['anterior_ec'])

        resp = self.client.get('/api/dispositivos/item-inc-iii/timeline?foco_prova=1')
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('Set-Cookie', resp.headers)
        self.assertTrue(resp.get_json()['foco_prova'])

    def test_alerta_o_que_voce_estudou_mudou_e_banner_conta(self) -> None:
        u_pro = Usuario(
            uid='u-est',
            email='estudante@teste.com',
            nome='Ana',
            plano='pro_anual',
            status_assinatura='ativo',
            pro_ate='2099-01-01T00:00:00Z',
        )
        self.repo.salvar_usuario(u_pro)
        self.assertTrue(calcular_direitos_plano(u_pro).pode_clonar_trilhas)
        self.repo.alternar_estudado(
            'u-est',
            Estudado(
                dispositivo_slug='art-1-inc-iii',
                rotulo_completo='Art. 1º · Inciso III',
                secao_id='titulo-1',
            ),
        )
        self.repo.salvar_favorito(
            'u-est',
            Favorito(
                dispositivo_slug='art-1-inc-iii',
                dispositivo_id='item-inc-iii',
                rotulo_completo='Art. 1º · Inciso III',
                secao_id='titulo-1',
            ),
            limite=None,
        )
        self.repo.salvar_marcacao(
            'u-est',
            Marcacao(
                id='m-1',
                dispositivo_slug='art-1-inc-iii',
                secao_id='titulo-1',
                rotulo_completo='Art. 1º · Inciso III',
                posicao_inicio=0,
                posicao_fim=10,
                texto_selecionado='dignidade',
            ),
            limite=None,
        )

        enviados = avaliar_alertas_pos_revisao(
            repo=self.repo,
            notificador=self.notificador,
            base_url='https://constituicaoeosupremo.com.br',
            dispositivo_slug='art-1-inc-iii',
            dispositivo_rotulo='Art. 1º · Inciso III',
            secao_id='titulo-1',
            julgado_id='sv-99',
            julgado_titulo='Súmula Vinculante 99',
            sintese='Nova tese vinculante.',
            vinculante=True,
        )
        self.assertEqual(enviados, 1)
        self.assertIn('Dispositivo já estudado por você', self.notificador.enviados[0]['corpo'])

        dados_cand = json.dumps(
            {
                'titulo': 'ADI 7777',
                'cat_curto': 'Controle concentrado',
                'sintese': 'Nova decisão vinculante.',
            },
            ensure_ascii=False,
        )
        snap_rev = json.dumps(
            {
                'julgado_id': 'adi-7777',
                'titulo': 'ADI 7777',
                'cat_curto': 'Controle concentrado',
            },
            ensure_ascii=False,
        )
        with conectar(self.db_path, somente_leitura=False) as db:
            db.execute(
                """
                INSERT INTO vigilancia_candidatos (
                    chave, fonte, processo_chave, dispositivo_id_sugerido,
                    precisa_granularidade, prioridade, estado, dados_json,
                    coletado_em, atualizado_em
                ) VALUES (
                    'cand-1', 'api_stf', 'ADI 7777', 'item-7',
                    0, 'alta', 'aprovado', ?,
                    '2026-12-17T11:00:00Z', '2026-12-17T12:00:00Z'
                )
                """,
                (dados_cand,),
            )
            db.execute(
                """
                INSERT INTO vigilancia_revisoes (
                    candidato_chave, decisao, dispositivo_id_final,
                    revisor, motivo, snapshot_json, realizada_em
                ) VALUES (
                    'cand-1', 'aprovar', 'item-7',
                    'editor', 'Aprovado no teste', ?,
                    '2026-12-17T12:00:00Z'
                )
                """,
                (snap_rev,),
            )
            db.commit()

        novidades = listar_novidades_por_dispositivos({'art-1-inc-iii'}, caminho_banco=self.db_path)
        self.assertEqual(len(novidades), 1)
        self.assertEqual(novidades[0]['titulo'], 'ADI 7777')

        self._autenticar(
            uid='u-est', email='estudante@teste.com', plano='pro_anual', status='ativo'
        )
        pg = self.client.get('/conta')
        self.assertEqual(pg.status_code, 200)
        html = pg.get_data(as_text=True)
        self.assertIn('Novidades no STF nos artigos que você já estudou', html)
        self.assertIn('ADI 7777', html)

    def test_capa_previa_interativa_planos_e_leitor_lacunas_sem_cookie(self) -> None:
        r_capa = self.client.get('/')
        self.assertEqual(r_capa.status_code, 200)
        self.assertNotIn('Set-Cookie', r_capa.headers)
        html_capa = r_capa.get_data(as_text=True)
        self.assertIn('capa-previa-questao', html_capa)
        self.assertIn('Súmula Vinculante 11', html_capa)
        self.assertIn('capa_previa.js', html_capa)

        r_planos = self.client.get('/planos')
        self.assertEqual(r_planos.status_code, 200)
        html_planos = r_planos.get_data(as_text=True)
        self.assertIn('Modo Lacunas', html_planos)
        self.assertIn('Foco Prova', html_planos)
        self.assertIn('Trilhas prontas clonáveis', html_planos)

        r_leitor = self.client.get('/titulo/titulo-1')
        self.assertEqual(r_leitor.status_code, 200)
        self.assertNotIn('Set-Cookie', r_leitor.headers)
        html_leitor = r_leitor.get_data(as_text=True)
        self.assertIn('btn-modo-lacunas', html_leitor)
        self.assertIn('barra-lacunas', html_leitor)
        self.assertIn('lacunas.js', html_leitor)


if __name__ == '__main__':
    unittest.main()
