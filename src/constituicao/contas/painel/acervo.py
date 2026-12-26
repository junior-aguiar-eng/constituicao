"""APIs do acervo na CF/88: leitor, grifos, estudados, cadernos, favoritos, notas e alertas."""

from __future__ import annotations

import secrets

from flask import Flask, Response, jsonify, request

from ...consultas import (
    listar_secoes,
    obter_artigos_slugs_por_secao,
    obter_dispositivo_por_slug,
)
from ..modelos import (
    COR_MARCACAO_PADRAO,
    LIMITE_CARACTERES_NOTA,
    TIPOS_ALERTA_VALIDOS,
    Alerta,
    Caderno,
    Estudado,
    Favorito,
    ItemCaderno,
    Marcacao,
    Nota,
    data_hoje_iso,
)
from ..repositorio import LimitePlanoExcedidoError, RecursoNaoEncontradoError
from ..rotas_conta import _validar_csrf_sessao
from .contexto import ContextoPainelConta


def registrar_rotas_acervo_conta(app: Flask, painel: ContextoPainelConta) -> None:
    """Registra APIs de leitor, grifos, estudados, cadernos, favoritos, notas e alertas."""

    @app.get('/api/conta/leitor-estado')
    def api_conta_leitor_estado() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        secao_id = (request.args.get('secao_id') or '').strip() or None
        favoritos = [f.dispositivo_slug for f in repo.listar_favoritos(usuario.uid)]
        notas = {n.dispositivo_slug: n.conteudo_md for n in repo.listar_notas(usuario.uid)}
        estudados_todos = repo.listar_estudados(usuario.uid)
        estudados = [
            e.dispositivo_slug
            for e in estudados_todos
            if secao_id is None or e.secao_id == secao_id
        ]
        artigos_por_secao = obter_artigos_slugs_por_secao(caminho_banco=painel.db_path())
        slugs_estudados_todos = {e.dispositivo_slug for e in estudados_todos}
        total_artigos_global = sum(len(v) for v in artigos_por_secao.values())
        artigos_est_global = sum(
            len(slugs & slugs_estudados_todos) for slugs in artigos_por_secao.values()
        )
        progresso_global = {
            'artigos_estudados': artigos_est_global,
            'total_artigos': total_artigos_global,
            'dispositivos_estudados': len(estudados_todos),
            'percentual': (
                round((artigos_est_global / total_artigos_global) * 100)
                if total_artigos_global > 0
                else 0
            ),
        }
        progresso_secao: dict[str, int] | None = None
        if secao_id:
            slugs_art_sec = artigos_por_secao.get(secao_id, set())
            slugs_est_sec = set(estudados)
            total_art_sec = len(slugs_art_sec)
            est_art_sec = len(slugs_art_sec & slugs_est_sec)
            progresso_secao = {
                'artigos_estudados': est_art_sec,
                'total_artigos': total_art_sec,
                'dispositivos_estudados': len(slugs_est_sec),
                'percentual': (round((est_art_sec / total_art_sec) * 100) if total_art_sec else 0),
            }
        marcacoes = [m.to_dict() for m in repo.listar_marcacoes(usuario.uid, secao_id=secao_id)]
        cadernos = repo.listar_cadernos(usuario.uid)
        cadernos_resumo = [
            {
                'id': c.id,
                'titulo': c.titulo,
                'slugs': [i.dispositivo_slug for i in c.itens],
            }
            for c in cadernos
        ]
        return (
            jsonify(
                {
                    'favoritos': favoritos,
                    'notas': notas,
                    'estudados': estudados,
                    'progresso_secao': progresso_secao,
                    'progresso_global': progresso_global,
                    'marcacoes': marcacoes,
                    'cadernos_resumo': cadernos_resumo,
                    'direitos': direitos.to_dict(),
                }
            ),
            200,
        )

    # --- APIs de Grifos / Marcações (S6.2) ---

    @app.get('/api/conta/marcacoes')
    def api_conta_listar_marcacoes() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        secao_id = (request.args.get('secao_id') or '').strip() or None
        itens = [m.to_dict() for m in repo.listar_marcacoes(usuario.uid, secao_id=secao_id)]
        return (
            jsonify(
                {
                    'marcacoes': itens,
                    'total': len(itens),
                    'limite_marcacoes': direitos.limite_marcacoes,
                    'cores_permitidas': list(direitos.cores_marcacao_permitidas),
                }
            ),
            200,
        )

    @app.post('/api/conta/marcacoes')
    def api_conta_criar_marcacao() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400
        disp = obter_dispositivo_por_slug(slug, caminho_banco=painel.db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        _, usuario, direitos, repo = ctx
        cor = str(corpo.get('cor') or COR_MARCACAO_PADRAO).strip().lower()
        if cor not in direitos.cores_marcacao_permitidas:
            return painel.erro_requer_pro(f'Grifos na cor "{cor}" são recurso')

        substituir_raw = corpo.get('substituir_ids')
        substituir_ids = (
            [str(x).strip() for x in substituir_raw if str(x).strip()]
            if isinstance(substituir_raw, list)
            else []
        )

        try:
            marcacao = Marcacao(
                id=f'grf-{secrets.token_hex(6)}',
                dispositivo_slug=disp['slug'],
                secao_id=disp['secao_id'],
                rotulo_completo=disp['rotulo_completo'],
                posicao_inicio=int(corpo.get('posicao_inicio', -1)),
                posicao_fim=int(corpo.get('posicao_fim', -1)),
                texto_selecionado=str(corpo.get('texto_selecionado') or ''),
                cor=cor,
            )
        except (TypeError, ValueError) as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        try:
            salva = repo.salvar_marcacao(
                usuario.uid,
                marcacao,
                limite=direitos.limite_marcacoes,
                substituir_ids=substituir_ids,
            )
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'marcacao': salva.to_dict()}), 201

    @app.patch('/api/conta/marcacoes/<marcacao_id>')
    def api_conta_atualizar_cor_marcacao(marcacao_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        _, usuario, direitos, repo = ctx
        cor = str(corpo.get('cor') or '').strip().lower()
        if not cor:
            return jsonify({'erro': 'Campo cor obrigatório.', 'codigo': 400}), 400
        if cor not in direitos.cores_marcacao_permitidas:
            return painel.erro_requer_pro(f'Grifos na cor "{cor}" são recurso')

        try:
            atualizada = repo.atualizar_cor_marcacao(usuario.uid, marcacao_id.strip(), cor)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'marcacao': atualizada.to_dict()}), 200

    @app.delete('/api/conta/marcacoes/<marcacao_id>')
    def api_conta_remover_marcacao(marcacao_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_marcacao(usuario.uid, marcacao_id.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Dispositivos Estudados (S6.1) ---

    @app.post('/api/conta/estudados/<slug>')
    def api_conta_alternar_estudado(slug: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        disp = obter_dispositivo_por_slug(slug.strip(), caminho_banco=painel.db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        _, usuario, _, repo = ctx
        # Com `estudado` no corpo, o pedido diz como deve ficar; sem ele, alterna.
        desejado = (request.get_json(silent=True) or {}).get('estudado')
        if isinstance(desejado, bool):
            marcados = {e.dispositivo_slug for e in repo.listar_estudados(usuario.uid)}
            if (disp['slug'] in marcados) == desejado:
                return jsonify({'dispositivo_slug': disp['slug'], 'estudado': desejado}), 200
        estudado = Estudado(
            dispositivo_slug=disp['slug'],
            secao_id=disp['secao_id'],
            rotulo_completo=disp['rotulo_completo'],
        )
        ativo = repo.alternar_estudado(usuario.uid, estudado)
        if ativo:
            repo.registrar_sessao_estudo(
                usuario.uid,
                data_iso=data_hoje_iso(),
                segundos=0,
                dispositivos=1,
                pomodoros=0,
                sessoes=0,
            )
        return jsonify({'dispositivo_slug': disp['slug'], 'estudado': ativo}), 200

    @app.get('/api/conta/cadernos')
    def api_conta_listar_cadernos() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [c.to_dict() for c in repo.listar_cadernos(usuario.uid)]
        return (
            jsonify(
                {
                    'cadernos': itens,
                    'total': len(itens),
                    'limite_cadernos': direitos.limite_cadernos,
                    'limite_itens_caderno': direitos.limite_itens_caderno,
                }
            ),
            200,
        )

    @app.post('/api/conta/cadernos')
    def api_conta_criar_caderno() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        titulo = str(corpo.get('titulo') or '').strip()
        if not titulo:
            return jsonify({'erro': 'Título do caderno é obrigatório.', 'codigo': 400}), 400
        _, usuario, direitos, repo = ctx
        try:
            caderno = Caderno(id=f'cad-{secrets.token_hex(6)}', titulo=titulo)
            salvo = repo.criar_caderno(
                usuario.uid, caderno, limite_cadernos=direitos.limite_cadernos
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'caderno': salvo.to_dict()}), 201

    @app.patch('/api/conta/cadernos/<caderno_id>')
    def api_conta_renomear_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        titulo = str(corpo.get('titulo') or '').strip()
        if not titulo:
            return jsonify({'erro': 'Título do caderno é obrigatório.', 'codigo': 400}), 400
        _, usuario, _, repo = ctx
        try:
            atualizado = repo.renomear_caderno(usuario.uid, caderno_id.strip(), titulo)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'caderno': atualizado.to_dict()}), 200

    @app.delete('/api/conta/cadernos/<caderno_id>')
    def api_conta_remover_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_caderno(usuario.uid, caderno_id.strip())
        return jsonify({'ok': True}), 200

    @app.post('/api/conta/cadernos/<caderno_id>/itens')
    def api_conta_adicionar_item_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400
        disp = obter_dispositivo_por_slug(slug, caminho_banco=painel.db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        _, usuario, direitos, repo = ctx
        item = ItemCaderno(
            dispositivo_slug=disp['slug'],
            secao_id=disp['secao_id'],
            rotulo_completo=disp['rotulo_completo'],
        )
        try:
            atualizado = repo.adicionar_item_caderno(
                usuario.uid,
                caderno_id.strip(),
                item,
                limite_itens=direitos.limite_itens_caderno,
            )
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'caderno': atualizado.to_dict()}), 200

    @app.delete('/api/conta/cadernos/<caderno_id>/itens/<slug>')
    def api_conta_remover_item_caderno(caderno_id: str, slug: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        try:
            atualizado = repo.remover_item_caderno(usuario.uid, caderno_id.strip(), slug.strip())
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        return jsonify({'caderno': atualizado.to_dict()}), 200

    # --- APIs de Favoritos ---

    @app.get('/api/conta/favoritos')
    def api_conta_listar_favoritos() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [f.to_dict() for f in repo.listar_favoritos(usuario.uid)]
        return (
            jsonify(
                {
                    'favoritos': itens,
                    'total': len(itens),
                    'limite': direitos.limite_favoritos,
                }
            ),
            200,
        )

    @app.post('/api/conta/favoritos')
    def api_conta_salvar_favorito() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400

        disp = obter_dispositivo_por_slug(slug, caminho_banco=painel.db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        etiquetas_raw = corpo.get('etiquetas')
        if isinstance(etiquetas_raw, str):
            etiquetas = [e.strip() for e in etiquetas_raw.split(',') if e.strip()]
        elif isinstance(etiquetas_raw, list):
            etiquetas = [str(e).strip() for e in etiquetas_raw if str(e).strip()]
        else:
            etiquetas = []

        _, usuario, direitos, repo = ctx
        favorito = Favorito(
            dispositivo_slug=disp['slug'],
            dispositivo_id=disp['id'],
            rotulo_completo=disp['rotulo_completo'],
            secao_id=disp['secao_id'],
            etiquetas=etiquetas,
        )
        try:
            salvo = repo.salvar_favorito(usuario.uid, favorito, limite=direitos.limite_favoritos)
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'favorito': salvo.to_dict()}), 201

    @app.delete('/api/conta/favoritos/<slug>')
    def api_conta_remover_favorito(slug: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_favorito(usuario.uid, slug.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Notas Privadas (Pro) ---

    @app.get('/api/conta/notas')
    def api_conta_listar_notas() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [n.to_dict() for n in repo.listar_notas(usuario.uid)]
        return jsonify({'notas': itens, 'pode_notas': direitos.pode_notas}), 200

    @app.put('/api/conta/notas/<slug>')
    def api_conta_salvar_nota(slug: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if not direitos.pode_notas:
            return painel.erro_requer_pro('Anotações privadas sincronizadas')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        conteudo_md = str(corpo.get('conteudo_md') or '').strip()
        if not conteudo_md:
            return jsonify(
                {'erro': 'Conteúdo da anotação não pode ficar vazio.', 'codigo': 400}
            ), 400
        if len(conteudo_md) > LIMITE_CARACTERES_NOTA:
            return (
                jsonify(
                    {
                        'erro': f'Nota excede o limite de {LIMITE_CARACTERES_NOTA} caracteres.',
                        'codigo': 400,
                    }
                ),
                400,
            )

        disp = obter_dispositivo_por_slug(slug.strip(), caminho_banco=painel.db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        nota = Nota(
            dispositivo_slug=disp['slug'],
            rotulo_completo=disp['rotulo_completo'],
            conteudo_md=conteudo_md,
        )
        salva = repo.salvar_nota(usuario.uid, nota)
        return jsonify({'nota': salva.to_dict()}), 200

    @app.delete('/api/conta/notas/<slug>')
    def api_conta_remover_nota(slug: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_nota(usuario.uid, slug.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Alertas Personalizados (Pro) ---

    @app.get('/api/conta/alertas')
    def api_conta_listar_alertas() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [a.to_dict() for a in repo.listar_alertas(usuario.uid)]
        return jsonify({'alertas': itens, 'limite': direitos.limite_alertas}), 200

    @app.post('/api/conta/alertas')
    def api_conta_criar_alerta() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if direitos.limite_alertas <= 0:
            return painel.erro_requer_pro('Alertas personalizados do STF')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        tipo = str(corpo.get('tipo') or '').strip().lower()
        alvo = str(corpo.get('alvo') or '').strip()
        rotulo = str(corpo.get('rotulo') or '').strip()
        if tipo not in TIPOS_ALERTA_VALIDOS:
            return jsonify({'erro': 'Tipo de alerta inválido.', 'codigo': 400}), 400
        if not alvo or len(alvo) > 120:
            return jsonify(
                {'erro': 'Alvo do alerta obrigatório (máx. 120 chars).', 'codigo': 400}
            ), 400

        if tipo == 'dispositivo':
            disp = obter_dispositivo_por_slug(alvo, caminho_banco=painel.db_path())
            if disp is None:
                return jsonify(
                    {'erro': 'Dispositivo não encontrado para o alerta.', 'codigo': 404}
                ), 404
            alvo = disp['slug']
            rotulo = rotulo or disp['rotulo_completo']
        elif tipo == 'secao':
            secoes_mapa = {
                s['id']: s['rotulo_curto'] for s in listar_secoes(caminho_banco=painel.db_path())
            }
            if alvo not in secoes_mapa:
                return jsonify(
                    {'erro': 'Seção/Título não encontrado para o alerta.', 'codigo': 404}
                ), 404
            rotulo = rotulo or secoes_mapa[alvo]
        else:
            if len(alvo) < 2:
                return jsonify(
                    {'erro': 'Termo de alerta deve ter ao menos 2 caracteres.', 'codigo': 400}
                ), 400
            rotulo = rotulo or f'Termo: {alvo}'

        alerta = Alerta(
            alerta_id=f'al-{secrets.token_hex(6)}',
            tipo=tipo,
            alvo=alvo,
            rotulo=rotulo,
            ativo=True,
        )
        try:
            salvo = repo.salvar_alerta(usuario.uid, alerta, limite=direitos.limite_alertas)
        except LimitePlanoExcedidoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 403}), 403
        return jsonify({'alerta': salvo.to_dict()}), 201

    @app.patch('/api/conta/alertas/<alerta_id>')
    def api_conta_atualizar_alerta(alerta_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if direitos.limite_alertas <= 0:
            return painel.erro_requer_pro('Alertas personalizados do STF')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict) or not isinstance(corpo.get('ativo'), bool):
            return jsonify({'erro': 'Campo booleano ativo obrigatório.', 'codigo': 400}), 400

        existentes = {a.alerta_id: a for a in repo.listar_alertas(usuario.uid)}
        alvo = existentes.get(alerta_id.strip())
        if alvo is None:
            return jsonify({'erro': 'Alerta não encontrado.', 'codigo': 404}), 404
        alvo.ativo = bool(corpo['ativo'])
        salvo = repo.salvar_alerta(usuario.uid, alvo, limite=direitos.limite_alertas)
        return jsonify({'alerta': salvo.to_dict()}), 200

    @app.delete('/api/conta/alertas/<alerta_id>')
    def api_conta_remover_alerta(alerta_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_alerta(usuario.uid, alerta_id.strip())
        return jsonify({'ok': True}), 200
