"""Modelos de acervo pessoal na CF/88: favoritos, notas, alertas, grifos, cadernos e trilhas."""

from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Any

from .constantes import (
    COR_MARCACAO_PADRAO,
    CORES_MARCACAO_VALIDAS,
    LIMITE_CARACTERES_NOTA,
    LIMITE_ETIQUETAS_FAVORITO,
    LIMITE_PALAVRAS_MARCACAO,
    LIMITE_SEMANAS_REVISAO,
    LIMITE_TITULO_CADERNO,
    TIPOS_ALERTA_VALIDOS,
    agora_utc_iso,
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
