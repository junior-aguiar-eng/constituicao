"""Painel do Proprietário (`/admin*` e `/api/admin/*`) com RBAC `owner` e auditoria (Etapa S4)."""

from .rotas_admin import registrar_rotas_admin

__all__ = ['registrar_rotas_admin']
