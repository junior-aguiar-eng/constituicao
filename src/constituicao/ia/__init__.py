"""Camada auxiliar 'Entenda melhor com IA' (Vertex AI gemini-4-hydrogen, cache e cotas — S5)."""

from .cliente_gemini import (
    ClienteGeminiError,
    ClienteGeminiMemoria,
    ClienteGeminiProtocol,
    ClienteGeminiVertex,
    ResultadoGeracaoIA,
)
from .rotas_ia import GerenciadorIAExplicacao, registrar_rotas_ia
from .schema_explicacao import (
    MODELO_GEMINI_PADRAO,
    VERSAO_TEMPLATE_EXPLICACAO,
    ContextoJulgadoIA,
    SaidaDidaticaModelo,
    construir_ficha_tecnica,
    gerar_hash_fonte,
    validar_e_montar_explicacao,
)
from .servico_explicacao import ServicoExplicacaoIA

__all__ = [
    'MODELO_GEMINI_PADRAO',
    'VERSAO_TEMPLATE_EXPLICACAO',
    'ClienteGeminiError',
    'ClienteGeminiMemoria',
    'ClienteGeminiProtocol',
    'ClienteGeminiVertex',
    'ContextoJulgadoIA',
    'GerenciadorIAExplicacao',
    'ResultadoGeracaoIA',
    'SaidaDidaticaModelo',
    'ServicoExplicacaoIA',
    'construir_ficha_tecnica',
    'gerar_hash_fonte',
    'registrar_rotas_ia',
    'validar_e_montar_explicacao',
]
