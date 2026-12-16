"""Rotas de autenticação Firebase Auth, sessão `__session` e `/api/conta/me` (Etapa S1)."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable
from typing import Any

from flask import (
    Flask,
    Response,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
)

from .auth_firebase import (
    DURACAO_SESSAO_PADRAO,
    IdentidadeFirebase,
    ProvedorAuthFirebase,
    ProvedorAuthFirebaseReal,
    SessaoInvalidaError,
    sincronizar_usuario_login,
)
from .modelos import (
    COTA_IA_B2B_PADRAO,
    COTA_IA_GRATUITO_PADRAO,
    COTA_IA_PRO_PADRAO,
    Usuario,
    calcular_direitos_plano,
    competencia_utc,
)
from .repositorio import RepositorioContas


def _garantir_csrf_sessao() -> str:
    tok = session.get('csrf_token')
    if not tok:
        tok = secrets.token_urlsafe(32)
        session['csrf_token'] = tok
    return str(tok)


def _validar_csrf_sessao(recebido: str | None) -> bool:
    esperado = str(session.get('csrf_token') or '')
    return bool(esperado and recebido and hmac.compare_digest(esperado, recebido))


class GerenciadorSessaoFirebase:
    """Resolve provedor Firebase Auth, repositório Firestore e identidade da sessão atual."""

    def __init__(self, app: Flask) -> None:
        self._app = app
        self._auth_cache: ProvedorAuthFirebase | None = None
        self._repo_cache: RepositorioContas | None = None

    def auth_habilitado(self) -> bool:
        return bool(
            self._app.config.get('AUTH_FIREBASE_PROVEDOR')
            or str(self._app.config.get('FIREBASE_WEB_API_KEY') or '').strip()
        )

    def obter_provedor_auth(self) -> ProvedorAuthFirebase | None:
        injetado = self._app.config.get('AUTH_FIREBASE_PROVEDOR')
        if injetado is not None:
            return injetado
        if not self.auth_habilitado():
            return None
        if self._auth_cache is None:
            self._auth_cache = ProvedorAuthFirebaseReal()
        return self._auth_cache

    def obter_repositorio(self) -> RepositorioContas | None:
        injetado = self._app.config.get('CONTAS_REPO')
        if injetado is not None:
            return injetado
        if not self.auth_habilitado():
            return None
        if self._repo_cache is None:
            import firebase_admin
            from firebase_admin import firestore as fb_firestore

            from .repositorio_firestore import RepositorioFirestore

            if not firebase_admin._apps:
                firebase_admin.initialize_app()
            self._repo_cache = RepositorioFirestore(fb_firestore.client())
        return self._repo_cache

    def obter_identidade_atual(self) -> IdentidadeFirebase | None:
        fb_cookie = session.get('fb_session')
        if not fb_cookie or not isinstance(fb_cookie, str):
            return None
        provedor = self.obter_provedor_auth()
        if provedor is None:
            return None
        try:
            return provedor.verify_session_cookie(fb_cookie, check_revoked=True)
        except SessaoInvalidaError:
            return None

    def cotas_ia_config(self) -> tuple[int, int, int]:
        return (
            int(self._app.config.get('IA_COTA_GRATUITO', COTA_IA_GRATUITO_PADRAO)),
            int(self._app.config.get('IA_COTA_PRO', COTA_IA_PRO_PADRAO)),
            int(self._app.config.get('IA_COTA_B2B', COTA_IA_B2B_PADRAO)),
        )

    def montar_payload_conta(
        self,
        identidade: IdentidadeFirebase,
        usuario: Usuario,
        *,
        incluir_csrf: bool = True,
    ) -> dict[str, Any]:
        c_free, c_pro, c_b2b = self.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario,
            cota_gratuito=c_free,
            cota_pro=c_pro,
            cota_b2b=c_b2b,
        )
        repo = self.obter_repositorio()
        comp = competencia_utc()
        if repo is not None:
            uso_ia = repo.obter_uso_ia(usuario.uid, comp, limite=direitos.cota_ia_mensal)
        else:
            from .modelos import calcular_resumo_uso_ia

            uso_ia = calcular_resumo_uso_ia(
                competencia=comp,
                consumidos=0,
                limite=direitos.cota_ia_mensal,
                desbloqueados_mes=[],
            )
        payload: dict[str, Any] = {
            'autenticado': True,
            'auth_habilitado': True,
            'usuario': {
                'uid': usuario.uid,
                'email': usuario.email,
                'nome': usuario.nome,
                'papel': identidade.role
                if identidade.role in {'editor', 'owner'}
                else usuario.papel,
                'plano': usuario.plano,
                'status_assinatura': usuario.status_assinatura,
                'pro_ate': usuario.pro_ate,
                'carencia_ate': usuario.carencia_ate,
                'termos_aceitos_em': usuario.termos_aceitos_em,
                'lgpd_radar_optin': usuario.lgpd_radar_optin,
            },
            'direitos': direitos.to_dict(),
            'uso_ia': uso_ia.to_dict(),
        }
        if incluir_csrf:
            payload['csrf_token'] = _garantir_csrf_sessao()
        return payload


def registrar_rotas_auth(
    app: Flask,
    gerenciador: GerenciadorSessaoFirebase,
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]],
) -> None:
    """Registra `/entrar`, `/criar-conta`, `/recuperar-senha`, `/api/auth/*` e `/api/conta/me`."""

    def _config_firebase_publica() -> dict[str, str]:
        return {
            'apiKey': str(app.config.get('FIREBASE_WEB_API_KEY') or '').strip(),
            'authDomain': str(app.config.get('FIREBASE_AUTH_DOMAIN') or '').strip(),
            'projectId': str(app.config.get('FIREBASE_PROJECT_ID') or '').strip(),
        }

    def _renderizar_auth(modo: str, rota: str, titulo: str, descricao: str) -> Response:
        proximo = (request.args.get('proximo') or '').strip()
        if not proximo.startswith('/') or proximo.startswith('//'):
            proximo = '/titulo/titulo-1'
        if modo in {'entrar', 'criar'} and gerenciador.obter_identidade_atual() is not None:
            return make_response(redirect(proximo))
        seo = seo_pagina_simples(rota, titulo, descricao)
        return make_response(
            render_template(
                'auth_conta.html',
                modo=modo,
                proximo=proximo,
                saiu=request.args.get('saiu') == '1',
                firebase_config=_config_firebase_publica(),
                auth_habilitado=gerenciador.auth_habilitado(),
                **seo,
            )
        )

    @app.get('/entrar')
    def pagina_entrar() -> Response:
        return _renderizar_auth(
            'entrar',
            '/entrar',
            'Entrar na sua conta',
            'Acesse sua conta em Constituição e o Supremo para sincronizar favoritos, '
            'acompanhar sua cota mensal de IA e gerenciar seu Plano Pro.',
        )

    @app.get('/criar-conta')
    def pagina_criar_conta() -> Response:
        return _renderizar_auth(
            'criar',
            '/criar-conta',
            'Criar conta gratuita',
            'Crie sua conta gratuita para salvar dispositivos da CF/88 e experimentar '
            'o recurso Entenda melhor com IA.',
        )

    @app.get('/recuperar-senha')
    def pagina_recuperar_senha() -> Response:
        return _renderizar_auth(
            'recuperar',
            '/recuperar-senha',
            'Recuperar senha',
            'Receba um link seguro do Firebase Auth para redefinir sua senha de acesso.',
        )

    @app.post('/api/auth/sessao')
    def api_auth_sessao() -> tuple[Response, int]:
        if request.headers.get('X-Requested-With') != 'fetch':
            return jsonify({'erro': 'Cabeçalho de segurança ausente.', 'codigo': 403}), 403

        provedor = gerenciador.obter_provedor_auth()
        repo = gerenciador.obter_repositorio()
        if provedor is None or repo is None:
            return jsonify(
                {'erro': 'Autenticação Firebase não configurada neste ambiente.', 'codigo': 503}
            ), 503

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        id_token = str(corpo.get('idToken') or '').strip()
        if not id_token or len(id_token) > 8192:
            return jsonify(
                {'erro': 'Token de autenticação ausente ou inválido.', 'codigo': 400}
            ), 400

        aceitou_termos = bool(corpo.get('aceitouTermos', False))
        radar_optin = corpo.get('radarOptin')
        radar_optin_bool = bool(radar_optin) if isinstance(radar_optin, bool) else None

        try:
            identidade = provedor.verify_id_token(id_token)
            fb_session = provedor.create_session_cookie(id_token, expires_in=DURACAO_SESSAO_PADRAO)
        except SessaoInvalidaError as exc:
            return jsonify({'erro': str(exc), 'codigo': 401}), 401

        usuario = sincronizar_usuario_login(
            identidade,
            repo,
            aceitou_termos=aceitou_termos,
            radar_optin=radar_optin_bool,
        )
        session['fb_session'] = fb_session
        session['csrf_token'] = secrets.token_urlsafe(32)
        payload = gerenciador.montar_payload_conta(identidade, usuario, incluir_csrf=True)
        return jsonify(payload), 200

    @app.post('/api/auth/sair')
    def api_auth_sair() -> tuple[Response, int]:
        token_csrf = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token')
        if not _validar_csrf_sessao(token_csrf):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True) or {}
        if isinstance(corpo, dict) and corpo.get('revogar_dispositivos'):
            identidade = gerenciador.obter_identidade_atual()
            provedor = gerenciador.obter_provedor_auth()
            if identidade and provedor:
                provedor.revoke_refresh_tokens(identidade.uid)

        session.pop('fb_session', None)
        session.pop('revisao_autenticado', None)
        session.pop('revisor', None)
        session.pop('csrf_token', None)
        return jsonify({'ok': True}), 200

    @app.get('/api/conta/me')
    def api_conta_me() -> tuple[Response, int]:
        billing = app.extensions.get('billing_stripe')
        billing_ativo = bool(billing and billing.billing_habilitado())
        identidade = gerenciador.obter_identidade_atual()
        if identidade is None:
            return jsonify(
                {
                    'autenticado': False,
                    'auth_habilitado': gerenciador.auth_habilitado(),
                    'billing_habilitado': billing_ativo,
                }
            ), 200

        repo = gerenciador.obter_repositorio()
        if repo is None:
            return jsonify(
                {
                    'autenticado': False,
                    'auth_habilitado': False,
                    'billing_habilitado': billing_ativo,
                }
            ), 200

        usuario = repo.obter_usuario(identidade.uid)
        if usuario is None:
            usuario = sincronizar_usuario_login(identidade, repo)

        payload = gerenciador.montar_payload_conta(identidade, usuario, incluir_csrf=True)
        payload['billing_habilitado'] = billing_ativo
        return jsonify(payload), 200
