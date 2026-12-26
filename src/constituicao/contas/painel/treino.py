"""APIs de clonagem de trilha curada, respostas de treino, Caderno de Erros e flashcards."""

from __future__ import annotations

import csv
import hashlib
import io
import secrets
from typing import Any

from flask import Flask, Response, jsonify, make_response, request

from ...consultas import obter_dispositivo_por_slug, slugs_do_artigo
from ..modelos import (
    RESPOSTA_EM_BRANCO,
    Caderno,
    ErroTreino,
    ItemCaderno,
    TentativaQuestao,
    agora_utc_iso,
    aplicar_revisao_sm2,
    flashcard_de_erro,
)
from ..repositorio import LimitePlanoExcedidoError, RecursoNaoEncontradoError
from ..rotas_conta import _validar_csrf_sessao
from ..trilhas_curadas import obter_trilha_curada
from .contexto import ContextoPainelConta


def registrar_rotas_treino_conta(app: Flask, painel: ContextoPainelConta) -> None:
    """Registra APIs de treino, Caderno de Erros, flashcards e clonagem de trilha."""

    @app.post('/api/conta/trilhas/<trilha_id>/clonar')
    def api_conta_clonar_trilha(trilha_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF inválido ou ausente.', 'codigo': 403}), 403
        _, usuario, direitos, repo = ctx
        if not direitos.pode_clonar_trilhas:
            return jsonify(
                {
                    'erro': 'Clonar trilhas prontas é um recurso exclusivo do Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ), 403

        trilha = obter_trilha_curada(trilha_id)
        if trilha is None:
            return jsonify({'erro': 'Trilha curada não encontrada.', 'codigo': 404}), 404

        itens: list[ItemCaderno] = []
        agora = agora_utc_iso()
        for slug in trilha.dispositivos_slugs[: direitos.limite_itens_caderno]:
            disp = obter_dispositivo_por_slug(slug, caminho_banco=painel.db_path())
            if disp is None:
                continue
            itens.append(
                ItemCaderno(
                    dispositivo_slug=disp['slug'],
                    rotulo_completo=disp['rotulo_completo'],
                    secao_id=disp['secao_id'],
                    adicionado_em=agora,
                )
            )
        if not itens:
            return jsonify(
                {'erro': 'Nenhum dispositivo da trilha foi localizado na base.', 'codigo': 404}
            ), 404

        caderno = Caderno(
            id=f'cad-{secrets.token_hex(6)}',
            titulo=trilha.titulo[:80],
            itens=itens,
            criado_em=agora,
            atualizado_em=agora,
        )
        try:
            salvo = repo.criar_caderno(
                usuario.uid, caderno, limite_cadernos=direitos.limite_cadernos
            )
        except LimitePlanoExcedidoError as exc:
            return jsonify(
                {
                    'erro': str(exc),
                    'codigo': 403,
                    'limite_atingido': True,
                    'url_planos': '/planos',
                }
            ), 403
        return jsonify({'ok': True, 'caderno': salvo.to_dict(), 'trilha_id': trilha.trilha_id}), 201

    @app.post('/api/conta/treino/responder')
    def api_conta_treino_responder() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        dispositivo_slug = str(corpo.get('dispositivo_slug') or '').strip()
        banca = str(corpo.get('banca') or 'cebraspe').strip().lower()
        resposta_usuario = str(corpo.get('resposta_usuario') or '').strip().upper()
        gabarito = str(corpo.get('gabarito') or '').strip().upper()
        alternativas = corpo.get('alternativas') if banca != 'cebraspe' else []
        enunciado = str(corpo.get('enunciado') or '').strip()
        comentario = str(corpo.get('comentario') or '').strip()
        pegadinha = str(corpo.get('pegadinha') or '').strip()
        erro_causal = str(corpo.get('erro_causal') or 'regra_desconhecida').strip()
        questao_hash = str(corpo.get('questao_hash') or '').strip()
        chave_cache = str(corpo.get('chave_cache') or '').strip()
        julgado_raw = corpo.get('julgado_id')
        julgado_id = str(julgado_raw).strip() if julgado_raw else None

        if not dispositivo_slug or not resposta_usuario or not gabarito or not enunciado:
            return jsonify(
                {'erro': 'Dados incompletos para registrar resposta.', 'codigo': 400}
            ), 400

        acertou = resposta_usuario == gabarito
        em_branco = resposta_usuario == RESPOSTA_EM_BRANCO
        if em_branco and banca != 'cebraspe':
            return jsonify(
                {'erro': 'Resposta em branco só é aceita em itens Certo/Errado.', 'codigo': 400}
            ), 400
        disp = obter_dispositivo_por_slug(dispositivo_slug, caminho_banco=painel.db_path())
        rotulo = disp['rotulo_completo'] if disp else dispositivo_slug
        secao_id = disp['secao_id'] if disp else ''
        tentativa = str(corpo.get('tentativa_id') or secrets.token_hex(16))
        qhash_efetivo = (
            questao_hash
            or hashlib.sha256(f'{dispositivo_slug}|{banca}|{enunciado}'.encode()).hexdigest()[:16]
        )
        resultado_tentativa = 'acerto' if acertou else ('branco' if em_branco else 'erro')
        tentativa_salva = repo.registrar_tentativa_questao(
            usuario.uid,
            TentativaQuestao(
                questao_hash=qhash_efetivo,
                dispositivo_slug=dispositivo_slug,
                dispositivo_rotulo=rotulo,
                secao_id=secao_id,
                banca=banca,
                ultimo_resultado=resultado_tentativa,
                ultima_resposta=resposta_usuario,
                gabarito=gabarito,
                chave_cache=chave_cache,
                julgado_id=julgado_id,
                erro_causal=erro_causal if resultado_tentativa == 'erro' else '',
                ultima_tentativa_id=tentativa,
            ),
        )
        erro_salvo: dict[str, Any] | None = None
        if not acertou:
            identificador = hashlib.sha256(tentativa.encode()).hexdigest()[:32]
            erro_obj = ErroTreino(
                id=f'err-{identificador}',
                dispositivo_slug=dispositivo_slug,
                dispositivo_rotulo=rotulo,
                secao_id=secao_id,
                banca=banca,
                questao_hash=qhash_efetivo,
                enunciado=enunciado,
                resposta_usuario=resposta_usuario,
                gabarito=gabarito,
                comentario=comentario,
                pegadinha=pegadinha,
                erro_causal=erro_causal,
                julgado_id=julgado_id,
                alternativas=alternativas if isinstance(alternativas, list) else [],
            )
            erro_salvo = repo.salvar_erro_treino(usuario.uid, erro_obj).to_dict()

        return jsonify(
            {
                'ok': True,
                'acertou': acertou,
                'erro_registrado': erro_salvo,
                'tentativa': tentativa_salva.to_dict(),
            }
        ), 200

    @app.get('/api/conta/treino/erros')
    def api_conta_treino_erros() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        slug = (request.args.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Informe o dispositivo.', 'codigo': 400}), 400
        slugs = {slug}
        if (request.args.get('escopo') or '').strip().lower() == 'artigo':
            slugs |= slugs_do_artigo(slug, caminho_banco=painel.db_path())
        erros = [
            {
                'id': e.id,
                'dispositivo_slug': e.dispositivo_slug,
                'dispositivo_rotulo': e.dispositivo_rotulo,
                'banca': e.banca,
                'enunciado': e.enunciado,
                'status': e.status,
                'causa': e.rotulo_causa,
            }
            for e in repo.listar_erros_treino(usuario.uid)
            if e.dispositivo_slug in slugs
        ]
        return jsonify({'erros': erros, 'total': len(erros)}), 200

    @app.patch('/api/conta/erros/<erro_id>')
    def api_conta_atualizar_erro(erro_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        alteracoes = {k: corpo[k] for k in ('status', 'causa_aluno', 'adiar_dias') if k in corpo}
        try:
            atualizado = repo.atualizar_erro_treino(usuario.uid, erro_id, alteracoes)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'ok': True, 'erro': atualizado.to_dict()}), 200

    @app.post('/api/conta/erros/<erro_id>/flashcard')
    def api_conta_erro_para_flashcard(erro_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, direitos, repo = ctx
        erro = next((e for e in repo.listar_erros_treino(usuario.uid) if e.id == erro_id), None)
        if erro is None:
            return jsonify({'erro': 'Registro de erro não encontrado.', 'codigo': 404}), 404
        card_id = f'fc-{erro.id}'
        existente = repo.obter_flashcard(usuario.uid, card_id)
        if existente is not None:
            return jsonify({'ok': True, 'flashcard': existente.to_dict(), 'ja_existia': True}), 200
        card = flashcard_de_erro(erro, card_id)
        try:
            salvos = repo.salvar_flashcards(
                usuario.uid, [card], limite_ativos=direitos.limite_flashcards_ativos
            )
        except LimitePlanoExcedidoError as exc:
            return jsonify(
                {'erro': str(exc), 'codigo': 403, 'limite_atingido': True, 'url_planos': '/planos'}
            ), 403
        return jsonify({'ok': True, 'flashcard': salvos[0].to_dict(), 'ja_existia': False}), 201

    @app.post('/api/conta/flashcards/<card_id>/revisar')
    def api_conta_revisar_flashcard(card_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        qualidade = str(corpo.get('qualidade') or '').strip().lower()
        card = repo.obter_flashcard(usuario.uid, card_id)
        if card is None:
            return jsonify({'erro': 'Flashcard não encontrado.', 'codigo': 404}), 404
        try:
            atualizado = aplicar_revisao_sm2(card, qualidade)
            salvo = repo.atualizar_flashcard(usuario.uid, atualizado)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'ok': True, 'flashcard': salvo.to_dict()}), 200

    @app.delete('/api/conta/flashcards/<card_id>')
    def api_conta_remover_flashcard(card_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_flashcard(usuario.uid, card_id)
        return jsonify({'ok': True}), 200

    @app.get('/api/conta/flashcards/exportar-anki')
    def api_conta_exportar_anki() -> tuple[Response, int] | Response:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        if not direitos.pode_exportar_anki:
            return jsonify(
                {
                    'erro': 'A exportação de flashcards para o Anki é exclusiva do Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ), 403
        caderno_id = (request.args.get('caderno_id') or '').strip() or None
        cards = repo.listar_flashcards(usuario.uid, caderno_id=caderno_id)
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\n')
        writer.writerow(['Frente', 'Verso', 'Tags'])
        for c in cards:
            tags = ['cf88', c.dispositivo_slug, c.tipo]
            if c.julgado_id:
                tags.append(c.julgado_id)
            writer.writerow([c.frente, c.verso, ' '.join(t for t in tags if t)])
        csv_bytes = ('\ufeff' + buf.getvalue()).encode('utf-8')
        resp = make_response(csv_bytes)
        resp.headers['Content-Type'] = 'text/csv; charset=utf-8'
        resp.headers['Content-Disposition'] = (
            'attachment; filename="constituicao-flashcards-anki.csv"'
        )
        resp.headers['Cache-Control'] = 'private, no-store'
        return resp
