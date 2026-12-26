"""Orquestrador das rotas do Painel de Conta do Usuário (`/conta*` e `/api/conta/*`)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Flask

from ..billing.rotas_billing import GerenciadorBillingStripe
from ..ia.servico_banco_questoes import IndiceBancoQuestoes, registrar_rotas_banco_questoes
from ..ia.servico_simulado import IndiceSimulado, registrar_rotas_simulado
from .lacunas import registrar_rotas_lacunas
from .painel import (
    FRASE_CONFIRMACAO_EXCLUSAO,
    ROTULO_PLANO,
    ROTULO_STATUS,
    ROTULOS_TIPO_FLASHCARD,
    ContextoPainelConta,
    registrar_paginas_conta,
    registrar_rotas_acervo_conta,
    registrar_rotas_estudo_e_privacidade,
    registrar_rotas_treino_conta,
)
from .rotas_conta import GerenciadorSessaoFirebase
from .trilhas_edital import registrar_rotas_trilhas_edital

__all__ = [
    'FRASE_CONFIRMACAO_EXCLUSAO',
    'ROTULOS_TIPO_FLASHCARD',
    'ROTULO_PLANO',
    'ROTULO_STATUS',
    'registrar_rotas_painel_conta',
]


def registrar_rotas_painel_conta(
    app: Flask,
    gerenciador_auth: GerenciadorSessaoFirebase,
    gerenciador_billing: GerenciadorBillingStripe,
    *,
    db_path: Callable[[], Path],
    base_url_publica: Callable[[], str],
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]],
) -> None:
    """Registra `/conta*` e `/api/conta/*` (favoritos, notas, alertas, dossiê, treino e LGPD)."""
    indice_simulado = IndiceSimulado(db_path)
    indice_banco = IndiceBancoQuestoes(indice_simulado, db_path)
    ctx = ContextoPainelConta(
        gerenciador_auth=gerenciador_auth,
        gerenciador_billing=gerenciador_billing,
        db_path=db_path,
        base_url_publica=base_url_publica,
        seo_pagina_simples=seo_pagina_simples,
        indice_simulado=indice_simulado,
        indice_banco=indice_banco,
    )

    registrar_rotas_trilhas_edital(app, carregar_contexto=ctx.carregar_autenticado, db_path=db_path)
    registrar_rotas_simulado(
        app, indice=indice_simulado, carregar_contexto=ctx.carregar_autenticado
    )
    registrar_rotas_banco_questoes(
        app,
        indice_banco=indice_banco,
        carregar_contexto=ctx.carregar_autenticado,
        db_path=db_path,
    )
    registrar_rotas_lacunas(app, carregar_contexto=ctx.carregar_autenticado, db_path=db_path)

    registrar_paginas_conta(app, ctx)
    registrar_rotas_acervo_conta(app, ctx)
    registrar_rotas_estudo_e_privacidade(app, ctx)
    registrar_rotas_treino_conta(app, ctx)
