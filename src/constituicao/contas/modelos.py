"""Modelos de domínio, cálculo de direitos por plano e resumo de uso de IA (Etapa S0)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
from typing import Any

PAPEIS_VALIDOS: frozenset[str] = frozenset({'leitor', 'editor', 'owner'})
PLANOS_VALIDOS: frozenset[str] = frozenset(
    {'gratuito', 'pro_mensal', 'pro_anual', 'pro_pix_anual', 'b2b'}
)
STATUS_ASSINATURA_VALIDOS: frozenset[str] = frozenset(
    {'inativo', 'ativo', 'em_atraso', 'cancelado', 'cortesia'}
)
TIPOS_ALERTA_VALIDOS: frozenset[str] = frozenset({'dispositivo', 'secao', 'termo'})

LIMITE_FAVORITOS_GRATUITO = 10
LIMITE_ALERTAS_PRO = 50
LIMITE_CARACTERES_NOTA = 10_000
LIMITE_ETIQUETAS_FAVORITO = 5

COTA_IA_GRATUITO_PADRAO = 5
COTA_IA_PRO_PADRAO = 150
COTA_IA_B2B_PADRAO = 300

RE_COMPETENCIA = re.compile(r'^(\d{4})-(0[1-9]|1[0-2])$')


def agora_utc_iso() -> str:
    """Retorna timestamp UTC atual em formato ISO-8601 com sufixo Z."""
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def parse_iso_utc(valor: str | None) -> dt.datetime | None:
    """Converte string ISO-8601 para datetime timezone-aware em UTC."""
    if not valor:
        return None
    limpo = valor.strip()
    if limpo.endswith('Z'):
        limpo = limpo[:-1] + '+00:00'
    parsed = dt.datetime.fromisoformat(limpo)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.UTC)
    return parsed.astimezone(dt.UTC)


def competencia_utc(agora: dt.datetime | None = None) -> str:
    """Retorna competência mensal UTC (`YYYY-MM`) para contabilização de cota de IA."""
    ref = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
    return f'{ref.year:04d}-{ref.month:02d}'


def proximo_reset_utc(competencia: str) -> tuple[str, str]:
    """Calcula a data exata do próximo reset mensal (`iso_utc`, `dd/mm/aaaa`)."""
    m = RE_COMPETENCIA.match(competencia.strip())
    if not m:
        raise ValueError(f"Competência inválida: '{competencia}'. Esperado YYYY-MM.")
    ano = int(m.group(1))
    mes = int(m.group(2))
    prox_ano = ano + 1 if mes == 12 else ano
    prox_mes = 1 if mes == 12 else mes + 1
    iso = f'{prox_ano:04d}-{prox_mes:02d}-01T00:00:00Z'
    br = f'01/{prox_mes:02d}/{prox_ano:04d}'
    return iso, br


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
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.uid = self.uid.strip()
        self.email = self.email.strip().lower()
        self.nome = self.nome.strip()[:120]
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

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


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
class Favorito:
    dispositivo_slug: str
    dispositivo_id: str
    rotulo_completo: str
    secao_id: str
    etiquetas: list[str] = dataclasses.field(default_factory=list)
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.etiquetas = [e.strip()[:40] for e in self.etiquetas if e.strip()][
            :LIMITE_ETIQUETAS_FAVORITO
        ]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Favorito:
        return cls(
            dispositivo_slug=str(dados['dispositivo_slug']),
            dispositivo_id=str(dados['dispositivo_id']),
            rotulo_completo=str(dados['rotulo_completo']),
            secao_id=str(dados['secao_id']),
            etiquetas=list(dados.get('etiquetas') or []),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class Nota:
    dispositivo_slug: str
    rotulo_completo: str
    conteudo_md: str
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.dispositivo_slug = self.dispositivo_slug.strip()
        if len(self.conteudo_md) > LIMITE_CARACTERES_NOTA:
            raise ValueError(f'Nota excede o limite de {LIMITE_CARACTERES_NOTA} caracteres.')

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Nota:
        return cls(
            dispositivo_slug=str(dados['dispositivo_slug']),
            rotulo_completo=str(dados['rotulo_completo']),
            conteudo_md=str(dados.get('conteudo_md') or ''),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class Alerta:
    alerta_id: str
    tipo: str
    alvo: str
    rotulo: str
    ativo: bool = True
    ultimo_envio_em: str | None = None
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_ALERTA_VALIDOS:
            raise ValueError(f"Tipo de alerta inválido: '{self.tipo}'.")
        self.alvo = self.alvo.strip()
        self.rotulo = self.rotulo.strip()[:120]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Alerta:
        return cls(
            alerta_id=str(dados['alerta_id']),
            tipo=str(dados['tipo']),
            alvo=str(dados['alvo']),
            rotulo=str(dados['rotulo']),
            ativo=bool(dados.get('ativo', True)),
            ultimo_envio_em=dados.get('ultimo_envio_em'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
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


@dataclasses.dataclass(slots=True)
class ExplicacaoIACache:
    chave_cache: str
    dispositivo_id: str
    julgado_id: str
    versao_template: str
    modelo: str
    hash_fonte: str
    conteudo: dict[str, Any]
    tokens_entrada: int = 0
    tokens_saida: int = 0
    gerado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ExplicacaoIACache:
        return cls(
            chave_cache=str(dados['chave_cache']),
            dispositivo_id=str(dados['dispositivo_id']),
            julgado_id=str(dados['julgado_id']),
            versao_template=str(dados.get('versao_template') or 'v1'),
            modelo=str(dados['modelo']),
            hash_fonte=str(dados['hash_fonte']),
            conteudo=dict(dados.get('conteudo') or {}),
            tokens_entrada=int(dados.get('tokens_entrada') or 0),
            tokens_saida=int(dados.get('tokens_saida') or 0),
            gerado_em=str(dados.get('gerado_em') or agora_utc_iso()),
        )
