"""Submódulos das rotas do Painel de Conta (`/conta*` e `/api/conta/*`)."""

from __future__ import annotations

from .acervo import registrar_rotas_acervo_conta
from .contexto import (
    FRASE_CONFIRMACAO_EXCLUSAO,
    ROTULO_PLANO,
    ROTULO_STATUS,
    ROTULOS_TIPO_FLASHCARD,
    ContextoPainelConta,
)
from .estudo import registrar_rotas_estudo_e_privacidade
from .paginas import registrar_paginas_conta
from .treino import registrar_rotas_treino_conta

__all__ = [
    'FRASE_CONFIRMACAO_EXCLUSAO',
    'ROTULOS_TIPO_FLASHCARD',
    'ROTULO_PLANO',
    'ROTULO_STATUS',
    'ContextoPainelConta',
    'registrar_paginas_conta',
    'registrar_rotas_acervo_conta',
    'registrar_rotas_estudo_e_privacidade',
    'registrar_rotas_treino_conta',
]
