"""Vigilância Jurisprudencial em 2 Camadas — Sentinela determinística + Revisão humana."""

from .diff_oficial import executar_diff_oficial
from .editorial import (
    CandidatoNaoEncontradoError,
    ConflitoEditorialError,
    EditorialError,
    ResultadoDecisaoEditorial,
    decidir_candidato,
    detalhar_candidato,
    listar_candidatos,
    resumo_execucoes_vigilancia,
)
from .fila import (
    CandidatoVigilancia,
    ReferenciaCF,
    ResultadoFonte,
    extrair_referencias_cf,
    normalizar_processo_chave,
    resolver_dispositivo_cf,
)
from .mcp_revisao import (
    FERRAMENTAS_MCP,
    executar_ferramenta_mcp,
    processar_mensagem_jsonrpc,
)
from .radar_processos import detectar_desdobramentos, executar_radar_processos
from .sentinela_stf import TransporteSTFError, executar_sentinela_stf

__all__ = [
    'FERRAMENTAS_MCP',
    'CandidatoNaoEncontradoError',
    'CandidatoVigilancia',
    'ConflitoEditorialError',
    'EditorialError',
    'ReferenciaCF',
    'ResultadoDecisaoEditorial',
    'ResultadoFonte',
    'TransporteSTFError',
    'decidir_candidato',
    'detalhar_candidato',
    'detectar_desdobramentos',
    'executar_diff_oficial',
    'executar_ferramenta_mcp',
    'executar_radar_processos',
    'executar_sentinela_stf',
    'extrair_referencias_cf',
    'listar_candidatos',
    'normalizar_processo_chave',
    'processar_mensagem_jsonrpc',
    'resolver_dispositivo_cf',
    'resumo_execucoes_vigilancia',
]
