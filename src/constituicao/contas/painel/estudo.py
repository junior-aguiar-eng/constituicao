"""APIs de ritmo, hoje, cronômetro, sessões de estudo, dossiê e privacidade LGPD."""

from __future__ import annotations

import secrets

from flask import Flask, Response, jsonify, make_response, render_template, request, session

from ...consultas import (
    obter_dispositivo_por_slug,
    obter_timeline_dispositivo,
)
from ..modelos import (
    SessaoEstudo,
    agora_utc_iso,
    calcular_ritmo_estudo,
    competencia_utc,
    data_hoje_iso,
)
from ..rotas_conta import _validar_csrf_sessao
from ..servicos_conta import gerar_dossie_markdown
from ..trilhas_edital import carregar_dispositivos, rotulo_da_meta, trilha_do_dia
from .contexto import (
    FRASE_CONFIRMACAO_EXCLUSAO,
    ContextoPainelConta,
    _formatar_data_iso_br,
    _parse_int_opcional,
)


def registrar_rotas_estudo_e_privacidade(app: Flask, painel: ContextoPainelConta) -> None:
    """Registra APIs de ritmo, cronômetro, sessões, dossiê e direitos LGPD."""

    @app.get('/api/conta/ritmo-estudo')
    def api_conta_ritmo_estudo() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify(ritmo), 200

    @app.get('/api/conta/hoje')
    def api_conta_hoje() -> tuple[Response, int]:
        """Resumo do plano de hoje para o painel da capa (somente leitura, sem cache)."""
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        fila = repo.resumir_fila_revisao(usuario.uid, data_hoje_iso())
        ritmo = calcular_ritmo_estudo(
            repo.listar_estudo_diario(usuario.uid, limite_dias=35),
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        trilha = trilha_do_dia(repo, usuario, data_hoje_iso())
        resposta = jsonify(
            {
                'trilha': (
                    {
                        'titulo': trilha['titulo'],
                        'pendentes_hoje': trilha['pendentes_hoje'],
                        'proximo': trilha['proximo'],
                    }
                    if trilha
                    else None
                ),
                'erros': int(fila.get('erros', 0)),
                'flashcards': int(fila.get('flashcards', 0)),
                'lacunas': int(fila.get('lacunas', 0)),
                'minutos_hoje': int(ritmo['hoje']['minutos_estudados']),
                'meta_minutos': int(ritmo['meta']['meta_diaria_minutos']),
                'meta_atingida': bool(ritmo['hoje']['meta_atingida']),
            }
        )
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200

    @app.get('/api/conta/cronometro')
    def api_conta_cronometro() -> tuple[Response, int]:
        """Tempo de hoje e metas que o cronômetro oferece como assunto da sessão."""
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        trilha = trilha_do_dia(repo, usuario, data_hoje_iso())
        dispositivos = carregar_dispositivos(painel.db_path()) if trilha else {}
        resposta = jsonify(
            {
                'ritmo': calcular_ritmo_estudo(
                    repo.listar_estudo_diario(usuario.uid, limite_dias=35),
                    meta_diaria_minutos=usuario.meta_diaria_minutos,
                    meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
                ),
                'metas': [
                    {
                        'id': m['id'],
                        'trilha_id': trilha['id'],
                        'feita': m['feita'],
                        'rotulo': (
                            dispositivos.get(m['slug'], {}).get('rotulo', m['slug'])
                            if m['slug']
                            else m['assunto']
                        ),
                    }
                    for m in (trilha['metas_hoje'] if trilha else [])
                ],
            }
        )
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200

    @app.put('/api/conta/meta-estudo')
    def api_conta_meta_estudo() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        try:
            meta_min = int(corpo.get('meta_diaria_minutos', 30))
            meta_disp = int(corpo.get('meta_diaria_dispositivos', 3))
        except (TypeError, ValueError):
            return jsonify(
                {'erro': 'Valores de meta devem ser números inteiros.', 'codigo': 400}
            ), 400
        if not (5 <= meta_min <= 480):
            return (
                jsonify(
                    {
                        'erro': 'Meta diária de minutos deve ficar entre 5 e 480 minutos.',
                        'codigo': 400,
                    }
                ),
                400,
            )
        if not (1 <= meta_disp <= 100):
            return (
                jsonify(
                    {
                        'erro': 'Meta diária de dispositivos deve ficar entre 1 e 100.',
                        'codigo': 400,
                    }
                ),
                400,
            )
        _, usuario, _, repo = ctx
        usuario.meta_diaria_minutos = meta_min
        usuario.meta_diaria_dispositivos = meta_disp
        repo.salvar_usuario(usuario)
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify({'ok': True, 'ritmo': ritmo}), 200

    @app.post('/api/conta/sessoes-estudo')
    def api_conta_registrar_sessao_estudo() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        try:
            segundos = int(corpo.get('segundos') or 0)
            pomodoros = int(corpo.get('pomodoros') or 0)
        except (TypeError, ValueError):
            return jsonify({'erro': 'Duração inválida.', 'codigo': 400}), 400
        if not (10 <= segundos <= 14_400):
            return (
                jsonify(
                    {
                        'erro': 'A sessão deve ter entre 10 segundos e 4 horas (14.400 s).',
                        'codigo': 400,
                    }
                ),
                400,
            )
        if not (0 <= pomodoros <= 10):
            return jsonify({'erro': 'Quantidade de pomodoros inválida.', 'codigo': 400}), 400
        hoje_iso = data_hoje_iso()
        data_iso = str(corpo.get('data') or '').strip() or hoje_iso
        _, usuario, _, repo = ctx
        meta = str(corpo.get('meta') or '').strip()
        trilha_id = str(corpo.get('trilha_id') or '').strip()
        rotulo = ''
        if meta.startswith('t:'):
            trilha = repo.obter_trilha_edital(usuario.uid, trilha_id) if trilha_id else None
            rotulo = rotulo_da_meta(meta, trilha)
        elif meta:
            disp = obter_dispositivo_por_slug(meta, caminho_banco=painel.db_path())
            rotulo = disp['rotulo_completo'] if disp else ''
        if not rotulo:
            # A trilha pode ter sido excluída com o cronômetro ligado: o tempo não se perde.
            meta = trilha_id = ''
        origem = str(corpo.get('origem') or 'cronometro')
        if origem == 'cronometro':
            # Relógio adiantado no aparelho não pode descartar o tempo medido.
            data_iso = min(data_iso, hoje_iso)
        try:
            sessao = SessaoEstudo(
                id=str(corpo.get('id') or secrets.token_hex(12)),
                data=data_iso,
                segundos=segundos,
                atividade=str(corpo.get('atividade') or 'outro'),
                meta=meta,
                rotulo=rotulo,
                trilha_id=trilha_id,
                pomodoros=pomodoros,
                origem=origem,
            )
            if sessao.data > hoje_iso:
                raise ValueError('A data do estudo não pode ser futura.')
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        registro = repo.salvar_sessao_detalhada(usuario.uid, sessao)
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify({'registro': registro.to_dict(), 'ritmo': ritmo}), 201

    # --- APIs de Cadernos Temáticos (S6.1) ---

    @app.delete('/api/conta/sessoes-estudo/<sessao_id>')
    def api_conta_remover_sessao_estudo(sessao_id: str) -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        if not repo.remover_sessao_estudo(usuario.uid, sessao_id):
            return jsonify({'erro': 'Registro não encontrado.', 'codigo': 404}), 404
        return jsonify({'ok': True}), 200

    @app.get('/api/conta/dossie/<slug>')
    def api_conta_exportar_dossie(slug: str) -> tuple[Response, int] | Response:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401

        _, usuario, direitos, repo = ctx
        if not direitos.pode_exportar_dossie:
            return painel.erro_requer_pro('Exportação de dossiê jurisprudencial')

        formato = (request.args.get('formato') or 'md').strip().lower()
        if formato not in {'md', 'html'}:
            return jsonify(
                {'erro': "Parâmetro 'formato' deve ser 'md' ou 'html'.", 'codigo': 400}
            ), 400

        categoria = (request.args.get('categoria') or 'todas').strip() or 'todas'
        q = (request.args.get('q') or '').strip()
        ordem = (request.args.get('ordem') or 'desc').strip().lower()
        relator = (request.args.get('relator') or '').strip()
        orgao = (request.args.get('orgao') or '').strip()
        pos_ec = (request.args.get('pos_ec') or '').strip().lower() in {'1', 'true', 'sim'}

        try:
            ano_min = _parse_int_opcional('ano_min', 1988, 2100)
            ano_max = _parse_int_opcional('ano_max', 1988, 2100)
            timeline = obter_timeline_dispositivo(
                slug.strip(),
                categoria=categoria,
                q=q,
                ordem=ordem,
                offset=0,
                limit=100,
                relator=relator,
                orgao=orgao,
                ano_min=ano_min,
                ano_max=ano_max,
                pos_ec=pos_ec,
                caminho_banco=painel.db_path(),
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        if timeline is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        notas_mapa = {n.dispositivo_slug: n for n in repo.listar_notas(usuario.uid)}
        nota_disp = notas_mapa.get(timeline['dispositivo']['slug'])

        filtros_ativos: list[str] = []
        if categoria != 'todas':
            filtros_ativos.append(f'Categoria: {categoria}')
        if q:
            filtros_ativos.append(f'Busca: "{q}"')
        if relator:
            filtros_ativos.append(f'Relator: {relator}')
        if orgao:
            filtros_ativos.append(f'Órgão: {orgao}')
        if ano_min is not None or ano_max is not None:
            filtros_ativos.append(f'Período: {ano_min or "—"} a {ano_max or "—"}')
        if pos_ec:
            filtros_ativos.append('Somente pós-EC')
        filtros_resumo = ' · '.join(filtros_ativos)

        if formato == 'md':
            conteudo_md = gerar_dossie_markdown(
                timeline,
                nota=nota_disp,
                base_url=painel.base_url_publica(),
                filtros_resumo=filtros_resumo,
            )
            resp = Response(conteudo_md, mimetype='text/markdown; charset=utf-8')
            resp.headers['Content-Disposition'] = (
                f'attachment; filename="dossie-{timeline["dispositivo"]["slug"]}.md"'
            )
            return resp

        seo = painel.seo_pagina_simples(
            f'/api/conta/dossie/{timeline["dispositivo"]["slug"]}',
            f'Dossiê · {timeline["dispositivo"]["rotulo_completo"]}',
            f'Dossiê jurisprudencial de {timeline["dispositivo"]["rotulo_completo"]} (CF/88).',
        )
        return make_response(
            render_template(
                'dossie_impressao.html',
                timeline=timeline,
                nota=nota_disp,
                filtros_resumo=filtros_resumo,
                gerado_em_br=_formatar_data_iso_br(agora_utc_iso()),
                base_url=painel.base_url_publica().rstrip('/'),
                **seo,
            )
        )

    # --- Perfil & Direitos LGPD (Art. 18) ---

    @app.patch('/api/conta/perfil')
    def api_conta_atualizar_perfil() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        ident, usuario, _, repo = ctx
        if 'nome' in corpo:
            usuario.nome = str(corpo.get('nome') or '').strip()[:120]
        if isinstance(corpo.get('lgpd_radar_optin'), bool):
            usuario.lgpd_radar_optin = bool(corpo['lgpd_radar_optin'])
        atualizado = repo.salvar_usuario(usuario)
        return jsonify(painel.gerenciador_auth.montar_payload_conta(ident, atualizado)), 200

    @app.get('/api/conta/exportar-lgpd')
    def api_conta_exportar_lgpd() -> tuple[Response, int] | Response:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        comp = competencia_utc()
        uso_ia = repo.obter_uso_ia(usuario.uid, comp, limite=direitos.cota_ia_mensal)
        pacote = {
            'exportado_em': agora_utc_iso(),
            'fundamento_legal': 'Lei nº 13.709/2018 (LGPD), art. 18, incisos II e V',
            'usuario': usuario.to_dict(),
            'direitos_atuais': direitos.to_dict(),
            'uso_ia_atual': uso_ia.to_dict(),
            'favoritos': [f.to_dict() for f in repo.listar_favoritos(usuario.uid)],
            'notas': [n.to_dict() for n in repo.listar_notas(usuario.uid)],
            'alertas': [a.to_dict() for a in repo.listar_alertas(usuario.uid)],
            'marcacoes': [m.to_dict() for m in repo.listar_marcacoes(usuario.uid)],
            'estudados': [e.to_dict() for e in repo.listar_estudados(usuario.uid)],
            'cadernos': [c.to_dict() for c in repo.listar_cadernos(usuario.uid)],
            'trilhas_edital': [t.to_dict() for t in repo.listar_trilhas_edital(usuario.uid)],
            'erros_treino': [e.to_dict() for e in repo.listar_erros_treino(usuario.uid)],
            'tentativas_questoes': [
                t.to_dict() for t in repo.listar_tentativas_questoes(usuario.uid)
            ],
            'flashcards': [f.to_dict() for f in repo.listar_flashcards(usuario.uid)],
            'lacunas': [r.to_dict() for r in repo.listar_revisoes_lacunas(usuario.uid)],
            'sessoes_tutor': [
                s.to_dict() for s in repo.listar_sessoes_tutor(usuario.uid, limite=None)
            ],
            'discursivas': [d.to_dict() for d in repo.listar_discursivas(usuario.uid, limite=None)],
            'sessoes_estudo': [
                s.to_dict() for s in repo.listar_sessoes_estudo(usuario.uid, limite=None)
            ],
            'estudo_diario': [
                r.to_dict() for r in repo.listar_estudo_diario(usuario.uid, limite_dias=None)
            ],
        }
        resp = jsonify(pacote)
        resp.headers['Content-Disposition'] = (
            f'attachment; filename="dados-lgpd-{usuario.uid}.json"'
        )
        return resp

    @app.post('/api/conta/excluir')
    def api_conta_excluir() -> tuple[Response, int]:
        ctx = painel.carregar_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        confirmacao = str(corpo.get('confirmacao') or '').strip()
        if confirmacao != FRASE_CONFIRMACAO_EXCLUSAO:
            return (
                jsonify(
                    {
                        'erro': (
                            f'Confirmação inválida. Digite exatamente: {FRASE_CONFIRMACAO_EXCLUSAO}'
                        ),
                        'codigo': 400,
                    }
                ),
                400,
            )

        _, usuario, _, repo = ctx

        # 1. Cancela assinatura Stripe ativa (quando existir)
        servico_billing = painel.gerenciador_billing.obter_servico()
        if servico_billing is not None and usuario.stripe_subscription_id:
            try:
                servico_billing.cancelar_assinatura_usuario(usuario)
            except Exception as exc:
                app.logger.warning(
                    'Falha ao cancelar assinatura Stripe na exclusão LGPD (%s): %s',
                    usuario.uid,
                    exc,
                )

        # 2. Remove todos os documentos e subcoleções no Firestore
        repo.excluir_usuario_completo(usuario.uid)

        # 3. Remove usuário no Firebase Auth
        provedor_auth = painel.gerenciador_auth.obter_provedor_auth()
        if provedor_auth is not None:
            try:
                provedor_auth.delete_user(usuario.uid)
            except Exception as exc:
                app.logger.warning(
                    'Falha ao excluir usuário no Firebase Auth (%s): %s', usuario.uid, exc
                )

        # 4. Limpa sessão local
        session.pop('fb_session', None)
        session.pop('revisao_autenticado', None)
        session.pop('revisor', None)
        session.pop('csrf_token', None)
        return jsonify({'ok': True, 'mensagem': 'Conta e dados excluídos com sucesso.'}), 200
