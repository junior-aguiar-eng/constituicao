"""Catálogo estático curado de trilhas de estudo para concursos públicos (Etapa S8)."""

from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass(slots=True, frozen=True)
class TrilhaCurada:
    """Trilha pronta de dispositivos reais da CF/88 clonável como caderno."""

    trilha_id: str
    titulo: str
    publico: str
    descricao: str
    dispositivos_slugs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'trilha_id': self.trilha_id,
            'titulo': self.titulo,
            'publico': self.publico,
            'descricao': self.descricao,
            'dispositivos_slugs': list(self.dispositivos_slugs),
            'total_dispositivos': len(self.dispositivos_slugs),
        }


TRILHAS_CURADAS: tuple[TrilhaCurada, ...] = (
    TrilhaCurada(
        trilha_id='direitos-fundamentais-remedios',
        titulo='Direitos Fundamentais e Remédios Constitucionais',
        publico='Carreiras Policiais, Tribunais e OAB',
        descricao=(
            'Núcleo mais cobrado da CF/88: dignidade da pessoa humana, garantias individuais, '
            'remédios constitucionais, direitos sociais, nacionalidade e direitos políticos.'
        ),
        dispositivos_slugs=(
            'art-1-inc-iii',
            'art-5',
            'art-5-inc-lxviii',
            'art-5-inc-lxix',
            'art-5-inc-lxxi',
            'art-5-inc-lxxii',
            'art-5-inc-lxxiii',
            'art-6',
            'art-7',
            'art-12',
            'art-14',
        ),
    ),
    TrilhaCurada(
        trilha_id='organizacao-estado-adm-publica',
        titulo='Organização do Estado e Administração Pública',
        publico='Área Administrativa, Tribunais e Controle',
        descricao=(
            'Repartição constitucional de competências (arts. 18 a 24) e regime jurídico dos '
            'servidores públicos, responsabilidade civil do Estado e estabilidade (arts. 37 a 41).'
        ),
        dispositivos_slugs=(
            'art-18',
            'art-22',
            'art-23',
            'art-24',
            'art-37',
            'art-37-par-6',
            'art-39',
            'art-40',
            'art-41',
        ),
    ),
    TrilhaCurada(
        trilha_id='poder-judiciario-funcoes-essenciais',
        titulo='Poder Judiciário e Funções Essenciais à Justiça',
        publico='ENAM, Magistratura, MP, Defensoria e Advocacia Pública',
        descricao=(
            'Estrutura do Judiciário, reserva de plenário, competências do STF/STJ/Justiça '
            'Federal, Súmula Vinculante e garantias do Ministério Público, Advocacia e Defensoria.'
        ),
        dispositivos_slugs=(
            'art-92',
            'art-93',
            'art-97',
            'art-102',
            'art-103-a',
            'art-105',
            'art-109',
            'art-127',
            'art-129',
            'art-133',
            'art-134',
        ),
    ),
    TrilhaCurada(
        trilha_id='sistema-tributario-nacional',
        titulo='Sistema Tributário Nacional',
        publico='Área Fiscal (Receita Federal, SEFAZ e ISS)',
        descricao=(
            'Princípios constitucionais tributários, limitações ao poder de tributar, '
            'contribuições especiais e repartição de competências tributárias (arts. 145 a 156).'
        ),
        dispositivos_slugs=(
            'art-145',
            'art-146',
            'art-149',
            'art-150',
            'art-153',
            'art-155',
            'art-156',
        ),
    ),
    TrilhaCurada(
        trilha_id='sumulas-vinculantes-essenciais',
        titulo='Súmulas Vinculantes Essenciais',
        publico='Todas as carreiras · Alta incidência STF',
        descricao=(
            'Dispositivos da CF/88 com maior concentração de Súmulas Vinculantes — foco direto '
            'nos enunciados obrigatórios mais exigidos por Cebraspe, FGV, FCC e Vunesp.'
        ),
        dispositivos_slugs=(
            'art-1-inc-iii',
            'art-5',
            'art-5-inc-xxxvi',
            'art-5-inc-xlvi',
            'art-5-inc-liv',
            'art-5-inc-lv',
            'art-7-inc-iv',
            'art-37-inc-x',
            'art-39-par-1',
            'art-39-par-3',
            'art-109-inc-i',
            'art-125-par-1',
        ),
    ),
)

_TRILHAS_POR_ID: dict[str, TrilhaCurada] = {t.trilha_id: t for t in TRILHAS_CURADAS}


def listar_trilhas_curadas() -> tuple[TrilhaCurada, ...]:
    """Retorna todas as trilhas prontas curadas na ordem editorial."""
    return TRILHAS_CURADAS


def obter_trilha_curada(trilha_id: str) -> TrilhaCurada | None:
    """Busca uma trilha curada pelo identificador estável."""
    return _TRILHAS_POR_ID.get(trilha_id.strip().lower())


def resumir_trilhas_com_progresso(slugs_estudados: set[str]) -> list[dict[str, Any]]:
    """Retorna metadados das trilhas enriquecidos com o progresso de estudo do usuário."""
    resultado: list[dict[str, Any]] = []
    for trilha in TRILHAS_CURADAS:
        total = len(trilha.dispositivos_slugs)
        concluidos = sum(1 for slug in trilha.dispositivos_slugs if slug in slugs_estudados)
        pct = round((concluidos / total) * 100) if total > 0 else 0
        dados = trilha.to_dict()
        dados['concluidos'] = concluidos
        dados['percentual'] = pct
        resultado.append(dados)
    return resultado
