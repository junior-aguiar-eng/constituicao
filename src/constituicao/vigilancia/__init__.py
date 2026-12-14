"""Camada 1 da Vigilância Jurisprudencial — 100% determinística, sem IA intermediária."""

from .diff_oficial import executar_diff_oficial
from .fila import (
    CandidatoVigilancia,
    ReferenciaCF,
    ResultadoFonte,
    extrair_referencias_cf,
    normalizar_processo_chave,
    resolver_dispositivo_cf,
)
from .radar_processos import detectar_desdobramentos, executar_radar_processos
from .sentinela_stf import TransporteSTFError, executar_sentinela_stf

__all__ = [
    'CandidatoVigilancia',
    'ReferenciaCF',
    'ResultadoFonte',
    'TransporteSTFError',
    'detectar_desdobramentos',
    'executar_diff_oficial',
    'executar_radar_processos',
    'executar_sentinela_stf',
    'extrair_referencias_cf',
    'normalizar_processo_chave',
    'resolver_dispositivo_cf',
]
