"""Contrato do repositório de contas/SaaS e implementação em memória para testes CI."""

from __future__ import annotations

import copy
import datetime as dt
import threading
from typing import Any, Protocol

from .modelos import (
    Alerta,
    EventoStripe,
    ExplicacaoIACache,
    Favorito,
    Nota,
    OrgB2B,
    RegistroAuditoriaAdmin,
    ResumoUsoIA,
    Usuario,
    agora_utc_iso,
    calcular_resumo_uso_ia,
    parse_iso_utc,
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


class LimitePlanoExcedidoError(ContasError):
    """Operação excede o limite permitido pelo plano atual do usuário."""


class CotaIAEsgotadaError(ContasError):
    """Usuário atingiu o teto mensal de consultas de IA."""


class CircuitBreakerIAError(ContasError):
    """Teto mensal global de gerações inéditas na Vertex AI foi atingido."""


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


class RepositorioMemoria:
    """Implementação thread-safe em memória para testes unitários determinísticos (sem rede)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usuarios: dict[str, Usuario] = {}
        self._favoritos: dict[str, dict[str, Favorito]] = {}
        self._notas: dict[str, dict[str, Nota]] = {}
        self._alertas: dict[str, dict[str, Alerta]] = {}
        self._uso_ia: dict[tuple[str, str], dict[str, Any]] = {}
        self._cache_ia: dict[str, ExplicacaoIACache] = {}
        self._metricas_ia: dict[str, dict[str, Any]] = {}
        self._eventos_stripe: dict[str, EventoStripe] = {}
        self._orgs_b2b: dict[str, OrgB2B] = {}
        self._auditoria: list[RegistroAuditoriaAdmin] = []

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
                'cache_hits': 0,
                'tokens_entrada_total': 0,
                'tokens_saida_total': 0,
                'erros': 0,
                'atualizado_em': agora_utc_iso(),
            },
        )

    def registrar_geracao_ia_global(
        self,
        competencia: str,
        *,
        limite_global: int,
        tokens_entrada: int,
        tokens_saida: int,
    ) -> dict[str, Any]:
        with self._lock:
            m = self._garantir_metrica_ia(competencia)
            if int(m['geracoes_novas']) >= limite_global:
                raise CircuitBreakerIAError(
                    f'Teto mensal global de {limite_global} gerações inéditas de IA atingido.'
                )
            m['geracoes_novas'] += 1
            m['tokens_entrada_total'] += max(0, int(tokens_entrada))
            m['tokens_saida_total'] += max(0, int(tokens_saida))
            m['atualizado_em'] = agora_utc_iso()
            return copy.deepcopy(m)

    def concluir_geracao_ia_global(
        self,
        competencia: str,
        *,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        falhou: bool = False,
    ) -> None:
        with self._lock:
            m = self._garantir_metrica_ia(competencia)
            deltas = incrementos_geracao_ia(tokens_entrada, tokens_saida, falhou)
            for campo, delta in deltas.items():
                m[campo] += delta
            m['atualizado_em'] = agora_utc_iso()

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
