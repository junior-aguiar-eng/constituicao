"""Rotas HTTP da camada auxiliar 'Entenda melhor com IA' (`POST /api/ia/explicar` — S5)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from flask import Flask, Response, jsonify, request

from ..contas.auth_firebase import sincronizar_usuario_login
from ..contas.modelos import calcular_direitos_plano, competencia_utc
from ..contas.repositorio import CircuitBreakerIAError, CotaIAEsgotadaError
from ..contas.rotas_conta import GerenciadorSessaoFirebase, _validar_csrf_sessao
from .cliente_gemini import (
    ClienteGeminiError,
    ClienteGeminiProtocol,
    ClienteGeminiVertex,
)
from .schema_explicacao import LOCATION_VERTEX_PADRAO, MODELO_GEMINI_PADRAO
from .servico_explicacao import (
    LIMITE_GLOBAL_IA_PADRAO,
    ServicoExplicacaoIA,
    carregar_contexto_julgado,
)


class GerenciadorIAExplicacao:
    """Resolve cliente Vertex AI (`gemini-4-hydrogen`) reutilizável ou mock de teste."""

    def __init__(self, app: Flask) -> None:
        self._app = app
        self._cliente_cache: ClienteGeminiProtocol | None = None

    def obter_cliente(self) -> ClienteGeminiProtocol | None:
        injetado = self._app.config.get('IA_CLIENTE_GEMINI')
        if injetado is not None:
            return injetado
        if self._cliente_cache is not None:
            return self._cliente_cache

        project = str(self._app.config.get('IA_VERTEX_PROJECT') or '').strip()
        api_key = str(self._app.config.get('GEMINI_API_KEY') or '').strip()
        if not project and not api_key:
            return None

        location = (
            str(self._app.config.get('IA_VERTEX_LOCATION') or LOCATION_VERTEX_PADRAO).strip()
            or LOCATION_VERTEX_PADRAO
        )
        modelo = (
            str(self._app.config.get('IA_MODELO_GEMINI') or MODELO_GEMINI_PADRAO).strip()
            or MODELO_GEMINI_PADRAO
        )
        thinking_level = (
            str(self._app.config.get('IA_THINKING_LEVEL') or 'LOW').strip().upper() or 'LOW'
        )
        max_output_tokens = int(self._app.config.get('IA_MAX_OUTPUT_TOKENS') or 6144)
        self._cliente_cache = ClienteGeminiVertex(
            project=project or None,
            location=location,
            modelo=modelo,
            api_key=api_key or None,
            thinking_level=thinking_level,
            max_output_tokens=max_output_tokens,
        )
        return self._cliente_cache


def registrar_rotas_ia(
    app: Flask,
    gerenciador_auth: GerenciadorSessaoFirebase,
    gerenciador_ia: GerenciadorIAExplicacao,
    *,
    db_path: Callable[[], Path],
) -> None:
    """Registra `POST /api/ia/explicar` (sessão + CSRF + `Cache-Control: private, no-store`)."""

    @app.post('/api/ia/explicar')
    def api_ia_explicar() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre ou crie sua conta gratuita para usar Entenda melhor com IA.',
                        'codigo': 401,
                        'requer_login': True,
                        'url_entrar': '/entrar',
                    }
                ),
                401,
            )

        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        dispositivo_id = str(corpo.get('dispositivo_id') or '').strip()
        julgado_id = str(corpo.get('julgado_id') or '').strip()
        if not dispositivo_id or not julgado_id:
            return (
                jsonify(
                    {'erro': 'Campos dispositivo_id e julgado_id são obrigatórios.', 'codigo': 400}
                ),
                400,
            )

        ctx = carregar_contexto_julgado(dispositivo_id, julgado_id, caminho_banco=db_path())
        if ctx is None:
            return (
                jsonify(
                    {'erro': 'Julgado ou dispositivo constitucional não encontrado.', 'codigo': 404}
                ),
                404,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario,
            cota_gratuito=c_free,
            cota_pro=c_pro,
            cota_b2b=c_b2b,
        )
        limite_global = int(
            app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO)
        )
        servico = ServicoExplicacaoIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_mes=limite_global,
        )

        try:
            resultado = servico.explicar(usuario=usuario, direitos=direitos, ctx=ctx)
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia(
                usuario.uid, competencia_utc(), limite=direitos.cota_ia_mensal
            )
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 429,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                        'uso_ia': uso_atual.to_dict(),
                    }
                ),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de novas gerações atingido. '
                        'Explicações já cacheadas continuam disponíveis normalmente.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except (ClienteGeminiError, ValueError) as exc:
            app.logger.warning('Falha ao gerar explicação IA (%s): %s', ctx.julgado_id, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível gerar a explicação agora. '
                        'Nenhum crédito foi descontado da sua cota.',
                        'codigo': 502,
                    }
                ),
                502,
            )

        return jsonify(resultado), 200
