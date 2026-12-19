"""Rotas HTTP da camada auxiliar 'Entenda melhor com IA' (`POST /api/ia/explicar` — S5)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from flask import Flask, Response, jsonify, request

from ..contas.auth_firebase import sincronizar_usuario_login
from ..contas.modelos import calcular_direitos_plano, competencia_utc
from ..contas.repositorio import (
    CircuitBreakerIAError,
    ConflitoCorrecaoError,
    CotaIAEsgotadaError,
    LimitePlanoExcedidoError,
)
from ..contas.rotas_conta import GerenciadorSessaoFirebase, _validar_csrf_sessao
from .cliente_gemini import (
    ClienteGeminiError,
    ClienteGeminiProtocol,
    ClienteGeminiVertex,
)
from .schema_estudo_ia import ContextoFlashcardsIA
from .schema_explicacao import LOCATION_VERTEX_PADRAO, MODELO_GEMINI_PADRAO
from .schema_treino import BANCAS_VALIDAS
from .servico_explicacao import (
    LIMITE_GLOBAL_IA_PADRAO,
    ServicoExplicacaoIA,
    carregar_contexto_julgado,
)
from .servico_pro_plus import (
    LIMITE_GLOBAL_DEDICADA_PADRAO,
    AcessoProPlusObrigatorioError,
    DiscursivaNaoEncontradaError,
    LimiteTurnosTutorError,
    ServicoDiscursivaIA,
    ServicoTutorIA,
)
from .servico_treino import (
    CacheIndisponivelError,
    ServicoFlashcardsIA,
    ServicoPanoramaIA,
    ServicoTreinoIA,
    carregar_contexto_panorama,
    carregar_contexto_treino,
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
            app.config.get(
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES',
                app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO),
            )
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

    @app.post('/api/ia/treinar')
    def api_ia_treinar() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre ou crie sua conta gratuita para treinar por banca com IA.',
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
        julgado_raw = corpo.get('julgado_id')
        julgado_id = str(julgado_raw).strip() if julgado_raw else None
        banca = str(corpo.get('banca') or 'cebraspe').strip().lower()
        if not dispositivo_id:
            return jsonify({'erro': 'Campo dispositivo_id é obrigatório.', 'codigo': 400}), 400
        if banca not in BANCAS_VALIDAS:
            return (
                jsonify(
                    {
                        'erro': f'Banca inválida. Escolha entre: {", ".join(BANCAS_VALIDAS)}.',
                        'codigo': 400,
                    }
                ),
                400,
            )

        ctx = carregar_contexto_treino(dispositivo_id, julgado_id, caminho_banco=db_path())
        if ctx is None:
            return (
                jsonify({'erro': 'Dispositivo ou julgado não encontrado.', 'codigo': 404}),
                404,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        limite_global = int(
            app.config.get(
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES',
                app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO),
            )
        )
        servico = ServicoTreinoIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_mes=limite_global,
        )
        try:
            resultado = servico.gerar_ou_obter_bateria(
                usuario=usuario, direitos=direitos, ctx=ctx, banca=banca
            )
        except CacheIndisponivelError:
            return jsonify(
                {'erro': 'Serviço indisponível. Nenhum crédito foi descontado.', 'codigo': 503}
            ), 503
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia_tipo(
                usuario.uid, competencia_utc(), 'treinos', limite=direitos.cota_treino_mensal
            )
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 429,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                        'uso_treino': uso_atual.to_dict(),
                    }
                ),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de novas gerações atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except (ClienteGeminiError, ValueError) as exc:
            app.logger.warning('Falha ao gerar treino IA (%s/%s): %s', dispositivo_id, banca, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível gerar a bateria de treino agora. '
                        'Nenhum crédito foi descontado da sua cota.',
                        'codigo': 502,
                    }
                ),
                502,
            )
        return jsonify(resultado), 200

    @app.post('/api/ia/treinar/reportar')
    def api_ia_treinar_reportar() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            return jsonify({'erro': 'Serviço de contas indisponível.', 'codigo': 503}), 503

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        chave_cache = str(corpo.get('chave_cache') or '').strip()
        dispositivo_slug = str(corpo.get('dispositivo_slug') or '').strip()
        banca = str(corpo.get('banca') or '').strip().lower()
        motivo = str(corpo.get('motivo') or '').strip()
        julgado_raw = corpo.get('julgado_id')
        julgado_id = str(julgado_raw).strip() if julgado_raw else None
        try:
            questao_indice = int(corpo.get('questao_indice') or 0)
        except (TypeError, ValueError):
            questao_indice = 0

        if not chave_cache or not dispositivo_slug or not motivo:
            return (
                jsonify(
                    {
                        'erro': 'Campos chave_cache, dispositivo_slug e motivo são obrigatórios.',
                        'codigo': 400,
                    }
                ),
                400,
            )
        servico = ServicoTreinoIA(repo=repo, cliente_gemini=None)
        try:
            rep = servico.registrar_reporte(
                uid_autor=ident.uid,
                chave_cache=chave_cache,
                dispositivo_slug=dispositivo_slug,
                banca=banca or 'cebraspe',
                questao_indice=questao_indice,
                motivo=motivo,
                julgado_id=julgado_id,
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'ok': True, 'reporte': rep.to_dict()}), 201

    @app.post('/api/ia/panorama')
    def api_ia_panorama() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre ou crie sua conta gratuita para gerar o Panorama STF.',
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
        if not dispositivo_id:
            return jsonify({'erro': 'Campo dispositivo_id é obrigatório.', 'codigo': 400}), 400

        ctx = carregar_contexto_panorama(dispositivo_id, caminho_banco=db_path())
        if ctx is None:
            return (
                jsonify(
                    {
                        'erro': 'Dispositivo não encontrado ou com menos de 2 julgados.',
                        'codigo': 404,
                    }
                ),
                404,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        limite_global = int(
            app.config.get(
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES',
                app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO),
            )
        )
        servico = ServicoPanoramaIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_mes=limite_global,
        )
        try:
            resultado = servico.gerar_ou_obter_panorama(usuario=usuario, direitos=direitos, ctx=ctx)
        except CacheIndisponivelError:
            return jsonify(
                {'erro': 'Serviço indisponível. Nenhum crédito foi descontado.', 'codigo': 503}
            ), 503
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia_tipo(
                usuario.uid, competencia_utc(), 'panoramas', limite=direitos.cota_panorama_mensal
            )
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 429,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                        'uso_panorama': uso_atual.to_dict(),
                    }
                ),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de novas gerações atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except (ClienteGeminiError, ValueError) as exc:
            app.logger.warning('Falha ao gerar panorama IA (%s): %s', dispositivo_id, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível gerar o panorama agora. '
                        'Nenhum crédito foi descontado da sua cota.',
                        'codigo': 502,
                    }
                ),
                502,
            )
        return jsonify(resultado), 200

    @app.post('/api/ia/flashcards')
    def api_ia_flashcards() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre ou crie sua conta gratuita para gerar flashcards com IA.',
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
        julgado_raw = corpo.get('julgado_id')
        julgado_id = str(julgado_raw).strip() if julgado_raw else None
        usar_grifos = bool(corpo.get('usar_grifos', True))
        caderno_raw = corpo.get('caderno_id')
        caderno_id = str(caderno_raw).strip() if caderno_raw else None
        if not dispositivo_id:
            return jsonify({'erro': 'Campo dispositivo_id é obrigatório.', 'codigo': 400}), 400

        ctx_tr = carregar_contexto_treino(dispositivo_id, julgado_id, caminho_banco=db_path())
        if ctx_tr is None:
            return (
                jsonify({'erro': 'Dispositivo ou julgado não encontrado.', 'codigo': 404}),
                404,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )

        grifos_textos: list[str] = []
        if usar_grifos:
            grifos_textos = [
                m.texto_selecionado
                for m in repo.listar_marcacoes(usuario.uid)
                if m.dispositivo_slug == ctx_tr.dispositivo_slug
            ]

        ctx_fc = ContextoFlashcardsIA(
            dispositivo_id=ctx_tr.dispositivo_id,
            dispositivo_slug=ctx_tr.dispositivo_slug,
            dispositivo_rotulo=ctx_tr.dispositivo_rotulo,
            dispositivo_texto=ctx_tr.dispositivo_texto,
            julgado_id=ctx_tr.julgado_id,
            titulo_julgado=ctx_tr.titulo_julgado,
            sintese_julgado=ctx_tr.sintese,
            vinculante=ctx_tr.vinculante,
            grifos_textos=grifos_textos,
            cat_curto=ctx_tr.cat_curto,
            tema=ctx_tr.tema,
        )
        limite_global = int(
            app.config.get(
                'IA_LIMITE_GLOBAL_COMPARTILHADA_MES',
                app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO),
            )
        )
        servico = ServicoFlashcardsIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_mes=limite_global,
        )
        try:
            resultado = servico.gerar_e_salvar(
                usuario=usuario, direitos=direitos, ctx=ctx_fc, caderno_id=caderno_id
            )
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia_tipo(
                usuario.uid, competencia_utc(), 'flashcards', limite=direitos.cota_flashcards_mensal
            )
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 429,
                        'requer_pro': not direitos.eh_pro,
                        'url_planos': '/planos',
                        'uso_flashcards': uso_atual.to_dict(),
                    }
                ),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de novas gerações atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except (ClienteGeminiError, ValueError) as exc:
            app.logger.warning('Falha ao gerar flashcards IA (%s): %s', dispositivo_id, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível gerar os flashcards agora. '
                        'Nenhum crédito foi descontado da sua cota.',
                        'codigo': 502,
                    }
                ),
                502,
            )
        return jsonify(resultado), 201

    @app.post('/api/ia/tutor')
    def api_ia_tutor() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre na sua conta para usar o Tutor Tira-Dúvidas.',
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

        dispositivo_id = str(
            corpo.get('dispositivo_id') or corpo.get('dispositivo_slug') or ''
        ).strip()
        mensagem = str(corpo.get('mensagem') or '').strip()
        sessao_id = str(corpo.get('sessao_id') or '').strip() or None
        if not dispositivo_id or not mensagem:
            return (
                jsonify(
                    {'erro': 'Campos dispositivo_id e mensagem são obrigatórios.', 'codigo': 400}
                ),
                400,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        limite_ded = int(
            app.config.get('IA_LIMITE_GLOBAL_DEDICADA_MES', LIMITE_GLOBAL_DEDICADA_PADRAO)
        )
        servico = ServicoTutorIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_dedicada_mes=limite_ded,
        )
        try:
            resultado = servico.perguntar(
                usuario=usuario,
                direitos=direitos,
                dispositivo_id_ou_slug=dispositivo_id,
                mensagem=mensagem,
                sessao_id=sessao_id,
                caminho_banco=db_path(),
            )
        except AcessoProPlusObrigatorioError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro_plus': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        except LookupError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except (ValueError, LimiteTurnosTutorError) as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia_tipo(
                usuario.uid, competencia_utc(), 'tutor', limite=direitos.cota_tutor_mensal
            )
            return (
                jsonify({'erro': str(exc), 'codigo': 429, 'uso_ia': uso_atual.to_dict()}),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de IA dedicada atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except ClienteGeminiError as exc:
            app.logger.warning('Falha no Tutor IA (%s): %s', dispositivo_id, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível responder agora. Tente novamente em instantes.',
                        'codigo': 502,
                    }
                ),
                502,
            )
        return jsonify(resultado), 200

    @app.post('/api/ia/discursiva/gerar')
    def api_ia_discursiva_gerar() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre na sua conta para gerar questões discursivas.',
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

        dispositivo_id = str(
            corpo.get('dispositivo_id') or corpo.get('dispositivo_slug') or ''
        ).strip()
        banca = str(corpo.get('banca') or 'fgv').strip().lower()
        nivel = str(corpo.get('nivel') or 'intermediario').strip().lower()
        if not dispositivo_id:
            return jsonify({'erro': 'Campo dispositivo_id é obrigatório.', 'codigo': 400}), 400

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        limite_ded = int(
            app.config.get('IA_LIMITE_GLOBAL_DEDICADA_MES', LIMITE_GLOBAL_DEDICADA_PADRAO)
        )
        servico = ServicoDiscursivaIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_dedicada_mes=limite_ded,
        )
        try:
            resultado = servico.gerar(
                usuario=usuario,
                direitos=direitos,
                dispositivo_id_ou_slug=dispositivo_id,
                banca=banca,
                nivel=nivel,
                caminho_banco=db_path(),
            )
        except AcessoProPlusObrigatorioError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro_plus': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        except LookupError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de IA dedicada atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except (ClienteGeminiError, ValueError) as exc:
            app.logger.warning('Falha ao gerar discursiva (%s): %s', dispositivo_id, exc)
            return (
                jsonify(
                    {'erro': 'Não foi possível gerar a questão discursiva agora.', 'codigo': 502}
                ),
                502,
            )
        return jsonify(resultado), 201

    @app.post('/api/ia/discursiva/corrigir')
    def api_ia_discursiva_corrigir() -> tuple[Response, int]:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return (
                jsonify(
                    {
                        'erro': 'Entre na sua conta para corrigir questões discursivas.',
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

        disc_id = str(corpo.get('discursiva_id') or '').strip()
        resposta = str(corpo.get('resposta') or '').strip()
        if not disc_id or not resposta:
            return (
                jsonify(
                    {'erro': 'Campos discursiva_id e resposta são obrigatórios.', 'codigo': 400}
                ),
                400,
            )

        usuario = repo.obter_usuario(ident.uid) or sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        limite_ded = int(
            app.config.get('IA_LIMITE_GLOBAL_DEDICADA_MES', LIMITE_GLOBAL_DEDICADA_PADRAO)
        )
        servico = ServicoDiscursivaIA(
            repo=repo,
            cliente_gemini=gerenciador_ia.obter_cliente(),
            limite_global_dedicada_mes=limite_ded,
        )
        try:
            resultado = servico.corrigir(
                usuario=usuario,
                direitos=direitos,
                discursiva_id=disc_id,
                resposta_usuario=resposta,
            )
        except AcessoProPlusObrigatorioError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro_plus': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        except ConflitoCorrecaoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 409}), 409
        except DiscursivaNaoEncontradaError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except CotaIAEsgotadaError as exc:
            uso_atual = repo.obter_uso_ia_tipo(
                usuario.uid,
                competencia_utc(),
                'discursiva',
                limite=direitos.cota_discursiva_mensal,
            )
            return (
                jsonify({'erro': str(exc), 'codigo': 429, 'uso_ia': uso_atual.to_dict()}),
                429,
            )
        except CircuitBreakerIAError as exc:
            return (
                jsonify(
                    {
                        'erro': 'Limite mensal temporário de IA dedicada atingido.',
                        'detalhe': str(exc),
                        'codigo': 503,
                    }
                ),
                503,
            )
        except ClienteGeminiError as exc:
            app.logger.warning('Falha ao corrigir discursiva (%s): %s', disc_id, exc)
            return (
                jsonify(
                    {
                        'erro': 'Não foi possível corrigir agora. Nenhum crédito foi descontado.',
                        'codigo': 502,
                    }
                ),
                502,
            )
        return jsonify(resultado), 200
