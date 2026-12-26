"""Testes da Etapa S10 — Flashcards IA (SM-2 / Anki) e Busca Semântica Híbrida (RRF)."""

from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from constituicao.billing.stripe_client import ProvedorStripeMemoria
from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import (
    FlashcardEstudo,
    Marcacao,
    Usuario,
    aplicar_revisao_sm2,
)
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.embeddings import (
    IndiceVetorialReadOnly,
    ProvedorEmbeddingMemoria,
    fundir_rrf,
    gerar_indice_embeddings,
    montar_textos_hierarquicos,
)
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.ia.schema_estudo_ia import (
    ContextoFlashcardsIA,
    FlashcardModelo,
    SaidaFlashcardsIA,
    validar_flashcards_ia,
)
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_concursos_s8 import _payload_s8


class FlashcardsEBuscaHibridaS10Test(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        self.db_path = self.pasta / 'cf-stf.sqlite3'
        ingerir_dados(_payload_s8(), self.db_path, ano_maximo=2026)

        self.emb_path = self.pasta / 'cf-stf-embeddings.npz'
        self.emb_prov = ProvedorEmbeddingMemoria(dimensao=64)
        gerar_indice_embeddings(
            caminho_banco=self.db_path,
            caminho_saida=self.emb_path,
            provedor=self.emb_prov,
        )
        self.indice_vetorial = IndiceVetorialReadOnly(self.emb_path)
        self.emb_prov.total_chamadas = 0

        self.repo = RepositorioMemoria()
        self.auth = ProvedorAuthMemoria()
        self.stripe = ProvedorStripeMemoria(webhook_secret='whsec_test')
        self.gemini = ClienteGeminiMemoria()
        self.app = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.db_path,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyParaTeste',
                'CONTAS_REPO': self.repo,
                'AUTH_FIREBASE_PROVEDOR': self.auth,
                'STRIPE_PROVEDOR': self.stripe,
                'IA_CLIENTE_GEMINI': self.gemini,
                'EMBEDDINGS_INDICE': self.indice_vetorial,
                'EMBEDDINGS_PROVEDOR': self.emb_prov,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _autenticar(
        self,
        *,
        uid: str,
        email: str,
        plano: str = 'pro_mensal',
        status: str = 'ativo',
    ) -> str:
        self.repo.salvar_usuario(
            Usuario(
                uid=uid,
                email=email,
                nome='Estudante S10',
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
                nome='Estudante S10',
                email_verified=True,
                role='leitor',
            ),
        )
        r = self.client.post(
            '/api/auth/sessao',
            json={'idToken': f'tok-{uid}'},
            headers={'X-Requested-With': 'fetch'},
        )
        self.assertEqual(r.status_code, 200)
        pg = self.client.get('/conta')
        html = pg.get_data(as_text=True)
        m = 'data-csrf="'
        i = html.index(m) + len(m)
        return html[i : html.index('"', i)]

    def test_sm2_deterministico_e_validacao_flashcards(self) -> None:
        hoje = dt.date(2026, 12, 18)
        card = FlashcardEstudo(
            id='fc-1',
            frente='O que exige a SV 11?',
            verso='Justificativa por escrito.',
            dispositivo_slug='art-1-inc-iii',
            dispositivo_rotulo='Art. 1º · Inciso III',
        )
        aplicar_revisao_sm2(card, 'bom', hoje=hoje)
        self.assertEqual(card.repeticoes, 1)
        self.assertEqual(card.intervalo_dias, 1)
        self.assertEqual(card.proxima_revisao_em, '2026-12-19')

        aplicar_revisao_sm2(card, 'bom', hoje=dt.date(2026, 12, 19))
        self.assertEqual(card.repeticoes, 2)
        self.assertEqual(card.intervalo_dias, 6)
        self.assertEqual(card.proxima_revisao_em, '2026-12-25')

        aplicar_revisao_sm2(card, 'errei', hoje=dt.date(2026, 12, 25))
        self.assertEqual(card.repeticoes, 0)
        self.assertEqual(card.intervalo_dias, 1)
        self.assertGreaterEqual(card.facilidade, 1.3)

        # Validador exige {{c1::...}} em omissao_cloze
        ctx_fc = ContextoFlashcardsIA(
            dispositivo_id='item-7',
            dispositivo_slug='art-1-inc-iii',
            dispositivo_rotulo='Art. 1º · Inciso III',
            dispositivo_texto='III - a dignidade da pessoa humana.',
            vinculante=False,
        )
        saida_sem_cloze = SaidaFlashcardsIA(
            cards=[
                FlashcardModelo(
                    tipo='omissao_cloze',
                    frente='Frente sem marcador cloze obrigatório.',
                    verso='Verso qualquer.',
                ),
                FlashcardModelo(
                    tipo='pergunta_resposta',
                    frente='Pergunta dois válida?',
                    verso='Resposta dois válida.',
                ),
                FlashcardModelo(
                    tipo='pergunta_resposta',
                    frente='Pergunta três válida?',
                    verso='Resposta três válida.',
                ),
            ]
        )
        with self.assertRaises(ValueError):
            validar_flashcards_ia(ctx_fc, saida_sem_cloze)

    def test_fluxo_flashcards_cota_estorno_revisao_anki_e_lgpd(self) -> None:
        # Gratuito: gera flashcards, estorna em erro, respeita cota (2/mês) e bloqueia Anki
        csrf_free = self._autenticar(
            uid='u-fc-free', email='fcfree@teste.com', plano='gratuito', status='inativo'
        )
        self.repo.salvar_marcacao(
            'u-fc-free',
            Marcacao(
                id='m-fc',
                dispositivo_slug='inc-iii',
                secao_id='titulo-1',
                rotulo_completo='Inciso III',
                posicao_inicio=0,
                posicao_fim=12,
                texto_selecionado='dignidade da pessoa',
            ),
            limite=20,
        )
        # Falha Vertex AI -> 502 e estorno
        self.gemini.falhar_proxima = True
        r_fail = self.client.post(
            '/api/ia/flashcards',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': 'adpf-347', 'usar_grifos': True},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_fail.status_code, 502)

        # 1ª e 2ª gerações OK (cota gratuito = 2); 3ª bloqueada com 429
        r_ok1 = self.client.post(
            '/api/ia/flashcards',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': 'adpf-347', 'usar_grifos': True},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_ok1.status_code, 201)
        self.assertEqual(len(r_ok1.get_json()['cards']), 3)

        r_ok2 = self.client.post(
            '/api/ia/flashcards',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': None},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_ok2.status_code, 201)

        r_429 = self.client.post(
            '/api/ia/flashcards',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': None},
            headers={'X-CSRF-Token': csrf_free},
        )
        self.assertEqual(r_429.status_code, 429)

        # Anki bloqueado no gratuito
        r_anki_free = self.client.get('/api/conta/flashcards/exportar-anki')
        self.assertEqual(r_anki_free.status_code, 403)

        # Pro: gera, revisa SM-2, exporta Anki UTF-8 com BOM e valida LGPD
        csrf_pro = self._autenticar(uid='u-fc-pro', email='fcpro@teste.com')
        r_pro = self.client.post(
            '/api/ia/flashcards',
            json={'dispositivo_id': 'item-inc-iii', 'julgado_id': 'adpf-347'},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_pro.status_code, 201)
        card_id = r_pro.get_json()['cards'][0]['id']

        pg_fc = self.client.get('/conta/revisao-flashcards')
        self.assertEqual(pg_fc.status_code, 200)
        self.assertIn('Flashcards e Exportação Anki', pg_fc.get_data(as_text=True))

        r_rev = self.client.post(
            f'/api/conta/flashcards/{card_id}/revisar',
            json={'qualidade': 'facil'},
            headers={'X-CSRF-Token': csrf_pro},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertEqual(r_rev.get_json()['flashcard']['intervalo_dias'], 3)

        r_anki = self.client.get('/api/conta/flashcards/exportar-anki')
        self.assertEqual(r_anki.status_code, 200)
        bruto = r_anki.get_data()
        self.assertTrue(bruto.startswith(b'\xef\xbb\xbf'))
        texto_csv = bruto.decode('utf-8-sig')
        self.assertIn('Frente;Verso;Tags', texto_csv)
        self.assertIn('{{c1::', texto_csv)

        r_lgpd = self.client.get('/api/conta/exportar-lgpd')
        self.assertEqual(r_lgpd.status_code, 200)
        self.assertEqual(len(r_lgpd.get_json()['flashcards']), 3)

    def test_fallback_sem_cobranca_e_estorno_do_provedor(self):
        from unittest.mock import patch

        self._autenticar(uid='u-busca', email='busca@teste.com')
        url = '/api/busca?q=dignidade+da+pessoa+humana&modo=hibrido'
        self.app.config.update(EMBEDDINGS_INDICE=None, EMBEDDINGS_PATH='ausente.npz')
        r = self.client.get(url).get_json()
        self.assertEqual(r['modo_efetivo'], 'fts5_fallback')
        self.assertEqual(r['uso_busca_semantica']['consumidos'], 0)
        self.app.config['EMBEDDINGS_INDICE'] = self.indice_vetorial
        with patch.object(
            self.emb_prov, 'gerar_embeddings', side_effect=RuntimeError('indisponível')
        ):
            r = self.client.get(url).get_json()
            self.assertEqual(r['modo_efetivo'], 'fts5_fallback')
            self.assertEqual(r['uso_busca_semantica']['consumidos'], 0)
        self.assertEqual(self.client.get(url).get_json()['uso_busca_semantica']['consumidos'], 1)
        with patch.object(self.indice_vetorial, 'buscar', side_effect=RuntimeError('falhou')):
            self.assertEqual(
                self.client.get(url).get_json()['uso_busca_semantica']['consumidos'], 1
            )

    def test_aba_notas_nao_carrega_flashcards(self):
        from unittest.mock import patch

        self._autenticar(uid='u-abas', email='abas@teste.com')
        with patch.object(
            self.repo, 'listar_flashcards', side_effect=AssertionError('leitura desnecessária')
        ):
            r = self.client.get('/conta/notas')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Flashcards <span class="conta-aba-num">0</span>', r.get_data(as_text=True))

    def test_embeddings_hierarquicos_rrf_e_busca_hibrida(self) -> None:
        textos = montar_textos_hierarquicos(self.db_path)
        inc_item = next(t for t in textos if t['id'] == 'item-7')
        self.assertIn('Art. 1º', inc_item['texto_embedding'])
        self.assertIn('dignidade da pessoa humana', inc_item['texto_embedding'])

        # Fusão RRF preserva melhor pontuação combinada
        fundidos = fundir_rrf(
            [{'slug': 'art-1', 'id': 'item-4'}, {'slug': 'inc-iii', 'id': 'item-inc-iii'}],
            [{'slug': 'inc-iii', 'id': 'item-inc-iii'}, {'slug': 'art-10', 'id': 'item-extra-10'}],
        )
        self.assertEqual(fundidos[0]['slug'], 'inc-iii')

        # Busca FTS5 anônima continua pública, sem Set-Cookie e 0 chamadas de embedding
        r_pub = self.client.get('/api/busca?q=algemas')
        self.assertEqual(r_pub.status_code, 200)
        self.assertNotIn('Set-Cookie', r_pub.headers)
        self.assertEqual(self.emb_prov.total_chamadas, 0)

        # Busca híbrida anônima exige login (401)
        r_401 = self.client.get('/api/busca?q=dignidade+da+pessoa+humana&modo=hibrido')
        self.assertEqual(r_401.status_code, 401)

        # Busca híbrida autenticada executa RRF e usa cache LRU na 2ª query igual
        self._autenticar(uid='u-busca', email='busca@teste.com')
        r_hib1 = self.client.get('/api/busca?q=dignidade+da+pessoa+humana&modo=hibrido')
        self.assertEqual(r_hib1.status_code, 200)
        d_hib1 = r_hib1.get_json()
        self.assertEqual(d_hib1['modo_efetivo'], 'hibrido')
        self.assertGreaterEqual(len(d_hib1['dispositivos']), 1)
        self.assertEqual(self.emb_prov.total_chamadas, 1)

        r_hib2 = self.client.get('/api/busca?q=dignidade+da+pessoa+humana&modo=hibrido')
        self.assertEqual(r_hib2.status_code, 200)
        self.assertEqual(self.emb_prov.total_chamadas, 1)


if __name__ == '__main__':
    unittest.main()
