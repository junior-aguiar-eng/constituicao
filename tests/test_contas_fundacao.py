"""Testes unitários da fundação SaaS Pro (modelos, direitos, cotas IA, repositório e CLI S0)."""

from __future__ import annotations

import datetime as dt
import unittest

from constituicao.contas.modelos import (
    Alerta,
    ExplicacaoIACache,
    Favorito,
    Nota,
    OrgB2B,
    RegistroAuditoriaAdmin,
    ReporteQuestaoIA,
    Usuario,
    calcular_direitos_plano,
    calcular_resumo_uso_ia,
    competencia_utc,
    proximo_reset_utc,
)
from constituicao.contas.repositorio import (
    CircuitBreakerIAError,
    CotaIAEsgotadaError,
    LimitePlanoExcedidoError,
    RepositorioMemoria,
)


class ModelosEDireitosPlanoTest(unittest.TestCase):
    def test_direitos_plano_gratuito_pro_carencia_e_b2b(self):
        agora = dt.datetime(2026, 12, 14, 15, 0, tzinfo=dt.UTC)

        u_free = Usuario(uid='u1', email='leitor@exemplo.com', nome='Leitor')
        d_free = calcular_direitos_plano(u_free, agora=agora)
        self.assertFalse(d_free.eh_pro)
        self.assertEqual(d_free.limite_favoritos, 10)
        self.assertFalse(d_free.pode_notas)
        self.assertEqual(d_free.limite_alertas, 0)
        self.assertFalse(d_free.pode_exportar_dossie)
        self.assertEqual(d_free.cota_ia_mensal, 5)

        u_pro = Usuario(
            uid='u2',
            email='pro@exemplo.com',
            nome='Assinante Pro',
            plano='pro_anual',
            status_assinatura='ativo',
            pro_ate='2027-12-14T15:00:00Z',
        )
        d_pro = calcular_direitos_plano(u_pro, agora=agora)
        self.assertTrue(d_pro.eh_pro)
        self.assertIsNone(d_pro.limite_favoritos)
        self.assertTrue(d_pro.pode_notas)
        self.assertEqual(d_pro.limite_alertas, 50)
        self.assertTrue(d_pro.pode_exportar_dossie)
        self.assertEqual(d_pro.cota_ia_mensal, 150)

        # Assinatura em atraso dentro da carência de 3 dias mantém Pro ativo
        u_carencia = Usuario(
            uid='u3',
            email='atraso@exemplo.com',
            nome='Em Carência',
            plano='pro_mensal',
            status_assinatura='em_atraso',
            pro_ate='2026-12-13T15:00:00Z',
            carencia_ate='2026-12-16T15:00:00Z',
        )
        d_car = calcular_direitos_plano(u_carencia, agora=agora)
        self.assertTrue(d_car.eh_pro)
        self.assertTrue(d_car.em_carencia)

        # Assinatura expirada sem carência volta ao gratuito
        u_exp = Usuario(
            uid='u4',
            email='expirado@exemplo.com',
            nome='Expirado',
            plano='pro_pix_anual',
            status_assinatura='ativo',
            pro_ate='2026-12-01T00:00:00Z',
        )
        self.assertFalse(calcular_direitos_plano(u_exp, agora=agora).eh_pro)

        # B2B ativo recebe cota de 300 consultas IA/mês
        u_b2b = Usuario(
            uid='u5',
            email='adv@escritorio.com.br',
            nome='Advogado B2B',
            plano='b2b',
            status_assinatura='ativo',
            pro_ate='2027-06-01T00:00:00Z',
            org_id='org-1',
        )
        d_b2b = calcular_direitos_plano(u_b2b, agora=agora)
        self.assertTrue(d_b2b.eh_pro)
        self.assertEqual(d_b2b.cota_ia_mensal, 300)

        u_owner = Usuario(uid='u-owner', email='owner@example.com', papel='owner', plano='gratuito')
        d_owner = calcular_direitos_plano(u_owner, agora=agora)
        self.assertTrue(d_owner.eh_pro)
        self.assertIsNone(d_owner.limite_favoritos)
        self.assertTrue(d_owner.pode_notas)
        self.assertEqual(d_owner.cota_ia_mensal, 150)

    def test_competencia_proximo_reset_e_resumo_uso_ia(self):
        self.assertEqual(
            competencia_utc(dt.datetime(2026, 12, 14, 10, 0, tzinfo=dt.UTC)),
            '2026-12',
        )
        iso_reset, br_reset = proximo_reset_utc('2026-12')
        self.assertEqual(iso_reset, '2027-01-01T00:00:00Z')
        self.assertEqual(br_reset, '01/01/2027')

        iso_fev, br_fev = proximo_reset_utc('2026-01')
        self.assertEqual(iso_fev, '2026-02-01T00:00:00Z')
        self.assertEqual(br_fev, '01/02/2026')

        resumo = calcular_resumo_uso_ia(
            competencia='2026-12',
            consumidos=3,
            limite=5,
            desbloqueados_mes=['item-7__sv-11', 'item-104__re-1387795', 'item-4__adi-2649'],
        )
        self.assertEqual(resumo.restantes, 2)
        self.assertEqual(resumo.percentual_uso, 60)
        self.assertEqual(resumo.reseta_em_br, '01/01/2027')


class RepositorioMemoriaTest(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioMemoria()
        self.u = Usuario(
            uid='uid-1',
            email='Maria@Exemplo.com',
            nome='Maria',
            stripe_customer_id='cus_123',
        )
        self.repo.salvar_usuario(self.u)

    def test_crud_usuario_favoritos_limite_notas_alertas_e_exclusao_lgpd(self):
        self.assertEqual(self.repo.obter_usuario('uid-1').email, 'maria@exemplo.com')
        self.assertEqual(self.repo.obter_usuario_por_email('MARIA@exemplo.com').uid, 'uid-1')
        self.assertEqual(self.repo.obter_usuario_por_stripe_customer('cus_123').uid, 'uid-1')

        # Limite de 10 favoritos no gratuito
        for i in range(10):
            self.repo.salvar_favorito(
                'uid-1',
                Favorito(
                    dispositivo_slug=f'art-{i + 1}',
                    dispositivo_id=f'item-{i + 1}',
                    rotulo_completo=f'Art. {i + 1}º',
                    secao_id='titulo-1',
                ),
                limite=10,
            )
        # Atualizar favorito existente no limite é permitido
        self.repo.salvar_favorito(
            'uid-1',
            Favorito(
                dispositivo_slug='art-1',
                dispositivo_id='item-1',
                rotulo_completo='Art. 1º',
                secao_id='titulo-1',
                etiquetas=['principios'],
            ),
            limite=10,
        )
        # 11º favorito distinto excede limite gratuito
        with self.assertRaises(LimitePlanoExcedidoError):
            self.repo.salvar_favorito(
                'uid-1',
                Favorito(
                    dispositivo_slug='art-11',
                    dispositivo_id='item-11',
                    rotulo_completo='Art. 11',
                    secao_id='titulo-2',
                ),
                limite=10,
            )

        # Nota e alerta
        self.repo.salvar_nota(
            'uid-1',
            Nota(dispositivo_slug='art-1', rotulo_completo='Art. 1º', conteudo_md='Resumo próprio'),
        )
        self.assertEqual(len(self.repo.listar_notas('uid-1')), 1)

        self.repo.salvar_alerta(
            'uid-1',
            Alerta(alerta_id='al-1', tipo='dispositivo', alvo='art-5-inc-lv', rotulo='Art. 5º, LV'),
            limite=50,
        )
        self.assertEqual(len(self.repo.listar_alertas('uid-1')), 1)

        # Exclusão LGPD apaga conta e todas as subcoleções
        self.repo.excluir_usuario_completo('uid-1')
        self.assertIsNone(self.repo.obter_usuario('uid-1'))
        self.assertEqual(self.repo.listar_favoritos('uid-1'), [])
        self.assertEqual(self.repo.listar_notas('uid-1'), [])
        self.assertEqual(self.repo.listar_alertas('uid-1'), [])

    def test_cota_ia_reabertura_sem_debito_estorno_cache_e_circuit_breaker(self):
        # 1º desbloqueio consome 1 de 2
        res1, ja1 = self.repo.reservar_cota_ia('uid-1', '2026-12', 'item-7__sv-11', limite=2)
        self.assertFalse(ja1)
        self.assertEqual(res1.consumidos, 1)
        self.assertEqual(res1.restantes, 1)

        # Reabrir o mesmo julgado no mesmo mês NÃO consome novo crédito
        res1_rep, ja1_rep = self.repo.reservar_cota_ia(
            'uid-1', '2026-12', 'item-7__sv-11', limite=2
        )
        self.assertTrue(ja1_rep)
        self.assertEqual(res1_rep.consumidos, 1)

        # 2º julgado distinto consome o último crédito
        res2, ja2 = self.repo.reservar_cota_ia('uid-1', '2026-12', 'item-104__re-1', limite=2)
        self.assertFalse(ja2)
        self.assertEqual(res2.consumidos, 2)
        self.assertEqual(res2.restantes, 0)

        # 3º julgado distinto é bloqueado com CotaIAEsgotadaError
        with self.assertRaises(CotaIAEsgotadaError):
            self.repo.reservar_cota_ia('uid-1', '2026-12', 'item-4__adi-9', limite=2)

        # Mas julgado já desbloqueado no mês continua acessível mesmo com cota zerada!
        res_reopen, ja_reopen = self.repo.reservar_cota_ia(
            'uid-1', '2026-12', 'item-7__sv-11', limite=2
        )
        self.assertTrue(ja_reopen)
        self.assertEqual(res_reopen.restantes, 0)

        # Estorno devolve crédito em caso de falha na Vertex AI
        res_est = self.repo.estornar_cota_ia('uid-1', '2026-12', 'item-104__re-1', limite=2)
        self.assertEqual(res_est.consumidos, 1)
        self.assertEqual(res_est.restantes, 1)

        # Cache compartilhado + invalidação
        item_cache = ExplicacaoIACache(
            chave_cache='item-7__sv-11__v1',
            dispositivo_id='item-7',
            julgado_id='sv-11',
            versao_template='v1',
            modelo='gemini-4-hydrogen',
            hash_fonte='abc123',
            conteudo={'resumo_executivo': 'Texto didático.'},
            tokens_entrada=700,
            tokens_saida=500,
        )
        self.repo.salvar_explicacao_ia_cache(item_cache)
        self.assertEqual(
            self.repo.obter_explicacao_ia_cache('item-7__sv-11__v1').modelo, 'gemini-4-hydrogen'
        )
        self.repo.invalidar_explicacao_ia_cache('item-7__sv-11__v1')
        self.assertIsNone(self.repo.obter_explicacao_ia_cache('item-7__sv-11__v1'))

        # Circuit breaker global de orçamento mensal
        self.repo.registrar_geracao_ia_global(
            '2026-12', limite_global=1, tokens_entrada=700, tokens_saida=500
        )
        self.repo.registrar_cache_hit_ia_global('2026-12')
        metricas = self.repo.obter_metricas_ia_mensal('2026-12')
        self.assertEqual(metricas['geracoes_novas'], 1)
        self.assertEqual(metricas['cache_hits'], 1)
        with self.assertRaises(CircuitBreakerIAError):
            self.repo.registrar_geracao_ia_global(
                '2026-12', limite_global=1, tokens_entrada=700, tokens_saida=500
            )

    def test_idempotencia_stripe_b2b_e_auditoria_admin(self):
        self.assertTrue(self.repo.reservar_evento_stripe('evt_1', 'checkout.session.completed'))
        self.repo.concluir_evento_stripe('evt_1', status='ok', uid_afetado='uid-1')
        # Reentrega do mesmo evento já processado é ignorada (False)
        self.assertFalse(self.repo.reservar_evento_stripe('evt_1', 'checkout.session.completed'))

        org = OrgB2B(
            org_id='org-1',
            nome='Escritório Modelo',
            dominio_email='modelo.adv.br',
            limite_assentos=10,
        )
        self.repo.salvar_org_b2b(org)
        self.assertEqual(self.repo.obter_org_b2b('org-1').limite_assentos, 10)

        self.repo.registrar_auditoria_admin(
            RegistroAuditoriaAdmin(
                log_id='log-1',
                ator_uid='owner-1',
                ator_email='owner@constituicaoeosupremo.com.br',
                acao='conceder_cortesia',
                alvo_uid='uid-1',
                motivo='Parceria acadêmica',
                antes={'plano': 'gratuito'},
                depois={'plano': 'pro_anual', 'status_assinatura': 'cortesia'},
            )
        )
        logs = self.repo.listar_auditoria_admin(limite=10)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].acao, 'conceder_cortesia')

    def test_cli_promover_owner_injetavel(self):
        from constituicao.contas.__main__ import promover_owner

        claims_definidos: dict[str, dict] = {}

        class _FakeUserRecord:
            uid = 'uid-1'
            email = 'maria@exemplo.com'
            display_name = 'Maria'

        class _FakeAuth:
            def get_user_by_email(self, email: str):
                assert email == 'maria@exemplo.com'
                return _FakeUserRecord()

            def set_custom_user_claims(self, uid: str, claims: dict):
                claims_definidos[uid] = claims

        uid_promovido = promover_owner(
            'Maria@Exemplo.com',
            auth_mod=_FakeAuth(),
            repo=self.repo,
        )
        self.assertEqual(uid_promovido, 'uid-1')
        self.assertEqual(claims_definidos['uid-1'], {'role': 'owner'})
        self.assertEqual(self.repo.obter_usuario('uid-1').papel, 'owner')
        self.assertEqual(self.repo.listar_auditoria_admin()[0].acao, 'promover_owner')


class ExclusaoLgpdReportesQuestoesTest(unittest.TestCase):
    """A exclusão da conta desvincula o autor dos reportes de questões de IA."""

    def _reporte(self, rid: str, uid: str) -> ReporteQuestaoIA:
        return ReporteQuestaoIA(
            id=rid,
            chave_cache='cache-1',
            dispositivo_slug='art-5',
            banca='fgv',
            questao_indice=0,
            motivo='Gabarito diverge da tese.',
            uid_autor=uid,
        )

    def test_memoria_anonimiza_apenas_reportes_do_usuario_excluido(self):
        repo = RepositorioMemoria()
        repo.registrar_reporte_questao(self._reporte('r1', 'uid-1'))
        repo.registrar_reporte_questao(self._reporte('r2', 'uid-2'))

        repo.excluir_usuario_completo('uid-1')

        autores = {r.id: r.uid_autor for r in repo.listar_reportes_questoes()}
        self.assertEqual(autores, {'r1': '', 'r2': 'uid-2'})

    def test_firestore_anonimiza_reportes_do_usuario_excluido(self):
        from unittest import mock

        from constituicao.contas.repositorio_firestore import RepositorioFirestore

        db = mock.MagicMock()
        ref_usuario = mock.MagicMock()
        ref_usuario.collection.return_value.stream.return_value = []
        doc_reporte = mock.MagicMock()
        col_reportes = mock.MagicMock()
        col_reportes.where.return_value.stream.return_value = [doc_reporte]

        def colecao(nome):
            if nome == 'questoes_ia_reportes':
                return col_reportes
            col = mock.MagicMock()
            col.document.return_value = ref_usuario
            return col

        db.collection.side_effect = colecao

        RepositorioFirestore(db).excluir_usuario_completo('uid-1')

        filtro = col_reportes.where.call_args.kwargs['filter']
        self.assertEqual(
            (filtro.field_path, filtro.op_string, filtro.value), ('uid_autor', '==', 'uid-1')
        )
        doc_reporte.reference.update.assert_called_once_with({'uid_autor': ''})
        ref_usuario.delete.assert_called_once()


if __name__ == '__main__':
    unittest.main()
