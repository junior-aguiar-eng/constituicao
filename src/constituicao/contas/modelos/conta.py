"""Modelos de conta, direitos por plano, cotas de IA, B2B, billing e auditoria."""

from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Any

from .constantes import (
    COR_MARCACAO_PADRAO,
    CORES_MARCACAO_VALIDAS,
    COTA_BUSCA_SEMANTICA_GRATUITO_PADRAO,
    COTA_BUSCA_SEMANTICA_PRO_PADRAO,
    COTA_DISCURSIVA_PRO_PLUS_PADRAO,
    COTA_FLASHCARDS_B2B_PADRAO,
    COTA_FLASHCARDS_GRATUITO_PADRAO,
    COTA_FLASHCARDS_PRO_PADRAO,
    COTA_IA_B2B_PADRAO,
    COTA_IA_GRATUITO_PADRAO,
    COTA_IA_PRO_PADRAO,
    COTA_PANORAMA_B2B_PADRAO,
    COTA_PANORAMA_GRATUITO_PADRAO,
    COTA_PANORAMA_PRO_PADRAO,
    COTA_TREINO_B2B_PADRAO,
    COTA_TREINO_GRATUITO_PADRAO,
    COTA_TREINO_PRO_PADRAO,
    COTA_TUTOR_PRO_PLUS_PADRAO,
    LIMITE_ALERTAS_PRO,
    LIMITE_CADERNOS_GRATUITO,
    LIMITE_CADERNOS_PRO,
    LIMITE_FAVORITOS_GRATUITO,
    LIMITE_FLASHCARDS_ATIVOS_GRATUITO,
    LIMITE_ITENS_CADERNO_GRATUITO,
    LIMITE_ITENS_CADERNO_PRO,
    LIMITE_MARCACOES_GRATUITO,
    LIMITE_TRILHAS_EDITAL_GRATUITO,
    LIMITE_TRILHAS_EDITAL_PRO,
    PAPEIS_VALIDOS,
    PLANOS_PRO_PLUS,
    PLANOS_VALIDOS,
    STATUS_ASSINATURA_VALIDOS,
    agora_utc_iso,
    competencia_utc,
    parse_iso_utc,
    proximo_reset_utc,
)


@dataclasses.dataclass(slots=True)
class Usuario:
    """Conta de usuário persistida exclusivamente no Cloud Firestore (`usuarios/{uid}`)."""

    uid: str
    email: str
    nome: str = ''
    papel: str = 'leitor'
    plano: str = 'gratuito'
    status_assinatura: str = 'inativo'
    pro_ate: str | None = None
    carencia_ate: str | None = None
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    org_id: str | None = None
    termos_aceitos_em: str | None = None
    lgpd_radar_optin: bool = False
    cota_ia_extra: int = 0
    cota_ia_extra_competencia: str | None = None
    meta_diaria_minutos: int = 30
    meta_diaria_dispositivos: int = 3
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.uid = self.uid.strip()
        self.email = self.email.strip().lower()
        self.nome = self.nome.strip()[:120]
        self.meta_diaria_minutos = max(5, min(480, int(self.meta_diaria_minutos or 30)))
        self.meta_diaria_dispositivos = max(1, min(100, int(self.meta_diaria_dispositivos or 3)))
        if self.papel not in PAPEIS_VALIDOS:
            raise ValueError(f"Papel inválido: '{self.papel}'.")
        if self.plano not in PLANOS_VALIDOS:
            raise ValueError(f"Plano inválido: '{self.plano}'.")
        if self.status_assinatura not in STATUS_ASSINATURA_VALIDOS:
            raise ValueError(f"Status de assinatura inválido: '{self.status_assinatura}'.")

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Usuario:
        return cls(
            uid=str(dados['uid']),
            email=str(dados['email']),
            nome=str(dados.get('nome') or ''),
            papel=str(dados.get('papel') or 'leitor'),
            plano=str(dados.get('plano') or 'gratuito'),
            status_assinatura=str(dados.get('status_assinatura') or 'inativo'),
            pro_ate=dados.get('pro_ate'),
            carencia_ate=dados.get('carencia_ate'),
            stripe_customer_id=dados.get('stripe_customer_id'),
            stripe_subscription_id=dados.get('stripe_subscription_id'),
            org_id=dados.get('org_id'),
            termos_aceitos_em=dados.get('termos_aceitos_em'),
            lgpd_radar_optin=bool(dados.get('lgpd_radar_optin', False)),
            cota_ia_extra=max(0, int(dados.get('cota_ia_extra') or 0)),
            cota_ia_extra_competencia=dados.get('cota_ia_extra_competencia'),
            meta_diaria_minutos=int(dados.get('meta_diaria_minutos') or 30),
            meta_diaria_dispositivos=int(dados.get('meta_diaria_dispositivos') or 3),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True, frozen=True)
class DireitosPlano:
    """Entitlements efetivos calculados de forma pura a partir de um `Usuario`."""

    eh_pro: bool
    em_carencia: bool
    limite_favoritos: int | None
    pode_notas: bool
    limite_alertas: int
    pode_filtros_avancados: bool
    pode_exportar_dossie: bool
    cota_ia_mensal: int
    limite_marcacoes: int | None = LIMITE_MARCACOES_GRATUITO
    cores_marcacao_permitidas: tuple[str, ...] = (COR_MARCACAO_PADRAO,)
    limite_cadernos: int = LIMITE_CADERNOS_GRATUITO
    limite_itens_caderno: int = LIMITE_ITENS_CADERNO_GRATUITO
    pode_clonar_trilhas: bool = False
    limite_trilhas_edital: int = LIMITE_TRILHAS_EDITAL_GRATUITO
    cota_treino_mensal: int = COTA_TREINO_GRATUITO_PADRAO
    cota_panorama_mensal: int = COTA_PANORAMA_GRATUITO_PADRAO
    cota_flashcards_mensal: int = COTA_FLASHCARDS_GRATUITO_PADRAO
    limite_flashcards_ativos: int | None = LIMITE_FLASHCARDS_ATIVOS_GRATUITO
    cota_busca_semantica_mensal: int = COTA_BUSCA_SEMANTICA_GRATUITO_PADRAO
    pode_exportar_anki: bool = False
    eh_pro_plus: bool = False
    cota_tutor_mensal: int = 0
    cota_discursiva_mensal: int = 0

    def to_dict(self) -> dict[str, Any]:
        dados = dataclasses.asdict(self)
        dados['cores_marcacao_permitidas'] = list(self.cores_marcacao_permitidas)
        return dados


def calcular_direitos_plano(
    usuario: Usuario,
    *,
    agora: dt.datetime | None = None,
    cota_gratuito: int = COTA_IA_GRATUITO_PADRAO,
    cota_pro: int = COTA_IA_PRO_PADRAO,
    cota_b2b: int = COTA_IA_B2B_PADRAO,
) -> DireitosPlano:
    """Calcula de forma determinística os direitos de acesso do usuário."""
    ref = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
    pro_ate = parse_iso_utc(usuario.pro_ate)
    carencia_ate = parse_iso_utc(usuario.carencia_ate)

    eh_plano_pago = usuario.plano != 'gratuito'
    vigente_normal = (
        eh_plano_pago
        and usuario.status_assinatura in {'ativo', 'cortesia', 'cancelado'}
        and (pro_ate is None or pro_ate > ref)
        and (usuario.status_assinatura != 'cancelado' or (pro_ate is not None and pro_ate > ref))
    )
    em_carencia = (
        eh_plano_pago
        and usuario.status_assinatura == 'em_atraso'
        and carencia_ate is not None
        and carencia_ate > ref
    )
    eh_owner = usuario.papel == 'owner'
    eh_pro = bool(eh_owner or vigente_normal or em_carencia)

    extra_ia = (
        max(0, int(usuario.cota_ia_extra))
        if usuario.cota_ia_extra > 0 and usuario.cota_ia_extra_competencia == competencia_utc(ref)
        else 0
    )

    eh_pro_plus = bool(eh_owner or (eh_pro and usuario.plano in PLANOS_PRO_PLUS))

    if eh_pro:
        cota = (cota_b2b if usuario.plano == 'b2b' else cota_pro) + extra_ia
        return DireitosPlano(
            eh_pro=True,
            em_carencia=em_carencia,
            limite_favoritos=None,
            pode_notas=True,
            limite_alertas=LIMITE_ALERTAS_PRO,
            pode_filtros_avancados=True,
            pode_exportar_dossie=True,
            cota_ia_mensal=cota,
            limite_marcacoes=None,
            cores_marcacao_permitidas=CORES_MARCACAO_VALIDAS,
            limite_cadernos=LIMITE_CADERNOS_PRO,
            limite_itens_caderno=LIMITE_ITENS_CADERNO_PRO,
            pode_clonar_trilhas=True,
            limite_trilhas_edital=LIMITE_TRILHAS_EDITAL_PRO,
            cota_treino_mensal=(
                COTA_TREINO_B2B_PADRAO if usuario.plano == 'b2b' else COTA_TREINO_PRO_PADRAO
            ),
            cota_panorama_mensal=(
                COTA_PANORAMA_B2B_PADRAO if usuario.plano == 'b2b' else COTA_PANORAMA_PRO_PADRAO
            ),
            cota_flashcards_mensal=(
                COTA_FLASHCARDS_B2B_PADRAO if usuario.plano == 'b2b' else COTA_FLASHCARDS_PRO_PADRAO
            ),
            limite_flashcards_ativos=None,
            cota_busca_semantica_mensal=COTA_BUSCA_SEMANTICA_PRO_PADRAO,
            pode_exportar_anki=True,
            eh_pro_plus=eh_pro_plus,
            cota_tutor_mensal=COTA_TUTOR_PRO_PLUS_PADRAO if eh_pro_plus else 0,
            cota_discursiva_mensal=COTA_DISCURSIVA_PRO_PLUS_PADRAO if eh_pro_plus else 0,
        )

    return DireitosPlano(
        eh_pro=False,
        em_carencia=False,
        limite_favoritos=LIMITE_FAVORITOS_GRATUITO,
        pode_notas=False,
        limite_alertas=0,
        pode_filtros_avancados=False,
        pode_exportar_dossie=False,
        cota_ia_mensal=cota_gratuito + extra_ia,
        limite_marcacoes=LIMITE_MARCACOES_GRATUITO,
        cores_marcacao_permitidas=(COR_MARCACAO_PADRAO,),
        limite_cadernos=LIMITE_CADERNOS_GRATUITO,
        limite_itens_caderno=LIMITE_ITENS_CADERNO_GRATUITO,
        pode_clonar_trilhas=False,
        limite_trilhas_edital=LIMITE_TRILHAS_EDITAL_GRATUITO,
        cota_treino_mensal=COTA_TREINO_GRATUITO_PADRAO,
        cota_panorama_mensal=COTA_PANORAMA_GRATUITO_PADRAO,
        cota_flashcards_mensal=COTA_FLASHCARDS_GRATUITO_PADRAO,
        limite_flashcards_ativos=LIMITE_FLASHCARDS_ATIVOS_GRATUITO,
        cota_busca_semantica_mensal=COTA_BUSCA_SEMANTICA_GRATUITO_PADRAO,
        pode_exportar_anki=False,
    )


@dataclasses.dataclass(slots=True, frozen=True)
class ResumoUsoIA:
    """Resumo transparente de consumo, saldo e data de reset da cota de IA."""

    competencia: str
    consumidos: int
    limite: int
    restantes: int
    percentual_uso: int
    reseta_em: str
    reseta_em_br: str
    desbloqueados_mes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def calcular_resumo_uso_ia(
    *,
    competencia: str,
    consumidos: int,
    limite: int,
    desbloqueados_mes: list[str],
) -> ResumoUsoIA:
    """Constrói o contrato JSON padronizado de `uso_ia` (saldo, % e data de reset)."""
    limite_ef = max(0, int(limite))
    consumidos_ef = max(0, int(consumidos))
    restantes = max(0, limite_ef - consumidos_ef)
    percentual = min(100, round((consumidos_ef / limite_ef) * 100)) if limite_ef > 0 else 100
    reseta_em, reseta_em_br = proximo_reset_utc(competencia)
    return ResumoUsoIA(
        competencia=competencia,
        consumidos=consumidos_ef,
        limite=limite_ef,
        restantes=restantes,
        percentual_uso=percentual,
        reseta_em=reseta_em,
        reseta_em_br=reseta_em_br,
        desbloqueados_mes=list(desbloqueados_mes),
    )


@dataclasses.dataclass(slots=True)
class OrgB2B:
    org_id: str
    nome: str
    dominio_email: str
    limite_assentos: int
    assentos_usados: int = 0
    cnpj: str = ''
    status: str = 'ativo'
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    vigencia_ate: str | None = None
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> OrgB2B:
        return cls(
            org_id=str(dados['org_id']),
            nome=str(dados['nome']),
            dominio_email=str(dados['dominio_email']).strip().lower(),
            limite_assentos=int(dados['limite_assentos']),
            assentos_usados=int(dados.get('assentos_usados') or 0),
            cnpj=str(dados.get('cnpj') or ''),
            status=str(dados.get('status') or 'ativo'),
            stripe_customer_id=dados.get('stripe_customer_id'),
            stripe_subscription_id=dados.get('stripe_subscription_id'),
            vigencia_ate=dados.get('vigencia_ate'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class EventoStripe:
    event_id: str
    tipo: str
    status: str = 'processando'
    uid_afetado: str | None = None
    recebido_em: str = dataclasses.field(default_factory=agora_utc_iso)
    processado_em: str | None = None
    erro: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> EventoStripe:
        return cls(
            event_id=str(dados['event_id']),
            tipo=str(dados['tipo']),
            status=str(dados.get('status') or 'processando'),
            uid_afetado=dados.get('uid_afetado'),
            recebido_em=str(dados.get('recebido_em') or agora_utc_iso()),
            processado_em=dados.get('processado_em'),
            erro=dados.get('erro'),
        )


@dataclasses.dataclass(slots=True)
class RegistroAuditoriaAdmin:
    log_id: str
    ator_uid: str
    ator_email: str
    acao: str
    alvo_uid: str
    motivo: str
    antes: dict[str, Any]
    depois: dict[str, Any]
    realizada_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> RegistroAuditoriaAdmin:
        return cls(
            log_id=str(dados['log_id']),
            ator_uid=str(dados['ator_uid']),
            ator_email=str(dados['ator_email']),
            acao=str(dados['acao']),
            alvo_uid=str(dados['alvo_uid']),
            motivo=str(dados['motivo']),
            antes=dict(dados.get('antes') or {}),
            depois=dict(dados.get('depois') or {}),
            realizada_em=str(dados.get('realizada_em') or agora_utc_iso()),
        )
