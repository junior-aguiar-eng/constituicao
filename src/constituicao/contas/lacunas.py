"""Lacunas respondidas, com acertos guardados e revisão espaçada (S25, ADR-0015)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

from ..consultas import obter_dispositivo_por_slug
from .modelos import DireitosPlano, RevisaoLacunas, Usuario, data_hoje_iso
from .repositorio import RepositorioContas
from .rotas_conta import _validar_csrf_sessao


def _inteiro(valor: Any) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError('Resultado de lacunas inválido.')
    return valor


def registrar_rotas_lacunas(
    app: Flask,
    *,
    carregar_contexto: Callable[[], tuple[Any, Usuario, DireitosPlano, RepositorioContas] | None],
    db_path: Callable[[], Path],
) -> None:
    """Registra `/api/conta/lacunas/<slug>`."""

    def _erro(mensagem: str, codigo: int) -> tuple[Response, int]:
        return jsonify({'erro': mensagem, 'codigo': codigo}), codigo

    @app.post('/api/conta/lacunas/<slug>')
    def api_conta_registrar_lacunas(slug: str) -> tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return _erro('Autenticação obrigatória.', 401)
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return _erro('Token CSRF ausente ou inválido.', 403)
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return _erro('Corpo JSON obrigatório.', 400)
        disp = obter_dispositivo_por_slug(slug, caminho_banco=db_path())
        if disp is None:
            return _erro('Dispositivo constitucional não encontrado.', 404)
        _, usuario, _, repo = ctx
        revisao = repo.obter_revisao_lacunas(usuario.uid, disp['slug']) or RevisaoLacunas(
            dispositivo_slug=disp['slug'],
            dispositivo_rotulo=disp['rotulo_completo'],
            secao_id=disp['secao_id'],
        )
        try:
            revisao.registrar_rodada(
                total=_inteiro(corpo.get('total')), acertos=_inteiro(corpo.get('acertos'))
            )
        except ValueError as exc:
            return _erro(str(exc), 400)
        repo.salvar_revisao_lacunas(usuario.uid, revisao)
        resposta: dict[str, Any] = {'ok': True, 'proxima_revisao_em': revisao.proxima_revisao_em}
        if corpo.get('fila') is True:
            pendentes = repo.listar_revisoes_lacunas(usuario.uid, ate=data_hoje_iso())
            resposta['pendentes'] = len(pendentes)
            resposta['proximo'] = (
                {
                    'slug': pendentes[0].dispositivo_slug,
                    'secao_id': pendentes[0].secao_id,
                    'rotulo': pendentes[0].dispositivo_rotulo,
                }
                if pendentes
                else None
            )
        return jsonify(resposta), 200

    @app.delete('/api/conta/lacunas/<slug>')
    def api_conta_remover_lacunas(slug: str) -> tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return _erro('Autenticação obrigatória.', 401)
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return _erro('Token CSRF ausente ou inválido.', 403)
        ctx[3].remover_revisao_lacunas(ctx[1].uid, slug)
        return jsonify({'ok': True}), 200
