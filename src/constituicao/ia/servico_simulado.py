"""Simulado montado só com questões que já existem em `questoes_ia` (S25, ADR-0015).

Este módulo não recebe cliente de IA: não há caminho que gere questão nova.
"""

from __future__ import annotations

import dataclasses
import random
import secrets
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

from ..contas.modelos import DireitosPlano, Usuario, competencia_utc
from ..contas.repositorio import CotaIAEsgotadaError, RepositorioContas
from ..contas.rotas_conta import _validar_csrf_sessao
from ..editorial import situacoes_do_julgado
from .schema_treino import (
    BANCAS_VALIDAS,
    VERSAO_TEMPLATE_TREINO,
    ContextoTreinoIA,
    gerar_hash_treino,
)
from .servico_treino import ServicoTreinoIA, carregar_contexto_treino

QUANTIDADES_SIMULADO: tuple[int, ...] = (5, 10, 20)
VALIDADE_INDICE_SEGUNDOS = 600
SITUACOES_FORA_DO_SIMULADO = frozenset({'superado', 'superado_em_parte'})


@dataclasses.dataclass(frozen=True, slots=True)
class BateriaDisponivel:
    chave: str
    hash_fonte: str
    banca: str
    secao_id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    julgado_id: str | None


def usa_precedente_superado(ctx: ContextoTreinoIA) -> bool:
    """Verdadeiro se a fonte da questão inclui precedente registrado como superado."""
    ids = [ctx.julgado_id] if ctx.julgado_id else []
    ids += [str(p['julgado_id']) for p in ctx.precedentes_vinculantes]
    return any(
        situacao['tipo'] in SITUACOES_FORA_DO_SIMULADO
        for jid in ids
        for situacao in situacoes_do_julgado(jid, ctx.dispositivo_slug)
    )


def indexar_baterias(
    repo: RepositorioContas, *, caminho_banco: Path | None = None
) -> list[BateriaDisponivel]:
    """Baterias em cache cuja fonte não mudou e que não dependem de precedente superado."""
    disponiveis = []
    for chave, hash_fonte, versao in repo.listar_resumo_cache_ia(ServicoTreinoIA.COLECAO_CACHE):
        partes = chave.split('__')
        if len(partes) != 4 or versao != VERSAO_TEMPLATE_TREINO or partes[2] not in BANCAS_VALIDAS:
            continue
        dispositivo_id, alvo, banca, _ = partes
        ctx = carregar_contexto_treino(
            dispositivo_id, None if alvo == 'dispositivo' else alvo, caminho_banco=caminho_banco
        )
        if (
            ctx is None
            or gerar_hash_treino(ctx, banca) != hash_fonte
            or usa_precedente_superado(ctx)
        ):
            continue
        disponiveis.append(
            BateriaDisponivel(
                chave=chave,
                hash_fonte=hash_fonte,
                banca=banca,
                secao_id=ctx.secao_id,
                dispositivo_slug=ctx.dispositivo_slug,
                dispositivo_rotulo=ctx.dispositivo_rotulo,
                julgado_id=ctx.julgado_id,
            )
        )
    return disponiveis


def montar_questoes(
    repo: RepositorioContas,
    baterias: list[BateriaDisponivel],
    quantidade: int,
    *,
    sorteio: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Sorteia uma questão de cada bateria antes de repetir a origem."""
    rnd = sorteio or random.SystemRandom()
    filas: list[tuple[BateriaDisponivel, list[tuple[int, dict[str, Any]]]]] = []
    for bateria in rnd.sample(baterias, min(len(baterias), quantidade)):
        item = repo.obter_cache_ia_generico(ServicoTreinoIA.COLECAO_CACHE, bateria.chave)
        # O item pode ter sido trocado ou invalidado depois do índice
        if item is None or item.hash_fonte != bateria.hash_fonte:
            continue
        questoes = list(enumerate(item.conteudo.get('questoes') or []))
        rnd.shuffle(questoes)
        filas.append((bateria, questoes))
    escolhidas: list[dict[str, Any]] = []
    while len(escolhidas) < quantidade and any(questoes for _, questoes in filas):
        for bateria, questoes in filas:
            if questoes and len(escolhidas) < quantidade:
                indice, questao = questoes.pop()
                escolhidas.append(
                    {
                        **questao,
                        'indice': indice,
                        'chave_cache': bateria.chave,
                        'dispositivo_slug': bateria.dispositivo_slug,
                        'dispositivo_rotulo': bateria.dispositivo_rotulo,
                        'julgado_id': bateria.julgado_id,
                    }
                )
    rnd.shuffle(escolhidas)
    return escolhidas


class IndiceSimulado:
    """Índice em memória, renovado a cada dez minutos para poupar leituras do Firestore."""

    def __init__(self, db_path: Callable[[], Path]) -> None:
        self._db_path = db_path
        self._baterias: list[BateriaDisponivel] = []
        self._lido_em: float | None = None

    def obter(self, repo: RepositorioContas) -> list[BateriaDisponivel]:
        agora = time.monotonic()
        if self._lido_em is None or agora - self._lido_em > VALIDADE_INDICE_SEGUNDOS:
            self._baterias = indexar_baterias(repo, caminho_banco=self._db_path())
            self._lido_em = agora
        return self._baterias

    def contagem(self, repo: RepositorioContas) -> dict[str, dict[str, int]]:
        """Conjuntos de questões por título e banca."""
        contagem: dict[str, Counter[str]] = {}
        for b in self.obter(repo):
            contagem.setdefault(b.secao_id, Counter())[b.banca] += 1
        return {secao: dict(bancas) for secao, bancas in contagem.items()}


def registrar_rotas_simulado(
    app: Flask,
    *,
    indice: IndiceSimulado,
    carregar_contexto: Callable[[], tuple[Any, Usuario, DireitosPlano, RepositorioContas] | None],
) -> None:
    """Registra `POST /api/conta/simulado`."""

    def _erro(mensagem: str, codigo: int, **extra: Any) -> tuple[Response, int]:
        return jsonify({'erro': mensagem, 'codigo': codigo, **extra}), codigo

    @app.post('/api/conta/simulado')
    def api_conta_montar_simulado() -> tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return _erro('Autenticação obrigatória.', 401)
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return _erro('Token CSRF ausente ou inválido.', 403)
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return _erro('Corpo JSON obrigatório.', 400)
        banca = str(corpo.get('banca') or '')
        secao = str(corpo.get('secao_id') or '')
        quantidade = corpo.get('quantidade')
        if banca not in BANCAS_VALIDAS or quantidade not in QUANTIDADES_SIMULADO:
            return _erro('Escolha a banca e a quantidade de questões.', 400)
        _, usuario, direitos, repo = ctx
        baterias = [
            b for b in indice.obter(repo) if b.banca == banca and (not secao or b.secao_id == secao)
        ]
        questoes = montar_questoes(repo, baterias, quantidade)
        if not questoes:
            return _erro('Ainda não há questões prontas para esse título e essa banca.', 404)
        try:
            uso, _ = repo.reservar_cota_ia_tipo(
                usuario.uid,
                competencia_utc(),
                f'simulado-{secrets.token_hex(6)}',
                'treinos',
                limite=direitos.cota_treino_mensal,
            )
        except CotaIAEsgotadaError:
            return _erro(
                'Os treinos deste mês acabaram. O simulado usa um treino da sua cota.',
                429,
                cota_esgotada=True,
                url_planos='/planos',
            )
        resposta = jsonify({'banca': banca, 'questoes': questoes, 'uso_treino': uso.to_dict()})
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200
