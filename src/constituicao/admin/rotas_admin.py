"""Rotas do Painel do Proprietário (`/admin*` e `/api/admin/*`) — RBAC estrito `role == 'owner'`."""

from __future__ import annotations

import datetime as dt
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from ..billing.rotas_billing import GerenciadorBillingStripe
from ..contas.auth_firebase import IdentidadeFirebase
from ..contas.modelos import (
    OrgB2B,
    RegistroAuditoriaAdmin,
    Usuario,
    agora_utc_iso,
    calcular_direitos_plano,
    competencia_utc,
    parse_iso_utc,
)
from ..contas.repositorio import RepositorioContas
from ..contas.rotas_conta import (
    GerenciadorSessaoFirebase,
    _garantir_csrf_sessao,
    _validar_csrf_sessao,
)
from ..vigilancia.editorial import listar_candidatos

LIMITE_GLOBAL_IA_PADRAO = 800
STATUS_ORG_VALIDOS: frozenset[str] = frozenset({'ativo', 'suspenso', 'encerrado'})


def _snapshot_usuario(u: Usuario) -> dict[str, Any]:
    return {
        'papel': u.papel,
        'plano': u.plano,
        'status_assinatura': u.status_assinatura,
        'pro_ate': u.pro_ate,
        'carencia_ate': u.carencia_ate,
        'org_id': u.org_id,
        'cota_ia_extra': u.cota_ia_extra,
        'cota_ia_extra_competencia': u.cota_ia_extra_competencia,
    }


def _validar_motivo(corpo: dict[str, Any]) -> str | None:
    motivo = str(corpo.get('motivo') or '').strip()
    if len(motivo) < 3 or len(motivo) > 400:
        return None
    return motivo


def registrar_rotas_admin(
    app: Flask,
    gerenciador_auth: GerenciadorSessaoFirebase,
    gerenciador_billing: GerenciadorBillingStripe,
    *,
    db_path: Callable[[], Path],
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]],
) -> None:
    """Registra `/admin*` e `/api/admin/*` exigindo Custom Claim `role == 'owner'`."""

    def _obter_owner_ou_erro_api() -> (
        tuple[IdentidadeFirebase, RepositorioContas] | tuple[Response, int]
    ):
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if ident.role != 'owner':
            return jsonify({'erro': 'Acesso restrito ao proprietário.', 'codigo': 403}), 403
        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            return jsonify({'erro': 'Repositório de contas indisponível.', 'codigo': 503}), 503
        return ident, repo

    def _obter_owner_html(rota: str) -> tuple[IdentidadeFirebase, RepositorioContas] | Response:
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return redirect(url_for('pagina_entrar', proximo=rota), code=302)
        if ident.role != 'owner':
            abort(403)
        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            abort(503)
        return ident, repo

    def _registrar_auditoria(
        repo: RepositorioContas,
        *,
        ator: IdentidadeFirebase,
        acao: str,
        alvo_uid: str,
        motivo: str,
        antes: dict[str, Any],
        depois: dict[str, Any],
    ) -> RegistroAuditoriaAdmin:
        reg = RegistroAuditoriaAdmin(
            log_id=f'aud-{secrets.token_hex(6)}',
            ator_uid=ator.uid,
            ator_email=ator.email,
            acao=acao,
            alvo_uid=alvo_uid,
            motivo=motivo,
            antes=antes,
            depois=depois,
        )
        repo.registrar_auditoria_admin(reg)
        return reg

    def _calcular_kpis(repo: RepositorioContas) -> dict[str, Any]:
        agora = dt.datetime.now(dt.UTC)
        limite_30d = agora - dt.timedelta(days=30)
        usuarios = repo.listar_usuarios(limite=2000)

        por_plano: dict[str, int] = {
            'pro_mensal': 0,
            'pro_anual': 0,
            'pro_pix_anual': 0,
            'pro_plus_mensal': 0,
            'pro_plus_anual': 0,
            'pro_plus_pix_anual': 0,
            'cortesia': 0,
            'b2b': 0,
            'gratuito': 0,
        }
        pro_ativos = 0
        em_atraso = 0
        cancelados_30d = 0

        for u in usuarios:
            dir_u = calcular_direitos_plano(u, agora=agora)
            if u.status_assinatura == 'em_atraso':
                em_atraso += 1
            if u.status_assinatura == 'cancelado':
                att = parse_iso_utc(u.atualizado_em)
                if att and att >= limite_30d:
                    cancelados_30d += 1
            if dir_u.eh_pro:
                pro_ativos += 1
                if u.status_assinatura == 'cortesia':
                    por_plano['cortesia'] += 1
                elif u.plano in por_plano:
                    por_plano[u.plano] += 1
            else:
                por_plano['gratuito'] += 1

        preco_mensal = float(app.config.get('ADMIN_MRR_PRO_MENSAL', 29.90))
        preco_anual_mes = float(app.config.get('ADMIN_MRR_PRO_ANUAL_MES', 24.90))
        preco_plus_mensal = float(app.config.get('ADMIN_MRR_PRO_PLUS_MENSAL', 59.90))
        preco_plus_anual_mes = float(app.config.get('ADMIN_MRR_PRO_PLUS_ANUAL_MES', 41.58))
        preco_b2b_assento = float(app.config.get('ADMIN_MRR_B2B_ASSENTO', 19.90))
        mrr_estimado = round(
            por_plano['pro_mensal'] * preco_mensal
            + (por_plano['pro_anual'] + por_plano['pro_pix_anual']) * preco_anual_mes
            + por_plano['pro_plus_mensal'] * preco_plus_mensal
            + (por_plano['pro_plus_anual'] + por_plano['pro_plus_pix_anual']) * preco_plus_anual_mes
            + por_plano['b2b'] * preco_b2b_assento,
            2,
        )

        comp = competencia_utc(agora)
        met_ia = repo.obter_metricas_ia_mensal(comp)
        geracoes = int(met_ia.get('geracoes_novas') or 0)
        hits = int(met_ia.get('cache_hits') or 0)
        total_req_ia = geracoes + hits
        hit_rate = round((hits / total_req_ia) * 100) if total_req_ia > 0 else 0
        limite_global = int(
            app.config.get('IA_LIMITE_GLOBAL_GERACOES_MES', LIMITE_GLOBAL_IA_PADRAO)
        )
        limite_comp = int(app.config.get('IA_LIMITE_GLOBAL_COMPARTILHADA_MES', limite_global))
        limite_ded = int(app.config.get('IA_LIMITE_GLOBAL_DEDICADA_MES', 2500))
        ger_comp = int(met_ia.get('geracoes_compartilhadas', geracoes))
        ger_ded = int(met_ia.get('geracoes_dedicadas') or 0)
        limite_global = limite_comp + limite_ded
        pct_cb = min(100, round((geracoes / limite_global) * 100)) if limite_global > 0 else 100
        pct_comp = min(100, round((ger_comp / limite_comp) * 100)) if limite_comp > 0 else 100
        pct_ded = min(100, round((ger_ded / limite_ded) * 100)) if limite_ded > 0 else 100
        tok_in = int(met_ia.get('tokens_entrada_total') or 0)
        tok_out = int(met_ia.get('tokens_saida_total') or 0)
        custo_usd = round((tok_in / 1_000_000) * 0.30 + (tok_out / 1_000_000) * 2.50, 4)
        custo_brl = round(custo_usd * 5.80, 2)

        try:
            rev = listar_candidatos(estado='pendente', limite=1, caminho_banco=db_path())
            revisao_pendentes = int(rev['contagens'].get('pendente', 0))
        except Exception:
            revisao_pendentes = 0

        return {
            'competencia': comp,
            'total_contas': len(usuarios),
            'pro_ativos': pro_ativos,
            'em_atraso': em_atraso,
            'cancelados_30d': cancelados_30d,
            'por_plano': por_plano,
            'mrr_estimado_brl': mrr_estimado,
            'revisao_pendentes': revisao_pendentes,
            'ia': {
                'competencia': comp,
                'geracoes_novas': geracoes,
                'geracoes_compartilhadas': ger_comp,
                'limite_compartilhada': limite_comp,
                'pct_compartilhada': pct_comp,
                'geracoes_dedicadas': ger_ded,
                'limite_dedicada': limite_ded,
                'pct_dedicada': pct_ded,
                'operacoes': dict(met_ia.get('operacoes') or {}),
                'custo_estimado_usd': custo_usd,
                'custo_estimado_brl': custo_brl,
                'cache_hits': hits,
                'cache_hit_rate_pct': hit_rate,
                'tokens_entrada_total': int(met_ia.get('tokens_entrada_total') or 0),
                'tokens_saida_total': int(met_ia.get('tokens_saida_total') or 0),
                'erros': int(met_ia.get('erros') or 0),
                'limite_global': limite_global,
                'percentual_circuit_breaker': pct_cb,
            },
        }

    def _renderizar_admin(
        aba: str,
        rota: str,
        titulo: str,
        owner: IdentidadeFirebase,
        **contexto: Any,
    ) -> Response:
        seo = seo_pagina_simples(
            rota,
            titulo,
            'Painel administrativo exclusivo do proprietário de Constituição e o Supremo.',
        )
        return make_response(
            render_template(
                'admin.html',
                aba_ativa=aba,
                owner=owner,
                csrf_token=_garantir_csrf_sessao(),
                **contexto,
                **seo,
            )
        )

    # --- Páginas HTML `/admin*` ---

    @app.get('/admin')
    def pagina_admin_dashboard() -> Response:
        res = _obter_owner_html('/admin')
        if isinstance(res, Response):
            return res
        owner, repo = res
        kpis = _calcular_kpis(repo)
        ultimos_logs = repo.listar_auditoria_admin(limite=8)
        return _renderizar_admin(
            'dashboard',
            '/admin',
            'Dashboard Executivo · Admin',
            owner,
            kpis=kpis,
            ultimos_logs=ultimos_logs,
        )

    @app.get('/admin/usuarios')
    def pagina_admin_usuarios() -> Response:
        res = _obter_owner_html('/admin/usuarios')
        if isinstance(res, Response):
            return res
        owner, repo = res
        q = (request.args.get('q') or '').strip().lower()
        plano = (request.args.get('plano') or '').strip() or None
        status = (request.args.get('status') or '').strip() or None
        usuarios = repo.listar_usuarios(plano=plano, status=status, limite=200)
        if q:
            usuarios = [
                u
                for u in usuarios
                if q in u.email.lower() or q in u.uid.lower() or q in u.nome.lower()
            ]
        return _renderizar_admin(
            'usuarios',
            '/admin/usuarios',
            'Gestão de Usuários · Admin',
            owner,
            usuarios=usuarios,
            filtro_q=q,
            filtro_plano=plano or '',
            filtro_status=status or '',
        )

    @app.get('/admin/usuarios/<uid>')
    def pagina_admin_usuario_detalhe(uid: str) -> Response:
        res = _obter_owner_html(f'/admin/usuarios/{uid}')
        if isinstance(res, Response):
            return res
        owner, repo = res
        alvo = repo.obter_usuario(uid.strip())
        if alvo is None:
            abort(404)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            alvo, cota_gratuito=c_free, cota_pro=c_pro, cota_b2b=c_b2b
        )
        comp = competencia_utc()
        uso_ia = repo.obter_uso_ia(alvo.uid, comp, limite=direitos.cota_ia_mensal)
        return _renderizar_admin(
            'usuario_detalhe',
            f'/admin/usuarios/{alvo.uid}',
            f'Usuário {alvo.email} · Admin',
            owner,
            alvo=alvo,
            direitos_alvo=direitos,
            uso_ia_alvo=uso_ia,
        )

    @app.get('/admin/b2b')
    def pagina_admin_b2b() -> Response:
        res = _obter_owner_html('/admin/b2b')
        if isinstance(res, Response):
            return res
        owner, repo = res
        orgs = repo.listar_orgs_b2b()
        return _renderizar_admin(
            'b2b',
            '/admin/b2b',
            'Organizações B2B · Admin',
            owner,
            orgs=orgs,
        )

    @app.get('/admin/pagamentos')
    def pagina_admin_pagamentos() -> Response:
        res = _obter_owner_html('/admin/pagamentos')
        if isinstance(res, Response):
            return res
        owner, repo = res
        status_filtro = (request.args.get('status') or '').strip() or None
        eventos = repo.listar_eventos_stripe(status=status_filtro, limite=100)
        return _renderizar_admin(
            'pagamentos',
            '/admin/pagamentos',
            'Monitor de Pagamentos Stripe · Admin',
            owner,
            eventos=eventos,
            filtro_status=status_filtro or '',
        )

    @app.get('/admin/ia')
    def pagina_admin_ia() -> Response:
        res = _obter_owner_html('/admin/ia')
        if isinstance(res, Response):
            return res
        owner, repo = res
        kpis = _calcular_kpis(repo)
        reportes_questoes = repo.listar_reportes_questoes(limite=50)
        return _renderizar_admin(
            'ia',
            '/admin/ia',
            'Governança de IA · Admin',
            owner,
            ia=kpis['ia'],
            reportes_questoes=reportes_questoes,
        )

    @app.get('/admin/auditoria')
    def pagina_admin_auditoria() -> Response:
        res = _obter_owner_html('/admin/auditoria')
        if isinstance(res, Response):
            return res
        owner, repo = res
        logs = repo.listar_auditoria_admin(limite=150)
        return _renderizar_admin(
            'auditoria',
            '/admin/auditoria',
            'Trilha de Auditoria · Admin',
            owner,
            logs=logs,
        )

    # --- APIs `/api/admin/*` ---

    @app.get('/api/admin/kpis')
    def api_admin_kpis() -> tuple[Response, int]:
        res = _obter_owner_ou_erro_api()
        if isinstance(res[0], Response):
            return res
        _, repo = res
        return jsonify(_calcular_kpis(repo)), 200

    def _preparar_mutacao_admin() -> (
        tuple[IdentidadeFirebase, RepositorioContas, dict[str, Any], str] | tuple[Response, int]
    ):
        res = _obter_owner_ou_erro_api()
        if isinstance(res[0], Response):
            return res
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        motivo = _validar_motivo(corpo)
        if motivo is None:
            return (
                jsonify({'erro': 'Motivo obrigatório (mínimo 3 caracteres).', 'codigo': 400}),
                400,
            )
        owner, repo = res
        return owner, repo, corpo, motivo

    @app.post('/api/admin/usuarios/<uid>/cortesia')
    def api_admin_cortesia(uid: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        pro_ate_raw = str(corpo.get('pro_ate') or '').strip()
        try:
            pro_ate_dt = parse_iso_utc(pro_ate_raw)
        except ValueError:
            pro_ate_dt = None
        if pro_ate_dt is None:
            return jsonify({'erro': 'Campo pro_ate (ISO-8601 UTC) inválido.', 'codigo': 400}), 400

        usuario = repo.obter_usuario(uid.strip())
        if usuario is None:
            return jsonify({'erro': 'Usuário não encontrado.', 'codigo': 404}), 404

        antes = _snapshot_usuario(usuario)
        if usuario.plano == 'gratuito':
            usuario.plano = 'pro_anual'
        usuario.status_assinatura = 'cortesia'
        usuario.pro_ate = pro_ate_dt.replace(microsecond=0).isoformat().replace('+00:00', 'Z')
        usuario.carencia_ate = None
        salvo = repo.salvar_usuario(usuario)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='conceder_cortesia_pro',
            alvo_uid=salvo.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(salvo),
        )
        return jsonify({'usuario': salvo.to_dict()}), 200

    @app.post('/api/admin/usuarios/<uid>/revogar-pro')
    def api_admin_revogar_pro(uid: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, _, motivo = prep

        usuario = repo.obter_usuario(uid.strip())
        if usuario is None:
            return jsonify({'erro': 'Usuário não encontrado.', 'codigo': 404}), 404

        antes = _snapshot_usuario(usuario)
        usuario.plano = 'gratuito'
        usuario.status_assinatura = 'cancelado'
        usuario.pro_ate = None
        usuario.carencia_ate = None
        usuario.org_id = None
        salvo = repo.salvar_usuario(usuario)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='revogar_pro_manual',
            alvo_uid=salvo.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(salvo),
        )
        return jsonify({'usuario': salvo.to_dict()}), 200

    @app.post('/api/admin/usuarios/<uid>/cota-ia')
    def api_admin_cota_ia(uid: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        try:
            cota_extra = int(corpo.get('cota_extra', -1))
        except (TypeError, ValueError):
            cota_extra = -1
        if cota_extra < 0 or cota_extra > 2000:
            return jsonify({'erro': 'cota_extra deve estar entre 0 e 2000.', 'codigo': 400}), 400

        usuario = repo.obter_usuario(uid.strip())
        if usuario is None:
            return jsonify({'erro': 'Usuário não encontrado.', 'codigo': 404}), 404

        antes = _snapshot_usuario(usuario)
        usuario.cota_ia_extra = cota_extra
        usuario.cota_ia_extra_competencia = competencia_utc() if cota_extra > 0 else None
        salvo = repo.salvar_usuario(usuario)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='ajustar_cota_ia_extra',
            alvo_uid=salvo.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(salvo),
        )
        return jsonify({'usuario': salvo.to_dict()}), 200

    @app.post('/api/admin/usuarios/<uid>/papel')
    def api_admin_papel(uid: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        novo_papel = str(corpo.get('papel') or '').strip().lower()
        if novo_papel not in {'leitor', 'editor'}:
            return (
                jsonify(
                    {
                        'erro': 'Apenas papéis leitor ou editor podem ser alterados via web; '
                        'owner é exclusivo da CLI administrativa.',
                        'codigo': 400,
                    }
                ),
                400,
            )

        usuario = repo.obter_usuario(uid.strip())
        if usuario is None:
            return jsonify({'erro': 'Usuário não encontrado.', 'codigo': 404}), 404
        if usuario.papel == 'owner':
            return (
                jsonify(
                    {'erro': 'Papel de proprietário só pode ser alterado via CLI.', 'codigo': 400}
                ),
                400,
            )

        antes = _snapshot_usuario(usuario)
        provedor_auth = gerenciador_auth.obter_provedor_auth()
        if provedor_auth is not None:
            provedor_auth.set_user_role(usuario.uid, novo_papel)
        usuario.papel = novo_papel
        salvo = repo.salvar_usuario(usuario)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='alterar_papel',
            alvo_uid=salvo.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(salvo),
        )
        return jsonify({'usuario': salvo.to_dict()}), 200

    @app.post('/api/admin/usuarios/<uid>/sincronizar-stripe')
    def api_admin_sincronizar_stripe(uid: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, _, motivo = prep

        usuario = repo.obter_usuario(uid.strip())
        if usuario is None:
            return jsonify({'erro': 'Usuário não encontrado.', 'codigo': 404}), 404
        servico = gerenciador_billing.obter_servico()
        if servico is None:
            return jsonify({'erro': 'Integração Stripe indisponível.', 'codigo': 503}), 503

        antes = _snapshot_usuario(usuario)
        atualizado = servico.reconciliar_assinatura_usuario(usuario.uid) or usuario
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='sincronizar_stripe',
            alvo_uid=usuario.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(atualizado),
        )
        return jsonify({'usuario': atualizado.to_dict()}), 200

    # --- Gestão B2B ---

    @app.post('/api/admin/b2b')
    def api_admin_criar_b2b() -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        nome = str(corpo.get('nome') or '').strip()
        dominio = str(corpo.get('dominio_email') or '').strip().lower().lstrip('@')
        cnpj = str(corpo.get('cnpj') or '').strip()[:30]
        vigencia_ate = str(corpo.get('vigencia_ate') or '').strip() or None
        try:
            limite_assentos = int(corpo.get('limite_assentos') or 0)
        except (TypeError, ValueError):
            limite_assentos = 0

        if not nome or not dominio or limite_assentos < 1 or limite_assentos > 5000:
            return (
                jsonify(
                    {
                        'erro': 'Informe nome, dominio_email e limite_assentos (1 a 5000).',
                        'codigo': 400,
                    }
                ),
                400,
            )

        org = OrgB2B(
            org_id=f'org-{secrets.token_hex(6)}',
            nome=nome[:140],
            dominio_email=dominio,
            limite_assentos=limite_assentos,
            cnpj=cnpj,
            vigencia_ate=vigencia_ate,
        )
        salva = repo.salvar_org_b2b(org)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='criar_org_b2b',
            alvo_uid=salva.org_id,
            motivo=motivo,
            antes={},
            depois=salva.to_dict(),
        )
        return jsonify({'organizacao': salva.to_dict()}), 201

    @app.patch('/api/admin/b2b/<org_id>')
    def api_admin_atualizar_b2b(org_id: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        org = repo.obter_org_b2b(org_id.strip())
        if org is None:
            return jsonify({'erro': 'Organização B2B não encontrada.', 'codigo': 404}), 404

        antes = org.to_dict()
        if 'status' in corpo:
            st = str(corpo['status']).strip().lower()
            if st not in STATUS_ORG_VALIDOS:
                return jsonify({'erro': 'Status de organização inválido.', 'codigo': 400}), 400
            org.status = st
        if 'limite_assentos' in corpo:
            try:
                lim = int(corpo['limite_assentos'])
            except (TypeError, ValueError):
                return jsonify({'erro': 'limite_assentos inválido.', 'codigo': 400}), 400
            if lim < org.assentos_usados or lim > 5000:
                return jsonify(
                    {'erro': 'limite_assentos abaixo dos assentos em uso.', 'codigo': 400}
                ), 400
            org.limite_assentos = lim
        if 'vigencia_ate' in corpo:
            org.vigencia_ate = str(corpo.get('vigencia_ate') or '').strip() or None

        salva = repo.salvar_org_b2b(org)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='atualizar_org_b2b',
            alvo_uid=salva.org_id,
            motivo=motivo,
            antes=antes,
            depois=salva.to_dict(),
        )
        return jsonify({'organizacao': salva.to_dict()}), 200

    @app.post('/api/admin/b2b/<org_id>/membros')
    def api_admin_vincular_membro_b2b(org_id: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        org = repo.obter_org_b2b(org_id.strip())
        if org is None:
            return jsonify({'erro': 'Organização B2B não encontrada.', 'codigo': 404}), 404
        if org.status != 'ativo':
            return jsonify({'erro': 'Organização B2B não está ativa.', 'codigo': 409}), 409

        email = str(corpo.get('email') or '').strip().lower()
        if not email:
            return jsonify({'erro': 'E-mail do membro obrigatório.', 'codigo': 400}), 400

        usuario = repo.obter_usuario_por_email(email)
        if usuario is None:
            return jsonify(
                {'erro': 'Usuário não encontrado pelo e-mail informado.', 'codigo': 404}
            ), 404

        ja_membro = usuario.org_id == org.org_id
        if not ja_membro and org.assentos_usados >= org.limite_assentos:
            return (
                jsonify(
                    {
                        'erro': (
                            f'Limite de {org.limite_assentos} assentos da organização atingido.'
                        ),
                        'codigo': 409,
                    }
                ),
                409,
            )

        antes = _snapshot_usuario(usuario)
        usuario.org_id = org.org_id
        usuario.plano = 'b2b'
        usuario.status_assinatura = 'ativo'
        usuario.pro_ate = org.vigencia_ate
        usuario.carencia_ate = None
        salvo = repo.salvar_usuario(usuario)
        if not ja_membro:
            org.assentos_usados += 1
            repo.salvar_org_b2b(org)

        _registrar_auditoria(
            repo,
            ator=owner,
            acao='vincular_membro_b2b',
            alvo_uid=salvo.uid,
            motivo=motivo,
            antes=antes,
            depois={**_snapshot_usuario(salvo), 'org_assentos_usados': org.assentos_usados},
        )
        return jsonify({'usuario': salvo.to_dict(), 'organizacao': org.to_dict()}), 200

    # --- Monitor de Pagamentos e Governança de IA ---

    @app.post('/api/admin/pagamentos/reconciliar')
    def api_admin_reconciliar_pagamento() -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        customer_id = str(corpo.get('stripe_customer_id') or '').strip()
        if not customer_id:
            return jsonify({'erro': 'stripe_customer_id obrigatório.', 'codigo': 400}), 400
        usuario = repo.obter_usuario_por_stripe_customer(customer_id)
        if usuario is None:
            return jsonify(
                {'erro': 'Nenhum usuário vinculado a este customer_id.', 'codigo': 404}
            ), 404

        servico = gerenciador_billing.obter_servico()
        if servico is None:
            return jsonify({'erro': 'Integração Stripe indisponível.', 'codigo': 503}), 503

        antes = _snapshot_usuario(usuario)
        atualizado = servico.reconciliar_assinatura_usuario(usuario.uid) or usuario
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='reconciliar_pagamento_stripe',
            alvo_uid=usuario.uid,
            motivo=motivo,
            antes=antes,
            depois=_snapshot_usuario(atualizado),
        )
        return jsonify({'usuario': atualizado.to_dict()}), 200

    @app.post('/api/admin/ia/invalidar-cache')
    def api_admin_invalidar_cache_ia() -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        chave = str(corpo.get('chave_cache') or '').strip()
        if not chave or len(chave) > 200:
            return jsonify({'erro': 'chave_cache obrigatória.', 'codigo': 400}), 400

        existente = repo.obter_explicacao_ia_cache(chave)
        repo.invalidar_explicacao_ia_cache(chave)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='invalidar_cache_ia',
            alvo_uid=chave,
            motivo=motivo,
            antes={
                'existia': existente is not None,
                'modelo': existente.modelo if existente else None,
            },
            depois={'invalidado_em': agora_utc_iso()},
        )
        return jsonify({'ok': True, 'chave_cache': chave}), 200

    @app.post('/api/admin/ia/reportes/<reporte_id>/resolver')
    def api_admin_resolver_reporte_questao(reporte_id: str) -> tuple[Response, int]:
        prep = _preparar_mutacao_admin()
        if len(prep) == 2:
            return prep
        owner, repo, corpo, motivo = prep

        chave = str(corpo.get('chave_cache') or '').strip()
        invalidar = bool(corpo.get('invalidar_cache', True))
        if invalidar and chave:
            repo.invalidar_cache_ia_generico('questoes_ia', chave)
        repo.resolver_reporte_questao(reporte_id)
        _registrar_auditoria(
            repo,
            ator=owner,
            acao='resolver_reporte_questao_ia',
            alvo_uid=reporte_id,
            motivo=motivo,
            antes={'chave_cache': chave},
            depois={'status': 'resolvido', 'cache_invalidado': bool(invalidar and chave)},
        )
        return jsonify({'ok': True, 'reporte_id': reporte_id}), 200
