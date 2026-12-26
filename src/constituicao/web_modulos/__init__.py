"""Submódulos da aplicação web Flask (`web.py`)."""

from __future__ import annotations

from .contexto import ContextoWeb
from .rotas_leitor import registrar_rotas_leitor
from .rotas_publicas import registrar_rotas_publicas
from .rotas_revisao import registrar_rotas_revisao
from .seguranca import (
    _montar_csp,
    _origem_https_segura,
    _url_https_segura,
    registrar_seguranca_e_erros,
)
from .ssr import _agrupar_timeline_ssr, _partir_texto_dispositivo

__all__ = [
    'ContextoWeb',
    '_agrupar_timeline_ssr',
    '_montar_csp',
    '_origem_https_segura',
    '_partir_texto_dispositivo',
    '_url_https_segura',
    'registrar_rotas_leitor',
    'registrar_rotas_publicas',
    'registrar_rotas_revisao',
    'registrar_seguranca_e_erros',
]
