"""Contrato do repositório de contas/SaaS e implementação em memória para testes CI."""

from __future__ import annotations

import copy
import datetime as dt
import threading
import time
from typing import Any, Protocol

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
    parse_iso_utc,
    somar_estudo_diario,
)

TTL_LOCK_EVENTO_STRIPE_SEGUNDOS = 300


def evento_stripe_bloqueado(
    status: str | None,
    recebido_em: str | None,
    *,
    agora: dt.datetime | None = None,
    ttl_segundos: int = TTL_LOCK_EVENTO_STRIPE_SEGUNDOS,
) -> bool:
    """Bloqueia reentrega de eventos concluídos ou com lock 'processando' ainda vigente."""
    if status == 'ok':
        return True
    if status != 'processando':
        return False
    ref_agora = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
    try:
        inicio = parse_iso_utc(recebido_em)
    except ValueError:
        return False
    if inicio is None:
        return False
    return (ref_agora - inicio).total_seconds() < max(1, int(ttl_segundos))


def calcular_novo_pro_ate(
    pro_ate_atual: str | None,
    dias: int,
    *,
    agora: dt.datetime | None = None,
) -> str:
    """Estende a vigência Pro de forma aditiva a partir da data mais distante."""
    ref_agora = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
    atual = parse_iso_utc(pro_ate_atual)
    base_data = atual if (atual and atual > ref_agora) else ref_agora
    novo_fim = base_data + dt.timedelta(days=int(dias))
    return novo_fim.replace(microsecond=0).isoformat().replace('+00:00', 'Z')


class ContasError(RuntimeError):
    """Erro base da camada de contas e assinaturas."""


class ConflitoCorrecaoError(ContasError):
    """Uma outra tentativa está corrigindo a questão ou já a concluiu."""


def nova_reserva_correcao(status: str, atual: dict[str, Any] | None, token: str) -> dict[str, Any]:
    agora = time.time()
    if status != 'aberta' or (atual and atual.get('ate', 0) > agora):
        raise ConflitoCorrecaoError('Correção já iniciada. Atualize a página para ver o resultado.')
    return {'token': token, 'ate': agora + 600}


class LimitePlanoExcedidoError(ContasError):
    """Operação excede o limite permitido pelo plano atual do usuário."""


class CotaIAEsgotadaError(ContasError):
    """Usuário atingiu o teto mensal de consultas de IA."""


class CircuitBreakerIAError(ContasError):
    """Teto mensal global de gerações inéditas na Vertex AI foi atingido."""


def mensagem_limite_trilhas(limite: int) -> str:
    trilhas = 'trilha' if limite == 1 else 'trilhas'
    return f'Seu plano permite {limite} {trilhas} por edital. Exclua uma para criar outra.'


class RecursoNaoEncontradoError(ContasError):
    """Registro solicitado não foi encontrado no repositório."""


def incrementos_geracao_ia(tokens_entrada: int, tokens_saida: int, falhou: bool) -> dict[str, int]:
    """Libera a vaga em caso de falha sem consumo informado pelo provedor."""
    incrementos = {
        'tokens_entrada_total': max(0, tokens_entrada),
        'tokens_saida_total': max(0, tokens_saida),
    }
    if falhou:
        if not any(incrementos.values()):
            incrementos['geracoes_novas'] = -1
        incrementos['erros'] = 1
    return incrementos


class RepositorioContas(Protocol):
    """Protocolo desacoplado implementado por `RepositorioMemoria` e `RepositorioFirestore`."""

    def contar_itens(self, uid: str, colecao: str) -> int: ...
    def obter_usuario(self, uid: str) -> Usuario | None: ...
    def obter_usuario_por_email(self, email: str) -> Usuario | None: ...
    def obter_usuario_por_stripe_customer(self, customer_id: str) -> Usuario | None: ...
    def salvar_usuario(self, usuario: Usuario) -> Usuario: ...
    def listar_usuarios(
        self,
        *,
        plano: str | None = None,
        status: str | None = None,
        limite: int = 100,
    ) -> list[Usuario]: ...
    def excluir_usuario_completo(self, uid: str) -> None: ...

    def listar_favoritos(self, uid: str) -> list[Favorito]: ...
    def salvar_favorito(self, uid: str, favorito: Favorito, *, limite: int | None) -> Favorito: ...
    def remover_favorito(self, uid: str, dispositivo_slug: str) -> None: ...

    def listar_notas(self, uid: str) -> list[Nota]: ...
    def salvar_nota(self, uid: str, nota: Nota) -> Nota: ...
    def remover_nota(self, uid: str, dispositivo_slug: str) -> None: ...

    def listar_alertas(self, uid: str) -> list[Alerta]: ...
    def salvar_alerta(self, uid: str, alerta: Alerta, *, limite: int) -> Alerta: ...
    def remover_alerta(self, uid: str, alerta_id: str) -> None: ...

    def listar_marcacoes(self, uid: str, *, secao_id: str | None = None) -> list[Marcacao]: ...
    def salvar_marcacao(
        self,
        uid: str,
        marcacao: Marcacao,
        *,
        limite: int | None,
        substituir_ids: list[str] | None = None,
    ) -> Marcacao: ...
    def atualizar_cor_marcacao(self, uid: str, marcacao_id: str, cor: str) -> Marcacao: ...
    def remover_marcacao(self, uid: str, marcacao_id: str) -> None: ...

    def listar_estudados(self, uid: str, *, secao_id: str | None = None) -> list[Estudado]: ...
    def alternar_estudado(self, uid: str, estudado: Estudado) -> bool: ...

    def listar_trilhas_edital(self, uid: str) -> list[TrilhaEdital]: ...
    def obter_trilha_edital(self, uid: str, trilha_id: str) -> TrilhaEdital | None: ...
    def salvar_trilha_edital(
        self, uid: str, trilha: TrilhaEdital, *, limite: int
    ) -> TrilhaEdital: ...
    def remover_trilha_edital(self, uid: str, trilha_id: str) -> None: ...

    def listar_cadernos(self, uid: str) -> list[Caderno]: ...
    def obter_caderno(self, uid: str, caderno_id: str) -> Caderno | None: ...
    def criar_caderno(self, uid: str, caderno: Caderno, *, limite_cadernos: int) -> Caderno: ...
    def renomear_caderno(self, uid: str, caderno_id: str, titulo: str) -> Caderno: ...
    def remover_caderno(self, uid: str, caderno_id: str) -> None: ...
    def adicionar_item_caderno(
        self, uid: str, caderno_id: str, item: ItemCaderno, *, limite_itens: int
    ) -> Caderno: ...
    def remover_item_caderno(self, uid: str, caderno_id: str, dispositivo_slug: str) -> Caderno: ...

    def listar_estudo_diario(
        self, uid: str, *, limite_dias: int | None = 35
    ) -> list[RegistroEstudoDiario]: ...
    def registrar_sessao_estudo(
        self,
        uid: str,
        *,
        data_iso: str,
        segundos: int = 0,
        dispositivos: int = 0,
        pomodoros: int = 0,
        sessoes: int = 1,
    ) -> RegistroEstudoDiario: ...
    def salvar_sessao_detalhada(self, uid: str, sessao: SessaoEstudo) -> RegistroEstudoDiario: ...
    def listar_sessoes_estudo(
        self, uid: str, *, desde: str = '', limite: int | None = 500
    ) -> list[SessaoEstudo]: ...
    def remover_sessao_estudo(self, uid: str, sessao_id: str) -> bool: ...

    def obter_uso_ia(self, uid: str, competencia: str, *, limite: int) -> ResumoUsoIA: ...
    def reservar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]: ...
    def estornar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> ResumoUsoIA: ...

    def obter_explicacao_ia_cache(self, chave_cache: str) -> ExplicacaoIACache | None: ...
    def salvar_explicacao_ia_cache(self, item: ExplicacaoIACache) -> None: ...
    def invalidar_explicacao_ia_cache(self, chave_cache: str) -> None: ...

    def obter_uso_ia_tipo(
        self, uid: str, competencia: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA: ...
    def reservar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]: ...
    def estornar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA: ...

    def obter_cache_ia_generico(self, colecao: str, chave_cache: str) -> CacheGenericoIA | None: ...
    def listar_resumo_cache_ia(self, colecao: str) -> list[tuple[str, str, str]]: ...
    def salvar_cache_ia_generico(self, colecao: str, item: CacheGenericoIA) -> None: ...
    def invalidar_cache_ia_generico(self, colecao: str, chave_cache: str) -> None: ...

    def listar_erros_treino(self, uid: str) -> list[ErroTreino]: ...
    def salvar_erro_treino(self, uid: str, erro: ErroTreino) -> ErroTreino: ...
    def atualizar_status_erro_treino(self, uid: str, erro_id: str, status: str) -> ErroTreino: ...
    def atualizar_erro_treino(
        self, uid: str, erro_id: str, alteracoes: dict[str, Any]
    ) -> ErroTreino: ...
    def resumir_fila_revisao(self, uid: str, hoje_iso: str) -> dict[str, int]: ...

    def listar_tentativas_questoes(self, uid: str) -> list[TentativaQuestao]: ...
    def registrar_tentativa_questao(
        self, uid: str, tentativa: TentativaQuestao
    ) -> TentativaQuestao: ...

    def registrar_reporte_questao(self, reporte: ReporteQuestaoIA) -> ReporteQuestaoIA: ...
    def listar_reportes_questoes(self, *, limite: int = 50) -> list[ReporteQuestaoIA]: ...
    def resolver_reporte_questao(self, reporte_id: str) -> None: ...

    def listar_flashcards(
        self, uid: str, *, caderno_id: str | None = None
    ) -> list[FlashcardEstudo]: ...
    def obter_flashcard(self, uid: str, card_id: str) -> FlashcardEstudo | None: ...
    def salvar_flashcards(
        self, uid: str, cards: list[FlashcardEstudo], *, limite_ativos: int | None
    ) -> list[FlashcardEstudo]: ...
    def atualizar_flashcard(self, uid: str, card: FlashcardEstudo) -> FlashcardEstudo: ...
    def remover_flashcard(self, uid: str, card_id: str) -> None: ...

    def listar_revisoes_lacunas(
        self, uid: str, *, ate: str | None = None
    ) -> list[RevisaoLacunas]: ...
    def obter_revisao_lacunas(self, uid: str, slug: str) -> RevisaoLacunas | None: ...
    def salvar_revisao_lacunas(self, uid: str, revisao: RevisaoLacunas) -> RevisaoLacunas: ...
    def remover_revisao_lacunas(self, uid: str, slug: str) -> None: ...

    def registrar_geracao_ia_global(
        self,
        competencia: str,
        *,
        limite_global: int,
        tokens_entrada: int,
        tokens_saida: int,
    ) -> dict[str, Any]: ...
    def concluir_geracao_ia_global(
        self,
        competencia: str,
        *,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        falhou: bool = False,
    ) -> None: ...
    def registrar_cache_hit_ia_global(self, competencia: str) -> dict[str, Any]: ...
    def obter_metricas_ia_mensal(self, competencia: str) -> dict[str, Any]: ...

    def reservar_evento_stripe(
        self,
        event_id: str,
        tipo: str,
        *,
        checkout_id: str | None = None,
        ttl_lock_segundos: int = TTL_LOCK_EVENTO_STRIPE_SEGUNDOS,
    ) -> bool: ...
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
    ) -> None: ...
    def listar_eventos_stripe(
        self, *, status: str | None = None, limite: int = 50
    ) -> list[EventoStripe]: ...

    def salvar_org_b2b(self, org: OrgB2B) -> OrgB2B: ...
    def obter_org_b2b(self, org_id: str) -> OrgB2B | None: ...
    def listar_orgs_b2b(self) -> list[OrgB2B]: ...

    def registrar_auditoria_admin(self, registro: RegistroAuditoriaAdmin) -> None: ...
    def listar_auditoria_admin(self, *, limite: int = 50) -> list[RegistroAuditoriaAdmin]: ...

    def registrar_geracao_ia_categoria(
        self,
        competencia: str,
        *,
        categoria: str,
        limite_global: int,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        operacao: str = 'explicacao',
    ) -> dict[str, Any]: ...
    def concluir_geracao_ia_categoria(
        self,
        competencia: str,
        *,
        categoria: str,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        falhou: bool = False,
    ) -> None: ...

    def obter_sessao_tutor(self, uid: str, sessao_id: str) -> SessaoTutorIA | None: ...
    def listar_sessoes_tutor(self, uid: str, *, limite: int | None = 30) -> list[SessaoTutorIA]: ...
    def salvar_sessao_tutor(self, uid: str, sessao: SessaoTutorIA) -> SessaoTutorIA: ...

    def obter_discursiva(self, uid: str, disc_id: str) -> DiscursivaEstudo | None: ...
    def listar_discursivas(
        self, uid: str, *, limite: int | None = 30
    ) -> list[DiscursivaEstudo]: ...
    def salvar_discursiva(self, uid: str, disc: DiscursivaEstudo) -> DiscursivaEstudo: ...
    def reservar_correcao(self, uid: str, disc_id: str, token: str) -> None: ...
    def finalizar_correcao(
        self, uid: str, disc_id: str, token: str, disc: DiscursivaEstudo | None
    ) -> None: ...


class RepositorioMemoria:
    """Implementação thread-safe em memória para testes unitários determinísticos (sem rede)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usuarios: dict[str, Usuario] = {}
        self._favoritos: dict[str, dict[str, Favorito]] = {}
        self._notas: dict[str, dict[str, Nota]] = {}
        self._alertas: dict[str, dict[str, Alerta]] = {}
        self._marcacoes: dict[str, dict[str, Marcacao]] = {}
        self._estudados: dict[str, dict[str, Estudado]] = {}
        self._cadernos: dict[str, dict[str, Caderno]] = {}
        self._trilhas_edital: dict[str, dict[str, TrilhaEdital]] = {}
        self._lacunas: dict[str, dict[str, RevisaoLacunas]] = {}
        self._estudo_diario: dict[str, dict[str, RegistroEstudoDiario]] = {}
        self._sessoes_estudo: dict[str, dict[str, SessaoEstudo]] = {}
        self._erros_treino: dict[str, dict[str, ErroTreino]] = {}
        self._tentativas_questoes: dict[str, dict[str, TentativaQuestao]] = {}
        self._flashcards: dict[str, dict[str, FlashcardEstudo]] = {}
        self._sessoes_tutor: dict[str, dict[str, SessaoTutorIA]] = {}
        self._reservas_correcao: dict[str, dict[str, dict[str, Any]]] = {}
        self._discursivas: dict[str, dict[str, DiscursivaEstudo]] = {}
        self._uso_ia: dict[tuple[str, str], dict[str, Any]] = {}
        self._uso_ia_tipos: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._cache_ia: dict[str, ExplicacaoIACache] = {}
        self._cache_ia_generico: dict[tuple[str, str], CacheGenericoIA] = {}
        self._reportes_questoes: dict[str, ReporteQuestaoIA] = {}
        self._metricas_ia: dict[str, dict[str, Any]] = {}
        self._eventos_stripe: dict[str, EventoStripe] = {}
        self._orgs_b2b: dict[str, OrgB2B] = {}
        self._auditoria: list[RegistroAuditoriaAdmin] = []

    def contar_itens(self, uid: str, colecao: str) -> int:
        with self._lock:
            return len(getattr(self, '_' + colecao).get(uid, {}))

    def obter_usuario(self, uid: str) -> Usuario | None:
        with self._lock:
            u = self._usuarios.get(uid)
            return copy.deepcopy(u) if u else None

    def obter_usuario_por_email(self, email: str) -> Usuario | None:
        alvo = email.strip().lower()
        with self._lock:
            for u in self._usuarios.values():
                if u.email == alvo:
                    return copy.deepcopy(u)
            return None

    def obter_usuario_por_stripe_customer(self, customer_id: str) -> Usuario | None:
        with self._lock:
            for u in self._usuarios.values():
                if u.stripe_customer_id == customer_id:
                    return copy.deepcopy(u)
            return None

    def salvar_usuario(self, usuario: Usuario) -> Usuario:
        with self._lock:
            copia = copy.deepcopy(usuario)
            copia.atualizado_em = agora_utc_iso()
            self._usuarios[copia.uid] = copia
            return copy.deepcopy(copia)

    def listar_usuarios(
        self,
        *,
        plano: str | None = None,
        status: str | None = None,
        limite: int = 100,
    ) -> list[Usuario]:
        with self._lock:
            itens = [
                copy.deepcopy(u)
                for u in self._usuarios.values()
                if (not plano or u.plano == plano) and (not status or u.status_assinatura == status)
            ]
        itens.sort(key=lambda u: u.criado_em, reverse=True)
        return itens[:limite]

    def excluir_usuario_completo(self, uid: str) -> None:
        with self._lock:
            self._usuarios.pop(uid, None)
            self._favoritos.pop(uid, None)
            self._notas.pop(uid, None)
            self._alertas.pop(uid, None)
            self._marcacoes.pop(uid, None)
            self._estudados.pop(uid, None)
            self._cadernos.pop(uid, None)
            self._trilhas_edital.pop(uid, None)
            self._lacunas.pop(uid, None)
            self._estudo_diario.pop(uid, None)
            self._sessoes_estudo.pop(uid, None)
            self._erros_treino.pop(uid, None)
            self._tentativas_questoes.pop(uid, None)
            self._flashcards.pop(uid, None)
            self._sessoes_tutor.pop(uid, None)
            self._discursivas.pop(uid, None)
            self._reservas_correcao.pop(uid, None)
            for rep in self._reportes_questoes.values():
                if rep.uid_autor == uid:
                    rep.uid_autor = ''
            for chave in [k for k in self._uso_ia_tipos if k[0] == uid]:
                self._uso_ia_tipos.pop(chave, None)
            chaves_uso = [k for k in self._uso_ia if k[0] == uid]
            for k in chaves_uso:
                self._uso_ia.pop(k, None)

    def listar_favoritos(self, uid: str) -> list[Favorito]:
        with self._lock:
            itens = [copy.deepcopy(f) for f in self._favoritos.get(uid, {}).values()]
        itens.sort(key=lambda f: f.criado_em, reverse=True)
        return itens

    def salvar_favorito(self, uid: str, favorito: Favorito, *, limite: int | None) -> Favorito:
        with self._lock:
            mapa = self._favoritos.setdefault(uid, {})
            if limite is not None and favorito.dispositivo_slug not in mapa and len(mapa) >= limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} favoritos do plano atual atingido.'
                )
            copia = copy.deepcopy(favorito)
            mapa[copia.dispositivo_slug] = copia
            return copy.deepcopy(copia)

    def remover_favorito(self, uid: str, dispositivo_slug: str) -> None:
        with self._lock:
            self._favoritos.get(uid, {}).pop(dispositivo_slug, None)

    def listar_notas(self, uid: str) -> list[Nota]:
        with self._lock:
            itens = [copy.deepcopy(n) for n in self._notas.get(uid, {}).values()]
        itens.sort(key=lambda n: n.atualizado_em, reverse=True)
        return itens

    def salvar_nota(self, uid: str, nota: Nota) -> Nota:
        with self._lock:
            copia = copy.deepcopy(nota)
            copia.atualizado_em = agora_utc_iso()
            self._notas.setdefault(uid, {})[copia.dispositivo_slug] = copia
            return copy.deepcopy(copia)

    def remover_nota(self, uid: str, dispositivo_slug: str) -> None:
        with self._lock:
            self._notas.get(uid, {}).pop(dispositivo_slug, None)

    def listar_alertas(self, uid: str) -> list[Alerta]:
        with self._lock:
            itens = [copy.deepcopy(a) for a in self._alertas.get(uid, {}).values()]
        itens.sort(key=lambda a: a.criado_em, reverse=True)
        return itens

    def salvar_alerta(self, uid: str, alerta: Alerta, *, limite: int) -> Alerta:
        with self._lock:
            mapa = self._alertas.setdefault(uid, {})
            if alerta.alerta_id not in mapa and len(mapa) >= limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} alertas do plano atual atingido.'
                )
            copia = copy.deepcopy(alerta)
            mapa[copia.alerta_id] = copia
            return copy.deepcopy(copia)

    def remover_alerta(self, uid: str, alerta_id: str) -> None:
        with self._lock:
            self._alertas.get(uid, {}).pop(alerta_id, None)

    def listar_marcacoes(self, uid: str, *, secao_id: str | None = None) -> list[Marcacao]:
        with self._lock:
            itens = [
                copy.deepcopy(m)
                for m in self._marcacoes.get(uid, {}).values()
                if not secao_id or m.secao_id == secao_id
            ]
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
        with self._lock:
            mapa = self._marcacoes.setdefault(uid, {})
            remover = [mid for mid in (substituir_ids or []) if mid in mapa and mid != marcacao.id]
            contagem_resultante = len(mapa) - len(remover) + (0 if marcacao.id in mapa else 1)
            if limite is not None and contagem_resultante > limite:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite} grifos do plano atual atingido.'
                )
            for mid in remover:
                mapa.pop(mid, None)
            copia = copy.deepcopy(marcacao)
            copia.atualizado_em = agora_utc_iso()
            mapa[copia.id] = copia
            return copy.deepcopy(copia)

    def atualizar_cor_marcacao(self, uid: str, marcacao_id: str, cor: str) -> Marcacao:
        with self._lock:
            mapa = self._marcacoes.get(uid, {})
            atual = mapa.get(marcacao_id)
            if atual is None:
                raise RecursoNaoEncontradoError('Marcação não encontrada.')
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
            mapa[marcacao_id] = validada
            return copy.deepcopy(validada)

    def remover_marcacao(self, uid: str, marcacao_id: str) -> None:
        with self._lock:
            self._marcacoes.get(uid, {}).pop(marcacao_id, None)

    def listar_estudados(self, uid: str, *, secao_id: str | None = None) -> list[Estudado]:
        with self._lock:
            itens = [
                copy.deepcopy(e)
                for e in self._estudados.get(uid, {}).values()
                if not secao_id or e.secao_id == secao_id
            ]
        itens.sort(key=lambda e: e.estudado_em, reverse=True)
        return itens

    def alternar_estudado(self, uid: str, estudado: Estudado) -> bool:
        with self._lock:
            mapa = self._estudados.setdefault(uid, {})
            if estudado.dispositivo_slug in mapa:
                mapa.pop(estudado.dispositivo_slug, None)
                return False
            copia = copy.deepcopy(estudado)
            copia.estudado_em = agora_utc_iso()
            mapa[copia.dispositivo_slug] = copia
            return True

    def listar_trilhas_edital(self, uid: str) -> list[TrilhaEdital]:
        with self._lock:
            itens = [copy.deepcopy(t) for t in self._trilhas_edital.get(uid, {}).values()]
        itens.sort(key=lambda t: t.criado_em, reverse=True)
        return itens

    def obter_trilha_edital(self, uid: str, trilha_id: str) -> TrilhaEdital | None:
        with self._lock:
            trilha = self._trilhas_edital.get(uid, {}).get(trilha_id)
            return copy.deepcopy(trilha) if trilha else None

    def salvar_trilha_edital(self, uid: str, trilha: TrilhaEdital, *, limite: int) -> TrilhaEdital:
        with self._lock:
            mapa = self._trilhas_edital.setdefault(uid, {})
            if trilha.id not in mapa and len(mapa) >= limite:
                raise LimitePlanoExcedidoError(mensagem_limite_trilhas(limite))
            copia = copy.deepcopy(trilha)
            copia.atualizado_em = agora_utc_iso()
            mapa[copia.id] = copia
            return copy.deepcopy(copia)

    def remover_trilha_edital(self, uid: str, trilha_id: str) -> None:
        with self._lock:
            self._trilhas_edital.get(uid, {}).pop(trilha_id, None)

    def listar_cadernos(self, uid: str) -> list[Caderno]:
        with self._lock:
            itens = [copy.deepcopy(c) for c in self._cadernos.get(uid, {}).values()]
        itens.sort(key=lambda c: c.atualizado_em, reverse=True)
        return itens

    def obter_caderno(self, uid: str, caderno_id: str) -> Caderno | None:
        with self._lock:
            c = self._cadernos.get(uid, {}).get(caderno_id)
            return copy.deepcopy(c) if c else None

    def criar_caderno(self, uid: str, caderno: Caderno, *, limite_cadernos: int) -> Caderno:
        with self._lock:
            mapa = self._cadernos.setdefault(uid, {})
            if caderno.id not in mapa and len(mapa) >= limite_cadernos:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite_cadernos} cadernos do plano atual atingido.'
                )
            copia = copy.deepcopy(caderno)
            copia.atualizado_em = agora_utc_iso()
            mapa[copia.id] = copia
            return copy.deepcopy(copia)

    def renomear_caderno(self, uid: str, caderno_id: str, titulo: str) -> Caderno:
        with self._lock:
            atual = self._cadernos.get(uid, {}).get(caderno_id)
            if atual is None:
                raise RecursoNaoEncontradoError('Caderno não encontrado.')
            novo = Caderno(
                id=atual.id,
                titulo=titulo,
                itens=copy.deepcopy(atual.itens),
                criado_em=atual.criado_em,
                atualizado_em=agora_utc_iso(),
            )
            self._cadernos[uid][caderno_id] = novo
            return copy.deepcopy(novo)

    def remover_caderno(self, uid: str, caderno_id: str) -> None:
        with self._lock:
            self._cadernos.get(uid, {}).pop(caderno_id, None)

    def adicionar_item_caderno(
        self, uid: str, caderno_id: str, item: ItemCaderno, *, limite_itens: int
    ) -> Caderno:
        with self._lock:
            atual = self._cadernos.get(uid, {}).get(caderno_id)
            if atual is None:
                raise RecursoNaoEncontradoError('Caderno não encontrado.')
            if any(i.dispositivo_slug == item.dispositivo_slug for i in atual.itens):
                return copy.deepcopy(atual)
            if len(atual.itens) >= limite_itens:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite_itens} dispositivos por caderno atingido.'
                )
            atual.itens.append(copy.deepcopy(item))
            atual.atualizado_em = agora_utc_iso()
            return copy.deepcopy(atual)

    def remover_item_caderno(self, uid: str, caderno_id: str, dispositivo_slug: str) -> Caderno:
        with self._lock:
            atual = self._cadernos.get(uid, {}).get(caderno_id)
            if atual is None:
                raise RecursoNaoEncontradoError('Caderno não encontrado.')
            atual.itens = [i for i in atual.itens if i.dispositivo_slug != dispositivo_slug]
            atual.atualizado_em = agora_utc_iso()
            return copy.deepcopy(atual)

    def listar_estudo_diario(
        self, uid: str, *, limite_dias: int | None = 35
    ) -> list[RegistroEstudoDiario]:
        with self._lock:
            itens = [copy.deepcopy(r) for r in self._estudo_diario.get(uid, {}).values()]
        itens.sort(key=lambda r: r.data, reverse=True)
        return itens if limite_dias is None else itens[: max(1, int(limite_dias))]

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
        with self._lock:
            mapa = self._estudo_diario.setdefault(uid, {})
            novo = somar_estudo_diario(
                mapa.get(data_iso),
                data_iso,
                segundos=max(0, int(segundos)),
                dispositivos=max(0, int(dispositivos)),
                pomodoros=max(0, int(pomodoros)),
                sessoes=max(0, int(sessoes)),
            )
            mapa[novo.data] = novo
            return copy.deepcopy(novo)

    def salvar_sessao_detalhada(self, uid: str, sessao: SessaoEstudo) -> RegistroEstudoDiario:
        """Grava a sessão e soma no dia. Repetir o mesmo id não soma de novo."""
        with self._lock:
            sessoes = self._sessoes_estudo.setdefault(uid, {})
            dias = self._estudo_diario.setdefault(uid, {})
            if sessao.id not in sessoes:
                sessoes[sessao.id] = copy.deepcopy(sessao)
                dias[sessao.data] = somar_estudo_diario(
                    dias.get(sessao.data),
                    sessao.data,
                    segundos=sessao.segundos,
                    pomodoros=sessao.pomodoros,
                    sessoes=1,
                )
            dia = sessoes[sessao.id].data
            return copy.deepcopy(dias[dia])

    def listar_sessoes_estudo(
        self, uid: str, *, desde: str = '', limite: int | None = 500
    ) -> list[SessaoEstudo]:
        with self._lock:
            itens = [
                copy.deepcopy(s)
                for s in self._sessoes_estudo.get(uid, {}).values()
                if s.data >= desde
            ]
        itens.sort(key=lambda s: (s.data, s.criado_em), reverse=True)
        return itens if limite is None else itens[:limite]

    def remover_sessao_estudo(self, uid: str, sessao_id: str) -> bool:
        with self._lock:
            sessao = self._sessoes_estudo.get(uid, {}).pop(sessao_id, None)
            if sessao is None:
                return False
            dias = self._estudo_diario.setdefault(uid, {})
            dias[sessao.data] = somar_estudo_diario(
                dias.get(sessao.data),
                sessao.data,
                segundos=-sessao.segundos,
                pomodoros=-sessao.pomodoros,
                sessoes=-1,
            )
            return True

    def obter_uso_ia(self, uid: str, competencia: str, *, limite: int) -> ResumoUsoIA:
        with self._lock:
            reg = self._uso_ia.get((uid, competencia)) or {'consumidos': 0, 'desbloqueados': []}
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=int(reg['consumidos']),
                limite=limite,
                desbloqueados_mes=list(reg['desbloqueados']),
            )

    def reservar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]:
        with self._lock:
            reg = self._uso_ia.setdefault(
                (uid, competencia),
                {'consumidos': 0, 'desbloqueados': [], 'atualizado_em': agora_utc_iso()},
            )
            if chave_julgado in reg['desbloqueados']:
                resumo = calcular_resumo_uso_ia(
                    competencia=competencia,
                    consumidos=int(reg['consumidos']),
                    limite=limite,
                    desbloqueados_mes=list(reg['desbloqueados']),
                )
                return resumo, True

            if int(reg['consumidos']) >= limite:
                raise CotaIAEsgotadaError(
                    f'Cota mensal de {limite} consultas com IA esgotada para {competencia}.'
                )
            reg['consumidos'] = int(reg['consumidos']) + 1
            reg['desbloqueados'].append(chave_julgado)
            reg['atualizado_em'] = agora_utc_iso()
            resumo = calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=int(reg['consumidos']),
                limite=limite,
                desbloqueados_mes=list(reg['desbloqueados']),
            )
            return resumo, False

    def estornar_cota_ia(
        self, uid: str, competencia: str, chave_julgado: str, *, limite: int
    ) -> ResumoUsoIA:
        with self._lock:
            reg = self._uso_ia.setdefault(
                (uid, competencia),
                {'consumidos': 0, 'desbloqueados': [], 'atualizado_em': agora_utc_iso()},
            )
            if chave_julgado in reg['desbloqueados']:
                reg['desbloqueados'].remove(chave_julgado)
                reg['consumidos'] = max(0, int(reg['consumidos']) - 1)
                reg['atualizado_em'] = agora_utc_iso()
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=int(reg['consumidos']),
                limite=limite,
                desbloqueados_mes=list(reg['desbloqueados']),
            )

    def obter_explicacao_ia_cache(self, chave_cache: str) -> ExplicacaoIACache | None:
        with self._lock:
            item = self._cache_ia.get(chave_cache)
            return copy.deepcopy(item) if item else None

    def salvar_explicacao_ia_cache(self, item: ExplicacaoIACache) -> None:
        with self._lock:
            self._cache_ia[item.chave_cache] = copy.deepcopy(item)

    def invalidar_explicacao_ia_cache(self, chave_cache: str) -> None:
        with self._lock:
            self._cache_ia.pop(chave_cache, None)

    def _garantir_metrica_ia(self, competencia: str) -> dict[str, Any]:
        return self._metricas_ia.setdefault(
            competencia,
            {
                'competencia': competencia,
                'geracoes_novas': 0,
                'geracoes_compartilhadas': 0,
                'geracoes_dedicadas': 0,
                'operacoes': {},
                'cache_hits': 0,
                'tokens_entrada_total': 0,
                'tokens_saida_total': 0,
                'erros': 0,
                'atualizado_em': agora_utc_iso(),
            },
        )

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
        with self._lock:
            m = self._garantir_metrica_ia(competencia)
            m['cache_hits'] += 1
            m['atualizado_em'] = agora_utc_iso()
            return copy.deepcopy(m)

    def obter_metricas_ia_mensal(self, competencia: str) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._garantir_metrica_ia(competencia))

    def reservar_evento_stripe(
        self,
        event_id: str,
        tipo: str,
        *,
        checkout_id: str | None = None,
        ttl_lock_segundos: int = TTL_LOCK_EVENTO_STRIPE_SEGUNDOS,
    ) -> bool:
        with self._lock:
            chave = checkout_id or event_id
            existente = self._eventos_stripe.get(chave)
            if existente and evento_stripe_bloqueado(
                existente.status, existente.recebido_em, ttl_segundos=ttl_lock_segundos
            ):
                return False
            self._eventos_stripe[chave] = EventoStripe(
                event_id=event_id,
                tipo=tipo,
                status='processando',
            )
            return True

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
        with self._lock:
            chave = checkout_id or event_id
            ev = self._eventos_stripe.get(chave)
            if ev and ev.status == 'ok':
                return
            if status == 'ok' and uid_afetado and (campos_usuario or estender_pro_dias):
                atual = self._usuarios.get(uid_afetado)
                if atual is not None:
                    copia = copy.deepcopy(atual)
                    for campo, valor in (campos_usuario or {}).items():
                        setattr(copia, campo, valor)
                    if estender_pro_dias:
                        copia.pro_ate = calcular_novo_pro_ate(copia.pro_ate, estender_pro_dias)
                    copia.atualizado_em = agora_utc_iso()
                    self._usuarios[uid_afetado] = copia
            if ev is None:
                ev = EventoStripe(event_id=event_id, tipo='desconhecido')
                self._eventos_stripe[chave] = ev
            ev.status = status
            ev.uid_afetado = uid_afetado
            ev.erro = erro
            ev.processado_em = agora_utc_iso()

    def listar_eventos_stripe(
        self, *, status: str | None = None, limite: int = 50
    ) -> list[EventoStripe]:
        with self._lock:
            itens = [
                copy.deepcopy(ev)
                for ev in self._eventos_stripe.values()
                if not status or ev.status == status
            ]
        itens.sort(key=lambda ev: ev.recebido_em, reverse=True)
        return itens[:limite]

    def salvar_org_b2b(self, org: OrgB2B) -> OrgB2B:
        with self._lock:
            copia = copy.deepcopy(org)
            self._orgs_b2b[copia.org_id] = copia
            return copy.deepcopy(copia)

    def obter_org_b2b(self, org_id: str) -> OrgB2B | None:
        with self._lock:
            org = self._orgs_b2b.get(org_id)
            return copy.deepcopy(org) if org else None

    def listar_orgs_b2b(self) -> list[OrgB2B]:
        with self._lock:
            itens = [copy.deepcopy(o) for o in self._orgs_b2b.values()]
        itens.sort(key=lambda o: o.criado_em, reverse=True)
        return itens

    def registrar_auditoria_admin(self, registro: RegistroAuditoriaAdmin) -> None:
        with self._lock:
            self._auditoria.append(copy.deepcopy(registro))

    def listar_auditoria_admin(self, *, limite: int = 50) -> list[RegistroAuditoriaAdmin]:
        with self._lock:
            itens = [copy.deepcopy(r) for r in self._auditoria]
        itens.sort(key=lambda r: r.realizada_em, reverse=True)
        return itens[:limite]

    def obter_uso_ia_tipo(
        self, uid: str, competencia: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA:
        with self._lock:
            reg = self._uso_ia_tipos.get((uid, competencia, tipo)) or {}
            consumidos = int(reg.get('consumidos') or 0)
            desbloqueados = list(reg.get('desbloqueados') or [])
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=consumidos,
                limite=limite,
                desbloqueados_mes=desbloqueados,
            )

    def reservar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> tuple[ResumoUsoIA, bool]:
        with self._lock:
            reg = self._uso_ia_tipos.setdefault(
                (uid, competencia, tipo),
                {'consumidos': 0, 'desbloqueados': [], 'atualizado_em': agora_utc_iso()},
            )
            if chave_item in reg['desbloqueados']:
                resumo = calcular_resumo_uso_ia(
                    competencia=competencia,
                    consumidos=int(reg['consumidos']),
                    limite=limite,
                    desbloqueados_mes=list(reg['desbloqueados']),
                )
                return resumo, True
            if int(reg['consumidos']) >= limite:
                raise CotaIAEsgotadaError(
                    f'Cota mensal de {limite} usos de IA ({tipo}) esgotada para {competencia}.'
                )
            reg['consumidos'] = int(reg['consumidos']) + 1
            reg['desbloqueados'].append(chave_item)
            reg['atualizado_em'] = agora_utc_iso()
            resumo = calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=int(reg['consumidos']),
                limite=limite,
                desbloqueados_mes=list(reg['desbloqueados']),
            )
            return resumo, False

    def estornar_cota_ia_tipo(
        self, uid: str, competencia: str, chave_item: str, tipo: str, *, limite: int
    ) -> ResumoUsoIA:
        with self._lock:
            reg = self._uso_ia_tipos.setdefault(
                (uid, competencia, tipo),
                {'consumidos': 0, 'desbloqueados': [], 'atualizado_em': agora_utc_iso()},
            )
            if chave_item in reg['desbloqueados']:
                reg['desbloqueados'].remove(chave_item)
                reg['consumidos'] = max(0, int(reg['consumidos']) - 1)
                reg['atualizado_em'] = agora_utc_iso()
            return calcular_resumo_uso_ia(
                competencia=competencia,
                consumidos=int(reg['consumidos']),
                limite=limite,
                desbloqueados_mes=list(reg['desbloqueados']),
            )

    def obter_cache_ia_generico(self, colecao: str, chave_cache: str) -> CacheGenericoIA | None:
        with self._lock:
            item = self._cache_ia_generico.get((colecao, chave_cache))
            return copy.deepcopy(item) if item else None

    def listar_resumo_cache_ia(self, colecao: str) -> list[tuple[str, str, str]]:
        """Chave, hash da fonte e versão do template de cada item, sem o conteúdo."""
        with self._lock:
            return [
                (chave, item.hash_fonte, item.versao_template)
                for (nome, chave), item in self._cache_ia_generico.items()
                if nome == colecao
            ]

    def salvar_cache_ia_generico(self, colecao: str, item: CacheGenericoIA) -> None:
        with self._lock:
            self._cache_ia_generico[(colecao, item.chave_cache)] = copy.deepcopy(item)

    def invalidar_cache_ia_generico(self, colecao: str, chave_cache: str) -> None:
        with self._lock:
            self._cache_ia_generico.pop((colecao, chave_cache), None)

    def listar_erros_treino(self, uid: str) -> list[ErroTreino]:
        with self._lock:
            itens = list(self._erros_treino.get(uid, {}).values())
            itens.sort(key=lambda e: e.criado_em, reverse=True)
            return [copy.deepcopy(i) for i in itens]

    def salvar_erro_treino(self, uid: str, erro: ErroTreino) -> ErroTreino:
        with self._lock:
            mapa = self._erros_treino.setdefault(uid, {})
            return copy.deepcopy(mapa.setdefault(erro.id, copy.deepcopy(erro)))

    def atualizar_status_erro_treino(self, uid: str, erro_id: str, status: str) -> ErroTreino:
        return self.atualizar_erro_treino(uid, erro_id, {'status': status})

    def atualizar_erro_treino(
        self, uid: str, erro_id: str, alteracoes: dict[str, Any]
    ) -> ErroTreino:
        with self._lock:
            mapa = self._erros_treino.get(uid, {})
            atual = mapa.get(erro_id)
            if atual is None:
                raise RecursoNaoEncontradoError('Registro de erro não encontrado.')
            novo = aplicar_alteracoes_erro(atual, alteracoes)
            mapa[erro_id] = copy.deepcopy(novo)
            return novo

    def listar_tentativas_questoes(self, uid: str) -> list[TentativaQuestao]:
        with self._lock:
            itens = list(self._tentativas_questoes.get(uid, {}).values())
            itens.sort(key=lambda t: t.ultima_em, reverse=True)
            return [copy.deepcopy(i) for i in itens]

    def registrar_tentativa_questao(
        self, uid: str, tentativa: TentativaQuestao
    ) -> TentativaQuestao:
        with self._lock:
            mapa = self._tentativas_questoes.setdefault(uid, {})
            anterior = mapa.get(tentativa.questao_hash)
            consolidada = acumular_tentativa_questao(anterior, tentativa)
            mapa[consolidada.questao_hash] = copy.deepcopy(consolidada)
            return copy.deepcopy(consolidada)

    def resumir_fila_revisao(self, uid: str, hoje_iso: str) -> dict[str, int]:
        with self._lock:
            cards = self._flashcards.get(uid, {}).values()
            erros = self._erros_treino.get(uid, {}).values()
            return {
                'flashcards': sum(1 for c in cards if c.proxima_revisao_em <= hoje_iso),
                'erros': sum(1 for e in erros if e.devido_em(hoje_iso)),
                'lacunas': sum(
                    1
                    for r in self._lacunas.get(uid, {}).values()
                    if r.proxima_revisao_em <= hoje_iso
                ),
            }

    def listar_revisoes_lacunas(self, uid: str, *, ate: str | None = None) -> list[RevisaoLacunas]:
        with self._lock:
            itens = [
                copy.deepcopy(r)
                for r in self._lacunas.get(uid, {}).values()
                if ate is None or r.proxima_revisao_em <= ate
            ]
        return sorted(itens, key=lambda r: (r.proxima_revisao_em, r.criado_em))

    def obter_revisao_lacunas(self, uid: str, slug: str) -> RevisaoLacunas | None:
        with self._lock:
            return copy.deepcopy(self._lacunas.get(uid, {}).get(slug))

    def salvar_revisao_lacunas(self, uid: str, revisao: RevisaoLacunas) -> RevisaoLacunas:
        with self._lock:
            self._lacunas.setdefault(uid, {})[revisao.dispositivo_slug] = copy.deepcopy(revisao)
        return revisao

    def remover_revisao_lacunas(self, uid: str, slug: str) -> None:
        with self._lock:
            self._lacunas.get(uid, {}).pop(slug, None)

    def registrar_reporte_questao(self, reporte: ReporteQuestaoIA) -> ReporteQuestaoIA:
        with self._lock:
            self._reportes_questoes[reporte.id] = copy.deepcopy(reporte)
            return copy.deepcopy(reporte)

    def listar_reportes_questoes(self, *, limite: int = 50) -> list[ReporteQuestaoIA]:
        with self._lock:
            itens = list(self._reportes_questoes.values())
            itens.sort(key=lambda r: (r.status != 'aberto', r.criado_em), reverse=False)
            abertos = sorted(
                [r for r in itens if r.status == 'aberto'], key=lambda r: r.criado_em, reverse=True
            )
            resolvidos = sorted(
                [r for r in itens if r.status != 'aberto'], key=lambda r: r.criado_em, reverse=True
            )
            return [copy.deepcopy(r) for r in [*abertos, *resolvidos][: max(1, limite)]]

    def resolver_reporte_questao(self, reporte_id: str) -> None:
        with self._lock:
            rep = self._reportes_questoes.get(reporte_id)
            if rep is not None:
                rep.status = 'resolvido'

    def listar_flashcards(
        self, uid: str, *, caderno_id: str | None = None
    ) -> list[FlashcardEstudo]:
        with self._lock:
            itens = list(self._flashcards.get(uid, {}).values())
            if caderno_id:
                itens = [c for c in itens if c.caderno_id == caderno_id]
            itens.sort(key=lambda c: (c.proxima_revisao_em, c.criado_em))
            return [copy.deepcopy(c) for c in itens]

    def obter_flashcard(self, uid: str, card_id: str) -> FlashcardEstudo | None:
        with self._lock:
            card = self._flashcards.get(uid, {}).get(card_id)
            return copy.deepcopy(card) if card else None

    def salvar_flashcards(
        self, uid: str, cards: list[FlashcardEstudo], *, limite_ativos: int | None
    ) -> list[FlashcardEstudo]:
        with self._lock:
            mapa = self._flashcards.setdefault(uid, {})
            novos = [c for c in cards if c.id not in mapa]
            if limite_ativos is not None and len(mapa) + len(novos) > limite_ativos:
                raise LimitePlanoExcedidoError(
                    f'Limite de {limite_ativos} flashcards ativos do plano gratuito atingido.'
                )
            salvos: list[FlashcardEstudo] = []
            for c in cards:
                mapa[c.id] = copy.deepcopy(c)
                salvos.append(copy.deepcopy(c))
            return salvos

    def atualizar_flashcard(self, uid: str, card: FlashcardEstudo) -> FlashcardEstudo:
        with self._lock:
            mapa = self._flashcards.get(uid, {})
            if card.id not in mapa:
                raise RecursoNaoEncontradoError('Flashcard não encontrado.')
            mapa[card.id] = copy.deepcopy(card)
            return copy.deepcopy(card)

    def remover_flashcard(self, uid: str, card_id: str) -> None:
        with self._lock:
            self._flashcards.get(uid, {}).pop(card_id, None)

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
        with self._lock:
            m = self._garantir_metrica_ia(competencia)
            atual = int(m.get(campo) or 0)
            if atual >= limite_global:
                raise CircuitBreakerIAError(
                    f'Teto mensal global de {limite_global} gerações ({categoria}) de IA atingido.'
                )
            m[campo] = atual + 1
            m['geracoes_novas'] = int(m.get('geracoes_novas') or 0) + 1
            ops = m.setdefault('operacoes', {})
            ops[operacao] = int(ops.get(operacao) or 0) + 1
            m['tokens_entrada_total'] += max(0, int(tokens_entrada))
            m['tokens_saida_total'] += max(0, int(tokens_saida))
            m['atualizado_em'] = agora_utc_iso()
            return copy.deepcopy(m)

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
        with self._lock:
            m = self._garantir_metrica_ia(competencia)
            deltas = incrementos_geracao_ia(tokens_entrada, tokens_saida, falhou)
            for k, delta in deltas.items():
                m[k] = max(0, int(m.get(k) or 0) + delta)
            if deltas.get('geracoes_novas') == -1:
                m[campo] = max(0, int(m.get(campo) or 0) - 1)
            m['atualizado_em'] = agora_utc_iso()

    def obter_sessao_tutor(self, uid: str, sessao_id: str) -> SessaoTutorIA | None:
        with self._lock:
            s = self._sessoes_tutor.get(uid, {}).get(sessao_id)
            return copy.deepcopy(s) if s else None

    def listar_sessoes_tutor(self, uid: str, *, limite: int | None = 30) -> list[SessaoTutorIA]:
        with self._lock:
            itens = list(self._sessoes_tutor.get(uid, {}).values())
        itens.sort(key=lambda s: s.atualizado_em, reverse=True)
        return copy.deepcopy(itens if limite is None else itens[: max(1, limite)])

    def salvar_sessao_tutor(self, uid: str, sessao: SessaoTutorIA) -> SessaoTutorIA:
        with self._lock:
            copia = copy.deepcopy(sessao)
            copia.atualizado_em = agora_utc_iso()
            self._sessoes_tutor.setdefault(uid, {})[copia.id] = copia
            return copy.deepcopy(copia)

    def obter_discursiva(self, uid: str, disc_id: str) -> DiscursivaEstudo | None:
        with self._lock:
            d = self._discursivas.get(uid, {}).get(disc_id)
            return copy.deepcopy(d) if d else None

    def listar_discursivas(self, uid: str, *, limite: int | None = 30) -> list[DiscursivaEstudo]:
        with self._lock:
            itens = list(self._discursivas.get(uid, {}).values())
        itens.sort(key=lambda d: d.criado_em, reverse=True)
        return copy.deepcopy(itens if limite is None else itens[: max(1, limite)])

    def salvar_discursiva(self, uid: str, disc: DiscursivaEstudo) -> DiscursivaEstudo:
        with self._lock:
            copia = copy.deepcopy(disc)
            self._discursivas.setdefault(uid, {})[copia.id] = copia
            return copy.deepcopy(copia)

    def reservar_correcao(self, uid: str, disc_id: str, token: str) -> None:
        with self._lock:
            reservas = self._reservas_correcao.setdefault(uid, {})
            disc = self._discursivas.get(uid, {}).get(disc_id)
            reservas[disc_id] = nova_reserva_correcao(
                disc.status if disc else '', reservas.get(disc_id), token
            )

    def finalizar_correcao(
        self, uid: str, disc_id: str, token: str, disc: DiscursivaEstudo | None
    ) -> None:
        with self._lock:
            reservas = self._reservas_correcao.get(uid, {})
            if reservas.get(disc_id, {}).get('token') != token:
                raise ConflitoCorrecaoError('A reserva de correção expirou.')
            if disc is not None:
                self._discursivas[uid][disc_id] = copy.deepcopy(disc)
            del reservas[disc_id]
