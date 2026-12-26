"""Constantes, limites por plano e utilitários de data/hora para contas e estudo."""

from __future__ import annotations

import datetime as dt
import re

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


def data_hoje_iso(agora: dt.datetime | None = None) -> str:
    """Retorna a data atual no formato `YYYY-MM-DD` (fuso de Brasília UTC-3 por padrão)."""
    ref = agora or dt.datetime.now(dt.UTC)
    fuso_br = dt.timezone(dt.timedelta(hours=-3))
    return ref.astimezone(fuso_br).strftime('%Y-%m-%d')
