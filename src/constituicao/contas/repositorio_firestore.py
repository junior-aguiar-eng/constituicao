"""Implementação Cloud Firestore do `RepositorioContas` via `firebase-admin` (Etapa S0)."""

from __future__ import annotations

from typing import Any

from google.cloud import firestore

from .modelos import (
    Alerta,
    CacheGenericoIA,
    Caderno,
    DiscursivaEstudo,
    ErroTreino,
    Estudado,
    EventoStripe,
    ExplicacaoIACache,
    Favorito,
    FlashcardEstudo,
    ItemCaderno,
    Marcacao,
    Nota,
    OrgB2B,
    RegistroAuditoriaAdmin,
    RegistroEstudoDiario,
    ReporteQuestaoIA,
    ResumoUsoIA,
    RevisaoLacunas,
    SessaoEstudo,
    SessaoTutorIA,
    TentativaQuestao,
    TrilhaEdital,
    Usuario,
    acumular_tentativa_questao,
    agora_utc_iso,
    aplicar_alteracoes_erro,
    calcular_resumo_uso_ia,
    somar_estudo_diario,
)
from .repositorio import (
    TTL_LOCK_EVENTO_STRIPE_SEGUNDOS,
    CircuitBreakerIAError,
    ConflitoCorrecaoError,
    CotaIAEsgotadaError,
    LimitePlanoExcedidoError,
    RecursoNaoEncontradoError,
    calcular_novo_pro_ate,
    evento_stripe_bloqueado,
    incrementos_geracao_ia,
    mensagem_limite_trilhas,
    nova_reserva_correcao,
)


def _compartilhadas(dados: dict[str, Any]) -> int:
    # Documentos antigos contêm apenas o total. Preservar também o zero explícito.
    if 'geracoes_compartilhadas' in dados:
        return int(dados['geracoes_compartilhadas'])
    return max(0, int(dados.get('geracoes_novas') or 0) - int(dados.get('geracoes_dedicadas') or 0))


class RepositorioFirestore:
    """Persistência transacional no Cloud Firestore separada do SQLite constitucional."""

    def __init__(self, client: firestore.Client) -> None:
        self._db = client

    def _ref_usuario(self, uid: str) -> firestore.DocumentReference:
        return self._db.collection('usuarios').document(uid)

    def contar_itens(self, uid: str, colecao: str) -> int:
        resultado = self._ref_usuario(uid).collection(colecao).count().get()
        return int(resultado[0][0].value)

    def obter_usuario(self, uid: str) -> Usuario | None:
        snap = self._ref_usuario(uid).get()
        if not snap.exists:
            return None
        dados = snap.to_dict() or {}
        dados.setdefault('uid', uid)
        return Usuario.from_dict(dados)

    def obter_usuario_por_email(self, email: str) -> Usuario | None:
        alvo = email.strip().lower()
        docs = (
            self._db.collection('usuarios')
            .where(filter=firestore.FieldFilter('email', '==', alvo))
            .limit(1)
            .stream()
        )
        for snap in docs:
            dados = snap.to_dict() or {}
            dados.setdefault('uid', snap.id)
            return Usuario.from_dict(dados)
        return None

    def obter_usuario_por_stripe_customer(self, customer_id: str) -> Usuario | None:
        docs = (
            self._db.collection('usuarios')
            .where(filter=firestore.FieldFilter('stripe_customer_id', '==', customer_id))
            .limit(1)
            .stream()
        )
        for snap in docs:
            dados = snap.to_dict() or {}
            dados.setdefault('uid', snap.id)
            return Usuario.from_dict(dados)
        return None

    def salvar_usuario(self, usuario: Usuario) -> Usuario:
        usuario.atualizado_em = agora_utc_iso()
        self._ref_usuario(usuario.uid).set(usuario.to_dict(), merge=True)
        return usuario

    def listar_usuarios(
        self,
        *,
        plano: str | None = None,
        status: str | None = None,
        limite: int = 100,
    ) -> list[Usuario]:
        query: Any = self._db.collection('usuarios')
        if plano:
            query = query.where(filter=firestore.FieldFilter('plano', '==', plano))
        if status:
            query = query.where(filter=firestore.FieldFilter('status_assinatura', '==', status))
        query = query.order_by('criado_em', direction=firestore.Query.DESCENDING).limit(limite)
        saida: list[Usuario] = []
        for snap in query.stream():
            dados = snap.to_dict() or {}
            dados.setdefault('uid', snap.id)
            saida.append(Usuario.from_dict(dados))
        return saida

    def excluir_usuario_completo(self, uid: str) -> None:
        ref = self._ref_usuario(uid)
        for sub in (
            'favoritos',
            'notas',
            'alertas',
            'uso_ia',
            'marcacoes',
            'estudados',
            'cadernos',
            'trilhas_edital',
            'lacunas',
            'estudo_diario',
            'sessoes_estudo',
            'erros_treino',
            'tentativas_questoes',
            'flashcards',
            'sessoes_tutor',
            'discursivas',
        ):
            for doc in ref.collection(sub).stream():
                doc.reference.delete()
        reportes = (
            self._db.collection('questoes_ia_reportes')
            .where(filter=firestore.FieldFilter('uid_autor', '==', uid))
            .stream()
        )
        for doc in reportes:
            doc.reference.update({'uid_autor': ''})
        ref.delete()

    def listar_favoritos(self, uid: str) -> list[Favorito]:
        docs = (
            self._ref_usuario(uid)
            .collection('favoritos')
            .order_by('criado_em', direction=firestore.Query.DESCENDING)
            .stream()
        )
        return [Favorito.from_dict(d.to_dict() or {}) for d in docs]

    def salvar_favorito(self, uid: str, favorito: Favorito, *, limite: int | None) -> Favorito:
        col = self._ref_usuario(uid).collection('favoritos')
        doc_ref = col.document(favorito.dispositivo_slug)
        if limite is not None and not doc_ref.get().exists:
            total = sum(1 for _ in col.limit(limite).stream())
            if total >= limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} favoritos do plano atual atingido.'
                )
        doc_ref.set(favorito.to_dict())
        return favorito

    def remover_favorito(self, uid: str, dispositivo_slug: str) -> None:
        self._ref_usuario(uid).collection('favoritos').document(dispositivo_slug).delete()

    def listar_notas(self, uid: str) -> list[Nota]:
        docs = (
            self._ref_usuario(uid)
            .collection('notas')
            .order_by('atualizado_em', direction=firestore.Query.DESCENDING)
            .stream()
        )
        return [Nota.from_dict(d.to_dict() or {}) for d in docs]

    def salvar_nota(self, uid: str, nota: Nota) -> Nota:
        nota.atualizado_em = agora_utc_iso()
        self._ref_usuario(uid).collection('notas').document(nota.dispositivo_slug).set(
            nota.to_dict()
        )
        return nota

    def remover_nota(self, uid: str, dispositivo_slug: str) -> None:
        self._ref_usuario(uid).collection('notas').document(dispositivo_slug).delete()

    def listar_alertas(self, uid: str) -> list[Alerta]:
        docs = (
            self._ref_usuario(uid)
            .collection('alertas')
            .order_by('criado_em', direction=firestore.Query.DESCENDING)
            .stream()
        )
        return [Alerta.from_dict(d.to_dict() or {}) for d in docs]

    def salvar_alerta(self, uid: str, alerta: Alerta, *, limite: int) -> Alerta:
        col = self._ref_usuario(uid).collection('alertas')
        doc_ref = col.document(alerta.alerta_id)
        if not doc_ref.get().exists:
            total = sum(1 for _ in col.limit(limite).stream())
            if total >= limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} alertas do plano atual atingido.'
                )
        doc_ref.set(alerta.to_dict())
        return alerta

    def remover_alerta(self, uid: str, alerta_id: str) -> None:
        self._ref_usuario(uid).collection('alertas').document(alerta_id).delete()

    def listar_marcacoes(self, uid: str, *, secao_id: str | None = None) -> list[Marcacao]:
        col: Any = self._ref_usuario(uid).collection('marcacoes')
        if secao_id:
            col = col.where(filter=firestore.FieldFilter('secao_id', '==', secao_id))
        itens = [Marcacao.from_dict(d.to_dict() or {}) for d in col.stream()]
        itens.sort(key=lambda m: (m.dispositivo_slug, m.posicao_inicio))
        return itens

    def salvar_marcacao(
        self,
        uid: str,
        marcacao: Marcacao,
        *,
        limite: int | None,
        substituir_ids: list[str] | None = None,
    ) -> Marcacao:
        col = self._ref_usuario(uid).collection('marcacoes')
        remover_ids = [mid for mid in (substituir_ids or []) if mid and mid != marcacao.id]
        if limite is not None:
            existentes = [d.id for d in col.stream()]
            restantes = [eid for eid in existentes if eid not in remover_ids]
            if marcacao.id not in restantes and len(restantes) >= limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} grifos do plano atual atingido.'
                )
        for mid in remover_ids:
            col.document(mid).delete()
        marcacao.atualizado_em = agora_utc_iso()
        col.document(marcacao.id).set(marcacao.to_dict())
        return marcacao

    def atualizar_cor_marcacao(self, uid: str, marcacao_id: str, cor: str) -> Marcacao:
        doc_ref = self._ref_usuario(uid).collection('marcacoes').document(marcacao_id)
        snap = doc_ref.get()
        if not snap.exists:
            raise RecursoNaoEncontradoError('Marcação não encontrada.')
        atual = Marcacao.from_dict(snap.to_dict() or {})
        validada = Marcacao(
            id=atual.id,
            dispositivo_slug=atual.dispositivo_slug,
            secao_id=atual.secao_id,
            rotulo_completo=atual.rotulo_completo,
            posicao_inicio=atual.posicao_inicio,
            posicao_fim=atual.posicao_fim,
            texto_selecionado=atual.texto_selecionado,
            cor=cor,
            criado_em=atual.criado_em,
            atualizado_em=agora_utc_iso(),
        )
        doc_ref.set(validada.to_dict())
        return validada

    def remover_marcacao(self, uid: str, marcacao_id: str) -> None:
        self._ref_usuario(uid).collection('marcacoes').document(marcacao_id).delete()

    def listar_estudados(self, uid: str, *, secao_id: str | None = None) -> list[Estudado]:
        col: Any = self._ref_usuario(uid).collection('estudados')
        if secao_id:
            col = col.where(filter=firestore.FieldFilter('secao_id', '==', secao_id))
        itens = [Estudado.from_dict(d.to_dict() or {}) for d in col.stream()]
        itens.sort(key=lambda e: e.estudado_em, reverse=True)
        return itens

    def alternar_estudado(self, uid: str, estudado: Estudado) -> bool:
        doc_ref = self._ref_usuario(uid).collection('estudados').document(estudado.dispositivo_slug)
        if doc_ref.get().exists:
            doc_ref.delete()
            return False
        estudado.estudado_em = agora_utc_iso()
        doc_ref.set(estudado.to_dict())
        return True

    def listar_trilhas_edital(self, uid: str) -> list[TrilhaEdital]:
        docs = self._ref_usuario(uid).collection('trilhas_edital').stream()
        itens = [TrilhaEdital.from_dict(d.to_dict() or {}) for d in docs]
        itens.sort(key=lambda t: t.criado_em, reverse=True)
        return itens

    def obter_trilha_edital(self, uid: str, trilha_id: str) -> TrilhaEdital | None:
        snap = self._ref_usuario(uid).collection('trilhas_edital').document(trilha_id).get()
        return TrilhaEdital.from_dict(snap.to_dict() or {}) if snap.exists else None

    def salvar_trilha_edital(self, uid: str, trilha: TrilhaEdital, *, limite: int) -> TrilhaEdital:
        col = self._ref_usuario(uid).collection('trilhas_edital')
        doc_ref = col.document(trilha.id)
        if not doc_ref.get().exists and sum(1 for _ in col.limit(limite).stream()) >= limite:
            raise LimitePlanoExcedidoError(mensagem_limite_trilhas(limite))
        trilha.atualizado_em = agora_utc_iso()
        doc_ref.set(trilha.to_dict())
        return trilha

    def remover_trilha_edital(self, uid: str, trilha_id: str) -> None:
        self._ref_usuario(uid).collection('trilhas_edital').document(trilha_id).delete()

    def listar_cadernos(self, uid: str) -> list[Caderno]:
        docs = (
            self._ref_usuario(uid)
            .collection('cadernos')
            .order_by('atualizado_em', direction=firestore.Query.DESCENDING)
            .stream()
        )
        return [Caderno.from_dict(d.to_dict() or {}) for d in docs]

    def obter_caderno(self, uid: str, caderno_id: str) -> Caderno | None:
        snap = self._ref_usuario(uid).collection('cadernos').document(caderno_id).get()
        if not snap.exists:
            return None
        return Caderno.from_dict(snap.to_dict() or {})

    def criar_caderno(self, uid: str, caderno: Caderno, *, limite_cadernos: int) -> Caderno:
        col = self._ref_usuario(uid).collection('cadernos')
        doc_ref = col.document(caderno.id)
        if not doc_ref.get().exists:
            total = sum(1 for _ in col.limit(limite_cadernos).stream())
            if total >= limite_cadernos:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite_cadernos} cadernos do plano atual atingido.'
                )
        caderno.atualizado_em = agora_utc_iso()
        doc_ref.set(caderno.to_dict())
        return caderno

    def renomear_caderno(self, uid: str, caderno_id: str, titulo: str) -> Caderno:
        doc_ref = self._ref_usuario(uid).collection('cadernos').document(caderno_id)
        snap = doc_ref.get()
        if not snap.exists:
            raise RecursoNaoEncontradoError('Caderno não encontrado.')
        atual = Caderno.from_dict(snap.to_dict() or {})
        novo = Caderno(
            id=atual.id,
            titulo=titulo,
            itens=atual.itens,
            criado_em=atual.criado_em,
            atualizado_em=agora_utc_iso(),
        )
        doc_ref.set(novo.to_dict())
        return novo

    def remover_caderno(self, uid: str, caderno_id: str) -> None:
        self._ref_usuario(uid).collection('cadernos').document(caderno_id).delete()

    def adicionar_item_caderno(
        self, uid: str, caderno_id: str, item: ItemCaderno, *, limite_itens: int
    ) -> Caderno:
        doc_ref = self._ref_usuario(uid).collection('cadernos').document(caderno_id)
        snap = doc_ref.get()
        if not snap.exists:
            raise RecursoNaoEncontradoError('Caderno não encontrado.')
        atual = Caderno.from_dict(snap.to_dict() or {})
        if any(i.dispositivo_slug == item.dispositivo_slug for i in atual.itens):
            return atual
        if len(atual.itens) >= limite_itens:
            raise LimitePlanoExcedidoError(
                f'Limite de {limite_itens} dispositivos por caderno atingido.'
            )
        atual.itens.append(item)
        atual.atualizado_em = agora_utc_iso()
        doc_ref.set(atual.to_dict())
        return atual

    def remover_item_caderno(self, uid: str, caderno_id: str, dispositivo_slug: str) -> Caderno:
        doc_ref = self._ref_usuario(uid).collection('cadernos').document(caderno_id)
        snap = doc_ref.get()
        if not snap.exists:
            raise RecursoNaoEncontradoError('Caderno não encontrado.')
        atual = Caderno.from_dict(snap.to_dict() or {})
        atual.itens = [i for i in atual.itens if i.dispositivo_slug != dispositivo_slug]
        atual.atualizado_em = agora_utc_iso()
        doc_ref.set(atual.to_dict())
        return atual

    def _historico(self, uid: str, colecao: str, campo: str, limite: int | None):
        consulta = (
            self._ref_usuario(uid)
            .collection(colecao)
            .order_by(campo, direction=firestore.Query.DESCENDING)
        )
        if limite is not None:
            yield from consulta.limit(max(1, limite)).stream()
            return
        # O cursor por snapshot inclui a chave do documento mesmo em datas iguais.
        tamanho = 200
        while True:
            pagina = list(consulta.limit(tamanho).stream())
            yield from pagina
            if len(pagina) < tamanho:
                return
            consulta = consulta.start_after(pagina[-1])

    def listar_estudo_diario(
        self, uid: str, *, limite_dias: int | None = 35
    ) -> list[RegistroEstudoDiario]:
        docs = self._historico(uid, 'estudo_diario', 'data', limite_dias)
        return [RegistroEstudoDiario.from_dict(d.to_dict() or {}) for d in docs]

    def registrar_sessao_estudo(
        self,
        uid: str,
        *,
        data_iso: str,
        segundos: int = 0,
        dispositivos: int = 0,
        pomodoros: int = 0,
        sessoes: int = 1,
    ) -> RegistroEstudoDiario:
        # Valida formato da data antes da transação
        RegistroEstudoDiario(data=data_iso)
        doc_ref = self._ref_usuario(uid).collection('estudo_diario').document(data_iso)
        transacao = self._db.transaction()

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> RegistroEstudoDiario:
            snap = doc_ref.get(transaction=tx)
            atual = RegistroEstudoDiario.from_dict(snap.to_dict() or {}) if snap.exists else None
            novo = somar_estudo_diario(
                atual,
                data_iso,
                segundos=max(0, int(segundos)),
                dispositivos=max(0, int(dispositivos)),
                pomodoros=max(0, int(pomodoros)),
                sessoes=max(0, int(sessoes)),
            )
            tx.set(doc_ref, novo.to_dict())
            return novo

        return _executar(transacao)

    def salvar_sessao_detalhada(self, uid: str, sessao: SessaoEstudo) -> RegistroEstudoDiario:
        """Grava a sessão e soma no dia. Repetir o mesmo id não soma de novo."""
        usuario = self._ref_usuario(uid)
        ref = usuario.collection('sessoes_estudo').document(sessao.id)

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> RegistroEstudoDiario:
            existente = ref.get(transaction=tx)
            data_iso = (
                str((existente.to_dict() or {}).get('data') or sessao.data)
                if existente.exists
                else sessao.data
            )
            ref_dia = usuario.collection('estudo_diario').document(data_iso)
            snap = ref_dia.get(transaction=tx)
            atual = RegistroEstudoDiario.from_dict(snap.to_dict() or {}) if snap.exists else None
            if existente.exists:
                return atual or RegistroEstudoDiario(data=data_iso)
            novo = somar_estudo_diario(
                atual,
                data_iso,
                segundos=sessao.segundos,
                pomodoros=sessao.pomodoros,
                sessoes=1,
            )
            tx.set(ref, sessao.to_dict())
            tx.set(ref_dia, novo.to_dict())
            return novo

        return _executar(self._db.transaction())

    def listar_sessoes_estudo(
        self, uid: str, *, desde: str = '', limite: int | None = 500
    ) -> list[SessaoEstudo]:
        if desde:
            consulta = (
                self._ref_usuario(uid)
                .collection('sessoes_estudo')
                .where(filter=firestore.FieldFilter('data', '>=', desde))
            )
            docs = (consulta if limite is None else consulta.limit(limite)).stream()
        else:
            docs = self._historico(uid, 'sessoes_estudo', 'data', limite)
        itens = [SessaoEstudo.from_dict(d.to_dict() or {}) for d in docs]
        return sorted(itens, key=lambda s: (s.data, s.criado_em), reverse=True)

    def remover_sessao_estudo(self, uid: str, sessao_id: str) -> bool:
        usuario = self._ref_usuario(uid)
        ref = usuario.collection('sessoes_estudo').document(sessao_id)

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> bool:
            snap = ref.get(transaction=tx)
            if not snap.exists:
                return False
            sessao = SessaoEstudo.from_dict(snap.to_dict() or {})
            ref_dia = usuario.collection('estudo_diario').document(sessao.data)
            dia = ref_dia.get(transaction=tx)
            if dia.exists:
                novo = somar_estudo_diario(
                    RegistroEstudoDiario.from_dict(dia.to_dict() or {}),
                    sessao.data,
                    segundos=-sessao.segundos,
                    pomodoros=-sessao.pomodoros,
                    sessoes=-1,
                )
                tx.set(ref_dia, novo.to_dict())
            tx.delete(ref)
            return True

        return _executar(self._db.transaction())

    def obter_uso_ia(self, uid: str, competencia: str, *, limite: int) -> ResumoUsoIA:
        snap = self._ref_usuario(uid).collection('uso_ia').document(competencia).get()
        dados = snap.to_dict() if snap.exists else {}
        dados = dados or {}
        return calcular_resumo_uso_ia(
            competencia=competencia,
            consumidos=int(dados.get('consumidos') or 0),
            limite=limite,
            desbloqueados_mes=list(dados.get('desbloqueados') or []),
        )

    def reservar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]:
        doc_ref = self._ref_usuario(uid).collection('uso_ia').document(competencia)
        transacao = self._db.transaction()

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> tuple[ResumoUsoIA, bool]:
            snap = doc_ref.get(transaction=tx)
            dados = (snap.to_dict() or {}) if snap.exists else {}
            consumidos = int(dados.get('consumidos') or 0)
            desbloqueados = list(dados.get('desbloqueados') or [])

            if chave_julgado in desbloqueados:
                return (
                    calcular_resumo_uso_ia(
                        competencia=competencia,
                        consumidos=consumidos,
                        limite=limite,
                        desbloqueados_mes=desbloqueados,
                    ),
                    True,
                )

            if consumidos >= limite:
                raise CotaIAEsgotadaError(
                    f'Cota mensal de {limite} consultas com IA esgotada para {competencia}.'
                )

            consumidos += 1
            desbloqueados.append(chave_julgado)
            tx.set(
                doc_ref,
                {
                    'competencia': competencia,
                    'consumidos': consumidos,
                    'limite': limite,
                    'desbloqueados': desbloqueados,
                    'atualizado_em': agora_utc_iso(),
                },
                merge=True,
            )
            return (
                calcular_resumo_uso_ia(
                    competencia=competencia,
                    consumidos=consumidos,
                    limite=limite,
                    desbloqueados_mes=desbloqueados,
                ),
                False,
            )

        return _executar(transacao)

    def estornar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> ResumoUsoIA:
        doc_ref = self._ref_usuario(uid).collection('uso_ia').document(competencia)
        transacao = self._db.transaction()

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> ResumoUsoIA:
            snap = doc_ref.get(transaction=tx)
            dados = (snap.to_dict() or {}) if snap.exists else {}
            consumidos = int(dados.get('consumidos') or 0)
            desbloqueados = list(dados.get('desbloqueados') or [])
            if chave_julgado in desbloqueados:
                desbloqueados.remove(chave_julgado)
                consumidos = max(0, consumidos - 1)
                tx.set(
                    doc_ref,
                    {
                        'competencia': competencia,
                        'consumidos': consumidos,
                        'limite': limite,
                        'desbloqueados': desbloqueados,
                        'atualizado_em': agora_utc_iso(),
                    },
                    merge=True,
                )
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=consumidos,
                limite=limite,
                desbloqueados_mes=desbloqueados,
            )

        return _executar(transacao)

    def obter_explicacao_ia_cache(self, chave_cache: str) -> ExplicacaoIACache | None:
        snap = self._db.collection('explicacoes_ia').document(chave_cache).get()
        if not snap.exists:
            return None
        dados = snap.to_dict() or {}
        dados.setdefault('chave_cache', chave_cache)
        return ExplicacaoIACache.from_dict(dados)

    def salvar_explicacao_ia_cache(self, item: ExplicacaoIACache) -> None:
        self._db.collection('explicacoes_ia').document(item.chave_cache).set(item.to_dict())

    def invalidar_explicacao_ia_cache(self, chave_cache: str) -> None:
        self._db.collection('explicacoes_ia').document(chave_cache).delete()

    def registrar_geracao_ia_global(
        self, competencia: str, *, limite_global: int, tokens_entrada: int, tokens_saida: int
    ) -> dict[str, Any]:
        return self.registrar_geracao_ia_categoria(
            competencia,
            categoria='compartilhada',
            limite_global=limite_global,
            tokens_entrada=tokens_entrada,
            tokens_saida=tokens_saida,
        )

    def concluir_geracao_ia_global(
        self,
        competencia: str,
        *,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        falhou: bool = False,
    ) -> None:
        self.concluir_geracao_ia_categoria(
            competencia,
            categoria='compartilhada',
            tokens_entrada=tokens_entrada,
            tokens_saida=tokens_saida,
            falhou=falhou,
        )

    def registrar_cache_hit_ia_global(self, competencia: str) -> dict[str, Any]:
        doc_ref = self._db.collection('ia_metricas_mensais').document(competencia)
        doc_ref.set(
            {
                'competencia': competencia,
                'cache_hits': firestore.Increment(1),
                'atualizado_em': agora_utc_iso(),
            },
            merge=True,
        )
        return self.obter_metricas_ia_mensal(competencia)

    def obter_metricas_ia_mensal(self, competencia: str) -> dict[str, Any]:
        snap = self._db.collection('ia_metricas_mensais').document(competencia).get()
        dados = (snap.to_dict() or {}) if snap.exists else {}
        return {
            'competencia': competencia,
            'geracoes_novas': int(dados.get('geracoes_novas') or 0),
            'geracoes_compartilhadas': _compartilhadas(dados),
            'geracoes_dedicadas': int(dados.get('geracoes_dedicadas') or 0),
            'operacoes': dict(dados.get('operacoes') or {}),
            'cache_hits': int(dados.get('cache_hits') or 0),
            'tokens_entrada_total': int(dados.get('tokens_entrada_total') or 0),
            'tokens_saida_total': int(dados.get('tokens_saida_total') or 0),
            'erros': int(dados.get('erros') or 0),
            'atualizado_em': str(dados.get('atualizado_em') or ''),
        }

    def reservar_evento_stripe(
        self,
        event_id: str,
        tipo: str,
        *,
        checkout_id: str | None = None,
        ttl_lock_segundos: int = TTL_LOCK_EVENTO_STRIPE_SEGUNDOS,
    ) -> bool:
        doc_ref = self._db.collection('stripe_eventos').document(checkout_id or event_id)
        transacao = self._db.transaction()

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> bool:
            snap = doc_ref.get(transaction=tx)
            if snap.exists:
                dados = snap.to_dict() or {}
                if evento_stripe_bloqueado(
                    dados.get('status'),
                    dados.get('recebido_em'),
                    ttl_segundos=ttl_lock_segundos,
                ):
                    return False
            ev = EventoStripe(event_id=event_id, tipo=tipo, status='processando')
            tx.set(doc_ref, ev.to_dict())
            return True

        return _executar(transacao)

    def concluir_evento_stripe(
        self,
        event_id: str,
        *,
        status: str,
        uid_afetado: str | None = None,
        erro: str | None = None,
        checkout_id: str | None = None,
        campos_usuario: dict[str, Any] | None = None,
        estender_pro_dias: int | None = None,
    ) -> None:
        evento = self._db.collection('stripe_eventos').document(checkout_id or event_id)

        @firestore.transactional
        def _concluir(tx: firestore.Transaction) -> None:
            # A confirmação pode ter sido gravada mesmo se a resposta da RPC se perdeu.
            dados = evento.get(transaction=tx).to_dict() or {}
            if dados.get('status') == 'ok':
                return
            agora = agora_utc_iso()
            if status == 'ok' and uid_afetado and (campos_usuario or estender_pro_dias):
                ref_u = self._ref_usuario(uid_afetado)
                updates: dict[str, Any] = dict(campos_usuario or {})
                if estender_pro_dias:
                    snap_u = ref_u.get(transaction=tx)
                    pro_ate_atual = (
                        (snap_u.to_dict() or {}).get('pro_ate') if snap_u.exists else None
                    )
                    updates['pro_ate'] = calcular_novo_pro_ate(pro_ate_atual, estender_pro_dias)
                updates['atualizado_em'] = agora
                tx.update(ref_u, updates)
            tx.set(
                evento,
                {
                    'event_id': event_id,
                    'status': status,
                    'uid_afetado': uid_afetado,
                    'erro': erro,
                    'processado_em': agora,
                },
                merge=True,
            )

        _concluir(self._db.transaction())

    def listar_eventos_stripe(
        self, *, status: str | None = None, limite: int = 50
    ) -> list[EventoStripe]:
        query: Any = self._db.collection('stripe_eventos')
        if status:
            query = query.where(filter=firestore.FieldFilter('status', '==', status))
        query = query.order_by('recebido_em', direction=firestore.Query.DESCENDING).limit(limite)
        return [EventoStripe.from_dict(s.to_dict() or {}) for s in query.stream()]

    def salvar_org_b2b(self, org: OrgB2B) -> OrgB2B:
        self._db.collection('organizacoes_b2b').document(org.org_id).set(org.to_dict(), merge=True)
        return org

    def obter_org_b2b(self, org_id: str) -> OrgB2B | None:
        snap = self._db.collection('organizacoes_b2b').document(org_id).get()
        if not snap.exists:
            return None
        dados = snap.to_dict() or {}
        dados.setdefault('org_id', org_id)
        return OrgB2B.from_dict(dados)

    def listar_orgs_b2b(self) -> list[OrgB2B]:
        docs = (
            self._db.collection('organizacoes_b2b')
            .order_by('criado_em', direction=firestore.Query.DESCENDING)
            .stream()
        )
        return [OrgB2B.from_dict(s.to_dict() or {}) for s in docs]

    def registrar_auditoria_admin(self, registro: RegistroAuditoriaAdmin) -> None:
        self._db.collection('admin_auditoria').document(registro.log_id).set(registro.to_dict())

    def listar_auditoria_admin(self, *, limite: int = 50) -> list[RegistroAuditoriaAdmin]:
        docs = (
            self._db.collection('admin_auditoria')
            .order_by('realizada_em', direction=firestore.Query.DESCENDING)
            .limit(limite)
            .stream()
        )
        return [RegistroAuditoriaAdmin.from_dict(s.to_dict() or {}) for s in docs]

    def obter_uso_ia_tipo(
        self, uid: str, competencia: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA:
        snap = self._ref_usuario(uid).collection('uso_ia').document(competencia).get()
        dados = (snap.to_dict() or {}) if snap.exists else {}
        consumidos = int(dados.get(f'{tipo}_consumidos') or 0)
        desbloqueados = list(dados.get(f'{tipo}_desbloqueados') or [])
        return calcular_resumo_uso_ia(
            competencia=competencia,
            consumidos=consumidos,
            limite=limite,
            desbloqueados_mes=desbloqueados,
        )

    def reservar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]:
        doc_ref = self._ref_usuario(uid).collection('uso_ia').document(competencia)
        transacao = self._db.transaction()
        campo_c = f'{tipo}_consumidos'
        campo_d = f'{tipo}_desbloqueados'

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> tuple[ResumoUsoIA, bool]:
            snap = doc_ref.get(transaction=tx)
            dados = (snap.to_dict() or {}) if snap.exists else {}
            consumidos = int(dados.get(campo_c) or 0)
            desbloqueados = list(dados.get(campo_d) or [])
            if chave_item in desbloqueados:
                return (
                    calcular_resumo_uso_ia(
                        competencia=competencia,
                        consumidos=consumidos,
                        limite=limite,
                        desbloqueados_mes=desbloqueados,
                    ),
                    True,
                )
            if consumidos >= limite:
                raise CotaIAEsgotadaError(
                    f'Cota mensal de {limite} usos de IA ({tipo}) esgotada para {competencia}.'
                )
            consumidos += 1
            desbloqueados.append(chave_item)
            tx.set(
                doc_ref,
                {
                    'competencia': competencia,
                    campo_c: consumidos,
                    campo_d: desbloqueados,
                    'atualizado_em': agora_utc_iso(),
                },
                merge=True,
            )
            return (
                calcular_resumo_uso_ia(
                    competencia=competencia,
                    consumidos=consumidos,
                    limite=limite,
                    desbloqueados_mes=desbloqueados,
                ),
                False,
            )

        return _executar(transacao)

    def estornar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA:
        doc_ref = self._ref_usuario(uid).collection('uso_ia').document(competencia)
        transacao = self._db.transaction()
        campo_c = f'{tipo}_consumidos'
        campo_d = f'{tipo}_desbloqueados'

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> ResumoUsoIA:
            snap = doc_ref.get(transaction=tx)
            dados = (snap.to_dict() or {}) if snap.exists else {}
            consumidos = int(dados.get(campo_c) or 0)
            desbloqueados = list(dados.get(campo_d) or [])
            if chave_item in desbloqueados:
                desbloqueados.remove(chave_item)
                consumidos = max(0, consumidos - 1)
                tx.set(
                    doc_ref,
                    {
                        'competencia': competencia,
                        campo_c: consumidos,
                        campo_d: desbloqueados,
                        'atualizado_em': agora_utc_iso(),
                    },
                    merge=True,
                )
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=consumidos,
                limite=limite,
                desbloqueados_mes=desbloqueados,
            )

        return _executar(transacao)

    def obter_cache_ia_generico(self, colecao: str, chave_cache: str) -> CacheGenericoIA | None:
        snap = self._db.collection(colecao).document(chave_cache).get()
        if not snap.exists:
            return None
        dados = snap.to_dict() or {}
        dados.setdefault('chave_cache', chave_cache)
        return CacheGenericoIA.from_dict(dados)

    def listar_resumo_cache_ia(self, colecao: str) -> list[tuple[str, str, str]]:
        docs = self._db.collection(colecao).select(['hash_fonte', 'versao_template']).stream()
        resumo = []
        for doc in docs:
            dados = doc.to_dict() or {}
            resumo.append(
                (
                    doc.id,
                    str(dados.get('hash_fonte') or ''),
                    str(dados.get('versao_template') or 'v1'),
                )
            )
        return resumo

    def salvar_cache_ia_generico(self, colecao: str, item: CacheGenericoIA) -> None:
        self._db.collection(colecao).document(item.chave_cache).set(item.to_dict())

    def invalidar_cache_ia_generico(self, colecao: str, chave_cache: str) -> None:
        self._db.collection(colecao).document(chave_cache).delete()

    def listar_erros_treino(self, uid: str) -> list[ErroTreino]:
        docs = self._ref_usuario(uid).collection('erros_treino').stream()
        itens = [ErroTreino.from_dict(d.to_dict() or {}) for d in docs]
        itens.sort(key=lambda e: e.criado_em, reverse=True)
        return itens

    def salvar_erro_treino(self, uid: str, erro: ErroTreino) -> ErroTreino:
        ref = self._ref_usuario(uid).collection('erros_treino').document(erro.id)

        @firestore.transactional
        def salvar(tx):
            snap = ref.get(transaction=tx)
            if snap.exists:
                return ErroTreino.from_dict(snap.to_dict() or {})
            tx.set(ref, erro.to_dict())
            return erro

        return salvar(self._db.transaction())

    def atualizar_status_erro_treino(self, uid: str, erro_id: str, status: str) -> ErroTreino:
        return self.atualizar_erro_treino(uid, erro_id, {'status': status})

    def atualizar_erro_treino(
        self, uid: str, erro_id: str, alteracoes: dict[str, Any]
    ) -> ErroTreino:
        doc_ref = self._ref_usuario(uid).collection('erros_treino').document(erro_id)
        snap = doc_ref.get()
        if not snap.exists:
            raise RecursoNaoEncontradoError('Registro de erro não encontrado.')
        erro = aplicar_alteracoes_erro(ErroTreino.from_dict(snap.to_dict() or {}), alteracoes)
        doc_ref.set(erro.to_dict())
        return erro

    def listar_tentativas_questoes(self, uid: str) -> list[TentativaQuestao]:
        docs = self._ref_usuario(uid).collection('tentativas_questoes').stream()
        itens = [TentativaQuestao.from_dict(d.to_dict() or {}) for d in docs]
        itens.sort(key=lambda t: t.ultima_em, reverse=True)
        return itens

    def registrar_tentativa_questao(
        self, uid: str, tentativa: TentativaQuestao
    ) -> TentativaQuestao:
        ref = (
            self._ref_usuario(uid)
            .collection('tentativas_questoes')
            .document(tentativa.questao_hash)
        )

        @firestore.transactional
        def salvar(tx):
            snap = ref.get(transaction=tx)
            anterior = TentativaQuestao.from_dict(snap.to_dict() or {}) if snap.exists else None
            consolidada = acumular_tentativa_questao(anterior, tentativa)
            tx.set(ref, consolidada.to_dict())
            return consolidada

        return salvar(self._db.transaction())

    def resumir_fila_revisao(self, uid: str, hoje_iso: str) -> dict[str, int]:
        ref = self._ref_usuario(uid)
        contagem = (
            ref.collection('flashcards')
            .where(filter=firestore.FieldFilter('proxima_revisao_em', '<=', hoje_iso))
            .count()
            .get()
        )
        pendentes = (
            ref.collection('erros_treino')
            .where(filter=firestore.FieldFilter('status', '==', 'pendente'))
            .stream()
        )
        erros = sum(
            1 for d in pendentes if ErroTreino.from_dict(d.to_dict() or {}).devido_em(hoje_iso)
        )
        lacunas = (
            ref.collection('lacunas')
            .where(filter=firestore.FieldFilter('proxima_revisao_em', '<=', hoje_iso))
            .count()
            .get()
        )
        return {
            'flashcards': int(contagem[0][0].value),
            'erros': erros,
            'lacunas': int(lacunas[0][0].value),
        }

    def listar_revisoes_lacunas(self, uid: str, *, ate: str | None = None) -> list[RevisaoLacunas]:
        consulta = self._ref_usuario(uid).collection('lacunas')
        if ate is not None:
            consulta = consulta.where(filter=firestore.FieldFilter('proxima_revisao_em', '<=', ate))
        itens = [RevisaoLacunas.from_dict(d.to_dict() or {}) for d in consulta.stream()]
        return sorted(itens, key=lambda r: (r.proxima_revisao_em, r.criado_em))

    def obter_revisao_lacunas(self, uid: str, slug: str) -> RevisaoLacunas | None:
        snap = self._ref_usuario(uid).collection('lacunas').document(slug).get()
        return RevisaoLacunas.from_dict(snap.to_dict() or {}) if snap.exists else None

    def salvar_revisao_lacunas(self, uid: str, revisao: RevisaoLacunas) -> RevisaoLacunas:
        ref = self._ref_usuario(uid).collection('lacunas').document(revisao.dispositivo_slug)
        ref.set(revisao.to_dict())
        return revisao

    def remover_revisao_lacunas(self, uid: str, slug: str) -> None:
        self._ref_usuario(uid).collection('lacunas').document(slug).delete()

    def registrar_reporte_questao(self, reporte: ReporteQuestaoIA) -> ReporteQuestaoIA:
        self._db.collection('questoes_ia_reportes').document(reporte.id).set(reporte.to_dict())
        return reporte

    def listar_reportes_questoes(self, *, limite: int = 50) -> list[ReporteQuestaoIA]:
        docs = self._db.collection('questoes_ia_reportes').limit(max(1, limite)).stream()
        itens = [ReporteQuestaoIA.from_dict(d.to_dict() or {}) for d in docs]
        abertos = sorted(
            [r for r in itens if r.status == 'aberto'], key=lambda r: r.criado_em, reverse=True
        )
        resolvidos = sorted(
            [r for r in itens if r.status != 'aberto'], key=lambda r: r.criado_em, reverse=True
        )
        return [*abertos, *resolvidos][: max(1, limite)]

    def resolver_reporte_questao(self, reporte_id: str) -> None:
        self._db.collection('questoes_ia_reportes').document(reporte_id).set(
            {'status': 'resolvido'}, merge=True
        )

    def listar_flashcards(
        self, uid: str, *, caderno_id: str | None = None
    ) -> list[FlashcardEstudo]:
        docs = self._ref_usuario(uid).collection('flashcards').stream()
        itens = [FlashcardEstudo.from_dict(d.to_dict() or {}) for d in docs]
        if caderno_id:
            itens = [c for c in itens if c.caderno_id == caderno_id]
        itens.sort(key=lambda c: (c.proxima_revisao_em, c.criado_em))
        return itens

    def obter_flashcard(self, uid: str, card_id: str) -> FlashcardEstudo | None:
        snap = self._ref_usuario(uid).collection('flashcards').document(card_id).get()
        if not snap.exists:
            return None
        return FlashcardEstudo.from_dict(snap.to_dict() or {})

    def salvar_flashcards(
        self, uid: str, cards: list[FlashcardEstudo], *, limite_ativos: int | None
    ) -> list[FlashcardEstudo]:
        col = self._ref_usuario(uid).collection('flashcards')
        if limite_ativos is not None:
            existentes = sum(1 for _ in col.stream())
            if existentes + len(cards) > limite_ativos:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite_ativos} flashcards ativos do plano gratuito atingido.'
                )
        for c in cards:
            col.document(c.id).set(c.to_dict())
        return cards

    def atualizar_flashcard(self, uid: str, card: FlashcardEstudo) -> FlashcardEstudo:
        doc_ref = self._ref_usuario(uid).collection('flashcards').document(card.id)
        if not doc_ref.get().exists:
            raise RecursoNaoEncontradoError('Flashcard não encontrado.')
        doc_ref.set(card.to_dict())
        return card

    def remover_flashcard(self, uid: str, card_id: str) -> None:
        self._ref_usuario(uid).collection('flashcards').document(card_id).delete()

    def registrar_geracao_ia_categoria(
        self,
        competencia: str,
        *,
        categoria: str,
        limite_global: int,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        operacao: str = 'explicacao',
    ) -> dict[str, Any]:
        campo = (
            'geracoes_dedicadas'
            if categoria.strip().lower() == 'dedicada'
            else 'geracoes_compartilhadas'
        )
        doc_ref = self._db.collection('ia_metricas_mensais').document(competencia)
        transacao = self._db.transaction()

        @firestore.transactional
        def _executar(tx: firestore.Transaction) -> dict[str, Any]:
            snap = doc_ref.get(transaction=tx)
            dados = (snap.to_dict() or {}) if snap.exists else {}
            dados['geracoes_compartilhadas'] = _compartilhadas(dados)
            atual = int(dados.get(campo) or 0)
            if atual >= limite_global:
                raise CircuitBreakerIAError(
                    f'Teto mensal global de {limite_global} gerações ({categoria}) de IA atingido.'
                )
            ops = dict(dados.get('operacoes') or {})
            ops[operacao] = int(ops.get(operacao) or 0) + 1
            novo = {
                'competencia': competencia,
                'geracoes_novas': int(dados.get('geracoes_novas') or 0) + 1,
                'geracoes_compartilhadas': int(dados.get('geracoes_compartilhadas') or 0)
                + (1 if campo == 'geracoes_compartilhadas' else 0),
                'geracoes_dedicadas': int(dados.get('geracoes_dedicadas') or 0)
                + (1 if campo == 'geracoes_dedicadas' else 0),
                'operacoes': ops,
                'cache_hits': int(dados.get('cache_hits') or 0),
                'tokens_entrada_total': int(dados.get('tokens_entrada_total') or 0)
                + max(0, int(tokens_entrada)),
                'tokens_saida_total': int(dados.get('tokens_saida_total') or 0)
                + max(0, int(tokens_saida)),
                'erros': int(dados.get('erros') or 0),
                'atualizado_em': agora_utc_iso(),
            }
            tx.set(doc_ref, novo, merge=True)
            return novo

        return _executar(transacao)

    def concluir_geracao_ia_categoria(
        self,
        competencia: str,
        *,
        categoria: str,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        falhou: bool = False,
    ) -> None:
        campo = (
            'geracoes_dedicadas'
            if categoria.strip().lower() == 'dedicada'
            else 'geracoes_compartilhadas'
        )
        deltas = incrementos_geracao_ia(tokens_entrada, tokens_saida, falhou)
        campos: dict[str, Any] = {
            k: firestore.Increment(delta) for k, delta in deltas.items() if delta
        }
        if deltas.get('geracoes_novas') == -1:
            campos[campo] = firestore.Increment(-1)
        self._db.collection('ia_metricas_mensais').document(competencia).set(
            {**campos, 'atualizado_em': agora_utc_iso()}, merge=True
        )

    def obter_sessao_tutor(self, uid: str, sessao_id: str) -> SessaoTutorIA | None:
        snap = self._ref_usuario(uid).collection('sessoes_tutor').document(sessao_id).get()
        if not snap.exists:
            return None
        return SessaoTutorIA.from_dict(snap.to_dict() or {})

    def listar_sessoes_tutor(self, uid: str, *, limite: int | None = 30) -> list[SessaoTutorIA]:
        docs = self._historico(uid, 'sessoes_tutor', 'atualizado_em', limite)
        return [SessaoTutorIA.from_dict(d.to_dict() or {}) for d in docs]

    def salvar_sessao_tutor(self, uid: str, sessao: SessaoTutorIA) -> SessaoTutorIA:
        sessao.atualizado_em = agora_utc_iso()
        self._ref_usuario(uid).collection('sessoes_tutor').document(sessao.id).set(sessao.to_dict())
        return sessao

    def obter_discursiva(self, uid: str, disc_id: str) -> DiscursivaEstudo | None:
        snap = self._ref_usuario(uid).collection('discursivas').document(disc_id).get()
        if not snap.exists:
            return None
        return DiscursivaEstudo.from_dict(snap.to_dict() or {})

    def listar_discursivas(self, uid: str, *, limite: int | None = 30) -> list[DiscursivaEstudo]:
        docs = self._historico(uid, 'discursivas', 'criado_em', limite)
        return [DiscursivaEstudo.from_dict(d.to_dict() or {}) for d in docs]

    def salvar_discursiva(self, uid: str, disc: DiscursivaEstudo) -> DiscursivaEstudo:
        self._ref_usuario(uid).collection('discursivas').document(disc.id).set(disc.to_dict())
        return disc

    def reservar_correcao(self, uid: str, disc_id: str, token: str) -> None:
        ref = self._ref_usuario(uid).collection('discursivas').document(disc_id)

        @firestore.transactional
        def reservar(tx):
            dados = ref.get(transaction=tx).to_dict() or {}
            reserva = nova_reserva_correcao(
                dados.get('status', ''), dados.get('reserva_correcao'), token
            )
            tx.update(ref, {'reserva_correcao': reserva})

        reservar(self._db.transaction())

    def finalizar_correcao(
        self, uid: str, disc_id: str, token: str, disc: DiscursivaEstudo | None
    ) -> None:
        ref = self._ref_usuario(uid).collection('discursivas').document(disc_id)

        @firestore.transactional
        def finalizar(tx):
            dados = ref.get(transaction=tx).to_dict() or {}
            if dados.get('reserva_correcao', {}).get('token') != token:
                raise ConflitoCorrecaoError('A reserva de correção expirou.')
            campos = disc.to_dict() if disc is not None else {}
            tx.update(ref, {**campos, 'reserva_correcao': firestore.DELETE_FIELD})

        finalizar(self._db.transaction())
