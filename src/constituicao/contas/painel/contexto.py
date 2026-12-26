"""Contexto compartilhado e auxiliares de apresentação das rotas `/conta*`."""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Response, jsonify, request

from ...billing.rotas_billing import GerenciadorBillingStripe
from ...ia.servico_banco_questoes import IndiceBancoQuestoes
from ...ia.servico_simulado import IndiceSimulado
from ..auth_firebase import IdentidadeFirebase, sincronizar_usuario_login
from ..modelos import DireitosPlano, FlashcardEstudo, Usuario, calcular_direitos_plano
from ..repositorio import RepositorioContas
from ..rotas_conta import GerenciadorSessaoFirebase

FRASE_CONFIRMACAO_EXCLUSAO = 'EXCLUIR MINHA CONTA'

ROTULO_PLANO: dict[str, str] = {
    'gratuito': 'Plano Gratuito',
    'pro_mensal': 'Pro Mensal',
    'pro_anual': 'Pro Anual (Cartão)',
    'pro_pix_anual': 'Pro Anual (Pix)',
    'pro_plus_mensal': 'Pro+ Aprovação Mensal',
    'pro_plus_anual': 'Pro+ Aprovação Anual',
    'pro_plus_pix_anual': 'Pro+ Aprovação Anual (Pix)',
    'b2b': 'Institucional / B2B',
}

ROTULO_STATUS: dict[str, str] = {
    'inativo': 'Gratuito',
    'ativo': 'Ativo',
    'em_atraso': 'Pagamento pendente (carência)',
    'cancelado': 'Cancelado',
    'cortesia': 'Cortesia ativa',
}

ROTULOS_TIPO_FLASHCARD: dict[str, str] = {
    'omissao_cloze': 'Lacuna',
    'pergunta_resposta': 'Pergunta',
    'caso_curto': 'Caso prático',
    'erro_treino': 'Caderno de Erros',
    'conceito': 'Conceito',
}

_CLOZE_RE = re.compile(r'\{\{c\d+::(.*?)(?:::[^}]*)?\}\}', re.S)


def _fatiar_cloze(texto: str) -> tuple[list[dict[str, Any]], bool]:
    partes: list[dict[str, Any]] = []
    pos = 0
    tem_cloze = False
    for m in _CLOZE_RE.finditer(texto):
        tem_cloze = True
        if m.start() > pos:
            partes.append({'texto': texto[pos : m.start()], 'oculto': False})
        partes.append({'texto': m.group(1), 'oculto': True})
        pos = m.end()
    if pos < len(texto) or not partes:
        partes.append({'texto': texto[pos:], 'oculto': False})
    return partes, tem_cloze


def _rotulo_data_flashcard(proxima_iso: str, hoje_iso: str) -> tuple[str, str]:
    if not proxima_iso or len(proxima_iso) < 10:
        return 'Hoje', 'hoje'
    data = proxima_iso[:10]
    if data < hoje_iso:
        return 'Atrasado', 'atrasado'
    if data == hoje_iso:
        return 'Hoje', 'hoje'
    try:
        amanha = (dt.date.fromisoformat(hoje_iso[:10]) + dt.timedelta(days=1)).isoformat()
    except ValueError:
        amanha = ''
    if data == amanha:
        return 'Amanhã', 'agendado'
    return f'Em {data[8:10]}/{data[5:7]}', 'agendado'


def _preparar_flashcards_ui(
    cards: list[FlashcardEstudo],
    hoje_iso: str,
) -> list[dict[str, Any]]:
    ordenados = sorted(
        cards,
        key=lambda c: (0 if c.proxima_revisao_em <= hoje_iso else 1, c.proxima_revisao_em, c.id),
    )
    saida: list[dict[str, Any]] = []
    for c in ordenados:
        partes, tem_cloze = _fatiar_cloze(c.frente)
        status_rotulo, estado_chave = _rotulo_data_flashcard(c.proxima_revisao_em, hoje_iso)
        frente_plana = ''.join(str(p['texto']) for p in partes)
        saida.append(
            {
                'id': c.id,
                'dispositivo_slug': c.dispositivo_slug,
                'dispositivo_rotulo': c.dispositivo_rotulo or c.dispositivo_slug,
                'julgado_id': c.julgado_id,
                'tipo': c.tipo,
                'tipo_rotulo': ROTULOS_TIPO_FLASHCARD.get(c.tipo, 'Cartão'),
                'pendente': c.proxima_revisao_em <= hoje_iso,
                'status_rotulo': status_rotulo,
                'estado_chave': estado_chave,
                'frente_partes': partes,
                'tem_cloze': tem_cloze,
                'verso': c.verso,
                'busca': f'{c.dispositivo_rotulo} {frente_plana} {c.verso}'.lower(),
            }
        )
    return saida


def _formatar_data_iso_br(valor: str | None) -> str | None:
    if not valor or len(valor) < 10:
        return None
    partes = valor[:10].split('-')
    if len(partes) != 3:
        return None
    return f'{partes[2]}/{partes[1]}/{partes[0]}'


def _parse_int_opcional(nome: str, minimo: int, maximo: int) -> int | None:
    bruto = (request.args.get(nome) or '').strip()
    if not bruto:
        return None
    try:
        val = int(bruto)
    except ValueError as exc:
        raise ValueError(f"Parâmetro '{nome}' deve ser um inteiro válido.") from exc
    if val < minimo or val > maximo:
        raise ValueError(f"Parâmetro '{nome}' deve estar entre {minimo} e {maximo}.")
    return val


@dataclasses.dataclass(slots=True)
class ContextoPainelConta:
    """Dependências compartilhadas entre os módulos de rotas do painel `/conta*`."""

    gerenciador_auth: GerenciadorSessaoFirebase
    gerenciador_billing: GerenciadorBillingStripe
    db_path: Callable[[], Path]
    base_url_publica: Callable[[], str]
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]]
    indice_simulado: IndiceSimulado
    indice_banco: IndiceBancoQuestoes

    def carregar_autenticado(
        self,
    ) -> tuple[IdentidadeFirebase, Usuario, DireitosPlano, RepositorioContas] | None:
        ident = self.gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return None
        repo = self.gerenciador_auth.obter_repositorio()
        if repo is None:
            return None
        usuario = repo.obter_usuario(ident.uid)
        if usuario is None:
            usuario = sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = self.gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario,
            cota_gratuito=c_free,
            cota_pro=c_pro,
            cota_b2b=c_b2b,
        )
        return ident, usuario, direitos, repo

    def erro_requer_pro(self, recurso: str) -> tuple[Response, int]:
        return (
            jsonify(
                {
                    'erro': f'{recurso} disponível no Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ),
            403,
        )
