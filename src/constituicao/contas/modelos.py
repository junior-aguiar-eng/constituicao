"""Modelos de domínio, cálculo de direitos por plano e resumo de uso de IA (Etapa S0)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
from typing import Any

PAPEIS_VALIDOS: frozenset[str] = frozenset({'leitor', 'editor', 'owner'})
PLANOS_VALIDOS: frozenset[str] = frozenset(
    {
        'gratuito',
        'pro_mensal',
        'pro_anual',
        'pro_pix_anual',
        'pro_plus_mensal',
        'pro_plus_anual',
        'pro_plus_pix_anual',
        'b2b',
    }
)
PLANOS_PRO_PLUS: frozenset[str] = frozenset(
    {'pro_plus_mensal', 'pro_plus_anual', 'pro_plus_pix_anual', 'b2b'}
)
STATUS_ASSINATURA_VALIDOS: frozenset[str] = frozenset(
    {'inativo', 'ativo', 'em_atraso', 'cancelado', 'cortesia'}
)
TIPOS_ALERTA_VALIDOS: frozenset[str] = frozenset({'dispositivo', 'secao', 'termo'})

LIMITE_FAVORITOS_GRATUITO = 10
LIMITE_ALERTAS_PRO = 50
LIMITE_CARACTERES_NOTA = 10_000
LIMITE_ETIQUETAS_FAVORITO = 5

CORES_MARCACAO_VALIDAS: tuple[str, ...] = ('palha', 'salvia', 'nevoa', 'terracota', 'lavanda')
COR_MARCACAO_PADRAO = 'palha'
LIMITE_PALAVRAS_MARCACAO = 200
LIMITE_MARCACOES_GRATUITO = 20
LIMITE_CADERNOS_GRATUITO = 1
LIMITE_ITENS_CADERNO_GRATUITO = 20
LIMITE_CADERNOS_PRO = 30
LIMITE_ITENS_CADERNO_PRO = 500
LIMITE_TITULO_CADERNO = 80
LIMITE_TRILHAS_EDITAL_GRATUITO = 1
LIMITE_TRILHAS_EDITAL_PRO = 10
LIMITE_SEMANAS_REVISAO = 8

COTA_IA_GRATUITO_PADRAO = 5
COTA_IA_PRO_PADRAO = 150
COTA_IA_B2B_PADRAO = 300

COTA_TREINO_GRATUITO_PADRAO = 3
COTA_TREINO_PRO_PADRAO = 100
COTA_TREINO_B2B_PADRAO = 300

COTA_PANORAMA_GRATUITO_PADRAO = 2
COTA_PANORAMA_PRO_PADRAO = 60
COTA_PANORAMA_B2B_PADRAO = 150

COTA_FLASHCARDS_GRATUITO_PADRAO = 2
COTA_FLASHCARDS_PRO_PADRAO = 40
COTA_FLASHCARDS_B2B_PADRAO = 100
LIMITE_FLASHCARDS_ATIVOS_GRATUITO = 20

COTA_BUSCA_SEMANTICA_GRATUITO_PADRAO = 20
COTA_BUSCA_SEMANTICA_PRO_PADRAO = 500

COTA_TUTOR_PRO_PLUS_PADRAO = 40
COTA_DISCURSIVA_PRO_PLUS_PADRAO = 10
LIMITE_TURNOS_TUTOR = 8
LIMITE_CHARS_MENSAGEM_TUTOR = 800
LIMITE_CHARS_RESPOSTA_DISCURSIVA = 4500

RE_ID_SESSAO = re.compile(r'[A-Za-z0-9-]{8,64}')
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
class Marcacao:
    """Grifo/destaque de trecho textual ancorado por offsets no dispositivo (Etapa S6)."""

    id: str
    dispositivo_slug: str
    secao_id: str
    rotulo_completo: str
    posicao_inicio: int
    posicao_fim: int
    texto_selecionado: str
    cor: str = COR_MARCACAO_PADRAO
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.secao_id = self.secao_id.strip()
        self.rotulo_completo = self.rotulo_completo.strip()[:160]
        self.posicao_inicio = int(self.posicao_inicio)
        self.posicao_fim = int(self.posicao_fim)
        self.texto_selecionado = self.texto_selecionado.strip()
        self.cor = self.cor.strip().lower()
        if not self.id or not self.dispositivo_slug:
            raise ValueError('Marcação exige id e dispositivo_slug válidos.')
        if self.posicao_inicio < 0 or self.posicao_fim <= self.posicao_inicio:
            raise ValueError(
                'Intervalo de marcação inválido (posicao_fim deve ser > posicao_inicio).'
            )
        if not self.texto_selecionado:
            raise ValueError('Texto selecionado da marcação não pode ser vazio.')
        palavras = [p for p in self.texto_selecionado.split() if p]
        if len(palavras) > LIMITE_PALAVRAS_MARCACAO:
            raise ValueError(f'Marcação excede o limite de {LIMITE_PALAVRAS_MARCACAO} palavras.')
        if self.cor not in CORES_MARCACAO_VALIDAS:
            raise ValueError(f"Cor de marcação inválida: '{self.cor}'.")

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Marcacao:
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados['dispositivo_slug']),
            secao_id=str(dados.get('secao_id') or ''),
            rotulo_completo=str(dados.get('rotulo_completo') or ''),
            posicao_inicio=int(dados['posicao_inicio']),
            posicao_fim=int(dados['posicao_fim']),
            texto_selecionado=str(dados['texto_selecionado']),
            cor=str(dados.get('cor') or COR_MARCACAO_PADRAO),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class Estudado:
    """Marcação de dispositivo estudado pelo usuário (Etapa S6)."""

    dispositivo_slug: str
    secao_id: str
    rotulo_completo: str
    estudado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.secao_id = self.secao_id.strip()
        self.rotulo_completo = self.rotulo_completo.strip()[:160]
        if not self.dispositivo_slug:
            raise ValueError('Estudado exige dispositivo_slug válido.')

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Estudado:
        return cls(
            dispositivo_slug=str(dados['dispositivo_slug']),
            secao_id=str(dados.get('secao_id') or ''),
            rotulo_completo=str(dados.get('rotulo_completo') or ''),
            estudado_em=str(dados.get('estudado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class ItemCaderno:
    """Dispositivo vinculado a um caderno temático do usuário."""

    dispositivo_slug: str
    secao_id: str
    rotulo_completo: str
    adicionado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.secao_id = self.secao_id.strip()
        self.rotulo_completo = self.rotulo_completo.strip()[:160]
        if not self.dispositivo_slug:
            raise ValueError('Item de caderno exige dispositivo_slug válido.')

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ItemCaderno:
        return cls(
            dispositivo_slug=str(dados['dispositivo_slug']),
            secao_id=str(dados.get('secao_id') or ''),
            rotulo_completo=str(dados.get('rotulo_completo') or ''),
            adicionado_em=str(dados.get('adicionado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class Caderno:
    """Caderno temático de estudo contendo dispositivos da CF/88 (Etapa S6)."""

    id: str
    titulo: str
    itens: list[ItemCaderno] = dataclasses.field(default_factory=list)
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.titulo = self.titulo.strip()[:LIMITE_TITULO_CADERNO]
        if not self.id:
            raise ValueError('Caderno exige id válido.')
        if not self.titulo:
            raise ValueError('Título do caderno não pode ser vazio.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'titulo': self.titulo,
            'itens': [i.to_dict() for i in self.itens],
            'criado_em': self.criado_em,
            'atualizado_em': self.atualizado_em,
        }

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> Caderno:
        itens_brutos = dados.get('itens') or []
        itens = [
            i if isinstance(i, ItemCaderno) else ItemCaderno.from_dict(i) for i in itens_brutos
        ]
        return cls(
            id=str(dados['id']),
            titulo=str(dados['titulo']),
            itens=itens,
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class TrilhaEdital:
    """Trilha criada do conteúdo programático de um edital (S23, ADR-0013).

    Em `itens`, cada assunto guarda os dispositivos já conferidos pelo estudante.
    """

    id: str
    titulo: str
    data_prova: str = ''
    itens: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    # Cronograma (ADR-0016). Trilha antiga não tem estes campos: estuda todo dia, sem reserva.
    dias_semana: list[int] = dataclasses.field(default_factory=lambda: list(range(7)))
    semanas_revisao: int = 0
    teoria_concluida: dict[str, str] = dataclasses.field(default_factory=dict)

    def __post_init__(self) -> None:
        self.dias_semana = sorted({int(d) for d in self.dias_semana})
        if not self.dias_semana or not set(self.dias_semana) <= set(range(7)):
            raise ValueError('Escolha pelo menos um dia da semana para estudar.')
        self.semanas_revisao = int(self.semanas_revisao)
        if not 0 <= self.semanas_revisao <= LIMITE_SEMANAS_REVISAO:
            raise ValueError('Reserva para revisão inválida.')
        self.id = self.id.strip()
        self.titulo = ' '.join(self.titulo.split())[:LIMITE_TITULO_CADERNO]
        self.data_prova = self.data_prova.strip()
        if not self.id:
            raise ValueError('Trilha exige id válido.')
        if not self.titulo:
            raise ValueError('Dê um nome à trilha.')
        if self.data_prova:
            try:
                self.data_prova = dt.date.fromisoformat(self.data_prova).isoformat()
            except ValueError as exc:
                raise ValueError('Data da prova inválida.') from exc

    def slugs(self) -> list[str]:
        """Dispositivos da trilha, sem repetição, na ordem do edital."""
        return list(
            dict.fromkeys(
                slug
                for item in self.itens
                for assunto in item['assuntos']
                for slug in assunto['dispositivos']
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> TrilhaEdital:
        return cls(
            id=str(dados['id']),
            titulo=str(dados['titulo']),
            data_prova=str(dados.get('data_prova') or ''),
            itens=list(dados.get('itens') or []),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
            dias_semana=list(dados.get('dias_semana') or range(7)),
            semanas_revisao=int(dados.get('semanas_revisao') or 0),
            teoria_concluida=dict(dados.get('teoria_concluida') or {}),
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


def data_hoje_iso(agora: dt.datetime | None = None) -> str:
    """Retorna a data atual no formato `YYYY-MM-DD` (fuso de Brasília UTC-3 por padrão)."""
    ref = agora or dt.datetime.now(dt.UTC)
    fuso_br = dt.timezone(dt.timedelta(hours=-3))
    return ref.astimezone(fuso_br).strftime('%Y-%m-%d')


@dataclasses.dataclass(slots=True)
class RegistroEstudoDiario:
    """Resumo diário de estudo em `usuarios/{uid}/estudo_diario/{YYYY-MM-DD}` (S7.4)."""

    data: str
    segundos_estudados: int = 0
    dispositivos_estudados: int = 0
    pomodoros_concluidos: int = 0
    sessoes_registradas: int = 0
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.data = self.data.strip()
        try:
            dt.date.fromisoformat(self.data)
        except ValueError as exc:
            raise ValueError(f"Data diária inválida (esperado YYYY-MM-DD): '{self.data}'.") from exc
        self.segundos_estudados = max(0, min(86_400, int(self.segundos_estudados or 0)))
        self.dispositivos_estudados = max(0, min(5000, int(self.dispositivos_estudados or 0)))
        self.pomodoros_concluidos = max(0, min(200, int(self.pomodoros_concluidos or 0)))
        self.sessoes_registradas = max(0, min(500, int(self.sessoes_registradas or 0)))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> RegistroEstudoDiario:
        return cls(
            data=str(dados['data']),
            segundos_estudados=int(dados.get('segundos_estudados') or 0),
            dispositivos_estudados=int(dados.get('dispositivos_estudados') or 0),
            pomodoros_concluidos=int(dados.get('pomodoros_concluidos') or 0),
            sessoes_registradas=int(dados.get('sessoes_registradas') or 0),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


ATIVIDADES_ESTUDO: dict[str, str] = {
    'leitura': 'Leitura da CF e julgados',
    'questoes': 'Questões',
    'revisao': 'Revisão',
    'teoria': 'Doutrina e teoria',
    'outro': 'Outro estudo',
}


@dataclasses.dataclass(slots=True)
class SessaoEstudo:
    """Sessão de estudo em `usuarios/{uid}/sessoes_estudo/{id}` (ADR-0016).

    `meta` é o slug do dispositivo ou `t:item.assunto`, para assunto da trilha sem artigo.
    """

    id: str
    data: str
    segundos: int
    atividade: str = 'leitura'
    meta: str = ''
    rotulo: str = ''
    trilha_id: str = ''
    pomodoros: int = 0
    origem: str = 'cronometro'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        if not RE_ID_SESSAO.fullmatch(self.id):
            raise ValueError('Identificador de sessão inválido.')
        try:
            self.data = dt.date.fromisoformat(self.data).isoformat()
        except ValueError as exc:
            raise ValueError('Data da sessão inválida.') from exc
        self.segundos = max(0, min(86_400, int(self.segundos)))
        self.pomodoros = max(0, int(self.pomodoros or 0))
        if self.atividade not in ATIVIDADES_ESTUDO:
            raise ValueError('Atividade de estudo inválida.')
        if self.origem not in ('cronometro', 'manual'):
            raise ValueError('Origem da sessão inválida.')
        self.rotulo = ' '.join(self.rotulo.split())[:160]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> SessaoEstudo:
        return cls(
            id=str(dados['id']),
            data=str(dados['data']),
            segundos=int(dados.get('segundos') or 0),
            atividade=str(dados.get('atividade') or 'leitura'),
            meta=str(dados.get('meta') or ''),
            rotulo=str(dados.get('rotulo') or ''),
            trilha_id=str(dados.get('trilha_id') or ''),
            pomodoros=int(dados.get('pomodoros') or 0),
            origem=str(dados.get('origem') or 'cronometro'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


def somar_estudo_diario(
    atual: RegistroEstudoDiario | None,
    data_iso: str,
    *,
    segundos: int = 0,
    dispositivos: int = 0,
    pomodoros: int = 0,
    sessoes: int = 0,
) -> RegistroEstudoDiario:
    """Resumo do dia com o acréscimo; valores negativos desfazem um registro."""
    base = atual or RegistroEstudoDiario(data=data_iso)
    return RegistroEstudoDiario(
        data=data_iso,
        segundos_estudados=base.segundos_estudados + int(segundos),
        dispositivos_estudados=base.dispositivos_estudados + int(dispositivos),
        pomodoros_concluidos=base.pomodoros_concluidos + int(pomodoros),
        sessoes_registradas=base.sessoes_registradas + int(sessoes),
    )


def calcular_ritmo_estudo(
    registros: list[RegistroEstudoDiario],
    *,
    meta_diaria_minutos: int = 30,
    meta_diaria_dispositivos: int = 3,
    hoje_iso: str | None = None,
) -> dict[str, Any]:
    """Calcula resumo diário, sequência de dias consecutivos e histórico de 7/30 dias."""
    hoje_str = hoje_iso or data_hoje_iso()
    hoje_dt = dt.date.fromisoformat(hoje_str)
    por_data = {r.data: r for r in registros}

    def _atingiu(reg: RegistroEstudoDiario | None) -> bool:
        if reg is None:
            return False
        minutos = reg.segundos_estudados // 60
        return (
            minutos >= meta_diaria_minutos or reg.dispositivos_estudados >= meta_diaria_dispositivos
        )

    reg_hoje = por_data.get(hoje_str)
    seg_hoje = reg_hoje.segundos_estudados if reg_hoje else 0
    min_hoje = seg_hoje // 60
    disp_hoje = reg_hoje.dispositivos_estudados if reg_hoje else 0
    pomo_hoje = reg_hoje.pomodoros_concluidos if reg_hoje else 0
    pct_min = min(100, round((min_hoje / meta_diaria_minutos) * 100)) if meta_diaria_minutos else 0
    pct_disp = (
        min(100, round((disp_hoje / meta_diaria_dispositivos) * 100))
        if meta_diaria_dispositivos
        else 0
    )

    # Sequência consecutiva: conta hoje se atingiu; senão começa de ontem
    sequencia = 0
    cursor = hoje_dt if _atingiu(reg_hoje) else (hoje_dt - dt.timedelta(days=1))
    while True:
        chave = cursor.isoformat()
        if _atingiu(por_data.get(chave)):
            sequencia += 1
            cursor -= dt.timedelta(days=1)
        else:
            break

    dias_recentes: list[dict[str, Any]] = []
    total_seg_7d = 0
    for delta in range(6, -1, -1):
        d = hoje_dt - dt.timedelta(days=delta)
        chave = d.isoformat()
        reg = por_data.get(chave)
        seg = reg.segundos_estudados if reg else 0
        mins = seg // 60
        disps = reg.dispositivos_estudados if reg else 0
        total_seg_7d += seg
        dias_recentes.append(
            {
                'data': chave,
                'rotulo': d.strftime('%d/%m'),
                'minutos': mins,
                'dispositivos': disps,
                'meta_atingida': _atingiu(reg),
                'percentual_minutos': (
                    min(100, round((mins / meta_diaria_minutos) * 100))
                    if meta_diaria_minutos
                    else 0
                ),
            }
        )

    limite_30 = hoje_dt - dt.timedelta(days=29)
    total_seg_30d = sum(
        r.segundos_estudados for r in registros if dt.date.fromisoformat(r.data) >= limite_30
    )

    return {
        'meta': {
            'meta_diaria_minutos': meta_diaria_minutos,
            'meta_diaria_dispositivos': meta_diaria_dispositivos,
        },
        'hoje': {
            'data': hoje_str,
            'segundos_estudados': seg_hoje,
            'minutos_estudados': min_hoje,
            'dispositivos_estudados': disp_hoje,
            'pomodoros_concluidos': pomo_hoje,
            'percentual_minutos': pct_min,
            'percentual_dispositivos': pct_disp,
            'meta_atingida': _atingiu(reg_hoje),
        },
        'sequencia_atual': sequencia,
        'total_minutos_7d': total_seg_7d // 60,
        'total_minutos_30d': total_seg_30d // 60,
        'dias_recentes': dias_recentes,
    }


ROTULOS_ERRO_CAUSAL: dict[str, str] = {
    'regra_desconhecida': 'Não conhecia a regra',
    'excecao_ignorada': 'Ignorei uma exceção',
    'competencia_legitimidade': 'Confundi competência ou legitimidade',
    'prazo_quorum': 'Errei prazo ou quórum',
    'marco_temporal_ec': 'Errei marco temporal ou emenda',
    'lei_vs_jurisprudencia': 'Confundi texto legal e jurisprudência',
    'leitura_comando': 'Li mal o comando da questão',
}
DIAS_REAGENDAMENTO_ERRO = frozenset({1, 3, 7, 15})
RESPOSTA_EM_BRANCO = 'BRANCO'
LETRAS_ALTERNATIVAS_ERRO = ('A', 'B', 'C', 'D', 'E')


def _normalizar_alternativas_erro(brutas: Any) -> list[dict[str, str]]:
    """Mantém até 5 alternativas A-E com texto, descartando entradas malformadas."""
    if not isinstance(brutas, list):
        return []
    saida: list[dict[str, str]] = []
    vistas: set[str] = set()
    for alt in brutas[:5]:
        if not isinstance(alt, dict):
            continue
        letra = str(alt.get('letra') or '').strip().upper()
        texto = str(alt.get('texto') or '').strip()[:360]
        if letra not in LETRAS_ALTERNATIVAS_ERRO or letra in vistas or not texto:
            continue
        vistas.add(letra)
        saida.append(
            {
                'letra': letra,
                'texto': texto,
                'justificativa_curta': str(alt.get('justificativa_curta') or '').strip()[:240],
            }
        )
    return saida


@dataclasses.dataclass(slots=True)
class ErroTreino:
    """Registro privado de questão errada no Caderno de Erros (`usuarios/{uid}/erros_treino`)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    banca: str
    questao_hash: str
    enunciado: str
    resposta_usuario: str
    gabarito: str
    comentario: str
    pegadinha: str = ''
    erro_causal: str = 'regra_desconhecida'
    julgado_id: str | None = None
    status: str = 'pendente'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    revisado_em: str | None = None
    alternativas: list[dict[str, str]] = dataclasses.field(default_factory=list)
    causa_aluno: str | None = None
    proxima_revisao_em: str | None = None

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.secao_id = self.secao_id.strip()
        self.alternativas = _normalizar_alternativas_erro(self.alternativas)
        if self.causa_aluno is not None and self.causa_aluno not in ROTULOS_ERRO_CAUSAL:
            raise ValueError(f"Causa de erro inválida: '{self.causa_aluno}'.")
        if self.proxima_revisao_em is not None:
            self.proxima_revisao_em = dt.date.fromisoformat(self.proxima_revisao_em).isoformat()
        self.banca = self.banca.strip().lower()
        self.questao_hash = self.questao_hash.strip()
        self.enunciado = self.enunciado.strip()[:1200]
        self.resposta_usuario = self.resposta_usuario.strip().upper()[:16]
        self.gabarito = self.gabarito.strip().upper()[:16]
        self.comentario = self.comentario.strip()[:900]
        self.pegadinha = self.pegadinha.strip()[:300]
        self.erro_causal = (self.erro_causal or 'regra_desconhecida').strip()[:60]
        if self.status not in {'pendente', 'revisado'}:
            raise ValueError(f"Status de erro inválido: '{self.status}'.")

    @property
    def causa_efetiva(self) -> str:
        """Diagnóstico do aluno, quando informado; senão, a sugestão da IA."""
        return self.causa_aluno or self.erro_causal

    @property
    def rotulo_causa(self) -> str:
        return ROTULOS_ERRO_CAUSAL.get(self.causa_efetiva, 'Causa não classificada')

    @property
    def rotulo_causa_sugerida(self) -> str:
        return ROTULOS_ERRO_CAUSAL.get(self.erro_causal, 'Causa não classificada')

    def devido_em(self, hoje_iso: str) -> bool:
        """Indica se o erro pendente deve aparecer na fila de revisão do dia."""
        if self.status != 'pendente':
            return False
        return self.proxima_revisao_em is None or self.proxima_revisao_em <= hoje_iso

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ErroTreino:
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados['dispositivo_slug']),
            dispositivo_rotulo=str(dados.get('dispositivo_rotulo') or dados['dispositivo_slug']),
            secao_id=str(dados.get('secao_id') or ''),
            banca=str(dados.get('banca') or 'cebraspe'),
            questao_hash=str(dados.get('questao_hash') or ''),
            enunciado=str(dados.get('enunciado') or ''),
            resposta_usuario=str(dados.get('resposta_usuario') or ''),
            gabarito=str(dados.get('gabarito') or ''),
            comentario=str(dados.get('comentario') or ''),
            pegadinha=str(dados.get('pegadinha') or ''),
            erro_causal=str(dados.get('erro_causal') or 'regra_desconhecida'),
            julgado_id=dados.get('julgado_id'),
            status=str(dados.get('status') or 'pendente'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            revisado_em=dados.get('revisado_em'),
            alternativas=dados.get('alternativas') or [],
            causa_aluno=dados.get('causa_aluno') or None,
            proxima_revisao_em=dados.get('proxima_revisao_em') or None,
        )


def aplicar_alteracoes_erro(
    erro: ErroTreino,
    alteracoes: dict[str, Any],
    *,
    hoje: dt.date | None = None,
) -> ErroTreino:
    """Aplica status, diagnóstico do aluno e reagendamento validados a um erro."""
    permitidas = {'status', 'causa_aluno', 'adiar_dias'}
    desconhecidas = set(alteracoes) - permitidas
    if desconhecidas:
        raise ValueError(f'Campos não editáveis: {", ".join(sorted(desconhecidas))}.')
    if not alteracoes:
        raise ValueError('Nenhuma alteração informada.')
    novo = dataclasses.replace(erro, alternativas=list(erro.alternativas))
    if 'causa_aluno' in alteracoes:
        causa = str(alteracoes['causa_aluno'] or '').strip()
        if causa not in ROTULOS_ERRO_CAUSAL:
            raise ValueError(f"Causa de erro inválida: '{causa}'.")
        novo.causa_aluno = causa
    if 'status' in alteracoes:
        status = str(alteracoes['status'] or '').strip().lower()
        if status not in {'pendente', 'revisado'}:
            raise ValueError(f"Status inválido: '{status}'.")
        novo.status = status
        novo.revisado_em = agora_utc_iso() if status == 'revisado' else None
        if status == 'revisado':
            novo.proxima_revisao_em = None
    if 'adiar_dias' in alteracoes:
        try:
            dias = int(alteracoes['adiar_dias'])
        except (TypeError, ValueError):
            dias = 0
        if dias not in DIAS_REAGENDAMENTO_ERRO:
            raise ValueError('Reagendamento aceita apenas 1, 3, 7 ou 15 dias.')
        ref = hoje or dt.date.fromisoformat(data_hoje_iso())
        novo.proxima_revisao_em = (ref + dt.timedelta(days=dias)).isoformat()
        novo.status = 'pendente'
        novo.revisado_em = None
    return novo


RESULTADOS_TENTATIVA_VALIDOS: frozenset[str] = frozenset({'acerto', 'erro', 'branco'})


@dataclasses.dataclass(slots=True)
class TentativaQuestao:
    """Histórico consolidado por questão (`usuarios/{uid}/tentativas_questoes/{questao_hash}`)."""

    questao_hash: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    banca: str
    ultimo_resultado: str
    ultima_resposta: str
    gabarito: str
    chave_cache: str = ''
    julgado_id: str | None = None
    erro_causal: str = ''
    ultima_tentativa_id: str = ''
    total_tentativas: int = 1
    total_acertos: int = 0
    total_erros: int = 0
    total_brancos: int = 0
    primeira_em: str = dataclasses.field(default_factory=agora_utc_iso)
    ultima_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.questao_hash = self.questao_hash.strip()[:64]
        if not self.questao_hash:
            raise ValueError('Identificador da questão é obrigatório.')
        self.dispositivo_slug = self.dispositivo_slug.strip()[:120]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.secao_id = self.secao_id.strip()[:80]
        self.banca = self.banca.strip().lower()[:32]
        self.ultimo_resultado = self.ultimo_resultado.strip().lower()
        if self.ultimo_resultado not in RESULTADOS_TENTATIVA_VALIDOS:
            raise ValueError(f"Resultado de tentativa inválido: '{self.ultimo_resultado}'.")
        self.ultima_resposta = self.ultima_resposta.strip().upper()[:16]
        self.gabarito = self.gabarito.strip().upper()[:16]
        self.chave_cache = self.chave_cache.strip()[:180]
        self.erro_causal = self.erro_causal.strip()[:60]
        self.ultima_tentativa_id = self.ultima_tentativa_id.strip()[:64]
        self.total_tentativas = max(1, int(self.total_tentativas or 1))
        self.total_acertos = max(0, int(self.total_acertos or 0))
        self.total_erros = max(0, int(self.total_erros or 0))
        self.total_brancos = max(0, int(self.total_brancos or 0))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> TentativaQuestao:
        return cls(
            questao_hash=str(dados['questao_hash']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            secao_id=str(dados.get('secao_id') or ''),
            banca=str(dados.get('banca') or 'cebraspe'),
            ultimo_resultado=str(dados.get('ultimo_resultado') or 'erro'),
            ultima_resposta=str(dados.get('ultima_resposta') or ''),
            gabarito=str(dados.get('gabarito') or ''),
            chave_cache=str(dados.get('chave_cache') or ''),
            julgado_id=dados.get('julgado_id') or None,
            erro_causal=str(dados.get('erro_causal') or ''),
            ultima_tentativa_id=str(dados.get('ultima_tentativa_id') or ''),
            total_tentativas=int(dados.get('total_tentativas') or 1),
            total_acertos=int(dados.get('total_acertos') or 0),
            total_erros=int(dados.get('total_erros') or 0),
            total_brancos=int(dados.get('total_brancos') or 0),
            primeira_em=str(dados.get('primeira_em') or agora_utc_iso()),
            ultima_em=str(dados.get('ultima_em') or agora_utc_iso()),
        )


def acumular_tentativa_questao(
    anterior: TentativaQuestao | None, nova: TentativaQuestao
) -> TentativaQuestao:
    """Consolida nova resposta de forma idempotente pelo `ultima_tentativa_id`."""
    delta_acerto = 1 if nova.ultimo_resultado == 'acerto' else 0
    delta_erro = 1 if nova.ultimo_resultado == 'erro' else 0
    delta_branco = 1 if nova.ultimo_resultado == 'branco' else 0
    if anterior is None:
        return dataclasses.replace(
            nova,
            total_tentativas=1,
            total_acertos=delta_acerto,
            total_erros=delta_erro,
            total_brancos=delta_branco,
            erro_causal=nova.erro_causal if nova.ultimo_resultado == 'erro' else '',
        )
    if nova.ultima_tentativa_id and anterior.ultima_tentativa_id == nova.ultima_tentativa_id:
        return dataclasses.replace(anterior)
    return TentativaQuestao(
        questao_hash=anterior.questao_hash,
        dispositivo_slug=nova.dispositivo_slug or anterior.dispositivo_slug,
        dispositivo_rotulo=nova.dispositivo_rotulo or anterior.dispositivo_rotulo,
        secao_id=nova.secao_id or anterior.secao_id,
        banca=nova.banca or anterior.banca,
        ultimo_resultado=nova.ultimo_resultado,
        ultima_resposta=nova.ultima_resposta,
        gabarito=nova.gabarito or anterior.gabarito,
        chave_cache=nova.chave_cache or anterior.chave_cache,
        julgado_id=nova.julgado_id if nova.julgado_id is not None else anterior.julgado_id,
        erro_causal=nova.erro_causal if nova.ultimo_resultado == 'erro' else anterior.erro_causal,
        ultima_tentativa_id=nova.ultima_tentativa_id,
        total_tentativas=anterior.total_tentativas + 1,
        total_acertos=anterior.total_acertos + delta_acerto,
        total_erros=anterior.total_erros + delta_erro,
        total_brancos=anterior.total_brancos + delta_branco,
        primeira_em=anterior.primeira_em,
        ultima_em=nova.ultima_em,
    )


@dataclasses.dataclass(slots=True)
class CacheGenericoIA:
    """Documento de cache compartilhado para `questoes_ia` e `panoramas_ia`."""

    chave_cache: str
    hash_fonte: str
    versao_template: str
    modelo: str
    conteudo: dict[str, Any]
    tokens_entrada: int = 0
    tokens_saida: int = 0
    gerado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> CacheGenericoIA:
        return cls(
            chave_cache=str(dados['chave_cache']),
            hash_fonte=str(dados.get('hash_fonte') or ''),
            versao_template=str(dados.get('versao_template') or 'v1'),
            modelo=str(dados.get('modelo') or ''),
            conteudo=dict(dados.get('conteudo') or {}),
            tokens_entrada=int(dados.get('tokens_entrada') or 0),
            tokens_saida=int(dados.get('tokens_saida') or 0),
            gerado_em=str(dados.get('gerado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class ReporteQuestaoIA:
    """Reporte de possível erro em questão gerada por IA (`questoes_ia_reportes`)."""

    id: str
    chave_cache: str
    dispositivo_slug: str
    banca: str
    questao_indice: int
    motivo: str
    uid_autor: str
    julgado_id: str | None = None
    status: str = 'aberto'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.chave_cache = self.chave_cache.strip()
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.banca = self.banca.strip().lower()
        self.questao_indice = max(0, int(self.questao_indice))
        self.motivo = self.motivo.strip()[:400]
        if not self.motivo:
            raise ValueError('Descreva brevemente o erro encontrado na questão.')
        if self.status not in {'aberto', 'resolvido'}:
            raise ValueError(f"Status de reporte inválido: '{self.status}'.")

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ReporteQuestaoIA:
        return cls(
            id=str(dados['id']),
            chave_cache=str(dados['chave_cache']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            banca=str(dados.get('banca') or ''),
            questao_indice=int(dados.get('questao_indice') or 0),
            motivo=str(dados.get('motivo') or ''),
            uid_autor=str(dados.get('uid_autor') or ''),
            julgado_id=dados.get('julgado_id'),
            status=str(dados.get('status') or 'aberto'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


TIPOS_FLASHCARD_VALIDOS: frozenset[str] = frozenset({'pergunta_resposta', 'omissao_cloze'})
QUALIDADES_SM2: dict[str, int] = {'errei': 1, 'dificil': 3, 'bom': 4, 'facil': 5}
LIMITE_LACUNAS_DISPOSITIVO = 200
FRACAO_LACUNAS_DIFICIL = 0.8


@dataclasses.dataclass(slots=True)
class FlashcardEstudo:
    """Flashcard privado com parâmetros SM-2 (`usuarios/{uid}/flashcards/{card_id}`)."""

    id: str
    frente: str
    verso: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    tipo: str = 'pergunta_resposta'
    julgado_id: str | None = None
    caderno_id: str | None = None
    facilidade: float = 2.5
    intervalo_dias: int = 0
    repeticoes: int = 0
    proxima_revisao_em: str = dataclasses.field(default_factory=data_hoje_iso)
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.frente = self.frente.strip()[:600]
        self.verso = self.verso.strip()[:900]
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.tipo = self.tipo.strip().lower()
        if self.tipo not in TIPOS_FLASHCARD_VALIDOS:
            raise ValueError(f"Tipo de flashcard inválido: '{self.tipo}'.")
        if not self.frente or not self.verso:
            raise ValueError('Frente e verso do flashcard são obrigatórios.')
        self.facilidade = max(1.3, round(float(self.facilidade or 2.5), 2))
        self.intervalo_dias = max(0, int(self.intervalo_dias or 0))
        self.repeticoes = max(0, int(self.repeticoes or 0))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> FlashcardEstudo:
        return cls(
            id=str(dados['id']),
            frente=str(dados['frente']),
            verso=str(dados['verso']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            tipo=str(dados.get('tipo') or 'pergunta_resposta'),
            julgado_id=dados.get('julgado_id'),
            caderno_id=dados.get('caderno_id'),
            facilidade=float(dados.get('facilidade') or 2.5),
            intervalo_dias=int(dados.get('intervalo_dias') or 0),
            repeticoes=int(dados.get('repeticoes') or 0),
            proxima_revisao_em=str(dados.get('proxima_revisao_em') or data_hoje_iso()),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


def aplicar_revisao_sm2[T: (FlashcardEstudo, RevisaoLacunas)](
    card: T,
    qualidade: str,
    *,
    hoje: dt.date | None = None,
) -> T:
    """Aplica o algoritmo determinístico SuperMemo-2 (SM-2) retornando o card atualizado."""
    chave = qualidade.strip().lower()
    if chave not in QUALIDADES_SM2:
        raise ValueError(
            f"Qualidade SM-2 inválida: '{qualidade}'. Use errei, dificil, bom ou facil."
        )
    q = QUALIDADES_SM2[chave]
    # A lista de pendentes usa a data de Brasília; o agendamento precisa da mesma referência.
    ref = hoje or dt.date.fromisoformat(data_hoje_iso())

    ef = float(card.facilidade)
    reps = int(card.repeticoes)
    intervalo = int(card.intervalo_dias)

    if q < 3:
        reps = 0
        intervalo = 1
        ef = max(1.3, round(ef - 0.2, 2))
    else:
        ef = max(1.3, round(ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 2))
        if reps == 0:
            intervalo = 3 if chave == 'facil' else 1
        elif reps == 1:
            intervalo = 6
        else:
            fator = 0.85 if chave == 'dificil' else (1.15 if chave == 'facil' else 1.0)
            intervalo = max(1, round(intervalo * ef * fator))
        reps += 1

    prox_data = (ref + dt.timedelta(days=intervalo)).isoformat()
    card.facilidade = ef
    card.repeticoes = reps
    card.intervalo_dias = intervalo
    card.proxima_revisao_em = prox_data
    card.atualizado_em = agora_utc_iso()
    return card


@dataclasses.dataclass(slots=True)
class RevisaoLacunas:
    """Acertos e agenda das lacunas de um dispositivo (`usuarios/{uid}/lacunas/{slug}`)."""

    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    total: int = 0
    acertos: int = 0
    rodadas: int = 0
    facilidade: float = 2.5
    intervalo_dias: int = 0
    repeticoes: int = 0
    proxima_revisao_em: str = dataclasses.field(default_factory=data_hoje_iso)
    ultima_revisao_em: str = ''
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def registrar_rodada(self, *, total: int, acertos: int, hoje: dt.date | None = None) -> None:
        """Guarda a rodada e reagenda.

        Repetir no mesmo dia não mexe na agenda. Acerto antes da data também não: o intervalo
        só cresce quando a memória foi testada no prazo. Erro antes da data traz a revisão de volta.
        """
        if not 1 <= total <= LIMITE_LACUNAS_DISPOSITIVO or not 0 <= acertos <= total:
            raise ValueError('Resultado de lacunas inválido.')
        ref = hoje or dt.date.fromisoformat(data_hoje_iso())
        self.total, self.acertos = total, acertos
        self.rodadas += 1
        self.atualizado_em = agora_utc_iso()
        if self.ultima_revisao_em == ref.isoformat():
            return
        if acertos == total:
            qualidade = 'bom'
        else:
            qualidade = 'dificil' if acertos / total >= FRACAO_LACUNAS_DIFICIL else 'errei'
        if qualidade != 'errei' and self.proxima_revisao_em > ref.isoformat():
            return
        self.ultima_revisao_em = ref.isoformat()
        aplicar_revisao_sm2(self, qualidade, hoje=ref)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> RevisaoLacunas:
        campos = {c.name for c in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in dados.items() if k in campos})


@dataclasses.dataclass(slots=True)
class SessaoTutorIA:
    """Sessão multi-turno do Tutor Tira-Dúvidas (Pro+ Aprovação)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    mensagens: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    turnos_usuario: int = 0
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()[:80]
        self.dispositivo_slug = self.dispositivo_slug.strip()[:140]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.turnos_usuario = max(0, int(self.turnos_usuario or 0))
        if not self.id or not self.dispositivo_slug:
            raise ValueError('Sessão do tutor exige id e dispositivo_slug.')

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> SessaoTutorIA:
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            mensagens=list(dados.get('mensagens') or []),
            turnos_usuario=int(dados.get('turnos_usuario') or 0),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class DiscursivaEstudo:
    """Questão discursiva e correção com espelho verificável (Pro+ Aprovação)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    banca: str
    nivel: str
    enunciado: str
    comandos: list[str]
    espelho: list[dict[str, Any]]
    status: str = 'aberta'
    resposta_usuario: str = ''
    correcao: dict[str, Any] | None = None
    nota_obtida: float | None = None
    nota_maxima: float = 10.0
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    corrigido_em: str | None = None

    def __post_init__(self) -> None:
        self.id = self.id.strip()[:80]
        self.dispositivo_slug = self.dispositivo_slug.strip()[:140]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.banca = self.banca.strip().upper()[:20] or 'FGV'
        self.nivel = self.nivel.strip().lower()[:20] or 'intermediario'
        self.enunciado = self.enunciado.strip()[:4000]
        self.resposta_usuario = (self.resposta_usuario or '').strip()[
            :LIMITE_CHARS_RESPOSTA_DISCURSIVA
        ]
        self.status = self.status.strip().lower()
        if self.status not in {'aberta', 'corrigida'}:
            raise ValueError(f"Status inválido de discursiva: '{self.status}'.")
        self.nota_maxima = max(1.0, float(self.nota_maxima or 10.0))
        if self.nota_obtida is not None:
            self.nota_obtida = round(max(0.0, min(self.nota_maxima, float(self.nota_obtida))), 2)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def to_public_dict(self) -> dict[str, Any]:
        """Oculta o espelho oficial enquanto a questão ainda não foi corrigida."""
        dados = self.to_dict()
        if self.status != 'corrigida':
            dados['espelho'] = []
        return dados

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> DiscursivaEstudo:
        nota = dados.get('nota_obtida')
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            banca=str(dados.get('banca') or 'FGV'),
            nivel=str(dados.get('nivel') or 'intermediario'),
            enunciado=str(dados.get('enunciado') or ''),
            comandos=[str(c) for c in (dados.get('comandos') or [])],
            espelho=list(dados.get('espelho') or []),
            status=str(dados.get('status') or 'aberta'),
            resposta_usuario=str(dados.get('resposta_usuario') or ''),
            correcao=dict(dados['correcao']) if isinstance(dados.get('correcao'), dict) else None,
            nota_obtida=float(nota) if nota is not None else None,
            nota_maxima=float(dados.get('nota_maxima') or 10.0),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            corrigido_em=dados.get('corrigido_em'),
        )


def flashcard_de_erro(erro: ErroTreino, card_id: str) -> FlashcardEstudo:
    """Converte uma questão errada em flashcard: enunciado na frente, gabarito no verso."""
    if erro.alternativas:
        opcoes = ' '.join(f'{a["letra"]}) {a["texto"]}' for a in erro.alternativas)
        frente = f'{erro.enunciado} {opcoes}'
        correta = next((a for a in erro.alternativas if a['letra'] == erro.gabarito), None)
        gabarito = f'{erro.gabarito}) {correta["texto"]}' if correta else erro.gabarito
    else:
        frente = f'Certo ou errado? {erro.enunciado}'
        gabarito = {'C': 'Certo', 'E': 'Errado'}.get(erro.gabarito, erro.gabarito)
    if len(frente) > 600:
        frente = frente[:597].rstrip() + '...'
    verso = f'Gabarito: {gabarito}. {erro.comentario}'.strip()
    if len(verso) > 900:
        verso = verso[:897].rstrip() + '...'
    return FlashcardEstudo(
        id=card_id,
        frente=frente,
        verso=verso,
        tipo='pergunta_resposta',
        dispositivo_slug=erro.dispositivo_slug,
        dispositivo_rotulo=erro.dispositivo_rotulo,
        julgado_id=erro.julgado_id,
    )
