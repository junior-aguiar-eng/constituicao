"""Rotas do Painel de Revisão Editorial (`/revisao*` e `/api/revisao/*`)."""

from __future__ import annotations

import hmac
import secrets
import sqlite3
from typing import Any

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from ..consultas import obter_dispositivo_por_slug
from ..contas.servicos_conta import avaliar_alertas_pos_revisao, obter_notificador_alertas_env
from ..db import SchemaIncompativelError
from ..ingestao import CATEGORIAS_MAPA
from ..persistencia_gcs import PersistenciaGCSError
from ..vigilancia.editorial import (
    CandidatoNaoEncontradoError,
    ConflitoEditorialError,
    EditorialError,
    buscar_vinculos_publicados,
    decidir_candidato,
    detalhar_candidato,
    listar_candidatos,
    remover_vinculo_publicado,
    resumo_execucoes_vigilancia,
)
from .contexto import ContextoWeb
from .ssr import _parse_int_param


def registrar_rotas_revisao(app: Flask, web: ContextoWeb) -> None:
    """Registra autenticação editorial, painel `/revisao` e APIs `/api/revisao/*`."""

    def _painel_editorial_habilitado() -> bool:
        return bool(web.token_revisao_configurado() or web.gerenciador_auth.auth_habilitado())

    def _exigir_api_revisao() -> tuple[Response, int] | None:
        token_cfg = web.token_revisao_configurado()
        if not _painel_editorial_habilitado():
            return jsonify(
                {
                    'erro': (
                        'Painel editorial bloqueado: defina CONSTITUICAO_REVISAO_TOKEN '
                        'ou habilite o Firebase Auth antes de acessar a revisão.'
                    ),
                    'codigo': 503,
                }
            ), 503
        if token_cfg and web.bearer_valido(token_cfg):
            return None
        if web.revisor_editorial_atual() is not None:
            return None
        if web.gerenciador_auth.obter_identidade_atual() is not None:
            return jsonify(
                {'erro': 'Permissão editorial (editor ou owner) obrigatória.', 'codigo': 403}
            ), 403
        return jsonify({'erro': 'Autenticação editorial obrigatória.', 'codigo': 401}), 401

    @app.route('/revisao/entrar', methods=['GET', 'POST'])
    def revisao_entrar() -> Response | tuple[str, int] | str:
        token_cfg = web.token_revisao_configurado()
        if not token_cfg:
            abort(503)

        erro_login: str | None = None
        status_code = 200
        if request.method == 'POST':
            ip = web.ip_cliente()
            if web.login_bloqueado(ip):
                erro_login = (
                    'Muitas tentativas inválidas consecutivas. '
                    'Aguarde 15 minutos antes de tentar novamente.'
                )
                status_code = 429
            else:
                token_enviado = (request.form.get('token') or '').strip()
                revisor = (request.form.get('revisor') or '').strip() or 'Editor'
                if token_enviado and hmac.compare_digest(token_cfg, token_enviado):
                    web.limpar_falhas_login(ip)
                    session['revisao_autenticado'] = True
                    session['revisor'] = revisor[:80]
                    session['csrf_token'] = secrets.token_urlsafe(32)
                    return redirect(url_for('revisao_painel'), code=302)
                web.registrar_falha_login(ip)
                erro_login = 'Token editorial inválido.'
                status_code = 401

        return render_template('revisao_login.html', erro=erro_login), status_code

    @app.post('/revisao/sair')
    def revisao_sair() -> Response:
        if not web.validar_csrf(request.form.get('csrf_token')):
            abort(403)
        session.pop('revisao_autenticado', None)
        session.pop('revisor', None)
        session.pop('csrf_token', None)
        return redirect(url_for('revisao_entrar'), code=302)

    @app.get('/revisao')
    def revisao_painel() -> Response | str:
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = web.revisor_editorial_atual()
        if revisor_info is None:
            if web.gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
            if web.token_revisao_configurado():
                return redirect(url_for('revisao_entrar'), code=302)
            return redirect(url_for('pagina_entrar', proximo='/revisao'), code=302)

        estado_filtro = (request.args.get('estado') or 'pendente').strip()
        prioridade_filtro = (request.args.get('prioridade') or 'todas').strip()
        fonte_filtro = (request.args.get('fonte') or 'todas').strip()
        q_pub = (request.args.get('q_pub') or '').strip()
        aviso = (request.args.get('aviso') or '').strip() or None
        erro = (request.args.get('erro') or '').strip() or None

        lista = listar_candidatos(
            estado=estado_filtro,
            prioridade=prioridade_filtro,
            fonte=fonte_filtro,
            limite=60,
            caminho_banco=web.db_path(),
        )
        resumo_exec = resumo_execucoes_vigilancia(limite=8, caminho_banco=web.db_path())
        vinculos_pub = (
            buscar_vinculos_publicados(q_pub, limite=30, caminho_banco=web.db_path())
            if q_pub
            else []
        )

        return render_template(
            'revisao.html',
            revisor=revisor_info[0],
            csrf_token=web.garantir_csrf(),
            estado_filtro=estado_filtro,
            prioridade_filtro=prioridade_filtro,
            fonte_filtro=fonte_filtro,
            q_pub=q_pub,
            vinculos_publicados=vinculos_pub,
            contagens=lista['contagens'],
            candidatos=lista['candidatos'],
            execucoes=resumo_exec['execucoes'],
            categorias_stf=list(CATEGORIAS_MAPA.keys()),
            aviso=aviso,
            erro=erro,
        )

    def _disparar_alertas_pos_aprovacao(res: Any) -> int:
        """Notifica assinantes Pro com alertas correspondentes sem bloquear a aprovação."""
        if getattr(res, 'decisao', None) != 'aprovado' or not getattr(
            res, 'dispositivo_slug', None
        ):
            return 0
        repo = web.gerenciador_auth.obter_repositorio()
        notificador = app.config.get('NOTIFICADOR_ALERTAS') or obter_notificador_alertas_env()
        if repo is None or notificador is None:
            return 0
        try:
            disp = obter_dispositivo_por_slug(
                str(res.dispositivo_slug), caminho_banco=web.db_path()
            )
            if disp is None:
                return 0
            det = detalhar_candidato(str(res.candidato_chave), caminho_banco=web.db_path()) or {}
            cand = det.get('candidato') if isinstance(det.get('candidato'), dict) else {}
            titulo = str(cand.get('titulo') or res.julgado_id or res.candidato_chave)
            sintese = str(cand.get('sintese') or '')
            return avaliar_alertas_pos_revisao(
                repo=repo,
                notificador=notificador,
                base_url=web.base_url_publica(),
                dispositivo_slug=disp['slug'],
                dispositivo_rotulo=disp['rotulo_completo'],
                secao_id=disp['secao_id'],
                julgado_id=str(res.julgado_id or ''),
                julgado_titulo=titulo,
                sintese=sintese,
                vinculante=bool(cand.get('vinculante', True)),
            )
        except Exception as exc:
            app.logger.warning('Falha ao disparar alertas pós-revisão: %s', exc)
            return 0

    @app.post('/revisao/decidir')
    def revisao_decidir_form() -> Response:
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = web.revisor_editorial_atual()
        if revisor_info is None:
            if web.gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
            return redirect(url_for('revisao_entrar'), code=302)
        if not web.validar_csrf(request.form.get('csrf_token')):
            abort(403)

        chave = (request.form.get('chave') or '').strip()
        decisao = (request.form.get('decisao') or '').strip()
        disp_select = (request.form.get('dispositivo_id_select') or '').strip()
        disp_manual = (request.form.get('dispositivo_id_final') or '').strip()
        disp_final = disp_manual or disp_select or None
        motivo = (request.form.get('motivo') or '').strip() or None
        categoria_stf = (request.form.get('categoria_stf') or '').strip() or None
        revisor = revisor_info[0]

        try:
            res = decidir_candidato(
                chave,
                decisao=decisao,
                revisor=revisor,
                dispositivo_id_final=disp_final,
                motivo=motivo,
                categoria_stf=categoria_stf,
                caminho_banco=web.db_path(),
            )
            erro_gcs: str | None = None
            try:
                web.sincronizar_gcs(web.db_path())
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                app.logger.warning('Falha ao sincronizar snapshot GCS após revisão: %s', exc_gcs)
                erro_gcs = (
                    'Decisão gravada localmente, mas a sincronização do snapshot com o GCS '
                    f'falhou ({exc_gcs}). Verifique os logs antes de reciclar a instância.'
                )
            msg = f'Decisão registrada ({res.decisao}) para {res.candidato_chave}' + (
                f' em /cf/{res.dispositivo_slug}.' if res.dispositivo_slug else '.'
            )
            _disparar_alertas_pos_aprovacao(res)
            if erro_gcs:
                return redirect(url_for('revisao_painel', aviso=msg, erro=erro_gcs), code=302)
            return redirect(url_for('revisao_painel', aviso=msg), code=302)
        except EditorialError as exc:
            return redirect(url_for('revisao_painel', erro=str(exc)), code=302)

    @app.post('/revisao/remover-publicado')
    def revisao_remover_publicado_form() -> Response:
        if not _painel_editorial_habilitado():
            abort(503)
        revisor_info = web.revisor_editorial_atual()
        if revisor_info is None:
            if web.gerenciador_auth.obter_identidade_atual() is not None:
                abort(403)
            return redirect(url_for('revisao_entrar'), code=302)
        if not web.validar_csrf(request.form.get('csrf_token')):
            abort(403)

        disp_id = (request.form.get('dispositivo_id') or '').strip()
        julg_id = (request.form.get('julgado_id') or '').strip()
        motivo = (request.form.get('motivo') or '').strip()
        q_pub = (request.form.get('q_pub') or '').strip()

        try:
            res = remover_vinculo_publicado(
                dispositivo_id=disp_id,
                julgado_id=julg_id,
                revisor=revisor_info[0],
                motivo=motivo,
                caminho_banco=web.db_path(),
            )
            erro_gcs: str | None = None
            try:
                web.sincronizar_gcs(web.db_path())
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                app.logger.warning('Falha ao sincronizar snapshot GCS após remoção: %s', exc_gcs)
                erro_gcs = (
                    'Julgado removido localmente, mas a sincronização do snapshot com o GCS '
                    f'falhou ({exc_gcs}).'
                )
            aviso = f"Julgado '{res['julgado_titulo']}' removido de /cf/{res['dispositivo_slug']}."
            return redirect(
                url_for('revisao_painel', q_pub=q_pub, aviso=aviso, erro=erro_gcs),
                code=302,
            )
        except (ValueError, LookupError) as exc:
            return redirect(
                url_for('revisao_painel', q_pub=q_pub, erro=str(exc)),
                code=302,
            )

    @app.post('/api/revisao/publicados/remover')
    def api_revisao_remover_publicado() -> Response | tuple[Response, int]:
        erro_auth = _exigir_api_revisao()
        if erro_auth is not None:
            return erro_auth
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        revisor_info = web.revisor_editorial_atual()
        revisor = str(
            corpo.get('revisor') or (revisor_info[0] if revisor_info else 'Editor')
        ).strip()
        try:
            res = remover_vinculo_publicado(
                dispositivo_id=str(corpo.get('dispositivo_id') or ''),
                julgado_id=str(corpo.get('julgado_id') or ''),
                revisor=revisor,
                motivo=str(corpo.get('motivo') or ''),
                caminho_banco=web.db_path(),
            )
            sincronizado = True
            aviso_gcs: str | None = None
            try:
                web.sincronizar_gcs(web.db_path())
            except (
                PersistenciaGCSError,
                OSError,
                sqlite3.Error,
                SchemaIncompativelError,
            ) as exc_gcs:
                sincronizado = False
                aviso_gcs = f'Falha ao sincronizar snapshot GCS: {exc_gcs}'
                app.logger.warning(
                    'Falha ao sincronizar snapshot GCS após remoção API: %s', exc_gcs
                )
            return jsonify({**res, 'gcs_sincronizado': sincronizado, 'aviso_gcs': aviso_gcs}), 200
        except LookupError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

    @app.get('/api/revisao/candidatos')
    def api_revisao_listar() -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        try:
            limite = _parse_int_param('limite', 50, minimo=1, maximo=200)
            dados = listar_candidatos(
                estado=(request.args.get('estado') or 'pendente').strip(),
                prioridade=(request.args.get('prioridade') or 'todas').strip(),
                fonte=(request.args.get('fonte') or 'todas').strip(),
                limite=limite,
                caminho_banco=web.db_path(),
            )
        except (ValueError, EditorialError) as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify(dados)

    @app.get('/api/revisao/candidatos/<path:chave>')
    def api_revisao_detalhar(chave: str) -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        det = detalhar_candidato(chave, caminho_banco=web.db_path())
        if det is None:
            return jsonify({'erro': 'Candidato não encontrado.', 'codigo': 404}), 404
        return jsonify(det)

    @app.get('/api/revisao/execucoes')
    def api_revisao_execucoes() -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio
        try:
            limite = _parse_int_param('limite', 15, minimo=1, maximo=50)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify(resumo_execucoes_vigilancia(limite=limite, caminho_banco=web.db_path()))

    @app.post('/api/revisao/candidatos/<path:chave>/decisao')
    def api_revisao_decidir(chave: str) -> tuple[Response, int] | Response:
        bloqueio = _exigir_api_revisao()
        if bloqueio is not None:
            return bloqueio

        token_cfg = web.token_revisao_configurado()
        usou_bearer = bool(token_cfg and web.bearer_valido(token_cfg))
        if not usou_bearer and not web.validar_csrf(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        revisor_sessao = (web.revisor_editorial_atual() or ('', ''))[0]
        revisor = str(corpo.get('revisor') or revisor_sessao or '').strip()
        try:
            res = decidir_candidato(
                chave,
                decisao=str(corpo.get('decisao') or ''),
                revisor=revisor,
                dispositivo_id_final=corpo.get('dispositivo_id_final'),
                motivo=corpo.get('motivo'),
                categoria_stf=corpo.get('categoria_stf'),
                caminho_banco=web.db_path(),
            )
        except CandidatoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ConflitoEditorialError as exc:
            return jsonify({'erro': str(exc), 'codigo': 409}), 409
        except EditorialError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        payload = res.como_dict()
        payload['alertas_notificados'] = _disparar_alertas_pos_aprovacao(res)
        try:
            sha_gcs = web.sincronizar_gcs(web.db_path())
            payload['sincronizado_gcs'] = True
            if sha_gcs:
                payload['sha256_gcs'] = sha_gcs
        except (PersistenciaGCSError, OSError, sqlite3.Error, SchemaIncompativelError) as exc_gcs:
            app.logger.warning('Falha ao sincronizar snapshot GCS após revisão API: %s', exc_gcs)
            payload['sincronizado_gcs'] = False
            payload['aviso_gcs'] = f'Falha ao sincronizar snapshot com o GCS: {exc_gcs}'
        return jsonify(payload), 200
